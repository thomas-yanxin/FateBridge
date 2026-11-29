"""Tier 1 E2E acceptance tests: Discovery, Delivery, Shared Primitives, and Parity (F1, F2, F3, F11)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from typing import Any

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

from .conftest import (
    BATCH_SUBJECT_ALPHA,
    CHINESE_BIRTH_PROFILE,
    REPO_ROOT,
    SEVEN_BENCHMARK_TOOLS,
    WESTERN_BIRTH_PROFILE,
    assert_overlap_window,
    cli_batch,
    cli_discover,
    cli_run_tool,
    compact_json_bytes,
    extract_discovery_entries,
    find_camel_case_keys,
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


@pytest.mark.asyncio
async def test_T1_F1_01_discover_summary_unfiltered_four_surfaces(
    rest_client: TestClient,
    mcp_client: Client,
) -> None:
    """T1-F1-01: Unfiltered discover(detail='summary') returns 91 tools, 12 families, <= 16 KB across 4 surfaces."""
    sdk_out = sdk_discover(detail="summary")
    rest_out = rest_discover(rest_client, detail="summary")
    mcp_out = await mcp_discover(mcp_client, detail="summary")
    cli_out = cli_discover(detail="summary")

    for surface_name, out in [
        ("sdk", sdk_out),
        ("rest", rest_out),
        ("mcp", mcp_out),
        ("cli", cli_out),
    ]:
        assert out.ok, f"{surface_name} unfiltered summary failed: {out.payload}"
        payload = out.payload
        counts = payload.get("counts")
        assert isinstance(counts, dict), f"{surface_name} missing counts dict"
        assert (
            counts.get("total") == 91
        ), f"{surface_name} counts.total={counts.get('total')} != 91"
        assert (
            counts.get("rest") == 91
        ), f"{surface_name} counts.rest={counts.get('rest')} != 91"
        assert (
            counts.get("mcp") == 91
        ), f"{surface_name} counts.mcp={counts.get('mcp')} != 91"
        families = payload.get("families")
        assert (
            isinstance(families, dict) and len(families) == 12
        ), f"{surface_name} expected 12 families, got {families!r}"
        assert (
            payload.get("matched_count") == 91
        ), f"{surface_name} matched_count={payload.get('matched_count')} != 91"
        size_bytes = compact_json_bytes(payload)
        assert (
            size_bytes <= 16384
        ), f"{surface_name} unfiltered discover summary is {size_bytes} B > 16384 B"


def test_T1_F1_02_discover_high_level_specialty_tools() -> None:
    """T1-F1-02: High-level specialty tools are clearly discoverable via discover(q=...)."""
    targets = [
        "primary_directions",
        "solar_arc",
        "liuren_yearly_timing",
        "guolao_chart",
    ]
    for target in targets:
        out = sdk_discover(q=target, detail="summary")
        assert out.ok, f"discover(q={target!r}) failed: {out.payload}"
        assert (
            out.payload.get("detail") == "summary"
        ), f"Expected detail='summary', got {out.payload.get('detail')!r}"
        assert (
            out.payload.get("matched_count", 0) >= 1
        ), f"discover(q={target!r}) matched_count < 1: {out.payload}"
        matched_names = {
            entry.get("tool") for entry in extract_discovery_entries(out.payload)
        }
        assert (
            target in matched_names
        ), f"Expected {target!r} in discover(q={target!r}) results, got {sorted(matched_names)}"


@pytest.mark.asyncio
async def test_T1_F1_03_discover_brief_seven_tools_budget_and_hygiene(
    rest_client: TestClient,
    mcp_client: Client,
) -> None:
    """T1-F1-03: 7-tool brief stays <= 12288 B and omits cli_example, fields schema, and default_omit dump."""
    sdk_out = sdk_discover(tools=SEVEN_BENCHMARK_TOOLS, detail="brief")
    rest_out = rest_discover(rest_client, tools=SEVEN_BENCHMARK_TOOLS, detail="brief")
    mcp_out = await mcp_discover(
        mcp_client, tools=SEVEN_BENCHMARK_TOOLS, detail="brief"
    )
    cli_out = cli_discover(tools=SEVEN_BENCHMARK_TOOLS, detail="brief")

    for surface_name, out in [
        ("sdk", sdk_out),
        ("rest", rest_out),
        ("mcp", mcp_out),
        ("cli", cli_out),
    ]:
        assert out.ok, f"{surface_name} 7-tool brief failed: {out.payload}"
        payload = out.payload
        assert (
            payload.get("matched_count") == 7
        ), f"{surface_name} expected matched_count=7, got {payload.get('matched_count')}"
        size_bytes = compact_json_bytes(payload)
        assert (
            size_bytes <= 12288
        ), f"{surface_name} 7-tool brief is {size_bytes} B > 12288 B"
        entries = extract_discovery_entries(payload)
        assert (
            len(entries) == 7
        ), f"{surface_name} expected 7 tool entries, got {len(entries)}"
        for entry in entries:
            tool_id = entry.get("tool")
            assert (
                "cli_example" not in entry
            ), f"{surface_name} brief for {tool_id} must not include cli_example"
            assert (
                "default_omit" not in entry
            ), f"{surface_name} brief for {tool_id} must not dump full default_omit array"
            assert (
                "fields" not in entry
            ), f"{surface_name} brief for {tool_id} must not dump verbose fields schema"
            assert (
                "example_input" not in entry
            ), f"{surface_name} brief for {tool_id} must not duplicate full example_input"


def test_T1_F1_04_discover_brief_vedic_output_shape_and_views() -> None:
    """T1-F1-04: discover(tool='vedic_chart', detail='brief') exposes output_shape (vedic_chart/D10) and evidence_views."""
    out = sdk_discover(tool="vedic_chart", detail="brief")
    assert out.ok, f"discover brief failed: {out.payload}"
    payload = out.payload
    output_shape = payload.get("output_shape")
    assert (
        isinstance(output_shape, dict) and output_shape
    ), f"vedic_chart brief missing output_shape dict: {sorted(payload.keys())}"
    shape_text = json.dumps(output_shape, ensure_ascii=False)
    assert "vedic_chart" in output_shape and re.search(
        r"\bD10\b", shape_text
    ), f"vedic_chart output_shape should expose vedic_chart and D10 sub-path, got {output_shape}"
    views = payload.get("evidence_views")
    assert (
        isinstance(views, dict) and views
    ), f"vedic_chart brief missing evidence_views: {payload}"
    view_entries = {k: v for k, v in views.items() if k != "_more_views"}
    assert (
        view_entries
    ), f"vedic_chart brief evidence_views has no view entries: {views}"
    for view_name, view_def in view_entries.items():
        assert isinstance(view_def, dict), f"evidence_views[{view_name!r}] must be dict"
        assert isinstance(view_def.get("purpose"), str) and view_def.get(
            "purpose"
        ), f"evidence_views[{view_name!r}] missing purpose"
        fields_val = view_def.get("fields")
        assert (
            isinstance(fields_val, (str, list)) and fields_val
        ), f"evidence_views[{view_name!r}] missing fields: {view_def!r}"

    full_out = sdk_discover(tool="vedic_chart", detail="full")
    assert full_out.ok, f"discover full failed: {full_out.payload}"
    full_views = full_out.payload.get("evidence_views")
    assert isinstance(full_views, dict) and full_views
    for view_name, view_def in full_views.items():
        assert isinstance(view_def, dict)
        assert isinstance(view_def.get("fields"), list) and view_def.get(
            "fields"
        ), f"full evidence_views[{view_name!r}].fields must be non-empty list"


def test_T1_F1_05_discover_brief_western_timing_family() -> None:
    """T1-F1-05: discover(family='western_timing', detail='brief') returns all 12 tools with compact signature & output_shape."""
    out = sdk_discover(family="western_timing", detail="brief")
    assert out.ok, f"discover brief western_timing failed: {out.payload}"
    entries = extract_discovery_entries(out.payload)
    assert len(entries) == 12, f"Expected 12 western_timing tools, got {len(entries)}"
    tools_requiring_views = {
        "western_timing",
        "primary_directions",
        "primary_directions_chart",
        "zodiacal_releasing",
        "firdaria",
        "decennials",
    }
    for entry in entries:
        tool_id = entry.get("tool")
        assert isinstance(entry.get("output_shape"), dict) and entry.get(
            "output_shape"
        ), f"{tool_id} brief missing output_shape: {sorted(entry.keys())}"
        input_sig = entry.get("input")
        has_compact_input = (isinstance(input_sig, dict) and bool(input_sig)) or any(
            k in entry for k in ("required_fields", "input_signature", "input_schema")
        )
        assert (
            has_compact_input
        ), f"{tool_id} brief missing compact input signature: {sorted(entry.keys())}"
        views = entry.get("evidence_views")
        if tool_id in tools_requiring_views:
            assert (
                isinstance(views, dict) and views
            ), f"{tool_id} brief missing evidence_views: {sorted(entry.keys())}"
        if isinstance(views, dict):
            view_entries = {k: v for k, v in views.items() if k != "_more_views"}
            assert view_entries, f"{tool_id} brief evidence_views empty: {views}"
            for vname, vdef in view_entries.items():
                assert isinstance(vdef, dict)
                if "purpose" in vdef:
                    assert isinstance(vdef.get("purpose"), str) and vdef.get("purpose")
                assert isinstance(vdef.get("fields"), (str, list)) and vdef.get(
                    "fields"
                ), f"{tool_id}.evidence_views[{vname!r}] missing fields"


def test_T1_F2_01_vedic_chart_post_prune_truthful_summary(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F2-01: vedic_chart default summary cites only D1; include=['d10'] cites D1 & D10 (never D9)."""
    args = valid_example_input("vedic_chart", full_catalog_specs["vedic_chart"])

    default_out = sdk_run("vedic_chart", args)
    assert default_out.ok, f"vedic_chart default failed: {default_out.payload}"
    default_summary = default_out.payload.get("summary")
    assert isinstance(
        default_summary, str
    ), f"vedic_chart summary must be str, got {type(default_summary).__name__}"
    assert re.search(
        r"\bD1\b", default_summary, re.ASCII
    ), f"Expected D1 in summary: {default_summary!r}"
    assert not re.search(r"\bD9\b", default_summary, re.ASCII) and not re.search(
        r"\bD10\b", default_summary, re.ASCII
    ), f"Default summary falsely claims omitted D9/D10: {default_summary!r}"

    d10_out = sdk_run("vedic_chart", args, include=["d10"])
    assert d10_out.ok, f"vedic_chart include=['d10'] failed: {d10_out.payload}"
    d10_summary = d10_out.payload.get("summary")
    assert isinstance(
        d10_summary, str
    ), f"vedic_chart d10 summary must be str, got {type(d10_summary).__name__}"
    assert re.search(r"\bD1\b", d10_summary, re.ASCII) and re.search(
        r"\bD10\b", d10_summary, re.ASCII
    ), f"include=['d10'] summary should report D1 and D10: {d10_summary!r}"
    assert not re.search(
        r"\bD9\b", d10_summary, re.ASCII
    ), f"include=['d10'] summary falsely claims omitted D9: {d10_summary!r}"


