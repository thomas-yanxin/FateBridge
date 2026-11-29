"""Tier 1 E2E acceptance tests: Domain Contracts, Volumes & Range Scans (F4..F10)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .conftest import (
    ASTRO_NO_GENDER_PROFILE,
    CHINESE_BIRTH_PROFILE,
    COMPATIBILITY_PAIR_BASE,
    RELATIONSHIP_PAIR_BASE,
    WESTERN_BIRTH_PROFILE,
    assert_overlap_window,
    compact_json_bytes,
    contains_chinese,
    find_camel_case_keys,
    find_chinese_keys,
    find_non_snake_case_keys,
    sdk_discover,
    sdk_run,
    valid_example_input,
)

BAZI_TIMING_ARGS: dict[str, Any] = {
    **CHINESE_BIRTH_PROFILE,
    "analysis_year": 2026,
    "analysis_month": 10,
    "analysis_day": 12,
    "analysis_hour": 14,
    "analysis_minute": 0,
}

ZIWEI_TIMING_ARGS: dict[str, Any] = {
    **CHINESE_BIRTH_PROFILE,
    "analysis_year": 2026,
    "analysis_month": 10,
    "analysis_day": 12,
    "analysis_hour": 12,
}


def _collect_dicts(node: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(node, dict):
        found.append(node)
        for v in node.values():
            found.extend(_collect_dicts(v))
    elif isinstance(node, list):
        for item in node:
            found.extend(_collect_dicts(item))
    return found


def _assert_no_branch_relations(obj: Any, *, tool: str) -> None:
    for d in _collect_dicts(obj):
        assert (
            "branch_relations" not in d
        ), f"{tool} still uses deprecated 'branch_relations' key: {sorted(d.keys())}"


def _extract_palace_records(node: Any) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for d in _collect_dicts(node):
        if "palace_branch" in d or "palace_ganzhi" in d or "palace_name" in d:
            if "stars" in d or "stars_detail" in d:
                records.append(d)
    return records


def test_T1_F4_01_bazi_natal_envelope_unification() -> None:
    """T1-F4-01: All 11 BaZi natal/topic tools expose the unified canonical top-level envelope."""
    bazi_natal_tools = [
        "bazi_overview",
        "bazi_birth_chart",
        "bazi_career",
        "bazi_marriage",
        "bazi_wealth",
        "bazi_health",
        "bazi_children",
        "bazi_education",
        "bazi_personality",
        "bazi_relatives",
        "bazi_romance",
    ]
    core_keys = (
        "person_info",
        "four_pillars",
        "day_master",
        "element_distribution",
        "structure_profile",
    )
    full_keys = (*core_keys, "patterns", "calendar_context")

    for tool in bazi_natal_tools:
        def_out = sdk_run(tool, CHINESE_BIRTH_PROFILE)
        assert def_out.ok, f"{tool} default run failed: {def_out.payload}"
        assert (
            "bazi_birth" not in def_out.payload
        ), f"{tool} still wraps output in deprecated 'bazi_birth'"
        for key in core_keys:
            assert (
                key in def_out.payload
            ), f"{tool} default payload missing '{key}'; got {sorted(def_out.payload.keys())}"

        full_out = sdk_run(tool, CHINESE_BIRTH_PROFILE, include=["*"])
        assert full_out.ok, f"{tool} include=['*'] failed: {full_out.payload}"
        for key in full_keys:
            assert (
                key in full_out.payload
            ), f"{tool} full payload missing '{key}'; got {sorted(full_out.payload.keys())}"


def test_T1_F4_02_bazi_element_distribution_english_keys() -> None:
    """T1-F4-02: element_distribution across BaZi tools uses English keys wood/fire/earth/metal/water."""
    expected_elements = {"wood", "fire", "earth", "metal", "water"}
    for tool, args in [
        ("bazi_overview", CHINESE_BIRTH_PROFILE),
        ("bazi_birth_chart", CHINESE_BIRTH_PROFILE),
        ("bazi_career", CHINESE_BIRTH_PROFILE),
        ("bazi_yearly_timing", BAZI_TIMING_ARGS),
        ("bazi_monthly_timing", BAZI_TIMING_ARGS),
        ("bazi_timing", BAZI_TIMING_ARGS),
    ]:
        out = sdk_run(tool, args)
        assert out.ok, f"{tool} failed: {out.payload}"
        elem_dist = out.payload.get("element_distribution")
        if elem_dist is None and isinstance(out.payload.get("natal"), dict):
            elem_dist = out.payload["natal"].get("element_distribution")
        assert isinstance(
            elem_dist, dict
        ), f"{tool} missing element_distribution dict: {sorted(out.payload.keys())}"
        assert (
            set(elem_dist.keys()) == expected_elements
        ), f"{tool} element_distribution keys={set(elem_dist.keys())}, expected {expected_elements}"


def test_T1_F4_03_bazi_timing_natal_relations_unification() -> None:
    """T1-F4-03: All BaZi timing tools use 'natal_relations' (never 'branch_relations')."""
    calls = [
        ("bazi_yearly_timing", BAZI_TIMING_ARGS, "liunian"),
        ("bazi_monthly_timing", BAZI_TIMING_ARGS, "liuyue"),
        ("bazi_daily_timing", BAZI_TIMING_ARGS, "liuri"),
        ("bazi_hourly_timing", BAZI_TIMING_ARGS, "liushi"),
        ("bazi_timing", BAZI_TIMING_ARGS, "dayun"),
    ]
    for tool, args, period_key in calls:
        out = sdk_run(tool, args, include=["*"])
        assert out.ok, f"{tool} failed: {out.payload}"
        _assert_no_branch_relations(out.payload, tool=tool)
        period_obj = out.payload.get(period_key)
        assert isinstance(
            period_obj, dict
        ), f"{tool} missing {period_key} dict: {sorted(out.payload.keys())}"
        assert (
            "natal_relations" in period_obj
        ), f"{tool}.{period_key} missing 'natal_relations': {sorted(period_obj.keys())}"


def test_T1_F4_04_bazi_english_enums_and_no_chinese_keys() -> None:
    """T1-F4-04: bazi_yearly_timing and bazi_compatibility have zero Chinese keys and English enums."""
    yt_out = sdk_run("bazi_yearly_timing", BAZI_TIMING_ARGS, include=["*"])
    assert yt_out.ok, f"bazi_yearly_timing failed: {yt_out.payload}"
    bad_yt = find_chinese_keys(yt_out.payload)
    assert not bad_yt, f"bazi_yearly_timing Chinese dict keys: {bad_yt[:10]}"
    for d in _collect_dicts(yt_out.payload):
        for enum_field in ("change_type", "layer", "kind"):
            if enum_field in d and isinstance(d[enum_field], str):
                assert not contains_chinese(
                    d[enum_field]
                ), f"bazi_yearly_timing.{enum_field} contains Chinese: {d[enum_field]!r}"

    comp_out = sdk_run("bazi_compatibility", COMPATIBILITY_PAIR_BASE, include=["*"])
    assert comp_out.ok, f"bazi_compatibility failed: {comp_out.payload}"
    bad_comp = find_chinese_keys(comp_out.payload)
    assert not bad_comp, f"bazi_compatibility Chinese dict keys: {bad_comp[:10]}"
    for d in _collect_dicts(comp_out.payload):
        for enum_field in ("relationship_type", "kind", "change_type"):
            if enum_field in d and isinstance(d[enum_field], str):
                assert not contains_chinese(
                    d[enum_field]
                ), f"bazi_compatibility.{enum_field} contains Chinese: {d[enum_field]!r}"


def test_T1_F4_05_bazi_timing_summary_str_and_no_duplicate_coverage() -> None:
    """T1-F4-05: bazi_timing summary is str; bazi_birth_chart has no duplicated nested coverage."""
    bt_out = sdk_run("bazi_timing", BAZI_TIMING_ARGS)
    assert bt_out.ok, f"bazi_timing failed: {bt_out.payload}"
    assert isinstance(
        bt_out.payload.get("summary"), str
    ), f"bazi_timing.summary must be str, got {type(bt_out.payload.get('summary')).__name__}"

    bc_out = sdk_run("bazi_birth_chart", CHINESE_BIRTH_PROFILE, include=["*"])
    assert bc_out.ok, f"bazi_birth_chart failed: {bc_out.payload}"
    assert (
        "bazi_birth" not in bc_out.payload
    ), "bazi_birth_chart must not duplicate payload under bazi_birth wrapper"
    non_meta_dicts = [
        d
        for k, v in bc_out.payload.items()
        if k != "run_metadata"
        for d in _collect_dicts(v)
    ]
    coverage_count = sum(1 for d in non_meta_dicts if "coverage" in d) + (
        1 if "coverage" in bc_out.payload else 0
    )
    assert (
        coverage_count <= 1
    ), f"bazi_birth_chart has duplicated coverage ({coverage_count} occurrences)"


def test_T1_F5_01_bazi_monthly_timing_12_month_budget() -> None:
    """T1-F5-01: bazi_monthly_timing 12-month scan returns 12 entries and stays <= 18432 B."""
    out = sdk_run(
        "bazi_monthly_timing",
        {
            **CHINESE_BIRTH_PROFILE,
            "analysis_year": 2026,
            "analysis_month": 1,
            "scan_months": 12,
        },
    )
    assert out.ok, f"bazi_monthly_timing 12-month scan failed: {out.payload}"
    timeline = out.payload.get("monthly_timeline")
    assert (
        isinstance(timeline, list) and len(timeline) == 12
    ), f"Expected 12 entries in monthly_timeline, got {len(timeline) if isinstance(timeline, list) else timeline!r}"
    size_bytes = compact_json_bytes(out.payload)
    assert (
        size_bytes <= 18432
    ), f"bazi_monthly_timing 12-month scan is {size_bytes} B > 18432 B"


def test_T1_F5_02_bazi_monthly_timing_strips_repeated_bloat() -> None:
    """T1-F5-02: monthly_timeline[*] omits repeated element_effects and solar_term_window by default."""
    out = sdk_run(
        "bazi_monthly_timing",
        {
            **CHINESE_BIRTH_PROFILE,
            "analysis_year": 2026,
            "analysis_month": 1,
            "scan_months": 12,
        },
    )
    assert out.ok, f"bazi_monthly_timing failed: {out.payload}"
    timeline = out.payload.get("monthly_timeline")
    assert isinstance(timeline, list) and timeline
    for idx, entry in enumerate(timeline):
        assert isinstance(entry, dict)
        assert (
            "element_effects" not in entry
        ), f"monthly_timeline[{idx}] should omit repeated element_effects by default"
        assert (
            "solar_term_window" not in entry
        ), f"monthly_timeline[{idx}] should omit repeated solar_term_window by default"


def test_T1_F5_03_bazi_monthly_timing_dayun_liunian_interactions() -> None:
    """T1-F5-03: Each monthly_timeline[i] includes interactions with dayun and liunian."""
    out = sdk_run(
        "bazi_monthly_timing",
        {
            **CHINESE_BIRTH_PROFILE,
            "analysis_year": 2026,
            "analysis_month": 1,
            "scan_months": 12,
        },
    )
    assert out.ok, f"bazi_monthly_timing failed: {out.payload}"
    timeline = out.payload.get("monthly_timeline")
    assert isinstance(timeline, list) and len(timeline) == 12
    for idx, entry in enumerate(timeline):
        assert isinstance(entry, dict), f"monthly_timeline[{idx}] must be dict"
        interactions = entry.get("interactions")
        assert isinstance(
            interactions, dict
        ), f"monthly_timeline[{idx}] missing interactions dict: {sorted(entry.keys())}"
        assert (
            "dayun" in interactions and "liunian" in interactions
        ), f"monthly_timeline[{idx}].interactions must contain 'dayun' and 'liunian', got {sorted(interactions.keys())}"


def test_T1_F5_04_bazi_monthly_timing_shensha_and_natal_relations() -> None:
    """T1-F5-04: Each monthly_timeline[i] includes monthly shensha and natal_relations."""
    out = sdk_run(
        "bazi_monthly_timing",
        {
            **CHINESE_BIRTH_PROFILE,
            "analysis_year": 2026,
            "analysis_month": 1,
            "scan_months": 12,
        },
    )
    assert out.ok, f"bazi_monthly_timing failed: {out.payload}"
    timeline = out.payload.get("monthly_timeline")
    assert isinstance(timeline, list) and len(timeline) == 12
    for idx, entry in enumerate(timeline):
        assert isinstance(entry, dict), f"monthly_timeline[{idx}] must be dict"
        assert (
            "natal_relations" in entry
        ), f"monthly_timeline[{idx}] missing natal_relations"
        assert (
            "branch_relations" not in entry
        ), f"monthly_timeline[{idx}] still uses branch_relations"
        assert "shensha" in entry and isinstance(
            entry["shensha"], (list, dict)
        ), f"monthly_timeline[{idx}] missing shensha list/dict: {entry.get('shensha')!r}"
    assert any(
        len(entry.get("shensha") or []) > 0 for entry in timeline
    ), "Expected at least one month in 12-month scan to have non-empty shensha"


def test_T1_F5_05_bazi_hourly_timing_window_scan() -> None:
    """T1-F5-05: bazi_hourly_timing supports window_start/window_end returning bounded hourly_timeline."""
    out = sdk_run(
        "bazi_hourly_timing",
        {
            **CHINESE_BIRTH_PROFILE,
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 12,
            "analysis_hour": 0,
            "analysis_minute": 0,
            "window_start": "2026-10-12T00:00:00",
            "window_end": "2026-10-12T12:00:00",
        },
    )
    assert out.ok, f"bazi_hourly_timing window scan failed: {out.payload}"
    hourly = out.payload.get("hourly_timeline")
    assert (
        isinstance(hourly, list) and 1 <= len(hourly) <= 13
    ), f"Expected bounded hourly_timeline within 12h window, got {hourly!r}"
    for idx, entry in enumerate(hourly):
        assert isinstance(entry, dict)
        assert (
            "natal_relations" in entry
        ), f"hourly_timeline[{idx}] missing natal_relations"


def test_T1_F6_01_ziwei_horoscope_scopes_english_dict() -> None:
    """T1-F6-01: ziwei_horoscope.scopes is a dict keyed by English scope enums."""
    out = sdk_run("ziwei_timing", ZIWEI_TIMING_ARGS)
    assert out.ok, f"ziwei_timing failed: {out.payload}"
    horoscope = out.payload.get("ziwei_horoscope")
    assert isinstance(horoscope, dict), f"Missing ziwei_horoscope: {out.payload}"
    scopes = horoscope.get("scopes")
    assert (
        isinstance(scopes, dict) and scopes
    ), f"ziwei_horoscope.scopes must be non-empty dict, got {type(scopes).__name__}"
    allowed_scopes = {
        "decadal",
        "minor_limit",
        "yearly",
        "monthly",
        "daily",
        "hourly",
    }
    assert set(scopes.keys()).issubset(
        allowed_scopes
    ), f"Unexpected scope keys: {set(scopes.keys()) - allowed_scopes}"


def test_T1_F6_02_ziwei_unified_palace_schema() -> None:
    """T1-F6-02: ZiWei palace records use consistent palace_name, palace_branch, palace_ganzhi, stars, stars_detail."""
    chart_out = sdk_run("ziwei_birth_chart", CHINESE_BIRTH_PROFILE, include=["*"])
    assert chart_out.ok, f"ziwei_birth_chart failed: {chart_out.payload}"
    ziwei_birth = chart_out.payload.get("ziwei_birth")
    assert isinstance(ziwei_birth, dict), f"Missing ziwei_birth: {chart_out.payload}"

    stars_types: set[type] = set()
    palace_groups = [
        ("ziwei_birth.palaces", ziwei_birth.get("palaces")),
        (
            "ziwei_birth.reading_view.palaces",
            (ziwei_birth.get("reading_view") or {}).get("palaces"),
        ),
    ]
    for label, group in palace_groups:
        assert (
            isinstance(group, list) and len(group) == 12
        ), f"{label} expected 12 palace records, got {type(group).__name__}"
        for idx, rec in enumerate(group):
            assert isinstance(rec, dict)
            for req_key in (
                "palace_name",
                "palace_branch",
                "palace_ganzhi",
                "stars",
                "stars_detail",
            ):
                assert (
                    req_key in rec
                ), f"{label}[{idx}] missing '{req_key}': {sorted(rec.keys())}"
            stars_types.add(type(rec["stars"]))
            if rec["stars"]:
                assert all(
                    isinstance(s, str) for s in rec["stars"]
                ), f"{label}[{idx}].stars must be list[str], got {rec['stars'][:2]!r}"
            if rec["stars_detail"]:
                assert all(
                    isinstance(s, dict) for s in rec["stars_detail"]
                ), f"{label}[{idx}].stars_detail must be list[dict]"
    assert len(stars_types) <= 1, f"Conflicting stars types across ZiWei: {stars_types}"

    timing_out = sdk_run(
        "ziwei_timing",
        {
            **ZIWEI_TIMING_ARGS,
            "include_decadal_list": True,
            "include_yearly_list": True,
            "include_monthly_list": True,
        },
        include=["*"],
    )
    assert timing_out.ok, f"ziwei_timing failed: {timing_out.payload}"
    horoscope = timing_out.payload.get("ziwei_horoscope")
    assert isinstance(horoscope, dict), f"Missing ziwei_horoscope: {timing_out.payload}"
    for list_key in ("decadal_list", "yearly_list", "monthly_list"):
        rows = horoscope.get(list_key)
        assert (
            isinstance(rows, list) and rows
        ), f"ziwei_horoscope.{list_key} missing or empty"
        for idx, rec in enumerate(rows):
            assert isinstance(rec, dict)
            for req_key in ("palace_name", "palace_branch", "palace_ganzhi"):
                assert (
                    req_key in rec
                ), f"ziwei_horoscope.{list_key}[{idx}] missing '{req_key}': {sorted(rec.keys())}"


def test_T1_F6_03_ziwei_english_sihua_and_no_chinese_keys(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F6-03: ZiWei tools use English lu/quan/ke/ji for sihua/mutagen and zero Chinese dict keys."""
    rules_args = valid_example_input("ziwei_rules", full_catalog_specs["ziwei_rules"])
    for tool, args in [
        ("ziwei_birth_chart", CHINESE_BIRTH_PROFILE),
        ("ziwei_timing", ZIWEI_TIMING_ARGS),
        ("ziwei_rules", rules_args),
    ]:
        out = sdk_run(tool, args, include=["*"])
        assert out.ok, f"{tool} failed: {out.payload}"
        bad = find_chinese_keys(out.payload)
        assert not bad, f"{tool} contains Chinese dict keys: {bad[:10]}"
        for d in _collect_dicts(out.payload):
            for k in ("sihua", "mutagen"):
                val = d.get(k)
                if isinstance(val, dict) and val:
                    assert set(val.keys()).issubset(
                        {"lu", "quan", "ke", "ji"}
                    ), f"{tool}.{k} has non-English keys: {sorted(val.keys())}"


