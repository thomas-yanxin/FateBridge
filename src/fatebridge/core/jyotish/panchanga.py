"""Fast five-limb Vedic Panchanga using Swiss Ephemeris BIT_HINDU_RISING (<0.3 ms)."""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import datetime, timedelta, timezone, tzinfo
from fractions import Fraction
from typing import Any

from fatebridge.core.astro import runtime
from fatebridge.core.astro.time_scales import resolve_tt_from_ut1, utc_calendar_from_tt
from fatebridge.core.jyotish.ephemeris import resolve_sid_mode
from fatebridge.core.jyotish.vargas import longitude_ratio
from fatebridge.utils.astro_vocab import canonical_body_id
from fatebridge.utils.civil_time import CivilPoint
from fatebridge.utils.errors import EphemerisSourceError

TITHI_BASE = (
    ("Pratipada", "一"),
    ("Dwitiya", "二"),
    ("Tritiya", "三"),
    ("Chaturthi", "四"),
    ("Panchami", "五"),
    ("Shashthi", "六"),
    ("Saptami", "七"),
    ("Ashtami", "八"),
    ("Navami", "九"),
    ("Dashami", "十"),
    ("Ekadashi", "十一"),
    ("Dwadashi", "十二"),
    ("Trayodashi", "十三"),
    ("Chaturdashi", "十四"),
)
TITHI_LORDS = ("sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn", "rahu")
YOGAS = (
    ("Vishkambha", "障碍"),
    ("Priti", "喜悦"),
    ("Ayushman", "长寿"),
    ("Saubhagya", "福运"),
    ("Shobhana", "明丽"),
    ("Atiganda", "大险"),
    ("Sukarma", "善业"),
    ("Dhriti", "坚忍"),
    ("Shula", "矛刺"),
    ("Ganda", "险阻"),
    ("Vriddhi", "增长"),
    ("Dhruva", "恒定"),
    ("Vyaghata", "击破"),
    ("Harshana", "欢欣"),
    ("Vajra", "金刚"),
    ("Siddhi", "成就"),
    ("Vyatipata", "灾变"),
    ("Variyan", "安乐"),
    ("Parigha", "门闩"),
    ("Shiva", "吉祥"),
    ("Siddha", "圆成"),
    ("Sadhya", "可达"),
    ("Shubha", "善美"),
    ("Shukla", "明净"),
    ("Brahma", "梵天"),
    ("Indra", "帝释"),
    ("Vaidhriti", "危持"),
)
MOVABLE_KARANAS = (
    ("Bava", "巴瓦"),
    ("Balava", "巴拉瓦"),
    ("Kaulava", "考拉瓦"),
    ("Taitila", "泰提拉"),
    ("Gara", "加拉"),
    ("Vanija", "瓦尼加"),
    ("Vishti", "维什提/跋陀罗"),
)
VARA_NAMES = (
    ("Ravivara", "sunday", "日曜日", "sun"),
    ("Somavara", "monday", "月曜日", "moon"),
    ("Mangalavara", "tuesday", "火曜日", "mars"),
    ("Budhavara", "wednesday", "水曜日", "mercury"),
    ("Guruvara", "thursday", "木曜日", "jupiter"),
    ("Shukravara", "friday", "金曜日", "venus"),
    ("Shanivara", "saturday", "土曜日", "saturn"),
)
WEEK = ("sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn")
HORA_ORDER = ("sun", "venus", "mercury", "moon", "saturn", "jupiter", "mars")


def _jd_ut1_to_utc_iso(jd_ut1: float) -> str | None:
    if not math.isfinite(jd_ut1):
        return None
    if runtime.swe is None:
        try:
            return CivilPoint(Fraction(jd_ut1)).as_calendar().isoformat()
        except (ValueError, OverflowError):
            return None
    y, m, d, h = runtime.swe.revjul(jd_ut1, runtime.swe.GREG_CAL)
    try:
        dt = datetime(y, m, d, tzinfo=timezone.utc) + timedelta(
            microseconds=round(h * 3_600_000_000)
        )
        return dt.isoformat()
    except (ValueError, OverflowError):
        return None


