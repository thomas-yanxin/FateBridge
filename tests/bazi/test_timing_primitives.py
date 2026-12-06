"""Contract tests for BaZi timing primitives: Dayun/Xiaoyun hidden stems and timing shensha."""

from __future__ import annotations

from typing import Any

import pytest

from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.core.bazi.shensha import (
    GU_CHEN_TARGETS,
    GUA_SU_TARGETS,
    GUO_YIN_TARGETS,
    JIANG_XING_TARGETS,
    timing_shensha,
)
from fatebridge.services.bazi import calculate_bazi_birth
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.utils.birth_input import create_person_info
from fatebridge.utils.data import (
    BRANCH_HIDDEN_STEMS,
    EARTHLY_BRANCHES,
    HEAVENLY_STEMS,
    get_shishen,
)

SPECS = {spec.name: spec for spec in all_catalog()}


def _expected_hidden_stems(day_stem: str, branch: str) -> list[dict[str, str]]:
    return [
        {"stem": stem, "ten_god": get_shishen(day_stem, stem)}
        for stem in BRANCH_HIDDEN_STEMS[branch]
    ]


def _run_tool(
    tool_name: str,
    payload: dict[str, Any],
    *,
    include: list[str] | None = None,
) -> dict[str, Any]:
    spec = SPECS[tool_name]
    req = spec.request_model(**payload)
    canonical = execute_with_receipt(spec, req)
    return deliver_response(canonical, spec=spec, include=include, request=req)


def test_bazi_timing_and_luck_cycles_expose_dayun_hidden_stems() -> None:
    payload: dict[str, Any] = {
        "name": "测试者",
        "gender": "male",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_timezone": "Asia/Shanghai",
        "birth_place": "北京",
        "analysis_year": 2026,
        "analysis_month": 5,
        "analysis_day": 15,
    }

    timing_default = _run_tool("bazi_timing", payload)
    timing_full = _run_tool("bazi_timing", payload, include=["*"])
    luck_default = _run_tool("bazi_timing", {**payload, "scope": "luck_cycles"})
    luck_full = _run_tool(
        "bazi_timing", {**payload, "scope": "luck_cycles"}, include=["*"]
    )

    day_stem = timing_default["four_pillars"]["day"]["stem"]

    for out in (timing_default, timing_full, luck_default, luck_full):
        dayun = out["dayun"]
        assert dayun["status"] == "active"
        expected = _expected_hidden_stems(day_stem, dayun["branch"])
        assert dayun["hidden_stems"] == expected
        assert all(set(item) == {"stem", "ten_god"} for item in dayun["hidden_stems"])

    assert (
        timing_default["dayun"]["hidden_stems"] == luck_default["dayun"]["hidden_stems"]
    )
    assert set(timing_default["dayun"]["hidden_stems"][0]) == set(
        timing_default["liunian"]["hidden_stems"][0]
    )


def test_before_dayun_xiaoyun_exposes_hidden_stems() -> None:
    payload: dict[str, Any] = {
        "name": "幼童",
        "gender": "male",
        "birth_year": 2024,
        "birth_month": 6,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 0,
        "birth_timezone": "Asia/Shanghai",
        "birth_place": "北京",
        "analysis_year": 2025,
        "analysis_month": 6,
        "analysis_day": 15,
    }

    timing_out = _run_tool("bazi_timing", payload)
    luck_out = _run_tool("bazi_timing", {**payload, "scope": "luck_cycles"})

    day_stem = timing_out["four_pillars"]["day"]["stem"]
    for out in (timing_out, luck_out):
        dayun = out["dayun"]
        assert dayun["status"] == "before_dayun"
        xiaoyun = dayun["xiaoyun"]
        assert xiaoyun["hidden_stems"] == _expected_hidden_stems(
            day_stem, xiaoyun["branch"]
        )


def test_bazi_birth_chart_compact_dayun_omits_hidden_stems() -> None:
    person = create_person_info(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        gender="male",
        birth_timezone="Asia/Shanghai",
        birth_place="北京",
    )
    birth_out = calculate_bazi_birth(
        person, analysis_year=2026, analysis_month=5, analysis_day=15
    )
    compact_dayun = birth_out["timing_overview"]["dayun"]
    assert compact_dayun["status"] == "active"
    assert "hidden_stems" not in compact_dayun
    assert "natal_relations" not in compact_dayun
    assert "shensha" not in compact_dayun


