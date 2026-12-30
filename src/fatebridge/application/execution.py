"""Shared service execution, output validation and execution receipts."""

import json
import secrets
from collections.abc import Callable, Collection, Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from time import perf_counter

from pydantic import BaseModel, JsonValue, ValidationError

from fatebridge.application import run_metadata
from fatebridge.application.compute_limits import heavy_calculation_budget
from fatebridge.application.delivery_flags import CallControls, OutputFormat
from fatebridge.application.response_delivery import deliver_response
from fatebridge.application.run_metadata import receipt_read_clock
from fatebridge.application.tool_spec import (
    BoundServiceCall,
    OutputContractError,
    ServiceResult,
    ToolSpec,
    birth_time_rectifier_constraints,
)
from fatebridge.core.batch_cache import batch_cache_scope
from fatebridge.core.execution_context import (
    ExecutionOptions,
    active_default_omit_paths,
    call_clock,
    default_omit_scope,
    ephemeris_model_observation_scope,
)
from fatebridge.core.public_output import is_integrity_field, public_payload
from fatebridge.core.receipt_models import RunMetadata
from fatebridge.utils.errors import (
    DomainSourceError,
    ErrorEnvelope,
    ParameterError,
    handle_calculation_error,
)
from fatebridge.utils.runtime import (
    ensure_runtime_env_loaded,
    is_strict_output_validation_enabled,
)


@dataclass(frozen=True, kw_only=True)
class ToolRunOutcome:
    """Canonical execution, error-translation, and delivery result for one tool call."""

    payload: ServiceResult
    failed: bool
    status_code: int
    operation: str
    read_clock: bool = False


def _model_fields_set_tree(value: object) -> object:
    """Capture explicit field-presence recursively so cache keys respect model_fields_set."""
    if isinstance(value, BaseModel):
        nested = {
            name: _model_fields_set_tree(child)
            for name in sorted(type(value).model_fields)
            if isinstance(
                (child := getattr(value, name, None)), (BaseModel, Mapping, list, tuple)
            )
        }
        return {"__fields__": sorted(value.model_fields_set), **nested}
    if isinstance(value, Mapping):
        return {
            str(k): _model_fields_set_tree(v)
            for k, v in sorted(value.items(), key=lambda item: str(item[0]))
            if isinstance(v, (BaseModel, Mapping, list, tuple))
        }
    if isinstance(value, (list, tuple)):
        return [_model_fields_set_tree(item) for item in value]
    return None


