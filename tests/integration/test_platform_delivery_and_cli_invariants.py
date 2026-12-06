"""Cross-surface invariants for batch overrides, discovery immutability, delivery alerts, OpenAPI, and CLI."""

from __future__ import annotations

import asyncio
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

import fatebridge
from fatebridge import api
from fatebridge import cli as cli_module
from fatebridge import fetch_data
from fatebridge.application.columnar import decode_columnar, encode_columnar
from fatebridge.core import de440_solar
from fatebridge.core.ephemeris_download import ALL_DATASETS
from fatebridge.diagnostics import diagnose
from fatebridge.mcp_server import create_mcp_app
from fatebridge.transports.http_runtime import (
    ApiKeyAuthenticator,
    build_readiness_payload,
)

_MALE_BEIJING: dict[str, Any] = {
    "gender": "male",
    "birth_year": 1990,
    "birth_month": 5,
    "birth_day": 15,
    "birth_hour": 10,
    "birth_minute": 30,
    "birth_timezone": "Asia/Shanghai",
    "birth_place": "北京",
}


def _run_cli_json(argv: list[str]) -> tuple[int, dict[str, Any]]:
    buf = StringIO()
    with redirect_stdout(buf):
        code = cli_module.run(argv)
    return code, json.loads(buf.getvalue())


def _external_schema_refs(node: object) -> list[str]:
    refs: list[str] = []
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and not ref.startswith("#/$defs/"):
            refs.append(ref)
        for val in node.values():
            refs.extend(_external_schema_refs(val))
    elif isinstance(node, list):
        for item in node:
            refs.extend(_external_schema_refs(item))
    return refs


# ---------------------------------------------------------------------------
# Batch execution
# ---------------------------------------------------------------------------


def test_batch_place_override_updates_coordinates_and_timezone() -> None:
    """Overriding birth_place per call recomputes longitude/latitude/timezone atomically."""
    subject = {
        "gender": "male",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_place": "北京",
    }
    direct = fatebridge.run(
        "bazi_birth_chart",
        {**subject, "birth_place": "纽约"},
        include=["audit"],
    )
    batched = fatebridge.batch(
        [
            {
                "id": "ny_override",
                "tool": "bazi_birth_chart",
                "subject": "p1",
                "arguments": {"birth_place": "纽约"},
                "include": ["audit"],
            }
        ],
        subjects={"p1": subject},
    )
    row = batched["results"][0]
    assert row["ok"] is True
    assert row["result"]["four_pillars"]["hour"] == direct["four_pillars"]["hour"]
    assert row["result"]["person_info"]["birth_timezone"] == "America/New_York"


def test_batch_unknown_birth_time_blocks_defaults_backfill() -> None:
    """Subject birth_time_unknown=true prevents defaults.birth_hour from leaking into BaZi or Western."""
    resp = fatebridge.batch(
        [
            {"id": "bz", "tool": "bazi_birth_chart", "subject": "p1"},
            {"id": "wst", "tool": "astrology_chart", "subject": "p1"},
            {
                "id": "zr",
                "tool": "hellenistic_timing",
                "subject": "p1",
                "arguments": {"technique": "zodiacal_releasing"},
            },
        ],
        subjects={
            "p1": {
                "gender": "male",
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_time_unknown": True,
                "birth_place": "北京",
            }
        },
        defaults={"birth_hour": 10},
    )
    by_id = {r["id"]: r for r in resp["results"]}
    assert by_id["bz"]["ok"] is True
    assert by_id["bz"]["result"]["coverage"]["mode"] == "three_pillars_hour_unknown"
    assert "day" in by_id["bz"]["result"]["coverage"]["boundary_sensitive_pillars"]
    assert by_id["wst"]["ok"] is True
    assert by_id["wst"]["result"]["status"] == "partial"
    assert by_id["wst"]["result"]["angles"] is None
    assert by_id["zr"]["ok"] is False
    assert by_id["zr"]["error"]["error_code"] == "validation_error"


