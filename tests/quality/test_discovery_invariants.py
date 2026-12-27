"""Enforceable discovery invariants: zero (+N) hiding, typed skeletons, routing, and 4-surface parity."""

from __future__ import annotations

import asyncio
import json
import re
from types import UnionType
from typing import Annotated, Literal, Union, get_args, get_origin

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

import fatebridge
import fatebridge.mcp_server as mcp_server
from fatebridge.application.description import describe_brief_spec, describe_spec
from fatebridge.application.tool_spec import InputMode, Tradition
from fatebridge.cli import run as cli_run
from fatebridge.core.public_output import AUDIT_VIEW_NAME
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


def test_brief_never_hides_optional_params_or_omit_views_across_all_tools() -> None:
    """Zero (+N) input folding and zero _more_views view truncation across the entire catalog."""
    assert len(all_catalog()) == 64
    for spec in all_catalog():
        brief = describe_brief_spec(spec)
        input_sig = brief["input"]
        optional_text = str(input_sig.get("optional", ""))
        assert "(+" not in optional_text, (spec.name, optional_text)

        wp = getattr(spec.request_model, "window_policy", None)
        if isinstance(wp, WindowPolicy) and wp.compact_badge():
            assert input_sig.get("window") == wp.compact_badge(), spec.name

        views = brief.get("evidence_views")
        assert isinstance(views, dict), spec.name
        assert "_more_views" not in views, spec.name
        assert set(views.keys()) == set(spec.omit_views.keys()) | {
            AUDIT_VIEW_NAME
        }, spec.name
        assert all(isinstance(p, str) and p for p in views.values()), spec.name
        for vname, view_obj in spec.omit_views.items():
            for path in view_obj.paths:
                assert path in views[vname], (spec.name, vname, path)
        assert "[view: audit]" in views[AUDIT_VIEW_NAME], spec.name


def test_brief_surfaces_high_order_controls_window_badges_and_typed_skeletons() -> None:
    """Key agent controls, window badges, omit_views, and typed output_shape keys are directly visible."""
    by_name = {spec.name: describe_brief_spec(spec) for spec in all_catalog()}

    # Window badges from WindowPolicy SSoT
    assert (
        by_name["bazi_timing"]["input"]["window"]
        == "<=120y (luck_cycles<=120y; yearly<=20y; monthly<=36m; daily<=31d; hourly<=72h)"
    )
    assert (
        by_name["transit_chart"]["input"]["window"]
        == "<=5y (<=366d unless outer-only transit_bodies)"
    )
    assert by_name["ziwei_timing"]["input"]["window"] == "<=10y"
    assert (
        by_name["western_return"]["input"]["window"]
        == "<=30y (solar/lunar<=15y; planetary<=30y)"
    )

    # MRO-derived profiles and complete tool-own optional switches
    assert "analysis_location" in by_name["western_timing"]["input"]["input_profiles"]
    assert "time_window" in by_name["western_timing"]["input"]["input_profiles"]
    assert "techniques" in by_name["western_timing"]["input"]["optional"]
    assert "orb_limit" in by_name["western_timing"]["input"]["optional"]
    assert "max_hits" in by_name["western_timing"]["input"]["optional"]

    assert "analysis_location" in by_name["western_return"]["input"]["input_profiles"]
    assert "time_window" in by_name["western_return"]["input"]["input_profiles"]

    ziwei_opt = by_name["ziwei_timing"]["input"]["optional"]
    assert "scopes" in ziwei_opt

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
    } <= set(by_name["western_timing"]["evidence_views"])
    assert "career" not in by_name["western_timing"]["evidence_views"]

    # Typed structural output_shape skeletons
    planets_shape = by_name["astrology_chart"]["output_shape"]["planets"]
    assert planets_shape.startswith("[{") and "id" in planets_shape
    assert "sign" in planets_shape and "house" in planets_shape

    dayun_shape = by_name["bazi_timing"]["output_shape"]["dayun_timeline"]
    assert (
        dayun_shape.startswith("[{")
        and "pillar" in dayun_shape
        and "start" in dayun_shape
    )

    transit_shape = by_name["transit_chart"]["output_shape"]
    assert "ingresses" in transit_shape and "id" in transit_shape["ingresses"]
    assert (
        "aspect_events" in transit_shape and "peak_at" in transit_shape["aspect_events"]
    )

    ziwei_shape = by_name["ziwei_birth_chart"]["output_shape"]
    assert "wuxing_ju" in ziwei_shape