def _jd_tt_to_utc_iso(jd_tt: float) -> str | None:
    if not math.isfinite(jd_tt):
        return None
    try:
        return utc_calendar_from_tt(jd_tt).isoformat()
    except (ValueError, OverflowError):
        return None


def _solve_limb_end_tt(
    start_tt: float,
    rem_deg: float,
    approx_rate: float,
    measure_fn: Callable[[float], float],
    *,
    start_val: float | None = None,
) -> float | None:
    if rem_deg <= 0.0:
        return start_tt
    origin_val = measure_fn(start_tt) if start_val is None else start_val
    rate = max(approx_rate, 1.0)
    guess_dt = max(1e-5, min(3.0, rem_deg / rate))

    def _progress(jd: float) -> float:
        delta = (measure_fn(jd) - origin_val) % 360.0
        # Guard tiny negative jitter near t=start_tt wrapping to ~360.
        if delta > 330.0 and (jd - start_tt) < 0.25:
            delta -= 360.0
        return delta - rem_deg

    t_lo = start_tt
    f_lo = -rem_deg
    t_hi = start_tt + guess_dt * 1.05
    f_hi = _progress(t_hi)
    for _ in range(16):
        if f_hi >= 0.0:
            break
        t_lo, f_lo = t_hi, f_hi
        t_hi += max(0.02, abs(f_hi) / rate * 1.5)
        f_hi = _progress(t_hi)
        if t_hi - start_tt > 10.0:
            return None
    if f_hi < 0.0:
        return None
    if f_hi == 0.0:
        return t_hi
    x_prev, f_prev = t_lo, f_lo
    x_curr, f_curr = t_hi, f_hi
    for iteration in range(44):
        span = t_hi - t_lo
        if span < 1e-10:
            return 0.5 * (t_lo + t_hi)
        eps = 1e-12 * max(1.0, span)
        mid = 0.5 * (t_lo + t_hi)
        if iteration % 4 != 3 and f_curr != f_prev:
            cand = x_curr - f_curr * (x_curr - x_prev) / (f_curr - f_prev)
            if t_lo + eps < cand < t_hi - eps:
                mid = cand
        if mid <= t_lo or mid >= t_hi:
            return 0.5 * (t_lo + t_hi)
        f_mid = _progress(mid)
        if abs(f_mid) < 1e-9 or (t_hi - t_lo) < 1e-10:
            return mid
        x_prev, f_prev = x_curr, f_curr
        x_curr, f_curr = mid, f_mid
        if f_mid < 0.0:
            t_lo = mid
            f_lo = f_mid
        else:
            t_hi = mid
            f_hi = f_mid
    return 0.5 * (t_lo + t_hi)


_MAX_DIURNAL_SOLAR_SPAN_DAYS = 1.5


