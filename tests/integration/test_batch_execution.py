"""Integration tests for stateless batch / multi-subject / multi-tool execution."""

from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client
from pydantic import ValidationError

import fatebridge.api as api
from fatebridge import cli
from fatebridge.application.batch import (
    BatchCall,
    BatchRequest,
    SubjectProfile,
    execute_batch,
    resolve_call_arguments,
)
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.utils.errors import ParameterError
from tests.support.transports import cached_mcp_app

SPECS = {spec.name: spec for spec in all_catalog()}

ALICE_PROFILE = {
    "name": "Alice",
    "gender": "female",
    "birth_date": "1990-05-15",
    "birth_time": "10:30:00",
    "birth_place": "上海",
    "birth_longitude": 121.4737,
    "birth_latitude": 31.2304,
    "birth_timezone": "Asia/Shanghai",
    "use_true_solar_time": True,
}

BOB_PROFILE = {
    "name": "Bob",
    "gender": "male",
    "birth_year": 1992,
    "birth_month": 3,
    "birth_day": 2,
    "birth_hour": 8,
    "birth_minute": 18,
    "birth_place": "北京",
    "birth_longitude": 116.4074,
    "birth_latitude": 39.9042,
    "birth_timezone": "Asia/Shanghai",
    "use_true_solar_time": False,
}


def _strip_run_metadata(batch_payload: dict[str, object]) -> dict[str, object]:
    normalized = {**batch_payload, "results": []}
    for entry in batch_payload["results"]:
        assert isinstance(entry, dict)
        cleaned = dict(entry)
        if cleaned.get("ok") and isinstance(cleaned.get("result"), dict):
            cleaned["result"] = {
                k: v for k, v in cleaned["result"].items() if k != "run_metadata"
            }
        normalized["results"].append(cleaned)
    return normalized


def test_subject_profile_auto_parses_birth_date_and_time() -> None:
    profile = SubjectProfile.model_validate(
        {
            "name": "Demo",
            "gender": "female",
            "birth_date": "1990-05-15",
            "birth_time": "10:30:45",
        }
    )
    assert (profile.birth_year, profile.birth_month, profile.birth_day) == (1990, 5, 15)
    assert (profile.birth_hour, profile.birth_minute, profile.birth_second) == (
        10,
        30,
        45,
    )

    with pytest.raises(ValidationError):
        SubjectProfile.model_validate({"birth_date": "1990-02-30"})
    with pytest.raises(ValidationError):
        SubjectProfile.model_validate({"birth_time": "25:00"})
    with pytest.raises(ValidationError):
        SubjectProfile.model_validate({"unknown_key": 1})


def test_resolve_call_arguments_precedence_and_dynamic_mapping() -> None:
    subjects = {
        "alice": SubjectProfile.model_validate(
            {**ALICE_PROFILE, "use_true_solar_time": True}
        ),
        "bob": SubjectProfile.model_validate(BOB_PROFILE),
    }
    defaults: dict[str, object] = {
        "house_system": "placidus",
        "zodiac_type": "tropical",
        "zi_hour_policy": "night_zi_same_day_next_hour_stem",
        "use_true_solar_time": False,
        "analysis_year": 2026,
    }

    bazi_args = resolve_call_arguments(
        SPECS["bazi_birth_chart"],
        BatchCall(
            tool="bazi_birth_chart",
            subject="alice",
            arguments={"analysis_year": 2028, "use_true_solar_time": False},
        ),
        subjects=subjects,
        defaults=defaults,
    )
    # Filtered defaults omit western-only keys like house_system/zodiac_type
    assert "house_system" not in bazi_args
    assert "zodiac_type" not in bazi_args
    assert bazi_args["zi_hour_policy"] == "night_zi_same_day_next_hour_stem"
    # Precedence: defaults (2026) < call.arguments (2028)
    assert bazi_args["analysis_year"] == 2028
    # Precedence: defaults (False) < subject (True) < call.arguments (False)
    assert bazi_args["use_true_solar_time"] is False
    assert bazi_args["birth_year"] == 1990
    assert bazi_args["birth_timezone"] == "Asia/Shanghai"

    # Subject overrides defaults when arguments does not specify the key
    astro_args = resolve_call_arguments(
        SPECS["astrology_chart"],
        BatchCall(tool="astrology_chart", subject="alice"),
        subjects=subjects,
        defaults=defaults,
    )
    assert astro_args["house_system"] == "placidus"
    assert astro_args["zodiac_type"] == "tropical"
    assert astro_args["use_true_solar_time"] is True
    assert "zi_hour_policy" not in astro_args

    # Natal divination tools map canonical birth_* fields directly from subject
    heluo_args = resolve_call_arguments(
        SPECS["heluo"],
        BatchCall(tool="heluo", subject="bob"),
        subjects=subjects,
        defaults=defaults,
    )
    assert (
        heluo_args["birth_year"],
        heluo_args["birth_month"],
        heluo_args["birth_day"],
        heluo_args["birth_hour"],
        heluo_args["birth_minute"],
    ) == (1992, 3, 2, 8, 18)
    assert heluo_args["birth_timezone"] == "Asia/Shanghai"
    assert heluo_args["birth_longitude"] == 116.4074
    assert heluo_args["birth_latitude"] == 39.9042
    assert heluo_args["gender"] == "male"

    # Fengshui minggua receives canonical birth fields directly and resolves DST (+09:00) inside MingguaRequest
    minggua_args = resolve_call_arguments(
        SPECS["fengshui_minggua"],
        BatchCall(tool="fengshui_minggua", subject="alice"),
        subjects=subjects,
        defaults=defaults,
    )
    assert minggua_args["birth_date"] == "1990-05-15"
    assert (minggua_args["birth_hour"], minggua_args["birth_minute"]) == (10, 30)
    assert "effective_birth_year" not in minggua_args
    assert minggua_args["birth_timezone"] == "Asia/Shanghai"
    minggua_req = SPECS["fengshui_minggua"].request_model.model_validate(minggua_args)
    resolved_dt = minggua_req.resolved_birth_at()
    assert (
        resolved_dt is not None
        and resolved_dt.isoformat() == "1990-05-15T10:30:00+09:00"
    )

    # Unknown birth hour / date-only subject stays untimed without birth_hour
    unknown_hour_subjects = {
        "u": SubjectProfile.model_validate(
            {
                "birth_date": "1990-05-15",
                "birth_time_unknown": True,
                "birth_timezone": "Asia/Shanghai",
                "gender": "male",
            }
        )
    }
    minggua_date_only = resolve_call_arguments(
        SPECS["fengshui_minggua"],
        BatchCall(tool="fengshui_minggua", subject="u"),
        subjects=unknown_hour_subjects,
        defaults={},
    )
    assert minggua_date_only["birth_date"] == "1990-05-15"
    assert "birth_hour" not in minggua_date_only

    # Subject with only civil birth_year=1988 must NOT be promoted to effective_birth_year
    year_only_subjects = {
        "y": SubjectProfile.model_validate({"birth_year": 1988, "gender": "male"})
    }
    minggua_year_only = resolve_call_arguments(
        SPECS["fengshui_minggua"],
        BatchCall(tool="fengshui_minggua", subject="y"),
        subjects=year_only_subjects,
        defaults={},
    )
    assert minggua_year_only == {"gender": "male"}
    assess_year_only = resolve_call_arguments(
        SPECS["fengshui_assess"],
        BatchCall(tool="fengshui_assess", subjects=["y"]),
        subjects=year_only_subjects,
        defaults={},
    )
    assert assess_year_only == {"occupants": [{"subject_id": "y", "gender": "male"}]}


