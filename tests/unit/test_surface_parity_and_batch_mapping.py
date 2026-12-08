"""First-principles regression tests: 4-surface batch/CORS/CLI parity, discovery, and typing."""

from __future__ import annotations

import json
import types
from io import StringIO
from typing import Union, get_args, get_origin

import pytest
from starlette.testclient import TestClient

import fatebridge
from fatebridge import cli
from fatebridge.api import app as rest_app
from fatebridge.application.batch import BatchRequest, execute_batch
from fatebridge.application.discovery import discover_specs
from fatebridge.application.subject_models import AnalysisContext, SubjectProfile
from fatebridge.core.fengshui.models import JinsuoLayer
from fatebridge.mcp_server import create_mcp_http_app
from fatebridge.services.tool_catalog import all_catalog, get_spec
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.typing_utils import UNION_ORIGINS, unwrap_optional


def test_batch_double_validation_and_subject_mapping_overrides() -> None:
    specs_by_name = {s.name: s for s in all_catalog()}

    # 1. Pre-validated AnalysisContext + SubjectProfile (as passed by FastMCP) keep _place_filled / _resolved_place
    pre_ctx = AnalysisContext.model_validate(
        {"analysis_datetime": "2026-06-15T14:30:00", "analysis_place": "Beijing"}
    )
    pre_sub = SubjectProfile.model_validate(
        {"birth_date": "1990-05-15", "birth_hour": 8, "birth_place": "Beijing"}
    )
    req_ny_override = BatchRequest.model_validate(
        {
            "calls": [
                {
                    "id": "we",
                    "tool": "western_event_chart",
                    "arguments": {
                        "event_kind": "horary",
                        "quesited_house": 7,
                        "analysis_longitude": -74.006,
                        "analysis_latitude": 40.7128,
                    },
                }
            ],
            "context": pre_ctx,
        }
    )
    out_ny = execute_batch(specs_by_name, req_ny_override)
    assert out_ny["status"] == "error", out_ny
    issues = out_ny["results"][0]["error"]["issues"]
    assert any(i["code"] == "missing_timezone" for i in issues), issues

    # Verify same pre-validated SubjectProfile retains birth_place provenance
    req_place = BatchRequest.model_validate(
        {
            "calls": [{"id": "ac", "tool": "astrology_chart", "subject": "a"}],
            "subjects": {"a": pre_sub},
        }
    )
    out_place = execute_batch(specs_by_name, req_place)
    assert out_place["status"] == "ok", out_place
    pinfo = out_place["results"][0]["result"]["person_info"]
    assert pinfo["timezone_source"] == "birth_place"
    assert pinfo["coordinate_source"] == "birth_place"
    assert pinfo["place_resolution"]["resolved_name"] == "北京"

    # 2. Non-zero second context does NOT drop analysis_year on heluo / western_lifespan_technique / bazi_birth_chart
    sec_batch = fatebridge.batch(
        [
            {"id": "hl", "tool": "heluo", "subject": "s"},
            {
                "id": "wl",
                "tool": "western_lifespan_technique",
                "subject": "s",
                "arguments": {"technique": "sidereal_progressions"},
            },
            {
                "id": "bz",
                "tool": "bazi_birth_chart",
                "subject": "s",
                "include": ["timing_overview"],
            },
        ],
        subjects={
            "s": {
                "birth_date": "1990-05-15",
                "birth_hour": 8,
                "birth_place": "北京",
                "gender": "male",
            }
        },
        context={
            "analysis_datetime": "2026-06-15T14:30:25+08:00",
            "analysis_place": "北京",
        },
    )
    assert sec_batch["status"] == "ok", sec_batch
    assert (
        sec_batch["results"][0]["result"]["analysis_context"]["analysis_year"] == 2026
    )
    assert "timing_overview" in sec_batch["results"][2]["result"]

    # 3. Single-component birth_year / birth_hour / analysis_hour overrides + window on birth_date_only tools
    ovr_batch = fatebridge.batch(
        [
            {
                "id": "by",
                "tool": "bazi_birth_chart",
                "subject": "timed",
                "arguments": {"birth_year": 1992},
            },
            {
                "id": "bh",
                "tool": "bazi_birth_chart",
                "subject": "unk",
                "arguments": {"birth_hour": 14},
            },
            {
                "id": "ah",
                "tool": "transit_chart",
                "subject": "timed",
                "arguments": {"analysis_hour": 16},
            },
            {"id": "mg", "tool": "fengshui_minggua", "subject": "unk"},
            {"id": "mc", "tool": "mayan_calendar", "subject": "win"},
            {
                "id": "lr",
                "tool": "liuren",
                "subject": "win",
                "arguments": {
                    "mode": "chart",
                    "analysis_year": 2026,
                    "analysis_month": 5,
                    "analysis_day": 15,
                    "analysis_hour": 10,
                    "analysis_place": "北京",
                },
            },
        ],
        subjects={
            "timed": {
                "birth_date": "1990-05-15",
                "birth_hour": 8,
                "birth_place": "北京",
                "gender": "male",
            },
            "unk": {
                "birth_date": "1990-05-15",
                "birth_time_unknown": True,
                "birth_place": "北京",
                "gender": "male",
            },
            "win": {
                "birth_date": "1990-05-15",
                "birth_time_window": ["08:00", "10:00"],
                "birth_place": "北京",
                "gender": "male",
            },
        },
        context={
            "analysis_datetime": "2026-06-15T10:00:00",
            "analysis_place": "北京",
        },
    )
    assert ovr_batch["status"] == "ok", ovr_batch

    # 4. Lunar subject resolves timezone from birth_utc_offset/defaults and remaps fallback lunar_spec issues
    lunar_ok = fatebridge.batch(
        [{"id": "lu", "tool": "bazi_birth_chart", "subject": "ls"}],
        defaults={"birth_timezone": "+09:00"},
        subjects={
            "ls": {
                "birth_calendar": "lunar",
                "birth_year": 1990,
                "birth_month": 4,
                "birth_day": 21,
                "birth_hour": 8,
                "gender": "male",
            }
        },
    )
    assert lunar_ok["status"] == "ok", lunar_ok
    assert lunar_ok["results"][0]["result"]["person_info"]["birth_timezone"] == "+09:00"

    # Invalid lunar day in subset catalog (without converter) remaps issue path to subjects.bad_l.birth_day
    subset_specs = {
        k: specs_by_name[k]
        for k in ("bazi_birth_chart", "lunar_to_solar")
        if k in specs_by_name
    }
    lunar_err_req = BatchRequest.model_validate(
        {
            "calls": [{"id": "b1", "tool": "bazi_birth_chart", "subject": "bad_l"}],
            "subjects": {
                "bad_l": {
                    "birth_calendar": "lunar",
                    "birth_year": 1990,
                    "birth_month": 4,
                    "birth_day": 30,
                    "birth_hour": 8,
                    "birth_timezone": "Asia/Shanghai",
                    "gender": "male",
                }
            },
        }
    )
    lunar_err_out = execute_batch(subset_specs, lunar_err_req)
    assert lunar_err_out["status"] == "error"
    err_paths = [
        i.get("path", "") for i in lunar_err_out["results"][0]["error"]["issues"]
    ]
    assert any(p.startswith("subjects.bad_l.") for p in err_paths), err_paths


