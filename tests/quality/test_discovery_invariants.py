"""Enforceable discovery invariants: zero (+N) hiding, typed skeletons, routing, and 4-surface parity."""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

import fatebridge
from fatebridge.application.description import describe_brief_spec, describe_spec
from fatebridge.cli import run as cli_run
from fatebridge.core.time_window import WindowPolicy
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.utils.errors import ParameterError
from tests.support.transports import cached_mcp_app, rest

__all__ = ["rest"]


def _compact_bytes(payload: object) -> int:
    return len(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )


def _resolve_shared_input_props(
    schema: dict[str, object], shared: dict[str, object]
) -> dict[str, object]:
    props = schema.get("properties")
    if not isinstance(props, dict):
        return schema
    resolved_props: dict[str, object] = {}
    for pname, pschema in props.items():
        if (
            isinstance(pschema, dict)
            and set(pschema.keys()) == {"$ref"}
            and isinstance(pschema["$ref"], str)
            and pschema["$ref"].startswith("#/shared_input_properties/")
        ):
            ref_key = pschema["$ref"].removeprefix("#/shared_input_properties/")
            resolved_props[pname] = shared[ref_key]
        else:
            resolved_props[pname] = pschema
    return {**schema, "properties": resolved_props}


def test_brief_never_hides_optional_params_or_omit_views_across_all_91_tools() -> None:
    """Zero (+N) input folding and zero _more_views view truncation across the entire catalog."""
    assert len(all_catalog()) == 91
    for spec in all_catalog():
        brief = describe_brief_spec(spec)
        input_sig = brief["input"]
        optional_text = str(input_sig.get("optional", ""))
        assert "(+" not in optional_text, (spec.name, optional_text)

        wp = getattr(spec.request_model, "window_policy", None)
        if isinstance(wp, WindowPolicy) and wp.compact_badge():
            assert input_sig.get("window") == wp.compact_badge(), spec.name

        views = brief.get("evidence_views")
        if spec.omit_views:
            assert isinstance(views, dict), spec.name
            assert "_more_views" not in views, spec.name
            assert set(views.keys()) == set(spec.omit_views.keys()), spec.name
            assert all(isinstance(p, str) and p for p in views.values()), spec.name
        else:
            assert views is None, spec.name


def test_brief_surfaces_high_order_controls_window_badges_and_typed_skeletons() -> None:
    """Key agent controls, window badges, omit_views, and typed output_shape keys are directly visible."""
    by_name = {spec.name: describe_brief_spec(spec) for spec in all_catalog()}

    # Window badges from WindowPolicy SSoT
    assert by_name["bazi_monthly_timing"]["input"]["window"] == "<=24m"
    assert by_name["transit_chart"]["input"]["window"] == "<=366d"
    assert by_name["ziwei_timing"]["input"]["window"] == "<=10y"
    assert by_name["solar_return"]["input"]["window"] == "<=15y"

    # MRO-derived profiles and complete tool-own optional switches
    assert "return_location" in by_name["western_timing"]["input"]["input_profiles"]
    assert "time_window" in by_name["western_timing"]["input"]["input_profiles"]
    assert "techniques" in by_name["western_timing"]["input"]["optional"]
    assert "orb_limit" in by_name["western_timing"]["input"]["optional"]
    assert "max_hits" in by_name["western_timing"]["input"]["optional"]

    assert "return_location" in by_name["solar_return"]["input"]["input_profiles"]
    assert "time_window" in by_name["solar_return"]["input"]["input_profiles"]

    ziwei_opt = by_name["ziwei_timing"]["input"]["optional"]
    for flag in (
        "scopes",
        "include_decadal_list",
        "include_yearly_list",
        "include_monthly_list",
    ):
        assert flag in ziwei_opt, flag

    assert (
        "pair_birth_clock" in by_name["bazi_compatibility"]["input"]["input_profiles"]
    )
    assert "relationship_type" in by_name["bazi_compatibility"]["input"]["optional"]

    # Full omit_views visibility
    assert {"d9", "d10", "strengths", "ashtakavarga"} <= set(
        by_name["vedic_chart"]["evidence_views"]
    )
    assert {
        "solar_arc",
        "primary_directions",
        "secondary_progression",
        "lunar_return",
        "career",
    } <= set(by_name["western_timing"]["evidence_views"])

    # Typed structural output_shape skeletons
    planets_shape = by_name["astrology_chart"]["output_shape"]["planets"]
    assert planets_shape.startswith("[{") and "id" in planets_shape
    assert "sign" in planets_shape and "house" in planets_shape

    monthly_shape = by_name["bazi_monthly_timing"]["output_shape"]["monthly_timeline"]
    assert monthly_shape.startswith("[{") and "start" in monthly_shape
    assert "pillar" in monthly_shape

    transit_shape = by_name["transit_chart"]["output_shape"]["transit_chart"]
    assert "ingresses: [{" in transit_shape and "body" in transit_shape
    assert "aspect_events: [{" in transit_shape and "peak_at" in transit_shape

    ziwei_shape = by_name["ziwei_birth_chart"]["output_shape"]["ziwei_birth"]
    assert "wuxing_ju" in ziwei_shape


