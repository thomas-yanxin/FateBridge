"""Subject, analysis-context, and location mapping helpers for batch execution."""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from copy import deepcopy
from datetime import date, datetime
from typing import Literal, Protocol, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator
from pydantic.fields import FieldInfo
from pydantic_core import PydanticCustomError

from fatebridge.application.tool_spec import BatchInputPolicy, ToolSpec
from fatebridge.utils.civil_clock import format_utc_offset, resolve_civil_clock
from fatebridge.utils.civil_time import (
    parse_iso_datetime,
    parse_strict_date_text,
    parse_strict_datetime_text,
    parse_strict_time_text,
)
from fatebridge.utils.errors import LocalClockError, ParameterError
from fatebridge.utils.input_guards import StrictNumericBaseModel
from fatebridge.utils.places import (
    BirthPlaceResolution,
    resolve_birth_place_context,
    resolve_place_location,
)
from fatebridge.utils.timezones import parse_timezone_name
from fatebridge.utils.typing_utils import non_none_branches, unwrap_optional

_OFFSET_RE = re.compile(r"^(?:Z|[+-]\d{2}:\d{2}(?::\d{2})?)$")
_DATETIME_OFFSET_SUFFIX_RE = re.compile(r"(?:Z|[+-]\d{2}:\d{2}(?::\d{2})?)$")


class BatchCallLike(Protocol):
    """Minimal structural protocol for a batch call entry during argument mapping."""

    @property
    def subject(self) -> str | None: ...

    @property
    def subjects(self) -> list[str] | None: ...

    @property
    def arguments(self) -> Mapping[str, object]: ...


def _is_valid_gregorian_or_julian_leap_date(year: int, month: int, day: int) -> bool:
    """Allow proleptic Gregorian dates plus Julian century leap days (Feb 29 where year % 4 == 0)."""
    if month == 2 and day == 29 and year % 4 == 0:
        return True
    try:
        date(year, month, day)
        return True
    except ValueError:
        return False


def _effective_place_location(
    longitude: float | None,
    latitude: float | None,
    timezone_name: str | None,
    resolved_place: BirthPlaceResolution | None,
) -> tuple[float | None, float | None, str | None]:
    if resolved_place is None:
        return longitude, latitude, timezone_name
    return (
        resolved_place.longitude if longitude is None else longitude,
        resolved_place.latitude if latitude is None else latitude,
        (
            resolved_place.timezone
            if timezone_name is None and resolved_place.timezone is not None
            else timezone_name
        ),
    )


def resolve_optional_place_location(
    place: str | None,
    longitude: float | None,
    latitude: float | None,
    timezone_name: str | None,
    *,
    place_field: str,
) -> tuple[
    BirthPlaceResolution | None,
    float | None,
    float | None,
    str | None,
    set[str],
]:
    """Resolve missing coordinates/timezone once from place catalog and record filled axes."""
    filled: set[str] = set()
    place_text = (place or "").strip()
    if (
        not place_text
        or place_text == "未提供"
        or (longitude is not None and latitude is not None and timezone_name is not None)
    ):
        return None, longitude, latitude, timezone_name, filled
    resolved = resolve_place_location(place_text, place_field=place_field)
    if longitude is None:
        longitude = resolved.longitude
        filled.add("longitude")
    if latitude is None:
        latitude = resolved.latitude
        filled.add("latitude")
    if timezone_name is None and resolved.timezone is not None:
        timezone_name = resolved.timezone
        filled.add("timezone")
    return resolved, longitude, latitude, timezone_name, filled


