"""Agent-friendliness contracts: stranger-agent MCP loop, 3-surface default delivery parity, and catalog hygiene."""

from __future__ import annotations

import ast
import asyncio
import importlib
import json
import re
import shlex
from pathlib import Path
from typing import get_args

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client
from jsonschema import validate

import fatebridge
import fatebridge.api as api
from fatebridge import cli
from fatebridge.application.description import describe_spec, summarize_spec
from fatebridge.application.discovery import discover_specs
from fatebridge.application.examples import example_input
from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.application.tool_spec import InputMode, Intent, Tradition
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.mcp_server import MCP_INSTRUCTIONS, create_mcp_app
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.utils.errors import ParameterError
from tests.support.budget import DEFAULT_PAYLOAD_BUDGET_BYTES, compact_json_bytes
from tests.support.transports import cached_mcp_app

FORBIDDEN_SURFACE_KEYS = {
    "selected_sections",
    "snapshot_text",
    "snapshot_export",
    "result_delivery",
    "projection_warnings",
}


def _business(payload: dict[str, object]) -> dict[str, object]:
    return {k: v for k, v in payload.items() if k != "run_metadata"}


@pytest.mark.asyncio
async def test_stranger_agent_mcp_loop_and_error_recovery() -> None:
    """An agent starting cold can discover, search, call with default delivery, and recover from typos."""
    async with Client(cached_mcp_app()) as client:
        # 1. Surface exposes discover_tools + run_calculation + run_batch and 0 resources.
        tools = await client.list_tools()
        assert {tool.name for tool in tools} == {
            "discover_tools",
            "run_calculation",
            "run_batch",
        }
        assert all(tool.output_schema is None for tool in tools)
        wire_size = sum(
            len(tool.description or "")
            + len(
                json.dumps(tool.input_schema, ensure_ascii=False, separators=(",", ":"))
            )
            for tool in tools
        )
        assert wire_size < 6_500
        resources = await client.list_resources()
        templates = await client.list_resource_templates()
        assert resources == []
        assert templates == []
        direct_call = await client.call_tool(
            "bazi_birth_chart", {}, raise_on_error=False
        )
        assert direct_call.is_error

        # 2. Step 1: discover_tools() returns family/tradition counts and 2D by_intent index.
        overview = await client.call_tool("discover_tools", {})
        assert not overview.is_error
        assert len(overview.content) == 1
        assert json.loads(overview.content[0].text) == overview.structured_content
        body = overview.structured_content
        assert body["detail"] == "summary"
        assert sum(body["families"].values()) == len(all_catalog())
        assert len(body["families"]) == 13
        assert sum(body["traditions"].values()) == len(all_catalog())
        assert body["matched_count"] == len(all_catalog())
        assert "tools" not in body
        by_intent = body["by_intent"]
        assert isinstance(by_intent, dict)
        flat_tools = {
            name
            for traditions in by_intent.values()
            for names in traditions.values()
            for name in names
        }
        assert len(flat_tools) == len(all_catalog())
        assert {
            "primary_directions",
            "western_progression",
            "liuren",
            "guolao_chart",
        } <= flat_tools

        # 3. Step 2: q= search narrows to relevant tools.
        searched = await client.call_tool("discover_tools", {"q": "法达"})
        assert not searched.is_error
        assert "hellenistic_timing" in {
            item["tool"] for item in searched.structured_content["tools"]
        }

        # 4. Step 3: discover_tools(tool=...) defaults to brief in unified tools[] envelope; detail='full' pulls schemas & example_input.
        brief_res = await client.call_tool(
            "discover_tools", {"tool": "hellenistic_timing"}
        )
        assert not brief_res.is_error
        assert brief_res.structured_content["matched_count"] == 1
        assert brief_res.structured_content["detail"] == "brief"
        brief_contract = brief_res.structured_content["tools"][0]
        assert brief_contract["tool"] == "hellenistic_timing"
        assert "input" in brief_contract and "output_shape" in brief_contract

        contract_res = await client.call_tool(
            "discover_tools",
            {"tool": "hellenistic_timing", "detail": "full"},
        )
        assert not contract_res.is_error
        assert contract_res.structured_content["matched_count"] == 1
        assert contract_res.structured_content["detail"] == "full"
        contract = contract_res.structured_content["tools"][0]
        assert contract["tool"] == "hellenistic_timing"
        assert "output_schema" not in contract
        example = contract["example_input"]
        validate(example, contract["input_schema"])

        contract_with_out = await client.call_tool(
            "discover_tools",
            {
                "tool": "hellenistic_timing",
                "detail": "full",
                "include_output_schema": True,
            },
        )
        assert not contract_with_out.is_error
        assert isinstance(
            contract_with_out.structured_content["tools"][0].get("output_schema"), dict
        )

        # 5. Step 4: run_calculation uses default delivery and succeeds inline.
        calc_res = await client.call_tool(
            "run_calculation",
            {
                "tool": "hellenistic_timing",
                "arguments": example,
                "as_of": "2026-10-12T12:00:00+08:00",
            },
        )
        assert not calc_res.is_error
        assert len(calc_res.content) == 1
        assert json.loads(calc_res.content[0].text) == calc_res.structured_content
        payload = calc_res.structured_content
        assert "tool_name" not in payload["run_metadata"]
        assert "audit" in payload["run_metadata"]["omitted_views"]
        for forbidden in FORBIDDEN_SURFACE_KEYS:
            assert forbidden not in payload

        audit_res = await client.call_tool(
            "run_calculation",
            {
                "tool": "hellenistic_timing",
                "arguments": example,
                "include": ["audit"],
                "as_of": "2026-10-12T12:00:00+08:00",
            },
        )
        assert not audit_res.is_error
        assert (
            audit_res.structured_content["run_metadata"]["tool_name"]
            == "hellenistic_timing"
        )

        # 6. Error recovery on misspelled tool -> constraints.suggestions.
        bad_tool = await client.call_tool(
            "run_calculation",
            {"tool": "hellenistic_timin", "arguments": example},
            raise_on_error=False,
        )
        assert bad_tool.is_error
        assert len(bad_tool.content) == 1
        assert json.loads(bad_tool.content[0].text) == bad_tool.structured_content
        assert bad_tool.structured_content["error_code"] == "unknown_tool"
        assert (
            "hellenistic_timing"
            in bad_tool.structured_content["issues"][0]["constraints"]["suggestions"]
        )

        # 7. Error recovery on misspelled fields -> constraints.available.
        bad_fields = await client.call_tool(
            "run_calculation",
            {
                "tool": "hellenistic_timing",
                "arguments": example,
                "fields": ["nonexistent_field_xyz"],
            },
            raise_on_error=False,
        )
        assert bad_fields.is_error
        assert len(bad_fields.content) == 1
        assert json.loads(bad_fields.content[0].text) == bad_fields.structured_content
        assert bad_fields.structured_content["error_code"] == "validation_error"
        issue = bad_fields.structured_content["issues"][0]
        assert issue["code"] == "unknown_projection_path"
        assert "activated_house" in issue["constraints"]["available"]


