"""Regression tests across all four Agentic-Native dimensions."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

import fatebridge
import fatebridge.api as api
from fatebridge import cli
from fatebridge.application.tool_spec import OutputContractError
from fatebridge.mcp_server import create_mcp_app
from fatebridge.utils.errors import handle_calculation_error, unknown_tool_error


def test_dimension1_self_healing_errors_and_shortcuts(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. OutputContractError & deterministic RuntimeError are non-retryable; TimeoutError is retryable.
    assert (
        handle_calculation_error(OutputContractError("bad"), "x")["retryable"] is False
    )
    assert handle_calculation_error(RuntimeError("det"), "x")["retryable"] is False
    assert handle_calculation_error(TimeoutError("t/o"), "x")["retryable"] is True

    # 2. birth_timed-only tools intercept birth_time_unknown=True & birth_time_window cleanly.
    unk = fatebridge.run(
        "western_timing",
        {
            "birth_date": "1990-05-15",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "analysis_year": 2026,
        },
    )
    assert unk["error_code"] == "validation_error"
    assert unk["issues"][0]["code"] == "birth_time_unknown_unsupported"
    assert unk["issues"][0]["constraints"]["next_tools"] == ["birth_time_rectification"]

    win = fatebridge.run(
        "heluo",
        {
            "birth_date": "1990-05-15",
            "birth_time_window": ["08:00", "10:00"],
            "birth_place": "北京",
            "gender": "male",
        },
    )
    assert win["issues"][0]["code"] == "birth_time_window_unsupported"

    # 3. Direct MCP catalog tool call redirects to run_calculation.
    async def check_mcp_redirect() -> None:
        async with Client(create_mcp_app()) as client:
            res = await client.call_tool(
                "bazi_birth_chart", {"birth_date": "1990-05-15"}, raise_on_error=False
            )
            assert res.is_error
            assert "run_calculation" in json.dumps(
                res.structured_content, ensure_ascii=False
            )

    asyncio.run(check_mcp_redirect())

    # 4. REST repeated ?tools= and CSV ?tools= parity.
    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    client = TestClient(api.app)
    r_csv = client.get(
        "/api/tools", params={"tools": "qimen,liuren", "detail": "summary"}
    )
    r_rep = client.get(
        "/api/tools",
        params=[("tools", "qimen"), ("tools", "liuren"), ("detail", "summary")],
    )
    assert r_csv.status_code == 200 and r_rep.status_code == 200
    assert [t["tool"] for t in r_csv.json()["tools"]] == ["qimen", "liuren"]
    assert r_csv.json() == r_rep.json()

    # 5. CLI --birth-date / --birth-time shortcuts + unknown flag issues + batch exit 1 on status=error.
    assert (
        cli.run(
            [
                "astrology_chart",
                "--birth-date",
                "1990-05-15",
                "--birth-time",
                "10:30",
                "--birth-place",
                "北京",
            ]
        )
        == 0
    )
    capsys.readouterr()

    rc_unk = cli.run(
        [
            "astrology_chart",
            "--birth-date",
            "1990-05-15",
            "--birth-time",
            "10:30",
            "--birth-place",
            "北京",
            "--tz",
            "Asia/Shanghai",
        ]
    )
    assert rc_unk == 2
    unk_body = json.loads(capsys.readouterr().out)
    assert unk_body["issues"][0]["code"] == "extra_forbidden"
    assert "birth_timezone" in unk_body["issues"][0]["constraints"]["suggestions"]

    err_batch_file = tmp_path / "err_batch.json"
    err_batch_file.write_text(
        '{"calls":[{"id":"b1","tool":"no_such_tool"}]}', encoding="utf-8"
    )
    assert cli.run(["batch", "--request-file", str(err_batch_file)]) == 1
    capsys.readouterr()

    # 6. run_batch precedence, $from diagnostics, skipped count, hoist_shared=False, singular subject hint.
    b_res = fatebridge.batch(
        subjects={
            "p1": {
                "birth_date": "1990-05-15",
                "birth_hour": 10,
                "birth_place": "北京",
                "gender": "male",
            }
        },
        context={"analysis_datetime": "2026-02-04T12:00:00+08:00"},
        calls=[
            {
                "id": "bz",
                "tool": "bazi_birth_chart",
                "subject": "p1",
                "arguments": {"birth_date": "1992-08-20", "birth_time_unknown": True},
            },
            {
                "id": "proj",
                "tool": "bazi_birth_chart",
                "subject": "p1",
                "fields": ["four_pillars"],
            },
            {
                "id": "bad_from",
                "tool": "bazi_timing",
                "subject": "p1",
                "arguments": {
                    "analysis_year": {"$from": "proj", "path": "missing_key"}
                },
            },
            {
                "id": "bad_list",
                "tool": "bazi_timing",
                "subject": "p1",
                "arguments": {
                    "analysis_year": {"$from": "astro_miss", "path": "planets.[0].id"}
                },
            },
            {
                "id": "bad_plural",
                "tool": "bazi_birth_chart",
                "subjects": ["p1"],
            },
        ],
        hoist_shared=False,
    )
    assert "shared" not in b_res
    by_id = {row["id"]: row for row in b_res["results"]}
    assert by_id["bz"]["ok"] is True
    assert "1992年08月20日" in by_id["bz"]["result"]["person_info"]["birth_datetime"]
    assert by_id["bz"]["result"]["status"] == "partial"
    assert by_id["bad_from"]["error"]["issues"][0]["constraints"]["prior_fields"] == [
        "four_pillars"
    ]
    assert (
        by_id["bad_plural"]["error"]["issues"][0]["constraints"]["suggested_field"]
        == "subject"
    )

    stopped = fatebridge.batch(
        calls=[
            {"id": "bad", "tool": "no_such_tool"},
            {
                "id": "later",
                "tool": "lunar_to_solar",
                "arguments": {"lunar_year": 2024, "lunar_month": 1, "lunar_day": 1},
            },
        ],
        stop_on_error=True,
    )
    assert stopped["skipped"] == 1


def test_dimension2_context_hygiene_and_domain_contracts() -> None:
    # 1. Self-describing omitted_views dict & un-suppressible honesty signals under fields= projection.
    out = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "1990-05-15",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "gender": "male",
        },
    )
    views = out["run_metadata"]["omitted_views"]
    assert isinstance(views, dict) and views
    assert all(
        isinstance(k, str) and isinstance(v, str) and v for k, v in views.items()
    )
    assert out["run_metadata"]["next_tools"] == ["birth_time_rectification"]

    projected = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "1990-05-15",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "gender": "male",
        },
        fields=["four_pillars"],
    )
    assert projected["run_metadata"]["result_status"] == "partial"
    assert projected["run_metadata"]["unavailable_fields"]
    assert projected["run_metadata"]["next_tools"] == ["birth_time_rectification"]

    # 2. astrology_dice uses 1-indexed houses 1..12.
    dice = fatebridge.run(
        "astrology_dice", {"planet": "sun", "sign": "aries", "house": 1}, include=["*"]
    )
    assert dice["house"] == 1
    assert dice["symbolic_details"]["house_number"] == 1
    bad_dice = fatebridge.run(
        "astrology_dice", {"planet": "sun", "sign": "aries", "house": 0}
    )
    assert bad_dice["error_code"] == "validation_error"

    # 3. relationship_chart compare mode omits empty chart={} and annotates synastry direction.
    rel = fatebridge.run(
        "relationship_chart",
        {
            "inner_birth_date": "1990-05-15",
            "inner_birth_hour": 10,
            "inner_birth_place": "北京",
            "outer_birth_date": "1992-08-20",
            "outer_birth_hour": 14,
            "outer_birth_place": "上海",
            "relative_mode": "compare",
        },
    )
    assert "chart" not in rel
    assert rel["synastry_aspects"][0]["source_chart"] == "inner"
    assert rel["synastry_aspects"][0]["target_chart"] == "outer"


def test_dimension3_and_4_accuracy_discovery_and_next_tools() -> None:
    # 1. Polar vedic_chart is honest partial without guessed ascendant/houses.
    polar = fatebridge.run(
        "vedic_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_timezone": "UTC",
            "birth_latitude": 90.0,
            "birth_longitude": 0.0,
        },
        include=["houses"],
    )
    assert polar["status"] == "partial"
    assert (
        polar["charts"]["d1"]["houses"] is None
        or polar["charts"]["d1"]["ascendant"]["longitude"] is None
    )

    # 2. Unspaced CJK technical queries work while life questions stay empty with discovery_hint.
    bz_q = fatebridge.discover(q="帮我排八字流年")
    assert bz_q["matched_count"] > 0
    assert "bazi_timing" in [row["tool"] for row in bz_q["tools"]]

    lunar_q = fatebridge.discover(q="农历转阳历")
    assert "lunar_to_solar" in [row["tool"] for row in lunar_q["tools"]]

    life_q = fatebridge.discover(q="我该换工作吗")
    assert life_q["matched_count"] == 0
    assert life_q["tools"] == []
    assert "discovery_hint" in life_q

    # 3. Semantic unknown_tool suggestions & brief batch_binding + next_tools.
    err = unknown_tool_error(
        "western_chart", [row["tool"] for row in fatebridge.tools()]
    ).as_result()
    assert "astrology_chart" in err["issues"][0]["constraints"]["suggestions"]

    brief = fatebridge.discover(tool="bazi_birth_chart")["tools"][0]
    assert brief["batch_binding"] == "subject"
    assert brief["next_tools"] == ["bazi_timing", "bazi_compatibility"]
    assert "example_input" in brief

    # 4. Bulk detail='full' guard.
    with pytest.raises(Exception) as exc_info:
        fatebridge.discover(intent="timing", detail="full")
    assert exc_info.value.issues[0]["code"] == "too_many_tools_for_full_detail"
