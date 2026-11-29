"""Tier 3 E2E acceptance tests: Pairwise Cross-Feature & Cross-Surface Combinations."""

from __future__ import annotations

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
    RELATIONSHIP_PAIR_BASE,
    WESTERN_BIRTH_PROFILE,
    assert_overlap_window,
    assert_validation_error,
    cli_batch,
    compact_json_bytes,
    extract_discovery_entries,
    find_camel_case_keys,
    find_chinese_keys,
    find_non_snake_case_keys,
    mcp_batch,
    normalize_for_parity,
    rest_batch,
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


def test_T3_01_discover_brief_vedic_d10_view_to_execution() -> None:
    """T3-01 (F1+F2): Discover d10 view from vedic_chart brief, then run include=['d10'] under 20 KB."""
    disc = sdk_discover(tool="vedic_chart", detail="brief")
    assert disc.ok, f"vedic_chart brief failed: {disc.payload}"
    views = disc.payload.get("evidence_views", {})
    assert (
        isinstance(views, dict) and "d10" in views
    ), f"Expected 'd10' in vedic_chart evidence_views, got {views!r}"

    run_out = sdk_run("vedic_chart", ASTRO_NO_GENDER_PROFILE, include=["d10"])
    assert run_out.ok, f"vedic_chart include=['d10'] failed: {run_out.payload}"
    assert compact_json_bytes(run_out.payload) <= 20480
    charts = (run_out.payload.get("vedic_chart") or {}).get("charts")
    assert isinstance(charts, dict), f"Missing vedic_chart.charts: {run_out.payload}"
    assert set(charts.keys()) == {"D1", "D10"}
    summary = run_out.payload.get("summary")
    assert (
        isinstance(summary, str)
        and re.search(r"\bD1\b", summary, re.ASCII)
        and re.search(r"\bD10\b", summary, re.ASCII)
        and not re.search(r"\bD9\b", summary, re.ASCII)
    )


def test_T3_02_discover_brief_zodiacal_releasing_view_plus_window() -> None:
    """T3-02 (F1+F10): Discover zodiacal_releasing timeline view and execute windowed query <= 16 KB."""
    disc = sdk_discover(tool="zodiacal_releasing", detail="brief")
    assert disc.ok, f"zodiacal_releasing brief failed: {disc.payload}"
    views = disc.payload.get("evidence_views")
    assert (
        isinstance(views, dict) and views
    ), f"zodiacal_releasing brief missing evidence_views: {disc.payload}"
    view_names = [k for k in views if k != "_more_views"]
    assert view_names, f"No view names in zodiacal_releasing evidence_views: {views}"
    timeline_views = [k for k in view_names if "timeline" in k or "level" in k]
    chosen_view = timeline_views[0] if timeline_views else view_names[0]

    w_start, w_end = "2025-01-01", "2030-12-31"
    run_out = sdk_run(
        "zodiacal_releasing",
        {
            **WESTERN_BIRTH_PROFILE,
            "window_start": w_start,
            "window_end": w_end,
        },
        include=[chosen_view],
    )
    assert run_out.ok, f"zodiacal_releasing windowed+view failed: {run_out.payload}"
    assert compact_json_bytes(run_out.payload) <= 16384
    zr = run_out.payload.get("zodiacal_releasing")
    assert isinstance(zr, dict), f"Missing zodiacal_releasing dict: {run_out.payload}"
    checked_periods = 0
    for lot_val in zr.values():
        if isinstance(lot_val, dict):
            for k, v in lot_val.items():
                if k.endswith("_timeline") and isinstance(v, list) and v:
                    checked_periods += len(v)
                    assert_overlap_window(v, w_start, w_end, label=k)
                elif (
                    k.startswith("current_level_")
                    and isinstance(v, dict)
                    and ("start" in v or "start_date" in v)
                ):
                    checked_periods += 1
                    assert_overlap_window([v], w_start, w_end, label=k)
    assert (
        checked_periods > 0
    ), f"Expected at least one timeline/current period in zodiacal_releasing view={chosen_view!r}"