def _request_cache_fingerprint(request: BaseModel) -> str:
    return json.dumps(
        {
            "values": request.model_dump(mode="json"),
            "fields_set": _model_fields_set_tree(request),
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def strict_output_validation_enabled() -> bool:
    """Read the opt-in flag for full output and domain validation."""
    return is_strict_output_validation_enabled()


def invoke_validated_service(
    spec: ToolSpec,
    request: BaseModel,
    *,
    strict_validation: bool | None = None,
) -> ServiceResult:
    """Run and validate a bound domain service call."""

    def invoke_service() -> ServiceResult:
        bound_call = BoundServiceCall(*spec.bind(request))
        return bound_call.service(
            *bound_call.positional_arguments, **bound_call.keyword_arguments
        )

    with heavy_calculation_budget().semaphore if spec.cpu_bound else nullcontext():
        result = invoke_service()
    strict = (
        strict_output_validation_enabled()
        if strict_validation is None
        else strict_validation
    )
    validate_output(spec, result, request=request, strict=strict)
    return result


BusinessCache = dict[
    tuple[object, ...],
    tuple[ServiceResult, tuple[str, ...], tuple[str, ...]],
]


def execute_with_receipt(
    spec: ToolSpec,
    request: BaseModel,
    *,
    options: ExecutionOptions | None = None,
    business_cache: BusinessCache | None = None,
) -> ServiceResult:
    """Run a validated request with a frozen clock and attach its execution receipt."""
    ensure_runtime_env_loaded()
    controls = options or ExecutionOptions()
    seed_was_generated = False
    replay_overrides: dict[str, JsonValue] = {}
    seed_policy = spec.random_seed_policy
    if seed_policy is not None and seed_policy.needs_seed(request):
        seed = getattr(request, seed_policy.field, None)
        if seed is None:
            seed = secrets.randbits(32)
            request = request.model_copy(update={seed_policy.field: seed})
            seed_was_generated = True
        replay_overrides[seed_policy.field] = seed

    with (
        call_clock(controls.as_of) as clock,
        batch_cache_scope(),
        ephemeris_model_observation_scope() as observed_ephe_models,
    ):
        clock_iso = clock.instant.isoformat().replace("+00:00", "Z")
        cacheable = business_cache is not None and not seed_was_generated
        omit_key = tuple(sorted(active_default_omit_paths() or ()))
        cache_key = (
            (spec.name, _request_cache_fingerprint(request), clock_iso, omit_key)
            if cacheable
            else None
        )
        started = perf_counter()

        def _attach_failure_replay_metadata(failure: ServiceResult) -> ServiceResult:
            if not replay_overrides or "run_metadata" in failure:
                return failure
            failure_elapsed_ms = (perf_counter() - started) * 1000
            try:
                failure_metadata = run_metadata.build_execution_metadata(
                    {},
                    tool_name=spec.name,
                    clock=clock,
                    elapsed_ms=failure_elapsed_ms,
                    generated_seed=seed_was_generated,
                    replay_overrides=replay_overrides,
                )
            except (
                Exception
            ):  # noqa: BLE001 - preserve replay seed even when receipt builder fails
                fallback_warnings: list[JsonValue] = []
                if clock.reads:
                    fallback_warnings.append("current_time_frozen")
                if seed_was_generated:
                    fallback_warnings.append("random_seed_generated")
                failure_metadata = {
                    "tool_name": spec.name,
                    "as_of": clock_iso,
                    "warnings": fallback_warnings,
                    "replay_overrides": dict(replay_overrides),
                }
                if clock.reads:
                    failure_metadata["clock_timezones"] = list(sorted(clock.reads))
            return {**failure, "run_metadata": failure_metadata}

        if (
            cache_key is not None
            and business_cache is not None
            and cache_key in business_cache
        ):
            cached_result, cached_reads, cached_ephe_models = business_cache[cache_key]
            result = dict(cached_result)
            for tz_name in cached_reads:
                if tz_name not in clock.reads:
                    clock.reads.append(tz_name)
            if cached_ephe_models:
                observed_ephe_models.update(cached_ephe_models)
        else:
            try:
                service_result = invoke_validated_service(spec, request)
            except Exception as exc:
                return _attach_failure_replay_metadata(
                    handle_calculation_error(
                        exc,
                        spec.operation_label_zh,
                        allowed_fields=spec.request_model.model_fields.keys(),
                        root_model=spec.request_model,
                    )
                )
            if result_is_error(service_result):
                return _attach_failure_replay_metadata(service_result)
            result = public_payload(service_result)
            if cache_key is not None and business_cache is not None:
                business_cache[cache_key] = (
                    result,
                    tuple(clock.reads),
                    tuple(sorted(observed_ephe_models)),
                )

        elapsed_ms = (perf_counter() - started) * 1000
        try:
            extra_warnings = (
                spec.metadata_warning_extractor(result, request)
                if spec.metadata_warning_extractor is not None
                else ()
            )
            metadata = run_metadata.build_execution_metadata(
                result,
                tool_name=spec.name,
                epistemic_class=spec.epistemic_class,
                clock=clock,
                elapsed_ms=elapsed_ms,
                generated_seed=seed_was_generated,
                replay_overrides=replay_overrides,
                observed_ephemeris_models=observed_ephe_models,
                extra_warnings=extra_warnings,
            )
            RunMetadata.model_validate(metadata, context={"full_result": True})
            return {**result, "run_metadata": metadata}
        except DomainSourceError as exc:
            return _attach_failure_replay_metadata(
                handle_calculation_error(
                    exc,
                    spec.operation_label_zh,
                    allowed_fields=spec.request_model.model_fields.keys(),
                    root_model=spec.request_model,
                )
            )
        except Exception as exc:
            failure = OutputContractError("执行元数据生成失败")
            failure.__cause__ = exc
            return _attach_failure_replay_metadata(
                handle_calculation_error(
                    failure,
                    spec.operation_label_zh,
                    allowed_fields=spec.request_model.model_fields.keys(),
                    root_model=spec.request_model,
                )
            )


def validate_output(
    spec: ToolSpec,
    result: ServiceResult,
    *,
    request: BaseModel | None = None,
    strict: bool = True,
) -> None:
    if result_is_error(result):
        try:
            error_envelope = ErrorEnvelope.model_validate(result, strict=True)
        except ValidationError as exc:
            raise OutputContractError("工具错误输出不符合公开契约") from exc
        if error_envelope.error is None or not error_envelope.error_code.strip():
            raise OutputContractError("工具错误输出缺少错误事实")
        return
    if result.get("status") != "partial" and any(
        field not in result or result[field] is None or result[field] == {}
        for field in spec.required_output_fields
    ):
        raise OutputContractError("完整工具输出缺少必需业务事实或仅有空对象")
    required_validator = spec.required_output_validator
    if required_validator is not None and request is not None:
        required_validator(spec, result, request)
    if not strict:
        return
    validated = None
    if spec.output_model is not None:
        try:
            validated = spec.output_model.model_validate(
                result, context={"full_result": True}
            )
        except ValidationError as exc:
            raise OutputContractError("工具输出不符合公开契约") from exc
        if validated.model_extra:
            unexpected = sorted(
                key for key in validated.model_extra if not is_integrity_field(key)
            )
            if unexpected:
                raise OutputContractError(
                    f"工具输出包含未在契约声明的顶层字段：{', '.join(unexpected)}"
                )
    if required_validator is not None and request is None:
        required_validator(spec, result, None)
    try:
        for validator in spec.output_validators:
            validator(spec, result, request, validated)
    except DomainSourceError:
        raise
    except ValueError as exc:
        raise OutputContractError("工具输出未通过领域校验") from exc


def result_is_error(result: ServiceResult) -> bool:
    """Classify the shared error envelope identically on REST, MCP and CLI."""
    return "error" in result


def detect_unsupported_birth_time_controls(
    request_model: type[BaseModel],
    tool_name: str,
    arguments: Mapping[str, object],
) -> ParameterError | None:
    """Return a structured ParameterError when birth_timed-only models receive unknown/window keys."""
    model_fields = request_model.model_fields
    unsupported_issues: list[dict[str, object]] = []
    for arg_key, arg_val in arguments.items():
        if not isinstance(arg_key, str) or arg_key in model_fields:
            continue
        if (
            arg_key == "birth_time_unknown" or arg_key.endswith("_birth_time_unknown")
        ) and arg_val is True:
            unsupported_issues.append(
                {
                    "path": arg_key,
                    "code": "birth_time_unknown_unsupported",
                    "message": f"工具 {tool_name} 仅支持已知出生时刻（birth_timed），不支持 {arg_key}=True",
                    "constraints": birth_time_rectifier_constraints("定盘"),
                }
            )
        elif (
            arg_key == "birth_time_window" or arg_key.endswith("_birth_time_window")
        ) and arg_val is not None:
            unsupported_issues.append(
                {
                    "path": arg_key,
                    "code": "birth_time_window_unsupported",
                    "message": f"工具 {tool_name} 不支持 {arg_key} 时间窗口",
                    "constraints": birth_time_rectifier_constraints("收窄时刻"),
                }
            )
    if unsupported_issues:
        return ParameterError(
            f"工具 {tool_name} 不支持未知出生时刻或出生时间窗口",
            unsupported_issues,
        )
    return None


def run_tool(
    spec: ToolSpec,
    arguments: BaseModel | Mapping[str, object] | None = None,
    *,
    include: list[str] | None = None,
    fields: list[str] | None = None,
    as_of: str | None = None,
    output_format: OutputFormat = "markdown",
    options: ExecutionOptions | None = None,
    executor: Callable[..., ServiceResult] | None = None,
    business_cache: BusinessCache | None = None,
    suppress_default_metadata_keys: Collection[str] = (),
) -> ToolRunOutcome:
    """Canonical pipeline: controls/request validation -> execution -> delivery."""
    ensure_runtime_env_loaded()
    try:
        controls = CallControls.model_validate(
            {
                "include": include,
                "fields": fields,
                "as_of": options.as_of if options is not None else as_of,
                "format": output_format,
            }
        )
    except (ValidationError, ParameterError) as exc:
        failure = handle_calculation_error(
            exc,
            spec.operation_label_zh,
            allowed_fields=CallControls.model_fields.keys(),
            root_model=CallControls,
        )
        return ToolRunOutcome(
            payload=failure,
            failed=True,
            status_code=int(failure.get("status_code", 500)),
            operation=spec.operation_label_zh,
        )

    resolved_options = (
        options if options is not None else ExecutionOptions(as_of=controls.as_of)
    )

    try:
        if isinstance(arguments, spec.request_model):
            request = arguments
        elif isinstance(arguments, BaseModel):
            request = spec.request_model.model_validate(
                arguments.model_dump(exclude_unset=True)
            )
        else:
            if isinstance(arguments, Mapping):
                unsupported = detect_unsupported_birth_time_controls(
                    spec.request_model, spec.name, arguments
                )
                if unsupported is not None:
                    raise unsupported
            request = spec.request_model.model_validate(
                dict(arguments) if arguments else {}
            )
        target_executor = executor or execute_with_receipt
        has_payload_unomit = any(
            view.unomit_when_payload is not None
            for view in (spec.omit_views or {}).values()
        )
        omit_paths = (
            spec.effective_omit_paths(request)
            if (
                not controls.include
                and not controls.fields
                and not is_strict_output_validation_enabled()
                and spec.default_omit
                and not has_payload_unomit
            )
            else None
        )
        with default_omit_scope(omit_paths):
            if business_cache is not None:
                result = target_executor(
                    spec,
                    request,
                    options=resolved_options,
                    business_cache=business_cache,
                )
            else:
                result = target_executor(
                    spec,
                    request,
                    options=resolved_options,
                )
    except Exception as exc:  # noqa: BLE001 - canonical surface error boundary
        failure = handle_calculation_error(
            exc,
            spec.operation_label_zh,
            allowed_fields=spec.request_model.model_fields.keys(),
            root_model=spec.request_model,
        )
        return ToolRunOutcome(
            payload=failure,
            failed=True,
            status_code=int(failure.get("status_code", 500)),
            operation=spec.operation_label_zh,
        )

    failed = result_is_error(result)
    raw_meta = result.get("run_metadata")
    read_clock = isinstance(raw_meta, Mapping) and receipt_read_clock(raw_meta)
    try:
        delivered = deliver_response(
            result,
            spec=spec,
            request=request,
            include=controls.include,
            fields=controls.fields,
            failed=failed,
            suppress_default_metadata_keys=suppress_default_metadata_keys,
        )
    except Exception as exc:  # noqa: BLE001 - canonical surface error boundary
        failure = handle_calculation_error(
            exc,
            spec.operation_label_zh,
            allowed_fields=spec.request_model.model_fields.keys(),
            root_model=spec.request_model,
        )
        status_code = int(failure.get("status_code", 500))
        if isinstance(raw_meta, Mapping):
            actionable_meta: dict[str, JsonValue] = {}
            for key in ("replay_overrides", "warnings", "clock_timezones"):
                val = raw_meta.get(key)
                if val:
                    actionable_meta[key] = val
            if read_clock and "as_of" in raw_meta:
                actionable_meta["as_of"] = raw_meta["as_of"]
            if actionable_meta:
                failure = deliver_response(
                    {**failure, "run_metadata": actionable_meta},
                    spec=spec,
                    request=request,
                    failed=True,
                    suppress_default_metadata_keys=suppress_default_metadata_keys,
                )
        return ToolRunOutcome(
            payload=failure,
            failed=True,
            status_code=status_code,
            operation=spec.operation_label_zh,
            read_clock=read_clock,
        )

    return ToolRunOutcome(
        payload=delivered,
        failed=failed,
        status_code=int(result.get("status_code", 500)) if failed else 200,
        operation=spec.operation_label_zh,
        read_clock=read_clock,
    )


def run_guarded_operation(
    operation: str,
    action: Callable[[], ServiceResult],
    *,
    allowed_fields: Collection[str] | None = None,
    root_model: type[BaseModel] | None = None,
) -> ToolRunOutcome:
    """Execute a non-tool operation (e.g., batch) under the shared error boundary."""
    try:
        payload = action()
    except Exception as exc:  # noqa: BLE001 - canonical surface error boundary
        failure = handle_calculation_error(
            exc,
            operation,
            allowed_fields=allowed_fields,
            root_model=root_model,
        )
        return ToolRunOutcome(
            payload=failure,
            failed=True,
            status_code=int(failure.get("status_code", 500)),
            operation=operation,
        )
    if result_is_error(payload):
        return ToolRunOutcome(
            payload=payload,
            failed=True,
            status_code=int(payload.get("status_code", 500)),
            operation=operation,
        )
    return ToolRunOutcome(
        payload=payload,
        failed=False,
        status_code=200,
        operation=operation,
    )
