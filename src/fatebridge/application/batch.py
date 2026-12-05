"""Stateless multi-subject, multi-tool batch execution shared across transports."""

from __future__ import annotations

import difflib
import json
from collections.abc import Mapping, Sequence
from copy import deepcopy
from datetime import datetime, timezone
from typing import Annotated, Any, Literal, cast

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    GetJsonSchemaHandler,
    JsonValue,
    field_validator,
    model_validator,
)
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import PydanticCustomError, core_schema

from fatebridge.application.execution import BusinessCache, run_tool
from fatebridge.application.run_metadata import receipt_read_clock
from fatebridge.application.subject_mapping import (
    AnalysisContext,
    SubjectProfile,
    _parse_context_aware_datetime,
    resolve_call_arguments,
    resolve_call_with_clock,
)
from fatebridge.application.tool_spec import ToolSpec
from fatebridge.core.batch_cache import batch_cache_scope
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.core.public_output import AUDIT_VIEW_NAME
from fatebridge.utils.errors import (
    ParameterError,
    error_response_payload,
    handle_calculation_error,
    unknown_tool_error,
)
from fatebridge.utils.runtime import ensure_runtime_env_loaded

MAX_BATCH_CALLS = 64
MIN_HOIST_BYTES = 128

__all__ = [
    "MAX_BATCH_CALLS",
    "MIN_HOIST_BYTES",
    "AnalysisContext",
    "BatchCall",
    "BatchRequest",
    "SubjectProfile",
    "_parse_context_aware_datetime",
    "execute_batch",
    "resolve_call_arguments",
]


class _NullToEmptyDict:
    """Allow null or object in JSON Schema and normalize null to {} before dict validation."""

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        inner = handler(source_type)
        return core_schema.no_info_before_validator_function(
            lambda v: {} if v is None else v,
            inner,
        )

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema_: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        json_schema = handler(core_schema_)
        schema_type = json_schema.get("type")
        if schema_type == "object":
            updated = dict(json_schema)
            updated["type"] = ["object", "null"]
            return updated
        return {"anyOf": [json_schema, {"type": "null"}]}


