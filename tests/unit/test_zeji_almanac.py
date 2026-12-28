"""Unit tests for Traditional Chinese Almanac & Zeji range scanner."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from pydantic import ValidationError

from fatebridge.core.contracts.calendar import AlmanacWindowOutput
from fatebridge.core.fengshui.zibai import daily_stars
from fatebridge.core.requests.calendar import AlmanacWindowRequest
from fatebridge.core.zeji import scan_almanac_window
from fatebridge.services.calendar_tools import calculate_almanac_window
from fatebridge.utils.errors import ParameterError

_WEEKDAY_TO_LUMINARY = {
    1: "moon",
    2: "fire",
    3: "water",
    4: "wood",
    5: "metal",
    6: "earth",
    7: "sun",
}


def _walk_keys(node: object) -> set[str]:
    keys: set[str] = set()
    if isinstance(node, dict):
        for k, v in node.items():
            keys.add(str(k))
            keys.update(_walk_keys(v))
    elif isinstance(node, list):
        for item in node:
            keys.update(_walk_keys(item))
    return keys


def test_default_seven_day_window_and_contract_validity() -> None:
    """Omitting end_date scans 7 inclusive days starting at start_date."""
    res = calculate_almanac_window(start_date="2026-01-01")
    assert res["status"] == "complete"
    assert res["start_date"] == "2026-01-01"
    assert res["end_date"] == "2026-01-07"
    assert res["scanned_days_count"] == 7
    assert res["total_matched_count"] == 7
    assert res["returned_count"] == 7
    assert res["truncated"] is False
    AlmanacWindowOutput.model_validate(res, context={"full_result": True})


def test_reference_almanac_facts_and_purity() -> None:
    """Verify exact calendrical facts on cross-checked dates with zero subjective prose."""
    for target_date, exp_gz, exp_jianchu, exp_mansion in (
        ("2000-01-01", "戊午", "破", "胃"),
        ("2025-01-01", "庚午", "破", "参"),
        ("2026-01-01", "乙亥", "闭", "井"),
    ):
        res = scan_almanac_window(start_date=target_date, end_date=target_date)
        day = res["days"][0]
        assert day["day_pillar"]["ganzhi"] == exp_gz
        assert day["jianchu_12"]["name_zh"] == exp_jianchu
        assert day["lunar_mansion_28"]["mansion"] == exp_mansion

        noon = datetime.fromisoformat(f"{target_date}T12:00:00+08:00")
        zibai = daily_stars(noon, "Asia/Shanghai")
        assert (
            day["daily_flying_star"]["center_star_number"]
            == zibai["center_star_number"]
        )
        assert day["daily_flying_star"]["dun_half"] == zibai["segment"]["dun_half"]

    # Zero prose summary or subjective auspiciousness/advice keys
    all_keys = _walk_keys(res)
    assert not (
        all_keys
        & {
            "summary",
            "auspiciousness",
            "yi",
            "ji",
            "advice",
            "score",
            "interpretations",
        }
    )


def test_jianchu_12_cycle_across_jieqi_month_transitions() -> None:
    """Jianchu advances +1 daily within a solar month and repeats on Jie month transitions."""
    # February & March 2026 cover 立春 (2026-02-04) and 惊蛰 (2026-03-05)
    res = scan_almanac_window(start_date="2026-02-01", end_date="2026-03-10")
    days = res["days"]
    assert len(days) == 38

    jie_days = [
        d
        for d in days
        if d["solar_term_event"] is not None and d["solar_term_event"]["kind"] == "jie"
    ]
    assert {
        d["solar_term_event"]["name"] for d in jie_days if d["solar_term_event"]
    } == {
        "立春",
        "惊蛰",
    }

    for idx in range(1, len(days)):
        prev_day = days[idx - 1]
        cur_day = days[idx]
        prev_jc = prev_day["jianchu_12"]["index"]
        cur_jc = cur_day["jianchu_12"]["index"]
        if prev_day["month_pillar"]["branch"] == cur_day["month_pillar"]["branch"]:
            assert cur_jc == (prev_jc + 1) % 12
        else:
            # 交节重值: both month branch and day branch advance by +1, so Jianchu repeats
            assert cur_jc == prev_jc

    # Check intra_day_jie_transition on 立春 (2026-02-04, early morning -> noon is post-Lichun)
    lichun_day = next(
        d
        for d in days
        if d["solar_term_event"] and d["solar_term_event"]["name"] == "立春"
    )
    trans = lichun_day["intra_day_jie_transition"]
    assert trans is not None
    assert trans["jie_name"] == "立春"
    assert trans["before_month_pillar"]["branch"] == "丑"
    assert trans["after_month_pillar"]["branch"] == "寅"
    assert lichun_day["month_pillar"]["branch"] == "寅"
    assert lichun_day["year_pillar"]["ganzhi"] == "丙午"


def test_28_mansion_continuous_cycle_and_weekday_lock_over_leap_year() -> None:
    """Over full 366-day 2024, 28 mansions advance +1/day and lock to 7-luminary weekdays."""
    res = scan_almanac_window(
        start_date="2024-01-01",
        end_date="2024-12-31",
        max_days=366,
    )
    assert res["scanned_days_count"] == 366
    assert res["returned_count"] == 366
    assert res["truncated"] is False
    days = res["days"]
    assert days[0]["lunar_mansion_28"]["mansion"] == "毕"

    for idx, day in enumerate(days):
        m = day["lunar_mansion_28"]
        assert m["luminary"] == _WEEKDAY_TO_LUMINARY[day["weekday_iso"]]
        if idx > 0:
            assert m["index"] == (days[idx - 1]["lunar_mansion_28"]["index"] + 1) % 28


def test_branch_relations_all_six_types() -> None:
    """Verify clash, combine, trine (peak/arch/complete), harm, punishment, and destruction."""
    # Scan 12 consecutive days starting 2026-01-01 (covers all 12 earthly branches)
    res = scan_almanac_window(
        start_date="2026-01-01",
        end_date="2026-01-12",
        subject_year_branch="wu",  # 午
        subject_day_branch="shen",  # 申
    )
    by_day_branch = {d["day_pillar"]["branch"]: d for d in res["days"]}
    assert len(by_day_branch) == 12

    # 子 vs 午: clash (六冲); 子 vs 申: trine 水局 peak_pair (半合)
    zi_rel = by_day_branch["子"]["branch_relations"]
    assert zi_rel is not None
    assert zi_rel["subject_year"]["clash"] is True
    assert zi_rel["subject_day"]["trine"] == "水局"
    assert zi_rel["subject_day"]["trine_membership"] == "peak_pair"

    # 未 vs 午: combine (六合)
    wei_rel = by_day_branch["未"]["branch_relations"]
    assert wei_rel is not None
    assert wei_rel["subject_year"]["combine"] is True

    # 丑 vs 午: harm (六害)
    chou_rel = by_day_branch["丑"]["branch_relations"]
    assert chou_rel is not None
    assert chou_rel["subject_year"]["harm"] is True

    # 午 vs 午: self_punishment (自刑)
    wu_rel = by_day_branch["午"]["branch_relations"]
    assert wu_rel is not None
    assert wu_rel["subject_year"]["punishment"] == "self_punishment"

    # 卯 vs 午: destruction (六破)
    mao_rel = by_day_branch["卯"]["branch_relations"]
    assert mao_rel is not None
    assert mao_rel["subject_year"]["destruction"] is True

    # 巳 vs 申: combine (六合) + pair_punishment (相刑) + destruction (六破)
    si_rel = by_day_branch["巳"]["branch_relations"]
    assert si_rel is not None
    assert si_rel["subject_day"]["combine"] is True
    assert si_rel["subject_day"]["punishment"] == "pair_punishment"
    assert si_rel["subject_day"]["destruction"] is True

    # Complete trine (申子辰) and complete three_punishment (寅巳申)
    res_trine = scan_almanac_window(
        start_date="2026-01-01",
        end_date="2026-01-12",
        subject_year_branch="子",
        subject_day_branch="申",
    )
    by_b2 = {d["day_pillar"]["branch"]: d for d in res_trine["days"]}
    assert by_b2["辰"]["branch_relations"]["combined_trine"] == "水局"
    assert (
        by_b2["辰"]["branch_relations"]["subject_year"]["trine_membership"]
        == "peak_pair"
    )
    assert (
        by_b2["辰"]["branch_relations"]["subject_day"]["trine_membership"]
        == "arch_pair"
    )


def test_filters_truncation_and_validation_errors() -> None:
    """Verify jianchu_in, exclude_clash_branches, only_solar_term_days, max_days, and error cases."""
    # Filter by jianchu_in (mix of English slug and Chinese char) + exclude_clash_branches
    req = AlmanacWindowRequest(
        start_date="2026-01-01",
        end_date="2026-03-31",
        jianchu_in=["cheng", "开"],
        exclude_clash_branches=["午", "mao"],
        max_days=5,
    )
    assert req.jianchu_in == ["cheng", "kai"]
    assert req.exclude_clash_branches == ["wu", "mao"]

    res = calculate_almanac_window(**req.model_dump())
    assert res["scanned_days_count"] == 90
    assert res["total_matched_count"] > 5
    assert res["returned_count"] == 5
    assert res["truncated"] is True
    for day in res["days"]:
        assert day["jianchu_12"]["slug"] in {"cheng", "kai"}
        assert day["clash_branch"] not in {"午", "卯"}

    # only_solar_term_days over 2026 (24 solar terms)
    terms_res = scan_almanac_window(
        start_date="2026-01-01",
        end_date="2026-12-31",
        only_solar_term_days=True,
    )
    assert terms_res["total_matched_count"] == 24
    assert terms_res["returned_count"] == 24
    assert terms_res["truncated"] is False
    assert all(d["solar_term_event"] is not None for d in terms_res["days"])

    # Invalid ranges
    with pytest.raises(ValidationError):
        AlmanacWindowRequest(start_date="2026-02-01", end_date="2026-01-31")
    with pytest.raises(ValidationError):
        AlmanacWindowRequest(start_date="2026-01-01", end_date="2027-01-02")
    with pytest.raises(ValidationError):
        AlmanacWindowRequest(
            start_date="2026-01-01",
            end_date="2026-01-10",
            jianchu_in=["cheng"],
            exclude_jianchu=["成"],
        )
    with pytest.raises(ParameterError) as err_range:
        scan_almanac_window(start_date="1899-12-31", end_date="1900-01-02")
    assert err_range.value.issues[0]["code"] == "out_of_supported_range"


def test_huangdao_12_and_exclude_jianchu_filters() -> None:
    """Verify deterministic Huangdao-12 cycle across month groups plus exclude_jianchu and huangdao_only."""
    # Check all 6 month-branch groups start Qinglong on exact classical branch
    expected_starts = {
        "寅": "子",
        "申": "子",
        "卯": "寅",
        "酉": "寅",
        "辰": "辰",
        "戌": "辰",
        "巳": "午",
        "亥": "午",
        "子": "申",
        "午": "申",
        "丑": "戌",
        "未": "戌",
    }
    from fatebridge.core.zeji import _compute_huangdao

    for m_branch, q_day in expected_starts.items():
        hd = _compute_huangdao(q_day, m_branch)
        assert hd["slug"] == "qinglong"
        assert hd["is_huangdao"] is True
        assert hd["category"] == "yellow"

    # Full 2026 scan with exclude_jianchu=["破", "wei"] and huangdao_only=True
    req = AlmanacWindowRequest(
        start_date="2026-05-01",
        end_date="2026-05-12",
        exclude_jianchu=["破", "wei"],
        huangdao_only=True,
    )
    res = calculate_almanac_window(**req.model_dump())
    AlmanacWindowOutput.model_validate(res, context={"full_result": True})
    assert res["filters_applied"]["exclude_jianchu"] == ["po", "wei"]
    assert res["filters_applied"]["huangdao_only"] is True
    assert res["days"]
    for day in res["days"]:
        assert day["jianchu_12"]["slug"] not in {"po", "wei"}
        assert day["huangdao_12"]["is_huangdao"] is True
        assert day["huangdao_12"]["category"] == "yellow"


def test_almanac_window_omit_views_lossless_expansion() -> None:
    import fatebridge

    compact = fatebridge.run(
        "almanac_window", {"start_date": "2026-02-01", "end_date": "2026-02-05"}
    )
    omitted = set(compact["run_metadata"]["omitted_views"])
    assert {"flying_star_grid", "pillar_details", "jie_transition_details"} <= omitted
    d0 = compact["days"][0]
    assert "palace_stars" not in d0["daily_flying_star"]
    assert "nayin" not in d0["day_pillar"]

    full = fatebridge.run(
        "almanac_window",
        {"start_date": "2026-02-01", "end_date": "2026-02-05"},
        include=["flying_star_grid", "pillar_details", "jie_transition_details"],
    )
    df0 = full["days"][0]
    assert "palace_stars" in df0["daily_flying_star"]
    assert "nayin" in df0["day_pillar"]
    assert "xunkong" in df0["day_pillar"]
    lichun = next(
        d
        for d in full["days"]
        if d["solar_term_event"] and d["solar_term_event"]["name"] == "立春"
    )
    assert "before_month_pillar" in lichun["intra_day_jie_transition"]


def test_almanac_excludes_skipped_dates_before_filtering() -> None:
    import fatebridge

    request = dict(
        start_date="2011-12-29", end_date="2011-12-31", timezone="Pacific/Apia"
    )
    result = fatebridge.run("almanac_window", request)
    assert [row["date"] for row in result["days"]] == ["2011-12-29", "2011-12-31"]
    assert result["scanned_days_count"] == result["total_matched_count"] == 2
    assert result["skipped_civil_dates"] == ["2011-12-30"]
    filtered = fatebridge.run("almanac_window", request | {"day_pillar_in": ["戊午"]})
    assert filtered["scanned_days_count"] == 2
    assert filtered["skipped_civil_dates"] == ["2011-12-30"]
    assert filtered["returned_count"] == 1


@pytest.mark.parametrize("day", ["2024-03-10", "2024-11-03"])
def test_almanac_keeps_short_and_long_dst_dates(day: str) -> None:
    result = scan_almanac_window(
        start_date=day, end_date=day, timezone="America/New_York"
    )
    assert [row["date"] for row in result["days"]] == [day]
    assert not result.get("skipped_civil_dates")
