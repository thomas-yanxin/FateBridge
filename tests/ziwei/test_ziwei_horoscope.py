"""Ziwei timing scopes, active childhood limit, and batch horizons."""

from datetime import timedelta

import pytest

import fatebridge
from fatebridge.core.ziwei.calendar import (
    build_ziwei_analysis_seed,
    build_ziwei_person_seed,
    resolve_exact_month_context,
    resolve_exact_month_pillar,
    solar_month_windows_for_bazi_year,
    solar_year_bounds,
)
from fatebridge.core.ziwei.chart import build_ziwei_chart
from fatebridge.core.ziwei.horoscope import build_ziwei_horoscope
from fatebridge.core.ziwei.tables import ZIWEI_SIHUA_RULES
from fatebridge.utils.birth_input import create_person_info
from fatebridge.utils.errors import ParameterError

SCOPES = ["decadal", "minor_limit", "yearly", "monthly", "daily", "hourly"]
BIRTH = dict(birth_year=1994, birth_month=8, birth_day=23, birth_hour=14, gender="male")
TARGET = dict(year=2026, month=6, day=19, hour=14)


def _horoscope_for(birth, target, *, day_divide="current", **kwargs):
    person = create_person_info(**birth)
    natal_seed = build_ziwei_person_seed(person)
    chart = build_ziwei_chart(
        natal_seed, person.gender or "unknown", day_divide=day_divide
    )
    target_seed = build_ziwei_analysis_seed(
        analysis_year=target["year"],
        analysis_month=target["month"],
        analysis_day=target["day"],
        analysis_hour=target["hour"],
    )
    return build_ziwei_horoscope(
        birth_seed=natal_seed,
        chart=chart,
        gender=person.gender or "unknown",
        target_seed=target_seed,
        **kwargs,
    )


def test_horoscope_has_six_scopes_with_expected_shape() -> None:
    h = _horoscope_for(BIRTH, TARGET)
    assert h["engine"] == "fatebridge-offline"
    assert h["nominal_age"] == 2026 - 1994 + 1
    assert h["doujun_branch"]
    got = h["scopes"]
    assert list(got.keys()) == SCOPES
    for scope_key, s in got.items():
        assert s["scope"] == scope_key
        assert 0 <= s["branch_index"] <= 11
        assert set(s["mutagen"].keys()) == {"lu", "quan", "ke", "ji"}


def test_liunian_branch_matches_year_pillar_and_mutagen_from_year_stem() -> None:
    target_seed = build_ziwei_analysis_seed(
        analysis_year=2026, analysis_month=6, analysis_day=19, analysis_hour=14
    )
    year_stem, year_branch = target_seed.pillars["year"]
    h = _horoscope_for(BIRTH, TARGET)
    liunian = h["scopes"]["yearly"]
    assert liunian["branch"] == year_branch
    assert liunian["stem"] == year_stem
    assert liunian["mutagen"] == dict(ZIWEI_SIHUA_RULES[year_stem])


@pytest.mark.parametrize(
    "day_divide,stem,year_branch,jiangxing_branch",
    [("current", "丙", "午", "午"), ("forward", "丁", "未", "卯")],
)
def test_annual_cycles_follow_the_target_lunar_year_at_late_zi(
    day_divide, stem, year_branch, jiangxing_branch
) -> None:
    target = dict(year=2027, month=2, day=5, hour=23)
    h = _horoscope_for(BIRTH, target, day_divide=day_divide)
    annual = h["scopes"]["yearly"]
    assert (annual["stem"], annual["branch"]) == (stem, year_branch)
    assert h["annual_cycles"]["year_branch"] == year_branch
    assert h["annual_cycles"]["suiqian"]["positions"][0] == {
        "name": "岁建",
        "branch": year_branch,
    }
    assert h["annual_cycles"]["jiangqian"]["positions"][0] == {
        "name": "将星",
        "branch": jiangxing_branch,
    }


def test_daxian_palace_age_range_contains_nominal_age() -> None:
    person = create_person_info(**BIRTH)
    natal_seed = build_ziwei_person_seed(person)
    chart = build_ziwei_chart(natal_seed, "male")
    h = _horoscope_for(BIRTH, TARGET)
    daxian = h["scopes"]["decadal"]
    palace = next(p for p in chart["palaces"] if p["palace_branch"] == daxian["branch"])
    lo, hi = (int(x) for x in palace["daxian"].split("~"))
    assert lo <= h["nominal_age"] <= hi