def test_T3_03_bazi_unknown_birth_time_and_unknown_gender_across_three_tools() -> None:
    """T3-03 (F3+F4): bazi_overview, bazi_birth_chart, bazi_timing with birth_time_unknown=True & omitted gender."""
    base_unknown = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_time_unknown": True,
        "birth_timezone": "Asia/Shanghai",
    }
    ov = sdk_run("bazi_overview", base_unknown)
    bc = sdk_run("bazi_birth_chart", base_unknown)
    bt = sdk_run(
        "bazi_timing",
        {
            **base_unknown,
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 12,
        },
    )
    for name, out in [
        ("bazi_overview", ov),
        ("bazi_birth_chart", bc),
        ("bazi_timing", bt),
    ]:
        assert out.ok, f"{name} unknown time failed: {out.payload}"
        person_info = out.payload.get("person_info")
        assert isinstance(person_info, dict), f"{name} missing person_info dict"
        assert (
            person_info.get("gender") == "unknown"
        ), f"{name} gender expected 'unknown', got {person_info.get('gender')!r}"
    assert isinstance(bt.payload.get("summary"), str)
    for key in ("person_info", "four_pillars", "day_master", "element_distribution"):
        assert key in ov.payload and key in bc.payload
    liunian = bt.payload.get("liunian")
    assert isinstance(liunian, dict) and "natal_relations" in liunian


def test_T3_04_bazi_yearly_and_monthly_timing_alignment() -> None:
    """T3-04 (F4+F5): bazi_yearly_timing + bazi_monthly_timing share natal_relations, English elements, and interactions."""
    yt = sdk_run("bazi_yearly_timing", {**CHINESE_BIRTH_PROFILE, "analysis_year": 2026})
    mt = sdk_run(
        "bazi_monthly_timing",
        {
            **CHINESE_BIRTH_PROFILE,
            "analysis_year": 2026,
            "analysis_month": 1,
            "scan_months": 12,
        },
    )
    assert yt.ok and mt.ok
    elem_dist = yt.payload.get("element_distribution")
    assert isinstance(elem_dist, dict)
    assert set(elem_dist.keys()) == {
        "wood",
        "fire",
        "earth",
        "metal",
        "water",
    }
    yt_liunian = yt.payload.get("liunian")
    assert isinstance(yt_liunian, dict) and "natal_relations" in yt_liunian
    assert compact_json_bytes(mt.payload) <= 18432
    timeline = mt.payload.get("monthly_timeline")
    assert isinstance(timeline, list) and len(timeline) == 12
    for m_item in timeline:
        assert isinstance(m_item, dict)
        assert "natal_relations" in m_item
        assert "branch_relations" not in m_item
        interactions = m_item.get("interactions")
        assert isinstance(interactions, dict)
        assert "dayun" in interactions
        assert "liunian" in interactions


