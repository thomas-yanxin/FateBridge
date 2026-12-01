"""Stateless multi-subject, multi-tool batch execution shared across transports."""

from __future__ import annotations

import difflib
import json
import re
import types
from collections.abc import Mapping
from copy import deepcopy
from datetime import date, datetime, timezone
from typing import Annotated, Literal, cast, get_args, get_origin
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    field_validator,
    model_validator,
)
from pydantic.fields import FieldInfo
from pydantic_core import PydanticCustomError

from fatebridge.application.execution import (
    execute_with_receipt,
    result_is_error,
)
from fatebridge.application.response_delivery import (
    deliver_response,
    validate_delivery_controls,
)
from fatebridge.application.tool_spec import BatchInputPolicy, ToolSpec
from fatebridge.core.batch_cache import batch_cache_scope
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.core.public_output import AUDIT_VIEW_NAME
from fatebridge.core.reproducibility import policy_for
from fatebridge.utils.civil_time import (
    parse_strict_date_text,
    parse_strict_datetime_text,
    parse_strict_time_text,
)
from fatebridge.utils.errors import (
    ParameterError,
    error_response_payload,
    handle_calculation_error,
    unknown_tool_error,
)

MAX_BATCH_CALLS = 64
MIN_HOIST_BYTES = 128
_OFFSET_RE = re.compile(r"^(?:Z|[+-]\d{2}:\d{2})$")
_DATETIME_OFFSET_SUFFIX_RE = re.compile(r"(?:Z|[+-]\d{2}:\d{2})$")
_UNION_ORIGINS = (types.UnionType, get_origin(Annotated[int, "u"] | None))


class AnalysisContext(BaseModel):
    """Shared analysis clock and location context."""

    model_config = ConfigDict(extra="forbid")

    analysis_datetime: str | None = Field(
        default=None, description="YYYY-MM-DDTHH:MM[:SS][±HH:MM]"
    )
    analysis_year: int | None = None
    analysis_month: int | None = Field(default=None, ge=1, le=12)
    analysis_day: int | None = Field(default=None, ge=1, le=31)
    analysis_hour: int | None = Field(default=None, ge=0, le=23)
    analysis_minute: int | None = Field(default=None, ge=0, le=59)
    analysis_second: int | None = Field(default=None, ge=0, le=59)
    analysis_place: str | None = Field(default=None, description="分析地点")
    analysis_timezone: str | None = None
    analysis_utc_offset: str | None = None
    analysis_longitude: float | None = Field(default=None, ge=-180, le=180)
    analysis_latitude: float | None = Field(default=None, ge=-90, le=90)
    use_true_solar_time: bool | None = None

    @model_validator(mode="after")
    def _normalize_clock_and_place(self) -> AnalysisContext:
        if self.analysis_datetime is not None:
            try:
                parsed_dt_date, (hour_i, min_i, sec_i), offset_s = (
                    parse_strict_datetime_text(self.analysis_datetime)
                )
            except ValueError as exc:
                message = str(exc)
                if "格式" in message:
                    raise PydanticCustomError(
                        "invalid_analysis_datetime",
                        "analysis_datetime 须为 YYYY-MM-DDTHH:MM[:SS][±HH:MM] 格式",
                        {"path": "analysis_datetime"},
                    ) from exc
                if "范围" in message:
                    raise PydanticCustomError(
                        "invalid_analysis_time",
                        "analysis_datetime 超出有效时分秒范围",
                        {"path": "analysis_datetime"},
                    ) from exc
                raise PydanticCustomError(
                    "invalid_calendar_date",
                    "analysis_datetime 不是有效的公历日期",
                    {"path": "analysis_datetime"},
                ) from exc

            if self.analysis_year is None:
                self.analysis_year = parsed_dt_date.year
            elif self.analysis_year != parsed_dt_date.year:
                raise PydanticCustomError(
                    "conflicting_analysis_datetime",
                    "analysis_datetime 与 analysis_year 不一致",
                    {"path": "analysis_datetime"},
                )
            if self.analysis_month is None:
                self.analysis_month = parsed_dt_date.month
            elif self.analysis_month != parsed_dt_date.month:
                raise PydanticCustomError(
                    "conflicting_analysis_datetime",
                    "analysis_datetime 与 analysis_month 不一致",
                    {"path": "analysis_datetime"},
                )
            if self.analysis_day is None:
                self.analysis_day = parsed_dt_date.day
            elif self.analysis_day != parsed_dt_date.day:
                raise PydanticCustomError(
                    "conflicting_analysis_datetime",
                    "analysis_datetime 与 analysis_day 不一致",
                    {"path": "analysis_datetime"},
                )
            if self.analysis_hour is None:
                self.analysis_hour = hour_i
            elif self.analysis_hour != hour_i:
                raise PydanticCustomError(
                    "conflicting_analysis_datetime",
                    "analysis_datetime 与 analysis_hour 不一致",
                    {"path": "analysis_datetime"},
                )
            if self.analysis_minute is None:
                self.analysis_minute = min_i
            elif self.analysis_minute != min_i:
                raise PydanticCustomError(
                    "conflicting_analysis_datetime",
                    "analysis_datetime 与 analysis_minute 不一致",
                    {"path": "analysis_datetime"},
                )
            if sec_i is not None:
                if self.analysis_second is None:
                    self.analysis_second = sec_i
                elif self.analysis_second != sec_i:
                    raise PydanticCustomError(
                        "conflicting_analysis_datetime",
                        "analysis_datetime 与 analysis_second 不一致",
                        {"path": "analysis_datetime"},
                    )
            if offset_s is not None:
                norm_offset = "+00:00" if offset_s == "Z" else offset_s
                if self.analysis_utc_offset is None:
                    self.analysis_utc_offset = norm_offset
                elif self.analysis_utc_offset != norm_offset:
                    raise PydanticCustomError(
                        "conflicting_analysis_offset",
                        "analysis_datetime 偏移与 analysis_utc_offset 不一致",
                        {"path": "analysis_utc_offset"},
                    )
                if self.analysis_timezone is None:
                    self.analysis_timezone = norm_offset
        elif (
            self.analysis_year is not None
            and self.analysis_month is not None
            and self.analysis_day is not None
            and 1 <= self.analysis_year <= 9999
        ):
            try:
                date(self.analysis_year, self.analysis_month, self.analysis_day)
            except ValueError as exc:
                raise PydanticCustomError(
                    "invalid_calendar_date",
                    "context 年月日不是有效的公历日期",
                    {"path": "analysis_day"},
                ) from exc

        place_text = (self.analysis_place or "").strip()
        if (
            place_text
            and place_text != "未提供"
            and (
                self.analysis_longitude is None
                or self.analysis_latitude is None
                or self.analysis_timezone is None
            )
        ):
            from fatebridge.utils.places import resolve_place_location

            resolved = resolve_place_location(place_text, place_field="analysis_place")
            if self.analysis_longitude is None:
                self.analysis_longitude = resolved.longitude
            if self.analysis_latitude is None:
                self.analysis_latitude = resolved.latitude
            if self.analysis_timezone is None and resolved.timezone is not None:
                self.analysis_timezone = resolved.timezone

        return self


