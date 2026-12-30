"""Cross-tradition deterministic date & time-window reverse search."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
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

_MONTH_RULE_KEYS = (
    "month_branch_set",
    "jianchu_set",
    "exclude_jianchu_set",
    "huangdao_only",
)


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


@dataclass(frozen=True)
class _AlmanacFilters:
    day_pillars: list[str] | None
    day_stems: list[str] | None
    day_branches: list[str] | None
    month_branches: list[str] | None
    hour_pillars: list[str] | None
    hour_branches: list[str] | None
    jianchu_in: list[str] | None
    exclude_jianchu: list[str] | None
    exclude_clash: list[str] | None
    mansions_28: list[str] | None
    huangdao_only: bool
    only_solar_term_days: bool
    lunar_month: int | None
    lunar_day: int | None
    day_pillar_set: frozenset[str] | None
    day_stem_set: frozenset[str] | None
    day_branch_set: frozenset[str] | None
    month_branch_set: frozenset[str] | None
    hour_pillar_set: frozenset[str] | None
    hour_branch_set: frozenset[str] | None
    jianchu_set: frozenset[str] | None
    exclude_jianchu_set: frozenset[str] | None
    exclude_clash_set: frozenset[str] | None
    mansion_28_set: frozenset[str] | None
    has_predicates: bool
    needs_month_rules: bool


@dataclass(frozen=True)
class _WesternFilters:
    planet_signs: dict[str, set[str]]
    retrograde_in: list[str] | None
    exclude_retrograde: list[str] | None
    moon_phase_in: list[str] | None
    moon_phase_set: frozenset[str] | None
    aspect_rules: list[NormalizedAspectRule]
    exclude_voc: bool
    has_predicates: bool


@dataclass(frozen=True)
class _VedicFilters:
    paksha_in: list[str] | None
    tithi_in: list[int] | None
    nakshatra_in: list[str] | None
    yoga_in: list[str] | None
    karana_in: list[str] | None
    planet_signs: dict[str, set[str]]
    paksha_set: frozenset[str] | None
    tithi_set: frozenset[int] | None
    nakshatra_set: frozenset[str] | None
    yoga_set: frozenset[str] | None
    karana_set: frozenset[str] | None
    has_panchanga: bool
    has_predicates: bool


@dataclass
class _DayAlmanacState:
    base_day_gz: str = ""
    late_zi_day_gz: str = ""
    mansion_name: str = ""
    lunar_raw: dict[str, object] | None = None
    month_branch_daily: str | None = None


@dataclass
class _SlotAlmanacState:
    day_gz: str = ""
    clash_branch: str = ""
    hour_stem: str = ""
    hour_branch: str = ""
    month_branch: str | None = None
    jianchu_fact: dict[str, object] | None = None
    huangdao_fact: dict[str, object] | None = None


def _obj_seq(raw: object) -> Sequence[object]:
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes, bytearray)):
        return raw
    return ()


def _opt_frozenset(items: Sequence[str] | None) -> frozenset[str] | None:
    return frozenset(items) if items else None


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


def _norm_lookup_list(
    cfg: Mapping[str, object],
    key: str,
    lookup: Mapping[str, str],
    *,
    path: str,
    code: str,
    label: str,
    case_sensitive_fallback: bool = False,
) -> list[str] | None:
    raw = cfg.get(key)
    if not raw:
        return None
    out: list[str] = []
    for item in _obj_seq(raw):
        text = str(item).strip()
        canonical = lookup.get(text.lower())
        if canonical is None and case_sensitive_fallback:
            canonical = lookup.get(text)
        if canonical is None:
            raise ParameterError(
                f"无效{label}: {item!r}",
                [{"path": path, "code": code}],
            )
        out.append(canonical)
    return out


def _parse_planet_signs(
    cfg: Mapping[str, object], key: str, *, path_prefix: str
) -> dict[str, set[str]]:
    raw = cfg.get(key)
    out: dict[str, set[str]] = {}
    if isinstance(raw, Mapping):
        for body_raw, signs_raw in raw.items():
            body = _normalize_body(str(body_raw), path=path_prefix)
            sign_seq = (
                signs_raw if isinstance(signs_raw, (list, tuple, set)) else [signs_raw]
            )
            out[body] = {
                _normalize_sign(str(s), path=f"{path_prefix}.{body}") for s in sign_seq
            }
    return out


def _parse_bounded_int(
    raw: object,
    *,
    lo: int,
    hi: int,
    path: str,
    code: str,
    label: str,
) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ParameterError(
            f"{label} 须为 {lo}–{hi} 整数，收到 {raw!r}",
            [{"path": path, "code": code}],
        )
    value = int(raw)
    if not lo <= value <= hi:
        raise ParameterError(
            f"{label} 须在 {lo}–{hi} 之间，收到 {value}",
            [{"path": path, "code": code}],
        )
    return value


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


def _parse_strict_date_param(raw: str, *, path: str, label: str) -> date:
    try:
        return parse_strict_date_text(raw)
    except ValueError as error:
        raise ParameterError(
            f"无效{label}: {raw!r}",
            [{"path": path, "code": "invalid_calendar_date"}],
        ) from error


def _parse_almanac_filters(almanac: Mapping[str, object] | None) -> _AlmanacFilters:
    cfg = dict(almanac) if almanac else {}
    day_pillars = _norm_cfg_list(
        cfg, "day_pillar_in", normalize_ganzhi_zh, path="almanac.day_pillar_in"
    )
    day_stems = _norm_cfg_list(
        cfg, "day_stem_in", normalize_stem_zh, path="almanac.day_stem_in"
    )
    day_branches = _norm_cfg_list(
        cfg, "day_branch_in", normalize_branch_zh, path="almanac.day_branch_in"
    )
    month_branches = _norm_cfg_list(
        cfg, "month_branch_in", normalize_branch_zh, path="almanac.month_branch_in"
    )
    hour_pillars = _norm_cfg_list(
        cfg, "hour_pillar_in", normalize_ganzhi_zh, path="almanac.hour_pillar_in"
    )
    hour_branches = _norm_cfg_list(
        cfg, "hour_branch_in", normalize_branch_zh, path="almanac.hour_branch_in"
    )
    jianchu_in = _norm_cfg_list(
        cfg, "jianchu_in", normalize_jianchu_slug, path="almanac.jianchu_in"
    )
    exclude_jianchu = _norm_cfg_list(
        cfg,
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
        cfg,
        "exclude_clash_branches",
        normalize_branch_zh,
        path="almanac.exclude_clash_branches",
    )
    mansions_28 = _norm_cfg_list(
        cfg, "mansion_28_in", normalize_mansion_28_zh, path="almanac.mansion_28_in"
    )
    huangdao_only = bool(cfg.get("huangdao_only", False))
    only_solar_term_days = bool(cfg.get("only_solar_term_days", False))
    lunar_month = _parse_bounded_int(
        cfg.get("lunar_month"),
        lo=1,
        hi=12,
        path="almanac.lunar_month",
        code="invalid_lunar_month",
        label="almanac.lunar_month",
    )
    lunar_day = _parse_bounded_int(
        cfg.get("lunar_day"),
        lo=1,
        hi=30,
        path="almanac.lunar_day",
        code="invalid_lunar_day",
        label="almanac.lunar_day",
    )
    has_predicates = any(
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
    return _AlmanacFilters(
        day_pillars=day_pillars,
        day_stems=day_stems,
        day_branches=day_branches,
        month_branches=month_branches,
        hour_pillars=hour_pillars,
        hour_branches=hour_branches,
        jianchu_in=jianchu_in,
        exclude_jianchu=exclude_jianchu,
        exclude_clash=exclude_clash,
        mansions_28=mansions_28,
        huangdao_only=huangdao_only,
        only_solar_term_days=only_solar_term_days,
        lunar_month=lunar_month,
        lunar_day=lunar_day,
        day_pillar_set=_opt_frozenset(day_pillars),
        day_stem_set=_opt_frozenset(day_stems),
        day_branch_set=_opt_frozenset(day_branches),
        month_branch_set=_opt_frozenset(month_branches),
        hour_pillar_set=_opt_frozenset(hour_pillars),
        hour_branch_set=_opt_frozenset(hour_branches),
        jianchu_set=_opt_frozenset(jianchu_in),
        exclude_jianchu_set=_opt_frozenset(exclude_jianchu),
        exclude_clash_set=_opt_frozenset(exclude_clash),
        mansion_28_set=_opt_frozenset(mansions_28),
        has_predicates=has_predicates,
        needs_month_rules=bool(
            month_branches or jianchu_in or exclude_jianchu or huangdao_only
        ),
    )


def _parse_aspect_rules(raw_aspects: object) -> list[NormalizedAspectRule]:
    rules: list[NormalizedAspectRule] = []
    for item in _obj_seq(raw_aspects):
        if not isinstance(item, Mapping):
            continue
        body_a = _normalize_body(str(item["body_a"]), path="western.aspects.body_a")
        body_b = _normalize_body(str(item["body_b"]), path="western.aspects.body_b")
        if body_a == body_b:
            raise ParameterError(
                "相位双方星体不能相同",
                [{"path": "western.aspects.body_b", "code": "invalid_aspect_bodies"}],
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
        rules.append(
            {
                "body_a": body_a,
                "body_b": body_b,
                "aspect": aspect_slug,
                "target_deg": MAJOR_ASPECT_DEGREES[aspect_slug],
                "max_orb": orb_val,
            }
        )
    return rules


def _parse_western_filters(western: Mapping[str, object] | None) -> _WesternFilters:
    cfg = dict(western) if western else {}
    planet_signs = _parse_planet_signs(
        cfg, "planet_in_sign", path_prefix="western.planet_in_sign"
    )
    retrograde_in = _norm_cfg_list(
        cfg, "retrograde_in", _normalize_body, path="western.retrograde_in"
    )
    exclude_retrograde = _norm_cfg_list(
        cfg,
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
    if cfg.get("moon_phase_in"):
        moon_phase_in = []
        for raw_phase in _obj_seq(cfg["moon_phase_in"]):
            slug = str(raw_phase).strip().lower()
            if slug not in MOON_PHASE_SLUGS:
                raise ParameterError(
                    f"无效月相 slug: {raw_phase!r}",
                    [{"path": "western.moon_phase_in", "code": "invalid_moon_phase"}],
                )
            moon_phase_in.append(slug)
    aspect_rules = _parse_aspect_rules(cfg.get("aspects")) if cfg.get("aspects") else []
    exclude_voc = bool(cfg.get("exclude_moon_void_of_course", False))
    has_predicates = bool(
        planet_signs
        or retrograde_in
        or exclude_retrograde
        or moon_phase_in
        or aspect_rules
        or exclude_voc
    )
    return _WesternFilters(
        planet_signs=planet_signs,
        retrograde_in=retrograde_in,
        exclude_retrograde=exclude_retrograde,
        moon_phase_in=moon_phase_in,
        moon_phase_set=_opt_frozenset(moon_phase_in),
        aspect_rules=aspect_rules,
        exclude_voc=exclude_voc,
        has_predicates=has_predicates,
    )


def _parse_tithi_in(raw_tithis: object) -> list[int]:
    tithi_in: list[int] = []
    for raw_t in _obj_seq(raw_tithis):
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
    return tithi_in


def _parse_vedic_filters(vedic: Mapping[str, object] | None) -> _VedicFilters:
    cfg = dict(vedic) if vedic else {}
    paksha_in: list[str] | None = None
    if cfg.get("paksha_in"):
        paksha_in = []
        for raw_p in _obj_seq(cfg["paksha_in"]):
            slug = str(raw_p).strip().lower()
            if slug not in ("shukla", "krishna"):
                raise ParameterError(
                    f"paksha_in 仅支持 shukla / krishna，收到 {raw_p!r}",
                    [{"path": "vedic.paksha_in", "code": "invalid_paksha"}],
                )
            paksha_in.append(slug)
    tithi_in = _parse_tithi_in(cfg["tithi_in"]) if cfg.get("tithi_in") else None
    nakshatra_in = _norm_lookup_list(
        cfg,
        "nakshatra_in",
        _NAKSHATRA_LOOKUP,
        path="vedic.nakshatra_in",
        code="invalid_nakshatra",
        label="星宿名称",
    )
    yoga_in = _norm_lookup_list(
        cfg,
        "yoga_in",
        _YOGA_LOOKUP,
        path="vedic.yoga_in",
        code="invalid_yoga",
        label="Yoga 名称",
        case_sensitive_fallback=True,
    )
    karana_in = _norm_lookup_list(
        cfg,
        "karana_in",
        _KARANA_LOOKUP,
        path="vedic.karana_in",
        code="invalid_karana",
        label="Karana 名称",
        case_sensitive_fallback=True,
    )
    planet_signs = _parse_planet_signs(
        cfg, "sidereal_planet_in_sign", path_prefix="vedic.sidereal_planet_in_sign"
    )
    has_panchanga = any((paksha_in, tithi_in, nakshatra_in, yoga_in, karana_in))
    return _VedicFilters(
        paksha_in=paksha_in,
        tithi_in=tithi_in,
        nakshatra_in=nakshatra_in,
        yoga_in=yoga_in,
        karana_in=karana_in,
        planet_signs=planet_signs,
        paksha_set=_opt_frozenset(paksha_in),
        tithi_set=frozenset(tithi_in) if tithi_in else None,
        nakshatra_set=_opt_frozenset(nakshatra_in),
        yoga_set=_opt_frozenset(yoga_in),
        karana_set=_opt_frozenset(karana_in),
        has_panchanga=has_panchanga,
        has_predicates=has_panchanga or bool(planet_signs),
    )


def _shichen_for_hour(hour: int) -> str:
    idx = ((hour + 1) // 2) % 12
    return EARTHLY_BRANCHES[idx]


def _slot_clocks_for_granularity(
    granularity: SearchGranularity, day_clock: time
) -> Sequence[tuple[time, str | None]]:
    if granularity == "day":
        return ((day_clock, None),)
    if granularity == "shichen":
        return tuple((time(h, 30, 0), shichen) for h, shichen in SHICHEN_HOURS)
    return tuple((time(h, 0, 0), _shichen_for_hour(h)) for h in range(24))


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


def _make_solar_term_date_checker(timezone: str) -> Callable[[date], bool]:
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

    return _is_solar_term_date


def _resolve_allowed_span_days(
    *,
    granularity: SearchGranularity,
    constrained_bodies: set[str],
    alm: _AlmanacFilters,
    wes: _WesternFilters,
    ved: _VedicFilters,
) -> int:
    if granularity == "shichen":
        return MAX_SEARCH_DAYS_SHICHEN
    if granularity == "hour":
        return MAX_SEARCH_DAYS_HOUR
    almanac_selective = bool(alm.day_pillars) or (
        alm.lunar_month is not None and alm.lunar_day is not None
    )
    outer_planet_only = (
        bool(constrained_bodies)
        and constrained_bodies <= OUTER_PLANETS
        and not alm.has_predicates
        and not ved.has_panchanga
        and not wes.moon_phase_in
        and not wes.exclude_voc
    )
    return (
        MAX_SEARCH_DAYS_EXTENDED
        if (almanac_selective or outer_planet_only)
        else MAX_SEARCH_DAYS_DEFAULT
    )


def _moon_phase_slug(elongation_deg: float) -> str:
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


def _day_level_ok(alm: _AlmanacFilters, candidate_gz: str) -> bool:
    c_stem, c_branch = candidate_gz[0], candidate_gz[1]
    if alm.day_pillar_set is not None and candidate_gz not in alm.day_pillar_set:
        return False
    if alm.day_stem_set is not None and c_stem not in alm.day_stem_set:
        return False
    if alm.day_branch_set is not None and c_branch not in alm.day_branch_set:
        return False
    if (
        alm.exclude_clash_set is not None
        and BRANCH_CONFLICTS[c_branch] in alm.exclude_clash_set
    ):
        return False
    return True


def _day_branch_rules_ok(
    alm: _AlmanacFilters, c_branch: str, month_branch: str
) -> bool:
    j_fact = _compute_jianchu(c_branch, month_branch)
    if alm.jianchu_set is not None and j_fact["slug"] not in alm.jianchu_set:
        return False
    if (
        alm.exclude_jianchu_set is not None
        and j_fact["slug"] in alm.exclude_jianchu_set
    ):
        return False
    if (
        alm.huangdao_only
        and not _compute_huangdao(c_branch, month_branch)["is_huangdao"]
    ):
        return False
    return True


def _passes_day_variants(
    granularity: SearchGranularity,
    day_clock: time,
    base_val: str,
    late_zi_val: str,
    predicate: Callable[[str], bool],
) -> bool:
    if granularity == "hour":
        return predicate(base_val) or predicate(late_zi_val)
    if granularity == "day" and day_clock.hour >= 23:
        return predicate(late_zi_val)
    return predicate(base_val)


def _evaluate_day_almanac(
    cur: date,
    *,
    alm: _AlmanacFilters,
    granularity: SearchGranularity,
    day_clock: time,
    search_zone: tzinfo,
    timezone: str,
    slot_instants: list[tuple[time, str | None, datetime]] | None,
    is_solar_term_date: Callable[[date], bool],
) -> _DayAlmanacState | None:
    state = _DayAlmanacState()
    if not alm.has_predicates:
        return state
    is_term_day = is_solar_term_date(cur) if granularity != "day" else False
    state.base_day_gz = get_day_ganzhi(cur.year, cur.month, cur.day)
    if granularity == "hour" or (granularity == "day" and day_clock.hour >= 23):
        next_day = cur + timedelta(days=1)
        state.late_zi_day_gz = get_day_ganzhi(
            next_day.year, next_day.month, next_day.day
        )
    if not _passes_day_variants(
        granularity,
        day_clock,
        state.base_day_gz,
        state.late_zi_day_gz,
        lambda gz: _day_level_ok(alm, gz),
    ):
        return None
    if alm.mansion_28_set is not None:
        state.mansion_name = compute_lunar_mansion_28(cur)["mansion"]
        if state.mansion_name not in alm.mansion_28_set:
            return None
    if alm.lunar_month is not None or alm.lunar_day is not None:
        state.lunar_raw = dict(fast_lunar_dict(cur))
        if (
            alm.lunar_month is not None
            and int(str(state.lunar_raw["month"])) != alm.lunar_month
        ):
            return None
        if (
            alm.lunar_day is not None
            and int(str(state.lunar_raw["day"])) != alm.lunar_day
        ):
            return None
    if alm.only_solar_term_days and not is_solar_term_date(cur):
        return None
    if alm.needs_month_rules and (granularity == "day" or not is_term_day):
        if granularity == "day" and slot_instants is not None:
            reference_instants = tuple(slot[2] for slot in slot_instants)
        else:
            ref_clock = day_clock if granularity == "day" else time(12)
            reference_instants = local_clock_instants(
                datetime.combine(cur, ref_clock), search_zone
            )
        if len(reference_instants) == 1:
            month_branch = str(
                get_bazi_month_context(reference_instants[0], timezone)["branch"]
            )
            state.month_branch_daily = month_branch
            if (
                alm.month_branch_set is not None
                and month_branch not in alm.month_branch_set
            ):
                return None
            if not _passes_day_variants(
                granularity,
                day_clock,
                state.base_day_gz[1] if state.base_day_gz else "",
                state.late_zi_day_gz[1] if state.late_zi_day_gz else "",
                lambda br: _day_branch_rules_ok(alm, br, month_branch),
            ):
                return None
    return state


def _evaluate_slot_almanac(
    cur: date,
    slot_clock: time,
    local_dt: datetime,
    *,
    alm: _AlmanacFilters,
    day_state: _DayAlmanacState,
    granularity: SearchGranularity,
    timezone: str,
) -> _SlotAlmanacState | None:
    slot_day_gz = (
        day_state.late_zi_day_gz
        if (granularity in {"day", "hour"} and slot_clock.hour >= 23)
        else day_state.base_day_gz
    )
    slot_day_branch = slot_day_gz[1] if slot_day_gz else ""
    slot_state = _SlotAlmanacState(
        day_gz=slot_day_gz,
        clash_branch=BRANCH_CONFLICTS[slot_day_branch] if slot_day_branch else "",
        month_branch=day_state.month_branch_daily,
    )
    if not alm.has_predicates:
        return slot_state
    if granularity in {"day", "hour"} and not _day_level_ok(alm, slot_day_gz):
        return None
    if alm.hour_pillar_set is not None or alm.hour_branch_set is not None:
        hour_stem, hour_branch = BaZiCalendar.calculate_hour_pillar(
            cur.year, cur.month, cur.day, local_dt.hour
        )
        slot_state.hour_stem = hour_stem
        slot_state.hour_branch = hour_branch
        if (
            alm.hour_pillar_set is not None
            and f"{hour_stem}{hour_branch}" not in alm.hour_pillar_set
        ):
            return None
        if alm.hour_branch_set is not None and hour_branch not in alm.hour_branch_set:
            return None
    if alm.needs_month_rules:
        if slot_state.month_branch is None:
            slot_state.month_branch = str(
                get_bazi_month_context(local_dt, timezone)["branch"]
            )
        if (
            alm.month_branch_set is not None
            and slot_state.month_branch not in alm.month_branch_set
        ):
            return None
        slot_state.jianchu_fact = dict(
            _compute_jianchu(slot_day_branch, slot_state.month_branch)
        )
        if (
            alm.jianchu_set is not None
            and slot_state.jianchu_fact["slug"] not in alm.jianchu_set
        ):
            return None
        if (
            alm.exclude_jianchu_set is not None
            and slot_state.jianchu_fact["slug"] in alm.exclude_jianchu_set
        ):
            return None
        slot_state.huangdao_fact = dict(
            _compute_huangdao(slot_day_branch, slot_state.month_branch)
        )
        if alm.huangdao_only and not slot_state.huangdao_fact["is_huangdao"]:
            return None
    return slot_state


def _evaluate_slot_western(
    wes: _WesternFilters, states: Mapping[str, dict[str, float]]
) -> dict[str, object] | None:
    wes_payload: dict[str, object] = {}
    if not wes.has_predicates:
        return wes_payload
    for body, allowed_signs in wes.planet_signs.items():
        if _sign_for_longitude(states[body]["longitude"]) not in allowed_signs:
            return None
    if wes.retrograde_in and any(
        states[body]["longitude_speed"] >= 0.0 for body in wes.retrograde_in
    ):
        return None
    if wes.exclude_retrograde and any(
        states[body]["longitude_speed"] < 0.0 for body in wes.exclude_retrograde
    ):
        return None
    if wes.moon_phase_set is not None:
        elong = normalize_angle(
            states["moon"]["longitude"] - states["sun"]["longitude"]
        )
        phase = _moon_phase_slug(elong)
        if phase not in wes.moon_phase_set:
            return None
        wes_payload["moon_phase"] = phase
    if wes.aspect_rules:
        matched_aspects: list[dict[str, object]] = []
        for rule in wes.aspect_rules:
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
                return None
            matched_aspects.append(
                {
                    "body_a": rule["body_a"],
                    "body_b": rule["body_b"],
                    "aspect": rule["aspect"],
                    "orb": round(orb, 4),
                }
            )
        wes_payload["aspects"] = matched_aspects
    return wes_payload


def _evaluate_slot_vedic(
    ved: _VedicFilters,
    states: Mapping[str, dict[str, float]],
    *,
    swe: object,
    sid_mode: int,
    jd_tt: float,
) -> dict[str, object] | None:
    ved_payload: dict[str, object] = {}
    if not ved.has_predicates:
        return ved_payload
    swe_swieph = int(getattr(swe, "FLG_SWIEPH"))
    ayan_flag, ayanamsa_deg = runtime.sidereal_ayanamsa_ex(sid_mode, jd_tt, swe_swieph)
    if ayan_flag < 0 or not math.isfinite(ayanamsa_deg):
        raise EphemerisSourceError("Swiss Ephemeris 无法计算岁差")
    if ved.planet_signs:
        sid_signs_map: dict[str, str] = {}
        for body, allowed_signs in ved.planet_signs.items():
            sign_id = _sign_for_longitude(
                normalize_angle(states[body]["longitude"] - ayanamsa_deg)
            )
            if sign_id not in allowed_signs:
                return None
            sid_signs_map[body] = sign_id
        ved_payload["sidereal_signs"] = sid_signs_map
    if ved.has_panchanga:
        sun_sid = normalize_angle(states["sun"]["longitude"] - ayanamsa_deg)
        moon_sid = normalize_angle(states["moon"]["longitude"] - ayanamsa_deg)
        snap = _panchanga_snapshot(sun_sid, moon_sid)
        if ved.paksha_set is not None and snap["paksha"] not in ved.paksha_set:
            return None
        if ved.tithi_set is not None and snap["tithi_number"] not in ved.tithi_set:
            return None
        if ved.nakshatra_set is not None and snap["nakshatra"] not in ved.nakshatra_set:
            return None
        if ved.yoga_set is not None and snap["yoga"] not in ved.yoga_set:
            return None
        if ved.karana_set is not None and snap["karana"] not in ved.karana_set:
            return None
        ved_payload["panchanga"] = snap
    return ved_payload


def _build_match_entry(
    cur: date,
    local_dt: datetime,
    shichen_label: str | None,
    *,
    timezone: str,
    alm: _AlmanacFilters,
    wes: _WesternFilters,
    ved: _VedicFilters,
    day_state: _DayAlmanacState,
    slot_state: _SlotAlmanacState,
    states: Mapping[str, dict[str, float]],
    wes_payload: dict[str, object],
    ved_payload: dict[str, object],
) -> DateWindowMatchFact:
    entry: DateWindowMatchFact = {
        "date": cur.isoformat(),
        "datetime_local": local_dt.isoformat(),
    }
    if shichen_label is not None:
        entry["shichen"] = shichen_label
    if alm.has_predicates:
        slot_day_branch = slot_state.day_gz[1] if slot_state.day_gz else ""
        month_branch = slot_state.month_branch or str(
            get_bazi_month_context(local_dt, timezone)["branch"]
        )
        jianchu_fact = slot_state.jianchu_fact or dict(
            _compute_jianchu(slot_day_branch, month_branch)
        )
        huangdao_fact = slot_state.huangdao_fact or dict(
            _compute_huangdao(slot_day_branch, month_branch)
        )
        mansion_name = (
            day_state.mansion_name or compute_lunar_mansion_28(cur)["mansion"]
        )
        lunar_raw = (
            day_state.lunar_raw
            if day_state.lunar_raw is not None
            else dict(fast_lunar_dict(cur))
        )
        alm_out: dict[str, object] = {
            "day_pillar": slot_state.day_gz,
            "month_branch": month_branch,
            "clash_branch": slot_state.clash_branch,
            "jianchu": jianchu_fact["slug"],
            "is_huangdao": bool(huangdao_fact["is_huangdao"]),
            "mansion_28": mansion_name,
            "lunar_month": int(str(lunar_raw["month"])),
            "lunar_day": int(str(lunar_raw["day"])),
            "is_leap_lunar_month": bool(lunar_raw["is_leap_month"]),
        }
        if slot_state.hour_branch:
            alm_out["hour_pillar"] = f"{slot_state.hour_stem}{slot_state.hour_branch}"
        entry["almanac"] = alm_out
    if wes.has_predicates:
        wes_payload.setdefault(
            "signs",
            {
                body: _sign_for_longitude(states[body]["longitude"])
                for body in sorted(wes.planet_signs)
            },
        )
        if wes.retrograde_in or wes.exclude_retrograde:
            wes_payload["retrograde_bodies"] = sorted(
                body for body, st in states.items() if st["longitude_speed"] < 0.0
            )
        entry["western"] = wes_payload
    if ved.has_predicates:
        entry["vedic"] = ved_payload
    return entry


def _build_filters_applied(
    *,
    granularity: SearchGranularity,
    max_results: int,
    ayanamsa: str,
    alm: _AlmanacFilters,
    wes: _WesternFilters,
    ved: _VedicFilters,
) -> dict[str, object]:
    filters_applied: dict[str, object] = {
        "granularity": granularity,
        "max_results": max_results,
    }
    if alm.has_predicates:
        filters_applied["almanac"] = {
            k: v
            for k, v in {
                "day_pillar_in": alm.day_pillars,
                "day_stem_in": alm.day_stems,
                "day_branch_in": alm.day_branches,
                "month_branch_in": alm.month_branches,
                "hour_pillar_in": alm.hour_pillars,
                "hour_branch_in": alm.hour_branches,
                "jianchu_in": alm.jianchu_in,
                "exclude_jianchu": alm.exclude_jianchu,
                "exclude_clash_branches": (
                    [BRANCH_ZH_TO_EN.get(b, b) for b in alm.exclude_clash]
                    if alm.exclude_clash
                    else None
                ),
                "mansion_28_in": alm.mansions_28,
                "huangdao_only": alm.huangdao_only or None,
                "only_solar_term_days": alm.only_solar_term_days or None,
                "lunar_month": alm.lunar_month,
                "lunar_day": alm.lunar_day,
            }.items()
            if v is not None
        }
    if wes.has_predicates:
        filters_applied["western"] = {
            k: v
            for k, v in {
                "planet_in_sign": (
                    {b: sorted(s) for b, s in wes.planet_signs.items()}
                    if wes.planet_signs
                    else None
                ),
                "retrograde_in": wes.retrograde_in,
                "exclude_retrograde": wes.exclude_retrograde,
                "moon_phase_in": wes.moon_phase_in,
                "aspects": (
                    [dict(rule) for rule in wes.aspect_rules]
                    if wes.aspect_rules
                    else None
                ),
                "exclude_moon_void_of_course": wes.exclude_voc or None,
            }.items()
            if v is not None
        }
    if ved.has_predicates:
        filters_applied["vedic"] = {
            k: v
            for k, v in {
                "ayanamsa": ayanamsa,
                "paksha_in": ved.paksha_in,
                "tithi_in": ved.tithi_in,
                "nakshatra_in": ved.nakshatra_in,
                "yoga_in": ved.yoga_in,
                "karana_in": ved.karana_in,
                "sidereal_planet_in_sign": (
                    {b: sorted(s) for b, s in ved.planet_signs.items()}
                    if ved.planet_signs
                    else None
                ),
            }.items()
            if v is not None
        }
    return filters_applied


def _validate_search_request(
    *,
    start_date: str,
    end_date: str,
    timezone: str,
    granularity: SearchGranularity,
    reference_clock: str,
    ayanamsa: str,
    max_results: int,
) -> tuple[tzinfo, date, date, time, object, int]:
    try:
        search_zone = parse_timezone_name(timezone)
    except ValueError as error:
        raise ParameterError(
            f"无效时区: {timezone!r}",
            [{"path": "timezone", "code": "invalid_timezone"}],
        ) from error
    start = _parse_strict_date_param(start_date, path="start_date", label="起始日期")
    end = _parse_strict_date_param(end_date, path="end_date", label="结束日期")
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
    return search_zone, start, end, day_clock, swe, sid_mode


def _sample_bodies_for_slot(
    bodies_to_sample: set[str], jd_tt: float, local_dt: datetime
) -> dict[str, dict[str, float]]:
    states: dict[str, dict[str, float]] = {}
    if not bodies_to_sample:
        return states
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
    return states


def _run_search_loop(
    *,
    start: date,
    span_days: int,
    slot_clocks: Sequence[tuple[time, str | None]],
    clock_change_dates: set[date] | None,
    search_zone: tzinfo,
    timezone: str,
    granularity: SearchGranularity,
    day_clock: time,
    alm: _AlmanacFilters,
    wes: _WesternFilters,
    ved: _VedicFilters,
    bodies_to_sample: set[str],
    swe: object,
    sid_mode: int,
    max_results: int,
    is_solar_term_date: Callable[[date], bool],
) -> tuple[list[DateWindowMatchFact], int, int]:
    matches: list[DateWindowMatchFact] = []
    scanned_count = 0
    total_matched = 0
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

            day_state = _evaluate_day_almanac(
                cur,
                alm=alm,
                granularity=granularity,
                day_clock=day_clock,
                search_zone=search_zone,
                timezone=timezone,
                slot_instants=slot_instants,
                is_solar_term_date=is_solar_term_date,
            )
            if day_state is None:
                continue
            if slot_instants is None:
                slot_instants = _slot_instants_on_date(
                    cur, slot_clocks, search_zone, granularity
                )
            for slot_clock, shichen_label, local_dt in slot_instants:
                slot_state = _evaluate_slot_almanac(
                    cur,
                    slot_clock,
                    local_dt,
                    alm=alm,
                    day_state=day_state,
                    granularity=granularity,
                    timezone=timezone,
                )
                if slot_state is None:
                    continue
                tt_epoch = ephemeris_time(local_dt).tt
                if tt_epoch is None:
                    raise EphemerisSourceError(
                        f"无法读取 {local_dt.isoformat()} 的 TT 时间"
                    )
                jd_tt = tt_epoch.as_float()
                states = _sample_bodies_for_slot(bodies_to_sample, jd_tt, local_dt)
                wes_payload = _evaluate_slot_western(wes, states)
                if wes_payload is None:
                    continue
                ved_payload = _evaluate_slot_vedic(
                    ved, states, swe=swe, sid_mode=sid_mode, jd_tt=jd_tt
                )
                if ved_payload is None:
                    continue
                if wes.exclude_voc:
                    voc_result = _evaluate_lunar_void_of_course(jd_tt)
                    if voc_result is not False:
                        continue
                    wes_payload["moon_void_of_course"] = voc_result

                total_matched += 1
                if len(matches) < max_results:
                    matches.append(
                        _build_match_entry(
                            cur,
                            local_dt,
                            shichen_label,
                            timezone=timezone,
                            alm=alm,
                            wes=wes,
                            ved=ved,
                            day_state=day_state,
                            slot_state=slot_state,
                            states=states,
                            wes_payload=wes_payload,
                            ved_payload=ved_payload,
                        )
                    )
    return matches, scanned_count, total_matched


def _validate_window_span_and_range(
    *,
    start: date,
    end: date,
    granularity: SearchGranularity,
    constrained_bodies: set[str],
    alm: _AlmanacFilters,
    wes: _WesternFilters,
    ved: _VedicFilters,
) -> int:
    span_days = (end - start).days + 1
    allowed_span = _resolve_allowed_span_days(
        granularity=granularity,
        constrained_bodies=constrained_bodies,
        alm=alm,
        wes=wes,
        ved=ved,
    )
    if span_days > allowed_span:
        raise ParameterError(
            f"查询窗口跨度为 {span_days} 天，超过 granularity={granularity!r} 当前模式限制 {allowed_span} 天",
            [{"path": "end_date", "code": "window_span_exceeded"}],
        )
    if alm.has_predicates and (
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
    return span_days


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
    search_zone, start, end, day_clock, swe, sid_mode = _validate_search_request(
        start_date=start_date,
        end_date=end_date,
        timezone=timezone,
        granularity=granularity,
        reference_clock=reference_clock,
        ayanamsa=ayanamsa,
        max_results=max_results,
    )
    alm = _parse_almanac_filters(almanac)
    wes = _parse_western_filters(western)
    ved = _parse_vedic_filters(vedic)
    if not (alm.has_predicates or wes.has_predicates or ved.has_predicates):
        raise ParameterError(
            "至少须在 almanac、western 或 vedic 中提供一项过滤条件",
            [{"path": "almanac", "code": "missing_search_predicates"}],
        )

    constrained_bodies: set[str] = (
        set(wes.planet_signs)
        | set(wes.retrograde_in or ())
        | set(wes.exclude_retrograde or ())
        | {rule["body_a"] for rule in wes.aspect_rules}
        | {rule["body_b"] for rule in wes.aspect_rules}
        | set(ved.planet_signs)
    )
    span_days = _validate_window_span_and_range(
        start=start,
        end=end,
        granularity=granularity,
        constrained_bodies=constrained_bodies,
        alm=alm,
        wes=wes,
        ved=ved,
    )
    bodies_to_sample = set(constrained_bodies)
    if wes.moon_phase_set is not None or ved.has_panchanga:
        bodies_to_sample.update({"sun", "moon"})

    matches, scanned_count, total_matched = _run_search_loop(
        start=start,
        span_days=span_days,
        slot_clocks=_slot_clocks_for_granularity(granularity, day_clock),
        clock_change_dates=_clock_change_dates(start, end, search_zone),
        search_zone=search_zone,
        timezone=timezone,
        granularity=granularity,
        day_clock=day_clock,
        alm=alm,
        wes=wes,
        ved=ved,
        bodies_to_sample=bodies_to_sample,
        swe=swe,
        sid_mode=sid_mode,
        max_results=max_results,
        is_solar_term_date=_make_solar_term_date_checker(timezone),
    )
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
        "filters_applied": _build_filters_applied(
            granularity=granularity,
            max_results=max_results,
            ayanamsa=ayanamsa,
            alm=alm,
            wes=wes,
            ved=ved,
        ),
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
                if wes.exclude_voc
                else "not_evaluated"
            ),
        },
    }
