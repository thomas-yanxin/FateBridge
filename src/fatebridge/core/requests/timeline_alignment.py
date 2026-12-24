"""Request contract for Cross-Tradition Timeline Alignment."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.contracts.timeline_alignment import TimelineTradition
from fatebridge.core.requests.base import (
    FateBridgeBaseRequest,
    apply_place_location,
)
from fatebridge.core.requests.birth import (
    BirthDateShorthandMixin,
    BirthTimeShorthandMixin,
    BirthTimeWindowMixin,
)
from fatebridge.core.requests.rectification import RectificationEvent
from fatebridge.core.time_window import TimeWindowMixin, WindowPolicy
from fatebridge.utils.birth_input import (
    MAX_PERSON_BIRTH_YEAR,
    MIN_PERSON_BIRTH_YEAR,
    Gender,
)
from fatebridge.utils.data import dedupe_preserving_order
from fatebridge.utils.places import resolve_place_location


def _default_traditions() -> list[TimelineTradition]:
    return ["bazi", "western", "vedic"]


class CrossTraditionTimelineRequest(
    BirthTimeShorthandMixin,
    BirthTimeWindowMixin,
    TimeWindowMixin,
    BirthDateShorthandMixin,
    FateBridgeBaseRequest,
):
    """Request contract for chronological event alignment across requested traditions."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=10,
        require_both_bounds=True,
    )
    input_constraints: ClassVar[tuple[str, ...]] = (
        "window_start and window_end are both required and max span is 10 years",
        "provide birth_hour, birth_time_window, or birth_time_unknown=true (mutually exclusive); birth_time_unknown=true requires omitting birth_hour, birth_minute, and birth_second",
        "birth_second requires explicit birth_minute",
    )

    name: str | None = Field(default=None, description="姓名（可选，仅用于结果标识）")
    birth_year: int = Field(
        ge=MIN_PERSON_BIRTH_YEAR,
        le=MAX_PERSON_BIRTH_YEAR,
        description="公历出生年（1900–2100）",
    )
    birth_month: int = Field(ge=1, le=12, description="公历出生月（1-12）")
    birth_day: int = Field(ge=1, le=31, description="公历出生日（1-31）")
    birth_hour: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="出生小时（0-23）；仅在 birth_time_unknown=True 时省略",
    )
    birth_time_unknown: bool = Field(
        default=False,
        description="明确声明出生时辰未知；依赖精确时刻的流派将如实列为不可用而非猜测时辰",
    )
    birth_minute: int = Field(default=0, ge=0, le=59, description="出生分钟（0-59）")
    birth_second: int | None = Field(
        default=None,
        ge=0,
        le=59,
        strict=True,
        description="已知出生秒数（0-59）；提供时须同时显式提供 birth_minute",
    )
    gender: Gender = Field(
        default="unknown",
        description="性别：male / female / unknown（未知时紫微等依赖顺逆排法的流派会标注为不可用）",
    )
    birth_place: str | None = Field(default=None, description="出生地名称（可选）")
    birth_timezone: str | None = Field(
        default=None, description="出生 IANA 时区或 UTC 偏移"
    )
    birth_utc_offset: str | None = Field(
        default=None,
        strict=True,
        description="已确认的出生民用 UTC 偏移（±HH:MM 或 ±HH:MM:SS），用于消歧重复钟时",
    )
    birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="出生地经度（可选）"
    )
    birth_latitude: float | None = Field(
        default=None, ge=-90, le=90, description="出生地纬度（可选）"
    )
    use_true_solar_time: bool = Field(
        default=True,
        description="是否在东方命理中启用真太阳时修正（默认开启）",
    )
    high_latitude_fallback: Literal["error", "porphyry", "whole_sign"] = Field(
        default="error",
        description="西占高纬度象限宫制失败时的回退策略：error（默认，将西占隔离为不可用） / porphyry / whole_sign",
    )
    window_start: str = Field(  # type: ignore[assignment]
        description="时间窗口起点（YYYY-MM-DD 或 ISO-8601 日期时间，必填）",
    )
    window_end: str = Field(  # type: ignore[assignment]
        description="时间窗口终点（YYYY-MM-DD 或 ISO-8601 日期时间，必填，最大跨度 10 年）",
    )
    traditions: list[TimelineTradition] = Field(
        default_factory=_default_traditions,
        min_length=1,
        description="要对齐的流派列表：bazi / ziwei / western / vedic / guolao",
    )
    life_events: list[RectificationEvent] = Field(
        default_factory=list,
        max_length=10,
        description="Optional dated life observations to overlay on the aligned UTC timeline",
    )

    @field_validator("traditions")
    @classmethod
    def _dedupe_traditions(
        cls, value: list[TimelineTradition]
    ) -> list[TimelineTradition]:
        result = dedupe_preserving_order(value)
        assert result is not None
        return result

    @model_validator(mode="after")
    def _validate_birth_and_location(self) -> CrossTraditionTimelineRequest:
        place_text = (self.birth_place or "").strip()
        if place_text and place_text != "未提供":
            has_lon = self.birth_longitude is not None
            has_lat = self.birth_latitude is not None
            has_tz = bool((self.birth_timezone or "").strip())
            if not (has_lon and has_lat and has_tz):
                apply_place_location(
                    self,
                    place_field="birth_place",
                    lon_field="birth_longitude",
                    lat_field="birth_latitude",
                    tz_field="birth_timezone",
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
        if self.birth_time_unknown:
            if (
                self.birth_hour is not None
                or "birth_minute" in self.model_fields_set
                or self.birth_second is not None
            ):
                raise PydanticCustomError(
                    "conflicting_unknown_birth_time",
                    "birth_time_unknown=True 时不能同时提供 birth_hour / birth_minute / birth_second",
                    {"path": "birth_hour"},
                )
        else:
            if self.birth_hour is None and self.birth_time_window is None:
                raise PydanticCustomError(
                    "missing_birth_hour",
                    "缺少出生时辰 birth_hour；如确实未知请显式设置 birth_time_unknown=True 或提供 birth_time_window",
                    {"path": "birth_hour"},
                )
            if (
                self.birth_second is not None
                and "birth_minute" not in self.model_fields_set
            ):
                raise PydanticCustomError(
                    "birth_second_requires_minute",
                    "birth_second 需要显式提供 birth_minute；不能替未知分钟填 0",
                    {"path": "birth_minute", "required_with": "birth_second"},
                )
        if (
            place_text
            and place_text != "未提供"
            and self.birth_longitude is None
            and not (self.birth_timezone or "").strip()
        ):
            resolve_place_location(place_text, place_field="birth_place")
        return self

    def service_inputs(self) -> dict[str, object]:
        data = self.model_dump(
            exclude={
                "birth_date",
                "birth_calendar",
                "birth_is_leap_month",
                "birth_time",
            }
        )
        data["true_solar_explicit"] = "use_true_solar_time" in self.model_fields_set
        return data
