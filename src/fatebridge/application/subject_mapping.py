"""Subject, analysis-context, and location mapping helpers for batch execution."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from copy import deepcopy
from datetime import date, datetime
from typing import Literal, Protocol, TypeVar, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator
from pydantic.config import JsonDict
from pydantic.fields import FieldInfo
from pydantic_core import PydanticCustomError

from fatebridge.application.tool_spec import BatchInputPolicy, ToolSpec
from fatebridge.utils.birth_time_window import validate_birth_time_window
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
_CLK_PARTS = ("year", "month", "day", "hour", "minute", "second")
_LOC_AXES = ("place", "longitude", "latitude", "timezone", "utc_offset")
_T = TypeVar("_T")


class BatchCallLike(Protocol):
    """Minimal structural protocol for a batch call entry during argument mapping."""

    @property
    def subject(self) -> str | None: ...
    @property
    def subjects(self) -> list[str] | None: ...
    @property
    def arguments(self) -> Mapping[str, object]: ...


def _param_error(message: str, path: str, code: str, **kw: object) -> ParameterError:
    return ParameterError(
        message, [{"path": path, "code": code, **({"constraints": kw} if kw else {})}]
    )


def _is_valid_calendar_date(
    year: int, month: int, day: int, *, allow_julian: bool
) -> bool:
    if allow_julian and month == 2 and day == 29 and year % 4 == 0:
        return True
    try:
        date(year, month, day)
        return True
    except ValueError:
        return False


def _nonblank_str(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _reconcile_fields(
    model: BaseModel,
    pairs: tuple[tuple[str, int | None], ...],
    *,
    code: str,
    label: str,
    path: str,
) -> None:
    for field_name, expected in pairs:
        if expected is None:
            continue
        current = getattr(model, field_name)
        if current is None:
            setattr(model, field_name, expected)
        elif current != expected:
            raise PydanticCustomError(
                code, f"{label} 与 {field_name} 不一致", {"path": path}
            )


def _parse_clock_part(
    parser: Callable[[str], _T],
    text: str,
    path: str,
    fmt_code: str,
    val_code: str,
    date_code: str | None = None,
) -> _T:
    try:
        return parser(text)
    except ValueError as exc:
        msg = str(exc)
        code = (
            fmt_code
            if "格式" in msg
            else (val_code if (date_code is None or "范围" in msg) else date_code)
        )
        raise PydanticCustomError(code, msg, {"path": path}) from exc


def resolve_optional_place_location(
    place: str | None,
    longitude: float | None,
    latitude: float | None,
    timezone_name: str | None,
    *,
    place_field: str,
) -> tuple[
    BirthPlaceResolution | None, float | None, float | None, str | None, set[str]
]:
    """Resolve missing coordinates/timezone once from place catalog and record filled axes."""
    filled: set[str] = set()
    place_text = _nonblank_str(place)
    if (
        not place_text
        or place_text == "未提供"
        or (
            longitude is not None and latitude is not None and timezone_name is not None
        )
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


def _resolve_model_place(
    model: BaseModel, prefix: str
) -> tuple[BirthPlaceResolution | None, str | None, set[str]]:
    existing_resolved = getattr(model, "_resolved_place", None)
    existing_filled = getattr(model, "_place_filled", None)
    if existing_resolved is not None and existing_filled:
        return (
            existing_resolved,
            getattr(model, f"{prefix}timezone"),
            set(existing_filled),
        )
    res, lon, lat, tz, filled = resolve_optional_place_location(
        getattr(model, f"{prefix}place"),
        getattr(model, f"{prefix}longitude"),
        getattr(model, f"{prefix}latitude"),
        getattr(model, f"{prefix}timezone"),
        place_field=f"{prefix}place",
    )
    setattr(model, f"{prefix}longitude", lon)
    setattr(model, f"{prefix}latitude", lat)
    return res, tz, filled


def _effective_place_location(
    lon: float | None,
    lat: float | None,
    tz: str | None,
    resolved: BirthPlaceResolution | None,
) -> tuple[float | None, float | None, str | None]:
    if resolved is None:
        return lon, lat, tz
    return (
        resolved.longitude if lon is None else lon,
        resolved.latitude if lat is None else lat,
        resolved.timezone if tz is None and resolved.timezone is not None else tz,
    )


def _strip_schema_titles(schema: JsonDict) -> None:
    """Strip redundant JSON Schema metadata from nested batch $defs to keep MCP wire size compact."""
    schema.pop("title", None)
    schema.pop("description", None)
    props = schema.get("properties")
    if isinstance(props, dict):
        for prop_schema in props.values():
            if isinstance(prop_schema, dict):
                prop_schema.pop("title", None)
                if "default" in prop_schema and prop_schema["default"] is None:
                    prop_schema.pop("default", None)


class AnalysisContext(StrictNumericBaseModel):
    """Shared context."""

    model_config = ConfigDict(
        extra="forbid",
        revalidate_instances="never",
        json_schema_extra=_strip_schema_titles,
    )

    analysis_datetime: str | None = None
    analysis_year: int | None = None
    analysis_month: int | None = Field(default=None, ge=1, le=12)
    analysis_day: int | None = Field(default=None, ge=1, le=31)
    analysis_hour: int | None = Field(default=None, ge=0, le=23)
    analysis_minute: int | None = Field(default=None, ge=0, le=59)
    analysis_second: int | None = Field(default=None, ge=0, le=59)
    analysis_place: str | None = None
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
            parsed_date, (h, m, s), off_s = _parse_clock_part(
                parse_strict_datetime_text,
                self.analysis_datetime,
                "analysis_datetime",
                "invalid_analysis_datetime",
                "invalid_analysis_time",
                "invalid_calendar_date",
            )
            pairs: tuple[tuple[str, int | None], ...] = (
                ("analysis_year", parsed_date.year),
                ("analysis_month", parsed_date.month),
                ("analysis_day", parsed_date.day),
                ("analysis_hour", h),
                ("analysis_minute", m),
                ("analysis_second", s),
            )
            _reconcile_fields(
                self,
                pairs,
                code="conflicting_analysis_datetime",
                label="analysis_datetime",
                path="analysis_datetime",
            )
            if off_s is not None:
                norm_offset = "+00:00" if off_s == "Z" else off_s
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
            and not _is_valid_calendar_date(
                self.analysis_year,
                self.analysis_month,
                self.analysis_day,
                allow_julian=True,
            )
        ):
            raise PydanticCustomError(
                "invalid_calendar_date",
                "context 年月日不是有效的公历或儒略历日期",
                {"path": "analysis_day"},
            )

        explicit_tz = self.analysis_timezone
        self._resolved_place, resolved_tz, self._place_filled = _resolve_model_place(
            self, "analysis_"
        )
        wall = (
            datetime(
                self.analysis_year,
                self.analysis_month,
                self.analysis_day,
                self.analysis_hour,
                self.analysis_minute or 0,
                self.analysis_second or 0,
            )
            if (
                self.analysis_year is not None
                and self.analysis_month is not None
                and self.analysis_day is not None
                and self.analysis_hour is not None
            )
            else None
        )

        def _clk(tz: str, off: str | None) -> datetime:
            assert wall is not None
            return resolve_civil_clock(
                wall,
                tz,
                explicit_offset=off,
                offset_field="analysis_utc_offset",
                timezone_field="analysis_timezone",
            )

        if explicit_tz is not None:
            self.analysis_timezone = explicit_tz
        elif norm_offset is not None:
            if resolved_tz is not None and wall is not None:
                try:
                    self._resolved_instant, self.analysis_timezone = (
                        _clk(resolved_tz, norm_offset),
                        resolved_tz,
                    )
                except (ParameterError, ValueError):
                    self.analysis_timezone = norm_offset
                    self._place_filled.discard("timezone")
            else:
                self.analysis_timezone = norm_offset
                self._place_filled.discard("timezone")
        else:
            self.analysis_timezone = resolved_tz

        eff_offset = self.analysis_utc_offset or norm_offset
        if self._resolved_instant is None:
            if wall is not None and self.analysis_timezone is not None:
                try:
                    self._resolved_instant = _clk(self.analysis_timezone, eff_offset)
                except LocalClockError:
                    if eff_offset is not None:
                        raise
            elif self.analysis_timezone is not None:
                parse_timezone_name(
                    self.analysis_timezone, issue_path="analysis_timezone"
                )
        return self


class SubjectProfile(StrictNumericBaseModel):
    """Subject profile."""

    model_config = ConfigDict(
        extra="forbid",
        revalidate_instances="never",
        json_schema_extra=_strip_schema_titles,
    )

    name: str | None = None
    full_name: str | None = None
    gender: Literal["male", "female", "unknown"] | None = None
    birth_calendar: Literal["solar", "lunar"] | None = None
    birth_is_leap_month: bool | None = None
    birth_year: int | None = None
    birth_month: int | None = Field(default=None, ge=1, le=12)
    birth_day: int | None = Field(default=None, ge=1, le=31)
    birth_hour: int | None = Field(default=None, ge=0, le=23)
    birth_minute: int | None = Field(default=None, ge=0, le=59)
    birth_second: int | None = Field(default=None, ge=0, le=60)
    birth_date: str | None = None
    birth_time: str | None = None
    birth_time_window: list[str] | None = None
    birth_place: str | None = None
    birth_longitude: float | None = Field(default=None, ge=-180, le=180)
    birth_latitude: float | None = Field(default=None, ge=-90, le=90)
    birth_utc_offset: str | None = None
    birth_timezone: str | None = None
    birth_time_unknown: bool | None = None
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
        if self.birth_calendar != "lunar" and self.birth_is_leap_month is not None:
            raise PydanticCustomError(
                "invalid_lunar_options",
                "birth_is_leap_month 仅在 birth_calendar='lunar' 时有效",
                {"path": "birth_is_leap_month"},
            )
        has_exact_clock = any(
            getattr(self, f"birth_{k}") is not None
            for k in ("hour", "minute", "second", "time")
        )
        if self.birth_time_window is not None:
            start_hm, end_hm = validate_birth_time_window(
                self.birth_time_window, path="birth_time_window"
            )
            self.birth_time_window = [start_hm, end_hm]
            if self.birth_time_unknown is True:
                raise PydanticCustomError(
                    "conflicting_unknown_birth_time",
                    "birth_time_window 与 birth_time_unknown=True 互斥",
                    {"path": "birth_time_window"},
                )
            if has_exact_clock:
                raise PydanticCustomError(
                    "conflicting_birth_time_window",
                    "birth_time_window 不能与精确出生时刻 birth_hour / birth_minute / birth_second / birth_time 同时提供",
                    {"path": "birth_time_window"},
                )
        if self.birth_time_unknown is True and has_exact_clock:
            raise PydanticCustomError(
                "conflicting_unknown_birth_time",
                "birth_time_unknown=True 时不能同时提供 birth_hour / birth_minute / birth_second / birth_time",
                {"path": "birth_hour"},
            )
        if self.birth_calendar == "lunar":
            if self.birth_date is not None:
                lunar_match = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", self.birth_date)
                if lunar_match is None:
                    raise PydanticCustomError(
                        "invalid_birth_date_format",
                        "birth_date 须为 YYYY-MM-DD 格式",
                        {"path": "birth_date"},
                    )
                lunar_parts = (
                    int(lunar_match.group(1)),
                    int(lunar_match.group(2)),
                    int(lunar_match.group(3)),
                )
                _reconcile_fields(
                    self,
                    (
                        ("birth_year", lunar_parts[0]),
                        ("birth_month", lunar_parts[1]),
                        ("birth_day", lunar_parts[2]),
                    ),
                    code="conflicting_birth_date",
                    label="birth_date",
                    path="birth_date",
                )
                self.birth_year, self.birth_month, self.birth_day = lunar_parts
            elif not (
                self.birth_year is not None
                and self.birth_month is not None
                and self.birth_day is not None
            ):
                raise PydanticCustomError(
                    "invalid_lunar_options",
                    "birth_calendar='lunar' 需要提供 birth_date 或完整的农历 birth_year/birth_month/birth_day",
                    {"path": "birth_calendar"},
                )
        elif self.birth_date is not None:
            parsed_date = _parse_clock_part(
                parse_strict_date_text,
                self.birth_date,
                "birth_date",
                "invalid_birth_date_format",
                "invalid_calendar_date",
            )
            date_pairs: tuple[tuple[str, int | None], ...] = (
                ("birth_year", parsed_date.year),
                ("birth_month", parsed_date.month),
                ("birth_day", parsed_date.day),
            )
            _reconcile_fields(
                self,
                date_pairs,
                code="conflicting_birth_date",
                label="birth_date",
                path="birth_date",
            )
        elif (
            self.birth_year is not None
            and self.birth_month is not None
            and self.birth_day is not None
            and 1 <= self.birth_year <= 9999
            and not _is_valid_calendar_date(
                self.birth_year, self.birth_month, self.birth_day, allow_julian=False
            )
        ):
            raise PydanticCustomError(
                "invalid_calendar_date",
                "出生年月日不是有效的公历日期",
                {"path": "birth_date"},
            )

        if self.birth_time is not None:
            h, m, s = _parse_clock_part(
                lambda t: parse_strict_time_text(t, allow_leap_second=True),
                self.birth_time,
                "birth_time",
                "invalid_birth_time_format",
                "invalid_birth_time",
            )
            time_pairs: tuple[tuple[str, int | None], ...] = (
                ("birth_hour", h),
                ("birth_minute", m),
                ("birth_second", s),
            )
            _reconcile_fields(
                self,
                time_pairs,
                code="conflicting_birth_time",
                label="birth_time",
                path="birth_time",
            )

        self._resolved_place, self.birth_timezone, self._place_filled = (
            _resolve_model_place(self, "birth_")
        )
        return self


def _date_string(
    date_text: str | None, year: int | None, month: int | None, day: int | None
) -> str | None:
    if date_text is not None:
        return date_text
    return (
        f"{year:04d}-{month:02d}-{day:02d}"
        if (year is not None and month is not None and day is not None)
        else None
    )


def _resolve_location_mapping(
    source: SubjectProfile | AnalysisContext,
    *,
    source_prefix: str,
    field_prefix: str,
    explicit_args: Mapping[str, object],
    target_fields: Mapping[str, FieldInfo],
    include_utc_offset: bool = True,
) -> dict[str, object | None]:
    if _nonblank_str(explicit_args.get(f"{field_prefix}place")) is not None:
        return {}
    lon = getattr(source, f"{source_prefix}longitude")
    lat = getattr(source, f"{source_prefix}latitude")
    tz = getattr(source, f"{source_prefix}timezone")
    place = getattr(source, f"{source_prefix}place")
    if (
        explicit_args.get(f"{field_prefix}longitude") is not None
        or explicit_args.get(f"{field_prefix}latitude") is not None
    ):
        result: dict[str, object | None] = {
            f"{field_prefix}longitude": lon,
            f"{field_prefix}latitude": lat,
            f"{field_prefix}timezone": tz,
        }
    else:
        eff_lon, eff_lat, eff_tz = _effective_place_location(
            lon, lat, tz, source._resolved_place
        )
        defer = f"{field_prefix}place" in target_fields and bool(
            place and place.strip()
        )
        pf = source._place_filled
        result = {
            f"{field_prefix}place": place,
            f"{field_prefix}longitude": (
                None if defer and "longitude" in pf else eff_lon
            ),
            f"{field_prefix}latitude": None if defer and "latitude" in pf else eff_lat,
            f"{field_prefix}timezone": None if defer and "timezone" in pf else eff_tz,
        }
    if include_utc_offset:
        result[f"{field_prefix}utc_offset"] = getattr(
            source, f"{source_prefix}utc_offset"
        )
    return result


def _strip_overridden_location_fields(
    resolved: dict[str, object],
    explicit_args: Mapping[str, object],
    *,
    prefix: str,
    place_filled: set[str] | frozenset[str] = frozenset(),
    clear_all_axes: bool = False,
) -> None:
    pk, lonk, latk, tzk, offk = (f"{prefix}{s}" for s in _LOC_AXES)
    has_place = _nonblank_str(explicit_args.get(pk)) is not None
    has_coords = (
        explicit_args.get(lonk) is not None or explicit_args.get(latk) is not None
    )
    if clear_all_axes and (has_place or has_coords):
        for k in (pk, lonk, latk, tzk, offk):
            resolved.pop(k, None)
        return
    if has_place:
        for k in (lonk, latk, tzk, offk):
            if k not in explicit_args:
                resolved.pop(k, None)
    elif has_coords:
        if pk not in explicit_args:
            resolved.pop(pk, None)
        for cond, axis, k in (
            (explicit_args.get(lonk) is None, "longitude", lonk),
            (explicit_args.get(latk) is None, "latitude", latk),
            (True, "timezone", tzk),
        ):
            if cond and axis in place_filled and k not in explicit_args:
                resolved.pop(k, None)


def _enforce_unknown_birth_time(
    resolved: dict[str, object],
    call_args: Mapping[str, object],
    model_fields: Mapping[str, FieldInfo],
    *,
    spec_name: str,
    profile: SubjectProfile,
    prefix: str = "",
    subject_key: str | None = None,
    date_clock: bool = False,
    input_modes: tuple[str, ...] = (),
) -> None:
    is_unknown = profile.birth_time_unknown is True
    has_window = profile.birth_time_window is not None
    if not is_unknown and not has_window:
        return
    if date_clock:
        for ck in (
            "analysis_hour",
            "analysis_minute",
            "analysis_second",
            "analysis_datetime",
        ):
            if ck not in call_args:
                resolved.pop(ck, None)
        if (
            "analysis_hour" in model_fields
            and model_fields["analysis_hour"].is_required()
            and call_args.get("analysis_hour") is None
        ):
            mode_label = (
                "birth_time_unknown=True" if is_unknown else "birth_time_window"
            )
            code = (
                "birth_time_unknown_unsupported"
                if is_unknown
                else "birth_time_window_unsupported"
            )
            raise _param_error(
                f"对象 {subject_key!r} 声明了 {mode_label}，但工具 {spec_name} 需要确定的小时信息",
                "analysis_hour",
                code,
                hint="请先用 birth_time_rectification 定盘，或用 discover_tools(input_mode='birth_date_only') 查找支持未知生时的工具",
                next_tools=["birth_time_rectification"],
                discover_filter={"input_mode": "birth_date_only"},
            )
        return
    unknown_key = f"{prefix}birth_time_unknown"
    win_key = f"{prefix}birth_time_window"
    hour_key = f"{prefix}birth_hour"
    clock_keys = (
        hour_key,
        f"{prefix}birth_minute",
        f"{prefix}birth_second",
        f"{prefix}birth_time",
    )
    if has_window and any(k in call_args for k in (*clock_keys, unknown_key)):
        if win_key not in call_args:
            resolved.pop(win_key, None)
        return
    for ck in clock_keys:
        if ck not in call_args:
            resolved.pop(ck, None)
    if is_unknown and win_key not in call_args:
        resolved.pop(win_key, None)
    if (
        is_unknown
        and unknown_key not in model_fields
        and hour_key in model_fields
        and (
            model_fields[hour_key].is_required()
            or (win_key in model_fields and "birth_date_only" not in input_modes)
        )
        and call_args.get(hour_key) is None
    ):
        raise _param_error(
            f"工具 {spec_name} 不支持未知时辰（birth_time_unknown=True），且不能由 defaults 补填 {hour_key}",
            hour_key,
            "birth_time_unknown_unsupported",
            hint="请先用 birth_time_rectification 定盘，或用 discover_tools(input_mode='birth_date_only') 查找支持未知生时的工具",
            next_tools=["birth_time_rectification"],
            discover_filter={"input_mode": "birth_date_only"},
        )
    if (
        has_window
        and win_key not in model_fields
        and hour_key in model_fields
        and call_args.get(hour_key) is None
        and call_args.get(unknown_key) is not True
    ):
        raise _param_error(
            f"工具 {spec_name} 不支持 birth_time_window，且不能由 defaults 补填 {hour_key}",
            hour_key,
            "birth_time_window_unsupported",
            hint="请先用 birth_time_rectification 收窄时刻，或用 discover_tools(input_mode='birth_date_only') 查找支持时间窗口的工具",
            next_tools=["birth_time_rectification"],
            discover_filter={"input_mode": "birth_date_only"},
        )


def _unwrap_list_item_model(annotation: object) -> type[BaseModel] | None:
    for branch in non_none_branches(annotation):
        if get_origin(branch) is list and (members := get_args(branch)):
            if isinstance((item := unwrap_optional(members[0])), type) and issubclass(
                item, BaseModel
            ):
                return item
    return None


def _map_subject_with_prefix(
    subject_key: str,
    profile: SubjectProfile,
    target_fields: Mapping[str, FieldInfo],
    *,
    prefix: str = "",
    target_prefix: str | None = None,
    include_true_solar_time: bool = True,
    explicit_args: Mapping[str, object] | None = None,
    include_subject_id: bool = False,
) -> dict[str, object]:
    args = explicit_args or {}
    mapped: dict[str, object] = (
        {"subject_id": subject_key}
        if include_subject_id and "subject_id" in target_fields
        else {}
    )
    clk_prefix = target_prefix or f"{prefix}birth_"
    name_field = f"{prefix}name"
    name_val = (
        profile.name
        if profile.name is not None
        else (
            subject_key
            if name_field in target_fields and target_fields[name_field].is_required()
            else None
        )
    )
    is_analysis = target_prefix == "analysis_"
    skip_clock = not is_analysis and (
        f"{prefix}effective_birth_year" in args
        or (prefix == "" and "effective_birth_year" in args)
    )
    partial_ymd = profile.birth_year is not None and (
        profile.birth_month is None or profile.birth_day is None
    )
    allow_partial = is_analysis or (
        "birth_year" in target_fields and target_fields["birth_year"].is_required()
    )

    candidates: dict[str, object | None] = {
        name_field: name_val,
        f"{prefix}full_name": None if is_analysis else profile.full_name,
        f"{prefix}gender": profile.gender,
    }
    overrides_date = not is_analysis and (
        args.get(f"{prefix}birth_date") is not None
        or args.get(f"{prefix}birth_calendar") is not None
    )
    overrides_ymd_part = not is_analysis and any(
        args.get(f"{prefix}birth_{p}") is not None for p in ("year", "month", "day")
    )
    overrides_time_string = (
        not is_analysis and args.get(f"{prefix}birth_time") is not None
    )
    overrides_time = overrides_time_string or (
        not is_analysis
        and any(
            args.get(f"{prefix}birth_{k}") is not None
            for k in ("hour", "minute", "second")
        )
    )
    if not skip_clock:
        for k in _CLK_PARTS:
            if overrides_date and k in {"year", "month", "day"}:
                continue
            if overrides_time_string and k in {"hour", "minute", "second"}:
                continue
            candidates[f"{clk_prefix}{k}"] = (
                None
                if (k == "year" and partial_ymd and not allow_partial)
                else getattr(profile, f"birth_{k}")
            )
        if not is_analysis:
            if not overrides_date and not overrides_ymd_part:
                candidates[f"{prefix}birth_date"] = _date_string(
                    profile.birth_date,
                    profile.birth_year,
                    profile.birth_month,
                    profile.birth_day,
                )
            if not overrides_time:
                candidates[f"{prefix}birth_time_unknown"] = profile.birth_time_unknown
                if (
                    profile.birth_time_window is not None
                    and f"{prefix}birth_time_unknown" not in args
                    and not any(
                        f"{prefix}birth_{k}" in args
                        for k in ("hour", "minute", "second", "time")
                    )
                ):
                    candidates[f"{prefix}birth_time_window"] = list(
                        profile.birth_time_window
                    )
    if include_true_solar_time:
        candidates[f"{prefix}use_true_solar_time"] = profile.use_true_solar_time
    candidates.update(
        _resolve_location_mapping(
            profile,
            source_prefix="birth_",
            field_prefix=clk_prefix,
            explicit_args=args,
            target_fields=target_fields,
            include_utc_offset=not skip_clock,
        )
    )
    mapped.update(
        {k: v for k, v in candidates.items() if k in target_fields and v is not None}
    )
    return mapped


def _is_date_clock_target(
    policy: BatchInputPolicy, target_fields: Mapping[str, FieldInfo]
) -> bool:
    return policy.subject_mode == "date_clock" or (
        "analysis_year" in target_fields
        and "birth_year" not in target_fields
        and "birth_date" not in target_fields
    )


def _context_aware_datetime_string(
    context: AnalysisContext,
    *,
    timezone_override: str | None = None,
    utc_offset_override: str | None = None,
    has_location_override: bool = False,
) -> str | None:
    _, _, eff_tz = context.effective_location()
    eff_zone = timezone_override if timezone_override is not None else eff_tz
    eff_off = (
        utc_offset_override
        if utc_offset_override is not None
        else (None if has_location_override else context.analysis_utc_offset)
    )
    no_ovr = (
        not has_location_override
        and timezone_override is None
        and utc_offset_override is None
    )
    if (
        no_ovr
        and context._resolved_instant is not None
        and (uo := context._resolved_instant.utcoffset()) is not None
    ):
        return f"{context._resolved_instant.strftime('%Y-%m-%dT%H:%M:%S')}{format_utc_offset(uo)}"
    dstr = _date_string(
        None, context.analysis_year, context.analysis_month, context.analysis_day
    )
    dt_has_off = bool(
        no_ovr
        and context.analysis_datetime
        and _DATETIME_OFFSET_SUFFIX_RE.search(context.analysis_datetime)
    )
    if dstr is None or context.analysis_hour is None:
        return context.analysis_datetime if dt_has_off else None
    mm, ss = context.analysis_minute or 0, context.analysis_second or 0
    wall = datetime.fromisoformat(
        f"{dstr}T{context.analysis_hour:02d}:{mm:02d}:{ss:02d}"
    )
    norm_off = "+00:00" if eff_off == "Z" else eff_off
    if dt_has_off:
        if (
            eff_zone is not None
            and not _OFFSET_RE.match(eff_zone)
            and eff_zone.upper() != "UTC"
        ):
            resolve_civil_clock(
                wall,
                eff_zone,
                norm_off,
                offset_field="analysis_utc_offset",
                timezone_field="analysis_timezone",
            )
        return context.analysis_datetime
    zone = eff_zone or norm_off
    return (
        resolve_civil_clock(
            wall,
            zone,
            norm_off,
            offset_field="analysis_utc_offset",
            timezone_field="analysis_timezone",
        ).isoformat()
        if zone
        else None
    )


def _parse_context_aware_datetime(text: str) -> datetime | None:
    return (
        parse_iso_datetime(f"{text[:-1]}+00:00" if text.endswith("Z") else text)
        if _DATETIME_OFFSET_SUFFIX_RE.search(text)
        else None
    )


def _map_analysis_context(
    context: AnalysisContext,
    target_fields: Mapping[str, FieldInfo],
    *,
    request_model: type[BaseModel],
    policy: BatchInputPolicy,
    explicit_args: Mapping[str, object],
    defaults: Mapping[str, object],
    requires_full_analysis_location: bool = False,
    hook_args: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Map shared AnalysisContext clock and location fields to a tool's contract."""
    basis = (
        explicit_args.get(policy.context_clock_basis_field)
        or defaults.get(policy.context_clock_basis_field)
        if policy.context_clock_basis_field
        else None
    )
    is_solar = isinstance(basis, str) and basis in policy.solar_clock_bases
    skip_clock = (
        explicit_args.get("analysis_age") is not None
        or defaults.get("analysis_age") is not None
    )
    loc = _resolve_location_mapping(
        context,
        source_prefix="analysis_",
        field_prefix="analysis_",
        explicit_args=explicit_args,
        target_fields=target_fields,
        include_utc_offset=not is_solar,
    )
    if is_solar:
        loc.pop("analysis_timezone", None)
    elif requires_full_analysis_location:
        eff_place = explicit_args.get("analysis_place") or loc.get("analysis_place")
        eff_lon = (
            explicit_args.get("analysis_longitude")
            if explicit_args.get("analysis_longitude") is not None
            else loc.get("analysis_longitude")
        )
        eff_lat = (
            explicit_args.get("analysis_latitude")
            if explicit_args.get("analysis_latitude") is not None
            else loc.get("analysis_latitude")
        )
        if (
            _nonblank_str(eff_place) is None
            and (eff_lon is None or eff_lat is None)
            and "analysis_timezone" not in explicit_args
        ):
            loc.pop("analysis_timezone", None)
            loc.pop("analysis_utc_offset", None)

    has_ymd = any(
        explicit_args.get(f"analysis_{k}") is not None
        for k in ("year", "month", "day", "hour", "minute", "second")
    )
    overrides_analysis_date = explicit_args.get("analysis_date") is not None
    overrides_analysis_time = explicit_args.get("analysis_time") is not None
    overrides_analysis_dt = explicit_args.get("analysis_datetime") is not None
    candidates: dict[str, object | None] = dict(loc)
    if not skip_clock and not overrides_analysis_dt:
        for k in _CLK_PARTS:
            if (overrides_analysis_date or has_ymd) and k in {"year", "month", "day"}:
                if explicit_args.get(f"analysis_{k}") is not None:
                    continue
                if overrides_analysis_date:
                    continue
            if (overrides_analysis_time or has_ymd) and k in {
                "hour",
                "minute",
                "second",
            }:
                if overrides_analysis_time:
                    continue
            candidates[f"analysis_{k}"] = getattr(context, f"analysis_{k}")
    if (
        "analysis_datetime" in target_fields
        and explicit_args.get("analysis_datetime") is None
        and explicit_args.get("effective_year") is None
        and not skip_clock
        and not has_ymd
        and not overrides_analysis_date
        and not overrides_analysis_time
    ):
        exp_place = _nonblank_str(explicit_args.get("analysis_place"))
        exp_tz = _nonblank_str(explicit_args.get("analysis_timezone")) or (
            resolve_place_location(exp_place, place_field="analysis_place").timezone
            if exp_place
            else None
        )
        aware_dt = _context_aware_datetime_string(
            context,
            timezone_override=exp_tz,
            utc_offset_override=_nonblank_str(explicit_args.get("analysis_utc_offset")),
            has_location_override=exp_place is not None
            or explicit_args.get("analysis_longitude") is not None
            or explicit_args.get("analysis_latitude") is not None,
        )
        if aware_dt is not None:
            candidates["analysis_datetime"] = aware_dt
    if policy.true_solar_time_scope == "analysis":
        candidates["use_true_solar_time"] = context.use_true_solar_time

    hook = getattr(request_model, "batch_context_fields", None)
    hook_fields = (
        hook(hook_args if hook_args is not None else explicit_args)
        if callable(hook)
        else None
    )
    allowed_set = set(hook_fields) if hook_fields is not None else None
    return {
        k: v
        for k, v in candidates.items()
        if k in target_fields
        and v is not None
        and (allowed_set is None or k in allowed_set)
    }