class BatchCall(BaseModel):
    """Single tool invocation inside a batch request."""

    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    tool: str = Field(min_length=1, description="工具名")
    subject: str | None = Field(default=None, description="单对象键")
    subjects: list[str] | None = Field(
        default=None, min_length=1, description="多对象键"
    )
    arguments: Annotated[dict[str, object], _NullToEmptyDict] = Field(
        default_factory=dict, description="工具参数"
    )
    include: list[str] | None = Field(default=None, strict=True)
    fields: list[str] | None = Field(default=None, strict=True)

    @field_validator("id")
    @classmethod
    def _validate_non_blank_id(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise PydanticCustomError(
                "invalid_call_id",
                "calls[].id 不能为空白字符串",
                {"path": "id"},
            )
        return value

    @model_validator(mode="after")
    def _reject_conflicting_subjects(self) -> BatchCall:
        if self.subject is not None and self.subjects is not None:
            raise PydanticCustomError(
                "conflicting_subject_fields",
                "subject 与 subjects 不能同时指定",
                {"path": "subjects"},
            )
        return self


class BatchRequest(BaseModel):
    """Stateless multi-subject, multi-tool batch execution request."""

    model_config = ConfigDict(extra="forbid")

    subjects: Annotated[dict[str, SubjectProfile], _NullToEmptyDict] = Field(
        default_factory=dict, description="共享对象档案字典，供 calls 引用"
    )
    context: AnalysisContext | None = Field(
        default=None,
        description="跨工具共享的问事/分析时刻与地点上下文，按目标工具契约自动映射",
    )
    defaults: Annotated[dict[str, object], _NullToEmptyDict] = Field(
        default_factory=dict,
        description="跨工具共享默认参数，按目标工具输入模型字段自动过滤",
    )
    calls: list[BatchCall] = Field(
        min_length=1,
        max_length=MAX_BATCH_CALLS,
        description="要顺序执行的计算调用列表（1-64 条）",
    )
    as_of: str | None = Field(
        default=None,
        description="冻结整批计算的当前时刻（含时区的 ISO 8601 字符串）",
    )
    stop_on_error: bool = Field(
        default=False, description="为真时遇首个工具调用失败即停止执行后续调用"
    )

    @field_validator("as_of")
    @classmethod
    def _validate_as_of(cls, value: str | None) -> str | None:
        return ExecutionOptions.aware_timestamp(value)

    @model_validator(mode="after")
    def _reject_duplicate_call_ids(self) -> BatchRequest:
        seen: set[str] = set()
        for idx, call in enumerate(self.calls):
            if call.id is None:
                continue
            if call.id in seen:
                raise PydanticCustomError(
                    "duplicate_call_id",
                    f"calls[{idx}].id 与前序调用重复: {call.id}",
                    {"path": f"calls.{idx}.id"},
                )
            seen.add(call.id)
        return self


def _validate_defaults(
    specs_by_name: Mapping[str, ToolSpec], request: BatchRequest
) -> None:
    if not request.defaults:
        return
    known_specs = [
        specs_by_name[call.tool] for call in request.calls if call.tool in specs_by_name
    ]
    if not known_specs:
        return
    valid_fields = {
        field_name
        for spec in known_specs
        for field_name in spec.request_model.model_fields
    }
    sorted_valid = sorted(valid_fields)
    issues: list[dict[str, object]] = []
    for key in request.defaults:
        if key not in valid_fields:
            suggestions = difflib.get_close_matches(key, sorted_valid, n=5, cutoff=0.5)
            issue: dict[str, object] = {
                "path": f"defaults.{key}",
                "code": "unused_default_argument",
                "message": f"defaults.{key} 未匹配本批次任何调用的输入字段",
            }
            if suggestions:
                issue["constraints"] = {"suggestions": suggestions}
            issues.append(issue)
    if issues:
        raise ParameterError("批量请求包含未匹配任何调用的 defaults 参数", issues)


def _hoist_shared_blocks(results: list[JsonValue]) -> dict[str, JsonValue]:
    """Deterministically hoist byte-identical repeated top-level blocks (>=128 B) via JSON Pointer $ref."""
    occurrences: dict[str, list[tuple[dict[str, JsonValue], str]]] = {}
    first_values: dict[str, tuple[str, JsonValue]] = {}

    for entry in results:
        if not isinstance(entry, dict) or not entry.get("ok"):
            continue
        payload = entry.get("result")
        if not isinstance(payload, dict):
            continue
        for key, value in payload.items():
            if (
                key == "run_metadata"
                or not isinstance(value, (dict, list))
                or not value
            ):
                continue
            canonical = json.dumps(
                value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            if len(canonical.encode("utf-8")) < MIN_HOIST_BYTES:
                continue
            if canonical not in occurrences:
                occurrences[canonical] = []
                first_values[canonical] = (key, value)
            occurrences[canonical].append((payload, key))

    shared: dict[str, JsonValue] = {}
    for canonical, targets in occurrences.items():
        if len(targets) < 2:
            continue
        base_key, value = first_values[canonical]
        shared_id = base_key
        suffix = 2
        while shared_id in shared:
            shared_id = f"{base_key}_{suffix}"
            suffix += 1
        shared[shared_id] = value
        escaped_id = shared_id.replace("~", "~0").replace("/", "~1")
        ref_obj: dict[str, JsonValue] = {"$ref": f"#/shared/{escaped_id}"}
        for payload, key in targets:
            payload[key] = dict(ref_obj)
    return shared


def _validate_subject_references(request: BatchRequest) -> None:
    available = sorted(request.subjects)
    issues: list[dict[str, object]] = []
    for call_index, call in enumerate(request.calls):
        if call.subject is not None and call.subject not in request.subjects:
            issues.append(
                {
                    "path": f"calls.{call_index}.subject",
                    "code": "unknown_subject",
                    "message": f"未知对象引用: {call.subject}",
                    "constraints": {"available": available},
                }
            )
        if call.subjects is not None:
            for subject_index, ref in enumerate(call.subjects):
                if ref not in request.subjects:
                    issues.append(
                        {
                            "path": f"calls.{call_index}.subjects.{subject_index}",
                            "code": "unknown_subject",
                            "message": f"未知对象引用: {ref}",
                            "constraints": {"available": available},
                        }
                    )
    if issues:
        raise ParameterError("批量请求包含未知的 subject 引用", issues)


def _resolve_batch_call_ids(calls: Sequence[BatchCall]) -> list[str]:
    explicit = {call.id for call in calls if call.id is not None}
    used: set[str] = set(explicit)
    resolved: list[str] = []
    for idx, call in enumerate(calls):
        if call.id is not None:
            resolved.append(call.id)
            continue
        candidate = f"{call.tool}#{idx}"
        if candidate in used:
            suffix = 1
            while f"{candidate}_{suffix}" in used:
                suffix += 1
            candidate = f"{candidate}_{suffix}"
        used.add(candidate)
        resolved.append(candidate)
    return resolved


def _resolve_dot_path(
    root: JsonValue,
    path: str,
    *,
    arg_path: str,
    ref_id: str,
) -> JsonValue:
    segments = path.split(".")
    if not path or any(not seg or seg.strip() != seg for seg in segments):
        raise ParameterError(
            f"$from 引用路径无效: {path!r}",
            [
                {
                    "path": arg_path,
                    "code": "unresolved_call_reference",
                    "constraints": {"reference_id": ref_id, "reference_path": path},
                }
            ],
        )
    current: object = root
    for seg in segments:
        if isinstance(current, Mapping):
            if seg not in current:
                raise ParameterError(
                    f"引用调用 {ref_id!r} 的结果中不存在路径 {path!r}",
                    [
                        {
                            "path": arg_path,
                            "code": "unresolved_call_reference",
                            "constraints": {
                                "reference_id": ref_id,
                                "reference_path": path,
                                "missing_segment": seg,
                            },
                        }
                    ],
                )
            current = current[seg]
        elif isinstance(current, list):
            if not seg.isdigit() or (len(seg) > 1 and seg.startswith("0")):
                raise ParameterError(
                    f"列表索引段 {seg!r} 无效（路径 {path!r}）",
                    [
                        {
                            "path": arg_path,
                            "code": "unresolved_call_reference",
                            "constraints": {
                                "reference_id": ref_id,
                                "reference_path": path,
                                "invalid_index": seg,
                            },
                        }
                    ],
                )
            idx = int(seg)
            if idx < 0 or idx >= len(current):
                raise ParameterError(
                    f"列表索引 {idx} 超出范围（路径 {path!r}）",
                    [
                        {
                            "path": arg_path,
                            "code": "unresolved_call_reference",
                            "constraints": {
                                "reference_id": ref_id,
                                "reference_path": path,
                                "index": idx,
                                "length": len(current),
                            },
                        }
                    ],
                )
            current = current[idx]
        else:
            raise ParameterError(
                f"路径 {path!r} 无法继续索引非对象/非列表字段 {seg!r}",
                [
                    {
                        "path": arg_path,
                        "code": "unresolved_call_reference",
                        "constraints": {
                            "reference_id": ref_id,
                            "reference_path": path,
                            "missing_segment": seg,
                        },
                    }
                ],
            )
    return deepcopy(cast(JsonValue, current))


def _resolve_value_references(
    value: object,
    *,
    arg_path: str,
    executed_results: Mapping[str, tuple[bool, JsonValue]],
    known_call_ids: frozenset[str],
) -> object:
    if isinstance(value, Mapping):
        if "$from" in value:
            if set(value.keys()) != {"$from", "path"}:
                raise ParameterError(
                    "$from 引用对象必须仅包含 '$from' 与 'path' 字段",
                    [{"path": arg_path, "code": "unresolved_call_reference"}],
                )
            ref_id = value["$from"]
            ref_path = value["path"]
            if (
                not isinstance(ref_id, str)
                or not ref_id.strip()
                or not isinstance(ref_path, str)
                or not ref_path.strip()
            ):
                raise ParameterError(
                    "$from 与 path 必须为非空字符串",
                    [{"path": arg_path, "code": "unresolved_call_reference"}],
                )
            if ref_id not in executed_results:
                reason = (
                    "forward_reference"
                    if ref_id in known_call_ids
                    else "unknown_call_id"
                )
                raise ParameterError(
                    f"无法解析对调用 {ref_id!r} 的 $from 引用（{reason}）",
                    [
                        {
                            "path": arg_path,
                            "code": "unresolved_call_reference",
                            "constraints": {
                                "reference_id": ref_id,
                                "reason": reason,
                                "available": sorted(executed_results),
                            },
                        }
                    ],
                )
            ok, prior_payload = executed_results[ref_id]
            if not ok:
                raise ParameterError(
                    f"依赖调用 {ref_id!r} 执行失败，无法解析 $from 引用",
                    [
                        {
                            "path": arg_path,
                            "code": "dependency_call_failed",
                            "constraints": {
                                "dependency_id": ref_id,
                                "reference_path": ref_path,
                            },
                        }
                    ],
                )
            return _resolve_dot_path(
                prior_payload, ref_path, arg_path=arg_path, ref_id=ref_id
            )
        return {
            k: _resolve_value_references(
                v,
                arg_path=f"{arg_path}.{k}",
                executed_results=executed_results,
                known_call_ids=known_call_ids,
            )
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [
            _resolve_value_references(
                item,
                arg_path=f"{arg_path}.{idx}",
                executed_results=executed_results,
                known_call_ids=known_call_ids,
            )
            for idx, item in enumerate(value)
        ]
    return deepcopy(value)


def _resolve_call_from_references(
    arguments: Mapping[str, object],
    *,
    executed_results: Mapping[str, tuple[bool, JsonValue]],
    known_call_ids: frozenset[str],
) -> dict[str, object]:
    return {
        key: _resolve_value_references(
            val,
            arg_path=f"arguments.{key}",
            executed_results=executed_results,
            known_call_ids=known_call_ids,
        )
        for key, val in arguments.items()
    }


def execute_batch(
    specs_by_name: Mapping[str, ToolSpec],
    request: BatchRequest,
    hoist_shared: bool = True,
) -> dict[str, JsonValue]:
    """Validate subject references and execute batch calls under one frozen clock."""
    ensure_runtime_env_loaded()
    _validate_subject_references(request)
    _validate_defaults(specs_by_name, request)
    shared_as_of = (
        request.as_of
        if request.as_of is not None
        else datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    allowed_tools = set(specs_by_name)
    results: list[JsonValue] = []
    succeeded = 0
    failed = 0
    emit_batch_as_of = request.as_of is not None
    business_cache: BusinessCache = {}
    resolved_call_ids = _resolve_batch_call_ids(request.calls)
    known_call_ids = frozenset(resolved_call_ids)
    executed_results: dict[str, tuple[bool, JsonValue]] = {}

    with batch_cache_scope():
        for call, call_id in zip(request.calls, resolved_call_ids, strict=True):
            spec = specs_by_name.get(call.tool)
            if spec is None:
                failed += 1
                executed_results[call_id] = (False, None)
                unknown_payload = unknown_tool_error(
                    call.tool, allowed_tools
                ).as_result()
                results.append(
                    {
                        "id": call_id,
                        "tool": call.tool,
                        "ok": False,
                        "error": cast(
                            JsonValue,
                            error_response_payload(unknown_payload, call.tool),
                        ),
                    }
                )
                if request.stop_on_error:
                    break
                continue

            try:
                piped_args = _resolve_call_from_references(
                    call.arguments,
                    executed_results=executed_results,
                    known_call_ids=known_call_ids,
                )
                resolved_args, call_as_of = resolve_call_with_clock(
                    spec,
                    call,
                    subjects=request.subjects,
                    defaults=request.defaults,
                    context=request.context,
                    explicit_arguments=piped_args,
                )
                normalized_call_as_of = ExecutionOptions.aware_timestamp(call_as_of)
            except Exception as exc:  # noqa: BLE001 - isolate per-call failures
                failed += 1
                executed_results[call_id] = (False, None)
                failure = handle_calculation_error(
                    exc,
                    spec.operation_label_zh,
                    allowed_fields=spec.request_model.model_fields.keys(),
                    root_model=spec.request_model,
                )
                results.append(
                    {
                        "id": call_id,
                        "tool": call.tool,
                        "ok": False,
                        "error": cast(
                            JsonValue,
                            error_response_payload(failure, spec.operation_label_zh),
                        ),
                    }
                )
                if request.stop_on_error:
                    break
                continue

            uses_shared_clock = (
                normalized_call_as_of is None or normalized_call_as_of == shared_as_of
            )
            outcome = run_tool(
                spec,
                resolved_args,
                include=call.include,
                fields=call.fields,
                as_of=normalized_call_as_of or shared_as_of,
                business_cache=business_cache,
                suppress_default_metadata_keys=(
                    ("tool_name", "as_of") if uses_shared_clock else ("tool_name",)
                ),
            )
            if outcome.failed:
                failed += 1
                executed_results[call_id] = (False, None)
                results.append(
                    {
                        "id": call_id,
                        "tool": call.tool,
                        "ok": False,
                        "error": cast(
                            JsonValue,
                            error_response_payload(outcome.payload, outcome.operation),
                        ),
                    }
                )
                if request.stop_on_error:
                    break
                continue

            if not emit_batch_as_of and uses_shared_clock:
                raw_meta = outcome.payload.get("run_metadata")
                if outcome.read_clock or (
                    isinstance(raw_meta, Mapping)
                    and (receipt_read_clock(raw_meta) or "as_of" in raw_meta)
                ):
                    emit_batch_as_of = True
                elif call.include and any(
                    item
                    in {
                        "*",
                        AUDIT_VIEW_NAME,
                        "run_metadata",
                        "run_metadata.*",
                        "run_metadata.as_of",
                    }
                    for item in call.include
                ):
                    emit_batch_as_of = True

            succeeded += 1
            executed_results[call_id] = (True, outcome.payload)
            results.append(
                {
                    "id": call_id,
                    "tool": call.tool,
                    "ok": True,
                    "result": outcome.payload,
                }
            )

    status: Literal["ok", "partial_error", "error"]
    if failed == 0:
        status = "ok"
    elif succeeded == 0:
        status = "error"
    else:
        status = "partial_error"

    shared = _hoist_shared_blocks(results) if hoist_shared else {}
    payload: dict[str, JsonValue] = {
        "status": status,
        **({"as_of": shared_as_of} if emit_batch_as_of else {}),
        "succeeded": succeeded,
        "failed": failed,
        "results": results,
    }
    if shared:
        payload["shared"] = shared
    return payload
