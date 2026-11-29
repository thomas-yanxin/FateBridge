"""Tier 4 E2E acceptance tests: Realistic Multi-Tool Agent Consultation Workflows."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

from .conftest import (
    ASTRO_NO_GENDER_PROFILE,
    BATCH_SUBJECT_ALPHA,
    BATCH_SUBJECT_BETA,
    CANONICAL_AS_OF,
    SEVEN_BENCHMARK_TOOLS,
    WESTERN_BIRTH_PROFILE,
    assert_validation_error,
    cli_batch,
    compact_json_bytes,
    extract_discovery_entries,
    find_chinese_keys,
    find_non_snake_case_keys,
    mcp_batch,
    normalize_for_parity,
    rest_batch,
    sdk_batch,
    sdk_discover,
    sdk_run,
    valid_example_input,
)


def _results_by_id(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = payload.get("results")
    assert isinstance(rows, list), f"Missing results list in batch payload: {payload}"
    by_id: dict[str, dict[str, Any]] = {}
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get("id"), str):
            res = row.get("result")
            by_id[row["id"]] = res if isinstance(res, dict) else {}
    return by_id


@pytest.mark.asyncio
async def test_T4_01_cold_start_discovery_to_multi_tradition_natal_batch(
    rest_client: TestClient,
    mcp_client: Client,
) -> None:
    """T4-01: Cold-start discover(summary -> brief) -> multi-tradition natal batch across REST/MCP/CLI."""
    disc_sum = sdk_discover(detail="summary")
    assert disc_sum.ok and compact_json_bytes(disc_sum.payload) <= 16384

    disc_brief = sdk_discover(tools=SEVEN_BENCHMARK_TOOLS, detail="brief")
    assert disc_brief.ok and compact_json_bytes(disc_brief.payload) <= 12288
    brief_by_tool = {
        entry["tool"]: entry
        for entry in extract_discovery_entries(disc_brief.payload)
        if isinstance(entry.get("tool"), str)
    }
    guolao_shape = (brief_by_tool.get("guolao_chart") or {}).get("output_shape")
    assert isinstance(guolao_shape, dict) and "summary" not in guolao_shape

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
        "as_of": CANONICAL_AS_OF,
        "calls": [
            {"id": "bazi", "tool": "bazi_birth_chart", "subject": "alpha"},
            {"id": "ziwei", "tool": "ziwei_birth_chart", "subject": "alpha"},
            {"id": "astro", "tool": "astrology_chart", "subject": "alpha"},
            {
                "id": "vedic",
                "tool": "vedic_chart",
                "subject": "alpha",
                "include": ["d10"],
            },
            {"id": "guolao", "tool": "guolao_chart", "subject": "alpha"},
        ],
    }

    r_rest = rest_batch(rest_client, batch_payload)
    r_mcp = await mcp_batch(mcp_client, batch_payload)
    r_cli = cli_batch(batch_payload)

    for sname, out in [("rest", r_rest), ("mcp", r_mcp), ("cli", r_cli)]:
        assert out.ok, f"T4-01 batch failed on {sname}: {out.payload}"
        assert out.payload.get("succeeded") == 5

    norm = normalize_for_parity(r_rest.payload)
    assert normalize_for_parity(r_mcp.payload) == norm
    assert normalize_for_parity(r_cli.payload) == norm

    by_id = _results_by_id(r_rest.payload)
    for req_id in ("bazi", "vedic", "guolao"):
        assert (
            req_id in by_id
        ), f"Missing '{req_id}' in batch results: {sorted(by_id.keys())}"
    assert "four_pillars" in by_id["bazi"] and "bazi_birth" not in by_id["bazi"]
    vedic_charts = (by_id["vedic"].get("vedic_chart") or {}).get("charts")
    assert isinstance(
        vedic_charts, dict
    ), f"Missing vedic_chart.charts: {by_id['vedic']}"
    assert set(vedic_charts.keys()) == {"D1", "D10"}
    vedic_summary = by_id["vedic"].get("summary")
    assert (
        isinstance(vedic_summary, str)
        and "D10" in vedic_summary
        and "D9" not in vedic_summary
    )
    assert not find_non_snake_case_keys(by_id["guolao"], allow_chart_codes=False)


def test_T4_02_annual_and_monthly_timing_deep_dive_batch() -> None:
    """T4-02: Annual & monthly timing deep dive via batch stays compact and structurally unified."""
    out = sdk_batch(
        [
            {"id": "bazi_y", "tool": "bazi_yearly_timing", "subject": "alpha"},
            {
                "id": "bazi_m",
                "tool": "bazi_monthly_timing",
                "subject": "alpha",
                "arguments": {"analysis_month": 1, "scan_months": 12},
            },
            {
                "id": "ziwei_t",
                "tool": "ziwei_timing",
                "subject": "alpha",
                "arguments": {
                    "window_start": "2026-01-01",
                    "window_end": "2027-12-31",
                },
            },
            {
                "id": "transit_30d",
                "tool": "transit_chart",
                "subject": "alpha",
                "arguments": {
                    "window_start": "2026-10-01",
                    "window_end": "2026-10-31",
                },
            },
        ],
        subjects={"alpha": dict(BATCH_SUBJECT_ALPHA)},
        context={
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
        as_of=CANONICAL_AS_OF,
    )
    assert out.ok, f"T4-02 timing batch failed: {out.payload}"
    assert out.payload.get("succeeded") == 4
    by_id = _results_by_id(out.payload)
    for req_id in ("bazi_m", "ziwei_t", "transit_30d"):
        assert req_id in by_id, f"Missing '{req_id}' in batch results"

    assert compact_json_bytes(by_id["bazi_m"]) <= 18432
    monthly_timeline = by_id["bazi_m"].get("monthly_timeline")
    assert isinstance(monthly_timeline, list) and len(monthly_timeline) == 12
    assert all(
        isinstance(m, dict)
        and "shensha" in m
        and isinstance(m.get("interactions"), dict)
        and "dayun" in m["interactions"]
        and "liunian" in m["interactions"]
        for m in monthly_timeline
    )

    assert compact_json_bytes(by_id["ziwei_t"]) <= 10240
    assert isinstance(
        (by_id["ziwei_t"].get("ziwei_horoscope") or {}).get("scopes"), dict
    )

    assert compact_json_bytes(by_id["transit_30d"]) <= 16384
    tc = by_id["transit_30d"].get("transit_chart") or by_id["transit_30d"]
    assert isinstance(tc, dict)
    assert isinstance(tc.get("ingresses"), list) and tc["ingresses"]
    hits = tc.get("exact_hits") if "exact_hits" in tc else tc.get("aspect_events")
    assert isinstance(hits, list) and hits


def test_T4_03_windowed_predictive_drill_down_without_wildcard_include() -> None:
    """T4-03: Agent uses brief evidence_views + windows without include=['*']."""
    disc = sdk_discover(
        tools=[
            "vedic_chart",
            "vimshottari_dasha",
            "zodiacal_releasing",
            "primary_directions",
        ],
        detail="brief",
    )
    assert disc.ok, f"T4-03 brief discovery failed: {disc.payload}"
    assert compact_json_bytes(disc.payload) <= 12288
    by_tool = {
        entry["tool"]: entry
        for entry in extract_discovery_entries(disc.payload)
        if isinstance(entry.get("tool"), str)
    }
    assert "d10" in ((by_tool.get("vedic_chart") or {}).get("evidence_views") or {})
    zr_views = (by_tool.get("zodiacal_releasing") or {}).get("evidence_views") or {}
    assert isinstance(zr_views, dict) and zr_views
    zr_view_names = [k for k in zr_views if k != "_more_views"]
    assert zr_view_names
    zr_view = zr_view_names[0]

    vd_out = sdk_run(
        "vimshottari_dasha",
        {
            **ASTRO_NO_GENDER_PROFILE,
            "dasha_depth": 3,
            "window_start": "2025-01-01",
            "window_end": "2028-12-31",
        },
    )
    assert vd_out.ok
    vd_timeline = (vd_out.payload.get("vimshottari") or {}).get("timeline") or []
    assert isinstance(vd_timeline, list) and any(
        isinstance(ad, dict) and ad.get("pratyantardashas")
        for md in vd_timeline
        if isinstance(md, dict)
        for ad in (md.get("antardashas") or [])
    )

    zr_out = sdk_run(
        "zodiacal_releasing",
        {
            **WESTERN_BIRTH_PROFILE,
            "window_start": "2025-01-01",
            "window_end": "2030-12-31",
        },
        include=[zr_view],
    )
    assert zr_out.ok and compact_json_bytes(zr_out.payload) <= 16384

    vedic_out = sdk_run("vedic_chart", ASTRO_NO_GENDER_PROFILE, include=["d10"])
    assert vedic_out.ok and compact_json_bytes(vedic_out.payload) <= 20480
    vedic_charts = (vedic_out.payload.get("vedic_chart") or {}).get("charts")
    assert isinstance(vedic_charts, dict) and set(vedic_charts.keys()) == {"D1", "D10"}


def test_T4_04_two_person_compatibility_and_relationship_workflow() -> None:
    """T4-04: Two-person compatibility batch across bazi_compatibility, sukuyo_compatibility, relationship_chart."""
    out = sdk_batch(
        [
            {
                "id": "bazi_comp",
                "tool": "bazi_compatibility",
                "subjects": ["alice", "bob"],
            },
            {
                "id": "sukuyo_comp",
                "tool": "sukuyo_compatibility",
                "subjects": ["alice", "bob"],
            },
            {
                "id": "rel_chart",
                "tool": "relationship_chart",
                "subjects": ["alice", "bob"],
                "arguments": {"relative_mode": "influence"},
            },
        ],
        subjects={"alice": dict(BATCH_SUBJECT_ALPHA), "bob": dict(BATCH_SUBJECT_BETA)},
        as_of=CANONICAL_AS_OF,
    )
    assert out.ok, f"T4-04 compatibility batch failed: {out.payload}"
    assert out.payload.get("succeeded") == 3
    by_id = _results_by_id(out.payload)
    for req_id in ("bazi_comp", "sukuyo_comp", "rel_chart"):
        assert req_id in by_id, f"Missing '{req_id}' in batch results"
        assert not find_non_snake_case_keys(by_id[req_id], allow_chart_codes=False)
    assert not find_chinese_keys(by_id["bazi_comp"])
    assert isinstance(by_id["sukuyo_comp"].get("summary"), str)
    assert isinstance(by_id["rel_chart"].get("summary"), str)
    aspects = by_id["rel_chart"].get("synastry_aspects")
    assert (
        isinstance(aspects, list) and len(aspects) > 0
    ), f"Expected non-empty synastry_aspects in rel_chart: {sorted(by_id['rel_chart'].keys())}"
    for asp in aspects:
        assert isinstance(asp, dict) and {"source", "target", "aspect", "orb"}.issubset(
            asp.keys()
        )


@pytest.mark.asyncio
async def test_T4_05_residential_fengshui_election_and_divination_workflow(
    rest_client: TestClient,
    mcp_client: Client,
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T4-05: place_lookup -> fengshui_assess -> evaluate_election_time -> liuyao drill-down with parity."""
    place_out = sdk_run("place_lookup", {"query": "北京", "limit": 5})
    assert place_out.ok, f"place_lookup failed: {place_out.payload}"

    fs_args = valid_example_input(
        "fengshui_assess", full_catalog_specs["fengshui_assess"]
    )
    el_args = valid_example_input(
        "evaluate_election_time", full_catalog_specs["evaluate_election_time"]
    )
    ly_args = valid_example_input("liuyao", full_catalog_specs["liuyao"])

    batch_payload = {
        "as_of": CANONICAL_AS_OF,
        "calls": [
            {"id": "fengshui", "tool": "fengshui_assess", "arguments": fs_args},
            {"id": "election", "tool": "evaluate_election_time", "arguments": el_args},
            {"id": "liuyao_def", "tool": "liuyao", "arguments": ly_args},
            {
                "id": "liuyao_inc",
                "tool": "liuyao",
                "arguments": ly_args,
                "include": ["line_reading"],
            },
        ],
    }
    r_rest = rest_batch(rest_client, batch_payload)
    r_mcp = await mcp_batch(mcp_client, batch_payload)
    r_cli = cli_batch(batch_payload)

    for sname, out in [("rest", r_rest), ("mcp", r_mcp), ("cli", r_cli)]:
        assert (
            out.ok and out.payload.get("succeeded") == 4
        ), f"T4-05 failed on {sname}: {out.payload}"

    assert normalize_for_parity(r_mcp.payload) == normalize_for_parity(r_rest.payload)
    assert normalize_for_parity(r_cli.payload) == normalize_for_parity(r_rest.payload)

    by_id = _results_by_id(r_rest.payload)
    for req_id in ("fengshui", "election", "liuyao_def", "liuyao_inc"):
        assert req_id in by_id
    assert not find_non_snake_case_keys(by_id["fengshui"], allow_chart_codes=False)
    assert isinstance(by_id["election"].get("summary"), str)
    liuyao_summary = by_id["liuyao_def"].get("summary")
    assert isinstance(liuyao_summary, str) and "伏神" not in liuyao_summary
    liuyao_inc_evidence = by_id["liuyao_inc"].get("liuyao_evidence")
    assert isinstance(liuyao_inc_evidence, dict) and liuyao_inc_evidence.get(
        "hidden_spirits"
    )
    liuyao_inc_summary = by_id["liuyao_inc"].get("summary")
    assert isinstance(liuyao_inc_summary, str) and "伏神" in liuyao_inc_summary


