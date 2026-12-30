"""Calculate Ziwei progression scopes, childhood limit, Doujun, and batch horizons."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fatebridge.core.almanac import (
    LUNAR_SUPPLEMENT_END,
    LUNAR_SUPPORTED_SOLAR_START,
    LunarDate,
    fast_lunar_dict,
    get_bazi_year,
)
from fatebridge.core.metaphysics.common import MetaphysicsSeed
from fatebridge.core.time_window import (
    WindowValue,
    overlaps_window,
    parse_local_window_bound,
)
from fatebridge.core.ziwei.calendar import (
    _effective_age_date,
    calendar_basis,
    lunar_month_bounds_for_year,
    lunar_year_bounds,
    lunar_year_ganzhi,
    nominal_age_calendar,
    resolve_exact_month_context,
    resolve_ziwei_clock_state,
    solar_month_windows_for_bazi_year,
    solar_year_bounds,
)
from fatebridge.core.ziwei.stars import (
    annual_sansha,
    annual_text_stars,
    compute_doujun_branch,
    flowing_horoscope_stars,
    year_branch_cycles,
)
from fatebridge.core.ziwei.tables import (
    DEFAULT_ZIWEI_AGE_DIVIDE,
    DEFAULT_ZIWEI_DAY_DIVIDE,
    DEFAULT_ZIWEI_HOROSCOPE_DIVIDE,
    DEFAULT_ZIWEI_PROFILE,
    DEFAULT_ZIWEI_SCHOOL,
    DEFAULT_ZIWEI_YEAR_DIVIDE,
    FLOWING_STAR_ZH_TO_EN,
    PALACE_ZH_TO_EN,
    ZIWEI_PALACE_SEQUENCE,
    ZIWEI_SIHUA_RULES,
    ZiweiAgeDivide,
    ZiweiDayDivide,
    ZiweiHoroscopeDivide,
    ZiweiNatalLeapMonthPolicy,
    ZiweiSchool,
    ZiweiScopeName,
    ZiweiYearDivide,
    effective_lunar_month,
    resolve_school_and_profile,
    sihua_rules_for,
    validate_age_divide,
    validate_day_divide,
    validate_horoscope_divide,
    validate_sihua_source,
    validate_year_divide,
    ziwei_ruleset_metadata,
)
from fatebridge.utils.birth_input import canonical_gender
from fatebridge.utils.civil_time import utc_ordering_key
from fatebridge.utils.data import (
    EARTHLY_BRANCHES,
    HEAVENLY_STEMS,
    ZIWEI_BRANCH_SEQUENCE,
)
from fatebridge.utils.places import DEFAULT_BIRTH_TIMEZONE
from fatebridge.utils.timezones import parse_timezone_name

XIAOXIAN_START_BY_YEAR_BRANCH = {
    "寅": "辰",
    "午": "辰",
    "戌": "辰",
    "申": "戌",
    "子": "戌",
    "辰": "戌",
    "巳": "未",
    "酉": "未",
    "丑": "未",
    "亥": "丑",
    "卯": "丑",
    "未": "丑",
}

CHILDHOOD_PALACES = (
    "命宫",
    "财帛宫",
    "疾厄宫",
    "夫妻宫",
    "福德宫",
    "官禄宫",
)


def _palace_by_branch(palaces: list[dict[str, Any]], branch: str) -> dict[str, Any]:
    palace = next((p for p in palaces if p["palace_branch"] == branch), None)
    if palace is None:
        raise ValueError(f"未找到地支为 {branch!r} 的宫位")
    return palace


def palace_for_nominal_age(
    palaces: list[dict[str, Any]], nominal_age: int
) -> dict[str, Any]:
    for palace in palaces:
        lo, hi = (int(x) for x in palace["daxian"].split("~"))
        if lo <= nominal_age <= hi:
            return palace
    first_age = min(int(p["daxian"].split("~")[0]) for p in palaces)
    if 1 <= nominal_age < first_age:
        raise ValueError("按所选五行局起岁，尚未起正式大限")
    raise ValueError("目标虚岁超出紫微大限支持范围")


def xiaoxian_branch(year_branch: str, nominal_age: int, gender: str) -> str:
    resolved_gender = canonical_gender(gender)
    if resolved_gender not in {"male", "female"}:
        raise ValueError("紫微小限顺逆需要明确性别，不能用未知性别代替女命")
    start = XIAOXIAN_START_BY_YEAR_BRANCH[year_branch]
    start_branch_index = ZIWEI_BRANCH_SEQUENCE.index(start)
    age_offset = (nominal_age - 1) % 12
    direction = 1 if resolved_gender == "male" else -1
    return ZIWEI_BRANCH_SEQUENCE[(start_branch_index + direction * age_offset) % 12]


def scope_palace_map(
    ming_branch: str,
    palaces: list[dict[str, Any]],
) -> dict[str, str]:
    """Compact 12-palace functional mapping: scope_palace_key -> 'branch:natal_palace_name'."""
    by_branch = {p["palace_branch"]: p["palace_name"] for p in palaces}
    index = ZIWEI_BRANCH_SEQUENCE.index(ming_branch)
    return {
        PALACE_ZH_TO_EN[role]: (
            f"{(b := ZIWEI_BRANCH_SEQUENCE[(index + offset) % 12])}:{by_branch[b]}"
        )
        for offset, role in enumerate(ZIWEI_PALACE_SEQUENCE)
    }


def _scope_roles_by_branch(
    ming_branch: str,
) -> dict[str, str]:
    index = ZIWEI_BRANCH_SEQUENCE.index(ming_branch)
    return {
        ZIWEI_BRANCH_SEQUENCE[(index + offset) % 12]: role
        for offset, role in enumerate(ZIWEI_PALACE_SEQUENCE)
    }


def _link_mutagen_to_natal_stars(
    mutagen: dict[str, str],
    palaces: list[dict[str, Any]],
    roles: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    links: list[dict[str, Any]] = []
    for transformation, star_name in mutagen.items():
        matches = [
            (palace, star)
            for palace in palaces
            for star in palace["stars_detail"]
            if star["name"] == star_name
        ]
        if not matches:
            links.append(
                {
                    "transformation": transformation,
                    "star": star_name,
                    "status": "not_located_in_natal_chart",
                }
            )
            continue
        for palace, star in matches:
            branch = palace["palace_branch"]
            entry: dict[str, Any] = {
                "transformation": transformation,
                "star": star_name,
                "natal_palace_name": palace["palace_name"],
                "natal_branch": branch,
            }
            if star["brightness"] is not None:
                entry["natal_star_brightness"] = star["brightness"]
            if star["mutagen"] is not None:
                entry["natal_mutagen"] = star["mutagen"]
            if roles is not None:
                entry["scope_palace_name"] = roles[branch]
            links.append(entry)
    return links


def _horoscope_scope(
    scope: ZiweiScopeName,
    palace: dict[str, Any],
    stem: str,
    sihua_rules: dict[str, dict[str, str]],
) -> dict[str, Any]:
    branch = palace["palace_branch"]
    return {
        "scope": scope,
        "scope_palace_role": "ming_palace_activity_index",
        "natal_palace_name": palace["palace_name"],
        "branch": branch,
        "branch_index": ZIWEI_BRANCH_SEQUENCE.index(branch),
        "palace_ganzhi": palace["palace_ganzhi"],
        "stem": stem,
        "mutagen": dict(sihua_rules[stem]),
    }


def _inactive_scope(
    scope: ZiweiScopeName,
    *,
    status: str = "unavailable",
    reason: str = "gender_required_for_direction",
    first_age: int | None = None,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "scope": scope,
        "scope_palace_role": None,
        "natal_palace_name": None,
        "branch": None,
        "branch_index": None,
        "palace_ganzhi": None,
        "stem": None,
        "mutagen": {},
        "palace_map": {},
        "mutagen_natal_links": [],
        "stem_origin": None,
        "status": status,
        "unavailable_reason": reason,
    }
    if first_age is not None:
        record["first_age"] = first_age
    return record


def _unavailable_gender_scope(
    scope: ZiweiScopeName, *, first_age: int | None = None
) -> dict[str, Any]:
    return _inactive_scope(scope, first_age=first_age)


def _build_childhood_limit(
    palaces: list[dict[str, Any]],
    nominal_age: int,
    first_daxian_age: int,
    sihua_rules: dict[str, dict[str, str]],
) -> dict[str, Any]:
    """Active 童限 for ages 1–6 (一命二财三疾厄，四岁夫妻五福德，六岁事业)."""
    if 1 <= nominal_age <= 6:
        palace_name = CHILDHOOD_PALACES[nominal_age - 1]
        palace = next(p for p in palaces if p["palace_name"] == palace_name)
        stem = palace["palace_ganzhi"][0]
        branch = palace["palace_branch"]
        mutagen = dict(sihua_rules[stem])
        pmap = scope_palace_map(branch, palaces)
        roles = _scope_roles_by_branch(branch)
        return {
            "status": "active",
            "nominal_age": nominal_age,
            "first_daxian_age": first_daxian_age,
            "overlaps_active_decadal": nominal_age >= first_daxian_age,
            "natal_palace_name": palace["palace_name"],
            "branch": branch,
            "palace_ganzhi": palace["palace_ganzhi"],
            "stem": stem,
            "mutagen": mutagen,
            "mutagen_natal_links": _link_mutagen_to_natal_stars(
                mutagen, palaces, roles
            ),
            "palace_map": pmap,
        }
    return {
        "status": "not_active",
        "nominal_age": nominal_age,
        "first_daxian_age": first_daxian_age,
    }


def _natal_prerequisites(chart: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "ziwei_horoscope_natal_prerequisites_v2",
        "origin": "same_calculation_internal_natal_chart",
        "ruleset": {
            key: chart["ruleset"][key]
            for key in (
                "id",
                "version",
                "school",
                "astro_type",
                "sihua_source",
                "leap_month_rule",
            )
            if key in chart["ruleset"]
        },
        "lunar_date": dict(chart["lunar_date"]),
        "year_stem": chart["year_stem"],
        "hour_branch": chart["hour_branch"],
        "ming_gong": dict(chart["ming_gong"]),
        "shen_gong": dict(chart["shen_gong"]),
        "wuxing_ju": dict(chart["wuxing_ju"]),
    }


def _safe_effective_day_bounds(
    d: date,
    zone: Any,
    *,
    day_divide: ZiweiDayDivide = "current",
    direction: int = -1,
) -> tuple[datetime, datetime]:
    from fatebridge.utils.timezones import exact_effective_day_bounds

    cur = d
    for _ in range(4):
        try:
            return exact_effective_day_bounds(
                cur, zone, day_divide=day_divide, allow_unspecified=True
            )
        except ValueError:
            nxt = cur + timedelta(days=direction)
            if nxt == cur:
                break
            cur = nxt
    raise ValueError(f"日期 {d.isoformat()} 附近不存在有效本地日期")


def _birthday_partition_intervals(
    bday_d: date,
    span_start: datetime,
    span_end: datetime,
    timezone_name: str,
    *,
    day_divide: ZiweiDayDivide,
) -> tuple[list[tuple[datetime, datetime]], list[tuple[datetime, datetime]]]:
    """Split [span_start, span_end] into exact disjoint (< bday_d) and (>= bday_d) UTC intervals."""
    from fatebridge.utils.timezones import _effective_local_date

    s_key = utc_ordering_key(span_start)
    e_key = utc_ordering_key(span_end)
    if s_key > e_key:
        return [], []
    zone = parse_timezone_name(timezone_name)
    prev_end = _safe_effective_day_bounds(
        bday_d - timedelta(days=1), zone, day_divide=day_divide, direction=-1
    )[1]
    cur_start = _safe_effective_day_bounds(
        bday_d, zone, day_divide=day_divide, direction=+1
    )[0]
    p_key = utc_ordering_key(prev_end)
    c_key = utc_ordering_key(cur_start)
    if c_key > p_key:
        pre_ivs: list[tuple[datetime, datetime]] = []
        post_ivs: list[tuple[datetime, datetime]] = []
        if s_key <= p_key:
            pre_ivs.append((span_start, min(span_end, prev_end, key=utc_ordering_key)))
        if c_key <= e_key:
            post_ivs.append(
                (max(span_start, cur_start, key=utc_ordering_key), span_end)
            )
        return pre_ivs, post_ivs

    from fatebridge.utils.timezones import _tzif_transition_utc_instants

    s_utc = span_start.astimezone(timezone.utc)
    e_utc = span_end.astimezone(timezone.utc)
    scan_lo = max(s_utc, cur_start.astimezone(timezone.utc) - timedelta(minutes=1))
    scan_hi = min(e_utc, prev_end.astimezone(timezone.utc) + timedelta(minutes=2))
    points: list[datetime] = [s_utc]
    step = timedelta(minutes=1)
    us = timedelta(microseconds=1)
    if scan_lo <= scan_hi:
        scan_pts_set: set[datetime] = {scan_lo, scan_hi}
        tg = scan_lo
        while tg < scan_hi:
            scan_pts_set.add(tg)
            tg = min(scan_hi, tg + step)
        for tr in _tzif_transition_utc_instants(zone, scan_lo, scan_hi):
            if scan_lo <= tr - us <= scan_hi:
                scan_pts_set.add(tr - us)
            if scan_lo <= tr <= scan_hi:
                scan_pts_set.add(tr)
            if scan_lo <= tr + us <= scan_hi:
                scan_pts_set.add(tr + us)
        scan_pts = sorted(scan_pts_set)
        prev_is_post = (
            _effective_local_date(
                scan_pts[0], zone, day_divide=day_divide, allow_unspecified=True
            )
            or bday_d
        ) >= bday_d
        for idx in range(len(scan_pts) - 1):
            t = scan_pts[idx]
            t_next = scan_pts[idx + 1]
            next_is_post = (
                _effective_local_date(
                    t_next, zone, day_divide=day_divide, allow_unspecified=True
                )
                or bday_d
            ) >= bday_d
            if next_is_post != prev_is_post:
                lo, hi = t, t_next
                while (hi - lo) > us:
                    mid = lo + (hi - lo) // 2
                    mid_is_post = (
                        _effective_local_date(
                            mid, zone, day_divide=day_divide, allow_unspecified=True
                        )
                        or bday_d
                    ) >= bday_d
                    if mid_is_post == next_is_post:
                        hi = mid
                    else:
                        lo = mid
                points.append(hi)
            prev_is_post = next_is_post
    points_sorted = sorted(set(points))
    pre_ivs = []
    post_ivs = []
    for idx, p0 in enumerate(points_sorted):
        if p0 > e_utc:
            break
        p1 = (
            e_utc
            if idx + 1 == len(points_sorted)
            else min(e_utc, points_sorted[idx + 1] - timedelta(microseconds=1))
        )
        if p0 > p1:
            continue
        is_post = (
            _effective_local_date(
                p0, zone, day_divide=day_divide, allow_unspecified=True
            )
            or bday_d
        ) >= bday_d
        seg = (p0.astimezone(span_start.tzinfo), p1.astimezone(span_end.tzinfo))
        if is_post:
            post_ivs.append(seg)
        else:
            pre_ivs.append(seg)
    return pre_ivs, post_ivs


def _civil_date_range_to_local_datetimes(
    start_d: date,
    end_d: date,
    timezone_name: str,
) -> tuple[datetime, datetime]:
    zone = parse_timezone_name(timezone_name)
    start_dt = _safe_effective_day_bounds(start_d, zone, direction=+1)[0]
    end_dt = _safe_effective_day_bounds(end_d, zone, direction=-1)[1]
    return start_dt, end_dt


def _normal_lunar_datetime_span(timezone_name: str) -> tuple[datetime, datetime]:
    return _civil_date_range_to_local_datetimes(
        LUNAR_SUPPORTED_SOLAR_START, LUNAR_SUPPLEMENT_END, timezone_name
    )


def _supported_lunar_window_bounds(
    ws_bound: WindowValue | None,
    we_bound: WindowValue | None,
    *,
    year_divide: ZiweiYearDivide,
    timezone_name: str,
    window_timezone_name: str | None = None,
) -> tuple[datetime, datetime] | None:
    """Return local [min_dt, max_dt] span when lunar-new-year window lies within 1900..2100."""
    if year_divide != "lunar_new_year":
        return None
    check_min, check_max = _normal_lunar_datetime_span(
        window_timezone_name or timezone_name
    )
    if ws_bound is not None and isinstance(ws_bound, datetime):
        if utc_ordering_key(ws_bound) < utc_ordering_key(check_min):
            return None
    if we_bound is not None and isinstance(we_bound, datetime):
        if utc_ordering_key(we_bound) > utc_ordering_key(check_max):
            return None
    return check_min, check_max


def _resolve_window_bounds_for_divide(
    window_start: str | None,
    window_end: str | None,
    *,
    timezone_name: str,
) -> tuple[datetime | None, datetime | None]:
    ws = (
        parse_local_window_bound(window_start, timezone_name, is_end=False)
        if window_start is not None
        else None
    )
    we = (
        parse_local_window_bound(window_end, timezone_name, is_end=True)
        if window_end is not None
        else None
    )
    return ws, we


def _lunar_date_bounds_local(
    start_date: date,
    end_date: date,
    timezone_name: str,
    *,
    day_divide: ZiweiDayDivide = DEFAULT_ZIWEI_DAY_DIVIDE,
) -> tuple[datetime, datetime]:
    """Convert inclusive lunar Gregorian date bounds into target-timezone instants."""
    if day_divide == "forward":
        zone = parse_timezone_name(timezone_name)
        start_dt = _safe_effective_day_bounds(
            start_date, zone, day_divide="forward", direction=+1
        )[0]
        end_dt = _safe_effective_day_bounds(
            end_date, zone, day_divide="forward", direction=-1
        )[1]
        return start_dt, end_dt
    return _civil_date_range_to_local_datetimes(start_date, end_date, timezone_name)


def _year_bounds_for_divide(
    year: int,
    *,
    year_divide: ZiweiYearDivide,
    timezone_name: str,
    day_divide: ZiweiDayDivide = DEFAULT_ZIWEI_DAY_DIVIDE,
) -> tuple[WindowValue, WindowValue]:
    if year_divide == "lichun":
        return solar_year_bounds(year, timezone_name)
    start_date, end_date = lunar_year_bounds(year)
    return _lunar_date_bounds_local(
        start_date, end_date, timezone_name, day_divide=day_divide
    )


def _lunar_birthday_in_year(lunar_year: int, birth_lunar: Mapping[str, Any]) -> date:
    year_start, year_end = lunar_year_bounds(lunar_year)
    target_key = (
        int(birth_lunar["month"]),
        int(bool(birth_lunar["is_leap_month"])),
        int(birth_lunar["day"]),
    )
    if LunarDate is not None and 1900 <= lunar_year <= 2099:
        try:
            solar = LunarDate(
                lunar_year,
                target_key[0],
                target_key[2],
                bool(target_key[1]),
            ).to_solar_date()
            if isinstance(solar, date) and year_start <= solar <= year_end:
                return solar
        except ValueError:
            pass
    cur = year_start
    while cur <= year_end:
        info = fast_lunar_dict(cur)
        key = (int(info["month"]), int(bool(info["is_leap_month"])), int(info["day"]))
        if key >= target_key:
            return cur
        cur += timedelta(days=1)
    return year_end + timedelta(days=1)


def _solar_birthday_in_year(solar_year: int, birth_eff_date: date) -> date:
    try:
        return date(solar_year, birth_eff_date.month, birth_eff_date.day)
    except ValueError:
        return date(solar_year, 3, 1)


def _local_day_start_end(
    day_val: date,
    timezone_name: str,
    *,
    day_divide: ZiweiDayDivide = "current",
) -> tuple[datetime, datetime]:
    return _lunar_date_bounds_local(
        day_val, day_val, timezone_name, day_divide=day_divide
    )


def _age_bounds(
    nominal_age: int,
    *,
    birth_effective_year: int,
    age_divide: ZiweiAgeDivide,
    year_divide: ZiweiYearDivide,
    timezone_name: str,
    day_divide: ZiweiDayDivide = DEFAULT_ZIWEI_DAY_DIVIDE,
    birth_lunar_date: Mapping[str, Any] | None = None,
    birth_eff_date: date | None = None,
) -> tuple[WindowValue, WindowValue]:
    if (
        age_divide != "birthday"
        or (year_divide == "lunar_new_year" and birth_lunar_date is None)
        or (year_divide == "lichun" and birth_eff_date is None)
    ):
        return _year_bounds_for_divide(
            birth_effective_year + nominal_age - 1,
            year_divide=year_divide,
            timezone_name=timezone_name,
            day_divide=day_divide,
        )
    if year_divide == "lichun":
        assert birth_eff_date is not None
        start_yr = birth_eff_date.year + nominal_age - 1
        end_yr = birth_eff_date.year + nominal_age
        start_d = (
            birth_eff_date
            if nominal_age == 1
            else _solar_birthday_in_year(start_yr, birth_eff_date)
        )
        end_d = _solar_birthday_in_year(end_yr, birth_eff_date) - timedelta(days=1)
        return (
            _local_day_start_end(start_d, timezone_name, day_divide=day_divide)[0],
            _local_day_start_end(end_d, timezone_name, day_divide=day_divide)[1],
        )
    assert birth_lunar_date is not None
    start_yr = birth_effective_year + nominal_age - 1
    end_yr = birth_effective_year + nominal_age
    if 1900 <= start_yr <= 2100:
        start_d = (
            birth_eff_date
            if nominal_age == 1 and birth_eff_date is not None
            else _lunar_birthday_in_year(start_yr, birth_lunar_date)
        )
    else:
        start_d = date(max(1, min(9999, start_yr)), 1, 1)
    if 1900 <= end_yr <= 2100:
        end_d = min(
            _lunar_birthday_in_year(end_yr, birth_lunar_date) - timedelta(days=1),
            LUNAR_SUPPLEMENT_END,
        )
    else:
        end_d = date(max(1, min(9999, end_yr)), 12, 31)
    return _lunar_date_bounds_local(
        start_d, end_d, timezone_name, day_divide=day_divide
    )


def _window_year_span(
    window_start: str | None,
    window_end: str | None,
    *,
    timezone_name: str,
    window_timezone_name: str | None = None,
    fallback_start_year: int,
    default_span_years: int,
) -> tuple[int, int, datetime | None, datetime | None]:
    ws_bound, we_bound = _resolve_window_bounds_for_divide(
        window_start,
        window_end,
        timezone_name=window_timezone_name or timezone_name,
    )
    ws_yr = ws_bound.year - 1 if ws_bound is not None else fallback_start_year
    we_yr = we_bound.year + 1 if we_bound is not None else ws_yr + default_span_years
    return ws_yr, we_yr, ws_bound, we_bound


def _compute_decadal_window_bounds(
    *,
    lo_age: int,
    hi_age: int,
    start_year: int,
    end_year: int,
    birth_lunar_year: int,
    resolved_age_divide: ZiweiAgeDivide,
    resolved_year_divide: ZiweiYearDivide,
    resolved_day_divide: ZiweiDayDivide,
    birth_lunar_date: Mapping[str, Any] | None,
    birth_eff_date: date | None,
    timezone_name: str,
    supported_span: tuple[datetime, datetime] | None,
) -> tuple[WindowValue, WindowValue, str | None] | None:
    def _bound(age: int) -> tuple[WindowValue, WindowValue]:
        return _age_bounds(
            age,
            birth_effective_year=birth_lunar_year,
            age_divide=resolved_age_divide,
            year_divide=resolved_year_divide,
            timezone_name=timezone_name,
            day_divide=resolved_day_divide,
            birth_lunar_date=birth_lunar_date,
            birth_eff_date=birth_eff_date,
        )

    truncated_end_date: str | None = None
    if supported_span is not None:
        min_dt, max_dt = supported_span
        if start_year > 2100 or end_year < 1899:
            return None
        bday_after_2100 = (
            resolved_age_divide == "birthday"
            and birth_lunar_date is not None
            and _lunar_birthday_in_year(2100, birth_lunar_date) > LUNAR_SUPPLEMENT_END
        )
        if start_year == 2100 and bday_after_2100:
            return None
        decade_start: WindowValue = min_dt if start_year < 1899 else _bound(lo_age)[0]
        if (
            end_year > 2100
            or (end_year == 2100 and resolved_age_divide != "birthday")
            or (end_year in (2099, 2100) and bday_after_2100)
        ):
            decade_end: WindowValue = max_dt
            truncated_end_date = LUNAR_SUPPLEMENT_END.isoformat()
        else:
            decade_end = _bound(hi_age)[1]
            if (
                resolved_age_divide == "birthday"
                and end_year == 2100
                and isinstance(decade_end, datetime)
                and utc_ordering_key(decade_end) > utc_ordering_key(max_dt)
            ):
                decade_end = max_dt
                truncated_end_date = LUNAR_SUPPLEMENT_END.isoformat()
    else:
        decade_start = _bound(lo_age)[0]
        decade_end = _bound(hi_age)[1]
    if (
        isinstance(decade_start, datetime)
        and isinstance(decade_end, datetime)
        and utc_ordering_key(decade_start) > utc_ordering_key(decade_end)
    ):
        return None
    return decade_start, decade_end, truncated_end_date


def _decadal_overlaps_birthday_window(
    *,
    decade_start: datetime,
    decade_end: datetime,
    lo_age: int,
    hi_age: int,
    start_year: int,
    end_year: int,
    resolved_year_divide: ZiweiYearDivide,
    resolved_day_divide: ZiweiDayDivide,
    birth_lunar_date: Mapping[str, Any] | None,
    birth_eff_date: date | None,
    timezone_name: str,
    ws_bound: datetime | None,
    we_bound: datetime | None,
) -> bool:
    lo_bday: date | None = None
    hi_next_bday: date | None = None
    if resolved_year_divide == "lichun" and birth_eff_date is not None:
        if lo_age > 1:
            lo_bday = _solar_birthday_in_year(
                birth_eff_date.year + lo_age - 1, birth_eff_date
            )
        hi_next_bday = _solar_birthday_in_year(
            birth_eff_date.year + hi_age, birth_eff_date
        )
    elif resolved_year_divide == "lunar_new_year" and birth_lunar_date is not None:
        if lo_age > 1 and 1900 <= start_year <= 2100:
            cand = _lunar_birthday_in_year(start_year, birth_lunar_date)
            if cand <= LUNAR_SUPPLEMENT_END:
                lo_bday = cand
        if 1900 <= end_year + 1 <= 2100:
            cand = _lunar_birthday_in_year(end_year + 1, birth_lunar_date)
            if cand <= LUNAR_SUPPLEMENT_END:
                hi_next_bday = cand
    active_ivs = [(decade_start, decade_end)]
    if lo_bday is not None:
        next_ivs: list[tuple[datetime, datetime]] = []
        for iv_s, iv_e in active_ivs:
            _, post_ivs = _birthday_partition_intervals(
                lo_bday, iv_s, iv_e, timezone_name, day_divide=resolved_day_divide
            )
            next_ivs.extend(post_ivs)
        active_ivs = next_ivs
    if hi_next_bday is not None and active_ivs:
        next_ivs = []
        for iv_s, iv_e in active_ivs:
            pre_ivs, _ = _birthday_partition_intervals(
                hi_next_bday, iv_s, iv_e, timezone_name, day_divide=resolved_day_divide
            )
            next_ivs.extend(pre_ivs)
        active_ivs = next_ivs
    return any(
        overlaps_window(iv_s, iv_e, ws_bound, we_bound) for iv_s, iv_e in active_ivs
    )


def build_decadal_list(
    palaces: list[dict[str, Any]],
    sihua_rules: dict[str, dict[str, str]],
    *,
    birth_lunar_year: int | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    year_divide: ZiweiYearDivide = DEFAULT_ZIWEI_YEAR_DIVIDE,
    day_divide: ZiweiDayDivide = DEFAULT_ZIWEI_DAY_DIVIDE,
    age_divide: ZiweiAgeDivide = DEFAULT_ZIWEI_AGE_DIVIDE,
    birth_lunar_date: Mapping[str, Any] | None = None,
    birth_eff_date: date | None = None,
    timezone_name: str = DEFAULT_BIRTH_TIMEZONE,
    window_timezone_name: str | None = None,
    truncation_out: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    resolved_year_divide = validate_year_divide(year_divide)
    resolved_day_divide = validate_day_divide(day_divide)
    resolved_age_divide = validate_age_divide(age_divide)
    ordered = sorted(
        (p for p in palaces if p.get("daxian_period") is not None),
        key=lambda p: int(p["daxian_period"]),
    )
    has_window = window_start is not None or window_end is not None
    ws_bound, we_bound = (
        _resolve_window_bounds_for_divide(
            window_start,
            window_end,
            timezone_name=window_timezone_name or timezone_name,
        )
        if has_window
        else (None, None)
    )
    ws_bound_year = ws_bound.year if ws_bound is not None else None
    we_bound_year = we_bound.year if we_bound is not None else None
    supported_span = (
        _supported_lunar_window_bounds(
            ws_bound,
            we_bound,
            year_divide=resolved_year_divide,
            timezone_name=timezone_name,
            window_timezone_name=window_timezone_name,
        )
        if has_window
        else None
    )
    rows: list[dict[str, Any]] = []
    for p in ordered:
        lo_age, hi_age = (int(x) for x in str(p["daxian"]).split("~"))
        entry: dict[str, Any] = {
            "period": p["daxian_period"],
            "age_range": p["daxian"],
            "palace_name": p["palace_name"],
            "palace_branch": p["palace_branch"],
            "stem": p["palace_ganzhi"][0],
            "palace_ganzhi": p["palace_ganzhi"],
            "mutagen": dict(sihua_rules[p["palace_ganzhi"][0]]),
        }
        if birth_lunar_year is not None:
            start_year = birth_lunar_year + lo_age - 1
            end_year = birth_lunar_year + hi_age - 1
            if has_window:
                if (ws_bound_year is not None and end_year + 2 < ws_bound_year) or (
                    we_bound_year is not None and start_year - 1 > we_bound_year
                ):
                    continue
                bounds = _compute_decadal_window_bounds(
                    lo_age=lo_age,
                    hi_age=hi_age,
                    start_year=start_year,
                    end_year=end_year,
                    birth_lunar_year=birth_lunar_year,
                    resolved_age_divide=resolved_age_divide,
                    resolved_year_divide=resolved_year_divide,
                    resolved_day_divide=resolved_day_divide,
                    birth_lunar_date=birth_lunar_date,
                    birth_eff_date=birth_eff_date,
                    timezone_name=timezone_name,
                    supported_span=supported_span,
                )
                if bounds is None:
                    continue
                decade_start, decade_end, truncated_end_date = bounds
                if not overlaps_window(decade_start, decade_end, ws_bound, we_bound):
                    continue
                if (
                    resolved_age_divide == "birthday"
                    and isinstance(decade_start, datetime)
                    and isinstance(decade_end, datetime)
                    and not _decadal_overlaps_birthday_window(
                        decade_start=decade_start,
                        decade_end=decade_end,
                        lo_age=lo_age,
                        hi_age=hi_age,
                        start_year=start_year,
                        end_year=end_year,
                        resolved_year_divide=resolved_year_divide,
                        resolved_day_divide=resolved_day_divide,
                        birth_lunar_date=birth_lunar_date,
                        birth_eff_date=birth_eff_date,
                        timezone_name=timezone_name,
                        ws_bound=ws_bound,
                        we_bound=we_bound,
                    )
                ):
                    continue
                if truncated_end_date is not None and truncation_out is not None:
                    truncation_out.append(
                        {
                            "section": "decadal_list",
                            "period": p["daxian_period"],
                            "age_range": p["daxian"],
                            "start_year": start_year,
                            "end_year": end_year,
                            "clamped_end_date": truncated_end_date,
                        }
                    )
            entry["start_year"] = start_year
            entry["end_year"] = end_year
        rows.append(entry)
    return rows


def _yearly_birthday_segments(
    yr: int,
    yr_start: WindowValue,
    yr_end: WindowValue,
    *,
    birth_lunar_year: int,
    resolved_year_divide: ZiweiYearDivide,
    resolved_day_divide: ZiweiDayDivide,
    birth_lunar_date: Mapping[str, Any] | None,
    birth_eff_date: date | None,
    timezone_name: str,
    effective_age_tz: str,
    has_window: bool,
) -> list[tuple[WindowValue, WindowValue, int]]:
    if resolved_year_divide == "lichun":
        assert birth_eff_date is not None
        bday_d = _solar_birthday_in_year(yr, birth_eff_date)
        pre_age = yr - birth_eff_date.year
        next_bday_d: date | None = _solar_birthday_in_year(yr + 1, birth_eff_date)
    else:
        assert birth_lunar_date is not None
        bday_d = _lunar_birthday_in_year(yr, birth_lunar_date)
        pre_age = yr - birth_lunar_year
        next_bday_d = (
            _lunar_birthday_in_year(yr + 1, birth_lunar_date)
            if (
                bday_d <= LUNAR_SUPPLEMENT_END
                and effective_age_tz != timezone_name
                and yr < 2100
            )
            else None
        )
    post_age = pre_age + 1
    segments: list[tuple[WindowValue, WindowValue, int]] = []
    if (
        isinstance(yr_start, datetime)
        and isinstance(yr_end, datetime)
        and (resolved_year_divide == "lichun" or bday_d <= LUNAR_SUPPLEMENT_END)
    ):
        pre_ivs, post_ivs = _birthday_partition_intervals(
            bday_d, yr_start, yr_end, effective_age_tz, day_divide=resolved_day_divide
        )
        if pre_age >= 1:
            segments.extend((ps, pe, pre_age) for ps, pe in pre_ivs)
        if next_bday_d is not None and (
            resolved_year_divide == "lichun" or next_bday_d <= LUNAR_SUPPLEMENT_END
        ):
            for ps, pe in post_ivs:
                mid_ivs, nxt_ivs = _birthday_partition_intervals(
                    next_bday_d,
                    ps,
                    pe,
                    effective_age_tz,
                    day_divide=resolved_day_divide,
                )
                if post_age >= 1:
                    segments.extend((ms, me, post_age) for ms, me in mid_ivs)
                if post_age + 1 >= 1:
                    segments.extend((ns, ne, post_age + 1) for ns, ne in nxt_ivs)
        elif post_age >= 1:
            segments.extend((ps, pe, post_age) for ps, pe in post_ivs)
    elif pre_age >= 1:
        segments.append((yr_start, yr_end, pre_age))
    segments.sort(
        key=lambda item: (
            utc_ordering_key(item[0]) if isinstance(item[0], datetime) else str(item[0])
        )
    )
    if not has_window and segments:
        merged: list[tuple[WindowValue, WindowValue, int]] = []
        for seg_s, seg_e, seg_age in segments:
            if (
                merged
                and merged[-1][2] == seg_age
                and isinstance(merged[-1][1], datetime)
                and isinstance(seg_s, datetime)
                and (
                    seg_s.astimezone(timezone.utc)
                    - merged[-1][1].astimezone(timezone.utc)
                )
                <= timedelta(microseconds=1)
            ):
                merged[-1] = (merged[-1][0], seg_e, merged[-1][2])
            else:
                merged.append((seg_s, seg_e, seg_age))
        return merged
    return segments


def _yearly_cross_tz_segments(
    yr: int,
    yr_start: datetime,
    yr_end: datetime,
    *,
    birth_lunar_year: int,
    resolved_day_divide: ZiweiDayDivide,
    effective_age_tz: str,
) -> list[tuple[WindowValue, WindowValue, int]] | None:
    age_start, age_end = _year_bounds_for_divide(
        yr,
        year_divide="lunar_new_year",
        timezone_name=effective_age_tz,
        day_divide=resolved_day_divide,
    )
    if not (isinstance(age_start, datetime) and isinstance(age_end, datetime)):
        return None
    base_age = yr - birth_lunar_year + 1
    segs: list[tuple[WindowValue, WindowValue, int]] = []
    if yr > 1899 and yr_start < age_start and base_age - 1 >= 1:
        age_prev = (
            age_start.astimezone(timezone.utc) - timedelta(microseconds=1)
        ).astimezone(age_start.tzinfo)
        pre_end = min(yr_end, age_prev, key=utc_ordering_key)
        if utc_ordering_key(yr_start) <= utc_ordering_key(pre_end):
            segs.append((yr_start, pre_end, base_age - 1))
    mid_s = max(yr_start, age_start, key=utc_ordering_key)
    mid_e = yr_end if yr == 2100 else min(yr_end, age_end, key=utc_ordering_key)
    if utc_ordering_key(mid_s) <= utc_ordering_key(mid_e):
        segs.append((mid_s, mid_e, base_age))
    if yr < 2100 and utc_ordering_key(yr_end) > utc_ordering_key(age_end):
        age_next = (
            age_end.astimezone(timezone.utc) + timedelta(microseconds=1)
        ).astimezone(age_end.tzinfo)
        post_start = max(yr_start, age_next, key=utc_ordering_key)
        if utc_ordering_key(post_start) <= utc_ordering_key(yr_end):
            segs.append((post_start, yr_end, base_age + 1))
    return segs


def _format_yearly_row(
    palaces: list[dict[str, Any]],
    sihua_rules: dict[str, dict[str, str]],
    yr: int,
    age: int,
    *,
    natal_year_branch: str,
    resolved_gender: str,
    known: bool,
    seg_start: WindowValue | None = None,
    seg_end: WindowValue | None = None,
) -> dict[str, Any]:
    stem, branch = lunar_year_ganzhi(yr)
    palace = _palace_by_branch(palaces, branch)
    entry: dict[str, Any] = {
        "lunar_year": yr,
        "nominal_age": age,
        "year_ganzhi": f"{stem}{branch}",
        "palace_name": palace["palace_name"],
        "palace_branch": branch,
        "palace_ganzhi": palace["palace_ganzhi"],
        "mutagen": dict(sihua_rules[stem]),
    }
    if seg_start is not None and seg_end is not None:
        entry["start"] = (
            seg_start.isoformat()
            if isinstance(seg_start, (date, datetime))
            else str(seg_start)
        )
        entry["end"] = (
            seg_end.isoformat()
            if isinstance(seg_end, (date, datetime))
            else str(seg_end)
        )
    if known and age >= 1:
        entry["xiaoxian_branch"] = xiaoxian_branch(
            natal_year_branch, age, resolved_gender
        )
    return entry


def build_yearly_list(
    palaces: list[dict[str, Any]],
    *,
    birth_lunar_year: int,
    natal_year_branch: str,
    start_lunar_year: int,
    gender: str,
    sihua_rules: dict[str, dict[str, str]],
    count: int = 10,
    window_start: str | None = None,
    window_end: str | None = None,
    year_divide: ZiweiYearDivide = DEFAULT_ZIWEI_YEAR_DIVIDE,
    day_divide: ZiweiDayDivide = DEFAULT_ZIWEI_DAY_DIVIDE,
    age_divide: ZiweiAgeDivide = DEFAULT_ZIWEI_AGE_DIVIDE,
    birth_lunar_date: Mapping[str, Any] | None = None,
    birth_eff_date: date | None = None,
    timezone_name: str = DEFAULT_BIRTH_TIMEZONE,
    window_timezone_name: str | None = None,
    age_timezone_name: str | None = None,
    truncation_out: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    effective_age_tz = age_timezone_name or timezone_name
    resolved_year_divide = validate_year_divide(year_divide)
    resolved_day_divide = validate_day_divide(day_divide)
    resolved_age_divide = validate_age_divide(age_divide)
    resolved_gender = canonical_gender(gender)
    known = resolved_gender in {"male", "female"}
    has_window = window_start is not None or window_end is not None
    ws_bound, we_bound = (
        _resolve_window_bounds_for_divide(
            window_start,
            window_end,
            timezone_name=window_timezone_name or timezone_name,
        )
        if has_window
        else (None, None)
    )
    supported_span = (
        _supported_lunar_window_bounds(
            ws_bound,
            we_bound,
            year_divide=resolved_year_divide,
            timezone_name=timezone_name,
            window_timezone_name=window_timezone_name,
        )
        if has_window
        else None
    )
    rows: list[dict[str, Any]] = []
    truncated_2100 = False

    def _emit_row(
        yr: int,
        age: int,
        *,
        seg_start: WindowValue | None = None,
        seg_end: WindowValue | None = None,
    ) -> None:
        nonlocal truncated_2100
        rows.append(
            _format_yearly_row(
                palaces,
                sihua_rules,
                yr,
                age,
                natal_year_branch=natal_year_branch,
                resolved_gender=resolved_gender,
                known=known,
                seg_start=seg_start,
                seg_end=seg_end,
            )
        )
        if has_window and supported_span is not None and yr == 2100:
            truncated_2100 = True

    birthday_split = resolved_age_divide == "birthday" and (
        (resolved_year_divide == "lunar_new_year" and birth_lunar_date is not None)
        or (resolved_year_divide == "lichun" and birth_eff_date is not None)
    )
    for offset in range(count):
        yr = start_lunar_year + offset
        if has_window and supported_span is not None and (yr < 1899 or yr > 2100):
            continue
        if birthday_split and (resolved_year_divide == "lichun" or 1899 <= yr <= 2100):
            yr_start, yr_end = _year_bounds_for_divide(
                yr,
                year_divide=resolved_year_divide,
                timezone_name=timezone_name,
                day_divide=resolved_day_divide,
            )
            if has_window and not overlaps_window(yr_start, yr_end, ws_bound, we_bound):
                continue
            for seg_s, seg_e, seg_age in _yearly_birthday_segments(
                yr,
                yr_start,
                yr_end,
                birth_lunar_year=birth_lunar_year,
                resolved_year_divide=resolved_year_divide,
                resolved_day_divide=resolved_day_divide,
                birth_lunar_date=birth_lunar_date,
                birth_eff_date=birth_eff_date,
                timezone_name=timezone_name,
                effective_age_tz=effective_age_tz,
                has_window=has_window,
            ):
                if not has_window or overlaps_window(seg_s, seg_e, ws_bound, we_bound):
                    _emit_row(yr, seg_age, seg_start=seg_s, seg_end=seg_e)
            continue
        if has_window:
            yr_start, yr_end = _year_bounds_for_divide(
                yr,
                year_divide=resolved_year_divide,
                timezone_name=timezone_name,
                day_divide=resolved_day_divide,
            )
            if not overlaps_window(yr_start, yr_end, ws_bound, we_bound):
                continue
            if (
                resolved_year_divide == "lunar_new_year"
                and effective_age_tz != timezone_name
                and isinstance(yr_start, datetime)
                and isinstance(yr_end, datetime)
            ):
                segs = _yearly_cross_tz_segments(
                    yr,
                    yr_start,
                    yr_end,
                    birth_lunar_year=birth_lunar_year,
                    resolved_day_divide=resolved_day_divide,
                    effective_age_tz=effective_age_tz,
                )
                if segs is not None:
                    for seg_s, seg_e, seg_age in segs:
                        if overlaps_window(seg_s, seg_e, ws_bound, we_bound):
                            _emit_row(yr, seg_age, seg_start=seg_s, seg_end=seg_e)
                    continue
        _emit_row(yr, yr - birth_lunar_year + 1)
    if truncated_2100 and truncation_out is not None:
        truncation_out.append(
            {
                "section": "yearly_list",
                "lunar_year": 2100,
                "clamped_end_date": LUNAR_SUPPLEMENT_END.isoformat(),
            }
        )
    return rows


def build_monthly_list(
    palaces: list[dict[str, Any]],
    *,
    target_year_stem: str,
    doujun_branch: str,
    sihua_rules: dict[str, dict[str, str]],
    target_lunar_year: int | None = None,
    target_solar_year: int | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    rule_profile: str = DEFAULT_ZIWEI_PROFILE,
    natal_leap_month_policy: ZiweiNatalLeapMonthPolicy | None = None,
    horoscope_divide: ZiweiHoroscopeDivide = DEFAULT_ZIWEI_HOROSCOPE_DIVIDE,
    day_divide: ZiweiDayDivide = DEFAULT_ZIWEI_DAY_DIVIDE,
    timezone_name: str = DEFAULT_BIRTH_TIMEZONE,
) -> list[dict[str, Any]]:
    resolved_horoscope_divide = validate_horoscope_divide(horoscope_divide)
    resolved_day_divide = validate_day_divide(day_divide)
    doujun_idx = ZIWEI_BRANCH_SEQUENCE.index(doujun_branch)
    has_window = window_start is not None or window_end is not None

    if resolved_horoscope_divide == "exact":
        solar_year = (
            target_solar_year if target_solar_year is not None else target_lunar_year
        )
        if solar_year is None:
            raise ValueError("节气月建流月列表需要 target_solar_year")
        ws_bound, we_bound = (
            _resolve_window_bounds_for_divide(
                window_start, window_end, timezone_name=timezone_name
            )
            if has_window
            else (None, None)
        )
        rows: list[dict[str, Any]] = []
        for win in solar_month_windows_for_bazi_year(solar_year, timezone_name):
            if has_window and not overlaps_window(
                win["start"],
                win["end"] - timedelta(microseconds=1),
                ws_bound,
                we_bound,
            ):
                continue
            ordinal = int(win["solar_month_ordinal"])
            m_branch = ZIWEI_BRANCH_SEQUENCE[(doujun_idx + ordinal - 1) % 12]
            m_stem = str(win["month_stem"])
            palace = _palace_by_branch(palaces, m_branch)
            rows.append(
                {
                    "solar_year": int(win["solar_year"]),
                    "solar_month_ordinal": ordinal,
                    "start_term": str(win["start_term"]),
                    "end_term": str(win["end_term"]),
                    "start": win["start"].isoformat(timespec="seconds"),
                    "end": win["end"].isoformat(timespec="seconds"),
                    "month_ganzhi": f"{m_stem}{win['month_branch']}",
                    "palace_name": palace["palace_name"],
                    "palace_branch": m_branch,
                    "palace_ganzhi": palace["palace_ganzhi"],
                    "mutagen": dict(sihua_rules[m_stem]),
                }
            )
        return rows

    yin_stem_base = (HEAVENLY_STEMS.index(target_year_stem) * 2 + 2) % 10
    ws_bound, we_bound = (
        _resolve_window_bounds_for_divide(
            window_start, window_end, timezone_name=timezone_name
        )
        if has_window
        else (None, None)
    )
    month_bounds = (
        lunar_month_bounds_for_year(
            target_lunar_year,
            profile=rule_profile,
            natal_leap_month_policy=natal_leap_month_policy,
        )
        if target_lunar_year is not None and has_window
        else None
    )
    rows = []
    for month_num in range(1, 13):
        if month_bounds is not None:
            bounds = month_bounds.get(month_num)
            if bounds is None:
                continue
            m_start, m_end = _lunar_date_bounds_local(
                bounds[0], bounds[1], timezone_name, day_divide=resolved_day_divide
            )
            if not overlaps_window(m_start, m_end, ws_bound, we_bound):
                continue
            _, active_m_ivs = _birthday_partition_intervals(
                bounds[0],
                m_start,
                m_end,
                timezone_name,
                day_divide=resolved_day_divide,
            )
            next_m_d = bounds[1] + timedelta(days=1)
            filtered_m_ivs: list[tuple[datetime, datetime]] = []
            for iv_s, iv_e in active_m_ivs:
                pre_ivs, _ = _birthday_partition_intervals(
                    next_m_d,
                    iv_s,
                    iv_e,
                    timezone_name,
                    day_divide=resolved_day_divide,
                )
                filtered_m_ivs.extend(pre_ivs)
            if not any(
                overlaps_window(iv_s, iv_e, ws_bound, we_bound)
                for iv_s, iv_e in filtered_m_ivs
            ):
                continue
        m_branch = ZIWEI_BRANCH_SEQUENCE[(doujun_idx + month_num - 1) % 12]
        m_stem = HEAVENLY_STEMS[(yin_stem_base + month_num - 1) % 10]
        palace = _palace_by_branch(palaces, m_branch)
        entry: dict[str, Any] = {
            "lunar_month": month_num,
            "month_ganzhi": f"{m_stem}{ZIWEI_BRANCH_SEQUENCE[(month_num - 1) % 12]}",
            "palace_name": palace["palace_name"],
            "palace_branch": m_branch,
            "palace_ganzhi": palace["palace_ganzhi"],
            "mutagen": dict(sihua_rules[m_stem]),
        }
        if target_lunar_year is not None:
            entry["lunar_year"] = target_lunar_year
        rows.append(entry)
    return rows


def _build_stacked_sihua(
    palaces: list[dict[str, Any]],
    *,
    natal_sihua: dict[str, str],
    scopes: dict[ZiweiScopeName, dict[str, Any]],
) -> dict[str, Any]:
    """Summarize cross-layer SiHua overlaps across natal and active timing scopes."""
    star_locations: dict[str, tuple[str, str]] = {}
    palace_order: dict[str, int] = {}
    for idx, palace in enumerate(palaces):
        palace_order[palace["palace_name"]] = idx
        for star in palace["stars_detail"]:
            star_locations.setdefault(
                star["name"], (palace["palace_name"], palace["palace_branch"])
            )

    evaluated_layers: list[str] = ["natal"]
    layer_mutagens: list[tuple[str, dict[str, str]]] = [("natal", natal_sihua)]
    for scope_name, record in scopes.items():
        if record.get("status") in {"not_started", "unavailable"}:
            continue
        mutagen = record.get("mutagen")
        if mutagen:
            evaluated_layers.append(scope_name)
            layer_mutagens.append((scope_name, mutagen))

    by_star_raw: dict[str, list[str]] = {}
    by_palace_raw: dict[tuple[str, str], list[str]] = {}
    for layer, mutagen in layer_mutagens:
        for tr, star_name in mutagen.items():
            by_star_raw.setdefault(star_name, []).append(f"{layer}:{tr}")
            loc = star_locations.get(star_name)
            if loc is not None:
                by_palace_raw.setdefault(loc, []).append(f"{layer}:{tr}:{star_name}")

    by_star = [
        {
            "star": star_name,
            "natal_palace_name": (
                loc[0] if (loc := star_locations.get(star_name)) else None
            ),
            "natal_branch": loc[1] if loc else None,
            "hits": hits,
        }
        for star_name, hits in sorted(
            ((s, h) for s, h in by_star_raw.items() if len(h) >= 2),
            key=lambda item: (-len(item[1]), item[0]),
        )
    ]

    by_palace = [
        {
            "natal_palace_name": pname,
            "natal_branch": pbranch,
            "hits": hits,
        }
        for (pname, pbranch), hits in sorted(
            ((loc, h) for loc, h in by_palace_raw.items() if len(h) >= 2),
            key=lambda item: (-len(item[1]), palace_order[item[0][0]]),
        )
    ]

    return {
        "layers_evaluated": evaluated_layers,
        "by_star": by_star,
        "by_palace": by_palace,
    }


def _attach_flowing_stars_and_links(
    scope_records: list[dict[str, Any]],
    *,
    palaces: list[dict[str, Any]],
    daxian: dict[str, Any],
    target_state: Any,
    target_year_branch: str,
    month_pillar_branch: str,
    target_month: int,
    doujun_branch: str,
    monthly_doujun_branch: str,
    exact_bazi_year: int | None,
    exact_month_ordinal: int | None,
    exact_start_term: str | None,
    exact_end_term: str | None,
    rule_profile: str,
    resolved_day_divide: ZiweiDayDivide,
    resolved_year_divide: ZiweiYearDivide,
    resolved_horoscope_divide: ZiweiHoroscopeDivide,
) -> None:
    if target_state.is_late_zi:
        suffix = "晚子算次日" if resolved_day_divide == "forward" else "晚子算当日"
        day_label = "目标次日" if resolved_day_divide == "forward" else "目标当日"
        day_origin = f"{day_label}日干（{suffix}）"
        hour_origin = f"{day_label}早子时干（{suffix}）"
    else:
        day_origin = "目标日柱天干"
        hour_origin = "目标时柱天干"
    stem_origins = (
        "本命所临宫干",
        "本命所临宫干",
        "目标农历年干" if resolved_year_divide == "lunar_new_year" else "目标立春年干",
        (
            "目标节气月干"
            if resolved_horoscope_divide == "exact"
            else "目标农历月序五虎遁月干"
        ),
        day_origin,
        hour_origin,
    )
    star_inputs: dict[ZiweiScopeName, tuple[str | None, str]] = {
        "decadal": (daxian["branch"], "decadal_palace"),
        "yearly": (
            target_year_branch,
            (
                "target_lunar_year_pillar"
                if resolved_year_divide == "lunar_new_year"
                else "target_lichun_year_pillar"
            ),
        ),
        "monthly": (
            month_pillar_branch,
            (
                "target_solar_month_pillar"
                if resolved_horoscope_divide == "exact"
                else "target_effective_lunar_month_pillar"
            ),
        ),
        "daily": (target_state.day_branch, "target_day_pillar"),
        "hourly": (target_state.hour_branch, "target_hour_pillar"),
    }
    for scope_record, stem_origin in zip(scope_records, stem_origins, strict=True):
        if scope_record.get("status") in {"not_started", "unavailable"}:
            continue
        scope_record["stem_origin"] = stem_origin
        scope_record["palace_map"] = scope_palace_map(scope_record["branch"], palaces)
        roles = _scope_roles_by_branch(scope_record["branch"])
        scope_key: ZiweiScopeName = scope_record["scope"]
        if scope_key in star_inputs:
            pillar_branch, branch_origin = star_inputs[scope_key]
            assert pillar_branch is not None
            basis: dict[str, Any] = {
                "stem": scope_record["stem"],
                "branch": pillar_branch,
                "branch_origin": branch_origin,
            }
            if scope_key == "monthly":
                basis["monthly_doujun_branch"] = monthly_doujun_branch
                if monthly_doujun_branch != doujun_branch:
                    basis["year_boundary_mismatch"] = True
                if resolved_horoscope_divide == "exact":
                    basis.update(
                        horoscope_divide="exact",
                        solar_year=exact_bazi_year,
                        solar_month_ordinal=exact_month_ordinal,
                        start_term=exact_start_term,
                        end_term=exact_end_term,
                    )
                basis.update(
                    effective_lunar_month=target_month,
                    lunar_date={
                        "year": target_state.lunar_year,
                        "month": target_state.lunar_month,
                        "day": target_state.lunar_day,
                        "is_leap_month": target_state.is_leap_month,
                    },
                )
            scope_record["flowing_star_basis"] = basis
            flowing_list = flowing_horoscope_stars(
                roles,
                scope=scope_key,
                stem=scope_record["stem"],
                pillar_branch=pillar_branch,
            )
            if scope_key == "yearly" and rule_profile == "quanshu_v2_excerpt":
                flowing_list.extend(
                    annual_text_stars(roles, year_branch=target_year_branch)
                )
                scope_record["annual_sansha"] = annual_sansha(target_year_branch)
            scope_record["flowing_stars"] = {
                FLOWING_STAR_ZH_TO_EN[row["star"]]: (
                    f"{row['branch']}({row['scope_palace_name']})"
                )
                for row in flowing_list
            }
        scope_record["mutagen_natal_links"] = _link_mutagen_to_natal_stars(
            scope_record["mutagen"], palaces, roles
        )


def _build_horoscope_yearly_list(
    *,
    palaces: list[dict[str, Any]],
    sihua_rules: dict[str, dict[str, str]],
    daxian: dict[str, Any],
    effective_birth_year: int,
    natal_year_branch: str,
    resolved_gender: str,
    target_state: Any,
    target_seed: MetaphysicsSeed,
    age_calendar: dict[str, Any],
    birth_lunar_date: Mapping[str, Any] | None,
    birth_eff_date: date | None,
    birth_tz: str,
    window_start: str | None,
    window_end: str | None,
    resolved_year_divide: ZiweiYearDivide,
    resolved_day_divide: ZiweiDayDivide,
    resolved_age_divide: ZiweiAgeDivide,
    truncation_records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    has_window = window_start is not None or window_end is not None
    if has_window:
        ws_yr, we_yr, _, _ = _window_year_span(
            window_start,
            window_end,
            timezone_name=target_seed.timezone,
            window_timezone_name=target_seed.timezone,
            fallback_start_year=effective_birth_year,
            default_span_years=11,
        )
        start_yr = max(effective_birth_year, ws_yr)
        year_count = max(0, we_yr - start_yr + 1)
        trunc_target: list[dict[str, Any]] | None = truncation_records
    else:
        if daxian.get("status") == "computed":
            lo_age = int(
                _palace_by_branch(palaces, daxian["branch"])["daxian"].split("~")[0]
            )
            decade_start_year = effective_birth_year + lo_age - 1
        else:
            decade_start_year = effective_birth_year
        if resolved_age_divide == "birthday":
            target_effective_year = int(age_calendar["target_effective_year"])
            start_yr = min(decade_start_year, target_effective_year)
            needed_end_year = max(
                decade_start_year + 9,
                int(target_state.lunar_year),
                target_effective_year,
                effective_birth_year + int(age_calendar["nominal_age"]) - 1,
            )
            year_count = max(10, needed_end_year - start_yr + 1)
        else:
            start_yr = decade_start_year
            year_count = 10
        trunc_target = None
    return build_yearly_list(
        palaces,
        birth_lunar_year=effective_birth_year,
        natal_year_branch=natal_year_branch,
        start_lunar_year=start_yr,
        gender=resolved_gender,
        sihua_rules=sihua_rules,
        count=year_count,
        window_start=window_start,
        window_end=window_end,
        year_divide=resolved_year_divide,
        day_divide=resolved_day_divide,
        age_divide=resolved_age_divide,
        birth_lunar_date=birth_lunar_date,
        birth_eff_date=birth_eff_date,
        timezone_name=target_seed.timezone,
        window_timezone_name=target_seed.timezone,
        age_timezone_name=birth_tz,
        truncation_out=trunc_target,
    )


def _build_horoscope_monthly_list(
    *,
    chart: dict[str, Any],
    palaces: list[dict[str, Any]],
    sihua_rules: dict[str, dict[str, str]],
    natal_month: int,
    effective_birth_year: int,
    target_state: Any,
    target_seed: MetaphysicsSeed,
    birth_seed: MetaphysicsSeed | None,
    exact_bazi_year: int | None,
    monthly_doujun_branch: str,
    rule_profile: str,
    leap_policy: ZiweiNatalLeapMonthPolicy | None,
    resolved_horoscope_divide: ZiweiHoroscopeDivide,
    resolved_year_divide: ZiweiYearDivide,
    resolved_day_divide: ZiweiDayDivide,
    window_start: str | None,
    window_end: str | None,
    truncation_records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    is_exact_month = resolved_horoscope_divide == "exact"
    has_window = window_start is not None or window_end is not None
    if not has_window:
        target_yr = exact_bazi_year if is_exact_month else int(target_state.lunar_year)
        assert target_yr is not None
        return build_monthly_list(
            palaces,
            target_year_stem=lunar_year_ganzhi(target_yr)[0],
            doujun_branch=monthly_doujun_branch,
            sihua_rules=sihua_rules,
            target_lunar_year=target_yr,
            target_solar_year=target_yr if is_exact_month else None,
            window_start=window_start,
            window_end=window_end,
            rule_profile=rule_profile,
            natal_leap_month_policy=leap_policy,
            horoscope_divide=resolved_horoscope_divide,
            day_divide=resolved_day_divide,
            timezone_name=target_seed.timezone,
        )

    if is_exact_month:
        assert exact_bazi_year is not None
        fallback_yr = exact_bazi_year
        min_yr = (
            effective_birth_year
            if resolved_year_divide == "lichun"
            else (
                get_bazi_year(birth_seed.input_datetime, target_seed.timezone)
                if birth_seed is not None
                else effective_birth_year - 1
            )
        )
    else:
        fallback_yr = int(target_state.lunar_year)
        min_yr = effective_birth_year
    ws_yr, we_yr, ws_bound, we_bound = _window_year_span(
        window_start,
        window_end,
        timezone_name=target_seed.timezone,
        fallback_start_year=fallback_yr,
        default_span_years=2,
    )
    month_yr_divide: ZiweiYearDivide = "lichun" if is_exact_month else "lunar_new_year"
    month_supported_span = _supported_lunar_window_bounds(
        ws_bound,
        we_bound,
        year_divide=month_yr_divide,
        timezone_name=target_seed.timezone,
    )
    monthly_rows: list[dict[str, Any]] = []
    for yr in range(max(min_yr, ws_yr), we_yr + 1):
        if month_supported_span is not None and (yr < 1899 or yr > 2100):
            continue
        yr_start, yr_end = _year_bounds_for_divide(
            yr,
            year_divide=month_yr_divide,
            timezone_name=target_seed.timezone,
            day_divide=resolved_day_divide,
        )
        if not overlaps_window(yr_start, yr_end, ws_bound, we_bound):
            continue
        yr_stem, yr_branch = lunar_year_ganzhi(yr)
        yr_doujun = compute_doujun_branch(yr_branch, natal_month, chart["hour_branch"])
        yr_months = build_monthly_list(
            palaces,
            target_year_stem=yr_stem,
            doujun_branch=yr_doujun,
            sihua_rules=sihua_rules,
            target_lunar_year=yr,
            target_solar_year=yr if is_exact_month else None,
            window_start=window_start,
            window_end=window_end,
            rule_profile=rule_profile,
            natal_leap_month_policy=leap_policy,
            horoscope_divide=resolved_horoscope_divide,
            day_divide=resolved_day_divide,
            timezone_name=target_seed.timezone,
        )
        monthly_rows.extend(yr_months)
        if (
            month_supported_span is not None
            and yr == 2100
            and any(row.get("lunar_month") == 12 for row in yr_months)
        ):
            truncation_records.append(
                {
                    "section": "monthly_list",
                    "lunar_year": 2100,
                    "lunar_month": 12,
                    "clamped_end_date": LUNAR_SUPPLEMENT_END.isoformat(),
                }
            )
    return monthly_rows


def _resolve_horoscope_rules(
    chart: dict[str, Any],
    day_divide: str | None,
    horoscope_divide: str | None,
    age_divide: str | None,
) -> tuple[
    ZiweiSchool,
    str,
    str,
    Any,
    ZiweiDayDivide,
    ZiweiYearDivide,
    ZiweiHoroscopeDivide,
    ZiweiAgeDivide,
    ZiweiNatalLeapMonthPolicy | None,
]:
    ruleset_in = chart.get("ruleset", {})
    school, rule_profile = resolve_school_and_profile(
        ruleset_in.get("school", DEFAULT_ZIWEI_SCHOOL),
        ruleset_in.get("id", DEFAULT_ZIWEI_PROFILE),
    )
    astro_type = ruleset_in.get("astro_type", "heaven")
    sihua_source = validate_sihua_source(ruleset_in.get("sihua_source", "rule_profile"))
    chart_day_divide = validate_day_divide(
        str(
            ruleset_in.get("day_divide")
            or chart.get("calendar_rules", {}).get("day_divide")
            or DEFAULT_ZIWEI_DAY_DIVIDE
        )
    )
    resolved_day_divide = (
        validate_day_divide(day_divide) if day_divide is not None else chart_day_divide
    )
    if resolved_day_divide != chart_day_divide:
        raise ValueError("本命与运限晚子分日口径不一致，须按同一口径重建命盘")
    resolved_year_divide = validate_year_divide(
        str(ruleset_in.get("year_divide", DEFAULT_ZIWEI_YEAR_DIVIDE))
    )
    resolved_horoscope_divide = validate_horoscope_divide(
        horoscope_divide
        if horoscope_divide is not None
        else ruleset_in.get("horoscope_divide", DEFAULT_ZIWEI_HOROSCOPE_DIVIDE)
    )
    resolved_age_divide = validate_age_divide(
        age_divide
        if age_divide is not None
        else ruleset_in.get("age_divide", DEFAULT_ZIWEI_AGE_DIVIDE)
    )
    return (
        school,
        rule_profile,
        astro_type,
        sihua_source,
        resolved_day_divide,
        resolved_year_divide,
        resolved_horoscope_divide,
        resolved_age_divide,
        ruleset_in.get("leap_month_rule"),
    )


def _assemble_horoscope_scopes(
    *,
    chart: dict[str, Any],
    palaces: list[dict[str, Any]],
    sihua_rules: dict[str, dict[str, str]],
    target_seed: MetaphysicsSeed,
    target_state: Any,
    nominal_age: int,
    first_daxian_age: int,
    natal_year_branch: str,
    resolved_gender: str,
    rule_profile: str,
    leap_policy: ZiweiNatalLeapMonthPolicy | None,
    resolved_day_divide: ZiweiDayDivide,
    resolved_year_divide: ZiweiYearDivide,
    resolved_horoscope_divide: ZiweiHoroscopeDivide,
    scopes: Sequence[ZiweiScopeName] | None,
) -> tuple[
    dict[str, Any],
    dict[ZiweiScopeName, dict[str, Any]],
    str,
    str,
    int | None,
    int,
]:
    target_year_stem, target_year_branch = (
        target_state.year_stem,
        target_state.year_branch,
    )
    is_gender_known = resolved_gender in {"male", "female"}
    if nominal_age < first_daxian_age:
        daxian = _inactive_scope(
            "decadal",
            status="not_started",
            reason="before_bureau_start_age",
            first_age=first_daxian_age,
        )
    elif not is_gender_known:
        daxian = _unavailable_gender_scope("decadal", first_age=first_daxian_age)
    else:
        daxian_palace = palace_for_nominal_age(palaces, nominal_age)
        daxian = _horoscope_scope(
            "decadal", daxian_palace, daxian_palace["palace_ganzhi"][0], sihua_rules
        )
        daxian["status"] = "computed"
        daxian["first_age"] = first_daxian_age
    if not is_gender_known:
        xiaoxian = _unavailable_gender_scope("minor_limit")
    else:
        xiao_palace = _palace_by_branch(
            palaces, xiaoxian_branch(natal_year_branch, nominal_age, resolved_gender)
        )
        xiaoxian = _horoscope_scope(
            "minor_limit", xiao_palace, xiao_palace["palace_ganzhi"][0], sihua_rules
        )

    natal_month = int(chart["calendar_rules"]["effective_birth_month"])
    target_month = effective_lunar_month(
        target_state.lunar_month,
        target_state.lunar_day,
        target_state.is_leap_month,
        rule_profile,
        natal_leap_month_policy=leap_policy,
    )
    doujun_branch = compute_doujun_branch(
        target_year_branch, natal_month, chart["hour_branch"]
    )
    exact_bazi_year: int | None = None
    exact_month_ordinal: int | None = None
    exact_start_term: str | None = None
    exact_end_term: str | None = None
    if resolved_horoscope_divide == "exact":
        (
            exact_bazi_year,
            month_stem,
            month_pillar_branch,
            exact_start_term,
            exact_end_term,
        ) = resolve_exact_month_context(
            target_seed.input_datetime,
            target_seed.timezone,
            year_divide=resolved_year_divide,
        )
        exact_month_ordinal = ZIWEI_BRANCH_SEQUENCE.index(month_pillar_branch) + 1
        monthly_doujun_branch = compute_doujun_branch(
            lunar_year_ganzhi(exact_bazi_year)[1], natal_month, chart["hour_branch"]
        )
        month_index = (
            ZIWEI_BRANCH_SEQUENCE.index(monthly_doujun_branch) + exact_month_ordinal - 1
        ) % 12
    else:
        lunar_yr_stem, lunar_yr_branch = lunar_year_ganzhi(target_state.lunar_year)
        monthly_doujun_branch = compute_doujun_branch(
            lunar_yr_branch, natal_month, chart["hour_branch"]
        )
        month_index = (
            ZIWEI_BRANCH_SEQUENCE.index(monthly_doujun_branch) + target_month - 1
        ) % 12
        month_stem = HEAVENLY_STEMS[
            (HEAVENLY_STEMS.index(lunar_yr_stem) * 2 + 2 + target_month - 1) % 10
        ]
        month_pillar_branch = ZIWEI_BRANCH_SEQUENCE[(target_month - 1) % 12]

    day_index = (month_index + target_state.lunar_day - 1) % 12
    hour_index = (day_index + EARTHLY_BRANCHES.index(target_state.hour_branch)) % 12
    flowing_layers: tuple[tuple[ZiweiScopeName, int, str], ...] = (
        ("monthly", month_index, month_stem),
        ("daily", day_index, target_state.day_stem),
        ("hourly", hour_index, target_state.hour_stem),
    )
    scope_records = [
        daxian,
        xiaoxian,
        _horoscope_scope(
            "yearly",
            _palace_by_branch(palaces, target_year_branch),
            target_year_stem,
            sihua_rules,
        ),
        *(
            _horoscope_scope(
                scope_name,
                _palace_by_branch(palaces, ZIWEI_BRANCH_SEQUENCE[index]),
                stem,
                sihua_rules,
            )
            for scope_name, index, stem in flowing_layers
        ),
    ]
    _attach_flowing_stars_and_links(
        scope_records,
        palaces=palaces,
        daxian=daxian,
        target_state=target_state,
        target_year_branch=target_year_branch,
        month_pillar_branch=month_pillar_branch,
        target_month=target_month,
        doujun_branch=doujun_branch,
        monthly_doujun_branch=monthly_doujun_branch,
        exact_bazi_year=exact_bazi_year,
        exact_month_ordinal=exact_month_ordinal,
        exact_start_term=exact_start_term,
        exact_end_term=exact_end_term,
        rule_profile=rule_profile,
        resolved_day_divide=resolved_day_divide,
        resolved_year_divide=resolved_year_divide,
        resolved_horoscope_divide=resolved_horoscope_divide,
    )
    scopes_by_name: dict[ZiweiScopeName, dict[str, Any]] = {
        rec["scope"]: rec for rec in scope_records
    }
    selected_scopes: dict[ZiweiScopeName, dict[str, Any]] = (
        {
            name: scopes_by_name[name]
            for name in dict.fromkeys(scopes)
            if name in scopes_by_name
        }
        if scopes is not None
        else scopes_by_name
    )
    return (
        daxian,
        selected_scopes,
        doujun_branch,
        monthly_doujun_branch,
        exact_bazi_year,
        natal_month,
    )


def build_ziwei_horoscope(
    *,
    chart: dict[str, Any],
    gender: str,
    target_seed: MetaphysicsSeed,
    birth_seed: MetaphysicsSeed | None = None,
    day_divide: str | None = None,
    horoscope_divide: str | None = None,
    age_divide: str | None = None,
    scopes: Sequence[ZiweiScopeName] | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    """Compute six horoscope scopes, active childhood limit, Doujun, and decadal/yearly/monthly horizons."""
    palaces = chart["palaces"]
    ruleset_in = chart.get("ruleset", {})
    (
        school,
        rule_profile,
        astro_type,
        sihua_source,
        resolved_day_divide,
        resolved_year_divide,
        resolved_horoscope_divide,
        resolved_age_divide,
        leap_policy,
    ) = _resolve_horoscope_rules(chart, day_divide, horoscope_divide, age_divide)
    sihua_rules = sihua_rules_for(
        ZIWEI_SIHUA_RULES, rule_profile, sihua_source=sihua_source, school=school
    )
    age_calendar = nominal_age_calendar(
        birth_seed=birth_seed,
        target_seed=target_seed,
        birth_placement_year=int(chart["lunar_date"]["year"]),
        basis="birth_civil_timezone",
        day_divide=resolved_day_divide,
        age_divide=resolved_age_divide,
        year_divide=resolved_year_divide,
    )
    target_state = resolve_ziwei_clock_state(
        target_seed,
        resolved_day_divide,
        technique="紫微斗数运限",
        year_divide=resolved_year_divide,
    )
    nominal_age = age_calendar["nominal_age"]
    effective_birth_year = int(age_calendar["birth_effective_year"])
    natal_year_branch = str(
        chart["calendar_cycles"]["year_branch_cycles"]["year_branch"]
    )
    resolved_gender = canonical_gender(gender)
    first_daxian_age = int(chart["wuxing_ju"]["number"])
    (
        daxian,
        selected_scopes,
        doujun_branch,
        monthly_doujun_branch,
        exact_bazi_year,
        natal_month,
    ) = _assemble_horoscope_scopes(
        chart=chart,
        palaces=palaces,
        sihua_rules=sihua_rules,
        target_seed=target_seed,
        target_state=target_state,
        nominal_age=nominal_age,
        first_daxian_age=first_daxian_age,
        natal_year_branch=natal_year_branch,
        resolved_gender=resolved_gender,
        rule_profile=rule_profile,
        leap_policy=leap_policy,
        resolved_day_divide=resolved_day_divide,
        resolved_year_divide=resolved_year_divide,
        resolved_horoscope_divide=resolved_horoscope_divide,
        scopes=scopes,
    )
    ruleset = ziwei_ruleset_metadata(
        rule_profile,
        school=school,
        astro_type=astro_type,
        sihua_source=sihua_source,
        day_divide=resolved_day_divide,
        year_divide=resolved_year_divide,
        horoscope_divide=resolved_horoscope_divide,
        age_divide=resolved_age_divide,
        natal_leap_month_policy=leap_policy,
    )
    if "brightness_table" in ruleset_in:
        ruleset["brightness_rule"] = ruleset_in["brightness_rule"]
        ruleset["brightness_table"] = dict(ruleset_in["brightness_table"])

    truncation_records: list[dict[str, Any]] = []
    birth_lunar_date = age_calendar.get("birth_lunar_date")
    birth_eff_date = (
        _effective_age_date(birth_seed.input_datetime, resolved_day_divide)
        if birth_seed is not None
        else None
    )
    birth_tz = birth_seed.timezone if birth_seed is not None else target_seed.timezone
    result: dict[str, Any] = {
        "engine": "fatebridge-offline",
        "school": school,
        "astro_type": astro_type,
        "nominal_age": nominal_age,
        "doujun_branch": doujun_branch,
        "annual_cycles": year_branch_cycles(
            target_state.year_branch,
            anchor_basis=(
                "target_lunar_year_branch"
                if resolved_year_divide == "lunar_new_year"
                else "target_lichun_year_branch"
            ),
            school=school,
        ),
        "natal_prerequisites": _natal_prerequisites(chart),
        "nominal_age_calendar": age_calendar,
        "childhood_limit": _build_childhood_limit(
            palaces, nominal_age, first_daxian_age, sihua_rules
        ),
        "calendar_rules": chart["calendar_rules"],
        "ruleset": ruleset,
        "interpretation_scope": {
            "contract_version": "scope_palace_mapping_v4",
            "scope_palace_meaning": "运限命宫活动索引所临的本命宫",
            "transformation_meaning": "本层四化连接本命星位；scope_palace_name 标记本层功能宫",
            "scope_palace_map_supported": True,
            "full_scope_palaces_supported": False,
        },
        "scopes": selected_scopes,
        "stacked_sihua": _build_stacked_sihua(
            palaces, natal_sihua=chart["sihua"], scopes=selected_scopes
        ),
        "decadal_list": build_decadal_list(
            palaces,
            sihua_rules,
            birth_lunar_year=effective_birth_year,
            window_start=window_start,
            window_end=window_end,
            year_divide=resolved_year_divide,
            day_divide=resolved_day_divide,
            age_divide=resolved_age_divide,
            birth_lunar_date=birth_lunar_date,
            birth_eff_date=birth_eff_date,
            timezone_name=birth_tz,
            window_timezone_name=target_seed.timezone,
            truncation_out=truncation_records,
        ),
        "yearly_list": _build_horoscope_yearly_list(
            palaces=palaces,
            sihua_rules=sihua_rules,
            daxian=daxian,
            effective_birth_year=effective_birth_year,
            natal_year_branch=natal_year_branch,
            resolved_gender=resolved_gender,
            target_state=target_state,
            target_seed=target_seed,
            age_calendar=age_calendar,
            birth_lunar_date=birth_lunar_date,
            birth_eff_date=birth_eff_date,
            birth_tz=birth_tz,
            window_start=window_start,
            window_end=window_end,
            resolved_year_divide=resolved_year_divide,
            resolved_day_divide=resolved_day_divide,
            resolved_age_divide=resolved_age_divide,
            truncation_records=truncation_records,
        ),
        "monthly_list": _build_horoscope_monthly_list(
            chart=chart,
            palaces=palaces,
            sihua_rules=sihua_rules,
            natal_month=natal_month,
            effective_birth_year=effective_birth_year,
            target_state=target_state,
            target_seed=target_seed,
            birth_seed=birth_seed,
            exact_bazi_year=exact_bazi_year,
            monthly_doujun_branch=monthly_doujun_branch,
            rule_profile=rule_profile,
            leap_policy=leap_policy,
            resolved_horoscope_divide=resolved_horoscope_divide,
            resolved_year_divide=resolved_year_divide,
            resolved_day_divide=resolved_day_divide,
            window_start=window_start,
            window_end=window_end,
            truncation_records=truncation_records,
        ),
    }
    if "calendar_basis" in chart:
        result["calendar_basis"] = {
            "birth": chart["calendar_basis"],
            "target": calendar_basis(
                target_seed,
                placement_label=target_state.placement_label,
                placement_context=target_state.lunar,
                day_divide=resolved_day_divide,
            ),
            "nominal_age_rule": age_calendar["rule"],
        }
    if truncation_records:
        result["coverage"] = {
            "status": "partial",
            "supported_calendar_end": LUNAR_SUPPLEMENT_END.isoformat(),
            "truncated_sections": list(
                dict.fromkeys(str(item["section"]) for item in truncation_records)
            ),
            "unverified_bounds": truncation_records,
        }
    return result
