"""Regression tests for Guolao calculations (JiaZi, DeSha, Sidereal Mansions, Dongwei, LifeDegree, Shensha)."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from fatebridge.core.guolao.classical import (
    BRANCHES,
    STEMS,
    compute_all_33_gods,
)
from fatebridge.services.guolao import calculate_guolao_chart
from fatebridge.utils.data import get_nayin


def test_all_60_jiazi_nayin_changsheng_and_12_de_sha_and_shensha() -> None:
    expected_cs_by_elem = {"木": "亥", "火": "寅", "土": "申", "金": "巳", "水": "申"}
    expected_desha = {
        "子": "巳",
        "午": "巳",
        "卯": "巳",
        "酉": "巳",
        "丑": "丑",
        "未": "丑",
        "辰": "丑",
        "戌": "丑",
        "寅": "酉",
        "申": "酉",
        "巳": "酉",
        "亥": "酉",
    }
    for idx in range(60):
        stem, branch = STEMS[idx % 10], BRANCHES[idx % 12]
        gods = compute_all_33_gods(
            year_stem=stem,
            year_branch=branch,
            month_branch="寅",
            hour_branch="午",
            is_day=True,
            sun_branch="戌",
            moon_branch="辰",
        )
        elem = get_nayin(stem, branch)[-1]
        cs = expected_cs_by_elem[elem]
        cs_idx = BRANCHES.index(cs)
        assert gods["chang_sheng"] == cs
        assert gods["lin_guan"] == BRANCHES[(cs_idx + 3) % 12]
        assert gods["di_wang"] == BRANCHES[(cs_idx + 4) % 12]
        assert gods["de_sha"] == expected_desha[branch]
        assert isinstance(gods["kong_wang"], list) and len(gods["kong_wang"]) == 2
        # 甲子旬空戌亥, 甲戌旬空申酉, ...
        xun_start = (idx // 10) * 10
        assert gods["kong_wang"] == [
            BRANCHES[(xun_start + 10) % 12],
            BRANCHES[(xun_start + 11) % 12],
        ]

    # Month-branch tian_hao / di_hao never duplicate si_fu / da_hao across 12 months
    expected_tian_hao = {
        "寅": "子",
        "申": "子",
        "卯": "寅",
        "酉": "寅",
        "辰": "辰",
        "戌": "辰",
        "巳": "午",
        "亥": "午",
        "午": "申",
        "子": "申",
        "未": "戌",
        "丑": "戌",
    }
    expected_di_hao = {
        "寅": "酉",
        "申": "酉",
        "卯": "亥",
        "酉": "亥",
        "辰": "丑",
        "戌": "丑",
        "巳": "卯",
        "亥": "卯",
        "午": "巳",
        "子": "巳",
        "未": "未",
        "丑": "未",
    }
    for m_br in BRANCHES:
        gods = compute_all_33_gods(
            year_stem="甲",
            year_branch="子",
            month_branch=m_br,
            hour_branch="午",
            is_day=True,
            sun_branch="戌",
            moon_branch="辰",
        )
        assert gods["tian_hao"] == expected_tian_hao[m_br]
        assert gods["di_hao"] == expected_di_hao[m_br]


def test_sidereal_ecliptic_mansion_alignment_and_zi_shen_flag() -> None:
    payload = dict(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        birth_longitude=116.4074,
        birth_latitude=39.9042,
    )
    sid_ec = calculate_guolao_chart(
        **payload, zodiac_type="sidereal", mansion_frame="modern_ecliptic"
    )
    trop_ec = calculate_guolao_chart(
        **payload, zodiac_type="tropical", mansion_frame="modern_ecliptic"
    )
    jiao_sid = next(b for b in sid_ec["mansion_boundaries"] if b["su28"] == "角宿")
    jiao_trop = next(b for b in trop_ec["mansion_boundaries"] if b["su28"] == "角宿")
    # In Lahiri sidereal frame, Spica (角宿) sits near 180° (0° Libra), ~23.7° below tropical
    assert 179.9 < jiao_sid["longitude"] < 180.1
    assert (jiao_trop["longitude"] - jiao_sid["longitude"]) % 360.0 == pytest.approx(
        sid_ec["chart_profile"]["ayanamsa_degrees"], abs=1e-4
    )
    assert sid_ec["zi_shen_precession_inverted"] is True
    assert trop_ec["zi_shen_precession_inverted"] is True

    # Shoushi classical frame never inverts 觜/参
    shoushi = calculate_guolao_chart(
        **payload, zodiac_type="sidereal", mansion_frame="shoushi_ecliptic"
    )
    assert shoushi["zi_shen_precession_inverted"] is False
    # Sun mansion in sidereal modern_ecliptic matches Sun zodiac_longitude against sidereal boundaries
    sun_sid = next(b for b in sid_ec["bodies"] if b["id"] == "sun")
    assert sun_sid["mansion"]["longitude"] == pytest.approx(
        sun_sid["zodiac_longitude"], abs=1e-4
    )


def test_dongwei_fractional_birth_year_and_ascendant_life_degree() -> None:
    # Late-December birth: fractional year must be ~1990.99, not integer 1990.0
    dec_chart = calculate_guolao_chart(
        birth_year=1990,
        birth_month=12,
        birth_day=30,
        birth_hour=12,
        birth_minute=0,
        birth_timezone="UTC",
        birth_longitude=0.0,
        birth_latitude=51.5,
        use_true_solar_time=False,
        analysis_datetime=datetime(2026, 6, 1, tzinfo=timezone.utc),
    )
    first_period = dec_chart["dongwei_daxian"]["periods"][0]
    assert first_period["start_year"] > 1990.99

    # life_degree_method="ascendant" in sidereal must match angles.ascendant.longitude (no double ayanamsha subtraction)
    asc_sid = calculate_guolao_chart(
        birth_year=1990,
        birth_month=4,
        birth_day=6,
        birth_hour=9,
        birth_minute=33,
        birth_timezone="Asia/Shanghai",
        birth_longitude=116.4074,
        birth_latitude=39.9042,
        zodiac_type="sidereal",
        life_degree_method="ascendant",
    )
    assert asc_sid["life_palace"]["degree_status"] == "resolved_ascendant"
    assert asc_sid["life_palace"]["longitude"] == pytest.approx(
        asc_sid["angles"]["ascendant"]["longitude"], abs=1e-5
    )

    # Kong_wang appears in both corresponding functional palaces
    kw_branches = asc_sid["god_positions"]["branches"]["kong_wang"]
    assert len(kw_branches) == 2
    for br in kw_branches:
        palace = next(p for p in asc_sid["palaces"] if p["branch"] == br)
        assert "kong_wang" in palace["gods_in_palace"]


def test_guolao_leap_second_60_solar_clock_dongwei_and_timing() -> None:
    from pydantic import ValidationError

    from fatebridge.core.astro.birth import build_astro_birth_info
    from fatebridge.core.guolao import guolao, guolao_timing
    from fatebridge.core.requests.guolao import GuolaoChartRequest

    leap_payload = dict(
        birth_year=2016,
        birth_month=12,
        birth_day=31,
        birth_hour=23,
        birth_minute=59,
        birth_second=60,
        birth_timezone="UTC",
        birth_longitude=0.0,
        birth_latitude=51.5,
    )
    GuolaoChartRequest.model_validate(leap_payload)
    with pytest.raises(ValidationError):
        GuolaoChartRequest.model_validate(
            {**leap_payload, "birth_year": 2020, "birth_month": 5, "birth_day": 15}
        )

    # solar_datetime accounts for +1s when birth_second == 60
    birth_59 = build_astro_birth_info(
        **{**leap_payload, "birth_second": 59}, use_true_solar_time=True
    )
    birth_60 = build_astro_birth_info(**leap_payload, use_true_solar_time=True)
    assert birth_60.solar_datetime is not None and birth_59.solar_datetime is not None
    assert (
        birth_60.solar_datetime - birth_59.solar_datetime
    ).total_seconds() == pytest.approx(1.0, abs=1e-3)

    # Fractional birth year and Dongwei start_utc do not fall back to :59 carrier
    assert guolao.fractional_birth_year(birth_60) == pytest.approx(2017.0, abs=1e-9)
    chart = calculate_guolao_chart(
        **leap_payload,
        use_true_solar_time=False,
        analysis_datetime=datetime(2026, 6, 1, tzinfo=timezone.utc),
        month_basis="chinese_lunar_utc8",
    )
    assert ":60" in chart["person_info"]["birth_datetime"]
    assert ":60" in chart["life_palace"]["birth_clock"]
    assert (
        chart["dongwei_daxian"]["periods"][0]["start_utc"]
        == "2017-01-01T00:00:00+00:00"
    )

    # Timing rejects 1s before :60 (23:59:59Z)
    with pytest.raises(ValueError, match="不能早于"):
        guolao_timing.enrich_guolao_timing(
            chart,
            birth_60,
            datetime(2016, 12, 31, 23, 59, 59, tzinfo=timezone.utc),
        )


def test_wave3_guolao_seasonal_anchor_policy_boundary_and_out_of_range() -> None:
    from fatebridge.core.astro.birth import build_astro_birth_info
    from fatebridge.core.guolao import guolao, guolao_timing
    from fatebridge.core.guolao.classical import counting_anchor
    from fatebridge.utils.errors import ParameterError

    assert counting_anchor(270.0, "term_instants") == "辰"
    assert counting_anchor(270.0, "source_solar_days_winter_exclusive") == "卯"
    assert counting_anchor(300.0, "source_solar_days_winter_inclusive") == "辰"
    assert counting_anchor(300.0, "term_instants") == "卯"

    birth_1898 = build_astro_birth_info(
        birth_year=1898,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        birth_longitude=116.4,
        birth_latitude=39.9,
        use_true_solar_time=False,
    )
    c1898 = guolao.build_chart(birth_1898)
    with pytest.raises(ParameterError) as exc_info:
        guolao_timing.enrich_guolao_timing(
            c1898,
            birth_1898,
            datetime(2026, 6, 1, tzinfo=timezone.utc),
            month_basis="chinese_lunar_utc8",
        )
    assert exc_info.value.issues[0]["code"] == "out_of_supported_range"


def test_non_element_lord_explains_empty_relationship_table() -> None:
    import fatebridge

    chart = fatebridge.run(
        "guolao_chart",
        dict(
            birth_date="2000-02-29",
            birth_time="05:45:10",
            birth_timezone="Asia/Kathmandu",
            birth_longitude=85.32,
            birth_latitude=27.71,
            gender="female",
        ),
    )
    table = chart["en_yong_nan_chou"]
    assert table["life_degree_lord"] == "月"
    assert table["by_life_degree"] == {}
    assert "五行" in table["by_life_degree_unavailable_reason"]
