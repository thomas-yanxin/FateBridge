"""Complete execution must produce business roots; projections may omit them."""

import asyncio
import json
from copy import deepcopy
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client
from fastmcp.client.client import CallToolResult
from pydantic import BaseModel, JsonValue, ValidationError

import fatebridge.api as api
import fatebridge.cli as cli
from fatebridge.application import execution
from fatebridge.application.description import describe_spec
from fatebridge.application.examples import example_input
from fatebridge.application.tool_spec import ServiceResult, ToolSpec
from fatebridge.core.contracts.common import CivilPointEvidence
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.mcp_server import app as mcp_app
from fatebridge.services.tool_catalog import all_catalog
from tests.support.transports import call_calculation


def bazi_overview_spec() -> ToolSpec:
    return next(spec for spec in all_catalog() if spec.name == "bazi_birth_chart")


def test_civil_point_distinguishes_omitted_null_and_complete_facts() -> None:
    """Complete civil evidence requires a stated cap and a non-null coordinate."""
    schema = CivilPointEvidence.model_json_schema(mode="serialization")
    assert "required" not in schema
    properties = schema["properties"]
    assert properties["excluded_before"]["x-fatebridge-full-result"] == "present"
    assert properties["numerator"]["x-fatebridge-full-result"] == "non_null"

    coordinate = {
        "numerator": "1",
        "denominator": "1",
        "unit": "nominal_gregorian_day",
    }
    complete_context = {"full_result": True}
    projected = CivilPointEvidence.model_validate(coordinate)
    assert "excluded_before" not in projected.model_dump(exclude_unset=True)
    with pytest.raises(ValidationError, match="excluded_before"):
        CivilPointEvidence.model_validate(coordinate, context=complete_context)

    complete = {**coordinate, "excluded_before": None}
    accepted = CivilPointEvidence.model_validate(complete, context=complete_context)
    assert accepted.model_dump(exclude_unset=True) == complete
    with pytest.raises(ValidationError, match="numerator"):
        CivilPointEvidence.model_validate(
            {**complete, "numerator": None}, context=complete_context
        )


def test_every_catalog_tool_declares_real_complete_business_roots() -> None:
    for spec in all_catalog():
        assert spec.required_output_fields, spec.name
        assert set(spec.required_output_fields) <= set(spec.output_model.model_fields)
        assert not set(spec.required_output_fields) & {
            "run_metadata",
            "snapshot_text",
            "result_delivery",
        }
        assert describe_spec(spec)["full_result_required_fields"] == list(
            spec.required_output_fields
        )
    by_key = {spec.name: spec for spec in all_catalog()}
    for key in ("bazi_birth_chart", "astrology_chart", "ziwei_birth_chart"):
        spec = by_key[key]
        assert describe_spec(spec)["full_result_required_fields"] == list(
            spec.required_output_fields
        )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"day_master": {"stem": "甲"}},
        {"four_pillars": None, "day_master": None},
        {"error": None},
        {"error": "private missing error envelope"},
        {"error": "private malformed error", "error_code": "", "retryable": False},
        {"error": None, "error_code": "validation_error", "retryable": False},
    ],
)
def test_missing_or_null_business_output_is_correlated_internal_error(
    payload: ServiceResult,
) -> None:
    spec = bazi_overview_spec()
    broken = replace(spec, bind=lambda _: (lambda: payload, (), {}))
    request = spec.request_model.model_validate(example_input(spec))
    with pytest.raises(execution.OutputContractError):
        execution.invoke_validated_service(broken, request)
    result = execution.execute_with_receipt(
        broken,
        request,
        options=ExecutionOptions(),
    )
    assert result["error_code"] == "internal_error"
    assert "run_metadata" not in result
    assert "private" not in json.dumps(result)


def test_error_result_does_not_require_success_business_roots() -> None:
    spec = bazi_overview_spec()
    failure = {
        "error": "synthetic dependency failure",
        "error_code": "dependency_missing",
        "status_code": 503,
        "retryable": False,
    }
    broken = replace(spec, bind=lambda _: (lambda: failure, (), {}))
    result = execution.execute_with_receipt(
        broken, spec.request_model.model_validate(example_input(spec))
    )
    assert result == failure


