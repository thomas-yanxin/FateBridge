"""Deterministic Western & Life Path Numerology service."""

from __future__ import annotations

from datetime import datetime

from pydantic import JsonValue

from fatebridge.core.life_numerology.calculator import (
    NumerologySystem,
    calculate_numerology_profile,
)
from fatebridge.utils.errors import calculation_guard


@calculation_guard("生命灵数计算")
def calculate_numerology(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    full_name: str | None = None,
    system: NumerologySystem = "pythagorean",
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_datetime: datetime | str | None = None,
    person2_birth_year: int | None = None,
    person2_birth_month: int | None = None,
    person2_birth_day: int | None = None,
    person2_full_name: str | None = None,
) -> dict[str, JsonValue]:
    """Calculate Western & Life Path Numerology profile, name numbers, timing, and compatibility."""
    return calculate_numerology_profile(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        full_name=full_name,
        system=system,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_datetime=analysis_datetime,
        person2_birth_year=person2_birth_year,
        person2_birth_month=person2_birth_month,
        person2_birth_day=person2_birth_day,
        person2_full_name=person2_full_name,
    )
