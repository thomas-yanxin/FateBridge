"""Opaque-box E2E tests for Progressive Discovery, Ephemeris & Runtime."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

from tests.e2e.conftest import (
    call_cli,
    call_mcp_tool,
    call_rest,
    extract_error_issues,
    find_bloat_keys,
    rest_path_for,
)
from tests.support.transports import cached_mcp_app

EXPECTED_TOOL_COUNT = 64
EXPECTED_FAMILY_COUNT = 13
DISCOVERY_DETAILS: tuple[Literal["brief", "summary", "full"], ...] = (
    "brief",
    "summary",
    "full",
)


# ---------------------------------------------------------------------------
# Progressive Discovery & Surface Schema Parity
# ---------------------------------------------------------------------------


def test_catalog_has_62_tools_13_families_and_clean_output_schemas(
    all_tool_specs: dict[str, dict[str, Any]],
) -> None:
    import fatebridge

    assert len(all_tool_specs) == EXPECTED_TOOL_COUNT
    summary = fatebridge.discover(detail="summary")
    assert summary["counts"]["total"] == EXPECTED_TOOL_COUNT
    assert len(summary["families"]) == EXPECTED_FAMILY_COUNT

    for tool_name, spec in sorted(all_tool_specs.items()):
        output_schema = spec.get("output_schema")
        assert isinstance(output_schema, dict), f"{tool_name} missing output_schema"
        assert find_bloat_keys(output_schema) == [], f"{tool_name} bloat in schema"


@pytest.mark.asyncio
@pytest.mark.parametrize("detail_level", DISCOVERY_DETAILS)
async def test_discovery_detail_levels_across_surfaces(
    mcp_client: Client,
    rest_client: TestClient,
    detail_level: Literal["brief", "summary", "full"],
) -> None:
    import fatebridge

    py_manifest = fatebridge.discover(
        tool="bazi_birth_chart",
        detail=detail_level,
    )
    mcp_out = await call_mcp_tool(
        mcp_client,
        "discover_tools",
        {
            "tool": "bazi_birth_chart",
            "detail": detail_level,
        },
    )
    rest_out = call_rest(
        rest_client,
        "GET",
        "/api/tools",
        params={
            "tool": "bazi_birth_chart",
            "detail": detail_level,
        },
    )
    cli_out = call_cli(["discover", "bazi_birth_chart", "--detail", detail_level])

    assert mcp_out.ok and rest_out.ok and cli_out.ok
    for envelope in (py_manifest, mcp_out.payload, rest_out.payload, cli_out.payload):
        assert envelope["matched_count"] == 1
        assert envelope["detail"] == detail_level
        record = envelope["tools"][0]
        assert record["tool"] == "bazi_birth_chart"
        if detail_level == "full":
            assert isinstance(record.get("input_schema"), dict)
            assert "output_schema" not in record
            assert isinstance(record.get("output_fields"), list)
            assert "example_input" in record
        elif detail_level == "brief":
            assert "input_schema" not in record
            assert "output_schema" not in record
            assert isinstance(record.get("input"), dict)
            assert isinstance(record.get("output_shape"), dict)
            assert isinstance(record.get("evidence_views"), dict)
        else:
            assert "input_schema" not in record
            assert "output_schema" not in record
            assert isinstance(record.get("surfaces"), dict)

    if detail_level == "full":
        py_out = fatebridge.discover(
            tool="bazi_birth_chart", detail="full", include_output_schema=True
        )
        mcp_with_out = await call_mcp_tool(
            mcp_client,
            "discover_tools",
            {
                "tool": "bazi_birth_chart",
                "detail": "full",
                "include_output_schema": True,
            },
        )
        rest_with_out = call_rest(
            rest_client,
            "GET",
            "/api/tools",
            params={
                "tool": "bazi_birth_chart",
                "detail": "full",
                "include_output_schema": "true",
            },
        )
        cli_with_out = call_cli(
            [
                "discover",
                "bazi_birth_chart",
                "--detail",
                "full",
                "--include-output-schema",
            ]
        )
        assert mcp_with_out.ok and rest_with_out.ok and cli_with_out.ok
        for env in (
            py_out,
            mcp_with_out.payload,
            rest_with_out.payload,
            cli_with_out.payload,
        ):
            assert isinstance(env["tools"][0].get("output_schema"), dict)


@pytest.mark.asyncio
async def test_discovery_smart_default_detail_and_batch_parity_across_surfaces(
    mcp_client: Client,
    rest_client: TestClient,
) -> None:
    import fatebridge

    # 1. Exact tool with omitted detail defaults to "brief" across all 4 surfaces.
    py_brief = fatebridge.discover(tool="bazi_birth_chart")
    mcp_brief = await call_mcp_tool(
        mcp_client, "discover_tools", {"tool": "bazi_birth_chart"}
    )
    rest_brief = call_rest(
        rest_client, "GET", "/api/tools", params={"tool": "bazi_birth_chart"}
    )
    cli_brief = call_cli(["discover", "bazi_birth_chart"])
    assert mcp_brief.ok and rest_brief.ok and cli_brief.ok
    assert py_brief == mcp_brief.payload == rest_brief.payload == cli_brief.payload
    assert py_brief["detail"] == "brief"

    # 2. tool="batch" returns uniform batch interface across all 4 surfaces.
    py_batch = fatebridge.discover(tool="batch")
    mcp_batch = await call_mcp_tool(mcp_client, "discover_tools", {"tool": "batch"})
    rest_batch = call_rest(rest_client, "GET", "/api/tools", params={"tool": "batch"})
    cli_batch = call_cli(["discover", "batch"])
    assert mcp_batch.ok and rest_batch.ok and cli_batch.ok
    assert py_batch == mcp_batch.payload == rest_batch.payload == cli_batch.payload
    assert py_batch["matched_count"] == 1
    assert py_batch["detail"] == "brief"
    assert py_batch["tools"][0]["tool"] == "batch"
    assert py_batch["tools"][0]["limits"]["max_calls"] == 64


@pytest.mark.asyncio
async def test_discovery_filtering_parity_across_surfaces(
    mcp_client: Client,
    rest_client: TestClient,
) -> None:
    import fatebridge

    # 1. family="psychometrics"
    py_fam = fatebridge.discover(family="psychometrics", detail="summary")
    mcp_fam = await call_mcp_tool(
        mcp_client, "discover_tools", {"family": "psychometrics", "detail": "summary"}
    )
    rest_fam = call_rest(
        rest_client,
        "GET",
        "/api/tools",
        params={"family": "psychometrics", "detail": "summary"},
    )
    cli_fam = call_cli(["discover", "--family", "psychometrics", "--detail", "summary"])
    assert mcp_fam.ok and rest_fam.ok and cli_fam.ok
    expected_psychometrics = {
        "ipip_big_five",
        "jungian_type",
        "romantic_competence",
        "enneagram",
        "psychometrics_compare",
    }
    for payload in (py_fam, mcp_fam.payload, rest_fam.payload, cli_fam.payload):
        assert {item["tool"] for item in payload["tools"]} == expected_psychometrics

    # 2. q="法达"
    py_q = fatebridge.discover(q="法达", detail="brief")
    mcp_q = await call_mcp_tool(
        mcp_client, "discover_tools", {"q": "法达", "detail": "brief"}
    )
    rest_q = call_rest(
        rest_client, "GET", "/api/tools", params={"q": "法达", "detail": "brief"}
    )
    cli_q = call_cli(["discover", "--q", "法达", "--detail", "brief"])
    assert mcp_q.ok and rest_q.ok and cli_q.ok
    q_names = {item["tool"] for item in rest_q.payload["tools"]}
    assert "hellenistic_timing" in q_names
    for payload in (py_q, mcp_q.payload, cli_q.payload):
        assert {item["tool"] for item in payload["tools"]} == q_names

    # 3. tools filtering across REST, MCP, CLI & Python SDK
    target_tools = ["qimen", "liuren"]
    mcp_tools = await call_mcp_tool(
        mcp_client,
        "discover_tools",
        {"tools": target_tools, "detail": "summary"},
    )
    rest_tools = call_rest(
        rest_client,
        "GET",
        "/api/tools",
        params={"tools": ",".join(target_tools), "detail": "summary"},
    )
    cli_tools = call_cli(
        [
            "discover",
            "--tools",
            ",".join(target_tools),
            "--detail",
            "summary",
        ]
    )
    assert mcp_tools.ok and rest_tools.ok and cli_tools.ok
    for payload in (mcp_tools.payload, rest_tools.payload, cli_tools.payload):
        assert [item["tool"] for item in payload["tools"]] == target_tools
        assert all(item["surfaces"]["mcp"] is True for item in payload["tools"])

    py_tools = fatebridge.discover(tools=target_tools, detail="summary")
    assert [item["tool"] for item in py_tools["tools"]] == target_tools


@pytest.mark.asyncio
@pytest.mark.parametrize("q_val", (None, "", "   "))
async def test_discovery_unfiltered_full_rejected_422_across_surfaces(
    mcp_client: Client,
    rest_client: TestClient,
    q_val: str | None,
) -> None:
    import fatebridge

    py_kw: dict[str, Any] = {"detail": "full"}
    mcp_args: dict[str, Any] = {"detail": "full"}
    rest_params: dict[str, str] = {"detail": "full"}
    cli_args = ["discover", "--detail", "full"]
    if q_val is not None:
        py_kw["q"] = q_val
        mcp_args["q"] = q_val
        rest_params["q"] = q_val
        cli_args.extend(["--q", q_val])

    with pytest.raises(ValueError) as exc_info:
        fatebridge.discover(**py_kw)
    assert getattr(exc_info.value, "status_code", None) == 422
    py_issues = getattr(exc_info.value, "issues", [])
    assert py_issues and py_issues[0]["code"] == "filter_required_for_full_detail"

    mcp_out = await call_mcp_tool(mcp_client, "discover_tools", mcp_args)
    rest_out = call_rest(rest_client, "GET", "/api/tools", params=rest_params)
    cli_out = call_cli(cli_args)

    assert not mcp_out.ok and mcp_out.status_code == 422
    assert not rest_out.ok and rest_out.status_code == 422
    assert not cli_out.ok and cli_out.exit_code == 1
    for outcome in (mcp_out, rest_out, cli_out):
        assert outcome.payload.get("error_code") == "validation_error"
        issues = extract_error_issues(outcome.payload)
        assert issues and issues[0]["code"] == "filter_required_for_full_detail"


@pytest.mark.asyncio
async def test_discovery_unknown_tool_returns_404_with_suggestions(
    mcp_client: Client,
    rest_client: TestClient,
) -> None:
    import fatebridge

    typo = "bazi_birth_chrat"
    with pytest.raises(ValueError) as exc_info:
        fatebridge.discover(tool=typo)
    assert getattr(exc_info.value, "status_code", None) == 404
    py_issues = getattr(exc_info.value, "issues", [])
    assert py_issues and py_issues[0]["code"] == "unknown_tool"
    assert "bazi_birth_chart" in py_issues[0]["constraints"]["suggestions"]

    mcp_out = await call_mcp_tool(mcp_client, "discover_tools", {"tool": typo})
    rest_out = call_rest(rest_client, "GET", "/api/tools", params={"tool": typo})
    cli_out = call_cli(["discover", typo])

    assert not mcp_out.ok and mcp_out.status_code == 404
    assert not rest_out.ok and rest_out.status_code == 404
    assert not cli_out.ok and cli_out.exit_code == 2
    for outcome in (mcp_out, rest_out, cli_out):
        issues = extract_error_issues(outcome.payload)
        assert issues and issues[0]["code"] == "unknown_tool"
        assert "bazi_birth_chart" in issues[0]["constraints"]["suggestions"]


def test_cli_discover_batch_and_batch_schema_example() -> None:
    disc_batch = call_cli(["discover", "batch"])
    schema_out = call_cli(["batch", "--schema"])
    example_out = call_cli(["batch", "--example"])

    for out in (disc_batch, schema_out, example_out):
        assert out.ok and out.exit_code == 0, out.raw_stdout or out.raw_stderr

    assert disc_batch.payload.get("matched_count") == 1
    assert disc_batch.payload.get("detail") == "brief"
    disc_batch_record = disc_batch.payload["tools"][0]
    for contract in (disc_batch_record, schema_out.payload):
        assert contract["tool"] == "batch"
        assert contract["limits"]["max_calls"] == 64
        assert isinstance(contract.get("surfaces"), dict)
        assert isinstance(contract.get("example_input"), dict)
    assert isinstance(disc_batch_record.get("input"), dict)
    assert isinstance(disc_batch_record.get("output_shape"), dict)
    assert isinstance(schema_out.payload.get("input_schema"), dict)
    assert isinstance(schema_out.payload.get("output_schema"), dict)

    assert isinstance(example_out.payload.get("calls"), list)
    assert len(example_out.payload["calls"]) >= 1
    assert "context" in example_out.payload
    assert "defaults" in example_out.payload


@pytest.mark.asyncio
async def test_mcp_and_openapi_schemas_parity(
    mcp_client: Client,
    rest_client: TestClient,
    all_tool_specs: dict[str, dict[str, Any]],
) -> None:
    mcp_tools = {tool.name: tool for tool in await mcp_client.list_tools()}
    assert set(mcp_tools) == {"discover_tools", "run_calculation", "run_batch"}

    calc_props = mcp_tools["run_calculation"].input_schema.get("properties", {})
    assert "detail" not in calc_props
    assert {"tool", "arguments", "include", "fields", "as_of"}.issubset(calc_props)

    batch_schema = mcp_tools["run_batch"].input_schema
    batch_props = batch_schema.get("properties", {})
    assert "detail" not in batch_props
    assert "include" not in batch_props
    assert "fields" not in batch_props
    batch_call_props = batch_schema["$defs"]["BatchCall"]["properties"]
    assert "detail" not in batch_call_props
    assert {"include", "fields"}.issubset(batch_call_props)
    assert "detail" in mcp_tools["discover_tools"].input_schema.get("properties", {})

    openapi_out = call_rest(rest_client, "GET", "/openapi.json")
    assert openapi_out.ok
    paths = openapi_out.payload["paths"]

    discovered_rest_paths = {
        rest_path_for(name, all_tool_specs) for name in all_tool_specs
    }
    assert len(discovered_rest_paths) == EXPECTED_TOOL_COUNT
    for path in discovered_rest_paths:
        assert "post" in paths[path]

    sample_post = paths[rest_path_for("bazi_birth_chart", all_tool_specs)]["post"]
    sample_query = {
        p["name"] for p in sample_post.get("parameters", []) if p.get("in") == "query"
    }
    assert "detail" not in sample_query
    assert {"include", "fields", "as_of"}.issubset(sample_query)

    tools_query = {
        p["name"]
        for p in paths["/api/tools"]["get"].get("parameters", [])
        if p.get("in") == "query"
    }
    assert "detail" in tools_query

    schemas = openapi_out.payload["components"]["schemas"]
    batch_req_props = schemas["BatchRequest"]["properties"]
    assert not ({"detail", "include", "fields"} & set(batch_req_props))
    batch_call_rest_props = schemas["BatchCall"]["properties"]
    assert "detail" not in batch_call_rest_props
    assert {"include", "fields"}.issubset(batch_call_rest_props)


# ---------------------------------------------------------------------------
# Ephemeris & Runtime Endpoints
# ---------------------------------------------------------------------------


def test_health_ready_and_metrics_auth_exempt_endpoints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fatebridge.api as api

    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(api, "REQUEST_METRICS", api.RuntimeMetrics())
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={"client": "k1"}),
    )
    try:
        with TestClient(api.app) as client:
            health = client.get("/health")
            assert health.status_code == 200
            assert health.json() == {"status": "healthy"}

            ready = client.get("/ready")
            assert ready.status_code == 200
            ready_json = ready.json()
            assert ready_json["status"] == "ready"
            assert ready_json["checks"]["core_api"]["ok"] is True
            assert ready_json["checks"]["offline_astrology"]["ok"] is True

            # Auth-protected calc fails without key; /metrics remains auth-exempt
            unauth = client.post("/api/divination/gua", json={"queries": ["乾"]})
            assert unauth.status_code == 401

            metrics = client.get("/metrics")
            assert metrics.status_code == 200
            assert metrics.headers["content-type"].startswith("text/plain")
            assert (
                'fatebridge_http_requests_total{method="GET",path="/health",status="200"} 1.0'
                in metrics.text
            )
            assert (
                'fatebridge_http_requests_total{method="GET",path="/ready",status="200"} 1.0'
                in metrics.text
            )
            assert (
                'fatebridge_http_requests_total{method="POST",path="/api/divination/gua",status="401"} 1.0'
                in metrics.text
            )
    finally:
        api._reset_runtime_state_for_tests()


def test_ready_503_and_western_timing_dependency_missing_subprocess() -> None:
    """Verify /ready 503 and western_timing 503 dependency_missing without internal imports."""
    script = """