def test_batch_true_solar_cache_order_and_stop_on_error() -> None:
    """Business cache distinguishes omitted vs explicit use_true_solar_time and obeys stop_on_error."""
    subject = {
        "gender": "male",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_timezone": "Asia/Shanghai",
    }
    res = fatebridge.batch(
        [
            {"id": "implicit", "tool": "bazi_birth_chart", "subject": "p1"},
            {
                "id": "explicit",
                "tool": "bazi_birth_chart",
                "subject": "p1",
                "arguments": {"use_true_solar_time": True},
            },
            {"id": "tail", "tool": "bazi_birth_chart", "subject": "p1"},
        ],
        subjects={"p1": subject},
        stop_on_error=True,
    )
    assert res["status"] == "partial_error"
    assert [r["id"] for r in res["results"]] == ["implicit", "explicit"]
    assert res["results"][0]["ok"] is True
    assert res["results"][1]["ok"] is False
    assert res["results"][1]["error"]["error_code"] == "validation_error"


def test_batch_shorthand_merged_without_dropping_fine_components() -> None:
    """Consistent birth_time+birth_hour and birth_date+birth_year preserve minute/second/month/day."""
    direct = fatebridge.run(
        "bazi_birth_chart",
        {
            "gender": "male",
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 37,
            "birth_second": 45,
            "birth_place": "北京",
            "use_true_solar_time": True,
        },
    )
    batched = fatebridge.batch(
        [{"id": "c1", "tool": "bazi_birth_chart", "subject": "p1"}],
        subjects={
            "p1": {
                "gender": "male",
                "birth_date": "1990-05-15",
                "birth_year": 1990,
                "birth_time": "10:37:45",
                "birth_hour": 10,
                "birth_place": "北京",
                "use_true_solar_time": True,
            }
        },
    )
    assert batched["results"][0]["ok"] is True
    assert batched["results"][0]["result"]["four_pillars"] == direct["four_pillars"]


def test_batch_context_dst_fold_and_gap_rejected_consistently() -> None:
    """Shared context detects both DST fold ambiguity and spring gap consistently across tools."""
    fold = fatebridge.batch(
        [
            {"id": "qm", "tool": "qimen"},
            {
                "id": "fs",
                "tool": "fengshui_flying_stars",
                "arguments": {"scope": "monthly"},
            },
        ],
        context={
            "analysis_year": 2026,
            "analysis_month": 11,
            "analysis_day": 1,
            "analysis_hour": 1,
            "analysis_minute": 30,
            "analysis_timezone": "America/New_York",
        },
    )
    assert all(
        not r["ok"] and r["error"]["error_code"] == "validation_error"
        for r in fold["results"]
    )

    gap = fatebridge.batch(
        [
            {"id": "qm", "tool": "qimen"},
            {
                "id": "fs",
                "tool": "fengshui_flying_stars",
                "arguments": {"scope": "monthly"},
            },
        ],
        context={
            "analysis_year": 2026,
            "analysis_month": 3,
            "analysis_day": 8,
            "analysis_hour": 2,
            "analysis_minute": 30,
            "analysis_timezone": "America/New_York",
        },
    )
    assert all(
        not r["ok"] and r["error"]["error_code"] == "validation_error"
        for r in gap["results"]
    )


# ---------------------------------------------------------------------------
# Discovery & delivery
# ---------------------------------------------------------------------------


def test_discovery_brief_profile_immutable_across_queries() -> None:
    """Querying canping (+08:00) never mutates bazi_compatibility or relationship_chart profiles."""
    compat_before = fatebridge.discover(tool="bazi_compatibility")["shared_profiles"]
    rel_before = fatebridge.discover(tool="relationship_chart")["shared_profiles"]
    fatebridge.discover(tool="canping")
    fatebridge.discover(tool="bazi_birth_chart")
    compat_after = fatebridge.discover(tool="bazi_compatibility")["shared_profiles"]
    rel_after = fatebridge.discover(tool="relationship_chart")["shared_profiles"]
    assert compat_before == compat_after
    assert rel_before == rel_after
    assert "+08:00" not in compat_after.get("pair_birth_clock", "")


