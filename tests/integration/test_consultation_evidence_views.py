"""Task-level evidence: published views must retain the method users requested."""

import json
import shlex

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

from fatebridge import cli
from fatebridge.api import app
from fatebridge.application.description import describe_input_spec, describe_spec
from fatebridge.application.examples import (
    call_guidance,
    evidence_views,
    example_input,
    suggested_fields,
)
from fatebridge.mcp_server import create_mcp_app
from fatebridge.services.tool_catalog import all_catalog
from tests.support.transports import call_calculation


def spec_for(name):
    return next(s for s in all_catalog() if s.name == name)


@pytest.mark.asyncio
async def test_published_knowledge_query_can_resolve_an_actual_aspect_source() -> None:
    guidance = call_guidance(spec_for("knowledge_read"))
    registry = call_guidance(spec_for("knowledge_catalog"))
    async with Client(create_mcp_app()) as client:
        catalog = await original_payload(
            client,
            await call_calculation(
                client,
                "knowledge_catalog",
                {
                    "domain": "astro",
                    "fields": registry["output_fields"],
                },
            ),
        )
        assert any(
            category["name"] == "aspect"
            for domain in catalog["domains"]
            for category in domain["categories"]
        )
        payload = await original_payload(
            client,
            await call_calculation(
                client,
                "knowledge_read",
                {
                    **guidance["astro_aspect_query"],
                    "fields": [
                        "title",
                        "lines",
                        "source",
                        "citation",
                        "provenance.reference_only",
                    ],
                },
            ),
        )
        assert "相位角：90°" in payload["lines"]
        assert payload["source"] == "fatebridge_rule_references"
        assert "Tetrabiblos I.13" in payload["citation"]
        assert payload["provenance"]["reference_only"] is True


async def original_payload(client, result):
    assert not result.is_error, result
    return result.structured_content


async def call_view(client, name, view=None, **overrides):
    spec = spec_for(name)
    return await call_calculation(
        client,
        spec.name,
        {
            **example_input(spec),
            "as_of": "2026-10-20T12:00:00+08:00",
            "fields": suggested_fields(spec, view=view),
            **overrides,
        },
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode", ["compare", "composite", "influence", "timespace", "marks"]
)
async def test_named_relationship_mode_keeps_its_primary_evidence(mode: str) -> None:
    spec = spec_for("relationship_chart")
    async with Client(create_mcp_app()) as client:
        result = await call_calculation(
            client,
            spec.name,
            {
                **example_input(spec),
                "as_of": "2026-10-20T12:00:00+08:00",
                "relative_mode": mode,
                "include": ["*"],
            },
        )
        payload = await original_payload(client, result)
        assert payload["relationship_profile"]["relative_mode_normalized"] == mode
        if mode == "compare":
            assert payload["synastry_aspects"]
            assert payload["in_to_out_aspects"] and payload["out_to_in_aspects"]
        elif mode == "influence":
            for side in ["inner", "outer"]:
                assert payload[side]["chart_profile"]["reference_frame"]
                assert len(payload[side]["chart"]["planets"]) >= 10
                assert len(payload[side]["chart"]["houses"]) == 12
        elif mode == "marks":
            assert "chart" not in payload
            assert set(payload["marks_charts"]) == {"inner", "outer"}
            assert "primary_chart_role" not in payload["relationship_profile"]
            for side in ["inner", "outer"]:
                personal = payload["marks_charts"][side]
                assert personal["chart_profile"]["chart_type"] == "marks"
                assert len(personal["planets"]) >= 10
                assert len(personal["houses"]) == 12
                assert personal["angles"] and personal["aspects"]
            assert (
                payload["marks_charts"]["inner"]["planets"]
                != payload["marks_charts"]["outer"]["planets"]
            )
        else:
            assert "marks_charts" not in payload
            assert len(payload["chart"]["planets"]) >= 10
            assert payload["chart"]["angles"] and payload["chart"]["aspects"]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["qimen", "liuyao"])