class SubjectProfile(BaseModel):
    """Reusable subject birth and location profile for batch calls."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    gender: Literal["male", "female", "unknown"] = "unknown"
    birth_year: int | None = None
    birth_month: int | None = Field(default=None, ge=1, le=12)
    birth_day: int | None = Field(default=None, ge=1, le=31)
    birth_hour: int | None = Field(default=None, ge=0, le=23)
    birth_minute: int | None = Field(default=None, ge=0, le=59)
    birth_second: int | None = Field(default=None, ge=0, le=59)
    birth_date: str | None = Field(default=None, description="YYYY-MM-DD")
    birth_time: str | None = Field(default=None, description="HH:MM[:SS]")
    birth_place: str | None = None
    birth_longitude: float | None = Field(default=None, ge=-180, le=180)
    birth_latitude: float | None = Field(default=None, ge=-90, le=90)
    birth_utc_offset: str | None = None
    birth_timezone: str | None = None
    birth_time_unknown: bool | None = Field(default=None, description="未知时辰")
    use_true_solar_time: bool | None = None

    @model_validator(mode="after")
    def _parse_and_validate_birth_clock(self) -> SubjectProfile:
        if self.birth_date is not None:
            try:
                parsed_date = parse_strict_date_text(self.birth_date)
            except ValueError as exc:
                if "格式" in str(exc):
                    raise PydanticCustomError(
                        "invalid_birth_date_format",
                        "birth_date 须为 YYYY-MM-DD 格式",
                        {"path": "birth_date"},
                    ) from exc
                raise PydanticCustomError(
                    "invalid_calendar_date",
                    "birth_date 不是有效的公历日期",
                    {"path": "birth_date"},
                ) from exc
            if self.birth_year is None:
                self.birth_year = parsed_date.year
                if self.birth_month is None:
                    self.birth_month = parsed_date.month
                elif self.birth_month != parsed_date.month:
                    raise PydanticCustomError(
                        "conflicting_birth_date",
                        "birth_date 与 birth_month 不一致",
                        {"path": "birth_date"},
                    )
                if self.birth_day is None:
                    self.birth_day = parsed_date.day
                elif self.birth_day != parsed_date.day:
                    raise PydanticCustomError(
                        "conflicting_birth_date",
                        "birth_date 与 birth_day 不一致",
                        {"path": "birth_date"},
                    )
            else:
                if (
                    self.birth_year != parsed_date.year
                    or (
                        self.birth_month is not None
                        and self.birth_month != parsed_date.month
                    )
                    or (
                        self.birth_day is not None and self.birth_day != parsed_date.day
                    )
                ):
                    raise PydanticCustomError(
                        "conflicting_birth_date",
                        "birth_date 与 birth_year/birth_month/birth_day 不一致",
                        {"path": "birth_date"},
                    )
        elif (
            self.birth_year is not None
            and self.birth_month is not None
            and self.birth_day is not None
            and 1 <= self.birth_year <= 9999
        ):
            try:
                date(self.birth_year, self.birth_month, self.birth_day)
            except ValueError as exc:
                raise PydanticCustomError(
                    "invalid_calendar_date",
                    "出生年月日不是有效的公历日期",
                    {"path": "birth_date"},
                ) from exc

        if self.birth_time is not None:
            try:
                hour, minute, second = parse_strict_time_text(self.birth_time)
            except ValueError as exc:
                if "格式" in str(exc):
                    raise PydanticCustomError(
                        "invalid_birth_time_format",
                        "birth_time 须为 HH:MM 或 HH:MM:SS 格式",
                        {"path": "birth_time"},
                    ) from exc
                raise PydanticCustomError(
                    "invalid_birth_time",
                    "birth_time 超出有效时分秒范围",
                    {"path": "birth_time"},
                ) from exc
            if self.birth_hour is None:
                self.birth_hour = hour
                if self.birth_minute is None:
                    self.birth_minute = minute
                elif self.birth_minute != minute:
                    raise PydanticCustomError(
                        "conflicting_birth_time",
                        "birth_time 与 birth_minute 不一致",
                        {"path": "birth_time"},
                    )
                if second is not None:
                    if self.birth_second is None:
                        self.birth_second = second
                    elif self.birth_second != second:
                        raise PydanticCustomError(
                            "conflicting_birth_time",
                            "birth_time 与 birth_second 不一致",
                            {"path": "birth_time"},
                        )
            else:
                if (
                    self.birth_hour != hour
                    or (self.birth_minute is not None and self.birth_minute != minute)
                    or (
                        second is not None
                        and self.birth_second is not None
                        and self.birth_second != second
                    )
                ):
                    raise PydanticCustomError(
                        "conflicting_birth_time",
                        "birth_time 与 birth_hour/birth_minute/birth_second 不一致",
                        {"path": "birth_time"},
                    )

        place_text = (self.birth_place or "").strip()
        if (
            place_text
            and place_text != "未提供"
            and (
                self.birth_longitude is None
                or self.birth_latitude is None
                or self.birth_timezone is None
            )
        ):
            from fatebridge.utils.places import resolve_place_location

            resolved = resolve_place_location(place_text, place_field="birth_place")
            if self.birth_longitude is None:
                self.birth_longitude = resolved.longitude
            if self.birth_latitude is None:
                self.birth_latitude = resolved.latitude
            if self.birth_timezone is None and resolved.timezone is not None:
                self.birth_timezone = resolved.timezone

        return self


class BatchCall(BaseModel):
    """Single tool invocation inside a batch request."""

    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    tool: str = Field(min_length=1, description="工具名")
    subject: str | None = Field(default=None, description="单对象键")
    subjects: list[str] | None = Field(
        default=None, min_length=1, description="多对象键"
    )
    arguments: dict[str, object] = Field(default_factory=dict, description="工具参数")
    include: list[str] | None = None
    fields: list[str] | None = None

    @model_validator(mode="after")
    def _reject_conflicting_controls(self) -> BatchCall:
        if self.subject is not None and self.subjects is not None:
            raise PydanticCustomError(
                "conflicting_subject_fields",
                "subject 与 subjects 不能同时指定",
                {"path": "subjects"},
            )
        validate_delivery_controls(self.include, self.fields)
        return self


class BatchRequest(BaseModel):
    """Stateless multi-subject, multi-tool batch execution request."""

    model_config = ConfigDict(extra="forbid")

    subjects: dict[str, SubjectProfile] = Field(
        default_factory=dict, description="共享对象档案字典，供 calls 引用"
    )
    context: AnalysisContext | None = Field(
        default=None,
        description="跨工具共享的问事/分析时刻与地点上下文，按目标工具契约自动映射",
    )
    defaults: dict[str, object] = Field(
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


def _subject_date_string(profile: SubjectProfile) -> str | None:
    if profile.birth_date is not None:
        return profile.birth_date
    if (
        profile.birth_year is not None
        and profile.birth_month is not None
        and profile.birth_day is not None
    ):
        return f"{profile.birth_year:04d}-{profile.birth_month:02d}-{profile.birth_day:02d}"
    return None


def _subject_time_string(profile: SubjectProfile) -> str | None:
    if profile.birth_time is not None:
        return profile.birth_time
    if profile.birth_hour is not None:
        if profile.birth_second is not None:
            minute = profile.birth_minute if profile.birth_minute is not None else 0
            return f"{profile.birth_hour:02d}:{minute:02d}:{profile.birth_second:02d}"
        if profile.birth_minute is not None:
            return f"{profile.birth_hour:02d}:{profile.birth_minute:02d}"
        return f"{profile.birth_hour:02d}:00"
    return None


def _unwrap_list_item_model(annotation: object) -> type[BaseModel] | None:
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    if get_origin(annotation) in _UNION_ORIGINS:
        for branch in get_args(annotation):
            if branch is not type(None):
                resolved = _unwrap_list_item_model(branch)
                if resolved is not None:
                    return resolved
    if get_origin(annotation) is list:
        members = get_args(annotation)
        if members:
            item = members[0]
            while get_origin(item) is Annotated:
                item = get_args(item)[0]
            if isinstance(item, type) and issubclass(item, BaseModel):
                return item
    return None


def _map_subject_to_minggua(
    subject_key: str,
    profile: SubjectProfile,
    target_fields: Mapping[str, FieldInfo],
    *,
    include_subject_id: bool,
) -> dict[str, object]:
    mapped: dict[str, object] = {}
    if include_subject_id and "subject_id" in target_fields:
        mapped["subject_id"] = subject_key
    if "birth_timezone" in target_fields and profile.birth_timezone is not None:
        mapped["birth_timezone"] = profile.birth_timezone
    if profile.gender is not None and "gender" in target_fields:
        mapped["gender"] = profile.gender

    # note (minggua): MingguaRequest/Occupant reject providing both birth_date and birth_year.
    birth_date_text = _subject_date_string(profile)
    if birth_date_text is not None and "birth_date" in target_fields:
        mapped["birth_date"] = birth_date_text
    elif profile.birth_year is not None and "birth_year" in target_fields:
        mapped["birth_year"] = profile.birth_year
    return mapped


def _map_subject_with_prefix(
    subject_key: str,
    profile: SubjectProfile,
    target_fields: Mapping[str, FieldInfo],
    *,
    prefix: str,
    require_name: bool,
) -> dict[str, object]:
    mapped: dict[str, object] = {}
    name_value = (
        profile.name
        if profile.name is not None
        else (subject_key if require_name else None)
    )
    gender_key = f"{prefix}gender"
    gender_value: object | None = profile.gender
    if (
        gender_key in target_fields
        and "gender" not in profile.model_fields_set
        and target_fields[gender_key].default is None
    ):
        gender_value = None
    candidate_values: dict[str, object | None] = {
        f"{prefix}name": name_value,
        gender_key: gender_value,
        f"{prefix}birth_year": profile.birth_year,
        f"{prefix}birth_month": profile.birth_month,
        f"{prefix}birth_day": profile.birth_day,
        f"{prefix}birth_hour": profile.birth_hour,
        f"{prefix}birth_minute": profile.birth_minute,
        f"{prefix}birth_second": profile.birth_second,
        f"{prefix}birth_date": _subject_date_string(profile),
        f"{prefix}birth_time_unknown": profile.birth_time_unknown,
        f"{prefix}birth_place": profile.birth_place,
        f"{prefix}birth_longitude": profile.birth_longitude,
        f"{prefix}birth_latitude": profile.birth_latitude,
        f"{prefix}birth_utc_offset": profile.birth_utc_offset,
        f"{prefix}birth_timezone": profile.birth_timezone,
        f"{prefix}use_true_solar_time": profile.use_true_solar_time,
    }
    for key, value in candidate_values.items():
        if key in target_fields and value is not None:
            mapped[key] = value
    return mapped


def _map_subject_to_analysis_clock(
    profile: SubjectProfile,
    target_fields: Mapping[str, FieldInfo],
) -> dict[str, object]:
    """Map SubjectProfile birth clock & location to canonical analysis_* fields (e.g. suzhan)."""
    mapped: dict[str, object] = {}
    gender_value: object | None = profile.gender
    if (
        "gender" in target_fields
        and "gender" not in profile.model_fields_set
        and target_fields["gender"].default is None
    ):
        gender_value = None
    candidate_values: dict[str, object | None] = {
        "name": profile.name,
        "gender": gender_value,
        "analysis_year": profile.birth_year,
        "analysis_month": profile.birth_month,
        "analysis_day": profile.birth_day,
        "analysis_hour": profile.birth_hour,
        "analysis_minute": profile.birth_minute,
        "analysis_second": profile.birth_second,
        "analysis_place": profile.birth_place,
        "analysis_timezone": profile.birth_timezone,
        "analysis_longitude": profile.birth_longitude,
        "analysis_latitude": profile.birth_latitude,
        "analysis_utc_offset": profile.birth_utc_offset,
        "use_true_solar_time": profile.use_true_solar_time,
    }
    for key, value in candidate_values.items():
        if key in target_fields and value is not None:
            mapped[key] = value
    return mapped


def _map_single_subject(
    subject_key: str,
    profile: SubjectProfile,
    target_fields: Mapping[str, FieldInfo],
    *,
    policy: BatchInputPolicy,
) -> dict[str, object]:
    if policy.subject_mode == "exclusive_birth_record":
        return _map_subject_to_minggua(
            subject_key, profile, target_fields, include_subject_id=False
        )

    if policy.subject_mode == "date_clock" or (
        "analysis_year" in target_fields
        and "birth_year" not in target_fields
        and "birth_date" not in target_fields
    ):
        return _map_subject_to_analysis_clock(profile, target_fields)

    return _map_subject_with_prefix(
        subject_key, profile, target_fields, prefix="", require_name=False
    )


def _map_multi_subjects(
    spec: ToolSpec,
    subject_keys: list[str],
    subjects: Mapping[str, SubjectProfile],
    target_fields: Mapping[str, FieldInfo],
) -> dict[str, object]:
    policy = spec.batch_policy
    if (
        policy.subject_mode == "subject_list"
        and policy.list_field is not None
        and policy.list_field in target_fields
    ):
        list_field = policy.list_field
        item_model = _unwrap_list_item_model(target_fields[list_field].annotation)
        item_fields = item_model.model_fields if item_model is not None else {}
        return {
            list_field: [
                _map_subject_to_minggua(
                    key,
                    subjects[key],
                    item_fields,
                    include_subject_id=True,
                )
                for key in subject_keys
            ]
        }

    if policy.subject_mode == "birth_fields" and "partner" in target_fields:
        if len(subject_keys) != 2:
            raise ParameterError(
                f"工具 {spec.name} 需要恰好 2 个 subjects",
                [
                    {
                        "path": "subjects",
                        "code": "invalid_subject_count",
                        "constraints": {
                            "expected_count": 2,
                            "actual_count": len(subject_keys),
                        },
                    }
                ],
            )
        primary_key, partner_key = subject_keys
        merged = _map_subject_with_prefix(
            primary_key,
            subjects[primary_key],
            target_fields,
            prefix="",
            require_name=False,
        )
        partner_profile = subjects[partner_key]
        partner_candidates: dict[str, object | None] = {
            "birth_year": partner_profile.birth_year,
            "birth_month": partner_profile.birth_month,
            "birth_day": partner_profile.birth_day,
            "birth_hour": partner_profile.birth_hour,
            "birth_minute": (
                partner_profile.birth_minute
                if partner_profile.birth_minute is not None
                else (0 if partner_profile.birth_hour is not None else None)
            ),
            "birth_second": partner_profile.birth_second,
            "birth_timezone": partner_profile.birth_timezone,
        }
        merged["partner"] = {
            key: value for key, value in partner_candidates.items() if value is not None
        }
        return merged

    if policy.subject_mode == "pair":
        if len(subject_keys) != 2:
            raise ParameterError(
                f"工具 {spec.name} 需要恰好 2 个 subjects",
                [
                    {
                        "path": "subjects",
                        "code": "invalid_subject_count",
                        "constraints": {
                            "expected_count": 2,
                            "actual_count": len(subject_keys),
                        },
                    }
                ],
            )
        merged = {}
        if policy.pair_style == "birth_fields":
            for key, prefix in zip(subject_keys, policy.pair_prefixes, strict=True):
                merged.update(
                    _map_subject_with_prefix(
                        key,
                        subjects[key],
                        target_fields,
                        prefix=prefix,
                        require_name=True,
                    )
                )
            return merged
        for key, prefix in zip(subject_keys, policy.pair_prefixes, strict=True):
            profile = subjects[key]
            date_text = _subject_date_string(profile)
            time_text = _subject_time_string(profile)
            pair_values: dict[str, object | None] = {
                f"{prefix}name": profile.name if profile.name is not None else key,
                f"{prefix}date": date_text,
                f"{prefix}time": time_text,
                f"{prefix}zone": profile.birth_timezone,
            }
            for field_name, value in pair_values.items():
                if field_name in target_fields and value is not None:
                    merged[field_name] = value
        return merged

    raise ParameterError(
        f"工具 {spec.name} 不支持多对象 subjects 映射",
        [{"path": "subjects", "code": "unsupported_subjects"}],
    )


def _context_date_string(context: AnalysisContext) -> str | None:
    if (
        context.analysis_year is not None
        and context.analysis_month is not None
        and context.analysis_day is not None
    ):
        return f"{context.analysis_year:04d}-{context.analysis_month:02d}-{context.analysis_day:02d}"
    return None


def _context_time_string(context: AnalysisContext) -> str | None:
    if context.analysis_hour is not None:
        minute = context.analysis_minute if context.analysis_minute is not None else 0
        if context.analysis_second is not None:
            return f"{context.analysis_hour:02d}:{minute:02d}:{context.analysis_second:02d}"
        return f"{context.analysis_hour:02d}:{minute:02d}"
    return None


def _context_aware_datetime_string(context: AnalysisContext) -> str | None:
    """Resolve a timezone-aware ISO-8601 datetime string from AnalysisContext when possible."""
    if context.analysis_datetime is not None and _DATETIME_OFFSET_SUFFIX_RE.search(
        context.analysis_datetime
    ):
        return context.analysis_datetime
    date_str = _context_date_string(context)
    time_str = _context_time_string(context)
    if date_str is None or time_str is None:
        return None
    full_time = f"{time_str}:00" if len(time_str) == 5 else time_str
    offset: str | None = context.analysis_utc_offset
    if offset is None and context.analysis_timezone is not None:
        if _OFFSET_RE.match(context.analysis_timezone):
            offset = (
                "+00:00"
                if context.analysis_timezone == "Z"
                else context.analysis_timezone
            )
        else:
            try:
                naive = datetime.fromisoformat(f"{date_str}T{full_time}")
                tz_offset = naive.replace(
                    tzinfo=ZoneInfo(context.analysis_timezone)
                ).utcoffset()
                if tz_offset is not None:
                    total_sec = int(tz_offset.total_seconds())
                    sign = "+" if total_sec >= 0 else "-"
                    abs_sec = abs(total_sec)
                    hours, rem = divmod(abs_sec, 3600)
                    minutes = rem // 60
                    offset = f"{sign}{hours:02d}:{minutes:02d}"
            except (ValueError, ZoneInfoNotFoundError):
                offset = None
    if offset is None:
        return None
    return f"{date_str}T{full_time}{offset}"


def _map_analysis_context(
    context: AnalysisContext,
    target_fields: Mapping[str, FieldInfo],
    *,
    policy: BatchInputPolicy,
    has_subject: bool,
    explicit_args: Mapping[str, object],
    defaults: Mapping[str, object],
) -> dict[str, object]:
    """Map shared AnalysisContext clock and location fields to a tool's contract."""
    mapped: dict[str, object] = {}
    candidate_values: dict[str, object | None] = {}
    clock_basis = (
        (
            explicit_args.get(policy.context_clock_basis_field)
            or defaults.get(policy.context_clock_basis_field)
        )
        if policy.context_clock_basis_field is not None
        else None
    )
    is_solar_clock = (
        isinstance(clock_basis, str) and clock_basis in policy.solar_clock_bases
    )

    for prefix in policy.context_prefixes:
        skip_analysis_clock = (
            prefix == "analysis_" and explicit_args.get("analysis_age") is not None
        )
        explicit_place = explicit_args.get(f"{prefix}place")
        has_explicit_place = isinstance(explicit_place, str) and bool(
            explicit_place.strip()
        )
        has_explicit_coords = (
            explicit_args.get(f"{prefix}longitude") is not None
            or explicit_args.get(f"{prefix}latitude") is not None
        )
        prefixed_values: dict[str, object | None] = {}
        if not has_explicit_place:
            if not has_explicit_coords:
                prefixed_values[f"{prefix}place"] = context.analysis_place
            prefixed_values[f"{prefix}longitude"] = context.analysis_longitude
            prefixed_values[f"{prefix}latitude"] = context.analysis_latitude
            if not is_solar_clock:
                prefixed_values[f"{prefix}timezone"] = context.analysis_timezone
                prefixed_values[f"{prefix}utc_offset"] = context.analysis_utc_offset
        elif not is_solar_clock:
            prefixed_values[f"{prefix}utc_offset"] = context.analysis_utc_offset
        if not skip_analysis_clock:
            prefixed_values.update(
                {
                    f"{prefix}year": context.analysis_year,
                    f"{prefix}month": context.analysis_month,
                    f"{prefix}day": context.analysis_day,
                    f"{prefix}hour": context.analysis_hour,
                    f"{prefix}minute": context.analysis_minute,
                    f"{prefix}second": context.analysis_second,
                }
            )
        candidate_values.update(prefixed_values)

    aware_dt = _context_aware_datetime_string(context)
    if aware_dt is not None:
        candidate_values["analysis_datetime"] = aware_dt
        if (
            explicit_args.get("effective_year") is None
            and explicit_args.get("effective_solar_year") is None
        ):
            candidate_values["query_at"] = aware_dt

    if not has_subject:
        candidate_values["use_true_solar_time"] = context.use_true_solar_time

    for key, value in candidate_values.items():
        if key in target_fields and value is not None:
            mapped[key] = value
    return mapped