def test_T4_06_unknown_birth_time_consultation_workflow(
    full_catalog_specs: dict[str, dict[str, Any]],
) -> None:
    """T4-06: 4 birth_time_unknown tools succeed in batch; meihua_time_cast truthful; ziwei rejects."""
    unknown_subject: dict[str, Any] = {
        "name": "UnknownHourDemo",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_time_unknown": True,
        "timezone": "Asia/Shanghai",
        "birth_place": "Beijing",
        "birth_longitude": 116.4074,
    }
    out = sdk_batch(
        [
            {"id": "bazi_ov", "tool": "bazi_overview", "subject": "u"},
            {"id": "bazi_bc", "tool": "bazi_birth_chart", "subject": "u"},
            {"id": "bazi_tm", "tool": "bazi_timing", "subject": "u"},
            {"id": "liuren_yt", "tool": "liuren_yearly_timing", "subject": "u"},
            {
                "id": "meihua",
                "tool": "meihua_time_cast",
                "arguments": valid_example_input(
                    "meihua_time_cast", full_catalog_specs["meihua_time_cast"]
                ),
            },
        ],
        subjects={"u": unknown_subject},
        context={
            "year": 2026,
            "month": 10,
            "day": 12,
            "hour": 12,
            "minute": 0,
            "timezone": "Asia/Shanghai",
        },
        as_of=CANONICAL_AS_OF,
    )
    assert out.ok, f"T4-06 batch failed: {out.payload}"
    assert out.payload.get("succeeded") == 5, f"Expected all 5 succeeded: {out.payload}"
    by_id = _results_by_id(out.payload)
    for tid in ("bazi_ov", "bazi_bc", "bazi_tm"):
        assert tid in by_id
        assert (by_id[tid].get("person_info") or {}).get("gender") == "unknown"
        assert (by_id[tid].get("four_pillars") or {}).get("hour") is None
    assert "liuren_yt" in by_id and "meihua" in by_id
    assert not find_non_snake_case_keys(by_id["liuren_yt"], allow_chart_codes=False)
    meihua_summary = by_id["meihua"].get("summary")
    assert isinstance(meihua_summary, str) and "经文参照" not in meihua_summary

    zw_reject = sdk_run(
        "ziwei_birth_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_time_unknown": True,
        },
    )
    assert_validation_error(zw_reject, expected_status=422)
