"""Explicit civil UTC, dynamical TT and estimated Earth-rotation UT1.

Post-1972: TT = UTC + (TAI-UTC) + 32.184 seconds (IERS Bulletin C).
Beyond the frozen leap table's expiry the last offset is an assumption,
reported on every chart. No future leap second or measured DUT1 is invented.
1960 uses SOFA; 1961-1971 uses IERS' historical UTC rate/offset table.
Earlier inputs retain Swiss Ephemeris' historical UT1/Delta-T convention.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from functools import lru_cache
from typing import Any, Literal

import astronomy
from typing_extensions import TypedDict

from fatebridge.core.astro import runtime, utc_policy
from fatebridge.core.astro.clock_observation import observe_clock, observer
from fatebridge.core.astro.historical_utc import (
    HistoricalUTCAdjustment,
    historical_tai_minus_utc_exact,
    historical_utc_point_from_tt,
)
from fatebridge.core.astro.iers_ut1 import active_ut1
from fatebridge.core.astro.julian_day import _civil_utc_julian_day
from fatebridge.core.astro.tt_epoch import TTInstant
from fatebridge.core.astro.ut1_epoch import UT1Instant
from fatebridge.core.astro.utc_policy import default_delta_t_flag
from fatebridge.core.ephemeris_runtime import configured_ephemeris_path
from fatebridge.utils.civil_time import (
    CivilPoint,
    UTCCalendar,
    gregorian_ordinal,
    utc_calendar,
)


@dataclass(frozen=True, init=False)
class EphemerisTime:
    jd_utc: float | None
    ut1: UT1Instant
    tt: TTInstant | None
    method: str
    future_leap_seconds_assumed_unchanged: bool

    def __init__(
        self,
        jd_utc: float | None,
        ut1: float | UT1Instant,
        tt: float | TTInstant | None,
        method: str,
        future_leap_seconds_assumed_unchanged: bool,
    ) -> None:
        object.__setattr__(self, "jd_utc", jd_utc)
        object.__setattr__(self, "ut1", UT1Instant.from_value(ut1))
        object.__setattr__(self, "tt", None if tt is None else TTInstant.from_value(tt))
        object.__setattr__(self, "method", method)
        object.__setattr__(
            self,
            "future_leap_seconds_assumed_unchanged",
            future_leap_seconds_assumed_unchanged,
        )

    @property
    def jd_ut1(self) -> float:
        """Scalar interoperability/display adapter of the sole retained UT1."""
        return self.ut1.as_float()

    @property
    def jd_tt(self) -> float | None:
        """Scalar interoperability/display adapter of the sole retained TT."""
        return None if self.tt is None else self.tt.as_float()


def fallback_julian_day_tt(
    julian_day_ut1: float | UT1Instant, julian_day_tt: float | TTInstant | None
) -> TTInstant:
    """Preserve explicit TT, otherwise use the declared Espenak–Meeus estimate."""
    return (
        TTInstant.from_value(julian_day_tt)
        if julian_day_tt is not None
        else TTInstant.from_parts(
            2451545.0,
            astronomy.Time(
                UT1Instant.from_value(julian_day_ut1).as_float() - 2451545.0
            ).tt,
        )
    )


def _delta_t_for_ut1(
    julian_day_ut1: float, steps: list[list[float | int]] | None = None
) -> float:
    # Before the SOFA/IERS UTC era, our forward path uses Swiss utc_to_jd,
    # which explicitly calls deltat_ex(..., -1). A SWIEPH flag selects a
    # different automatic tidal acceleration and is not its inverse (about
    # 30 seconds apart in AD400). Keep both directions on the declared path.
    # From 1960 the explicit UTC-offset path uses FLG_SWIEPH instead.
    assert runtime.swe is not None
    flag = default_delta_t_flag(julian_day_ut1, runtime.swe.FLG_SWIEPH)
    delta = float(runtime.ephemeris_call("deltat_ex", julian_day_ut1, flag))
    if steps is not None:
        steps.append([julian_day_ut1, flag, delta])
    return delta


def resolve_tt_from_ut1(julian_day_ut1: float | UT1Instant) -> TTInstant:
    """Retain the selected source's TT; native Delta T remains scalar."""
    point = UT1Instant.from_value(julian_day_ut1)
    selected = active_ut1.get()
    if selected is not None:
        return selected.tt_from_ut1(point)
    if runtime.swe is None:
        raise ModuleNotFoundError("Swiss Ephemeris is required for UT1 conversion")
    scalar_ut1 = point.as_float()
    delta = _delta_t_for_ut1(scalar_ut1)
    return TTInstant.from_float(float(scalar_ut1 + delta))


