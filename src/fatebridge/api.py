"""Serve FateBridge calculations and capability discovery over HTTP."""

import argparse
import logging
import time
import warnings
from collections.abc import AsyncIterator, Collection, Mapping
from contextlib import asynccontextmanager
from copy import deepcopy
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel
from pydantic.warnings import UnsupportedFieldAttributeWarning
from pydantic_core import ErrorDetails
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.routing import Match, Mount, Route, WebSocketRoute
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from fatebridge.utils.runtime import (
    ensure_runtime_env_loaded,
    get_api_host,
    get_api_key_header_name,
    get_api_port,
    get_log_level,
    get_mcp_families,
    parse_allowed_origins,
    parse_api_keys,
)

# note (startup): Load dotenv before importing code that configures Swiss Ephemeris.
ensure_runtime_env_loaded()

# isort: split

from fatebridge import __version__ as APP_VERSION  # noqa: E402
from fatebridge.core.ephemeris_runtime import configure_ephemeris_path  # noqa: E402

configure_ephemeris_path()
from fatebridge.application.discovery import (  # noqa: E402
    DiscoveryDetail,
    discover_specs,
)
from fatebridge.application.execution import (  # noqa: E402
    detect_unsupported_birth_time_controls,
    execute_with_receipt,
    run_tool,
)
from fatebridge.application.tool_spec import ServiceResult, ToolSpec  # noqa: E402
from fatebridge.mcp_server import create_mcp_http_app  # noqa: E402
from fatebridge.services.tool_catalog import all_catalog  # noqa: E402
from fatebridge.transports.http_runtime import (  # noqa: E402
    API_KEY_EXEMPT_PATHS,
    READINESS_METRICS_MEDIA_TYPE,
    ApiKeyAuthenticator,
    RuntimeMetrics,
    build_readiness_payload,
)
from fatebridge.transports.rest import (  # noqa: E402
    DISCOVER_QUERY_GUARD,
    register_batch_route,
    register_rest,
)
from fatebridge.utils.errors import (  # noqa: E402
    AUTH_ERROR_CODE,
    ErrorCode,
    ErrorEnvelope,
    ParameterError,
    handle_calculation_error,
    validation_issues_result,
)

__all__ = ["ApiKeyAuthenticator", "ErrorEnvelope", "RuntimeMetrics", "app", "main"]

configured_log_level = logging.getLevelName(get_log_level())
logging.basicConfig(
    level=(
        configured_log_level if isinstance(configured_log_level, int) else logging.INFO
    ),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)


class FateBridgeApi(FastAPI):
    _security_openapi_cache_key: tuple[bool, str] | None = None
    _security_openapi_schema: ServiceResult | None = None

    def openapi(self) -> ServiceResult:
        """Describe middleware authentication without changing its runtime policy."""
        if self.openapi_schema is None:
            self.openapi_schema = get_openapi(
                title=self.title,
                version=self.version,
                description=self.description,
                routes=self.routes,
            )
            self._security_openapi_cache_key = None
            self._security_openapi_schema = None
        cache_key = (
            API_KEY_AUTHENTICATOR.is_enabled,
            API_KEY_AUTHENTICATOR.header_name,
        )
        if (
            self._security_openapi_schema is not None
            and self._security_openapi_cache_key == cache_key
        ):
            return self._security_openapi_schema
        schema = deepcopy(self.openapi_schema)
        schema.setdefault("components", {}).setdefault("securitySchemes", {})[
            "APIKey"
        ] = {
            "type": "apiKey",
            "in": "header",
            "name": API_KEY_AUTHENTICATOR.header_name,
        }
        if API_KEY_AUTHENTICATOR.is_enabled:
            for path, operations in schema["paths"].items():
                if path not in API_KEY_EXEMPT_PATHS:
                    for operation in operations.values():
                        operation["security"] = [{"APIKey": []}]
        self._security_openapi_cache_key = cache_key
        self._security_openapi_schema = schema
        return schema


_MCP_HTTP_APP = create_mcp_http_app(
    families=get_mcp_families(),
    path="/mcp",
    apply_auth=False,
)


