"""Opaque-box E2E tests for Three-Pillar Mode, Safety Boundaries, and ErrorEnvelope."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

from tests.e2e.conftest import (
    augmented_inputs_for,
    call_cli,
    call_cli_tool,
    call_mcp_tool,
    call_python_run,
    call_rest,
    extract_error_issues,
    rest_path_for,
    strip_run_metadata,
)
from tests.support.budget import DEFAULT_PAYLOAD_BUDGET_BYTES, compact_json_bytes


def _assert_python_parameter_error(
    tool_name: str,
    payload: dict[str, Any],
    *,
    as_of: str,
    include: Sequence[str] | None = None,
    fields: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    out = call_python_run(
        tool_name, payload, as_of=as_of, include=include, fields=fields
    )
    assert not out.ok
    assert out.status_code == 422
    assert out.payload.get("error_code") == "validation_error"
    assert out.payload.get("retryable") is False
    issues = extract_error_issues(out.payload)
    assert issues
    return issues


# ---------------------------------------------------------------------------
# Three-Pillar Mode (`birth_time_unknown=True`)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool_name",
    ("bazi_birth_chart", "bazi_timing", "liuren"),
)
async def test_three_pillar_mode_all_4_tools_across_surfaces(
    mcp_client: Client,
    rest_client: TestClient,
    all_tool_specs: dict[str, dict[str, Any]],
    e2e_as_of: str,
    tool_name: str,
) -> None:
    base_birth: dict[str, Any] = {
        "name": "案例对象",
        "gender": "male",
        "birth_year": 2003,
        "birth_month": 2,
        "birth_day": 6,
        "birth_time_unknown": True,
        "birth_place": "杭州西湖区",
    }
    if tool_name == "bazi_timing":
        args = {
            **base_birth,
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 6,
            "analysis_hour": 9,
            "analysis_minute": 30,
        }
    elif tool_name == "liuren":
        args = {
            **base_birth,
            "mode": "yearly_timing",
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 6,
            "analysis_hour": 9,
            "analysis_minute": 30,
            "analysis_place": "杭州西湖区",
        }
    else:
        args = dict(base_birth)

    rest_path = rest_path_for(tool_name, all_tool_specs)
    py_out = call_python_run(tool_name, args, as_of=e2e_as_of)
    mcp_out = await call_mcp_tool(
        mcp_client,
        "run_calculation",
        {"tool": tool_name, "arguments": args, "as_of": e2e_as_of},
    )
    rest_out = call_rest(
        rest_client, "POST", rest_path, json_body=args, params=[("as_of", e2e_as_of)]
    )
    cli_out = call_cli_tool(tool_name, args, as_of=e2e_as_of)
    batch_out = await call_mcp_tool(
        mcp_client,
        "run_batch",
        {
            "subjects": {
                "client": {
                    "name": "案例对象",
                    "gender": "male",
                    "birth_date": "2003-02-06",
                    "birth_time_unknown": True,
                    "birth_place": "杭州西湖区",
                }
            },
            "context": {
                "analysis_datetime": "2026-04-06T09:30:00+08:00",
                "analysis_place": "杭州西湖区",
            },
            "calls": [
                {
                    "id": "c1",
                    "tool": tool_name,
                    "subject": "client",
                    **(
                        {"arguments": {"mode": "yearly_timing"}}
                        if tool_name == "liuren"
                        else {}
                    ),
                }
            ],
            "as_of": e2e_as_of,
        },
    )

    for out in (py_out, mcp_out, rest_out, cli_out, batch_out):
        assert out.ok, f"{tool_name} failed: {out.payload}"

    batch_res = batch_out.payload["results"][0]["result"]
    expected_biz = strip_run_metadata(py_out.payload)
    for payload in (mcp_out.payload, rest_out.payload, cli_out.payload):
        assert strip_run_metadata(payload) == expected_biz

    if tool_name == "bazi_timing":
        assert strip_run_metadata(batch_res) == expected_biz
    elif tool_name == "bazi_birth_chart":
        # Context analysis_datetime overrides as_of analysis_date; natal four_pillars match
        assert batch_res["four_pillars"] == expected_biz["four_pillars"]
    else:
        # Context analysis_datetime carries explicit +08:00 offset compatible with analysis_place;
        # BatchAnalysisContext preserves place-resolved Asia/Shanghai and SubjectProfile resolves birth_place.
        assert batch_res["analysis_context"]["timezone"] == "Asia/Shanghai"
        assert expected_biz["analysis_context"]["timezone"] == "Asia/Shanghai"
        for key in (
            "age",
            "gender",
            "age_basis",
            "birth_lunar_year",
            "age_calendar",
            "ganzhi",
            "status",
            "year_fate",
            "annual_timeline",
        ):
            assert batch_res["runyear"][key] == expected_biz["runyear"][key]
        assert (
            batch_res["runyear"]["birth_civil_clock"]["instant_utc"]
            == expected_biz["runyear"]["birth_civil_clock"]["instant_utc"]
        )
        assert (
            batch_res["runyear"]["birth_civil_clock"]["timezone"]
            == expected_biz["runyear"]["birth_civil_clock"]["timezone"]
            == "Asia/Shanghai"
        )
        assert (
            batch_res["liuren"]["four_lessons"]
            == expected_biz["liuren"]["four_lessons"]
        )
        assert (
            batch_res["liuren"]["three_transmissions"]
            == expected_biz["liuren"]["three_transmissions"]
        )

    for payload in (py_out.payload, batch_res):
        assert compact_json_bytes(payload) <= DEFAULT_PAYLOAD_BUDGET_BYTES
        if tool_name == "bazi_birth_chart":
            assert payload["four_pillars"]["hour"] is None
            assert payload["coverage"]["mode"] == "three_pillars_hour_unknown"
        elif tool_name == "bazi_timing":
            assert payload["four_pillars"]["hour"] is None
            assert payload["coverage"]["mode"] == "three_pillars_hour_unknown"
        else:
            assert payload["coverage"]["mode"] == "date_only_hour_unknown"


def test_three_pillar_lichun_boundary_warning(e2e_as_of: str) -> None:
    out = call_python_run(
        "bazi_birth_chart",
        {
            "gender": "male",
            "birth_year": 2003,
            "birth_month": 2,
            "birth_day": 4,
            "birth_time_unknown": True,
            "birth_place": "杭州西湖区",
        },
        as_of=e2e_as_of,
    )
    assert out.ok, out.payload
    warnings = out.payload["coverage"]["boundary_warnings"]
    assert any("立春" in w for w in warnings), warnings


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("case_id", "tool_name", "bad_args", "expected_code"),
    (
        (
            "missing_birth_hour",
            "bazi_birth_chart",
            {"birth_year": 2003, "birth_month": 2, "birth_day": 6, "gender": "male"},
            "missing_birth_hour",
        ),
        (
            "conflict_hour",
            "bazi_birth_chart",
            {
                "birth_year": 2003,
                "birth_month": 2,
                "birth_day": 6,
                "birth_hour": 10,
                "birth_time_unknown": True,
                "gender": "male",
            },
            "conflicting_unknown_birth_time",
        ),
        (
            "conflict_minute",
            "bazi_timing",
            {
                "birth_year": 2003,
                "birth_month": 2,
                "birth_day": 6,
                "birth_minute": 30,
                "birth_time_unknown": True,
                "gender": "male",
            },
            "conflicting_unknown_birth_time",
        ),
    ),
)
async def test_three_pillar_negative_cases_422_across_surfaces(
    mcp_client: Client,
    rest_client: TestClient,
    all_tool_specs: dict[str, dict[str, Any]],
    e2e_as_of: str,
    case_id: str,
    tool_name: str,
    bad_args: dict[str, Any],
    expected_code: str,
) -> None:
    rest_path = rest_path_for(tool_name, all_tool_specs)
    outcomes = [
        call_python_run(tool_name, bad_args, as_of=e2e_as_of),
        await call_mcp_tool(
            mcp_client,
            "run_calculation",
            {"tool": tool_name, "arguments": bad_args, "as_of": e2e_as_of},
        ),
        call_rest(
            rest_client,
            "POST",
            rest_path,
            json_body=bad_args,
            params=[("as_of", e2e_as_of)],
        ),
        call_cli_tool(tool_name, bad_args, as_of=e2e_as_of),
    ]
    for out in outcomes:
        assert not out.ok, f"{case_id} unexpectedly succeeded"
        assert out.status_code == 422
        assert out.payload.get("error_code") == "validation_error"
        issues = extract_error_issues(out.payload)
        assert issues and issues[0]["code"] == expected_code


# ---------------------------------------------------------------------------
# Unified `ErrorEnvelope` & 4-Surface Parity
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_composable_delivery_controls_across_surfaces(
    mcp_client: Client,
    rest_client: TestClient,
    all_tool_specs: dict[str, dict[str, Any]],
    e2e_as_of: str,
) -> None:
    # 1. include=["audit"] + fields=["day_master"] keeps full receipt + strict business projection across all surfaces
    tool_name = "bazi_birth_chart"
    payload = augmented_inputs_for(tool_name, all_tool_specs)
    rest_path = rest_path_for(tool_name, all_tool_specs)

    py_out = call_python_run(
        tool_name, payload, as_of=e2e_as_of, include=["audit"], fields=["day_master"]
    )
    mcp_out = await call_mcp_tool(
        mcp_client,
        "run_calculation",
        {
            "tool": tool_name,
            "arguments": payload,
            "as_of": e2e_as_of,
            "include": ["audit"],
            "fields": ["day_master"],
        },
    )
    rest_out = call_rest(
        rest_client,
        "POST",
        rest_path,
        json_body=payload,
        params=[("as_of", e2e_as_of), ("include", "audit"), ("fields", "day_master")],
    )
    cli_out = call_cli_tool(
        tool_name, payload, as_of=e2e_as_of, include=["audit"], fields=["day_master"]
    )
    batch_out = call_rest(
        rest_client,
        "POST",
        "/api/batch",
        json_body={
            "calls": [
                {
                    "id": "c1",
                    "tool": tool_name,
                    "arguments": payload,
                    "include": ["audit"],
                    "fields": ["day_master"],
                }
            ],
            "as_of": e2e_as_of,
        },
    )

    for out in (py_out, mcp_out, rest_out, cli_out, batch_out):
        assert out.ok and out.status_code == 200, out.payload

    batch_item = batch_out.payload["results"][0]["result"]
    for is_batch, body in (
        (False, py_out.payload),
        (False, mcp_out.payload),
        (False, rest_out.payload),
        (False, cli_out.payload),
        (True, batch_item),
    ):
        assert set(body) == {"day_master", "run_metadata"}
        meta = body["run_metadata"]
        if not is_batch:
            assert {
                "run_id",
                "tool_name",
                "generated_at",
                "engine",
                "as_of",
                "duration_ms",
            } <= set(meta)
        assert "audit" not in (meta.get("omitted_views") or [])

    # 2. Empty include=[] / fields=[] compose cleanly without 422
    empty_combo = call_python_run(
        "gua_lookup",
        augmented_inputs_for("gua_lookup", all_tool_specs),
        as_of=e2e_as_of,
        include=[],
        fields=[],
    )
    assert empty_combo.ok

    # 3. View-name fields ("calendar_basis") resolves its path cleanly
    view_field_out = call_python_run(
        tool_name, payload, as_of=e2e_as_of, fields=["day_master", "calendar_basis"]
    )
    assert view_field_out.ok
    assert set(view_field_out.payload) >= {"day_master", "calendar_context"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("control", "bad_path", "expected_code", "expected_suggestion"),
    (
        ("include", "patternz", "unknown_projection_path", "patterns"),
        ("fields", "day_mastur", "unknown_projection_path", "day_master"),
        ("include", "", "invalid_projection_path", None),
        ("fields", "a..b", "invalid_projection_path", None),
        ("fields", "favorable_elements_status.0", "non_object_projection_path", None),
    ),
)
async def test_invalid_projection_paths_diagnostics_across_surfaces(
    mcp_client: Client,
    rest_client: TestClient,
    all_tool_specs: dict[str, dict[str, Any]],
    e2e_as_of: str,
    control: str,
    bad_path: str,
    expected_code: str,
    expected_suggestion: str | None,
) -> None:
    tool_name = "bazi_birth_chart"
    payload = augmented_inputs_for(tool_name, all_tool_specs)
    rest_path = rest_path_for(tool_name, all_tool_specs)
    inc_arg = [bad_path] if control == "include" else None
    fld_arg = [bad_path] if control == "fields" else None

    py_issues = _assert_python_parameter_error(
        tool_name, payload, as_of=e2e_as_of, include=inc_arg, fields=fld_arg
    )
    mcp_out = await call_mcp_tool(
        mcp_client,
        "run_calculation",
        {
            "tool": tool_name,
            "arguments": payload,
            "as_of": e2e_as_of,
            control: [bad_path],
        },
    )
    rest_out = call_rest(
        rest_client,
        "POST",
        rest_path,
        json_body=payload,
        params=[("as_of", e2e_as_of), (control, bad_path)],
    )
    cli_out = call_cli_tool(
        tool_name, payload, as_of=e2e_as_of, include=inc_arg, fields=fld_arg
    )

    assert not mcp_out.ok and mcp_out.status_code == 422
    assert not rest_out.ok and rest_out.status_code == 422
    assert not cli_out.ok and cli_out.exit_code == 1 and cli_out.status_code == 422

    for issues in (
        py_issues,
        extract_error_issues(mcp_out.payload),
        extract_error_issues(rest_out.payload),
        extract_error_issues(cli_out.payload),
    ):
        assert issues and issues[0]["code"] == expected_code
        constraints = issues[0].get("constraints", {})
        if expected_code == "unknown_projection_path":
            assert constraints.get("available")
        if expected_suggestion is not None:
            assert expected_suggestion in (constraints.get("suggestions") or [])


@pytest.mark.asyncio
async def test_extra_forbidden_typo_and_synonym_across_surfaces(
    mcp_client: Client,
    rest_client: TestClient,
    all_tool_specs: dict[str, dict[str, Any]],
    e2e_as_of: str,
) -> None:
    # 1. Domain argument typo: birth_huor -> suggests birth_hour + allowed_fields
    tool_name = "bazi_birth_chart"
    bad_payload = {**augmented_inputs_for(tool_name, all_tool_specs), "birth_huor": 10}
    rest_path = rest_path_for(tool_name, all_tool_specs)

    mcp_out = await call_mcp_tool(
        mcp_client,
        "run_calculation",
        {"tool": tool_name, "arguments": bad_payload, "as_of": e2e_as_of},
    )
    rest_out = call_rest(
        rest_client,
        "POST",
        rest_path,
        json_body=bad_payload,
        params=[("as_of", e2e_as_of)],
    )
    cli_out = call_cli_tool(tool_name, bad_payload, as_of=e2e_as_of)

    assert not mcp_out.ok and mcp_out.status_code == 422
    assert not rest_out.ok and rest_out.status_code == 422
    assert not cli_out.ok and cli_out.exit_code == 1
    for out in (mcp_out, rest_out, cli_out):
        assert out.payload.get("error_code") == "validation_error"
        issue = extract_error_issues(out.payload)[0]
        assert issue["code"] == "extra_forbidden"
        assert issue["path"] == "birth_huor"
        assert "birth_hour" in issue["constraints"]["suggestions"]
        assert "birth_hour" in issue["constraints"]["allowed_fields"]

    # 2. BatchCall synonym (`params` -> `arguments`)
    syn_batch = {
        "as_of": e2e_as_of,
        "calls": [
            {"tool": "qimen", "params": {"qimen_options": {"ju_method": "zhirun"}}}
        ],
    }
    rest_syn = call_rest(rest_client, "POST", "/api/batch", json_body=syn_batch)
    mcp_syn = await call_mcp_tool(mcp_client, "run_batch", syn_batch)
    cli_syn = call_cli(
        ["batch", "--request-file", "-"],
        stdin_text=json.dumps(syn_batch, ensure_ascii=False),
    )
    assert not rest_syn.ok and rest_syn.status_code == 422
    assert not mcp_syn.ok and mcp_syn.status_code == 422
    assert not cli_syn.ok and cli_syn.exit_code == 1
    for out in (rest_syn, mcp_syn, cli_syn):
        issue = extract_error_issues(out.payload)[0]
        assert issue["code"] == "extra_forbidden"
        assert issue["constraints"]["suggestions"][0] == "arguments"
        assert "arguments" in issue["constraints"]["allowed_fields"]

    # 3. Python SDK parity for extra_forbidden constraints
    py_out = call_python_run(tool_name, bad_payload, as_of=e2e_as_of)
    assert not py_out.ok
    py_issue = extract_error_issues(py_out.payload)[0]
    assert py_issue["code"] == "extra_forbidden"
    constraints = py_issue.get("constraints") or {}
    assert "birth_hour" in constraints["suggestions"]
    assert "birth_hour" in constraints["allowed_fields"]


@pytest.mark.asyncio
async def test_unknown_tool_invalid_date_auth_401_and_cli_usage_error(
    mcp_client: Client,
    rest_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    all_tool_specs: dict[str, dict[str, Any]],
    e2e_as_of: str,
) -> None:
    import fatebridge.api as api

    # 1. Invalid calendar date (Feb 31 -> 422 invalid_calendar_date) across 4 surfaces
    feb31 = {
        "birth_year": 1990,
        "birth_month": 2,
        "birth_day": 31,
        "birth_hour": 10,
        "gender": "male",
    }
    rest_path = rest_path_for("bazi_birth_chart", all_tool_specs)
    for out in (
        call_python_run("bazi_birth_chart", feb31, as_of=e2e_as_of),
        await call_mcp_tool(
            mcp_client,
            "run_calculation",
            {"tool": "bazi_birth_chart", "arguments": feb31, "as_of": e2e_as_of},
        ),
        call_rest(
            rest_client,
            "POST",
            rest_path,
            json_body=feb31,
            params=[("as_of", e2e_as_of)],
        ),
        call_cli_tool("bazi_birth_chart", feb31, as_of=e2e_as_of),
    ):
        assert not out.ok and out.status_code == 422
        assert out.payload.get("error_code") == "validation_error"
        issues = extract_error_issues(out.payload)
        assert issues and issues[0]["code"] == "invalid_calendar_date"

    # 2. unknown_tool 404 + suggestions on MCP run_calculation, MCP run_batch, REST /api/tools
    mcp_unk = await call_mcp_tool(
        mcp_client, "run_calculation", {"tool": "bazi_birth_chrat", "arguments": {}}
    )
    assert not mcp_unk.ok and mcp_unk.status_code == 404
    assert mcp_unk.payload.get("error_code") == "unknown_tool"
    assert (
        "bazi_birth_chart"
        in extract_error_issues(mcp_unk.payload)[0]["constraints"]["suggestions"]
    )

    batch_unk = await call_mcp_tool(
        mcp_client,
        "run_batch",
        {
            "calls": [{"id": "bad", "tool": "bazi_birth_chrat", "arguments": {}}],
            "as_of": e2e_as_of,
        },
    )
    assert batch_unk.ok and batch_unk.payload["status"] == "error"
    assert batch_unk.payload["succeeded"] == 0 and batch_unk.payload["failed"] == 1
    batch_unk_err = batch_unk.payload["results"][0]["error"]
    assert batch_unk_err.get("status_code") == 404
    assert batch_unk_err.get("error_code") == "unknown_tool"
    assert (
        "bazi_birth_chart"
        in extract_error_issues(batch_unk_err)[0]["constraints"]["suggestions"]
    )

    rest_unk = call_rest(
        rest_client, "GET", "/api/tools", params={"tool": "bazi_birth_chrat"}
    )
    assert not rest_unk.ok and rest_unk.status_code == 404
    rest_unk_issues = extract_error_issues(rest_unk.payload)
    assert rest_unk_issues and rest_unk_issues[0]["code"] == "unknown_tool"
    assert "bazi_birth_chart" in rest_unk_issues[0]["constraints"]["suggestions"]

    # 3. CLI usage_error (exit 2) for legacy --detail flag and missing batch --request-file;
    #    CLI --request-file partial JSON missing required business fields -> validation_error (exit 1)
    cli_detail = call_cli_tool(
        "gua_lookup",
        augmented_inputs_for("gua_lookup", all_tool_specs),
        as_of=e2e_as_of,
        extra_flags=["--detail", "compact"],
    )
    cli_no_file = call_cli(["batch"])
    for out in (cli_detail, cli_no_file):
        assert not out.ok and out.exit_code == 2
        assert out.payload.get("error_code") == "usage_error"

    cli_partial_file = call_cli(
        ["bazi_birth_chart", "--request-file", "-"],
        stdin_text="{}",
    )
    assert not cli_partial_file.ok and cli_partial_file.exit_code == 1
    assert cli_partial_file.payload.get("error_code") == "validation_error"
    assert any(
        issue["code"] == "missing"
        for issue in extract_error_issues(cli_partial_file.payload)
    )

    # 3b. REST unmatched route -> not_found (404) & wrong HTTP method -> method_not_allowed (405)
    rest_not_found = call_rest(rest_client, "GET", "/api/does-not-exist-route")
    assert not rest_not_found.ok and rest_not_found.status_code == 404
    assert rest_not_found.payload.get("error_code") == "not_found"

    rest_method_not_allowed = call_rest(
        rest_client, "GET", rest_path_for("bazi_birth_chart", all_tool_specs)
    )
    assert not rest_method_not_allowed.ok and rest_method_not_allowed.status_code == 405
    assert rest_method_not_allowed.payload.get("error_code") == "method_not_allowed"

    # 4. REST 401 authentication_required with WWW-Authenticate: APIKey
    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={"e2e": "secret-k"}),
    )
    try:
        with TestClient(api.app) as auth_client:
            resp = auth_client.post(
                rest_path_for("gua_lookup", all_tool_specs),
                json=augmented_inputs_for("gua_lookup", all_tool_specs),
            )
            assert resp.status_code == 401
            assert resp.headers.get("WWW-Authenticate") == "APIKey"
            assert resp.json().get("error_code") == "authentication_required"
    finally:
        api._reset_runtime_state_for_tests()


@pytest.mark.parametrize(
    "tool_name,extra",
    (
        ("bazi_birth_chart", {}),
        ("bazi_timing", {"scope": "comprehensive"}),
        ("bazi_timing", {"scope": "luck_cycles"}),
        ("bazi_timing", {"scope": "yearly"}),
        ("bazi_timing", {"scope": "monthly"}),
        ("bazi_timing", {"scope": "daily"}),
        ("bazi_timing", {"scope": "hourly"}),
        ("solar_term_timeline", {}),
        ("ziwei_birth_chart", {}),
        ("ziwei_timing", {}),
        ("liuren", {"mode": "yearly_timing"}),
    ),
)
def test_unknown_birth_place_rejected_422_across_12_bazi_ziwei_tools(
    e2e_as_of: str,
    tool_name: str,
    extra: dict[str, object],
) -> None:
    base: dict[str, Any] = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "gender": "male",
        "birth_place": "火星基地",
        **extra,
    }
    if tool_name == "liuren":
        base.update(
            {
                "analysis_year": 2026,
                "analysis_month": 4,
                "analysis_day": 6,
                "analysis_hour": 9,
            }
        )
    err = call_python_run(tool_name, base, as_of=e2e_as_of)
    assert not err.ok
    assert err.status_code == 422
    assert err.payload.get("error_code") == "validation_error"
    issues = extract_error_issues(err.payload)
    assert issues and issues[0]["code"] == "unknown_place"
    assert issues[0]["path"] == "birth_place"


@pytest.mark.asyncio
async def test_python_sdk_unified_error_envelopes_and_mcp_extra_field_hints(
    mcp_client: Client,
) -> None:
    import fatebridge

    # 1. Python SDK run() returns structured envelopes for unknown tool & non-mapping arguments
    unk = fatebridge.run("bazi_birth_chat")
    assert unk["error_code"] == "unknown_tool"
    assert unk["status_code"] == 404
    assert unk["retryable"] is False
    assert "bazi_birth_chart" in unk["issues"][0]["constraints"]["suggestions"]

    non_map = fatebridge.run("bazi_birth_chart", "bad-arguments")  # type: ignore[arg-type]
    assert non_map["error_code"] == "validation_error"
    assert non_map["status_code"] == 422
    assert non_map["retryable"] is False
    assert non_map["issues"][0]["code"] == "dict_type"

    # 2. run_calculation vs run_batch stray domain parameter hints
    mcp_calc_stray = await call_mcp_tool(
        mcp_client,
        "run_calculation",
        {"tool": "qimen", "ju_method": "zhirun"},
    )
    assert not mcp_calc_stray.ok and mcp_calc_stray.status_code == 422
    calc_issue = extract_error_issues(mcp_calc_stray.payload)[0]
    assert calc_issue["constraints"]["hint"] == "工具专属参数应放在 arguments 对象内"

    mcp_batch_stray = await call_mcp_tool(
        mcp_client,
        "run_batch",
        {"calls": [{"tool": "qimen", "ju_method": "zhirun"}]},
    )
    assert not mcp_batch_stray.ok and mcp_batch_stray.status_code == 422
    batch_issue = extract_error_issues(mcp_batch_stray.payload)[0]
    assert (
        batch_issue["constraints"]["hint"]
        == "工具专属参数应放在 calls[].arguments 对象内"
    )

    # 3. Unknown birth_place allowed when explicit coordinates or timezone or "未提供" is given
    ok_coord = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "gender": "male",
            "birth_place": "火星基地",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
        },
    )
    assert "error" not in ok_coord
    ok_tz = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "gender": "male",
            "birth_place": "火星基地",
            "birth_timezone": "Asia/Shanghai",
        },
    )
    assert "error" not in ok_tz
    ok_unprovided = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "gender": "male",
            "birth_hour": 10,
            "birth_place": "未提供",
        },
    )
    assert "error" not in ok_unprovided


@pytest.mark.asyncio
async def test_batch_null_subjects_defaults_arguments_parity_across_surfaces(
    mcp_client: Client,
    rest_client: TestClient,
    e2e_as_of: str,
) -> None:
    """subjects=None, defaults=None, arguments=None succeed identically across REST, MCP, CLI, and SDK."""
    import fatebridge

    batch_payload: dict[str, Any] = {
        "subjects": None,
        "defaults": None,
        "context": {
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 12,
            "analysis_hour": 12,
            "analysis_timezone": "Asia/Shanghai",
        },
        "as_of": e2e_as_of,
        "calls": [{"id": "q1", "tool": "qimen", "arguments": None}],
    }
    py_res = fatebridge.batch(
        calls=[{"id": "q1", "tool": "qimen", "arguments": None}],
        subjects=None,
        context=batch_payload["context"],
        defaults=None,
        as_of=e2e_as_of,
    )
    rest_out = call_rest(rest_client, "POST", "/api/batch", json_body=batch_payload)
    mcp_out = await call_mcp_tool(mcp_client, "run_batch", batch_payload)
    cli_out = call_cli(
        ["batch", "--request-file", "-"],
        stdin_text=json.dumps(batch_payload, ensure_ascii=False),
    )

    assert py_res["status"] == "ok" and py_res["failed"] == 0
    assert rest_out.ok and mcp_out.ok and cli_out.ok
    for out in (rest_out, mcp_out, cli_out):
        assert out.payload["status"] == "ok"
        assert out.payload["failed"] == 0
        assert (
            out.payload["results"][0]["result"]["palaces"]
            == py_res["results"][0]["result"]["palaces"]
        )