def test_T1_F2_02_astrology_and_thirteen_sector_post_prune_summary() -> None:
    """T1-F2-02: astrology_chart and thirteen_sector_chart summaries are str and reflect only retained data."""
    for tool in ["astrology_chart", "thirteen_sector_chart"]:
        def_out = sdk_run(tool, WESTERN_BIRTH_PROFILE)
        assert def_out.ok, f"{tool} default failed: {def_out.payload}"
        def_summary = def_out.payload.get("summary")
        assert isinstance(
            def_summary, str
        ), f"{tool} default summary must be str, got {type(def_summary).__name__}: {def_summary!r}"
        meta = def_out.payload.get("run_metadata")
        assert isinstance(meta, dict), f"{tool} missing run_metadata dict"
        omitted = set(meta.get("omitted_fields") or [])
        assert (
            "houses" in omitted and "houses" not in def_out.payload
        ), f"{tool} default delivery expected 'houses' to be omitted, got {omitted}"
        assert (
            "宫位" not in def_summary and "houses" not in def_summary.lower()
        ), f"{tool} default summary falsely mentions omitted houses: {def_summary!r}"
        if tool == "thirteen_sector_chart":
            assert (
                "aspects" in omitted and "aspects" not in def_out.payload
            ), f"{tool} default delivery expected 'aspects' to be omitted, got {omitted}"
            assert (
                "相位" not in def_summary and "aspects" not in def_summary.lower()
            ), f"{tool} default summary falsely mentions omitted aspects: {def_summary!r}"

        full_out = sdk_run(tool, WESTERN_BIRTH_PROFILE, include=["*"])
        assert full_out.ok, f"{tool} include=['*'] failed: {full_out.payload}"
        full_summary = full_out.payload.get("summary")
        assert (
            isinstance(full_summary, str) and full_summary.strip()
        ), f"{tool} full summary must be non-empty str"