@asynccontextmanager
async def _api_lifespan(api_app: FastAPI) -> AsyncIterator[None]:
    async with _MCP_HTTP_APP.router.lifespan_context(api_app):
        yield


app = FateBridgeApi(
    title="FateBridge API",
    description="API for FateBridge calculations across BaZi, divination, timing, and offline astrology charts with local ephemeris preference",
    version=APP_VERSION,
    lifespan=_api_lifespan,
    responses={422: {"model": ErrorEnvelope}},
)
API_KEY_AUTHENTICATOR = ApiKeyAuthenticator(
    header_name=get_api_key_header_name(),
    api_keys=parse_api_keys(),
)

REQUEST_METRICS = RuntimeMetrics()
HTTP_METHODS = frozenset(
    {"GET", "HEAD", "POST", "PUT", "DELETE", "CONNECT", "OPTIONS", "TRACE", "PATCH"}
)


def _reset_runtime_state_for_tests() -> None:
    REQUEST_METRICS.reset()


def _metrics_route_path_from_scope(scope: Scope) -> str:
    """Resolve a fixed route label before routing and authentication run."""
    partial_route_path: str | None = None
    for route in app.routes:
        route_match, _ = route.matches(scope)
        route_path = (
            route.path
            if isinstance(route, (Route, Mount, WebSocketRoute))
            else "/unknown"
        )
        if route_match == Match.FULL:
            return route_path
        elif route_match == Match.PARTIAL and partial_route_path is None:
            partial_route_path = route_path
    return partial_route_path or "/unknown"


def _scope_metrics_route_path_from_scope(scope: Scope) -> str:
    route = scope.get("route")
    if isinstance(route, (Route, Mount, WebSocketRoute)):
        return route.path
    return _metrics_route_path_from_scope(scope)


class _RequestLifecycleMiddleware:
    def __init__(self, asgi_app: ASGIApp) -> None:
        self.app = asgi_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method") or "").upper()
        metrics_method = method if method in HTTP_METHODS else "OTHER"

        authenticator = API_KEY_AUTHENTICATOR
        if authenticator.is_enabled and method != "OPTIONS":
            raw_path = str(scope.get("path") or "/")
            root_path = str(scope.get("root_path") or "").rstrip("/")
            rel_path = (
                raw_path[len(root_path) :] or "/"
                if root_path
                and (raw_path == root_path or raw_path.startswith(root_path + "/"))
                else raw_path
            )
            if rel_path not in API_KEY_EXEMPT_PATHS:
                request = Request(scope)
                authenticated_key_id = authenticator.authenticate(request)
                if authenticated_key_id is None:
                    REQUEST_METRICS.observe(
                        method=metrics_method,
                        path=_scope_metrics_route_path_from_scope(scope),
                        status_code=401,
                        duration_seconds=0.0,
                    )
                    auth_response = JSONResponse(
                        status_code=401,
                        content={
                            "error": "缺少或无效的 API key",
                            "error_code": AUTH_ERROR_CODE,
                            "retryable": False,
                            "issues": [
                                {
                                    "path": f"header.{authenticator.header_name}",
                                    "code": AUTH_ERROR_CODE,
                                    "message": f"请在请求头 {authenticator.header_name} 提供有效的 API key",
                                }
                            ],
                        },
                        headers={"WWW-Authenticate": "APIKey"},
                    )
                    await auth_response(scope, receive, send)
                    return
                state = scope.get("state")
                if not isinstance(state, dict):
                    state = {}
                    scope["state"] = state
                state["api_key_id"] = authenticated_key_id

        started_at = time.perf_counter()
        status_code = 500
        response_started = False

        async def _send_wrapper(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, _send_wrapper)
        except Exception as error:
            failure = RuntimeError("REST request handling failed")
            failure.__cause__ = error
            if not response_started:
                error_response = JSONResponse(
                    status_code=500,
                    content=_build_error_detail(
                        handle_calculation_error(
                            failure, _scope_metrics_route_path_from_scope(scope)
                        )
                    ),
                )
                status_code = 500
                await error_response(scope, receive, send)
        finally:
            REQUEST_METRICS.observe(
                method=metrics_method,
                path=_scope_metrics_route_path_from_scope(scope),
                status_code=status_code,
                duration_seconds=time.perf_counter() - started_at,
            )