def test_missing_root_and_legal_projection_across_rest_mcp_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = bazi_overview_spec()
    inputs = example_input(spec)
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    client = TestClient(api.app)

    async def protocol(arguments: dict[str, JsonValue]) -> CallToolResult:
        async with Client(mcp_app) as connection:
            return await call_calculation(
                connection,
                "bazi_birth_chart",
                {**inputs, **arguments},
                raise_on_error=False,
            )

    argv = ["bazi_birth_chart"]
    for name, value in inputs.items():
        argv += ["--" + name.replace("_", "-"), str(value)]

    # The real service still executes and validates before projection. Omitting
    # a primary business root from the wire output remains legitimate.
    projected = {"fields": ["day_master"]}
    http = client.post(spec.rest_path, json=inputs, params=projected)
    native = asyncio.run(protocol(projected))
    assert http.status_code == 200 and not native.is_error
    assert "four_pillars" not in http.json()
    assert "four_pillars" not in native.structured_content
    assert cli.run(argv + ["--fields", "day_master"]) == 0
    assert "four_pillars" not in json.loads(capsys.readouterr().out)

    original = execution.invoke_validated_service

    def corrupt_service(
        current: ToolSpec, request: BaseModel, **kwargs
    ) -> ServiceResult:
        broken = replace(current, bind=lambda _: (lambda: {}, (), {}))
        return original(broken, request, **kwargs)

    monkeypatch.setattr(execution, "invoke_validated_service", corrupt_service)
    http = client.post(spec.rest_path, json=inputs)
    native = asyncio.run(protocol({}))
    assert http.status_code == 500 and native.is_error
    assert cli.run(argv) == 1
    outputs = [
        http.json(),
        native.structured_content,
        json.loads(capsys.readouterr().out),
    ]
    for result in outputs:
        assert result["error_code"] == "internal_error"


def test_execution_skips_heavy_self_validation_by_default_and_runs_when_strict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = bazi_overview_spec()
    request = spec.request_model.model_validate(example_input(spec))
    validator_calls = 0

    def spy_validator(
        _spec: ToolSpec,
        _result: ServiceResult,
        _request: BaseModel | None,
        _validated: BaseModel | None,
    ) -> None:
        nonlocal validator_calls
        validator_calls += 1

    called_models = 0
    original_validate = spec.output_model.model_validate

    def spy_model_validate(
        result: ServiceResult, *, context: dict[str, bool]
    ) -> BaseModel:
        nonlocal called_models
        called_models += 1
        return original_validate(result, context=context)

    monkeypatch.setattr(spec.output_model, "model_validate", spy_model_validate)
    monitored = replace(spec, output_validators=(spy_validator,))

    monkeypatch.delenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", raising=False)
    execution.invoke_validated_service(monitored, request)
    assert called_models == 0 and validator_calls == 0
    for bad_payload in ({}, {"four_pillars": None}, {"four_pillars": {}}):
        broken = replace(monitored, bind=lambda _, b=bad_payload: (lambda: b, (), {}))
        with pytest.raises(execution.OutputContractError):
            execution.invoke_validated_service(broken, request)

    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    execution.invoke_validated_service(monitored, request)
    assert called_models == 1 and validator_calls == 1


def test_public_boundary_preserves_facts_and_does_not_mutate_internal_evidence() -> (
    None
):
    from copy import deepcopy

    from fatebridge.application.projection import project_fields
    from fatebridge.core.public_output import public_payload
    from fatebridge.utils.errors import ParameterError

    internal = {
        "source": {
            "title": "原典",
            "author": "作者",
            "url": "https://example.org/source",
            "page": 7,
            "version": "1.0",
            "source_sha256": "a" * 64,
        },
        "facts": [
            {"value": -0.0, "source_fingerprint": "internal"},
            {"status": "partial", "unknown": None, "input_hash": "internal"},
        ],
        "numbers": [0, False, 1.2345678901234567],
        "digest": "internal",
        "run_metadata": {"run_id": "current-run", "environment_sha256": "b" * 64},
    }
    before = deepcopy(internal)
    actual = public_payload(internal)
    assert actual == {
        "source": {
            "title": "原典",
            "author": "作者",
            "url": "https://example.org/source",
            "page": 7,
            "version": "1.0",
        },
        "facts": [{"value": -0.0}, {"status": "partial", "unknown": None}],
        "numbers": [0, False, 1.2345678901234567],
        "run_metadata": {"run_id": "current-run"},
    }
    assert internal == before
    assert str(actual["facts"][0]["value"]) == "-0.0"
    with pytest.raises(ParameterError):
        project_fields(actual, ["source.source_sha256"])


def test_output_schema_hides_internal_fields_without_weakening_internal_validation() -> (
    None
):
    from pydantic import Field

    from fatebridge.core.contracts.base import PartialOutput

    class Source(PartialOutput):
        filename: str
        sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    class Output(PartialOutput):
        sources: list[Source]

    schema = Output.model_json_schema()
    source = schema["$defs"]["Source"]
    assert set(source["properties"]) == {"filename"}
    assert source["required"] == ["filename"]
    assert Source.model_fields["sha256"].is_required()
    with pytest.raises(ValueError):
        Output.model_validate(
            {"sources": [{"filename": "source.pdf", "sha256": "bad"}]}
        )


