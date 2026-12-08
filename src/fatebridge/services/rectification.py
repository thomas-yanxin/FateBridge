"""Cross-tradition deterministic birth-time candidate diff & event rectification service."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import cast

from dateutil.tz import resolve_imaginary

from fatebridge.core.almanac import (
    get_bazi_year,
    get_solar_terms_for_year,
    localize_datetime,
)
from fatebridge.core.astro.astrology_tables import SIGN_LABELS_ZH
from fatebridge.core.astro.birth import (
    AstroBirthInfo,
    build_astro_birth_info,
    resolve_astro_birth_request_inputs,
)
from fatebridge.core.astro.chart import build_core_chart_payload
from fatebridge.core.astro.ephemeris import _build_planet_states
from fatebridge.core.astro.geometry import _sign_name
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
from fatebridge.services.birth_context import _JIE_NAMES
from fatebridge.services.jyotish import calculate_vedic_chart
from fatebridge.utils.birth_input import Gender, PersonInfo, canonical_gender
from fatebridge.utils.birth_time_window import (
    _SHICHEN_SLICES,
    parse_hhmm_minutes,
    shichen_candidates_for_window,
)
from fatebridge.utils.civil_clock import OFFSET, resolve_civil_clock
from fatebridge.utils.civil_time import parse_strict_date_text
from fatebridge.utils.data import BRANCH_HIDDEN_STEMS, get_shishen
from fatebridge.utils.errors import LocalClockError, ParameterError
from fatebridge.utils.places import resolve_birth_place_context
from fatebridge.utils.timezones import (
    format_utc_offset,
    parse_timezone_name,
    validate_local_clock,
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


def _resolve_slot_local_clock(
    year: int,
    month: int,
    day: int,
    hour: int,
    minute: int,
    timezone_name: str,
    *,
    birth_utc_offset: str | None = None,
) -> datetime:
    wall = datetime(year, month, day, hour, minute, 0)
    try:
        return resolve_civil_clock(
            wall,
            timezone_name,
            timezone_field="birth_timezone",
        )
    except LocalClockError as exc:
        zone = parse_timezone_name(timezone_name)
        if exc.code == "ambiguous_local_time":
            if birth_utc_offset is not None:
                return resolve_civil_clock(
                    wall,
                    timezone_name,
                    explicit_offset=birth_utc_offset,
                    offset_field="birth_utc_offset",
                    timezone_field="birth_timezone",
                )
            candidate = wall.replace(tzinfo=zone, fold=0)
            validate_local_clock(candidate, allow_ambiguous=True)
            return candidate
        # Nonexistent DST spring-forward gap: search for a valid minute inside the
        # same 2-hour Chinese shichen [shichen_start, shichen_start + 2h) before
        # falling back to resolve_imaginary so e.g. 02:00 (丑) probes 01:30 instead
        # of sliding forward onto 03:00 (寅).
        shichen_start_offset = -60 if hour % 2 == 0 else 0
        shichen_end_offset = 60 if hour % 2 == 0 else 120
        for delta_min in (
            -30,
            -15,
            15,
            30,
            -45,
            45,
            *range(shichen_start_offset, shichen_end_offset),
        ):
            if not (shichen_start_offset <= delta_min < shichen_end_offset):
                continue
            probe_wall = wall + timedelta(minutes=delta_min)
            if probe_wall.date() != wall.date():
                continue
            try:
                return resolve_civil_clock(
                    probe_wall,
                    timezone_name,
                    timezone_field="birth_timezone",
                )
            except LocalClockError:
                continue
        resolved = resolve_imaginary(wall.replace(tzinfo=zone))
        assert isinstance(resolved, datetime)
        return resolved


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


def _axis_specs_for(
    traditions: Sequence[RectificationTradition],
) -> list[tuple[str, str]]:
    specs: list[tuple[str, str]] = []
    if "bazi" in traditions:
        specs.extend(
            [
                ("bazi", "year_pillar"),
                ("bazi", "month_pillar"),
                ("bazi", "day_pillar"),
                ("bazi", "hour_pillar"),
                ("bazi", "hour_stem_ten_god"),
                ("bazi", "dayun_direction"),
                ("bazi", "dayun_start_age"),
                ("bazi", "first_dayun"),
            ]
        )
    if "ziwei" in traditions:
        specs.extend(
            [
                ("ziwei", "ming_palace"),
                ("ziwei", "ming_main_stars"),
                ("ziwei", "shen_palace"),
                ("ziwei", "wuxing_ju"),
                ("ziwei", "daxian_direction"),
            ]
        )
    if "western" in traditions:
        specs.extend(
            [
                ("western", "asc_sign"),
                ("western", "mc_sign"),
                ("western", "moon_sign"),
            ]
        )
    if "vedic" in traditions:
        specs.extend(
            [
                ("vedic", "lagna_sign"),
                ("vedic", "rising_nakshatra"),
                ("vedic", "moon_nakshatra"),
            ]
        )
    if "human_design" in traditions:
        specs.extend(
            [
                ("human_design", "type"),
                ("human_design", "authority"),
                ("human_design", "profile"),
                ("human_design", "definition"),
                ("human_design", "incarnation_cross"),
            ]
        )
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


def _inject_jie_crossing_slots(
    slots: list[ShichenSlot],
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    tz_name: str,
    birth_utc_offset: str | None = None,
    min_min: int,
    max_min: int,
) -> list[ShichenSlot]:
    """Split any candidate shichen crossed by a 节 solar term into pre/post-term slots."""
    target_date = date(birth_year, birth_month, birth_day)
    result = list(slots)
    seen_hm = {(s["hour"], s["minute"]) for s in result}
    used_ids = {s["slot_id"] for s in result}

    def _shichen_slice_for_minute(total_min: int) -> tuple[int, int, str]:
        for _sid, label, _en, s_start, s_end, _late in _SHICHEN_SLICES:
            if s_start <= total_min <= s_end:
                return s_start, s_end, label
        return 0, 59, "子"

    for term in get_solar_terms_for_year(birth_year, tz_name):
        if not term.has_defined_local_clock or term.name not in _JIE_NAMES:
            continue
        # BaZiCalendar evaluates solar-term crossings against the physical civil instant,
        # never a true-solar-time-shifted clock.
        crossing_local = term.moment
        if crossing_local.date() != target_date:
            continue
        cross_min = crossing_local.hour * 60 + crossing_local.minute
        if not (min_min <= cross_min <= max_min):
            continue
        slice_start, slice_end, shichen_label = _shichen_slice_for_minute(cross_min)
        seg_start = max(min_min, slice_start)
        seg_end = min(max_min, slice_end)

        def _slot_local(s: ShichenSlot) -> datetime:
            return _resolve_slot_local_clock(
                birth_year,
                birth_month,
                birth_day,
                s["hour"],
                s["minute"],
                tz_name,
                birth_utc_offset=birth_utc_offset,
            )

        in_seg = [
            s for s in result if seg_start <= s["hour"] * 60 + s["minute"] <= seg_end
        ]
        has_pre = any(_slot_local(s) < crossing_local for s in in_seg)
        has_post = any(_slot_local(s) > crossing_local for s in in_seg)

        for is_post, cand_dt in (
            (False, crossing_local - timedelta(minutes=1)),
            (True, crossing_local + timedelta(minutes=1)),
        ):
            if (is_post and has_post) or (not is_post and has_pre):
                continue
            if cand_dt.date() != target_date:
                continue
            cand_min = max(seg_start, min(seg_end, cand_dt.hour * 60 + cand_dt.minute))
            ch, cm = divmod(cand_min, 60)
            probe_dt = _resolve_slot_local_clock(
                birth_year,
                birth_month,
                birth_day,
                ch,
                cm,
                tz_name,
                birth_utc_offset=birth_utc_offset,
            )
            if (is_post and probe_dt <= crossing_local) or (
                not is_post and probe_dt >= crossing_local
            ):
                continue
            if (ch, cm) in seen_hm:
                continue
            sid = f"{ch:02d}:{cm:02d}"
            if sid in used_ids:
                sid = f"{ch:02d}:{cm:02d}_{'post' if is_post else 'pre'}"
            seen_hm.add((ch, cm))
            used_ids.add(sid)
            result.append(
                {
                    "slot_id": sid,
                    "hour": ch,
                    "minute": cm,
                    "shichen": shichen_label,
                }
            )
    result.sort(key=lambda s: s["hour"] * 60 + s["minute"])
    return result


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
    use_true_solar_time: bool = False,
) -> dict[str, object]:
    """Evaluate discrete candidate birth-time slots across traditions and life-event hits."""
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
        raise ParameterError(
            "use_true_solar_time=True 需要 birth_longitude（或 birth_place）才能计算真太阳时。",
            [
                {
                    "path": "birth_longitude",
                    "code": "longitude_required_for_true_solar_time",
                }
            ],
        )
    resolved_gender = canonical_gender(gender)
    gender_known = resolved_gender in {"male", "female"}
    if birth_time_window is not None:
        win_start, win_end = birth_time_window[0], birth_time_window[1]
        min_min = parse_hhmm_minutes(win_start)
        max_min = parse_hhmm_minutes(win_end)
    else:
        win_start = f"{start_hour:02d}:00"
        win_end = f"{end_hour:02d}:59"
        min_min = start_hour * 60
        max_min = end_hour * 60 + 59

    if use_true_solar_time:
        from fatebridge.services._eastern_window import (
            resolve_eastern_birth_time_window,
        )

        probe_person = PersonInfo(
            name=name or "未提供",
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            birth_hour=None,
            birth_minute=0,
            birth_time_unknown=True,
            gender=resolved_gender,
            birth_place=birth_place or "未提供",
            birth_timezone=tz_name,
            birth_longitude=eff_lon,
            use_true_solar_time=True,
            true_solar_explicit=True,
        )
        ew = resolve_eastern_birth_time_window(
            probe_person,
            [win_start, win_end],
            check_solar_terms=("bazi" in deduped_traditions),
        )
        slots = []
        used_slot_ids: set[str] = set()
        for c in ew.candidates:
            ch = int(c["representative_hour"])  # type: ignore[call-overload]
            cm = int(c["representative_minute"])  # type: ignore[call-overload]
            sid = f"{ch:02d}:{cm:02d}"
            if sid in used_slot_ids:
                sid = f"{sid}_{c['slot_id']}"
            used_slot_ids.add(sid)
            slot_item: ShichenSlot = {
                "slot_id": sid,
                "hour": ch,
                "minute": cm,
                "shichen": str(c["shichen"]),
            }
            slots.append(slot_item)
    elif birth_time_window is not None:
        win_cands = shichen_candidates_for_window(win_start, win_end)
        slots = [
            ShichenSlot(
                slot_id=str(c["slot_id"]),
                hour=int(c["representative_hour"]),  # type: ignore[call-overload]
                minute=int(c["representative_minute"]),  # type: ignore[call-overload]
                shichen=str(c["shichen"]),
            )
            for c in win_cands
        ]
    else:
        slots = build_shichen_slots(start_hour, end_hour)
    if "bazi" in deduped_traditions:
        slots = _inject_jie_crossing_slots(
            slots,
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            tz_name=tz_name,
            birth_utc_offset=birth_utc_offset,
            min_min=min_min,
            max_min=max_min,
        )
    slot_clocks = [
        _resolve_slot_local_clock(
            birth_year,
            birth_month,
            birth_day,
            slot["hour"],
            slot["minute"],
            tz_name,
            birth_utc_offset=birth_utc_offset,
        )
        for slot in slots
    ]
    if expected_offset_delta is not None and slot_clocks:
        if not any(dt.utcoffset() == expected_offset_delta for dt in slot_clocks):
            raise ParameterError(
                "birth_utc_offset 与候选时辰范围内的 birth_timezone 偏移冲突",
                [{"path": "birth_utc_offset", "code": "conflicting_utc_offset"}],
                status_code=400,
            )
    events = _normalize_events(life_events)

    candidates_out: list[dict[str, object]] = []
    markers_for_diff: list[dict[str, dict[str, object]]] = []
    bazi_hour_cache: dict[str, tuple[str, str]] = {}
    western_angles_cache: dict[str, tuple[float | None, float | None]] = {}
    ziwei_palaces_cache: dict[str, tuple[list[dict[str, object]], str]] = {}
    unavailable_fields: list[str] = []

    def _add_unavailable(field_path: str) -> None:
        if field_path not in unavailable_fields:
            unavailable_fields.append(field_path)

    for slot, local_dt in zip(slots, slot_clocks, strict=True):
        slot_id = slot["slot_id"]
        slot_off = local_dt.utcoffset()
        slot_offset_str = format_utc_offset(slot_off) if slot_off is not None else None

        cand_entry: dict[str, object] = {
            "slot_id": slot_id,
            "hour": local_dt.hour,
            "minute": local_dt.minute,
            "shichen": slot["shichen"],
            "local_datetime": local_dt.isoformat(),
        }
        diff_entry: dict[str, dict[str, object]] = {}

        person: PersonInfo | None = None
        if "bazi" in deduped_traditions or "ziwei" in deduped_traditions:
            person = PersonInfo(
                name=name or "未提供",
                birth_year=local_dt.year,
                birth_month=local_dt.month,
                birth_day=local_dt.day,
                birth_hour=local_dt.hour,
                birth_minute=local_dt.minute,
                gender=resolved_gender,
                birth_place=birth_place or "未提供",
                birth_timezone=tz_name,
                birth_utc_offset=slot_offset_str,
                birth_longitude=eff_lon,
                use_true_solar_time=use_true_solar_time,
                true_solar_explicit=True,
            )

        if "bazi" in deduped_traditions:
            assert person is not None
            normalized_bt = normalize_birth_time(person)
            pillars = BaZiCalendar.get_four_pillars(
                normalized_bt.corrected_datetime,
                timezone_name=normalized_bt.timezone,
                civil_datetime=normalized_bt.input_datetime,
            )
            day_stem = pillars["day"][0]
            h_stem, h_branch = pillars["hour"]
            bazi_hour_cache[slot_id] = (h_stem, h_branch)
            dayun_direction: str | None = None
            dayun_start_age: float | None = None
            dayun_start_at: str | None = None
            first_dayun: str | None = None
            if gender_known:
                res = TimingAnalysis.resolve_dayun_start(
                    normalized_bt.input_datetime,
                    resolved_gender,
                    normalized_bt.timezone,
                )
                details = res.to_details()
                tl = TimingAnalysis.build_dayun_timeline(
                    res,
                    resolved_gender,
                    pillars["month"],
                    normalized_bt.timezone,
                    periods=1,
                )
                dayun_direction = (
                    "forward" if details["forward_direction"] else "backward"
                )
                dayun_start_age = float(details["start_age_precise"])
                dayun_start_at = str(tl["start_at"])
                first_dayun = str(tl["periods"][0]["pillar"])

            bazi_markers: dict[str, object] = {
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
            cand_entry["bazi"] = bazi_markers
            diff_entry["bazi"] = bazi_markers

        if "ziwei" in deduped_traditions:
            assert person is not None
            zw_seed = build_ziwei_person_seed(person)
            zw_chart = build_ziwei_chart(zw_seed, resolved_gender)
            ming_gong = zw_chart["ming_gong"]
            shen_gong = zw_chart["shen_gong"]
            palaces = zw_chart["palaces"]
            ming_main_stars = list(palaces[0]["structural_evidence"]["major_stars"])
            ziwei_palaces_cache[slot_id] = (
                cast(list[dict[str, object]], palaces),
                str(shen_gong["branch"]),
            )
            zw_markers: dict[str, object] = {
                "ming_palace": ming_gong["ganzhi"],
                "ming_branch": ming_gong["branch"],
                "ming_main_stars": ming_main_stars,
                "shen_palace": shen_gong["ganzhi"],
                "shen_branch": shen_gong["branch"],
                "wuxing_ju": zw_chart["wuxing_ju"]["label"],
                "daxian_direction": (
                    zw_chart["daxian_direction"] if gender_known else None
                ),
            }
            cand_entry["ziwei"] = zw_markers
            diff_entry["ziwei"] = zw_markers

        if "western" in deduped_traditions:
            assert eff_lon is not None and eff_lat is not None
            astro_birth = build_astro_birth_info(
                birth_year=birth_year,
                birth_month=birth_month,
                birth_day=birth_day,
                birth_hour=local_dt.hour,
                birth_minute=local_dt.minute,
                birth_second=local_dt.second,
                birth_timezone=tz_name,
                birth_longitude=eff_lon,
                birth_latitude=eff_lat,
                name=name,
                birth_place=birth_place,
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
                _add_unavailable("western.ascendant")
            if mc_lon is None:
                _add_unavailable("western.midheaven")
            western_angles_cache[slot_id] = (asc_lon, mc_lon)
            moon_rec = next(p for p in astro_payload["planets"] if p["id"] == "moon")
            western_markers: dict[str, object] = {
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
            cand_entry["western"] = western_markers
            diff_entry["western"] = western_markers

        if "vedic" in deduped_traditions:
            assert eff_lon is not None and eff_lat is not None
            vd_chart = calculate_vedic_chart(
                birth_year=local_dt.year,
                birth_month=local_dt.month,
                birth_day=local_dt.day,
                birth_hour=local_dt.hour,
                birth_minute=local_dt.minute,
                birth_second=local_dt.second,
                birth_timezone=tz_name,
                birth_utc_offset=slot_offset_str,
                birth_longitude=eff_lon,
                birth_latitude=eff_lat,
                birth_place=birth_place,
            )
            vd_d1 = cast(Mapping[str, object], vd_chart["charts"]["d1"])
            vd_asc = cast(Mapping[str, object], vd_d1["ascendant"])
            asc_resolved = bool(vd_d1.get("ascendant_resolved", True)) and (
                vd_chart.get("rising_nakshatra") is not None
            )
            if not asc_resolved:
                _add_unavailable("vedic.lagna_sign")
                _add_unavailable("vedic.lagna_longitude")
                _add_unavailable("vedic.rising_nakshatra")
            vd_planets = cast(Sequence[Mapping[str, object]], vd_d1["planets"])
            vd_moon = next(p for p in vd_planets if p.get("id") == "moon")
            vd_moon_nak = cast(
                Mapping[str, object],
                cast(Mapping[str, object], vd_chart["nakshatras"])["moon"],
            )
            raw_rising_nak = vd_chart.get("rising_nakshatra")
            vd_markers: dict[str, object] = {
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
            cand_entry["vedic"] = vd_markers
            diff_entry["vedic"] = vd_markers

        if "human_design" in deduped_traditions:
            hd_chart = chart_at(local_dt.astimezone(timezone.utc), "true")
            bg = hd_chart["bodygraph"]
            hd_markers: dict[str, object] = {
                "type": bg["type"],
                "authority": bg["authority"],
                "profile": hd_chart["profile"],
                "definition": bg["definition"]["kind"],
                "incarnation_cross": hd_chart["incarnation_cross"]["short_name"],
            }
            cand_entry["human_design"] = hd_markers
            diff_entry["human_design"] = hd_markers

        candidates_out.append(cand_entry)
        markers_for_diff.append(diff_entry)

    invariant_markers, discriminating_axes = compute_marker_diff(
        [s["slot_id"] for s in slots],
        markers_for_diff,
        _axis_specs_for(deduped_traditions),
    )

    event_hits_out: list[dict[str, object]] = []
    zw_sihua_rules = (
        sihua_rules_for(ZIWEI_SIHUA_RULES, DEFAULT_ZIWEI_PROFILE)
        if "ziwei" in deduped_traditions
        else {}
    )
    for ev_date_str, ev_label in events:
        ev_date = parse_strict_date_text(ev_date_str)
        ev_local = _resolve_slot_local_clock(
            ev_date.year, ev_date.month, ev_date.day, 12, 0, tz_name
        )
        ev_entry: dict[str, object] = {
            "date": ev_date_str,
            "label": ev_label,
        }

        ln_stem: str | None = None
        ln_branch: str | None = None
        if "bazi" in deduped_traditions:
            bazi_yr = get_bazi_year(ev_local, tz_name)
            ln_stem, ln_branch = BaZiCalendar.calculate_year_pillar(bazi_yr)
            ev_entry["liunian_pillar"] = f"{ln_stem}{ln_branch}"

        transit_lons: dict[str, float] | None = None
        if "western" in deduped_traditions:
            assert eff_lon is not None and eff_lat is not None
            ev_astro: AstroBirthInfo = build_astro_birth_info(
                birth_year=ev_date.year,
                birth_month=ev_date.month,
                birth_day=ev_date.day,
                birth_hour=ev_local.hour,
                birth_minute=ev_local.minute,
                birth_second=ev_local.second,
                birth_timezone=tz_name,
                birth_longitude=eff_lon,
                birth_latitude=eff_lat,
                use_true_solar_time=False,
                require_resolved_timezone=True,
                resolved_local_datetime=ev_local,
            )
            times = ev_astro.time_scales
            batch = _build_planet_states("chart", times.jd_ut1, julian_day_tt=times.tt)
            # Exclude fast-moving Moon (~13.2 deg/day) on date-only 12:00 events to avoid artificial 2-deg orb noise
            transit_lons = {
                body: float(state["longitude"])
                for body, state in batch.states.items()
                if body != "moon"
            }

        zw_sihua_map: dict[str, str] | None = None
        if "ziwei" in deduped_traditions:
            ev_seed = build_ziwei_analysis_seed(
                analysis_year=ev_local.year,
                analysis_month=ev_local.month,
                analysis_day=ev_local.day,
                analysis_hour=ev_local.hour,
                analysis_minute=ev_local.minute,
                analysis_second=ev_local.second,
                analysis_timezone=tz_name,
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
        for slot in slots:
            sid = slot["slot_id"]
            slot_hit: dict[str, object] = {"slot_id": sid}
            if ln_stem is not None and ln_branch is not None:
                h_stem, h_branch = bazi_hour_cache[sid]
                slot_hit["bazi_hits"] = match_bazi_hour_pillar_relations(
                    ln_stem, ln_branch, h_stem, h_branch
                )
            if transit_lons is not None:
                asc_lon, mc_lon = western_angles_cache[sid]
                slot_hit["western_hits"] = match_angle_transits(
                    transit_lons,
                    asc_longitude=asc_lon,
                    mc_longitude=mc_lon,
                    orb_limit=2.0,
                )
            if zw_sihua_map is not None:
                palaces_list, shen_branch = ziwei_palaces_cache[sid]
                slot_hit["ziwei_hits"] = match_ziwei_liunian_sihua(
                    zw_sihua_map,
                    palaces_list,
                    shen_branch=shen_branch,
                )
            per_slot_hits.append(slot_hit)

        ev_entry["candidate_hits"] = per_slot_hits
        event_hits_out.append(ev_entry)

    if not gender_known:
        if "bazi" in deduped_traditions:
            _add_unavailable("bazi.dayun_start")
        if "ziwei" in deduped_traditions:
            _add_unavailable("ziwei.daxian_direction")

    return {
        "status": "partial" if unavailable_fields else "complete",
        "person_info": {
            "name": name or "未提供",
            "birth_date": f"{birth_year:04d}-{birth_month:02d}-{birth_day:02d}",
            "gender": resolved_gender,
            "birth_place": birth_place or "未提供",
            "birth_timezone": tz_name,
            "birth_longitude": eff_lon,
            "birth_latitude": eff_lat,
            "use_true_solar_time": use_true_solar_time,
        },
        "traditions": list(deduped_traditions),
        "search_window": {
            "start_hour": start_hour,
            "end_hour": end_hour,
            "slot_policy": "two_hour_shichen_midpoints",
            "candidate_count": len(candidates_out),
        },
        "candidates": candidates_out,
        "invariant_markers": invariant_markers,
        "discriminating_axes": discriminating_axes,
        "event_hits": event_hits_out,
        "unavailable_fields": unavailable_fields,
    }