def resolve_call_arguments(
    spec: ToolSpec,
    call: BatchCall,
    *,
    subjects: Mapping[str, SubjectProfile],
    defaults: Mapping[str, object],
    context: AnalysisContext | None = None,
) -> dict[str, object]:
    """Resolve tool arguments with precedence defaults < context < subject(s) < call.arguments."""
    policy = spec.batch_policy
    model_fields = spec.request_model.model_fields
    resolved: dict[str, object] = {
        key: deepcopy(value) for key, value in defaults.items() if key in model_fields
    }

    if context is not None:
        has_subject = call.subject is not None or call.subjects is not None
        resolved.update(
            _map_analysis_context(
                context,
                model_fields,
                policy=policy,
                has_subject=has_subject,
                explicit_args=call.arguments,
                defaults=defaults,
            )
        )

    available = sorted(subjects)
    if call.subjects is not None:
        for idx, ref in enumerate(call.subjects):
            if ref not in subjects:
                raise ParameterError(
                    f"未知对象引用: {ref}",
                    [
                        {
                            "path": f"subjects.{idx}",
                            "code": "unknown_subject",
                            "constraints": {"available": available},
                        }
                    ],
                )
        resolved.update(
            _map_multi_subjects(spec, call.subjects, subjects, model_fields)
        )
    elif call.subject is not None:
        if call.subject not in subjects:
            raise ParameterError(
                f"未知对象引用: {call.subject}",
                [
                    {
                        "path": "subject",
                        "code": "unknown_subject",
                        "constraints": {"available": available},
                    }
                ],
            )
        if policy.subject_mode == "none":
            raise ParameterError(
                f"工具 {spec.name} 不支持对象 subject 映射",
                [{"path": "subject", "code": "unsupported_subject"}],
            )
        if policy.subject_mode == "pair":
            raise ParameterError(
                f"工具 {spec.name} 需要使用 subjects（2 个对象），不能使用单个 subject",
                [{"path": "subject", "code": "pair_subjects_required"}],
            )
        if policy.subject_mode == "subject_list":
            resolved.update(
                _map_multi_subjects(spec, [call.subject], subjects, model_fields)
            )
        else:
            resolved.update(
                _map_single_subject(
                    call.subject, subjects[call.subject], model_fields, policy=policy
                )
            )

    for key, value in call.arguments.items():
        resolved[key] = deepcopy(value)
    return resolved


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