async def test_divination_views_keep_palaces_and_line_cast_facts(name: str) -> None:
    async with Client(create_mcp_app()) as client:
        payload = await original_payload(client, await call_view(client, name))
    if name == "qimen":
        assert len(payload["palaces"]) == 9
        assert payload["zhifu"] and payload["zhishi"]
        assert payload["four_pillars"]["day"]
    else:
        assert len(payload["lines"]) == 6
        assert {"branch", "element", "liuqin", "liushen", "shi_ying"} <= payload[
            "lines"
        ][0].keys()
        assert any(line["shi_ying"] == "世" for line in payload["lines"])
        assert any(line["shi_ying"] == "应" for line in payload["lines"])
        assert payload["hexagram_info"]["shi_line"]
        assert payload["nongli"]


@pytest.mark.asyncio
@pytest.mark.parametrize("view", [None, "career", "lunar_return", "solar_arc"])
async def test_western_timing_views_preserve_time_bounds_and_relevant_positions(
    view: str | None,
) -> None:
    spec = spec_for("western_timing")
    async with Client(create_mcp_app()) as client:
        args = {
            **example_input(spec),
            "as_of": "2026-10-20T12:00:00+08:00",
        }
        if view is not None:
            args["include"] = [view]
        payload = await original_payload(
            client, await call_calculation(client, "western_timing", args)
        )
    firdaria = payload["time_lords"]["firdaria"]
    for name in ["current_major", "current_sub"]:
        assert firdaria[name]["start"] < firdaria[name]["end"]
    assert payload["returns"]["solar_return"]["sun"]["house"]
    assert payload["returns"]["solar_return"]["ascendant"]["sign"]
    transit = payload["transits"]["current_transit"]
    assert isinstance(transit["aspects"], list) and transit["aspects"]
    if view == "career":
        assert "solar_arc" in payload["directions"]
        assert "primary_directions" in payload["directions"]
        assert (
            payload["directions"]["given_year"]["year_start"]
            < payload["directions"]["given_year"]["year_end"]
        )
    elif view == "lunar_return":
        assert "lunar_return" in payload["returns"]
    elif view == "solar_arc":
        assert "solar_arc" in payload["directions"]


@pytest.mark.asyncio
async def test_bazi_starter_and_evidence_views_preserve_structure_and_timing() -> None:
    async with Client(create_mcp_app()) as client:
        overview = await original_payload(
            client, await call_view(client, "bazi_overview")
        )
        timing_starter = await original_payload(
            client, await call_view(client, "bazi_timing")
        )
        timing_spec = spec_for("bazi_timing")
        timing_layers = await original_payload(
            client,
            await call_calculation(
                client,
                timing_spec.name,
                {
                    **example_input(timing_spec),
                    "as_of": "2026-10-20T12:00:00+08:00",
                    "include": ["layer_details"],
                },
            ),
        )
    assert overview["day_master"]["stem"] == "庚"
    assert overview["day_master"]["element"] == "metal"
    assert set(overview["ten_gods"]) == {"year", "month", "day", "hour"}
    assert overview["structure_profile"]["dominant_structure"]["key"] == "qi_sha"

    assert timing_starter["analysis_context"]["analysis_datetime"].startswith(
        "2026-10-12"
    )
    assert timing_starter["dayun"]["current_dayun"] == "甲申"
    assert timing_starter["liunian"]["pillar"] == "丙午"
    assert timing_starter["liuyue"]["pillar"]
    assert timing_starter["liuri"]["pillar"]
    assert timing_starter["liushi"]["pillar"]

    assert timing_layers["dayun"]["hidden_stems"]
    assert timing_layers["dayun"]["natal_relations"]
    assert timing_layers["dayun"]["shensha"]
    omitted_views = timing_layers["run_metadata"].get("omitted_views") or []
    assert "layer_details" not in omitted_views
    assert "interactions" in omitted_views


