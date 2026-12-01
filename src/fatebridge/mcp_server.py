#!/usr/bin/env python3
"""FateBridge MCP discovery and deterministic calculation."""

import logging
from functools import cache
from typing import TYPE_CHECKING, Annotated, get_args

from fastmcp import FastMCP
from fastmcp.exceptions import ValidationError as MCPValidationError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools import ToolResult
from mcp.types import CallToolRequestParams, ToolAnnotations
from pydantic import Field, ValidationError

from fatebridge import __version__ as APP_VERSION
from fatebridge.application.tool_spec import InputMode, Intent, ToolTier, Tradition
from fatebridge.utils.errors import error_response_payload
from fatebridge.utils.runtime import get_log_level, get_mcp_families, load_runtime_env

if TYPE_CHECKING:
    from fatebridge.application.tool_spec import ServiceResult, ToolSpec

__all__ = ["app", "create_mcp_app", "main"]

app: FastMCP

_INTENT_HINT = "|".join(get_args(Intent))
_TRADITION_HINT = "|".join(get_args(Tradition))
_INPUT_MODE_HINT = "|".join(get_args(InputMode))
_TIER_HINT = "|".join(get_args(ToolTier))

MCP_INSTRUCTIONS = (
    "FateBridge 是覆盖 12 体系、6 意图与 8 输入形态的本地确定性计算引擎，只产出结构化计算事实，不替代 Agent 解读。"
    "通过 discover_tools 查目录与 tradition_profiles，支持按 intent、tradition、input_mode（birth_timed/birth_date_only/pair_birth/event_clock/explicit_casting/spatial/questionnaire/reference_lookup）、tier（primary/specialized）或多词 q 筛选。"
    "已知契约直接 run_calculation；未知参数用 discover_tools(detail='brief') 看全量可选开关、窗口上限、output_shape 与视图，仅需 JSON Schema 时用 detail='full'。"
    '多体系或多人合盘优先 run_batch，通过 subjects、context（自动透传至 return_*）、defaults 与 calls[].arguments 共享 as_of 执行，重复子树提升至顶层 shared（{"$ref": "#/shared/<key>"}）。'
    "默认返回确定性核心字段，省略视图见 run_metadata.omitted_views（含 audit 学术溯源与执行回执；局部见 omitted_fields）；用 include 追加视图/路径/'audit'/'*'，或用 fields 仅取指定路径/视图名（二者可组合）。isError=true 时按 error_code 与 issues 修正，仅 retryable=true 重试。"
)


def protocol_result(payload: "ServiceResult", *, failed: bool) -> ToolResult:
    """Carry structured content and native MCP error status together."""
    return ToolResult(
        content=payload["error"] if failed else [],
        structured_content=payload,
        is_error=failed,
    )


def _render_protocol_error(failure: "ServiceResult", operation: str) -> ToolResult:
    return protocol_result(error_response_payload(failure, operation), failed=True)


