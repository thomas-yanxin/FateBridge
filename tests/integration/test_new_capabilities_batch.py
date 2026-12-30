"""Integration tests for the 6 new capabilities across batch, SDK, MCP, and REST."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

import fatebridge
import fatebridge.api as api_module
from tests.support.transports import cached_mcp_app


def _rest_client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    api_module._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api_module,
        "API_KEY_AUTHENTICATOR",
        api_module.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    return TestClient(api_module.app)


def _resolve_refs(value: Any, shared: dict[str, Any]) -> Any:
    if isinstance(value, dict):
        if set(value.keys()) == {"$ref"} and isinstance(value["$ref"], str):
            ref = value["$ref"]
            assert ref.startswith("#/shared/")
            return _resolve_refs(shared[ref.removeprefix("#/shared/")], shared)
        return {k: _resolve_refs(v, shared) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve_refs(item, shared) for item in value]
    return value


@pytest.mark.asyncio
async def test_batch_combines_astrocartography_mayan_and_numerology(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """run_batch shares subject='p1' and context across astrocartography, mayan_calendar, and numerology."""
    payload: dict[str, Any] = {
        "subjects": {
            "p1": {
                "name": "Alice Wang",
                "gender": "female",
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 10,
                "birth_minute": 30,
                "birth_timezone": "Asia/Shanghai",
                "birth_place": "北京",
            }
        },
        "context": {
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 12,
            "analysis_hour": 12,
            "analysis_timezone": "Asia/Shanghai",
            "analysis_place": "上海",
        },
        "calls": [
            {
                "id": "acg",
                "tool": "astrocartography",
                "subject": "p1",
                "arguments": {"target_places": ["上海"]},
            },
            {
                "id": "mayan",
                "tool": "mayan_calendar",
                "subject": "p1",
            },
            {
                "id": "num",
                "tool": "numerology",
                "subject": "p1",
                "arguments": {"full_name": "Alice Wang"},
            },
        ],
    }

    sdk_batch = fatebridge.batch(
        payload["calls"],
        subjects=payload["subjects"],
        context=payload["context"],
        format="json",
    )
    assert sdk_batch["status"] == "ok"
    assert sdk_batch["failed"] == 0

    rest_client = _rest_client(monkeypatch)
    rest_resp = rest_client.post("/api/batch", json=payload, params={"format": "json"})
    assert rest_resp.status_code == 200, rest_resp.text
    rest_batch = rest_resp.json()
    assert rest_batch["failed"] == 0

    async with Client(cached_mcp_app()) as mcp_client:
        mcp_resp = await mcp_client.call_tool(
            "run_batch", {**payload, "format": "json"}
        )
    assert not mcp_resp.is_error
    mcp_batch = mcp_resp.structured_content
    assert mcp_batch is not None
    assert mcp_batch["failed"] == 0

    for batch_out in (sdk_batch, rest_batch, mcp_batch):
        shared = batch_out.get("shared") or {}
        by_id = {
            row["id"]: _resolve_refs(row["result"], shared)
            for row in batch_out["results"]
        }

        acg = by_id["acg"]
        assert acg["birth_location"]["canonical_name"] == "北京"
        assert acg["target_locations"][0]["canonical_name"] == "上海"
        assert "south_node" in {row["id"] for row in acg["planetary_lines"]}
        assert isinstance(acg["birth_location"]["active_parans"], list)
        assert "angle_aspect_hits" not in acg["birth_location"]
        assert "parans" not in acg
        assert "parans" in acg["run_metadata"]["omitted_views"]
        assert "relocated_details" in acg["run_metadata"]["omitted_views"]
        assert "zodiacal_comparison" in acg["run_metadata"]["omitted_views"]

        mayan = by_id["mayan"]
        assert mayan["natal"]["gregorian_date"] == "1990-05-15"
        assert mayan["natal"]["dreamspell"]["chromatic"]["clan"]
        assert mayan["natal"]["classic_maya"]["year_bearer"]["code"] in {
            "ik",
            "manik",
            "eb",
            "caban",
        }
        assert mayan["timing"]["analysis_date"] == "2026-10-12"
        assert "destiny_cycle_52_years" not in mayan
        assert "destiny_cycle" in mayan["run_metadata"]["omitted_views"]

        num = by_id["num"]
        assert num["birth_date"] == "1990-05-15"
        assert num["timing"]["analysis_date"] == "2026-10-12"
        assert "personal_year_birthday_rollover" in num["timing"]
        assert len(num["life_code_triangle"]["combined_codes"]["all_12"]) == 12
        assert num["name_profile"]["normalized_name"] == "ALICE WANG"
        assert "lifespan_cycles" not in num
        assert "lifespan_cycles" in num["run_metadata"]["omitted_views"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool_name", "rest_path", "item_count", "core_key"),
    [
        ("jungian_type", "/api/psychometrics/jungian-type", 32, "dichotomies"),
        (
            "romantic_competence",
            "/api/psychometrics/romantic-competence",
            30,
            "dimensions",
        ),
        ("enneagram", "/api/psychometrics/enneagram", 45, "types"),
    ],
)
async def test_new_psychometrics_tools_parity_across_sdk_mcp_and_rest(
    monkeypatch: pytest.MonkeyPatch,
    tool_name: str,
    rest_path: str,
    item_count: int,
    core_key: str,
) -> None:
    """New psychometric scales return identical default and audited outputs across SDK, REST, and MCP."""
    score_args: dict[str, Any] = {
        "action": "score",
        "responses": {str(i): (i % 5) + 1 for i in range(1, item_count + 1)},
    }
    as_of = "2026-10-12T12:00:00+08:00"

    sdk_default = fatebridge.run(tool_name, score_args, as_of=as_of, format="json")
    assert core_key in sdk_default
    assert "item_breakdown" not in sdk_default
    assert "provenance" not in sdk_default
    expected_omitted = (
        ["item_breakdown", "audit"]
        if tool_name == "enneagram"
        else ["engineering_indices", "item_breakdown", "audit"]
    )
    assert list(sdk_default["run_metadata"]["omitted_views"]) == expected_omitted
    if tool_name == "enneagram":
        assert "tritype_candidates" in sdk_default["tritype"]

    rest_client = _rest_client(monkeypatch)
    rest_resp = rest_client.post(
        rest_path, json=score_args, params={"as_of": as_of, "format": "json"}
    )
    assert rest_resp.status_code == 200, rest_resp.text
    rest_default = rest_resp.json()

    async with Client(cached_mcp_app()) as mcp_client:
        mcp_resp = await mcp_client.call_tool(
            "run_calculation",
            {
                "tool": tool_name,
                "arguments": score_args,
                "as_of": as_of,
                "format": "json",
            },
        )
        assert not mcp_resp.is_error
        mcp_default = mcp_resp.structured_content
        assert mcp_default is not None

        mcp_full_resp = await mcp_client.call_tool(
            "run_calculation",
            {
                "tool": tool_name,
                "arguments": score_args,
                "include": expected_omitted,
                "as_of": as_of,
                "format": "json",
            },
        )
        assert not mcp_full_resp.is_error
        mcp_full = mcp_full_resp.structured_content
        assert mcp_full is not None

    def _business(payload: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in payload.items() if k != "run_metadata"}

    assert _business(sdk_default) == _business(rest_default) == _business(mcp_default)
    assert "response_diagnostics" in sdk_default
    if tool_name == "enneagram":
        assert "triad_profiles" in sdk_default
    assert len(mcp_full["item_breakdown"]) == item_count
    assert mcp_full["provenance"]["total_items"] == item_count
    assert "omitted_views" not in mcp_full["run_metadata"]