def test_timing_shensha_jiangxing_guoyin_guchen_guasu_exact_anchors() -> None:
    # year_branch=寅 -> jiangxing=午, guchen=巳, guasu=丑
    # day_stem=甲 -> guoyin_noble=戌
    # day_branch=申 -> jiangxing=子
    pillars = {
        "year": ("庚", "寅"),
        "month": ("戊", "寅"),
        "day": ("甲", "申"),
        "hour": ("己", "巳"),
    }

    stars_wu = timing_shensha(pillars, "丙", "午")
    assert {"name": "jiangxing", "anchor": "year_branch"} in stars_wu
    assert {"name": "jiangxing", "anchor": "day_branch"} not in stars_wu

    stars_zi = timing_shensha(pillars, "甲", "子")
    assert {"name": "jiangxing", "anchor": "day_branch"} in stars_zi
    assert {"name": "jiangxing", "anchor": "year_branch"} not in stars_zi

    stars_xu = timing_shensha(pillars, "丙", "戌")
    assert {"name": "guoyin_noble", "anchor": "day_stem"} in stars_xu

    stars_si = timing_shensha(pillars, "乙", "巳")
    assert {"name": "guchen", "anchor": "year_branch"} in stars_si
    assert {"name": "guasu", "anchor": "year_branch"} not in stars_si

    stars_chou = timing_shensha(pillars, "丁", "丑")
    assert {"name": "guasu", "anchor": "year_branch"} in stars_chou
    assert {"name": "guchen", "anchor": "year_branch"} not in stars_chou

    # day_branch=申 (申酉戌 -> guchen=亥, guasu=未) must NOT trigger year-anchored guchen/guasu
    stars_hai = timing_shensha(pillars, "乙", "亥")
    assert all(s["name"] != "guchen" for s in stars_hai)
    stars_wei = timing_shensha(pillars, "丁", "未")
    assert all(s["name"] != "guasu" for s in stars_wei)

    # Dual jiangxing hit when year_branch and day_branch share the same three-harmony group
    same_group_pillars = {
        "year": ("庚", "寅"),
        "month": ("戊", "寅"),
        "day": ("甲", "戌"),
        "hour": ("己", "巳"),
    }
    dual_stars = timing_shensha(same_group_pillars, "丙", "午")
    assert {"name": "jiangxing", "anchor": "year_branch"} in dual_stars
    assert {"name": "jiangxing", "anchor": "day_branch"} in dual_stars


@pytest.mark.parametrize("day_stem", HEAVENLY_STEMS)
def test_timing_shensha_guoyin_matches_canonical_table(day_stem: str) -> None:
    day_branch = "子" if HEAVENLY_STEMS.index(day_stem) % 2 == 0 else "丑"
    pillars = {
        "year": ("甲", "子"),
        "month": ("丙", "寅"),
        "day": (day_stem, day_branch),
        "hour": ("戊", "辰"),
    }
    expected_branch = GUO_YIN_TARGETS[day_stem]
    matched_branches = [
        branch
        for branch in EARTHLY_BRANCHES
        if {"name": "guoyin_noble", "anchor": "day_stem"}
        in timing_shensha(pillars, "甲", branch)
    ]
    assert matched_branches == [expected_branch]


@pytest.mark.parametrize("year_branch", EARTHLY_BRANCHES)
def test_timing_shensha_year_branch_stars_match_canonical_tables(
    year_branch: str,
) -> None:
    year_stem = "甲" if EARTHLY_BRANCHES.index(year_branch) % 2 == 0 else "乙"
    pillars = {
        "year": (year_stem, year_branch),
        "month": ("丙", "寅"),
        "day": ("甲", "子"),
        "hour": ("戊", "辰"),
    }
    expected_jiangxing = next(
        target for group, target in JIANG_XING_TARGETS if year_branch in group
    )
    expected_guchen = GU_CHEN_TARGETS[year_branch]
    expected_guasu = GUA_SU_TARGETS[year_branch]

    for star_name, expected_branch in (
        ("jiangxing", expected_jiangxing),
        ("guchen", expected_guchen),
        ("guasu", expected_guasu),
    ):
        matched = [
            branch
            for branch in EARTHLY_BRANCHES
            if {"name": star_name, "anchor": "year_branch"}
            in timing_shensha(pillars, "甲", branch)
        ]
        assert matched == [expected_branch]


