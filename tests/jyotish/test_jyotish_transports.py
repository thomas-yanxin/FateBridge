"""Public Indian schemas, real REST/native MCP/CLI calls and same-run delivery."""

from __future__ import annotations

import asyncio
import json
from itertools import product
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

import fatebridge
import fatebridge.api as api
from fatebridge.application.description import describe_spec
from fatebridge.application.execution import execute_with_receipt
from fatebridge.cli import run
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.core.jyotish.dasha import YEAR_DAYS
from fatebridge.core.jyotish.vargas import SHODASHAVARGA_DIVISIONS
from fatebridge.core.requests.jyotish import VedicChartRequest, VimshottariDashaRequest
from fatebridge.services.tool_catalog import all_catalog
from tests.fixtures.surface_payloads import astro_payload
from tests.support.transports import cached_mcp_app, call_calculation

SPECS = {s.name: s for s in all_catalog()}
AS_OF = "2026-10-22T12:00:00+08:00"
SHARED_YEAR_BASES = ("sidereal_365_25636", "tropical_365_2425", "savana_360")


def call_surfaces(monkeypatch, capsys, key, payload, fields):
    spec = SPECS[key]
    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    options = {"as_of": AS_OF, "fields": fields}
    response = TestClient(api.app).post(
        spec.rest_path,
        json=payload,
        params=[
            ("as_of", AS_OF),
            *[("fields", f) for f in fields],
        ],
    )

    async def protocol():
        async with Client(cached_mcp_app()) as client:
            return await call_calculation(
                client, spec.name, {**payload, **options}, raise_on_error=False
            )

    protocol_result = asyncio.run(protocol())
    native = protocol_result.structured_content
    args = [spec.name]
    for name, value in payload.items():
        args += [
            "--" + name.replace("_", "-"),
            *([str(x) for x in value] if isinstance(value, list) else [str(value)]),
        ]
    args += ["--as-of", AS_OF, "--fields", *fields]
    capsys.readouterr()
    code = run(args)
    cli = json.loads(capsys.readouterr().out)
    assert response.status_code == 200, response.text
    assert not protocol_result.is_error, native
    assert code == 0, cli
    bodies = [
        {k: v for k, v in body.items() if k != "run_metadata"}
        for body in [response.json(), native, cli]
    ]
    assert bodies[0] == bodies[1] == bodies[2]
    return response.json()


