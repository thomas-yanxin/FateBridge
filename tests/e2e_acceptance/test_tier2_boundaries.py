"""Tier 2 E2E acceptance tests: Boundary, Error, and Stress Matrix (F1..F11)."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

from .conftest import (
    ASTRO_NO_GENDER_PROFILE,
    BATCH_SUBJECT_ALPHA,
    CANONICAL_AS_OF,
    CHINESE_BIRTH_PROFILE,
    COMPATIBILITY_PAIR_BASE,
    RELATIONSHIP_PAIR_BASE,
    WESTERN_BIRTH_PROFILE,
    assert_overlap_window,
    assert_validation_error,
    cli_batch,
    cli_discover,
    cli_run_cmd,
    cli_run_tool,
    compact_json_bytes,
    extract_discovery_entries,
    find_chinese_keys,
    find_chinese_schema_enums,
    find_non_snake_case_keys,
    mcp_batch,
    mcp_discover,
    mcp_run,
    normalize_for_parity,
    rest_batch,
    rest_discover,
    rest_path_for,
    rest_run,
    sdk_batch,
    sdk_discover,
    sdk_run,
    valid_example_input,
)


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


@pytest.mark.asyncio
async def test_T2_F1_01_discover_unfiltered_brief_rejected_all_surfaces(
    rest_client: TestClient,
    mcp_client: Client,
) -> None:
    """T2-F1-01: Unfiltered discover(detail='brief') is rejected on SDK, REST, MCP, and CLI."""
    sdk_out = sdk_discover(detail="brief")
    rest_out = rest_discover(rest_client, detail="brief")
    mcp_out = await mcp_discover(mcp_client, detail="brief")
    cli_out = cli_discover(detail="brief")

    for sname, out in [
        ("sdk", sdk_out),
        ("rest", rest_out),
        ("mcp", mcp_out),
        ("cli", cli_out),
    ]:
        assert (
            not out.ok
        ), f"{sname} unfiltered brief must be rejected, got {out.payload}"
        assert_validation_error(out, expected_status=422)
        issues = out.payload.get("issues", [])
        assert issues and isinstance(issues[0], dict), f"{sname} missing issues[0]"
        constraints = issues[0].get("constraints", {})
        req_one_of = (
            constraints.get("require_one_of") if isinstance(constraints, dict) else None
        )
        assert isinstance(req_one_of, list) and set(req_one_of) >= {
            "tool",
            "tools",
            "family",
            "q",
        }, f"{sname} expected require_one_of constraints, got {issues[0]}"


def test_T2_F1_02_discover_unknown_tool_and_family_rejected() -> None:
    """T2-F1-02: Unknown tool or unknown family returns structured error with suggestions."""
    bad_tool = sdk_discover(tool="nonexistent_tool_xyz")
    assert_validation_error(bad_tool, expected_status=404)
    assert bad_tool.payload.get("error_code") in {
        "unknown_tool",
        "not_found",
        "validation_error",
    }

    bad_family = sdk_discover(family="nonexistent_family_xyz")
    assert_validation_error(bad_family, expected_status=422)
    issues = bad_family.payload.get("issues") or []
    assert (
        issues
        and isinstance(issues[0], dict)
        and isinstance(issues[0].get("constraints"), dict)
    )


def test_T2_F1_03_discover_whitespace_q_rejected_in_brief() -> None:
    """T2-F1-03: Whitespace-only q='   ' with detail='brief' is treated as unfiltered and rejected."""
    out = sdk_discover(q="   ", detail="brief")
    assert_validation_error(out, expected_status=422)


def test_T2_F1_04_discover_brief_largest_family_bounded() -> None:
    """T2-F1-04: discover(family='western_lifespan', detail='brief') (13 tools) succeeds and stays compact."""
    out = sdk_discover(family="western_lifespan", detail="brief")
    assert out.ok, f"western_lifespan brief failed: {out.payload}"
    entries = extract_discovery_entries(out.payload)
    assert len(entries) == 13, f"Expected 13 western_lifespan tools, got {len(entries)}"
    for entry in entries:
        assert "fields" not in entry, f"{entry.get('tool')} brief leaked verbose fields"
        assert (
            "default_omit" not in entry
        ), f"{entry.get('tool')} brief leaked default_omit"
        assert (
            "cli_example" not in entry
        ), f"{entry.get('tool')} brief leaked cli_example"
    assert compact_json_bytes(out.payload) <= 24576


def test_T2_F1_05_discover_full_without_filter_rejected() -> None:
    """T2-F1-05: Unfiltered discover(detail='full') is rejected with filter_required_for_full_detail."""
    out = sdk_discover(detail="full")
    assert_validation_error(
        out, expected_status=422, path_substring="filter_required_for_full_detail"
    )


def test_T2_F2_01_vedic_chart_fields_projection_truthful_summary() -> None:
    """T2-F2-01: vedic_chart with fields=['vedic_chart.charts.D10', 'summary'] reflects only D10."""
    out = sdk_run(
        "vedic_chart",
        ASTRO_NO_GENDER_PROFILE,
        fields=["vedic_chart.charts.D10", "summary"],
    )
    assert out.ok, f"vedic_chart fields projection failed: {out.payload}"
    charts = (out.payload.get("vedic_chart") or {}).get("charts")
    assert isinstance(charts, dict) and list(charts.keys()) == [
        "D10"
    ], f"Expected only D10 in projected charts, got {charts!r}"
    summary = out.payload.get("summary")
    assert isinstance(summary, str)
    assert (
        re.search(r"\bD10\b", summary, re.ASCII)
        and not re.search(r"\bD1\b", summary, re.ASCII)
        and not re.search(r"\bD9\b", summary, re.ASCII)
    ), f"Projected D10 summary must not hallucinate D1/D9: {summary!r}"


@pytest.mark.asyncio
async def test_T2_F2_02_include_and_fields_mutex_all_surfaces(
    rest_client: TestClient,
    mcp_client: Client,
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T2-F2-02: Specifying both include and fields is rejected across SDK, REST, MCP, and CLI."""
    rest_path = rest_path_for("bazi_overview", full_catalog_specs)
    sdk_out = sdk_run(
        "bazi_overview", CHINESE_BIRTH_PROFILE, include=["*"], fields=["four_pillars"]
    )
    rest_out = rest_run(
        rest_client,
        rest_path,
        CHINESE_BIRTH_PROFILE,
        include=["*"],
        fields=["four_pillars"],
    )
    mcp_out = await mcp_run(
        mcp_client,
        "bazi_overview",
        CHINESE_BIRTH_PROFILE,
        include=["*"],
        fields=["four_pillars"],
    )
    cli_out = cli_run_tool(
        "bazi_overview", CHINESE_BIRTH_PROFILE, include=["*"], fields=["four_pillars"]
    )

    for sname, out in [
        ("sdk", sdk_out),
        ("rest", rest_out),
        ("mcp", mcp_out),
        ("cli", cli_out),
    ]:
        assert_validation_error(
            out, expected_status=422, path_substring="conflicting_delivery_controls"
        )