def test_typing_discovery_model_and_cors(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. unwrap_optional preserves multi-branch unions instead of dropping branches[1:]
    multi = unwrap_optional(int | str | None)
    assert get_origin(multi) in UNION_ORIGINS
    assert set(get_args(multi)) == {int, str}

    # 2. BatchResponse.status inline enum not truncated to bare "enum"
    brief_batch = discover_specs(all_catalog(), tool="batch", detail="brief")
    batch_tool = brief_batch["tools"][0]
    assert batch_tool["output_shape"]["status"] == "enum(ok|partial_error|error)"

    # 3. run_batch alias under filtered catalog returns filtered_out rather than unknown_tool
    with pytest.raises(ParameterError) as exc_info:
        discover_specs(all_catalog(), tradition="bazi", tool="run_batch")
    assert any(issue.get("code") == "filtered_out" for issue in exc_info.value.issues)

    # 4. JinsuoLayer includes twenty_four_mountains and ziwei_compatibility is cpu_bound
    assert "twenty_four_mountains" in JinsuoLayer.model_fields
    assert get_spec("ziwei_compatibility").cpu_bound is True

    # 5. REST /mcp and standalone MCP HTTP CORS allow DELETE and Mcp-Session-Id
    cors_mw = next(
        m for m in rest_app.user_middleware if "CORSMiddleware" in str(m.cls)
    )
    assert "DELETE" in cors_mw.kwargs["allow_methods"]
    assert "Mcp-Session-Id" in cors_mw.kwargs["allow_headers"]
    assert "MCP-Protocol-Version" in cors_mw.kwargs["allow_headers"]
    assert "Mcp-Session-Id" in cors_mw.kwargs["expose_headers"]

    monkeypatch.setenv("ALLOWED_ORIGINS", "http://localhost:3000")
    mcp_client = TestClient(create_mcp_http_app())
    preflight = mcp_client.options(
        "/mcp",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "DELETE",
            "Access-Control-Request-Headers": "Mcp-Session-Id",
        },
    )
    assert preflight.status_code == 200, preflight.text
    assert "DELETE" in preflight.headers.get("access-control-allow-methods", "")
    assert (
        "mcp-session-id"
        in preflight.headers.get("access-control-allow-headers", "").lower()
    )


def test_cli_request_file_nullable_flags_and_json_errors(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1. --request-file nonexistent.json --help prints help cleanly (exit 0) instead of file error
    rc_help = cli.run(
        ["bazi_birth_chart", "--request-file", "nonexistent_request.json", "--help"]
    )
    assert rc_help == 0
    capsys.readouterr()

    # 2. Nullable raw-str DMS float flag accepts null cleanly (e.g. lunar_calendar_time --analysis-longitude null)
    rc_null = cli.run(
        [
            "lunar_calendar_time",
            "--analysis-year",
            "2026",
            "--analysis-month",
            "5",
            "--analysis-day",
            "15",
            "--analysis-hour",
            "10",
            "--analysis-timezone",
            "Asia/Shanghai",
            "--analysis-longitude",
            "null",
            "--use-true-solar-time",
            "false",
        ]
    )
    assert rc_null == 0, capsys.readouterr()
    capsys.readouterr()

    # 3. Required list field (gua_lookup --queries) exits 2 (usage_error) when missing
    rc_req_list = cli.run(["gua_lookup"])
    assert rc_req_list == 2
    capsys.readouterr()

    # 4. Malformed JSON argument says invalid json value (not invalid loads value)
    rc_bad_json = cli.run(["date_window_search", "--almanac", "{bad"])
    assert rc_bad_json == 2
    cap = capsys.readouterr()
    err_out = cap.err + cap.out
    assert "invalid json value" in err_out
    assert "invalid loads value" not in err_out

    # 5. _cli_example formats None list items as null
    example_cmd = cli._cli_example(
        get_spec("bazi_birth_chart"),
        {"lines": [7, None, 9]},
    )
    assert "null" in example_cmd
    assert "None" not in example_cmd
