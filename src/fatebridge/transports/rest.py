"""Register calculation routes with live FastAPI annotations."""

import copy
import inspect
import json
import logging
import warnings
from collections import OrderedDict
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass
from typing import Annotated, Protocol
from weakref import WeakKeyDictionary

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, JsonValue
from pydantic.warnings import UnsupportedFieldAttributeWarning
from starlette.concurrency import run_in_threadpool

from fatebridge.application.batch import BatchRequest, execute_batch
from fatebridge.application.batch_models import BatchResponse
from fatebridge.application.delivery_flags import (
    FIELDS_FLAG_DESC,
    FORMAT_FLAG_DESC,
    INCLUDE_FLAG_DESC,
    CallControls,
    OutputFormat,
)
from fatebridge.application.discovery import DiscoveryQuery
from fatebridge.application.execution import run_guarded_operation
from fatebridge.application.tool_spec import ServiceResult, ToolSpec
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.runtime import (
    get_aa1996_manifest,
    get_auto_download_ephemeris,
    get_de440_solar_dir,
    get_de441_dir,
    get_home_env_key,
    get_solar_spk_file,
    get_vsop2013_manifest,
    is_strict_output_validation_enabled,
)

logger = logging.getLogger(__name__)

REST_RESERVED_FIELDS = set(CallControls.model_fields)
CALC_ALLOWED_QUERY_PARAMS = tuple(CallControls.model_fields)


def _require_allowed_query_params(
    allowed_fields: tuple[str, ...],
    *,
    multi_value_fields: tuple[str, ...] = (),
) -> Callable[[Request], None]:
    allowed = set(allowed_fields)
    allowed_list = list(allowed_fields)
    multi_allowed = set(multi_value_fields)

    def _validate_query_params(http_request: Request) -> None:
        unexpected = [
            name for name in http_request.query_params.keys() if name not in allowed
        ]
        issues: list[dict[str, object]] = [
            {
                "path": name,
                "code": "extra_forbidden",
                "message": "Extra inputs are not permitted",
                "constraints": {"allowed_fields": allowed_list},
            }
            for name in unexpected
        ]
        for name in dict.fromkeys(http_request.query_params.keys()):
            if name in allowed and name not in multi_allowed:
                if len(http_request.query_params.getlist(name)) > 1:
                    issues.append(
                        {
                            "path": name,
                            "code": "duplicate_query_param",
                            "message": f"Query parameter '{name}' must not be repeated",
                        }
                    )
        if not issues:
            return
        failure = ParameterError("请求参数无效", issues).as_result()
        raise HTTPException(
            status_code=int(failure["status_code"]),
            detail=failure,
        )

    return _validate_query_params


_CALC_QUERY_GUARD = _require_allowed_query_params(
    CALC_ALLOWED_QUERY_PARAMS,
    multi_value_fields=("include", "fields"),
)
_BATCH_QUERY_GUARD = _require_allowed_query_params(("format",))
DISCOVER_ALLOWED_QUERY_PARAMS = (*DiscoveryQuery.model_fields, "format")
DISCOVER_QUERY_GUARD = _require_allowed_query_params(
    DISCOVER_ALLOWED_QUERY_PARAMS,
    multi_value_fields=("tools",),
)


class RestCalculationExecutor(Protocol):
    async def __call__(
        self,
        spec: ToolSpec,
        request: BaseModel,
        *,
        include: list[str] | None = None,
        fields: list[str] | None = None,
        as_of: str | None = None,
        output_format: OutputFormat = "markdown",
    ) -> ServiceResult | str: ...


def register_rest(
    app: FastAPI,
    specs: list[ToolSpec],
    *,
    execute_service: RestCalculationExecutor,
) -> None:
    """Mount the catalog's HTTP calculation routes."""
    for spec in specs:
        register_rest_route(app, spec, spec.rest_path, execute_service)


_RESPONSE_CACHE_MAX_ENTRIES = 1024
_RESPONSE_CACHE_MAX_BYTES = 32 * 1024 * 1024
_RESPONSE_CACHE_MAX_ITEM_BYTES = 1024 * 1024
_AUDIT_INCLUDE_FLAGS = frozenset({"*", "audit", "run_metadata"})
_RESPONSE_CACHE: OrderedDict[tuple[object, ...], tuple[bytes, str]] = OrderedDict()
_RESPONSE_CACHE_BYTES = 0