# note (middleware-order): Register CORSMiddleware after _RequestLifecycleMiddleware so
# Starlette wraps the outer ASGI layer and attaches CORS headers to 401/error responses.
app.add_middleware(_RequestLifecycleMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=parse_allowed_origins(),
    allow_credentials=False,
    allow_methods=["POST", "GET", "DELETE", "OPTIONS"],
    allow_headers=[
        "Content-Type",
        "Accept",
        API_KEY_AUTHENTICATOR.header_name,
        "Mcp-Session-Id",
        "MCP-Protocol-Version",
        "Last-Event-ID",
    ],
    expose_headers=["Mcp-Session-Id"],
)


def _build_error_detail(result: ServiceResult) -> ServiceResult:
    return ErrorEnvelope(
        error=result["error"],
        error_code=result.get("error_code", "internal_error"),
        retryable=result.get("retryable", False),
        issues=result.get("issues"),
        run_metadata=result.get("run_metadata"),
    ).model_dump(exclude_none=True)


@app.exception_handler(RequestValidationError)
async def _request_validation_error_envelope(
    _request: Request, exception: RequestValidationError
) -> JSONResponse:
    issues: list[ErrorDetails] = []
    for issue in exception.errors():
        issue_location = issue["loc"]
        if issue_location and issue_location[0] in {
            "body",
            "query",
            "path",
            "header",
            "cookie",
        }:
            normalized_issue: ErrorDetails = issue.copy()
            normalized_issue["loc"] = issue_location[1:]
            issues.append(normalized_issue)
        else:
            issues.append(issue)
    allowed_fields: Collection[str] | None = None
    root_model: type[BaseModel] | None = None
    route = _request.scope.get("route")
    if isinstance(route, APIRoute) and route.dependant.body_params:
        body_type = route.dependant.body_params[0].field_info.annotation
        if isinstance(body_type, type) and issubclass(body_type, BaseModel):
            allowed_fields = body_type.model_fields.keys()
            root_model = body_type
            raw_body = getattr(exception, "body", None)
            if isinstance(raw_body, Mapping):
                tool_name = route.name.removeprefix("rest_")
                unsupported = detect_unsupported_birth_time_controls(
                    body_type, tool_name, raw_body
                )
                if unsupported is not None:
                    result = unsupported.as_result()
                    return JSONResponse(
                        status_code=result["status_code"],
                        content=_build_error_detail(result),
                    )
    result = validation_issues_result(
        issues, allowed_fields=allowed_fields, root_model=root_model
    )
    return JSONResponse(
        status_code=result["status_code"],
        content=_build_error_detail(result),
    )


_HTTP_STATUS_ERROR_CODES: dict[int, ErrorCode] = {
    400: "validation_error",
    401: AUTH_ERROR_CODE,
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    429: "rate_limited",
}


@app.exception_handler(StarletteHTTPException)
@app.exception_handler(HTTPException)
async def _http_error_envelope(
    _request: Request, exception: StarletteHTTPException
) -> JSONResponse:
    """Render HTTP exceptions in the common top-level error format."""
    detail = exception.detail
    if isinstance(detail, dict) and "error_code" in detail:
        response_body = _build_error_detail({**detail, "error": detail.get("error")})
    else:
        response_body = _build_error_detail(
            {
                "error": detail,
                "error_code": _HTTP_STATUS_ERROR_CODES.get(
                    exception.status_code, "internal_error"
                ),
                "retryable": False,
            }
        )
    return JSONResponse(
        status_code=exception.status_code,
        content=response_body,
        headers=exception.headers,
    )


async def _execute_service(
    spec: ToolSpec,
    request: BaseModel,
    *,
    include: list[str] | None = None,
    fields: list[str] | None = None,
    as_of: str | None = None,
) -> ServiceResult:
    outcome = await run_in_threadpool(
        run_tool,
        spec,
        request,
        include=include,
        fields=fields,
        as_of=as_of,
        executor=execute_with_receipt,
    )
    if outcome.failed:
        raise HTTPException(
            status_code=outcome.status_code,
            detail=_build_error_detail(outcome.payload),
        )
    return outcome.payload


