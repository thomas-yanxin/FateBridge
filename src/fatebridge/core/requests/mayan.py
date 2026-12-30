"""Request contracts for Mayan Calendar (Dreamspell 13-Moon & Classic Maya GMT)."""

from __future__ import annotations

from typing import ClassVar

from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.requests.base import FateBridgeBaseRequest
from fatebridge.core.requests.birth import CanonicalBirthPersonMixin
from fatebridge.core.requests.life_numerology import (
    _check_triad_completeness,
    _GregorianDateTriadsMixin,
)
from fatebridge.utils.input_guards import IsoDateOrDatetime


class MayanCalendarRequest(
    _GregorianDateTriadsMixin, CanonicalBirthPersonMixin, FateBridgeBaseRequest
):
    """Request contract for Mayan Calendar natal, timing, and compatibility analysis."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "analysis_year, analysis_month, and analysis_day must be provided all-or-none; when combined with analysis_datetime, dates must match",
        "analysis_date must be on or after birth_date",
        "person2_birth_year, person2_birth_month, and person2_birth_day must be provided all-or-none",
    )

    analysis_datetime: IsoDateOrDatetime = Field(
        default=None,
        description="Optional ISO-8601 analysis date or datetime (extracts calendar date for timing and solar return)",
    )

    @model_validator(mode="after")
    def _validate_optional_date_groups(self) -> MayanCalendarRequest:
        analysis_ymd = _check_triad_completeness(
            self,
            ("analysis_year", "analysis_month", "analysis_day"),
            error_type="incomplete_analysis_date",
            message="analysis_year、analysis_month、analysis_day 必须同时提供或同时省略",
            include_missing=True,
        )
        if self.analysis_datetime is not None and analysis_ymd is not None:
            dt_ymd = (
                self.analysis_datetime.year,
                self.analysis_datetime.month,
                self.analysis_datetime.day,
            )
            if dt_ymd != analysis_ymd:
                raise PydanticCustomError(
                    "conflicting_analysis_date",
                    "analysis_datetime 的公历日期与 analysis_year/month/day 不一致",
                    {"path": "analysis_datetime"},
                )

        effective_ymd = analysis_ymd or (
            (
                self.analysis_datetime.year,
                self.analysis_datetime.month,
                self.analysis_datetime.day,
            )
            if self.analysis_datetime is not None
            else None
        )
        if effective_ymd is not None and effective_ymd < (
            self.birth_year,
            self.birth_month,
            self.birth_day,
        ):
            raise PydanticCustomError(
                "chronology_error",
                "analysis_date 不能早于 birth_date",
                {"path": "analysis_year"},
            )

        _check_triad_completeness(
            self,
            ("person2_birth_year", "person2_birth_month", "person2_birth_day"),
            error_type="incomplete_person2_birth_date",
            message="person2_birth_year、person2_birth_month、person2_birth_day 必须同时提供或同时省略",
            include_missing=True,
        )
        return self

    def service_inputs(self) -> dict[str, object]:
        y, m, d = self.analysis_year, self.analysis_month, self.analysis_day
        if y is None and self.analysis_datetime is not None:
            y = self.analysis_datetime.year
            m = self.analysis_datetime.month
            d = self.analysis_datetime.day
        return {
            "birth_year": self.birth_year,
            "birth_month": self.birth_month,
            "birth_day": self.birth_day,
            "analysis_year": y,
            "analysis_month": m,
            "analysis_day": d,
            "person2_birth_year": self.person2_birth_year,
            "person2_birth_month": self.person2_birth_month,
            "person2_birth_day": self.person2_birth_day,
        }