def test_single_subject_fanout_and_shared_as_of() -> None:
    request = BatchRequest.model_validate(
        {
            "subjects": {"alice": ALICE_PROFILE},
            "context": {
                "analysis_year": 2026,
                "analysis_month": 10,
                "analysis_day": 12,
                "analysis_hour": 12,
                "analysis_minute": 0,
                "analysis_timezone": "Asia/Shanghai",
                "analysis_place": "上海",
            },
            "defaults": {
                "house_system": "placidus",
                "zodiac_type": "tropical",
                "school": "default",
                "zi_hour_policy": "day_rollover_at_23",
            },
            "calls": [
                {
                    "id": "bazi",
                    "tool": "bazi_birth_chart",
                    "subject": "alice",
                    "fields": ["day_master"],
                },
                {
                    "id": "ziwei",
                    "tool": "ziwei_birth_chart",
                    "subject": "alice",
                    "include": ["*"],
                },
                {"id": "astro", "tool": "astrology_chart", "subject": "alice"},
                {"id": "vedic", "tool": "vedic_chart", "subject": "alice"},
                {"id": "suzhan", "tool": "suzhan"},
                {
                    "id": "lunar",
                    "tool": "lunar_calendar_time",
                    "arguments": {"use_true_solar_time": True},
                },
                {"id": "minggua", "tool": "fengshui_minggua", "subject": "alice"},
            ],
        }
    )
    payload = execute_batch(SPECS, request)
    assert payload["status"] == "ok"
    assert payload["succeeded"] == 7
    assert payload["failed"] == 0
    assert isinstance(payload["as_of"], str) and payload["as_of"].endswith("Z")

    results = payload["results"]
    assert [item["id"] for item in results] == [
        "bazi",
        "ziwei",
        "astro",
        "vedic",
        "suzhan",
        "lunar",
        "minggua",
    ]
    assert all(item["ok"] for item in results)

    # Fields projection on call 0 (clock-free; omits telemetry, retains only actionable approximation alert if degraded)
    bazi_res = results[0]["result"]
    assert {k for k in bazi_res if k != "run_metadata"} == {"day_master"}
    if "run_metadata" in bazi_res:
        assert bazi_res["run_metadata"]["engine_is_approximate"] is True
        assert set(bazi_res["run_metadata"]) <= {
            "engine_is_approximate",
            "ephemeris_model",
            "warnings",
        }
    # Call 1 requested include=["*"] -> retains full receipt including as_of/tool_name
    ziwei_res = results[1]["result"]
    assert ziwei_res["run_metadata"]["as_of"] == payload["as_of"]
    assert ziwei_res["run_metadata"]["tool_name"] == "ziwei_birth_chart"
    assert "run_id" in ziwei_res["run_metadata"]
    assert "replay" not in ziwei_res["run_metadata"]
    # Call 2 uses default delivery -> omits high-entropy receipt telemetry
    astro_res = results[2]["result"]
    assert "run_id" not in astro_res["run_metadata"]
    assert "as_of" not in astro_res["run_metadata"]


def test_multi_subject_compatibility_and_fengshui_pairing() -> None:
    request = BatchRequest.model_validate(
        {
            "subjects": {"alice": ALICE_PROFILE, "bob": BOB_PROFILE},
            "defaults": {
                "house_system": "placidus",
                "zodiac_type": "tropical",
                "relationship_type": "marriage",
                "relative_mode": "composite",
            },
            "as_of": "2026-10-12T12:00:00+08:00",
            "calls": [
                {
                    "id": "bazi_pair",
                    "tool": "bazi_compatibility",
                    "subjects": ["alice", "bob"],
                },
                {
                    "id": "astro_pair",
                    "tool": "relationship_chart",
                    "subjects": ["alice", "bob"],
                },
                {
                    "id": "sukuyo_pair",
                    "tool": "sukuyo_compatibility",
                    "subjects": ["alice", "bob"],
                },
                {
                    "id": "bazhai",
                    "tool": "fengshui_school_analysis",
                    "subjects": ["alice", "bob"],
                    "arguments": {
                        "school": "bazhai",
                        "house": {"sitting_trigram": "kan"},
                    },
                },
                {
                    "id": "assess",
                    "tool": "fengshui_assess",
                    "subjects": ["alice", "bob"],
                    "arguments": {"house": {"sitting_trigram": "kan"}},
                    "include": ["*"],
                },
            ],
        }
    )
    payload = execute_batch(SPECS, request)
    assert payload["status"] == "ok"
    assert payload["succeeded"] == 5
    assert payload["failed"] == 0
    assert payload["as_of"] == "2026-10-12T04:00:00Z"

    by_id = {item["id"]: item["result"] for item in payload["results"]}
    assert "cross_chart_relations" in by_id["bazi_pair"]
    assert (
        by_id["astro_pair"]["relationship_profile"]["relative_mode_normalized"]
        == "composite"
    )
    assert by_id["sukuyo_pair"]["person1"]["name"] == "Alice"
    assert by_id["sukuyo_pair"]["person2"]["name"] == "Bob"
    assert "bazhai" in by_id["bazhai"]["layers"]
    assert "layers" in by_id["assess"]