def tt_from_ut1(julian_day_ut1: float | UT1Instant) -> float:
    """Scalar SDK adapter of the selected source's canonical TT resolution."""
    return resolve_tt_from_ut1(julian_day_ut1).as_float()


def resolve_ut1_from_tt(julian_day_tt: float | TTInstant) -> UT1Instant:
    """Retain selected C04 UT1; default Delta T keeps its native IEEE result."""
    point = TTInstant.from_value(julian_day_tt)
    selected = active_ut1.get()
    if selected is not None:
        ut1 = UT1Instant(selected.evaluate(point).ut1)
        observe_clock(
            "tt_to_ut1",
            jd_tt=point.as_float(),
            jd_ut1=ut1.as_float(),
            steps=[],
            ut1_source="iers_c04",
        )
        return ut1
    if runtime.swe is None:
        raise ModuleNotFoundError("Swiss Ephemeris is required for TT conversion")
    scalar_tt = point.as_float()
    result = scalar_tt
    steps: list[list[float | int]] | None = [] if observer.get() else None
    for _ in range(4):
        result = scalar_tt - _delta_t_for_ut1(result, steps)
    observe_clock("tt_to_ut1", jd_tt=scalar_tt, jd_ut1=float(result), steps=steps)
    return UT1Instant.from_float(float(result))


def ut1_from_tt(julian_day_tt: float | TTInstant) -> float:
    """Scalar native/display adapter of the selected source's UT1 point."""
    return resolve_ut1_from_tt(julian_day_tt).as_float()


@dataclass(frozen=True, init=False)
class UTCClock:
    calendar: UTCCalendar
    civil_jd: float
    tt: TTInstant | None
    method: str
    future_leap_seconds_assumed_unchanged: bool

    def __init__(
        self,
        calendar: UTCCalendar,
        civil_jd: float,
        tt: float | TTInstant | None,
        method: str,
        future_leap_seconds_assumed_unchanged: bool,
    ) -> None:
        object.__setattr__(self, "calendar", calendar)
        object.__setattr__(self, "civil_jd", civil_jd)
        object.__setattr__(self, "tt", None if tt is None else TTInstant.from_value(tt))
        object.__setattr__(self, "method", method)
        object.__setattr__(
            self,
            "future_leap_seconds_assumed_unchanged",
            future_leap_seconds_assumed_unchanged,
        )

    @property
    def jd_tt(self) -> float | None:
        return None if self.tt is None else self.tt.as_float()


_TT_OFFSET_DAYS_SHIFT = Fraction(4023, 125)


@lru_cache(maxsize=4)
def _compiled_utc_clock_policy(
    expires_at: str,
    raw_entries: tuple[tuple[str, int | float | str | Fraction], ...],
) -> tuple[int, int, tuple[tuple[tuple[int, int, int], Fraction], ...]]:
    expiry = utc_calendar(datetime.fromisoformat(expires_at))
    parsed_entries = tuple(
        (
            (int(parts[0]), int(parts[1]), int(parts[2])),
            (Fraction(tai) + _TT_OFFSET_DAYS_SHIFT) / 86400,
        )
        for eff_date, tai in reversed(raw_entries)
        for parts in (eff_date.split("-"),)
    )
    return expiry.ordinal, expiry.microseconds_of_day, parsed_entries


def _utc_clock_policy_for(
    table: Any,
) -> tuple[int, int, tuple[tuple[tuple[int, int, int], Fraction], ...]]:
    raw_entries = tuple(
        (entry["effective_date"], entry["tai_minus_utc_seconds"])
        for entry in table["entries"]
    )
    return _compiled_utc_clock_policy(table["expires_at"], raw_entries)


