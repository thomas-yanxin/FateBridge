#!/usr/bin/env python3
"""FateBridge MCP discovery and deterministic calculation."""

import argparse
import logging
from collections.abc import Sequence
from functools import cache
from typing import TYPE_CHECKING, Annotated, get_args

from fastmcp import FastMCP
from fastmcp.exceptions import NotFoundError as MCPNotFoundError
from fastmcp.exceptions import ValidationError as MCPValidationError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools import ToolResult
from mcp.types import CallToolRequestParams, ToolAnnotations
from pydantic import Field, ValidationError
from starlette.applications import Starlette
from starlette.middleware import Middleware as ASGIMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from fatebridge import __version__ as APP_VERSION
from fatebridge.application.tool_spec import InputMode, Intent, Tradition
from fatebridge.core.ephemeris_download import ALL_DATASETS, is_auto_download_enabled
from fatebridge.transports.http_runtime import ApiKeyAuthenticator
from fatebridge.utils.errors import AUTH_ERROR_CODE, error_response_payload
from fatebridge.utils.runtime import (
    ensure_runtime_env_loaded,
    get_api_key_header_name,
    get_log_level,
    get_mcp_families,
    get_mcp_host,
    get_mcp_path,
    get_mcp_port,
    get_mcp_transport,
    parse_allowed_origins,
    parse_api_keys,
)

if TYPE_CHECKING:
    from fatebridge.application.tool_spec import ServiceResult, ToolSpec

__all__ = ["app", "create_mcp_app", "create_mcp_http_app", "main"]

app: FastMCP

_INTENT_HINT = "|".join(get_args(Intent))
_TRADITION_HINT = "|".join(get_args(Tradition))
_INPUT_MODE_HINT = "|".join(get_args(InputMode))