def _strip_batch_redundant_metadata(
    delivered: dict[str, JsonValue],
) -> dict[str, JsonValue]:
    metadata = delivered.get("run_metadata")
    if not isinstance(metadata, dict):
        return delivered
    if "tool_name" not in metadata and "as_of" not in metadata:
        return delivered
    cleaned = {
        key: value
        for key, value in metadata.items()
        if key not in {"tool_name", "as_of"}
    }
    if not cleaned:
        return {k: v for k, v in delivered.items() if k != "run_metadata"}
    return {
        **delivered,
        "run_metadata": cleaned,
    }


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
    used_ids: dict[str, int] = {}
    for canonical, targets in occurrences.items():
        if len(targets) < 2:
            continue
        base_key, value = first_values[canonical]
        count = used_ids.get(base_key, 0) + 1
        used_ids[base_key] = count
        shared_id = base_key if count == 1 else f"{base_key}#{count}"
        shared[shared_id] = value
        ref_obj: dict[str, JsonValue] = {"$ref": f"#/shared/{shared_id}"}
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


def execute_batch(
    specs_by_name: Mapping[str, ToolSpec],
    request: BatchRequest,
    hoist_shared: bool = True,
) -> dict[str, JsonValue]:
    """Validate subject references and execute batch calls under one frozen clock."""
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
    raw_call_cache: dict[tuple[str, str, str], dict[str, JsonValue]] = {}

    with batch_cache_scope():
        for call in request.calls:
            spec = specs_by_name.get(call.tool)
            if spec is None:
                failed += 1
                unknown_payload = unknown_tool_error(
                    call.tool, allowed_tools
                ).as_result()
                unknown_payload["error_code"] = "unknown_tool"
                results.append(
                    {
                        "id": call.id,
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
                options = ExecutionOptions.model_validate({"as_of": shared_as_of})
                resolved_args = resolve_call_arguments(
                    spec,
                    call,
                    subjects=request.subjects,
                    defaults=request.defaults,
                    context=request.context,
                )
                tool_request = spec.request_model.model_validate(resolved_args)
                seed_field = (
                    spec.reproducibility
                    or policy_for(
                        spec.request_model,
                        has_time_defaults=spec.resolve_time_defaults is not None,
                    )
                ).random_seed_field
                needs_generated_seed = bool(
                    seed_field
                    and getattr(tool_request, seed_field, None) is None
                    and (
                        spec.needs_random_seed is None
                        or spec.needs_random_seed(tool_request.model_dump())
                    )
                )
                is_cacheable = not needs_generated_seed
                cache_key = (
                    spec.name,
                    tool_request.model_dump_json(),
                    shared_as_of,
                )
                if is_cacheable and cache_key in raw_call_cache:
                    raw_result = deepcopy(raw_call_cache[cache_key])
                else:
                    raw_result = execute_with_receipt(
                        spec,
                        tool_request,
                        options=options,
                    )
                    if is_cacheable and not result_is_error(raw_result):
                        raw_call_cache[cache_key] = deepcopy(raw_result)
                if result_is_error(raw_result):
                    failed += 1
                    results.append(
                        {
                            "id": call.id,
                            "tool": call.tool,
                            "ok": False,
                            "error": cast(
                                JsonValue,
                                error_response_payload(
                                    raw_result, spec.operation_label_zh
                                ),
                            ),
                        }
                    )
                    if request.stop_on_error:
                        break
                    continue

                if not emit_batch_as_of:
                    raw_meta = raw_result.get("run_metadata")
                    if isinstance(raw_meta, dict):
                        warnings = raw_meta.get("warnings")
                        clock_tzs = raw_meta.get("clock_timezones")
                        if (isinstance(clock_tzs, list) and bool(clock_tzs)) or (
                            isinstance(warnings, list)
                            and "current_time_frozen" in warnings
                        ):
                            emit_batch_as_of = True
                    if not emit_batch_as_of and call.include:
                        if any(
                            item in {"*", AUDIT_VIEW_NAME, "run_metadata"}
                            or item == "run_metadata.as_of"
                            for item in call.include
                        ):
                            emit_batch_as_of = True
                    if not emit_batch_as_of and call.fields:
                        if any(
                            field in {"run_metadata", "run_metadata.as_of"}
                            for field in call.fields
                        ):
                            emit_batch_as_of = True

                delivered = _strip_batch_redundant_metadata(
                    deliver_response(
                        raw_result,
                        spec=spec,
                        request=tool_request,
                        include=call.include,
                        fields=call.fields,
                    )
                )
                succeeded += 1
                results.append(
                    {
                        "id": call.id,
                        "tool": call.tool,
                        "ok": True,
                        "result": delivered,
                    }
                )
            except Exception as exc:  # noqa: BLE001 - isolate per-call failures
                failed += 1
                failure = handle_calculation_error(
                    exc,
                    spec.operation_label_zh,
                    allowed_fields=spec.request_model.model_fields.keys(),
                    root_model=spec.request_model,
                )
                results.append(
                    {
                        "id": call.id,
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