def test_T1_F6_04_ziwei_palace_map_dict_and_timing_budget() -> None:
    """T1-F6-04: ziwei_timing default <= 10240 B, omits birth_context, and palace_map is always dict."""
    out = sdk_run("ziwei_timing", ZIWEI_TIMING_ARGS)
    assert out.ok, f"ziwei_timing failed: {out.payload}"
    assert (
        "birth_context" not in out.payload
    ), "ziwei_timing default should omit birth_context"
    size_bytes = compact_json_bytes(out.payload)
    assert size_bytes <= 10240, f"ziwei_timing default is {size_bytes} B > 10240 B"

    infant_out = sdk_run(
        "ziwei_timing",
        {
            **CHINESE_BIRTH_PROFILE,
            "analysis_year": 1990,
            "analysis_month": 6,
            "analysis_day": 1,
            "analysis_hour": 12,
        },
    )
    assert infant_out.ok, f"ziwei_timing infant age failed: {infant_out.payload}"
    for d in _collect_dicts(infant_out.payload):
        if "palace_map" in d:
            assert isinstance(
                d["palace_map"], dict
            ), f"palace_map must be dict ({{}} when unavailable), got {type(d['palace_map']).__name__}: {d['palace_map']!r}"


def test_T1_F6_05_ziwei_timing_window_filter() -> None:
    """T1-F6-05: ziwei_timing supports window_start/window_end overlap filtering over lunar-year lists."""
    out = sdk_run(
        "ziwei_timing",
        {
            **ZIWEI_TIMING_ARGS,
            "include_yearly_list": True,
            "include_monthly_list": True,
            "window_start": "2026-01-01",
            "window_end": "2028-12-31",
        },
    )
    assert out.ok, f"ziwei_timing with window failed: {out.payload}"
    horoscope = out.payload.get("ziwei_horoscope")
    assert isinstance(
        horoscope, dict
    ), f"Expected ziwei_horoscope dict, got {type(horoscope).__name__}"
    yearly = horoscope.get("yearly_list")
    assert (
        isinstance(yearly, list) and len(yearly) > 0
    ), f"Expected non-empty yearly_list in ziwei_horoscope: {sorted(horoscope.keys())}"
    years_jan = []
    for item in yearly:
        assert isinstance(item, dict), f"yearly_list entry must be dict: {item!r}"
        year_val = item.get("year") if "year" in item else item.get("lunar_year")
        assert isinstance(
            year_val, int
        ), f"yearly_list item missing int year/lunar_year: {item}"
        years_jan.append(year_val)
    # Lunar year 2025 spans 2025-01-29..2026-02-16, which overlaps [2026-01-01, 2028-12-31].
    assert years_jan == [
        2025,
        2026,
        2027,
        2028,
    ], f"Expected lunar-year overlap [2025, 2026, 2027, 2028], got {years_jan}"

    out_mar = sdk_run(
        "ziwei_timing",
        {
            **ZIWEI_TIMING_ARGS,
            "include_yearly_list": True,
            "window_start": "2026-03-01",
            "window_end": "2028-12-31",
        },
    )
    assert (
        out_mar.ok
    ), f"ziwei_timing [2026-03-01, 2028-12-31] failed: {out_mar.payload}"
    years_mar = [
        item.get("year") if "year" in item else item.get("lunar_year")
        for item in (out_mar.payload.get("ziwei_horoscope") or {}).get(
            "yearly_list", []
        )
    ]
    assert years_mar == [
        2026,
        2027,
        2028,
    ], f"Expected [2026, 2027, 2028] after lunar 2025 ends, got {years_mar}"


