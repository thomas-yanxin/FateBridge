"""Shared batch SubjectProfile, AnalysisContext, and nested observation/psychometric models."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Literal, Protocol

from pydantic import (
    ConfigDict,
    Field,
    PrivateAttr,
    StrictInt,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from fatebridge.application.location_clock import (
    _effective_place_location,
    _is_valid_calendar_date,
    _parse_clock_part,
    _parse_context_window_bound,
    _reconcile_fields,
    _resolve_model_place,
    _strip_schema_titles,
)
from fatebridge.application.tool_spec import registered_psychometric_scales
from fatebridge.utils.birth_time_window import validate_birth_time_window
from fatebridge.utils.civil_clock import resolve_civil_clock
from fatebridge.utils.civil_time import (
    parse_strict_date_text,
    parse_strict_datetime_text,
    parse_strict_time_text,
)
from fatebridge.utils.data import (
    normalize_psychometric_response_keys,
    psychometric_answer_map,
)
from fatebridge.utils.errors import LocalClockError, ParameterError
from fatebridge.utils.input_guards import StrictNumericBaseModel
from fatebridge.utils.places import BirthPlaceResolution
from fatebridge.utils.timezones import parse_timezone_name

SubjectLikertScore = Annotated[StrictInt, Field(ge=1, le=5)]


class BatchCallLike(Protocol):
    """Minimal structural protocol for a batch call entry during argument mapping."""

    @property
    def subject(self) -> str | None: ...
    @property
    def subjects(self) -> list[str] | None: ...
    @property
    def arguments(self) -> Mapping[str, object]: ...


class SubjectPsychometricResponseSet(StrictNumericBaseModel):
    """Psychometric scale answers attached to a unified SubjectProfile."""

    model_config = ConfigDict(
        extra="forbid",
        revalidate_instances="never",
        json_schema_extra=_strip_schema_titles,
    )

    responses: dict[str, SubjectLikertScore | None] | None = None
    ratings: list[SubjectLikertScore | None] | None = Field(default=None, min_length=1)

    @field_validator("responses", mode="before")
    @classmethod
    def _normalize_response_keys(cls, value: object) -> object:
        return normalize_psychometric_response_keys(value)

    def to_answer_map(self) -> dict[int, int]:
        return psychometric_answer_map(self.responses, self.ratings)

    @model_validator(mode="after")
    def _validate_answers(self) -> SubjectPsychometricResponseSet:
        if self.responses is not None and self.ratings is not None:
            raise PydanticCustomError(
                "conflicting_inputs",
                "responses 与 ratings 不能同时提供，请二选一",
                {"path": "ratings"},
            )
        if self.responses is None and self.ratings is None:
            raise PydanticCustomError(
                "missing_responses",
                "心理量表作答必须提供 responses 或 ratings",
                {"path": "responses"},
            )
        if not self.to_answer_map():
            raise PydanticCustomError(
                "empty_responses",
                "至少需要提供 1 道有效（1-5 整数）作答",
                {"path": "responses" if self.responses is not None else "ratings"},
            )
        return self


class SubjectLifeEvent(StrictNumericBaseModel):
    """Historical life observation attached to a unified SubjectProfile."""

    model_config = ConfigDict(
        extra="forbid",
        revalidate_instances="never",
        json_schema_extra=_strip_schema_titles,
    )

    date: str
    label: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def _validate_event_date(self) -> SubjectLifeEvent:
        try:
            parse_strict_date_text(self.date)
        except ValueError as exc:
            raise PydanticCustomError(
                "invalid_event_date",
                f"无效事件日期「{self.date}」，须为 YYYY-MM-DD",
                {"path": "date"},
            ) from exc
        return self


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
    window_start: str | None = None
    window_end: str | None = None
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
        ws_utc: datetime | None = None
        we_utc: datetime | None = None
        if self.window_start is not None:
            self.window_start, ws_utc = _parse_context_window_bound(
                self.window_start, is_end=False, path="window_start"
            )
        if self.window_end is not None:
            self.window_end, we_utc = _parse_context_window_bound(
                self.window_end, is_end=True, path="window_end"
            )
        if ws_utc is not None and we_utc is not None and ws_utc > we_utc:
            raise PydanticCustomError(
                "invalid_time_window",
                "window_start 不能晚于 window_end",
                {"path": "window_end"},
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
    psychometrics: dict[str, SubjectPsychometricResponseSet] | None = None
    life_events: list[SubjectLifeEvent] | None = Field(default=None, max_length=10)
    _resolved_place: BirthPlaceResolution | None = PrivateAttr(default=None)
    _place_filled: set[str] = PrivateAttr(default_factory=set)

    @field_validator("psychometrics")
    @classmethod
    def _validate_psychometric_scales(
        cls, value: dict[str, SubjectPsychometricResponseSet] | None
    ) -> dict[str, SubjectPsychometricResponseSet] | None:
        if value is None:
            return None
        allowed = registered_psychometric_scales()
        for scale in value:
            if not scale.strip() or (allowed and scale not in allowed):
                raise PydanticCustomError(
                    "unknown_psychometric_scale",
                    "不支持的心理量表：{scale}",
                    {"scale": scale, "allowed": sorted(allowed)},
                )
        return value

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
