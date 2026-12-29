"""Cross-Tradition Timeline Alignment service orchestration."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from typing import Literal, cast

from dateutil.tz import resolve_imaginary
from pydantic import JsonValue

from fatebridge.core.almanac import (
    LUNAR_SUPPORTED_SOLAR_END,
    LUNAR_SUPPORTED_SOLAR_START,
)
from fatebridge.core.astro.birth import build_astro_birth_info
from fatebridge.core.contracts.timeline_alignment import TimelineTradition
from fatebridge.core.lunar_converter import lunar_to_solar
from fatebridge.core.predictive._common import build_natal_subject
from fatebridge.core.time_window import overlaps_window, parse_window_bound
from fatebridge.services._eastern_window import (
    apply_candidate_clock,
    eastern_window_utc_spans,
    resolve_eastern_birth_time_window,
)
from fatebridge.services.bazi_timing import (
    calculate_dayun_analysis,
    calculate_liunian_analysis,
)
from fatebridge.services.birth_context import build_person_info
from fatebridge.services.guolao import calculate_guolao_chart
from fatebridge.services.jyotish import calculate_vimshottari
from fatebridge.services.western_timing import calculate_western_timing_analysis
from fatebridge.services.ziwei import calculate_ziwei_horoscope
from fatebridge.utils.birth_input import Gender, PersonInfo, canonical_gender
from fatebridge.utils.birth_time_window import sample_window_times
from fatebridge.utils.civil_clock import resolve_civil_clock, resolve_civil_day_probes
from fatebridge.utils.civil_time import parse_iso_datetime, parse_strict_date_text
from fatebridge.utils.errors import LocalClockError
from fatebridge.utils.places import DEFAULT_BIRTH_TIMEZONE, resolve_birth_place_context
from fatebridge.utils.timezones import format_utc_offset, parse_timezone_name

DEFAULT_TIMELINE_TRADITIONS: tuple[TimelineTradition, ...] = (
    "bazi",
    "western",
    "vedic",
)


def _to_utc_dt(value: str) -> datetime:
    dt = parse_iso_datetime(value)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _to_utc_iso(value: str) -> str:
    return _to_utc_dt(value).isoformat().replace("+00:00", "Z")


def _append_bazi_events(
    events: list[dict[str, JsonValue]],
    *,
    person: PersonInfo,
    gender: Gender,
    birth_time_unknown: bool,
    window_start: str,
    window_end: str,
) -> None:
    liunian = calculate_liunian_analysis(
        person,
        window_start=window_start,
        window_end=window_end,
    )
    yearly_timeline = cast(
        list[dict[str, JsonValue]], liunian.get("yearly_timeline") or []
    )
    for row in yearly_timeline:
        start_raw = row.get("start")
        end_raw = row.get("end")
        if not isinstance(start_raw, str):
            continue
        pillar = str(row.get("pillar") or "")
        year_val = row.get("year")
        events.append(
            {
                "at": _to_utc_iso(start_raw),
                "end_at": _to_utc_iso(end_raw) if isinstance(end_raw, str) else None,
                "tradition": "bazi",
                "event_kind": "liunian_year",
                "title_fact": f"BaZi Liunian {year_val} {pillar}".strip(),
                "facts": {
                    "year": year_val,
                    "pillar": pillar,
                    "stem": row.get("stem"),
                    "branch": row.get("branch"),
                    "element": row.get("element"),
                    "nayin": row.get("nayin"),
                    "overall_effect": row.get("overall_effect"),
                },
            }
        )

    if gender in {"male", "female"} and not birth_time_unknown:
        dayun = calculate_dayun_analysis(
            person,
            window_start=window_start,
            window_end=window_end,
        )
        dayun_timeline = cast(
            list[dict[str, JsonValue]], dayun.get("dayun_timeline") or []
        )
        for row in dayun_timeline:
            start_raw = row.get("start")
            end_raw = row.get("end")
            if not isinstance(start_raw, str):
                continue
            pillar = str(row.get("pillar") or "")
            raw_age_range = row.get("age_range")
            if isinstance(raw_age_range, dict):
                a_start = raw_age_range.get("start")
                a_end = raw_age_range.get("end")
                age_label = (
                    f"{a_start}-{a_end}"
                    if a_start is not None and a_end is not None
                    else ""
                )
            elif raw_age_range is None:
                age_label = ""
            else:
                age_label = str(raw_age_range)
            title_fact = (
                f"BaZi Dayun {pillar} ({age_label})".strip()
                if age_label
                else f"BaZi Dayun {pillar}".strip()
            )
            events.append(
                {
                    "at": _to_utc_iso(start_raw),
                    "end_at": (
                        _to_utc_iso(end_raw) if isinstance(end_raw, str) else None
                    ),
                    "tradition": "bazi",
                    "event_kind": "dayun_period",
                    "title_fact": title_fact,
                    "facts": {
                        "period": row.get("period"),
                        "pillar": pillar,
                        "stem": row.get("stem"),
                        "branch": row.get("branch"),
                        "stem_ten_god": row.get("stem_ten_god"),
                        "nayin": row.get("nayin"),
                        "age_range": raw_age_range,
                    },
                }
            )


def _safe_utc_clock(local_wall: datetime, tz_name: str) -> str:
    try:
        resolved = resolve_civil_clock(
            local_wall, tz_name, timezone_field="analysis_timezone"
        )
    except LocalClockError:
        from dateutil.tz import resolve_imaginary

        from fatebridge.utils.timezones import parse_timezone_name

        resolved = resolve_imaginary(
            local_wall.replace(tzinfo=parse_timezone_name(tz_name))
        )
    return resolved.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _lunar_year_bounds_utc(lunar_year: int, tz_name: str) -> tuple[str, str] | None:
    if lunar_year < 1899 or lunar_year > 2100:
        return None
    if lunar_year == 1899:
        start_d = LUNAR_SUPPORTED_SOLAR_START
    else:
        s_res = lunar_to_solar(lunar_year, 1, 1, is_leap_month=False, timezone=tz_name)
        start_str = s_res.get("solar_date")
        if not isinstance(start_str, str):
            return None
        start_d = parse_strict_date_text(start_str)

    if lunar_year >= 2100:
        end_d = LUNAR_SUPPORTED_SOLAR_END
    else:
        e_res = lunar_to_solar(
            lunar_year + 1, 1, 1, is_leap_month=False, timezone=tz_name
        )
        next_start_str = e_res.get("solar_date")
        if not isinstance(next_start_str, str):
            return None
        end_d = parse_strict_date_text(next_start_str) - timedelta(days=1)

    start_iso = _safe_utc_clock(
        datetime(start_d.year, start_d.month, start_d.day, 0, 0, 0), tz_name
    )
    end_iso = _safe_utc_clock(
        datetime(end_d.year, end_d.month, end_d.day, 23, 59, 59, 999999), tz_name
    )
    return start_iso, end_iso


def _append_ziwei_events(
    events: list[dict[str, JsonValue]],
    *,
    person: PersonInfo,
    birth_utc_offset: str | None,
    analysis_timezone: str,
    window_start: str,
    window_end: str,
) -> None:
    horoscope = calculate_ziwei_horoscope(
        person,
        analysis_timezone=analysis_timezone,
        birth_utc_offset=birth_utc_offset,
        scopes=["decadal", "yearly"],
        window_start=window_start,
        window_end=window_end,
    )
    decadal_list = cast(list[dict[str, JsonValue]], horoscope.get("decadal_list") or [])
    for row in decadal_list:
        s_year = row.get("start_year")
        e_year = row.get("end_year")
        if not isinstance(s_year, int) or not isinstance(e_year, int):
            continue
        start_bounds = _lunar_year_bounds_utc(s_year, analysis_timezone)
        end_bounds = _lunar_year_bounds_utc(e_year, analysis_timezone)
        if start_bounds is None or end_bounds is None:
            continue
        start_iso = start_bounds[0]
        end_iso = end_bounds[1]
        if not overlaps_window(start_iso, end_iso, window_start, window_end):
            continue
        palace = str(row.get("palace_name") or "")
        branch = str(row.get("palace_branch") or "")
        age_range = str(row.get("age_range") or "")
        events.append(
            {
                "at": start_iso,
                "end_at": end_iso,
                "tradition": "ziwei",
                "event_kind": "ziwei_decadal",
                "title_fact": f"Ziwei Decadal {s_year}-{e_year} ({age_range}, {palace}@{branch})",
                "facts": {
                    "period": row.get("period"),
                    "age_range": age_range,
                    "start_year": s_year,
                    "end_year": e_year,
                    "palace_name": palace,
                    "palace_branch": branch,
                    "palace_ganzhi": row.get("palace_ganzhi"),
                    "mutagen": row.get("mutagen"),
                },
            }
        )

    yearly_list = cast(list[dict[str, JsonValue]], horoscope.get("yearly_list") or [])
    for row in yearly_list:
        lunar_yr = row.get("lunar_year")
        bounds: tuple[str, str] | None = None
        if isinstance(lunar_yr, int):
            bounds = _lunar_year_bounds_utc(lunar_yr, analysis_timezone)
        elif isinstance(row.get("start"), str):
            start_iso_raw = _to_utc_iso(str(row["start"]))
            end_raw = row.get("end")
            end_iso_raw = (
                _to_utc_iso(str(end_raw)) if isinstance(end_raw, str) else start_iso_raw
            )
            bounds = (start_iso_raw, end_iso_raw)
        if bounds is None:
            continue
        start_iso, end_iso = bounds
        if not overlaps_window(start_iso, end_iso, window_start, window_end):
            continue
        ygz = str(row.get("year_ganzhi") or "")
        palace = str(row.get("palace_name") or "")
        branch = str(row.get("palace_branch") or "")
        events.append(
            {
                "at": start_iso,
                "end_at": end_iso,
                "tradition": "ziwei",
                "event_kind": "ziwei_yearly",
                "title_fact": f"Ziwei Yearly {lunar_yr} {ygz} ({palace}@{branch})",
                "facts": {
                    "lunar_year": lunar_yr,
                    "nominal_age": row.get("nominal_age"),
                    "year_ganzhi": ygz,
                    "palace_name": palace,
                    "palace_branch": branch,
                    "palace_ganzhi": row.get("palace_ganzhi"),
                    "mutagen": row.get("mutagen"),
                },
            }
        )


def _collect_western_time_lord_events(
    events: list[dict[str, JsonValue]],
    time_lords: dict[str, JsonValue],
    *,
    window_start: str,
    window_end: str,
) -> None:
    firdaria = cast(dict[str, JsonValue], time_lords.get("firdaria") or {})
    for major in cast(list[dict[str, JsonValue]], firdaria.get("timeline") or []):
        m_start = major.get("start")
        m_end = major.get("end")
        m_planet = str(major.get("planet") or "")
        if isinstance(m_start, str) and overlaps_window(
            m_start,
            m_end if isinstance(m_end, str) else m_start,
            window_start,
            window_end,
            end_exclusive=isinstance(m_end, str),
        ):
            events.append(
                {
                    "at": _to_utc_iso(m_start),
                    "end_at": _to_utc_iso(m_end) if isinstance(m_end, str) else None,
                    "tradition": "western",
                    "event_kind": "firdaria_major",
                    "title_fact": f"Western Firdaria Major: {m_planet}",
                    "facts": {
                        "planet": m_planet,
                        "years": major.get("years"),
                        "nominal_start_age": major.get("nominal_start_age"),
                        "nominal_end_age": major.get("nominal_end_age"),
                    },
                }
            )
        for sub in cast(
            list[dict[str, JsonValue]],
            major.get("antardashas") or major.get("subperiods") or [],
        ):
            s_start = sub.get("start")
            s_end = sub.get("end")
            s_planet = str(sub.get("planet") or "")
            if isinstance(s_start, str) and overlaps_window(
                s_start,
                s_end if isinstance(s_end, str) else s_start,
                window_start,
                window_end,
                end_exclusive=isinstance(s_end, str),
            ):
                events.append(
                    {
                        "at": _to_utc_iso(s_start),
                        "end_at": (
                            _to_utc_iso(s_end) if isinstance(s_end, str) else None
                        ),
                        "tradition": "western",
                        "event_kind": "firdaria_sub",
                        "title_fact": f"Western Firdaria Sub: {m_planet}/{s_planet}",
                        "facts": {
                            "major_planet": m_planet,
                            "sub_planet": s_planet,
                        },
                    }
                )

    profection = cast(dict[str, JsonValue], time_lords.get("annual_profection") or {})
    for row in cast(list[dict[str, JsonValue]], profection.get("profections") or []):
        y_start = row.get("year_start")
        y_end = row.get("year_end")
        if not isinstance(y_start, str):
            continue
        house = row.get("activated_house")
        sign = row.get("activated_sign")
        lord = row.get("lord")
        events.append(
            {
                "at": _to_utc_iso(y_start),
                "end_at": _to_utc_iso(y_end) if isinstance(y_end, str) else None,
                "tradition": "western",
                "event_kind": "annual_profection",
                "title_fact": (
                    f"Western Annual Profection Age {row.get('age_years')}: "
                    f"House {house} ({sign or 'unresolved'}, Lord {lord or 'unresolved'})"
                ),
                "facts": {
                    "age_years": row.get("age_years"),
                    "activated_house": house,
                    "activated_sign": sign,
                    "lord": lord,
                },
            }
        )


def _append_western_events(
    events: list[dict[str, JsonValue]],
    *,
    name: str | None,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_minute: int,
    birth_second: int,
    birth_timezone: str,
    birth_utc_offset: str | None,
    birth_longitude: float,
    birth_latitude: float,
    birth_place: str | None,
    anchor_dt: datetime,
    window_start: str,
    window_end: str,
    high_latitude_fallback: str = "error",
) -> None:
    western = calculate_western_timing_analysis(
        name=name,
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        birth_place=birth_place,
        analysis_datetime=anchor_dt.isoformat(timespec="seconds"),
        techniques=["firdaria", "profection", "solar_return"],
        window_start=window_start,
        window_end=window_end,
        high_latitude_fallback=high_latitude_fallback,
    )
    time_lords = cast(dict[str, JsonValue], western.get("time_lords") or {})
    _collect_western_time_lord_events(
        events, time_lords, window_start=window_start, window_end=window_end
    )

    returns = cast(dict[str, JsonValue], western.get("returns") or {})
    solar_ret = cast(dict[str, JsonValue], returns.get("solar_return") or {})
    for row in cast(
        list[dict[str, JsonValue]], solar_ret.get("returns_in_window") or []
    ):
        ret_utc = row.get("return_datetime_utc")
        if not isinstance(ret_utc, str):
            continue
        asc = cast(dict[str, JsonValue], row.get("ascendant") or {})
        muntha = cast(dict[str, JsonValue], row.get("muntha") or {})
        events.append(
            {
                "at": _to_utc_iso(ret_utc),
                "end_at": None,
                "tradition": "western",
                "event_kind": "solar_return",
                "title_fact": f"Western Solar Return ({ret_utc[:10]})",
                "facts": {
                    "return_datetime": row.get("return_datetime"),
                    "ascendant_sign": asc.get("sign"),
                    "muntha_sign": muntha.get("sign"),
                    "profected_age": muntha.get("profected_age"),
                },
            }
        )


def _append_vedic_events(
    events: list[dict[str, JsonValue]],
    *,
    name: str | None,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_minute: int,
    birth_second: int,
    birth_timezone: str,
    birth_utc_offset: str | None,
    birth_longitude: float | None,
    birth_latitude: float | None,
    birth_place: str | None,
    anchor_dt: datetime,
    window_start: str,
    window_end: str,
) -> None:
    vedic = calculate_vimshottari(
        name=name,
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        birth_place=birth_place,
        analysis_year=anchor_dt.year,
        analysis_month=anchor_dt.month,
        analysis_day=anchor_dt.day,
        analysis_hour=anchor_dt.hour,
        analysis_minute=anchor_dt.minute,
        analysis_timezone="UTC",
        dasha_depth=2,
        window_start=window_start,
        window_end=window_end,
    )
    for major in cast(list[dict[str, JsonValue]], vedic.get("timeline") or []):
        m_start = major.get("start")
        m_end = major.get("end")
        m_lord = str(major.get("lord") or "")
        if isinstance(m_start, str) and overlaps_window(
            m_start,
            m_end if isinstance(m_end, str) else m_start,
            window_start,
            window_end,
        ):
            events.append(
                {
                    "at": _to_utc_iso(m_start),
                    "end_at": _to_utc_iso(m_end) if isinstance(m_end, str) else None,
                    "tradition": "vedic",
                    "event_kind": "vimshottari_mahadasha",
                    "title_fact": f"Vedic Vimshottari Mahadasha: {m_lord}",
                    "facts": {
                        "lord": m_lord,
                        "duration_years": major.get("duration_years"),
                    },
                }
            )
        for sub in cast(
            list[dict[str, JsonValue]],
            major.get("antardashas") or major.get("subperiods") or [],
        ):
            s_start = sub.get("start")
            s_end = sub.get("end")
            s_lord = str(sub.get("lord") or "")
            if isinstance(s_start, str) and overlaps_window(
                s_start,
                s_end if isinstance(s_end, str) else s_start,
                window_start,
                window_end,
            ):
                events.append(
                    {
                        "at": _to_utc_iso(s_start),
                        "end_at": (
                            _to_utc_iso(s_end) if isinstance(s_end, str) else None
                        ),
                        "tradition": "vedic",
                        "event_kind": "vimshottari_antardasha",
                        "title_fact": f"Vedic Vimshottari Antardasha: {m_lord}/{s_lord}",
                        "facts": {
                            "major_lord": m_lord,
                            "antardasha_lord": s_lord,
                            "duration_years": sub.get("duration_years"),
                        },
                    }
                )


def _append_guolao_events(
    events: list[dict[str, JsonValue]],
    *,
    name: str | None,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_minute: int,
    birth_second: int,
    birth_timezone: str,
    birth_utc_offset: str | None,
    birth_longitude: float,
    birth_latitude: float,
    birth_place: str | None,
    use_true_solar_time: bool,
    anchor_dt: datetime,
    window_start: str,
    window_end: str,
) -> None:
    guolao = calculate_guolao_chart(
        name=name,
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        birth_place=birth_place,
        use_true_solar_time=use_true_solar_time,
        analysis_datetime=anchor_dt,
        window_start=window_start,
        window_end=window_end,
    )
    dx = cast(dict[str, JsonValue], guolao.get("dongwei_daxian") or {})
    for row in cast(list[dict[str, JsonValue]], dx.get("periods") or []):
        start_utc = row.get("start_utc")
        end_utc = row.get("end_utc")
        if not isinstance(start_utc, str):
            continue
        palace = str(row.get("palace") or "")
        branch = str(row.get("branch") or "")
        lord = str(row.get("palace_lord") or "")
        events.append(
            {
                "at": _to_utc_iso(start_utc),
                "end_at": _to_utc_iso(end_utc) if isinstance(end_utc, str) else None,
                "tradition": "guolao",
                "event_kind": "dongwei_daxian",
                "title_fact": f"Guolao Dongwei Daxian: {palace} ({branch}, {lord})",
                "facts": {
                    "palace": palace,
                    "branch": branch,
                    "palace_lord": lord,
                    "start_age": row.get("start_age"),
                    "end_age": row.get("end_age"),
                    "duration_years": row.get("duration_years"),
                },
            }
        )


def calculate_cross_tradition_timeline(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    window_start: str,
    window_end: str,
    birth_hour: int | None = None,
    birth_time_unknown: bool = False,
    birth_time_window: list[str] | None = None,
    birth_minute: int = 0,
    birth_second: int | None = None,
    name: str | None = None,
    gender: Gender = "unknown",
    birth_place: str | None = None,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    birth_longitude: float | None = None,
    birth_latitude: float | None = None,
    use_true_solar_time: bool = True,
    true_solar_explicit: bool = False,
    traditions: Sequence[TimelineTradition] = DEFAULT_TIMELINE_TRADITIONS,
    life_events: Sequence[Mapping[str, object]] = (),
    high_latitude_fallback: str = "error",
) -> dict[str, JsonValue]:
    """Align factual chronological events across requested traditions in [window_start, window_end]."""
    requested: list[TimelineTradition] = []
    for item in traditions:
        if item not in requested:
            requested.append(item)

    place_ctx = resolve_birth_place_context(birth_place)
    eff_tz = birth_timezone or place_ctx.timezone
    eff_lon = birth_longitude if birth_longitude is not None else place_ctx.longitude
    eff_lat = birth_latitude if birth_latitude is not None else place_ctx.latitude
    resolved_gender = canonical_gender(gender)

    zw_tz = eff_tz or DEFAULT_BIRTH_TIMEZONE
    ws_utc = parse_window_bound(window_start, is_end=False)
    we_utc = parse_window_bound(window_end, is_end=True)

    if birth_time_window is not None:
        pts = sample_window_times(
            birth_time_window[0], birth_time_window[1], step_minutes=30
        )
        if len(pts) == 1:
            single = calculate_cross_tradition_timeline(
                birth_year=birth_year,
                birth_month=birth_month,
                birth_day=birth_day,
                window_start=window_start,
                window_end=window_end,
                birth_hour=pts[0][0],
                birth_time_unknown=False,
                birth_time_window=None,
                birth_minute=pts[0][1],
                birth_second=0,
                name=name,
                gender=gender,
                birth_place=birth_place,
                birth_timezone=birth_timezone,
                birth_utc_offset=birth_utc_offset,
                birth_longitude=birth_longitude,
                birth_latitude=birth_latitude,
                use_true_solar_time=use_true_solar_time,
                true_solar_explicit=true_solar_explicit,
                traditions=traditions,
                life_events=life_events,
                high_latitude_fallback=high_latitude_fallback,
            )
            win_meta: JsonValue = {"window": list(birth_time_window), "sample_count": 1}
            single["birth_time_window"] = win_meta
            if isinstance(single.get("coverage"), dict):
                cast(dict[str, JsonValue], single["coverage"])[
                    "birth_time_window"
                ] = win_meta
            return single

    birth_utc: datetime | None = None
    anchor_tz = eff_tz or DEFAULT_BIRTH_TIMEZONE
    earliest_birth_utc: datetime | None = None
    latest_birth_utc: datetime | None = None
    if not birth_time_unknown and birth_time_window is None and birth_hour is not None:
        birth_local = resolve_civil_clock(
            datetime(
                birth_year,
                birth_month,
                birth_day,
                birth_hour,
                birth_minute,
                0 if birth_second is None else birth_second,
            ),
            anchor_tz,
            explicit_offset=birth_utc_offset,
            offset_field="birth_utc_offset",
            timezone_field="birth_timezone",
        )
        birth_utc = birth_local.astimezone(timezone.utc)
        earliest_birth_utc = birth_utc
        latest_birth_utc = birth_utc
    elif birth_time_window is not None:
        b_spans = eastern_window_utc_spans(
            birth_year,
            birth_month,
            birth_day,
            birth_time_window[0],
            birth_time_window[1],
            anchor_tz,
            explicit_offset=birth_utc_offset,
        )
        if b_spans:
            earliest_birth_utc = b_spans[0][0]
            last_s, last_e, last_pt = b_spans[-1]
            latest_birth_utc = last_e if last_pt else (last_e - timedelta(seconds=1))
    elif birth_time_unknown:
        b_spans = eastern_window_utc_spans(
            birth_year,
            birth_month,
            birth_day,
            "00:00",
            "23:59",
            anchor_tz,
            explicit_offset=birth_utc_offset,
        )
        if b_spans:
            earliest_birth_utc = b_spans[0][0]
            last_s, last_e, last_pt = b_spans[-1]
            latest_birth_utc = last_e if last_pt else (last_e - timedelta(seconds=1))

    person = build_person_info(
        name=name,
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_time_unknown=birth_time_unknown or birth_time_window is not None,
        birth_minute=birth_minute,
        birth_second=birth_second,
        gender=resolved_gender,
        birth_place=birth_place,
        birth_timezone=eff_tz,
        birth_utc_offset=birth_utc_offset,
        birth_longitude=eff_lon,
        use_true_solar_time=use_true_solar_time,
        true_solar_explicit=true_solar_explicit,
    )

    events: list[dict[str, JsonValue]] = []
    included: list[TimelineTradition] = []
    unavailable: list[dict[str, JsonValue]] = []
    unavailable_fields: list[str] = []

    def _is_high_lat_error(exc: Exception) -> bool:
        msg = str(exc)
        return any(
            tok in msg
            for tok in (
                "supplied latitude",
                "geographic poles",
                "原生宫头",
                "象限宫制",
            )
        )

    for trad in requested:
        if earliest_birth_utc is not None and we_utc < earliest_birth_utc:
            unavailable.append(
                {
                    "tradition": trad,
                    "reason": "window_precedes_birth",
                    "missing_prerequisites": ["window_after_birth"],
                }
            )
            continue
        if (
            earliest_birth_utc is not None
            and latest_birth_utc is not None
            and earliest_birth_utc != latest_birth_utc
            and earliest_birth_utc <= we_utc < latest_birth_utc
        ):
            unavailable.append(
                {
                    "tradition": trad,
                    "reason": "birth_time_window_straddles_window",
                    "missing_prerequisites": ["birth_hour"],
                }
            )
            continue
        if trad == "bazi":
            bz_person = person
            bz_unknown = birth_time_unknown
            bz_single_window = False
            if birth_time_window is not None:
                bz_win_res = resolve_eastern_birth_time_window(
                    person,
                    birth_time_window,
                    birth_utc_offset=birth_utc_offset,
                )
                if bz_win_res.is_single_invariant:
                    bz_person = apply_candidate_clock(
                        person,
                        bz_win_res.candidates[0],
                        fallback_offset=birth_utc_offset,
                    )
                    bz_unknown = False
                    bz_single_window = birth_time_window[0] != birth_time_window[1]
                else:
                    bz_unknown = True
            _append_bazi_events(
                events,
                person=bz_person,
                gender=resolved_gender,
                birth_time_unknown=bz_unknown or bz_single_window,
                window_start=window_start,
                window_end=window_end,
            )
            if (
                bz_unknown
                or bz_single_window
                or resolved_gender not in {"male", "female"}
            ):
                unavailable_fields.append("bazi.dayun")
            included.append(trad)
            continue

        if trad == "ziwei":
            zw_person = person
            zw_hour = birth_hour
            if birth_time_window is not None:
                zw_win_res = resolve_eastern_birth_time_window(
                    person,
                    birth_time_window,
                    birth_utc_offset=birth_utc_offset,
                    boundary_terms=(),
                )
                win_shichen = zw_win_res.candidates
                if not zw_win_res.is_single_invariant:
                    unavailable.append(
                        {
                            "tradition": trad,
                            "reason": "birth_time_window_multi_shichen",
                            "missing_prerequisites": ["single_shichen_birth_window"],
                        }
                    )
                    continue
                zw_person = apply_candidate_clock(
                    person, win_shichen[0], fallback_offset=birth_utc_offset
                )
                zw_hour = zw_person.birth_hour
            missing: list[JsonValue] = []
            if (birth_time_unknown and birth_time_window is None) or zw_hour is None:
                missing.append("birth_hour")
            if resolved_gender not in {"male", "female"}:
                missing.append("gender")
            if missing:
                reason = (
                    "birth_time_and_gender_unknown"
                    if len(missing) == 2
                    else (
                        "birth_time_unknown"
                        if missing[0] == "birth_hour"
                        else "gender_unknown"
                    )
                )
                unavailable.append(
                    {
                        "tradition": trad,
                        "reason": reason,
                        "missing_prerequisites": missing,
                    }
                )
                continue
            zw_utc = birth_utc
            if zw_utc is None and zw_person.birth_hour is not None:
                zw_local = resolve_civil_clock(
                    datetime(
                        birth_year,
                        birth_month,
                        birth_day,
                        zw_person.birth_hour,
                        zw_person.birth_minute,
                        0 if zw_person.birth_second is None else zw_person.birth_second,
                    ),
                    eff_tz or DEFAULT_BIRTH_TIMEZONE,
                    explicit_offset=zw_person.birth_utc_offset or birth_utc_offset,
                    offset_field="birth_utc_offset",
                    timezone_field="birth_timezone",
                )
                zw_utc = zw_local.astimezone(timezone.utc)
            if zw_utc is not None and we_utc < zw_utc:
                unavailable.append(
                    {
                        "tradition": trad,
                        "reason": "window_precedes_birth",
                        "missing_prerequisites": ["window_after_birth"],
                    }
                )
                continue
            eff_ws = max(ws_utc, zw_utc) if zw_utc is not None else ws_utc
            zw_zone = parse_timezone_name(zw_tz)
            zw_min_utc = resolve_imaginary(
                datetime(
                    LUNAR_SUPPORTED_SOLAR_START.year,
                    LUNAR_SUPPORTED_SOLAR_START.month,
                    LUNAR_SUPPORTED_SOLAR_START.day,
                    0,
                    0,
                    0,
                ).replace(tzinfo=zw_zone, fold=0)
            ).astimezone(timezone.utc)
            zw_max_utc = resolve_imaginary(
                datetime(
                    LUNAR_SUPPORTED_SOLAR_END.year,
                    LUNAR_SUPPORTED_SOLAR_END.month,
                    LUNAR_SUPPORTED_SOLAR_END.day,
                    23,
                    59,
                    59,
                    999999,
                ).replace(tzinfo=zw_zone, fold=1)
            ).astimezone(timezone.utc)
            zw_ws = (
                zw_min_utc
                if len(window_start.strip()) == 10
                and eff_ws < zw_min_utc
                and eff_ws.date() >= LUNAR_SUPPORTED_SOLAR_START
                and we_utc >= zw_min_utc
                else eff_ws
            )
            zw_we = (
                zw_max_utc
                if len(window_end.strip()) == 10
                and we_utc > zw_max_utc
                and we_utc.date() <= LUNAR_SUPPORTED_SOLAR_END
                and eff_ws <= zw_max_utc
                else we_utc
            )
            _append_ziwei_events(
                events,
                person=zw_person,
                birth_utc_offset=zw_person.birth_utc_offset or birth_utc_offset,
                analysis_timezone=zw_tz,
                window_start=zw_ws.isoformat().replace("+00:00", "Z"),
                window_end=zw_we.isoformat().replace("+00:00", "Z"),
            )
            included.append(trad)
            continue

        # Western, Vedic, Guolao handling for birth_time_window vs timed vs unknown
        if birth_time_window is not None:
            missing_win_astro: list[JsonValue] = []
            if not eff_tz:
                missing_win_astro.append("birth_timezone")
            if trad in {"western", "guolao"} and (eff_lon is None or eff_lat is None):
                if eff_lon is None:
                    missing_win_astro.append("birth_longitude")
                if eff_lat is None:
                    missing_win_astro.append("birth_latitude")
            if missing_win_astro:
                unavailable.append(
                    {
                        "tradition": trad,
                        "reason": (
                            "missing_timezone"
                            if "birth_timezone" in missing_win_astro
                            else "missing_coordinates"
                        ),
                        "missing_prerequisites": missing_win_astro,
                    }
                )
                continue
            if trad == "western":
                assert (
                    eff_tz is not None and eff_lon is not None and eff_lat is not None
                )
                pts_w = sample_window_times(
                    birth_time_window[0], birth_time_window[1], step_minutes=15
                )
                probes_w = resolve_civil_day_probes(
                    birth_year,
                    birth_month,
                    birth_day,
                    eff_tz,
                    tuple((h, m, 0) for h, m in pts_w),
                    explicit_offset=birth_utc_offset,
                )
                sects: set[bool] = set()
                asc_signs: set[str] = set()
                try:
                    for _, ldt in probes_w:
                        b_info = build_astro_birth_info(
                            birth_year=birth_year,
                            birth_month=birth_month,
                            birth_day=birth_day,
                            birth_hour=ldt.hour,
                            birth_minute=ldt.minute,
                            birth_second=ldt.second,
                            name=name,
                            birth_place=birth_place,
                            birth_timezone=eff_tz,
                            birth_longitude=eff_lon,
                            birth_latitude=eff_lat,
                            use_true_solar_time=False,
                            require_resolved_timezone=True,
                            resolved_local_datetime=ldt,
                        )
                        subj = build_natal_subject(
                            b_info, high_latitude_fallback=high_latitude_fallback
                        )
                        sects.add(bool(subj.is_diurnal))
                        asc_signs.add(str(subj.ascendant.sign))
                except ValueError as exc:
                    if _is_high_lat_error(exc):
                        unavailable.append(
                            {
                                "tradition": trad,
                                "reason": "high_latitude_houses_unavailable",
                                "missing_prerequisites": [
                                    "house_system_or_high_latitude_fallback"
                                ],
                            }
                        )
                        continue
                    raise
                if len(sects) == 1 and len(asc_signs) == 1 and probes_w:
                    first_dt = probes_w[0][1]
                    last_dt = probes_w[-1][1]

                    def _run_tl_probe(p_dt: datetime) -> list[dict[str, JsonValue]]:
                        p_off = p_dt.utcoffset()
                        p_off_str = (
                            format_utc_offset(p_off)
                            if p_off is not None
                            else birth_utc_offset
                        )
                        w_tl = calculate_western_timing_analysis(
                            name=name,
                            birth_year=birth_year,
                            birth_month=birth_month,
                            birth_day=birth_day,
                            birth_hour=p_dt.hour,
                            birth_minute=p_dt.minute,
                            birth_second=p_dt.second,
                            birth_timezone=eff_tz,
                            birth_utc_offset=p_off_str,
                            birth_longitude=eff_lon,
                            birth_latitude=eff_lat,
                            birth_place=birth_place,
                            analysis_datetime=we_utc.isoformat(timespec="seconds"),
                            techniques=["firdaria", "profection"],
                            window_start=window_start,
                            window_end=window_end,
                            high_latitude_fallback=high_latitude_fallback,
                        )
                        probe_evs: list[dict[str, JsonValue]] = []
                        _collect_western_time_lord_events(
                            probe_evs,
                            cast(dict[str, JsonValue], w_tl.get("time_lords") or {}),
                            window_start=window_start,
                            window_end=window_end,
                        )
                        return probe_evs

                    try:
                        first_evs = _run_tl_probe(first_dt)
                        last_evs = (
                            first_evs if first_dt == last_dt else _run_tl_probe(last_dt)
                        )
                    except ValueError as exc:
                        if _is_high_lat_error(exc):
                            unavailable.append(
                                {
                                    "tradition": trad,
                                    "reason": "high_latitude_houses_unavailable",
                                    "missing_prerequisites": [
                                        "house_system_or_high_latitude_fallback"
                                    ],
                                }
                            )
                            continue
                        raise

                    def _split_ev_kind(
                        evs: list[dict[str, JsonValue]], kind_group: set[str]
                    ) -> list[dict[str, JsonValue]]:
                        return [
                            e for e in evs if str(e.get("event_kind")) in kind_group
                        ]

                    def _ev_identity(e: dict[str, JsonValue]) -> tuple[object, ...]:
                        ek = str(e.get("event_kind"))
                        f = cast(dict[str, JsonValue], e.get("facts") or {})
                        if ek == "annual_profection":
                            return (
                                ek,
                                f.get("age_years"),
                                f.get("activated_house"),
                                f.get("activated_sign"),
                                f.get("lord"),
                            )
                        return (
                            ek,
                            f.get("planet") or f.get("major_planet"),
                            f.get("sub_planet"),
                        )

                    emitted_any = False
                    for label, kinds in (
                        ("western.annual_profection", {"annual_profection"}),
                        ("western.firdaria", {"firdaria_major", "firdaria_sub"}),
                    ):
                        f_sub = _split_ev_kind(first_evs, kinds)
                        l_sub = _split_ev_kind(last_evs, kinds)
                        if [_ev_identity(e) for e in f_sub] == [
                            _ev_identity(e) for e in l_sub
                        ]:
                            for fe, le in zip(f_sub, l_sub):
                                merged_ev = dict(fe)
                                if fe.get("at") != le.get("at") or fe.get(
                                    "end_at"
                                ) != le.get("end_at"):
                                    facts = dict(
                                        cast(
                                            dict[str, JsonValue], fe.get("facts") or {}
                                        )
                                    )
                                    ats = sorted(
                                        v
                                        for v in (fe.get("at"), le.get("at"))
                                        if isinstance(v, str)
                                    )
                                    if ats:
                                        facts["at_earliest"] = ats[0]
                                        facts["at_latest"] = ats[-1]
                                    ends = sorted(
                                        v
                                        for v in (fe.get("end_at"), le.get("end_at"))
                                        if isinstance(v, str)
                                    )
                                    if ends:
                                        facts["end_at_earliest"] = ends[0]
                                        facts["end_at_latest"] = ends[-1]
                                    merged_ev["facts"] = facts
                                events.append(merged_ev)
                            emitted_any = emitted_any or bool(f_sub)
                        else:
                            unavailable_fields.append(label)
                    unavailable_fields.append("western.solar_return")
                    if not emitted_any and any(
                        uf in unavailable_fields
                        for uf in ("western.annual_profection", "western.firdaria")
                    ):
                        unavailable.append(
                            {
                                "tradition": trad,
                                "reason": "birth_time_window_ambiguous",
                                "missing_prerequisites": ["birth_hour"],
                            }
                        )
                        continue
                    included.append(trad)
                    continue
            unavailable.append(
                {
                    "tradition": trad,
                    "reason": "birth_time_window_ambiguous",
                    "missing_prerequisites": ["birth_hour"],
                }
            )
            continue

        # Western, Vedic, Guolao all require a known birth time & resolved timezone
        missing_astro: list[JsonValue] = []
        if birth_time_unknown or birth_hour is None:
            missing_astro.append("birth_hour")
        if not eff_tz:
            missing_astro.append("birth_timezone")
        if trad in {"western", "guolao"} and (eff_lon is None or eff_lat is None):
            if eff_lon is None:
                missing_astro.append("birth_longitude")
            if eff_lat is None:
                missing_astro.append("birth_latitude")
        if missing_astro:
            unavailable.append(
                {
                    "tradition": trad,
                    "reason": (
                        "birth_time_unknown"
                        if "birth_hour" in missing_astro
                        else (
                            "missing_timezone"
                            if "birth_timezone" in missing_astro
                            else "missing_coordinates"
                        )
                    ),
                    "missing_prerequisites": missing_astro,
                }
            )
            continue

        assert birth_hour is not None and eff_tz is not None
        if birth_utc is not None and we_utc < birth_utc:
            unavailable.append(
                {
                    "tradition": trad,
                    "reason": "window_precedes_birth",
                    "missing_prerequisites": ["window_after_birth"],
                }
            )
            continue

        anchor_dt = we_utc
        if trad == "western":
            assert eff_lon is not None and eff_lat is not None
            try:
                _append_western_events(
                    events,
                    name=name,
                    birth_year=birth_year,
                    birth_month=birth_month,
                    birth_day=birth_day,
                    birth_hour=birth_hour,
                    birth_minute=birth_minute,
                    birth_second=0 if birth_second is None else birth_second,
                    birth_timezone=eff_tz,
                    birth_utc_offset=birth_utc_offset,
                    birth_longitude=eff_lon,
                    birth_latitude=eff_lat,
                    birth_place=birth_place,
                    anchor_dt=anchor_dt,
                    window_start=window_start,
                    window_end=window_end,
                    high_latitude_fallback=high_latitude_fallback,
                )
            except ValueError as exc:
                if _is_high_lat_error(exc):
                    unavailable.append(
                        {
                            "tradition": trad,
                            "reason": "high_latitude_houses_unavailable",
                            "missing_prerequisites": [
                                "house_system_or_high_latitude_fallback"
                            ],
                        }
                    )
                    continue
                raise
            included.append(trad)
        elif trad == "vedic":
            _append_vedic_events(
                events,
                name=name,
                birth_year=birth_year,
                birth_month=birth_month,
                birth_day=birth_day,
                birth_hour=birth_hour,
                birth_minute=birth_minute,
                birth_second=0 if birth_second is None else birth_second,
                birth_timezone=eff_tz,
                birth_utc_offset=birth_utc_offset,
                birth_longitude=eff_lon,
                birth_latitude=eff_lat,
                birth_place=birth_place,
                anchor_dt=anchor_dt,
                window_start=window_start,
                window_end=window_end,
            )
            included.append(trad)
        elif trad == "guolao":
            assert eff_lon is not None and eff_lat is not None
            _append_guolao_events(
                events,
                name=name,
                birth_year=birth_year,
                birth_month=birth_month,
                birth_day=birth_day,
                birth_hour=birth_hour,
                birth_minute=birth_minute,
                birth_second=0 if birth_second is None else birth_second,
                birth_timezone=eff_tz,
                birth_utc_offset=birth_utc_offset,
                birth_longitude=eff_lon,
                birth_latitude=eff_lat,
                birth_place=birth_place,
                use_true_solar_time=use_true_solar_time,
                anchor_dt=anchor_dt,
                window_start=window_start,
                window_end=window_end,
            )
            included.append(trad)

    observation_added = False
    for ev in life_events:
        ev_date_raw = ev.get("date")
        if not isinstance(ev_date_raw, str) or not ev_date_raw.strip():
            continue
        ev_date = parse_strict_date_text(ev_date_raw).isoformat()
        start_at = f"{ev_date}T00:00:00Z"
        end_at = f"{ev_date}T23:59:59.999999Z"
        if not overlaps_window(start_at, end_at, window_start, window_end):
            continue
        ev_label_raw = ev.get("label")
        ev_label = (
            ev_label_raw.strip()
            if isinstance(ev_label_raw, str) and ev_label_raw.strip()
            else None
        )
        ev_facts: dict[str, JsonValue] = {"date": ev_date}
        if ev_label is not None:
            ev_facts["label"] = ev_label
        events.append(
            {
                "at": start_at,
                "end_at": end_at,
                "tradition": "observation",
                "event_kind": "life_event",
                "title_fact": (
                    f"Life Event {ev_date}: {ev_label}"
                    if ev_label is not None
                    else f"Life Event {ev_date}"
                ),
                "facts": ev_facts,
            }
        )
        observation_added = True

    if earliest_birth_utc is not None:
        events = [
            ev
            for ev in events
            if ev["tradition"] == "observation"
            or (
                _to_utc_dt(str(ev["end_at"])) >= earliest_birth_utc
                if ev.get("end_at") is not None
                else _to_utc_dt(str(ev["at"])) >= earliest_birth_utc
            )
        ]

    events.sort(
        key=lambda ev: (
            _to_utc_dt(str(ev["at"])),
            str(ev["tradition"]),
            str(ev["event_kind"]),
            str(ev["title_fact"]),
        )
    )

    events_by_tradition: dict[str, JsonValue] = {t: 0 for t in included}
    if observation_added:
        events_by_tradition["observation"] = 0
    for ev in events:
        tr = str(ev["tradition"])
        events_by_tradition[tr] = int(cast(int, events_by_tradition.get(tr, 0))) + 1

    if not unavailable and not unavailable_fields:
        status: Literal["complete", "partial", "unavailable"] = "complete"
    elif included:
        status = "partial"
    else:
        status = "unavailable"

    requested_json: list[JsonValue] = list(requested)
    included_json: list[JsonValue] = list(included)
    events_json: list[JsonValue] = list(events)
    unavailable_json: list[JsonValue] = list(unavailable)
    tz_default_trads = [t for t in requested if t in {"bazi", "ziwei"}]
    boundary_flags: list[JsonValue] = []
    if not eff_tz and tz_default_trads:
        boundary_flags.append(
            f"timezone_defaulted_to_asia_shanghai:{','.join(tz_default_trads)}"
        )

    return {
        "status": status,
        "subject_profile": {
            "name": name or "未提供",
            "birth_date": f"{birth_year:04d}-{birth_month:02d}-{birth_day:02d}",
            "birth_time_unknown": birth_time_unknown,
            "gender": resolved_gender,
            "birth_place": birth_place or "未提供",
            "birth_timezone": eff_tz,
            "birth_longitude": eff_lon,
            "birth_latitude": eff_lat,
        },
        **(
            {"birth_time_window": {"window": list(birth_time_window)}}
            if birth_time_window is not None
            else {}
        ),
        "events": events_json,
        "coverage": {
            "requested_traditions": requested_json,
            "included_traditions": included_json,
            "unavailable_count": len(unavailable_json),
            "event_count": len(events_json),
            "events_by_tradition": events_by_tradition,
            "window_start_utc": ws_utc.isoformat().replace("+00:00", "Z"),
            "window_end_utc": we_utc.isoformat().replace("+00:00", "Z"),
            "birth_time_unknown": birth_time_unknown,
            **(
                {"birth_time_window": {"window": list(birth_time_window)}}
                if birth_time_window is not None
                else {}
            ),
            "gender": resolved_gender,
            **({"boundary_flags": boundary_flags} if boundary_flags else {}),
        },
        **(
            {"unavailable_fields": list[JsonValue](unavailable_fields)}
            if unavailable_fields
            else {}
        ),
        "unavailable_traditions": unavailable_json,
        "provenance": {
            "method_id": "cross_tradition_timeline_alignment_v1",
            "ordering_policy": "chronological_utc_then_tradition_kind_title",
            "timestamp_axis": "utc_iso8601",
        },
    }