class _ToolValidationFeedback(Middleware):
    async def on_call_tool(
        self,
        context: MiddlewareContext[CallToolRequestParams],
        call_next: CallNext[CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        try:
            return await call_next(context)
        except (MCPValidationError, ValidationError) as exc:
            from pydantic_core import ErrorDetails

            from fatebridge.application.batch import BatchRequest
            from fatebridge.utils.errors import validation_issues_result

            cause = exc if isinstance(exc, ValidationError) else exc.__cause__
            if not isinstance(cause, ValidationError):
                raise
            tool_name = context.message.name
            root_model = BatchRequest if tool_name == "run_batch" else None
            allowed_fields = (
                ("tool", "arguments", "include", "fields", "as_of")
                if tool_name == "run_calculation"
                else (
                    BatchRequest.model_fields.keys()
                    if tool_name == "run_batch"
                    else (
                        (
                            "family",
                            "intent",
                            "tradition",
                            "input_mode",
                            "tier",
                            "q",
                            "tool",
                            "tools",
                            "detail",
                            "include_output_schema",
                        )
                        if tool_name == "discover_tools"
                        else None
                    )
                )
            )
            entries: list[ErrorDetails] = [
                (
                    {
                        **item,
                        "type": "extra_forbidden",
                        "msg": "Extra inputs are not permitted",
                    }
                    if item["type"] == "unexpected_keyword_argument"
                    else item
                )
                for item in cause.errors(include_input=False, include_url=False)
            ]
            return _render_protocol_error(
                validation_issues_result(
                    entries,
                    allowed_fields=allowed_fields,
                    root_model=root_model,
                ),
                tool_name,
            )


def _register_mcp_tools(server: FastMCP, exposed: "list[ToolSpec]") -> None:
    """Register MCP discovery and calculation tools for the exposed catalog."""
    from fatebridge.application.batch import (
        MAX_BATCH_CALLS,
        AnalysisContext,
        BatchCall,
        BatchRequest,
        SubjectProfile,
        execute_batch,
    )
    from fatebridge.application.discovery import DiscoveryDetail, discover_specs
    from fatebridge.application.execution import (
        run_guarded_operation,
        run_tool,
    )
    from fatebridge.utils.errors import ParameterError, unknown_tool_error

    server.add_middleware(_ToolValidationFeedback())
    exposed_by_name = {spec.name: spec for spec in exposed}
    allowed_tools = set(exposed_by_name)
    # note (mcp): Wire aliases work across SDK versions with different Python field names.
    meta_annotations = ToolAnnotations.model_validate(
        {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}
    )

    @server.tool(
        name="discover_tools",
        description="发现工具与契约；无参返回索引与 tradition_profiles，detail=brief/full 需筛选。",
        annotations=meta_annotations,
        tags={"meta"},
    )
    def discover_tools(
        family: str | None = None,
        intent: str | None = Field(default=None, description=_INTENT_HINT),
        tradition: str | None = Field(default=None, description=_TRADITION_HINT),
        input_mode: str | None = Field(default=None, description=_INPUT_MODE_HINT),
        tier: str | None = Field(default=None, description=_TIER_HINT),
        q: str | None = Field(default=None, description="多词搜索"),
        tool: str | None = None,
        tools: str | list[str] | None = None,
        detail: DiscoveryDetail = "summary",
        include_output_schema: bool = False,
    ) -> ToolResult:
        try:
            manifest = discover_specs(
                exposed,
                family=family,
                intent=intent,
                tradition=tradition,
                input_mode=input_mode,
                tier=tier,
                q=q,
                tool=tool,
                tools=tools,
                surface="mcp",
                detail=detail,
                include_output_schema=include_output_schema,
                allowed_names=allowed_tools,
            )
            return protocol_result(manifest, failed=False)
        except ParameterError as exc:
            return _render_protocol_error(exc.as_result(), "discover_tools")

    @server.tool(
        name="run_calculation",
        description="执行确定性计算；支持 include/fields/as_of。",
        annotations=meta_annotations,
        tags={"meta"},
    )
    def run_calculation(
        tool: str,
        arguments: dict[str, object] | None = None,
        include: list[str] | None = Field(
            default=None, description="展开路径/视图名/'audit'/'*'，可与 fields 组合"
        ),
        fields: list[str] | None = Field(
            default=None,
            description="仅返回点号路径、'*' 通配或视图名（可与 include 组合）",
        ),
        as_of: str | None = None,
    ) -> ToolResult:
        spec = exposed_by_name.get(tool)
        if spec is None:
            err = unknown_tool_error(tool, allowed_tools).as_result()
            err["error_code"] = "unknown_tool"
            return _render_protocol_error(err, "run_calculation")
        outcome = run_tool(
            spec,
            arguments,
            include=include,
            fields=fields,
            as_of=as_of,
        )
        if outcome.failed:
            return _render_protocol_error(outcome.payload, outcome.operation)
        return protocol_result(outcome.payload, failed=False)

    @server.tool(
        name="run_batch",
        description=f"无状态批量执行(1-{MAX_BATCH_CALLS} calls)，共享 subjects/context/defaults/as_of。",
        annotations=meta_annotations,
        tags={"meta"},
    )
    def run_batch(
        calls: Annotated[
            list[BatchCall],
            Field(min_length=1, max_length=MAX_BATCH_CALLS),
        ],
        subjects: dict[str, SubjectProfile] | None = None,
        context: AnalysisContext | None = None,
        defaults: dict[str, object] | None = None,
        as_of: str | None = None,
        stop_on_error: bool = False,
    ) -> ToolResult:
        outcome = run_guarded_operation(
            "run_batch",
            lambda: execute_batch(
                exposed_by_name,
                BatchRequest.model_validate(
                    {
                        "subjects": {} if subjects is None else subjects,
                        "context": context,
                        "defaults": {} if defaults is None else defaults,
                        "calls": calls,
                        "as_of": as_of,
                        "stop_on_error": stop_on_error,
                    }
                ),
            ),
            allowed_fields=BatchRequest.model_fields.keys(),
            root_model=BatchRequest,
        )
        if outcome.failed:
            return _render_protocol_error(outcome.payload, outcome.operation)
        return protocol_result(outcome.payload, failed=False)


@cache
def _configure_runtime() -> None:
    load_runtime_env()
    log_level = logging.getLevelName(get_log_level())
    logging.basicConfig(
        level=log_level if isinstance(log_level, int) else logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )


def create_mcp_app(families: str | None = None) -> FastMCP:
    """Expose the three public meta tools for the selected calculation families."""
    from fatebridge.application.discovery import select_mcp_specs
    from fatebridge.services.tool_catalog import all_catalog

    _configure_runtime()
    exposed = select_mcp_specs(all_catalog(), family=families)
    if not exposed:
        raise ValueError("未找到所选分类的公开工具")
    server = FastMCP(
        name="fatebridge",
        instructions=MCP_INSTRUCTIONS,
        version=APP_VERSION,
        dereference_schemas=False,
    )
    _register_mcp_tools(server, exposed)
    return server


@cache
def _default_mcp_app() -> FastMCP:
    _configure_runtime()
    return create_mcp_app(get_mcp_families())


def __getattr__(name: str) -> FastMCP:
    """Expose the default server when a host resolves the app entry point."""
    if name == "app":
        return _default_mcp_app()
    else:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def main() -> None:
    _default_mcp_app().run(show_banner=False)


if __name__ == "__main__":
    main()