MCP_INSTRUCTIONS = (
    "FateBridge 是覆盖 14 体系、6 意图与 8 输入形态的本地确定性计算引擎，只产出结构化计算事实，不替代 Agent 解读。"
    "通过 discover_tools 查目录与 tradition_profiles，支持按 intent、tradition、input_mode（birth_timed/birth_date_only/pair_birth/event_clock/explicit_casting/spatial/questionnaire/reference_lookup）或体系/技术关键词 q（如八字/紫微/西占/印占/命盘/合盘/推运/占卜/风水等）筛选。"
    "已知契约直接 run_calculation；未知参数传 tool/tools 统一返回 tools[] 列表信封（默认零盲猜 brief 契约，含入参类型/默认值、input_models、窗口上限、output_shape 与视图；部分无效名在 unknown_tools 提示，批量契约同样查 tool='batch'）；仅需完整 JSON Schema 时传 detail='full'。"
    '未知出生时刻传 birth_time_unknown=true（严禁猜测）或传入生时区间 birth_time_window=["HH:MM","HH:MM"]，亦可用 birth_time_rectification 校正；农历支持在 subjects/BirthDateShorthand 中直接传 birth_calendar="lunar"（或先调 lunar_to_solar）；择吉窗用 almanac_window；跨体系年表用 cross_tradition_timeline。'
    '多体系、多人合盘或跨步依赖优先 run_batch，通过 subjects、context（自动透传至 analysis_*）、defaults 与 calls[].arguments 共享 as_of 执行，支持 {"$from": "<prior_call_id>", "path": "..."} 跨调用传参，重复子树提升至顶层 shared（{"$ref": "#/shared/<key>"}）。'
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
        except MCPNotFoundError:
            from fatebridge.utils.errors import unknown_tool_error

            tool_name = context.message.name
            return _render_protocol_error(
                unknown_tool_error(
                    tool_name,
                    ("discover_tools", "run_calculation", "run_batch"),
                ).as_result(),
                tool_name,
            )
        except (MCPValidationError, ValidationError) as exc:
            from pydantic_core import ErrorDetails

            from fatebridge.application.batch import BatchRequest
            from fatebridge.application.delivery_flags import CallControls
            from fatebridge.application.discovery import DiscoveryQuery
            from fatebridge.utils.errors import validation_issues_result

            cause = exc if isinstance(exc, ValidationError) else exc.__cause__
            if not isinstance(cause, ValidationError):
                raise
            tool_name = context.message.name
            root_model = BatchRequest if tool_name == "run_batch" else None
            allowed_fields = (
                ("tool", "arguments", *CallControls.model_fields)
                if tool_name == "run_calculation"
                else (
                    BatchRequest.model_fields.keys()
                    if tool_name == "run_batch"
                    else (
                        tuple(DiscoveryQuery.model_fields)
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
    from fatebridge.application.delivery_flags import (
        FIELDS_FLAG_DESC,
        INCLUDE_FLAG_DESC,
    )
    from fatebridge.application.discovery import (
        DiscoveryDetail,
        DiscoveryQuery,
        discover_specs,
    )
    from fatebridge.application.execution import (
        run_guarded_operation,
        run_tool,
    )
    from fatebridge.utils.errors import unknown_tool_error

    server.add_middleware(_ToolValidationFeedback())
    exposed_by_name = {spec.name: spec for spec in exposed}
    allowed_tools = set(exposed_by_name)
    # note (mcp): Wire aliases work across SDK versions with different Python field names.
    meta_annotations = ToolAnnotations.model_validate(
        {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}
    )
    auto_dl = any(is_auto_download_enabled(dataset) for dataset in ALL_DATASETS)
    calc_annotations = ToolAnnotations.model_validate(
        {
            "readOnlyHint": not auto_dl,
            "destructiveHint": False,
            "openWorldHint": auto_dl,
        }
    )

    @server.tool(
        name="discover_tools",
        description="发现工具与契约；无参返回索引，传 tool/tools 返回 tools[]（默认 brief，含 batch）。",
        annotations=meta_annotations,
        tags={"meta"},
    )
    def discover_tools(
        family: str | None = None,
        intent: str | None = Field(default=None, description=_INTENT_HINT),
        tradition: str | None = Field(default=None, description=_TRADITION_HINT),
        input_mode: str | None = Field(default=None, description=_INPUT_MODE_HINT),
        q: str | None = Field(default=None, description="多词搜索"),
        tool: str | None = None,
        tools: str | list[str] | None = None,
        detail: DiscoveryDetail | None = None,
    ) -> ToolResult:
        outcome = run_guarded_operation(
            "discover_tools",
            lambda: discover_specs(
                exposed,
                family=family,
                intent=intent,
                tradition=tradition,
                input_mode=input_mode,
                q=q,
                tool=tool,
                tools=tools,
                detail=detail,
                allowed_names=allowed_tools,
            ),
            allowed_fields=tuple(DiscoveryQuery.model_fields),
            root_model=DiscoveryQuery,
        )
        if outcome.failed:
            return _render_protocol_error(outcome.payload, outcome.operation)
        return protocol_result(outcome.payload, failed=False)

    @server.tool(
        name="run_calculation",
        description="执行确定性计算；支持 include/fields/as_of。",
        annotations=calc_annotations,
        tags={"meta"},
    )
    def run_calculation(
        tool: str,
        arguments: dict[str, object] | None = None,
        include: list[str] | None = Field(default=None, description=INCLUDE_FLAG_DESC),
        fields: list[str] | None = Field(default=None, description=FIELDS_FLAG_DESC),
        as_of: str | None = None,
    ) -> ToolResult:
        spec = exposed_by_name.get(tool)
        if spec is None:
            err = unknown_tool_error(tool, allowed_tools).as_result()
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
        annotations=calc_annotations,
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
        batch_input: dict[str, object] = {
            "calls": calls,
            "stop_on_error": stop_on_error,
        }
        if subjects is not None:
            batch_input["subjects"] = subjects
        if context is not None:
            batch_input["context"] = context
        if defaults is not None:
            batch_input["defaults"] = defaults
        if as_of is not None:
            batch_input["as_of"] = as_of
        outcome = run_guarded_operation(
            "run_batch",
            lambda: execute_batch(
                exposed_by_name,
                BatchRequest.model_validate(batch_input),
            ),
            allowed_fields=BatchRequest.model_fields.keys(),
            root_model=BatchRequest,
        )
        if outcome.failed:
            return _render_protocol_error(outcome.payload, outcome.operation)
        return protocol_result(outcome.payload, failed=False)


@cache
def _configure_runtime() -> None:
    ensure_runtime_env_loaded()
    log_level = logging.getLevelName(get_log_level())
    logging.basicConfig(
        level=log_level if isinstance(log_level, int) else logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )


def create_mcp_app(families: str | None = None) -> FastMCP:
    """Expose the three public meta tools for the selected calculation families."""
    from fatebridge.application.discovery import select_specs
    from fatebridge.services.tool_catalog import all_catalog

    _configure_runtime()
    exposed = select_specs(all_catalog(), family=families)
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


class _McpApiKeyMiddleware:
    """Enforce FateBridge API key authentication on standalone MCP HTTP routes."""

    def __init__(self, app: ASGIApp, authenticator: ApiKeyAuthenticator) -> None:
        self.app = app
        self.authenticator = authenticator

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.authenticator.is_enabled:
            await self.app(scope, receive, send)
            return
        method = str(scope.get("method", "")).upper()
        if method == "OPTIONS":
            await self.app(scope, receive, send)
            return
        if self.authenticator.authenticate(Request(scope)) is None:
            response = JSONResponse(
                status_code=401,
                content={
                    "error": "缺少或无效的 API key",
                    "error_code": AUTH_ERROR_CODE,
                    "retryable": False,
                },
                headers={"WWW-Authenticate": "APIKey"},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


def create_mcp_http_app(
    families: str | None = None,
    *,
    path: str = "/mcp",
    apply_auth: bool = True,
) -> Starlette:
    """Create a Streamable HTTP ASGI app for FateBridge MCP with API key auth parity."""
    normalized_path = path.strip() or "/mcp"
    if not normalized_path.startswith("/"):
        normalized_path = f"/{normalized_path}"
    server = create_mcp_app(families)
    header_name = get_api_key_header_name()
    middleware: list[ASGIMiddleware] = [
        ASGIMiddleware(
            CORSMiddleware,
            allow_origins=parse_allowed_origins(),
            allow_credentials=False,
            allow_methods=["POST", "GET", "DELETE", "OPTIONS"],
            allow_headers=[
                "Content-Type",
                "Accept",
                header_name,
                "Mcp-Session-Id",
                "MCP-Protocol-Version",
                "Last-Event-ID",
            ],
            expose_headers=["Mcp-Session-Id"],
        )
    ]
    if apply_auth:
        authenticator = ApiKeyAuthenticator(
            header_name=header_name,
            api_keys=parse_api_keys(),
        )
        if authenticator.is_enabled:
            middleware.append(
                ASGIMiddleware(_McpApiKeyMiddleware, authenticator=authenticator)
            )
    http_app: Starlette = server.http_app(
        path=normalized_path,
        middleware=middleware,
        transport="streamable-http",
    )
    return http_app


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


def _parse_mcp_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fatebridge-mcp",
        description="Run FateBridge MCP server over stdio or Streamable HTTP.",
    )
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default=None,
        help="MCP transport protocol (default: FATEBRIDGE_MCP_TRANSPORT or stdio)",
    )
    parser.add_argument(
        "--host",
        default=None,
        help="Bind host for streamable-http transport (default: FATEBRIDGE_MCP_HOST or 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Bind port for streamable-http transport (default: FATEBRIDGE_MCP_PORT or 8001)",
    )
    parser.add_argument(
        "--path",
        default=None,
        help="HTTP endpoint path for streamable-http transport (default: FATEBRIDGE_MCP_PATH or /mcp)",
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def main(argv: Sequence[str] | None = None) -> None:
    _configure_runtime()
    args = _parse_mcp_args(argv)
    transport = args.transport or get_mcp_transport()
    if transport == "stdio":
        _default_mcp_app().run(show_banner=False)
        return

    import uvicorn

    host = args.host or get_mcp_host()
    port = args.port if args.port is not None else get_mcp_port()
    path = args.path or get_mcp_path()
    raw_level = get_log_level().lower()
    uvicorn_level = {"warn": "warning", "fatal": "critical"}.get(raw_level, raw_level)
    uvicorn.run(
        create_mcp_http_app(families=get_mcp_families(), path=path),
        host=host,
        port=port,
        log_level=uvicorn_level,
        access_log=False,
    )


if __name__ == "__main__":
    main()