def _subject_prefixes_for_call(
    spec: ToolSpec, call: BatchCallLike, subjects: Mapping[str, SubjectProfile]
) -> list[tuple[str, SubjectProfile]]:
    policy = spec.batch_policy
    if call.subjects is not None:
        if policy.subject_mode == "pair":
            return list(
                zip(
                    policy.pair_prefixes,
                    (subjects[k] for k in call.subjects),
                    strict=True,
                )
            )
        if policy.subject_mode == "birth_fields":
            return [("", subjects[call.subjects[0]])] + (
                [(policy.optional_pair_prefix, subjects[call.subjects[1]])]
                if policy.optional_pair_prefix and len(call.subjects) == 2
                else []
            )
        return []
    return (
        [("", subjects[call.subject])]
        if call.subject is not None
        and not _is_date_clock_target(policy, spec.request_model.model_fields)
        else []
    )


def _map_multi_subjects(
    spec: ToolSpec,
    subject_keys: list[str],
    subjects: Mapping[str, SubjectProfile],
    target_fields: Mapping[str, FieldInfo],
    *,
    explicit_args: Mapping[str, object],
) -> dict[str, object]:
    policy = spec.batch_policy
    if (
        policy.subject_mode == "subject_list"
        and policy.list_field
        and policy.list_field in target_fields
    ):
        im = _unwrap_list_item_model(target_fields[policy.list_field].annotation)
        inf = im.model_fields if im is not None else {}
        return {
            policy.list_field: [
                _map_subject_with_prefix(
                    k,
                    subjects[k],
                    inf,
                    include_true_solar_time=False,
                    include_subject_id=True,
                )
                for k in subject_keys
            ]
        }

    is_pair = policy.subject_mode == "pair"
    if is_pair and len(subject_keys) != 2:
        raise _param_error(
            f"工具 {spec.name} 需要恰好 2 个 subjects",
            "subjects",
            "invalid_subject_count",
            expected_count=2,
            actual_count=len(subject_keys),
        )
    if not is_pair and (
        policy.subject_mode != "birth_fields"
        or (policy.partner_field is None and policy.optional_pair_prefix is None)
    ):
        extra_kw: dict[str, object] = {}
        if (
            policy.subject_mode in {"birth_fields", "date_clock", "subject_list"}
            and subject_keys
        ):
            extra_kw = {
                "hint": f"工具 {spec.name} 为单对象工具，请改用单数 'subject': '{subject_keys[0]}' 代替 'subjects'",
                "suggested_field": "subject",
            }
        raise _param_error(
            f"工具 {spec.name} 不支持多对象 subjects 映射",
            "subjects",
            "unsupported_subjects",
            **extra_kw,
        )
    if not is_pair and len(subject_keys) not in {1, 2}:
        raise _param_error(
            f"工具 {spec.name} 需要 1 或 2 个 subjects",
            "subjects",
            "invalid_subject_count",
            min_count=1,
            max_count=2,
            actual_count=len(subject_keys),
        )

    if is_pair:
        merged: dict[str, object] = {}
        for key, prefix in zip(subject_keys, policy.pair_prefixes, strict=True):
            merged.update(
                _map_subject_with_prefix(
                    key,
                    subjects[key],
                    target_fields,
                    prefix=prefix,
                    explicit_args=explicit_args,
                )
            )
        return merged

    merged = _map_subject_with_prefix(
        subject_keys[0],
        subjects[subject_keys[0]],
        target_fields,
        explicit_args=explicit_args,
    )
    if len(subject_keys) == 2:
        p2_key, p2 = subject_keys[1], subjects[subject_keys[1]]
        if policy.partner_field and policy.partner_field in target_fields:
            pm = unwrap_optional(target_fields[policy.partner_field].annotation)
            pf = (
                pm.model_fields
                if isinstance(pm, type) and issubclass(pm, BaseModel)
                else target_fields
            )
            pmap = _map_subject_with_prefix(
                p2_key, p2, pf, include_true_solar_time=False
            )
            if p2.birth_time_unknown or p2.birth_time_window is not None:
                if (
                    "birth_hour" in pf
                    and pf["birth_hour"].is_required()
                    and "birth_hour" not in pmap
                ):
                    mode_code = (
                        "birth_time_unknown_unsupported"
                        if p2.birth_time_unknown
                        else "birth_time_window_unsupported"
                    )
                    mode_label = (
                        "birth_time_unknown=True"
                        if p2.birth_time_unknown
                        else "birth_time_window"
                    )
                    raise _param_error(
                        f"工具 {spec.name} 的第二个对象 ({policy.partner_field}) 不支持 {mode_label}",
                        "subjects.1",
                        mode_code,
                        hint="请先用 birth_time_rectification 定盘，或为第二个对象提供确定的出生时刻",
                        next_tools=["birth_time_rectification"],
                    )
                for ck in ("birth_hour", "birth_minute", "birth_second"):
                    pmap.pop(ck, None)
            elif p2.birth_hour is not None and "birth_minute" not in pmap:
                pmap["birth_minute"] = 0
            merged[policy.partner_field] = pmap
        elif policy.optional_pair_prefix:
            merged.update(
                _map_subject_with_prefix(
                    p2_key,
                    p2,
                    target_fields,
                    prefix=policy.optional_pair_prefix,
                    explicit_args=explicit_args,
                )
            )
    return merged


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
    policy, model_fields = spec.batch_policy, spec.request_model.model_fields
    call_args = call.arguments if explicit_arguments is None else explicit_arguments
    resolved: dict[str, object] = {
        k: deepcopy(v) for k, v in defaults.items() if k in model_fields
    }

    avail = sorted(subjects)
    for path, ref in (
        [(f"subjects.{i}", r) for i, r in enumerate(call.subjects)]
        if call.subjects is not None
        else ([("subject", call.subject)] if call.subject is not None else [])
    ):
        if ref not in subjects:
            raise _param_error(
                f"未知对象引用: {ref}", path, "unknown_subject", available=avail
            )

    if context is not None:
        hook_args: dict[str, object] = {**defaults, **call_args}
        if call.subject is not None and call.subject in subjects:
            sub_prof = subjects[call.subject]
            if (
                sub_prof.birth_time_unknown is True
                and "birth_time_unknown" not in call_args
            ):
                hook_args["birth_time_unknown"] = True
            if (
                sub_prof.birth_time_window is not None
                and "birth_time_window" not in call_args
            ):
                hook_args["birth_time_window"] = list(sub_prof.birth_time_window)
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
                hook_args=hook_args,
            )
        )

    if (
        (call.subjects is not None or call.subject is not None)
        and spec.name == "fengshui_school_analysis"
        and call_args.get("school") == "jinsuo"
    ):
        raise _param_error(
            "fengshui_school_analysis 在 school='jinsuo' 时不支持 subject/subjects 住户映射，请改用 school='bazhai'",
            "subjects" if call.subjects is not None else "subject",
            "unsupported_subject",
        )

    if call.subjects is not None:
        resolved.update(
            _map_multi_subjects(
                spec, call.subjects, subjects, model_fields, explicit_args=call_args
            )
        )
    elif call.subject is not None:
        if policy.subject_mode in {"none", "pair"}:
            code = (
                "unsupported_subject"
                if policy.subject_mode == "none"
                else "pair_subjects_required"
            )
            msg = (
                f"工具 {spec.name} 不支持对象 subject 映射"
                if policy.subject_mode == "none"
                else f"工具 {spec.name} 需要使用 subjects（2 个对象），不能使用单个 subject"
            )
            raise _param_error(msg, "subject", code)
        if policy.subject_mode == "subject_list":
            effective_subject_fields = model_fields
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
            subject_fields = (
                {
                    k: v
                    for k, v in model_fields.items()
                    if k
                    in {
                        "birth_year",
                        "birth_month",
                        "birth_day",
                        "birth_date",
                        "birth_calendar",
                        "birth_is_leap_month",
                        "name",
                        "gender",
                    }
                }
                if spec.name == "liuren"
                and call_args.get("mode", "chart") != "yearly_timing"
                else model_fields
            )
            effective_subject_fields = subject_fields
            resolved.update(
                _map_subject_with_prefix(
                    call.subject,
                    subjects[call.subject],
                    subject_fields,
                    target_prefix=(
                        "analysis_"
                        if _is_date_clock_target(policy, subject_fields)
                        else None
                    ),
                    include_true_solar_time=policy.true_solar_time_scope == "birth",
                    explicit_args=call_args,
                )
            )
    else:
        effective_subject_fields = model_fields

    if (
        call.subjects is not None
        and len(call.subjects) == 2
        and policy.subject_mode == "birth_fields"
        and policy.optional_pair_prefix
    ):
        pp, preview = policy.optional_pair_prefix, {**resolved, **call_args}
        if not all(
            preview.get(f"{pp}birth_{c}") is not None for c in ("year", "month", "day")
        ) and not (
            f"{pp}full_name" in model_fields
            and _nonblank_str(preview.get(f"{pp}full_name")) is not None
        ):
            raise _param_error(
                f"工具 {spec.name} 的第二个对象 {call.subjects[1]!r} 缺少合盘所需的出生日期或全名字段",
                "subjects.1",
                "incomplete_pair_subject",
                subject_key=call.subjects[1],
                has_name_only=subjects[call.subjects[1]].name is not None,
            )

    for prefix in dict.fromkeys(
        (
            "",
            *policy.pair_prefixes,
            *((policy.optional_pair_prefix,) if policy.optional_pair_prefix else ()),
        )
    ):
        _strip_overridden_location_fields(
            resolved, call_args, prefix=f"{prefix}birth_", clear_all_axes=True
        )
    for prefix, profile in _subject_prefixes_for_call(spec, call, subjects):
        _strip_overridden_location_fields(
            resolved,
            call_args,
            prefix=f"{prefix}birth_",
            place_filled=profile._place_filled,
        )
        _enforce_unknown_birth_time(
            resolved,
            call_args,
            (
                effective_subject_fields
                if prefix == "" and call.subject is not None
                else model_fields
            ),
            spec_name=spec.name,
            profile=profile,
            prefix=prefix,
            input_modes=spec.input_modes,
        )

    is_date_clock = call.subject is not None and _is_date_clock_target(
        policy, model_fields
    )
    if is_date_clock and call.subject is not None:
        sub_prof = subjects[call.subject]
        _strip_overridden_location_fields(
            resolved, call_args, prefix="analysis_", place_filled=sub_prof._place_filled
        )
        _enforce_unknown_birth_time(
            resolved,
            call_args,
            model_fields,
            spec_name=spec.name,
            profile=sub_prof,
            subject_key=call.subject,
            date_clock=True,
        )
    elif context is not None:
        _strip_overridden_location_fields(
            resolved, call_args, prefix="analysis_", place_filled=context._place_filled
        )
    _strip_overridden_location_fields(
        resolved, call_args, prefix="analysis_", clear_all_axes=True
    )

    # Clear inherited defaults/subject/context date/time fields when call_args provides an alternate form
    for prefix in dict.fromkeys(
        (
            "",
            *policy.pair_prefixes,
            *((policy.optional_pair_prefix,) if policy.optional_pair_prefix else ()),
        )
    ):
        if call_args.get(f"{prefix}birth_date") is not None:
            for part in ("year", "month", "day"):
                if f"{prefix}birth_{part}" not in call_args:
                    resolved.pop(f"{prefix}birth_{part}", None)
        elif any(
            call_args.get(f"{prefix}birth_{part}") is not None
            for part in ("year", "month", "day")
        ):
            resolved.pop(f"{prefix}birth_date", None)
        if call_args.get(f"{prefix}birth_time") is not None:
            for part in ("hour", "minute", "second"):
                if f"{prefix}birth_{part}" not in call_args:
                    resolved.pop(f"{prefix}birth_{part}", None)
            if f"{prefix}birth_time_unknown" not in call_args:
                resolved.pop(f"{prefix}birth_time_unknown", None)
            if f"{prefix}birth_time_window" not in call_args:
                resolved.pop(f"{prefix}birth_time_window", None)
        elif any(
            call_args.get(f"{prefix}birth_{part}") is not None
            for part in ("hour", "minute", "second")
        ):
            for k in ("birth_time", "birth_time_unknown", "birth_time_window"):
                if f"{prefix}{k}" not in call_args:
                    resolved.pop(f"{prefix}{k}", None)
        elif call_args.get(f"{prefix}birth_time_unknown") is True:
            for k in (
                "birth_hour",
                "birth_minute",
                "birth_second",
                "birth_time",
                "birth_time_window",
            ):
                if f"{prefix}{k}" not in call_args:
                    resolved.pop(f"{prefix}{k}", None)
        elif call_args.get(f"{prefix}birth_time_window") is not None:
            for k in (
                "birth_hour",
                "birth_minute",
                "birth_second",
                "birth_time",
                "birth_time_unknown",
            ):
                if f"{prefix}{k}" not in call_args:
                    resolved.pop(f"{prefix}{k}", None)
    if call_args.get("analysis_datetime") is not None:
        for k in (
            "analysis_year",
            "analysis_month",
            "analysis_day",
            "analysis_hour",
            "analysis_minute",
            "analysis_second",
            "analysis_date",
            "analysis_time",
        ):
            if k not in call_args:
                resolved.pop(k, None)
    else:
        if call_args.get("analysis_date") is not None:
            for k in ("analysis_year", "analysis_month", "analysis_day"):
                if k not in call_args:
                    resolved.pop(k, None)
        elif any(
            call_args.get(f"analysis_{k}") is not None for k in ("year", "month", "day")
        ):
            resolved.pop("analysis_date", None)
        if call_args.get("analysis_time") is not None:
            for k in ("analysis_hour", "analysis_minute", "analysis_second"):
                if k not in call_args:
                    resolved.pop(k, None)
        elif any(
            call_args.get(f"analysis_{k}") is not None
            for k in ("hour", "minute", "second")
        ):
            resolved.pop("analysis_time", None)

    for key, value in call_args.items():
        resolved[key] = deepcopy(value)

    call_as_of: str | None = None
    has_clock_ovr = any(
        k in call_args
        for k in (
            *(f"analysis_{c}" for c in _CLK_PARTS),
            "analysis_date",
            "analysis_time",
            "analysis_datetime",
            "analysis_age",
        )
    )
    if (
        context is not None
        and context._resolved_instant is not None
        and not has_clock_ovr
        and defaults.get("analysis_age") is None
        and "analysis_year" in model_fields
        and "analysis_timezone" not in model_fields
        and "analysis_datetime" not in model_fields
    ):
        tz_name = _nonblank_str(resolved.get("birth_timezone")) or (
            resolve_birth_place_context(pn).timezone
            if (pn := _nonblank_str(resolved.get("birth_place")))
            else None
        )
        if tz_name is not None:
            local_dt = context._resolved_instant.astimezone(
                parse_timezone_name(tz_name)
            )
            lossy_sec = local_dt.second != 0 and "analysis_second" not in model_fields
            lossy_fold = (
                local_dt.utcoffset()
                != local_dt.replace(fold=1 - local_dt.fold).utcoffset()
                and "analysis_utc_offset" not in model_fields
            )
            if (
                (lossy_sec or lossy_fold)
                and "analysis_hour" in model_fields
                and not model_fields["analysis_year"].is_required()
            ):
                for ck in _CLK_PARTS:
                    resolved.pop(f"analysis_{ck}", None)
                call_as_of = _context_aware_datetime_string(context)
            else:
                for ck in _CLK_PARTS:
                    if (fn := f"analysis_{ck}") in model_fields:
                        resolved[fn] = getattr(local_dt, ck)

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
        spec, call, subjects=subjects, defaults=defaults, context=context
    )
    return resolved
