"""Stateless multi-subject, multi-tool batch execution shared across transports."""

from __future__ import annotations

import difflib
import json
from collections.abc import Mapping, Sequence
from copy import deepcopy
from datetime import date, datetime, timezone
from typing import Annotated, Any, Literal, cast

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    GetJsonSchemaHandler,
    JsonValue,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import PydanticCustomError, core_schema

from fatebridge.application.batch_models import MAX_BATCH_CALLS
from fatebridge.application.delivery_flags import FORMAT_FLAG_DESC, OutputFormat
from fatebridge.application.execution import BusinessCache, run_tool
from fatebridge.application.location_clock import (
    _parse_context_aware_datetime,
    _strip_schema_titles,
)
from fatebridge.application.response_delivery import _path_matches_omit_pattern
from fatebridge.application.run_metadata import receipt_read_clock
from fatebridge.application.subject_mapping import (
    _is_date_clock_target,
    _resolve_effective_subject_fields,
    _subject_key_prefixes_for_call,
    _unwrap_list_item_model,
    resolve_call_arguments,
    resolve_call_with_clock,
)
from fatebridge.application.subject_models import (
    AnalysisContext,
    SubjectProfile,
)
from fatebridge.application.tool_spec import ToolSpec, registered_lunar_converter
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

MIN_HOIST_BYTES = 128
_INT_ADAPTER: TypeAdapter[int] = TypeAdapter(int)
_LUNAR_ISSUE_PATH_MAP: Mapping[str, str] = {
    "lunar_year": "birth_year",
    "lunar_month": "birth_month",
    "lunar_day": "birth_day",
    "is_leap_month": "birth_is_leap_month",
}
_LUNAR_ALIGN_TRIGGER_FIELDS: tuple[str, ...] = (
    "hour",
    "minute",
    "second",
    "time",
    "time_window",
    "time_unknown",
    "timezone",
    "utc_offset",
    "place",
    "longitude",
    "latitude",
)
_BATCH_AS_OF_INCLUDES: frozenset[str] = frozenset(
    {
        "*",
        AUDIT_VIEW_NAME,
        "run_metadata",
        "run_metadata.*",
        "run_metadata.as_of",
    }
)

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


def _ref_error(
    message: str,
    arg_path: str,
    *,
    code: str = "unresolved_call_reference",
    constraints: Mapping[str, object] | None = None,
    **kw: object,
) -> ParameterError:
    issue: dict[str, object] = {"path": arg_path, "code": code}
    merged = {**(constraints or {}), **kw}
    if merged:
        issue["constraints"] = merged
    return ParameterError(message, [issue])


def _failed_entry(
    call_id: str, tool: str, failure: Mapping[str, object], operation: str
) -> dict[str, JsonValue]:
    err = error_response_payload(dict(failure), operation)
    return {"id": call_id, "tool": tool, "ok": False, "error": cast(JsonValue, err)}


class _NullToEmptyDict:
    """Allow null or object in JSON Schema and normalize null to {} before dict validation."""

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        return core_schema.no_info_before_validator_function(
            lambda v: {} if v is None else v, handler(source_type)
        )

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema_: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        s = handler(core_schema_)
        if "anyOf" in s:
            return s
        return {"anyOf": [s, {"type": "null"}]}