@pytest.mark.parametrize("day_branch", EARTHLY_BRANCHES)
def test_timing_shensha_day_branch_jiangxing_matches_canonical_table(
    day_branch: str,
) -> None:
    day_stem = "甲" if EARTHLY_BRANCHES.index(day_branch) % 2 == 0 else "乙"
    pillars = {
        "year": ("甲", "子"),
        "month": ("丙", "寅"),
        "day": (day_stem, day_branch),
        "hour": ("戊", "辰"),
    }
    expected_jiangxing = next(
        target for group, target in JIANG_XING_TARGETS if day_branch in group
    )
    matched = [
        branch
        for branch in EARTHLY_BRANCHES
        if {"name": "jiangxing", "anchor": "day_branch"}
        in timing_shensha(pillars, "甲", branch)
    ]
    assert matched == [expected_jiangxing]


def test_bazi_timing_and_luck_cycles_surface_new_timing_shensha_stars() -> None:
    # 1990-05-15 10:30 Beijing: year pillar 庚午 (year_branch=午 -> jiangxing=午, guchen=申, guasu=辰)
    # 2026 is 丙午 (liunian branch=午 -> year_branch jiangxing)
    # 2028 is 戊申 (liunian branch=申 -> year_branch guchen)
    # 2024 is 甲辰 (liunian branch=辰 -> year_branch guasu)
    base: dict[str, Any] = {
        "name": "测试者",
        "gender": "male",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_timezone": "Asia/Shanghai",
        "birth_place": "北京",
    }

    expected_by_year = {
        2026: {"name": "jiangxing", "anchor": "year_branch"},
        2028: {"name": "guchen", "anchor": "year_branch"},
        2024: {"name": "guasu", "anchor": "year_branch"},
    }
    for year, expected_star in expected_by_year.items():
        timing_out = _run_tool(
            "bazi_timing",
            {**base, "analysis_year": year, "analysis_month": 5, "analysis_day": 15},
            include=["layer_details"],
        )
        assert expected_star in timing_out["liunian"]["shensha"]
        for star in timing_out["dayun"]["shensha"] + timing_out["liunian"]["shensha"]:
            assert set(star) == {"name", "anchor"}

    # Verify dayun.shensha hits guchen (甲申 Dayun, branch=申 -> year_branch=午 guchen=申)
    # and matches between bazi_timing and scope=luck_cycles
    timing_2026 = _run_tool(
        "bazi_timing",
        {**base, "analysis_year": 2026, "analysis_month": 5, "analysis_day": 15},
        include=["layer_details"],
    )
    luck_2026 = _run_tool(
        "bazi_timing",
        {
            **base,
            "scope": "luck_cycles",
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
        },
        include=["layer_details"],
    )
    assert timing_2026["dayun"]["shensha"] == luck_2026["dayun"]["shensha"]
    assert timing_2026["dayun"]["branch"] == "申"
    assert {"name": "guchen", "anchor": "year_branch"} in luck_2026["dayun"]["shensha"]

    # Verify guoyin_noble surfaces on liunian.shensha for the chart's day_stem
    day_stem = timing_2026["four_pillars"]["day"]["stem"]
    guoyin_branch = GUO_YIN_TARGETS[day_stem]
    # 2024 is 甲辰 (branch index 4); compute year offset to guoyin_branch
    offset = (EARTHLY_BRANCHES.index(guoyin_branch) - EARTHLY_BRANCHES.index("辰")) % 12
    hit_out = _run_tool(
        "bazi_timing",
        {
            **base,
            "analysis_year": 2024 + offset,
            "analysis_month": 5,
            "analysis_day": 15,
        },
        include=["layer_details"],
    )
    assert {"name": "guoyin_noble", "anchor": "day_stem"} in hit_out["liunian"][
        "shensha"
    ]
