"""Cross-tradition deterministic birth-time candidate diff & event rectification service."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone, tzinfo
from typing import cast

from fatebridge.core.almanac import (
    BAZI_MONTH_START_TERMS,
    get_bazi_year,
    get_solar_terms_for_year,
)
from fatebridge.core.astro.birth import (
    AstroBirthInfo,
    build_astro_birth_info,
    resolve_astro_birth_request_inputs,
)
from fatebridge.core.astro.chart import build_core_chart_payload
from fatebridge.core.astro.ephemeris import _build_planet_states
from fatebridge.core.bazi.calendar import BaZiCalendar
from fatebridge.core.bazi.timing import TimingAnalysis
from fatebridge.core.human_design.time import chart_at
from fatebridge.core.rectification import (
    ShichenSlot,
    build_shichen_slots,
    compute_marker_diff,
    match_angle_transits,
    match_bazi_hour_pillar_relations,
    match_ziwei_liunian_sihua,
)
from fatebridge.core.requests.rectification import (
    RectificationEvent,
    RectificationTradition,
)
from fatebridge.core.solar_time import normalize_birth_time
from fatebridge.core.ziwei.calendar import (
    build_ziwei_analysis_seed,
    build_ziwei_person_seed,
    resolve_ziwei_clock_state,
)
from fatebridge.core.ziwei.chart import build_ziwei_chart
from fatebridge.core.ziwei.tables import (
    DEFAULT_ZIWEI_DAY_DIVIDE,
    DEFAULT_ZIWEI_PROFILE,
    DEFAULT_ZIWEI_YEAR_DIVIDE,
    ZIWEI_SIHUA_RULES,
    sihua_rules_for,
)
from fatebridge.services.jyotish import calculate_vedic_chart
from fatebridge.utils.birth_input import Gender, PersonInfo, canonical_gender
from fatebridge.utils.birth_time_window import (
    _SHICHEN_SLICES,
    parse_hhmm_minutes,
    shichen_candidates_for_window,
)
from fatebridge.utils.civil_clock import (
    OFFSET,
    CivilClockFold,
    backward_clock_folds_near_day,
    resolve_civil_clock,
)
from fatebridge.utils.civil_time import parse_strict_date_text, utc_ordering_key
from fatebridge.utils.data import BRANCH_HIDDEN_STEMS, get_shishen
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.places import resolve_birth_place_context
from fatebridge.utils.timezones import (
    format_utc_offset,
    local_clock_instants,
    parse_timezone_name,
)


def _parse_expected_utc_offset(birth_utc_offset: str) -> timedelta:
    match = (
        OFFSET.fullmatch(birth_utc_offset.strip())
        if type(birth_utc_offset) is str
        else None
    )
    if match is None:
        raise ParameterError(
            "birth_utc_offset须为±HH:MM或±HH:MM:SS",
            [{"path": "birth_utc_offset", "code": "invalid_utc_offset"}],
            status_code=400,
        )
    sign, hour, minute, second = match.groups()
    h, m, s = int(hour), int(minute), int(second or 0)
    if h >= 24 or m >= 60 or s >= 60:
        raise ParameterError(
            "birth_utc_offset超出有效UTC偏移范围",
            [{"path": "birth_utc_offset", "code": "invalid_utc_offset"}],
            status_code=400,
        )
    return timedelta(hours=h, minutes=m, seconds=s) * (1 if sign == "+" else -1)


def _shichen_slice(minute: int, min_min: int, max_min: int) -> tuple[int, int, str]:
    return next(
        (max(start, min_min), min(end, max_min), label)
        for _, label, _, start, end, _ in _SHICHEN_SLICES
        if start <= minute <= end
    )


def _civil_slot_instants(
    midnight: datetime,
    zone: tzinfo,
    minute: int,
    lower: int,
    upper: int,
    expected_offset: timedelta | None,
    folds: Sequence[CivilClockFold],
) -> tuple[datetime, ...]:
    one_minute = timedelta(minutes=1)
    for fold in folds:
        first = max(lower, -((midnight - fold.lower_wall) // one_minute))
        last = min(upper, -((midnight - fold.upper_wall) // one_minute) - 1)
        if first <= last:
            probe = min(max(first, minute), last)
            return local_clock_instants(midnight + probe * one_minute, zone)
    direct = tuple(
        instant
        for instant in local_clock_instants(midnight + timedelta(minutes=minute), zone)
        if expected_offset is None or instant.utcoffset() == expected_offset
    )
    if direct:
        return direct
    probes = sorted(range(lower, upper + 1), key=lambda probe: abs(probe - minute))
    for probe in probes:
        if probe == minute:
            continue
        matching = tuple(
            instant
            for instant in local_clock_instants(
                midnight + timedelta(minutes=probe), zone
            )
            if expected_offset is None or instant.utcoffset() == expected_offset
        )
        if matching:
            return matching
    return ()


def _resolve_location_and_timezone(
    *,
    birth_place: str | None,
    birth_timezone: str | None,
    birth_longitude: float | None,
    birth_latitude: float | None,
    require_coordinates: bool,
) -> tuple[str, float | None, float | None]:
    place_ctx = resolve_birth_place_context(birth_place)
    tz_name = (
        birth_timezone.strip()
        if isinstance(birth_timezone, str) and birth_timezone.strip()
        else place_ctx.timezone
    )
    if not tz_name:
        raise ParameterError(
            "必须提供 birth_timezone（IANA 时区或 UTC 偏移），或提供支持的 birth_place 自动解析时区",
            [{"path": "birth_timezone", "code": "missing_required_parameter"}],
        )
    lon = birth_longitude if birth_longitude is not None else place_ctx.longitude
    lat = birth_latitude if birth_latitude is not None else place_ctx.latitude
    if (lon is None) != (lat is None):
        missing = "birth_latitude" if lon is not None else "birth_longitude"
        raise ParameterError(
            f"提供了单轴坐标时必须成对提供经纬度，缺少 {missing}。",
            [{"path": missing, "code": "incomplete_birth_location"}],
        )
    if require_coordinates and (lon is None or lat is None):
        resolved = resolve_astro_birth_request_inputs(
            {
                "birth_place": birth_place,
                "birth_timezone": tz_name,
                "birth_longitude": lon,
                "birth_latitude": lat,
            }
        )
        lon = float(resolved["birth_longitude"])
        lat = float(resolved["birth_latitude"])
    return tz_name, lon, lat


_AXIS_SPECS_BY_TRADITION: dict[str, tuple[tuple[str, str], ...]] = {
    "bazi": (
        ("bazi", "year_pillar"),
        ("bazi", "month_pillar"),
        ("bazi", "day_pillar"),
        ("bazi", "hour_pillar"),
        ("bazi", "hour_stem_ten_god"),
        ("bazi", "dayun_direction"),
        ("bazi", "dayun_start_age"),
        ("bazi", "first_dayun"),
    ),
    "ziwei": (
        ("ziwei", "ming_palace"),
        ("ziwei", "ming_main_stars"),
        ("ziwei", "shen_palace"),
        ("ziwei", "wuxing_ju"),
        ("ziwei", "daxian_direction"),
    ),
    "western": (
        ("western", "asc_sign"),
        ("western", "mc_sign"),
        ("western", "moon_sign"),
    ),
    "vedic": (
        ("vedic", "lagna_sign"),
        ("vedic", "rising_nakshatra"),
        ("vedic", "moon_nakshatra"),
    ),
    "human_design": (
        ("human_design", "type"),
        ("human_design", "authority"),
        ("human_design", "profile"),
        ("human_design", "definition"),
        ("human_design", "incarnation_cross"),
    ),
}


def _axis_specs_for(
    traditions: Sequence[RectificationTradition],
) -> list[tuple[str, str]]:
    specs: list[tuple[str, str]] = []
    for tradition in traditions:
        specs.extend(_AXIS_SPECS_BY_TRADITION.get(tradition, ()))
    return specs


def _normalize_events(
    life_events: Sequence[RectificationEvent | Mapping[str, object]],
) -> list[tuple[str, str | None]]:
    normalized: list[tuple[str, str | None]] = []
    for item in life_events:
        if isinstance(item, RectificationEvent):
            normalized.append((item.date, item.label))
        else:
            ev_date = str(item["date"])
            parse_strict_date_text(ev_date)
            raw_label = item.get("label")
            normalized.append(
                (ev_date, str(raw_label) if raw_label is not None else None)
            )
    return normalized


def _slot_from_local(
    local: datetime, shichen: str, *, include_seconds: bool
) -> tuple[ShichenSlot, datetime]:
    fmt = "%H:%M:%S" if (include_seconds and local.second) else "%H:%M"
    return (
        ShichenSlot(
            slot_id=local.strftime(fmt),
            hour=local.hour,
            minute=local.minute,
            shichen=shichen,
        ),
        local,
    )


def _inject_jie_crossing_slots(
    slots: list[tuple[ShichenSlot, datetime]],
    *,
    midnight: datetime,
    tz_name: str,
    zone: tzinfo,
    expected_offset: timedelta | None,
    min_min: int,
    max_min: int,
) -> None:
    """Split any candidate shichen crossed by a 节 solar term into pre/post-term slots."""
    for term in get_solar_terms_for_year(midnight.year, tz_name):
        if not term.has_defined_local_clock or term.name not in BAZI_MONTH_START_TERMS:
            continue
        crossing_local = term.moment
        if crossing_local.date() != midnight.date():
            continue
        cross_min = crossing_local.hour * 60 + crossing_local.minute
        if not (min_min <= cross_min <= max_min):
            continue
        lower, upper, shichen = _shichen_slice(cross_min, min_min, max_min)
        crossing = utc_ordering_key(crossing_local)
        represented = {
            utc_ordering_key(instant) >= crossing
            for _, instant in slots
            if lower <= instant.hour * 60 + instant.minute <= upper
        }
        if len(represented) == 2:
            continue
        if False not in represented:
            pre_local = crossing_local - timedelta(seconds=1)
            if (
                pre_local.date() == midnight.date()
                and min_min <= pre_local.hour * 60 + pre_local.minute <= max_min
                and (
                    expected_offset is None or pre_local.utcoffset() == expected_offset
                )
            ):
                slots.append(_slot_from_local(pre_local, shichen, include_seconds=True))
                represented.add(False)
        if True not in represented:
            if expected_offset is None or crossing_local.utcoffset() == expected_offset:
                slots.append(
                    _slot_from_local(crossing_local, shichen, include_seconds=True)
                )
                represented.add(True)
        if len(represented) == 2:
            continue
        probes = sorted(
            range(lower, upper + 1), key=lambda probe: abs(probe - cross_min)
        )
        for probe in probes:
            for instant in local_clock_instants(
                midnight + timedelta(minutes=probe), zone
            ):
                if (
                    expected_offset is not None
                    and instant.utcoffset() != expected_offset
                ):
                    continue
                is_post = utc_ordering_key(instant) >= crossing
                if is_post in represented:
                    continue
                slots.append(_slot_from_local(instant, shichen, include_seconds=False))
                represented.add(is_post)
            if len(represented) == 2:
                break


@dataclass(frozen=True)
class _RectificationConfig:
    birth_year: int
    birth_month: int
    birth_day: int
    birth_place: str | None
    birth_utc_offset: str | None
    tz_name: str
    eff_lon: float | None
    eff_lat: float | None
    name: str | None
    resolved_gender: Gender
    gender_known: bool
    start_hour: int
    end_hour: int
    win_start: str
    win_end: str
    min_min: int
    max_min: int
    birth_time_window: list[str] | None
    deduped_traditions: tuple[RectificationTradition, ...]
    events: tuple[tuple[str, str | None], ...]
    use_true_solar_time: bool
    true_solar_explicit: bool
    expected_offset_delta: timedelta | None


@dataclass
class _RectificationCaches:
    bazi_hour: dict[str, tuple[str, str]] = field(default_factory=dict)
    western_angles: dict[str, tuple[float | None, float | None]] = field(
        default_factory=dict
    )
    ziwei_palaces: dict[str, tuple[list[dict[str, object]], str]] = field(
        default_factory=dict
    )
    unavailable_fields: list[str] = field(default_factory=list)

    def add_unavailable(self, field_path: str) -> None:
        if field_path not in self.unavailable_fields:
            self.unavailable_fields.append(field_path)


def _validate_rectification_inputs(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_place: str | None,
    birth_timezone: str | None,
    birth_utc_offset: str | None,
    birth_longitude: float | None,
    birth_latitude: float | None,
    name: str | None,
    gender: Gender,
    start_hour: int,
    end_hour: int,
    birth_time_window: list[str] | None,
    traditions: Sequence[RectificationTradition],
    life_events: Sequence[RectificationEvent | Mapping[str, object]],
    use_true_solar_time: bool,
    true_solar_explicit: bool,
) -> _RectificationConfig:
    if not (0 <= start_hour <= end_hour <= 23):
        raise ParameterError(
            "start_hour 与 end_hour 须满足 0 <= start_hour <= end_hour <= 23",
            [{"path": "start_hour", "code": "range"}],
        )
    deduped_traditions: list[RectificationTradition] = []
    for tr in traditions:
        if tr not in deduped_traditions:
            deduped_traditions.append(tr)
    if not deduped_traditions:
        raise ParameterError(
            "traditions 至少需要指定一个流派",
            [{"path": "traditions", "code": "min_length"}],
        )
    if len(life_events) > 10:
        raise ParameterError(
            "life_events 最多支持 10 条事件",
            [{"path": "life_events", "code": "max_length"}],
        )
    birth_date_str = f"{birth_year:04d}-{birth_month:02d}-{birth_day:02d}"
    for idx, item in enumerate(life_events):
        ev_date_raw = (
            item.date if isinstance(item, RectificationEvent) else str(item["date"])
        )
        parse_strict_date_text(ev_date_raw)
        if ev_date_raw < birth_date_str:
            raise ParameterError(
                f"life_events[{idx}].date ({ev_date_raw}) 不能早于出生日期 {birth_date_str}",
                [{"path": f"life_events.{idx}.date", "code": "event_before_birth"}],
            )

    expected_offset_delta = (
        _parse_expected_utc_offset(birth_utc_offset)
        if birth_utc_offset is not None
        else None
    )
    tz_name, eff_lon, eff_lat = _resolve_location_and_timezone(
        birth_place=birth_place,
        birth_timezone=birth_timezone,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        require_coordinates=(
            "western" in deduped_traditions or "vedic" in deduped_traditions
        ),
    )
    if use_true_solar_time and eff_lon is None:
        if true_solar_explicit:
            raise ParameterError(
                "use_true_solar_time=True 需要 birth_longitude（或 birth_place）才能计算真太阳时。",
                [
                    {
                        "path": "birth_longitude",
                        "code": "longitude_required_for_true_solar_time",
                    }
                ],
            )
        use_true_solar_time = False
    resolved_gender = canonical_gender(gender)
    if birth_time_window is not None:
        win_start, win_end = birth_time_window[0], birth_time_window[1]
        min_min = parse_hhmm_minutes(win_start)
        max_min = parse_hhmm_minutes(win_end)
    else:
        win_start = f"{start_hour:02d}:00"
        win_end = f"{end_hour:02d}:59"
        min_min = start_hour * 60
        max_min = end_hour * 60 + 59
    return _RectificationConfig(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_place=birth_place,
        birth_utc_offset=birth_utc_offset,
        tz_name=tz_name,
        eff_lon=eff_lon,
        eff_lat=eff_lat,
        name=name,
        resolved_gender=resolved_gender,
        gender_known=resolved_gender in {"male", "female"},
        start_hour=start_hour,
        end_hour=end_hour,
        win_start=win_start,
        win_end=win_end,
        min_min=min_min,
        max_min=max_min,
        birth_time_window=birth_time_window,
        deduped_traditions=tuple(deduped_traditions),
        events=tuple(_normalize_events(life_events)),
        use_true_solar_time=use_true_solar_time,
        true_solar_explicit=true_solar_explicit,
        expected_offset_delta=expected_offset_delta,
    )


def _build_physical_slots(
    cfg: _RectificationConfig, zone: tzinfo, midnight: datetime
) -> list[tuple[ShichenSlot, datetime]]:
    physical_slots: list[tuple[ShichenSlot, datetime]] = []
    if cfg.use_true_solar_time:
        from fatebridge.services._eastern_window import (
            resolve_eastern_birth_time_window,
        )

        probe_person = PersonInfo(
            name=cfg.name or "未提供",
            birth_year=cfg.birth_year,
            birth_month=cfg.birth_month,
            birth_day=cfg.birth_day,
            birth_hour=None,
            birth_time_unknown=True,
            gender=cfg.resolved_gender,
            birth_place=cfg.birth_place or "未提供",
            birth_timezone=cfg.tz_name,
            birth_longitude=cfg.eff_lon,
            use_true_solar_time=True,
            true_solar_explicit=True,
        )
        ew = resolve_eastern_birth_time_window(
            probe_person,
            [cfg.win_start, cfg.win_end],
            boundary_terms=(
                BAZI_MONTH_START_TERMS if "bazi" in cfg.deduped_traditions else ()
            ),
            preserve_civil_offset=True,
        )
        for c in ew.candidates:
            ch = int(c["representative_hour"])  # type: ignore[call-overload]
            cm = int(c["representative_minute"])  # type: ignore[call-overload]
            slot_item: ShichenSlot = {
                "slot_id": f"{ch:02d}:{cm:02d}",
                "hour": ch,
                "minute": cm,
                "shichen": str(c["shichen"]),
            }
            offset = c.get("birth_utc_offset")
            instant = resolve_civil_clock(
                midnight.replace(hour=ch, minute=cm),
                cfg.tz_name,
                explicit_offset=offset if isinstance(offset, str) else None,
                offset_field="birth_utc_offset",
                timezone_field="birth_timezone",
            )
            if (
                cfg.expected_offset_delta is None
                or instant.utcoffset() == cfg.expected_offset_delta
            ):
                physical_slots.append((slot_item, instant))
    else:
        folds = (
            backward_clock_folds_near_day(zone, midnight.date())
            if cfg.expected_offset_delta is None
            else ()
        )
        raw_slots = (
            [
                ShichenSlot(
                    slot_id=str(c["slot_id"]),
                    hour=int(c["representative_hour"]),  # type: ignore[call-overload]
                    minute=int(c["representative_minute"]),  # type: ignore[call-overload]
                    shichen=str(c["shichen"]),
                )
                for c in shichen_candidates_for_window(cfg.win_start, cfg.win_end)
            ]
            if cfg.birth_time_window is not None
            else build_shichen_slots(cfg.start_hour, cfg.end_hour)
        )
        for slot in raw_slots:
            minute = slot["hour"] * 60 + slot["minute"]
            lower, upper, _ = _shichen_slice(minute, cfg.min_min, cfg.max_min)
            for instant in _civil_slot_instants(
                midnight,
                zone,
                minute,
                lower,
                upper,
                cfg.expected_offset_delta,
                folds,
            ):
                physical_slots.append((slot, instant))
        if "bazi" in cfg.deduped_traditions:
            _inject_jie_crossing_slots(
                physical_slots,
                midnight=midnight,
                tz_name=cfg.tz_name,
                zone=zone,
                expected_offset=cfg.expected_offset_delta,
                min_min=cfg.min_min,
                max_min=cfg.max_min,
            )
    if not physical_slots:
        resolve_civil_clock(
            midnight + timedelta(minutes=cfg.min_min),
            cfg.tz_name,
            explicit_offset=cfg.birth_utc_offset,
            offset_field="birth_utc_offset",
            timezone_field="birth_timezone",
        )
        raise ParameterError(
            "出生时辰范围内无可用候选时刻",
            [{"path": "birth_time_window", "code": "no_candidate_clocks"}],
            status_code=400,
        )
    physical_slots.sort(key=lambda pair: utc_ordering_key(pair[1]))
    return physical_slots


def _eval_bazi_markers(
    cfg: _RectificationConfig,
    slot_id: str,
    local_dt: datetime,
    slot_offset_str: str | None,
    person: PersonInfo | None,
    caches: _RectificationCaches,
) -> dict[str, object]:
    assert person is not None
    normalized_bt = normalize_birth_time(person)
    pillars = BaZiCalendar.get_four_pillars(
        normalized_bt.corrected_datetime,
        timezone_name=normalized_bt.timezone,
        civil_datetime=normalized_bt.input_datetime,
    )
    day_stem = pillars["day"][0]
    h_stem, h_branch = pillars["hour"]
    caches.bazi_hour[slot_id] = (h_stem, h_branch)
    dayun_direction: str | None = None
    dayun_start_age: float | None = None
    dayun_start_at: str | None = None
    first_dayun: str | None = None
    if cfg.gender_known:
        res = TimingAnalysis.resolve_dayun_start(
            normalized_bt.input_datetime,
            cfg.resolved_gender,
            normalized_bt.timezone,
        )
        details = res.to_details()
        tl = TimingAnalysis.build_dayun_timeline(
            res,
            cfg.resolved_gender,
            pillars["month"],
            normalized_bt.timezone,
            periods=1,
        )
        dayun_direction = "forward" if details["forward_direction"] else "backward"
        dayun_start_age = float(details["start_age_precise"])
        dayun_start_at = str(tl["start_at"])
        first_dayun = str(tl["periods"][0]["pillar"])
    return {
        "year_pillar": "".join(pillars["year"]),
        "month_pillar": "".join(pillars["month"]),
        "day_pillar": "".join(pillars["day"]),
        "hour_pillar": f"{h_stem}{h_branch}",
        "hour_stem_ten_god": get_shishen(day_stem, h_stem),
        "hour_hidden_stems": [
            {"stem": hs, "ten_god": get_shishen(day_stem, hs)}
            for hs in BRANCH_HIDDEN_STEMS[h_branch]
        ],
        "dayun_direction": dayun_direction,
        "dayun_start_age": dayun_start_age,
        "dayun_start_at": dayun_start_at,
        "first_dayun": first_dayun,
    }


def _eval_ziwei_markers(
    cfg: _RectificationConfig,
    slot_id: str,
    local_dt: datetime,
    slot_offset_str: str | None,
    person: PersonInfo | None,
    caches: _RectificationCaches,
) -> dict[str, object]:
    assert person is not None
    zw_seed = build_ziwei_person_seed(person)
    zw_chart = build_ziwei_chart(zw_seed, cfg.resolved_gender)
    ming_gong = zw_chart["ming_gong"]
    shen_gong = zw_chart["shen_gong"]
    palaces = zw_chart["palaces"]
    ming_main_stars = list(palaces[0]["structural_evidence"]["major_stars"])
    caches.ziwei_palaces[slot_id] = (
        cast(list[dict[str, object]], palaces),
        str(shen_gong["branch"]),
    )
    return {
        "ming_palace": ming_gong["ganzhi"],
        "ming_branch": ming_gong["branch"],
        "ming_main_stars": ming_main_stars,
        "shen_palace": shen_gong["ganzhi"],
        "shen_branch": shen_gong["branch"],
        "wuxing_ju": zw_chart["wuxing_ju"]["label"],
        "daxian_direction": zw_chart["daxian_direction"] if cfg.gender_known else None,
    }


def _eval_western_markers(
    cfg: _RectificationConfig,
    slot_id: str,
    local_dt: datetime,
    slot_offset_str: str | None,
    person: PersonInfo | None,
    caches: _RectificationCaches,
) -> dict[str, object]:
    assert cfg.eff_lon is not None and cfg.eff_lat is not None
    astro_birth = build_astro_birth_info(
        birth_year=cfg.birth_year,
        birth_month=cfg.birth_month,
        birth_day=cfg.birth_day,
        birth_hour=local_dt.hour,
        birth_minute=local_dt.minute,
        birth_second=local_dt.second,
        birth_timezone=cfg.tz_name,
        birth_longitude=cfg.eff_lon,
        birth_latitude=cfg.eff_lat,
        name=cfg.name,
        birth_place=cfg.birth_place,
        use_true_solar_time=False,
        require_resolved_timezone=True,
        resolved_local_datetime=local_dt,
    )
    astro_payload = build_core_chart_payload(
        astro_birth,
        "chart",
        hsys="whole_sign",
        high_latitude_fallback="whole_sign",
        include_planetary_hours=False,
        include_classical=False,
        include_fixed_stars=False,
        include_aspects=False,
    )
    angles = astro_payload["angles"]
    raw_asc_lon = angles["ascendant"].get("longitude")
    raw_mc_lon = angles["midheaven"].get("longitude")
    asc_lon = float(raw_asc_lon) if raw_asc_lon is not None else None
    mc_lon = float(raw_mc_lon) if raw_mc_lon is not None else None
    if asc_lon is None:
        caches.add_unavailable("western.ascendant")
    if mc_lon is None:
        caches.add_unavailable("western.midheaven")
    caches.western_angles[slot_id] = (asc_lon, mc_lon)
    moon_rec = next(p for p in astro_payload["planets"] if p["id"] == "moon")
    return {
        "asc_longitude": asc_lon,
        "asc_sign": angles["ascendant"]["sign"],
        "asc_sign_zh": angles["ascendant"]["sign_zh"],
        "mc_longitude": mc_lon,
        "mc_sign": angles["midheaven"]["sign"],
        "mc_sign_zh": angles["midheaven"]["sign_zh"],
        "moon_longitude": float(moon_rec["longitude"]),
        "moon_sign": moon_rec["sign"],
        "moon_sign_zh": moon_rec["sign_zh"],
    }


def _eval_vedic_markers(
    cfg: _RectificationConfig,
    slot_id: str,
    local_dt: datetime,
    slot_offset_str: str | None,
    person: PersonInfo | None,
    caches: _RectificationCaches,
) -> dict[str, object]:
    assert cfg.eff_lon is not None and cfg.eff_lat is not None
    vd_chart = calculate_vedic_chart(
        birth_year=local_dt.year,
        birth_month=local_dt.month,
        birth_day=local_dt.day,
        birth_hour=local_dt.hour,
        birth_minute=local_dt.minute,
        birth_second=local_dt.second,
        birth_timezone=cfg.tz_name,
        birth_utc_offset=slot_offset_str,
        birth_longitude=cfg.eff_lon,
        birth_latitude=cfg.eff_lat,
        birth_place=cfg.birth_place,
    )
    vd_d1 = cast(Mapping[str, object], vd_chart["charts"]["d1"])
    vd_asc = cast(Mapping[str, object], vd_d1["ascendant"])
    asc_resolved = bool(vd_d1.get("ascendant_resolved", True)) and (
        vd_chart.get("rising_nakshatra") is not None
    )
    if not asc_resolved:
        caches.add_unavailable("vedic.lagna_sign")
        caches.add_unavailable("vedic.lagna_longitude")
        caches.add_unavailable("vedic.rising_nakshatra")
    vd_planets = cast(Sequence[Mapping[str, object]], vd_d1["planets"])
    vd_moon = next(p for p in vd_planets if p.get("id") == "moon")
    vd_moon_nak = cast(
        Mapping[str, object],
        cast(Mapping[str, object], vd_chart["nakshatras"])["moon"],
    )
    raw_rising_nak = vd_chart.get("rising_nakshatra")
    return {
        "lagna_sign": str(vd_asc["sign"]) if asc_resolved else None,
        "lagna_longitude": (
            float(vd_asc["longitude"]) if asc_resolved else None  # type: ignore[arg-type]
        ),
        "rising_nakshatra": (
            str(raw_rising_nak)
            if (asc_resolved and raw_rising_nak is not None)
            else None
        ),
        "moon_rashi": str(vd_moon["sign"]),
        "moon_nakshatra": str(vd_moon_nak["name"]),
        "moon_pada": int(vd_moon_nak["pada"]),  # type: ignore[call-overload]
    }


def _eval_human_design_markers(
    cfg: _RectificationConfig,
    slot_id: str,
    local_dt: datetime,
    slot_offset_str: str | None,
    person: PersonInfo | None,
    caches: _RectificationCaches,
) -> dict[str, object]:
    hd_chart = chart_at(local_dt.astimezone(timezone.utc), "true")
    bg = hd_chart["bodygraph"]
    return {
        "type": bg["type"],
        "authority": bg["authority"],
        "profile": hd_chart["profile"],
        "definition": bg["definition"]["kind"],
        "incarnation_cross": hd_chart["incarnation_cross"]["short_name"],
    }


_CandidateEvaluator = Callable[
    [
        _RectificationConfig,
        str,
        datetime,
        str | None,
        PersonInfo | None,
        _RectificationCaches,
    ],
    dict[str, object],
]

_CANDIDATE_EVALUATORS: dict[RectificationTradition, _CandidateEvaluator] = {
    "bazi": _eval_bazi_markers,
    "ziwei": _eval_ziwei_markers,
    "western": _eval_western_markers,
    "vedic": _eval_vedic_markers,
    "human_design": _eval_human_design_markers,
}


def _build_event_hits(
    cfg: _RectificationConfig,
    zone: tzinfo,
    candidates_out: Sequence[Mapping[str, object]],
    caches: _RectificationCaches,
) -> list[dict[str, object]]:
    event_hits_out: list[dict[str, object]] = []
    zw_sihua_rules = (
        sihua_rules_for(ZIWEI_SIHUA_RULES, DEFAULT_ZIWEI_PROFILE)
        if "ziwei" in cfg.deduped_traditions
        else {}
    )
    for index, (ev_date_str, ev_label) in enumerate(cfg.events):
        ev_date = parse_strict_date_text(ev_date_str)
        ev_entry: dict[str, object] = {"date": ev_date_str, "label": ev_label}
        probes = local_clock_instants(datetime.combine(ev_date, time(12)), zone)
        if len(probes) != 1:
            ev_entry["anchor_status"] = (
                "ambiguous_local_time" if probes else "nonexistent_local_time"
            )
            caches.add_unavailable(f"event_hits.{index}.candidate_hits")
            event_hits_out.append(ev_entry)
            continue
        ev_local = probes[0]

        ln_stem: str | None = None
        ln_branch: str | None = None
        if "bazi" in cfg.deduped_traditions:
            bazi_yr = get_bazi_year(ev_local, cfg.tz_name)
            ln_stem, ln_branch = BaZiCalendar.calculate_year_pillar(bazi_yr)
            ev_entry["liunian_pillar"] = f"{ln_stem}{ln_branch}"

        transit_lons: dict[str, float] | None = None
        if "western" in cfg.deduped_traditions:
            assert cfg.eff_lon is not None and cfg.eff_lat is not None
            ev_astro: AstroBirthInfo = build_astro_birth_info(
                birth_year=ev_date.year,
                birth_month=ev_date.month,
                birth_day=ev_date.day,
                birth_hour=ev_local.hour,
                birth_minute=ev_local.minute,
                birth_second=ev_local.second,
                birth_timezone=cfg.tz_name,
                birth_longitude=cfg.eff_lon,
                birth_latitude=cfg.eff_lat,
                use_true_solar_time=False,
                require_resolved_timezone=True,
                resolved_local_datetime=ev_local,
            )
            times = ev_astro.time_scales
            batch = _build_planet_states("chart", times.jd_ut1, julian_day_tt=times.tt)
            transit_lons = {
                body: float(state["longitude"])
                for body, state in batch.states.items()
                if body != "moon"
            }

        zw_sihua_map: dict[str, str] | None = None
        if "ziwei" in cfg.deduped_traditions:
            ev_seed = build_ziwei_analysis_seed(
                analysis_year=ev_local.year,
                analysis_month=ev_local.month,
                analysis_day=ev_local.day,
                analysis_hour=ev_local.hour,
                analysis_minute=ev_local.minute,
                analysis_second=ev_local.second,
                analysis_timezone=cfg.tz_name,
                resolved_datetime=ev_local,
            )
            ev_zw_state = resolve_ziwei_clock_state(
                ev_seed,
                DEFAULT_ZIWEI_DAY_DIVIDE,
                technique="紫微斗数流年",
                year_divide=DEFAULT_ZIWEI_YEAR_DIVIDE,
            )
            ev_entry["ziwei_lunar_year_stem"] = ev_zw_state.year_stem
            zw_sihua_map = zw_sihua_rules[ev_zw_state.year_stem]

        per_slot_hits: list[dict[str, object]] = []
        for candidate in candidates_out:
            sid = str(candidate["slot_id"])
            slot_hit: dict[str, object] = {"slot_id": sid}
            if ln_stem is not None and ln_branch is not None:
                h_stem, h_branch = caches.bazi_hour[sid]
                slot_hit["bazi_hits"] = match_bazi_hour_pillar_relations(
                    ln_stem, ln_branch, h_stem, h_branch
                )
            if transit_lons is not None:
                asc_lon, mc_lon = caches.western_angles[sid]
                slot_hit["western_hits"] = match_angle_transits(
                    transit_lons,
                    asc_longitude=asc_lon,
                    mc_longitude=mc_lon,
                    orb_limit=2.0,
                )
            if zw_sihua_map is not None:
                palaces_list, shen_branch = caches.ziwei_palaces[sid]
                slot_hit["ziwei_hits"] = match_ziwei_liunian_sihua(
                    zw_sihua_map,
                    palaces_list,
                    shen_branch=shen_branch,
                )
            per_slot_hits.append(slot_hit)

        ev_entry["candidate_hits"] = per_slot_hits
        event_hits_out.append(ev_entry)
    return event_hits_out


def calculate_birth_time_rectification(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_place: str | None = None,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    birth_longitude: float | None = None,
    birth_latitude: float | None = None,
    name: str | None = None,
    gender: Gender = "unknown",
    start_hour: int = 0,
    end_hour: int = 23,
    birth_time_window: list[str] | None = None,
    traditions: Sequence[RectificationTradition] = ("bazi", "western"),
    life_events: Sequence[RectificationEvent | Mapping[str, object]] = (),
    use_true_solar_time: bool = True,
    true_solar_explicit: bool = False,
) -> dict[str, object]:
    """Evaluate discrete candidate birth-time slots across traditions and life-event hits."""
    cfg = _validate_rectification_inputs(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_place=birth_place,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        name=name,
        gender=gender,
        start_hour=start_hour,
        end_hour=end_hour,
        birth_time_window=birth_time_window,
        traditions=traditions,
        life_events=life_events,
        use_true_solar_time=use_true_solar_time,
        true_solar_explicit=true_solar_explicit,
    )
    zone = parse_timezone_name(cfg.tz_name, issue_path="birth_timezone")
    midnight = datetime(cfg.birth_year, cfg.birth_month, cfg.birth_day)
    physical_slots = _build_physical_slots(cfg, zone, midnight)
    slot_id_counts = Counter(slot["slot_id"] for slot, _ in physical_slots)

    candidates_out: list[dict[str, object]] = []
    markers_for_diff: list[dict[str, dict[str, object]]] = []
    caches = _RectificationCaches()
    needs_person = "bazi" in cfg.deduped_traditions or "ziwei" in cfg.deduped_traditions

    for slot, local_dt in physical_slots:
        slot_id = slot["slot_id"]
        slot_off = local_dt.utcoffset()
        slot_offset_str = format_utc_offset(slot_off) if slot_off is not None else None
        if slot_id_counts[slot_id] > 1:
            slot_id = f"{slot_id}@{slot_offset_str}"

        cand_entry: dict[str, object] = {
            "slot_id": slot_id,
            "hour": local_dt.hour,
            "minute": local_dt.minute,
            "shichen": slot["shichen"],
            "local_datetime": local_dt.isoformat(),
        }
        diff_entry: dict[str, dict[str, object]] = {}
        person: PersonInfo | None = (
            PersonInfo(
                name=cfg.name or "未提供",
                birth_year=local_dt.year,
                birth_month=local_dt.month,
                birth_day=local_dt.day,
                birth_hour=local_dt.hour,
                birth_minute=local_dt.minute,
                birth_second=local_dt.second if local_dt.second else None,
                gender=cfg.resolved_gender,
                birth_place=cfg.birth_place or "未提供",
                birth_timezone=cfg.tz_name,
                birth_utc_offset=slot_offset_str,
                birth_longitude=cfg.eff_lon,
                use_true_solar_time=cfg.use_true_solar_time,
                true_solar_explicit=cfg.true_solar_explicit,
            )
            if needs_person
            else None
        )
        for tradition in cfg.deduped_traditions:
            markers = _CANDIDATE_EVALUATORS[tradition](
                cfg, slot_id, local_dt, slot_offset_str, person, caches
            )
            cand_entry[tradition] = markers
            diff_entry[tradition] = markers

        candidates_out.append(cand_entry)
        markers_for_diff.append(diff_entry)

    invariant_markers, discriminating_axes = compute_marker_diff(
        [str(candidate["slot_id"]) for candidate in candidates_out],
        markers_for_diff,
        _axis_specs_for(cfg.deduped_traditions),
    )
    event_hits_out = _build_event_hits(cfg, zone, candidates_out, caches)

    if not cfg.gender_known:
        if "bazi" in cfg.deduped_traditions:
            caches.add_unavailable("bazi.dayun_start")
        if "ziwei" in cfg.deduped_traditions:
            caches.add_unavailable("ziwei.daxian_direction")

    return {
        "status": "partial" if caches.unavailable_fields else "complete",
        "person_info": {
            "name": cfg.name or "未提供",
            "birth_date": (
                f"{cfg.birth_year:04d}-{cfg.birth_month:02d}-{cfg.birth_day:02d}"
            ),
            "gender": cfg.resolved_gender,
            "birth_place": cfg.birth_place or "未提供",
            "birth_timezone": cfg.tz_name,
            "birth_longitude": cfg.eff_lon,
            "birth_latitude": cfg.eff_lat,
            "use_true_solar_time": cfg.use_true_solar_time,
        },
        "traditions": list(cfg.deduped_traditions),
        "search_window": {
            "start_hour": cfg.start_hour,
            "end_hour": cfg.end_hour,
            "slot_policy": "two_hour_shichen_midpoints",
            "candidate_count": len(candidates_out),
        },
        "candidates": candidates_out,
        "invariant_markers": invariant_markers,
        "discriminating_axes": discriminating_axes,
        "event_hits": event_hits_out,
        "unavailable_fields": caches.unavailable_fields,
    }
