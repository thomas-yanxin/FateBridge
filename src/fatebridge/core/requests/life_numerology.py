"""Request contracts for Western & Life Path Numerology."""

from __future__ import annotations

from datetime import date
from typing import Annotated, ClassVar

from pydantic import BaseModel, Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.life_numerology.calculator import NumerologySystem
from fatebridge.core.requests.base import FateBridgeBaseRequest
from fatebridge.core.requests.birth import CanonicalBirthPersonMixin
from fatebridge.core.requests.mixins import DESC_BIRTH_DAY, DESC_BIRTH_MONTH
from fatebridge.utils.input_guards import IsoDateOrDatetimeAsDatetime

_Yr = Annotated[int, Field(ge=1, le=9999)]
_OptYr = Annotated[int | None, Field(ge=1, le=9999)]
_OptMo = Annotated[int | None, Field(ge=1, le=12)]
_OptDy = Annotated[int | None, Field(ge=1, le=31)]


class _GregorianDateTriadsMixin(BaseModel):
    """Shared proleptic Gregorian birth, optional analysis, and optional person2 dates."""

    birth_year: _Yr = Field(description="Birth year (Gregorian)")
    birth_month: int = Field(ge=1, le=12, description=DESC_BIRTH_MONTH)
    birth_day: int = Field(ge=1, le=31, description=DESC_BIRTH_DAY)
    analysis_year: _OptYr = Field(default=None, description="Analysis year")
    analysis_month: _OptMo = Field(default=None, description="Analysis month (1-12)")
    analysis_day: _OptDy = Field(default=None, description="Analysis day (1-31)")
    person2_birth_year: _OptYr = Field(default=None, description="P2 birth year")
    person2_birth_month: _OptMo = Field(default=None, description="P2 birth month")
    person2_birth_day: _OptDy = Field(default=None, description="P2 birth day")


def _check_triad_completeness(
    model: BaseModel,
    names: tuple[str, str, str],
    *,
    error_type: str,
    message: str,
    include_missing: bool = False,
) -> tuple[int, int, int] | None:
    parts = [(name, getattr(model, name)) for name in names]
    present = [name for name, val in parts if val is not None]
    if 0 < len(present) < 3:
        missing = [name for name, val in parts if val is None]
        ctx: dict[str, object] = {"path": missing[0] if include_missing else names[0]}
        if include_missing:
            ctx["missing_fields"] = missing
        raise PydanticCustomError(error_type, message, ctx)
    if len(present) == 3:
        y, m, d = parts[0][1], parts[1][1], parts[2][1]
        assert isinstance(y, int) and isinstance(m, int) and isinstance(d, int)
        return (y, m, d)
    return None


class NumerologyRequest(
    _GregorianDateTriadsMixin, CanonicalBirthPersonMixin, FateBridgeBaseRequest
):
    """Request contract for Western & Life Path Numerology."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "analysis_year, analysis_month, and analysis_day must all be provided together (and match analysis_datetime if both are supplied)",
        "person2_birth_year, person2_birth_month, and person2_birth_day must all be provided together; person2_full_name requires person2 birth date",
        "analysis date must not precede birth date",
    )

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
        description="Name numerology letter mapping system: pythagorean (1-9, default) or chaldean (1-8).",
    )
    analysis_datetime: IsoDateOrDatetimeAsDatetime = Field(
        default=None,
        description="Optional ISO-8601 analysis date/datetime (calendar date used for timing)",
    )
    person2_full_name: str | None = Field(
        default=None,
        description="Optional second person full Latin/ASCII name for compatibility name profile",
    )

    @model_validator(mode="after")
    def _validate_numerology_groups(self) -> NumerologyRequest:
        analysis_ymd = _check_triad_completeness(
            self,
            ("analysis_year", "analysis_month", "analysis_day"),
            error_type="incomplete_analysis_date",
            message="analysis_year、analysis_month、analysis_day 必须同时提供",
        )
        resolved_analysis_date: date | None = None
        if analysis_ymd is not None:
            try:
                resolved_analysis_date = date(*analysis_ymd)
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

        p2_ymd = _check_triad_completeness(
            self,
            ("person2_birth_year", "person2_birth_month", "person2_birth_day"),
            error_type="incomplete_person2_birth_date",
            message="person2_birth_year、person2_birth_month、person2_birth_day 必须同时提供",
        )
        if self.person2_full_name is not None and p2_ymd is None:
            raise PydanticCustomError(
                "person2_full_name_requires_birth_date",
                "提供 person2_full_name 时必须同时提供 person2_birth_year/month/day",
                {"path": "person2_birth_year"},
            )
        return self