def test_batch_error_isolation_stop_on_error_and_upfront_subject_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Unknown subject reference fails up front before any execution runs.
    monkeypatch.setattr(
        "fatebridge.application.batch.run_tool",
        lambda *args, **kwargs: pytest.fail("must not execute with unknown subject"),
    )
    bad_ref_req = BatchRequest.model_validate(
        {
            "subjects": {"alice": ALICE_PROFILE},
            "calls": [{"tool": "bazi_birth_chart", "subject": "charlie"}],
        }
    )
    with pytest.raises(ParameterError) as exc_info:
        execute_batch(SPECS, bad_ref_req)
    issue = exc_info.value.issues[0]
    assert issue["code"] == "unknown_subject"
    assert issue["path"] == "calls.0.subject"
    assert issue["constraints"] == {"available": ["alice"]}


def test_batch_partial_error_all_error_and_stop_on_error() -> None:
    # Partial error continues past failures
    partial_req = BatchRequest.model_validate(
        {
            "subjects": {"alice": ALICE_PROFILE},
            "as_of": "2026-10-12T04:00:00Z",
            "calls": [
                {"id": "ok1", "tool": "bazi_birth_chart", "subject": "alice"},
                {"id": "bad_tool", "tool": "bazi_birth_chrat", "subject": "alice"},
                {
                    "id": "bad_field",
                    "tool": "bazi_birth_chart",
                    "subject": "alice",
                    "fields": ["nonexistent_xyz"],
                },
                {"id": "ok2", "tool": "fengshui_minggua", "subject": "alice"},
            ],
        }
    )
    partial = execute_batch(SPECS, partial_req)
    assert partial["status"] == "partial_error"
    assert partial["succeeded"] == 2
    assert partial["failed"] == 2
    assert len(partial["results"]) == 4
    assert partial["results"][1]["error"]["error_code"] == "unknown_tool"
    assert (
        "bazi_birth_chart"
        in partial["results"][1]["error"]["issues"][0]["constraints"]["suggestions"]
    )
    assert (
        partial["results"][2]["error"]["issues"][0]["code"] == "unknown_projection_path"
    )

    # stop_on_error=True stops at first failure
    stop_req = BatchRequest.model_validate(
        {
            "subjects": {"alice": ALICE_PROFILE},
            "as_of": "2026-10-12T04:00:00Z",
            "stop_on_error": True,
            "calls": [
                {"id": "ok1", "tool": "bazi_birth_chart", "subject": "alice"},
                {"id": "bad_tool", "tool": "no_such_tool"},
                {"id": "skipped", "tool": "fengshui_minggua", "subject": "alice"},
            ],
        }
    )
    stopped = execute_batch(SPECS, stop_req)
    assert stopped["status"] == "partial_error"
    assert stopped["succeeded"] == 1
    assert stopped["failed"] == 1
    assert [item["id"] for item in stopped["results"]] == ["ok1", "bad_tool"]

    # All calls fail -> status == "error"
    all_err_req = BatchRequest.model_validate(
        {
            "calls": [{"id": "bad", "tool": "no_such_tool"}],
        }
    )
    all_err = execute_batch(SPECS, all_err_req)
    assert all_err["status"] == "error"
    assert all_err["succeeded"] == 0
    assert all_err["failed"] == 1