import asyncio, json, os, sys, tempfile
from fastapi.testclient import TestClient
from fastmcp import Client
import fatebridge
import fatebridge.api as api
from fatebridge.mcp_server import create_mcp_app

api._reset_runtime_state_for_tests()
api.API_KEY_AUTHENTICATOR = api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={})
client = TestClient(api.app)
astro_args = {
    "birth_year": 1990, "birth_month": 5, "birth_day": 15,
    "birth_hour": 10, "birth_minute": 30,
    "birth_longitude": 116.4, "birth_latitude": 39.9,
    "birth_timezone": "Asia/Shanghai",
}
# Ensure lazy predictive runtime modules are loaded before disabling native swe
warm = client.post("/api/astrology/timing", json=astro_args)
assert warm.status_code == 200

with tempfile.TemporaryDirectory() as empty_dir:
    os.environ["FATEBRIDGE_DE441_DIR"] = empty_dir
    for name, mod in list(sys.modules.items()):
        if name.startswith("fatebridge.") and mod is not None and hasattr(mod, "swe"):
            setattr(mod, "swe", None)

    ready_resp = client.get("/ready")
    rest_resp = client.post("/api/astrology/timing", json=astro_args)
    py_resp = fatebridge.run("western_timing", astro_args)

    async def call_mcp():
        async with Client(create_mcp_app()) as mcp_c:
            return await mcp_c.call_tool(
                "run_calculation",
                {"tool": "western_timing", "arguments": astro_args},
                raise_on_error=False,
            )

    mcp_resp = asyncio.run(call_mcp())
    print(json.dumps({
        "ready_status": ready_resp.status_code,
        "ready_body": ready_resp.json(),
        "rest_status": rest_resp.status_code,
        "rest_body": rest_resp.json(),
        "py_body": py_resp,
        "mcp_error": mcp_resp.is_error,
        "mcp_body": mcp_resp.structured_content,
    }, ensure_ascii=False))