@pytest.mark.asyncio
@pytest.mark.parametrize("view", ["classical_detail", "fixed_stars", "planetary_hours"])
async def test_natal_deep_views_read_real_branches_without_other_details(
    view: str,
) -> None:
    spec = spec_for("astrology_chart")
    async with Client(create_mcp_app()) as client:
        payload = await original_payload(
            client,
            await call_calculation(
                client,
                spec.name,
                {
                    **example_input(spec),
                    "as_of": "2026-10-20T12:00:00+08:00",
                    "include": [view],
                },
            ),
        )
    assert payload["person_info"] and payload["chart_profile"]
    if view == "classical_detail":
        classical = payload["classical"]
        for name in [
            "sect",
            "planets",
            "dispositors",
            "topic_almutens",
            "lots",
            "syzygy",
            "almuten_figuris",
        ]:
            assert classical[name]
        assert "fixed_stars" not in payload and "planetary_hours" not in payload
        assert "classical_detail" not in (
            payload["run_metadata"].get("omitted_views") or []
        )
    elif view == "fixed_stars":
        assert isinstance(payload["fixed_stars"], list)
        assert payload["planets"] and payload["angles"]
        assert "classical" not in payload
    else:
        assert payload["planetary_hours"]
        assert "fixed_stars" not in payload


@pytest.mark.asyncio
async def test_views_are_discoverable_on_demand_and_aliases_are_not_guessed() -> None:
    async with Client(create_mcp_app()) as client:
        tools = await client.list_tools()
        for name in [
            "relationship_chart",
            "astrology_chart",
            "qimen",
            "liuyao",
            "western_timing",
        ]:
            spec = spec_for(name)
            views = evidence_views(spec)
            assert all(
                json.dumps(views, ensure_ascii=False) not in (tool.description or "")
                for tool in tools
            )
            discovered = await client.call_tool(
                "discover_tools", {"tool": spec.name, "detail": "summary"}
            )
            assert discovered.structured_content["evidence_views"] == (
                json.loads(json.dumps(views))
            )
            assert describe_spec(spec)["evidence_views"] == views
            assert describe_input_spec(spec)["evidence_views"] == views
    with pytest.raises(ValueError, match="Unknown evidence view"):
        suggested_fields(spec_for("qimen"), view="invented")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,view", [("qimen", "hidden_stems"), ("western_timing", "career")]
)
async def test_task_evidence_agrees_across_rest_mcp_and_cli(
    name: str, view: str, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = spec_for(name)
    as_of = "2026-10-20T12:00:00+08:00"
    async with Client(create_mcp_app()) as client:
        result = await call_calculation(
            client,
            spec.name,
            {
                **example_input(spec),
                "as_of": as_of,
                "include": [view],
            },
        )
        mcp = await original_payload(client, result)
    query = [("include", view), ("as_of", as_of)]
    with TestClient(app) as client:
        response = client.post(spec.rest_path, json=example_input(spec), params=query)
    assert response.status_code == 200, response.text
    command = shlex.split(cli._cli_example(spec, example_input(spec)))[1:]
    code = cli.run(
        command
        + [
            "--as-of",
            as_of,
            "--include",
            view,
        ]
    )
    output = json.loads(capsys.readouterr().out)
    assert code == 0, output

    def business(p):
        return {k: v for k, v in p.items() if k != "run_metadata"}

    assert business(mcp) == business(response.json()) == business(output)


@pytest.mark.asyncio
async def test_include_wildcard_keeps_full_result() -> None:
    async with Client(create_mcp_app()) as client:
        result = await call_view(
            client,
            "relationship_chart",
            relative_mode="composite",
            fields=None,
            include=["*"],
        )
        assert "result_delivery" not in result.structured_content
        payload = await original_payload(client, result)
    assert payload["chart"]["planets"]
    assert payload["inner_chart"]["planets"]
    assert payload["in_to_out_midpoint"]