def utc_clock(moment: datetime | UTCCalendar) -> UTCClock:
    """Resolve the civil/atomic clock without selecting an Earth-rotation source.

    Before an atomic UTC offset exists, TT remains unassigned here. The full
    ephemeris clock owns that era's explicit UT1/Delta-T convention.
    """
    calendar = moment if isinstance(moment, UTCCalendar) else utc_calendar(moment)
    year, month, day = calendar.date_parts
    hour, minute, second, microsecond = calendar.time_parts
    civil_exact = calendar.julian_day_exact()
    civil = float(civil_exact)
    expiry_ordinal, expiry_us, parsed_entries = _utc_clock_policy_for(
        utc_policy.leap_table()
    )
    assumed = (calendar.ordinal, calendar.microseconds_of_day) >= (
        expiry_ordinal,
        expiry_us,
    )
    historical_offset = (
        historical_tai_minus_utc_exact(
            datetime(
                year, month, day, hour, minute, second, microsecond, tzinfo=timezone.utc
            )
        )
        if 1960 <= year < 1972
        else None
    )
    offset_days: Fraction | None
    if historical_offset is not None:
        offset_days = (historical_offset + _TT_OFFSET_DAYS_SHIFT) / 86400
    elif year >= 1972:
        ymd = (year, month, day)
        offset_days = next(
            tai_offset_days
            for eff_ymd, tai_offset_days in parsed_entries
            if eff_ymd <= ymd
        )
    else:
        offset_days = None
    # Do not quantize the supplied civil microseconds before adding the
    # atomic offset. Retain this exact source point for internal consumers;
    # scalar-only native APIs receive its explicit lossy adapter.
    tt = None if offset_days is None else TTInstant(civil_exact + offset_days)
    if tt is None:
        method = "no_atomic_UTC_offset"
    elif historical_offset is None:
        method = "IERS_UTC_to_TT"
    elif year == 1960:
        method = "SOFA_1960_UTC_drift_to_TT"
    else:
        method = "IERS_1961_1971_UTC_drift_to_TT"
    return UTCClock(calendar, civil, tt, method, assumed)


def _pre_atomic_ephemeris_time(
    calendar: UTCCalendar, seconds: float, civil: float, label: str
) -> EphemerisTime:
    if active_ut1.get() is not None:
        raise ValueError(
            "IERS C04 UT1 source has no records before 1962; no modeled fallback applied"
        )
    if runtime.swe is None:
        return EphemerisTime(civil, civil, None, "UTC_as_UT1_approximation", False)
    native_args = (
        *calendar.date_parts,
        *calendar.time_parts[:2],
        seconds,
        runtime.swe.GREG_CAL,
    )
    with runtime.preserve_ephemeris_path():
        native_tt, native_ut1 = runtime.ephemeris_call("utc_to_jd", *native_args)
        observe_clock(
            "civil_to_tt_ut1",
            utc_label=label,
            jd_civil=civil,
            jd_tt=float(native_tt),
            jd_ut1=float(native_ut1),
            steps=[],
            native_utc_to_jd=list(native_args),
        )
    return EphemerisTime(
        civil, float(native_ut1), float(native_tt), "pre_1972_swiss_UT1_delta_t", False
    )


def historical_mean_solar_time(
    source: CivilPoint, display: UTCCalendar
) -> EphemerisTime:
    """Feed the retained pre-atomic LMT point to the historical Swiss ABI."""
    lower, upper = source.nominal_calendar_bracket()
    seconds = float(
        Fraction(lower.microseconds_of_day % 60_000_000, 1_000_000)
        + (source.day - lower.julian_day_exact()) * 86400
    )
    if seconds == 60.0:
        # The seconds word rounds to the next ordinary minute.
        lower, seconds = upper, 0.0
    return _pre_atomic_ephemeris_time(
        lower, seconds, float(source.day), display.isoformat()
    )


