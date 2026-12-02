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

    analysis_parts = (
        ("analysis_year", analysis_year),
        ("analysis_month", analysis_month),
        ("analysis_day", analysis_day),
    )
    analysis_present = [name for name, val in analysis_parts if val is not None]
    if 0 < len(analysis_present) < 3:
        missing = [name for name, val in analysis_parts if val is None]
        raise ParameterError(
            "analysis_year、analysis_month、analysis_day 必须同时提供或同时省略",
            [
                {
                    "path": missing[0],
                    "code": "incomplete_analysis_date",
                    "constraints": {"missing_fields": missing},
                }
            ],
        )

    if analysis_datetime is not None:
        dt_date = _parse_iso_analysis_datetime(analysis_datetime)
        if len(analysis_present) == 3:
            assert analysis_year is not None
            assert analysis_month is not None
            assert analysis_day is not None
            _validate_civil(
                analysis_year, analysis_month, analysis_day, path="analysis_date"
            )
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
            analysis_year = dt_date.year
            analysis_month = dt_date.month
            analysis_day = dt_date.day
    elif len(analysis_present) == 3:
        assert analysis_year is not None
        assert analysis_month is not None
        assert analysis_day is not None
        _validate_civil(
            analysis_year, analysis_month, analysis_day, path="analysis_date"
        )

    p2_parts = (
        ("person2_birth_year", person2_birth_year),
        ("person2_birth_month", person2_birth_month),
        ("person2_birth_day", person2_birth_day),
    )
    p2_present = [name for name, val in p2_parts if val is not None]
    if 0 < len(p2_present) < 3:
        missing = [name for name, val in p2_parts if val is None]
        raise ParameterError(
            "person2_birth_year、person2_birth_month、person2_birth_day 必须同时提供或同时省略",
            [
                {
                    "path": missing[0],
                    "code": "incomplete_person2_birth_date",
                    "constraints": {"missing_fields": missing},
                }
            ],
        )
    if len(p2_present) == 3:
        assert person2_birth_year is not None
        assert person2_birth_month is not None
        assert person2_birth_day is not None
        _validate_civil(
            person2_birth_year,
            person2_birth_month,
            person2_birth_day,
            path="person2_birth_date",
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