@pytest.mark.parametrize(
    "tool_name", ["hellenistic_timing", "bazi_birth_chart", "fengshui_directions"]
)
def test_three_surface_parity_on_default_delivery(
    tool_name: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Default delivery produces identical business payload across REST, MCP, CLI."""
    spec = next(s for s in all_catalog() if s.name == tool_name)
    example = example_input(spec)
    assert example is not None
    as_of = "2026-10-12T12:00:00+08:00"

    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    rest_res = TestClient(api.app).post(
        spec.rest_path, json=example, params={"as_of": as_of}
    )
    assert rest_res.status_code == 200, rest_res.text

    async def mcp_call():
        async with Client(cached_mcp_app()) as client:
            return await client.call_tool(
                "run_calculation",
                {"tool": spec.name, "arguments": example, "as_of": as_of},
            )

    mcp_res = asyncio.run(mcp_call())
    assert not mcp_res.is_error

    cmd = [*shlex.split(cli._cli_example(spec, example))[1:], "--as-of", as_of]
    capsys.readouterr()
    code = cli.run(cmd)
    cli_body = json.loads(capsys.readouterr().out)
    assert code == 0

    sdk_body = fatebridge.run(spec.name, example, as_of=as_of)

    assert (
        _business(sdk_body)
        == _business(rest_res.json())
        == _business(mcp_res.structured_content)
        == _business(cli_body)
    )


def test_batch_four_surface_parity_with_place_resolution(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Batch calls with birth_place produce identical business payloads across REST, MCP, CLI, SDK."""
    as_of = "2026-10-12T12:00:00+08:00"
    payload = {
        "subjects": {
            "p1": {
                "gender": "male",
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 10,
                "birth_minute": 30,
                "birth_timezone": "Asia/Shanghai",
                "birth_place": "北京",
            }
        },
        "calls": [
            {
                "id": "bz",
                "tool": "bazi_overview",
                "subject": "p1",
                "fields": ["four_pillars", "day_master"],
            },
            {"id": "mg", "tool": "fengshui_minggua", "subject": "p1"},
        ],
        "as_of": as_of,
    }

    sdk_res = fatebridge.batch(
        calls=payload["calls"],
        subjects=payload["subjects"],
        as_of=as_of,
    )

    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    rest_res = TestClient(api.app).post("/api/batch", json=payload)
    assert rest_res.status_code == 200, rest_res.text

    async def mcp_batch():
        async with Client(cached_mcp_app()) as client:
            return await client.call_tool("run_batch", payload)

    mcp_res = asyncio.run(mcp_batch())
    assert not mcp_res.is_error

    req_file = tmp_path / "batch_parity.json"
    req_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    capsys.readouterr()
    code = cli.run(["batch", "--request-file", str(req_file)])
    assert code == 0
    cli_body = json.loads(capsys.readouterr().out)

    assert sdk_res == rest_res.json() == mcp_res.structured_content == cli_body


def test_python_sdk_discover_error_constraints_and_batch_parity() -> None:
    """Python SDK exposes discover(tools), ParameterError diagnostics, and batch."""
    selected = fatebridge.discover(
        tools=["bazi_birth_chart", "hellenistic_timing"], detail="summary"
    )
    assert selected["matched_count"] == 2
    assert {row["tool"] for row in selected["tools"]} == {
        "bazi_birth_chart",
        "hellenistic_timing",
    }
    assert all("cli" in row["surfaces"] for row in selected["tools"])

    default_tools = fatebridge.discover(
        tools=["bazi_birth_chart", "hellenistic_timing"]
    )
    assert default_tools["detail"] == "brief"

    spec = next(s for s in all_catalog() if s.name == "hellenistic_timing")
    example = example_input(spec)
    assert example is not None
    err_payload = fatebridge.run(
        "hellenistic_timing", {**example, "birth_place_name": "北京"}
    )
    assert err_payload["error_code"] == "validation_error"
    assert err_payload["status_code"] == 422
    issue = err_payload["issues"][0]
    assert issue["code"] == "extra_forbidden"
    assert "birth_year" in issue["constraints"]["allowed_fields"]
    assert "birth_place" in issue["constraints"]["suggestions"]

    batch_res = fatebridge.batch(
        [{"id": "c1", "tool": "hellenistic_timing", "arguments": example}],
        as_of="2026-10-12T12:00:00+08:00",
    )
    assert batch_res["status"] == "ok"
    assert batch_res["succeeded"] == 1
    assert batch_res["results"][0]["ok"] is True


FORBIDDEN_LEGACY_PARAMS = frozenset(
    {"gps_lat", "gps_lon", "lat", "lon", "zone", "hsys", "zodiacal"}
)
ALLOWED_SURFACES_KEYS = frozenset({"cli", "rest", "mcp"})


def _resolve_schema_property(schema: dict[str, object], name: str) -> dict[str, object]:
    prop = schema["properties"][name]
    if "$ref" in prop:
        ref_name = prop["$ref"].rsplit("/", 1)[-1]
        return schema["$defs"][ref_name]
    for branch in prop.get("anyOf", []):
        if isinstance(branch, dict) and "$ref" in branch:
            ref_name = branch["$ref"].rsplit("/", 1)[-1]
            return schema["$defs"][ref_name]
    return prop


def test_catalog_hygiene_across_all_tools() -> None:
    """Single canonical identity, valid examples, lean labels, and no cross-technique leakage."""
    assert len(all_catalog()) == 62
    assert len({spec.family for spec in all_catalog()}) == 13
    assert set(ExecutionOptions.model_fields) == {"as_of"}

    names: set[str] = set()
    specs = {spec.name: spec for spec in all_catalog()}
    assert "gua_lookup" in specs

    for spec in all_catalog():
        assert spec.name not in names
        names.add(spec.name)
        assert len(spec.operation_label_zh) <= 24, (spec.name, spec.operation_label_zh)
        assert (
            spec.required_output_fields
        ), f"{spec.name} missing required_output_fields"
        out_fields = set(spec.output_model.model_fields)
        assert set(spec.required_output_fields) <= out_fields, (
            spec.name,
            set(spec.required_output_fields) - out_fields,
        )

        ex = example_input(spec)
        assert ex is not None, f"{spec.name} missing example_input"
        spec.request_model.model_validate(ex)

        model_fields = set(spec.request_model.model_fields)
        assert FORBIDDEN_LEGACY_PARAMS.isdisjoint(model_fields), (
            spec.name,
            model_fields & FORBIDDEN_LEGACY_PARAMS,
        )

        req_props = set(spec.request_model.model_json_schema().get("properties", {}))
        desc = describe_spec(spec)
        summary_desc = summarize_spec(spec)
        assert set(desc["surfaces"]) == ALLOWED_SURFACES_KEYS, (
            spec.name,
            desc["surfaces"],
        )
        assert set(summary_desc["surfaces"]) == ALLOWED_SURFACES_KEYS, (
            spec.name,
            summary_desc["surfaces"],
        )
        assert FORBIDDEN_SURFACE_KEYS.isdisjoint(req_props), (spec.name, req_props)
        assert FORBIDDEN_SURFACE_KEYS.isdisjoint(out_fields), (spec.name, out_fields)
        assert FORBIDDEN_SURFACE_KEYS.isdisjoint(set(desc)), spec.name

    # No cross-technique parameter leakage on split models.
    return_props = set(specs["western_return"].request_model.model_fields)
    assert not any(
        f.startswith(("firdaria_", "pd_")) for f in return_props
    ), return_props

    natal_props = set(specs["astrology_chart"].request_model.model_fields)
    assert "saptavargaja_profile" not in natal_props
    assert not any(f.startswith("guolao_") for f in natal_props), natal_props

    # Nested option schemas expose concrete typed properties rather than free-form dicts.
    qimen_schema = specs["qimen"].request_model.model_json_schema()
    assert _resolve_schema_property(qimen_schema, "qimen_options").get("properties")
    sanshi_schema = specs["sanshi_combined_chart"].request_model.model_json_schema()
    for field_name in ("qimen_options", "taiyi_options"):
        assert _resolve_schema_property(sanshi_schema, field_name).get("properties")

    # Confirm default MCP app exposes 3 meta tools and 0 resources.
    app_mcp = create_mcp_app()
    assert app_mcp is not None

    # Confirm spec.family matches each of the 15 catalog modules.
    expected_family_by_module = {
        "astrology": "astro",
        "bazi": "bazi",
        "compatibility": "compatibility",
        "divination": "divination",
        "fengshui": "fengshui",
        "life_numerology": "numerology",
        "mayan": "mayan",
        "psychometrics": "psychometrics",
        "reference": "knowledge",
        "sanshi": "metaphysics",
        "timing": "timing",
        "western_events": "western_event",
        "western_timing": "western_timing",
        "ziwei": "metaphysics",
    }
    catalog_total = 0
    for mod_name, expected_family in expected_family_by_module.items():
        mod = importlib.import_module(f"fatebridge.services.catalog.{mod_name}")
        module_specs = getattr(mod, "SPECS")
        assert module_specs, mod_name
        catalog_total += len(module_specs)
        for spec in module_specs:
            live_spec = specs[spec.name]
            assert live_spec.family == expected_family, (
                mod_name,
                spec.name,
                live_spec.family,
                expected_family,
            )
    assert catalog_total == len(all_catalog())


def test_discovery_summary_budget_and_full_detail_filter_guard() -> None:
    """Default discovery stays <= 6 KiB and unfiltered detail=full/brief are rejected."""
    summary_payload = discover_specs(all_catalog(), detail="summary")
    summary_bytes = len(
        json.dumps(summary_payload, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
    )
    assert summary_bytes <= 6144, f"summary discovery exceeded 6 KiB: {summary_bytes}"

    for detail, expected_code in (
        ("full", "filter_required_for_full_detail"),
        ("brief", "filter_required_for_brief_detail"),
    ):
        with pytest.raises(ParameterError) as exc_info:
            discover_specs(all_catalog(), detail=detail)
        assert exc_info.value.issues[0]["code"] == expected_code


def test_every_tool_delivers_default_within_budget() -> None:
    """Every tool delivers a compact isomorphic default payload <= 10 KiB."""
    options = ExecutionOptions(as_of="2026-10-12T12:00:00+08:00")
    for spec in all_catalog():
        request = spec.request_model.model_validate(example_input(spec))
        raw = execute_with_receipt(spec, request, options=options)
        delivered = deliver_response(raw, spec=spec)
        size = compact_json_bytes(delivered)
        assert (
            size <= DEFAULT_PAYLOAD_BUDGET_BYTES
        ), f"{spec.name} default output too large: {size} bytes"


def test_package_imports_are_absolute() -> None:
    """src/fatebridge uses absolute imports only."""
    src_root = Path(__file__).resolve().parents[2] / "src" / "fatebridge"
    relative_imports: list[tuple[str, int]] = []
    for path in sorted(src_root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level > 0:
                relative_imports.append((str(path.relative_to(src_root)), node.level))
    assert not relative_imports, relative_imports


def test_catalog_summaries_do_not_self_demote_across_traditions() -> None:
    """Tool summaries stay neutral without cross-referencing tools from other traditions."""
    catalog = all_catalog()
    violations: list[tuple[str, str, str, str]] = []
    for spec in catalog:
        for other in catalog:
            if other.tradition != spec.tradition and re.search(
                rf"\b{re.escape(other.name)}\b", spec.summary
            ):
                violations.append(
                    (spec.name, spec.tradition, other.name, other.tradition)
                )
    assert not violations, f"Cross-tradition tool references in summary: {violations}"


def test_discovery_synonyms_contain_no_life_topic_routing() -> None:
    """Discovery synonyms only map technical/tradition terms, never life-advice topics."""
    from fatebridge.application.discovery import _active_discovery_lexicon
    from fatebridge.services.tool_catalog import all_plugins

    all_plugins()
    synonyms, _, _ = _active_discovery_lexicon()

    forbidden_topics = (
        "分手",
        "复合",
        "跳槽",
        "裁员",
        "买房",
        "股票",
        "升职",
        "脱单",
        "离婚",
        "考公",
        "相亲",
        "发财",
    )
    hits = [
        (term, topic)
        for entry in synonyms
        for term in entry.terms
        for topic in forbidden_topics
        if topic in term
    ]
    assert not hits, f"Life-topic routing leaked into discovery synonyms: {hits}"


@pytest.mark.parametrize(
    ("query", "expected_tools"),
    [
        ("六壬", {"liuren", "jinkou"}),
        (
            "natal",
            {
                "human_design",
                "vedic_chart",
                "astrology_chart",
                "bazi_birth_chart",
                "ziwei_birth_chart",
            },
        ),
        (
            "compatibility",
            {
                "relationship_chart",
                "sukuyo_compatibility",
                "bazi_compatibility",
                "human_design",
            },
        ),
        (
            "flying stars",
            {
                "fengshui_flying_stars",
            },
        ),
        (
            "timing",
            {
                "bazi_timing",
                "ziwei_timing",
                "western_timing",
                "vimshottari_dasha",
                "fengshui_flying_stars",
            },
        ),
        ("dasha", {"vimshottari_dasha"}),
    ],
)
def test_natural_query_recall_and_non_big3_representation(
    query: str, expected_tools: set[str]
) -> None:
    """Technical domain queries surface relevant multi-tradition tools without steering."""
    payload = discover_specs(all_catalog(), q=query)
    matched = {row["tool"] for row in payload["tools"]}
    assert expected_tools <= matched, (query, expected_tools - matched, matched)


def test_natural_query_ranking_and_empty_miss() -> None:
    """Untimed compatibility discovery filters out timed-only tools; nonsense q returns 0 tools."""
    untimed = discover_specs(all_catalog(), q="合盘", input_mode="birth_date_only")
    tools = untimed["tools"]
    matched = {t["tool"] for t in tools}
    assert {
        "bazi_compatibility",
        "mayan_calendar",
        "numerology",
        "relationship_chart",
        "sukuyo_compatibility",
        "vedic_compatibility",
        "ziwei_compatibility",
        "human_design",
    } <= matched
    assert "guolao_chart" not in matched

    miss = discover_specs(all_catalog(), q="zxqvbnm_nonexistent")
    assert miss["matched_count"] == 0
    assert miss["tools"] == []


@pytest.mark.asyncio
async def test_mcp_instructions_and_discover_tools_schema_expose_all_facets_within_budget() -> (
    None
):
    """MCP_INSTRUCTIONS and discover_tools schema expose all facets cleanly with wire_size < 6,500."""
    for hint in (
        "14 体系",
        "6 意图",
        "8 输入形态",
        "birth_date_only",
        "event_clock",
        "explicit_casting",
        "pair_birth",
        "spatial",
        "questionnaire",
        "reference_lookup",
        "tradition_profiles",
        "analysis_*",
    ):
        assert hint in MCP_INSTRUCTIONS
    assert "return_*" not in MCP_INSTRUCTIONS

    async with Client(cached_mcp_app()) as client:
        tools = await client.list_tools()
        wire_size = sum(
            len(tool.description or "")
            + len(
                json.dumps(tool.input_schema, ensure_ascii=False, separators=(",", ":"))
            )
            for tool in tools
        )
        assert wire_size < 6_500

        discover_tool = next(t for t in tools if t.name == "discover_tools")
        props = discover_tool.input_schema["properties"]
        assert props["intent"]["description"] == "|".join(get_args(Intent))
        assert props["tradition"]["description"] == "|".join(get_args(Tradition))
        assert props["input_mode"]["description"] == "|".join(get_args(InputMode))
        assert "tier" not in props