def ephemeris_time(moment: datetime | UTCCalendar) -> EphemerisTime:
    atomic = utc_clock(moment)
    calendar = atomic.calendar
    _, _, second, microsecond = calendar.time_parts
    civil = atomic.civil_jd
    tt = atomic.tt
    assumed = atomic.future_leap_seconds_assumed_unchanged
    selected = active_ut1.get()
    if tt is None:
        return _pre_atomic_ephemeris_time(
            calendar, second + microsecond / 1e6, civil, calendar.isoformat()
        )
    steps: list[list[float | int]] | None = [] if observer.get() else None
    if selected is not None:
        ut1_point = UT1Instant(selected.evaluate(tt).ut1)
    else:
        ut1 = civil
        if runtime.swe is not None:
            # Keep this source's original path setup, flags and IEEE iterations.
            with runtime.preserve_ephemeris_path():
                for _ in range(4):
                    delta = runtime.ephemeris_call(
                        "deltat_ex", ut1, runtime.swe.FLG_SWIEPH
                    )
                    if steps is not None:
                        steps.append([ut1, runtime.swe.FLG_SWIEPH, float(delta)])
                    ut1 = tt.as_float() - delta
        ut1_point = UT1Instant.from_float(float(ut1))
    observe_clock(
        "civil_to_tt_ut1",
        utc_label=calendar.isoformat(),
        jd_civil=civil,
        jd_tt=tt.as_float(),
        jd_ut1=ut1_point.as_float(),
        steps=steps,
        native_utc_to_jd=None,
        **({"ut1_source": "iers_c04"} if selected is not None else {}),
    )
    if selected is not None:
        method = "frozen_UTC_offsets_to_TT_IERS20_C04_UT1_TAI_interpolation"
    elif runtime.swe is None:
        method = "frozen_UTC_offsets_to_TT_UTC_as_UT1_approximation"
    else:
        method = atomic.method + "_swiss_delta_t_to_UT1"
    return EphemerisTime(civil, ut1_point, tt, method, assumed)


@lru_cache(maxsize=4)
def _compiled_utc_entries(
    raw_entries: tuple[tuple[str, int], ...],
) -> tuple[
    tuple[float, ...],
    tuple[
        tuple[
            Fraction,
            float,
            Fraction,
            Fraction,
            Fraction | None,
            Fraction,
        ],
        ...,
    ],
    float,
]:
    nominal_starts: list[float] = []
    max_boundary = -math.inf
    for (prev_date, prev_tai), (curr_date, curr_tai) in zip(
        raw_entries, raw_entries[1:]
    ):
        if curr_tai <= prev_tai:
            continue
        effective = datetime.fromisoformat(curr_date).replace(tzinfo=timezone.utc)
        nom = _civil_utc_julian_day(effective) + (prev_tai + 32.184) / 86400
        nominal_starts.append(nom)
        max_boundary = max(max_boundary, nom)
    parsed: list[
        tuple[Fraction, float, Fraction, Fraction, Fraction | None, Fraction]
    ] = []
    n = len(raw_entries)
    for index, (eff_date, tai) in enumerate(raw_entries):
        effective = datetime.fromisoformat(eff_date).replace(tzinfo=timezone.utc)
        eff_jd = _civil_utc_julian_day(effective)
        eff_jd_frac = Fraction(eff_jd)
        offset = Fraction(tai) + Fraction(32184, 1000)
        nominal_boundary = eff_jd + (tai + 32.184) / 86400
        start_tt = eff_jd_frac + offset / 86400
        eff_cal_jd = utc_calendar(effective).julian_day_exact()
        ordinary_stop: Fraction | None = None
        if index + 1 < n:
            next_date, next_tai = raw_entries[index + 1]
            next_midnight = datetime.fromisoformat(next_date).replace(
                tzinfo=timezone.utc
            )
            next_offset = Fraction(next_tai) + Fraction(32184, 1000)
            ordinary_stop = (
                Fraction(_civil_utc_julian_day(next_midnight))
                + min(Fraction(0), next_offset - offset) / 86400
            )
        parsed.append(
            (offset, nominal_boundary, start_tt, eff_cal_jd, ordinary_stop, start_tt)
        )
        max_boundary = max(max_boundary, nominal_boundary)
    return tuple(nominal_starts), tuple(parsed), max_boundary


def _utc_entries_for(entries: Sequence[Mapping[str, Any]]) -> Any:
    raw_entries = tuple(
        (entry["effective_date"], int(entry["tai_minus_utc_seconds"]))
        for entry in entries
    )
    return _compiled_utc_entries(raw_entries)


