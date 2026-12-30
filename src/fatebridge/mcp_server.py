#!/usr/bin/env python3
"""FateBridge MCP discovery and deterministic calculation."""

import argparse
import json
import logging
from collections.abc import Sequence
from functools import cache
from typing import TYPE_CHECKING, Annotated, get_args

from fastmcp import FastMCP
from fastmcp.exceptions import NotFoundError as MCPNotFoundError
from fastmcp.exceptions import ValidationError as MCPValidationError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools import Tool, ToolResult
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
from fatebridge.core.schema_cache import compact_json_schema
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

MCP_INSTRUCTIONS = ""


def protocol_result(
    payload: "ServiceResult",
    *,
    failed: bool,
    output_format: str = "json",
    rendered_markdown: str | None = None,
) -> ToolResult:
    """Carry markdown-only content by default, or dual JSON content when format='json'."""
    if output_format == "markdown":
        if rendered_markdown is None:
            from fatebridge.application.rendering import render_error_output

            text = (
                render_error_output(payload)
                if failed
                else json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            )
        else:
            text = rendered_markdown
        return ToolResult(
            content=text,
            structured_content=None,
            is_error=failed,
        )
    return ToolResult(
        content=json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        structured_content=payload,
        is_error=failed,
    )


def _render_protocol_error(
    failure: "ServiceResult",
    operation: str,
    *,
    output_format: str = "markdown",
) -> ToolResult:
    payload = error_response_payload(failure, operation)
    if output_format == "markdown":
        from fatebridge.application.rendering import render_error_output

        return protocol_result(
            payload,
            failed=True,
            output_format="markdown",
            rendered_markdown=render_error_output(payload),
        )
    return protocol_result(payload, failed=True, output_format="json")