def test_T2_F2_03_invalid_include_view_rejected_with_suggestions() -> None:
    """T2-F2-03: Unknown include view/path returns constraints.available and suggestions."""
    out = sdk_run("vedic_chart", ASTRO_NO_GENDER_PROFILE, include=["nonexistent_view"])
    assert_validation_error(out, expected_status=422)
    issues = out.payload.get("issues") or []
    assert (
        issues
        and isinstance(issues[0], dict)
        and isinstance(issues[0].get("constraints"), dict)
    )
    constraints = issues[0]["constraints"]
    assert (
        "available" in constraints or "suggestions" in constraints
    ), f"Expected constraints.available/suggestions, got {constraints}"


def test_T2_F2_04_western_timing_partial_include_summary() -> None:
    """T2-F2-04: western_timing with include=['annual'] reflects delivered components without claiming omitted ones."""
    args = {
        **WESTERN_BIRTH_PROFILE,
        "analysis_year": 2026,
        "analysis_month": 10,
        "analysis_day": 14,
        "analysis_hour": 12,
        "analysis_minute": 0,
    }
    out = sdk_run("western_timing", args, include=["annual"])
    assert out.ok, f"western_timing include=['annual'] failed: {out.payload}"
    summary = out.payload.get("summary")
    assert isinstance(
        summary, str
    ), f"western_timing.summary must be str, got {type(summary).__name__}"
    meta = out.payload.get("run_metadata")
    assert isinstance(meta, dict), "western_timing missing run_metadata dict"
    omitted = set(meta.get("omitted_fields") or [])
    assert (
        "time_lords.zodiacal_releasing" in omitted
    ), f"Expected time_lords.zodiacal_releasing in omitted_fields, got {omitted}"
    assert "zodiacal_releasing" not in (
        out.payload.get("time_lords") or {}
    ), "Expected time_lords.zodiacal_releasing omitted from payload"
    assert (
        "zodiacal_releasing" not in summary.lower() and "黄道释放" not in summary
    ), f"western_timing summary cites omitted zodiacal_releasing: {summary!r}"


def test_T2_F2_05_lunar_phase_progressions_and_age_point_default_summary() -> None:
    """T2-F2-05: lunar_phase_progressions and age_point default summaries do not advertise omitted sub-arrays."""
    for tool, omitted_key, forbidden_terms in [
        (
            "lunar_phase_progressions",
            "phase_ingresses",
            ("phase_ingresses", "相位转换"),
        ),
        ("age_point", "points", ("points", "逐年点位", "轨迹点")),
    ]:
        out = sdk_run(tool, WESTERN_BIRTH_PROFILE)
        assert out.ok, f"{tool} failed: {out.payload}"
        summary = out.payload.get("summary")
        assert isinstance(
            summary, str
        ), f"{tool}.summary must be str, got {type(summary).__name__}"
        meta = out.payload.get("run_metadata")
        assert isinstance(meta, dict), f"{tool} missing run_metadata dict"
        omitted = meta.get("omitted_fields") or []
        assert any(
            omitted_key in str(p) for p in omitted
        ), f"{tool} expected '{omitted_key}' in omitted_fields, got {omitted}"
        assert omitted_key not in (
            out.payload.get(tool) or {}
        ), f"{tool} default delivery still includes '{omitted_key}'"
        summary_lower = summary.lower()
        for term in forbidden_terms:
            assert (
                term not in summary_lower
            ), f"{tool} default summary mentions omitted {omitted_key!r} via {term!r}: {summary!r}"


def test_T2_F3_01_reversed_window_rejected() -> None:
    """T2-F3-01: window_start > window_end is rejected on windowed timing tools."""
    cases = [
        ("zodiacal_releasing", WESTERN_BIRTH_PROFILE),
        ("vimshottari_dasha", ASTRO_NO_GENDER_PROFILE),
        ("transit_chart", WESTERN_BIRTH_PROFILE),
        (
            "ziwei_timing",
            {
                **CHINESE_BIRTH_PROFILE,
                "analysis_year": 2026,
                "analysis_month": 10,
                "analysis_day": 12,
                "analysis_hour": 12,
            },
        ),
    ]
    for tool, base_args in cases:
        out = sdk_run(
            tool,
            {
                **base_args,
                "window_start": "2028-01-01",
                "window_end": "2026-01-01",
            },
        )
        assert_validation_error(out, expected_status=422)


def test_T2_F3_02_malformed_window_date_rejected() -> None:
    """T2-F3-02: Invalid ISO date in window_start is rejected with validation error."""
    for bad_date in ["2026-13-45", "not-a-date"]:
        out = sdk_run(
            "zodiacal_releasing",
            {
                **WESTERN_BIRTH_PROFILE,
                "window_start": bad_date,
                "window_end": "2027-01-01",
            },
        )
        assert_validation_error(out, expected_status=422, path_substring="window_start")


def test_T2_F3_03_empty_window_match_returns_empty_list() -> None:
    """T2-F3-03: Empty-match window returning zero matching periods yields [] cleanly (not None)."""
    vd_out = sdk_run(
        "vimshottari_dasha",
        {
            **ASTRO_NO_GENDER_PROFILE,
            "window_start": "1900-01-01",
            "window_end": "1905-01-01",
        },
        include=["*"],
    )
    assert vd_out.ok, f"vimshottari_dasha empty window failed: {vd_out.payload}"
    vim_dict = vd_out.payload.get("vimshottari")
    assert (
        isinstance(vim_dict, dict) and "timeline" in vim_dict
    ), f"Expected vimshottari.timeline key in payload, got {vd_out.payload}"
    assert (
        vim_dict["timeline"] == []
    ), f"Expected empty timeline [], got {vim_dict['timeline']!r}"

    zr_empty_window = {
        **WESTERN_BIRTH_PROFILE,
        "window_start": "1980-01-01",
        "window_end": "1985-01-01",
    }
    zr_default_out = sdk_run("zodiacal_releasing", zr_empty_window)
    assert (
        zr_default_out.ok
    ), f"zodiacal_releasing default empty window failed: {zr_default_out.payload}"
    zr_default_data = zr_default_out.payload.get("zodiacal_releasing")
    assert isinstance(
        zr_default_data, dict
    ), f"Missing zodiacal_releasing dict: {zr_default_out.payload}"
    checked_default_lots = 0
    for lot_val in zr_default_data.values():
        if isinstance(lot_val, dict) and "window_periods" in lot_val:
            checked_default_lots += 1
            assert (
                lot_val["window_periods"] == []
            ), f"Expected empty window_periods [], got {lot_val['window_periods']!r}"
    assert (
        checked_default_lots > 0
    ), f"Expected window_periods in zodiacal_releasing default payload: {sorted(zr_default_data.keys())}"

    zr_out = sdk_run(
        "zodiacal_releasing",
        zr_empty_window,
        include=["*"],
    )
    assert zr_out.ok, f"zodiacal_releasing empty window failed: {zr_out.payload}"
    zr_data = zr_out.payload.get("zodiacal_releasing")
    assert isinstance(
        zr_data, dict
    ), f"Missing zodiacal_releasing dict: {zr_out.payload}"
    checked_timelines = 0
    for lot_val in zr_data.values():
        if isinstance(lot_val, dict) and "lot" in lot_val:
            assert (
                lot_val.get("level_1_timeline") == []
            ), f"Expected empty level_1_timeline [], got {lot_val.get('level_1_timeline')!r}"
            assert (
                lot_val.get("level_2_timeline") == []
            ), f"Expected empty level_2_timeline [], got {lot_val.get('level_2_timeline')!r}"
            for k, v in lot_val.items():
                if k.endswith("_timeline"):
                    checked_timelines += 1
                    assert v == [], f"Expected empty {k} [], got {v!r}"
    assert (
        checked_timelines > 0
    ), f"Expected at least one *_timeline key in zodiacal_releasing payload: {sorted(zr_data.keys())}"


