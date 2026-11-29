"""Progressive catalog discovery shared by REST, CLI and MCP."""

from collections import Counter
from collections.abc import Callable
from functools import partial
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from fatebridge.application.description import (
    describe_brief_spec,
    describe_input_spec,
    describe_spec,
    resolve_spec,
    summarize_spec,
)
from fatebridge.application.examples import batch_example_input
from fatebridge.application.tool_spec import ServiceResult, ToolSpec
from fatebridge.utils.errors import (
    ParameterError,
    unknown_tool_error,
    validation_error_result,
)

ToolSurface = Literal["rest", "mcp", "cli"]
DiscoveryDetail = Literal["brief", "summary", "full"]


class DiscoveryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    family: str | None = None
    q: str | None = None
    tool: str | None = None
    tools: list[str] | None = None
    surface: ToolSurface | None = None
    detail: DiscoveryDetail = "summary"
    include_output_schema: bool = False

    @field_validator("q", mode="before")
    @classmethod
    def _normalize_q(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator("tools", mode="before")
    @classmethod
    def _parse_tools_list(cls, value: object) -> list[str] | None:
        if value is None:
            return None
        if isinstance(value, str):
            parts = [part.strip() for part in value.split(",") if part.strip()]
            if not parts:
                raise PydanticCustomError(
                    "empty_tools", "tools 至少包含一个工具名", {"path": "tools"}
                )
            return parts
        if isinstance(value, (list, tuple)):
            parts = [str(item).strip() for item in value if str(item).strip()]
            if not parts:
                raise PydanticCustomError(
                    "empty_tools", "tools 至少包含一个工具名", {"path": "tools"}
                )
            return parts
        raise ValueError("tools 须为工具名列表或逗号分隔字符串")

    @model_validator(mode="after")
    def _exclusive_tool_and_tools(self) -> "DiscoveryQuery":
        if self.tool is not None and self.tools is not None:
            raise PydanticCustomError(
                "conflicting_tool_filters",
                "tool 与 tools 不能同时指定",
                {"path": "tools"},
            )
        return self


def select_mcp_specs(
    specs: list[ToolSpec],
    *,
    family: str | None = None,
) -> list[ToolSpec]:
    """Select an explicit MCP loading profile without changing domain contracts."""
    return select_specs(specs, family=family, surface="mcp")


def select_specs(
    specs: list[ToolSpec],
    *,
    family: str | None = None,
    q: str | None = None,
    tool: str | None = None,
    tools: list[str] | None = None,
    surface: ToolSurface | None = None,
    allowed_names: set[str] | None = None,
) -> list[ToolSpec]:
    """Filter declarations before materializing any expensive schemas."""
    selected = specs
    if allowed_names is not None:
        selected = [spec for spec in selected if spec.name in allowed_names]
    if family is not None:
        families = [part.strip() for part in family.split(",")]
        known = {spec.family for spec in specs}
        if any(not name or name not in known for name in families):
            raise ParameterError(
                "工具分类无效",
                [
                    {
                        "path": "family",
                        "code": "unknown_family",
                        "constraints": {"allowed": sorted(known)},
                    }
                ],
            )
        selected = [spec for spec in selected if spec.family in families]
    if surface:
        available = {
            "rest": lambda spec: bool(spec.rest_path),
            "mcp": lambda spec: spec.expose_mcp,
            "cli": lambda _spec: True,
        }
        selected = [spec for spec in selected if available[surface](spec)]
    if tool is not None:
        resolved = resolve_spec(selected, tool)
        if resolved is None:
            raise unknown_tool_error(tool, (spec.name for spec in selected))
        selected = [resolved]
    elif tools is not None:
        by_name = {spec.name: spec for spec in selected}
        candidates = sorted(by_name)
        ordered: list[ToolSpec] = []
        seen: set[str] = set()
        for name in tools:
            resolved = by_name.get(name)
            if resolved is None:
                raise unknown_tool_error(name, candidates, path="tools")
            if name not in seen:
                ordered.append(resolved)
                seen.add(name)
        selected = ordered
    if q:
        needle = q.strip().casefold()
        if needle:
            selected = [
                spec
                for spec in selected
                if needle
                in " ".join(
                    (
                        spec.name,
                        spec.summary,
                        spec.operation_label_zh,
                        spec.family,
                    )
                ).casefold()
            ]
    return selected


def discover_specs(
    specs: list[ToolSpec],
    *,
    family: str | None = None,
    q: str | None = None,
    tool: str | None = None,
    tools: list[str] | str | None = None,
    surface: str | None = None,
    detail: str = "summary",
    include_output_schema: bool = False,
    allowed_names: set[str] | None = None,
) -> ServiceResult:
    try:
        query = DiscoveryQuery.model_validate(
            dict(
                family=family,
                q=q,
                tool=tool,
                tools=tools,
                surface=surface,
                detail=detail,
                include_output_schema=include_output_schema,
            )
        )
    except ValidationError as exc:
        failure = validation_error_result(exc, root_model=DiscoveryQuery)
        raise ParameterError(failure["error"], failure["issues"]) from None

    if (
        query.detail in {"full", "brief"}
        and query.tool is None
        and query.tools is None
        and query.family is None
        and query.q is None
    ):
        code = (
            "filter_required_for_full_detail"
            if query.detail == "full"
            else "filter_required_for_brief_detail"
        )
        raise ParameterError(
            f"detail={query.detail} 需配合 tool、tools、family 或 q 过滤，避免全量输出超出上下文预算",
            [
                {
                    "path": "detail",
                    "code": code,
                    "constraints": {"require_one_of": ["tool", "tools", "family", "q"]},
                }
            ],
        )

    pool = (
        [spec for spec in specs if spec.name in allowed_names]
        if allowed_names is not None
        else specs
    )
    selected = select_specs(
        specs,
        **query.model_dump(exclude={"detail", "include_output_schema"}),
        allowed_names=allowed_names,
    )
    describe: Callable[[ToolSpec], ServiceResult]
    if query.detail == "full":
        describe = partial(
            describe_spec, include_output_schema=query.include_output_schema
        )
    elif query.detail == "brief":
        describe = describe_brief_spec
    elif query.tool is not None or query.tools is not None:
        describe = describe_input_spec
    else:
        describe = summarize_spec

    if (
        query.tool is not None
        and query.tools is None
        and query.family is None
        and query.q is None
    ):
        return {
            **describe(selected[0]),
            "detail": query.detail,
        }

    families = dict(sorted(Counter(spec.family for spec in pool).items()))
    counts = {
        "rest": sum(bool(spec.rest_path) for spec in pool),
        "mcp": sum(spec.expose_mcp for spec in pool),
        "total": len(pool),
    }
    if (
        query.detail == "summary"
        and query.tool is None
        and query.tools is None
        and query.family is None
        and query.q is None
    ):
        grouped: dict[str, dict[str, str]] = {}
        for spec in selected:
            grouped.setdefault(spec.family, {})[spec.name] = spec.summary
        return {
            "counts": counts,
            "families": families,
            "matched_count": len(selected),
            "detail": query.detail,
            "catalog": dict(sorted(grouped.items())),
        }

    records = [describe(spec) for spec in selected]
    if query.tools is not None:
        return {
            "matched_count": len(records),
            "detail": query.detail,
            "tools": records,
        }

    return {
        "counts": counts,
        "families": families,
        "matched_count": len(selected),
        "detail": query.detail,
        "tools": records,
    }


def describe_batch_interface() -> ServiceResult:
    """Return the shared self-description contract for batch execution across CLI, REST, and MCP."""
    from fatebridge.application.batch import MAX_BATCH_CALLS, BatchRequest

    example_input = batch_example_input()
    BatchRequest.model_validate(example_input)
    return {
        "tool": "batch",
        "summary": "在单次无状态调用中对一个或多个对象（subjects）批量执行多个计算工具（calls），共享冻结时刻 as_of 并按调用隔离错误。",
        "surface": ["cli", "rest", "mcp"],
        "rest_path": "/api/batch",
        "mcp_tool": "run_batch",
        "limits": {"max_calls": MAX_BATCH_CALLS},
        "input_schema": BatchRequest.model_json_schema(),
        "example_input": example_input,
        "cli_example": "fatebridge batch --request-file batch.json",
    }