def test_T3_05_ziwei_timing_window_plus_infant_not_started_boundary() -> None:
    """T3-05 (F3+F6): ziwei_timing window filters lists while infant boundary keeps palace_map == {} and <= 10 KB."""
    win_out = sdk_run(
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
    assert win_out.ok, f"ziwei_timing windowed failed: {win_out.payload}"
    assert compact_json_bytes(win_out.payload) <= 10240
    omitted_fields = (win_out.payload.get("run_metadata") or {}).get(
        "omitted_fields", []
    )
    assert "ziwei_horoscope.scopes.*.palace_map" in omitted_fields
    scopes = (win_out.payload.get("ziwei_horoscope") or {}).get("scopes")
    assert isinstance(scopes, dict) and "yearly" in scopes

    infant_out = sdk_run(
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
    assert infant_out.ok, f"ziwei_timing infant failed: {infant_out.payload}"
    assert compact_json_bytes(infant_out.payload) <= 10240
    decadal = (
        (infant_out.payload.get("ziwei_horoscope") or {}).get("scopes") or {}
    ).get("decadal")
    assert isinstance(decadal, dict)
    assert decadal.get("status") == "not_started"
    assert isinstance(decadal.get("palace_map"), dict)
    assert decadal.get("palace_map") == {}


def test_T3_06_divination_summary_truthfulness_and_english_keys(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T3-06 (F2+F7): liuyao, meihua_time_cast, suzhan default vs include summary truthfulness and English keys."""
    cases = [
        ("liuyao", "line_reading", "伏神"),
        ("meihua_time_cast", "reading", "经文参照"),
        ("suzhan", "diagram", "已生成星图"),
    ]
    for tool, view_name, forbidden_default_claim in cases:
        args = valid_example_input(tool, full_catalog_specs[tool])
        def_out = sdk_run(tool, args)
        assert def_out.ok, f"{tool} default failed: {def_out.payload}"
        assert isinstance(def_out.payload.get("summary"), str)
        assert (
            forbidden_default_claim not in def_out.payload["summary"]
        ), f"{tool} default summary makes omitted claim {forbidden_default_claim!r}: {def_out.payload['summary']!r}"
        assert not find_chinese_keys(def_out.payload)
        assert not find_camel_case_keys(def_out.payload)

        inc_out = sdk_run(tool, args, include=[view_name])
        assert inc_out.ok, f"{tool} include=[{view_name!r}] failed: {inc_out.payload}"
        assert not find_chinese_keys(inc_out.payload)


def test_T3_07_astrology_chart_and_transit_chart_30d_pair() -> None:
    """T3-07 (F8+F10): astrology_chart + transit_chart 30d scan unify aspects and stay compact."""
    natal_out = sdk_run("astrology_chart", WESTERN_BIRTH_PROFILE, include=["*"])
    transit_out = sdk_run(
        "transit_chart",
        {
            **WESTERN_BIRTH_PROFILE,
            "window_start": "2026-06-01",
            "window_end": "2026-06-30",
        },
    )
    assert natal_out.ok and transit_out.ok
    assert compact_json_bytes(transit_out.payload) <= 16384

    for body in natal_out.payload.get("planets") or []:
        if isinstance(body, dict) and body.get("id") in {"Uranus", "Neptune", "Pluto"}:
            assert body.get("dignity") == {}

    tc = transit_out.payload.get("transit_chart") or transit_out.payload
    assert isinstance(tc, dict)
    assert isinstance(tc.get("ingresses"), list) and tc["ingresses"]
    hits = tc.get("exact_hits") if "exact_hits" in tc else tc.get("aspect_events")
    assert isinstance(hits, list) and hits
    natal_aspects = natal_out.payload.get("aspects") or []
    assert isinstance(natal_aspects, list)
    for asp in [*natal_aspects, *hits]:
        assert isinstance(asp, dict) and {"source", "target", "aspect"}.issubset(
            asp.keys()
        )


def test_T3_08_vimshottari_depth3_window_plus_include_fields_delivery() -> None:
    """T3-08 (F3+F10): vimshottari_dasha depth=3 + window + fields projection + include/fields mutex."""
    args = {
        **ASTRO_NO_GENDER_PROFILE,
        "dasha_depth": 3,
        "window_start": "2025-01-01",
        "window_end": "2028-12-31",
    }
    full_out = sdk_run("vimshottari_dasha", args)
    assert full_out.ok, f"vimshottari_dasha depth=3 failed: {full_out.payload}"
    mds = (full_out.payload.get("vimshottari") or {}).get("timeline") or []
    assert (
        isinstance(mds, list)
        and mds
        and any(
            isinstance(ad, dict) and ad.get("pratyantardashas")
            for md in mds
            if isinstance(md, dict)
            for ad in (md.get("antardashas") or [])
        )
    )

    proj_out = sdk_run(
        "vimshottari_dasha", args, fields=["vimshottari.timeline", "summary"]
    )
    assert proj_out.ok
    assert (proj_out.payload.get("vimshottari") or {}).get("timeline") == mds

    mutex_out = sdk_run(
        "vimshottari_dasha", args, include=["stage"], fields=["summary"]
    )
    assert_validation_error(
        mutex_out, expected_status=422, path_substring="conflicting_delivery_controls"
    )


def test_T3_09_canping_heluo_liuren_windowed_english_keys(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T3-09 (F3+F7): canping, heluo, liuren_yearly_timing window filtering + zero Chinese/camelCase keys."""
    w_start, w_end = "2026-01-01", "2028-12-31"
    for tool in ["canping", "heluo", "liuren_yearly_timing"]:
        args = {
            **valid_example_input(tool, full_catalog_specs[tool]),
            "window_start": w_start,
            "window_end": w_end,
        }
        out = sdk_run(tool, args)
        assert out.ok, f"{tool} windowed failed: {out.payload}"
        bad = find_non_snake_case_keys(out.payload, allow_chart_codes=False)
        assert not bad, f"{tool} non-snake_case keys: {bad[:10]}"


def test_T3_10_discover_guolao_brief_to_run_patterns() -> None:
    """T3-10 (F1+F9): Discover guolao_chart via q='guolao', inspect view, and execute with English snake_case."""
    disc = sdk_discover(q="guolao", detail="brief")
    assert disc.ok, f"discover guolao brief failed: {disc.payload}"
    entries = extract_discovery_entries(disc.payload)
    guolao_entry = next((e for e in entries if e.get("tool") == "guolao_chart"), None)
    assert guolao_entry is not None, f"guolao_chart not found in {entries}"
    views = guolao_entry.get("evidence_views") or {}
    assert isinstance(views, dict) and "patterns" in views

    run_out = sdk_run("guolao_chart", ASTRO_NO_GENDER_PROFILE, include=["patterns"])
    assert run_out.ok, f"guolao_chart run failed: {run_out.payload}"
    assert not find_non_snake_case_keys(run_out.payload, allow_chart_codes=False)
    bodies = (run_out.payload.get("guolao") or {}).get("bodies")
    assert isinstance(bodies, list) and bodies
    for b in bodies:
        assert isinstance(b, dict) and isinstance(b.get("hua_yao"), list)


def test_T3_11_relationship_chart_default_vs_influence_view() -> None:
    """T3-11 (F2+F8): relationship_chart default summary truthfulness vs include=['relationship_detail']."""
    def_out = sdk_run(
        "relationship_chart",
        {**RELATIONSHIP_PAIR_BASE, "relative_mode": "influence"},
    )
    assert def_out.ok, f"relationship_chart default failed: {def_out.payload}"
    assert isinstance(def_out.payload.get("summary"), str)

    det_out = sdk_run(
        "relationship_chart",
        {**RELATIONSHIP_PAIR_BASE, "relative_mode": "influence"},
        include=["relationship_detail"],
    )
    assert (
        det_out.ok
    ), f"relationship_chart include=['relationship_detail'] failed: {det_out.payload}"
    aspects = det_out.payload.get("synastry_aspects")
    assert (
        isinstance(aspects, list) and len(aspects) > 0
    ), f"Expected non-empty synastry_aspects in relationship_chart: {sorted(det_out.payload.keys())}"
    for asp in aspects:
        assert isinstance(asp, dict) and {"source", "target", "aspect", "orb"}.issubset(
            asp.keys()
        )


@pytest.mark.asyncio
async def test_T3_12_batch_precedence_and_projection_three_surfaces(
    rest_client: TestClient,
    mcp_client: Client,
) -> None:
    """T3-12 (F1+F3+F11): batch precedence (defaults < context < subject < arguments) + include/fields across REST/MCP/CLI."""
    payload = {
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
        "defaults": {"analysis_year": 2025},
        "as_of": CANONICAL_AS_OF,
        "calls": [
            {
                "id": "yt_override",
                "tool": "bazi_yearly_timing",
                "subject": "alpha",
                "arguments": {"analysis_year": 2026},
            },
            {
                "id": "vedic_d10",
                "tool": "vedic_chart",
                "subject": "alpha",
                "include": ["d10"],
            },
            {
                "id": "astro_proj",
                "tool": "astrology_chart",
                "subject": "alpha",
                "fields": ["angles", "summary"],
            },
        ],
    }

    r_rest = rest_batch(rest_client, payload)
    r_mcp = await mcp_batch(mcp_client, payload)
    r_cli = cli_batch(payload)

    for sname, out in [("rest", r_rest), ("mcp", r_mcp), ("cli", r_cli)]:
        assert out.ok, f"batch failed on {sname}: {out.payload}"
        assert out.payload.get("succeeded") == 3

    base = normalize_for_parity(r_rest.payload)
    assert normalize_for_parity(r_mcp.payload) == base
    assert normalize_for_parity(r_cli.payload) == base

    results = r_rest.payload.get("results")
    assert isinstance(results, list), f"Missing results list: {r_rest.payload}"
    results_by_id = {
        row["id"]: (row.get("result") or {})
        for row in results
        if isinstance(row, dict) and "id" in row
    }
    assert "vedic_d10" in results_by_id and "astro_proj" in results_by_id
    vedic_charts = (results_by_id["vedic_d10"].get("vedic_chart") or {}).get("charts")
    assert isinstance(vedic_charts, dict)
    assert set(vedic_charts.keys()) == {
        "D1",
        "D10",
    }
    assert set(results_by_id["astro_proj"].keys()) <= {
        "angles",
        "summary",
        "run_metadata",
    }
