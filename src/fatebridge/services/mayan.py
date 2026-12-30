"""Deterministic Mayan Calendar (Dreamspell 13-Moon & Classic Maya GMT) service."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import JsonValue

from fatebridge.core.mayan.calendar import build_mayan_calendar_result
from fatebridge.utils.civil_time import parse_iso_datetime
from fatebridge.utils.errors import ParameterError


def _parse_iso_analysis_datetime(value: datetime | date | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        normalized = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
        return parse_iso_datetime(normalized).date()
    except ValueError:
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise ParameterError(
                f"无效的 analysis_datetime：{value}",
                [{"path": "analysis_datetime", "code": "invalid_datetime"}],
            ) from exc


def _validate_civil(year: int, month: int, day: int, *, path: str) -> None:
    try:
        date(year, month, day)
    except ValueError as exc:
        raise ParameterError(
            f"无效的公历日期：{year:04d}-{month:02d}-{day:02d}",
            [{"path": path, "code": "invalid_calendar_date"}],
        ) from exc


def _validate_date_triplet(
    year: int | None,
    month: int | None,
    day: int | None,
    *,
    prefix: str,
    code: str,
) -> bool:
    parts = (
        (f"{prefix}_year", year),
        (f"{prefix}_month", month),
        (f"{prefix}_day", day),
    )
    present = [name for name, val in parts if val is not None]
    if 0 < len(present) < 3:
        missing = [name for name, val in parts if val is None]
        raise ParameterError(
            f"{prefix}_year、{prefix}_month、{prefix}_day 必须同时提供或同时省略",
            [
                {
                    "path": missing[0],
                    "code": code,
                    "constraints": {"missing_fields": missing},
                }
            ],
        )
    if len(present) == 3:
        assert year is not None and month is not None and day is not None
        _validate_civil(year, month, day, path=f"{prefix}_date")
        return True
    return False


def calculate_mayan_calendar(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_datetime: datetime | date | str | None = None,
    person2_birth_year: int | None = None,
    person2_birth_month: int | None = None,
    person2_birth_day: int | None = None,
) -> dict[str, JsonValue]:
    """Compute Dreamspell 13-Moon Galactic Signature and Classic Maya GMT 584283 calendar."""
    _validate_civil(birth_year, birth_month, birth_day, path="birth_date")
    has_analysis = _validate_date_triplet(
        analysis_year,
        analysis_month,
        analysis_day,
        prefix="analysis",
        code="incomplete_analysis_date",
    )
    if analysis_datetime is not None:
        dt_date = _parse_iso_analysis_datetime(analysis_datetime)
        if has_analysis:
            if (dt_date.year, dt_date.month, dt_date.day) != (
                analysis_year,
                analysis_month,
                analysis_day,
            ):
                raise ParameterError(
                    "analysis_datetime 与 analysis_year/month/day 日期不一致",
                    [
                        {
                            "path": "analysis_datetime",
                            "code": "conflicting_analysis_date",
                        }
                    ],
                )
        else:
            analysis_year, analysis_month, analysis_day = (
                dt_date.year,
                dt_date.month,
                dt_date.day,
            )

    _validate_date_triplet(
        person2_birth_year,
        person2_birth_month,
        person2_birth_day,
        prefix="person2_birth",
        code="incomplete_person2_birth_date",
    )

    return build_mayan_calendar_result(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        person2_birth_year=person2_birth_year,
        person2_birth_month=person2_birth_month,
        person2_birth_day=person2_birth_day,
    )