def fast_solar_context(
    jd_ut1: float,
    longitude: float,
    latitude: float,
    *,
    local_tz: tzinfo | None = None,
    ephemeris_policy: str = "auto",
) -> dict[str, Any]:
    """Resolve sunrise/sunset brackets in <0.3 ms using C Swiss Ephemeris rise_trans."""
    swe = runtime.swe
    geopos = (longitude, latitude, 0.0)
    if swe is None:
        if ephemeris_policy == "require_data_files":
            raise EphemerisSourceError("jyotish_swiss_files_required")
        return {
            "status": "unavailable",
            "day_lord": None,
            "hora_lord": None,
            "tribhaga_lord": None,
        }
    if ephemeris_policy == "require_data_files":
        with runtime.preserve_ephemeris_path():
            _, chk_flag = runtime.ephemeris_call(
                "calc_ut", jd_ut1, swe.SUN, swe.FLG_SWIEPH
            )
        if runtime.ephemeris_model_from_retflag(chk_flag) not in {"swieph", "jpl"}:
            raise EphemerisSourceError("jyotish_swiss_files_required")

    def _next_event(start_jd: float, rsmi: int) -> float | None:
        res, tret = runtime.ephemeris_call(
            "rise_trans",
            start_jd,
            swe.SUN,
            rsmi | swe.BIT_HINDU_RISING,
            geopos,
            0.0,
            0.0,
            swe.FLG_SWIEPH,
        )
        return float(tret[0]) if res >= 0 and math.isfinite(tret[0]) else None

    def _latest_event_at_or_before(
        target_jd: float, rsmi: int, lookback_days: float = 1.25
    ) -> float | None:
        cursor = target_jd - lookback_days
        latest: float | None = None
        for _ in range(8):
            event = _next_event(cursor, rsmi)
            if event is None or event > target_jd:
                break
            latest = event
            next_cursor = max(event + 1e-4, math.nextafter(event, math.inf))
            if next_cursor <= cursor:
                break
            cursor = next_cursor
        return latest

    def _first_event_after(target_jd: float, rsmi: int) -> float | None:
        cursor = target_jd
        for _ in range(4):
            event = _next_event(cursor, rsmi)
            if event is None:
                return None
            if event > target_jd:
                return event
            next_cursor = max(event + 1e-4, math.nextafter(event, math.inf))
            if next_cursor <= cursor:
                break
            cursor = next_cursor
        return None

    with runtime.preserve_ephemeris_path():
        prev_rise = _latest_event_at_or_before(jd_ut1, swe.CALC_RISE)
        next_rise = _first_event_after(jd_ut1, swe.CALC_RISE)
        prev_set = _latest_event_at_or_before(jd_ut1, swe.CALC_SET)
        next_set = _first_event_after(jd_ut1, swe.CALC_SET)

    result: dict[str, Any] = {
        "status": "solar_day_not_bracketed",
        "day_lord": None,
        "hora_lord": None,
        "tribhaga_lord": None,
        "is_day": None,
        "sunrise_jd_ut1": prev_rise,
        "next_sunrise_jd_ut1": next_rise,
        "sunset_jd_ut1": prev_set,
        "next_sunset_jd_ut1": next_set,
    }

    opening_date: str | None = None
    if (
        prev_rise is not None
        and next_rise is not None
        and prev_rise <= jd_ut1 < next_rise
        and (next_rise - prev_rise) <= _MAX_DIURNAL_SOLAR_SPAN_DAYS
    ):
        # Local civil weekday (or solar mean fallback) of opening sunrise
        try:
            if local_tz is not None:
                ry, rm, rd, rh = swe.revjul(prev_rise, swe.GREG_CAL)
                opening_dt = (
                    datetime(ry, rm, rd, tzinfo=timezone.utc) + timedelta(hours=rh)
                ).astimezone(local_tz)
            else:
                y, m, d, _ = swe.revjul(prev_rise + longitude / 360.0, swe.GREG_CAL)
                opening_dt = datetime(y, m, d)
            day_lord = WEEK[(opening_dt.weekday() + 1) % 7]
            opening_date = opening_dt.date().isoformat()
        except ValueError:
            day_lord = None
            opening_date = None
        day_sunset = (
            prev_set
            if (prev_set is not None and prev_rise < prev_set < next_rise)
            else (
                next_set
                if (next_set is not None and prev_rise < next_set < next_rise)
                else None
            )
        )
        elapsed_hours = (jd_ut1 - prev_rise) * 24.0
        hora = max(1, min(24, int(elapsed_hours) + 1))
        hora_lord = (
            HORA_ORDER[(HORA_ORDER.index(day_lord) + hora - 1) % 7]
            if day_lord
            else None
        )
        result.update(
            {
                "status": "bracketed",
                "day_lord": day_lord,
                "opening_local_mean_date": opening_date,
                "opening_sunrise_jd_ut1": prev_rise,
                "sunrise_utc": _jd_ut1_to_utc_iso(prev_rise),
                "sunset_utc": _jd_ut1_to_utc_iso(day_sunset) if day_sunset else None,
                "hora_number": hora,
                "hora_lord": hora_lord,
            }
        )

    # Active day/night arc for Tribhaga Bala
    events = []
    if prev_rise is not None and prev_rise <= jd_ut1:
        events.append((prev_rise, "rise"))
    if prev_set is not None and prev_set <= jd_ut1:
        events.append((prev_set, "set"))
    after_events = []
    if next_rise is not None and next_rise > jd_ut1:
        after_events.append((next_rise, "rise"))
    if next_set is not None and next_set > jd_ut1:
        after_events.append((next_set, "set"))

    if events and after_events:
        arc_start, start_kind = max(events)
        arc_end, end_kind = min(after_events)
        if (
            start_kind != end_kind
            and 0.0 < (arc_end - arc_start) <= _MAX_DIURNAL_SOLAR_SPAN_DAYS
        ):
            is_day = start_kind == "rise"
            third = min(2, int(3 * (jd_ut1 - arc_start) / (arc_end - arc_start)))
            by, bm, bd, _ = swe.revjul(jd_ut1 + longitude / 360.0, swe.GREG_CAL)
            try:
                birth_lmt_date = datetime(by, bm, bd).date().isoformat()
            except ValueError:
                birth_lmt_date = None
            result["is_day"] = is_day
            result["before_local_sunrise"] = (
                (not is_day)
                and (opening_date is not None)
                and (birth_lmt_date is not None)
                and (birth_lmt_date > opening_date)
            )
            result["tribhaga_lord"] = (
                ("mercury", "sun", "saturn") if is_day else ("moon", "venus", "mars")
            )[third]

    return result


