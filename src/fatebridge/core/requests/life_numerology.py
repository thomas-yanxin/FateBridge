"""Request contracts for Western & Life Path Numerology."""

from __future__ import annotations

from datetime import date, datetime
from typing import ClassVar

from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.life_numerology.calculator import NumerologySystem
from fatebridge.core.requests.base import FateBridgeBaseRequest
from fatebridge.core.requests.birth import CanonicalBirthPersonMixin
from fatebridge.utils.input_guards import IsoDateOrDatetimeAsDatetime


class NumerologyRequest(CanonicalBirthPersonMixin, FateBridgeBaseRequest):
    """Request contract for Western & Life Path Numerology."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "analysis_year, analysis_month, and analysis_day must all be provided together (and match analysis_datetime if both are supplied)",
        "person2_birth_year, person2_birth_month, and person2_birth_day must all be provided together; person2_full_name requires person2 birth date",
        "analysis date must not precede birth date",
    )

    birth_year: int = Field(
        ge=1,
        le=9999,
        description="Birth year in proleptic Gregorian calendar, e.g., 1990",
    )
    birth_month: int = Field(ge=1, le=12, description="Birth month (1-12)")
    birth_day: int = Field(ge=1, le=31, description="Birth day (1-31)")
    full_name: str | None = Field(
        default=None,
        description=(
            "Optional full Latin/ASCII birth name for Expression, Soul Urge, Personality, "
            "Maturity, Balance, Hidden Passion, Karmic Lessons, Cornerstone/Capstone/First Vowel, "
            "and Letter Transits."
        ),
    )
    system: NumerologySystem = Field(
        default="pythagorean",
        description=(
            "Name numerology letter mapping system: pythagorean (1-9, default) or chaldean (1-8)."
        ),
    )
    analysis_year: int | None = Field(
        default=None,
        ge=1,
        le=9999,
        description="Optional analysis year for Universal/Personal timing and active life cycles",
    )
    analysis_month: int | None = Field(
        default=None,
        ge=1,
        le=12,
        description="Optional analysis month (1-12)",
    )
    analysis_day: int | None = Field(
        default=None,
        ge=1,
        le=31,
        description="Optional analysis day (1-31)",
    )
    analysis_datetime: IsoDateOrDatetimeAsDatetime = Field(
        default=None,
        description="Optional ISO-8601 analysis date/datetime (calendar date used for timing)",
    )
    person2_birth_year: int | None = Field(
        default=None,
        ge=1,
        le=9999,
        description="Optional second person birth year for compatibility analysis",
    )
    person2_birth_month: int | None = Field(
        default=None,
        ge=1,
        le=12,
        description="Optional second person birth month (1-12)",
    )
    person2_birth_day: int | None = Field(
        default=None,
        ge=1,
        le=31,
        description="Optional second person birth day (1-31)",
    )
    person2_full_name: str | None = Field(
        default=None,
        description="Optional second person full Latin/ASCII name for compatibility name profile",
    )

    @model_validator(mode="after")
    def _validate_numerology_groups(self) -> "NumerologyRequest":
        analysis_parts = (
            self.analysis_year,
            self.analysis_month,
            self.analysis_day,
        )
        if any(part is not None for part in analysis_parts) and not all(
            part is not None for part in analysis_parts
        ):
            raise PydanticCustomError(
                "incomplete_analysis_date",
                "analysis_year、analysis_month、analysis_day 必须同时提供",
                {"path": "analysis_year"},
            )

        resolved_analysis_date: date | None = None
        if (
            self.analysis_year is not None
            and self.analysis_month is not None
            and self.analysis_day is not None
        ):
            try:
                resolved_analysis_date = date(
                    self.analysis_year, self.analysis_month, self.analysis_day
                )
            except ValueError:
                return self
            if (
                self.analysis_datetime is not None
                and self.analysis_datetime.date() != resolved_analysis_date
            ):
                raise PydanticCustomError(
                    "conflicting_analysis_date",
                    "analysis_datetime 与 analysis_year/month/day 日期不一致",
                    {"path": "analysis_datetime"},
                )
        elif self.analysis_datetime is not None:
            resolved_analysis_date = self.analysis_datetime.date()

        if resolved_analysis_date is not None:
            try:
                birth_d = date(self.birth_year, self.birth_month, self.birth_day)
            except ValueError:
                return self
            if resolved_analysis_date < birth_d:
                raise PydanticCustomError(
                    "analysis_before_birth",
                    "分析日期不能早于出生日期",
                    {"path": "analysis_date"},
                )

        p2_parts = (
            self.person2_birth_year,
            self.person2_birth_month,
            self.person2_birth_day,
        )
        if any(part is not None for part in p2_parts) and not all(
            part is not None for part in p2_parts
        ):
            raise PydanticCustomError(
                "incomplete_person2_birth_date",
                "person2_birth_year、person2_birth_month、person2_birth_day 必须同时提供",
                {"path": "person2_birth_year"},
            )
        if self.person2_full_name is not None and not all(
            part is not None for part in p2_parts
        ):
            raise PydanticCustomError(
                "person2_full_name_requires_birth_date",
                "提供 person2_full_name 时必须同时提供 person2_birth_year/month/day",
                {"path": "person2_birth_year"},
            )

        return self