@pytest.mark.parametrize(
    "key,body",
    [
        ("qimen", {"qimen": {}}),
        ("taiyi", {"taiyi": {}}),
        ("ziwei_birth_chart", {"ziwei_birth": {}}),
        ("astrology_chart", {"planets": [], "chart_profile": {}}),
        (
            "bazi_compatibility",
            {
                "natal_contexts": {},
                "cross_chart_relations": {},
                "directional_ten_gods": {},
            },
        ),
    ],
)
def test_empty_root_counterexamples_are_internal_errors(key: str, body) -> None:
    spec = next(item for item in all_catalog() if item.name == key)
    request = spec.request_model.model_validate(example_input(spec))
    broken = replace(spec, bind=lambda _: (lambda: body, (), {}))
    result = execution.execute_with_receipt(broken, request)
    assert result["error_code"] == "internal_error"
    assert "run_metadata" not in result
    # An explicitly projected object may omit facts; it is not a full execution.
    spec.output_model.model_validate({})


@pytest.mark.parametrize(
    "key,root,identity",
    [
        ("qimen", None, "palaces"),
        ("ziwei_birth_chart", None, "palaces"),
        ("astrology_chart", None, "planets"),
    ],
)
def test_complete_collections_require_distinct_members_without_restricting_projection(
    key: str, root: str | None, identity: str
) -> None:
    spec = next(item for item in all_catalog() if item.name == key)
    request = spec.request_model.model_validate(example_input(spec))
    result = execution.invoke_validated_service(spec, request)
    damaged = deepcopy(result)
    owner = damaged[root] if root else damaged
    owner[identity][-1] = deepcopy(owner[identity][0])
    with pytest.raises(execution.OutputContractError):
        execution.validate_output(spec, damaged)
    projected = {identity: [{}]} if root is None else {root: {identity: [{}]}}
    # Projection keeps the original array length. Object fields may disappear.
    count = len(owner[identity])
    (projected[root] if root else projected)[identity] = [{} for _ in range(count)]
    spec.output_model.model_validate(projected)


def test_complete_nested_fact_rules_are_published_and_fingerprinted() -> None:
    from fatebridge.core.schema_cache import model_schema

    qimen_spec = next(item for item in all_catalog() if item.name == "qimen")
    schema = model_schema(qimen_spec.output_model)
    field = schema["properties"]["palaces"]
    assert field["x-fatebridge-full-result"] == "non_null"
    assert field["x-fatebridge-full-result-unique-by"] == "index"
    assert field["type"] == ["array", "null"]
    assert field["minItems"] == field["maxItems"] == 9


@pytest.mark.parametrize("spec", all_catalog(), ids=lambda spec: spec.name)
def test_no_catalog_tool_accepts_empty_objects_for_all_required_business_roots(
    spec,
) -> None:
    body = {field: {} for field in spec.required_output_fields}
    with pytest.raises(execution.OutputContractError):
        execution.validate_output(spec, body)


def test_output_contract_top_level_fields_are_live_in_production_code() -> None:
    """Every declared top-level field on every output_model must be referenced in non-contract source."""
    from pathlib import Path

    src_root = Path(__file__).resolve().parents[2] / "src" / "fatebridge"
    production_texts = [
        path.read_text(encoding="utf-8")
        for path in src_root.rglob("*.py")
        if "core/contracts" not in path.as_posix()
        and "core/fengshui/models.py" not in path.as_posix()
    ]
    ghosts: list[tuple[str, str, str]] = []
    seen_models: set[type[BaseModel]] = set()
    for spec in all_catalog():
        model = spec.output_model
        if model in seen_models:
            continue
        seen_models.add(model)
        for field_name in model.model_fields:
            if field_name == "run_metadata":
                continue
            if not any(field_name in text for text in production_texts):
                ghosts.append((spec.name, model.__name__, field_name))
    assert not ghosts, f"Zero-production ghost contract fields detected: {ghosts}"


def test_strict_validation_rejects_undeclared_root_keys_and_allows_integrity_fields() -> (
    None
):
    """Strict output validation catches undeclared root keys while allowing integrity fields."""
    spec = bazi_overview_spec()
    request = spec.request_model.model_validate(example_input(spec))
    valid = execution.invoke_validated_service(spec, request)

    with pytest.raises(execution.OutputContractError):
        execution.validate_output(
            spec,
            {**valid, "unexpected_typo_key": 1},
            strict=True,
        )

    execution.validate_output(
        spec,
        {**valid, "source_sha256": "a" * 64},
        strict=True,
    )
