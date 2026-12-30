"""Agent-facing capability-discovery contracts.

Guards the surface an LLM uses to find and call tools without scraping prose
docs: the ``GET /api/tools`` manifest, cross-surface (REST↔MCP) parity, and the
self-describing MCP transport flags.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

from fatebridge.api import app
from fatebridge.application.description import (
    describe_brief_spec,
    describe_spec,
    summarize_spec,
)
from fatebridge.application.tool_catalog import all_catalog
from fatebridge.cli import run
from fatebridge.mcp_server import create_mcp_app
from fatebridge.utils.errors import ParameterError
from tests.support.transports import cached_mcp_app, discover_capabilities, rest

__all__ = ["rest"]


def _tools_payload() -> dict:
    return TestClient(app).get("/api/tools", params={"format": "json"}).json()


def test_tools_endpoint_counts_match_catalog() -> None:
    payload = _tools_payload()
    total = len(all_catalog())
    assert payload["counts"]["rest"] == total
    assert payload["counts"]["mcp_capabilities"] == total
    assert payload["counts"]["mcp_protocol_tools"] == 3
    assert payload["counts"]["total"] == total
    assert "tools" not in payload
    assert "catalog" not in payload
    indexed_tools = {
        name
        for traditions in payload["by_intent"].values()
        for names in traditions.values()
        for name in names
    }
    assert len(indexed_tools) == len(all_catalog())
    assert sum(payload["families"].values()) == len(all_catalog())
    assert sum(payload["traditions"].values()) == len(all_catalog())


def test_tools_endpoint_records_are_well_formed() -> None:
    payload = _tools_payload()
    indexed_tools = {
        name
        for traditions in payload["by_intent"].values()
        for names in traditions.values()
        for name in names
    }
    assert indexed_tools == {s.name for s in all_catalog()}
    for intent_name, traditions in payload["by_intent"].items():
        assert intent_name
        assert traditions
        for trad_name, names in traditions.items():
            assert trad_name
            assert names and all(isinstance(n, str) and n for n in names)

    filtered = (
        TestClient(app)
        .get("/api/tools", params={"family": "knowledge", "format": "json"})
        .json()
    )
    for record in filtered["tools"]:
        assert record["summary"]
        assert record["family"] == "knowledge"
        assert record["tradition"]
        assert record["intent"]
        assert set(record["surfaces"]) == {"cli", "rest", "mcp"}


def test_every_tool_declares_the_same_public_name_across_surfaces() -> None:
    for spec in all_catalog():
        surfaces = describe_spec(spec)["surfaces"]
        assert surfaces["rest"] == spec.rest_path
        assert surfaces["mcp"] is True
        assert surfaces["cli"] is True


def test_mcp_transport_flags_are_self_describing() -> None:
    async def fetch():
        async with Client(create_mcp_app()) as client:
            tools = {t.name: t for t in await client.list_tools()}
            return (
                tools["run_calculation"].input_schema["properties"],
                tools["run_batch"].input_schema,
            )

    properties, batch_schema = asyncio.run(fetch())
    assert set(properties) == {
        "tool",
        "arguments",
        "include",
        "fields",
        "as_of",
        "format",
    }
    assert properties["include"]["description"]
    assert properties["fields"]["description"]
    assert "detail" not in batch_schema["properties"]
    batch_call_props = batch_schema["$defs"]["BatchCall"]["properties"]
    assert {"include", "fields"} <= set(batch_call_props)
    assert "detail" not in batch_call_props


def test_reference_discovery_uses_public_names(
    rest: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    names = {"place_lookup"}
    records = {}
    for name in sorted(names):
        response = rest.get(
            "/api/tools",
            params={"tool": name, "detail": "summary", "format": "json"},
        )
        assert response.status_code == 200, response.text
        rest_payload = response.json()
        assert rest_payload["matched_count"] == 1
        record = rest_payload["tools"][0]
        assert record["tool"] == name
        assert record["surfaces"]["mcp"] is True
        assert (
            run(["discover", "--tool", name, "--detail", "summary", "--format", "json"])
            == 0
        )
        cli_payload = json.loads(capsys.readouterr().out)
        assert cli_payload["matched_count"] == 1
        cli_record = cli_payload["tools"][0]
        assert {
            k: v
            for k, v in cli_record.items()
            if k not in {"cli_example", "example_note"}
        } == record
        records[name] = record["surfaces"]

    retired = {
        "export_registry",
        "export_formats",
        "export_parse",
        "knowledge_registry",
        "knowledge_catalog",
        "knowledge_read",
    }
    for name in sorted(retired):
        assert rest.get("/api/tools", params={"tool": name}).status_code == 404
        assert run(["discover", "--tool", name]) == 2
        issues = json.loads(capsys.readouterr().out)["issues"]
        assert len(issues) == 1
        assert issues[0]["path"] == "tool"
        assert issues[0]["code"] == "unknown_tool"

    async def check_mcp_discovery() -> None:
        async with Client(cached_mcp_app(families="knowledge")) as client:
            assert set(await discover_capabilities(client)) == names
            for name in sorted(names):
                discovered = await client.call_tool(
                    "discover_tools",
                    {"tool": name, "detail": "summary", "format": "json"},
                )
                assert discovered.structured_content["matched_count"] == 1
                contract = discovered.structured_content["tools"][0]
                assert contract["tool"] == name
                assert contract["surfaces"] == records[name]
            for name in sorted(retired):
                result = await client.call_tool(
                    "run_calculation",
                    {"tool": name, "arguments": {}, "format": "json"},
                    raise_on_error=False,
                )
                assert result.is_error
                assert result.structured_content["error_code"] == "unknown_tool"

    asyncio.run(check_mcp_discovery())


@pytest.mark.parametrize("blank_q", ["", "   ", ",,,", " / + "])
def test_blank_q_with_full_detail_requires_filter_across_surfaces(
    rest: TestClient,
    capsys: pytest.CaptureFixture[str],
    blank_q: str,
) -> None:
    import fatebridge

    with pytest.raises(ParameterError) as py_err:
        fatebridge.discover(q=blank_q, detail="full", format="json")
    assert py_err.value.status_code == 422
    assert py_err.value.issues[0]["code"] == "filter_required_for_full_detail"

    rest_res = rest.get("/api/tools", params={"q": blank_q, "detail": "full"})
    assert rest_res.status_code == 422
    assert rest_res.json()["error_code"] == "validation_error"
    assert rest_res.json()["issues"][0]["code"] == "filter_required_for_full_detail"

    capsys.readouterr()
    assert run(["discover", "--q", blank_q, "--detail", "full"]) == 1
    cli_err = json.loads(capsys.readouterr().out)
    assert cli_err["status_code"] == 422
    assert cli_err["issues"][0]["code"] == "filter_required_for_full_detail"

    async def mcp_blank_q():
        async with Client(cached_mcp_app()) as client:
            return await client.call_tool(
                "discover_tools",
                {"q": blank_q, "detail": "full", "format": "json"},
                raise_on_error=False,
            )

    mcp_res = asyncio.run(mcp_blank_q())
    assert mcp_res.is_error
    assert mcp_res.structured_content["status_code"] == 422
    assert (
        mcp_res.structured_content["issues"][0]["code"]
        == "filter_required_for_full_detail"
    )


def test_description_payloads_include_input_modes() -> None:
    """summarize_spec, describe_brief_spec, and describe_spec include input_modes."""
    for spec in all_catalog():
        for payload in (
            summarize_spec(spec),
            describe_brief_spec(spec),
            describe_spec(spec),
        ):
            assert payload["input_modes"] == list(spec.input_modes), spec.name


def test_exact_tool_fast_path_and_filter_interaction_across_surfaces(
    rest: TestClient,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Exact-tool queries use the unified tools[] envelope and enforce facet filters."""
    import fatebridge

    py_single = fatebridge.discover(tool="bazi_birth_chart", format="json")
    assert py_single["matched_count"] == 1
    assert py_single["detail"] == "brief"
    assert py_single["tools"][0]["tool"] == "bazi_birth_chart"
    assert py_single["tools"][0]["input_modes"] == ["birth_timed", "birth_date_only"]
    assert py_single == fatebridge.discover(tools=["bazi_birth_chart"], format="json")

    capsys.readouterr()
    assert run(["discover", "bazi_birth_chart", "--format", "json"]) == 0
    cli_single = json.loads(capsys.readouterr().out)
    assert cli_single == py_single

    extra_filter, cli_flags = (
        {"input_mode": "spatial"},
        ["--input-mode", "spatial"],
    )
    with pytest.raises(ParameterError) as py_err:
        fatebridge.discover(tool="bazi_birth_chart", **extra_filter)
    assert py_err.value.status_code == 404
    assert py_err.value.error_code == "unknown_tool"
    assert py_err.value.issues[0]["code"] == "filtered_out"

    rest_err = rest.get(
        "/api/tools", params={"tool": "bazi_birth_chart", **extra_filter}
    )
    assert rest_err.status_code == 404
    assert rest_err.json()["error_code"] == "unknown_tool"
    assert rest_err.json()["issues"][0]["code"] == "filtered_out"

    for argv in (
        ["discover", "bazi_birth_chart", *cli_flags],
        ["discover", "--tool", "bazi_birth_chart", *cli_flags],
    ):
        capsys.readouterr()
        assert run(argv) == 2
        cli_err = json.loads(capsys.readouterr().out)
        assert cli_err["status_code"] == 404
        assert cli_err["error_code"] == "unknown_tool"
        assert cli_err["issues"][0]["code"] == "filtered_out"

    async def mcp_incompatible():
        async with Client(cached_mcp_app()) as client:
            return await client.call_tool(
                "discover_tools",
                {"tool": "bazi_birth_chart", **extra_filter, "format": "json"},
                raise_on_error=False,
            )

    mcp_err = asyncio.run(mcp_incompatible())
    assert mcp_err.is_error
    assert mcp_err.structured_content["status_code"] == 404
    assert mcp_err.structured_content["error_code"] == "unknown_tool"
    assert mcp_err.structured_content["issues"][0]["code"] == "filtered_out"

    py_match = fatebridge.discover(
        tool="bazi_birth_chart", input_mode="birth_timed", format="json"
    )
    assert py_match["matched_count"] == 1
    assert [row["tool"] for row in py_match["tools"]] == ["bazi_birth_chart"]
    assert py_match == py_single

    capsys.readouterr()
    assert (
        run(
            [
                "discover",
                "bazi_birth_chart",
                "--input-mode",
                "birth_timed",
                "--format",
                "json",
            ]
        )
        == 0
    )
    cli_match = json.loads(capsys.readouterr().out)
    assert cli_match == py_match

    with pytest.raises(ParameterError) as multi_err:
        fatebridge.discover(
            tools=["bazi_timing", "bazi_birth_chart"],
            input_mode="spatial",
            format="json",
        )
    assert multi_err.value.status_code == 404
    assert multi_err.value.error_code == "unknown_tool"
    assert [iss["code"] for iss in multi_err.value.issues] == [
        "filtered_out",
        "filtered_out",
    ]

    capsys.readouterr()
    assert (
        run(["discover", "bazi_timing", "bazi_birth_chart", "--input-mode", "spatial"])
        == 2
    )
    cli_multi_err = json.loads(capsys.readouterr().out)
    assert cli_multi_err["status_code"] == 404
    assert cli_multi_err["error_code"] == "unknown_tool"
    assert [iss["code"] for iss in cli_multi_err["issues"]] == [
        "filtered_out",
        "filtered_out",
    ]


