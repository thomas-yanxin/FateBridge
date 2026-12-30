"""Request contracts for deterministic birth-time candidate diff and event rectification."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.requests.base import FateBridgeBaseRequest, apply_place_location
from fatebridge.core.requests.birth import BirthDateShorthandMixin, BirthTimeWindowMixin
from fatebridge.core.requests.mixins import (
    DESC_BIRTH_DAY,
    DESC_BIRTH_LAT,
    DESC_BIRTH_LON,
    DESC_BIRTH_MONTH,
    DESC_BIRTH_TIMEZONE,
)
from fatebridge.utils.birth_input import (
    MAX_PERSON_BIRTH_YEAR,
    MIN_PERSON_BIRTH_YEAR,
    Gender,
)
from fatebridge.utils.civil_time import parse_strict_date_text
from fatebridge.utils.data import dedupe_preserving_order
from fatebridge.utils.input_guards import StrictNumericBaseModel

RectificationTradition = Literal["bazi", "ziwei", "western", "vedic", "human_design"]
_Hour = Annotated[int, Field(ge=0, le=23)]


def _default_traditions() -> list[RectificationTradition]:
    return ["bazi", "western"]


class RectificationEvent(StrictNumericBaseModel):
    """Single dated life event for deterministic timing-hit rectification."""

    model_config = ConfigDict(extra="forbid")

    date: str = Field(description="Event solar date in YYYY-MM-DD format")
    label: str | None = Field(
        default=None, max_length=120, description="Optional short label"
    )

    @model_validator(mode="after")
    def _validate_event_date(self) -> RectificationEvent:
        try:
            parsed = parse_strict_date_text(self.date)
        except ValueError as exc:
            raise PydanticCustomError(
                "invalid_event_date",
                f"无效事件日期「{self.date}」，须为 YYYY-MM-DD",
                {"path": "date"},
            ) from exc
        if not (MIN_PERSON_BIRTH_YEAR <= parsed.year <= MAX_PERSON_BIRTH_YEAR):
            raise PydanticCustomError(
                "event_date_out_of_range",
                f"事件年份 {parsed.year} 超出支持范围 {MIN_PERSON_BIRTH_YEAR}–{MAX_PERSON_BIRTH_YEAR}",
                {"path": "date"},
            )
        return self


class BirthTimeRectificationRequest(
    BirthTimeWindowMixin, BirthDateShorthandMixin, FateBridgeBaseRequest
):
    """Request contract for deterministic cross-tradition birth-time candidate diff & rectification."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "0 <= start_hour <= end_hour <= 23",
        "requires birth_timezone or resolvable birth_place",
        "western/vedic traditions require birth_place or (birth_longitude and birth_latitude)",
        "life_events accepts at most 10 items",
    )

    name: str | None = Field(default=None, description="Optional person name")
    birth_year: int = Field(
        ge=MIN_PERSON_BIRTH_YEAR,
        le=MAX_PERSON_BIRTH_YEAR,
        description="Birth solar year",
    )
    birth_month: int = Field(ge=1, le=12, description=DESC_BIRTH_MONTH)
    birth_day: int = Field(ge=1, le=31, description=DESC_BIRTH_DAY)
    birth_place: str | None = Field(default=None, description="Birth place (optional)")
    birth_timezone: str | None = Field(default=None, description=DESC_BIRTH_TIMEZONE)
    birth_utc_offset: str | None = Field(
        default=None, strict=True, description="Confirmed civil UTC offset"
    )
    birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description=DESC_BIRTH_LON
    )
    birth_latitude: float | None = Field(
        default=None, ge=-90, le=90, description=DESC_BIRTH_LAT
    )
    gender: Gender = Field(
        default="unknown", description="Gender: male / female / unknown"
    )
    start_hour: _Hour = Field(default=0, description="Inclusive start hour (0-23)")
    end_hour: _Hour = Field(default=23, description="Inclusive end hour (0-23)")
    traditions: list[RectificationTradition] = Field(
        default_factory=_default_traditions,
        min_length=1,
        description="Traditions to evaluate",
    )
    life_events: list[RectificationEvent] = Field(
        default_factory=list, max_length=10, description="Up to 10 dated life events"
    )
    use_true_solar_time: bool = Field(
        default=True, description="True solar time adjustment"
    )

    @model_validator(mode="after")
    def _validate_rectification_inputs(self) -> BirthTimeRectificationRequest:
        if self.birth_time_window is not None:
            if (
                "start_hour" in self.model_fields_set
                or "end_hour" in self.model_fields_set
            ):
                raise PydanticCustomError(
                    "conflicting_birth_time_window",
                    "birth_time_window 不能与 start_hour / end_hour 同时提供",
                    {"path": "birth_time_window"},
                )
            self.start_hour = int(self.birth_time_window[0][:2])
            self.end_hour = int(self.birth_time_window[1][:2])
        if self.start_hour > self.end_hour:
            raise PydanticCustomError(
                "invalid_hour_range",
                "start_hour 不能大于 end_hour",
                {"path": "start_hour"},
            )
        apply_place_location(
            self,
            place_field="birth_place",
            lon_field="birth_longitude",
            lat_field="birth_latitude",
            tz_field="birth_timezone",
        )
        if not (isinstance(self.birth_timezone, str) and self.birth_timezone.strip()):
            raise PydanticCustomError(
                "missing_birth_timezone",
                "必须提供 birth_timezone（IANA 时区或 UTC 偏移），或提供支持的 birth_place 自动解析时区",
                {"path": "birth_timezone"},
            )
        if (self.birth_longitude is None) != (self.birth_latitude is None):
            missing = (
                "birth_latitude"
                if self.birth_longitude is not None
                else "birth_longitude"
            )
            raise PydanticCustomError(
                "incomplete_birth_location",
                f"提供了单轴坐标时必须成对提供经纬度，缺少 {missing}。",
                {"path": missing},
            )
        if ("western" in self.traditions or "vedic" in self.traditions) and (
            self.birth_longitude is None or self.birth_latitude is None
        ):
            raise PydanticCustomError(
                "missing_coordinates",
                "traditions 包含 western 或 vedic 时需要 birth_longitude / birth_latitude，或提供支持的 birth_place",
                {"path": "birth_longitude"},
            )
        deduped = dedupe_preserving_order(self.traditions)
        assert deduped is not None
        self.traditions = deduped
        return self

    def service_inputs(self) -> dict[str, object]:
        payload = self.model_dump(
            exclude={"birth_date", "birth_calendar", "birth_is_leap_month"}
        )
        payload["true_solar_explicit"] = "use_true_solar_time" in self.model_fields_set
        return payload
