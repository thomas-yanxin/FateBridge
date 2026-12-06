"""Request contracts for Mayan Calendar (Dreamspell 13-Moon & Classic Maya GMT)."""

from __future__ import annotations

from datetime import date, datetime
from typing import ClassVar

from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.requests.base import FateBridgeBaseRequest
from fatebridge.core.requests.birth import CanonicalBirthPersonMixin
from fatebridge.utils.input_guards import IsoDateOrDatetime


class MayanCalendarRequest(CanonicalBirthPersonMixin, FateBridgeBaseRequest):
    """Request contract for Mayan Calendar natal, timing, and compatibility analysis."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "analysis_year, analysis_month, and analysis_day must be provided all-or-none; when combined with analysis_datetime, dates must match",
        "analysis_date must be on or after birth_date",
        "person2_birth_year, person2_birth_month, and person2_birth_day must be provided all-or-none",
    )

    birth_year: int = Field(
        ge=1,
        le=9999,
        description="Birth year in proleptic Gregorian calendar (e.g., 1990)",
    )
    birth_month: int = Field(
        ge=1,
        le=12,
        description="Birth month (1-12)",
    )
    birth_day: int = Field(
        ge=1,
        le=31,
        description="Birth day (1-31)",
    )

    analysis_year: int | None = Field(
        default=None,
        ge=1,
        le=9999,
        description="Optional analysis year for transit snapshot and Dreamspell solar return",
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
    analysis_datetime: IsoDateOrDatetime = Field(
        default=None,
        description="Optional ISO-8601 analysis date or datetime (extracts calendar date for timing and solar return)",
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

    @model_validator(mode="after")
    def _validate_optional_date_groups(self) -> "MayanCalendarRequest":
        analysis_parts = (
            ("analysis_year", self.analysis_year),
            ("analysis_month", self.analysis_month),
            ("analysis_day", self.analysis_day),
        )
        analysis_present = [name for name, val in analysis_parts if val is not None]
        if 0 < len(analysis_present) < 3:
            missing = [name for name, val in analysis_parts if val is None]
            raise PydanticCustomError(
                "incomplete_analysis_date",
                "analysis_year、analysis_month、analysis_day 必须同时提供或同时省略",
                {"path": missing[0], "missing_fields": missing},
            )

        if self.analysis_datetime is not None and len(analysis_present) == 3:
            assert self.analysis_year is not None
            assert self.analysis_month is not None
            assert self.analysis_day is not None
            dt_ymd = (
                self.analysis_datetime.year,
                self.analysis_datetime.month,
                self.analysis_datetime.day,
            )
            ymd = (self.analysis_year, self.analysis_month, self.analysis_day)
            if dt_ymd != ymd:
                raise PydanticCustomError(
                    "conflicting_analysis_date",
                    "analysis_datetime 的公历日期与 analysis_year/month/day 不一致",
                    {"path": "analysis_datetime"},
                )

        effective_analysis_ymd: tuple[int, int, int] | None = None
        if len(analysis_present) == 3:
            assert self.analysis_year is not None
            assert self.analysis_month is not None
            assert self.analysis_day is not None
            effective_analysis_ymd = (
                self.analysis_year,
                self.analysis_month,
                self.analysis_day,
            )
        elif self.analysis_datetime is not None:
            effective_analysis_ymd = (
                self.analysis_datetime.year,
                self.analysis_datetime.month,
                self.analysis_datetime.day,
            )

        if effective_analysis_ymd is not None and effective_analysis_ymd < (
            self.birth_year,
            self.birth_month,
            self.birth_day,
        ):
            raise PydanticCustomError(
                "chronology_error",
                "analysis_date 不能早于 birth_date",
                {"path": "analysis_year"},
            )

        p2_parts = (
            ("person2_birth_year", self.person2_birth_year),
            ("person2_birth_month", self.person2_birth_month),
            ("person2_birth_day", self.person2_birth_day),
        )
        p2_present = [name for name, val in p2_parts if val is not None]
        if 0 < len(p2_present) < 3:
            missing = [name for name, val in p2_parts if val is None]
            raise PydanticCustomError(
                "incomplete_person2_birth_date",
                "person2_birth_year、person2_birth_month、person2_birth_day 必须同时提供或同时省略",
                {"path": missing[0], "missing_fields": missing},
            )

        return self

    def service_inputs(self) -> dict[str, object]:
        analysis_year = self.analysis_year
        analysis_month = self.analysis_month
        analysis_day = self.analysis_day
        if analysis_year is None and self.analysis_datetime is not None:
            analysis_year = self.analysis_datetime.year
            analysis_month = self.analysis_datetime.month
            analysis_day = self.analysis_datetime.day
        return {
            "birth_year": self.birth_year,
            "birth_month": self.birth_month,
            "birth_day": self.birth_day,
            "analysis_year": analysis_year,
            "analysis_month": analysis_month,
            "analysis_day": analysis_day,
            "person2_birth_year": self.person2_birth_year,
            "person2_birth_month": self.person2_birth_month,
            "person2_birth_day": self.person2_birth_day,
        }
