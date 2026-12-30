"""Serve FateBridge calculations and capability discovery over HTTP."""

import argparse
import gc
import http
import logging
import time
import warnings
from collections.abc import AsyncIterator, Collection, Mapping
from contextlib import asynccontextmanager
from functools import cache
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel
from pydantic.warnings import UnsupportedFieldAttributeWarning
from pydantic_core import ErrorDetails
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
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

ensure_runtime_env_loaded()

# isort: split

from fatebridge import __version__ as APP_VERSION  # noqa: E402
from fatebridge.core.ephemeris_runtime import configure_ephemeris_path  # noqa: E402

configure_ephemeris_path()
from fatebridge.application.delivery_flags import (  # noqa: E402
    FORMAT_FLAG_DESC,
    OutputFormat,
)
from fatebridge.application.discovery import (  # noqa: E402
    DiscoveryDetail,
    discover_specs,
)
from fatebridge.application.execution import (  # noqa: E402
    detect_unsupported_birth_time_controls,
    execute_with_receipt,
    run_tool,
)
from fatebridge.application.tool_catalog import all_catalog  # noqa: E402
from fatebridge.application.tool_spec import ServiceResult, ToolSpec  # noqa: E402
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
    rest_openapi_routes,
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


_REF_PREFIX = "#/components/schemas/"


def _rewrite_schema_refs(node: object, rename_map: Mapping[str, str]) -> object:
    if isinstance(node, dict):
        for key, value in node.items():
            if (
                key == "$ref"
                and isinstance(value, str)
                and value.startswith(_REF_PREFIX)
            ):
                target = value.removeprefix(_REF_PREFIX)
                renamed = rename_map.get(target)
                if renamed is not None:
                    node[key] = f"{_REF_PREFIX}{renamed}"
            else:
                _rewrite_schema_refs(value, rename_map)
    elif isinstance(node, list):
        for item in node:
            _rewrite_schema_refs(item, rename_map)
    return node


def _strip_formfeed_description(definition: ServiceResult) -> None:
    desc = definition.get("description")
    if isinstance(desc, str) and "\f" in desc:
        definition["description"] = desc.split("\f", 1)[0]


def _build_error_response_entry(status_code: int) -> ServiceResult:
    return {
        "description": http.HTTPStatus(status_code).phrase,
        "content": {
            "application/json": {
                "schema": {"$ref": f"{_REF_PREFIX}ErrorEnvelope"},
            }
        },
    }


def _strip_none_values(node: object) -> object:
    """Match FastAPI's jsonable_encoder(exclude_none=True) on generated schemas."""
    if isinstance(node, dict):
        return {k: _strip_none_values(v) for k, v in node.items() if v is not None}
    if isinstance(node, list):
        return [_strip_none_values(item) for item in node]
    return node


def _build_response_definitions(
    model: type[BaseModel],
) -> tuple[ServiceResult, dict[str, ServiceResult]]:
    from pydantic.json_schema import GenerateJsonSchema

    from fatebridge.core.schema_cache import model_core_schema_for_json_schema

    core = model_core_schema_for_json_schema(model)
    generator = GenerateJsonSchema(ref_template="#/components/schemas/{model}")
    field_mapping, definitions = generator.generate_definitions(
        inputs=[(model, "serialization", core)]
    )
    cleaned_defs: dict[str, ServiceResult] = {}
    for def_name, def_schema in definitions.items():
        _strip_formfeed_description(def_schema)
        cleaned = _strip_none_values(def_schema)
        if isinstance(cleaned, dict):
            cleaned_defs[str(def_name)] = cleaned
    root_schema = field_mapping[(model, "serialization")]
    del core, generator, field_mapping, definitions
    return root_schema, cleaned_defs


def _merge_component_schemas(
    schemas: dict[str, ServiceResult],
    paths: dict[str, ServiceResult],
    new_root: ServiceResult,
    new_defs: dict[str, ServiceResult],
) -> ServiceResult:
    """Merge serialization defs, disambiguating collisions as -Input / -Output."""
    existing_renames: dict[str, str] = {}
    new_renames: dict[str, str] = {}
    to_add: dict[str, ServiceResult] = {}
    for name, definition in new_defs.items():
        existing = schemas.get(name)
        if existing is None:
            to_add[name] = definition
            continue
        if existing == definition:
            continue
        input_name = f"{name}-Input"
        output_name = f"{name}-Output"
        if output_name in schemas and schemas[output_name] == definition:
            new_renames[name] = output_name
            continue
        if name not in existing_renames and input_name not in schemas:
            existing_renames[name] = input_name
            schemas[input_name] = schemas.pop(name)
        new_renames[name] = output_name
        to_add[output_name] = definition
    if existing_renames:
        _rewrite_schema_refs(schemas, existing_renames)
        _rewrite_schema_refs(paths, existing_renames)
    if new_renames:
        _rewrite_schema_refs(to_add, new_renames)
        _rewrite_schema_refs(new_root, new_renames)
    schemas.update(to_add)
    return new_root