"""
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60.0,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    data = json.loads(proc.stdout.strip().splitlines()[-1])

    assert data["ready_status"] == 503
    assert data["ready_body"]["status"] == "not_ready"
    assert data["ready_body"]["checks"]["offline_astrology"]["ok"] is False

    assert data["rest_status"] == 503
    assert data["rest_body"]["error_code"] == "dependency_missing"
    assert data["rest_body"]["retryable"] is False

    assert data["py_body"]["error_code"] == "dependency_missing"
    assert data["py_body"]["status_code"] == 503
    assert data["py_body"]["retryable"] is False

    assert data["mcp_error"] is True
    assert data["mcp_body"]["error_code"] == "dependency_missing"
    assert data["mcp_body"]["status_code"] == 503
    assert data["mcp_body"]["retryable"] is False


def test_astro_and_bazi_approximate_engine_warning_subprocess() -> None:
    """When native .se1 files are absent, astro & bazi degrade with approximate_engine warning."""
    script = """
import json, os, tempfile, fatebridge
with tempfile.TemporaryDirectory() as empty_dir:
    os.environ["SE_EPHE_PATH"] = empty_dir
    os.environ["FATEBRIDGE_SOLAR_TERM_MODEL"] = "native"
    bazi_res = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 1990, "birth_month": 5, "birth_day": 15,
            "birth_hour": 10, "birth_minute": 30, "birth_timezone": "Asia/Shanghai",
        },
        as_of="2026-10-12T02:00:00Z",
    )
    os.environ["FATEBRIDGE_DE441_DIR"] = empty_dir
    astro_res = fatebridge.run(
        "astrology_chart",
        {
            "birth_year": 1990, "birth_month": 5, "birth_day": 15,
            "birth_hour": 10, "birth_minute": 30,
            "birth_longitude": 116.4, "birth_latitude": 39.9,
            "birth_timezone": "Asia/Shanghai",
        },
        as_of="2026-10-12T02:00:00Z",
    )
    print(json.dumps({"bazi": bazi_res["run_metadata"], "astro": astro_res["run_metadata"]}, ensure_ascii=False))