def test_full_detail_trims_boilerplate_and_keeps_standalone_json_schemas() -> None:
    """Single-tool and multi-tool full return standalone JSON Schemas without dead metadata."""
    single_env = fatebridge.discover(tool="western_timing", detail="full")
    assert single_env["matched_count"] == 1
    assert single_env["detail"] == "full"
    assert "shared_input_properties" not in single_env
    single = single_env["tools"][0]
    for dead_key in ("annotations", "execution", "cli_request_file"):
        assert dead_key not in single

    tool_names = ["western_timing", "western_return", "transit_chart"]
    multi = fatebridge.discover(tools=tool_names, detail="full")
    assert "shared_input_properties" not in multi

    by_name = {spec.name: spec for spec in all_catalog()}
    raw_records = [describe_spec(by_name[name]) for name in tool_names]
    for record, raw in zip(multi["tools"], raw_records, strict=True):
        assert "output_schema" not in record
        assert record["input_schema"] == raw["input_schema"]
        props = record["input_schema"].get("properties", {})
        assert not any(
            isinstance(pschema, dict)
            and isinstance(pschema.get("$ref"), str)
            and pschema["$ref"].startswith("#/shared_input_properties/")
            for pschema in props.values()
        )

    # Default detail="full" omits output_schema, keeping western_specialized_chart and family="astro" compact.
    western_spec = fatebridge.discover(tool="western_specialized_chart", detail="full")
    assert "output_schema" not in western_spec["tools"][0]
    assert _compact_bytes(western_spec) < 20_000

    astro_full = fatebridge.discover(family="astro", detail="full")
    assert all("output_schema" not in item for item in astro_full["tools"])
    assert _compact_bytes(astro_full) < 80_000

    # Explicit include_output_schema=True restores output_schema for a single tool,
    # rejects non-full details, and enforces the multi-tool byte budget.
    western_with_out = fatebridge.discover(
        tool="western_specialized_chart", detail="full", include_output_schema=True
    )
    assert isinstance(western_with_out["tools"][0].get("output_schema"), dict)

    with pytest.raises(ParameterError) as exc_non_full:
        fatebridge.discover(
            tool="western_specialized_chart",
            detail="brief",
            include_output_schema=True,
        )
    assert (
        exc_non_full.value.issues[0]["code"]
        == "include_output_schema_requires_full_detail"
    )

    with pytest.raises(ParameterError) as exc_budget:
        fatebridge.discover(family="astro", detail="full", include_output_schema=True)
    assert exc_budget.value.issues[0]["code"] == "full_discovery_budget_exceeded"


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
        "liuren",
        "vimshottari_dasha",
        "western_timing",
        "fengshui_flying_stars",
    } <= timing_tools

    compat = fatebridge.discover(intent="compatibility")
    compat_tools = {item["tool"] for item in compat["tools"]}
    assert compat_tools == {
        "bazi_compatibility",
        "sukuyo_compatibility",
        "relationship_chart",
        "human_design",
        "mayan_calendar",
        "numerology",
        "vedic_compatibility",
        "ziwei_compatibility",
        "psychometrics_compare",
        "cross_tradition_compatibility",
        "chinese_zodiac",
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
        "vedic_compatibility",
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


def test_all_tools_declare_valid_input_modes_keywords_and_model_consistency() -> None:
    """Every tool declares non-empty valid input_modes/keywords consistent with request_model."""
    valid_modes = set(get_args(InputMode))
    catalog = all_catalog()
    assert len(catalog) == 64

    for spec in catalog:
        assert spec.input_modes, f"{spec.name} missing input_modes"
        assert set(spec.input_modes) <= valid_modes, (spec.name, spec.input_modes)
        assert spec.keywords and all(
            isinstance(kw, str) and kw.strip() for kw in spec.keywords
        ), (spec.name, spec.keywords)

        model_fields = spec.request_model.model_fields
        required_fields = {
            name for name, field in model_fields.items() if field.is_required()
        }

        if "birth_date_only" in spec.input_modes:
            assert "birth_hour" not in required_fields, (
                spec.name,
                sorted(required_fields),
            )

        if (
            "birth_timed" in spec.input_modes
            and "birth_date_only" not in spec.input_modes
        ):
            assert any(
                field_name in model_fields
                for field_name in ("birth_hour", "time", "birth_time")
            ), (spec.name, sorted(model_fields))

        if "pair_birth" in spec.input_modes:
            assert any(
                field_name == "partner"
                or field_name.startswith(("person1_", "person2_", "outer_"))
                for field_name in model_fields
            ), (spec.name, sorted(model_fields))


def test_default_discover_exposes_input_modes_and_tradition_profiles_within_budget() -> (
    None
):
    """Default discover() includes all 8 input_modes and 14 live tradition_profiles <= 5,632 bytes."""
    catalog = all_catalog()
    canonical_modes = get_args(InputMode)
    canonical_traditions = get_args(Tradition)

    overview = fatebridge.discover()
    assert _compact_bytes(overview) <= 5_632

    assert set(overview["input_modes"]) == set(canonical_modes)
    assert all(count > 0 for count in overview["input_modes"].values())

    profiles = overview["tradition_profiles"]
    assert list(profiles) == sorted(canonical_traditions)
    for trad in canonical_traditions:
        expected_modes = sorted(
            {
                mode
                for spec in catalog
                if spec.tradition == trad
                for mode in spec.input_modes
            }
        )
        suffix = f"[{','.join(expected_modes)}]"
        assert profiles[trad].endswith(suffix), (trad, profiles[trad], suffix)


def test_timing_discovery_covers_all_timing_traditions_within_brief_budget() -> None:
    """Timing discovery includes core timing traditions and brief stays within budget."""
    expected_timing_tools = {
        "bazi_timing",
        "ziwei_timing",
        "western_timing",
        "vimshottari_dasha",
        "guolao_chart",
        "human_design",
        "liuren",
        "taiyi",
        "heluo",
        "canping",
        "fengshui_flying_stars",
        "western_event_chart",
    }

    summary = fatebridge.discover(intent="timing")
    assert expected_timing_tools <= {row["tool"] for row in summary["tools"]}

    brief = fatebridge.discover(intent="timing", detail="brief")
    # Across 29 timing tools (including sky_calendar and chinese_zodiac), brief measures 136,425 bytes.
    assert _compact_bytes(brief) <= 138_000
    assert expected_timing_tools <= {row["tool"] for row in brief["tools"]}
    assert "shared_profiles" in brief
    referenced_profiles = {
        prof
        for row in brief["tools"]
        for prof in row["input"].get("input_profiles", [])
    }
    assert set(brief["shared_profiles"]) == referenced_profiles


def test_input_mode_discovery_parity_across_all_four_surfaces(
    rest: TestClient,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Python SDK, CLI, REST, and MCP agree on input_mode filtering and 422 errors."""
    py_mode = fatebridge.discover(
        input_mode="birth_date_only", intent="compatibility", detail="brief"
    )
    rest_mode = rest.get(
        "/api/tools",
        params={
            "input_mode": "birth_date_only",
            "intent": "compatibility",
            "detail": "brief",
        },
    )
    assert rest_mode.status_code == 200
    capsys.readouterr()
    assert (
        cli_run(
            [
                "discover",
                "--input-mode",
                "birth_date_only",
                "--intent",
                "compatibility",
                "--detail",
                "brief",
            ]
        )
        == 0
    )
    cli_mode = json.loads(capsys.readouterr().out)

    async def mcp_checks():
        async with Client(cached_mcp_app()) as client:
            m_res = await client.call_tool(
                "discover_tools",
                {
                    "input_mode": "birth_date_only",
                    "intent": "compatibility",
                    "detail": "brief",
                },
            )
            bad_mode = await client.call_tool(
                "discover_tools", {"input_mode": "bogus"}, raise_on_error=False
            )
            return m_res, bad_mode

    mcp_mode, mcp_bad_mode = asyncio.run(mcp_checks())
    assert not mcp_mode.is_error
    assert py_mode == rest_mode.json() == cli_mode == mcp_mode.structured_content
    assert {row["tool"] for row in py_mode["tools"]} == {
        "bazi_compatibility",
        "sukuyo_compatibility",
        "mayan_calendar",
        "numerology",
        "vedic_compatibility",
        "ziwei_compatibility",
        "relationship_chart",
        "human_design",
        "cross_tradition_compatibility",
        "chinese_zodiac",
    }

    with pytest.raises(ParameterError) as py_err:
        fatebridge.discover(input_mode="bogus")
    assert py_err.value.status_code == 422
    assert py_err.value.issues[0]["code"] == "unknown_input_mode"

    rest_err = rest.get("/api/tools", params={"input_mode": "bogus"})
    assert rest_err.status_code == 422
    assert rest_err.json()["issues"][0]["code"] == "unknown_input_mode"

    capsys.readouterr()
    assert cli_run(["discover", "--input-mode", "bogus"]) == 1
    cli_err = json.loads(capsys.readouterr().out)
    assert cli_err["status_code"] == 422
    assert cli_err["issues"][0]["code"] == "unknown_input_mode"

    assert mcp_bad_mode.is_error
    assert mcp_bad_mode.structured_content["status_code"] == 422
    assert mcp_bad_mode.structured_content["issues"][0]["code"] == "unknown_input_mode"


def test_mcp_families_env_scopes_tradition_profiles_and_input_modes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FATEBRIDGE_MCP_FAMILIES='fengshui' scopes tradition_profiles and input_modes to fengshui."""
    monkeypatch.setenv("FATEBRIDGE_MCP_FAMILIES", "fengshui")
    mcp_server._default_mcp_app.cache_clear()
    try:

        async def fetch_overview():
            async with Client(mcp_server._default_mcp_app()) as client:
                return await client.call_tool("discover_tools", {})

        res = asyncio.run(fetch_overview())
        assert not res.is_error
        body = res.structured_content
        assert body["families"] == {"fengshui": 5}
        assert body["traditions"] == {"fengshui": 5}
        assert list(body["tradition_profiles"]) == ["fengshui"]
        assert body["tradition_profiles"]["fengshui"].endswith(
            "[birth_date_only,event_clock,reference_lookup,spatial]"
        )
        assert set(body["input_modes"]) == {
            "birth_date_only",
            "event_clock",
            "reference_lookup",
            "spatial",
        }
    finally:
        monkeypatch.delenv("FATEBRIDGE_MCP_FAMILIES", raising=False)
        mcp_server._default_mcp_app.cache_clear()


def test_brief_expands_enums_inline_emits_shared_profiles_and_factors_output_shapes_losslessly() -> (
    None
):
    """brief closes all 5 blind-guess holes: 100% inline enums (<=64), defaults, nested input_models, divergence-safe shared_profiles, and 0 +N output truncation."""
    by_name = {spec.name: describe_brief_spec(spec) for spec in all_catalog()}

    # Hole #4 & #5 & #3: Zero lossy "omit", zero "+N" in output_shape, zero opaque obj()/list[obj]/union/:enum(N) across all registered tools
    for spec_name, brief_rec in by_name.items():
        for field_key, shape_val in brief_rec["output_shape"].items():
            assert shape_val != "omit", (spec_name, field_key)
            assert "+" not in shape_val, (spec_name, field_key, shape_val)
        for txt in (
            str(brief_rec["input"].get("required", "")),
            str(brief_rec["input"].get("optional", "")),
        ):
            assert "obj(" not in txt, (spec_name, txt)
            assert "list[obj]" not in txt, (spec_name, txt)
            assert ":enum(" not in txt, (spec_name, txt)
            assert "list[enum(" not in txt, (spec_name, txt)
        for mname, msig in brief_rec.get("input_models", {}).items():
            assert "obj(" not in msig, (spec_name, mname, msig)
            assert "list[obj]" not in msig, (spec_name, mname, msig)
            assert ":enum(" not in msig, (spec_name, mname, msig)
            assert "list[enum(" not in msig, (spec_name, mname, msig)

    # Hole #2 & #4: Inline Literal enums (<= 64 items) WITH defaults
    assert (
        "relationship_type(general|marriage|friendship|business|family)=general"
        in by_name["bazi_compatibility"]["input"]["optional"]
    )
    assert (
        "relative_mode(compare|composite|influence|timespace|marks|composite_tertiary)=compare"
        in by_name["relationship_chart"]["input"]["optional"]
    )
    assert all(
        not opt.startswith("relationship_focus")
        for opt in by_name["relationship_chart"]["input"]["optional"]
    )
    assert (
        "inner_use_true_solar_time:bool=false"
        in by_name["relationship_chart"]["input"]["optional"]
    )
    assert (
        "outer_use_true_solar_time:bool=false"
        in by_name["relationship_chart"]["input"]["optional"]
    )
    assert "ayanamsa(lahiri|" in by_name["vedic_chart"]["input"]["optional"]
    assert (
        "pd_method(placidus|regiomontanus|campanus|alcabitius|equatorial)=placidus"
        in by_name["western_timing"]["input"]["optional"]
    )
    assert (
        "brightness_source(rule_profile|iztro_2_5_8|quanshu_v2_selected_table|ziwei_doushu_qs|ziwei_doushu_xd1|ziwei_doushu_zz|ziwei_doushu_xd2)=rule_profile"
        in by_name["ziwei_birth_chart"]["input"]["optional"]
    )
    assert (
        "analysis_mode(body_use|weather)=body_use"
        in by_name["meihua"]["input"]["optional"]
    )
    assert "chart_system" in by_name["western_lifespan_technique"]["input"].get(
        "input_profiles", []
    )
    lifespan_brief_env = fatebridge.discover(
        tool="western_lifespan_technique", detail="brief"
    )
    assert (
        "house_system(whole_sign|alcabitius|"
        in lifespan_brief_env["shared_profiles"]["chart_system"]
    )
    assert "|pullen_sr)" in lifespan_brief_env["shared_profiles"]["chart_system"]
    assert (
        "division(thirds|halves)=thirds"
        in by_name["western_lifespan_technique"]["input"]["optional"]
    )
    # suzhan.activity_details (48 items) is 100% inlined
    assert (
        "activity_details:list(tailoring_garments|"
        in by_name["suzhan"]["input"]["optional"]
    )
    assert (
        "orb_limit:float(0.0..15.0)=1.5"
        in by_name["western_timing"]["input"]["optional"]
    )
    assert (
        "pd_aspects:list[int]=[0,60,90,120,180]"
        in by_name["western_timing"]["input"]["optional"]
    )

    # Inline list[Literal[...]] enums
    assert (
        "transit_bodies:list(sun|moon|mercury|venus|mars|jupiter|saturn|uranus|neptune|pluto)"
        in by_name["transit_chart"]["input"]["optional"]
    )
    # vedic_chart no longer exposes divisions input switch; d9/d10/divisions are omit_views
    assert "divisions" not in by_name["vedic_chart"]["input"].get("optional", "")
    assert {"d9", "d10", "divisions"} <= set(by_name["vedic_chart"]["evidence_views"])
    assert (
        "scopes:list(decadal|minor_limit|yearly|monthly|daily|hourly)"
        in by_name["ziwei_timing"]["input"]["optional"]
    )
    assert (
        "techniques:list(firdaria|profection|solar_return|lunar_return|transit|given_year|secondary_progression|tertiary_progression|solar_arc|primary_directions|primary_direction_chart|decennials|zodiacal_releasing)"
        in by_name["western_timing"]["input"]["optional"]
    )

    # Hole #1: Typed/defaulted shared_profiles + divergence safety (zero phantom fields)
    single_brief_env = fatebridge.discover(tool="bazi_birth_chart", detail="brief")
    assert single_brief_env == fatebridge.discover(
        tools=["bazi_birth_chart"], detail="brief"
    )
    assert list(single_brief_env["shared_profiles"]) == [
        "birth_clock",
        "bazi_clock",
        "analysis_date",
    ]
    assert (
        "birth_year:int(1900..2100)"
        in single_brief_env["tools"][0]["input"]["optional"]
    )
    bazi_opt = str(single_brief_env["tools"][0]["input"].get("optional", ""))
    assert "gender(male|female|unknown)=unknown" in bazi_opt
    assert "use_true_solar_time:bool=true" in bazi_opt
    assert (
        "zi_hour_policy(day_rollover_at_23|"
        in single_brief_env["shared_profiles"]["bazi_clock"]
    )
    assert "=day_rollover_at_23" in single_brief_env["shared_profiles"]["bazi_clock"]

    # Divergence safety: astrology_chart has use_true_solar_time=False and 10-value house_system=None
    astro_opt = str(by_name["astrology_chart"]["input"].get("optional", ""))
    assert "use_true_solar_time:bool=false" in astro_opt
    assert "house_system(whole_sign|" in astro_opt
    assert "zodiac_type(tropical|sidereal)" in astro_opt
    # western_event_chart exposes house_system + event_kind
    event_opt = str(by_name["western_event_chart"]["input"].get("optional", ""))
    assert "house_system(" in event_opt
    # fengshui_flying_stars has analysis_timezone=Asia/Shanghai (does not emit misleading location profile)
    fs_ann = by_name["fengshui_flying_stars"]
    assert "location" not in fs_ann["input"].get("input_profiles", [])
    assert "analysis_timezone:str=Asia/Shanghai" in str(
        fs_ann["input"].get("optional", "")
    )

    # Hole #3: Nested input_models (single-tool) & shared_input_models (multi-tool)
    assert "qimen_options:QimenOptions" in str(
        by_name["qimen"]["input"].get("optional", "")
    )
    assert "QimenOptions" in by_name["qimen"]["input_models"]
    assert (
        "layout(direct|fei)=direct" in by_name["qimen"]["input_models"]["QimenOptions"]
    )
    assert "House" in by_name["fengshui_assess"]["input_models"]
    assert "FixedLingzhengRequest" in by_name["fengshui_flying_stars"]["input_models"]
    assert "LingzhengObservation" in by_name["fengshui_flying_stars"]["input_models"]
    assert "SoundGroups" in by_name["meihua"]["input_models"]
    assert (
        "LiuyaoLineRequest" in by_name["liuyao"]["input_models"]
        and "value*:int(0..1)" in by_name["liuyao"]["input_models"]["LiuyaoLineRequest"]
    )
    liuyao_full = fatebridge.discover(tool="liuyao", detail="full")["tools"][0]
    line_schema = liuyao_full["input_schema"]["$defs"]["LiuyaoLineRequest"][
        "properties"
    ]["value"]
    assert (line_schema["minimum"], line_schema["maximum"]) == (0, 1)
    liuyao_bad = fatebridge.run(
        "liuyao",
        {
            "lines": [
                {"value": 2},
                {"value": 1},
                {"value": 0},
                {"value": 1},
                {"value": 0},
                {"value": 1},
            ]
        },
    )
    assert liuyao_bad["error_code"] == "validation_error"
    # Divergent numeric bounds on a shared profile field are never folded under shared_profiles.
    bazi_birth_brief = by_name["bazi_birth_chart"]
    assert "birth_year:int(1900..2100)" in bazi_birth_brief["input"]["optional"]

    assert "shared_input_models" not in fatebridge.discover(tool="qimen")
    qimen_single = fatebridge.discover(tool="qimen")["tools"][0]
    assert "QimenOptions" in qimen_single["input_models"]
    fs_brief = fatebridge.discover(family="fengshui", detail="brief")
    assert "shared_input_models" in fs_brief
    assert "House" in fs_brief["shared_input_models"]
    assert all("input_models" not in row for row in fs_brief["tools"])

    # Default-omitted fields (fname*) reveal real structural skeletons and shared ones hoist into shared_output_shapes
    timing_brief = fatebridge.discover(intent="timing", detail="brief")
    timing_shapes = timing_brief.get("shared_output_shapes", {})
    bazi_timing_rec = next(
        row for row in timing_brief["tools"] if row["tool"] == "bazi_timing"
    )
    ia_raw = bazi_timing_rec["output_shape"]["interaction_analysis*"]
    ia_resolved = timing_shapes.get(ia_raw, ia_raw)
    for key in ("nodes", "relations", "ten_god_context"):
        assert key in ia_resolved, ia_resolved

    wt_rec = next(
        row for row in timing_brief["tools"] if row["tool"] == "western_timing"
    )
    dir_raw = wt_rec["output_shape"]["directions*"]
    dir_resolved = timing_shapes.get(dir_raw, dir_raw)
    for key in (
        "given_year",
        "primary_directions",
        "primary_direction_chart",
        "secondary_progression",
        "solar_arc",
    ):
        assert key in dir_resolved, dir_resolved

    cal_raw = bazi_timing_rec["output_shape"]["calendar_context*"]
    assert cal_raw.startswith("#s") and cal_raw in timing_shapes
    assert "solar_datetime" in timing_shapes[cal_raw]

    # Multi-tool brief losslessly factors repeated top-level (#sN) and nested (#mN) output_shape blocks.
    western_brief = fatebridge.discover(tradition="western", detail="brief")
    assert _compact_bytes(western_brief) <= 110_000
    shared_shapes = western_brief.get("shared_output_shapes")
    assert isinstance(shared_shapes, dict) and shared_shapes

    ref_re = re.compile(r"#(?:s|m)\d+\b")

    def _expand_shape(val: str) -> str:
        while True:
            nxt = ref_re.sub(lambda m: shared_shapes.get(m.group(0), m.group(0)), val)
            if nxt == val:
                return nxt
            val = nxt

    for rec in western_brief["tools"]:
        resolved = {k: _expand_shape(v) for k, v in rec["output_shape"].items()}
        assert resolved == by_name[rec["tool"]]["output_shape"], rec["tool"]

    # Single-tool discovery also factors repeated internal sub-schemas losslessly
    rel_brief = fatebridge.discover(tool="relationship_chart", detail="brief")
    rel_shared = rel_brief.get("shared_output_shapes") or {}
    assert rel_shared
    assert _compact_bytes(rel_brief) < 25_000

    def _expand_single(val: str) -> str:
        while True:
            nxt = ref_re.sub(lambda m: rel_shared.get(m.group(0), m.group(0)), val)
            if nxt == val:
                return nxt
            val = nxt

    assert {
        k: _expand_single(v) for k, v in rel_brief["tools"][0]["output_shape"].items()
    } == by_name["relationship_chart"]["output_shape"]

    # Discovery recall & precision for return, profection, and synastry queries
    sr_names = {r["tool"] for r in fatebridge.discover(q="solar_return")["tools"]}
    assert "western_return" in sr_names
    pr_names = {r["tool"] for r in fatebridge.discover(q="profections")["tools"]}
    assert "hellenistic_timing" in pr_names
    syn_names = {r["tool"] for r in fatebridge.discover(q="synastry")["tools"]}
    assert "relationship_chart" in syn_names
    assert "psychometrics_compare" not in syn_names


def _unwrap_request_annotation(annotation: object) -> object:
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    if get_origin(annotation) in (UnionType, get_origin(int | None)):
        non_none = [arg for arg in get_args(annotation) if arg is not type(None)]
        if len(non_none) == 1:
            return _unwrap_request_annotation(non_none[0])
    return annotation


def test_zero_dead_single_literal_switches_and_zero_brief_blind_spots_across_all_tools() -> (
    None
):
    from pydantic import BaseModel

    from fatebridge.utils.typing_utils import non_none_branches

    def _check_model_recursively(
        model: type[BaseModel],
        path: str,
        seen: set[type[BaseModel]],
        *,
        allowed_discriminator: str | None = None,
    ) -> None:
        if model in seen:
            return
        seen.add(model)
        for fname, field_info in model.model_fields.items():
            fpath = f"{path}.{fname}"
            ge_val: object = None
            le_val: object = None
            field_discriminator = getattr(field_info, "discriminator", None)
            for meta in field_info.metadata:
                if hasattr(meta, "ge"):
                    ge_val = getattr(meta, "ge")
                if hasattr(meta, "le"):
                    le_val = getattr(meta, "le")
                if field_discriminator is None and hasattr(meta, "discriminator"):
                    field_discriminator = getattr(meta, "discriminator")
            if field_discriminator is None:
                ann_queue = [field_info.annotation]
                while ann_queue and field_discriminator is None:
                    ann_item = ann_queue.pop(0)
                    if get_origin(ann_item) is Annotated:
                        for meta in get_args(ann_item)[1:]:
                            if isinstance(getattr(meta, "discriminator", None), str):
                                field_discriminator = getattr(meta, "discriminator")
                                break
                        ann_queue.append(get_args(ann_item)[0])
                    elif get_origin(ann_item) in (
                        Union,
                        UnionType,
                        get_origin(int | None),
                    ):
                        ann_queue.extend(
                            arg for arg in get_args(ann_item) if arg is not type(None)
                        )
            assert not (
                ge_val is not None and le_val is not None and ge_val == le_val
            ), f"{fpath} is a constant numeric field (ge == le == {ge_val!r})"

            for branch in non_none_branches(field_info.annotation):
                branch_discriminator = field_discriminator
                if branch_discriminator is None and get_origin(branch) is Annotated:
                    for meta in get_args(branch)[1:]:
                        if hasattr(meta, "discriminator") and isinstance(
                            getattr(meta, "discriminator"), str
                        ):
                            branch_discriminator = getattr(meta, "discriminator")
                            break
                base = _unwrap_request_annotation(branch)
                if not (
                    fname == allowed_discriminator
                    and get_origin(base) is Literal
                    and len(get_args(base)) == 1
                ):
                    assert not (
                        get_origin(base) is Literal and len(get_args(base)) == 1
                    ), f"{fpath} is a dead single-value Literal switch"
                if isinstance(base, type) and issubclass(base, BaseModel):
                    _check_model_recursively(
                        base,
                        fpath,
                        seen,
                        allowed_discriminator=(
                            branch_discriminator
                            if isinstance(branch_discriminator, str)
                            else None
                        ),
                    )
                else:
                    for arg in get_args(base):
                        for sub in non_none_branches(arg):
                            if isinstance(sub, type) and issubclass(sub, BaseModel):
                                _check_model_recursively(
                                    sub,
                                    fpath,
                                    seen,
                                    allowed_discriminator=(
                                        branch_discriminator
                                        if isinstance(branch_discriminator, str)
                                        else None
                                    ),
                                )

    for spec in all_catalog():
        _check_model_recursively(spec.request_model, spec.name, set())

        brief_env = fatebridge.discover(tool=spec.name)
        assert brief_env["detail"] == "brief"
        assert brief_env["matched_count"] == 1
        brief = brief_env["tools"][0]
        input_blob = json.dumps(brief.get("input", {}), ensure_ascii=False)
        models_blob = json.dumps(brief.get("input_models", {}), ensure_ascii=False)
        shape_blob = json.dumps(brief.get("output_shape", {}), ensure_ascii=False)
        assert not re.search(
            r"obj\(\d+\)|list\[obj\]", input_blob + models_blob
        ), f"{spec.name} brief still exposes opaque obj placeholder"
        assert not re.search(
            r":enum\(\d+\)|:list\[enum\(\d+\)\]", input_blob + models_blob
        ), f"{spec.name} brief failed to inline all enum items"
        assert not re.search(
            r",\s*\+\d+\}", shape_blob
        ), f"{spec.name} brief output_shape still has +N truncated keys"


def test_batch_discovery_parity_across_all_four_surfaces(
    rest: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    py_batch = fatebridge.discover(tool="batch")
    rest_resp = rest.get("/api/tools", params={"tool": "batch"})
    assert rest_resp.status_code == 200
    rest_batch = rest_resp.json()

    async def _mcp_batch() -> dict[str, object]:
        async with Client(cached_mcp_app()) as client:
            res = await client.call_tool("discover_tools", {"tool": "batch"})
            assert not res.is_error
            assert res.structured_content is not None
            return res.structured_content

    mcp_batch = asyncio.run(_mcp_batch())
    assert cli_run(["discover", "batch"]) == 0
    cli_batch = json.loads(capsys.readouterr().out)

    assert py_batch["matched_count"] == 1
    assert py_batch["detail"] == "brief"
    batch_rec = py_batch["tools"][0]
    assert batch_rec["tool"] == "batch"
    assert batch_rec["surfaces"] == {
        "cli": "fatebridge batch",
        "rest": "/api/batch",
        "mcp": "run_batch",
        "python": "fatebridge.batch",
    }
    assert "calls:list[BatchCall]" in batch_rec["input"]["required"]
    assert "subjects:dict[str,SubjectProfile]={}" in batch_rec["input"]["optional"]
    assert {"BatchCall", "SubjectProfile", "AnalysisContext"} <= set(
        batch_rec["input_models"]
    )
    assert {
        "status",
        "as_of",
        "succeeded",
        "failed",
        "results",
        "shared",
    } <= set(batch_rec["output_shape"])
    assert py_batch == rest_batch == mcp_batch == cli_batch


def test_brief_zero_phantom_fields_and_surfaces_cross_field_constraints() -> None:
    """Every field advertised in brief (including shared_profiles) exists on request_model, and constraints appear."""

    def _parse_sig_names(sig_str: str) -> list[str]:
        if not sig_str or sig_str == "none":
            return []
        names: list[str] = []
        depth = 0
        buf: list[str] = []
        for ch in sig_str:
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth = max(0, depth - 1)
            if ch == "," and depth == 0:
                part = "".join(buf).strip()
                if part:
                    names.append(re.split(r"[:(=]", part, maxsplit=1)[0].strip())
                buf = []
            else:
                buf.append(ch)
        part = "".join(buf).strip()
        if part:
            names.append(re.split(r"[:(=]", part, maxsplit=1)[0].strip())
        return names

    for spec in all_catalog():
        brief_env = fatebridge.discover(tool=spec.name, detail="brief")
        brief = brief_env["tools"][0]
        allowed = set(spec.request_model.model_fields)
        input_sig = brief["input"]
        advertised = set(_parse_sig_names(str(input_sig.get("required", "")))) | set(
            _parse_sig_names(str(input_sig.get("optional", "")))
        )
        profiles = brief_env.get("shared_profiles", {})
        for pname in input_sig.get("input_profiles", []):
            pstr = str(profiles[pname])
            if pname == "pair_birth_clock":
                body = pstr.split(" + ", 1)[1]
                for fname in _parse_sig_names(body):
                    for prefix in spec.batch_policy.pair_prefixes:
                        advertised.add(f"{prefix}{fname}")
            else:
                advertised.update(_parse_sig_names(pstr))
        phantom = sorted(advertised - allowed)
        assert not phantom, f"{spec.name} advertised phantom fields: {phantom}"

    ipip_brief = fatebridge.discover(tool="ipip_big_five", detail="brief")["tools"][0]
    assert ipip_brief["input"]["constraints"]
    minggua_brief = fatebridge.discover(tool="fengshui_minggua", detail="brief")[
        "tools"
    ][0]
    assert minggua_brief["input"]["constraints"]


@pytest.mark.parametrize(
    ("query", "expected_tools"),
    [
        ("择日", {"western_event_chart", "qimen", "suzhan"}),
        ("风水", {"fengshui_assess", "fengshui_directions", "fengshui_minggua"}),
        ("心理", {"ipip_big_five", "jungian_type", "enneagram", "romantic_competence"}),
        ("占卜", {"liuyao", "meihua", "qimen", "western_event_chart"}),
        ("印占", {"vedic_chart", "vimshottari_dasha"}),
        ("达莎", {"vedic_chart", "vimshottari_dasha"}),
        ("西占", {"astrology_chart", "western_timing", "relationship_chart"}),
        ("八字", {"bazi_birth_chart", "bazi_timing"}),
        ("紫微", {"ziwei_birth_chart", "ziwei_timing"}),
        (
            "命盘",
            {"bazi_birth_chart", "ziwei_birth_chart", "astrology_chart", "vedic_chart"},
        ),
        (
            "合盘",
            {"bazi_compatibility", "relationship_chart", "sukuyo_compatibility"},
        ),
        (
            "推运",
            {"bazi_timing", "ziwei_timing", "western_timing", "vimshottari_dasha"},
        ),
        ("八字 排盘", {"bazi_birth_chart"}),
    ],
)
def test_semantic_topic_discovery_recall_across_traditions(
    query: str, expected_tools: set[str]
) -> None:
    """Technical/tradition/intent aliases recall all matching capabilities without business-topic bias."""
    res = fatebridge.discover(q=query)
    matched = {row["tool"] for row in res["tools"]}
    assert expected_tools <= matched, (query, expected_tools - matched)


@pytest.mark.parametrize(
    "query",
    [
        "我该换工作吗",
        "今年适合换工作吗",
        "明天适合结婚吗",
        "今年适合去北京工作吗",
        "我今年适合移居海外吗",
    ],
)
def test_discovery_does_not_rank_tools_for_natural_life_questions(query: str) -> None:
    """Free-form user life questions must not trigger hardcoded business-topic or substring tool ranking."""
    res = fatebridge.discover(q=query)
    assert res["matched_count"] == 0
    assert res["tools"] == []


def test_neutral_astrology_synonyms_unknown_time_filter_and_lossless_brief_details() -> (
    None
):
    """Generic astrology terms rank all 3 traditions equally, unknown-time enforces birth_date_only, and brief/contracts are lossless."""
    # 1. Generic "星盘" / "占星" recall western, vedic, and guolao without mid-word fengshui false positives
    for generic_q in ("星盘", "占星"):
        hits = {
            row["tool"]: row["tradition"]
            for row in fatebridge.discover(q=generic_q)["tools"]
        }
        assert {"western", "vedic", "guolao"} == set(hits.values()), (generic_q, hits)
        assert "fengshui_monthly_stars" not in hits

    assert {row["tradition"] for row in fatebridge.discover(q="西占")["tools"]} == {
        "western"
    }

    # 2. Unknown birth time phrases (spaced and unspaced) enforce hard birth_date_only filter
    for unk_q in ("no birth time", "八字 不知时辰", "八字不知时辰"):
        res = fatebridge.discover(q=unk_q)
        matched = {row["tool"] for row in res["tools"]}
        assert "bazi_birth_chart" in matched, unk_q
        assert "bazi_timing" in matched, unk_q
        assert "solar_term_timeline" not in matched, unk_q
        assert all(
            "birth_date_only" in row["input_modes"] for row in res["tools"]
        ), unk_q

    with pytest.raises(ParameterError) as err:
        fatebridge.discover(tool="solar_term_timeline", q="八字不知时辰")
    assert err.value.status_code == 404
    assert err.value.issues[0]["code"] == "filtered_out"

    # 3. Lossless brief container types, numeric bounds, defaults, and recursive output shapes
    liuyao_opt = fatebridge.discover(tool="liuyao")["tools"][0]["input"]["optional"]
    assert "lines:list[LiuyaoLineRequest]=[]" in liuyao_opt
    assert "coins:list[int(6..9)]" in liuyao_opt

    qimen_opt = fatebridge.discover(tool="qimen")["tools"][0]["input"]["optional"]
    assert "qimen_options:QimenOptions={}" in qimen_opt

    ipip_opt = fatebridge.discover(tool="ipip_big_five")["tools"][0]["input"][
        "optional"
    ]
    assert "responses:dict[str,int(1..5)|null]" in ipip_opt
    assert "ratings:list[int(1..5)|null]" in ipip_opt

    num_res = fatebridge.discover(tool="numerology")
    num_shared = num_res.get("shared_output_shapes") or {}
    num_shape = num_res["tools"][0]["output_shape"]

    def _expand_num(val: str) -> str:
        ref_pat = re.compile(r"#(?:s|m)\d+\b")
        while True:
            nxt = ref_pat.sub(lambda m: num_shared.get(m.group(0), m.group(0)), val)
            if nxt == val:
                return nxt
            val = nxt

    assert "innate_digit_counts: {digit_1" in _expand_num(num_shape["natal_grid"])
    assert "codes: {i_code" in _expand_num(num_shape["life_code_triangle"])

    # CanpingRow.segments self-recursion hits cycle guard cleanly
    canping_shape = fatebridge.discover(tool="canping")["tools"][0]["output_shape"]
    assert "benming" in canping_shape

    # 4. Ghost contract cleanup verification
    from fatebridge.core.contracts import canping as canping_contracts
    from fatebridge.core.contracts import guolao as guolao_contracts
    from fatebridge.core.contracts import heluo as heluo_contracts
    from fatebridge.core.contracts import meihua as meihua_contracts
    from fatebridge.core.contracts import qimen as qimen_contracts
    from fatebridge.core.contracts import taiyi as taiyi_contracts
    from fatebridge.core.contracts import western_lifespan as wl_contracts
    from fatebridge.core.contracts import western_timing as wt_contracts
    from fatebridge.core.fengshui import models as fs_models

    assert not hasattr(qimen_contracts, "QimenOptions")
    for field in ("options_applied", "reference"):
        assert field not in qimen_contracts.QimenOutput.model_fields

    for field in (
        "elemental_guan_assessment",
        "victory_matrix_assessment",
        "count_source_assessment",
        "count_assessment",
        "opposition_assessment",
        "enclosure_assessment",
        "day_source_comparisons",
        "big_pattern",
        "small_pattern",
    ):
        assert field not in taiyi_contracts.TaiyiOutput.model_fields

    for field in (
        "moira_rule_evaluation",
        "moira_source_provider",
        "purple_model_audit",
    ):
        assert field not in guolao_contracts.GuolaoChartOutput.model_fields

    assert "source_url" not in meihua_contracts.MeihuaCastOutput.model_fields
    assert "calendar_context" not in canping_contracts.CanpingOutput.model_fields
    assert "calendar_context" not in heluo_contracts.HeluoOutput.model_fields
    assert "summary" not in fs_models.BaseFengshuiOutput.model_fields
    for field in ("muntha", "lord_of_year", "lord_of_year_label"):
        assert field not in wt_contracts.LunarReturnOutput.model_fields
        assert field in wt_contracts.SolarReturnOutput.model_fields
    assert "calculation_basis" in wl_contracts.HarmonicChartOutput.model_fields


def test_discovery_search_precision_constraints_and_brief_budgets() -> None:
    """Verify query precision/recall, honest input constraints, and bounded brief shapes."""
    syn = fatebridge.discover(q="synastry")
    assert [row["tool"] for row in syn["tools"]] == ["relationship_chart"]

    bz = fatebridge.discover(q="八字排盘")
    assert bz["tools"][0]["tool"] == "bazi_birth_chart"

    iching = fatebridge.discover(q="i ching")
    assert iching["matched_count"] > 0
    assert {row["tradition"] for row in iching["tools"]} == {"yijing"}
    assert {"liuyao", "meihua", "gua_lookup"} <= {
        row["tool"] for row in iching["tools"]
    }

    rect = fatebridge.discover(q="生时校正")
    assert [row["tool"] for row in rect["tools"]] == ["birth_time_rectification"]

    assert {"almanac_window", "date_window_search"} <= {
        row["tool"] for row in fatebridge.discover(q="吉日")["tools"]
    }
    assert "date_window_search" in {
        row["tool"] for row in fatebridge.discover(q="水逆")["tools"]
    }
    assert {"lunar_calendar_time", "date_window_search"} <= {
        row["tool"] for row in fatebridge.discover(q="月相")["tools"]
    }
    assert "astrology_chart" in {
        row["tool"] for row in fatebridge.discover(q="fixed stars")["tools"]
    }
    date_res = fatebridge.discover(q="date")
    assert date_res["matched_count"] <= 4
    assert {"almanac_window", "date_window_search"} <= {
        row["tool"] for row in date_res["tools"]
    }

    for win_tool in ("bazi_birth_chart", "bazi_timing", "cross_tradition_timeline"):
        constraints = fatebridge.discover(tool=win_tool, detail="brief")["tools"][0][
            "input"
        ]["constraints"]
        assert any("birth_date" in c for c in constraints), (win_tool, constraints)
        assert any("birth_time_window" in c for c in constraints), (
            win_tool,
            constraints,
        )
        assert all("otherwise birth_hour is required" not in c for c in constraints), (
            win_tool,
            constraints,
        )

    rel_bytes = len(
        json.dumps(
            fatebridge.discover(tool="relationship_chart", detail="brief"),
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )
    # composite_tertiary adds target-clock/progression fields and outputs (8,201 chars).
    assert rel_bytes < 9_000, rel_bytes
    west_bytes = len(
        json.dumps(
            fatebridge.discover(tradition="western", detail="brief"),
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )
    # sky_calendar, tertiary_progression, and composite_tertiary add ~3k chars (70,874 total).
    assert west_bytes < 73_000, west_bytes
