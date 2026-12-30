"""Shared birth primitives independent of any analysis response renderer."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any, Literal

from fatebridge.core.almanac import (
    BAZI_MONTH_START_TERMS,
    build_calendar_context,
    get_lunar_context,
    get_solar_terms_for_year,
    localize_datetime,
    lunar_supported_range_message,
)
from fatebridge.core.batch_cache import batch_cached, freeze_cache_value
from fatebridge.core.bazi.calendar import (
    BaZiCalendar,
    resolve_month_duty,
)
from fatebridge.core.bazi.policies import (
    ChangshengSchool,
    DutyProfile,
    ZiHourPolicy,
)
from fatebridge.core.bazi.strength import analyze_elements_and_structure
from fatebridge.core.birth_clock import birth_clock_input_receipt
from fatebridge.core.solar_time import (
    SOLAR_TIME_STRATEGY_APPARENT,
    NormalizedBirthTime,
    calculate_solar_time_adjustment,
    normalize_birth_time,
)
from fatebridge.utils.birth_input import Gender, PersonInfo
from fatebridge.utils.civil_clock import local_interval_preimages
from fatebridge.utils.civil_time import NominalClockLabel
from fatebridge.utils.data import Element
from fatebridge.utils.places import resolve_birth_place_context
from fatebridge.utils.timezones import (
    format_utc_offset,
    local_clock_instants,
    parse_timezone_name,
)


@dataclass(frozen=True)
class BirthComputationContext:
    """Shared deterministic birth-computation primitives for downstream services."""

    person: PersonInfo
    normalized_birth_time: NormalizedBirthTime
    birth_pillars: dict[str, tuple[str, str]]
    birth_calendar_context: dict[str, Any]
    element_analysis: dict[str, Any]
    original_element_counts: dict[Element, float]
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23"
    changsheng_school: ChangshengSchool = "fire_earth_same_palace"
    duty_profile: DutyProfile = "sanming"
    intra_month_duty: dict[str, Any] | None = None
    coverage: dict[str, Any] | None = None
    candidate_three_pillars: tuple[dict[str, tuple[str, str]], ...] = ()
    window_bounds: tuple[str, str] | None = None


def build_person_info(
    *,
    name: str | None,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int | None,
    birth_time_unknown: bool,
    birth_minute: int,
    birth_second: int | None,
    gender: Gender,
    birth_place: str | None,
    birth_timezone: str | None,
    birth_utc_offset: str | None,
    birth_longitude: float | None,
    use_true_solar_time: bool,
    true_solar_explicit: bool,
) -> PersonInfo:
    """Build a validated PersonInfo from normalized birth clock and location inputs."""
    payload: dict[str, object] = {
        "name": name or "未提供",
        "birth_year": birth_year,
        "birth_month": birth_month,
        "birth_day": birth_day,
        "birth_hour": None if birth_time_unknown else birth_hour,
        "birth_time_unknown": birth_time_unknown,
        "gender": gender or "unknown",
        "birth_place": birth_place or "未提供",
        "birth_timezone": birth_timezone,
        "birth_utc_offset": birth_utc_offset,
        "birth_longitude": birth_longitude,
        "use_true_solar_time": use_true_solar_time,
        "true_solar_explicit": true_solar_explicit,
    }
    if not birth_time_unknown:
        payload["birth_minute"] = birth_minute
        if birth_second is not None:
            payload["birth_second"] = birth_second
    return PersonInfo.model_validate(payload)


def _append_day_pillar_segment(
    segments: list[tuple[str, str, str]], label: str, pillar: str
) -> None:
    """Extend the trailing segment when the day pillar matches, else append a new one."""
    if not segments or segments[-1][2] != pillar:
        segments.append((label, label, pillar))
    else:
        start_label, _, _ = segments[-1]
        segments[-1] = (start_label, label, pillar)


def _compute_solar_or_civil_four_pillars(
    local_dt: datetime,
    timezone_name: str,
    *,
    zi_hour_policy: ZiHourPolicy,
    longitude: float | None,
    use_true_solar_time: bool,
    solar_time_strategy: str,
) -> dict[str, tuple[str, str]]:
    """Compute four pillars at a local instant, applying true solar time when enabled."""
    if use_true_solar_time and longitude is not None:
        adj = calculate_solar_time_adjustment(
            local_dt, timezone_name, longitude, strategy=solar_time_strategy
        )
        solar_naive = local_dt.replace(tzinfo=None) + timedelta(
            minutes=adj["total_correction_minutes"]
        )
        return BaZiCalendar.get_four_pillars(
            solar_naive,
            timezone_name=timezone_name,
            civil_datetime=local_dt,
            zi_hour_policy=zi_hour_policy,
        )
    return BaZiCalendar.get_four_pillars(
        local_dt,
        timezone_name=timezone_name,
        civil_datetime=local_dt,
        zi_hour_policy=zi_hour_policy,
    )


def _collect_birth_day_jie_terms(
    birth_date_obj: date, timezone_name: str
) -> tuple[list[datetime], list[tuple[str, datetime]]]:
    """Return all BaZi month-start Jie terms falling on `birth_date_obj`."""
    moments: list[datetime] = []
    terms: list[tuple[str, datetime]] = []
    for term in get_solar_terms_for_year(birth_date_obj.year, timezone_name):
        if not term.has_defined_local_clock:
            continue
        if term.moment.date() == birth_date_obj and term.name in BAZI_MONTH_START_TERMS:
            moments.append(term.moment)
            terms.append((term.name, term.moment))
    return moments, terms


def _solar_day_pillar_segments(
    birth_date_obj: date,
    timezone_name: str,
    longitude: float,
    *,
    zi_hour_policy: ZiHourPolicy,
    solar_time_strategy: str,
) -> tuple[list[tuple[str, str, str]], str]:
    """Sweep civil minutes of birth_date_obj under true solar time to find all reachable day pillars."""
    tzinfo = parse_timezone_name(timezone_name)
    day_start_naive = datetime(
        birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, 0, 0, 0
    )
    next_day_naive = day_start_naive + timedelta(days=1)
    preimages = local_interval_preimages(day_start_naive, next_day_naive, tzinfo)

    def _pillar_at(local_dt: datetime) -> str:
        adj = calculate_solar_time_adjustment(
            local_dt, timezone_name, longitude, strategy=solar_time_strategy
        )
        solar_naive = local_dt.replace(tzinfo=None) + timedelta(
            minutes=adj["total_correction_minutes"]
        )
        return "".join(
            BaZiCalendar.calculate_day_pillar(
                solar_naive.year,
                solar_naive.month,
                solar_naive.day,
                hour=solar_naive.hour,
                zi_hour_policy=zi_hour_policy,
            )
        )

    minute_points: list[tuple[datetime, str]] = []
    for utc_start, utc_end in preimages:
        start_dt = utc_start.as_datetime()
        end_dt = utc_end.as_datetime()
        assert start_dt is not None and end_dt is not None
        total_mins = max(1, int((end_dt - start_dt).total_seconds() // 60))
        step_hours = list(range(0, total_mins, 60))
        if (total_mins - 1) not in step_hours:
            step_hours.append(total_mins - 1)
        coarse_pillars: dict[int, str] = {}
        for m in step_hours:
            local_dt = (start_dt + timedelta(minutes=m)).astimezone(tzinfo)
            coarse_pillars[m] = _pillar_at(local_dt)

        for idx in range(len(step_hours)):
            m0 = step_hours[idx]
            p0 = coarse_pillars[m0]
            if idx + 1 >= len(step_hours):
                local_dt = (start_dt + timedelta(minutes=m0)).astimezone(tzinfo)
                minute_points.append((local_dt, p0))
                break
            m1 = step_hours[idx + 1]
            p1 = coarse_pillars[m1]
            if p0 == p1:
                for m in range(m0, m1):
                    local_dt = (start_dt + timedelta(minutes=m)).astimezone(tzinfo)
                    minute_points.append((local_dt, p0))
            else:
                for m in range(m0, m1):
                    local_dt = (start_dt + timedelta(minutes=m)).astimezone(tzinfo)
                    minute_points.append((local_dt, _pillar_at(local_dt)))
        last_second_dt = (end_dt - timedelta(seconds=1)).astimezone(tzinfo)
        if last_second_dt >= start_dt.astimezone(tzinfo):
            minute_points.append((last_second_dt, _pillar_at(last_second_dt)))

    segments: list[tuple[str, str, str]] = []
    anchor_dt = datetime(
        birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, 12, 0, 0
    )
    anchor_local = localize_datetime(anchor_dt, timezone_name)
    anchor_pillar = _pillar_at(anchor_local)

    for local_dt, pillar in minute_points:
        _append_day_pillar_segment(segments, local_dt.strftime("%H:%M"), pillar)
    return segments, anchor_pillar


def _three_pillars_at_local_instant(
    local_dt: datetime,
    timezone_name: str,
    *,
    zi_hour_policy: ZiHourPolicy,
    longitude: float | None,
    use_true_solar_time: bool,
    solar_time_strategy: str,
) -> dict[str, tuple[str, str]]:
    raw = _compute_solar_or_civil_four_pillars(
        local_dt,
        timezone_name,
        zi_hour_policy=zi_hour_policy,
        longitude=longitude,
        use_true_solar_time=use_true_solar_time,
        solar_time_strategy=solar_time_strategy,
    )
    return {pos: raw[pos] for pos in ("year", "month", "day")}


def _append_solar_day_boundary_probes(
    probes: list[datetime],
    spans_utc: list[tuple[datetime, datetime]],
    zone: tzinfo,
    timezone_name: str,
    *,
    zi_hour_policy: ZiHourPolicy,
    longitude: float,
    solar_time_strategy: str,
) -> None:
    def _day_p_at(dt: datetime) -> str:
        return "".join(
            _three_pillars_at_local_instant(
                dt,
                timezone_name,
                zi_hour_policy=zi_hour_policy,
                longitude=longitude,
                use_true_solar_time=True,
                solar_time_strategy=solar_time_strategy,
            )["day"]
        )

    for s_utc, e_utc in spans_utc:
        last_closed = e_utc - timedelta(seconds=1)
        coarse: list[datetime] = [s_utc]
        cur = s_utc + timedelta(minutes=10)
        while cur < last_closed:
            coarse.append(cur)
            cur += timedelta(minutes=10)
        coarse.append(last_closed)
        prev_pt = coarse[0]
        prev_dp = _day_p_at(prev_pt.astimezone(zone))
        probes.append(prev_pt.astimezone(zone))
        for nxt_pt in coarse[1:]:
            nxt_local = nxt_pt.astimezone(zone)
            nxt_dp = _day_p_at(nxt_local)
            if nxt_dp != prev_dp:
                step = prev_pt.replace(second=0, microsecond=0) + timedelta(minutes=1)
                limit = nxt_pt.replace(second=0, microsecond=0)
                while step <= limit:
                    if s_utc <= step <= last_closed:
                        probes.append(step.astimezone(zone))
                    step += timedelta(minutes=1)
            probes.append(nxt_local)
            prev_pt, prev_dp = nxt_pt, nxt_dp


def _window_civil_probes(
    birth_date_obj: date,
    timezone_name: str,
    window_bounds: tuple[str, str],
    *,
    zi_hour_policy: ZiHourPolicy,
    longitude: float | None,
    use_true_solar_time: bool,
    solar_time_strategy: str,
    jie_moments: list[datetime],
) -> tuple[list[datetime], datetime, list[datetime], list[tuple[str, str, str]] | None]:
    """Build DST-safe probe instants strictly inside [start_hm, end_hm]."""
    from fatebridge.utils.birth_time_window import parse_hhmm_minutes

    tzinfo = parse_timezone_name(timezone_name)
    start_hm, end_hm = window_bounds
    start_min = parse_hhmm_minutes(start_hm)
    end_min = parse_hhmm_minutes(end_hm)
    sh, sm = divmod(start_min, 60)
    if start_min == end_min:
        win_start_naive = datetime(
            birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, sh, sm, 0
        )
        point_instants = local_clock_instants(win_start_naive, tzinfo)
        probes: list[datetime] = list(point_instants)
        if not probes:
            probes.append(localize_datetime(win_start_naive, timezone_name))
        anchor_local = probes[len(probes) // 2]
        filtered_jie: list[datetime] = []
        solar_segments: list[tuple[str, str, str]] | None = None
        if use_true_solar_time and longitude is not None:
            dp = "".join(
                _three_pillars_at_local_instant(
                    anchor_local,
                    timezone_name,
                    zi_hour_policy=zi_hour_policy,
                    longitude=longitude,
                    use_true_solar_time=True,
                    solar_time_strategy=solar_time_strategy,
                )["day"]
            )
            lbl = anchor_local.strftime("%H:%M")
            solar_segments = [(lbl, lbl, dp)]
        return probes, anchor_local, filtered_jie, solar_segments

    win_start_naive = datetime(
        birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, sh, sm, 0
    )
    end_excl_naive = datetime(
        birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, 0, 0, 0
    ) + timedelta(minutes=end_min + 1)
    preimages = local_interval_preimages(win_start_naive, end_excl_naive, tzinfo)
    spans_utc: list[tuple[datetime, datetime]] = []
    probes = []
    for utc_start, utc_end in preimages:
        s_dt = utc_start.as_datetime()
        e_dt = utc_end.as_datetime()
        assert s_dt is not None and e_dt is not None and e_dt > s_dt
        spans_utc.append((s_dt.astimezone(timezone.utc), e_dt.astimezone(timezone.utc)))
        probes.append(s_dt.astimezone(tzinfo))
        probes.append((e_dt - timedelta(seconds=1)).astimezone(tzinfo))

    mid_min = (start_min + end_min) // 2
    mh, mm = divmod(mid_min, 60)
    anchor_local = localize_datetime(
        datetime(
            birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, mh, mm, 0
        ),
        timezone_name,
    )
    if spans_utc:
        min_utc = min(s for s, _ in spans_utc)
        max_utc = max(e for _, e in spans_utc)
        if not (min_utc <= anchor_local.astimezone(timezone.utc) < max_utc):
            anchor_local = probes[len(probes) // 2]
        filtered_jie = [
            jm
            for jm in jie_moments
            if any(s <= jm.astimezone(timezone.utc) < e for s, e in spans_utc)
        ]
    else:
        probes.append(anchor_local)
        filtered_jie = list(jie_moments)
    probes.append(anchor_local)

    for jm in filtered_jie:
        before = jm - timedelta(seconds=1)
        if any(s <= before.astimezone(timezone.utc) < e for s, e in spans_utc):
            probes.append(before)
        probes.append(jm)
        after = jm + timedelta(microseconds=1)
        if any(s <= after.astimezone(timezone.utc) < e for s, e in spans_utc):
            probes.append(after)

    if use_true_solar_time and longitude is not None:
        _append_solar_day_boundary_probes(
            probes,
            spans_utc,
            tzinfo,
            timezone_name,
            zi_hour_policy=zi_hour_policy,
            longitude=longitude,
            solar_time_strategy=solar_time_strategy,
        )
    else:
        for hh, mm, ss in ((22, 59, 59), (23, 0, 0)):
            tot = hh * 60 + mm
            if start_min <= tot <= end_min:
                for inst in local_clock_instants(
                    datetime(
                        birth_date_obj.year,
                        birth_date_obj.month,
                        birth_date_obj.day,
                        hh,
                        mm,
                        ss,
                    ),
                    tzinfo,
                ):
                    probes.append(inst)

    deduped_probes = {dt.astimezone(timezone.utc): dt for dt in probes}
    probes = [deduped_probes[k] for k in sorted(deduped_probes)]
    solar_segments = None
    if use_true_solar_time and longitude is not None:
        solar_segments = []
        for dt in probes:
            cand = _three_pillars_at_local_instant(
                dt,
                timezone_name,
                zi_hour_policy=zi_hour_policy,
                longitude=longitude,
                use_true_solar_time=True,
                solar_time_strategy=solar_time_strategy,
            )
            _append_day_pillar_segment(
                solar_segments, dt.strftime("%H:%M"), "".join(cand["day"])
            )
    return probes, anchor_local, filtered_jie, solar_segments


def _collect_three_pillar_candidates(
    birth_date_obj: date,
    timezone_name: str,
    *,
    zi_hour_policy: ZiHourPolicy,
    longitude: float | None,
    use_true_solar_time: bool,
    solar_time_strategy: str,
    jie_moments: list[datetime],
    solar_segments: list[tuple[str, str, str]] | None,
    explicit_probes: list[datetime] | None = None,
    explicit_anchor: datetime | None = None,
) -> tuple[
    tuple[dict[str, tuple[str, str]], ...],
    dict[str, tuple[str, str]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    if explicit_probes is not None and explicit_anchor is not None:
        probes = list(explicit_probes)
        anchor_local = explicit_anchor
    else:
        tzinfo = parse_timezone_name(timezone_name)
        day_start_naive = datetime(
            birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, 0, 0, 0
        )
        preimages = local_interval_preimages(
            day_start_naive, day_start_naive + timedelta(days=1), tzinfo
        )
        probes = []
        for utc_start, utc_end in preimages:
            s_dt = utc_start.as_datetime()
            e_dt = utc_end.as_datetime()
            assert s_dt is not None and e_dt is not None
            probes.append(s_dt.astimezone(tzinfo))
            probes.append((e_dt - timedelta(seconds=1)).astimezone(tzinfo))

        anchor_local = localize_datetime(
            datetime(
                birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, 12, 0, 0
            ),
            timezone_name,
        )
        probes.append(anchor_local)

        for jm in jie_moments:
            before = jm - timedelta(seconds=1)
            if before.date() == birth_date_obj:
                probes.append(before)
            probes.append(jm)

        if solar_segments:
            for start_label, end_label, _ in solar_segments:
                for hhmm in (start_label, end_label):
                    hh, mm = (int(part) for part in hhmm.split(":"))
                    probes.append(
                        localize_datetime(
                            datetime(
                                birth_date_obj.year,
                                birth_date_obj.month,
                                birth_date_obj.day,
                                hh,
                                mm,
                                0,
                            ),
                            timezone_name,
                        )
                    )
        else:
            for hh, mm, ss in ((22, 59, 59), (23, 0, 0)):
                probes.append(
                    localize_datetime(
                        datetime(
                            birth_date_obj.year,
                            birth_date_obj.month,
                            birth_date_obj.day,
                            hh,
                            mm,
                            ss,
                        ),
                        timezone_name,
                    )
                )

    probes.sort(key=lambda dt: dt.astimezone(timezone.utc))

    anchor_pillars = _three_pillars_at_local_instant(
        anchor_local,
        timezone_name,
        zi_hour_policy=zi_hour_policy,
        longitude=longitude,
        use_true_solar_time=use_true_solar_time,
        solar_time_strategy=solar_time_strategy,
    )
    anchor_key = (
        anchor_pillars["year"],
        anchor_pillars["month"],
        anchor_pillars["day"],
    )

    seen_combos: dict[
        tuple[tuple[str, str], tuple[str, str], tuple[str, str]],
        dict[str, tuple[str, str]],
    ] = {}
    seen_years: list[str] = []
    seen_months: list[str] = []
    for probe in probes:
        cand = _three_pillars_at_local_instant(
            probe,
            timezone_name,
            zi_hour_policy=zi_hour_policy,
            longitude=longitude,
            use_true_solar_time=use_true_solar_time,
            solar_time_strategy=solar_time_strategy,
        )
        key = (cand["year"], cand["month"], cand["day"])
        if key not in seen_combos:
            seen_combos[key] = cand
        y_str = "".join(cand["year"])
        m_str = "".join(cand["month"])
        if y_str not in seen_years:
            seen_years.append(y_str)
        if m_str not in seen_months:
            seen_months.append(m_str)

    anchor_year_str = "".join(anchor_pillars["year"])
    anchor_month_str = "".join(anchor_pillars["month"])
    year_candidates = [
        {"pillar": y, "selected_as_anchor": y == anchor_year_str} for y in seen_years
    ]
    month_candidates = [
        {"pillar": m, "selected_as_anchor": m == anchor_month_str} for m in seen_months
    ]
    three_candidates = [
        {
            "year": "".join(c["year"]),
            "month": "".join(c["month"]),
            "day": "".join(c["day"]),
            "selected_as_anchor": k == anchor_key,
        }
        for k, c in seen_combos.items()
    ]
    return (
        tuple(seen_combos.values()),
        anchor_pillars,
        year_candidates,
        month_candidates,
        three_candidates,
    )


def _record_jie_boundary_warnings(
    birth_date_obj: date,
    all_jie_terms: list[tuple[str, datetime]],
    boundary_warnings: list[str],
    boundary_sensitive: list[str],
    *,
    active_jie_set: set[datetime] | None = None,
    window_bounds: tuple[str, str] | None = None,
) -> None:
    for tname, tmom in all_jie_terms:
        if active_jie_set is not None and tmom not in active_jie_set:
            continue
        scope_label = "年/月柱" if tname == "立春" else "月柱"
        reason = (
            f"在窗口 {window_bounds[0]}–{window_bounds[1]} 内"
            if window_bounds is not None
            else "因出生时辰未知，"
        )
        boundary_warnings.append(
            f"出生公历日 {birth_date_obj.isoformat()} 当日交节「{tname}」（{tmom.strftime('%H:%M:%S')}），"
            f"{reason}{scope_label}归属存在跨节边界敏感性。"
        )
        if tname == "立春":
            for pos in ("year", "month"):
                if pos not in boundary_sensitive:
                    boundary_sensitive.append(pos)
        elif "month" not in boundary_sensitive:
            boundary_sensitive.append("month")


def _resolve_day_pillar_boundary_candidates(
    birth_date_obj: date,
    timezone_name: str,
    *,
    zi_hour_policy: ZiHourPolicy,
    longitude: float | None,
    use_true_solar_time: bool,
    solar_time_strategy: str,
    window_bounds: tuple[str, str] | None,
    explicit_probes: list[datetime] | None,
    explicit_anchor: datetime | None,
    boundary_warnings: list[str],
    boundary_sensitive: list[str],
) -> tuple[list[dict[str, Any]] | None, list[tuple[str, str, str]] | None]:
    if window_bounds is not None:
        if explicit_probes is None:
            return None, None
        win_day_pillars: list[tuple[str, str, str]] = []
        for dt in explicit_probes:
            cand = _three_pillars_at_local_instant(
                dt,
                timezone_name,
                zi_hour_policy=zi_hour_policy,
                longitude=longitude,
                use_true_solar_time=use_true_solar_time,
                solar_time_strategy=solar_time_strategy,
            )
            _append_day_pillar_segment(
                win_day_pillars, dt.strftime("%H:%M"), "".join(cand["day"])
            )
        if len({p for _, _, p in win_day_pillars}) <= 1:
            return None, None
        if "day" not in boundary_sensitive:
            boundary_sensitive.append("day")
        assert explicit_anchor is not None
        anchor_dp = "".join(
            _three_pillars_at_local_instant(
                explicit_anchor,
                timezone_name,
                zi_hour_policy=zi_hour_policy,
                longitude=longitude,
                use_true_solar_time=use_true_solar_time,
                solar_time_strategy=solar_time_strategy,
            )["day"]
        )
        return (
            [
                {
                    "pillar": pillar,
                    "clock_window": f"{s_lbl}-{e_lbl}",
                    "selected_as_anchor": pillar == anchor_dp,
                }
                for s_lbl, e_lbl, pillar in win_day_pillars
            ],
            None,
        )

    if use_true_solar_time and longitude is not None:
        segments, anchor_pillar = _solar_day_pillar_segments(
            birth_date_obj,
            timezone_name,
            longitude,
            zi_hour_policy=zi_hour_policy,
            solar_time_strategy=solar_time_strategy,
        )
        if len({p for _, _, p in segments}) <= 1:
            return None, segments
        if "day" not in boundary_sensitive:
            boundary_sensitive.append("day")
        day_pillar_candidates = [
            {
                "pillar": pillar,
                "clock_window": f"{start_label}-{end_label}",
                "selected_as_anchor": pillar == anchor_pillar,
            }
            for start_label, end_label, pillar in segments
        ]
        cand_summary = "；".join(
            f"{item['clock_window']} 为「{item['pillar']}」"
            for item in day_pillar_candidates
        )
        boundary_warnings.append(
            f"在真太阳时（经度 {longitude:.4f}°）与早晚子时口径 {zi_hour_policy} 下，"
            f"出生日 {birth_date_obj.isoformat()} 的日柱随出生钟时变化：{cand_summary}；"
            f"正午 12:00 锚点当前选用「{anchor_pillar}」。"
        )
        return day_pillar_candidates, segments

    day_before_23 = "".join(
        BaZiCalendar.calculate_day_pillar(
            birth_date_obj.year,
            birth_date_obj.month,
            birth_date_obj.day,
            hour=12,
            zi_hour_policy=zi_hour_policy,
        )
    )
    day_at_23 = "".join(
        BaZiCalendar.calculate_day_pillar(
            birth_date_obj.year,
            birth_date_obj.month,
            birth_date_obj.day,
            hour=23,
            zi_hour_policy=zi_hour_policy,
        )
    )
    dst_prior_day_pillar: str | None = None
    midnight_dst_shift = timedelta(0)
    if use_true_solar_time:
        try:
            midnight_local = localize_datetime(
                datetime(
                    birth_date_obj.year,
                    birth_date_obj.month,
                    birth_date_obj.day,
                    0,
                    0,
                ),
                timezone_name,
            )
            dst_delta = midnight_local.dst()
            if dst_delta and dst_delta > timedelta(0):
                midnight_dst_shift = dst_delta
                std_midnight = midnight_local - dst_delta
                if std_midnight.date() < birth_date_obj:
                    dst_prior_day_pillar = "".join(
                        BaZiCalendar.calculate_day_pillar(
                            std_midnight.year,
                            std_midnight.month,
                            std_midnight.day,
                            hour=std_midnight.hour,
                            zi_hour_policy=zi_hour_policy,
                        )
                    )
        except (ValueError, LookupError):
            dst_prior_day_pillar = None

    if dst_prior_day_pillar is not None and dst_prior_day_pillar != day_before_23:
        if "day" not in boundary_sensitive:
            boundary_sensitive.append("day")
        shift_mins = int(midnight_dst_shift.total_seconds() // 60)
        cutoff_end = (
            datetime(2000, 1, 1, 0, 0) + midnight_dst_shift - timedelta(minutes=1)
        ).strftime("%H:%M")
        boundary_warnings.append(
            f"出生日 {birth_date_obj.isoformat()} 处于时区 {timezone_name} 夏令时期间"
            f"（拨快 {shift_mins} 分钟），且未提供出生地经度无法做真太阳时日界精算："
            f"凌晨 00:00–{cutoff_end} 扣除夏令时后落入前一日「{dst_prior_day_pillar}」，"
            f"其后为「{day_before_23}」；请补充出生地或 birth_longitude 以确定是否跨日。"
        )
        day_pillar_candidates = [
            {
                "pillar": dst_prior_day_pillar,
                "clock_window": f"00:00-{cutoff_end}",
                "selected_as_anchor": False,
            },
            {
                "pillar": day_before_23,
                "clock_window": (
                    f"{(datetime(2000, 1, 1, 0, 0) + midnight_dst_shift).strftime('%H:%M')}-22:59"
                ),
                "selected_as_anchor": True,
            },
        ]
        if day_at_23 != day_before_23:
            day_pillar_candidates.append(
                {
                    "pillar": day_at_23,
                    "clock_window": "23:00-23:59",
                    "selected_as_anchor": False,
                }
            )
        return day_pillar_candidates, None

    if day_before_23 != day_at_23:
        if "day" not in boundary_sensitive:
            boundary_sensitive.append("day")
        boundary_warnings.append(
            f"在当前早晚子时口径 {zi_hour_policy} 下，出生日 {birth_date_obj.isoformat()} 的日柱于 23:00 换日："
            f"00:00–22:59 为「{day_before_23}」，23:00–23:59 为「{day_at_23}」；"
            f"正午 12:00 锚点当前选用「{day_before_23}」，若实际生于 23:00 及以后请改按「{day_at_23}」核对或切换晚子时流派。"
        )
        return (
            [
                {
                    "pillar": day_before_23,
                    "clock_window": "00:00-22:59",
                    "selected_as_anchor": True,
                },
                {
                    "pillar": day_at_23,
                    "clock_window": "23:00-23:59",
                    "selected_as_anchor": False,
                },
            ],
            None,
        )
    return None, None


def _collect_lunar_date_candidates(
    birth_date_obj: date,
    timezone_name: str,
    explicit_probes: list[datetime] | None,
) -> list[dict[str, Any]] | None:
    utc8_zone = timezone(timedelta(hours=8))
    if explicit_probes:
        day_start_utc8 = explicit_probes[0].astimezone(utc8_zone)
        day_end_utc8 = explicit_probes[-1].astimezone(utc8_zone)
    else:
        day_start_utc8 = localize_datetime(
            datetime(
                birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, 0, 0, 0
            ),
            timezone_name,
        ).astimezone(utc8_zone)
        day_end_utc8 = localize_datetime(
            datetime(
                birth_date_obj.year,
                birth_date_obj.month,
                birth_date_obj.day,
                23,
                59,
                59,
            ),
            timezone_name,
        ).astimezone(utc8_zone)
    if day_start_utc8.date() == day_end_utc8.date():
        return None
    lunar_start = get_lunar_context(
        NominalClockLabel.from_local_datetime(day_start_utc8),
        timezone_name="+08:00",
        civil_datetime=day_start_utc8,
        hour_unknown=True,
    )
    lunar_end = get_lunar_context(
        NominalClockLabel.from_local_datetime(day_end_utc8),
        timezone_name="+08:00",
        civil_datetime=day_end_utc8,
        hour_unknown=True,
    )
    candidates = [
        {
            "utc8_solar_date": u_dt.date().isoformat(),
            "lunar_year": l_ctx["year"],
            "lunar_month": l_ctx["month"],
            "lunar_day": l_ctx["day"],
            "is_leap_month": l_ctx["is_leap_month"],
            "display": l_ctx["display"],
        }
        for l_ctx, u_dt in ((lunar_start, day_start_utc8), (lunar_end, day_end_utc8))
        if isinstance(l_ctx, dict)
    ]
    if len(candidates) == 2 and (
        candidates[0]["display"] != candidates[1]["display"]
        or candidates[0]["lunar_year"] != candidates[1]["lunar_year"]
    ):
        return candidates
    return None


def _build_unknown_hour_coverage_and_candidates(
    birth_date_obj: date,
    timezone_name: str,
    *,
    mode: Literal["three_pillars_hour_unknown", "date_only_hour_unknown"],
    omitted_components: list[str],
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    longitude: float | None = None,
    use_true_solar_time: bool = False,
    solar_time_strategy: str = SOLAR_TIME_STRATEGY_APPARENT,
    window_bounds: tuple[str, str] | None = None,
) -> tuple[dict[str, Any], tuple[dict[str, tuple[str, str]], ...]]:
    """Build honest coverage plus reachable candidate 3-pillars from one sweep."""
    boundary_warnings: list[str] = []
    boundary_sensitive: list[str] = []
    all_jie_moments, all_jie_terms = _collect_birth_day_jie_terms(
        birth_date_obj, timezone_name
    )

    explicit_probes: list[datetime] | None = None
    explicit_anchor: datetime | None = None
    solar_segments: list[tuple[str, str, str]] | None = None
    if window_bounds is not None:
        explicit_probes, explicit_anchor, jie_moments, solar_segments = (
            _window_civil_probes(
                birth_date_obj,
                timezone_name,
                window_bounds,
                zi_hour_policy=zi_hour_policy,
                longitude=longitude,
                use_true_solar_time=use_true_solar_time,
                solar_time_strategy=solar_time_strategy,
                jie_moments=all_jie_moments,
            )
        )
        _record_jie_boundary_warnings(
            birth_date_obj,
            all_jie_terms,
            boundary_warnings,
            boundary_sensitive,
            active_jie_set=set(jie_moments),
            window_bounds=window_bounds,
        )
    else:
        jie_moments = all_jie_moments
        _record_jie_boundary_warnings(
            birth_date_obj,
            all_jie_terms,
            boundary_warnings,
            boundary_sensitive,
        )
    if mode == "date_only_hour_unknown":
        lunar = get_lunar_context(
            datetime(
                birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, 12, 0
            ),
            timezone_name=timezone_name,
        )
        if (
            isinstance(lunar, dict)
            and lunar.get("month") == 1
            and lunar.get("day") == 1
        ):
            boundary_warnings.append(
                f"出生公历日 {birth_date_obj.isoformat()} 为农历正月初一，时辰/零点换日临界处农历年份需核对出生时段。"
            )
            if "year" not in boundary_sensitive:
                boundary_sensitive.append("year")
        payload: dict[str, Any] = {
            "mode": mode,
            "known_pillars": [],
            "omitted_components": omitted_components,
            "reference_clock_policy": "civil_noon_12_00_anchor_for_calendar_lookup_only",
            "boundary_warnings": boundary_warnings,
        }
        if boundary_sensitive:
            payload["boundary_sensitive_pillars"] = boundary_sensitive
        return payload, ()

    day_pillar_candidates, resolved_solar_segments = (
        _resolve_day_pillar_boundary_candidates(
            birth_date_obj,
            timezone_name,
            zi_hour_policy=zi_hour_policy,
            longitude=longitude,
            use_true_solar_time=use_true_solar_time,
            solar_time_strategy=solar_time_strategy,
            window_bounds=window_bounds,
            explicit_probes=explicit_probes,
            explicit_anchor=explicit_anchor,
            boundary_warnings=boundary_warnings,
            boundary_sensitive=boundary_sensitive,
        )
    )
    if resolved_solar_segments is not None:
        solar_segments = resolved_solar_segments

    (
        candidate_tuples,
        _,
        year_pillar_candidates,
        month_pillar_candidates,
        three_pillar_candidates,
    ) = _collect_three_pillar_candidates(
        birth_date_obj,
        timezone_name,
        zi_hour_policy=zi_hour_policy,
        longitude=longitude,
        use_true_solar_time=use_true_solar_time,
        solar_time_strategy=solar_time_strategy,
        jie_moments=jie_moments,
        solar_segments=solar_segments,
        explicit_probes=explicit_probes,
        explicit_anchor=explicit_anchor,
    )
    if len(year_pillar_candidates) > 1 and "year" not in boundary_sensitive:
        boundary_sensitive.append("year")
    if len(month_pillar_candidates) > 1 and "month" not in boundary_sensitive:
        boundary_sensitive.append("month")

    lunar_date_candidates = _collect_lunar_date_candidates(
        birth_date_obj, timezone_name, explicit_probes
    )

    computed_pillars = ["year", "month", "day"]
    boundary_sensitive_pillars = [
        p for p in ("year", "month", "day") if p in boundary_sensitive
    ]
    known_pillars = [p for p in ("year", "month", "day") if p not in boundary_sensitive]
    coverage: dict[str, Any] = {
        "mode": mode,
        "computed_pillars": computed_pillars,
        "known_pillars": known_pillars,
        "boundary_sensitive_pillars": boundary_sensitive_pillars,
        "omitted_components": omitted_components,
        "reference_clock_policy": "civil_noon_12_00_anchor_for_calendar_lookup_only",
        "boundary_warnings": boundary_warnings,
    }
    if year_pillar_candidates and len(year_pillar_candidates) > 1:
        coverage["year_pillar_candidates"] = year_pillar_candidates
    if month_pillar_candidates and len(month_pillar_candidates) > 1:
        coverage["month_pillar_candidates"] = month_pillar_candidates
    if day_pillar_candidates is not None:
        coverage["day_pillar_candidates"] = day_pillar_candidates
    if len(three_pillar_candidates) > 1:
        coverage["three_pillar_candidates"] = three_pillar_candidates
    if lunar_date_candidates is not None:
        coverage["lunar_date_candidates"] = lunar_date_candidates
    return coverage, candidate_tuples


def build_unknown_hour_coverage(
    birth_date_obj: date,
    timezone_name: str,
    *,
    mode: Literal["three_pillars_hour_unknown", "date_only_hour_unknown"],
    omitted_components: list[str],
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    longitude: float | None = None,
    use_true_solar_time: bool = False,
    solar_time_strategy: str = SOLAR_TIME_STRATEGY_APPARENT,
) -> dict[str, Any]:
    """Build honest coverage and solar-term / late-zi / lunar-new-year boundary warnings."""
    coverage, _ = _build_unknown_hour_coverage_and_candidates(
        birth_date_obj,
        timezone_name,
        mode=mode,
        omitted_components=omitted_components,
        zi_hour_policy=zi_hour_policy,
        longitude=longitude,
        use_true_solar_time=use_true_solar_time,
        solar_time_strategy=solar_time_strategy,
    )
    return coverage


def _birth_context_cache_key(
    person: PersonInfo,
    *,
    field_prefix: str = "",
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
    window_bounds: tuple[str, str] | None = None,
) -> tuple[object, ...]:
    return (
        freeze_cache_value(person.model_dump(mode="json")),
        tuple(sorted(person.model_fields_set)),
        field_prefix,
        zi_hour_policy,
        changsheng_school,
        duty_profile,
        window_bounds,
    )


def apply_civil_utc8_lunar_calendar(
    calendar_context: dict[str, Any],
    *,
    civil_datetime: datetime,
    timezone_name: str,
    pillars: dict[str, tuple[str, str]] | None = None,
    hour_unknown: bool = False,
) -> dict[str, Any]:
    """Compute lunar_calendar from civil UTC+8 date per GB/T 33661-2017."""
    try:
        aware_civil = localize_datetime(civil_datetime, timezone_name)
        utc8_civil = aware_civil.astimezone(timezone(timedelta(hours=8)))
    except OverflowError:
        lunar_context = None
    else:
        utc8_label = NominalClockLabel.from_local_datetime(utc8_civil)
        lunar_context = get_lunar_context(
            utc8_label,
            timezone_name="+08:00",
            label_timezone="+08:00",
            seasonal_timezone=timezone_name,
            pillars=pillars,
            civil_datetime=aware_civil,
            hour_unknown=hour_unknown,
        )
    calendar_context["lunar_calendar"] = lunar_context
    lunar_support = calendar_context["lunar_calendar_support"]
    lunar_support["supported"] = lunar_context is not None
    if lunar_context is None:
        lunar_support["reason"] = lunar_supported_range_message()
    else:
        lunar_support.pop("reason", None)
    return calendar_context


@batch_cached(
    "bazi.build_birth_computation_context",
    _birth_context_cache_key,
    copy_result=True,
)
def build_birth_computation_context(
    person: PersonInfo,
    *,
    field_prefix: str = "",
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
    window_bounds: tuple[str, str] | None = None,
) -> BirthComputationContext:
    """Build the shared birth context once so downstream services can reuse it."""
    eff_person = person
    if window_bounds is not None and bool(getattr(person, "birth_time_unknown", False)):
        from fatebridge.utils.birth_time_window import parse_hhmm_minutes

        s_min = parse_hhmm_minutes(window_bounds[0])
        e_min = parse_hhmm_minutes(window_bounds[1])
        mid_min = (s_min + e_min) // 2
        tz_name = (
            person.birth_timezone
            or (
                resolve_birth_place_context(person.birth_place).timezone
                if person.birth_place
                else None
            )
            or "Asia/Shanghai"
        )
        zone = parse_timezone_name(tz_name)
        chosen_min = mid_min
        chosen_offset = person.birth_utc_offset
        probe_order = [mid_min] + [m for m in range(s_min, e_min + 1) if m != mid_min]
        for cand_min in probe_order:
            ch, cm = divmod(cand_min, 60)
            cand_wall = datetime(
                person.birth_year,
                person.birth_month,
                person.birth_day,
                ch,
                cm,
                0,
            )
            instants = local_clock_instants(cand_wall, zone)
            if not instants:
                continue
            chosen_min = cand_min
            if len(instants) > 1 and chosen_offset is None:
                off = instants[0].utcoffset()
                if off is not None:
                    chosen_offset = format_utc_offset(off)
            break
        mh, mm = divmod(chosen_min, 60)
        eff_person = person.model_copy(
            update={
                "birth_hour": mh,
                "birth_minute": mm,
                "birth_second": None,
                "birth_utc_offset": chosen_offset,
                "birth_time_unknown": False,
            }
        )
    normalized_birth_time = normalize_birth_time(eff_person, field_prefix=field_prefix)
    corrected_birth_datetime = normalized_birth_time.corrected_datetime
    raw_pillars = BaZiCalendar.get_four_pillars(
        corrected_birth_datetime,
        timezone_name=normalized_birth_time.timezone,
        civil_datetime=normalized_birth_time.input_datetime,
        zi_hour_policy=zi_hour_policy,
    )
    hour_unknown = bool(getattr(person, "birth_time_unknown", False))
    birth_pillars = (
        {k: v for k, v in raw_pillars.items() if k != "hour"}
        if hour_unknown
        else raw_pillars
    )
    birth_calendar_context = build_calendar_context(
        corrected_birth_datetime,
        timezone_name=normalized_birth_time.timezone,
        pillars=birth_pillars,
        civil_datetime=normalized_birth_time.input_datetime,
        hour_unknown=hour_unknown,
    )
    apply_civil_utc8_lunar_calendar(
        birth_calendar_context,
        civil_datetime=normalized_birth_time.input_datetime,
        timezone_name=normalized_birth_time.timezone,
        pillars=birth_pillars,
        hour_unknown=hour_unknown,
    )
    birth_calendar_context["birth_time_input"] = birth_clock_input_receipt(
        person, normalized_birth_time
    )
    element_analysis = analyze_elements_and_structure(
        birth_pillars, changsheng_school=changsheng_school
    )
    raw_counts = element_analysis["element_distribution_raw"]
    month_boundary = birth_calendar_context["bazi_month_boundary"]
    duty = resolve_month_duty(
        birth_pillars["month"][1],
        month_boundary.get("days_since_start"),
        day_stem=birth_pillars["day"][0],
        profile=duty_profile,
    )

    coverage: dict[str, Any] | None = None
    candidate_three_pillars: tuple[dict[str, tuple[str, str]], ...] = (birth_pillars,)
    if hour_unknown:
        coverage, candidate_three_pillars = _build_unknown_hour_coverage_and_candidates(
            normalized_birth_time.input_datetime.date(),
            normalized_birth_time.timezone,
            mode="three_pillars_hour_unknown",
            omitted_components=[
                "hour_pillar",
                "hour_ten_gods",
                "hour_shensha",
                "minggong",
                "shengong",
                "dayun_exact_onset_hour",
            ],
            zi_hour_policy=zi_hour_policy,
            longitude=normalized_birth_time.longitude,
            use_true_solar_time=bool(person.use_true_solar_time),
            solar_time_strategy=(
                normalized_birth_time.solar_time_strategy or "apparent"
            ),
            window_bounds=window_bounds,
        )
        if not candidate_three_pillars:
            candidate_three_pillars = (birth_pillars,)

    return BirthComputationContext(
        person=person,
        normalized_birth_time=normalized_birth_time,
        birth_pillars=birth_pillars,
        birth_calendar_context=birth_calendar_context,
        element_analysis=element_analysis,
        original_element_counts={
            element: float(raw_counts.get(element.value, 0.0)) for element in Element
        },
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
        intra_month_duty=duty,
        coverage=coverage,
        candidate_three_pillars=candidate_three_pillars,
        window_bounds=window_bounds,
    )