def test_T1_F7_01_sanshi_english_snake_case_keys(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F7-01: SanShi tools have zero Chinese or non-snake_case dict keys with include=['*']."""
    tools = [
        "liuren_chart",
        "liuren_yearly_timing",
        "qimen",
        "taiyi",
        "jinkou",
        "sanshi_combined_chart",
    ]
    for tool in tools:
        args = valid_example_input(tool, full_catalog_specs[tool])
        out = sdk_run(tool, args, include=["*"])
        assert out.ok, f"{tool} failed: {out.payload}"
        bad = find_non_snake_case_keys(out.payload, allow_chart_codes=False)
        assert not bad, f"{tool} non-snake_case keys: {bad[:10]}"


def test_T1_F7_02_divination_camelcase_eliminated(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F7-02: combine_four_gua, canping, heluo, suzhan, interpret_astrology_dice have zero camelCase or Chinese keys."""
    tools = [
        "combine_four_gua",
        "canping",
        "heluo",
        "suzhan",
        "interpret_astrology_dice",
    ]
    for tool in tools:
        args = valid_example_input(tool, full_catalog_specs[tool])
        out = sdk_run(tool, args, include=["*"])
        assert out.ok, f"{tool} failed: {out.payload}"
        bad_camel = find_camel_case_keys(out.payload)
        assert not bad_camel, f"{tool} camelCase keys: {bad_camel[:10]}"
        bad_zh = find_chinese_keys(out.payload)
        assert not bad_zh, f"{tool} Chinese keys: {bad_zh[:10]}"


def test_T1_F7_03_gua_lookup_and_liuyao_english_keys(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F7-03: gua_lookup and liuyao have zero Chinese dict keys."""
    for tool in ["gua_lookup", "liuyao"]:
        args = valid_example_input(tool, full_catalog_specs[tool])
        out = sdk_run(tool, args, include=["*"])
        assert out.ok, f"{tool} failed: {out.payload}"
        bad = find_chinese_keys(out.payload)
        assert not bad, f"{tool} Chinese keys: {bad[:10]}"


def test_T1_F7_04_fengshui_english_keys_and_elements(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F7-04: fengshui_directions, fengshui_jinsuo, fengshui_assess use English snake_case keys and element enums."""
    for tool in ["fengshui_directions", "fengshui_jinsuo", "fengshui_assess"]:
        args = valid_example_input(tool, full_catalog_specs[tool])
        out = sdk_run(tool, args, include=["*"])
        assert out.ok, f"{tool} failed: {out.payload}"
        bad = find_non_snake_case_keys(out.payload, allow_chart_codes=False)
        assert not bad, f"{tool} non-snake_case keys: {bad[:10]}"
        for d in _collect_dicts(out.payload):
            if "element" in d and isinstance(d["element"], str):
                assert not contains_chinese(
                    d["element"]
                ), f"{tool}.element contains Chinese: {d['element']!r}"


def test_T1_F7_05_sanshi_divination_fengshui_window_filtering(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F7-05: canping, heluo, liuren_yearly_timing, fengshui_annual_stars support window_start/window_end."""
    w_start, w_end = "2026-01-01", "2028-12-31"
    for tool in ["canping", "heluo", "liuren_yearly_timing", "fengshui_annual_stars"]:
        args = {
            **valid_example_input(tool, full_catalog_specs[tool]),
            "window_start": w_start,
            "window_end": w_end,
        }
        out = sdk_run(tool, args, include=["*"])
        assert out.ok, f"{tool} rejected window_start/window_end: {out.payload}"
        year_values: list[int] = []
        dated_rows: list[Mapping[str, Any]] = []
        for d in _collect_dicts(out.payload):
            if ("start" in d or "start_date" in d) and ("end" in d or "end_date" in d):
                dated_rows.append(d)
                continue
            y_val = (
                d.get("year")
                if isinstance(d.get("year"), int)
                else (
                    d.get("year_label")
                    if isinstance(d.get("year_label"), int)
                    else d.get("effective_year")
                )
            )
            if isinstance(y_val, int) and (
                "ganzhi" in d
                or "pillar" in d
                or "age" in d
                or "gua" in d
                or "stars" in d
                or "center_star" in d
                or "annual_stars" in d
                or "palaces" in d
                or "time_context" in d
            ):
                year_values.append(y_val)
        assert (
            year_values or dated_rows
        ), f"{tool} returned no annual/dated window rows to verify: {sorted(out.payload.keys())}"
        if year_values:
            assert all(
                2026 <= y <= 2028 for y in year_values
            ), f"{tool} returned years outside [2026, 2028]: {year_values}"
        if dated_rows:
            assert_overlap_window(dated_rows, w_start, w_end, label=tool)


def test_T1_F8_01_western_aspects_key_unification() -> None:
    """T1-F8-01: Western astrology tools unify aspect records and purge deprecated keys."""
    tools_and_args: list[tuple[str, dict[str, Any]]] = [
        ("astrology_chart", WESTERN_BIRTH_PROFILE),
        ("thirteen_sector_chart", WESTERN_BIRTH_PROFILE),
        ("hellenistic_chart", WESTERN_BIRTH_PROFILE),
        (
            "transit_chart",
            {
                **WESTERN_BIRTH_PROFILE,
                "analysis_year": 2026,
                "analysis_month": 10,
                "analysis_day": 14,
                "analysis_hour": 12,
                "analysis_minute": 0,
            },
        ),
        (
            "solar_arc",
            {
                **WESTERN_BIRTH_PROFILE,
                "analysis_year": 2026,
                "analysis_month": 10,
                "analysis_day": 14,
                "analysis_hour": 12,
                "analysis_minute": 0,
            },
        ),
        (
            "chart_for_year",
            {
                **WESTERN_BIRTH_PROFILE,
                "analysis_year": 2026,
                "analysis_month": 10,
                "analysis_day": 14,
                "analysis_hour": 12,
                "analysis_minute": 0,
            },
        ),
    ]
    deprecated = {"planet_a", "planet_b", "idA", "idB", "delta"}
    for tool, args in tools_and_args:
        out = sdk_run(tool, args, include=["*"])
        assert out.ok, f"{tool} failed: {out.payload}"
        aspect_dicts = [
            d
            for d in _collect_dicts(out.payload)
            if "aspect" in d and ("orb" in d or "delta" in d)
        ]
        assert aspect_dicts, f"{tool} produced no aspect dicts to verify"
        for idx, asp in enumerate(aspect_dicts):
            overlap = deprecated.intersection(asp.keys())
            assert (
                not overlap
            ), f"{tool} aspect[{idx}] uses deprecated keys {sorted(overlap)}: {asp}"
            for req in ("source", "target", "aspect", "orb"):
                assert req in asp, f"{tool} aspect[{idx}] missing '{req}': {asp}"

    rel_out = sdk_run("relationship_chart", RELATIONSHIP_PAIR_BASE, include=["*"])
    assert rel_out.ok, f"relationship_chart failed: {rel_out.payload}"
    rel = rel_out.payload
    for d in _collect_dicts(rel):
        overlap = deprecated.intersection(d.keys())
        assert (
            not overlap
        ), f"relationship_chart uses deprecated keys {sorted(overlap)}: {d}"

    flat_groups = [
        ("synastry_aspects", rel.get("synastry_aspects")),
        ("in_to_out_antiscia", rel.get("in_to_out_antiscia")),
        ("out_to_in_antiscia", rel.get("out_to_in_antiscia")),
        (
            "relationship_profile.focus.focused_synastry_aspects",
            ((rel.get("relationship_profile") or {}).get("focus") or {}).get(
                "focused_synastry_aspects"
            ),
        ),
    ]
    for label, rows in flat_groups:
        assert isinstance(rows, list), f"relationship_chart.{label} must be list"
        for idx, item in enumerate(rows):
            assert set(item) == {
                "source",
                "target",
                "aspect",
                "orb",
            }, f"relationship_chart.{label}[{idx}] unexpected keys: {item}"
    assert rel["synastry_aspects"], "Expected non-empty synastry_aspects"

    for dir_key in ("in_to_out_aspects", "out_to_in_aspects"):
        groups = rel.get(dir_key)
        assert (
            isinstance(groups, list) and groups
        ), f"relationship_chart.{dir_key} missing or empty"
        for idx, grp in enumerate(groups):
            assert "id" in grp and isinstance(
                grp.get("objects"), list
            ), f"relationship_chart.{dir_key}[{idx}] missing id/objects: {grp}"
            for obj in grp["objects"]:
                assert set(obj) == {
                    "target",
                    "aspect",
                    "orb",
                }, f"relationship_chart.{dir_key}[{idx}].objects item unexpected keys: {obj}"

    for mid_key in ("in_to_out_midpoint", "out_to_in_midpoint"):
        mid_map = rel.get(mid_key)
        assert (
            isinstance(mid_map, dict) and mid_map
        ), f"relationship_chart.{mid_key} missing"
        for body, hits in mid_map.items():
            assert isinstance(hits, list)
            for hit in hits:
                assert set(hit) == {
                    "midpoint",
                    "aspect",
                    "orb",
                }, f"relationship_chart.{mid_key}[{body}] unexpected keys: {hit}"
                assert (
                    "id_a" in hit["midpoint"] and "id_b" in hit["midpoint"]
                ), f"relationship_chart.{mid_key}[{body}].midpoint missing id_a/id_b: {hit['midpoint']}"
                assert (
                    "idA" not in hit["midpoint"] and "idB" not in hit["midpoint"]
                ), f"relationship_chart.{mid_key}[{body}].midpoint has deprecated idA/idB: {hit['midpoint']}"


def test_T1_F8_02_outer_planet_dignity_empty_dict() -> None:
    """T1-F8-02: Uranus, Neptune, Pluto dignity in astrology_chart and thirteen_sector_chart is {} (never null)."""
    outer_names = {"Uranus", "Neptune", "Pluto"}
    for tool in ["astrology_chart", "thirteen_sector_chart"]:
        out = sdk_run(tool, WESTERN_BIRTH_PROFILE, include=["*"])
        assert out.ok, f"{tool} failed: {out.payload}"
        planets = out.payload.get("planets")
        assert isinstance(planets, list) and planets, f"{tool} missing planets list"
        matched = 0
        for body in planets:
            if not isinstance(body, dict):
                continue
            name = body.get("id") or body.get("name") or body.get("body")
            if name in outer_names:
                matched += 1
                assert "dignity" in body, f"{tool} {name} missing dignity key"
                assert body["dignity"] == {} and isinstance(
                    body["dignity"], dict
                ), f"{tool} {name} dignity must be {{}}, got {body['dignity']!r}"
        assert matched == 3, f"{tool} expected 3 outer planets, matched {matched}"


def test_T1_F8_03_zodiacal_releasing_canonical_boolean_flags() -> None:
    """T1-F8-03: zodiacal_releasing period flags use canonical is_* names without 'loosing' typo."""
    out = sdk_run(
        "zodiacal_releasing",
        {
            **WESTERN_BIRTH_PROFILE,
            "window_start": "2025-01-01",
            "window_end": "2030-01-01",
        },
        include=["*"],
    )
    assert out.ok, f"zodiacal_releasing failed: {out.payload}"
    expected_flags = {
        "is_loosening_of_bond",
        "is_post_loosening_of_bond",
        "is_culmination",
        "is_active",
        "is_peak_period",
    }
    period_dicts = [
        d
        for d in _collect_dicts(out.payload)
        if ("sign" in d and ("start" in d or "start_date" in d))
    ]
    assert period_dicts, "zodiacal_releasing returned no period dicts"
    for idx, period in enumerate(period_dicts):
        for bad_key in (
            "loosing_of_bond",
            "post_loosing_of_bond",
            "culmination",
            "active",
            "peak_period",
        ):
            assert (
                bad_key not in period
            ), f"zodiacal_releasing period[{idx}] uses deprecated flag '{bad_key}'"
        for flag in expected_flags:
            assert flag in period and isinstance(
                period[flag], bool
            ), f"zodiacal_releasing period[{idx}] missing boolean '{flag}': {sorted(period.keys())}"


def test_T1_F8_04_null_vs_empty_dict_and_list_normalization(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F8-04: horary_chart, astrology_chart, relationship_chart return {} / [] rather than null for empty containers."""
    horary_args = valid_example_input(
        "horary_chart", full_catalog_specs["horary_chart"]
    )
    for tool, args in [
        ("horary_chart", horary_args),
        ("astrology_chart", WESTERN_BIRTH_PROFILE),
        ("relationship_chart", RELATIONSHIP_PAIR_BASE),
    ]:
        out = sdk_run(tool, args)
        assert out.ok, f"{tool} failed: {out.payload}"
        checked_containers = 0
        for d in _collect_dicts(out.payload):
            for k in (
                "dignity",
                "palace_map",
                "aspects",
                "houses",
                "fixed_stars",
                "warnings",
            ):
                if k in d:
                    checked_containers += 1
                    assert (
                        d[k] is not None
                    ), f"{tool} returned None for structured field '{k}' instead of {{}} or []"
        assert (
            checked_containers > 0
        ), f"{tool} had no structured container fields checked"


def test_T1_F8_05_relationship_chart_canonical_english_mode_focus() -> None:
    """T1-F8-05: relationship_chart accepts canonical English relative_mode='influence' and relationship_focus='marriage'."""
    out = sdk_run(
        "relationship_chart",
        {
            **RELATIONSHIP_PAIR_BASE,
            "relative_mode": "influence",
            "relationship_focus": "marriage",
        },
    )
    assert (
        out.ok
    ), f"relationship_chart canonical relative_mode/relationship_focus failed: {out.payload}"
    profile = out.payload.get("relationship_profile") or {}
    assert isinstance(profile, dict)
    mode_val = (
        profile.get("relative_mode_normalized")
        or profile.get("relative_mode")
        or profile.get("mode")
    )
    assert (
        mode_val in {"influence", "synastry"} or "synastry_aspects" in out.payload
    ), f"Unexpected relationship_profile: {profile}"


def test_T1_F9_01_vedic_chart_default_summary_and_d1_only() -> None:
    """T1-F9-01: vedic_chart default delivery returns only D1 and summary does not claim D9/D10."""
    out = sdk_run("vedic_chart", ASTRO_NO_GENDER_PROFILE)
    assert out.ok, f"vedic_chart failed: {out.payload}"
    charts = (out.payload.get("vedic_chart") or {}).get("charts")
    assert isinstance(charts, dict), f"Missing vedic_chart.charts: {out.payload}"
    assert list(charts.keys()) == [
        "D1"
    ], f"Expected default vedic_chart.charts to contain only ['D1'], got {list(charts.keys())}"
    summary = out.payload.get("summary")
    assert isinstance(summary, str)
    assert (
        re.search(r"\bD1\b", summary, re.ASCII)
        and not re.search(r"\bD9\b", summary, re.ASCII)
        and not re.search(r"\bD10\b", summary, re.ASCII)
    ), f"Default vedic_chart summary must report only D1, got {summary!r}"


def test_T1_F9_02_vedic_chart_d9_d10_evidence_views() -> None:
    """T1-F9-02: vedic_chart brief exposes granular d9 and d10 evidence_views."""
    out = sdk_discover(tool="vedic_chart", detail="brief")
    assert out.ok, f"discover vedic_chart brief failed: {out.payload}"
    views = out.payload.get("evidence_views")
    assert isinstance(views, dict), f"Missing evidence_views: {out.payload}"
    for view_name, chart_code in [("d9", "D9"), ("d10", "D10")]:
        assert (
            view_name in views
        ), f"vedic_chart evidence_views missing '{view_name}'; got {sorted(views.keys())}"
        view_def = views[view_name]
        assert isinstance(view_def, dict)
        assert isinstance(view_def.get("purpose"), str) and view_def.get("purpose")
        fields = view_def.get("fields")
        assert (
            isinstance(fields, (str, list)) and fields
        ), f"evidence_views['{view_name}'].fields missing: {view_def!r}"
        if isinstance(fields, list):
            assert any(
                chart_code in str(f) for f in fields
            ), f"evidence_views['{view_name}'].fields should target {chart_code}, got {fields}"
        else:
            assert (
                chart_code in fields
            ), f"evidence_views['{view_name}'].fields should target {chart_code}, got {fields}"

    full_out = sdk_discover(tool="vedic_chart", detail="full")
    assert full_out.ok, f"discover vedic_chart full failed: {full_out.payload}"
    full_views = full_out.payload.get("evidence_views")
    assert isinstance(full_views, dict)
    for view_name, chart_code in [("d9", "D9"), ("d10", "D10")]:
        assert view_name in full_views and isinstance(full_views[view_name], dict)
        full_fields = full_views[view_name].get("fields")
        assert isinstance(full_fields, list) and any(
            chart_code in str(f) for f in full_fields
        ), f"full evidence_views['{view_name}'].fields should target {chart_code}, got {full_fields}"


def test_T1_F9_03_vedic_chart_targeted_d10_budget_and_truthfulness() -> None:
    """T1-F9-03: vedic_chart include=['d10'] stays <= 20480 B, delivers D1+D10 only, and updates summary."""
    out = sdk_run("vedic_chart", ASTRO_NO_GENDER_PROFILE, include=["d10"])
    assert out.ok, f"vedic_chart include=['d10'] failed: {out.payload}"
    size_bytes = compact_json_bytes(out.payload)
    assert size_bytes <= 20480, f"vedic_chart D10 payload is {size_bytes} B > 20480 B"
    charts = (out.payload.get("vedic_chart") or {}).get("charts")
    assert isinstance(charts, dict)
    assert set(charts.keys()) == {
        "D1",
        "D10",
    }, f"Expected charts == {{'D1', 'D10'}}, got {sorted(charts.keys())}"
    summary = out.payload.get("summary")
    assert isinstance(summary, str)
    assert (
        re.search(r"\bD1\b", summary, re.ASCII)
        and re.search(r"\bD10\b", summary, re.ASCII)
        and not re.search(r"\bD9\b", summary, re.ASCII)
    ), f"Targeted D10 summary must reflect D1 & D10 only: {summary!r}"


def test_T1_F9_04_guolao_chart_english_snake_case() -> None:
    """T1-F9-04: guolao_chart with include=['*'] has zero Chinese or non-snake_case dict keys."""
    out = sdk_run("guolao_chart", ASTRO_NO_GENDER_PROFILE, include=["*"])
    assert out.ok, f"guolao_chart failed: {out.payload}"
    bad = find_non_snake_case_keys(out.payload, allow_chart_codes=False)
    assert not bad, f"guolao_chart non-snake_case keys: {bad[:15]}"


def test_T1_F9_05_guolao_chart_hua_yao_list_never_null() -> None:
    """T1-F9-05: Every body in guolao.bodies has hua_yao as list ([] when empty, never None)."""
    out = sdk_run("guolao_chart", ASTRO_NO_GENDER_PROFILE)
    assert out.ok, f"guolao_chart failed: {out.payload}"
    bodies = (out.payload.get("guolao") or {}).get("bodies")
    assert (
        isinstance(bodies, list) and bodies
    ), f"Expected non-empty guolao.bodies list, got {bodies!r}"
    for idx, body in enumerate(bodies):
        assert isinstance(body, dict)
        assert "hua_yao" in body, f"guolao.bodies[{idx}] missing hua_yao"
        assert isinstance(
            body["hua_yao"], list
        ), f"guolao.bodies[{idx}].hua_yao must be list, got {body['hua_yao']!r}"


def test_T1_F10_01_transit_chart_range_scan_structure() -> None:
    """T1-F10-01: transit_chart 30-day range scan emits ingresses and exact_hits/aspect_events with peak timestamps."""
    out = sdk_run(
        "transit_chart",
        {
            **WESTERN_BIRTH_PROFILE,
            "window_start": "2026-06-01",
            "window_end": "2026-06-30",
        },
    )
    assert out.ok, f"transit_chart range scan failed: {out.payload}"
    tc = out.payload.get("transit_chart") or out.payload
    assert isinstance(tc, dict)
    ingresses = tc.get("ingresses")
    assert (
        isinstance(ingresses, list) and ingresses
    ), f"Expected non-empty ingresses in transit_chart range scan: {sorted(tc.keys())}"
    hits = tc.get("exact_hits") if "exact_hits" in tc else tc.get("aspect_events")
    assert (
        isinstance(hits, list) and hits
    ), f"Expected non-empty exact_hits or aspect_events in transit_chart range scan: {sorted(tc.keys())}"
    first_hit = hits[0]
    assert isinstance(first_hit, dict)
    for req in ("source", "target", "aspect"):
        assert req in first_hit, f"transit_chart hit missing '{req}': {first_hit}"
    assert any(
        k in first_hit for k in ("exact_at", "peak_at", "timestamp", "exact_time")
    ), f"transit_chart hit missing peak timestamp: {first_hit}"


def test_T1_F10_02_transit_chart_30_day_volume_budget() -> None:
    """T1-F10-02: transit_chart 30-day range scan stays <= 16384 B."""
    out = sdk_run(
        "transit_chart",
        {
            **WESTERN_BIRTH_PROFILE,
            "window_start": "2026-06-01",
            "window_end": "2026-06-30",
        },
    )
    assert out.ok, f"transit_chart range scan failed: {out.payload}"
    size_bytes = compact_json_bytes(out.payload)
    assert (
        size_bytes <= 16384
    ), f"transit_chart 30-day range scan is {size_bytes} B > 16384 B"


def test_T1_F10_03_zodiacal_releasing_window_budget_and_views() -> None:
    """T1-F10-03: zodiacal_releasing windowed query <= 16384 B, publishes views, and filters timelines."""
    disc_out = sdk_discover(tool="zodiacal_releasing", detail="brief")
    assert disc_out.ok
    views = disc_out.payload.get("evidence_views")
    assert (
        isinstance(views, dict) and views
    ), f"zodiacal_releasing must publish evidence_views in brief: {disc_out.payload}"

    w_start, w_end = "2025-01-01", "2030-12-31"
    out = sdk_run(
        "zodiacal_releasing",
        {
            **WESTERN_BIRTH_PROFILE,
            "window_start": w_start,
            "window_end": w_end,
        },
    )
    assert out.ok, f"zodiacal_releasing windowed query failed: {out.payload}"
    size_bytes = compact_json_bytes(out.payload)
    assert (
        size_bytes <= 16384
    ), f"zodiacal_releasing windowed query is {size_bytes} B > 16384 B"

    full_out = sdk_run(
        "zodiacal_releasing",
        {
            **WESTERN_BIRTH_PROFILE,
            "window_start": w_start,
            "window_end": w_end,
        },
        include=["*"],
    )
    assert full_out.ok, f"zodiacal_releasing include=['*'] failed: {full_out.payload}"
    zr = full_out.payload.get("zodiacal_releasing")
    assert isinstance(zr, dict), f"Missing zodiacal_releasing dict: {full_out.payload}"
    checked_timelines = 0
    for lot_val in zr.values():
        if isinstance(lot_val, dict):
            for k, v in lot_val.items():
                if k.endswith("_timeline") and isinstance(v, list) and v:
                    checked_timelines += 1
                    assert_overlap_window(v, w_start, w_end, label=k)
    assert (
        checked_timelines > 0
    ), "Expected at least one non-empty *_timeline in zodiacal_releasing"


def test_T1_F10_04_vimshottari_dasha_depth_3_pratyantardashas() -> None:
    """T1-F10-04: vimshottari_dasha with dasha_depth=3 materializes pratyantardashas bounded by window."""
    w_start, w_end = "2025-01-01", "2028-12-31"
    out = sdk_run(
        "vimshottari_dasha",
        {
            **ASTRO_NO_GENDER_PROFILE,
            "dasha_depth": 3,
            "window_start": w_start,
            "window_end": w_end,
        },
    )
    assert out.ok, f"vimshottari_dasha dasha_depth=3 failed: {out.payload}"
    timeline = (out.payload.get("vimshottari") or {}).get("timeline")
    assert (
        isinstance(timeline, list) and timeline
    ), f"Expected non-empty vimshottari.timeline: {out.payload}"
    assert_overlap_window(timeline, w_start, w_end, label="mahadasha")
    antardashas = [
        ad
        for md in timeline
        if isinstance(md, dict) and isinstance(md.get("antardashas"), list)
        for ad in md["antardashas"]
    ]
    assert (
        antardashas
    ), "Expected antardashas materialized inside timeline for dasha_depth=3"
    assert_overlap_window(antardashas, w_start, w_end, label="antardasha")
    pratyantardashas = [
        pd
        for ad in antardashas
        if isinstance(ad, dict) and isinstance(ad.get("pratyantardashas"), list)
        for pd in ad["pratyantardashas"]
    ]
    assert (
        pratyantardashas
    ), "Expected pratyantardashas materialized inside antardashas when dasha_depth=3"
    assert_overlap_window(pratyantardashas, w_start, w_end, label="pratyantardasha")


def test_T1_F10_05_other_western_timing_lifespan_windows() -> None:
    """T1-F10-05: firdaria, decennials, primary_directions, lunar_phase_progressions, age_point support windows."""
    w_start, w_end = "2025-01-01", "2030-12-31"
    timed_tools = [
        "firdaria",
        "decennials",
        "primary_directions",
        "lunar_phase_progressions",
        "age_point",
    ]
    for tool in timed_tools:
        out = sdk_run(
            tool,
            {
                **WESTERN_BIRTH_PROFILE,
                "window_start": w_start,
                "window_end": w_end,
            },
            include=["*"],
        )
        assert out.ok, f"{tool} rejected window_start/window_end: {out.payload}"
        if tool in {"firdaria", "decennials"}:
            timeline = (out.payload.get(tool) or {}).get("timeline")
            assert (
                isinstance(timeline, list) and len(timeline) > 0
            ), f"{tool}.timeline empty or missing: {out.payload}"
            assert_overlap_window(timeline, w_start, w_end, label=f"{tool}.timeline")
        elif tool == "primary_directions":
            timeline = (out.payload.get("primary_directions") or {}).get("timeline")
            assert (
                isinstance(timeline, list) and len(timeline) > 0
            ), f"primary_directions.timeline empty or missing: {out.payload}"
            dated = [
                row
                for row in timeline
                if isinstance(row, dict)
                and ("start" in row or "start_date" in row)
                and ("end" in row or "end_date" in row)
            ]
            if dated:
                assert_overlap_window(
                    dated, w_start, w_end, label="primary_directions.timeline"
                )
            else:
                for idx, row in enumerate(timeline):
                    assert isinstance(row, dict)
                    ts = (
                        row.get("event_datetime")
                        or row.get("date")
                        or row.get("timestamp")
                    )
                    assert (
                        isinstance(ts, str) and w_start <= ts[:10] <= w_end
                    ), f"primary_directions.timeline[{idx}] timestamp {ts!r} outside [{w_start}, {w_end}]"
        elif tool == "lunar_phase_progressions":
            ingresses = (out.payload.get("lunar_phase_progressions") or {}).get(
                "phase_ingresses"
            )
            assert (
                isinstance(ingresses, list) and len(ingresses) > 0
            ), f"lunar_phase_progressions.phase_ingresses empty or missing: {out.payload}"
            dated = [
                row
                for row in ingresses
                if isinstance(row, dict)
                and ("start" in row or "start_date" in row)
                and ("end" in row or "end_date" in row)
            ]
            if dated:
                assert_overlap_window(
                    dated, w_start, w_end, label="lunar_phase_progressions"
                )
            else:
                for idx, row in enumerate(ingresses):
                    assert isinstance(row, dict)
                    ev_ts = (
                        row.get("event_datetime")
                        or row.get("event_date")
                        or row.get("date")
                    )
                    if isinstance(ev_ts, str):
                        assert (
                            w_start <= ev_ts[:10] <= w_end
                        ), f"lunar_phase_progressions[{idx}] date {ev_ts!r} outside [{w_start}, {w_end}]"
                    else:
                        age_val = row.get("ingress_age_years")
                        assert isinstance(age_val, (int, float)) and (
                            34.0 <= float(age_val) <= 41.0
                        ), f"lunar_phase_progressions[{idx}] age {age_val!r} outside 2025-2030 window [34.0, 41.0]"
        elif tool == "age_point":
            points = (out.payload.get("age_point") or {}).get("points")
            assert (
                isinstance(points, list) and len(points) > 0
            ), f"age_point.points empty or missing: {out.payload}"
            dated = [
                row
                for row in points
                if isinstance(row, dict)
                and ("start" in row or "start_date" in row)
                and ("end" in row or "end_date" in row)
            ]
            if dated:
                assert_overlap_window(dated, w_start, w_end, label="age_point.points")
            else:
                for idx, row in enumerate(points):
                    assert isinstance(row, dict)
                    if isinstance(row.get("year"), int):
                        assert (
                            2025 <= row["year"] <= 2030
                        ), f"age_point.points[{idx}] year {row['year']} outside [2025, 2030]"
                    elif isinstance(row.get("date") or row.get("event_date"), str):
                        d_str = str(row.get("date") or row.get("event_date"))
                        assert (
                            w_start <= d_str[:10] <= w_end
                        ), f"age_point.points[{idx}] date {d_str!r} outside [{w_start}, {w_end}]"
                    else:
                        age_val = row.get("age")
                        assert isinstance(age_val, (int, float)) and (
                            34 <= float(age_val) <= 41
                        ), f"age_point.points[{idx}] age {age_val!r} outside 2025-2030 window [34, 41]"
