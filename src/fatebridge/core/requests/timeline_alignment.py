"""Request contract for Cross-Tradition Timeline Alignment."""

from __future__ import annotations

from typing import ClassVar

from pydantic import Field, field_validator, model_validator

from fatebridge.core.contracts.timeline_alignment import TimelineTradition
from fatebridge.core.requests.base import FateBridgeBaseRequest
from fatebridge.core.requests.birth import (
    BirthDateShorthandMixin,
    BirthTimeShorthandMixin,
    BirthTimeWindowMixin,
)
from fatebridge.core.requests.cross_tradition import (
    _SingleClockLocMixin,
    _validate_birth_party,
)
from fatebridge.core.requests.mixins import DESC_BIRTH_DAY, DESC_BIRTH_MONTH
from fatebridge.core.time_window import TimeWindowMixin, WindowPolicy
from fatebridge.utils.birth_input import MAX_PERSON_BIRTH_YEAR, MIN_PERSON_BIRTH_YEAR
from fatebridge.utils.data import dedupe_preserving_order


def _default_traditions() -> list[TimelineTradition]:
    return ["bazi", "western", "vedic"]


class CrossTraditionTimelineRequest(
    _SingleClockLocMixin,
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

    birth_year: int = Field(
        ge=MIN_PERSON_BIRTH_YEAR,
        le=MAX_PERSON_BIRTH_YEAR,
        description="公历出生年（1900–2100）",
    )
    birth_month: int = Field(ge=1, le=12, description=DESC_BIRTH_MONTH)
    birth_day: int = Field(ge=1, le=31, description=DESC_BIRTH_DAY)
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
        _validate_birth_party(self, prefix="", fields_set=self.model_fields_set)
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