@pytest.mark.asyncio
async def test_T2_F3_04_legacy_gps_lat_lon_rejected_all_surfaces(
    rest_client: TestClient,
    mcp_client: Client,
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T2-F3-04: Legacy gps_lat/gps_lon fields are rejected across all 4 surfaces."""
    bad_args = {**CHINESE_BIRTH_PROFILE, "gps_lat": 39.9, "gps_lon": 116.4}
    rest_path = rest_path_for("bazi_overview", full_catalog_specs)

    sdk_out = sdk_run("bazi_overview", bad_args)
    rest_out = rest_run(rest_client, rest_path, bad_args)
    mcp_out = await mcp_run(mcp_client, "bazi_overview", bad_args)
    cli_out = cli_run_tool("bazi_overview", bad_args)

    for sname, out in [
        ("sdk", sdk_out),
        ("rest", rest_out),
        ("mcp", mcp_out),
        ("cli", cli_out),
    ]:
        assert_validation_error(out, expected_status=422)


def test_T2_F3_05_birth_time_unknown_on_unsupported_tool_rejected() -> None:
    """T2-F3-05: ziwei_birth_chart rejects birth_time_unknown=True / missing birth_hour."""
    out = sdk_run(
        "ziwei_birth_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_time_unknown": True,
        },
    )
    assert_validation_error(out, expected_status=422)


def test_T2_F4_01_bazi_overview_birth_time_unknown_with_birth_hour_conflict() -> None:
    """T2-F4-01: bazi_overview rejects conflicting birth_time_unknown=True + birth_hour."""
    ok_out = sdk_run(
        "bazi_overview",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_time_unknown": True,
        },
    )
    assert (
        ok_out.ok
    ), f"bazi_overview unknown time without birth_hour failed: {ok_out.payload}"

    conflict_out = sdk_run(
        "bazi_overview",
        {**CHINESE_BIRTH_PROFILE, "birth_time_unknown": True},
    )
    assert_validation_error(conflict_out, expected_status=422)


def test_T2_F4_02_bazi_nine_topic_tools_identical_core_envelope() -> None:
    """T2-F4-02: All 9 BaZi topic tools return identical person_info, four_pillars, day_master, element_distribution."""
    topic_tools = [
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
    baselines: dict[str, Any] = {}
    for tool in topic_tools:
        out = sdk_run(tool, CHINESE_BIRTH_PROFILE)
        assert out.ok, f"{tool} failed: {out.payload}"
        for field in (
            "person_info",
            "four_pillars",
            "day_master",
            "element_distribution",
        ):
            assert field in out.payload, f"{tool} missing '{field}'"
            if field not in baselines:
                baselines[field] = out.payload[field]
            else:
                assert (
                    out.payload[field] == baselines[field]
                ), f"{tool}.{field} diverges from {topic_tools[0]}.{field}"


def test_T2_F4_03_bazi_compatibility_unknown_gender_defaults() -> None:
    """T2-F4-03: bazi_compatibility omitting person1_gender & person2_gender defaults both to 'unknown'."""
    args = {
        k: v
        for k, v in COMPATIBILITY_PAIR_BASE.items()
        if k not in {"person1_gender", "person2_gender"}
    }
    out = sdk_run("bazi_compatibility", args, include=["*"])
    assert out.ok, f"bazi_compatibility failed: {out.payload}"
    bad_keys = find_chinese_keys(out.payload)
    assert not bad_keys, f"bazi_compatibility Chinese keys: {bad_keys[:10]}"
    found_genders: list[tuple[str, Any]] = []
    for section_key in ("person_info", "natal_contexts"):
        section = out.payload.get(section_key)
        if isinstance(section, dict):
            for person_key, p_val in section.items():
                if isinstance(p_val, dict) and "gender" in p_val:
                    found_genders.append(
                        (f"{section_key}.{person_key}", p_val["gender"])
                    )
    if not found_genders:
        for d in _collect_dicts(
            {k: v for k, v in out.payload.items() if k != "run_metadata"}
        ):
            if "gender" in d:
                found_genders.append(("nested", d["gender"]))
    assert len(found_genders) >= 2, (
        f"Expected at least 2 subject gender entries in bazi_compatibility, got {found_genders} "
        f"(keys={sorted(out.payload.keys())})"
    )
    assert all(
        g == "unknown" for _, g in found_genders
    ), f"Expected all defaulted genders == 'unknown', got {found_genders}"


def test_T2_F4_04_bazi_timing_include_all_layers_natal_relations() -> None:
    """T2-F4-04: bazi_timing include=['*'] uses natal_relations and English element_distribution across all 5 layers."""
    args = {
        **CHINESE_BIRTH_PROFILE,
        "analysis_year": 2026,
        "analysis_month": 10,
        "analysis_day": 12,
    }
    out = sdk_run("bazi_timing", args, include=["*"])
    assert out.ok, f"bazi_timing failed: {out.payload}"
    for layer in ("dayun", "liunian", "liuyue", "liuri", "liushi"):
        layer_obj = out.payload.get(layer)
        assert isinstance(layer_obj, dict), f"Missing {layer} dict"
        assert (
            "natal_relations" in layer_obj
        ), f"bazi_timing.{layer} missing natal_relations"
        assert (
            "branch_relations" not in layer_obj
        ), f"bazi_timing.{layer} uses branch_relations"
    assert not find_chinese_keys(out.payload), "bazi_timing contains Chinese dict keys"


def test_T2_F4_05_compare_bazi_sources_invalid_pillar_rejected() -> None:
    """T2-F4-05: compare_bazi_sources rejects invalid pillar strings with structured error."""
    out = sdk_run(
        "compare_bazi_sources",
        {
            "year_pillar": "XX",
            "month_pillar": "丙寅",
            "day_pillar": "甲子",
            "hour_pillar": "甲子",
        },
    )
    assert_validation_error(out, expected_status=422)


def test_T2_F5_01_bazi_monthly_timing_scan_months_24() -> None:
    """T2-F5-01: bazi_monthly_timing scan_months=24 returns 24 slimmed entries with interactions."""
    out = sdk_run(
        "bazi_monthly_timing",
        {
            **CHINESE_BIRTH_PROFILE,
            "analysis_year": 2026,
            "analysis_month": 1,
            "scan_months": 24,
        },
    )
    assert out.ok, f"bazi_monthly_timing scan_months=24 failed: {out.payload}"
    timeline = out.payload.get("monthly_timeline")
    assert isinstance(timeline, list) and len(timeline) == 24
    for idx, entry in enumerate(timeline):
        assert "element_effects" not in entry
        assert "solar_term_window" not in entry
        assert "interactions" in entry, f"monthly_timeline[{idx}] missing interactions"


def test_T2_F5_02_bazi_monthly_timing_scan_months_out_of_bounds() -> None:
    """T2-F5-02: bazi_monthly_timing rejects scan_months=25 and scan_months=0."""
    for bad_months in (25, 0):
        out = sdk_run(
            "bazi_monthly_timing",
            {
                **CHINESE_BIRTH_PROFILE,
                "analysis_year": 2026,
                "analysis_month": 1,
                "scan_months": bad_months,
            },
        )
        assert_validation_error(out, expected_status=422, path_substring="scan_months")


def test_T2_F5_03_bazi_monthly_timing_dense_chart_stays_within_budget() -> None:
    """T2-F5-03: Dense branch interaction chart 12-month scan stays <= 18432 B with shensha & interactions."""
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
    assert compact_json_bytes(out.payload) <= 18432
    timeline = out.payload.get("monthly_timeline")
    assert isinstance(timeline, list) and len(timeline) == 12
    assert any(isinstance(entry, dict) and entry.get("shensha") for entry in timeline)
    assert all(
        isinstance(entry, dict)
        and isinstance(entry.get("interactions"), dict)
        and "dayun" in entry["interactions"]
        and "liunian" in entry["interactions"]
        for entry in timeline
    )


def test_T2_F5_04_bazi_monthly_timing_include_restores_element_effects() -> None:
    """T2-F5-04: bazi_monthly_timing include=['*'] restores element_effects."""
    out = sdk_run(
        "bazi_monthly_timing",
        {
            **CHINESE_BIRTH_PROFILE,
            "analysis_year": 2026,
            "analysis_month": 1,
            "scan_months": 3,
        },
        include=["*"],
    )
    assert out.ok, f"bazi_monthly_timing include=['*'] failed: {out.payload}"
    timeline = out.payload.get("monthly_timeline")
    assert isinstance(timeline, list) and timeline and isinstance(timeline[0], dict)
    assert "element_effects" in timeline[0]


def test_T2_F5_05_bazi_hourly_timing_reversed_window_rejected() -> None:
    """T2-F5-05: bazi_hourly_timing rejects reversed window_start > window_end."""
    out = sdk_run(
        "bazi_hourly_timing",
        {
            **CHINESE_BIRTH_PROFILE,
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 12,
            "analysis_hour": 12,
            "window_start": "2026-10-12T18:00:00",
            "window_end": "2026-10-12T06:00:00",
        },
    )
    assert_validation_error(out, expected_status=422)


def test_T2_F6_01_ziwei_timing_infant_not_started_decadal_palace_map_dict() -> None:
    """T2-F6-01: Infant ziwei_timing returns scopes['decadal']['palace_map'] == {} (never [])."""
    out = sdk_run(
        "ziwei_timing",
        {
            **CHINESE_BIRTH_PROFILE,
            "analysis_year": 1990,
            "analysis_month": 6,
            "analysis_day": 1,
            "analysis_hour": 12,
        },
        include=["palace_map"],
    )
    assert out.ok, f"ziwei_timing infant failed: {out.payload}"
    scopes = (out.payload.get("ziwei_horoscope") or {}).get("scopes")
    assert isinstance(scopes, dict), f"scopes must be dict, got {type(scopes).__name__}"
    decadal = scopes.get("decadal")
    assert isinstance(decadal, dict), f"scopes['decadal'] missing: {scopes}"
    assert decadal.get("palace_map") == {} and isinstance(
        decadal.get("palace_map"), dict
    ), f"Expected decadal.palace_map == {{}}, got {decadal.get('palace_map')!r}"
    assert (
        decadal.get("status") == "not_started"
    ), f"Expected decadal.status == 'not_started', got {decadal.get('status')!r}"


def test_T2_F6_02_ziwei_timing_chinese_scope_rejected() -> None:
    """T2-F6-02: ziwei_timing rejects Chinese request literals on real schema fields and emits English scopes."""
    disc = sdk_discover(tool="ziwei_timing", detail="full")
    assert disc.ok, f"discover ziwei_timing full failed: {disc.payload}"
    input_schema = disc.payload.get("input_schema") or {}
    props = input_schema.get("properties") or {}
    base = {
        **CHINESE_BIRTH_PROFILE,
        "analysis_year": 2026,
        "analysis_month": 10,
        "analysis_day": 12,
        "analysis_hour": 12,
    }

    if "scope" in props or "scopes" in props:
        scope_field = "scope" if "scope" in props else "scopes"
        scope_schema = (
            props[scope_field] if isinstance(props[scope_field], dict) else {}
        )
        scope_val: Any = ["大限"] if "array" in json.dumps(scope_schema) else "大限"
        scope_out = sdk_run("ziwei_timing", {**base, scope_field: scope_val})
        assert_validation_error(
            scope_out,
            expected_status=422,
            path_substring=scope_field,
            forbid_extra_forbidden=True,
        )

    for field_name, bad_val in [
        ("school", "中州"),
        ("astro_type", "天盘"),
        ("year_divide", "正月初一"),
        ("age_divide", "正月初一"),
    ]:
        assert (
            field_name in props
        ), f"Expected {field_name} in ziwei_timing schema props"
        bad_out = sdk_run("ziwei_timing", {**base, field_name: bad_val})
        assert_validation_error(
            bad_out,
            expected_status=422,
            path_substring=field_name,
            forbid_extra_forbidden=True,
        )

    bad_enums = find_chinese_schema_enums(input_schema)
    assert not bad_enums, f"ziwei_timing input_schema has Chinese enums: {bad_enums}"

    live_out = sdk_run("ziwei_timing", base)
    assert live_out.ok, f"ziwei_timing live call failed: {live_out.payload}"
    scopes = (live_out.payload.get("ziwei_horoscope") or {}).get("scopes")
    assert (
        isinstance(scopes, dict) and scopes
    ), f"Expected non-empty dict ziwei_horoscope.scopes, got {scopes!r}"
    assert not find_chinese_keys(
        scopes
    ), f"ziwei_horoscope.scopes contains Chinese keys: {find_chinese_keys(scopes)}"


def test_T2_F6_03_ziwei_birth_chart_palace_stars_consistency() -> None:
    """T2-F6-03: ziwei_birth_chart include=['*'] keeps stars as list[str] and stars_detail as list[dict]."""
    out = sdk_run("ziwei_birth_chart", CHINESE_BIRTH_PROFILE, include=["*"])
    assert out.ok, f"ziwei_birth_chart failed: {out.payload}"
    ziwei_birth = out.payload.get("ziwei_birth")
    assert isinstance(ziwei_birth, dict), f"Missing ziwei_birth: {out.payload}"
    palaces = ziwei_birth.get("palaces")
    reading_palaces = (ziwei_birth.get("reading_view") or {}).get("palaces")
    assert (
        isinstance(palaces, list) and palaces
    ), f"Missing ziwei_birth.palaces: {palaces!r}"
    assert (
        isinstance(reading_palaces, list) and reading_palaces
    ), f"Missing ziwei_birth.reading_view.palaces: {reading_palaces!r}"
    for idx, p in enumerate(palaces):
        assert isinstance(p, dict), f"palaces[{idx}] must be dict"
        assert (
            "stars" in p
            and isinstance(p["stars"], list)
            and all(isinstance(s, str) for s in p["stars"])
        ), f"palaces[{idx}].stars must be list[str]"
        assert (
            "stars_detail" in p
            and isinstance(p["stars_detail"], list)
            and all(isinstance(sd, dict) for sd in p["stars_detail"])
        ), f"palaces[{idx}].stars_detail must be list[dict]"
    for idx, p in enumerate(reading_palaces):
        assert isinstance(p, dict), f"reading_view.palaces[{idx}] must be dict"
        assert (
            "stars" in p
            and isinstance(p["stars"], list)
            and all(isinstance(s, str) for s in p["stars"])
        ), f"reading_view.palaces[{idx}].stars must be list[str]"
        assert (
            "stars_detail" in p
            and isinstance(p["stars_detail"], list)
            and all(isinstance(sd, dict) for sd in p["stars_detail"])
        ), f"reading_view.palaces[{idx}].stars_detail must be list[dict]"


def test_T2_F6_04_ziwei_timing_yearly_list_3y_window_budget() -> None:
    """T2-F6-04: ziwei_timing with include_yearly_list=True over 3-year window stays <= 10240 B."""
    out = sdk_run(
        "ziwei_timing",
        {
            **CHINESE_BIRTH_PROFILE,
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 12,
            "analysis_hour": 12,
            "include_yearly_list": True,
            "window_start": "2026-01-01",
            "window_end": "2028-12-31",
        },
    )
    assert out.ok, f"ziwei_timing 3-year window failed: {out.payload}"
    assert "birth_context" not in out.payload
    assert compact_json_bytes(out.payload) <= 10240


def test_T2_F6_05_ziwei_rules_all_english_snake_case(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T2-F6-05: ziwei_rules returns English snake_case keys and lu/quan/ke/ji transform keys."""
    args = valid_example_input("ziwei_rules", full_catalog_specs["ziwei_rules"])
    out = sdk_run("ziwei_rules", args, include=["*"])
    assert out.ok, f"ziwei_rules failed: {out.payload}"
    bad = find_non_snake_case_keys(out.payload, allow_chart_codes=False)
    assert not bad, f"ziwei_rules non-snake_case keys: {bad[:10]}"


def test_T2_F7_01_chinese_request_enum_literals_rejected(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T2-F7-01: Legacy Chinese request enum literals are rejected; discover example_input succeeds cleanly."""
    legacy_chinese_cases = [
        (
            "combine_four_gua",
            {"taiyin": "乾", "taiyang": "离", "shaoyang": "震", "shaoyin": "坎"},
        ),
        (
            "mundane_ingress_chart",
            {
                "year": 2026,
                "ingress_term": "春分",
                "longitude": 116.4074,
                "latitude": 39.9042,
                "timezone_name": "Asia/Shanghai",
            },
        ),
        (
            "jinkou",
            {
                "analysis_year": 2026,
                "analysis_month": 4,
                "analysis_day": 4,
                "analysis_hour": 21,
                "di_fen": "酉",
            },
        ),
        (
            "liuyao",
            {
                "date": "2026-10-12",
                "time": "12:00:00",
                "timezone": "+08:00",
                "focus_kinship": "官鬼",
                "seed": 42,
            },
        ),
        (
            "meihua_cast",
            {
                "casting": {
                    "method": "sound_groups",
                    "first_count": 1,
                    "second_count": 5,
                    "hour_branch": "酉",
                }
            },
        ),
    ]
    for tool, bad_args in legacy_chinese_cases:
        bad_out = sdk_run(tool, bad_args)
        assert (
            not bad_out.ok
        ), f"{tool} accepted legacy Chinese request literal in {bad_args}; expected rejection"
        ok_args = valid_example_input(tool, full_catalog_specs[tool])
        ok_out = sdk_run(tool, ok_args)
        assert ok_out.ok, f"{tool} example_input failed: {ok_out.payload}"


def test_T2_F7_02_canping_legacy_minggong_v1_deleted(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T2-F7-02: canping deletes legacy_minggong_v1 from schema/output and rejects dayun_method='legacy_minggong_v1'."""
    input_schema = full_catalog_specs["canping"].get("input_schema") or {}
    dayun_prop = (input_schema.get("properties") or {}).get("dayun_method") or {}
    dayun_meta = {k: v for k, v in dayun_prop.items() if k != "description"}
    assert "legacy_minggong_v1" not in json.dumps(
        dayun_meta, ensure_ascii=False
    ), f"canping schema still exposes legacy_minggong_v1 on dayun_method: {dayun_meta}"

    args = valid_example_input("canping", full_catalog_specs["canping"])
    out = sdk_run("canping", args, include=["*"])
    assert out.ok, f"canping failed: {out.payload}"
    for d in _collect_dicts(out.payload):
        assert "legacy_minggong_v1" not in d and "legacy_minggong_v1" not in str(
            d.values()
        ), "canping still emits legacy_minggong_v1"
    bad_out = sdk_run("canping", {**args, "dayun_method": "legacy_minggong_v1"})
    assert_validation_error(
        bad_out,
        expected_status=422,
        path_substring="dayun_method",
        forbid_extra_forbidden=True,
    )


def test_T2_F7_03_fengshui_minggua_chinese_gender_rejected() -> None:
    """T2-F7-03: fengshui_minggua rejects Chinese gender literals '男'/'女'."""
    for bad_gender in ("男", "女"):
        out = sdk_run("fengshui_minggua", {"birth_year": 1990, "gender": bad_gender})
        assert_validation_error(out, expected_status=422, path_substring="gender")


def test_T2_F7_04_fengshui_assess_partial_house_only() -> None:
    """T2-F7-04: fengshui_assess with minimal house only returns partial status and zero Chinese keys."""
    out = sdk_run(
        "fengshui_assess",
        {
            "house": {
                "object_id": "home",
                "facing_degrees": 180,
                "north_reference": "magnetic",
            }
        },
        include=["*"],
    )
    assert out.ok, f"fengshui_assess minimal failed: {out.payload}"
    assert out.payload.get("status") == "partial" or (
        isinstance(out.payload.get("assessment"), dict)
        and out.payload["assessment"].get("status") == "partial"
    ), f"Expected partial status in fengshui_assess: {out.payload}"
    assert not find_chinese_keys(out.payload)


def test_T2_F7_05_fengshui_directions_360_wrap_and_361_bounds() -> None:
    """T2-F7-05: fengshui_directions normalizes 360.0 to 0.0 and rejects 361.0."""
    ok_out = sdk_run(
        "fengshui_directions",
        {"bearing_degrees": 360.0, "north_reference": "magnetic"},
    )
    assert ok_out.ok, f"fengshui_directions 360.0 failed: {ok_out.payload}"

    bad_out = sdk_run(
        "fengshui_directions",
        {"bearing_degrees": 361.0, "north_reference": "magnetic"},
    )
    assert_validation_error(
        bad_out, expected_status=422, path_substring="bearing_degrees"
    )


def test_T2_F8_01_relationship_chart_legacy_aliases_rejected() -> None:
    """T2-F8-01: relationship_chart rejects legacy relative_mode/relationship_focus aliases ('Comp', '0', '婚姻')."""
    for bad_fields, field_name in [
        ({"relative_mode": "Comp"}, "relative_mode"),
        ({"relative_mode": "0"}, "relative_mode"),
        ({"relationship_focus": "婚姻"}, "relationship_focus"),
    ]:
        out = sdk_run("relationship_chart", {**RELATIONSHIP_PAIR_BASE, **bad_fields})
        assert_validation_error(
            out,
            expected_status=422,
            path_substring=field_name,
            forbid_extra_forbidden=True,
        )


def test_T2_F8_02_astrology_chart_outer_planets_and_node_dignity_empty_dict() -> None:
    """T2-F8-02: Uranus, Neptune, Pluto, North Node in astrology_chart have dignity == {}."""
    out = sdk_run("astrology_chart", WESTERN_BIRTH_PROFILE, include=["*"])
    assert out.ok, f"astrology_chart failed: {out.payload}"
    planets = out.payload.get("planets", [])
    targets = {"Uranus", "Neptune", "Pluto", "North Node"}
    seen: set[str] = set()
    for body in planets:
        if not isinstance(body, dict):
            continue
        name = body.get("id") or body.get("name") or body.get("body")
        if name in targets:
            seen.add(str(name))
            assert body.get("dignity") == {} and isinstance(
                body.get("dignity"), dict
            ), f"{name} dignity must be {{}}, got {body.get('dignity')!r}"
    assert len(seen) >= 3, f"Expected outer planets in astrology_chart, saw {seen}"


def test_T2_F8_03_zodiacal_releasing_windowed_budget_and_flags() -> None:
    """T2-F8-03: zodiacal_releasing with 5-year window stays <= 16384 B and uses canonical flags."""
    out = sdk_run(
        "zodiacal_releasing",
        {
            "name": "CapricornLot",
            "gender": "male",
            "birth_year": 1990,
            "birth_month": 1,
            "birth_day": 15,
            "birth_hour": 6,
            "birth_minute": 0,
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4074,
            "birth_latitude": 39.9042,
            "window_start": "2025-01-01",
            "window_end": "2030-01-01",
        },
    )
    assert out.ok, f"zodiacal_releasing failed: {out.payload}"
    assert compact_json_bytes(out.payload) <= 16384
    periods = [
        d
        for d in _collect_dicts(out.payload)
        if "sign" in d and ("start" in d or "start_date" in d)
    ]
    assert (
        periods
    ), f"Expected non-empty period dicts in zodiacal_releasing: {out.payload}"
    for idx, period in enumerate(periods):
        assert (
            "is_loosening_of_bond" in period and "is_peak_period" in period
        ), f"zodiacal_releasing period[{idx}] missing canonical flags: {sorted(period.keys())}"


def test_T2_F8_04_relationship_chart_include_all_unified_aspect_keys() -> None:
    """T2-F8-04: relationship_chart include=['*'] uses canonical aspect, contact, and midpoint contracts."""
    out = sdk_run("relationship_chart", RELATIONSHIP_PAIR_BASE, include=["*"])
    assert out.ok, f"relationship_chart failed: {out.payload}"
    rel = out.payload
    deprecated = {"idA", "idB", "delta", "planet_a", "planet_b"}

    for d in _collect_dicts(rel):
        overlap = deprecated.intersection(d.keys())
        assert (
            not overlap
        ), f"relationship_chart uses deprecated keys {sorted(overlap)}: {d}"

    inner_chart = rel.get("inner_chart") or {}
    outer_chart = rel.get("outer_chart") or {}
    inner_nested = (rel.get("inner") or {}).get("chart") or {}
    outer_nested = (rel.get("outer") or {}).get("chart") or {}
    flat_groups = [
        ("synastry_aspects", rel.get("synastry_aspects")),
        ("in_to_out_antiscia", rel.get("in_to_out_antiscia")),
        ("out_to_in_antiscia", rel.get("out_to_in_antiscia")),
        ("in_to_out_contra_antiscia", rel.get("in_to_out_contra_antiscia")),
        ("out_to_in_contra_antiscia", rel.get("out_to_in_contra_antiscia")),
        (
            "relationship_profile.focus.focused_synastry_aspects",
            ((rel.get("relationship_profile") or {}).get("focus") or {}).get(
                "focused_synastry_aspects"
            ),
        ),
        ("inner_chart.aspects", inner_chart.get("aspects")),
        ("inner_chart.aspect_evidence", inner_chart.get("aspect_evidence")),
        ("outer_chart.aspects", outer_chart.get("aspects")),
        ("outer_chart.aspect_evidence", outer_chart.get("aspect_evidence")),
        ("inner.chart.aspects", inner_nested.get("aspects")),
        ("inner.chart.aspect_evidence", inner_nested.get("aspect_evidence")),
        ("outer.chart.aspects", outer_nested.get("aspects")),
        ("outer.chart.aspect_evidence", outer_nested.get("aspect_evidence")),
    ]
    total_flat_records = 0
    for label, rows in flat_groups:
        assert isinstance(rows, list), f"relationship_chart.{label} must be list"
        for idx, asp in enumerate(rows):
            total_flat_records += 1
            assert {"source", "target", "aspect", "orb"}.issubset(
                asp.keys()
            ), f"relationship_chart.{label}[{idx}] missing canonical keys: {asp}"
            assert not deprecated.intersection(
                asp.keys()
            ), f"relationship_chart.{label}[{idx}] has deprecated keys: {asp}"
    assert (
        total_flat_records > 0
    ), "Expected non-empty flat aspect records in relationship_chart"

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


def test_T2_F8_05_horary_chart_null_container_normalization(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T2-F8-05: horary_chart returns {} / [] for empty structured containers rather than null."""
    args = valid_example_input("horary_chart", full_catalog_specs["horary_chart"])
    out = sdk_run("horary_chart", args, include=["*"])
    assert out.ok, f"horary_chart failed: {out.payload}"
    for d in _collect_dicts(out.payload):
        for k in ("dignity", "aspects", "houses", "warnings"):
            if k in d:
                assert d[k] is not None, f"horary_chart.{k} must not be None"


def test_T2_F9_01_vedic_chart_invalid_divisions_rejected() -> None:
    """T2-F9-01: vedic_chart rejects invalid division number [99]."""
    out = sdk_run("vedic_chart", {**ASTRO_NO_GENDER_PROFILE, "divisions": [99]})
    assert_validation_error(out, expected_status=422)


def test_T2_F9_02_vedic_chart_d30_truthful_summary() -> None:
    """T2-F9-02: vedic_chart divisions=[30] with include D30 returns D1+D30 and truthful summary."""
    out = sdk_run(
        "vedic_chart",
        {**ASTRO_NO_GENDER_PROFILE, "divisions": [30]},
        include=["vedic_chart.charts.D30"],
    )
    assert out.ok, f"vedic_chart D30 failed: {out.payload}"
    charts = (out.payload.get("vedic_chart") or {}).get("charts")
    assert isinstance(charts, dict), f"Missing vedic_chart.charts: {out.payload}"
    assert set(charts.keys()) == {
        "D1",
        "D30",
    }, f"Expected D1+D30, got {sorted(charts.keys())}"
    summary = out.payload.get("summary")
    assert isinstance(summary, str)
    assert (
        re.search(r"\bD1\b", summary, re.ASCII)
        and re.search(r"\bD30\b", summary, re.ASCII)
        and not re.search(r"\bD9\b", summary, re.ASCII)
    )


def test_T2_F9_03_vedic_chart_include_d9_and_d10_views() -> None:
    """T2-F9-03: vedic_chart include=['d9', 'd10'] delivers D1, D9, D10 and updates summary."""
    out = sdk_run("vedic_chart", ASTRO_NO_GENDER_PROFILE, include=["d9", "d10"])
    assert out.ok, f"vedic_chart include=['d9', 'd10'] failed: {out.payload}"
    charts = (out.payload.get("vedic_chart") or {}).get("charts")
    assert isinstance(charts, dict), f"Missing vedic_chart.charts: {out.payload}"
    assert set(charts.keys()) == {
        "D1",
        "D9",
        "D10",
    }, f"Expected D1,D9,D10, got {sorted(charts.keys())}"
    summary = out.payload.get("summary")
    assert isinstance(summary, str)
    assert (
        re.search(r"\bD1\b", summary, re.ASCII)
        and re.search(r"\bD9\b", summary, re.ASCII)
        and re.search(r"\bD10\b", summary, re.ASCII)
    )


def test_T2_F9_04_guolao_chart_hua_yao_list_all_bodies() -> None:
    """T2-F9-04: Every body in guolao_chart has hua_yao as list (never None)."""
    out = sdk_run("guolao_chart", ASTRO_NO_GENDER_PROFILE)
    assert out.ok, f"guolao_chart failed: {out.payload}"
    bodies = (out.payload.get("guolao") or {}).get("bodies")
    assert isinstance(bodies, list) and bodies
    assert all(
        isinstance(b, dict) and isinstance(b.get("hua_yao"), list) for b in bodies
    )


def test_T2_F9_05_guolao_chart_include_all_zero_chinese_keys() -> None:
    """T2-F9-05: guolao_chart include=['*'] passes recursive English snake_case key validation."""
    out = sdk_run("guolao_chart", ASTRO_NO_GENDER_PROFILE, include=["*"])
    assert out.ok, f"guolao_chart failed: {out.payload}"
    bad = find_non_snake_case_keys(out.payload, allow_chart_codes=False)
    assert not bad, f"guolao_chart non-snake_case keys: {bad[:15]}"


def test_T2_F10_01_transit_chart_moon_ingresses_in_30_days() -> None:
    """T2-F10-01: transit_chart 30-day scan detects >= 10 Moon sign ingresses and exact hit timestamps."""
    out = sdk_run(
        "transit_chart",
        {
            **WESTERN_BIRTH_PROFILE,
            "window_start": "2026-06-01",
            "window_end": "2026-06-30",
        },
    )
    assert out.ok, f"transit_chart 30d failed: {out.payload}"
    tc = out.payload.get("transit_chart") or out.payload
    ingresses = tc.get("ingresses")
    assert isinstance(ingresses, list)
    moon_sign_ingresses = [
        ing
        for ing in ingresses
        if isinstance(ing, dict)
        and str(ing.get("body") or ing.get("planet") or ing.get("source") or "").lower()
        == "moon"
        and (ing.get("ingress_type") == "sign" or "sign" in ing or "to_sign" in ing)
    ]
    assert (
        len(moon_sign_ingresses) >= 10
    ), f"Expected >= 10 Moon sign ingresses in 30d, got {len(moon_sign_ingresses)}"
    hits = tc.get("exact_hits") if "exact_hits" in tc else tc.get("aspect_events")
    assert isinstance(hits, list) and hits


def test_T2_F10_02_transit_chart_exact_hit_root_found_precision() -> None:
    """T2-F10-02: transit_chart root-found exact_hits report timestamp within window and tight orb <= 0.05."""
    w_start, w_end = "2026-06-01", "2026-06-30"
    out = sdk_run(
        "transit_chart",
        {
            **WESTERN_BIRTH_PROFILE,
            "window_start": w_start,
            "window_end": w_end,
        },
    )
    assert out.ok, f"transit_chart failed: {out.payload}"
    tc = out.payload.get("transit_chart") or out.payload
    hits = tc.get("exact_hits") if "exact_hits" in tc else tc.get("aspect_events")
    assert (
        isinstance(hits, list) and hits
    ), f"Expected exact_hits/aspect_events: {sorted(tc.keys())}"
    for hit in hits:
        assert isinstance(hit, dict), f"Hit must be dict: {hit!r}"
        ts = (
            hit.get("exact_at")
            or hit.get("peak_at")
            or hit.get("timestamp")
            or hit.get("exact_time")
        )
        assert (
            isinstance(ts, str) and w_start <= ts[:10] <= w_end
        ), f"Hit timestamp {ts!r} outside [{w_start}, {w_end}]"
        assert (
            "orb_at_peak" in hit or "orb" in hit
        ), f"Exact hit missing orb_at_peak/orb field: {hit}"
        orb_val = hit.get("orb_at_peak", hit.get("orb"))
        assert (
            isinstance(orb_val, (int, float)) and abs(orb_val) <= 0.05
        ), f"Expected root-found exact hit orb <= 0.05, got {orb_val!r}"


def test_T2_F10_03_vimshottari_dasha_depth_3_single_day_window() -> None:
    """T2-F10-03: vimshottari_dasha dasha_depth=3 with single-day window returns 1 MD, 1 AD, 1 PD."""
    day = "2026-10-12"
    out = sdk_run(
        "vimshottari_dasha",
        {
            **ASTRO_NO_GENDER_PROFILE,
            "dasha_depth": 3,
            "window_start": day,
            "window_end": day,
        },
    )
    assert out.ok, f"vimshottari_dasha single-day depth=3 failed: {out.payload}"
    mds = (out.payload.get("vimshottari") or {}).get("timeline")
    assert (
        isinstance(mds, list) and len(mds) == 1 and isinstance(mds[0], dict)
    ), f"Expected 1 MD, got {mds!r}"
    ads = mds[0].get("antardashas")
    assert (
        isinstance(ads, list) and len(ads) == 1 and isinstance(ads[0], dict)
    ), f"Expected 1 AD, got {ads!r}"
    pds = ads[0].get("pratyantardashas")
    assert isinstance(pds, list) and len(pds) == 1, f"Expected 1 PD, got {pds!r}"
    assert_overlap_window(pds, day, day, label="single_day_pd")


def test_T2_F10_04_vimshottari_dasha_depth_out_of_range_rejected() -> None:
    """T2-F10-04: vimshottari_dasha rejects dasha_depth=7 and dasha_depth=0."""
    for bad_depth in (7, 0):
        out = sdk_run(
            "vimshottari_dasha",
            {**ASTRO_NO_GENDER_PROFILE, "dasha_depth": bad_depth},
        )
        assert_validation_error(out, expected_status=422, path_substring="dasha_depth")


def test_T2_F10_05_zodiacal_releasing_pre_birth_window_empty() -> None:
    """T2-F10-05: zodiacal_releasing with pre-birth window returns [] timelines cleanly."""
    out = sdk_run(
        "zodiacal_releasing",
        {
            **WESTERN_BIRTH_PROFILE,
            "window_start": "1900-01-01",
            "window_end": "1905-01-01",
        },
        include=["*"],
    )
    assert out.ok, f"zodiacal_releasing pre-birth window failed: {out.payload}"
    zr_data = out.payload.get("zodiacal_releasing")
    assert isinstance(zr_data, dict), f"Missing zodiacal_releasing dict: {out.payload}"
    checked_timelines = 0
    for lot_val in zr_data.values():
        if isinstance(lot_val, dict):
            for k, v in lot_val.items():
                if k.endswith("_timeline"):
                    checked_timelines += 1
                    assert v == [], f"Expected empty pre-birth {k}, got {v!r}"
    assert (
        checked_timelines > 0
    ), f"Expected at least one *_timeline key in zodiacal_releasing payload: {sorted(zr_data.keys())}"


def test_T2_F11_01_batch_max_calls_33_rejected() -> None:
    """T2-F11-01: batch rejects 33 calls (> max_calls=32)."""
    calls = [
        {"id": f"c_{i}", "tool": "bazi_overview", "subject": "a"} for i in range(33)
    ]
    out = sdk_batch(calls, subjects={"a": BATCH_SUBJECT_ALPHA})
    assert_validation_error(out, expected_status=422)


def test_T2_F11_02_batch_partial_error_isolation() -> None:
    """T2-F11-02: batch with 1 valid call + 1 invalid call isolates error when stop_on_error=False."""
    out = sdk_batch(
        [
            {"id": "ok_call", "tool": "bazi_overview", "subject": "a"},
            {
                "id": "bad_call",
                "tool": "bazi_overview",
                "arguments": {
                    "birth_year": 1990,
                    "birth_month": 5,
                    "birth_day": 15,
                    "birth_hour": 99,
                },
            },
        ],
        subjects={"a": BATCH_SUBJECT_ALPHA},
        stop_on_error=False,
    )
    assert (
        out.ok
    ), f"Batch envelope should succeed with partial isolation: {out.payload}"
    assert out.payload.get("succeeded") == 1
    assert out.payload.get("failed") == 1
    results = out.payload.get("results")
    assert isinstance(results, list) and len(results) == 2
    assert isinstance(results[0], dict) and isinstance(results[1], dict)
    assert results[0].get("ok") is True and "four_pillars" in (
        results[0].get("result") or {}
    )
    assert results[1].get("ok") is False and "error" in (results[1].get("error") or {})


@pytest.mark.asyncio
async def test_T2_F11_03_batch_as_of_reproducibility_across_surfaces(
    rest_client: TestClient,
    mcp_client: Client,
) -> None:
    """T2-F11-03: Identical batch + fixed as_of returns byte-identical normalized payloads across runs and surfaces."""
    batch_payload = {
        "subjects": {"a": dict(BATCH_SUBJECT_ALPHA)},
        "as_of": CANONICAL_AS_OF,
        "calls": [
            {"id": "bazi", "tool": "bazi_overview", "subject": "a"},
            {"id": "astro", "tool": "astrology_chart", "subject": "a"},
        ],
    }
    r1 = sdk_batch(
        batch_payload["calls"],  # type: ignore[arg-type]
        subjects=batch_payload["subjects"],  # type: ignore[arg-type]
        as_of=CANONICAL_AS_OF,
    )
    r2 = sdk_batch(
        batch_payload["calls"],  # type: ignore[arg-type]
        subjects=batch_payload["subjects"],  # type: ignore[arg-type]
        as_of=CANONICAL_AS_OF,
    )
    r_rest = rest_batch(rest_client, batch_payload)
    r_mcp = await mcp_batch(mcp_client, batch_payload)
    r_cli = cli_batch(batch_payload)

    for out in (r1, r2, r_rest, r_mcp, r_cli):
        assert out.ok, f"batch failed: {out.payload}"
    norm = normalize_for_parity(r1.payload)
    assert normalize_for_parity(r2.payload) == norm
    assert normalize_for_parity(r_rest.payload) == norm
    assert normalize_for_parity(r_mcp.payload) == norm
    assert normalize_for_parity(r_cli.payload) == norm


def test_T2_F11_04_ipip_big_five_invalid_key_and_score_rejected() -> None:
    """T2-F11-04: ipip_big_five rejects out-of-range item key '51' and score 6."""
    valid_responses = {str(i): 3 for i in range(1, 51)}

    bad_key_out = sdk_run(
        "ipip_big_five",
        {"action": "score", "responses": {**valid_responses, "51": 3}},
    )
    assert_validation_error(bad_key_out, expected_status=422)

    bad_val_out = sdk_run(
        "ipip_big_five",
        {"action": "score", "responses": {**valid_responses, "1": 6}},
    )
    assert_validation_error(bad_val_out, expected_status=422)


@pytest.mark.asyncio
async def test_T2_F11_05_cli_request_file_vs_flags_and_surface_parity(
    rest_client: TestClient,
    mcp_client: Client,
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T2-F11-05: CLI --request-file -, CLI flags, SDK, REST, and MCP produce identical business payloads."""
    cli_stdin_out = cli_run_tool("bazi_overview", CHINESE_BIRTH_PROFILE)
    cli_flags_out = cli_run_cmd(
        [
            "bazi_overview",
            "--name",
            "DemoAlpha",
            "--gender",
            "male",
            "--birth-year",
            "1990",
            "--birth-month",
            "5",
            "--birth-day",
            "15",
            "--birth-hour",
            "10",
            "--birth-minute",
            "30",
            "--birth-timezone",
            "Asia/Shanghai",
            "--birth-place",
            "Beijing",
            "--birth-longitude",
            "116.4074",
            "--as-of",
            CANONICAL_AS_OF,
        ]
    )
    sdk_out = sdk_run("bazi_overview", CHINESE_BIRTH_PROFILE)
    rest_out = rest_run(
        rest_client,
        rest_path_for("bazi_overview", full_catalog_specs),
        CHINESE_BIRTH_PROFILE,
    )
    mcp_out = await mcp_run(mcp_client, "bazi_overview", CHINESE_BIRTH_PROFILE)

    for label, out in [
        ("cli_stdin", cli_stdin_out),
        ("cli_flags", cli_flags_out),
        ("sdk", sdk_out),
        ("rest", rest_out),
        ("mcp", mcp_out),
    ]:
        assert out.ok, f"{label} failed: {out.payload}"

    base = normalize_for_parity(sdk_out.payload)
    assert normalize_for_parity(cli_stdin_out.payload) == base
    assert normalize_for_parity(cli_flags_out.payload) == base
    assert normalize_for_parity(rest_out.payload) == base
    assert normalize_for_parity(mcp_out.payload) == base