def test_active_childhood_limit_and_batch_horizons() -> None:
    # Ages 1..6 map to 命/财/疾/夫/福/官
    expected = ("命宫", "财帛宫", "疾厄宫", "夫妻宫", "福德宫", "官禄宫")
    for offset, palace_name in enumerate(expected):
        h = _horoscope_for(BIRTH, dict(year=1994 + offset, month=9, day=1, hour=12))
        cl = h["childhood_limit"]
        assert cl["status"] == "active"
        assert cl["nominal_age"] == offset + 1
        assert cl["natal_palace_name"] == palace_name
        assert set(cl["mutagen"]) == {"lu", "quan", "ke", "ji"}
        assert len(cl["mutagen_natal_links"]) == 4

    h_batch = _horoscope_for(BIRTH, TARGET)
    assert len(h_batch["decadal_list"]) == 12
    assert len(h_batch["yearly_list"]) == 10
    assert len(h_batch["monthly_list"]) == 12


def test_solar_month_windows_and_exact_context_consistency() -> None:
    yr_start, yr_end = solar_year_bounds(2024, "Asia/Shanghai")
    windows = solar_month_windows_for_bazi_year(2024, "Asia/Shanghai")
    assert len(windows) == 12
    assert [w["solar_month_ordinal"] for w in windows] == list(range(1, 13))
    assert windows[0]["start"] == yr_start
    assert windows[-1]["end"] - timedelta(microseconds=1) == yr_end
    for prev, nxt in zip(windows, windows[1:]):
        assert prev["end"] == nxt["start"]
        assert prev["end_term"] == nxt["start_term"]

    target_seed = build_ziwei_analysis_seed(
        analysis_year=2024, analysis_month=2, analysis_day=5, analysis_hour=12
    )
    ctx = resolve_exact_month_context(
        target_seed.input_datetime, target_seed.timezone, year_divide="lunar_new_year"
    )
    assert ctx == (2024, "丙", "寅", "立春", "惊蛰")
    assert resolve_exact_month_pillar(
        target_seed.input_datetime, target_seed.timezone, year_divide="lunar_new_year"
    ) == ("丙", "寅")