@app.get("/health", response_model=ServiceResult)
async def health_check() -> dict[str, str]:
    """Health check endpoint for monitoring."""
    return {"status": "healthy"}


@app.get("/ready")
async def readiness_check() -> JSONResponse:
    """Readiness endpoint that reports required and optional runtime checks."""
    payload = build_readiness_payload(API_KEY_AUTHENTICATOR)
    status_code = 200 if payload["status"] == "ready" else 503
    return JSONResponse(status_code=status_code, content=payload)


@app.get("/metrics")
async def metrics_endpoint() -> PlainTextResponse:
    """Prometheus-style text metrics for request volume and readiness state."""
    return PlainTextResponse(
        REQUEST_METRICS.render_prometheus(
            readiness_status=build_readiness_payload(API_KEY_AUTHENTICATOR)["status"],
            api_key_auth_enabled=API_KEY_AUTHENTICATOR.is_enabled,
            configured_api_keys=API_KEY_AUTHENTICATOR.configured_keys,
        ),
        media_type=READINESS_METRICS_MEDIA_TYPE,
    )


exposed_rest_specs = all_catalog()
register_rest(app, exposed_rest_specs, execute_service=_execute_service)
register_batch_route(app, exposed_rest_specs)
app.router.routes.append(
    Route("/mcp", endpoint=_MCP_HTTP_APP, methods=["GET", "POST", "DELETE"])
)

# note (Pydantic): Build deferred body adapters while FastAPI's field-alias warning is filtered.
with warnings.catch_warnings():
    warnings.simplefilter("ignore", category=UnsupportedFieldAttributeWarning)
    for route in app.routes:
        if isinstance(route, APIRoute):
            for body_parameter in route.dependant.body_params:
                body_parameter._type_adapter.rebuild()


@app.get(
    "/api/tools",
    description=(
        "Machine-readable capability manifest for agents.\n\n"
        "Returns the same self-describing record as `fatebridge discover` for every\n"
        "catalog tool — 2D intent×tradition routing index, parameters, types, surfaces,\n"
        "family — so an agent can enumerate capabilities and call conventions without\n"
        "scraping Markdown docs. Derived from the central ToolSpec catalog."
    ),
)
async def list_tools(
    family: str | None = None,
    intent: str | None = None,
    tradition: str | None = None,
    input_mode: str | None = None,
    q: str | None = None,
    tool: str | None = None,
    tools: Annotated[list[str] | None, Query()] = None,
    detail: DiscoveryDetail | None = None,
    include_output_schema: bool = False,
    _: None = Depends(DISCOVER_QUERY_GUARD),
) -> ServiceResult:
    normalized_tools: list[str] | str | None
    if tools is None:
        normalized_tools = None
    else:
        flattened = [
            part.strip() for item in tools for part in item.split(",") if part.strip()
        ]
        normalized_tools = flattened or ""
    try:
        return await run_in_threadpool(
            discover_specs,
            exposed_rest_specs,
            family=family,
            intent=intent,
            tradition=tradition,
            input_mode=input_mode,
            q=q,
            tool=tool,
            tools=normalized_tools,
            detail=detail,
            include_output_schema=include_output_schema,
        )
    except ParameterError as exception:
        raise HTTPException(
            status_code=exception.status_code, detail=exception.as_result()
        ) from exception


def main() -> None:
    argparse.ArgumentParser(
        prog="fatebridge-api",
        description="启动 FateBridge REST 和 MCP 服务。通过 FATEBRIDGE_API_HOST 和 FATEBRIDGE_API_PORT 配置监听地址与端口。",
    ).parse_args()

    import uvicorn

    raw_level = get_log_level().lower()
    uvicorn_level = {"warn": "warning", "fatal": "critical"}.get(raw_level, raw_level)
    uvicorn.run(
        app,
        host=get_api_host(),
        port=get_api_port(),
        log_level=uvicorn_level,
        access_log=False,
    )


if __name__ == "__main__":
    main()