"""
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60.0,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    for key in ("bazi", "astro"):
        assert data[key]["engine_is_approximate"] is True
        assert data[key]["ephemeris_model"] == "moshier"
        assert "approximate_engine" in (data[key].get("warnings") or [])


@pytest.mark.asyncio
async def test_mcp_families_scoping_and_subprocess_cli_boundaries() -> None:
    async with Client(cached_mcp_app(families="knowledge")) as scoped_client:
        unfiltered_brief = await call_mcp_tool(
            scoped_client, "discover_tools", {"detail": "brief"}
        )
        assert not unfiltered_brief.ok and unfiltered_brief.status_code == 422
        assert (
            extract_error_issues(unfiltered_brief.payload)[0]["code"]
            == "filter_required_for_brief_detail"
        )
        disc = await call_mcp_tool(
            scoped_client, "discover_tools", {"family": "knowledge", "detail": "brief"}
        )
        assert disc.ok
        assert {item["tool"] for item in disc.payload["tools"]} == {"place_lookup"}
        blocked = await call_mcp_tool(
            scoped_client,
            "run_calculation",
            {"tool": "bazi_birth_chart", "arguments": {}},
        )
        assert not blocked.ok
        assert blocked.payload.get("error_code") == "unknown_tool"

    # Process-boundary subprocess checks: --help, doctor --mcp, and --family scoping
    help_out = call_cli(["--help"], use_subprocess=True)
    assert help_out.ok and help_out.exit_code == 0

    doctor_full = call_cli(["doctor", "--mcp"], use_subprocess=True)
    assert doctor_full.ok, doctor_full.raw_stdout or doctor_full.raw_stderr
    assert doctor_full.payload.get("mcp", {}).get("ok") is True
    assert doctor_full.payload.get("mcp_tool_count") == 3
    assert doctor_full.payload.get("mcp_capability_count") == EXPECTED_TOOL_COUNT

    doctor_scoped = call_cli(
        ["doctor", "--mcp", "--family", "knowledge"],
        use_subprocess=True,
        env={**os.environ, "FATEBRIDGE_MCP_FAMILIES": "knowledge"},
    )
    assert doctor_scoped.ok, doctor_scoped.raw_stdout or doctor_scoped.raw_stderr
    assert doctor_scoped.payload.get("mcp", {}).get("ok") is True
    assert doctor_scoped.payload.get("mcp_tool_count") == 3
    assert doctor_scoped.payload.get("mcp_capability_count") == 1


@pytest.mark.parametrize("option,expected", [("--help", 0), ("--bad-option", 2)])
def test_api_cli_parses_options_before_listening(option: str, expected: int) -> None:
    process = subprocess.run(
        [sys.executable, "-m", "fatebridge.api", option],
        env={
            **os.environ,
            "FATEBRIDGE_API_HOST": "127.0.0.1",
            "FATEBRIDGE_API_PORT": "0",
        },
        timeout=10,
        text=True,
        capture_output=True,
    )
    assert process.returncode == expected
    assert "fatebridge-api" in process.stdout + process.stderr


def test_birth_clock_shorthand_advertises_only_supported_precision(
    all_tool_specs: dict[str, dict[str, Any]],
) -> None:
    mismatches = []
    for name, spec in all_tool_specs.items():
        properties = spec["input_schema"]["properties"]
        for field, details in properties.items():
            if field.endswith("birth_time"):
                seconds = field.removesuffix("time") + "second"
                if seconds not in properties and "HH:MM:SS" in details.get(
                    "description", ""
                ):
                    mismatches.append((name, field))
    assert not mismatches


def test_discovery_explains_timing_scope_and_age_calendar(
    all_tool_specs: dict[str, dict[str, Any]],
) -> None:
    timing = all_tool_specs["bazi_timing"]["input_schema"]["properties"]
    defaults = timing["analysis_year"]["description"]
    assert all(
        word in defaults for word in ("monthly", "15", "daily", "hourly", "as_of")
    )
    ziwei = all_tool_specs["ziwei_timing"]["input_schema"]["properties"]
    birthday = ziwei["age_divide"]["description"]
    assert all(word in birthday for word in ("lichun", "公历生日", "农历生日"))


def test_discovery_explains_mode_specific_western_inputs(
    all_tool_specs: dict[str, dict[str, Any]],
) -> None:
    specialized = all_tool_specs["western_specialized_chart"]["input_schema"][
        "properties"
    ]
    precision = specialized["birth_time"]["description"]
    assert "hellenistic" in precision and "HH:MM" in precision
    bodies = all_tool_specs["sky_calendar"]["input_schema"]["properties"]["bodies"]
    assert all(
        x in bodies["description"] for x in ("event_types", "lunation", "eclipse")
    )


def test_eastern_window_describes_equal_and_distinct_endpoints(
    all_tool_specs: dict[str, dict[str, Any]],
) -> None:
    for tool in (
        "bazi_birth_chart",
        "bazi_timing",
        "ziwei_birth_chart",
        "ziwei_timing",
        "bazi_compatibility",
        "ziwei_compatibility",
    ):
        fields = all_tool_specs[tool]["input_schema"]["properties"]
        descriptions = [
            field["description"]
            for name, field in fields.items()
            if name.endswith("birth_time_window")
        ]
        assert descriptions
        for description in descriptions:
            assert "HH:MM:00" in description and "结束分钟" in description