class AnalysisContext(StrictNumericBaseModel):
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
    _resolved_place: BirthPlaceResolution | None = PrivateAttr(default=None)
    _place_filled: set[str] = PrivateAttr(default_factory=set)
    _resolved_instant: datetime | None = PrivateAttr(default=None)

    def effective_location(self) -> tuple[float | None, float | None, str | None]:
        return _effective_place_location(
            self.analysis_longitude,
            self.analysis_latitude,
            self.analysis_timezone,
            self._resolved_place,
        )

    @model_validator(mode="after")
    def _normalize_clock_and_place(self) -> AnalysisContext:
        norm_offset: str | None = None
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

            for field_name, val, expected in (
                ("analysis_year", self.analysis_year, parsed_dt_date.year),
                ("analysis_month", self.analysis_month, parsed_dt_date.month),
                ("analysis_day", self.analysis_day, parsed_dt_date.day),
                ("analysis_hour", self.analysis_hour, hour_i),
                ("analysis_minute", self.analysis_minute, min_i),
            ):
                if val is None:
                    setattr(self, field_name, expected)
                elif val != expected:
                    raise PydanticCustomError(
                        "conflicting_analysis_datetime",
                        f"analysis_datetime 与 {field_name} 不一致",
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
        elif (
            self.analysis_year is not None
            and self.analysis_month is not None
            and self.analysis_day is not None
            and 1 <= self.analysis_year <= 9999
            and not _is_valid_gregorian_or_julian_leap_date(
                self.analysis_year, self.analysis_month, self.analysis_day
            )
        ):
            raise PydanticCustomError(
                "invalid_calendar_date",
                "context 年月日不是有效的公历或儒略历日期",
                {"path": "analysis_day"},
            )

        explicit_tz = self.analysis_timezone
        (
            self._resolved_place,
            self.analysis_longitude,
            self.analysis_latitude,
            resolved_tz,
            self._place_filled,
        ) = resolve_optional_place_location(
            self.analysis_place,
            self.analysis_longitude,
            self.analysis_latitude,
            explicit_tz,
            place_field="analysis_place",
        )

        effective_offset = self.analysis_utc_offset or norm_offset
        if explicit_tz is not None:
            self.analysis_timezone = explicit_tz
        elif norm_offset is not None:
            if (
                resolved_tz is not None
                and self.analysis_year is not None
                and self.analysis_month is not None
                and self.analysis_day is not None
                and self.analysis_hour is not None
            ):
                wall = datetime(
                    self.analysis_year,
                    self.analysis_month,
                    self.analysis_day,
                    self.analysis_hour,
                    self.analysis_minute or 0,
                    self.analysis_second or 0,
                )
                try:
                    resolved = resolve_civil_clock(
                        wall,
                        resolved_tz,
                        explicit_offset=norm_offset,
                        offset_field="analysis_utc_offset",
                        timezone_field="analysis_timezone",
                    )
                except (ParameterError, ValueError):
                    self.analysis_timezone = norm_offset
                    self._place_filled.discard("timezone")
                else:
                    self.analysis_timezone = resolved_tz
                    self._resolved_instant = resolved
            else:
                self.analysis_timezone = norm_offset
                self._place_filled.discard("timezone")
        else:
            self.analysis_timezone = resolved_tz

        if self._resolved_instant is None:
            if (
                self.analysis_year is not None
                and self.analysis_month is not None
                and self.analysis_day is not None
                and self.analysis_hour is not None
                and self.analysis_timezone is not None
            ):
                wall = datetime(
                    self.analysis_year,
                    self.analysis_month,
                    self.analysis_day,
                    self.analysis_hour,
                    self.analysis_minute or 0,
                    self.analysis_second or 0,
                )
                try:
                    self._resolved_instant = resolve_civil_clock(
                        wall,
                        self.analysis_timezone,
                        explicit_offset=effective_offset,
                        offset_field="analysis_utc_offset",
                        timezone_field="analysis_timezone",
                    )
                except LocalClockError:
                    if effective_offset is not None:
                        raise
            elif self.analysis_timezone is not None:
                parse_timezone_name(
                    self.analysis_timezone, issue_path="analysis_timezone"
                )

        return self


class SubjectProfile(StrictNumericBaseModel):
    """Reusable subject birth and location profile for batch calls."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    full_name: str | None = Field(
        default=None,
        description="Optional Latin/ASCII full name for Pythagorean/Chaldean numerology",
    )
    gender: Literal["male", "female", "unknown"] | None = None
    birth_year: int | None = None
    birth_month: int | None = Field(default=None, ge=1, le=12)
    birth_day: int | None = Field(default=None, ge=1, le=31)
    birth_hour: int | None = Field(default=None, ge=0, le=23)
    birth_minute: int | None = Field(default=None, ge=0, le=59)
    birth_second: int | None = Field(default=None, ge=0, le=60)
    birth_date: str | None = Field(default=None, description="YYYY-MM-DD")
    birth_time: str | None = Field(default=None, description="HH:MM[:SS]")
    birth_place: str | None = None
    birth_longitude: float | None = Field(default=None, ge=-180, le=180)
    birth_latitude: float | None = Field(default=None, ge=-90, le=90)
    birth_utc_offset: str | None = None
    birth_timezone: str | None = None
    birth_time_unknown: bool | None = Field(default=None, description="未知时辰")
    use_true_solar_time: bool | None = None
    _resolved_place: BirthPlaceResolution | None = PrivateAttr(default=None)
    _place_filled: set[str] = PrivateAttr(default_factory=set)

    def effective_location(self) -> tuple[float | None, float | None, str | None]:
        return _effective_place_location(
            self.birth_longitude,
            self.birth_latitude,
            self.birth_timezone,
            self._resolved_place,
        )

    @model_validator(mode="after")
    def _parse_and_validate_birth_clock(self) -> SubjectProfile:
        if self.birth_time_unknown is True and (
            self.birth_hour is not None
            or self.birth_minute is not None
            or self.birth_second is not None
            or self.birth_time is not None
        ):
            raise PydanticCustomError(
                "conflicting_unknown_birth_time",
                "birth_time_unknown=True 时不能同时提供 birth_hour / birth_minute / birth_second / birth_time",
                {"path": "birth_hour"},
            )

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
            for field_name, val, expected in (
                ("birth_year", self.birth_year, parsed_date.year),
                ("birth_month", self.birth_month, parsed_date.month),
                ("birth_day", self.birth_day, parsed_date.day),
            ):
                if val is None:
                    setattr(self, field_name, expected)
                elif val != expected:
                    raise PydanticCustomError(
                        "conflicting_birth_date",
                        f"birth_date 与 {field_name} 不一致",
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
                hour, minute, second = parse_strict_time_text(
                    self.birth_time, allow_leap_second=True
                )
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
            for field_name, val, expected in (
                ("birth_hour", self.birth_hour, hour),
                ("birth_minute", self.birth_minute, minute),
            ):
                if val is None:
                    setattr(self, field_name, expected)
                elif val != expected:
                    raise PydanticCustomError(
                        "conflicting_birth_time",
                        f"birth_time 与 {field_name} 不一致",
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

        (
            self._resolved_place,
            self.birth_longitude,
            self.birth_latitude,
            self.birth_timezone,
            self._place_filled,
        ) = resolve_optional_place_location(
            self.birth_place,
            self.birth_longitude,
            self.birth_latitude,
            self.birth_timezone,
            place_field="birth_place",
        )
        return self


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


def _aware_datetime_string(
    date_str: str | None,
    hour: int | None,
    minute: int | None,
    second: int | None,
    timezone_name: str | None,
    utc_offset: str | None,
    *,
    offset_field: str = "analysis_utc_offset",
    timezone_field: str | None = "analysis_timezone",
) -> str | None:
    if date_str is None or hour is None:
        return None
    mm = minute if minute is not None else 0
    ss = second if second is not None else 0
    wall = datetime.fromisoformat(f"{date_str}T{hour:02d}:{mm:02d}:{ss:02d}")
    normalized_offset: str | None = "+00:00" if utc_offset == "Z" else utc_offset
    effective_zone = timezone_name or normalized_offset
    if effective_zone is None:
        return None
    resolved = resolve_civil_clock(
        wall,
        effective_zone,
        normalized_offset,
        offset_field=offset_field,
        timezone_field=timezone_field,
    )
    return resolved.isoformat()


def _resolve_location_mapping(
    *,
    place: str | None,
    longitude: float | None,
    latitude: float | None,
    timezone_name: str | None,
    utc_offset: str | None,
    resolved_place: BirthPlaceResolution | None,
    field_prefix: str,
    explicit_args: Mapping[str, object],
    include_utc_offset: bool = True,
    place_filled: set[str] | frozenset[str] = frozenset(),
    target_accepts_place: bool = False,
) -> dict[str, object | None]:
    explicit_place = explicit_args.get(f"{field_prefix}place")
    has_explicit_place = isinstance(explicit_place, str) and bool(
        explicit_place.strip()
    )
    has_explicit_coords = (
        explicit_args.get(f"{field_prefix}longitude") is not None
        or explicit_args.get(f"{field_prefix}latitude") is not None
    )
    if has_explicit_place:
        return {}
    if has_explicit_coords:
        result: dict[str, object | None] = {
            f"{field_prefix}longitude": longitude,
            f"{field_prefix}latitude": latitude,
            f"{field_prefix}timezone": timezone_name,
        }
        if include_utc_offset:
            result[f"{field_prefix}utc_offset"] = utc_offset
        return result
    eff_lon, eff_lat, eff_tz = _effective_place_location(
        longitude, latitude, timezone_name, resolved_place
    )
    defer_to_target_place = target_accepts_place and bool(place and place.strip())
    result = {
        f"{field_prefix}place": place,
        f"{field_prefix}longitude": (
            None if defer_to_target_place and "longitude" in place_filled else eff_lon
        ),
        f"{field_prefix}latitude": (
            None if defer_to_target_place and "latitude" in place_filled else eff_lat
        ),
        f"{field_prefix}timezone": (
            None if defer_to_target_place and "timezone" in place_filled else eff_tz
        ),
    }
    if include_utc_offset:
        result[f"{field_prefix}utc_offset"] = utc_offset
    return result


def _unwrap_list_item_model(annotation: object) -> type[BaseModel] | None:
    for branch in non_none_branches(annotation):
        if get_origin(branch) is list:
            members = get_args(branch)
            if members:
                item = unwrap_optional(members[0])
                if isinstance(item, type) and issubclass(item, BaseModel):
                    return item
    return None


def _map_subject_to_minggua(
    subject_key: str,
    profile: SubjectProfile,
    target_fields: Mapping[str, FieldInfo],
    *,
    include_subject_id: bool,
    explicit_args: Mapping[str, object] | None = None,
) -> dict[str, object]:
    args = explicit_args or {}
    mapped: dict[str, object] = {}
    if include_subject_id and "subject_id" in target_fields:
        mapped["subject_id"] = subject_key
    explicit_place = args.get("birth_place")
    has_explicit_place = (
        not include_subject_id
        and isinstance(explicit_place, str)
        and bool(explicit_place.strip())
    )
    explicit_tz = args.get("birth_timezone") if not include_subject_id else None
    _, _, eff_tz = profile.effective_location()
    if has_explicit_place:
        tz_for_birth = (
            explicit_tz
            if isinstance(explicit_tz, str) and explicit_tz.strip()
            else resolve_place_location(
                str(explicit_place).strip(), place_field="birth_place"
            ).timezone
        )
    else:
        tz_for_birth = (
            explicit_tz
            if isinstance(explicit_tz, str) and explicit_tz.strip()
            else eff_tz
        )
        if "birth_timezone" in target_fields and eff_tz is not None:
            mapped["birth_timezone"] = eff_tz
    if profile.gender is not None and "gender" in target_fields:
        mapped["gender"] = profile.gender

    birth_date_text = _subject_date_string(profile)
    if (
        profile.birth_hour is not None
        and not profile.birth_time_unknown
        and "birth_at" in target_fields
        and (include_subject_id or "birth_at" not in args)
    ):
        birth_at = _aware_datetime_string(
            birth_date_text,
            profile.birth_hour,
            profile.birth_minute,
            profile.birth_second,
            tz_for_birth,
            profile.birth_utc_offset if not has_explicit_place else None,
            offset_field="birth_utc_offset",
            timezone_field="birth_timezone",
        )
        if birth_at is not None:
            mapped["birth_at"] = birth_at
            return mapped
    if birth_date_text is not None and "birth_date" in target_fields:
        mapped["birth_date"] = birth_date_text
    return mapped


def _map_subject_with_prefix(
    subject_key: str,
    profile: SubjectProfile,
    target_fields: Mapping[str, FieldInfo],
    *,
    prefix: str,
    include_true_solar_time: bool = True,
    explicit_args: Mapping[str, object] | None = None,
) -> dict[str, object]:
    args = explicit_args or {}
    mapped: dict[str, object] = {}
    name_field = f"{prefix}name"
    name_value = (
        profile.name
        if profile.name is not None
        else (
            subject_key
            if name_field in target_fields and target_fields[name_field].is_required()
            else None
        )
    )
    candidate_values: dict[str, object | None] = {
        f"{prefix}name": name_value,
        f"{prefix}full_name": profile.full_name,
        f"{prefix}gender": profile.gender,
        f"{prefix}birth_year": profile.birth_year,
        f"{prefix}birth_month": profile.birth_month,
        f"{prefix}birth_day": profile.birth_day,
        f"{prefix}birth_hour": profile.birth_hour,
        f"{prefix}birth_minute": profile.birth_minute,
        f"{prefix}birth_second": profile.birth_second,
        f"{prefix}birth_date": _subject_date_string(profile),
        f"{prefix}birth_time_unknown": profile.birth_time_unknown,
    }
    if include_true_solar_time:
        candidate_values[f"{prefix}use_true_solar_time"] = profile.use_true_solar_time
    candidate_values.update(
        _resolve_location_mapping(
            place=profile.birth_place,
            longitude=profile.birth_longitude,
            latitude=profile.birth_latitude,
            timezone_name=profile.birth_timezone,
            utc_offset=profile.birth_utc_offset,
            resolved_place=profile._resolved_place,
            field_prefix=f"{prefix}birth_",
            explicit_args=args,
            place_filled=profile._place_filled,
            target_accepts_place=f"{prefix}birth_place" in target_fields,
        )
    )
    for key, value in candidate_values.items():
        if key in target_fields and value is not None:
            mapped[key] = value
    return mapped


def _map_subject_to_analysis_clock(
    profile: SubjectProfile,
    target_fields: Mapping[str, FieldInfo],
    *,
    include_true_solar_time: bool = True,
    explicit_args: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Map SubjectProfile birth clock & location to canonical analysis_* fields."""
    args = explicit_args or {}
    mapped: dict[str, object] = {}
    candidate_values: dict[str, object | None] = {
        "name": profile.name,
        "gender": profile.gender,
        "analysis_year": profile.birth_year,
        "analysis_month": profile.birth_month,
        "analysis_day": profile.birth_day,
        "analysis_hour": profile.birth_hour,
        "analysis_minute": profile.birth_minute,
        "analysis_second": profile.birth_second,
    }
    if include_true_solar_time:
        candidate_values["use_true_solar_time"] = profile.use_true_solar_time
    candidate_values.update(
        _resolve_location_mapping(
            place=profile.birth_place,
            longitude=profile.birth_longitude,
            latitude=profile.birth_latitude,
            timezone_name=profile.birth_timezone,
            utc_offset=profile.birth_utc_offset,
            resolved_place=profile._resolved_place,
            field_prefix="analysis_",
            explicit_args=args,
            place_filled=profile._place_filled,
            target_accepts_place="analysis_place" in target_fields,
        )
    )
    for key, value in candidate_values.items():
        if key in target_fields and value is not None:
            mapped[key] = value
    return mapped


def _is_date_clock_target(
    policy: BatchInputPolicy, target_fields: Mapping[str, FieldInfo]
) -> bool:
    return policy.subject_mode == "date_clock" or (
        "analysis_year" in target_fields
        and "birth_year" not in target_fields
        and "birth_date" not in target_fields
    )


def _map_single_subject(
    subject_key: str,
    profile: SubjectProfile,
    target_fields: Mapping[str, FieldInfo],
    *,
    policy: BatchInputPolicy,
    explicit_args: Mapping[str, object] | None = None,
) -> dict[str, object]:
    if policy.subject_mode == "exclusive_birth_record":
        return _map_subject_to_minggua(
            subject_key,
            profile,
            target_fields,
            include_subject_id=False,
            explicit_args=explicit_args,
        )

    include_tst = policy.true_solar_time_scope == "birth"
    if _is_date_clock_target(policy, target_fields):
        return _map_subject_to_analysis_clock(
            profile,
            target_fields,
            include_true_solar_time=include_tst,
            explicit_args=explicit_args,
        )

    return _map_subject_with_prefix(
        subject_key,
        profile,
        target_fields,
        prefix="",
        include_true_solar_time=include_tst,
        explicit_args=explicit_args,
    )


def _map_multi_subjects(
    spec: ToolSpec,
    subject_keys: list[str],
    subjects: Mapping[str, SubjectProfile],
    target_fields: Mapping[str, FieldInfo],
    *,
    explicit_args: Mapping[str, object] | None = None,
) -> dict[str, object]:
    args = explicit_args or {}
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

    if (
        policy.subject_mode == "birth_fields"
        and policy.partner_field is not None
        and policy.partner_field in target_fields
    ):
        if len(subject_keys) not in {1, 2}:
            raise ParameterError(
                f"工具 {spec.name} 需要 1 或 2 个 subjects",
                [
                    {
                        "path": "subjects",
                        "code": "invalid_subject_count",
                        "constraints": {
                            "min_count": 1,
                            "max_count": 2,
                            "actual_count": len(subject_keys),
                        },
                    }
                ],
            )
        merged = _map_subject_with_prefix(
            subject_keys[0],
            subjects[subject_keys[0]],
            target_fields,
            prefix="",
            explicit_args=args,
        )
        if len(subject_keys) == 2:
            partner_profile = subjects[subject_keys[1]]
            _, _, partner_eff_tz = partner_profile.effective_location()
            partner_unknown = bool(partner_profile.birth_time_unknown)
            partner_candidates: dict[str, object | None] = {
                "name": partner_profile.name,
                "birth_year": partner_profile.birth_year,
                "birth_month": partner_profile.birth_month,
                "birth_day": partner_profile.birth_day,
                "birth_hour": None if partner_unknown else partner_profile.birth_hour,
                "birth_minute": (
                    None
                    if partner_unknown
                    else (
                        partner_profile.birth_minute
                        if partner_profile.birth_minute is not None
                        else (0 if partner_profile.birth_hour is not None else None)
                    )
                ),
                "birth_second": (
                    None if partner_unknown else partner_profile.birth_second
                ),
                "birth_place": partner_profile.birth_place,
                "birth_timezone": partner_eff_tz,
                "birth_utc_offset": partner_profile.birth_utc_offset,
            }
            merged[policy.partner_field] = {
                key: value
                for key, value in partner_candidates.items()
                if value is not None
            }
        return merged

    if (
        policy.subject_mode == "birth_fields"
        and policy.optional_pair_prefix is not None
    ):
        if len(subject_keys) not in {1, 2}:
            raise ParameterError(
                f"工具 {spec.name} 需要 1 或 2 个 subjects",
                [
                    {
                        "path": "subjects",
                        "code": "invalid_subject_count",
                        "constraints": {
                            "min_count": 1,
                            "max_count": 2,
                            "actual_count": len(subject_keys),
                        },
                    }
                ],
            )
        merged = _map_subject_with_prefix(
            subject_keys[0],
            subjects[subject_keys[0]],
            target_fields,
            prefix="",
            explicit_args=args,
        )
        if len(subject_keys) == 2:
            merged.update(
                _map_subject_with_prefix(
                    subject_keys[1],
                    subjects[subject_keys[1]],
                    target_fields,
                    prefix=policy.optional_pair_prefix,
                    explicit_args=args,
                )
            )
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
        for key, prefix in zip(subject_keys, policy.pair_prefixes, strict=True):
            merged.update(
                _map_subject_with_prefix(
                    key,
                    subjects[key],
                    target_fields,
                    prefix=prefix,
                    explicit_args=args,
                )
            )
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


def _context_aware_datetime_string(
    context: AnalysisContext,
    *,
    timezone_override: str | None = None,
    utc_offset_override: str | None = None,
    has_location_override: bool = False,
) -> str | None:
    """Resolve and validate a timezone-aware ISO-8601 datetime string from AnalysisContext."""
    _, _, eff_tz = context.effective_location()
    effective_tz = timezone_override if timezone_override is not None else eff_tz
    effective_offset = (
        utc_offset_override
        if utc_offset_override is not None
        else (None if has_location_override else context.analysis_utc_offset)
    )
    if (
        not has_location_override
        and timezone_override is None
        and utc_offset_override is None
        and context._resolved_instant is not None
    ):
        utcoffset = context._resolved_instant.utcoffset()
        if utcoffset is not None:
            return (
                f"{context._resolved_instant.strftime('%Y-%m-%dT%H:%M:%S')}"
                f"{format_utc_offset(utcoffset)}"
            )
    if (
        not has_location_override
        and timezone_override is None
        and utc_offset_override is None
        and context.analysis_datetime is not None
        and _DATETIME_OFFSET_SUFFIX_RE.search(context.analysis_datetime)
    ):
        if (
            effective_tz is not None
            and not _OFFSET_RE.match(effective_tz)
            and effective_tz.upper() != "UTC"
        ):
            _aware_datetime_string(
                _context_date_string(context),
                context.analysis_hour,
                context.analysis_minute,
                context.analysis_second,
                effective_tz,
                effective_offset,
                offset_field="analysis_utc_offset",
                timezone_field="analysis_timezone",
            )
        return context.analysis_datetime
    return _aware_datetime_string(
        _context_date_string(context),
        context.analysis_hour,
        context.analysis_minute,
        context.analysis_second,
        effective_tz,
        effective_offset,
        offset_field="analysis_utc_offset",
        timezone_field="analysis_timezone",
    )


def _parse_context_aware_datetime(text: str) -> datetime | None:
    if not _DATETIME_OFFSET_SUFFIX_RE.search(text):
        return None
    norm = f"{text[:-1]}+00:00" if text.endswith("Z") else text
    return parse_iso_datetime(norm)


def _strip_overridden_location_fields(
    resolved: dict[str, object],
    explicit_args: Mapping[str, object],
    *,
    prefix: str,
    place_filled: set[str],
) -> None:
    """Invalidate inherited/place-resolved coords or timezone when call.arguments overrides location."""
    place_key = f"{prefix}place"
    lon_key = f"{prefix}longitude"
    lat_key = f"{prefix}latitude"
    tz_key = f"{prefix}timezone"
    offset_key = f"{prefix}utc_offset"

    explicit_place = explicit_args.get(place_key)
    has_explicit_place = isinstance(explicit_place, str) and bool(
        explicit_place.strip()
    )
    has_explicit_lon = explicit_args.get(lon_key) is not None
    has_explicit_lat = explicit_args.get(lat_key) is not None

    if has_explicit_place:
        for key in (lon_key, lat_key, tz_key, offset_key):
            if key not in explicit_args:
                resolved.pop(key, None)
    elif has_explicit_lon or has_explicit_lat:
        if place_key not in explicit_args:
            resolved.pop(place_key, None)
        if (
            not has_explicit_lon
            and "longitude" in place_filled
            and lon_key not in explicit_args
        ):
            resolved.pop(lon_key, None)
        if (
            not has_explicit_lat
            and "latitude" in place_filled
            and lat_key not in explicit_args
        ):
            resolved.pop(lat_key, None)
        if "timezone" in place_filled and tz_key not in explicit_args:
            resolved.pop(tz_key, None)


def _map_analysis_context(
    context: AnalysisContext,
    target_fields: Mapping[str, FieldInfo],
    *,
    request_model: type[BaseModel],
    policy: BatchInputPolicy,
    explicit_args: Mapping[str, object],
    defaults: Mapping[str, object],
    requires_full_analysis_location: bool = False,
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

    prefix = "analysis_"
    skip_analysis_clock = (
        explicit_args.get("analysis_age") is not None
        or defaults.get("analysis_age") is not None
    )
    explicit_place = explicit_args.get(f"{prefix}place")
    has_explicit_place = isinstance(explicit_place, str) and bool(
        explicit_place.strip()
    )
    has_explicit_lon = explicit_args.get(f"{prefix}longitude") is not None
    has_explicit_lat = explicit_args.get(f"{prefix}latitude") is not None
    has_explicit_coords = has_explicit_lon or has_explicit_lat

    if not has_explicit_place:
        if not has_explicit_coords:
            candidate_values[f"{prefix}place"] = context.analysis_place
        if has_explicit_lon or not (
            has_explicit_coords and "longitude" in context._place_filled
        ):
            candidate_values[f"{prefix}longitude"] = context.analysis_longitude
        if has_explicit_lat or not (
            has_explicit_coords and "latitude" in context._place_filled
        ):
            candidate_values[f"{prefix}latitude"] = context.analysis_latitude
        if not is_solar_clock:
            if not (has_explicit_coords and "timezone" in context._place_filled):
                candidate_values[f"{prefix}timezone"] = context.analysis_timezone
            candidate_values[f"{prefix}utc_offset"] = context.analysis_utc_offset

    if requires_full_analysis_location and not is_solar_clock:
        effective_place = (
            explicit_place
            if has_explicit_place
            else candidate_values.get(f"{prefix}place")
        )
        effective_lon = (
            explicit_args.get(f"{prefix}longitude")
            if has_explicit_lon
            else candidate_values.get(f"{prefix}longitude")
        )
        effective_lat = (
            explicit_args.get(f"{prefix}latitude")
            if has_explicit_lat
            else candidate_values.get(f"{prefix}latitude")
        )
        has_loc = (
            isinstance(effective_place, str) and bool(effective_place.strip())
        ) or (effective_lon is not None and effective_lat is not None)
        if not has_loc and f"{prefix}timezone" not in explicit_args:
            candidate_values.pop(f"{prefix}timezone", None)
            candidate_values.pop(f"{prefix}utc_offset", None)

    has_explicit_ymd = any(
        explicit_args.get(k) is not None
        for k in ("analysis_year", "analysis_month", "analysis_day")
    )
    has_explicit_dt = any(
        explicit_args.get(k) is not None
        for k in ("analysis_datetime", "query_at", "transit_datetime")
    )

    if not skip_analysis_clock and not has_explicit_dt:
        candidate_values.update(
            {
                f"{prefix}year": context.analysis_year,
                f"{prefix}month": context.analysis_month,
                f"{prefix}day": context.analysis_day,
                f"{prefix}hour": context.analysis_hour,
                f"{prefix}minute": context.analysis_minute,
                f"{prefix}second": context.analysis_second,
            }
        )

    need_analysis_dt = (
        "analysis_datetime" in target_fields
        and explicit_args.get("analysis_datetime") is None
        and not skip_analysis_clock
        and not has_explicit_ymd
    )
    need_query_at = (
        "query_at" in target_fields
        and explicit_args.get("query_at") is None
        and explicit_args.get("effective_year") is None
        and not skip_analysis_clock
        and not has_explicit_ymd
    )
    need_transit_dt = (
        "transit_datetime" in target_fields
        and explicit_args.get("transit_datetime") is None
        and not skip_analysis_clock
        and not has_explicit_ymd
    )
    if need_analysis_dt or need_query_at or need_transit_dt:
        explicit_tz = explicit_args.get(f"{prefix}timezone")
        tz_override = (
            explicit_tz.strip()
            if isinstance(explicit_tz, str) and explicit_tz.strip()
            else None
        )
        if tz_override is None and has_explicit_place:
            tz_override = resolve_place_location(
                str(explicit_place).strip(), place_field=f"{prefix}place"
            ).timezone
        explicit_offset = explicit_args.get(f"{prefix}utc_offset")
        offset_override = (
            explicit_offset.strip()
            if isinstance(explicit_offset, str) and explicit_offset.strip()
            else None
        )
        aware_dt = _context_aware_datetime_string(
            context,
            timezone_override=tz_override,
            utc_offset_override=offset_override,
            has_location_override=has_explicit_place or has_explicit_coords,
        )
        if aware_dt is not None:
            if need_analysis_dt:
                candidate_values["analysis_datetime"] = aware_dt
            if need_query_at:
                candidate_values["query_at"] = aware_dt
            if need_transit_dt:
                candidate_values["transit_datetime"] = aware_dt

    if policy.true_solar_time_scope == "analysis":
        candidate_values["use_true_solar_time"] = context.use_true_solar_time

    context_hook = getattr(request_model, "batch_context_fields", None)
    hook_fields: Collection[str] | None = (
        context_hook(explicit_args) if callable(context_hook) else None
    )
    allowed_fields = set(hook_fields) if hook_fields is not None else None

    for key, value in candidate_values.items():
        if (
            key in target_fields
            and value is not None
            and (allowed_fields is None or key in allowed_fields)
        ):
            mapped[key] = value
    return mapped


def _clear_unknown_birth_time_defaults(
    resolved: dict[str, object],
    *,
    prefix: str = "",
    date_clock: bool = False,
) -> None:
    keys = (
        ("analysis_hour", "analysis_minute", "analysis_second", "analysis_datetime")
        if date_clock
        else (
            f"{prefix}birth_hour",
            f"{prefix}birth_minute",
            f"{prefix}birth_second",
            f"{prefix}birth_time",
        )
    )
    for key in keys:
        resolved.pop(key, None)


def _subject_prefixes_for_call(
    spec: ToolSpec,
    call: BatchCallLike,
    subjects: Mapping[str, SubjectProfile],
) -> list[tuple[str, SubjectProfile]]:
    policy = spec.batch_policy
    if call.subjects is not None:
        if policy.subject_mode == "pair":
            return [
                (prefix, subjects[key])
                for key, prefix in zip(call.subjects, policy.pair_prefixes, strict=True)
            ]
        if (
            policy.subject_mode == "birth_fields"
            and policy.optional_pair_prefix is not None
        ):
            pairs = [("", subjects[call.subjects[0]])]
            if len(call.subjects) == 2:
                pairs.append((policy.optional_pair_prefix, subjects[call.subjects[1]]))
            return pairs
        if policy.subject_mode == "birth_fields" and policy.partner_field is not None:
            return [("", subjects[call.subjects[0]])]
        return []
    if call.subject is not None:
        if _is_date_clock_target(policy, spec.request_model.model_fields):
            return []
        return [("", subjects[call.subject])]
    return []


def resolve_call_with_clock(
    spec: ToolSpec,
    call: BatchCallLike,
    *,
    subjects: Mapping[str, SubjectProfile],
    defaults: Mapping[str, object],
    context: AnalysisContext | None = None,
    explicit_arguments: Mapping[str, object] | None = None,
) -> tuple[dict[str, object], str | None]:
    """Resolve call arguments and optional per-call as_of override for instant parity."""
    policy = spec.batch_policy
    model_fields = spec.request_model.model_fields
    call_args = call.arguments if explicit_arguments is None else explicit_arguments
    resolved: dict[str, object] = {
        key: deepcopy(value) for key, value in defaults.items() if key in model_fields
    }

    if context is not None:
        resolved.update(
            _map_analysis_context(
                context,
                model_fields,
                request_model=spec.request_model,
                policy=policy,
                explicit_args=call_args,
                defaults=defaults,
                requires_full_analysis_location=hasattr(
                    spec.request_model, "_resolve_and_validate_analysis_location"
                ),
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
            _map_multi_subjects(
                spec,
                call.subjects,
                subjects,
                model_fields,
                explicit_args=call_args,
            )
        )
        if policy.subject_mode == "pair":
            for key, prefix in zip(call.subjects, policy.pair_prefixes, strict=True):
                if subjects[key].birth_time_unknown:
                    _clear_unknown_birth_time_defaults(resolved, prefix=prefix)
        elif policy.subject_mode == "birth_fields":
            if subjects[call.subjects[0]].birth_time_unknown:
                _clear_unknown_birth_time_defaults(resolved, prefix="")
            if (
                policy.optional_pair_prefix is not None
                and len(call.subjects) == 2
                and subjects[call.subjects[1]].birth_time_unknown
            ):
                _clear_unknown_birth_time_defaults(
                    resolved, prefix=policy.optional_pair_prefix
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
                _map_multi_subjects(
                    spec,
                    [call.subject],
                    subjects,
                    model_fields,
                    explicit_args=call_args,
                )
            )
        else:
            profile = subjects[call.subject]
            resolved.update(
                _map_single_subject(
                    call.subject,
                    profile,
                    model_fields,
                    policy=policy,
                    explicit_args=call_args,
                )
            )
            if profile.birth_time_unknown:
                _clear_unknown_birth_time_defaults(
                    resolved,
                    prefix="",
                    date_clock=_is_date_clock_target(policy, model_fields),
                )

    prefixes: tuple[str, ...] = ("", *policy.pair_prefixes)
    if policy.optional_pair_prefix:
        prefixes = (*prefixes, policy.optional_pair_prefix)
    for prefix in dict.fromkeys(prefixes):
        has_arg_place = isinstance(
            call_args.get(f"{prefix}birth_place"), str
        ) and bool(str(call_args.get(f"{prefix}birth_place")).strip())
        has_arg_coords = (
            call_args.get(f"{prefix}birth_longitude") is not None
            or call_args.get(f"{prefix}birth_latitude") is not None
        )
        if has_arg_place or has_arg_coords:
            for loc_suffix in (
                "birth_place",
                "birth_longitude",
                "birth_latitude",
                "birth_timezone",
                "birth_utc_offset",
            ):
                resolved.pop(f"{prefix}{loc_suffix}", None)

    if (
        call.subjects is not None
        and len(call.subjects) == 2
        and policy.subject_mode == "birth_fields"
        and policy.optional_pair_prefix is not None
    ):
        pair_prefix = policy.optional_pair_prefix
        p2_profile = subjects[call.subjects[1]]
        merged_preview = {**resolved, **call_args}
        has_p2_ymd = all(
            merged_preview.get(f"{pair_prefix}birth_{part}") is not None
            for part in ("year", "month", "day")
        )
        has_p2_full_name = (
            f"{pair_prefix}full_name" in model_fields
            and isinstance(merged_preview.get(f"{pair_prefix}full_name"), str)
            and bool(str(merged_preview.get(f"{pair_prefix}full_name")).strip())
        )
        if not has_p2_ymd and not has_p2_full_name:
            raise ParameterError(
                f"工具 {spec.name} 的第二个对象 {call.subjects[1]!r} 缺少合盘所需的出生日期或全名字段",
                [
                    {
                        "path": "subjects.1",
                        "code": "incomplete_pair_subject",
                        "constraints": {
                            "subject_key": call.subjects[1],
                            "has_name_only": p2_profile.name is not None,
                        },
                    }
                ],
            )

    if policy.subject_mode == "exclusive_birth_record":
        override_birth_keys = {"birth_at", "birth_date", "birth_year"}.intersection(
            call_args
        )
        if override_birth_keys:
            for key in ("birth_at", "birth_date", "birth_year"):
                if key not in call_args:
                    resolved.pop(key, None)

    for prefix, profile in _subject_prefixes_for_call(spec, call, subjects):
        _strip_overridden_location_fields(
            resolved,
            call_args,
            prefix=f"{prefix}birth_",
            place_filled=profile._place_filled,
        )
    if call.subject is not None and _is_date_clock_target(policy, model_fields):
        _strip_overridden_location_fields(
            resolved,
            call_args,
            prefix="analysis_",
            place_filled=subjects[call.subject]._place_filled,
        )
    elif context is not None:
        _strip_overridden_location_fields(
            resolved,
            call_args,
            prefix="analysis_",
            place_filled=context._place_filled,
        )

    is_date_clock = call.subject is not None and _is_date_clock_target(
        policy, model_fields
    )
    if is_date_clock and call.subject is not None:
        if subjects[call.subject].birth_time_unknown is True:
            for clock_key in ("analysis_hour", "analysis_minute", "analysis_second"):
                if clock_key not in call_args:
                    resolved.pop(clock_key, None)
            if call_args.get("analysis_hour") is None:
                raise ParameterError(
                    f"对象 {call.subject!r} 声明了 birth_time_unknown=True，但工具 {spec.name} 需要确定的小时信息",
                    [
                        {
                            "path": "analysis_hour",
                            "code": "birth_time_unknown_unsupported",
                        }
                    ],
                )
    else:
        for prefix, profile in _subject_prefixes_for_call(spec, call, subjects):
            if profile.birth_time_unknown is not True:
                continue
            unknown_key = f"{prefix}birth_time_unknown"
            hour_key = f"{prefix}birth_hour"
            for clock_key in (
                hour_key,
                f"{prefix}birth_minute",
                f"{prefix}birth_second",
            ):
                if clock_key not in call_args:
                    resolved.pop(clock_key, None)
            if (
                unknown_key not in model_fields
                and hour_key in model_fields
                and model_fields[hour_key].is_required()
                and call_args.get(hour_key) is None
            ):
                raise ParameterError(
                    f"工具 {spec.name} 不支持未知时辰（birth_time_unknown=True），且不能由 defaults 补填 {hour_key}",
                    [
                        {
                            "path": hour_key,
                            "code": "birth_time_unknown_unsupported",
                        }
                    ],
                )

    for key, value in call_args.items():
        resolved[key] = deepcopy(value)

    call_as_of: str | None = None
    has_explicit_clock_override = any(
        key in call_args
        for key in (
            "analysis_year",
            "analysis_month",
            "analysis_day",
            "analysis_hour",
            "analysis_minute",
            "analysis_second",
            "analysis_datetime",
            "query_at",
            "transit_datetime",
            "analysis_age",
        )
    )
    skip_clock = defaults.get("analysis_age") is not None
    if (
        context is not None
        and context._resolved_instant is not None
        and not has_explicit_clock_override
        and not skip_clock
        and "analysis_year" in model_fields
        and "analysis_timezone" not in model_fields
        and "analysis_datetime" not in model_fields
        and "query_at" not in model_fields
        and "transit_datetime" not in model_fields
    ):
        target_tz_name = resolved.get("birth_timezone")
        if not (isinstance(target_tz_name, str) and target_tz_name.strip()):
            target_place = resolved.get("birth_place")
            if isinstance(target_place, str) and target_place.strip():
                target_tz_name = resolve_birth_place_context(target_place).timezone
        if isinstance(target_tz_name, str) and target_tz_name.strip():
            target_zone = parse_timezone_name(target_tz_name)
            local_dt = context._resolved_instant.astimezone(target_zone)
            lossy_second = (
                local_dt.second != 0 and "analysis_second" not in model_fields
            )
            lossy_fold = (
                local_dt.utcoffset()
                != local_dt.replace(fold=1 - local_dt.fold).utcoffset()
                and "analysis_utc_offset" not in model_fields
            )
            if (lossy_second or lossy_fold) and not model_fields[
                "analysis_year"
            ].is_required():
                for clock_key in (
                    "analysis_year",
                    "analysis_month",
                    "analysis_day",
                    "analysis_hour",
                    "analysis_minute",
                    "analysis_second",
                ):
                    resolved.pop(clock_key, None)
                call_as_of = _context_aware_datetime_string(context)
            else:
                resolved["analysis_year"] = local_dt.year
                if "analysis_month" in model_fields:
                    resolved["analysis_month"] = local_dt.month
                if "analysis_day" in model_fields:
                    resolved["analysis_day"] = local_dt.day
                if "analysis_hour" in model_fields:
                    resolved["analysis_hour"] = local_dt.hour
                if "analysis_minute" in model_fields:
                    resolved["analysis_minute"] = local_dt.minute
                if "analysis_second" in model_fields:
                    resolved["analysis_second"] = local_dt.second

    return resolved, call_as_of


def resolve_call_arguments(
    spec: ToolSpec,
    call: BatchCallLike,
    *,
    subjects: Mapping[str, SubjectProfile],
    defaults: Mapping[str, object],
    context: AnalysisContext | None = None,
) -> dict[str, object]:
    """Resolve tool arguments with precedence defaults < context < subject(s) < call.arguments."""
    resolved, _ = resolve_call_with_clock(
        spec,
        call,
        subjects=subjects,
        defaults=defaults,
        context=context,
    )
    return resolved