def test_three_surface_batch_parity_mcp_rest_cli(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """MCP run_batch, REST POST /api/batch, and CLI `batch --request-file` produce identical payloads."""
    request_payload = {
        "subjects": {"alice": ALICE_PROFILE, "bob": BOB_PROFILE},
        "defaults": {
            "house_system": "placidus",
            "zodiac_type": "tropical",
            "relationship_type": "general",
        },
        "as_of": "2026-10-12T12:00:00+08:00",
        "calls": [
            {
                "id": "alice_bazi",
                "tool": "bazi_birth_chart",
                "subject": "alice",
                "fields": ["day_master"],
            },
            {
                "id": "alice_astro",
                "tool": "astrology_chart",
                "subject": "alice",
                "include": ["*"],
            },
            {
                "id": "pair_bazi",
                "tool": "bazi_compatibility",
                "subjects": ["alice", "bob"],
            },
            {
                "id": "alice_minggua",
                "tool": "fengshui_minggua",
                "subject": "alice",
            },
        ],
    }

    # 1. REST POST /api/batch
    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    client_http = TestClient(api.app)
    rest_res = client_http.post("/api/batch", json=request_payload)
    assert rest_res.status_code == 200, rest_res.text
    rest_body = rest_res.json()

    # 2. MCP run_batch
    async def mcp_call():
        async with Client(cached_mcp_app()) as mcp_client:
            return await mcp_client.call_tool("run_batch", request_payload)

    mcp_res = asyncio.run(mcp_call())
    assert not mcp_res.is_error
    mcp_body = mcp_res.structured_content
    assert mcp_body is not None

    # 3. CLI batch --request-file <path>
    req_file = tmp_path / "batch.json"
    req_file.write_text(
        json.dumps(request_payload, ensure_ascii=False), encoding="utf-8"
    )
    capsys.readouterr()
    code = cli.run(["batch", "--request-file", str(req_file)])
    assert code == 0
    cli_body = json.loads(capsys.readouterr().out)

    # 4. CLI batch --request-file - (stdin)
    monkeypatch.setattr(
        cli.sys, "stdin", io.StringIO(json.dumps(request_payload, ensure_ascii=False))
    )
    code_stdin = cli.run(["batch", "--request-file", "-"])
    assert code_stdin == 0
    cli_stdin_body = json.loads(capsys.readouterr().out)

    assert (
        _strip_run_metadata(rest_body)
        == _strip_run_metadata(mcp_body)
        == _strip_run_metadata(cli_body)
        == _strip_run_metadata(cli_stdin_body)
    )
    assert (
        rest_body["as_of"]
        == mcp_body["as_of"]
        == cli_body["as_of"]
        == "2026-10-12T04:00:00Z"
    )


def test_batch_boundary_errors_across_surfaces(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    bad_subject_payload = {
        "subjects": {"alice": ALICE_PROFILE},
        "calls": [{"tool": "bazi_birth_chart", "subject": "missing_person"}],
    }

    # REST unknown subject -> 422 ErrorEnvelope
    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    rest_err = TestClient(api.app).post("/api/batch", json=bad_subject_payload)
    assert rest_err.status_code == 422
    assert rest_err.json()["error_code"] == "validation_error"
    assert rest_err.json()["issues"][0]["code"] == "unknown_subject"

    # MCP unknown subject -> is_error=True
    async def mcp_bad():
        async with Client(cached_mcp_app()) as mcp_client:
            return await mcp_client.call_tool(
                "run_batch", bad_subject_payload, raise_on_error=False
            )

    mcp_err = asyncio.run(mcp_bad())
    assert mcp_err.is_error
    assert mcp_err.structured_content["issues"][0]["code"] == "unknown_subject"

    # CLI unknown subject -> exit 1 JSON
    bad_file = tmp_path / "bad_subject.json"
    bad_file.write_text(json.dumps(bad_subject_payload), encoding="utf-8")
    capsys.readouterr()
    assert cli.run(["batch", "--request-file", str(bad_file)]) == 1
    cli_err = json.loads(capsys.readouterr().out)
    assert cli_err["issues"][0]["code"] == "unknown_subject"

    # CLI missing / invalid file -> exit 2 usage_error
    assert cli.run(["batch", "--request-file", str(tmp_path / "missing.json")]) == 2
    usage_err = json.loads(capsys.readouterr().out)
    assert usage_err["error_code"] == "usage_error"


def test_batch_field_level_validation_and_call_suggestions() -> None:
    with pytest.raises(ValidationError) as subj_err:
        SubjectProfile.model_validate({"birth_date": "1990-02-30"})
    assert subj_err.value.errors()[0]["ctx"]["path"] == "birth_date"

    with pytest.raises(ValidationError) as call_err:
        BatchCall.model_validate(
            {"tool": "bazi_birth_chart", "subject": "a", "subjects": ["a"]}
        )
    assert call_err.value.errors()[0]["ctx"]["path"] == "subjects"

    bad_arg_req = BatchRequest.model_validate(
        {
            "subjects": {"alice": ALICE_PROFILE},
            "calls": [
                {
                    "id": "typo",
                    "tool": "bazi_birth_chart",
                    "subject": "alice",
                    "arguments": {"birth_huor": 10},
                }
            ],
        }
    )
    res = execute_batch(SPECS, bad_arg_req)
    assert res["status"] == "error"
    issue = res["results"][0]["error"]["issues"][0]
    assert issue["code"] == "extra_forbidden"
    assert issue["path"] == "birth_huor"
    assert "birth_hour" in issue["constraints"]["suggestions"]
    assert "birth_hour" in issue["constraints"]["allowed_fields"]


def test_batch_analysis_context_place_and_nested_extra_diagnostics(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    batch_payload = {
        "context": {
            "analysis_datetime": "2026-04-06T09:30:00+08:00",
            "analysis_place": "杭州西湖区",
        },
        "calls": [
            {"id": "qm", "tool": "qimen"},
            {"id": "lr", "tool": "liuren"},
            {"id": "jk", "tool": "jinkou"},
            {"id": "mh", "tool": "meihua"},
            {
                "id": "hr",
                "tool": "western_event_chart",
                "arguments": {"event_kind": "horary"},
            },
            {"id": "ss", "tool": "sanshi_combined_chart"},
        ],
    }
    res = execute_batch(SPECS, BatchRequest.model_validate(batch_payload))
    assert res["status"] == "ok", res
    assert res["succeeded"] == 6

    example = cli.run(["batch", "--example"])
    assert example == 0
    ex_json = json.loads(capsys.readouterr().out)
    assert "context" in ex_json
    assert "defaults" in ex_json
    assert "as_of" in ex_json
    assert any("arguments" in c for c in ex_json["calls"])

    # Nested extra_forbidden returns allowed_fields & synonym suggestions on REST/MCP/CLI
    bad_nested_payload = {
        "context": {"analysis_datetime": "2026-04-06T09:30:00+08:00"},
        "calls": [
            {"tool": "qimen", "params": {"qimen_options": {"ju_method": "zhirun"}}}
        ],
    }
    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    rest_err = TestClient(api.app).post("/api/batch", json=bad_nested_payload)
    assert rest_err.status_code == 422
    rest_issue = rest_err.json()["issues"][0]
    assert rest_issue["code"] == "extra_forbidden"
    assert rest_issue["constraints"]["suggestions"][0] == "arguments"
    assert "arguments" in rest_issue["constraints"]["allowed_fields"]

    bad_file = tmp_path / "bad_nested.json"
    bad_file.write_text(json.dumps(bad_nested_payload), encoding="utf-8")
    assert cli.run(["batch", "--request-file", str(bad_file)]) == 1
    cli_issue = json.loads(capsys.readouterr().out)["issues"][0]
    assert "arguments" in cli_issue["constraints"]["allowed_fields"]
    assert cli_issue["constraints"]["suggestions"][0] == "arguments"


def test_single_tool_offline_place_resolution() -> None:
    from fatebridge.core.requests.divination import MeihuaAnalysisRequest
    from fatebridge.core.requests.sanshi import (
        JinkouAnalysisRequest,
        LiurenChartRequest,
        QimenAnalysisRequest,
        SanShiUnitedRequest,
    )
    from fatebridge.core.requests.western_events import (
        AstroHoraryRequest,
        AstroMundaneRequest,
    )

    qm = QimenAnalysisRequest(
        analysis_year=2026,
        analysis_month=4,
        analysis_day=6,
        analysis_hour=9,
        analysis_place="杭州西湖区",
    )
    assert qm.analysis_longitude is not None and 120.0 < qm.analysis_longitude < 120.3
    assert qm.analysis_timezone == "Asia/Shanghai"
    assert "analysis_place" not in qm.service_inputs()

    lr = LiurenChartRequest(
        analysis_year=2026,
        analysis_month=4,
        analysis_day=6,
        analysis_hour=9,
        analysis_place="杭州西湖区",
    )
    assert lr.analysis_latitude is not None and 30.1 < lr.analysis_latitude < 30.4

    jk = JinkouAnalysisRequest(
        analysis_year=2026,
        analysis_month=4,
        analysis_day=6,
        analysis_hour=9,
        analysis_place="杭州西湖区",
    )
    assert jk.analysis_longitude is not None

    mh = MeihuaAnalysisRequest(
        analysis_year=2026,
        analysis_month=4,
        analysis_day=6,
        analysis_hour=9,
        analysis_place="杭州西湖区",
    )
    assert mh.analysis_longitude is not None and mh.analysis_timezone == "Asia/Shanghai"
    assert "analysis_place" not in mh.service_inputs()

    ss = SanShiUnitedRequest(
        analysis_year=2026,
        analysis_month=4,
        analysis_day=6,
        analysis_hour=9,
        analysis_minute=30,
        analysis_place="杭州西湖区",
    )
    assert ss.analysis_longitude is not None and float(ss.analysis_longitude) < 120.3
    assert ss.analysis_timezone == "Asia/Shanghai"
    assert "analysis_place" not in ss.service_inputs()

    hr = AstroHoraryRequest(
        analysis_year=2026,
        analysis_month=4,
        analysis_day=6,
        analysis_hour=9,
        analysis_place="杭州西湖区",
    )
    assert hr.analysis_longitude is not None and hr.analysis_latitude is not None
    assert hr.analysis_timezone == "Asia/Shanghai"
    assert "analysis_place" not in hr.service_inputs()

    # Solar clock must NOT populate analysis_timezone even when analysis_place is supplied
    hr_solar = AstroHoraryRequest(
        analysis_year=2026,
        analysis_month=4,
        analysis_day=6,
        analysis_hour=9,
        analysis_clock_basis="local_mean_solar",
        analysis_place="杭州西湖区",
    )
    assert (
        hr_solar.analysis_longitude is not None and hr_solar.analysis_timezone is None
    )

    mn = AstroMundaneRequest(analysis_year=2026, analysis_place="杭州西湖区")
    assert mn.analysis_longitude is not None and mn.analysis_timezone == "Asia/Shanghai"
    assert "analysis_place" not in mn.service_inputs()


def test_batch_memoizes_shared_primitives_without_cross_batch_leakage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fatebridge.core.metaphysics.seed as seed_mod
    import fatebridge.core.qimen.ju as qimen_ju

    seed_calls = 0
    orig_build_seed = seed_mod.build_metaphysics_seed

    def tracked_seed(*args, **kwargs):
        nonlocal seed_calls
        seed_calls += 1
        return orig_build_seed(*args, **kwargs)

    monkeypatch.setattr(seed_mod, "build_metaphysics_seed", tracked_seed)

    qimen_calls = 0
    orig_assemble_qimen = qimen_ju.build_qimen_board

    def tracked_qimen(*args, **kwargs):
        nonlocal qimen_calls
        qimen_calls += 1
        return orig_assemble_qimen(*args, **kwargs)

    monkeypatch.setattr(qimen_ju, "build_qimen_board", tracked_qimen)

    batch_req = BatchRequest.model_validate(
        {
            "context": {
                "analysis_datetime": "2026-04-06T09:30:00+08:00",
                "analysis_place": "杭州西湖区",
            },
            "calls": [
                {"id": "qm", "tool": "qimen"},
                {"id": "lr", "tool": "liuren"},
                {"id": "jk", "tool": "jinkou"},
                {"id": "ss", "tool": "sanshi_combined_chart"},
                {"id": "qm_dup", "tool": "qimen"},
            ],
            "as_of": "2026-04-06T09:30:00+08:00",
        }
    )
    res1 = execute_batch(SPECS, batch_req)
    assert res1["status"] == "ok" and res1["succeeded"] == 5
    # qimen/liuren_chart/jinkou share one build_analysis_seed call, and qm_dup hits raw cache
    assert seed_calls <= 2, f"Expected memoized seed builds <= 2, got {seed_calls}"
    assert qimen_calls <= 2, f"Expected memoized qimen builds <= 2, got {qimen_calls}"

    # Second independent batch must NOT reuse stale cache entries across scopes
    prev_seed_calls = seed_calls
    res2 = execute_batch(SPECS, batch_req)
    assert res2["status"] == "ok"
    assert seed_calls > prev_seed_calls


def test_batch_unseeded_random_calls_are_not_cached_even_with_explicit_seed_none() -> (
    None
):
    req = BatchRequest.model_validate(
        {
            "context": {
                "analysis_year": 2026,
                "analysis_month": 10,
                "analysis_day": 12,
                "analysis_hour": 12,
                "analysis_minute": 0,
                "analysis_timezone": "+08:00",
            },
            "calls": [
                {
                    "id": f"unseeded_{idx}",
                    "tool": "liuyao",
                    "arguments": {"method": "coin", "seed": None},
                }
                for idx in range(5)
            ]
            + [
                {
                    "id": "seeded_1",
                    "tool": "liuyao",
                    "arguments": {"method": "coin", "seed": 12345},
                },
                {
                    "id": "seeded_2",
                    "tool": "liuyao",
                    "arguments": {"method": "coin", "seed": 12345},
                },
            ],
        }
    )
    res = execute_batch(SPECS, req)
    assert res["status"] == "ok" and res["succeeded"] == 7
    by_id = {item["id"]: item["result"] for item in res["results"]}
    unseeded_seeds = [
        by_id[f"unseeded_{idx}"]["run_metadata"]["replay_overrides"]["seed"]
        for idx in range(5)
    ]
    assert len(set(unseeded_seeds)) > 1
    assert (
        by_id["seeded_1"]["run_metadata"]["replay_overrides"]["seed"]
        == by_id["seeded_2"]["run_metadata"]["replay_overrides"]["seed"]
        == 12345
    )
    # Identical >=128 B cast payloads are hoisted losslessly into top-level shared
    cast_ref_1 = by_id["seeded_1"]["cast"]
    cast_ref_2 = by_id["seeded_2"]["cast"]
    assert cast_ref_1 == cast_ref_2
    if "$ref" in cast_ref_1:
        shared_key = cast_ref_1["$ref"].removeprefix("#/shared/")
        assert res["shared"][shared_key]["tosses"]
    else:
        assert cast_ref_1["tosses"] == cast_ref_2["tosses"]


def test_batch_hoist_shared_false_keeps_results_self_contained() -> None:
    req = BatchRequest.model_validate(
        {
            "subjects": {"alice": ALICE_PROFILE},
            "as_of": "2026-10-12T04:00:00Z",
            "calls": [
                {"id": "b1", "tool": "bazi_birth_chart", "subject": "alice"},
                {"id": "b2", "tool": "bazi_birth_chart", "subject": "alice"},
            ],
        }
    )
    hoisted = execute_batch(SPECS, req)
    assert hoisted["status"] == "ok"
    assert "shared" in hoisted
    assert any(
        isinstance(value, dict) and "$ref" in value
        for value in hoisted["results"][0]["result"].values()
    )

    deref = execute_batch(SPECS, req, hoist_shared=False)
    assert deref["status"] == "ok"
    assert "shared" not in deref
    for entry in deref["results"]:
        assert entry["ok"] is True
        assert not any(
            isinstance(value, dict) and "$ref" in value
            for value in entry["result"].values()
        )
        assert "four_pillars" in entry["result"]
        assert "stem" in entry["result"]["four_pillars"]["year"]


def test_batch_lichun_minggua_birth_at_human_design_transit_and_pair_name_policy() -> (
    None
):
    """Lichun-boundary fengshui, human_design transit_datetime context, and optional pair name."""
    lichun_req = BatchRequest.model_validate(
        {
            "subjects": {
                "p_after": {
                    "gender": "male",
                    "birth_year": 2024,
                    "birth_month": 2,
                    "birth_day": 4,
                    "birth_hour": 17,
                    "birth_minute": 15,
                    "birth_second": 30,
                    "birth_timezone": "Asia/Shanghai",
                },
                "p_anon": {
                    "gender": "female",
                    "birth_year": 1992,
                    "birth_month": 3,
                    "birth_day": 2,
                    "birth_hour": 8,
                    "birth_timezone": "Asia/Shanghai",
                },
            },
            "context": {
                "analysis_year": 2026,
                "analysis_month": 10,
                "analysis_day": 12,
                "analysis_hour": 12,
                "analysis_minute": 30,
                "analysis_timezone": "Asia/Shanghai",
                "analysis_place": "北京",
            },
            "as_of": "2026-10-12T04:00:00Z",
            "calls": [
                {"id": "mg", "tool": "fengshui_minggua", "subject": "p_after"},
                {
                    "id": "bz",
                    "tool": "fengshui_school_analysis",
                    "subjects": ["p_after"],
                    "arguments": {
                        "school": "bazhai",
                        "house": {"sitting_trigram": "kan"},
                    },
                },
                {
                    "id": "as",
                    "tool": "fengshui_assess",
                    "subjects": ["p_after"],
                    "arguments": {"house": {"sitting_trigram": "kan"}},
                },
                {"id": "hd_ctx", "tool": "human_design", "subject": "p_after"},
                {
                    "id": "hd_ovr",
                    "tool": "human_design",
                    "subject": "p_after",
                    "arguments": {"analysis_datetime": "2027-01-01T00:00:00+08:00"},
                },
                {
                    "id": "sk",
                    "tool": "sukuyo_compatibility",
                    "subjects": ["p_after", "p_anon"],
                },
            ],
        }
    )
    out = execute_batch(SPECS, lichun_req, hoist_shared=False)
    assert out["status"] == "ok", out
    by_id = {entry["id"]: entry["result"] for entry in out["results"]}

    assert by_id["mg"]["status"] == "complete"
    assert by_id["mg"]["layers"]["minggua"]["time_context"]["effective_year"] == 2024
    assert (
        by_id["bz"]["layers"]["bazhai"]["occupants"][0]["time_context"][
            "effective_year"
        ]
        == 2024
    )
    assert (
        by_id["as"]["layers"]["bazhai"]["occupants"][0]["time_context"][
            "effective_year"
        ]
        == 2024
    )

    hd_ctx_args = resolve_call_arguments(
        SPECS["human_design"],
        lichun_req.calls[3],
        subjects=lichun_req.subjects,
        defaults={},
        context=lichun_req.context,
    )
    assert hd_ctx_args["analysis_datetime"] == "2026-10-12T12:30:00+08:00"
    assert "transit_overlay" in by_id["hd_ctx"]

    hd_ovr_args = resolve_call_arguments(
        SPECS["human_design"],
        lichun_req.calls[4],
        subjects=lichun_req.subjects,
        defaults={},
        context=lichun_req.context,
    )
    assert hd_ovr_args["analysis_datetime"] == "2027-01-01T00:00:00+08:00"

    assert by_id["sk"]["person1"]["name"] == "甲方"
    assert by_id["sk"]["person2"]["name"] == "乙方"


def test_batch_unknown_birth_hour_monthly_timing_and_compatibility() -> None:
    req = BatchRequest.model_validate(
        {
            "subjects": {
                "u1": {
                    "name": "未知甲",
                    "gender": "male",
                    "birth_date": "1990-05-15",
                    "birth_time_unknown": True,
                    "birth_place": "北京",
                },
                "u2": {
                    "name": "未知乙",
                    "gender": "female",
                    "birth_date": "1992-03-02",
                    "birth_time_unknown": True,
                    "birth_place": "上海",
                },
                "k1": BOB_PROFILE,
            },
            "context": {
                "analysis_year": 2026,
                "analysis_month": 3,
                "analysis_day": 10,
                "analysis_hour": 12,
                "analysis_timezone": "Asia/Shanghai",
            },
            "as_of": "2026-03-10T04:00:00Z",
            "calls": [
                {
                    "id": "monthly_u1",
                    "tool": "bazi_timing",
                    "subject": "u1",
                    "arguments": {
                        "scope": "monthly",
                        "window_start": "2025-12-10",
                        "window_end": "2026-01-20",
                        "year_boundary_policy": "gregorian",
                    },
                },
                {
                    "id": "compat_mixed",
                    "tool": "bazi_compatibility",
                    "subjects": ["u1", "k1"],
                    "arguments": {"relationship_type": "marriage"},
                },
                {
                    "id": "compat_both",
                    "tool": "bazi_compatibility",
                    "subjects": ["u1", "u2"],
                },
            ],
        }
    )
    out = execute_batch(SPECS, req, hoist_shared=False)
    assert out["status"] == "ok", out
    assert out["succeeded"] == 3
    by_id = {entry["id"]: entry["result"] for entry in out["results"]}

    monthly = by_id["monthly_u1"]
    assert monthly["coverage"]["mode"] == "three_pillars_hour_unknown"
    assert monthly["coverage"]["known_pillars"] == ["year", "month"]
    assert monthly["timeline_sampling"]["year_boundary_policy"] == "gregorian"
    assert len(json.dumps(monthly, ensure_ascii=False).encode("utf-8")) <= 10240

    mixed = by_id["compat_mixed"]
    assert mixed["natal_contexts"]["person1"]["four_pillars"]["hour"] is None
    assert mixed["natal_contexts"]["person2"]["four_pillars"]["hour"] is not None
    assert mixed["coverage"]["unknown_hour_persons"] == ["person1"]
    assert len(json.dumps(mixed, ensure_ascii=False).encode("utf-8")) <= 10240

    both = by_id["compat_both"]
    assert both["natal_contexts"]["person1"]["four_pillars"]["hour"] is None
    assert both["natal_contexts"]["person2"]["four_pillars"]["hour"] is None
    assert both["coverage"]["unknown_hour_persons"] == ["person1", "person2"]
    assert len(json.dumps(both, ensure_ascii=False).encode("utf-8")) <= 10240


def test_batch_naming_unification_regressions() -> None:
    """Phase 1 regressions: component backfilling, call IDs, TST scoping, minggua year, bare tz, lunar person_info."""
    # 1) birth_date + birth_year and birth_time + birth_hour retain sub-components
    partial_overlap = SubjectProfile.model_validate(
        {
            "birth_date": "1990-05-15",
            "birth_year": 1990,
            "birth_time": "11:30:45",
            "birth_hour": 11,
        }
    )
    assert (
        partial_overlap.birth_year,
        partial_overlap.birth_month,
        partial_overlap.birth_day,
    ) == (1990, 5, 15)
    assert (
        partial_overlap.birth_hour,
        partial_overlap.birth_minute,
        partial_overlap.birth_second,
    ) == (11, 30, 45)
    with pytest.raises(ValidationError):
        SubjectProfile.model_validate({"birth_date": "1990-05-15", "birth_month": 6})
    with pytest.raises(ValidationError):
        SubjectProfile.model_validate({"birth_time": "11:30:45", "birth_second": 10})

    # 2) Duplicate explicit call IDs and blank IDs are rejected; omitted IDs get deterministic unique IDs
    with pytest.raises(ValidationError):
        BatchRequest.model_validate(
            {
                "calls": [
                    {
                        "id": "same",
                        "tool": "gua_lookup",
                        "arguments": {"queries": ["111111"]},
                    },
                    {
                        "id": "same",
                        "tool": "gua_lookup",
                        "arguments": {"queries": ["000000"]},
                    },
                ]
            }
        )
    with pytest.raises(ValidationError):
        BatchRequest.model_validate(
            {
                "calls": [
                    {
                        "id": "  ",
                        "tool": "gua_lookup",
                        "arguments": {"queries": ["111111"]},
                    }
                ]
            }
        )

    # 3) Batch execution assigns unique IDs, respects analysis TST scope, rejects unconfirmed birth_year in minggua,
    # accepts bare offset timezone "8", and omits person_info in lunar_calendar_time.
    req = BatchRequest.model_validate(
        {
            "subjects": {
                "p_full": {
                    "gender": "male",
                    "birth_date": "1990-05-15",
                    "birth_time": "11:30:45",
                    "birth_hour": 11,
                    "birth_place": "北京",
                    "use_true_solar_time": True,
                },
                "p_year_only": {
                    "gender": "male",
                    "birth_year": 2024,
                },
            },
            "context": {
                "analysis_year": 2024,
                "analysis_month": 1,
                "analysis_day": 20,
                "analysis_hour": 11,
                "analysis_minute": 0,
                "analysis_second": 0,
                "analysis_place": "北京",
                "analysis_timezone": "8",
                "use_true_solar_time": False,
            },
            "as_of": "2026-10-12T04:00:00Z",
            "calls": [
                {
                    "tool": "gua_lookup",
                    "arguments": {"queries": ["111111"], "lookup_mode": "hexagram"},
                },
                {
                    "id": "liuren_no_tst",
                    "tool": "liuren",
                    "subject": "p_full",
                    "arguments": {"mode": "yearly_timing"},
                },
                {
                    "id": "minggua_year_only",
                    "tool": "fengshui_minggua",
                    "subject": "p_year_only",
                },
                {
                    "id": "annual_bare_tz",
                    "tool": "fengshui_flying_stars",
                    "arguments": {"scope": "annual"},
                },
                {
                    "id": "lunar_no_person",
                    "tool": "lunar_calendar_time",
                },
            ],
        }
    )
    out = execute_batch(SPECS, req, hoist_shared=False)
    assert out["status"] == "ok", out
    assert out["results"][0]["id"] == "gua_lookup#0"
    by_id = {entry["id"]: entry["result"] for entry in out["results"]}

    # liuren_yearly_timing uses context.use_true_solar_time=False -> 11:00:00 uncorrected
    liuren_ctx = by_id["liuren_no_tst"]["analysis_context"]
    assert liuren_ctx["time_algorithm"] == "直接时间"
    assert liuren_ctx["total_correction_minutes"] == 0.0
    assert liuren_ctx["corrected_datetime"].endswith("11:00:00")

    # minggua with only civil birth_year=2024 must NOT fabricate effective_birth_year=2024
    minggua_layer = by_id["minggua_year_only"]["layers"]["minggua"]
    assert minggua_layer["status"] == "partial"
    assert minggua_layer["time_context"]["effective_year"] is None

    # annual_stars with analysis_timezone="8" resolves query_at and computes 2023 (pre-Lichun)
    annual_layer = by_id["annual_bare_tz"]["layers"]["annual_stars"]
    assert by_id["annual_bare_tz"]["status"] == "complete"
    assert annual_layer["effective_year"] == 2023

    # lunar_calendar_time must not emit person_info
    assert "person_info" not in by_id["lunar_no_person"]


def test_batch_null_mappings_and_discriminated_response_schema_across_surfaces(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Batch JSON Schema accepts null subjects/defaults/arguments and enforces ok/result/error exclusivity."""
    import asyncio

    from fastapi.testclient import TestClient
    from fastmcp import Client
    from jsonschema import Draft202012Validator
    from jsonschema import ValidationError as SchemaError
    from pydantic import ValidationError

    import fatebridge
    import fatebridge.api as api
    import fatebridge.cli as cli
    import fatebridge.mcp_server as mcp
    from fatebridge.application.batch_models import BatchResponse

    batch_meta = fatebridge.discover(
        tool="batch", detail="full", include_output_schema=True
    )["tools"][0]
    in_validator = Draft202012Validator(batch_meta["input_schema"])
    out_validator = Draft202012Validator(batch_meta["output_schema"])

    null_payload = {
        "subjects": None,
        "defaults": None,
        "calls": [
            {"id": "rules", "tool": "ziwei_rules", "arguments": None},
        ],
    }
    in_validator.validate(null_payload)

    sdk_out = fatebridge.batch(**null_payload)
    out_validator.validate(sdk_out)
    BatchResponse.model_validate(sdk_out)

    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    with TestClient(api.app) as rest_client:
        openapi = rest_client.get("/openapi.json").json()
        rest_200_schema = openapi["paths"]["/api/batch"]["post"]["responses"]["200"][
            "content"
        ]["application/json"]["schema"]
        assert rest_200_schema == {"$ref": "#/components/schemas/BatchResponse"}
        rest_out = rest_client.post("/api/batch", json=null_payload).json()
        Draft202012Validator({**openapi, **rest_200_schema}).validate(rest_out)
    out_validator.validate(rest_out)
    assert rest_out["status"] == "ok"

    req_file = tmp_path / "null_batch.json"
    req_file.write_text(json.dumps(null_payload), encoding="utf-8")
    capsys.readouterr()
    assert cli.run(["batch", "--request-file", str(req_file)]) == 0
    cli_out = json.loads(capsys.readouterr().out)
    out_validator.validate(cli_out)

    async def _mcp_call() -> dict[str, object]:
        async with Client(mcp.create_mcp_app()) as client:
            res = await client.call_tool("run_batch", null_payload)
            assert not res.is_error
            assert res.structured_content is not None
            return res.structured_content

    mcp_out = asyncio.run(_mcp_call())
    out_validator.validate(mcp_out)
    assert (
        sdk_out["results"][0]["result"]
        == rest_out["results"][0]["result"]
        == cli_out["results"][0]["result"]
        == mcp_out["results"][0]["result"]
    )

    # Partial failure + $ref hoisting also validates against BatchResponse schema.
    partial_out = fatebridge.batch(
        calls=[
            {"id": "ok1", "tool": "gua_lookup", "arguments": {"queries": ["乾"]}},
            {"id": "ok2", "tool": "gua_lookup", "arguments": {"queries": ["乾"]}},
            {"id": "bad", "tool": "nonexistent_tool", "arguments": {}},
        ]
    )
    assert partial_out["status"] == "partial_error"
    out_validator.validate(partial_out)
    BatchResponse.model_validate(partial_out)

    # Counterexamples: ok=True without result, ok=False without error, or both present.
    bad_responses = [
        {
            "status": "ok",
            "succeeded": 1,
            "failed": 0,
            "results": [{"id": "c1", "tool": "ziwei_rules", "ok": True}],
        },
        {
            "status": "error",
            "succeeded": 0,
            "failed": 1,
            "results": [{"id": "c1", "tool": "ziwei_rules", "ok": False}],
        },
        {
            "status": "ok",
            "succeeded": 1,
            "failed": 0,
            "results": [
                {
                    "id": "c1",
                    "tool": "ziwei_rules",
                    "ok": True,
                    "result": {},
                    "error": {},
                }
            ],
        },
    ]
    for invalid in bad_responses:
        with pytest.raises(ValidationError):
            BatchResponse.model_validate(invalid)
        with pytest.raises(SchemaError):
            out_validator.validate(invalid)


def test_batch_caches_natal_subject_and_ziwei_chart_across_tools(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fatebridge
    import fatebridge.core.predictive._common as pred_common
    import fatebridge.core.ziwei.chart as zw_chart

    natal_calls = 0
    ziwei_calls = 0
    orig_build_subject = pred_common.build_subject
    orig_resolve_zw_state = zw_chart.resolve_ziwei_clock_state

    def _counting_build_subject(*args, **kwargs):
        nonlocal natal_calls
        ldt = kwargs.get("local_datetime")
        if ldt is not None and ldt.year == 1990 and ldt.month == 5 and ldt.day == 15:
            natal_calls += 1
        return orig_build_subject(*args, **kwargs)

    def _counting_zw_state(*args, **kwargs):
        nonlocal ziwei_calls
        ziwei_calls += 1
        return orig_resolve_zw_state(*args, **kwargs)

    monkeypatch.setattr(pred_common, "build_subject", _counting_build_subject)
    monkeypatch.setattr(zw_chart, "resolve_ziwei_clock_state", _counting_zw_state)

    res = fatebridge.batch(
        subjects={"alice": ALICE_PROFILE},
        context={
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
            "analysis_hour": 12,
            "analysis_timezone": "Asia/Shanghai",
            "analysis_place": "北京",
        },
        as_of="2026-10-12T04:00:00Z",
        calls=[
            {"id": "wt", "tool": "western_timing", "subject": "alice"},
            {"id": "tr", "tool": "transit_chart", "subject": "alice"},
            {
                "id": "wr",
                "tool": "western_return",
                "subject": "alice",
                "arguments": {"return_type": "solar"},
            },
            {"id": "zw1", "tool": "ziwei_birth_chart", "subject": "alice"},
            {"id": "zw2", "tool": "ziwei_timing", "subject": "alice"},
        ],
    )
    assert res["status"] == "ok", res
    assert natal_calls == 1
    assert ziwei_calls == 1