def test_T1_F2_03_liuyao_post_prune_summary(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F2-03: liuyao default summary does not cite omitted hidden_spirits; include=['line_reading'] reflects them."""
    args = valid_example_input("liuyao", full_catalog_specs["liuyao"])
    def_out = sdk_run("liuyao", args)
    assert def_out.ok, f"liuyao default failed: {def_out.payload}"
    def_summary = def_out.payload.get("summary")
    assert isinstance(
        def_summary, str
    ), f"liuyao summary must be str, got {type(def_summary).__name__}"
    meta = def_out.payload.get("run_metadata")
    assert isinstance(meta, dict), "liuyao missing run_metadata dict"
    omitted = set(meta.get("omitted_fields") or [])
    assert any(
        "hidden_spirits" in path for path in omitted
    ), f"liuyao default delivery expected hidden_spirits omitted, got {omitted}"
    assert "hidden_spirits" not in (
        def_out.payload.get("liuyao_evidence") or {}
    ), "liuyao default delivery still contains hidden_spirits"
    assert (
        "伏神" not in def_summary and "hidden_spirits" not in def_summary.lower()
    ), f"liuyao default summary falsely cites omitted hidden_spirits: {def_summary!r}"

    inc_out = sdk_run("liuyao", args, include=["line_reading"])
    assert inc_out.ok, f"liuyao include=['line_reading'] failed: {inc_out.payload}"
    assert isinstance(inc_out.payload.get("summary"), str)


def test_T1_F2_04_meihua_post_prune_summary(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F2-04: meihua_time_cast and meihua_cast default summaries do not quote omitted line_oracles."""
    for tool in ["meihua_time_cast", "meihua_cast"]:
        args = valid_example_input(tool, full_catalog_specs[tool])
        def_out = sdk_run(tool, args)
        assert def_out.ok, f"{tool} default failed: {def_out.payload}"
        def_summary = def_out.payload.get("summary")
        assert isinstance(
            def_summary, str
        ), f"{tool} summary must be str, got {type(def_summary).__name__}"
        meta = def_out.payload.get("run_metadata")
        assert isinstance(meta, dict), f"{tool} missing run_metadata dict"
        omitted = set(meta.get("omitted_fields") or [])
        assert any(
            "line_oracles" in p for p in omitted
        ), f"{tool} expected line_oracles omitted, got {omitted}"
        assert any(
            "traditional_stage_readings" in p for p in omitted
        ), f"{tool} expected traditional_stage_readings omitted, got {omitted}"
        interp = def_out.payload.get("interpretation") or {}
        assert (
            "line_oracles" not in interp and "traditional_stage_readings" not in interp
        )
        assert (
            "经文参照" not in def_summary and "《周易》" not in def_summary
        ), f"{tool} default summary quotes omitted line_oracles: {def_summary!r}"
        assert (
            "传统体用解读" not in def_summary
        ), f"{tool} default summary quotes omitted traditional_stage_readings: {def_summary!r}"

        inc_out = sdk_run(tool, args, include=["reading"])
        assert inc_out.ok, f"{tool} include=['reading'] failed: {inc_out.payload}"
        assert isinstance(inc_out.payload.get("summary"), str)


def test_T1_F2_05_suzhan_and_bazi_timing_summary(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F2-05: suzhan default summary omits chart claim; bazi_timing summary is str."""
    suzhan_args = valid_example_input("suzhan", full_catalog_specs["suzhan"])
    sz_out = sdk_run("suzhan", suzhan_args)
    assert sz_out.ok, f"suzhan default failed: {sz_out.payload}"
    sz_summary = sz_out.payload.get("summary")
    assert isinstance(
        sz_summary, str
    ), f"suzhan summary must be str, got {type(sz_summary).__name__}"
    sz_meta = sz_out.payload.get("run_metadata")
    assert isinstance(sz_meta, dict), "suzhan missing run_metadata dict"
    sz_omitted = set(sz_meta.get("omitted_fields") or [])
    assert (
        "chart" in sz_omitted and "chart" not in sz_out.payload
    ), f"suzhan default delivery expected 'chart' omitted, got {sz_omitted}"
    assert (
        "已生成星图" not in sz_summary
    ), f"suzhan default summary falsely claims omitted chart was generated: {sz_summary!r}"

    bt_args = {
        **CHINESE_BIRTH_PROFILE,
        "analysis_year": 2026,
        "analysis_month": 10,
        "analysis_day": 12,
    }
    bt_out = sdk_run("bazi_timing", bt_args)
    assert bt_out.ok, f"bazi_timing default failed: {bt_out.payload}"
    bt_summary = bt_out.payload.get("summary")
    assert isinstance(
        bt_summary, str
    ), f"bazi_timing summary must be str, got {type(bt_summary).__name__}: {bt_summary!r}"


def test_T1_F3_01_gender_defaults_to_unknown(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F3-01: Every optional person-chart gender schema defaults to 'unknown' (never '未知')."""
    assert len(full_catalog_specs) == 91
    bad_defaults: list[tuple[str, Any]] = []
    checked = 0
    for tool_name, spec in sorted(full_catalog_specs.items()):
        schema = spec.get("input_schema") or {}
        props = schema.get("properties") or {}
        required_props = set(schema.get("required") or [])
        if not isinstance(props, dict):
            continue
        for prop_name, prop_schema in props.items():
            if prop_name == "gender" or prop_name.endswith("_gender"):
                default_val = (
                    prop_schema.get("default")
                    if isinstance(prop_schema, dict)
                    else None
                )
                assert (
                    default_val != "未知"
                ), f"{tool_name}.{prop_name} still defaults to '未知'"
                if prop_name in required_props:
                    continue
                if tool_name == "lunar_calendar_time" and prop_name == "gender":
                    assert (
                        default_val is None
                    ), f"lunar_calendar_time.gender must remain optional echo default=None, got {default_val!r}"
                    continue
                checked += 1
                if default_val != "unknown":
                    bad_defaults.append((f"{tool_name}.{prop_name}", default_val))
    assert checked > 0, "Expected at least one tool with an optional gender parameter"
    assert (
        not bad_defaults
    ), f"Expected gender default=='unknown' everywhere, found: {bad_defaults}"


def test_T1_F3_02_all_91_tools_english_request_enums_and_defaults(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F3-02: Zero Chinese characters in any input_schema enum/const/default across all 91 tools."""
    assert len(full_catalog_specs) == 91
    violations: list[tuple[str, str, Any]] = []
    for tool_name, spec in sorted(full_catalog_specs.items()):
        schema = spec.get("input_schema") or {}
        for path, val in find_chinese_schema_enums(schema):
            violations.append((tool_name, path, val))
    assert not violations, (
        f"Found Chinese literals in input_schema enum/default/const: {violations[:20]} "
        f"(total {len(violations)})"
    )


def test_T1_F3_03_window_start_end_interval_overlap_semantics() -> None:
    """T1-F3-03: zodiacal_releasing and vimshottari_dasha filter timelines via [window_start, window_end] overlap."""
    w_start, w_end = "2026-01-01", "2028-12-31"

    zr_out = sdk_run(
        "zodiacal_releasing",
        {
            **WESTERN_BIRTH_PROFILE,
            "window_start": w_start,
            "window_end": w_end,
        },
    )
    assert zr_out.ok, f"zodiacal_releasing with window failed: {zr_out.payload}"
    zr_data = zr_out.payload.get("zodiacal_releasing")
    assert isinstance(
        zr_data, dict
    ), f"Missing zodiacal_releasing dict: {zr_out.payload}"
    found_zr_periods = False
    for lot_val in zr_data.values():
        if isinstance(lot_val, dict):
            periods = lot_val.get("window_periods")
            if isinstance(periods, list) and periods:
                found_zr_periods = True
                assert_overlap_window(
                    periods, w_start, w_end, label="zodiacal_releasing.window_periods"
                )
    assert (
        found_zr_periods
    ), f"Expected non-empty window_periods in default zodiacal_releasing: {zr_data}"

    zr_l2_out = sdk_run(
        "zodiacal_releasing",
        {
            **WESTERN_BIRTH_PROFILE,
            "window_start": w_start,
            "window_end": w_end,
        },
        include=["level_2_timeline"],
    )
    assert (
        zr_l2_out.ok
    ), f"zodiacal_releasing include=['level_2_timeline'] failed: {zr_l2_out.payload}"
    zr_l2_data = zr_l2_out.payload.get("zodiacal_releasing") or {}
    found_zr_timelines = False
    for lot_val in zr_l2_data.values():
        if isinstance(lot_val, dict):
            for key in ("level_1_timeline", "level_2_timeline"):
                periods = lot_val.get(key)
                if isinstance(periods, list) and periods:
                    found_zr_timelines = True
                    assert_overlap_window(
                        periods, w_start, w_end, label=f"zodiacal_releasing.{key}"
                    )
    assert (
        found_zr_timelines
    ), f"Expected non-empty level_1_timeline/level_2_timeline with include=['level_2_timeline']: {zr_l2_data}"

    vd_out = sdk_run(
        "vimshottari_dasha",
        {
            "name": "DemoAlpha",
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_timezone": "Asia/Shanghai",
            "birth_place": "Beijing",
            "birth_longitude": 116.4074,
            "birth_latitude": 39.9042,
            "window_start": w_start,
            "window_end": w_end,
        },
    )
    assert vd_out.ok, f"vimshottari_dasha with window failed: {vd_out.payload}"
    timeline = (vd_out.payload.get("vimshottari") or {}).get("timeline")
    assert (
        isinstance(timeline, list) and timeline
    ), f"Expected non-empty vimshottari.timeline: {vd_out.payload}"
    assert_overlap_window(timeline, w_start, w_end, label="vimshottari.timeline")


def test_T1_F3_04_window_boundary_exact_overlap_retained() -> None:
    """T1-F3-04: Closed interval overlap retains periods where period.end == window_start or period.start == window_end."""
    base_args = {
        "name": "DemoAlpha",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_timezone": "Asia/Shanghai",
        "birth_place": "Beijing",
        "birth_longitude": 116.4074,
        "birth_latitude": 39.9042,
    }
    full_out = sdk_run("vimshottari_dasha", base_args)
    assert full_out.ok, f"vimshottari_dasha baseline failed: {full_out.payload}"
    timeline = (full_out.payload.get("vimshottari") or {}).get("timeline")
    assert isinstance(timeline, list) and len(timeline) >= 2
    assert isinstance(timeline[0], dict) and isinstance(timeline[1], dict)
    first_end = str(timeline[0].get("end") or timeline[0].get("end_date") or "")[:10]
    second_start = str(timeline[1].get("start") or timeline[1].get("start_date") or "")[
        :10
    ]
    assert first_end and second_start

    boundary_out = sdk_run(
        "vimshottari_dasha",
        {
            **base_args,
            "window_start": first_end,
            "window_end": second_start,
        },
    )
    assert boundary_out.ok, (
        f"vimshottari_dasha rejected boundary window [{first_end}, {second_start}]: "
        f"{boundary_out.payload}"
    )
    filtered = (boundary_out.payload.get("vimshottari") or {}).get("timeline") or []
    assert (
        len(filtered) >= 1
    ), f"Expected at least one boundary-overlapping period for [{first_end}, {second_start}], got {filtered}"
    assert_overlap_window(filtered, first_end, second_start, label="boundary_timeline")


def test_T1_F3_05_bazi_overview_birth_time_unknown_and_default_gender() -> None:
    """T1-F3-05: bazi_overview with birth_time_unknown=True succeeds without birth_hour and defaults gender to 'unknown'."""
    out = sdk_run(
        "bazi_overview",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_time_unknown": True,
        },
    )
    assert out.ok, f"bazi_overview birth_time_unknown=True failed: {out.payload}"
    person_info = out.payload.get("person_info")
    assert isinstance(person_info, dict)
    assert (
        person_info.get("gender") == "unknown"
    ), f"Expected person_info.gender == 'unknown', got {person_info.get('gender')!r}"
    four_pillars = out.payload.get("four_pillars")
    assert isinstance(four_pillars, dict)
    hour_pillar = four_pillars.get("hour")
    assert (
        hour_pillar is None or hour_pillar == {}
    ), f"Expected hour pillar to be None or {{}} when unknown, got {hour_pillar!r}"


def test_T1_F11_01_evidence_views_present_for_all_default_omit_tools(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F11-01: Every tool declaring default_omit exposes non-empty evidence_views with valid fields."""
    assert len(full_catalog_specs) == 91
    missing_views: list[str] = []
    checked_omitted = 0
    for tool_name, spec in sorted(full_catalog_specs.items()):
        default_omit = spec.get("default_omit") or []
        views = spec.get("evidence_views")
        if default_omit:
            checked_omitted += 1
            if not isinstance(views, dict) or not views:
                missing_views.append(tool_name)
                continue
            for view_name, view_def in views.items():
                assert isinstance(
                    view_def, dict
                ), f"{tool_name}.evidence_views[{view_name!r}] must be dict"
                assert isinstance(view_def.get("fields"), list) and view_def.get(
                    "fields"
                ), f"{tool_name}.evidence_views[{view_name!r}] must define non-empty fields"
    assert checked_omitted > 0, "Expected at least one tool with default_omit"
    assert (
        not missing_views
    ), f"Tools with default_omit missing evidence_views ({len(missing_views)}): {missing_views}"


def test_T1_F11_02_docs_contain_valid_runnable_batch_json_examples(
    rest_client: TestClient,
) -> None:
    """T1-F11-02: README.md, AGENTS.md, docs/agent-guide.md, docs/api-reference.md contain runnable batch JSON examples."""
    doc_paths = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "AGENTS.md",
        REPO_ROOT / "docs" / "agent-guide.md",
        REPO_ROOT / "docs" / "api-reference.md",
    ]
    json_block_re = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)

    docs_with_batch_examples: dict[str, list[dict[str, object]]] = {}
    for path in doc_paths:
        text = path.read_text(encoding="utf-8")
        batch_blocks: list[dict[str, object]] = []
        for match in json_block_re.finditer(text):
            raw = match.group(1).strip()
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict) and isinstance(parsed.get("calls"), list):
                batch_blocks.append(parsed)
        if batch_blocks:
            docs_with_batch_examples[str(path.relative_to(REPO_ROOT))] = batch_blocks

    required_docs = ["README.md", "AGENTS.md", "docs/agent-guide.md"]
    missing = [d for d in required_docs if d not in docs_with_batch_examples]
    assert (
        not missing
    ), f"Missing copy-pasteable ```json batch example block in: {missing}"

    for rel_path, blocks in docs_with_batch_examples.items():
        for idx, batch_payload in enumerate(blocks):
            cli_out = cli_batch(batch_payload, use_subprocess=True)
            assert (
                cli_out.ok
            ), f"{rel_path} batch example #{idx} failed CLI batch: {cli_out.payload}"
            assert (
                cli_out.payload.get("status") == "ok"
            ), f"{rel_path} batch example #{idx} status != 'ok': {cli_out.payload}"
            rest_out = rest_batch(rest_client, batch_payload)
            assert (
                rest_out.ok and rest_out.payload.get("status") == "ok"
            ), f"{rel_path} batch example #{idx} failed REST batch: {rest_out.payload}"