def test_receipt_subfields_preserve_alerts_and_batch_out_truncated_count(
    tmp_path: Path,
) -> None:
    """Requesting run_metadata.* keeps frozen-clock/seed alerts; --out counts aspect truncation."""
    batch_timing = fatebridge.batch(
        [
            {
                "id": "bt",
                "tool": "bazi_timing",
                "subject": "p1",
                "fields": ["dayun", "run_metadata.run_id"],
            }
        ],
        subjects={"p1": _MALE_BEIJING},
    )
    assert "as_of" in batch_timing
    bt_meta = batch_timing["results"][0]["result"]["run_metadata"]
    assert "current_time_frozen" in bt_meta["warnings"]

    ly = fatebridge.run(
        "liuyao",
        {
            "method": "coin",
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 12,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "+08:00",
            "analysis_longitude": 116.4074,
            "analysis_latitude": 39.9042,
        },
        fields=["run_metadata.engine"],
    )
    assert isinstance(ly["run_metadata"]["replay_overrides"]["seed"], int)

    req_path = tmp_path / "transit_req.json"
    out_path = tmp_path / "transit_out.json"
    req_path.write_text(
        json.dumps(
            {
                "subjects": {
                    "p1": {
                        "birth_year": 1990,
                        "birth_month": 5,
                        "birth_day": 15,
                        "birth_hour": 10,
                        "birth_minute": 30,
                        "birth_timezone": "Asia/Shanghai",
                        "birth_longitude": 116.4074,
                        "birth_latitude": 39.9042,
                    }
                },
                "calls": [
                    {
                        "id": "tr",
                        "tool": "transit_chart",
                        "subject": "p1",
                        "arguments": {
                            "window_start": "2026-10-01",
                            "window_end": "2026-12-31",
                            "max_hits": 1,
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    code, receipt = _run_cli_json(
        ["batch", "--request-file", str(req_path), "--out", str(out_path)]
    )
    assert code == 0
    assert receipt["summary"]["truncated_count"] == 1
    assert receipt["calls"][0]["truncated"] is True


def test_liuyao_unseeded_validation_error_preserves_replay_seed() -> None:
    """Failed unseeded liuyao returns replay_overrides.seed so fixing focus_kinship replays cleanly."""
    base_args: dict[str, Any] = {
        "method": "coin",
        "analysis_year": 2026,
        "analysis_month": 10,
        "analysis_day": 12,
        "analysis_hour": 12,
        "analysis_minute": 0,
        "analysis_timezone": "+08:00",
        "analysis_longitude": 116.4074,
        "analysis_latitude": 39.9042,
        "focus_line": 1,
        "focus_kinship": "parent",
    }
    first = fatebridge.run("liuyao", base_args)
    if first.get("error_code") == "validation_error":
        seed = first["run_metadata"]["replay_overrides"]["seed"]
        replay = fatebridge.run(
            "liuyao",
            {**base_args, "seed": seed},
        )
        assert replay["error_code"] == "validation_error"
        assert replay["issues"] == first["issues"]
        expected = first["issues"][0]["constraints"]["expected"]
        fixed = fatebridge.run(
            "liuyao",
            {**base_args, "seed": seed, "focus_kinship": expected},
        )
        assert "error_code" not in fixed


# ---------------------------------------------------------------------------
# Domain time & location
# ---------------------------------------------------------------------------


def test_ziwei_timing_cny_boundary_uses_local_timezone() -> None:
    """ziwei_timing window_start/end near Asia/Shanghai CNY includes 甲辰 month 1."""
    res = fatebridge.run(
        "ziwei_timing",
        {
            **_MALE_BEIJING,
            "analysis_year": 2024,
            "analysis_month": 2,
            "analysis_day": 10,
            "analysis_hour": 0,
            "analysis_minute": 30,
            "window_start": "2024-02-10T00:29:00+08:00",
            "window_end": "2024-02-10T00:31:00+08:00",
        },
        include=["yearly_list", "monthly_list"],
    )
    assert any(item["year_ganzhi"] == "甲辰" for item in res["yearly_list"])
    assert any(item["lunar_month"] == 1 for item in res["monthly_list"])


def test_bazi_daily_timing_respects_day_rollover_at_23() -> None:
    """At Beijing 2024-02-09 23:30 under day_rollover_at_23, daily_timeline marks 甲辰."""
    res = fatebridge.run(
        "bazi_timing",
        {
            "scope": "daily",
            **_MALE_BEIJING,
            "birth_longitude": 116.4074,
            "analysis_year": 2024,
            "analysis_month": 2,
            "analysis_day": 9,
            "analysis_hour": 23,
            "analysis_minute": 30,
            "window_start": "2024-02-09",
            "window_end": "2024-02-10",
        },
        include=["daily_timeline"],
    )
    assert res["liuri"]["pillar"] == "甲辰"
    matching = [item for item in res["daily_timeline"] if item["pillar"] == "甲辰"]
    assert matching
    assert matching[0]["start"] == "2024-02-09T23:00:00+08:00"


def test_transit_chart_honors_birth_second_and_utc_offset() -> None:
    """transit_chart propagates birth_second, validates birth_utc_offset, and disambiguates DST fold."""
    base = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_timezone": "America/New_York",
        "birth_place": "纽约",
        "analysis_year": 2026,
        "analysis_month": 10,
        "analysis_day": 14,
        "analysis_hour": 12,
        "analysis_minute": 0,
    }
    r0 = fatebridge.run("transit_chart", {**base, "birth_second": 0})
    r59 = fatebridge.run("transit_chart", {**base, "birth_second": 59})
    assert r0["aspects"] != r59["aspects"]

    bad_off = fatebridge.run("transit_chart", {**base, "birth_utc_offset": "+01:00"})
    assert bad_off["error_code"] == "validation_error"

    fold_ok = fatebridge.run(
        "transit_chart",
        {
            "birth_year": 1990,
            "birth_month": 10,
            "birth_day": 28,
            "birth_hour": 1,
            "birth_minute": 30,
            "birth_timezone": "America/New_York",
            "birth_utc_offset": "-05:00",
            "birth_place": "纽约",
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 14,
            "analysis_hour": 12,
            "analysis_minute": 0,
        },
    )
    assert "error_code" not in fold_ok


def test_fengshui_assess_preserves_top_level_timezone() -> None:
    """Nested monthly query_at inherits top-level analysis_timezone rather than Asia/Shanghai."""
    base = {
        "house": {
            "object_id": "home",
            "facing_degrees": 180,
            "north_reference": "magnetic",
        },
        "occupants": [
            {"subject_id": "a", "effective_birth_year": 1990, "gender": "male"}
        ],
        "effective_year": 2024,
        "analysis_timezone": "America/New_York",
        "analysis_datetime": "2024-02-09T11:30:00-05:00",
    }
    without_monthly = fatebridge.run("fengshui_assess", base)
    with_monthly = fatebridge.run(
        "fengshui_assess",
        {**base, "monthly": {"analysis_datetime": "2024-02-09T11:30:00-05:00"}},
    )
    assert (
        without_monthly["layers"]["monthly_stars"]
        == with_monthly["layers"]["monthly_stars"]
    )


# ---------------------------------------------------------------------------
# OpenAPI, CLI & operational checks
# ---------------------------------------------------------------------------


def test_semantic_discovery_and_trimmed_mcp_batch_example(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """q='八字 时辰未知' surfaces three-pillar tools; trimmed MCP batch example has only exposed tools."""
    found = [row["tool"] for row in fatebridge.discover(q="八字 时辰未知")["tools"]]
    assert {
        "bazi_birth_chart",
        "bazi_timing",
    } <= set(found)

    monkeypatch.setenv("FATEBRIDGE_MCP_FAMILIES", "knowledge")

    async def _probe() -> dict[str, Any]:
        async with Client(create_mcp_app()) as client:
            disc = await client.call_tool("discover_tools", {"tool": "batch"})
            batch_example = disc.structured_content["tools"][0]["example_input"]
            res = await client.call_tool(
                "run_batch", batch_example, raise_on_error=False
            )
            return res.structured_content

    out = asyncio.run(_probe())
    assert out["status"] == "ok"


def test_openapi_window_policy_and_standalone_full_schemas() -> None:
    """OpenAPI exposes x-window-policy; multi-tool detail='full' emits standalone schemas."""
    client = TestClient(api.app)
    schema = client.get("/openapi.json").json()
    monthly_ref = schema["paths"]["/api/fengshui/flying-stars"]["post"]["requestBody"][
        "content"
    ]["application/json"]["schema"]["$ref"]
    comp_name = monthly_ref.split("/")[-1]
    assert "x-window-policy" in schema["components"]["schemas"][comp_name]

    full = fatebridge.discover(
        tools=["bazi_birth_chart", "ziwei_birth_chart"], detail="full"
    )
    for entry in full["tools"]:
        assert not _external_schema_refs(entry["input_schema"])


def test_cli_args_lunar_tz_and_empty_wildcard_projection(tmp_path: Path) -> None:
    """CLI handles 12e1 raw string, negative UTC offset, --is-diurnal null, lunar TZ, and empty [].*.leaf."""
    c_cli, r_cli = _run_cli_json(
        [
            "suzhan",
            "--analysis-year",
            "2025",
            "--analysis-month",
            "3",
            "--analysis-day",
            "4",
            "--analysis-hour",
            "12",
            "--analysis-minute",
            "0",
            "--analysis-timezone",
            "+08:00",
            "--analysis-latitude",
            "31.2304",
            "--analysis-longitude",
            "12e1",
            "--natal-mansion",
            "奎",
            "--activity",
            "marriage",
        ]
    )
    assert c_cli == 0
    r_sdk = fatebridge.run(
        "suzhan",
        {
            "analysis_year": 2025,
            "analysis_month": 3,
            "analysis_day": 4,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "+08:00",
            "analysis_latitude": 31.2304,
            "analysis_longitude": "12e1",
            "natal_mansion": "奎",
            "activity": "marriage",
        },
    )
    assert (
        r_cli["analysis_context"]["longitude"] == r_sdk["analysis_context"]["longitude"]
    )

    c_off, r_off = _run_cli_json(
        [
            "bazi_birth_chart",
            "--birth-year",
            "1990",
            "--birth-month",
            "10",
            "--birth-day",
            "28",
            "--birth-hour",
            "1",
            "--birth-minute",
            "30",
            "--birth-timezone",
            "America/New_York",
            "--birth-utc-offset",
            "-05:00",
            "--gender",
            "male",
        ]
    )
    assert c_off == 0 and "four_pillars" in r_off

    jk_req = tmp_path / "jinkou.json"
    jk_req.write_text(
        json.dumps(
            {
                "analysis_year": 2026,
                "analysis_month": 10,
                "analysis_day": 12,
                "analysis_hour": 12,
                "analysis_minute": 0,
                "analysis_timezone": "-05:00",
                "is_diurnal": True,
            }
        ),
        encoding="utf-8",
    )
    c_jk, r_jk = _run_cli_json(
        ["jinkou", "--request-file", str(jk_req), "--is-diurnal", "null"]
    )
    assert c_jk == 0
    assert r_jk["overview"]["diurnal_mode"] == "clock"

    lunar = fatebridge.run(
        "lunar_calendar_time",
        {
            "analysis_year": 2024,
            "analysis_month": 2,
            "analysis_day": 9,
            "analysis_hour": 11,
            "analysis_minute": 30,
            "analysis_timezone": "America/New_York",
        },
    )
    assert lunar["lunar_calendar"]["solar_datetime"].startswith("2024-02-10")
    assert lunar["lunar_calendar"]["timezone"] == "+08:00"

    empty_hits = fatebridge.run(
        "transit_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4074,
            "birth_latitude": 39.9042,
            "window_start": "2026-10-14T12:00:00+08:00",
            "window_end": "2026-10-14T12:01:00+08:00",
            "transit_bodies": ["pluto"],
        },
        fields=["aspect_events.*.peak_at"],
    )
    assert empty_hits["aspect_events"] == []


def test_cli_read_and_columnar_bijectivity(tmp_path: Path) -> None:
    """read supports views, audit, mixed-batch errors, duplicate IDs, and literal {_cols,_rows} objects."""
    batch_file = tmp_path / "dup.json"
    batch_file.write_text(
        json.dumps(
            {
                "status": "partial_error",
                "succeeded": 2,
                "failed": 1,
                "results": [
                    {
                        "id": "same",
                        "tool": "gua_lookup",
                        "ok": True,
                        "result": {"hexagram": {"name": "乾"}},
                    },
                    {
                        "id": "same",
                        "tool": "gua_lookup",
                        "ok": True,
                        "result": {"hexagram": {"name": "坤"}},
                    },
                    {
                        "id": "bad",
                        "tool": "missing_tool",
                        "ok": False,
                        "error": {
                            "error": "unknown",
                            "error_code": "unknown_tool",
                            "retryable": False,
                        },
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    c_all, d_all = _run_cli_json(["read", str(batch_file)])
    assert c_all == 0
    assert d_all["same"]["hexagram"]["name"] == "乾"
    assert d_all["gua_lookup#1"]["hexagram"]["name"] == "坤"

    c_one, d_one = _run_cli_json(["read", str(batch_file), "same"])
    assert c_one == 0 and d_one["hexagram"]["name"] == "乾"
    c_two, d_two = _run_cli_json(["read", str(batch_file), "gua_lookup#1"])
    assert c_two == 0 and d_two["hexagram"]["name"] == "坤"

    c_mix, d_mix = _run_cli_json(["read", str(batch_file), "--fields", "hexagram"])
    assert c_mix == 0
    assert d_mix["bad"]["error_code"] == "unknown_tool"

    zw_file = tmp_path / "ziwei_full.json"
    zw_full = fatebridge.run(
        "ziwei_timing", {**_MALE_BEIJING, "analysis_year": 2026}, include=["*"]
    )
    zw_file.write_text(json.dumps(zw_full), encoding="utf-8")
    c_mut, d_mut = _run_cli_json(["read", str(zw_file), "--fields", "mutagen_links"])
    assert c_mut == 0 and "scopes" in d_mut and "birth_info" not in d_mut
    c_aud, d_aud = _run_cli_json(["read", str(zw_file), "--fields", "audit"])
    assert c_aud == 0 and "scopes" not in d_aud and d_aud

    # Single-tool slimmed JSON without run_metadata.tool_name needs --tool for view names,
    # never guesses from display field analysis_type, and still supports concrete paths without --tool.
    qimen_file = tmp_path / "qimen_hidden_stems.json"
    qimen_payload = fatebridge.run(
        "qimen",
        {
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 12,
            "analysis_hour": 10,
            "analysis_timezone": "Asia/Shanghai",
            "analysis_place": "北京",
        },
        include=["hidden_stems"],
        as_of="2026-10-12T02:00:00Z",
    )
    qimen_file.write_text(json.dumps(qimen_payload), encoding="utf-8")
    c_qm_path, d_qm_path = _run_cli_json(
        [
            "read",
            str(qimen_file),
            "--fields",
            "hidden_stems_palace_map",
            "ju_decision",
            "fushi_hexagram",
        ]
    )
    assert c_qm_path == 0 and "hidden_stems_palace_map" in d_qm_path
    c_qm_view, d_qm_view = _run_cli_json(
        ["read", str(qimen_file), "--tool", "qimen", "--fields", "hidden_stems"]
    )
    assert c_qm_view == 0 and d_qm_view == d_qm_path

    # Without --tool or run_metadata.tool_name, view names are not guessed via analysis_type.
    bazi_file = tmp_path / "bazi_no_meta.json"
    bazi_slim = fatebridge.run(
        "bazi_birth_chart", _MALE_BEIJING, include=["calendar_basis"]
    )
    bazi_slim.pop("run_metadata", None)
    bazi_slim["analysis_type"] = "bazi_birth_chart"
    bazi_file.write_text(json.dumps(bazi_slim), encoding="utf-8")
    c_no_guess, d_no_guess = _run_cli_json(
        ["read", str(bazi_file), "--fields", "calendar_basis"]
    )
    assert c_no_guess == 1
    assert d_no_guess["issues"][0]["code"] == "unknown_projection_path"
    c_with_tool, d_with_tool = _run_cli_json(
        [
            "read",
            str(bazi_file),
            "--tool",
            "bazi_birth_chart",
            "--fields",
            "calendar_basis",
        ]
    )
    assert c_with_tool == 0 and "calendar_context" in d_with_tool

    # Unknown or conflicting --tool fails cleanly with structured diagnostics.
    c_unk_tool, d_unk_tool = _run_cli_json(
        ["read", str(qimen_file), "--tool", "not_a_real_tool"]
    )
    assert c_unk_tool == 2 and d_unk_tool["error_code"] == "unknown_tool"
    c_conf_tool, d_conf_tool = _run_cli_json(
        ["read", str(zw_file), "--tool", "qimen", "--fields", "mutagen_links"]
    )
    assert c_conf_tool == 1
    assert d_conf_tool["issues"][0]["code"] == "conflicting_tool_name"

    # Literal {_cols, _rows} object vs record array remain distinct through encode/decode
    literal_obj = {"_cols": ["a", "b", "c"], "_rows": [[1, 2, 3], [4, 5, 6], [7, 8, 9]]}
    records = [
        {"a": 1, "b": 2, "c": 3},
        {"a": 4, "b": 5, "c": 6},
        {"a": 7, "b": 8, "c": 9},
    ]
    enc_lit = encode_columnar(literal_obj)
    enc_rec = encode_columnar(records)
    assert enc_lit != enc_rec
    assert decode_columnar(enc_lit) == literal_obj
    assert decode_columnar(enc_rec) == records


def test_uniform_errors_readiness_doctor_and_fetch_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Covers uniform error envelopes, /ready de440 check, doctor env forwarding, and fetch-data."""
    assert fatebridge.run(None)["error_code"] == "validation_error"  # type: ignore[arg-type]
    with pytest.raises(Exception) as disc_exc:
        fatebridge.discover(tool=[])  # type: ignore[arg-type]
    assert hasattr(disc_exc.value, "as_result")

    empty_tools_err = None
    try:
        fatebridge.discover(tools=[])
    except Exception as exc:
        empty_tools_err = exc.as_result()
    assert empty_tools_err is not None
    assert empty_tools_err["issues"][0]["path"] == "tools"

    rest = TestClient(api.app)
    assert rest.get("/nonexistent-route").json()["error_code"] == "not_found"
    assert (
        rest.get("/api/bazi/birth-chart").json()["error_code"] == "method_not_allowed"
    )

    async def _mcp_miss() -> dict[str, Any]:
        async with Client(create_mcp_app()) as client:
            r = await client.call_tool("run_calculaton", {}, raise_on_error=False)
            return r.structured_content

    mcp_res = asyncio.run(_mcp_miss())
    assert mcp_res["error_code"] == "unknown_tool"

    c_bad_user, r_bad_user = _run_cli_json(
        ["batch", "--request-file", "~fb_no_such_user_xyz/x.json"]
    )
    assert c_bad_user == 2
    assert r_bad_user["issues"][0]["code"] == "input_file_unreadable"

    bad_json = tmp_path / "corrupt.json"
    bad_json.write_text("{bad", encoding="utf-8")
    c_bad_json, r_bad_json = _run_cli_json(["batch", "--request-file", str(bad_json)])
    assert c_bad_json == 2
    assert r_bad_json["issues"][0]["code"] == "json_invalid"

    # /ready + doctor under explicit DE440 with missing data and auto-download disabled
    monkeypatch.setenv("FATEBRIDGE_HOME", str(tmp_path / "empty_home"))
    monkeypatch.setenv("FATEBRIDGE_DE440_SOLAR_DIR", str(tmp_path / "missing_de440"))
    monkeypatch.setenv("FATEBRIDGE_SOLAR_TERM_MODEL", "de440")
    monkeypatch.setenv("FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS", "false")
    de440_solar.cache_clear()
    readiness = build_readiness_payload(
        ApiKeyAuthenticator(header_name="X-API-Key", api_keys={})
    )
    assert readiness["status"] == "not_ready"
    assert readiness["checks"]["solar_term_model"]["ok"] is False
    doc = diagnose()
    assert doc["mcp_server"]["env"]["FATEBRIDGE_SOLAR_TERM_MODEL"] == "de440"

    # fetch-data Python 3.12 default choices fix + non-retryable conflict
    parser = fetch_data.build_fetch_data_parser()
    parsed = parser.parse_args(["--verify-only"])
    assert parsed.datasets == []
    assert set(ALL_DATASETS) >= {"de440_solar"}
    c_fd, r_fd = _run_cli_json(["fetch-data", "all", "--dest", str(tmp_path)])
    assert c_fd == 2
    assert r_fd["retryable"] is False


def test_failure_seed_and_delivery_error_metadata_hygiene(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Failed responses hide telemetry unless audit/* is requested, while preserving replay seeds/warnings."""
    from fatebridge.application import run_metadata
    from fatebridge.application.execution import execute_with_receipt, run_tool
    from fatebridge.core.receipt_models import RECEIPT_TELEMETRY_KEYS, RunMetadata
    from fatebridge.services.tool_catalog import get_spec

    liuyao_fail_args: dict[str, Any] = {
        "method": "coin",
        "analysis_year": 2026,
        "analysis_month": 10,
        "analysis_day": 12,
        "analysis_hour": 12,
        "analysis_minute": 0,
        "analysis_timezone": "+08:00",
        "analysis_longitude": 116.4074,
        "analysis_latitude": 39.9042,
        "focus_line": 1,
        "focus_kinship": "parent",
    }
    first = fatebridge.run("liuyao", liuyao_fail_args)
    if first.get("error_code") == "validation_error":
        meta = first["run_metadata"]
        assert isinstance(meta["replay_overrides"]["seed"], int)
        assert "random_seed_generated" in meta["warnings"]
        assert RECEIPT_TELEMETRY_KEYS.isdisjoint(meta)
        assert "omitted_views" not in meta

    audited_err = fatebridge.run("liuyao", liuyao_fail_args, include=["audit"])
    if audited_err.get("error_code") == "validation_error":
        audit_meta = audited_err["run_metadata"]
        assert isinstance(audit_meta["replay_overrides"]["seed"], int)
        assert {"run_id", "tool_name", "generated_at", "engine", "duration_ms"} <= set(
            audit_meta
        )

    # 2. run_tool delivery failure after execute_with_receipt preserves replay_overrides.seed & warnings
    liuyao_spec = get_spec("liuyao")
    assert liuyao_spec is not None
    delivery_err = run_tool(
        liuyao_spec,
        {
            "method": "coin",
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 12,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "+08:00",
            "analysis_longitude": 116.4074,
            "analysis_latitude": 39.9042,
        },
        fields=["nonexistent_field_xyz"],
    )
    assert delivery_err.failed is True
    d_meta = delivery_err.payload["run_metadata"]
    assert isinstance(d_meta["replay_overrides"]["seed"], int)
    assert "random_seed_generated" in d_meta["warnings"]
    assert RECEIPT_TELEMETRY_KEYS.isdisjoint(d_meta)

    # 3. execute_with_receipt receipt failure still preserves replay_overrides.seed
    req = liuyao_spec.request_model.model_validate(
        {
            "method": "coin",
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 12,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "+08:00",
            "analysis_longitude": 116.4074,
            "analysis_latitude": 39.9042,
        }
    )

    def _boom(*_args: object, **_kwargs: object) -> object:
        raise ValueError("simulated receipt failure")

    with monkeypatch.context() as mp:
        mp.setattr(RunMetadata, "model_validate", _boom)
        receipt_err = execute_with_receipt(liuyao_spec, req)
        assert receipt_err["error_code"] == "internal_error"
        assert isinstance(receipt_err["run_metadata"]["replay_overrides"]["seed"], int)
        assert "random_seed_generated" in receipt_err["run_metadata"]["warnings"]

    with monkeypatch.context() as mp:
        mp.setattr(run_metadata, "build_execution_metadata", _boom)
        builder_err = execute_with_receipt(liuyao_spec, req)
        assert builder_err["error_code"] == "internal_error"
        assert isinstance(builder_err["run_metadata"]["replay_overrides"]["seed"], int)
        assert "random_seed_generated" in builder_err["run_metadata"]["warnings"]

    # 4. Batch delivery error on clock-reading tool suppresses per-call and batch-root as_of
    batch_err = fatebridge.batch(
        subjects={"p1": dict(_MALE_BEIJING)},
        calls=[
            {
                "id": "bt",
                "tool": "bazi_timing",
                "subject": "p1",
                "fields": ["nonexistent_field_xyz"],
            }
        ],
    )
    assert batch_err["status"] == "error"
    assert "as_of" not in batch_err
    bt_err_meta = batch_err["results"][0]["error"]["run_metadata"]
    assert "current_time_frozen" in bt_err_meta["warnings"]
    assert bt_err_meta["clock_timezones"] == ["Asia/Shanghai"]
    assert "as_of" not in bt_err_meta