def test_1960_sofa_time_context_across_three_real_surfaces(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    result = call_surfaces(
        monkeypatch,
        capsys,
        "vedic_chart",
        {
            **astro_payload(),
            "birth_year": 1960,
            "birth_month": 6,
            "birth_day": 15,
            "birth_hour": 12,
            "birth_minute": 34,
            "birth_timezone": "UTC",
        },
        ["profile"],
    )
    profile = result["profile"]
    assert profile["julian_day_utc"] is not None
    assert profile["time_scale_context"]["method"].startswith("SOFA_1960")


@pytest.mark.parametrize(
    "node_mode,basis", list(product(["mean", "true"], SHARED_YEAR_BASES))
)
def test_vimshottari_configurations_across_three_real_surfaces(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    node_mode: str,
    basis: str,
) -> None:
    payload = {
        **astro_payload(),
        "analysis_year": 2026,
        "analysis_month": 10,
        "analysis_day": 22,
        "analysis_hour": 0,
        "analysis_minute": 0,
        "year_basis": basis,
        "node_mode": node_mode,
    }
    result = call_surfaces(
        monkeypatch,
        capsys,
        "vimshottari_dasha",
        payload,
        ["analysis_context", "year_days", "timeline"],
    )
    assert result["year_days"] == YEAR_DAYS[basis]
    assert result["analysis_context"]["analysis_datetime"].endswith("T00:00:00+08:00")


def test_extended_vargas_and_complete_shadbala_across_real_surfaces(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    result = call_surfaces(
        monkeypatch,
        capsys,
        "vedic_chart",
        astro_payload(),
        [
            "charts",
            "strengths",
            "profile",
            "yogas",
        ],
    )
    assert set(result["charts"]) == {f"d{d}" for d in SHODASHAVARGA_DIVISIONS}
    assert result["strengths"]["shadbala_assessment"]["status"] == "complete"
    assert result["strengths"]["shadbala_assessment"]["total_virupa"]["sun"] > 0
    assert len(result["strengths"]["bhava_bala"]) == 12
    for point in [
        result["charts"]["d30"]["ascendant"],
        *result["charts"]["d30"]["planets"],
    ]:
        assert point["longitude"] is None
        assert point["degree_in_sign"] is None


@pytest.mark.native_engine_fault
@pytest.mark.parametrize("key", ["vedic_chart", "vimshottari_dasha"])
def test_strict_data_file_policy_rejects_fallback_on_all_surfaces(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    key: str,
) -> None:
    monkeypatch.setenv("SE_EPHE_PATH", str(tmp_path))
    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    spec = SPECS[key]
    payload = {**astro_payload(), "ephemeris_policy": "require_data_files"}
    response = TestClient(api.app).post(spec.rest_path, json=payload)
    assert "require_data_files" in response.text

    async def protocol():
        async with Client(cached_mcp_app()) as client:
            return await call_calculation(
                client, spec.name, payload, raise_on_error=False
            )

    native = asyncio.run(protocol())
    assert native.is_error
    assert "require_data_files" in native.structured_content["error"]


def test_discovery_has_nested_output_contracts_and_new_standalone_requests() -> None:
    expected_defs = {
        "vedic_chart": {"JyotishProfile", "VargaCharts", "VargaChart", "Nakshatra"},
        "vimshottari_dasha": {
            "Mahadasha",
            "DashaPeriod",
            "Antardasha",
            "Pratyantardasha",
            "DashaSeed",
            "DashaBirthBalance",
        },
    }
    for key, defs in expected_defs.items():
        description = describe_spec(SPECS[key])
        assert description["evidence_views"]
        schema = SPECS[key].output_model.model_json_schema()
        assert defs <= set(schema["$defs"])
    req1 = VedicChartRequest.model_validate(
        {**astro_payload(), "ayanamsa": "kp", "ashtakavarga_profile": "aiyar"}
    )
    assert req1.ayanamsa == "kp" and req1.ashtakavarga_profile == "aiyar"
    req2 = VimshottariDashaRequest.model_validate(
        {**astro_payload(), "year_basis": "julian_365_25"}
    )
    assert req2.year_basis == "julian_365_25"


def test_as_of_date_anchor_and_audit_timeline(monkeypatch: pytest.MonkeyPatch) -> None:
    spec = SPECS["vimshottari_dasha"]
    request = spec.request_model.model_validate(astro_payload())
    result = execute_with_receipt(
        spec,
        request,
        options=ExecutionOptions(as_of="2026-10-21T20:00:00Z"),
    )
    assert (
        result["analysis_context"]["analysis_datetime"] == "2026-10-22T00:00:00+08:00"
    )
    assert len(result["timeline"]) == 9
    assert sum(len(p["antardashas"]) for p in result["timeline"]) == 81


def test_vedic_invalid_divisions_and_window_validation_422_across_surfaces(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    client_http = TestClient(api.app)

    for bad_payload in (
        {**astro_payload(), "divisions": [9]},
        {**astro_payload(), "ayanamsa": "invalid"},
    ):
        sdk_res = fatebridge.run("vedic_chart", bad_payload)
        assert sdk_res["status_code"] == 422
        assert sdk_res["error_code"] == "validation_error"

        rest_res = client_http.post(SPECS["vedic_chart"].rest_path, json=bad_payload)
        assert rest_res.status_code == 422

        async def mcp_bad(p=bad_payload):
            async with Client(cached_mcp_app()) as client:
                return await call_calculation(
                    client, "vedic_chart", p, raise_on_error=False
                )

        mcp_res = asyncio.run(mcp_bad())
        assert mcp_res.is_error
        assert mcp_res.structured_content["status_code"] == 422

    # Invalid window order and dasha_depth out of range return 422
    for bad_vim in (
        {**astro_payload(), "window_start": "2028-01-01", "window_end": "2025-01-01"},
        {**astro_payload(), "dasha_depth": 7},
    ):
        sdk_vim = fatebridge.run("vimshottari_dasha", bad_vim)
        assert sdk_vim["status_code"] == 422
        rest_vim = client_http.post(SPECS["vimshottari_dasha"].rest_path, json=bad_vim)
        assert rest_vim.status_code == 422

    # Windowed depth=3 vimshottari_dasha & vedic_chart include=['d10'] parity across REST/MCP/CLI
    vim_args = {
        **astro_payload(),
        "dasha_depth": 3,
        "window_start": "2025-01-01",
        "window_end": "2028-12-31",
    }
    rest_vim_ok = client_http.post(
        SPECS["vimshottari_dasha"].rest_path,
        json=vim_args,
        params=[("as_of", AS_OF)],
    )
    assert rest_vim_ok.status_code == 200
    rest_vim_json = rest_vim_ok.json()
    assert any(
        ad.get("pratyantardashas")
        for md in rest_vim_json["timeline"]
        for ad in md["antardashas"]
    )

    async def mcp_ok():
        async with Client(cached_mcp_app()) as client:
            vim_mcp = await client.call_tool(
                "run_calculation",
                {"tool": "vimshottari_dasha", "arguments": vim_args, "as_of": AS_OF},
            )
            ved_mcp = await call_calculation(
                client,
                "vedic_chart",
                {**astro_payload(), "as_of": AS_OF, "include": ["d10"]},
            )
            return vim_mcp.structured_content, ved_mcp.structured_content

    mcp_vim_json, mcp_ved_json = asyncio.run(mcp_ok())
    assert {k: v for k, v in rest_vim_json.items() if k != "run_metadata"} == {
        k: v for k, v in mcp_vim_json.items() if k != "run_metadata"
    }

    cli_vim_args = ["vimshottari_dasha"]
    for name, value in vim_args.items():
        cli_vim_args += ["--" + name.replace("_", "-"), str(value)]
    cli_vim_args += ["--as-of", AS_OF]
    capsys.readouterr()
    assert run(cli_vim_args) == 0
    cli_vim_json = json.loads(capsys.readouterr().out)
    assert {k: v for k, v in rest_vim_json.items() if k != "run_metadata"} == {
        k: v for k, v in cli_vim_json.items() if k != "run_metadata"
    }

    rest_ved_ok = client_http.post(
        SPECS["vedic_chart"].rest_path,
        json=astro_payload(),
        params=[("as_of", AS_OF), ("include", "d10")],
    )
    assert rest_ved_ok.status_code == 200
    rest_ved_json = rest_ved_ok.json()
    assert set(rest_ved_json["charts"].keys()) == {"d1", "d10"}
    assert {k: v for k, v in rest_ved_json.items() if k != "run_metadata"} == {
        k: v for k, v in mcp_ved_json.items() if k != "run_metadata"
    }

    cli_args = ["vedic_chart"]
    for name, value in astro_payload().items():
        cli_args += ["--" + name.replace("_", "-"), str(value)]
    cli_args += ["--as-of", AS_OF, "--include", "d10"]
    capsys.readouterr()
    assert run(cli_args) == 0
    cli_ved_json = json.loads(capsys.readouterr().out)
    assert {k: v for k, v in rest_ved_json.items() if k != "run_metadata"} == {
        k: v for k, v in cli_ved_json.items() if k != "run_metadata"
    }


def test_leap_second_60_and_location_source_across_surfaces(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    leap_payload = {
        "birth_year": 2016,
        "birth_month": 12,
        "birth_day": 31,
        "birth_hour": 23,
        "birth_minute": 59,
        "birth_second": 60,
        "birth_timezone": "UTC",
        "birth_longitude": 0.0,
        "birth_latitude": 51.5,
    }
    res = call_surfaces(
        monkeypatch,
        capsys,
        "vedic_chart",
        leap_payload,
        ["person_info", "panchanga"],
    )
    assert ":60" in res["person_info"]["birth_datetime"]
    assert res["person_info"]["location_source"] == "explicit_coordinates"

    no_coords_payload = {
        k: v
        for k, v in leap_payload.items()
        if k not in {"birth_longitude", "birth_latitude"}
    }
    rest_no_coords = TestClient(api.app).post(
        SPECS["vedic_chart"].rest_path, json=no_coords_payload
    )
    assert rest_no_coords.status_code == 422
    assert rest_no_coords.json()["issues"][0]["code"] == "missing_coordinates"

    bad_leap = {**leap_payload, "birth_year": 2020, "birth_month": 5, "birth_day": 15}
    rest_bad = TestClient(api.app).post(SPECS["vedic_chart"].rest_path, json=bad_leap)
    assert rest_bad.status_code == 422

    async def mcp_bad():
        async with Client(cached_mcp_app()) as client:
            return await call_calculation(
                client, "vedic_chart", bad_leap, raise_on_error=False
            )

    mcp_res = asyncio.run(mcp_bad())
    assert mcp_res.is_error
    assert mcp_res.structured_content["status_code"] == 422


def test_jyotish_civil_utc_offsets_resolve_dst_folds_and_reject_gaps(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """NYC fall-back fold requires explicit birth_utc_offset / analysis_utc_offset; gaps fail."""
    from datetime import datetime

    nyc_fold = {
        "birth_year": 2024,
        "birth_month": 11,
        "birth_day": 3,
        "birth_hour": 1,
        "birth_minute": 30,
        "birth_timezone": "America/New_York",
        "birth_place": "New York",
    }
    # Omitted offset on fold -> ambiguous_local_time on both tools
    for tool in ("vedic_chart", "vimshottari_dasha"):
        ambig = fatebridge.run(tool, nyc_fold)
        assert ambig["error_code"] == "validation_error"
        assert ambig["status_code"] in {400, 422}
        assert ambig["issues"][0]["code"] == "ambiguous_local_time"

    # Explicit -04:00 vs -05:00 -> UTC instants exactly 1 hour apart; direct & batch match
    edt = call_surfaces(
        monkeypatch,
        capsys,
        "vedic_chart",
        {**nyc_fold, "birth_utc_offset": "-04:00"},
        ["person_info"],
    )
    est = call_surfaces(
        monkeypatch,
        capsys,
        "vedic_chart",
        {**nyc_fold, "birth_utc_offset": "-05:00"},
        ["person_info"],
    )
    edt_utc = datetime.fromisoformat(edt["person_info"]["utc_datetime"])
    est_utc = datetime.fromisoformat(est["person_info"]["utc_datetime"])
    assert (est_utc - edt_utc).total_seconds() == 3600
    assert edt["person_info"]["birth_timezone"] == "America/New_York"

    # vimshottari_dasha birth_utc_offset + analysis_utc_offset on NYC fold (direct & batch)
    dasha_fold = {
        **nyc_fold,
        "birth_utc_offset": "-04:00",
        "analysis_year": 2024,
        "analysis_month": 11,
        "analysis_day": 3,
        "analysis_hour": 1,
        "analysis_minute": 30,
        "analysis_timezone": "America/New_York",
    }
    dasha_ambig = fatebridge.run("vimshottari_dasha", dasha_fold)
    assert dasha_ambig["error_code"] == "validation_error"
    assert dasha_ambig["status_code"] in {400, 422}
    assert dasha_ambig["issues"][0]["code"] == "ambiguous_local_time"

    dasha_edt = fatebridge.run(
        "vimshottari_dasha",
        {**dasha_fold, "analysis_utc_offset": "-04:00"},
        fields=["analysis_context", "person_info"],
    )
    dasha_est = fatebridge.run(
        "vimshottari_dasha",
        {**dasha_fold, "analysis_utc_offset": "-05:00"},
        fields=["analysis_context", "person_info"],
    )
    assert dasha_edt["analysis_context"]["analysis_datetime"].endswith("-04:00")
    assert dasha_est["analysis_context"]["analysis_datetime"].endswith("-05:00")

    batch_out = fatebridge.batch(
        subjects={"p1": {**nyc_fold, "birth_utc_offset": "-04:00"}},
        context={
            "analysis_year": 2024,
            "analysis_month": 11,
            "analysis_day": 3,
            "analysis_hour": 1,
            "analysis_minute": 30,
            "analysis_timezone": "America/New_York",
            "analysis_utc_offset": "-05:00",
        },
        calls=[
            {
                "id": "vc",
                "tool": "vedic_chart",
                "subject": "p1",
                "fields": ["person_info"],
            },
            {
                "id": "vd",
                "tool": "vimshottari_dasha",
                "subject": "p1",
                "fields": ["analysis_context", "person_info"],
            },
        ],
    )
    assert batch_out["status"] == "ok"
    vc_person = batch_out["results"][0]["result"]["person_info"]
    if isinstance(vc_person, dict) and "$ref" in vc_person:
        ref_key = vc_person["$ref"].removeprefix("#/shared/")
        vc_person = batch_out["shared"][ref_key]
    assert vc_person == edt["person_info"]
    assert (
        batch_out["results"][1]["result"]["analysis_context"]
        == dasha_est["analysis_context"]
    )

    # Spring-forward gap 2024-03-10 02:30 America/New_York still rejected even with offset
    gap = {
        "birth_year": 2024,
        "birth_month": 3,
        "birth_day": 10,
        "birth_hour": 2,
        "birth_minute": 30,
        "birth_timezone": "America/New_York",
        "birth_place": "New York",
        "birth_utc_offset": "-05:00",
    }
    gap_err = fatebridge.run("vedic_chart", gap)
    assert gap_err["error_code"] == "validation_error"
    assert gap_err["status_code"] in {400, 422}
    assert gap_err["issues"][0]["code"] == "nonexistent_local_time"

    # Birth leap second 60 still validates and preserves :60
    leap_res = fatebridge.run(
        "vimshottari_dasha",
        {
            "birth_year": 2016,
            "birth_month": 12,
            "birth_day": 31,
            "birth_hour": 23,
            "birth_minute": 59,
            "birth_second": 60,
            "birth_timezone": "UTC",
            "birth_utc_offset": "+00:00",
        },
        fields=["person_info"],
    )
    assert ":60" in leap_res["person_info"]["birth_datetime"]