def test_full_detail_trims_boilerplate_and_factors_shared_input_properties_losslessly() -> (
    None
):
    """Single-tool full is self-contained without dead metadata; multi-tool full hoists shared props."""
    single = fatebridge.discover(tool="western_timing", detail="full")
    for dead_key in ("annotations", "execution", "cli_request_file"):
        assert dead_key not in single
    assert "shared_input_properties" not in single

    tool_names = ["western_timing", "solar_return", "transit_chart"]
    multi = fatebridge.discover(tools=tool_names, detail="full")
    shared = multi.get("shared_input_properties")
    assert isinstance(shared, dict) and shared

    by_name = {spec.name: spec for spec in all_catalog()}
    raw_records = [describe_spec(by_name[name]) for name in tool_names]
    assert _compact_bytes(multi) < _compact_bytes(
        {"matched_count": len(raw_records), "detail": "full", "tools": raw_records}
    )

    for record, raw in zip(multi["tools"], raw_records, strict=True):
        resolved = _resolve_shared_input_props(record["input_schema"], shared)
        assert resolved == raw["input_schema"]


def test_default_discover_budget_and_cross_tradition_intent_routing() -> None:
    """Default discover() stays <= 5.5 KiB with 2D by_intent routing; intent/q find cross-tradition tools."""
    overview = fatebridge.discover()
    assert _compact_bytes(overview) <= 5_632
    assert "by_intent" in overview and "catalog" not in overview
    assert list(overview["by_intent"]) == [
        "natal",
        "timing",
        "compatibility",
        "event_divination",
        "spatial",
        "reference",
    ]

    timing = fatebridge.discover(intent="timing")
    timing_tools = {item["tool"] for item in timing["tools"]}
    assert {
        "bazi_timing",
        "ziwei_timing",
        "liuren_yearly_timing",
        "vimshottari_dasha",
        "western_timing",
        "fengshui_annual_stars",
    } <= timing_tools

    compat = fatebridge.discover(intent="compatibility")
    compat_tools = {item["tool"] for item in compat["tools"]}
    assert compat_tools == {
        "bazi_compatibility",
        "sukuyo_compatibility",
        "relationship_chart",
        "human_design",
    }

    # Enhanced q search matches intent, tradition, and omit_views
    assert "relationship_chart" in {
        item["tool"] for item in fatebridge.discover(q="compatibility")["tools"]
    }
    assert "vedic_chart" in {
        item["tool"] for item in fatebridge.discover(q="ashtakavarga")["tools"]
    }
    assert "vedic_chart" in {
        item["tool"] for item in fatebridge.discover(q="vedic")["tools"]
    }


def test_intent_and_tradition_discovery_parity_across_all_four_surfaces(
    rest: TestClient,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Python SDK, CLI, REST, and MCP agree on intent/tradition filtering and invalid facet errors."""
    py_compat = fatebridge.discover(intent="compatibility", detail="brief")
    rest_compat = rest.get(
        "/api/tools", params={"intent": "compatibility", "detail": "brief"}
    )
    assert rest_compat.status_code == 200
    capsys.readouterr()
    assert cli_run(["discover", "--intent", "compatibility", "--detail", "brief"]) == 0
    cli_compat = json.loads(capsys.readouterr().out)

    py_vedic = fatebridge.discover(tradition="vedic", detail="summary")
    rest_vedic = rest.get(
        "/api/tools", params={"tradition": "vedic", "detail": "summary"}
    )
    assert rest_vedic.status_code == 200
    capsys.readouterr()
    assert cli_run(["discover", "--tradition", "vedic", "--detail", "summary"]) == 0
    cli_vedic = json.loads(capsys.readouterr().out)

    async def mcp_checks():
        async with Client(cached_mcp_app()) as client:
            c_res = await client.call_tool(
                "discover_tools", {"intent": "compatibility", "detail": "brief"}
            )
            v_res = await client.call_tool(
                "discover_tools", {"tradition": "vedic", "detail": "summary"}
            )
            bad_intent = await client.call_tool(
                "discover_tools", {"intent": "bogus"}, raise_on_error=False
            )
            bad_trad = await client.call_tool(
                "discover_tools", {"tradition": "bogus"}, raise_on_error=False
            )
            return c_res, v_res, bad_intent, bad_trad

    mcp_compat, mcp_vedic, mcp_bad_intent, mcp_bad_trad = asyncio.run(mcp_checks())
    assert not mcp_compat.is_error and not mcp_vedic.is_error
    assert (
        py_compat == rest_compat.json() == cli_compat == mcp_compat.structured_content
    )
    assert py_vedic == rest_vedic.json() == cli_vedic == mcp_vedic.structured_content
    assert {row["tool"] for row in py_vedic["tools"]} == {
        "vedic_chart",
        "vimshottari_dasha",
    }

    # Invalid intent / tradition produce structured 422 errors across surfaces
    with pytest.raises(ParameterError) as py_err:
        fatebridge.discover(intent="bogus")
    assert py_err.value.issues[0]["code"] == "unknown_intent"
    assert rest.get("/api/tools", params={"intent": "bogus"}).status_code == 422
    assert mcp_bad_intent.is_error
    assert mcp_bad_intent.structured_content["issues"][0]["code"] == "unknown_intent"
    assert mcp_bad_trad.is_error
    assert mcp_bad_trad.structured_content["issues"][0]["code"] == "unknown_tradition"