def test_T1_F11_03_codex_call_contracts_check() -> None:
    """T1-F11-03: scripts/build_codex_call_contracts.py --check exits 0 and matches live schemas."""
    proc = subprocess.run(
        [sys.executable, "scripts/build_codex_call_contracts.py", "--check"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60.0,
    )
    assert proc.returncode == 0, (
        f"build_codex_call_contracts.py --check failed (exit {proc.returncode}):\n"
        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )
    contracts_dir = REPO_ROOT / "docs" / "contracts"
    contract_files = [p for p in contracts_dir.glob("*.json") if p.is_file()]
    assert (
        len(contract_files) >= 36
    ), f"Expected >= 36 contract JSON files, found {len(contract_files)}"


def test_T1_F11_04_recursive_snake_case_across_all_91_tools(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F11-04: Across all 91 tools (with include=['*']), 100% of dict keys are snake_case or allowlisted domain maps, with zero Chinese or camelCase keys."""
    assert len(full_catalog_specs) == 91
    failures: list[str] = []
    for tool_name, spec in sorted(full_catalog_specs.items()):
        args = valid_example_input(tool_name, spec)
        out = sdk_run(tool_name, args, include=["*"])
        if not out.ok:
            failures.append(
                f"{tool_name}: execution failed: {out.payload.get('error')}"
            )
            continue
        cjk_keys = find_chinese_keys(out.payload)
        if cjk_keys:
            failures.append(
                f"{tool_name}: {len(cjk_keys)} Chinese keys, sample={cjk_keys[:5]}"
            )
        camel_keys = find_camel_case_keys(out.payload)
        if camel_keys:
            failures.append(
                f"{tool_name}: {len(camel_keys)} camelCase keys, sample={camel_keys[:5]}"
            )
        bad_keys = find_non_snake_case_keys(
            out.payload, allow_chart_codes=True, allow_domain_maps=True
        )
        if bad_keys:
            sample = bad_keys[:5]
            failures.append(
                f"{tool_name}: {len(bad_keys)} non-snake_case keys, sample={sample}"
            )
    assert (
        not failures
    ), f"Recursive snake_case check failed on {len(failures)}/91 tools:\n" + "\n".join(
        failures[:25]
    )


@pytest.mark.asyncio
async def test_T1_F11_05_four_surface_parity_sdk_rest_mcp_cli(
    rest_client: TestClient,
    mcp_client: Client,
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T1-F11-05: SDK, REST, FastMCP, and CLI produce identical normalized business payloads."""
    vedic_args = valid_example_input("vedic_chart", full_catalog_specs["vedic_chart"])
    cases: list[tuple[str, dict[str, object], list[str] | None, list[str] | None]] = [
        ("bazi_overview", dict(CHINESE_BIRTH_PROFILE), None, None),
        ("vedic_chart", vedic_args, ["d10"], None),
        (
            "ziwei_timing",
            {
                **CHINESE_BIRTH_PROFILE,
                "analysis_year": 2026,
                "analysis_month": 10,
                "analysis_day": 12,
                "analysis_hour": 12,
            },
            None,
            None,
        ),
        (
            "zodiacal_releasing",
            {
                **WESTERN_BIRTH_PROFILE,
                "window_start": "2026-01-01",
                "window_end": "2028-12-31",
            },
            None,
            None,
        ),
    ]

    for tool, args, include, fields in cases:
        rest_path = rest_path_for(tool, full_catalog_specs)
        sdk_out = sdk_run(tool, args, include=include, fields=fields)
        rest_out = rest_run(
            rest_client, rest_path, args, include=include, fields=fields
        )
        mcp_out = await mcp_run(mcp_client, tool, args, include=include, fields=fields)
        cli_out = cli_run_tool(tool, args, include=include, fields=fields)

        for sname, out in [
            ("sdk", sdk_out),
            ("rest", rest_out),
            ("mcp", mcp_out),
            ("cli", cli_out),
        ]:
            assert out.ok, f"{tool} failed on {sname}: {out.payload}"

        base = normalize_for_parity(sdk_out.payload)
        for sname, out in [("rest", rest_out), ("mcp", mcp_out), ("cli", cli_out)]:
            assert (
                normalize_for_parity(out.payload) == base
            ), f"{tool} parity mismatch between sdk and {sname}"

    batch_payload = {
        "subjects": {"alpha": dict(BATCH_SUBJECT_ALPHA)},
        "context": {
            "year": 2026,
            "month": 10,
            "day": 12,
            "hour": 12,
            "minute": 0,
            "timezone": "Asia/Shanghai",
            "place": "Beijing",
            "longitude": 116.4074,
            "latitude": 39.9042,
        },
        "as_of": "2026-10-12T02:00:00Z",
        "calls": [
            {"id": "bazi", "tool": "bazi_overview", "subject": "alpha"},
            {"id": "astro", "tool": "astrology_chart", "subject": "alpha"},
        ],
    }
    b_sdk = sdk_batch(
        batch_payload["calls"],  # type: ignore[arg-type]
        subjects=batch_payload["subjects"],  # type: ignore[arg-type]
        context=batch_payload["context"],  # type: ignore[arg-type]
        as_of=batch_payload["as_of"],  # type: ignore[arg-type]
    )
    b_rest = rest_batch(rest_client, batch_payload)
    b_mcp = await mcp_batch(mcp_client, batch_payload)
    b_cli = cli_batch(batch_payload)
    for sname, out in [
        ("sdk", b_sdk),
        ("rest", b_rest),
        ("mcp", b_mcp),
        ("cli", b_cli),
    ]:
        assert out.ok, f"batch failed on {sname}: {out.payload}"
    b_base = normalize_for_parity(b_sdk.payload)
    for sname, out in [("rest", b_rest), ("mcp", b_mcp), ("cli", b_cli)]:
        assert (
            normalize_for_parity(out.payload) == b_base
        ), f"batch parity mismatch between sdk and {sname}"