def _touches_audit_or_receipt(paths: Sequence[str] | None) -> bool:
    if not paths:
        return False
    for path in paths:
        if path in _AUDIT_INCLUDE_FLAGS or path.startswith(("audit.", "run_metadata.")):
            return True
    return False


def _fields_set_signature(value: object) -> object:
    if isinstance(value, BaseModel):
        nested = tuple(
            (name, _fields_set_signature(getattr(value, name, None)))
            for name in sorted(type(value).model_fields)
            if isinstance(getattr(value, name, None), (BaseModel, dict, list, tuple))
        )
        return (
            tuple(sorted(value.model_fields_set)),
            nested,
        )
    if isinstance(value, dict):
        return tuple(
            (k, _fields_set_signature(v))
            for k, v in value.items()
            if isinstance(v, (BaseModel, dict, list, tuple))
        )
    if isinstance(value, (list, tuple)):
        return tuple(_fields_set_signature(item) for item in value)
    return None


def _build_http_cache_key(
    route_path: str, orig_call: object, kwargs: dict[str, object]
) -> tuple[object, ...] | None:
    if getattr(orig_call, "_fb_has_random_seed", False):
        return None
    req = kwargs.get("request")
    if not isinstance(req, BaseModel):
        return None
    if isinstance(req, BatchRequest):
        if req.as_of is None:
            return None
        seeded_tools = getattr(orig_call, "_fb_seeded_tools", ())
        for call in req.calls:
            if seeded_tools and call.tool in seeded_tools:
                return None
            if _touches_audit_or_receipt(call.include) or _touches_audit_or_receipt(
                call.fields
            ):
                return None
        include_key: tuple[str, ...] = ()
        fields_key: tuple[str, ...] = ()
        as_of_key: str = req.as_of
        q_fmt = kwargs.get("format")
        format_key = str(q_fmt) if q_fmt in ("markdown", "json") else req.format
    else:
        raw_as_of = kwargs.get("as_of")
        if not isinstance(raw_as_of, str) or not raw_as_of:
            return None
        raw_include = kwargs.get("include")
        if isinstance(raw_include, list) and _touches_audit_or_receipt(raw_include):
            return None
        raw_fields = kwargs.get("fields")
        if isinstance(raw_fields, list) and _touches_audit_or_receipt(raw_fields):
            return None
        include_key = tuple(raw_include) if isinstance(raw_include, list) else ()
        fields_key = tuple(raw_fields) if isinstance(raw_fields, list) else ()
        as_of_key = raw_as_of
        q_fmt = kwargs.get("format")
        format_key = str(q_fmt) if q_fmt in ("markdown", "json") else "markdown"
    from fatebridge.core import de440_solar, ephemeris_runtime
    from fatebridge.core.ephemeris_runtime import (
        configured_ephemeris_path,
        ephemeris_generation,
    )
    from fatebridge.core.jpl_ephemeris import configured_jpl_file
    from fatebridge.core.solar_model_policy import solar_model_policy

    return (
        route_path,
        id(orig_call),
        req.model_dump_json(),
        _fields_set_signature(req),
        as_of_key,
        include_key,
        fields_key,
        format_key,
        is_strict_output_validation_enabled(),
        ephemeris_generation(),
        de440_solar.cache_generation(),
        configured_ephemeris_path(),
        configured_jpl_file(),
        solar_model_policy(),
        get_home_env_key(),
        get_de440_solar_dir(),
        get_de441_dir(),
        get_solar_spk_file(),
        get_aa1996_manifest(),
        get_vsop2013_manifest(),
        get_auto_download_ephemeris(),
        id(ephemeris_runtime.swe),
        logger.isEnabledFor(logging.INFO),
    )


@dataclass(frozen=True)
class RestOpenApiRouteMeta:
    """Lazy OpenAPI response metadata registered without creating dead ModelFields."""

    route_path: str
    output_model_loader: Callable[[], type[BaseModel] | None]
    error_status_codes: tuple[int, ...] = (400, 401, 422, 500, 503, 504)