class _ToolValidationFeedback(Middleware):
    async def on_call_tool(
        self,
        context: MiddlewareContext[CallToolRequestParams],
        call_next: CallNext[CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        try:
            return await call_next(context)
        except MCPNotFoundError:
            from fatebridge.application.tool_catalog import get_spec
            from fatebridge.utils.errors import (
                UNKNOWN_TOOL_ERROR_CODE,
                ParameterError,
                unknown_tool_error,
            )

            tool_name = context.message.name
            if get_spec(tool_name) is not None:
                err = ParameterError(
                    f"计算工具 {tool_name} 需通过 run_calculation 或 run_batch 调用，不能作为顶层 MCP 工具直接调用",
                    [
                        {
                            "path": "tool",
                            "code": UNKNOWN_TOOL_ERROR_CODE,
                            "message": f"请改用 run_calculation(tool='{tool_name}', arguments={{...}})",
                            "constraints": {
                                "suggestions": [
                                    "run_calculation",
                                    "run_batch",
                                    "discover_tools",
                                ],
                                "hint": f"请调用 run_calculation(tool='{tool_name}', arguments={{...}})；未知入参请先调用 discover_tools(tool='{tool_name}')",
                            },
                        }
                    ],
                    status_code=404,
                    error_code=UNKNOWN_TOOL_ERROR_CODE,
                ).as_result()
            else:
                err = unknown_tool_error(
                    tool_name,
                    ("discover_tools", "run_calculation", "run_batch"),
                ).as_result()
            req_args = context.message.arguments or {}
            req_fmt = (
                str(req_args.get("format"))
                if req_args.get("format") in ("markdown", "json")
                else "markdown"
            )
            return _render_protocol_error(err, tool_name, output_format=req_fmt)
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
            req_args = context.message.arguments or {}
            req_fmt = (
                str(req_args.get("format"))
                if req_args.get("format") in ("markdown", "json")
                else "markdown"
            )
            return _render_protocol_error(
                validation_issues_result(
                    entries,
                    allowed_fields=allowed_fields,
                    root_model=root_model,
                ),
                tool_name,
                output_format=req_fmt,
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
        FORMAT_FLAG_DESC,
        INCLUDE_FLAG_DESC,
        OutputFormat,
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

    def _register_compact_tool(
        fn: object,
        *,
        name: str,
        description: str,
        annotations: ToolAnnotations,
        tags: set[str],
    ) -> None:
        tool_obj = Tool.from_function(
            fn,  # type: ignore[arg-type]
            name=name,
            description=description,
            annotations=annotations,
            tags=tags,
        )
        compact_json_schema(tool_obj.parameters)
        server.add_tool(tool_obj)

    def discover_tools(
        family: str | None = Field(default=None, description="Category CSV"),
        intent: str | None = Field(default=None, description=_INTENT_HINT),
        tradition: str | None = Field(default=None, description=_TRADITION_HINT),
        input_mode: str | None = Field(default=None, description=_INPUT_MODE_HINT),
        q: str | None = Field(default=None, description="Keywords (CN/EN)"),
        tool: str | None = Field(default=None, description="Exact tool name"),
        tools: str | list[str] | None = Field(
            default=None, description="Tool list or CSV"
        ),
        detail: DiscoveryDetail | None = Field(
            default=None, description="brief|summary|full"
        ),
        include_output_schema: bool = Field(
            default=False, description="With detail='full'"
        ),
        format: OutputFormat = Field(default="markdown", description=FORMAT_FLAG_DESC),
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
                include_output_schema=include_output_schema,
                allowed_names=allowed_tools,
            ),
            allowed_fields=tuple(DiscoveryQuery.model_fields),
            root_model=DiscoveryQuery,
        )
        if outcome.failed:
            return _render_protocol_error(
                outcome.payload, outcome.operation, output_format=format
            )
        if format == "markdown":
            from fatebridge.application.rendering import render_discovery_output

            return protocol_result(
                outcome.payload,
                failed=False,
                output_format="markdown",
                rendered_markdown=render_discovery_output(outcome.payload),
            )
        return protocol_result(outcome.payload, failed=False, output_format="json")

    def run_calculation(
        tool: str = Field(description="Catalog tool name"),
        arguments: dict[str, object] | None = Field(
            default=None, description="Tool input args"
        ),
        include: list[str] | None = Field(default=None, description=INCLUDE_FLAG_DESC),
        fields: list[str] | None = Field(default=None, description=FIELDS_FLAG_DESC),
        as_of: str | None = Field(default=None, description="ISO-8601 tz clock"),
        format: OutputFormat = Field(default="markdown", description=FORMAT_FLAG_DESC),
    ) -> ToolResult:
        spec = exposed_by_name.get(tool)
        if spec is None:
            err = unknown_tool_error(tool, allowed_tools).as_result()
            return _render_protocol_error(err, "run_calculation", output_format=format)
        outcome = run_tool(
            spec,
            arguments,
            include=include,
            fields=fields,
            as_of=as_of,
            output_format=format,
        )
        if outcome.failed:
            return _render_protocol_error(
                outcome.payload, outcome.operation, output_format=format
            )
        if format == "markdown":
            from fatebridge.application.rendering import render_tool_output

            return protocol_result(
                outcome.payload,
                failed=False,
                output_format="markdown",
                rendered_markdown=render_tool_output(
                    spec.name,
                    outcome.payload,
                    include=include,
                    fields=fields,
                ),
            )
        return protocol_result(outcome.payload, failed=False, output_format="json")

    def run_batch(
        calls: Annotated[
            list[BatchCall],
            Field(
                min_length=1, max_length=MAX_BATCH_CALLS, description="Ordered calls"
            ),
        ],
        subjects: dict[str, SubjectProfile] | None = Field(
            default=None, description="Shared subjects"
        ),
        context: AnalysisContext | None = Field(
            default=None, description="Shared time/place"
        ),
        defaults: dict[str, object] | None = Field(
            default=None, description="Shared default args"
        ),
        as_of: str | None = Field(default=None, description="ISO-8601 tz clock"),
        stop_on_error: bool = Field(default=False, description="Halt on failure"),
        hoist_shared: bool = Field(default=True, description="Hoist $ref blocks"),
        format: OutputFormat = Field(default="markdown", description=FORMAT_FLAG_DESC),
    ) -> ToolResult:
        batch_input: dict[str, object] = {
            "calls": calls,
            "stop_on_error": stop_on_error,
            "hoist_shared": hoist_shared,
            "format": format,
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
            return _render_protocol_error(
                outcome.payload, outcome.operation, output_format=format
            )
        if format == "markdown":
            from fatebridge.application.rendering import render_batch_output

            raw_subjects = (
                {k: v.model_dump() for k, v in subjects.items()}
                if subjects is not None
                else None
            )
            raw_context = context.model_dump() if context is not None else None
            return protocol_result(
                outcome.payload,
                failed=False,
                output_format="markdown",
                rendered_markdown=render_batch_output(
                    outcome.payload,
                    subjects=raw_subjects,
                    context=raw_context,
                ),
            )
        return protocol_result(outcome.payload, failed=False, output_format="json")

    _register_compact_tool(
        discover_tools,
        name="discover_tools",
        description="Discover tools & contracts (index, filter, brief/full via tool/tools, incl. batch).",
        annotations=meta_annotations,
        tags={"meta"},
    )
    _register_compact_tool(
        run_calculation,
        name="run_calculation",
        description="Run deterministic calculation; supports include/fields/as_of.",
        annotations=calc_annotations,
        tags={"meta"},
    )
    _register_compact_tool(
        run_batch,
        name="run_batch",
        description=f"Stateless batch (1-{MAX_BATCH_CALLS} calls) sharing subjects/context/defaults/as_of.",
        annotations=calc_annotations,
        tags={"meta"},
    )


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
    from fatebridge.application.tool_catalog import all_catalog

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
                    "issues": [
                        {
                            "path": f"header.{self.authenticator.header_name}",
                            "code": AUTH_ERROR_CODE,
                            "message": f"请在请求头 {self.authenticator.header_name} 提供有效的 API key",
                        }
                    ],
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
        stateless_http=True,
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