def test_partial_match_tolerance_and_batch_mixed_tools_across_surfaces(
    rest: TestClient,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Partial matches return 200 with unknown_tools; batch works inside tools=[] and respects facets."""
    import fatebridge

    requested = ["bazi_timing", "batch", "bazi_birth_chrat"]
    py_res = fatebridge.discover(tools=requested, format="json")
    rest_res = rest.get(
        "/api/tools", params={"tools": ",".join(requested), "format": "json"}
    )
    assert rest_res.status_code == 200
    capsys.readouterr()
    assert run(["discover", *requested, "--format", "json"]) == 0
    cli_res = json.loads(capsys.readouterr().out)

    async def _mcp_partial():
        async with Client(cached_mcp_app()) as client:
            valid = await client.call_tool(
                "discover_tools", {"tools": requested, "format": "json"}
            )
            filtered = await client.call_tool(
                "discover_tools",
                {
                    "tools": ["bazi_timing", "fengshui_assess"],
                    "input_mode": "spatial",
                    "format": "json",
                },
            )
            batch_filtered = await client.call_tool(
                "discover_tools",
                {"tool": "batch", "tradition": "bazi", "format": "json"},
                raise_on_error=False,
            )
            return valid, filtered, batch_filtered

    mcp_res, mcp_filtered, mcp_batch_filtered = asyncio.run(_mcp_partial())
    assert not mcp_res.is_error
    assert py_res == rest_res.json() == cli_res == mcp_res.structured_content
    assert py_res["matched_count"] == 2
    assert [row["tool"] for row in py_res["tools"]] == ["bazi_timing", "batch"]
    assert len(py_res["unknown_tools"]) == 1
    assert py_res["unknown_tools"][0]["tool"] == "bazi_birth_chrat"
    assert py_res["unknown_tools"][0]["code"] == "unknown_tool"
    assert "bazi_birth_chart" in py_res["unknown_tools"][0]["suggestions"]

    py_filtered = fatebridge.discover(
        tools=["bazi_timing", "fengshui_assess"], input_mode="spatial", format="json"
    )
    rest_filtered = rest.get(
        "/api/tools",
        params={
            "tools": "bazi_timing,fengshui_assess",
            "input_mode": "spatial",
            "format": "json",
        },
    )
    assert rest_filtered.status_code == 200
    capsys.readouterr()
    assert (
        run(
            [
                "discover",
                "bazi_timing",
                "fengshui_assess",
                "--input-mode",
                "spatial",
                "--format",
                "json",
            ]
        )
        == 0
    )
    cli_filtered = json.loads(capsys.readouterr().out)
    assert not mcp_filtered.is_error
    assert (
        py_filtered
        == rest_filtered.json()
        == cli_filtered
        == mcp_filtered.structured_content
    )
    assert [row["tool"] for row in py_filtered["tools"]] == ["fengshui_assess"]
    assert py_filtered["unknown_tools"] == [
        {"tool": "bazi_timing", "code": "filtered_out"}
    ]

    with pytest.raises(ParameterError) as batch_err:
        fatebridge.discover(tool="batch", tradition="bazi", format="json")
    assert batch_err.value.status_code == 404
    assert batch_err.value.issues[0]["code"] == "filtered_out"
    assert (
        rest.get(
            "/api/tools", params={"tool": "batch", "tradition": "bazi"}
        ).status_code
        == 404
    )
    assert mcp_batch_filtered.is_error
    assert mcp_batch_filtered.structured_content["status_code"] == 404
    assert mcp_batch_filtered.structured_content["issues"][0]["code"] == "filtered_out"


def test_scoped_mcp_batch_example_retains_full_context_and_subjects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Scoped MCP pools (FATEBRIDGE_MCP_FAMILIES=fengshui) still emit complete executable batch examples."""
    from fatebridge.application.batch import BatchRequest

    monkeypatch.setenv("FATEBRIDGE_MCP_FAMILIES", "fengshui")
    cached_mcp_app.cache_clear()
    try:

        async def _fetch_batch():
            async with Client(cached_mcp_app(families="fengshui")) as client:
                return await client.call_tool(
                    "discover_tools", {"tool": "batch", "format": "json"}
                )

        res = asyncio.run(_fetch_batch())
        assert not res.is_error
        batch_rec = res.structured_content["tools"][0]
        ex = batch_rec["example_input"]
        BatchRequest.model_validate(ex)
        assert "context" in ex and "as_of" in ex
        assert len(ex["calls"]) >= 1
    finally:
        monkeypatch.delenv("FATEBRIDGE_MCP_FAMILIES", raising=False)
        cached_mcp_app.cache_clear()