_REST_OPENAPI_META: WeakKeyDictionary[FastAPI, list[RestOpenApiRouteMeta]] = (
    WeakKeyDictionary()
)


def rest_openapi_routes(app: FastAPI) -> tuple[RestOpenApiRouteMeta, ...]:
    """Return lazy OpenAPI response metadata registered on the given FastAPI app."""
    return tuple(_REST_OPENAPI_META.get(app, ()))


def _record_openapi_route(app: FastAPI, meta: RestOpenApiRouteMeta) -> None:
    _REST_OPENAPI_META.setdefault(app, []).append(meta)


class _DirectJsonAPIRoute(APIRoute):
    """Serialize str responses as text/markdown and dict responses as application/json with format-keyed caching."""

    def get_route_handler(
        self,
    ) -> Callable[[Request], Coroutine[object, object, Response]]:
        orig_dependant = self.dependant
        orig_call = orig_dependant.call
        assert orig_call is not None
        route_path = self.path

        async def _encoded_call(**kwargs: object) -> Response:
            global _RESPONSE_CACHE_BYTES
            cache_key = _build_http_cache_key(route_path, orig_call, kwargs)
            if cache_key is not None:
                cached = _RESPONSE_CACHE.get(cache_key)
                if cached is not None:
                    cached_bytes, cached_media = cached
                    _RESPONSE_CACHE.move_to_end(cache_key)
                    return Response(content=cached_bytes, media_type=cached_media)
            payload = await orig_call(**kwargs)
            if isinstance(payload, Response):
                return payload
            if isinstance(payload, str):
                body_bytes = payload.encode("utf-8")
                media_type = "text/markdown; charset=utf-8"
            else:
                body_bytes = _encode_json_bytes(payload)
                media_type = "application/json"
            if (
                cache_key is not None
                and len(body_bytes) <= _RESPONSE_CACHE_MAX_ITEM_BYTES
            ):
                old_entry = _RESPONSE_CACHE.pop(cache_key, None)
                if old_entry is not None:
                    _RESPONSE_CACHE_BYTES -= len(old_entry[0])
                _RESPONSE_CACHE[cache_key] = (body_bytes, media_type)
                _RESPONSE_CACHE_BYTES += len(body_bytes)
                while (
                    len(_RESPONSE_CACHE) > _RESPONSE_CACHE_MAX_ENTRIES
                    or _RESPONSE_CACHE_BYTES > _RESPONSE_CACHE_MAX_BYTES
                ):
                    _, evicted = _RESPONSE_CACHE.popitem(last=False)
                    _RESPONSE_CACHE_BYTES -= len(evicted[0])
            return Response(content=body_bytes, media_type=media_type)

        dependant_copy = copy.copy(orig_dependant)
        dependant_copy.call = _encoded_call
        self.dependant = dependant_copy
        try:
            inner_handler = super().get_route_handler()
        finally:
            self.dependant = orig_dependant

        built = False

        async def _handler(request: Request) -> Response:
            nonlocal built
            if not built:
                with warnings.catch_warnings():
                    warnings.simplefilter(
                        "ignore", category=UnsupportedFieldAttributeWarning
                    )
                    for body_parameter in orig_dependant.body_params:
                        body_parameter._type_adapter.rebuild()
                built = True
            return await inner_handler(request)

        return _handler