def utc_point_from_tt(
    julian_day_tt: float | TTInstant,
    *,
    exact_epoch: bool | None = None,
) -> CivilPoint:
    """Invert atomic offsets without a second large-JD rounding.

    The established scalar convention preserves nominal leap-boundary labels
    encoded as a rounded double JD. exact_epoch=True explicitly interprets
    the supplied IEEE value as an exact point instead. These interpretations
    differ at transition aliases; neither proves physical clock precision.
    TTInstant retains an explicit exact point (including two-part TT or a
    losslessly encoded UTC label); it never enables nominal scalar aliases.
    """
    if isinstance(julian_day_tt, TTInstant):
        if exact_epoch is False:
            raise ValueError("TTInstant cannot request nominal scalar boundary labels")
        exact_tt = julian_day_tt.days
        julian_day_tt = julian_day_tt.as_float()
        exact_epoch = True
    else:
        exact_tt = Fraction(julian_day_tt)
    entries = utc_policy.leap_table()["entries"]
    nominal_starts, parsed, max_boundary = _utc_entries_for(entries)
    if julian_day_tt > max_boundary + 1e-3:
        offset, _nom, _start_tt, _eff_cal_jd, ordinary_stop, _ = parsed[-1]
        point = CivilPoint(exact_tt - offset / 86400, ordinary_stop)
        moment = point.as_calendar()
        if active_ut1.get() is None and 1 <= moment.date_parts[0] <= 9999:
            resolved = float(moment.julian_day_exact() + offset / 86400)
        else:
            resolved = _utc_tt_without_rotation(moment)
        if abs(resolved - julian_day_tt) * 86400 > 0.0002:
            raise ValueError(
                "Solved event lies in a UTC leap second not representable by datetime"
            )
        return point
    if not exact_epoch and julian_day_tt in nominal_starts:
        raise ValueError(
            "Solved event lies in a UTC leap second not representable by datetime"
        )
    for offset, nominal_boundary, start_tt, eff_cal_jd, ordinary_stop, _ in reversed(
        parsed
    ):
        encoded_boundary = not exact_epoch and julian_day_tt == nominal_boundary
        if encoded_boundary or exact_tt >= start_tt:
            if ordinary_stop is not None and exact_tt >= ordinary_stop + offset / 86400:
                raise ValueError(
                    "Solved event lies in a UTC leap second not representable by datetime"
                )
            point = CivilPoint(
                eff_cal_jd if encoded_boundary else exact_tt - offset / 86400,
                ordinary_stop,
            )
            moment = point.as_calendar()
            resolved = _utc_tt_without_rotation(moment)
            if abs(resolved - julian_day_tt) * 86400 > 0.0002:
                raise ValueError(
                    "Solved event lies in a UTC leap second not representable by datetime"
                )
            return point
    historical = (
        historical_utc_point_from_tt(TTInstant(exact_tt))
        if exact_epoch
        else historical_utc_point_from_tt(julian_day_tt, nominal_boundaries=True)
    )
    if historical is not None:
        resolved = _utc_tt_without_rotation(historical.as_calendar())
        if abs(resolved - julian_day_tt) * 86400 > 0.0002:
            raise HistoricalUTCAdjustment(
                "Historical UTC inversion did not preserve TT"
            )
        return historical
    if active_ut1.get() is not None:
        raise ValueError("Selected IERS C04 has no pre-1960 UTC/UT1 inversion")
    if runtime.swe is None:
        raise ModuleNotFoundError(
            "Swiss Ephemeris is required for pre-UTC TT conversion"
        )
    if not exact_epoch:
        year, month, day, hour, minute, seconds = runtime.ephemeris_call(
            "jdet_to_utc", julian_day_tt, runtime.swe.GREG_CAL
        )
        elapsed = timedelta(hours=hour, minutes=minute, seconds=seconds)
        calendar = UTCCalendar(
            gregorian_ordinal(year, month, day) + elapsed.days,
            elapsed.seconds * 1000000 + elapsed.microseconds,
        )
        return CivilPoint(calendar.julian_day_exact())
    with runtime.preserve_ephemeris_path():
        runtime.swe.set_ephe_path(configured_ephemeris_path() or "")
        ut1 = exact_tt
        for _ in range(4):
            ut1 = exact_tt - Fraction(_delta_t_for_ut1(float(ut1)))
        point = CivilPoint(ut1)
        moment = point.as_calendar()
        # Do not silently cross into a civil era whose affine clock policy
        # did not accept this TT point.
        if moment.date_parts[0] >= 1960:
            raise HistoricalUTCAdjustment(
                "TT point has no consistent label across the start of UTC"
            )
        roundtrip_tt = ephemeris_time(moment).jd_tt
        if roundtrip_tt is None or abs(roundtrip_tt - julian_day_tt) * 86400 > 0.0002:
            raise HistoricalUTCAdjustment(
                "Modeled pre-UTC inversion did not preserve TT"
            )
        return point


