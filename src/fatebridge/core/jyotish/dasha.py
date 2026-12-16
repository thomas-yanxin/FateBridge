"""Jyotish Dasha systems: Vimshottari (incl. 365.25 Julian year), Yogini, Ashtottari, Chara Dasha."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from fractions import Fraction
from typing import Any, TypedDict

from fatebridge.core.astro.astrology_tables import SIGNS
from fatebridge.core.astro.reference import NAKSHATRAS
from fatebridge.core.jyotish.vargas import (
    EXALTATION,
    LABELS,
    RASI_LORDS,
    longitude_ratio,
)
from fatebridge.core.time_window import overlaps_window, parse_window_bound
from fatebridge.utils.civil_time import UTCCalendar, utc_calendar

ORDER = ("ketu", "venus", "sun", "moon", "mars", "rahu", "jupiter", "saturn", "mercury")
YEARS = dict(zip(ORDER, (7, 20, 6, 10, 7, 18, 16, 19, 17)))
YEAR_MICROSECONDS = {
    "julian_365_25": 31_557_600_000_000,
    "sidereal_365_25636": 31_558_149_504_000,
    "tropical_365_2425": 31_556_952_000_000,
    "savana_360": 31_104_000_000_000,
}
YEAR_DAYS = {
    "julian_365_25": 365.25,
    "sidereal_365_25636": 365.25636,
    "tropical_365_2425": 365.2425,
    "savana_360": 360.0,
}
LEVELS = (
    ("mahadasha", "MD"),
    ("antardasha", "AD"),
    ("pratyantardasha", "PD"),
    ("sookshma", "SD"),
    ("prana", "PAD"),
    ("deha", "DAD"),
)
RULE = "jyotish.vimshottari_recursive_rao2000.v1"
QUANTIZATION_RULE = "jyotish.vimshottari_birth_epoch_quantization.v1"
QUANTIZATION_METHOD = "fatebridge_birth_epoch_rational_microseconds_v1"
QUANTIZATION_SOURCE = {
    "id": "fatebridge_vimshottari_quantization_v1",
    "title": "FateBridge common-birth-epoch rational boundary quantization",
    "source_kind": "implementation_policy",
    "version": "1",
    "scope": "Exact rational boundary quantization per nominal UTC birth epoch.",
}

YOGINI_ORDER = (
    ("Mangala", "moon", 1),
    ("Pingala", "sun", 2),
    ("Dhanya", "jupiter", 3),
    ("Bhramari", "mars", 4),
    ("Bhadrika", "mercury", 5),
    ("Ulka", "saturn", 6),
    ("Siddha", "venus", 7),
    ("Sankata", "rahu", 8),
)

ASHTOTTARI_ORDER = (
    ("sun", 6),
    ("moon", 15),
    ("mars", 8),
    ("mercury", 17),
    ("saturn", 10),
    ("jupiter", 19),
    ("rahu", 12),
    ("venus", 21),
)


class NakshatraPlacement(TypedDict):
    index: int
    name: str
    lord: str
    pada: int
    fraction_elapsed: float


def nakshatra(longitude: float | Fraction) -> NakshatraPlacement:
    numerator, denominator = longitude_ratio(longitude)
    index, remainder = divmod(numerator * 3, denominator * 40)
    fraction = min(remainder / (denominator * 40), math.nextafter(1.0, 0.0))
    return {
        "index": index + 1,
        "name": NAKSHATRAS[index],
        "lord": ORDER[index % 9],
        "pada": remainder * 4 // (denominator * 40) + 1,
        "fraction_elapsed": fraction,
    }


def active_levels(
    major_lord: str,
    major_start: datetime | UTCCalendar,
    analysis: datetime,
    *,
    year_basis: str,
    depth: int,
    _reference_epoch: datetime | UTCCalendar | None = None,
    _major_start_offset_us: Fraction | None = None,
) -> dict[str, Any]:
    """Return the active ancestry and nine siblings at each requested level (depth 2..6)."""
    if type(depth) is not int or not 2 <= depth <= len(LEVELS):
        raise ValueError("Vimshottari depth must be an integer 2..6")
    if major_lord not in YEARS or year_basis not in YEAR_MICROSECONDS:
        raise ValueError("Unknown Vimshottari lord or year basis")
    if analysis.utcoffset() is None or (
        isinstance(major_start, datetime) and major_start.utcoffset() is None
    ):
        raise ValueError("Vimshottari period and target clocks must carry a timezone")
    if (_reference_epoch is None) != (_major_start_offset_us is None):
        raise ValueError("A common epoch requires its exact major-period offset")
    supplied_start = (
        utc_calendar(major_start) if isinstance(major_start, datetime) else major_start
    )
    epoch_input = supplied_start if _reference_epoch is None else _reference_epoch
    epoch = (
        utc_calendar(epoch_input) if isinstance(epoch_input, datetime) else epoch_input
    )
    offset = Fraction(0) if _major_start_offset_us is None else _major_start_offset_us
    target = utc_calendar(analysis)
    unit = YEAR_MICROSECONDS[year_basis]
    duration = Fraction(YEARS[major_lord] * unit)

    def edge(us_offset: Fraction) -> UTCCalendar:
        return epoch.shifted(timedelta(microseconds=round(us_offset)))

    current: list[dict[str, Any]] = []
    siblings: list[dict[str, Any]] = []
    chain: list[str] = []
    for level_idx, (level_name, code) in enumerate(LEVELS[:depth], start=1):
        rows: list[dict[str, Any]] = []
        active_row: dict[str, Any] | None = None
        active_start: Fraction | None = None
        active_end: Fraction | None = None
        cursor = Fraction(0)
        start_idx = ORDER.index(chain[-1] if chain else major_lord)
        for step in range(9):
            lord = ORDER[(start_idx + step) % 9] if chain else major_lord
            if not chain and step > 0:
                break
            start = offset if not chain else offset + duration * cursor / 120
            if chain:
                cursor += YEARS[lord]
            end = (
                offset + duration
                if not chain or step == 8
                else offset + duration * cursor / 120
            )
            start_cal, end_cal = edge(start), edge(end)
            row: dict[str, Any] = {
                "level": level_idx,
                "name": level_name,
                "abbreviation": code,
                "lord": lord,
                "major_lord": major_lord,
                "lord_chain": [*chain, lord],
                "start": start_cal.isoformat(),
                "end": end_cal.isoformat(),
                "duration_years": float((end - start) / unit),
            }
            if chain:
                rows.append(row)
            if start_cal <= target < end_cal:
                active_row, active_start, active_end = row, start, end
        if active_row is None or active_start is None or active_end is None:
            raise ValueError(
                "Vimshottari target falls outside the active parent interval"
            )
        if chain:
            siblings.append(
                {"level": level_idx, "parent_lord_chain": list(chain), "periods": rows}
            )
        current.append(active_row)
        chain = active_row["lord_chain"]
        offset, duration = active_start, active_end - active_start

    return {
        "method_id": (
            "rao2000_recursive_vimshottari_global_epoch_v2"
            if _reference_epoch is not None
            else "rao2000_recursive_vimshottari_exact_fractions_v1"
        ),
        "depth": depth,
        "current_levels": current,
        "siblings_by_level": siblings,
        "year_basis": year_basis,
    }


def _compute_pratyantardashas(
    *,
    major_lord: str,
    sub_lord: str,
    sub_start_offset: Fraction,
    sub_end_offset: Fraction,
    sub_end_cal: UTCCalendar,
    years: int,
    year_us: int,
    edge: Callable[[Fraction], UTCCalendar],
) -> list[dict[str, Any]]:
    sub_duration = sub_end_offset - sub_start_offset
    sub_start_idx = ORDER.index(sub_lord)
    sub_years = YEARS[sub_lord]
    pds: list[dict[str, Any]] = []
    pd_cursor = 0
    for pd_step in range(9):
        pd_lord = ORDER[(sub_start_idx + pd_step) % 9]
        pd_start_offset = sub_start_offset + sub_duration * pd_cursor / 120
        pd_cursor += YEARS[pd_lord]
        pd_end_offset = (
            sub_end_offset
            if pd_step == 8
            else sub_start_offset + sub_duration * pd_cursor / 120
        )
        pd_start = edge(pd_start_offset)
        pd_end = sub_end_cal if pd_step == 8 else edge(pd_end_offset)
        pds.append(
            {
                "lord": pd_lord,
                "major_lord": major_lord,
                "antardasha_lord": sub_lord,
                "start": pd_start.isoformat(),
                "end": pd_end.isoformat(),
                "duration_years": years * sub_years * YEARS[pd_lord] / 14400.0,
            }
        )
    return pds


def vimshottari(
    birth_utc: datetime | UTCCalendar,
    moon_longitude: float,
    analysis: datetime,
    *,
    year_basis: str = "julian_365_25",
    dasha_depth: int = 2,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    """Compute Vimshottari Mahadasha-Deha Dasha tree with exact fractional boundaries."""
    if type(dasha_depth) is not int or not 2 <= dasha_depth <= 6:
        raise ValueError("Vimshottari 层数须为 2 至 6 的整数。")
    if year_basis not in YEAR_DAYS:
        raise ValueError("不支持的 Vimshottari 年长口径。")
    if analysis.utcoffset() is None or (
        isinstance(birth_utc, datetime) and birth_utc.utcoffset() is None
    ):
        raise ValueError("达沙的出生与分析时刻必须带时区。")
    origin = utc_calendar(birth_utc) if isinstance(birth_utc, datetime) else birth_utc
    target = utc_calendar(analysis)
    if target < origin:
        raise ValueError("分析时刻不能早于出生时刻。")
    seed = nakshatra(moon_longitude)
    first = ORDER.index(seed["lord"])
    year_us = YEAR_MICROSECONDS[year_basis]
    numerator, denominator = longitude_ratio(moon_longitude)
    _, remainder = divmod(numerator * 3, denominator * 40)
    elapsed_fraction = Fraction(remainder, denominator * 40)
    first_years = YEARS[seed["lord"]]
    elapsed_years_exact = elapsed_fraction * first_years
    first_offset = -elapsed_years_exact * year_us

    def edge(offset: Fraction) -> UTCCalendar:
        return origin.shifted(timedelta(microseconds=round(offset)))

    start = edge(first_offset)
    cycle_duration = timedelta(microseconds=120 * year_us)
    target_cycle_index = target.elapsed_since(start) // cycle_duration
    is_windowed = window_start is not None or window_end is not None

    if is_windowed:
        ws_cal = (
            utc_calendar(parse_window_bound(window_start, is_end=False))
            if window_start is not None
            else None
        )
        we_cal = (
            utc_calendar(parse_window_bound(window_end, is_end=True))
            if window_end is not None
            else None
        )
        if ws_cal is not None and we_cal is not None and ws_cal > we_cal:
            window_cycles: list[int] = []
        else:
            min_cycle = (
                max(0, ws_cal.elapsed_since(start) // cycle_duration)
                if ws_cal is not None
                else 0
            )
            max_cycle = (
                max(-1, we_cal.elapsed_since(start) // cycle_duration)
                if we_cal is not None
                else max(min_cycle, target_cycle_index)
            )
            window_cycles = (
                list(range(min_cycle, max_cycle + 1)) if max_cycle >= min_cycle else []
            )
    else:
        window_cycles = [target_cycle_index]

    window_cycle_set = set(window_cycles)
    eval_cycles = sorted({target_cycle_index, *window_cycles})

    timeline: list[dict[str, Any]] = []
    current_major = current_sub = None
    current_major_offset = None
    for c_idx in eval_cycles:
        cycle_offset = first_offset + c_idx * 120 * year_us
        in_window_cycles = c_idx in window_cycle_set
        is_target_cycle = c_idx == target_cycle_index
        cumulative = 0
        for step in range(9):
            lord = ORDER[(first + step) % 9]
            years = YEARS[lord]
            major_offset = cycle_offset + cumulative * year_us
            major_start = edge(major_offset)
            major_end = edge(major_offset + years * year_us)
            major: dict[str, Any] = {
                "lord": lord,
                "start": major_start.isoformat(),
                "end": major_end.isoformat(),
                "duration_years": years,
            }
            major_overlaps = (
                overlaps_window(
                    major["start"],
                    major["end"],
                    window_start,
                    window_end,
                    end_exclusive=True,
                )
                if (is_windowed and in_window_cycles)
                else in_window_cycles
            )
            subs: list[dict[str, Any]] = []
            sub_total = 0
            for substep in range(9):
                sublord = ORDER[(first + step + substep) % 9]
                sub_start_offset = major_offset + Fraction(
                    years * sub_total * year_us, 120
                )
                sub_start = edge(sub_start_offset)
                sub_total += YEARS[sublord]
                sub_end_offset = (
                    major_offset + years * year_us
                    if substep == 8
                    else major_offset + Fraction(years * sub_total * year_us, 120)
                )
                sub_end = major_end if substep == 8 else edge(sub_end_offset)
                sub: dict[str, Any] = {
                    "lord": sublord,
                    "major_lord": lord,
                    "start": sub_start.isoformat(),
                    "end": sub_end.isoformat(),
                    "duration_years": years * YEARS[sublord] / 120.0,
                }
                is_active_sub = is_target_cycle and sub_start <= target < sub_end
                if is_active_sub:
                    current_sub = dict(sub)
                if not in_window_cycles:
                    continue
                if is_windowed:
                    if major_overlaps and overlaps_window(
                        sub["start"],
                        sub["end"],
                        window_start,
                        window_end,
                        end_exclusive=True,
                    ):
                        if dasha_depth >= 3:
                            pds = _compute_pratyantardashas(
                                major_lord=lord,
                                sub_lord=sublord,
                                sub_start_offset=sub_start_offset,
                                sub_end_offset=sub_end_offset,
                                sub_end_cal=sub_end,
                                years=years,
                                year_us=year_us,
                                edge=edge,
                            )
                            sub["pratyantardashas"] = [
                                pd
                                for pd in pds
                                if overlaps_window(
                                    pd["start"],
                                    pd["end"],
                                    window_start,
                                    window_end,
                                    end_exclusive=True,
                                )
                            ]
                        subs.append(sub)
                else:
                    if dasha_depth >= 3 and is_active_sub:
                        sub["pratyantardashas"] = _compute_pratyantardashas(
                            major_lord=lord,
                            sub_lord=sublord,
                            sub_start_offset=sub_start_offset,
                            sub_end_offset=sub_end_offset,
                            sub_end_cal=sub_end,
                            years=years,
                            year_us=year_us,
                            edge=edge,
                        )
                    subs.append(sub)
            if is_target_cycle and major_start <= target < major_end:
                current_major = dict(major)
                current_major_offset = major_offset
            if major_overlaps:
                timeline.append({**major, "antardashas": subs})
            cumulative += years
    if current_major is None or current_sub is None or current_major_offset is None:
        raise ValueError("达沙日期边界超出可计算范围。")
    scope_cycles = window_cycles if window_cycles else [target_cycle_index]
    scope_start = start.shifted(scope_cycles[0] * cycle_duration)
    scope_end = start.shifted((scope_cycles[-1] + 1) * cycle_duration)
    birth_end = edge(first_offset + first_years * year_us)
    elapsed_us = round(elapsed_years_exact * year_us)
    result: dict[str, Any] = {
        "method_id": "moon_nakshatra_vimshottari_v1",
        "year_basis": year_basis,
        "year_days": YEAR_DAYS[year_basis],
        "analysis_datetime": analysis.isoformat(),
        "seed": {**seed, "moon_longitude": moon_longitude},
        "birth_balance": {
            "lord": seed["lord"],
            "elapsed_years": float(elapsed_years_exact),
            "remaining_years": float((1 - elapsed_fraction) * first_years),
            "elapsed_microseconds": elapsed_us,
            "remaining_microseconds": first_years * year_us - elapsed_us,
            "major_start": start.isoformat(),
            "major_end": birth_end.isoformat(),
        },
        "current_major": current_major,
        "current_sub": current_sub,
        "timeline": timeline,
        "timeline_scope": {
            "cycle_index": scope_cycles[0],
            "start": scope_start.isoformat(),
            "end": scope_end.isoformat(),
            "cycle_years": 120 * len(scope_cycles),
        },
        "rule_ids": [
            "jyotish.nakshatra.v1",
            "jyotish.vimshottari.v1",
            QUANTIZATION_RULE,
        ],
    }
    if window_start is not None:
        result["window_start"] = window_start
    if window_end is not None:
        result["window_end"] = window_end
    if dasha_depth > 2:
        subdivisions = active_levels(
            str(current_major["lord"]),
            edge(current_major_offset),
            analysis,
            year_basis=year_basis,
            depth=dasha_depth,
            _reference_epoch=origin,
            _major_start_offset_us=current_major_offset,
        )
        result["subdivisions"] = subdivisions
        result["rule_ids"].append(RULE)
    return result


def yogini_dasha(
    birth_utc: datetime | UTCCalendar,
    moon_longitude: float,
    analysis: datetime,
    *,
    year_basis: str = "julian_365_25",
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    """Compute the 36-year Yogini Dasha cycle (BPHS 46) from Moon nakshatra."""
    origin = utc_calendar(birth_utc) if isinstance(birth_utc, datetime) else birth_utc
    target = utc_calendar(analysis)
    seed = nakshatra(moon_longitude)
    first_idx = (seed["index"] + 3 - 1) % 8
    year_us = YEAR_MICROSECONDS[year_basis]
    elapsed_frac = Fraction(seed["fraction_elapsed"])
    first_years = YOGINI_ORDER[first_idx][2]
    first_offset = -elapsed_frac * first_years * year_us
    start = origin.shifted(timedelta(microseconds=round(first_offset)))
    cycle_dur = timedelta(microseconds=36 * year_us)
    target_cycle_index = max(0, target.elapsed_since(start) // cycle_dur)
    is_windowed = window_start is not None or window_end is not None
    if is_windowed:
        ws_cal = (
            utc_calendar(parse_window_bound(window_start, is_end=False))
            if window_start is not None
            else None
        )
        we_cal = (
            utc_calendar(parse_window_bound(window_end, is_end=True))
            if window_end is not None
            else None
        )
        if ws_cal is not None and we_cal is not None and ws_cal > we_cal:
            window_cycles: list[int] = []
        else:
            min_cycle = (
                max(0, ws_cal.elapsed_since(start) // cycle_dur)
                if ws_cal is not None
                else 0
            )
            max_cycle = (
                max(-1, we_cal.elapsed_since(start) // cycle_dur)
                if we_cal is not None
                else max(min_cycle, target_cycle_index)
            )
            window_cycles = (
                list(range(min_cycle, max_cycle + 1)) if max_cycle >= min_cycle else []
            )
    else:
        window_cycles = [target_cycle_index]

    window_cycle_set = set(window_cycles)
    eval_cycles = sorted({target_cycle_index, *window_cycles})

    timeline: list[dict[str, Any]] = []
    current_major = current_sub = None
    for c_idx in eval_cycles:
        active_offset = first_offset + c_idx * 36 * year_us
        in_window_cycles = c_idx in window_cycle_set
        is_target_cycle = c_idx == target_cycle_index
        cum = 0
        for step in range(8):
            name, lord, yrs = YOGINI_ORDER[(first_idx + step) % 8]
            m_start = origin.shifted(
                timedelta(microseconds=round(active_offset + cum * year_us))
            )
            m_end = origin.shifted(
                timedelta(microseconds=round(active_offset + (cum + yrs) * year_us))
            )
            subs: list[dict[str, Any]] = []
            sub_cum = 0
            for sstep in range(8):
                sname, slord, syrs = YOGINI_ORDER[(first_idx + step + sstep) % 8]
                s_start = origin.shifted(
                    timedelta(
                        microseconds=round(
                            active_offset
                            + cum * year_us
                            + Fraction(yrs * sub_cum * year_us, 36)
                        )
                    )
                )
                sub_cum += syrs
                s_end = (
                    m_end
                    if sstep == 7
                    else origin.shifted(
                        timedelta(
                            microseconds=round(
                                active_offset
                                + cum * year_us
                                + Fraction(yrs * sub_cum * year_us, 36)
                            )
                        )
                    )
                )
                sub: dict[str, Any] = {
                    "yogini": sname,
                    "lord": slord,
                    "start": s_start.isoformat(),
                    "end": s_end.isoformat(),
                }
                subs.append(sub)
                if is_target_cycle and s_start <= target < s_end:
                    current_sub = dict(sub)
            row: dict[str, Any] = {
                "yogini": name,
                "lord": lord,
                "duration_years": yrs,
                "start": m_start.isoformat(),
                "end": m_end.isoformat(),
                "antardashas": subs,
            }
            if is_target_cycle and m_start <= target < m_end:
                current_major = {
                    "yogini": name,
                    "lord": lord,
                    "duration_years": yrs,
                    "start": m_start.isoformat(),
                    "end": m_end.isoformat(),
                }
            if in_window_cycles:
                timeline.append(row)
            cum += yrs
    if is_windowed:
        filtered_timeline: list[dict[str, Any]] = []
        for row in timeline:
            if not overlaps_window(
                row["start"], row["end"], window_start, window_end, end_exclusive=True
            ):
                continue
            filtered_subs = [
                ad
                for ad in row["antardashas"]
                if overlaps_window(
                    ad["start"], ad["end"], window_start, window_end, end_exclusive=True
                )
            ]
            filtered_timeline.append({**row, "antardashas": filtered_subs})
        timeline = filtered_timeline
    out: dict[str, Any] = {
        "method_id": "bphs_yogini_dasha_36y",
        "cycle_years": 36,
        "seed_nakshatra": seed["name"],
        "current_major": current_major,
        "current_sub": current_sub,
        "timeline": timeline,
    }
    if window_start is not None:
        out["window_start"] = window_start
    if window_end is not None:
        out["window_end"] = window_end
    return out


def ashtottari_dasha(
    birth_utc: datetime | UTCCalendar,
    moon_longitude: float,
    analysis: datetime,
    *,
    year_basis: str = "julian_365_25",
    window_start: str | None = None,
    window_end: str | None = None,
    longitudes: Mapping[str, float] | None = None,
    ascendant: float | None = None,
) -> dict[str, Any]:
    """Compute the 108-year Ashtottari Dasha seeded from Ardra (27-nakshatra mapping dropping Abhijit)."""
    origin = utc_calendar(birth_utc) if isinstance(birth_utc, datetime) else birth_utc
    target = utc_calendar(analysis)
    seed = nakshatra(moon_longitude)
    # Canonical 27-nakshatra grouping starting Ardra (6), dropping Abhijit from Saturn:
    # Sun=4, Moon=3, Mars=4, Mercury=3, Saturn=3, Jupiter=3, Rahu=4, Venus=3 (total=27)
    n_idx = (seed["index"] - 6) % 27  # Ardra=0
    if n_idx < 4:
        first_idx, span, offset_n = 0, 4, n_idx  # Sun: Ardra..Ashlesha
    elif n_idx < 7:
        first_idx, span, offset_n = 1, 3, n_idx - 4  # Moon: Magha..Uttara Phalguni
    elif n_idx < 11:
        first_idx, span, offset_n = 2, 4, n_idx - 7  # Mars: Hasta..Vishakha
    elif n_idx < 14:
        first_idx, span, offset_n = 3, 3, n_idx - 11  # Mercury: Anuradha..Mula
    elif n_idx < 17:
        first_idx, span, offset_n = (
            4,
            3,
            n_idx - 14,
        )  # Saturn: P.Ashadha, U.Ashadha, Shravana
    elif n_idx < 20:
        first_idx, span, offset_n = 5, 3, n_idx - 17  # Jupiter: Dhanishta..P.Bhadrapada
    elif n_idx < 24:
        first_idx, span, offset_n = 6, 4, n_idx - 20  # Rahu: U.Bhadrapada..Bharani
    else:
        first_idx, span, offset_n = 7, 3, n_idx - 24  # Venus: Krittika..Mrigashira

    applicable: bool | None = None
    applicability_basis = "not_evaluated_without_chart"
    applicability_evidence: dict[str, Any] | None = None
    if longitudes is not None and ascendant is not None and "rahu" in longitudes:
        asc_sign = int(ascendant // 30)
        lagna_lord = RASI_LORDS[asc_sign]
        if lagna_lord in longitudes:
            lagna_lord_sign = int(longitudes[lagna_lord] // 30)
            rahu_sign = int(longitudes["rahu"] // 30)
            rahu_in_lagna = rahu_sign == asc_sign
            house_from_lagna_lord = (rahu_sign - lagna_lord_sign) % 12 + 1
            applicable = (not rahu_in_lagna) and (
                house_from_lagna_lord in {1, 4, 5, 7, 9, 10}
            )
            applicability_basis = "bphs_rahu_kendra_trikona_from_lagna_lord_not_lagna"
            applicability_evidence = {
                "lagna_lord": lagna_lord,
                "rahu_in_lagna": rahu_in_lagna,
                "house_from_lagna_lord": house_from_lagna_lord,
            }

    year_us = YEAR_MICROSECONDS[year_basis]
    elapsed_frac = Fraction(offset_n + Fraction(seed["fraction_elapsed"]), span)
    first_years = ASHTOTTARI_ORDER[first_idx][1]
    first_offset = -elapsed_frac * first_years * year_us
    start = origin.shifted(timedelta(microseconds=round(first_offset)))
    cycle_dur = timedelta(microseconds=108 * year_us)
    target_cycle_index = max(0, target.elapsed_since(start) // cycle_dur)
    is_windowed = window_start is not None or window_end is not None
    if is_windowed:
        ws_cal = (
            utc_calendar(parse_window_bound(window_start, is_end=False))
            if window_start is not None
            else None
        )
        we_cal = (
            utc_calendar(parse_window_bound(window_end, is_end=True))
            if window_end is not None
            else None
        )
        if ws_cal is not None and we_cal is not None and ws_cal > we_cal:
            window_cycles_a: list[int] = []
        else:
            min_cycle = (
                max(0, ws_cal.elapsed_since(start) // cycle_dur)
                if ws_cal is not None
                else 0
            )
            max_cycle = (
                max(-1, we_cal.elapsed_since(start) // cycle_dur)
                if we_cal is not None
                else max(min_cycle, target_cycle_index)
            )
            window_cycles_a = (
                list(range(min_cycle, max_cycle + 1)) if max_cycle >= min_cycle else []
            )
    else:
        window_cycles_a = [target_cycle_index]

    window_cycle_set_a = set(window_cycles_a)
    eval_cycles_a = sorted({target_cycle_index, *window_cycles_a})

    timeline: list[dict[str, Any]] = []
    current_major = None
    for c_idx in eval_cycles_a:
        active_offset = first_offset + c_idx * 108 * year_us
        in_window_cycles = c_idx in window_cycle_set_a
        is_target_cycle = c_idx == target_cycle_index
        cum = 0
        for step in range(8):
            lord, yrs = ASHTOTTARI_ORDER[(first_idx + step) % 8]
            m_start = origin.shifted(
                timedelta(microseconds=round(active_offset + cum * year_us))
            )
            m_end = origin.shifted(
                timedelta(microseconds=round(active_offset + (cum + yrs) * year_us))
            )
            row: dict[str, Any] = {
                "lord": lord,
                "duration_years": yrs,
                "start": m_start.isoformat(),
                "end": m_end.isoformat(),
            }
            if is_target_cycle and m_start <= target < m_end:
                current_major = row
            if in_window_cycles:
                timeline.append(row)
            cum += yrs
    if is_windowed:
        timeline = [
            row
            for row in timeline
            if overlaps_window(
                row["start"], row["end"], window_start, window_end, end_exclusive=True
            )
        ]
    out: dict[str, Any] = {
        "method_id": "parashari_ashtottari_dasha_108y",
        "cycle_years": 108,
        "seed_nakshatra": seed["name"],
        "applicable": applicable,
        "applicability_basis": applicability_basis,
        "current_major": current_major,
        "timeline": timeline,
    }
    if applicability_evidence is not None:
        out["applicability_evidence"] = applicability_evidence
    if window_start is not None:
        out["window_start"] = window_start
    if window_end is not None:
        out["window_end"] = window_end
    return out


def chara_dasha(
    birth_utc: datetime | UTCCalendar,
    longitudes: dict[str, float],
    ascendant: float,
    analysis: datetime,
    *,
    year_basis: str = "julian_365_25",
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    """Compute pure K.N. Rao Jaimini Chara Dasha across all 12 signs with dual-lord Scorpio/Aquarius resolution."""
    origin = utc_calendar(birth_utc) if isinstance(birth_utc, datetime) else birth_utc
    target = utc_calendar(analysis)
    signs = {
        p: int(longitudes[p] // 30)
        for p in (
            "sun",
            "moon",
            "mars",
            "mercury",
            "jupiter",
            "venus",
            "saturn",
            "rahu",
            "ketu",
        )
    }
    asc_sign = int(ascendant // 30)
    # 9th from Lagna determines Savya (+1) or Apasavya (-1): odd-footed -> forward, even-footed -> reverse
    ninth_sign = (asc_sign + 8) % 12
    savya_from_lagna = ninth_sign in {0, 1, 2, 6, 7, 8}
    step_dir = 1 if savya_from_lagna else -1
    sign_order = [(asc_sign + step_dir * i) % 12 for i in range(12)]

    # K.N. Rao dual lords: Scorpio (7): Mars/Ketu; Aquarius (10): Saturn/Rahu
    # 1. If one is in own sign and other elsewhere -> pick the one outside.
    # 2. Pick lord conjoined with more planets.
    # 3. Tie-break: higher degree in sign.
    def _effective_lord_sign(s_idx: int) -> tuple[str, int]:
        if s_idx == 7:
            cands = ("mars", "ketu")
        elif s_idx == 10:
            cands = ("saturn", "rahu")
        else:
            lord = RASI_LORDS[s_idx]
            return lord, signs[lord]
        in_own = [c for c in cands if signs[c] == s_idx]
        if len(in_own) == 1:
            picked = next(c for c in cands if c != in_own[0])
            return picked, signs[picked]
        picked = max(
            cands,
            key=lambda c: (
                sum(1 for p, ps in signs.items() if ps == signs[c] and p != c),
                float(longitudes[c]) % 30.0,
            ),
        )
        return picked, signs[picked]

    year_us = YEAR_MICROSECONDS[year_basis]
    sign_durations: list[tuple[int, str, int]] = []
    cycle_years = 0
    for s_idx in sign_order:
        lord, lord_sign = _effective_lord_sign(s_idx)
        forward = s_idx in {0, 1, 2, 6, 7, 8}
        raw_dist = (lord_sign - s_idx) % 12 if forward else (s_idx - lord_sign) % 12
        yrs = 12 if raw_dist == 0 else raw_dist
        sign_durations.append((s_idx, lord, yrs))
        cycle_years += yrs

    cycle_dur = timedelta(microseconds=cycle_years * year_us)
    target_cycle_index = max(0, target.elapsed_since(origin) // cycle_dur)
    is_windowed = window_start is not None or window_end is not None
    if is_windowed:
        ws_cal = (
            utc_calendar(parse_window_bound(window_start, is_end=False))
            if window_start is not None
            else None
        )
        we_cal = (
            utc_calendar(parse_window_bound(window_end, is_end=True))
            if window_end is not None
            else None
        )
        if ws_cal is not None and we_cal is not None and ws_cal > we_cal:
            window_cycles_c: list[int] = []
        else:
            min_cycle = (
                max(0, ws_cal.elapsed_since(origin) // cycle_dur)
                if ws_cal is not None
                else 0
            )
            max_cycle = (
                max(-1, we_cal.elapsed_since(origin) // cycle_dur)
                if we_cal is not None
                else max(min_cycle, target_cycle_index)
            )
            window_cycles_c = (
                list(range(min_cycle, max_cycle + 1)) if max_cycle >= min_cycle else []
            )
    else:
        window_cycles_c = [target_cycle_index]

    window_cycle_set_c = set(window_cycles_c)
    eval_cycles_c = sorted({target_cycle_index, *window_cycles_c})

    periods: list[dict[str, Any]] = []
    current_major = None
    for c_idx in eval_cycles_c:
        cum_years = c_idx * cycle_years
        in_window_cycles = c_idx in window_cycle_set_c
        is_target_cycle = c_idx == target_cycle_index
        for s_idx, lord, yrs in sign_durations:
            m_start = origin.shifted(timedelta(microseconds=cum_years * year_us))
            m_end = origin.shifted(timedelta(microseconds=(cum_years + yrs) * year_us))
            row: dict[str, Any] = {
                "sign": SIGNS[s_idx],
                "sign_index": s_idx,
                "lord": lord,
                "duration_years": yrs,
                "start": m_start.isoformat(),
                "end": m_end.isoformat(),
            }
            if is_target_cycle and m_start <= target < m_end:
                current_major = row
            if in_window_cycles:
                periods.append(row)
            cum_years += yrs

    if is_windowed:
        periods = [
            row
            for row in periods
            if overlaps_window(
                row["start"], row["end"], window_start, window_end, end_exclusive=True
            )
        ]
    out: dict[str, Any] = {
        "method_id": "jaimini_chara_dasha_knrao",
        "direction": "forward" if savya_from_lagna else "reverse",
        "current_major": current_major,
        "timeline": periods,
    }
    if window_start is not None:
        out["window_start"] = window_start
    if window_end is not None:
        out["window_end"] = window_end
    return out


class DashaGrid:
    """Summarize nakshatra/dasha stability over an explicit birth-time uncertainty interval."""

    def __init__(
        self,
        analysis: datetime,
        year_basis: str,
        divisions: list[int] | None,
        depth: int,
        uncertainty_minutes: float | None = None,
    ) -> None:
        self.analysis = analysis
        self.year_basis = year_basis
        self.divisions = divisions
        self.depth = depth
        self.uncertainty_minutes = uncertainty_minutes
        self.samples: list[dict[str, Any]] = []

    def observe_moon(self, offset_seconds: float, moon_lon: float) -> None:
        n = nakshatra(moon_lon)
        self.samples.append(
            {
                "offset_seconds": offset_seconds,
                "nakshatra": n["name"],
                "pada": n["pada"],
                "lord": n["lord"],
            }
        )

    def result(self) -> dict[str, Any]:
        unique_naks = sorted({s["nakshatra"] for s in self.samples})
        unique_lords = sorted({s["lord"] for s in self.samples})
        pada_counts: dict[tuple[str, int, str], int] = {}
        for s in self.samples:
            key = (s["nakshatra"], s["pada"], s["lord"])
            pada_counts[key] = pada_counts.get(key, 0) + 1
        out: dict[str, Any] = {
            "status": "assessed" if self.samples else "not_assessed",
            "nakshatra_options": unique_naks,
            "lord_options": unique_lords,
            "pada_options": [
                {
                    "nakshatra": nk,
                    "pada": pd,
                    "lord": ld,
                    "sample_count": cnt,
                }
                for (nk, pd, ld), cnt in pada_counts.items()
            ],
            "sample_count": len(self.samples),
        }
        if self.uncertainty_minutes is not None:
            out["uncertainty_minutes"] = self.uncertainty_minutes
        return out