def compute_panchanga(
    sun_longitude: float | Fraction,
    moon_longitude: float | Fraction,
    moon_nakshatra: dict[str, Any],
    *,
    local_datetime: datetime | None = None,
    solar_context: dict[str, Any] | None = None,
    sun_speed: float = 0.9856,
    moon_speed: float = 13.176,
    jd_ut1: float | None = None,
    jd_tt: float | None = None,
    ayanamsa: str = "lahiri",
    ephemeris_policy: str = "auto",
) -> dict[str, Any]:
    """Compute all five classical Panchanga limbs with exact rational boundaries and end estimates."""
    sn, sd = longitude_ratio(sun_longitude)
    mn, md = longitude_ratio(moon_longitude)
    sun = Fraction(sn, sd)
    moon = Fraction(mn, md)

    # 1. Tithi
    elongation = (moon - sun) % 360
    tithi_zero = int(elongation // 12)
    tithi_number = tithi_zero + 1
    tithi_elapsed = (elongation - tithi_zero * 12) / 12
    paksha = "shukla" if tithi_number <= 15 else "krishna"
    paksha_zh = "白分（盈月）" if paksha == "shukla" else "黑分（亏月）"
    if tithi_number == 15:
        tithi_name, tithi_zh, tithi_lord = "Purnima", "满月（十五）", "moon"
    elif tithi_number == 30:
        tithi_name, tithi_zh, tithi_lord = "Amavasya", "新月（三十）", "rahu"
    else:
        pos = (tithi_number - 1) % 15
        tithi_name, num_zh = TITHI_BASE[pos]
        tithi_zh = f"{'白分' if paksha == 'shukla' else '黑分'}{num_zh}"
        tithi_lord = TITHI_LORDS[pos % 8]

    # 2. Yoga
    lunisolar_sum = (sun + moon) % 360
    yoga_span = Fraction(40, 3)
    yoga_zero = int(lunisolar_sum // yoga_span)
    yoga_start = yoga_zero * yoga_span
    yoga_elapsed = (lunisolar_sum - yoga_start) / yoga_span
    yoga_name, yoga_zh = YOGAS[yoga_zero]

    # 3. Karana
    half_idx = int(elongation // 6)
    karana_start = half_idx * 6
    karana_elapsed = (elongation - karana_start) / 6
    if half_idx == 0:
        karana_name, karana_zh, karana_kind = "Kimstughna", "金斯图格纳", "fixed"
    elif half_idx == 57:
        karana_name, karana_zh, karana_kind = "Shakuni", "沙库尼", "fixed"
    elif half_idx == 58:
        karana_name, karana_zh, karana_kind = "Chatushpada", "四足", "fixed"
    elif half_idx == 59:
        karana_name, karana_zh, karana_kind = "Naga", "那伽", "fixed"
    else:
        karana_name, karana_zh = MOVABLE_KARANAS[(half_idx - 1) % 7]
        karana_kind = "movable"

    # 4. Vara
    weekday_sun0: int | None = None
    opening_date = None
    opening_sunrise = None
    before_sunrise = None
    lord_to_sun0 = {row[3]: idx for idx, row in enumerate(VARA_NAMES)}
    if isinstance(solar_context, dict):
        day_lord = solar_context.get("day_lord")
        opening_date = solar_context.get("opening_local_mean_date")
        opening_sunrise = solar_context.get("opening_sunrise_jd_ut1")
        if isinstance(day_lord, str):
            norm_day_lord = canonical_body_id(day_lord)
            if norm_day_lord in lord_to_sun0:
                weekday_sun0 = lord_to_sun0[norm_day_lord]
                before_sunrise = solar_context.get("before_local_sunrise")
                if (
                    local_datetime is not None
                    and isinstance(opening_date, str)
                    and solar_context.get("is_day") is not None
                ):
                    before_sunrise = (not solar_context["is_day"]) and (
                        local_datetime.date().isoformat() > opening_date
                    )
    if weekday_sun0 is None and local_datetime is not None:
        weekday_sun0 = (local_datetime.weekday() + 1) % 7

    if weekday_sun0 is not None:
        sanskrit, english, zh, lord = VARA_NAMES[weekday_sun0]
        vara_info: dict[str, Any] = {
            "index": weekday_sun0,
            "name": sanskrit,
            "weekday": english,
            "label_zh": zh,
            "lord": lord,
            "opening_local_mean_date": opening_date,
            "opening_sunrise_jd_ut1": opening_sunrise,
            "sunrise_utc": (
                solar_context.get("sunrise_utc")
                if isinstance(solar_context, dict)
                else None
            ),
            "sunset_utc": (
                solar_context.get("sunset_utc")
                if isinstance(solar_context, dict)
                else None
            ),
            "before_local_sunrise": before_sunrise,
            "basis": (
                "local_sunrise_to_sunrise" if opening_sunrise else "civil_date_fallback"
            ),
        }
    else:
        vara_info = {"status": "unavailable"}

    diff_rate = moon_speed - sun_speed
    sum_rate = moon_speed + sun_speed

    def _end_utc_linear(rem_deg: float, rate: float) -> str | None:
        if jd_ut1 is None or rate <= 0:
            return None
        return _jd_ut1_to_utc_iso(jd_ut1 + rem_deg / rate)

    tithi_rem = float(1 - tithi_elapsed) * 12.0
    nakshatra_rem = float((1 - (moon % yoga_span) / yoga_span) * yoga_span)
    yoga_rem = float((1 - yoga_elapsed) * yoga_span)
    karana_rem = float(1 - karana_elapsed) * 6.0

    tithi_end_utc: str | None = None
    tithi_end_method = "unavailable"
    tithi_end_source = "missing_epoch_or_nonpositive_rate"
    nakshatra_end_utc: str | None = None
    nakshatra_end_method = "unavailable"
    nakshatra_end_source = "missing_epoch_or_nonpositive_rate"
    yoga_end_utc: str | None = None
    yoga_end_method = "unavailable"
    yoga_end_source = "missing_epoch_or_nonpositive_rate"
    karana_end_utc: str | None = None
    karana_end_method = "unavailable"
    karana_end_source = "missing_epoch_or_nonpositive_rate"

    swe = runtime.swe
    start_tt = jd_tt
    if (
        swe is not None
        and start_tt is None
        and jd_ut1 is not None
        and math.isfinite(jd_ut1)
    ):
        start_tt = resolve_tt_from_ut1(jd_ut1).as_float()

    if swe is not None and start_tt is not None and math.isfinite(start_tt):
        sid_mode, _ = resolve_sid_mode(swe, ayanamsa)
        flags = swe.FLG_SWIEPH | swe.FLG_SIDEREAL
        with runtime.preserve_ephemeris_path():
            swe.set_sid_mode(sid_mode, 0.0, 0.0)

            def _sidereal_sun_moon(t_eval: float) -> tuple[float, float]:
                s_res, s_flag = runtime.ephemeris_call("calc", t_eval, swe.SUN, flags)
                m_res, m_flag = runtime.ephemeris_call("calc", t_eval, swe.MOON, flags)
                if s_flag < 0 or m_flag < 0:
                    raise RuntimeError("Panchanga ephemeris evaluation failed")
                if ephemeris_policy == "require_data_files" and (
                    runtime.ephemeris_model_from_retflag(s_flag)
                    not in {"swieph", "jpl"}
                    or runtime.ephemeris_model_from_retflag(m_flag)
                    not in {"swieph", "jpl"}
                ):
                    raise EphemerisSourceError("jyotish_swiss_files_required")
                return float(s_res[0]) % 360.0, float(m_res[0]) % 360.0

            def _sidereal_moon(t_eval: float) -> float:
                m_res, m_flag = runtime.ephemeris_call("calc", t_eval, swe.MOON, flags)
                if m_flag < 0:
                    raise RuntimeError("Panchanga ephemeris evaluation failed")
                if ephemeris_policy == "require_data_files" and (
                    runtime.ephemeris_model_from_retflag(m_flag)
                    not in {"swieph", "jpl"}
                ):
                    raise EphemerisSourceError("jyotish_swiss_files_required")
                return float(m_res[0]) % 360.0

            try:
                sun0, moon0 = _sidereal_sun_moon(start_tt)
                t_root = _solve_limb_end_tt(
                    start_tt,
                    tithi_rem,
                    diff_rate,
                    lambda t: (lambda sm: (sm[1] - sm[0]) % 360.0)(
                        _sidereal_sun_moon(t)
                    ),
                    start_val=(moon0 - sun0) % 360.0,
                )
                if t_root is not None:
                    tithi_end_utc = _jd_tt_to_utc_iso(t_root)
                    if tithi_end_utc is not None:
                        tithi_end_method = "ephemeris_root"
                        tithi_end_source = "swisseph_sidereal_root"

                n_root = _solve_limb_end_tt(
                    start_tt,
                    nakshatra_rem,
                    moon_speed,
                    _sidereal_moon,
                    start_val=moon0,
                )
                if n_root is not None:
                    nakshatra_end_utc = _jd_tt_to_utc_iso(n_root)
                    if nakshatra_end_utc is not None:
                        nakshatra_end_method = "ephemeris_root"
                        nakshatra_end_source = "swisseph_sidereal_root"

                y_root = _solve_limb_end_tt(
                    start_tt,
                    yoga_rem,
                    sum_rate,
                    lambda t: (lambda sm: (sm[0] + sm[1]) % 360.0)(
                        _sidereal_sun_moon(t)
                    ),
                    start_val=(sun0 + moon0) % 360.0,
                )
                if y_root is not None:
                    yoga_end_utc = _jd_tt_to_utc_iso(y_root)
                    if yoga_end_utc is not None:
                        yoga_end_method = "ephemeris_root"
                        yoga_end_source = "swisseph_sidereal_root"

                if half_idx % 2 == 1:
                    if tithi_end_utc is not None:
                        karana_end_utc = tithi_end_utc
                        karana_end_method = tithi_end_method
                        karana_end_source = tithi_end_source
                else:
                    k_root = _solve_limb_end_tt(
                        start_tt,
                        karana_rem,
                        diff_rate,
                        lambda t: (lambda sm: (sm[1] - sm[0]) % 360.0)(
                            _sidereal_sun_moon(t)
                        ),
                        start_val=(moon0 - sun0) % 360.0,
                    )
                    if k_root is not None:
                        karana_end_utc = _jd_tt_to_utc_iso(k_root)
                        if karana_end_utc is not None:
                            karana_end_method = "ephemeris_root"
                            karana_end_source = "swisseph_sidereal_root"
            except RuntimeError:
                pass

    if tithi_end_utc is None:
        tithi_end_utc = _end_utc_linear(tithi_rem, diff_rate)
        if tithi_end_utc is not None:
            tithi_end_method = "linear_rate_estimate"
            tithi_end_source = "instantaneous_speed_linear_fallback"
    if nakshatra_end_utc is None:
        nakshatra_end_utc = _end_utc_linear(nakshatra_rem, moon_speed)
        if nakshatra_end_utc is not None:
            nakshatra_end_method = "linear_rate_estimate"
            nakshatra_end_source = "instantaneous_speed_linear_fallback"
    if yoga_end_utc is None:
        yoga_end_utc = _end_utc_linear(yoga_rem, sum_rate)
        if yoga_end_utc is not None:
            yoga_end_method = "linear_rate_estimate"
            yoga_end_source = "instantaneous_speed_linear_fallback"
    if karana_end_utc is None:
        karana_end_utc = _end_utc_linear(karana_rem, diff_rate)
        if karana_end_utc is not None:
            karana_end_method = "linear_rate_estimate"
            karana_end_source = "instantaneous_speed_linear_fallback"

    return {
        "method_id": "jyotish_panchanga_bit_hindu_rising_v2",
        "tithi": {
            "number": tithi_number,
            "paksha": paksha,
            "paksha_zh": paksha_zh,
            "name": tithi_name,
            "label_zh": tithi_zh,
            "lord": tithi_lord,
            "elongation_degrees": round(float(elongation), 6),
            "fraction_elapsed": round(float(tithi_elapsed), 6),
            "end_utc": tithi_end_utc,
            "end_method": tithi_end_method,
            "end_source": tithi_end_source,
        },
        "vara": vara_info,
        "nakshatra": {
            "index": moon_nakshatra["index"],
            "name": moon_nakshatra["name"],
            "lord": moon_nakshatra["lord"],
            "pada": moon_nakshatra["pada"],
            "fraction_elapsed": round(float(moon_nakshatra["fraction_elapsed"]), 6),
            "end_utc": nakshatra_end_utc,
            "end_method": nakshatra_end_method,
            "end_source": nakshatra_end_source,
        },
        "yoga": {
            "number": yoga_zero + 1,
            "name": yoga_name,
            "label_zh": yoga_zh,
            "lunisolar_sum_degrees": round(float(lunisolar_sum), 6),
            "fraction_elapsed": round(float(yoga_elapsed), 6),
            "end_utc": yoga_end_utc,
            "end_method": yoga_end_method,
            "end_source": yoga_end_source,
        },
        "karana": {
            "half_tithi_index": half_idx + 1,
            "name": karana_name,
            "label_zh": karana_zh,
            "kind": karana_kind,
            "fraction_elapsed": round(float(karana_elapsed), 6),
            "end_utc": karana_end_utc,
            "end_method": karana_end_method,
            "end_source": karana_end_source,
        },
    }
