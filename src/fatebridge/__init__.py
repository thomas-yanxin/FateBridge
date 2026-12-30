"""FateBridge — deterministic Chinese metaphysics, divination, and astrology engine.

Lazy Python SDK exports (`discover`, `tools`, `run`, `batch`) load the central
catalog only when called so `import fatebridge` remains near-instant.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Literal, overload

if TYPE_CHECKING:
    from pydantic import BaseModel

    from fatebridge.application.delivery_flags import OutputFormat
    from fatebridge.application.discovery import DiscoveryDetail
    from fatebridge.application.tool_spec import ServiceResult

__version__ = "0.2.0"
__author__ = "thomas-yanxin"

__all__ = ["__version__", "__author__", "discover", "tools", "run", "batch"]


@overload
def discover(
    family: str | None = None,
    intent: str | None = None,
    tradition: str | None = None,
    input_mode: str | None = None,
    q: str | None = None,
    tool: str | None = None,
    tools: list[str] | str | None = None,
    detail: DiscoveryDetail | None = None,
    include_output_schema: bool = False,
    *,
    format: Literal["markdown"] = "markdown",
) -> str: ...


@overload
def discover(
    family: str | None = None,
    intent: str | None = None,
    tradition: str | None = None,
    input_mode: str | None = None,
    q: str | None = None,
    tool: str | None = None,
    tools: list[str] | str | None = None,
    detail: DiscoveryDetail | None = None,
    include_output_schema: bool = False,
    *,
    format: Literal["json"],
) -> ServiceResult: ...


@overload
def discover(
    family: str | None = None,
    intent: str | None = None,
    tradition: str | None = None,
    input_mode: str | None = None,
    q: str | None = None,
    tool: str | None = None,
    tools: list[str] | str | None = None,
    detail: DiscoveryDetail | None = None,
    include_output_schema: bool = False,
    *,
    format: OutputFormat,
) -> str | ServiceResult: ...


def discover(
    family: str | None = None,
    intent: str | None = None,
    tradition: str | None = None,
    input_mode: str | None = None,
    q: str | None = None,
    tool: str | None = None,
    tools: list[str] | str | None = None,
    detail: DiscoveryDetail | None = None,
    include_output_schema: bool = False,
    *,
    format: OutputFormat = "markdown",
) -> str | ServiceResult:
    """Discover tools, counts, input schemas, and field contracts."""
    from fatebridge.application.discovery import discover_specs
    from fatebridge.application.tool_catalog import select_specs_for_discovery

    requested_exact: list[str] = []
    if tool is not None and tools is None:
        if isinstance(tool, str) and tool.strip():
            requested_exact = [tool.strip()]
    elif tools is not None and tool is None:
        if isinstance(tools, str):
            requested_exact = [
                part.strip() for part in tools.split(",") if part.strip()
            ]
        elif isinstance(tools, (list, tuple)):
            requested_exact = [
                item.strip() for item in tools if isinstance(item, str) and item.strip()
            ]
    has_filters = any(
        value is not None for value in (family, intent, tradition, input_mode, q)
    )
    source_specs = select_specs_for_discovery(requested_exact, has_filters=has_filters)

    payload = discover_specs(
        source_specs,
        family=family,
        intent=intent,
        tradition=tradition,
        input_mode=input_mode,
        q=q,
        tool=tool,
        tools=tools,
        detail=detail,
        include_output_schema=include_output_schema,
    )
    if format == "markdown":
        from fatebridge.application.rendering import render_discovery_output

        return render_discovery_output(payload)
    return payload


def tools(
    family: str | None = None,
    *,
    intent: str | None = None,
    tradition: str | None = None,
    input_mode: str | None = None,
) -> list[ServiceResult]:
    """Return tool summary records, optionally filtered by family, intent, tradition, or input_mode."""
    if family is None and intent is None and tradition is None and input_mode is None:
        from fatebridge.application.description import summarize_spec
        from fatebridge.application.tool_catalog import all_catalog

        return [summarize_spec(spec) for spec in all_catalog()]
    manifest = discover(
        family=family,
        intent=intent,
        tradition=tradition,
        input_mode=input_mode,
        format="json",
    )
    tool_rows = manifest.get("tools")
    if isinstance(tool_rows, list):
        return [row for row in tool_rows if isinstance(row, dict)]
    return []


@overload
def run(
    tool: str,
    arguments: Mapping[str, object] | None = None,
    *,
    include: list[str] | None = None,
    fields: list[str] | None = None,
    as_of: str | None = None,
    format: Literal["markdown"] = "markdown",
    **kwargs: object,
) -> str: ...


@overload
def run(
    tool: str,
    arguments: Mapping[str, object] | None = None,
    *,
    include: list[str] | None = None,
    fields: list[str] | None = None,
    as_of: str | None = None,
    format: Literal["json"],
    **kwargs: object,
) -> ServiceResult: ...


@overload
def run(
    tool: str,
    arguments: Mapping[str, object] | None = None,
    *,
    include: list[str] | None = None,
    fields: list[str] | None = None,
    as_of: str | None = None,
    format: OutputFormat,
    **kwargs: object,
) -> str | ServiceResult: ...


def run(
    tool: str,
    arguments: Mapping[str, object] | None = None,
    *,
    include: list[str] | None = None,
    fields: list[str] | None = None,
    as_of: str | None = None,
    format: OutputFormat = "markdown",
    **kwargs: object,
) -> str | ServiceResult:
    """Validate inputs, run a deterministic tool calculation, and render Markdown or JSON."""
    from fatebridge.utils.runtime import ensure_runtime_env_loaded

    ensure_runtime_env_loaded()
    from fatebridge.application.execution import run_tool
    from fatebridge.application.tool_catalog import get_spec, known_tool_names
    from fatebridge.utils.errors import ParameterError, unknown_tool_error

    def _emit_err(err_payload: ServiceResult) -> str | ServiceResult:
        if format == "markdown":
            from fatebridge.application.rendering import render_error_output

            return render_error_output(err_payload)
        return err_payload

    if not isinstance(tool, str) or not tool.strip():
        return _emit_err(
            ParameterError(
                "工具名必须为非空字符串",
                [
                    {
                        "path": "tool",
                        "code": (
                            "string_type"
                            if not isinstance(tool, str)
                            else "string_too_short"
                        ),
                        "message": (
                            "Input should be a valid string"
                            if not isinstance(tool, str)
                            else "String should have at least 1 character"
                        ),
                    }
                ],
            ).as_result()
        )
    spec = get_spec(tool)
    if spec is None:
        return _emit_err(unknown_tool_error(tool, known_tool_names()).as_result())

    if arguments is not None and not isinstance(arguments, Mapping):
        return _emit_err(
            ParameterError(
                "请求参数无效",
                [
                    {
                        "path": "arguments",
                        "code": "dict_type",
                        "message": "Input should be a valid dictionary",
                    }
                ],
            ).as_result()
        )
    merged: dict[str, object] = {
        **({} if arguments is None else arguments),
        **kwargs,
    }
    outcome = run_tool(
        spec,
        merged,
        include=include,
        fields=fields,
        as_of=as_of,
        output_format=format,
    )
    if format == "markdown":
        if outcome.failed:
            return _emit_err(outcome.payload)
        from fatebridge.application.rendering import render_tool_output

        return render_tool_output(
            spec.name,
            outcome.payload,
            include=include,
            fields=fields,
        )
    return outcome.payload


@overload
def batch(
    calls: Sequence[Mapping[str, object] | BaseModel],
    *,
    subjects: Mapping[str, Mapping[str, object] | BaseModel] | None = None,
    context: Mapping[str, object] | BaseModel | None = None,
    defaults: Mapping[str, object] | None = None,
    as_of: str | None = None,
    stop_on_error: bool = False,
    hoist_shared: bool = True,
    format: Literal["markdown"] = "markdown",
) -> str: ...


@overload
def batch(
    calls: Sequence[Mapping[str, object] | BaseModel],
    *,
    subjects: Mapping[str, Mapping[str, object] | BaseModel] | None = None,
    context: Mapping[str, object] | BaseModel | None = None,
    defaults: Mapping[str, object] | None = None,
    as_of: str | None = None,
    stop_on_error: bool = False,
    hoist_shared: bool = True,
    format: Literal["json"],
) -> ServiceResult: ...


@overload
def batch(
    calls: Sequence[Mapping[str, object] | BaseModel],
    *,
    subjects: Mapping[str, Mapping[str, object] | BaseModel] | None = None,
    context: Mapping[str, object] | BaseModel | None = None,
    defaults: Mapping[str, object] | None = None,
    as_of: str | None = None,
    stop_on_error: bool = False,
    hoist_shared: bool = True,
    format: OutputFormat,
) -> str | ServiceResult: ...


def batch(
    calls: Sequence[Mapping[str, object] | BaseModel],
    *,
    subjects: Mapping[str, Mapping[str, object] | BaseModel] | None = None,
    context: Mapping[str, object] | BaseModel | None = None,
    defaults: Mapping[str, object] | None = None,
    as_of: str | None = None,
    stop_on_error: bool = False,
    hoist_shared: bool = True,
    format: OutputFormat = "markdown",
) -> str | ServiceResult:
    """Validate and execute a stateless multi-subject, multi-tool batch calculation."""
    from fatebridge.utils.runtime import ensure_runtime_env_loaded

    ensure_runtime_env_loaded()
    from fatebridge.application.batch import BatchRequest, execute_batch
    from fatebridge.application.execution import run_guarded_operation
    from fatebridge.application.tool_catalog import select_specs_for_batch

    def _run_batch() -> ServiceResult:
        batch_request = BatchRequest.model_validate(
            {
                "subjects": {} if subjects is None else subjects,
                "context": context,
                "defaults": {} if defaults is None else defaults,
                "calls": calls,
                "as_of": as_of,
                "stop_on_error": stop_on_error,
                "hoist_shared": hoist_shared,
                "format": format,
            }
        )
        tool_names = [call.tool for call in batch_request.calls]
        if any(p.birth_calendar == "lunar" for p in batch_request.subjects.values()):
            tool_names = [*tool_names, "lunar_to_solar"]
        batch_specs = select_specs_for_batch(tool_names)
        return execute_batch(
            {spec.name: spec for spec in batch_specs},
            batch_request,
        )

    outcome = run_guarded_operation(
        "batch",
        _run_batch,
        allowed_fields=BatchRequest.model_fields.keys(),
        root_model=BatchRequest,
    )
    if format == "markdown":
        if outcome.failed:
            from fatebridge.application.rendering import render_error_output

            return render_error_output(outcome.payload)
        from fatebridge.application.rendering import render_batch_output

        raw_subjects: Mapping[str, object] | None = (
            {
                str(k): v.model_dump() if hasattr(v, "model_dump") else v
                for k, v in subjects.items()
            }
            if isinstance(subjects, Mapping)
            else None
        )
        raw_context: Mapping[str, object] | None = (
            context.model_dump()
            if context is not None and not isinstance(context, Mapping)
            else context
        )
        return render_batch_output(
            outcome.payload,
            subjects=raw_subjects,
            context=raw_context,
        )
    return outcome.payload