def utc_calendar_from_tt(
    julian_day_tt: float | TTInstant,
    *,
    exact_epoch: bool | None = None,
) -> UTCCalendar:
    """Format the shared inverse point, preserving scalar nominal aliases."""
    return utc_point_from_tt(julian_day_tt, exact_epoch=exact_epoch).as_calendar()


def datetime_from_tt(
    julian_day_tt: float | TTInstant, *, exact_epoch: bool | None = None
) -> datetime:
    """Use the shared clock inversion, requiring a Python-representable UTC label."""
    calendar = utc_calendar_from_tt(julian_day_tt, exact_epoch=exact_epoch)
    moment = calendar.as_datetime()
    if moment is None:
        raise ValueError("UTC calendar label is outside Python datetime's year range")
    return moment


def _utc_tt_without_rotation(moment: datetime | UTCCalendar) -> float:
    """Validate a UTC label through atomic offsets, without querying UT1.

    UTC display of a TT-only event remains available after a selected C04
    series ends. This is not a modeled fallback for an unavailable UT1.
    """
    resolved = utc_clock(moment).jd_tt
    if resolved is None:
        raise ValueError("No atomic UTC offset for this historical label")
    return resolved


SECONDARY_PROGRESSION_YEAR_KEY = Fraction(36524219, 100000)

TertiaryMonthBasis = Literal["tropical_month", "sidereal_month", "synodic_month"]
TertiaryHouseMethod = Literal["quotidian_at_progressed_utc", "naibod_in_ra"]

TERTIARY_MONTH_KEYS: dict[TertiaryMonthBasis, Fraction] = {
    "tropical_month": Fraction(27321582, 1000000),
    "sidereal_month": Fraction(27321661, 1000000),
    "synodic_month": Fraction(29530588853, 1000000000),
}

TERTIARY_MONTH_BASIS_LABELS: dict[TertiaryMonthBasis, str] = {
    "tropical_month": "fixed_27_321582_nominal_days",
    "sidereal_month": "fixed_27_321661_nominal_days",
    "synodic_month": "fixed_29_530588853_nominal_days",
}


class ProgressionClockOptions(TypedDict):
    method: str
    year_basis: str
    year_key_numerator: int
    year_key_denominator: int
    time_basis: str
    timestamp_rounding: str


class TertiaryProgressionClockOptions(TypedDict):
    method: str
    month_basis: str
    month_key_numerator: int
    month_key_denominator: int
    time_basis: str
    timestamp_rounding: str


def secondary_progression_clock_options() -> ProgressionClockOptions:
    return {
        "method": "direct_secondary_progression",
        "year_basis": "fixed_365_24219_nominal_days",
        "year_key_numerator": SECONDARY_PROGRESSION_YEAR_KEY.numerator,
        "year_key_denominator": SECONDARY_PROGRESSION_YEAR_KEY.denominator,
        "time_basis": "UTC_nominal_elapsed_days",
        "timestamp_rounding": "nearest_microsecond_ties_to_even_from_birth",
    }


def tertiary_progression_clock_options(
    month_basis: TertiaryMonthBasis = "tropical_month",
) -> TertiaryProgressionClockOptions:
    key = TERTIARY_MONTH_KEYS[month_basis]
    return {
        "method": "direct_tertiary_progression",
        "month_basis": TERTIARY_MONTH_BASIS_LABELS[month_basis],
        "month_key_numerator": key.numerator,
        "month_key_denominator": key.denominator,
        "time_basis": "UTC_nominal_elapsed_days",
        "timestamp_rounding": "nearest_microsecond_ties_to_even_from_birth",
    }