class FateBridgeApi(FastAPI):
    _security_openapi_cache_key: tuple[bool, str] | None = None
    _security_openapi_schema: ServiceResult | None = None

    def _build_base_openapi(self) -> ServiceResult:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", category=UnsupportedFieldAttributeWarning)
            base: ServiceResult = get_openapi(
                title=self.title,
                version=self.version,
                description=self.description,
                routes=self.routes,
            )
        components: dict[str, ServiceResult] = base.setdefault("components", {})
        schemas: dict[str, ServiceResult] = components.setdefault("schemas", {})
        paths: dict[str, ServiceResult] = base.setdefault("paths", {})

        _, error_defs = _build_response_definitions(ErrorEnvelope)
        _merge_component_schemas(schemas, paths, {}, error_defs)

        for route_meta in rest_openapi_routes(self):
            path_item = paths.get(route_meta.route_path)
            if not isinstance(path_item, dict):
                continue
            post_op = path_item.get("post")
            if not isinstance(post_op, dict):
                continue
            responses: dict[str, ServiceResult] = post_op.setdefault("responses", {})
            output_model = route_meta.output_model_loader()
            if output_model is not None:
                root_schema, out_defs = _build_response_definitions(output_model)
                root_schema = _merge_component_schemas(
                    schemas, paths, root_schema, out_defs
                )
                responses["200"] = {
                    "description": "Successful Response",
                    "content": {
                        "text/markdown": {"schema": {"type": "string"}},
                        "application/json": {"schema": root_schema},
                    },
                }
                del out_defs, root_schema
            for code in route_meta.error_status_codes:
                responses[str(code)] = _build_error_response_entry(code)

        for path_item in paths.values():
            if not isinstance(path_item, dict):
                continue
            for op in path_item.values():
                if not isinstance(op, dict):
                    continue
                responses = op.setdefault("responses", {})
                responses["422"] = _build_error_response_entry(422)

        for unused_name in ("HTTPValidationError", "ValidationError"):
            schemas.pop(unused_name, None)

        gc.collect()
        return base

    def openapi(self) -> ServiceResult:
        """Describe middleware authentication without duplicating component schemas."""
        if self.openapi_schema is None:
            self.openapi_schema = self._build_base_openapi()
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
        base_components = self.openapi_schema.get("components", {})
        security_schemes = dict(base_components.get("securitySchemes", {}))
        security_schemes["APIKey"] = {
            "type": "apiKey",
            "in": "header",
            "name": API_KEY_AUTHENTICATOR.header_name,
        }
        components = {**base_components, "securitySchemes": security_schemes}
        base_paths: dict[str, ServiceResult] = self.openapi_schema["paths"]
        if API_KEY_AUTHENTICATOR.is_enabled:
            paths: dict[str, ServiceResult] = {}
            for path, operations in base_paths.items():
                if path in API_KEY_EXEMPT_PATHS:
                    paths[path] = operations
                else:
                    paths[path] = {
                        method: {**operation, "security": [{"APIKey": []}]}
                        for method, operation in operations.items()
                    }
        else:
            paths = base_paths
        schema: ServiceResult = {
            **self.openapi_schema,
            "components": components,
            "paths": paths,
        }
        self._security_openapi_cache_key = cache_key
        self._security_openapi_schema = schema
        return schema


@cache
def _get_mcp_http_app() -> Starlette:
    from fatebridge.mcp_server import create_mcp_http_app

    return create_mcp_http_app(
        families=get_mcp_families(),
        path="/mcp",
        apply_auth=False,
    )


class _LazyMcpHttpApp:
    """ASGI wrapper so Starlette mounts /mcp lazily without importing FastMCP eagerly."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await _get_mcp_http_app()(scope, receive, send)


@asynccontextmanager
async def _api_lifespan(api_app: FastAPI) -> AsyncIterator[None]:
    async with _get_mcp_http_app().router.lifespan_context(api_app):
        yield


app = FateBridgeApi(
    title="FateBridge API",
    description="API for FateBridge calculations across BaZi, divination, timing, and offline astrology charts with local ephemeris preference",
    version=APP_VERSION,
    lifespan=_api_lifespan,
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
    output_format: OutputFormat = "markdown",
) -> ServiceResult | str:
    outcome = await run_in_threadpool(
        run_tool,
        spec,
        request,
        include=include,
        fields=fields,
        as_of=as_of,
        output_format=output_format,
        executor=execute_with_receipt,
    )
    if outcome.failed:
        raise HTTPException(
            status_code=outcome.status_code,
            detail=_build_error_detail(outcome.payload),
        )
    if output_format == "markdown":
        from fatebridge.application.rendering import render_tool_output

        return render_tool_output(
            spec.name,
            outcome.payload,
            include=include,
            fields=fields,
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
    Route("/mcp", endpoint=_LazyMcpHttpApp(), methods=["GET", "POST", "DELETE"])
)


@app.get(
    "/api/tools",
    response_model=None,
    description=(
        "Capability manifest for agents and humans.\n\n"
        "Returns the same self-describing record as `fatebridge discover` for every\n"
        "catalog tool (2D intent x tradition routing index, parameters, types, surfaces,\n"
        "and family). Returns compact text/markdown by default; pass `?format=json` for\n"
        "raw canonical JSON. Derived from the central ToolSpec catalog."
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
    format: Annotated[OutputFormat, Query(description=FORMAT_FLAG_DESC)] = "markdown",
    _: None = Depends(DISCOVER_QUERY_GUARD),
) -> ServiceResult | Response:
    normalized_tools: list[str] | str | None
    if tools is None:
        normalized_tools = None
    else:
        flattened = [
            part.strip() for item in tools for part in item.split(",") if part.strip()
        ]
        normalized_tools = flattened or ""
    try:
        payload = await run_in_threadpool(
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
    if format == "markdown":
        from fatebridge.application.rendering import render_discovery_output

        return Response(
            content=render_discovery_output(payload).encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
        )
    return payload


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
