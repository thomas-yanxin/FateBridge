"""Cross-tradition deterministic date & time-window reverse search."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta
from datetime import timezone as dt_timezone
from datetime import tzinfo
from fractions import Fraction
from functools import lru_cache
from typing import Literal, TypedDict

from fatebridge.core.almanac import (
    LUNAR_SUPPORTED_SOLAR_END,
    LUNAR_SUPPORTED_SOLAR_START,
    fast_lunar_dict,
    get_bazi_month_context,
    get_day_ganzhi,
    get_solar_terms_for_year,
    lunar_supported_range_message,
)
from fatebridge.core.astro import runtime
from fatebridge.core.astro.astrology_tables import SIGNS
from fatebridge.core.astro.ephemeris import _resolve_swe_body_id, _swisseph_planet_state
from fatebridge.core.astro.geometry import normalize_angle
from fatebridge.core.astro.horary_motion import BODIES as VOC_BODIES
from fatebridge.core.astro.horary_motion import solve_lunar_contacts
from fatebridge.core.astro.physical_sources import PhysicalEphemerisTrace
from fatebridge.core.astro.reference import NAKSHATRAS
from fatebridge.core.astro.time_scales import ephemeris_time
from fatebridge.core.bazi.calendar import BaZiCalendar
from fatebridge.core.jyotish.ephemeris import resolve_sid_mode
from fatebridge.core.jyotish.panchanga import MOVABLE_KARANAS, YOGAS
from fatebridge.core.zeji import (
    BRANCH_ZH_TO_EN,
    _compute_huangdao,
    _compute_jianchu,
    compute_lunar_mansion_28,
    normalize_branch_zh,
    normalize_ganzhi_zh,
    normalize_jianchu_slug,
    normalize_mansion_28_zh,
    normalize_stem_zh,
)
from fatebridge.utils.astro_vocab import canonical_body_id, canonical_sign_id
from fatebridge.utils.civil_time import parse_strict_date_text, utc_ordering_key
from fatebridge.utils.data import BRANCH_CONFLICTS, EARTHLY_BRANCHES
from fatebridge.utils.errors import EphemerisSourceError, ParameterError
from fatebridge.utils.timezones import (
    is_unspecified_local_time,
    local_clock_instants,
    parse_timezone_name,
    timezone_transition_candidates,
)

DATE_WINDOW_SEARCH_METHOD_ID = "cross_tradition_date_window_search_v1"
MAX_SEARCH_DAYS_DEFAULT = 366
MAX_SEARCH_DAYS_EXTENDED = 3660
MAX_SEARCH_DAYS_SHICHEN = 31
MAX_SEARCH_DAYS_HOUR = 14
DEFAULT_SEARCH_MAX_RESULTS = 50
MAX_SEARCH_RESULTS = 200

SearchGranularity = Literal["day", "shichen", "hour"]

OUTER_PLANETS = frozenset({"jupiter", "saturn", "uranus", "neptune", "pluto"})
SHICHEN_HOURS: tuple[tuple[int, str], ...] = tuple(
    (idx * 2, branch) for idx, branch in enumerate(EARTHLY_BRANCHES)
)

MAJOR_ASPECT_DEGREES: dict[str, float] = {
    "conjunction": 0.0,
    "sextile": 60.0,
    "square": 90.0,
    "trine": 120.0,
    "opposition": 180.0,
}

MOON_PHASE_SLUGS: tuple[str, ...] = (
    "new_moon",
    "waxing_crescent",
    "first_quarter",
    "waxing_gibbous",
    "full_moon",
    "waning_gibbous",
    "last_quarter",
    "waning_crescent",
)

_SUPPORTED_BODIES = frozenset(
    {
        "sun",
        "moon",
        "mercury",
        "venus",
        "mars",
        "jupiter",
        "saturn",
        "uranus",
        "neptune",
        "pluto",
        "north_node",
        "south_node",
        "chiron",
    }
)
_VEDIC_BODY_ALIAS: dict[str, str] = {
    "rahu": "north_node",
    "ketu": "south_node",
}
_NAKSHATRA_LOOKUP: dict[str, str] = {name.lower(): name for name in NAKSHATRAS}
_NAKSHATRA_LOOKUP.update({name.lower().replace(" ", "_"): name for name in NAKSHATRAS})
_YOGA_LOOKUP: dict[str, str] = {}
for _y_en, _y_zh in YOGAS:
    _YOGA_LOOKUP[_y_en.lower()] = _y_en
    _YOGA_LOOKUP[_y_zh] = _y_en

_KARANA_NAMES: tuple[tuple[str, str], ...] = (
    ("Kimstughna", "金斯图格纳"),
    ("Shakuni", "沙库尼"),
    ("Chatushpada", "四足"),
    ("Naga", "那伽"),
    *MOVABLE_KARANAS,
)
_KARANA_LOOKUP: dict[str, str] = {}
for _k_en, _k_zh in _KARANA_NAMES:
    _KARANA_LOOKUP[_k_en.lower()] = _k_en
    _KARANA_LOOKUP[_k_zh] = _k_en


class NormalizedAspectRule(TypedDict):
    body_a: str
    body_b: str
    aspect: str
    target_deg: float
    max_orb: float


class DateWindowMatchFact(TypedDict, total=False):
    date: str
    datetime_local: str
    shichen: str
    almanac: dict[str, object]
    western: dict[str, object]
    vedic: dict[str, object]


class DateWindowSearchResult(TypedDict):
    analysis_type: Literal["date_window_search"]
    status: Literal["complete"]
    start_date: str
    end_date: str
    timezone: str
    granularity: SearchGranularity
    scanned_count: int
    total_matched_count: int
    returned_count: int
    truncated: bool
    matches: list[DateWindowMatchFact]
    filters_applied: dict[str, object]
    provenance: dict[str, object]


def _obj_seq(raw: object) -> Sequence[object]:
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes, bytearray)):
        return raw
    return ()


def _norm_cfg_list(
    cfg: Mapping[str, object],
    key: str,
    normalizer: object,
    *,
    path: str,
) -> list[str] | None:
    raw = cfg.get(key)
    if not raw or not callable(normalizer):
        return None
    out: list[str] = []
    for item in _obj_seq(raw):
        out.append(str(normalizer(str(item), path=path)))
    return out or None


def _normalize_body(raw: str, *, path: str) -> str:
    cleaned = raw.strip().lower()
    if cleaned in _VEDIC_BODY_ALIAS:
        return _VEDIC_BODY_ALIAS[cleaned]
    canonical = canonical_body_id(cleaned)
    if canonical in _VEDIC_BODY_ALIAS:
        canonical = _VEDIC_BODY_ALIAS[canonical]
    if canonical in _SUPPORTED_BODIES and (
        canonical == "south_node" or _resolve_swe_body_id(canonical) is not None
    ):
        return canonical
    raise ParameterError(
        f"不支持的星体名称: {raw!r}",
        [{"path": path, "code": "invalid_astro_body"}],
    )


def _normalize_sign(raw: str, *, path: str) -> str:
    canonical = canonical_sign_id(raw)
    if canonical not in SIGNS:
        raise ParameterError(
            f"无效星座名称: {raw!r}",
            [{"path": path, "code": "invalid_zodiac_sign"}],
        )
    return canonical


def _parse_reference_clock(raw: str) -> time:
    parts = raw.strip().split(":")
    if len(parts) not in (2, 3):
        raise ParameterError(
            f"reference_clock 须为 HH:MM:SS，收到 {raw!r}",
            [{"path": "reference_clock", "code": "invalid_reference_clock"}],
        )
    try:
        hour = int(parts[0])
        minute = int(parts[1])
        second = int(parts[2]) if len(parts) == 3 else 0
        return time(hour, minute, second)
    except ValueError as error:
        raise ParameterError(
            f"无效 reference_clock 时间: {raw!r}",
            [{"path": "reference_clock", "code": "invalid_reference_clock"}],
        ) from error


def _shichen_for_hour(hour: int) -> str:
    idx = ((hour + 1) // 2) % 12
    return EARTHLY_BRANCHES[idx]


def _slot_instants_on_date(
    civil_date: date,
    slot_clocks: Sequence[tuple[time, str | None]],
    zone: tzinfo,
    granularity: SearchGranularity,
) -> list[tuple[time, str | None, datetime]]:
    slots: list[tuple[time, str | None, datetime]] = []
    repeated = False
    for clock, shichen in slot_clocks:
        wall = datetime.combine(civil_date, clock)
        instants = local_clock_instants(wall, zone)
        if not instants and granularity == "shichen" and clock.hour > 0:
            instants = local_clock_instants(wall - timedelta(hours=1), zone)
        repeated |= len(instants) > 1
        slots.extend((clock, shichen, instant) for instant in instants)
    if repeated:
        slots.sort(key=lambda slot: utc_ordering_key(slot[2]))
    return slots


def _clock_change_dates(start: date, end: date, zone: tzinfo) -> set[date] | None:
    if isinstance(zone, dt_timezone):
        return set()
    if start.toordinal() <= 2 or end.toordinal() >= date.max.toordinal() - 2:
        return None
    day = timedelta(days=1)
    lower = datetime.combine(start - day, time.min, tzinfo=dt_timezone.utc)
    upper = datetime.combine(end + 2 * day, time.min, tzinfo=dt_timezone.utc)
    transitions = timezone_transition_candidates(zone, lower, upper)
    if transitions is None or is_unspecified_local_time(lower.astimezone(zone)):
        return None
    affected: set[date] = set()
    for instant in transitions:
        before = (instant - timedelta(microseconds=1)).astimezone(zone)
        after = instant.astimezone(zone)
        if is_unspecified_local_time(after):
            return None
        first, last = sorted((before.date(), after.date()))
        affected.update(
            first + offset * day for offset in range((last - first).days + 1)
        )
    return affected


def _moon_phase_slug(elongation_deg: float) -> str:
    # Divide 360 deg into 8 equal 45-deg sectors centered on 0, 45, ..., 315.
    idx = int(((elongation_deg + 22.5) % 360.0) // 45.0)
    return MOON_PHASE_SLUGS[idx]


def _sign_for_longitude(lon_deg: float) -> str:
    return SIGNS[int(normalize_angle(lon_deg) // 30.0) % 12]


def _panchanga_snapshot(sun_sid: float, moon_sid: float) -> dict[str, object]:
    sun_f = Fraction(sun_sid)
    moon_f = Fraction(moon_sid)
    elong = (moon_f - sun_f) % 360
    tithi_num = int(elong // 12) + 1
    paksha = "shukla" if tithi_num <= 15 else "krishna"

    nak_span = Fraction(40, 3)
    nak_idx = int((moon_f % 360) // nak_span) % 27
    nak_name = NAKSHATRAS[nak_idx]

    yoga_idx = int(((sun_f + moon_f) % 360) // nak_span) % 27
    yoga_name = YOGAS[yoga_idx][0]

    half_idx = int(elong // 6)
    if half_idx == 0:
        karana_name = "Kimstughna"
    elif half_idx == 57:
        karana_name = "Shakuni"
    elif half_idx == 58:
        karana_name = "Chatushpada"
    elif half_idx == 59:
        karana_name = "Naga"
    else:
        karana_name = MOVABLE_KARANAS[(half_idx - 1) % 7][0]

    return {
        "paksha": paksha,
        "tithi_number": tithi_num,
        "nakshatra": nak_name,
        "yoga": yoga_name,
        "karana": karana_name,
    }


def _evaluate_lunar_void_of_course(jd_tt: float) -> bool | None:
    trace = PhysicalEphemerisTrace()

    @lru_cache(maxsize=None)
    def sampler(planet: str, at: float) -> dict[str, float]:
        sampled = _swisseph_planet_state(
            planet,
            julian_day_tt=at,
            source_trace=trace,
            include_declination=False,
        )
        if sampled is None:
            raise EphemerisSourceError(f"无法读取 {planet} 星历用于空亡计算")
        state, _model = sampled
        return {
            "longitude": float(state["longitude"]),
            "speed": float(state["longitude_speed"]),
        }

    motion = solve_lunar_contacts(jd_tt, sampler, bodies=VOC_BODIES)
    voc = motion.get("void_of_course")
    return voc if isinstance(voc, bool) else None


def search_date_window(
    *,
    start_date: str,
    end_date: str,
    timezone: str = "Asia/Shanghai",
    granularity: SearchGranularity = "day",
    reference_clock: str = "12:00:00",
    almanac: Mapping[str, object] | None = None,
    western: Mapping[str, object] | None = None,
    vedic: Mapping[str, object] | None = None,
    ayanamsa: str = "lahiri",
    max_results: int = DEFAULT_SEARCH_MAX_RESULTS,
) -> DateWindowSearchResult:
    """Search calendar/astronomical windows across Chinese almanac, Western, and Vedic rules."""
    try:
        search_zone = parse_timezone_name(timezone)
    except ValueError as error:
        raise ParameterError(
            f"无效时区: {timezone!r}",
            [{"path": "timezone", "code": "invalid_timezone"}],
        ) from error

    try:
        start = parse_strict_date_text(start_date)
    except ValueError as error:
        raise ParameterError(
            f"无效起始日期: {start_date!r}",
            [{"path": "start_date", "code": "invalid_calendar_date"}],
        ) from error
    try:
        end = parse_strict_date_text(end_date)
    except ValueError as error:
        raise ParameterError(
            f"无效结束日期: {end_date!r}",
            [{"path": "end_date", "code": "invalid_calendar_date"}],
        ) from error
    if end < start:
        raise ParameterError(
            f"结束日期 {end.isoformat()} 早于起始日期 {start.isoformat()}",
            [{"path": "end_date", "code": "invalid_date_window"}],
        )
    if not 1 <= max_results <= MAX_SEARCH_RESULTS:
        raise ParameterError(
            f"max_results 须在 1–{MAX_SEARCH_RESULTS} 之间，收到 {max_results}",
            [{"path": "max_results", "code": "invalid_max_results"}],
        )
    if granularity not in ("day", "shichen", "hour"):
        raise ParameterError(
            f"granularity 须为 day、shichen 或 hour，收到 {granularity!r}",
            [{"path": "granularity", "code": "invalid_granularity"}],
        )

    day_clock = _parse_reference_clock(reference_clock)
    swe = runtime.swe
    if swe is None:
        raise EphemerisSourceError("Swiss Ephemeris 运行时不可用，无法执行天文搜索")
    try:
        sid_mode, _sid_id = resolve_sid_mode(swe, ayanamsa)
    except ValueError as error:
        raise ParameterError(
            str(error),
            [{"path": "ayanamsa", "code": "invalid_ayanamsa"}],
        ) from error

    alm_cfg = dict(almanac) if almanac else {}
    wes_cfg = dict(western) if western else {}
    ved_cfg = dict(vedic) if vedic else {}

    # Normalize Stage 1 (Almanac) predicates.
    day_pillars = _norm_cfg_list(
        alm_cfg, "day_pillar_in", normalize_ganzhi_zh, path="almanac.day_pillar_in"
    )
    day_stems = _norm_cfg_list(
        alm_cfg, "day_stem_in", normalize_stem_zh, path="almanac.day_stem_in"
    )
    day_branches = _norm_cfg_list(
        alm_cfg, "day_branch_in", normalize_branch_zh, path="almanac.day_branch_in"
    )
    month_branches = _norm_cfg_list(
        alm_cfg, "month_branch_in", normalize_branch_zh, path="almanac.month_branch_in"
    )
    hour_pillars = _norm_cfg_list(
        alm_cfg, "hour_pillar_in", normalize_ganzhi_zh, path="almanac.hour_pillar_in"
    )
    hour_branches = _norm_cfg_list(
        alm_cfg, "hour_branch_in", normalize_branch_zh, path="almanac.hour_branch_in"
    )
    jianchu_in = _norm_cfg_list(
        alm_cfg, "jianchu_in", normalize_jianchu_slug, path="almanac.jianchu_in"
    )
    exclude_jianchu = _norm_cfg_list(
        alm_cfg,
        "exclude_jianchu",
        normalize_jianchu_slug,
        path="almanac.exclude_jianchu",
    )
    if jianchu_in and exclude_jianchu and (set(jianchu_in) & set(exclude_jianchu)):
        raise ParameterError(
            "almanac.jianchu_in 与 exclude_jianchu 存在交集",
            [
                {
                    "path": "almanac.exclude_jianchu",
                    "code": "conflicting_jianchu_filters",
                }
            ],
        )
    exclude_clash = _norm_cfg_list(
        alm_cfg,
        "exclude_clash_branches",
        normalize_branch_zh,
        path="almanac.exclude_clash_branches",
    )
    mansions_28 = _norm_cfg_list(
        alm_cfg, "mansion_28_in", normalize_mansion_28_zh, path="almanac.mansion_28_in"
    )
    huangdao_only = bool(alm_cfg.get("huangdao_only", False))
    only_solar_term_days = bool(alm_cfg.get("only_solar_term_days", False))
    lunar_month_raw = alm_cfg.get("lunar_month")
    lunar_day_raw = alm_cfg.get("lunar_day")
    if isinstance(lunar_month_raw, bool) or (
        lunar_month_raw is not None and not isinstance(lunar_month_raw, int)
    ):
        raise ParameterError(
            f"almanac.lunar_month 须为 1–12 整数，收到 {lunar_month_raw!r}",
            [{"path": "almanac.lunar_month", "code": "invalid_lunar_month"}],
        )
    if isinstance(lunar_day_raw, bool) or (
        lunar_day_raw is not None and not isinstance(lunar_day_raw, int)
    ):
        raise ParameterError(
            f"almanac.lunar_day 须为 1–30 整数，收到 {lunar_day_raw!r}",
            [{"path": "almanac.lunar_day", "code": "invalid_lunar_day"}],
        )
    lunar_month = int(lunar_month_raw) if lunar_month_raw is not None else None
    lunar_day = int(lunar_day_raw) if lunar_day_raw is not None else None
    if lunar_month is not None and not 1 <= lunar_month <= 12:
        raise ParameterError(
            f"almanac.lunar_month 须在 1–12 之间，收到 {lunar_month}",
            [{"path": "almanac.lunar_month", "code": "invalid_lunar_month"}],
        )
    if lunar_day is not None and not 1 <= lunar_day <= 30:
        raise ParameterError(
            f"almanac.lunar_day 须在 1–30 之间，收到 {lunar_day}",
            [{"path": "almanac.lunar_day", "code": "invalid_lunar_day"}],
        )

    has_almanac_predicates = any(
        (
            day_pillars,
            day_stems,
            day_branches,
            month_branches,
            hour_pillars,
            hour_branches,
            jianchu_in,
            exclude_jianchu,
            exclude_clash,
            mansions_28,
            huangdao_only,
            only_solar_term_days,
            lunar_month is not None,
            lunar_day is not None,
        )
    )

    # Normalize Stage 2 (Western) predicates.
    raw_wes_signs = wes_cfg.get("planet_in_sign")
    wes_planet_signs: dict[str, set[str]] = {}
    if isinstance(raw_wes_signs, Mapping):
        for body_raw, signs_raw in raw_wes_signs.items():
            body = _normalize_body(str(body_raw), path="western.planet_in_sign")
            sign_seq = (
                signs_raw if isinstance(signs_raw, (list, tuple, set)) else [signs_raw]
            )
            wes_planet_signs[body] = {
                _normalize_sign(str(s), path=f"western.planet_in_sign.{body}")
                for s in sign_seq
            }

    retrograde_in = _norm_cfg_list(
        wes_cfg, "retrograde_in", _normalize_body, path="western.retrograde_in"
    )
    exclude_retrograde = _norm_cfg_list(
        wes_cfg,
        "exclude_retrograde",
        _normalize_body,
        path="western.exclude_retrograde",
    )
    if (
        retrograde_in
        and exclude_retrograde
        and (set(retrograde_in) & set(exclude_retrograde))
    ):
        raise ParameterError(
            "western.retrograde_in 与 exclude_retrograde 存在交集",
            [
                {
                    "path": "western.exclude_retrograde",
                    "code": "conflicting_retrograde_filters",
                }
            ],
        )

    moon_phase_in: list[str] | None = None
    if wes_cfg.get("moon_phase_in"):
        moon_phase_in = []
        for raw_phase in _obj_seq(wes_cfg["moon_phase_in"]):
            slug = str(raw_phase).strip().lower()
            if slug not in MOON_PHASE_SLUGS:
                raise ParameterError(
                    f"无效月相 slug: {raw_phase!r}",
                    [{"path": "western.moon_phase_in", "code": "invalid_moon_phase"}],
                )
            moon_phase_in.append(slug)

    aspect_rules: list[NormalizedAspectRule] = []
    if wes_cfg.get("aspects"):
        for item in _obj_seq(wes_cfg["aspects"]):
            if not isinstance(item, Mapping):
                continue
            body_a = _normalize_body(str(item["body_a"]), path="western.aspects.body_a")
            body_b = _normalize_body(str(item["body_b"]), path="western.aspects.body_b")
            if body_a == body_b:
                raise ParameterError(
                    "相位双方星体不能相同",
                    [
                        {
                            "path": "western.aspects.body_b",
                            "code": "invalid_aspect_bodies",
                        }
                    ],
                )
            aspect_slug = str(item["aspect"]).strip().lower()
            if aspect_slug not in MAJOR_ASPECT_DEGREES:
                raise ParameterError(
                    f"无效相位名称: {aspect_slug!r}",
                    [{"path": "western.aspects.aspect", "code": "invalid_aspect"}],
                )
            raw_orb = item.get("max_orb", 3.0)
            orb_val = float(raw_orb) if isinstance(raw_orb, (int, float)) else 3.0
            if not 0.0 < orb_val <= 15.0:
                raise ParameterError(
                    f"max_orb 须在 (0, 15] 之间，收到 {orb_val}",
                    [{"path": "western.aspects.max_orb", "code": "invalid_orb"}],
                )
            aspect_rules.append(
                {
                    "body_a": body_a,
                    "body_b": body_b,
                    "aspect": aspect_slug,
                    "target_deg": MAJOR_ASPECT_DEGREES[aspect_slug],
                    "max_orb": orb_val,
                }
            )
    exclude_voc = bool(wes_cfg.get("exclude_moon_void_of_course", False))
    has_western_predicates = bool(
        wes_planet_signs
        or retrograde_in
        or exclude_retrograde
        or moon_phase_in
        or aspect_rules
        or exclude_voc
    )

    # Normalize Stage 2 (Vedic) predicates.
    paksha_in: list[str] | None = None
    if ved_cfg.get("paksha_in"):
        paksha_in = []
        for raw_p in _obj_seq(ved_cfg["paksha_in"]):
            slug = str(raw_p).strip().lower()
            if slug not in ("shukla", "krishna"):
                raise ParameterError(
                    f"paksha_in 仅支持 shukla / krishna，收到 {raw_p!r}",
                    [{"path": "vedic.paksha_in", "code": "invalid_paksha"}],
                )
            paksha_in.append(slug)

    tithi_in: list[int] | None = None
    if ved_cfg.get("tithi_in"):
        tithi_in = []
        for raw_t in _obj_seq(ved_cfg["tithi_in"]):
            if isinstance(raw_t, bool):
                raise ParameterError(
                    f"tithi_in 须在 1–30 之间，收到 {raw_t!r}",
                    [{"path": "vedic.tithi_in", "code": "invalid_tithi"}],
                )
            try:
                t_num = int(str(raw_t))
            except ValueError as error:
                raise ParameterError(
                    f"tithi_in 须在 1–30 之间，收到 {raw_t!r}",
                    [{"path": "vedic.tithi_in", "code": "invalid_tithi"}],
                ) from error
            if not 1 <= t_num <= 30:
                raise ParameterError(
                    f"tithi_in 须在 1–30 之间，收到 {raw_t!r}",
                    [{"path": "vedic.tithi_in", "code": "invalid_tithi"}],
                )
            tithi_in.append(t_num)

    nakshatra_in: list[str] | None = None
    if ved_cfg.get("nakshatra_in"):
        nakshatra_in = []
        for raw_n in _obj_seq(ved_cfg["nakshatra_in"]):
            key = str(raw_n).strip().lower()
            canonical_n = _NAKSHATRA_LOOKUP.get(key)
            if canonical_n is None:
                raise ParameterError(
                    f"无效星宿名称: {raw_n!r}",
                    [{"path": "vedic.nakshatra_in", "code": "invalid_nakshatra"}],
                )
            nakshatra_in.append(canonical_n)

    yoga_in: list[str] | None = None
    if ved_cfg.get("yoga_in"):
        yoga_in = []
        for raw_y in _obj_seq(ved_cfg["yoga_in"]):
            key = str(raw_y).strip().lower()
            canonical_y = _YOGA_LOOKUP.get(key) or _YOGA_LOOKUP.get(str(raw_y).strip())
            if canonical_y is None:
                raise ParameterError(
                    f"无效 Yoga 名称: {raw_y!r}",
                    [{"path": "vedic.yoga_in", "code": "invalid_yoga"}],
                )
            yoga_in.append(canonical_y)

    karana_in: list[str] | None = None
    if ved_cfg.get("karana_in"):
        karana_in = []
        for raw_k in _obj_seq(ved_cfg["karana_in"]):
            key = str(raw_k).strip().lower()
            canonical_k = _KARANA_LOOKUP.get(key) or _KARANA_LOOKUP.get(
                str(raw_k).strip()
            )
            if canonical_k is None:
                raise ParameterError(
                    f"无效 Karana 名称: {raw_k!r}",
                    [{"path": "vedic.karana_in", "code": "invalid_karana"}],
                )
            karana_in.append(canonical_k)

    raw_ved_signs = ved_cfg.get("sidereal_planet_in_sign")
    ved_planet_signs: dict[str, set[str]] = {}
    if isinstance(raw_ved_signs, Mapping):
        for body_raw, signs_raw in raw_ved_signs.items():
            body = _normalize_body(str(body_raw), path="vedic.sidereal_planet_in_sign")
            sign_seq = (
                signs_raw if isinstance(signs_raw, (list, tuple, set)) else [signs_raw]
            )
            ved_planet_signs[body] = {
                _normalize_sign(str(s), path=f"vedic.sidereal_planet_in_sign.{body}")
                for s in sign_seq
            }

    has_panchanga_predicates = any(
        (paksha_in, tithi_in, nakshatra_in, yoga_in, karana_in)
    )
    has_vedic_predicates = has_panchanga_predicates or bool(ved_planet_signs)

    if not (has_almanac_predicates or has_western_predicates or has_vedic_predicates):
        raise ParameterError(
            "至少须在 almanac、western 或 vedic 中提供一项过滤条件",
            [{"path": "almanac", "code": "missing_search_predicates"}],
        )

    # Validate window span limits according to granularity & selectivity.
    span_days = (end - start).days + 1
    constrained_bodies: set[str] = (
        set(wes_planet_signs)
        | set(retrograde_in or ())
        | set(exclude_retrograde or ())
        | {rule["body_a"] for rule in aspect_rules}
        | {rule["body_b"] for rule in aspect_rules}
        | set(ved_planet_signs)
    )
    if granularity == "shichen":
        allowed_span = MAX_SEARCH_DAYS_SHICHEN
    elif granularity == "hour":
        allowed_span = MAX_SEARCH_DAYS_HOUR
    else:
        almanac_selective = bool(day_pillars) or (
            lunar_month is not None and lunar_day is not None
        )
        outer_planet_only = (
            bool(constrained_bodies)
            and constrained_bodies <= OUTER_PLANETS
            and not has_almanac_predicates
            and not has_panchanga_predicates
            and not moon_phase_in
            and not exclude_voc
        )
        allowed_span = (
            MAX_SEARCH_DAYS_EXTENDED
            if (almanac_selective or outer_planet_only)
            else MAX_SEARCH_DAYS_DEFAULT
        )

    if span_days > allowed_span:
        raise ParameterError(
            f"查询窗口跨度为 {span_days} 天，超过 granularity={granularity!r} 当前模式限制 {allowed_span} 天",
            [{"path": "end_date", "code": "window_span_exceeded"}],
        )

    if has_almanac_predicates and (
        start < LUNAR_SUPPORTED_SOLAR_START or end > LUNAR_SUPPORTED_SOLAR_END
    ):
        raise ParameterError(
            lunar_supported_range_message(),
            [
                {
                    "path": (
                        "start_date"
                        if start < LUNAR_SUPPORTED_SOLAR_START
                        else "end_date"
                    ),
                    "code": "out_of_supported_range",
                }
            ],
        )

    day_pillar_set = set(day_pillars) if day_pillars else None
    day_stem_set = set(day_stems) if day_stems else None
    day_branch_set = set(day_branches) if day_branches else None
    month_branch_set = set(month_branches) if month_branches else None
    hour_pillar_set = set(hour_pillars) if hour_pillars else None
    hour_branch_set = set(hour_branches) if hour_branches else None
    jianchu_set = set(jianchu_in) if jianchu_in else None
    exclude_jianchu_set = set(exclude_jianchu) if exclude_jianchu else None
    exclude_clash_set = set(exclude_clash) if exclude_clash else None
    mansion_28_set = set(mansions_28) if mansions_28 else None
    paksha_set = set(paksha_in) if paksha_in else None
    tithi_set = set(tithi_in) if tithi_in else None
    nakshatra_set = set(nakshatra_in) if nakshatra_in else None
    yoga_set = set(yoga_in) if yoga_in else None
    karana_set = set(karana_in) if karana_in else None
    moon_phase_set = set(moon_phase_in) if moon_phase_in else None

    bodies_to_sample: set[str] = set(constrained_bodies)
    if moon_phase_set is not None or has_panchanga_predicates:
        bodies_to_sample.update({"sun", "moon"})

    terms_by_year: dict[int, set[date]] = {}

    def _is_solar_term_date(civil_date: date) -> bool:
        year = civil_date.year
        cached = terms_by_year.get(year)
        if cached is None:
            year_dates: set[date] = set()
            for scan_year in (year - 1, year, year + 1):
                for term in get_solar_terms_for_year(scan_year, timezone):
                    t_date = (
                        date(*term.calendar.local_parts[:3])
                        if term.has_defined_local_clock
                        else date.fromordinal(term.calendar.utc.ordinal)
                    )
                    if t_date.year == year:
                        year_dates.add(t_date)
            terms_by_year[year] = year_dates
            cached = year_dates
        return civil_date in cached

    if granularity == "day":
        slot_clocks: Sequence[tuple[time, str | None]] = ((day_clock, None),)
    elif granularity == "shichen":
        slot_clocks = tuple((time(h, 30, 0), shichen) for h, shichen in SHICHEN_HOURS)
    else:
        slot_clocks = tuple((time(h, 0, 0), _shichen_for_hour(h)) for h in range(24))

    matches: list[DateWindowMatchFact] = []
    scanned_count = 0
    total_matched = 0
    clock_change_dates = _clock_change_dates(start, end, search_zone)

    with runtime.preserve_ephemeris_path():
        for offset in range(span_days):
            cur = start + timedelta(days=offset)
            slot_instants: list[tuple[time, str | None, datetime]] | None = None
            if clock_change_dates is None or cur in clock_change_dates:
                slot_instants = _slot_instants_on_date(
                    cur, slot_clocks, search_zone, granularity
                )
                scanned_count += len(slot_instants)
                if not slot_instants:
                    continue
            else:
                scanned_count += len(slot_clocks)
            is_term_day = (
                _is_solar_term_date(cur)
                if (has_almanac_predicates and granularity != "day")
                else False
            )
            # Pre-check day-level Stage 1 predicates once per calendar day.
            base_day_gz = ""
            late_zi_day_gz = ""
            mansion_name = ""
            lunar_raw: dict[str, object] | None = None
            month_branch_daily: str | None = None

            def _day_level_ok(candidate_gz: str) -> bool:
                c_stem, c_branch = candidate_gz[0], candidate_gz[1]
                if day_pillar_set is not None and candidate_gz not in day_pillar_set:
                    return False
                if day_stem_set is not None and c_stem not in day_stem_set:
                    return False
                if day_branch_set is not None and c_branch not in day_branch_set:
                    return False
                c_clash = BRANCH_CONFLICTS[c_branch]
                if exclude_clash_set is not None and c_clash in exclude_clash_set:
                    return False
                return True

            if has_almanac_predicates:
                base_day_gz = get_day_ganzhi(cur.year, cur.month, cur.day)
                if granularity == "hour" or (
                    granularity == "day" and day_clock.hour >= 23
                ):
                    next_day = cur + timedelta(days=1)
                    late_zi_day_gz = get_day_ganzhi(
                        next_day.year, next_day.month, next_day.day
                    )
                    if granularity == "hour":
                        if not (
                            _day_level_ok(base_day_gz) or _day_level_ok(late_zi_day_gz)
                        ):
                            continue
                    elif not _day_level_ok(late_zi_day_gz):
                        continue
                elif not _day_level_ok(base_day_gz):
                    continue
                if mansion_28_set is not None:
                    mansion_name = compute_lunar_mansion_28(cur)["mansion"]
                    if mansion_name not in mansion_28_set:
                        continue
                if lunar_month is not None or lunar_day is not None:
                    lunar_raw = dict(fast_lunar_dict(cur))
                    cur_lunar_month = int(str(lunar_raw["month"]))
                    cur_lunar_day = int(str(lunar_raw["day"]))
                    if lunar_month is not None and cur_lunar_month != lunar_month:
                        continue
                    if lunar_day is not None and cur_lunar_day != lunar_day:
                        continue
                if only_solar_term_days and not _is_solar_term_date(cur):
                    continue

                if (
                    month_branch_set is not None
                    or jianchu_set is not None
                    or exclude_jianchu_set is not None
                    or huangdao_only
                ) and (granularity == "day" or not is_term_day):
                    if granularity == "day" and slot_instants is not None:
                        reference_instants = tuple(slot[2] for slot in slot_instants)
                    else:
                        ref_clock = day_clock if granularity == "day" else time(12)
                        reference_instants = local_clock_instants(
                            datetime.combine(cur, ref_clock), search_zone
                        )
                    if len(reference_instants) == 1:
                        month_branch_daily = str(
                            get_bazi_month_context(reference_instants[0], timezone)[
                                "branch"
                            ]
                        )
                        if (
                            month_branch_set is not None
                            and month_branch_daily not in month_branch_set
                        ):
                            continue

                        def _day_branch_rules_ok(c_branch: str) -> bool:
                            assert month_branch_daily is not None
                            j_fact = _compute_jianchu(c_branch, month_branch_daily)
                            if (
                                jianchu_set is not None
                                and j_fact["slug"] not in jianchu_set
                            ):
                                return False
                            if (
                                exclude_jianchu_set is not None
                                and j_fact["slug"] in exclude_jianchu_set
                            ):
                                return False
                            h_fact = _compute_huangdao(c_branch, month_branch_daily)
                            if huangdao_only and not h_fact["is_huangdao"]:
                                return False
                            return True

                        if granularity == "hour" or (
                            granularity == "day" and day_clock.hour >= 23
                        ):
                            if granularity == "hour":
                                if not (
                                    _day_branch_rules_ok(base_day_gz[1])
                                    or _day_branch_rules_ok(late_zi_day_gz[1])
                                ):
                                    continue
                            elif not _day_branch_rules_ok(late_zi_day_gz[1]):
                                continue
                        elif not _day_branch_rules_ok(base_day_gz[1]):
                            continue

            if slot_instants is None:
                slot_instants = _slot_instants_on_date(
                    cur, slot_clocks, search_zone, granularity
                )
            for slot_clock, shichen_label, local_dt in slot_instants:
                slot_day_gz = (
                    late_zi_day_gz
                    if (granularity in {"day", "hour"} and slot_clock.hour >= 23)
                    else base_day_gz
                )
                slot_day_branch = slot_day_gz[1] if slot_day_gz else ""
                slot_clash_branch = (
                    BRANCH_CONFLICTS[slot_day_branch] if slot_day_branch else ""
                )
                hour_stem = ""
                hour_branch = ""
                slot_month_branch = month_branch_daily
                slot_jianchu_fact: dict[str, object] | None = None
                slot_huangdao_fact: dict[str, object] | None = None
                if has_almanac_predicates:
                    if granularity in {"day", "hour"} and not _day_level_ok(
                        slot_day_gz
                    ):
                        continue
                    if hour_pillar_set is not None or hour_branch_set is not None:
                        hour_stem, hour_branch = BaZiCalendar.calculate_hour_pillar(
                            cur.year, cur.month, cur.day, local_dt.hour
                        )
                        hour_gz = f"{hour_stem}{hour_branch}"
                        if (
                            hour_pillar_set is not None
                            and hour_gz not in hour_pillar_set
                        ):
                            continue
                        if (
                            hour_branch_set is not None
                            and hour_branch not in hour_branch_set
                        ):
                            continue
                    if (
                        month_branch_set is not None
                        or jianchu_set is not None
                        or exclude_jianchu_set is not None
                        or huangdao_only
                    ):
                        if slot_month_branch is None:
                            slot_month_branch = str(
                                get_bazi_month_context(local_dt, timezone)["branch"]
                            )
                        if (
                            month_branch_set is not None
                            and slot_month_branch not in month_branch_set
                        ):
                            continue
                        slot_jianchu_fact = dict(
                            _compute_jianchu(slot_day_branch, slot_month_branch)
                        )
                        if (
                            jianchu_set is not None
                            and slot_jianchu_fact["slug"] not in jianchu_set
                        ):
                            continue
                        if (
                            exclude_jianchu_set is not None
                            and slot_jianchu_fact["slug"] in exclude_jianchu_set
                        ):
                            continue
                        slot_huangdao_fact = dict(
                            _compute_huangdao(slot_day_branch, slot_month_branch)
                        )
                        if huangdao_only and not slot_huangdao_fact["is_huangdao"]:
                            continue

                tt_epoch = ephemeris_time(local_dt).tt
                if tt_epoch is None:
                    raise EphemerisSourceError(
                        f"无法读取 {local_dt.isoformat()} 的 TT 时间"
                    )
                jd_tt = tt_epoch.as_float()

                # Stage 2: Sample required bodies once for Western + Vedic predicates.
                states: dict[str, dict[str, float]] = {}
                if bodies_to_sample:
                    trace = PhysicalEphemerisTrace()
                    for body in bodies_to_sample:
                        sampled = _swisseph_planet_state(
                            body,
                            julian_day_tt=jd_tt,
                            source_trace=trace,
                            include_declination=False,
                        )
                        if sampled is None:
                            raise EphemerisSourceError(
                                f"无法计算 {body} 在 {local_dt.isoformat()} 的位置"
                            )
                        states[body] = sampled[0]

                western_passed = True
                wes_payload: dict[str, object] = {}
                if has_western_predicates:
                    for body, allowed_signs in wes_planet_signs.items():
                        sign_id = _sign_for_longitude(states[body]["longitude"])
                        if sign_id not in allowed_signs:
                            western_passed = False
                            break
                    if not western_passed:
                        continue

                    if retrograde_in:
                        for body in retrograde_in:
                            if states[body]["longitude_speed"] >= 0.0:
                                western_passed = False
                                break
                        if not western_passed:
                            continue

                    if exclude_retrograde:
                        for body in exclude_retrograde:
                            if states[body]["longitude_speed"] < 0.0:
                                western_passed = False
                                break
                        if not western_passed:
                            continue

                    if moon_phase_set is not None:
                        elong = normalize_angle(
                            states["moon"]["longitude"] - states["sun"]["longitude"]
                        )
                        phase = _moon_phase_slug(elong)
                        if phase not in moon_phase_set:
                            continue
                        wes_payload["moon_phase"] = phase

                    if aspect_rules:
                        matched_aspects: list[dict[str, object]] = []
                        for rule in aspect_rules:
                            sep = abs(
                                (
                                    states[rule["body_a"]]["longitude"]
                                    - states[rule["body_b"]]["longitude"]
                                    + 180.0
                                )
                                % 360.0
                                - 180.0
                            )
                            orb = abs(sep - rule["target_deg"])
                            if orb > rule["max_orb"]:
                                western_passed = False
                                break
                            matched_aspects.append(
                                {
                                    "body_a": rule["body_a"],
                                    "body_b": rule["body_b"],
                                    "aspect": rule["aspect"],
                                    "orb": round(orb, 4),
                                }
                            )
                        if not western_passed:
                            continue
                        wes_payload["aspects"] = matched_aspects

                ved_payload: dict[str, object] = {}
                if has_vedic_predicates:
                    ayan_flag, ayanamsa_deg = runtime.sidereal_ayanamsa_ex(
                        sid_mode, jd_tt, swe.FLG_SWIEPH
                    )
                    if ayan_flag < 0 or not math.isfinite(ayanamsa_deg):
                        raise EphemerisSourceError("Swiss Ephemeris 无法计算岁差")

                    ved_passed = True
                    if ved_planet_signs:
                        sid_signs_map: dict[str, str] = {}
                        for body, allowed_signs in ved_planet_signs.items():
                            sid_lon = normalize_angle(
                                states[body]["longitude"] - ayanamsa_deg
                            )
                            sign_id = _sign_for_longitude(sid_lon)
                            if sign_id not in allowed_signs:
                                ved_passed = False
                                break
                            sid_signs_map[body] = sign_id
                        if not ved_passed:
                            continue
                        ved_payload["sidereal_signs"] = sid_signs_map

                    if has_panchanga_predicates:
                        sun_sid = normalize_angle(
                            states["sun"]["longitude"] - ayanamsa_deg
                        )
                        moon_sid = normalize_angle(
                            states["moon"]["longitude"] - ayanamsa_deg
                        )
                        panchanga_snap = _panchanga_snapshot(sun_sid, moon_sid)
                        if (
                            paksha_set is not None
                            and panchanga_snap["paksha"] not in paksha_set
                        ):
                            continue
                        if (
                            tithi_set is not None
                            and panchanga_snap["tithi_number"] not in tithi_set
                        ):
                            continue
                        if (
                            nakshatra_set is not None
                            and panchanga_snap["nakshatra"] not in nakshatra_set
                        ):
                            continue
                        if (
                            yoga_set is not None
                            and panchanga_snap["yoga"] not in yoga_set
                        ):
                            continue
                        if (
                            karana_set is not None
                            and panchanga_snap["karana"] not in karana_set
                        ):
                            continue
                        ved_payload["panchanga"] = panchanga_snap

                # Stage 3: Expensive exact TT Moon void-of-course only for survivors.
                if exclude_voc:
                    voc_result = _evaluate_lunar_void_of_course(jd_tt)
                    if voc_result is not False:
                        continue
                    wes_payload["moon_void_of_course"] = voc_result

                total_matched += 1
                if len(matches) < max_results:
                    entry: DateWindowMatchFact = {
                        "date": cur.isoformat(),
                        "datetime_local": local_dt.isoformat(),
                    }
                    if shichen_label is not None:
                        entry["shichen"] = shichen_label
                    if has_almanac_predicates:
                        if slot_month_branch is None:
                            slot_month_branch = str(
                                get_bazi_month_context(local_dt, timezone)["branch"]
                            )
                        if slot_jianchu_fact is None:
                            slot_jianchu_fact = dict(
                                _compute_jianchu(slot_day_branch, slot_month_branch)
                            )
                        if slot_huangdao_fact is None:
                            slot_huangdao_fact = dict(
                                _compute_huangdao(slot_day_branch, slot_month_branch)
                            )
                        if not mansion_name:
                            mansion_name = compute_lunar_mansion_28(cur)["mansion"]
                        if lunar_raw is None:
                            lunar_raw = dict(fast_lunar_dict(cur))
                        alm_out: dict[str, object] = {
                            "day_pillar": slot_day_gz,
                            "month_branch": slot_month_branch,
                            "clash_branch": slot_clash_branch,
                            "jianchu": slot_jianchu_fact["slug"],
                            "is_huangdao": bool(slot_huangdao_fact["is_huangdao"]),
                            "mansion_28": mansion_name,
                            "lunar_month": int(str(lunar_raw["month"])),
                            "lunar_day": int(str(lunar_raw["day"])),
                            "is_leap_lunar_month": bool(lunar_raw["is_leap_month"]),
                        }
                        if hour_branch:
                            alm_out["hour_pillar"] = f"{hour_stem}{hour_branch}"
                        entry["almanac"] = alm_out
                    if has_western_predicates:
                        wes_payload.setdefault(
                            "signs",
                            {
                                body: _sign_for_longitude(states[body]["longitude"])
                                for body in sorted(wes_planet_signs)
                            },
                        )
                        if retrograde_in or exclude_retrograde:
                            wes_payload["retrograde_bodies"] = sorted(
                                body
                                for body, st in states.items()
                                if st["longitude_speed"] < 0.0
                            )
                        entry["western"] = wes_payload
                    if has_vedic_predicates:
                        entry["vedic"] = ved_payload
                    matches.append(entry)

    filters_applied: dict[str, object] = {
        "granularity": granularity,
        "max_results": max_results,
    }
    if has_almanac_predicates:
        filters_applied["almanac"] = {
            k: v
            for k, v in {
                "day_pillar_in": day_pillars,
                "day_stem_in": day_stems,
                "day_branch_in": day_branches,
                "month_branch_in": month_branches,
                "hour_pillar_in": hour_pillars,
                "hour_branch_in": hour_branches,
                "jianchu_in": jianchu_in,
                "exclude_jianchu": exclude_jianchu,
                "exclude_clash_branches": (
                    [BRANCH_ZH_TO_EN.get(b, b) for b in exclude_clash]
                    if exclude_clash
                    else None
                ),
                "mansion_28_in": mansions_28,
                "huangdao_only": huangdao_only or None,
                "only_solar_term_days": only_solar_term_days or None,
                "lunar_month": lunar_month,
                "lunar_day": lunar_day,
            }.items()
            if v is not None
        }
    if has_western_predicates:
        filters_applied["western"] = {
            k: v
            for k, v in {
                "planet_in_sign": (
                    {b: sorted(s) for b, s in wes_planet_signs.items()}
                    if wes_planet_signs
                    else None
                ),
                "retrograde_in": retrograde_in,
                "exclude_retrograde": exclude_retrograde,
                "moon_phase_in": moon_phase_in,
                "aspects": (
                    [dict(rule) for rule in aspect_rules] if aspect_rules else None
                ),
                "exclude_moon_void_of_course": exclude_voc or None,
            }.items()
            if v is not None
        }
    if has_vedic_predicates:
        filters_applied["vedic"] = {
            k: v
            for k, v in {
                "ayanamsa": ayanamsa,
                "paksha_in": paksha_in,
                "tithi_in": tithi_in,
                "nakshatra_in": nakshatra_in,
                "yoga_in": yoga_in,
                "karana_in": karana_in,
                "sidereal_planet_in_sign": (
                    {b: sorted(s) for b, s in ved_planet_signs.items()}
                    if ved_planet_signs
                    else None
                ),
            }.items()
            if v is not None
        }

    return {
        "analysis_type": "date_window_search",
        "status": "complete",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "timezone": timezone,
        "granularity": granularity,
        "scanned_count": scanned_count,
        "total_matched_count": total_matched,
        "returned_count": len(matches),
        "truncated": total_matched > len(matches),
        "matches": matches,
        "filters_applied": filters_applied,
        "provenance": {
            "method_id": DATE_WINDOW_SEARCH_METHOD_ID,
            "granularity": granularity,
            "reference_clock": (
                day_clock.strftime("%H:%M:%S")
                if granularity == "day"
                else "slot_center"
            ),
            "ayanamsa": ayanamsa,
            "lunar_voc_rule": (
                "native_tt_lunar_contacts_before_ingress_v1"
                if exclude_voc
                else "not_evaluated"
            ),
        },
    }