def register_rest_route(
    app: FastAPI,
    spec: ToolSpec,
    route_path: str,
    execute_service: RestCalculationExecutor,
) -> None:
    """Bind one tool's body model and the shared output controls to a POST route."""
    # note (FastAPI): A reserved field in the body would hide the matching query parameter.
    reserved_fields = REST_RESERVED_FIELDS.intersection(spec.request_model.model_fields)
    if reserved_fields:
        raise ValueError(
            f"Tool '{spec.name}' request model has reserved field name(s) "
            f"{reserved_fields}; these collide with REST output-shaping query params."
        )

    async def calculation_route(
        request: BaseModel,
        *,
        include: Annotated[
            list[str] | None, Query(description=INCLUDE_FLAG_DESC)
        ] = None,
        fields: Annotated[list[str] | None, Query(description=FIELDS_FLAG_DESC)] = None,
        as_of: str | None = None,
        format: Annotated[
            OutputFormat, Query(description=FORMAT_FLAG_DESC)
        ] = "markdown",
        _: None = Depends(_CALC_QUERY_GUARD),
    ) -> ServiceResult | str:
        if logger.isEnabledFor(logging.INFO):
            logger.info("Processing %s request", spec.name)
        return await execute_service(
            spec,
            request,
            include=include,
            fields=fields,
            as_of=as_of,
            output_format=format,
        )

    calculation_route.__name__ = f"rest_{spec.name}"
    calculation_route.__doc__ = spec.summary
    setattr(
        calculation_route,
        "_fb_has_random_seed",
        spec.random_seed_policy is not None,
    )
    calculation_route.__annotations__["request"] = spec.request_model
    for parameter_name, definition in ExecutionOptions.model_fields.items():
        annotation = definition.annotation
        assert annotation is not None
        calculation_route.__annotations__[parameter_name] = Annotated[
            annotation, Query(description=definition.description)
        ]
    # note (FastAPI): Keep the concrete body annotation and defaults shared with execution options.
    route_signature = inspect.signature(calculation_route)
    setattr(
        calculation_route,
        "__signature__",
        route_signature.replace(
            parameters=[
                (
                    parameter.replace(
                        default=ExecutionOptions.model_fields[parameter.name].default
                    )
                    if parameter.name in ExecutionOptions.model_fields
                    else parameter
                )
                for parameter in route_signature.parameters.values()
            ],
            return_annotation=inspect.Signature.empty,
        ),
    )

    app.router.add_api_route(
        route_path,
        calculation_route,
        methods=["POST"],
        name=f"rest_{spec.name}",
        operation_id=spec.name,
        summary=spec.name.replace("_", " ").capitalize(),
        response_model=None,
        route_class_override=_DirectJsonAPIRoute,
    )
    _record_openapi_route(
        app,
        RestOpenApiRouteMeta(
            route_path=route_path,
            output_model_loader=lambda s=spec: s.output_model,  # type: ignore[misc]
        ),
    )


def _encode_json_bytes(payload: object) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("utf-8")


def register_batch_route(app: FastAPI, specs: list[ToolSpec]) -> None:
    """Mount POST /api/batch for stateless multi-subject, multi-tool execution."""
    specs_by_name = {spec.name: spec for spec in specs}
    seeded_tools = frozenset(
        spec.name for spec in specs if spec.random_seed_policy is not None
    )

    async def batch_route(
        request: BatchRequest,
        *,
        format: Annotated[
            OutputFormat | None, Query(description=FORMAT_FLAG_DESC)
        ] = None,
        _: None = Depends(_BATCH_QUERY_GUARD),
    ) -> dict[str, JsonValue] | str:
        effective_format: OutputFormat = (
            format if format is not None else request.format
        )
        outcome = await run_in_threadpool(
            run_guarded_operation,
            "batch",
            lambda: execute_batch(specs_by_name, request),
            allowed_fields=BatchRequest.model_fields.keys(),
            root_model=BatchRequest,
        )
        if outcome.failed:
            raise HTTPException(
                status_code=outcome.status_code,
                detail=outcome.payload,
            )
        if effective_format == "markdown":
            from fatebridge.application.rendering import render_batch_output

            raw_subjects = {k: v.model_dump() for k, v in request.subjects.items()}
            raw_context = (
                request.context.model_dump() if request.context is not None else None
            )
            return render_batch_output(
                outcome.payload,
                subjects=raw_subjects,
                context=raw_context,
            )
        return outcome.payload

    setattr(batch_route, "_fb_seeded_tools", seeded_tools)

    app.router.add_api_route(
        "/api/batch",
        batch_route,
        methods=["POST"],
        name="rest_batch",
        operation_id="run_batch",
        summary="Run batch calculations",
        description=(
            "Stateless multi-subject, multi-tool batch execution. "
            "Maps shared subjects and defaults to each tool's contract, "
            "executes calls under one frozen as_of clock, and isolates per-call errors."
        ),
        response_model=None,
        route_class_override=_DirectJsonAPIRoute,
    )
    _record_openapi_route(
        app,
        RestOpenApiRouteMeta(
            route_path="/api/batch",
            output_model_loader=lambda: BatchResponse,
        ),
    )
