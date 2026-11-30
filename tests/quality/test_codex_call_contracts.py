"""Guard on-demand call contracts against interface and projection drift."""

import asyncio
import shlex
from pathlib import Path

import pytest
from fastmcp import Client
from jsonschema import ValidationError, validate

from fatebridge import cli
from fatebridge.application.examples import example_input, suggested_fields
from fatebridge.core.schema_cache import model_schema
from fatebridge.services.tool_catalog import all_catalog
from scripts import build_codex_call_contracts as builder
from tests.support.transports import cached_mcp_app, call_calculation


@pytest.fixture(scope="module")
def published_contracts():
    return asyncio.run(builder.call_contracts())


def test_contract_publication_ignores_object_order_but_preserves_constraints(
    published_contracts,
) -> None:
    baseline = builder.render_files(published_contracts)

    def reverse_objects(value):
        if isinstance(value, dict):
            return {
                key: reverse_objects(item)
                for key, item in reversed(list(value.items()))
            }
        else:
            pass
        if isinstance(value, list):
            return [reverse_objects(item) for item in value]
        else:
            pass
        return value

    reordered = reverse_objects(published_contracts)
    assert builder.render_files(reordered) == baseline
    birth_record = next(item for item in reordered if item["tool"] == "bazi_timing")
    birth_record["input"]["properties"]["birth_hour"]["maximum"] = 22
    assert builder.render_files(reordered) != baseline


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["missing", "changed", "obsolete"])
async def test_contract_generation_repairs_drift_and_removes_retired_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    async def contracts():
        return [{"tool": "active", "input": {"type": "object"}}]

    monkeypatch.setattr(builder, "call_contracts", contracts)
    monkeypatch.setattr(builder, "TARGET", tmp_path)
    await builder.main([])
    note = tmp_path / "maintenance.md"
    note.write_text("Keep authored notes")
    active = tmp_path / "active.json"
    retired = tmp_path / "retired.json"
    if change == "missing":
        active.unlink()
    elif change == "changed":
        active.write_text("{}")
    else:
        retired.write_text("{}")
    with pytest.raises(SystemExit, match="active.json|retired.json"):
        await builder.main(["--check"])
    # Checking is read-only; generation repairs the exact publication set.
    assert retired.exists() is (change == "obsolete")
    assert active.exists() is (change != "missing")
    await builder.main([])
    await builder.main(["--check"])
    assert {p.name for p in tmp_path.glob("*.json")} == {"active.json"}
    assert note.read_text() == "Keep authored notes"


def test_published_contract_keeps_required_time_and_solar_flag_constraints(
    published_contracts,
) -> None:
    record = next(
        item for item in published_contracts if item["tool"] == "ziwei_birth_chart"
    )
    spec = next(s for s in all_catalog() if s.name == record["tool"])
    params = example_input(spec)
    validate(params, record["input"])
    for invalid in [
        {k: v for k, v in params.items() if k != "birth_hour"},
        {**params, "birth_hour": 24},
        {**params, "use_true_solar_time": None},
        {**params, "birth_latitude": 39.9},
    ]:
        with pytest.raises(ValidationError):
            validate(invalid, record["input"])
    validate({**params, "use_true_solar_time": False}, record["input"])


@pytest.mark.asyncio
async def test_published_stage_view_retains_actual_period_boundaries(
    published_contracts,
) -> None:
    """An on-demand contract must support career/timing expansion without rediscovery."""
    record = next(
        item for item in published_contracts if item["tool"] == "western_timing"
    )
    spec = next(s for s in all_catalog() if s.name == record["tool"])
    async with Client(cached_mcp_app()) as client:
        result = await call_calculation(
            client,
            record["tool"],
            {
                **example_input(spec),
                "include": ["career"],
            },
        )
        assert not result.is_error
        payload = result.structured_content
        firdaria = payload["time_lords"]["firdaria"]
        for period in (firdaria["current_major"], firdaria["current_sub"]):
            assert period["planet"] and period["start"] < period["end"]
        assert "solar_arc" in payload["directions"]
        assert "primary_directions" in payload["directions"]


@pytest.mark.asyncio
async def test_fengshui_first_views_deliver_core_layers_without_audit_bloat() -> None:
    """A successful calculation delivers layers and coverage without ruleset/trace bloat."""
    async with Client(cached_mcp_app(families="fengshui")) as client:
        for spec in all_catalog():
            if spec.family != "fengshui" or not spec.expose_mcp:
                continue
            else:
                pass
            example = example_input(spec)
            if example is None:
                assert spec.name == "fengshui_monthly_stars"
                # Explicit confirmed-month fixture, independent of any user.
                example = {"effective_solar_year": 2026, "solar_month_number": 1}
            else:
                pass
            result = await call_calculation(
                client,
                spec.name,
                {
                    **example,
                    "fields": suggested_fields(spec),
                },
            )
            assert not result.is_error
            payload = result.structured_content
            assert payload is not None and "result_delivery" not in payload
            assert payload["status"] in {"complete", "partial"}
            assert payload["coverage"]
            for forbidden in ("rulesets", "rule_trace", "source_catalog"):
                assert forbidden not in payload


def _schema_has_field_path(schema: dict, path: str) -> bool:
    defs = schema.get("$defs", {})

    def resolve(node):
        seen = set()
        while isinstance(node, dict):
            if "$ref" in node:
                ref = node["$ref"]
                if not ref.startswith("#/$defs/") or ref in seen:
                    break
                seen.add(ref)
                node = defs.get(ref.removeprefix("#/$defs/"), {})
                continue
            for branch in ("anyOf", "oneOf", "allOf"):
                if branch in node:
                    opts = [
                        o
                        for o in node[branch]
                        if isinstance(o, dict) and o.get("type") != "null"
                    ]
                    obj_opts = [
                        o
                        for o in opts
                        if o.get("type") == "object" or "properties" in o or "$ref" in o
                    ]
                    chosen = obj_opts[0] if obj_opts else (opts[0] if opts else None)
                    if chosen is not None and chosen is not node:
                        node = chosen
                        break
            else:
                break
        return node if isinstance(node, dict) else {}

    node = resolve(schema)
    for part in path.split("."):
        node = resolve(node)
        props = node.get("properties")
        if isinstance(props, dict) and part in props:
            node = resolve(props[part])
            continue
        addl = node.get("additionalProperties")
        if addl is True:
            return True
        if isinstance(addl, dict):
            if addl.get("$ref") == "#/$defs/JsonValue":
                return True
            node = resolve(addl)
            continue
        node_type = node.get("type")
        if (
            node_type == "object"
            or (isinstance(node_type, list) and "object" in node_type)
        ) and "properties" not in node:
            return True
        return False
    return True


def test_published_starter_projection_is_valid_against_output_schemas() -> None:
    parser = cli.build_parser()
    starter_specs = [
        spec for spec in all_catalog() if suggested_fields(spec) is not None
    ]
    for spec in starter_specs:
        example = example_input(spec)
        spec.request_model.model_validate(example)
        command = shlex.split(cli._cli_example(spec, example))[1:]
        parsed = parser.parse_args(command)
        assert parsed._spec.name == spec.name
        schema = model_schema(spec.output_model)
        for field in suggested_fields(spec):
            assert _schema_has_field_path(schema, field), (spec.name, field)
