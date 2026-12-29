"""Shared definitions, independent of the domain entry point."""

from __future__ import annotations

from datetime import datetime, timezone

from fatebridge.utils.civil_time import utc_calendar


def _civil_utc_julian_day(target: datetime) -> float:
    """UTC-like JD of an ISO/Python proleptic Gregorian datetime.

    Historical Julian civil dates must first be converted to Gregorian. Mixing
    calendar conventions here made natal and timing charts disagree
    by days before 1582. This is not a UTC-to-UT1 conversion (see chart profile).
    Naive internal datetimes retain the historical assumption of UTC.
    """
    calendar = utc_calendar(
        target.replace(tzinfo=timezone.utc) if target.tzinfo is None else target
    )
    return calendar.julian_day()