@pytest.mark.parametrize("year_divide", ["lunar_new_year", "lichun"])
def test_exact_horoscope_single_point_matches_monthly_list_across_cny_and_leap(
    year_divide: str,
) -> None:
    birth = dict(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=12,
        birth_minute=0,
        gender="male",
        birth_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    person = create_person_info(**birth)
    natal_seed = build_ziwei_person_seed(person)
    chart = build_ziwei_chart(
        natal_seed, person.gender or "unknown", year_divide=year_divide
    )

    def _run_exact(
        target_dict: dict[str, int],
        *,
        window_start: str | None = None,
        window_end: str | None = None,
    ):
        target_seed = build_ziwei_analysis_seed(
            analysis_year=target_dict["year"],
            analysis_month=target_dict["month"],
            analysis_day=target_dict["day"],
            analysis_hour=target_dict["hour"],
        )
        return build_ziwei_horoscope(
            birth_seed=natal_seed,
            chart=chart,
            gender="male",
            target_seed=target_seed,
            horoscope_divide="exact",
            window_start=window_start,
            window_end=window_end,
        )

    # 1. 2023-04-05 12:00 (leap lunar 2, post-Qingming 丙辰)
    h_qingming = _run_exact(dict(year=2023, month=4, day=5, hour=12))
    m_scope = h_qingming["scopes"]["monthly"]
    assert m_scope["flowing_star_basis"]["horoscope_divide"] == "exact"
    assert m_scope["flowing_star_basis"]["solar_year"] == 2023
    assert m_scope["flowing_star_basis"]["solar_month_ordinal"] == 3
    assert m_scope["flowing_star_basis"]["start_term"] == "清明"
    assert m_scope["flowing_star_basis"]["end_term"] == "立夏"
    assert len(h_qingming["monthly_list"]) == 12
    item_qm = h_qingming["monthly_list"][2]
    assert item_qm["solar_year"] == 2023
    assert item_qm["solar_month_ordinal"] == 3
    assert item_qm["month_ganzhi"] == "丙辰"
    assert item_qm["palace_name"] == m_scope["natal_palace_name"]
    assert item_qm["palace_branch"] == m_scope["branch"]
    assert item_qm["palace_ganzhi"] == m_scope["palace_ganzhi"]
    assert item_qm["mutagen"] == m_scope["mutagen"]

    h_qingming_win = _run_exact(
        dict(year=2023, month=4, day=6, hour=12),
        window_start="2023-04-06",
        window_end="2023-04-10",
    )
    assert len(h_qingming_win["monthly_list"]) == 1
    assert h_qingming_win["monthly_list"][0] == item_qm

    # 2. 2024-02-05 (post-Lichun, pre-CNY) vs 2024-02-15 (post-CNY): same solar 丙寅月
    h_pre_cny = _run_exact(dict(year=2024, month=2, day=5, hour=12))
    h_post_cny = _run_exact(dict(year=2024, month=2, day=15, hour=12))
    for key in ("branch", "natal_palace_name", "palace_ganzhi", "stem", "mutagen"):
        assert (
            h_pre_cny["scopes"]["monthly"][key] == h_post_cny["scopes"]["monthly"][key]
        )
    assert h_pre_cny["monthly_list"] == h_post_cny["monthly_list"]

    h_span_cny_win = _run_exact(
        dict(year=2024, month=2, day=5, hour=12),
        window_start="2024-02-05",
        window_end="2024-02-15",
    )
    assert len(h_span_cny_win["monthly_list"]) == 1
    yin_item = h_span_cny_win["monthly_list"][0]
    assert yin_item["solar_year"] == 2024
    assert yin_item["solar_month_ordinal"] == 1
    assert yin_item["month_ganzhi"] == "丙寅"
    assert (
        yin_item["palace_name"] == h_pre_cny["scopes"]["monthly"]["natal_palace_name"]
    )
    assert yin_item["palace_branch"] == h_pre_cny["scopes"]["monthly"]["branch"]
    assert yin_item["palace_ganzhi"] == h_pre_cny["scopes"]["monthly"]["palace_ganzhi"]
    assert yin_item["mutagen"] == h_pre_cny["scopes"]["monthly"]["mutagen"]


@pytest.mark.parametrize("year_divide", ["lunar_new_year", "lichun"])
def test_exact_monthly_list_respects_birth_between_cny_and_lichun(
    year_divide: str,
) -> None:
    # Born 1995-02-03: post-CNY (1995-01-31), pre-Lichun (1995-02-04) -> lunar 1995, solar 1994
    person = create_person_info(
        birth_year=1995,
        birth_month=2,
        birth_day=3,
        birth_hour=10,
        birth_minute=0,
        gender="male",
        birth_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    natal_seed = build_ziwei_person_seed(person)
    chart = build_ziwei_chart(natal_seed, "male", year_divide=year_divide)
    target_seed = build_ziwei_analysis_seed(
        analysis_year=1995, analysis_month=2, analysis_day=3, analysis_hour=12
    )
    h = build_ziwei_horoscope(
        birth_seed=natal_seed,
        chart=chart,
        gender="male",
        target_seed=target_seed,
        horoscope_divide="exact",
        window_start="1995-02-03",
        window_end="1995-02-03",
    )
    assert len(h["monthly_list"]) == 1
    row = h["monthly_list"][0]
    assert row["solar_year"] == 1994
    assert row["solar_month_ordinal"] == 12
    assert row["palace_branch"] == h["scopes"]["monthly"]["branch"]
    assert row["mutagen"] == h["scopes"]["monthly"]["mutagen"]


def test_lunar_window_upper_bound_intersection_and_coverage_truncation() -> None:
    # Born 2000-05-15 (lunar 2000): decade 96~105 spans 2095..2104 (>2100),
    # and window 2095-01-01..2100-12-31 pads we_yr=2101.
    birth_2000 = dict(
        birth_year=2000,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        gender="male",
    )
    h_long = _horoscope_for(
        birth_2000,
        dict(year=2100, month=6, day=15, hour=12),
        window_start="2095-01-01",
        window_end="2100-12-31",
    )
    assert [row["lunar_year"] for row in h_long["yearly_list"]] == list(
        range(2094, 2101)
    )
    assert any(row["end_year"] > 2100 for row in h_long["decadal_list"])
    cov = h_long["coverage"]
    assert cov["status"] == "partial"
    assert cov["supported_calendar_end"] == "2100-12-31"
    assert set(cov["truncated_sections"]) == {
        "decadal_list",
        "yearly_list",
        "monthly_list",
    }
    assert any(
        item["section"] == "decadal_list" and item["end_year"] > 2100
        for item in cov["unverified_bounds"]
    )

    # Full public ziwei_timing run also passes strict contract validation with coverage
    api_out = fatebridge.run(
        "ziwei_timing",
        **birth_2000,
        analysis_year=2100,
        analysis_month=6,
        analysis_day=15,
        analysis_hour=12,
        window_start="2095-01-01",
        window_end="2100-12-31",
    )
    assert "error" not in api_out, api_out
    assert api_out["coverage"]["status"] == "partial"
    assert "decadal_list" in api_out["coverage"]["truncated_sections"]

    # Late-2100 window also intersects monthly_list month 12 (starts 2100-12-31) cleanly.
    h_dec = _horoscope_for(
        birth_2000,
        dict(year=2100, month=12, day=31, hour=12),
        window_start="2100-12-01",
        window_end="2100-12-31",
    )
    assert [
        (row["lunar_year"], row["lunar_month"]) for row in h_dec["monthly_list"]
    ] == [
        (2100, 11),
        (2100, 12),
    ]
    assert "monthly_list" in h_dec["coverage"]["truncated_sections"]

    # Normal in-range query omits coverage.
    assert "coverage" not in _horoscope_for(BIRTH, TARGET)

    # Window exceeding 2100-12-31 still raises unsupported_calendar_date.
    with pytest.raises(ParameterError) as exc_info:
        _horoscope_for(
            birth_2000,
            dict(year=2100, month=6, day=15, hour=12),
            window_start="2095-01-01",
            window_end="2101-01-01",
        )
    assert exc_info.value.issues[0]["code"] == "unsupported_calendar_date"


def test_age_divide_birthday_supports_year_2100_and_clamps_to_supplement_end() -> None:
    # 1. Lunar birthday in mid-2100 (2000-07-15 -> lunar 2000-06-14)
    birth_mid = dict(
        birth_year=2000,
        birth_month=7,
        birth_day=15,
        birth_hour=10,
        gender="male",
    )
    h_mid = _horoscope_for(
        birth_mid,
        dict(year=2100, month=8, day=1, hour=12),
        age_divide="birthday",
        window_start="2100-01-01",
        window_end="2100-12-31",
    )
    assert [
        (row["lunar_year"], row["nominal_age"]) for row in h_mid["yearly_list"]
    ] == [(2099, 100), (2100, 100), (2100, 101)]
    assert h_mid["yearly_list"][1]["start"].startswith("2100-02-09")
    assert h_mid["yearly_list"][2]["end"].startswith("2100-12-31")
    assert any(row["end_year"] > 2100 for row in h_mid["decadal_list"])

    # 2. Lunar birthday in late lunar month 12 (2001-01-15 -> lunar 2000-12-21, after 2100-12-31)
    birth_late = dict(
        birth_year=2001,
        birth_month=1,
        birth_day=15,
        birth_hour=10,
        gender="male",
    )
    h_late = _horoscope_for(
        birth_late,
        dict(year=2100, month=12, day=1, hour=12),
        age_divide="birthday",
        window_start="2100-02-09",
        window_end="2100-12-31",
    )
    assert [
        (row["lunar_year"], row["nominal_age"]) for row in h_late["yearly_list"]
    ] == [(2100, 100)]
    assert h_late["decadal_list"]


def test_wave3_ziwei_soul_body_lichun_birthday_and_cny_lichun_sync() -> None:
    # 1. soul_star and body_star populated on unknown-hour birth chart
    unk = fatebridge.run(
        "ziwei_birth_chart",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_time_unknown=True,
        birth_place="北京",
        gender="male",
    )
    assert unk["candidates"][0]["soul_star"] is not None
    assert unk["candidates"][0]["body_star"] is not None

    # 2. Jan 1–Lichun birth (2000-01-20) under lichun+birthday produces continuous nominal ages 1, 2
    jan_birth = create_person_info(
        birth_year=2000,
        birth_month=1,
        birth_day=20,
        birth_hour=10,
        birth_minute=0,
        gender="male",
        birth_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    jan_seed = build_ziwei_person_seed(jan_birth)
    jan_chart = build_ziwei_chart(jan_seed, "male", year_divide="lichun")
    target_seed = build_ziwei_analysis_seed(
        analysis_year=2001, analysis_month=2, analysis_day=1, analysis_hour=12
    )
    h_jan = build_ziwei_horoscope(
        birth_seed=jan_seed,
        chart=jan_chart,
        gender="male",
        target_seed=target_seed,
        age_divide="birthday",
        window_start="2000-01-20",
        window_end="2001-02-01",
    )
    assert [(r["lunar_year"], r["nominal_age"]) for r in h_jan["yearly_list"]] == [
        (1999, 1),
        (2000, 1),
        (2000, 2),
    ]

    # 3. CNY–Lichun (2023-01-25: post-CNY 2023, pre-Lichun 2022) unwindowed vs windowed monthly_list sync + provenance
    t_cny = build_ziwei_analysis_seed(
        analysis_year=2023, analysis_month=1, analysis_day=25, analysis_hour=12
    )
    h_unwin = build_ziwei_horoscope(
        birth_seed=jan_seed,
        chart=jan_chart,
        gender="male",
        target_seed=t_cny,
    )
    assert h_unwin["annual_cycles"]["anchor_basis"] == "target_lichun_year_branch"
    assert (
        h_unwin["scopes"]["yearly"]["flowing_star_basis"]["branch_origin"]
        == "target_lichun_year_pillar"
    )
    h_win = build_ziwei_horoscope(
        birth_seed=jan_seed,
        chart=jan_chart,
        gender="male",
        target_seed=t_cny,
        window_start="2023-01-25",
        window_end="2023-01-25",
    )
    assert (
        h_win["monthly_list"][0]["palace_branch"]
        == h_unwin["scopes"]["monthly"]["branch"]
    )
    assert (
        h_unwin["monthly_list"][0]["palace_branch"]
        == h_unwin["scopes"]["monthly"]["branch"]
    )