class BatchCall(BaseModel):
    """Batch call."""

    model_config = ConfigDict(
        extra="forbid",
        revalidate_instances="never",
        json_schema_extra=_strip_schema_titles,
    )

    id: str | None = None
    tool: str = Field(min_length=1)
    subject: str | None = None
    subjects: list[str] | None = Field(default=None, min_length=1)
    arguments: Annotated[dict[str, object], _NullToEmptyDict] = Field(
        default_factory=dict,
        description="参数；{'$from':'<id>','path':'<dot>'}",
    )
    include: list[str] | None = Field(default=None, strict=True)
    fields: list[str] | None = Field(default=None, strict=True)

    @field_validator("id")
    @classmethod
    def _validate_non_blank_id(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise PydanticCustomError(
                "invalid_call_id", "calls[].id 不能为空白字符串", {"path": "id"}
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
    """Batch request."""

    model_config = ConfigDict(extra="forbid")

    subjects: Annotated[dict[str, SubjectProfile], _NullToEmptyDict] = Field(
        default_factory=dict
    )
    context: AnalysisContext | None = None
    defaults: Annotated[dict[str, object], _NullToEmptyDict] = Field(
        default_factory=dict
    )
    calls: list[BatchCall] = Field(min_length=1, max_length=MAX_BATCH_CALLS)
    as_of: str | None = None
    stop_on_error: bool = False
    hoist_shared: bool = True
    format: OutputFormat = Field(default="markdown", description=FORMAT_FLAG_DESC)

    @field_validator("as_of")
    @classmethod
    def _validate_as_of(cls, value: str | None) -> str | None:
        return ExecutionOptions.aware_timestamp(value)

    @model_validator(mode="after")
    def _reject_duplicate_call_ids(self) -> BatchRequest:
        seen: set[str] = set()
        for idx, call in enumerate(self.calls):
            if call.id is not None:
                if call.id in seen:
                    raise PydanticCustomError(
                        "duplicate_call_id",
                        f"calls[{idx}].id 与前序调用重复: {call.id}",
                        {"path": f"calls.{idx}.id"},
                    )
                seen.add(call.id)
        return self


def _contains_from_reference(value: object) -> bool:
    if isinstance(value, Mapping):
        return "$from" in value or any(
            _contains_from_reference(v) for v in value.values()
        )
    if isinstance(value, list):
        return any(_contains_from_reference(item) for item in value)
    return False


def _validate_defaults(
    specs_by_name: Mapping[str, ToolSpec], request: BatchRequest
) -> None:
    if not request.defaults:
        return
    ref_issues: list[dict[str, object]] = [
        {
            "path": f"defaults.{key}",
            "code": "unsupported_reference_in_defaults",
            "message": f"defaults.{key} 不支持使用 $from 引用，请将 $from 放入 calls[].arguments",
        }
        for key, value in request.defaults.items()
        if _contains_from_reference(value)
    ]
    if ref_issues:
        raise ParameterError("defaults 不支持 $from 跨调用引用", ref_issues)
    known = [specs_by_name[c.tool] for c in request.calls if c.tool in specs_by_name]
    if not known:
        return
    valid = {f for s in known for f in s.request_model.model_fields}
    sorted_valid = sorted(valid)
    issues: list[dict[str, object]] = []
    for key in request.defaults:
        if key not in valid:
            sugg = difflib.get_close_matches(key, sorted_valid, n=5, cutoff=0.5)
            issue: dict[str, object] = {
                "path": f"defaults.{key}",
                "code": "unused_default_argument",
                "message": f"defaults.{key} 未匹配本批次任何调用的输入字段",
            }
            if sugg:
                issue["constraints"] = {"suggestions": sugg}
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
            canon = json.dumps(
                value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            if len(canon.encode("utf-8")) < MIN_HOIST_BYTES:
                continue
            occurrences.setdefault(canon, []).append((payload, key))
            first_values.setdefault(canon, (key, value))

    shared: dict[str, JsonValue] = {}
    for canon, targets in occurrences.items():
        if len(targets) < 2:
            continue
        base_key, value = first_values[canon]
        shared_id, suffix = base_key, 2
        while shared_id in shared:
            shared_id = f"{base_key}_{suffix}"
            suffix += 1
        shared[shared_id] = value
        ref_obj = {
            "$ref": f"#/shared/{shared_id.replace('~', '~0').replace('/', '~1')}"
        }
        for payload, key in targets:
            payload[key] = dict(ref_obj)
    return shared


def _call_subject_keys(call: BatchCall) -> list[str]:
    if call.subjects is not None:
        return list(call.subjects)
    return [call.subject] if call.subject is not None else []


def _validate_subject_references(request: BatchRequest) -> None:
    avail = sorted(request.subjects)
    issues: list[dict[str, object]] = [
        {
            "path": path,
            "code": "unknown_subject",
            "message": f"未知对象引用: {ref}",
            "constraints": {"available": avail},
        }
        for idx, call in enumerate(request.calls)
        for path, ref in (
            [(f"calls.{idx}.subject", call.subject)]
            if call.subject is not None
            else (
                [
                    (f"calls.{idx}.subjects.{si}", r)
                    for si, r in enumerate(call.subjects)
                ]
                if call.subjects is not None
                else []
            )
        )
        if ref not in request.subjects
    ]
    if issues:
        raise ParameterError("批量请求包含未知的 subject 引用", issues)


def _resolve_batch_call_ids(calls: Sequence[BatchCall]) -> list[str]:
    used = {call.id for call in calls if call.id is not None}
    resolved: list[str] = []
    for idx, call in enumerate(calls):
        if call.id is not None:
            resolved.append(call.id)
            continue
        cid, suffix = f"{call.tool}#{idx}", 1
        while cid in used:
            cid = f"{call.tool}#{idx}_{suffix}"
            suffix += 1
        used.add(cid)
        resolved.append(cid)
    return resolved


def _omitted_view_hint(
    root: JsonValue,
    path: str,
    prior_spec: ToolSpec | None,
) -> str | None:
    if prior_spec is not None:
        for view_name, view in prior_spec.omit_views.items():
            if any(_path_matches_omit_pattern(path, p) for p in view.paths):
                return view_name
    if isinstance(root, Mapping):
        meta = root.get("run_metadata")
        if isinstance(meta, Mapping):
            omitted_views = meta.get("omitted_views")
            if (
                isinstance(omitted_views, Mapping)
                and AUDIT_VIEW_NAME in omitted_views
                and (path == "run_metadata" or path.startswith("run_metadata."))
            ):
                return AUDIT_VIEW_NAME
    return None


def _resolve_dot_path(
    root: JsonValue,
    path: str,
    *,
    arg_path: str,
    ref_id: str,
    prior_spec: ToolSpec | None = None,
    prior_fields: Sequence[str] | None = None,
) -> JsonValue:
    segments = path.split(".")
    if not path or any(not seg or seg.strip() != seg for seg in segments):
        raise _ref_error(
            f"$from 引用路径无效: {path!r}",
            arg_path,
            reference_id=ref_id,
            reference_path=path,
        )
    cur: object = root
    for seg in segments:
        if isinstance(cur, Mapping):
            if seg not in cur:
                hint_view = _omitted_view_hint(root, path, prior_spec)
                if hint_view is not None:
                    raise _ref_error(
                        f"引用调用 {ref_id!r} 的路径 {path!r} 默认已被省略（视图 {hint_view!r}），请在该前置调用添加 include=[{hint_view!r}]",
                        arg_path,
                        reference_id=ref_id,
                        reference_path=path,
                        missing_segment=seg,
                        omitted_view=hint_view,
                        required_include=[hint_view],
                    )
                available = sorted(str(k) for k in cur.keys())
                suggestions = difflib.get_close_matches(seg, available, n=5, cutoff=0.4)
                extra_kw: dict[str, object] = {
                    "reference_id": ref_id,
                    "reference_path": path,
                    "missing_segment": seg,
                }
                msg = f"引用调用 {ref_id!r} 的结果中不存在路径 {path!r}"
                if available:
                    extra_kw["available"] = available
                if suggestions:
                    extra_kw["suggestions"] = suggestions
                if prior_fields:
                    extra_kw["prior_fields"] = list(prior_fields)
                    msg += "（前置调用使用了 fields 投影，可能裁掉了该字段）"
                raise _ref_error(msg, arg_path, constraints=extra_kw)
            cur = cur[seg]
        elif isinstance(cur, list):
            if not seg.isdigit() or (len(seg) > 1 and seg.startswith("0")):
                hint = (
                    "列表索引应使用纯数字点号段（如 '.0.id'，不要使用 '[0]' 方括号）"
                    if "[" in seg or "]" in seg
                    else "列表路径应使用纯数字点号索引（如 '.0.field'）"
                )
                extra_list_kw: dict[str, object] = {
                    "reference_id": ref_id,
                    "reference_path": path,
                    "invalid_index": seg,
                    "length": len(cur),
                    "hint": hint,
                }
                if cur and isinstance(cur[0], Mapping):
                    extra_list_kw["item_keys"] = sorted(str(k) for k in cur[0].keys())
                raise _ref_error(
                    f"列表索引段 {seg!r} 无效（路径 {path!r}；{hint}）",
                    arg_path,
                    constraints=extra_list_kw,
                )
            idx = int(seg)
            if not 0 <= idx < len(cur):
                raise _ref_error(
                    f"列表索引 {idx} 超出范围（路径 {path!r}）",
                    arg_path,
                    reference_id=ref_id,
                    reference_path=path,
                    index=idx,
                    length=len(cur),
                )
            cur = cur[idx]
        else:
            raise _ref_error(
                f"路径 {path!r} 无法继续索引非对象/非列表字段 {seg!r}",
                arg_path,
                reference_id=ref_id,
                reference_path=path,
                missing_segment=seg,
            )
    return deepcopy(cast(JsonValue, cur))


def _resolve_value_references(
    value: object,
    *,
    arg_path: str,
    executed: Mapping[str, tuple[bool, JsonValue]],
    known_ids: frozenset[str],
    executed_specs: Mapping[str, ToolSpec] | None = None,
    executed_fields: Mapping[str, Sequence[str] | None] | None = None,
) -> object:
    if isinstance(value, Mapping):
        if "$from" in value:
            if set(value.keys()) != {"$from", "path"}:
                raise _ref_error(
                    "$from 引用对象必须仅包含 '$from' 与 'path' 字段", arg_path
                )
            ref_id, ref_path = value["$from"], value["path"]
            if (
                not isinstance(ref_id, str)
                or not ref_id.strip()
                or not isinstance(ref_path, str)
                or not ref_path.strip()
            ):
                raise _ref_error("$from 与 path 必须为非空字符串", arg_path)
            if ref_id not in executed:
                reason = (
                    "forward_reference" if ref_id in known_ids else "unknown_call_id"
                )
                raise _ref_error(
                    f"无法解析对调用 {ref_id!r} 的 $from 引用（{reason}）",
                    arg_path,
                    reference_id=ref_id,
                    reason=reason,
                    available=sorted(executed),
                )
            ok, prior = executed[ref_id]
            if not ok:
                raise _ref_error(
                    f"依赖调用 {ref_id!r} 执行失败，无法解析 $from 引用",
                    arg_path,
                    code="dependency_call_failed",
                    dependency_id=ref_id,
                    reference_path=ref_path,
                )
            resolved_val = _resolve_dot_path(
                prior,
                ref_path,
                arg_path=arg_path,
                ref_id=ref_id,
                prior_spec=executed_specs.get(ref_id) if executed_specs else None,
                prior_fields=executed_fields.get(ref_id) if executed_fields else None,
            )
            if (
                resolved_val is None
                and isinstance(prior, Mapping)
                and prior.get("status") == "partial"
            ):
                extra: dict[str, object] = {
                    "dependency_id": ref_id,
                    "reference_path": ref_path,
                    "upstream_status": "partial",
                }
                if isinstance(prior.get("candidates"), list):
                    extra["candidates"] = prior["candidates"]
                raise _ref_error(
                    f"依赖调用 {ref_id!r} 返回 status='partial'，路径 {ref_path!r} 为 null（需先根据候选结果消歧）",
                    arg_path,
                    code="partial_dependency_value",
                    constraints=extra,
                )
            return resolved_val
        return {
            k: _resolve_value_references(
                v,
                arg_path=f"{arg_path}.{k}",
                executed=executed,
                known_ids=known_ids,
                executed_specs=executed_specs,
                executed_fields=executed_fields,
            )
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [
            _resolve_value_references(
                item,
                arg_path=f"{arg_path}.{i}",
                executed=executed,
                known_ids=known_ids,
                executed_specs=executed_specs,
                executed_fields=executed_fields,
            )
            for i, item in enumerate(value)
        ]
    return deepcopy(value)


def _remap_lunar_error(
    key: str,
    message: str,
    raw_issues: object,
) -> ParameterError:
    items = raw_issues if isinstance(raw_issues, Sequence) else ()
    remapped = [
        {
            **issue,
            "path": (
                f"subjects.{key}."
                f"{_LUNAR_ISSUE_PATH_MAP.get(str(issue.get('path') or ''), str(issue.get('path') or 'birth_calendar'))}"
            ),
        }
        for issue in items
        if isinstance(issue, Mapping)
    ]
    return ParameterError(
        message,
        remapped
        or [
            {
                "path": f"subjects.{key}.birth_calendar",
                "code": "invalid_lunar_options",
            }
        ],
    )


def _convert_lunar_profile(
    key: str,
    profile: SubjectProfile,
    tz: str,
    *,
    converter: object,
    lunar_spec: ToolSpec | None,
    shared_as_of: str,
    business_cache: BusinessCache,
) -> tuple[Mapping[str, object] | None, ParameterError | None]:
    assert (
        profile.birth_year is not None
        and profile.birth_month is not None
        and profile.birth_day is not None
    )
    if callable(converter):
        try:
            converted = cast(
                Mapping[str, object],
                converter(
                    profile.birth_year,
                    profile.birth_month,
                    profile.birth_day,
                    is_leap_month=profile.birth_is_leap_month,
                    timezone=tz,
                ),
            )
        except ParameterError as err:
            return None, _remap_lunar_error(key, str(err), err.issues)
    elif lunar_spec is not None:
        outcome = run_tool(
            lunar_spec,
            {
                "lunar_year": profile.birth_year,
                "lunar_month": profile.birth_month,
                "lunar_day": profile.birth_day,
                "is_leap_month": profile.birth_is_leap_month,
                "timezone": tz,
            },
            as_of=shared_as_of,
            business_cache=business_cache,
        )
        if outcome.failed:
            return None, _remap_lunar_error(
                key,
                str(outcome.payload.get("error") or "农历生日换算失败"),
                outcome.payload.get("issues"),
            )
        converted = outcome.payload
    else:
        return None, ParameterError(
            "当前工具目录未加载农历换算器，无法自动换算 birth_calendar='lunar'",
            [
                {
                    "path": f"subjects.{key}.birth_calendar",
                    "code": "lunar_converter_unavailable",
                }
            ],
        )

    if converted.get("status") == "partial":
        return None, ParameterError(
            "出生农历日期位于闰月年份且未指定 birth_is_leap_month，存在多个同名日期候选",
            [
                {
                    "path": f"subjects.{key}.birth_is_leap_month",
                    "code": "ambiguous_lunar_leap_month",
                    "constraints": {"candidates": converted.get("candidates")},
                }
            ],
        )
    return converted, None


def _resolve_lunar_subjects(
    specs_by_name: Mapping[str, ToolSpec],
    subjects: dict[str, SubjectProfile],
    *,
    shared_as_of: str,
    business_cache: BusinessCache,
    defaults: Mapping[str, object] | None = None,
) -> tuple[
    dict[str, SubjectProfile],
    dict[str, ParameterError],
    dict[str, tuple[date, str]],
    dict[str, ParameterError],
]:
    """Expand any lunar SubjectProfile into solar Y/M/D without importing domain code."""
    if not any(p.birth_calendar == "lunar" for p in subjects.values()):
        return subjects, {}, {}, {}
    from fatebridge.utils.timezones import align_overseas_lunar_solar_date

    lunar_spec = next(
        (
            spec
            for spec in specs_by_name.values()
            if spec.rest_path == "/api/calendar/lunar-to-solar"
        ),
        None,
    )
    converter = registered_lunar_converter()
    default_tz = defaults.get("birth_timezone") if defaults else None
    default_tz_str = (
        default_tz.strip()
        if isinstance(default_tz, str) and default_tz.strip()
        else None
    )
    resolved_subjects = dict(subjects)
    subject_errors: dict[str, ParameterError] = {}
    lunar_base_dates: dict[str, tuple[date, str]] = {}
    lunar_align_errors: dict[str, ParameterError] = {}

    for key, profile in subjects.items():
        if profile.birth_calendar != "lunar":
            continue
        tz = (
            profile.birth_timezone
            or (
                profile._resolved_place.timezone
                if profile._resolved_place is not None
                else None
            )
            or profile.birth_utc_offset
            or default_tz_str
            or "Asia/Shanghai"
        )
        converted, err = _convert_lunar_profile(
            key,
            profile,
            tz,
            converter=converter,
            lunar_spec=lunar_spec,
            shared_as_of=shared_as_of,
            business_cache=business_cache,
        )
        if err is not None or converted is None:
            assert err is not None
            subject_errors[key] = err
            continue

        solar_year = converted["solar_year"]
        solar_month = converted["solar_month"]
        solar_day = converted["solar_day"]
        solar_date = converted["solar_date"]
        assert (
            isinstance(solar_year, int)
            and isinstance(solar_month, int)
            and isinstance(solar_day, int)
            and isinstance(solar_date, str)
        )
        base_solar = date(solar_year, solar_month, solar_day)
        lunar_base_dates[key] = (base_solar, tz)
        try:
            aligned = align_overseas_lunar_solar_date(
                base_solar,
                tz,
                hour=profile.birth_hour,
                minute=profile.birth_minute,
                second=profile.birth_second,
                time_text=profile.birth_time,
                time_window=profile.birth_time_window,
                unknown=bool(profile.birth_time_unknown),
                explicit_offset=profile.birth_utc_offset,
                tz_field=f"subjects.{key}.birth_timezone",
                window_field=f"subjects.{key}.birth_time_window",
            )
        except ParameterError as align_err:
            lunar_align_errors[key] = align_err
            aligned = base_solar
        updated = profile.model_copy(
            update={
                "birth_year": aligned.year,
                "birth_month": aligned.month,
                "birth_day": aligned.day,
                "birth_date": aligned.isoformat(),
                "birth_calendar": "solar",
                "birth_is_leap_month": None,
            }
        )
        updated._resolved_place = profile._resolved_place
        updated._place_filled = set(profile._place_filled)
        resolved_subjects[key] = updated
    return resolved_subjects, subject_errors, lunar_base_dates, lunar_align_errors


def _coerce_pydantic_int(raw: object) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        return _INT_ADAPTER.validate_python(raw)
    except ValidationError:
        return None


def _place_timezone_from_mapping(
    mapping: Mapping[str, object], place_field: str
) -> str | None:
    from fatebridge.utils.places import resolve_birth_place_context

    raw_place = mapping.get(place_field)
    if (
        isinstance(raw_place, str)
        and raw_place.strip()
        and raw_place.strip() != "未提供"
    ):
        return resolve_birth_place_context(raw_place.strip()).timezone
    return None


def _resolve_lunar_eff_tz(
    mapping: Mapping[str, object],
    *,
    tz_field: str,
    place_field: str,
    fields_set: Mapping[str, object],
    fallback_tz: str,
    primary_args: Mapping[str, object] | None = None,
) -> str:
    from fatebridge.utils.places import DEFAULT_BIRTH_TIMEZONE

    raw_tz = mapping.get(tz_field)
    eff_tz: str | None = (
        raw_tz.strip() if isinstance(raw_tz, str) and raw_tz.strip() else None
    )
    if eff_tz is None:
        eff_tz = _place_timezone_from_mapping(mapping, place_field)
    if eff_tz is None and primary_args is not None:
        p1_raw_tz = primary_args.get("birth_timezone")
        if isinstance(p1_raw_tz, str) and p1_raw_tz.strip():
            eff_tz = p1_raw_tz.strip()
        else:
            eff_tz = _place_timezone_from_mapping(primary_args, "birth_place")
    if eff_tz is None:
        eff_tz = DEFAULT_BIRTH_TIMEZONE if tz_field in fields_set else fallback_tz
    return str(eff_tz)


def _inject_inherited_second(
    mapping: Mapping[str, object],
    *,
    orig_prof: SubjectProfile | None,
    sec_field: str,
    time_field: str,
    fields_set: Mapping[str, object],
    piped_args: Mapping[str, object] | None = None,
) -> Mapping[str, object]:
    if (
        sec_field not in fields_set
        and orig_prof is not None
        and orig_prof.birth_second is not None
        and (
            piped_args is None
            or (sec_field not in piped_args and time_field not in piped_args)
        )
    ):
        return {**mapping, sec_field: orig_prof.birth_second}
    return mapping


def _apply_solar_date_fields(
    target: dict[str, object],
    solar_date: date,
    *,
    prefix: str,
    stem: str,
    piped: Mapping[str, object] | None = None,
) -> None:
    if piped is None:
        for comp, val in (
            ("year", solar_date.year),
            ("month", solar_date.month),
            ("day", solar_date.day),
        ):
            key = f"{prefix}{stem}{comp}"
            if key in target:
                target[key] = val
        date_key = f"{prefix}{stem}date"
        if date_key in target:
            target[date_key] = solar_date.isoformat()
        return

    for comp, val in (
        ("year", solar_date.year),
        ("month", solar_date.month),
        ("day", solar_date.day),
    ):
        key = f"{prefix}{stem}{comp}"
        if key in target and piped.get(key) is None:
            target[key] = val
    date_key = f"{prefix}{stem}date"
    if date_key in target and not any(
        piped.get(f"{prefix}{stem}{c}") is not None for c in ("year", "month", "day")
    ):
        target[date_key] = solar_date.isoformat()


def _realign_nested_lunar_dict(
    ref_key: str,
    item_dict: dict[str, object],
    item_fields: Mapping[str, object],
    *,
    lunar_base_dates: Mapping[str, tuple[date, str]],
    subjects: Mapping[str, SubjectProfile],
) -> dict[str, object]:
    if ref_key not in lunar_base_dates:
        return item_dict
    from fatebridge.utils.timezones import align_overseas_lunar_from_mapping

    base_solar, base_tz = lunar_base_dates[ref_key]
    eff_tz = _resolve_lunar_eff_tz(
        item_dict,
        tz_field="birth_timezone",
        place_field="birth_place",
        fields_set=item_fields,
        fallback_tz=base_tz,
    )
    has_clock = (
        "birth_hour" in item_fields
        or "birth_timezone" in item_fields
        or "birth_time" in item_fields
    )
    if has_clock:
        align_data = _inject_inherited_second(
            item_dict,
            orig_prof=subjects.get(ref_key),
            sec_field="birth_second",
            time_field="birth_time",
            fields_set=item_fields,
        )
        aligned = align_overseas_lunar_from_mapping(
            base_solar,
            eff_tz,
            align_data,
            prefix="",
            stem="birth_",
            tz_field="birth_timezone",
        )
    else:
        aligned = base_solar
    updated = dict(item_dict)
    _apply_solar_date_fields(updated, aligned, prefix="", stem="birth_")
    return updated


def _restore_analysis_context_lunar_date(
    resolved_args: dict[str, object],
    *,
    pfx: str,
    stem: str,
    base_solar: date,
    eff_prof: SubjectProfile | None,
    piped: Mapping[str, object],
) -> None:
    from fatebridge.utils.timezones import coerce_integral_clock_int

    if eff_prof is None or (
        eff_prof.birth_year,
        eff_prof.birth_month,
        eff_prof.birth_day,
    ) == (base_solar.year, base_solar.month, base_solar.day):
        return
    cur_y = resolved_args.get(f"{pfx}{stem}year")
    cur_m = resolved_args.get(f"{pfx}{stem}month")
    cur_d = resolved_args.get(f"{pfx}{stem}day")
    cur_date = resolved_args.get(f"{pfx}{stem}date")
    if (
        cur_y is not None
        and cur_m is not None
        and cur_d is not None
        and all(
            f"{pfx}{stem}{c}" in piped
            or coerce_integral_clock_int(val) == getattr(eff_prof, f"birth_{c}")
            for c, val in (("year", cur_y), ("month", cur_m), ("day", cur_d))
        )
    ):
        for comp, val in (
            ("year", base_solar.year),
            ("month", base_solar.month),
            ("day", base_solar.day),
        ):
            if f"{pfx}{stem}{comp}" not in piped:
                resolved_args[f"{pfx}{stem}{comp}"] = val
    elif (
        cur_date is not None
        and f"{pfx}{stem}date" not in piped
        and cur_date == eff_prof.birth_date
    ):
        resolved_args[f"{pfx}{stem}date"] = base_solar.isoformat()


def _is_explicit_lunar_clockless(
    spec: ToolSpec,
    orig_prof: SubjectProfile | None,
    eff_prof: SubjectProfile | None,
    resolved_args: Mapping[str, object],
    piped: Mapping[str, object],
    *,
    pfx: str,
    stem: str,
) -> bool:
    cal_field = f"{pfx}{stem}calendar"
    return bool(
        spec.batch_policy.preserve_lunar_calendar_when_clockless
        and orig_prof is not None
        and orig_prof.birth_calendar == "lunar"
        and piped.get(cal_field) != "solar"
        and piped.get(f"{pfx}{stem}date") is None
        and not any(
            piped.get(f"{pfx}{stem}{c}") is not None
            and (
                eff_prof is None
                or _coerce_pydantic_int(piped.get(f"{pfx}{stem}{c}"))
                != getattr(eff_prof, f"birth_{c}")
            )
            for c in ("year", "month", "day")
        )
        and resolved_args.get(f"{pfx}{stem}hour") is None
        and resolved_args.get(f"{pfx}{stem}time") is None
    )


def _matches_effective_lunar_date(
    resolved_args: Mapping[str, object],
    eff_prof: SubjectProfile | None,
    piped: Mapping[str, object],
    *,
    pfx: str,
    stem: str,
) -> bool:
    if eff_prof is None:
        return True
    from fatebridge.utils.timezones import coerce_integral_clock_int

    cur_y = resolved_args.get(f"{pfx}{stem}year")
    if cur_y is not None:
        for comp_name in ("year", "month", "day"):
            key = f"{pfx}{stem}{comp_name}"
            if key in piped:
                continue
            ci = coerce_integral_clock_int(resolved_args.get(key))
            if ci is None or ci != getattr(eff_prof, f"birth_{comp_name}"):
                return False
        return True
    cur_date = resolved_args.get(f"{pfx}{stem}date")
    return cur_date is not None and cur_date == eff_prof.birth_date


def _realign_flat_lunar_pair(
    spec: ToolSpec,
    request: BatchRequest,
    resolved_args: dict[str, object],
    *,
    ref_key: str,
    pfx: str,
    stem: str,
    active_fields: Mapping[str, object],
    piped: Mapping[str, object],
    call_meta: Mapping[str, bool],
    effective_subjects: Mapping[str, SubjectProfile],
    lunar_base_dates: Mapping[str, tuple[date, str]],
    lunar_align_errors: Mapping[str, ParameterError],
) -> bool:
    """Realign one subject's flat solar date fields; return True if clockless lunar flag is active."""
    from fatebridge.utils.timezones import align_overseas_lunar_from_mapping

    policy = spec.batch_policy
    model_fields = spec.request_model.model_fields
    orig_prof = request.subjects.get(ref_key)
    eff_prof = effective_subjects.get(ref_key)
    cal_field = f"{pfx}{stem}calendar"
    leap_field = f"{pfx}{stem}is_leap_month"
    if piped.get(cal_field) == "lunar" and cal_field in model_fields:
        date_key = f"{pfx}{stem}date"
        if date_key not in piped and date_key not in request.defaults:
            resolved_args.pop(date_key, None)
        elif date_key in piped:
            for part in ("year", "month", "day"):
                part_key = f"{pfx}{stem}{part}"
                if part_key not in piped and part_key not in request.defaults:
                    resolved_args.pop(part_key, None)
        return False
    if (
        resolved_args.get(cal_field) not in (None, "solar")
        or resolved_args.get(leap_field) is not None
    ):
        return False
    if stem == "analysis_" and call_meta.get("context_applied_analysis_clock"):
        return False

    base_solar, base_tz = lunar_base_dates[ref_key]
    if (
        stem == "analysis_"
        and request.context is not None
        and request.context._resolved_instant is not None
    ):
        _restore_analysis_context_lunar_date(
            resolved_args,
            pfx=pfx,
            stem=stem,
            base_solar=base_solar,
            eff_prof=eff_prof,
            piped=piped,
        )
        return False

    if not _matches_effective_lunar_date(
        resolved_args, eff_prof, piped, pfx=pfx, stem=stem
    ):
        return False

    is_explicit_clockless = _is_explicit_lunar_clockless(
        spec, orig_prof, eff_prof, resolved_args, piped, pfx=pfx, stem=stem
    )
    has_clock_or_tz = any(
        f"{pfx}{stem}{f}" in active_fields for f in ("hour", "timezone", "time")
    )
    if not has_clock_or_tz:
        if piped.get(cal_field) != "solar" and piped.get(f"{pfx}{stem}date") is None:
            _apply_solar_date_fields(
                resolved_args, base_solar, prefix=pfx, stem=stem, piped=piped
            )
        return is_explicit_clockless

    if (
        piped.get(cal_field) == "solar"
        or piped.get(f"{pfx}{stem}date") is not None
        or all(
            piped.get(f"{pfx}{stem}{c}") is not None for c in ("year", "month", "day")
        )
    ):
        return is_explicit_clockless

    tz_field = f"{pfx}{stem}timezone"
    eff_tz = _resolve_lunar_eff_tz(
        resolved_args,
        tz_field=tz_field,
        place_field=f"{pfx}{stem}place",
        fields_set=model_fields,
        fallback_tz=base_tz,
        primary_args=(
            resolved_args
            if pfx == policy.optional_pair_prefix
            and policy.pair_inherits_primary_timezone
            else None
        ),
    )
    has_partial_date_override = any(
        piped.get(f"{pfx}{stem}{c}") is not None for c in ("year", "month", "day")
    )
    if (
        eff_tz == base_tz
        and ref_key not in lunar_align_errors
        and not has_partial_date_override
        and not (stem == "analysis_" and request.context is not None)
        and not any(
            f"{pfx}{stem}{tf}" in piped or f"{pfx}{stem}{tf}" in request.defaults
            for tf in _LUNAR_ALIGN_TRIGGER_FIELDS
        )
    ):
        return is_explicit_clockless

    align_data = _inject_inherited_second(
        resolved_args,
        orig_prof=orig_prof,
        sec_field=f"{pfx}{stem}second",
        time_field=f"{pfx}{stem}time",
        fields_set=active_fields,
        piped_args=piped,
    )
    if stem == "analysis_":
        align_data = dict(align_data)
        for cp in ("hour", "minute", "second"):
            ck = f"{pfx}{stem}{cp}"
            if ck in align_data and align_data[ck] is not None:
                coerced = _coerce_pydantic_int(align_data[ck])
                if coerced is not None:
                    align_data[ck] = coerced
    aligned = align_overseas_lunar_from_mapping(
        base_solar, eff_tz, align_data, prefix=pfx, stem=stem, tz_field=tz_field
    )
    _apply_solar_date_fields(resolved_args, aligned, prefix=pfx, stem=stem, piped=piped)
    return is_explicit_clockless


def _realign_call_lunar_dates(
    spec: ToolSpec,
    call: BatchCall,
    request: BatchRequest,
    resolved_args: dict[str, object],
    *,
    piped: Mapping[str, object],
    call_meta: Mapping[str, bool],
    effective_subjects: Mapping[str, SubjectProfile],
    lunar_base_dates: Mapping[str, tuple[date, str]],
    lunar_align_errors: Mapping[str, ParameterError],
) -> tuple[bool, bool]:
    """Realign flat and nested lunar-derived solar dates for one batch call."""
    if not lunar_base_dates:
        return False, False
    from fatebridge.utils.typing_utils import unwrap_optional

    policy = spec.batch_policy
    model_fields = spec.request_model.model_fields
    if call.subjects is not None:
        stem = "birth_"
        active_fields: Mapping[str, object] = model_fields
        pairs = [(key, pfx) for pfx, key in _subject_key_prefixes_for_call(spec, call)]
    elif call.subject is not None:
        effective_subject_fields = _resolve_effective_subject_fields(
            policy, model_fields, piped, request.defaults
        )
        active_fields = effective_subject_fields
        stem = (
            "analysis_"
            if _is_date_clock_target(policy, effective_subject_fields)
            else "birth_"
        )
        pairs = [(call.subject, "")]
    else:
        stem = "birth_"
        active_fields = model_fields
        pairs = []

    lunar_explicit_p1 = False
    lunar_explicit_p2 = False
    for ref_key, pfx in pairs:
        if ref_key not in lunar_base_dates:
            continue
        is_explicit = _realign_flat_lunar_pair(
            spec,
            request,
            resolved_args,
            ref_key=ref_key,
            pfx=pfx,
            stem=stem,
            active_fields=active_fields,
            piped=piped,
            call_meta=call_meta,
            effective_subjects=effective_subjects,
            lunar_base_dates=lunar_base_dates,
            lunar_align_errors=lunar_align_errors,
        )
        if is_explicit:
            if pfx == "":
                lunar_explicit_p1 = True
            elif pfx == policy.optional_pair_prefix:
                lunar_explicit_p2 = True

    if (
        policy.subject_mode == "subject_list"
        and policy.list_field
        and policy.list_field in model_fields
        and policy.list_field not in piped
        and isinstance(resolved_args.get(policy.list_field), list)
    ):
        list_keys = _call_subject_keys(call)
        raw_items = cast(list[object], resolved_args[policy.list_field])
        if len(list_keys) == len(raw_items):
            item_model = _unwrap_list_item_model(
                model_fields[policy.list_field].annotation
            )
            item_fields = item_model.model_fields if item_model is not None else {}
            resolved_args[policy.list_field] = [
                (
                    _realign_nested_lunar_dict(
                        ref_key,
                        item,
                        item_fields,
                        lunar_base_dates=lunar_base_dates,
                        subjects=request.subjects,
                    )
                    if isinstance(item, dict)
                    else item
                )
                for ref_key, item in zip(list_keys, raw_items)
            ]

    if (
        call.subjects is not None
        and len(call.subjects) == 2
        and policy.partner_field
        and policy.partner_field in model_fields
        and policy.partner_field not in piped
        and isinstance(resolved_args.get(policy.partner_field), dict)
    ):
        partner_model = unwrap_optional(model_fields[policy.partner_field].annotation)
        partner_fields = (
            partner_model.model_fields if hasattr(partner_model, "model_fields") else {}
        )
        resolved_args[policy.partner_field] = _realign_nested_lunar_dict(
            call.subjects[1],
            cast(dict[str, object], resolved_args[policy.partner_field]),
            partner_fields,
            lunar_base_dates=lunar_base_dates,
            subjects=request.subjects,
        )
    return lunar_explicit_p1, lunar_explicit_p2


def _wrap_explicit_lunar_model(
    spec: ToolSpec,
    resolved_args: dict[str, object],
    *,
    lunar_explicit_p1: bool,
    lunar_explicit_p2: bool,
    business_cache: BusinessCache,
) -> tuple[Mapping[str, object] | BaseModel, BusinessCache | None]:
    if not (lunar_explicit_p1 or lunar_explicit_p2):
        return resolved_args, business_cache
    from fatebridge.application.execution import detect_unsupported_birth_time_controls

    unsupported = detect_unsupported_birth_time_controls(
        spec.request_model, spec.name, resolved_args
    )
    if unsupported is not None:
        raise unsupported
    req_model_inst = spec.request_model.model_validate(resolved_args)
    if lunar_explicit_p1 and hasattr(req_model_inst, "_birth_lunar_explicit"):
        setattr(req_model_inst, "_birth_lunar_explicit", True)
    if lunar_explicit_p2 and hasattr(req_model_inst, "_person2_lunar_explicit"):
        setattr(req_model_inst, "_person2_lunar_explicit", True)
    return req_model_inst, None


def _should_emit_batch_as_of(
    call: BatchCall,
    outcome_payload: Mapping[str, JsonValue],
    outcome_read_clock: bool,
) -> bool:
    raw_meta = outcome_payload.get("run_metadata")
    return bool(
        outcome_read_clock
        or (
            isinstance(raw_meta, Mapping)
            and (receipt_read_clock(raw_meta) or "as_of" in raw_meta)
        )
        or (call.include and any(i in _BATCH_AS_OF_INCLUDES for i in call.include))
    )


def _prepare_batch_call(
    spec: ToolSpec,
    call: BatchCall,
    request: BatchRequest,
    *,
    effective_subjects: Mapping[str, SubjectProfile],
    subject_errors: Mapping[str, ParameterError],
    lunar_base_dates: Mapping[str, tuple[date, str]],
    lunar_align_errors: Mapping[str, ParameterError],
    executed: Mapping[str, tuple[bool, JsonValue]],
    known_ids: frozenset[str],
    executed_specs: Mapping[str, ToolSpec],
    executed_fields: Mapping[str, Sequence[str] | None],
    business_cache: BusinessCache,
) -> tuple[Mapping[str, object] | BaseModel, BusinessCache | None, str | None]:
    for ref_key in _call_subject_keys(call):
        if ref_key in subject_errors:
            raise subject_errors[ref_key]
    piped = {
        k: _resolve_value_references(
            v,
            arg_path=f"arguments.{k}",
            executed=executed,
            known_ids=known_ids,
            executed_specs=executed_specs,
            executed_fields=executed_fields,
        )
        for k, v in call.arguments.items()
    }
    call_meta: dict[str, bool] = {}
    resolved_args, call_as_of = resolve_call_with_clock(
        spec,
        call,
        subjects=effective_subjects,
        defaults=request.defaults,
        context=request.context,
        explicit_arguments=piped,
        out_meta=call_meta,
    )
    lunar_p1, lunar_p2 = _realign_call_lunar_dates(
        spec,
        call,
        request,
        resolved_args,
        piped=piped,
        call_meta=call_meta,
        effective_subjects=effective_subjects,
        lunar_base_dates=lunar_base_dates,
        lunar_align_errors=lunar_align_errors,
    )
    call_input, use_business_cache = _wrap_explicit_lunar_model(
        spec,
        resolved_args,
        lunar_explicit_p1=lunar_p1,
        lunar_explicit_p2=lunar_p2,
        business_cache=business_cache,
    )
    return call_input, use_business_cache, ExecutionOptions.aware_timestamp(call_as_of)


def execute_batch(
    specs_by_name: Mapping[str, ToolSpec],
    request: BatchRequest,
    hoist_shared: bool = True,
) -> dict[str, JsonValue]:
    """Validate subject references and execute batch calls under one frozen clock."""
    ensure_runtime_env_loaded()
    _validate_subject_references(request)
    _validate_defaults(specs_by_name, request)
    shared_as_of = request.as_of or datetime.now(timezone.utc).isoformat().replace(
        "+00:00", "Z"
    )
    allowed = set(specs_by_name)
    results: list[JsonValue] = []
    succeeded = failed = 0
    emit_as_of = request.as_of is not None
    business_cache: BusinessCache = {}
    call_ids = _resolve_batch_call_ids(request.calls)
    known_ids = frozenset(call_ids)
    executed: dict[str, tuple[bool, JsonValue]] = {}
    executed_specs: dict[str, ToolSpec] = {}
    executed_fields: dict[str, Sequence[str] | None] = {}

    with batch_cache_scope():
        (
            effective_subjects,
            subject_errors,
            lunar_base_dates,
            lunar_align_errors,
        ) = _resolve_lunar_subjects(
            specs_by_name,
            request.subjects,
            shared_as_of=shared_as_of,
            business_cache=business_cache,
            defaults=request.defaults,
        )
        for call, call_id in zip(request.calls, call_ids, strict=True):
            executed_fields[call_id] = call.fields
            spec = specs_by_name.get(call.tool)
            if spec is None:
                failed += 1
                executed[call_id] = (False, None)
                results.append(
                    _failed_entry(
                        call_id,
                        call.tool,
                        unknown_tool_error(call.tool, allowed).as_result(),
                        call.tool,
                    )
                )
                if request.stop_on_error:
                    break
                continue

            try:
                call_input, use_business_cache, norm_call_as_of = _prepare_batch_call(
                    spec,
                    call,
                    request,
                    effective_subjects=effective_subjects,
                    subject_errors=subject_errors,
                    lunar_base_dates=lunar_base_dates,
                    lunar_align_errors=lunar_align_errors,
                    executed=executed,
                    known_ids=known_ids,
                    executed_specs=executed_specs,
                    executed_fields=executed_fields,
                    business_cache=business_cache,
                )
            except Exception as exc:  # noqa: BLE001 - isolate per-call failures
                failed += 1
                executed[call_id] = (False, None)
                failure = handle_calculation_error(
                    exc,
                    spec.operation_label_zh,
                    allowed_fields=spec.request_model.model_fields.keys(),
                    root_model=spec.request_model,
                )
                results.append(
                    _failed_entry(call_id, call.tool, failure, spec.operation_label_zh)
                )
                if request.stop_on_error:
                    break
                continue

            uses_shared = norm_call_as_of is None or norm_call_as_of == shared_as_of
            outcome = run_tool(
                spec,
                call_input,
                include=call.include,
                fields=call.fields,
                as_of=norm_call_as_of or shared_as_of,
                business_cache=use_business_cache,
                suppress_default_metadata_keys=(
                    ("tool_name", "as_of") if uses_shared else ("tool_name",)
                ),
            )
            if outcome.failed:
                failed += 1
                executed[call_id] = (False, None)
                results.append(
                    _failed_entry(
                        call_id, call.tool, outcome.payload, outcome.operation
                    )
                )
                if request.stop_on_error:
                    break
                continue

            if (
                not emit_as_of
                and uses_shared
                and _should_emit_batch_as_of(call, outcome.payload, outcome.read_clock)
            ):
                emit_as_of = True

            succeeded += 1
            executed[call_id] = (True, outcome.payload)
            executed_specs[call_id] = spec
            results.append(
                {
                    "id": call_id,
                    "tool": call.tool,
                    "ok": True,
                    "result": outcome.payload,
                }
            )

    status: Literal["ok", "partial_error", "error"] = (
        "ok" if failed == 0 else ("error" if succeeded == 0 else "partial_error")
    )
    skipped = max(0, len(request.calls) - len(results))
    effective_hoist = hoist_shared and request.hoist_shared
    shared = _hoist_shared_blocks(results) if effective_hoist else {}
    return {
        "status": status,
        **({"as_of": shared_as_of} if emit_as_of else {}),
        "succeeded": succeeded,
        "failed": failed,
        **({"skipped": skipped} if skipped > 0 else {}),
        "results": results,
        **({"shared": shared} if shared else {}),
    }
