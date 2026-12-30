"""Deterministic Traditional Chinese Almanac & Zeji range scanner."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from typing import Literal, TypedDict, TypeVar

_T = TypeVar("_T")

from dateutil.tz import resolve_imaginary

from fatebridge.core.almanac import (
    BAZI_MONTH_SEQUENCE,
    BAZI_MONTH_START_TERMS,
    LUNAR_DAY_NAMES,
    LUNAR_MONTH_NAMES,
    LUNAR_SUPPORTED_SOLAR_END,
    LUNAR_SUPPORTED_SOLAR_START,
    SolarTerm,
    _format_lunar_year,
    fast_lunar_dict,
    get_bazi_month_context,
    get_bazi_year,
    get_day_ganzhi,
    get_solar_terms_for_year,
    lunar_supported_range_message,
)
from fatebridge.core.bazi.calendar import BaZiCalendar
from fatebridge.core.bazi.relations import BRANCH_BREAKS
from fatebridge.core.fengshui.zibai import daily_stars
from fatebridge.core.ziwei.tables import (
    BRANCH_ZH_TO_EN,
    STEM_EN_TO_ZH,
    STEM_ZH_TO_EN,
)
from fatebridge.utils.civil_clock import local_interval_preimages
from fatebridge.utils.civil_time import ZonedCalendar, parse_strict_date_text
from fatebridge.utils.data import (
    BRANCH_COMBINATIONS,
    BRANCH_CONFLICTS,
    BRANCH_HARMS,
    BRANCH_SELF_PUNISHMENTS,
    BRANCH_THREE_PUNISHMENTS,
    BRANCH_TRIPLE_COMBINATIONS,
    EARTHLY_BRANCHES,
    HEAVENLY_STEMS,
    TRIPLE_COMBINATION_PEAK,
    get_nayin,
    kongwang_for_ganzhi,
)
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.timezones import local_clock_instants, parse_timezone_name

ALMANAC_WINDOW_METHOD_ID = "almanac_zeji_deterministic_v1"
MAX_ALMANAC_WINDOW_DAYS = 366
MAX_ALMANAC_REVERSE_WINDOW_DAYS = 3660
DEFAULT_ALMANAC_SPAN_DAYS = 7
DEFAULT_ALMANAC_MAX_DAYS = 60

JianchuSlug = Literal[
    "jian",
    "chu",
    "man",
    "ping",
    "ding",
    "zhi",
    "po",
    "wei",
    "cheng",
    "shou",
    "kai",
    "bi",
]

JIANCHU_SEQUENCE: tuple[tuple[JianchuSlug, str], ...] = (
    ("jian", "建"),
    ("chu", "除"),
    ("man", "满"),
    ("ping", "平"),
    ("ding", "定"),
    ("zhi", "执"),
    ("po", "破"),
    ("wei", "危"),
    ("cheng", "成"),
    ("shou", "收"),
    ("kai", "开"),
    ("bi", "闭"),
)

HuangdaoSlug = Literal[
    "qinglong",
    "mingtang",
    "tianxing",
    "zhuque",
    "jinkui",
    "tiande",
    "baihu",
    "yutang",
    "tianlao",
    "xuanwu",
    "siming",
    "gouchen",
]

HUANGDAO_SEQUENCE: tuple[
    tuple[HuangdaoSlug, str, Literal["yellow", "black"], bool], ...
] = (
    ("qinglong", "青龙", "yellow", True),
    ("mingtang", "明堂", "yellow", True),
    ("tianxing", "天刑", "black", False),
    ("zhuque", "朱雀", "black", False),
    ("jinkui", "金匮", "yellow", True),
    ("tiande", "天德", "yellow", True),
    ("baihu", "白虎", "black", False),
    ("yutang", "玉堂", "yellow", True),
    ("tianlao", "天牢", "black", False),
    ("xuanwu", "玄武", "black", False),
    ("siming", "司命", "yellow", True),
    ("gouchen", "勾陈", "black", False),
)

_QINGLONG_START_BRANCH: dict[str, str] = {
    "寅": "子",
    "申": "子",
    "卯": "寅",
    "酉": "寅",
    "辰": "辰",
    "戌": "辰",
    "巳": "午",
    "亥": "午",
    "子": "申",
    "午": "申",
    "丑": "戌",
    "未": "戌",
}

_JIANCHU_INPUT_TO_SLUG: dict[str, JianchuSlug] = {}
for _slug, _zh in JIANCHU_SEQUENCE:
    _JIANCHU_INPUT_TO_SLUG[_slug] = _slug
    _JIANCHU_INPUT_TO_SLUG[_zh] = _slug
    _JIANCHU_INPUT_TO_SLUG[f"{_zh}日"] = _slug

BRANCH_EN_TO_ZH: dict[str, str] = {en: zh for zh, en in BRANCH_ZH_TO_EN.items()}

_MANSION_EPOCH_DATE = date(1970, 1, 1)
_MANSION_EPOCH_INDEX = 7

_QUADRANTS: tuple[tuple[str, str], ...] = (
    ("eastern_azure_dragon", "东方青龙"),
    ("northern_black_tortoise", "北方玄武"),
    ("western_white_tiger", "西方白虎"),
    ("southern_vermilion_bird", "南方朱雀"),
)

_SEVEN_LUMINARIES: tuple[tuple[str, str], ...] = (
    ("wood", "木"),
    ("metal", "金"),
    ("earth", "土"),
    ("sun", "日"),
    ("moon", "月"),
    ("fire", "火"),
    ("water", "水"),
)

_MANSION_TABLE_28: tuple[tuple[str, str], ...] = (
    ("角", "蛟"),
    ("亢", "龙"),
    ("氐", "貉"),
    ("房", "兔"),
    ("心", "狐"),
    ("尾", "虎"),
    ("箕", "豹"),
    ("斗", "獬"),
    ("牛", "牛"),
    ("女", "蝠"),
    ("虚", "鼠"),
    ("危", "燕"),
    ("室", "猪"),
    ("壁", "貐"),
    ("奎", "狼"),
    ("娄", "狗"),
    ("胃", "雉"),
    ("昴", "鸡"),
    ("毕", "乌"),
    ("觜", "猴"),
    ("参", "猿"),
    ("井", "犴"),
    ("鬼", "羊"),
    ("柳", "獐"),
    ("星", "马"),
    ("张", "鹿"),
    ("翼", "蛇"),
    ("轸", "蚓"),
)

_MANSION_INPUT_TO_ZH: dict[str, str] = {}
for _m_idx, (_m_zh, _m_animal) in enumerate(_MANSION_TABLE_28):
    _m_lum_zh = _SEVEN_LUMINARIES[_m_idx % 7][1]
    _MANSION_INPUT_TO_ZH[_m_zh] = _m_zh
    _MANSION_INPUT_TO_ZH[f"{_m_zh}宿"] = _m_zh
    _MANSION_INPUT_TO_ZH[f"{_m_zh}{_m_lum_zh}{_m_animal}"] = _m_zh


class PillarFact(TypedDict):
    stem: str
    branch: str
    ganzhi: str
    nayin: str
    xunkong: list[str]


class LunarDateFact(TypedDict):
    year: int
    month: int
    day: int
    is_leap_month: bool
    year_cn: str
    month_cn: str
    day_cn: str
    display: str


class JianchuFact(TypedDict):
    slug: JianchuSlug
    name_zh: str
    index: int
    month_branch: str
    day_branch: str


class HuangdaoFact(TypedDict):
    slug: HuangdaoSlug
    name_zh: str
    category: Literal["yellow", "black"]
    is_huangdao: bool
    index: int
    month_branch: str
    day_branch: str


class LunarMansionFact(TypedDict):
    index: int
    mansion: str
    full_name: str
    luminary: str
    luminary_zh: str
    animal: str
    quadrant: str
    quadrant_zh: str


class DailyFlyingStarFact(TypedDict):
    center_star_number: int
    center_star_name: str
    center_star_element: str
    dun_half: str
    anchor_term: str
    within_palace_flight: Literal["forward", "reverse"]
    palace_stars: dict[str, int]


class BranchRelationDetail(TypedDict):
    target_role: Literal["subject_year", "subject_day"]
    target_branch: str
    day_branch: str
    clash: bool
    combine: bool
    trine: str | None
    trine_membership: Literal["peak_pair", "arch_pair"] | None
    harm: bool
    punishment: Literal["pair_punishment", "self_punishment"] | None
    destruction: bool
    active_relations: list[str]


class DayBranchRelations(TypedDict):
    subject_year: BranchRelationDetail | None
    subject_day: BranchRelationDetail | None
    combined_trine: str | None
    combined_three_punishment: list[str] | None
    summary_tags: list[str]


class IntraDayJieTransition(TypedDict):
    jie_name: str
    moment: str
    primary_reference_clock: str
    before_month_pillar: PillarFact
    after_month_pillar: PillarFact
    before_jianchu_12: JianchuFact
    after_jianchu_12: JianchuFact
    before_huangdao_12: HuangdaoFact
    after_huangdao_12: HuangdaoFact


class AlmanacDayFact(TypedDict):
    date: str
    weekday_iso: int
    lunar_date: LunarDateFact
    day_pillar: PillarFact
    month_pillar: PillarFact
    year_pillar: PillarFact
    clash_branch: str
    solar_term_event: dict[str, object] | None
    intra_day_jie_transition: IntraDayJieTransition | None
    jianchu_12: JianchuFact
    huangdao_12: HuangdaoFact
    lunar_mansion_28: LunarMansionFact
    daily_flying_star: DailyFlyingStarFact
    branch_relations: DayBranchRelations | None


class AlmanacFiltersApplied(TypedDict):
    subject_year_branch: str | None
    subject_day_branch: str | None
    jianchu_in: list[JianchuSlug] | None
    exclude_jianchu: list[JianchuSlug] | None
    exclude_clash_branches: list[str] | None
    only_solar_term_days: bool
    huangdao_only: bool
    day_pillar_in: list[str] | None
    day_stem_in: list[str] | None
    day_branch_in: list[str] | None
    month_branch_in: list[str] | None
    mansion_28_in: list[str] | None
    lunar_month: int | None
    lunar_day: int | None
    max_days: int


class AlmanacAuditProvenance(TypedDict):
    method_id: str
    primary_reference_clock: str
    jianchu_rule: str
    huangdao_12_rule: str
    mansion_28_rule: str
    mansion_28_epoch: str
    mansion_28_source: str
    daily_flying_star_rule: str


class AlmanacWindowResult(TypedDict):
    analysis_type: Literal["almanac_window"]
    status: Literal["complete"]
    start_date: str
    end_date: str
    timezone: str
    scanned_days_count: int
    skipped_civil_dates: list[str]
    total_matched_count: int
    returned_count: int
    truncated: bool
    days: list[AlmanacDayFact]
    filters_applied: AlmanacFiltersApplied
    provenance: AlmanacAuditProvenance


def normalize_jianchu_slug(value: str, *, path: str = "jianchu_in") -> JianchuSlug:
    """Normalize English slug or Chinese Jianchu name to canonical JianchuSlug."""
    key = value.strip().lower()
    slug = _JIANCHU_INPUT_TO_SLUG.get(key)
    if slug is None:
        raise ParameterError(
            f"无效建除十二神名称: {value!r}",
            [{"path": path, "code": "invalid_jianchu"}],
        )
    return slug


def normalize_branch_zh(value: str, *, path: str = "branch") -> str:
    """Normalize English pinyin ('zi'..'hai') or Chinese ('子'..'亥') branch to Chinese."""
    cleaned = value.strip()
    if cleaned in BRANCH_ZH_TO_EN:
        return cleaned
    lowered = cleaned.lower()
    if lowered in BRANCH_EN_TO_ZH:
        return BRANCH_EN_TO_ZH[lowered]
    raise ParameterError(
        f"无效地支名称: {value!r}",
        [{"path": path, "code": "invalid_earthly_branch"}],
    )


def normalize_stem_zh(value: str, *, path: str = "stem") -> str:
    """Normalize English pinyin ('jia'..'gui') or Chinese ('甲'..'癸') stem to Chinese."""
    cleaned = value.strip()
    if cleaned in STEM_ZH_TO_EN:
        return cleaned
    lowered = cleaned.lower()
    if lowered in STEM_EN_TO_ZH:
        return STEM_EN_TO_ZH[lowered]
    raise ParameterError(
        f"无效天干名称: {value!r}",
        [{"path": path, "code": "invalid_heavenly_stem"}],
    )


def normalize_ganzhi_zh(value: str, *, path: str = "day_pillar_in") -> str:
    """Normalize and validate a 60 Jiazi stem-branch pair."""
    cleaned = value.strip()
    if (
        len(cleaned) != 2
        or cleaned[0] not in HEAVENLY_STEMS
        or cleaned[1] not in EARTHLY_BRANCHES
    ):
        raise ParameterError(
            f"无效六十甲子干支: {value!r}",
            [{"path": path, "code": "invalid_ganzhi"}],
        )
    stem_idx = HEAVENLY_STEMS.index(cleaned[0])
    branch_idx = EARTHLY_BRANCHES.index(cleaned[1])
    if stem_idx % 2 != branch_idx % 2:
        raise ParameterError(
            f"非法干支阴阳组合（不在六十甲子内）: {value!r}",
            [{"path": path, "code": "invalid_ganzhi"}],
        )
    return cleaned


def normalize_mansion_28_zh(value: str, *, path: str = "mansion_28_in") -> str:
    """Normalize 28-mansion name ('角', '角宿', '角木蛟') to canonical 1-char Chinese."""
    cleaned = value.strip()
    canonical = _MANSION_INPUT_TO_ZH.get(cleaned)
    if canonical is None:
        raise ParameterError(
            f"无效二十八宿名称: {value!r}",
            [{"path": path, "code": "invalid_lunar_mansion_28"}],
        )
    return canonical


def _pillar_fact(stem: str, branch: str) -> PillarFact:
    ganzhi = f"{stem}{branch}"
    return {
        "stem": stem,
        "branch": branch,
        "ganzhi": ganzhi,
        "nayin": get_nayin(stem, branch),
        "xunkong": list(kongwang_for_ganzhi(ganzhi)[:2]),
    }


def _compute_jianchu(day_branch: str, month_branch: str) -> JianchuFact:
    day_idx = EARTHLY_BRANCHES.index(day_branch)
    month_idx = EARTHLY_BRANCHES.index(month_branch)
    idx = (day_idx - month_idx) % 12
    slug, name_zh = JIANCHU_SEQUENCE[idx]
    return {
        "slug": slug,
        "name_zh": name_zh,
        "index": idx,
        "month_branch": month_branch,
        "day_branch": day_branch,
    }


def _compute_huangdao(day_branch: str, month_branch: str) -> HuangdaoFact:
    start_branch = _QINGLONG_START_BRANCH[month_branch]
    start_idx = EARTHLY_BRANCHES.index(start_branch)
    day_idx = EARTHLY_BRANCHES.index(day_branch)
    idx = (day_idx - start_idx) % 12
    slug, name_zh, category, is_huangdao = HUANGDAO_SEQUENCE[idx]
    return {
        "slug": slug,
        "name_zh": name_zh,
        "category": category,
        "is_huangdao": is_huangdao,
        "index": idx,
        "month_branch": month_branch,
        "day_branch": day_branch,
    }


def compute_lunar_mansion_28(civil_date: date) -> LunarMansionFact:
    """Return the deterministic 28-mansion day duty for a Gregorian civil date."""
    idx = (_MANSION_EPOCH_INDEX + (civil_date - _MANSION_EPOCH_DATE).days) % 28
    mansion_zh, animal_zh = _MANSION_TABLE_28[idx]
    luminary, luminary_zh = _SEVEN_LUMINARIES[idx % 7]
    quadrant, quadrant_zh = _QUADRANTS[idx // 7]
    return {
        "index": idx,
        "mansion": mansion_zh,
        "full_name": f"{mansion_zh}{luminary_zh}{animal_zh}",
        "luminary": luminary,
        "luminary_zh": luminary_zh,
        "animal": animal_zh,
        "quadrant": quadrant,
        "quadrant_zh": quadrant_zh,
    }


def _pair_branch_relation(
    *,
    target_role: Literal["subject_year", "subject_day"],
    target_branch: str,
    day_branch: str,
) -> BranchRelationDetail:
    clash = BRANCH_CONFLICTS.get(day_branch) == target_branch
    combine = BRANCH_COMBINATIONS.get(day_branch) == target_branch
    harm = BRANCH_HARMS.get(day_branch) == target_branch
    destruction = BRANCH_BREAKS.get(day_branch) == target_branch

    trine: str | None = None
    trine_membership: Literal["peak_pair", "arch_pair"] | None = None
    if day_branch != target_branch:
        pair_set = {day_branch, target_branch}
        for group, bureau in BRANCH_TRIPLE_COMBINATIONS.items():
            if pair_set <= set(group):
                trine = bureau
                trine_membership = (
                    "peak_pair"
                    if TRIPLE_COMBINATION_PEAK[group] in pair_set
                    else "arch_pair"
                )
                break

    punishment: Literal["pair_punishment", "self_punishment"] | None = None
    if day_branch == target_branch:
        if day_branch in BRANCH_SELF_PUNISHMENTS:
            punishment = "self_punishment"
    else:
        pair_set = {day_branch, target_branch}
        if any(pair_set <= set(group) for group in BRANCH_THREE_PUNISHMENTS):
            punishment = "pair_punishment"

    active: list[str] = []
    if clash:
        active.append("clash")
    if combine:
        active.append("combine")
    if trine is not None:
        active.append("trine")
    if harm:
        active.append("harm")
    if punishment is not None:
        active.append("punishment")
    if destruction:
        active.append("destruction")

    return {
        "target_role": target_role,
        "target_branch": target_branch,
        "day_branch": day_branch,
        "clash": clash,
        "combine": combine,
        "trine": trine,
        "trine_membership": trine_membership,
        "harm": harm,
        "punishment": punishment,
        "destruction": destruction,
        "active_relations": active,
    }


def _compute_branch_relations(
    day_branch: str,
    *,
    subject_year_branch: str | None,
    subject_day_branch: str | None,
) -> DayBranchRelations | None:
    if subject_year_branch is None and subject_day_branch is None:
        return None

    year_rel = (
        _pair_branch_relation(
            target_role="subject_year",
            target_branch=subject_year_branch,
            day_branch=day_branch,
        )
        if subject_year_branch is not None
        else None
    )
    day_rel = (
        _pair_branch_relation(
            target_role="subject_day",
            target_branch=subject_day_branch,
            day_branch=day_branch,
        )
        if subject_day_branch is not None
        else None
    )

    combined_trine: str | None = None
    combined_three_punishment: list[str] | None = None
    if subject_year_branch is not None and subject_day_branch is not None:
        triad = {day_branch, subject_year_branch, subject_day_branch}
        if len(triad) == 3:
            for group, bureau in BRANCH_TRIPLE_COMBINATIONS.items():
                if triad == set(group):
                    combined_trine = bureau
                    break
            for p_group in BRANCH_THREE_PUNISHMENTS:
                if len(p_group) == 3 and triad == set(p_group):
                    combined_three_punishment = list(p_group)
                    break

    summary_tags: list[str] = []
    if year_rel is not None:
        summary_tags.extend(
            f"subject_year:{rel}" for rel in year_rel["active_relations"]
        )
    if day_rel is not None:
        summary_tags.extend(f"subject_day:{rel}" for rel in day_rel["active_relations"])
    if combined_trine is not None:
        summary_tags.append("combined:complete_trine")
    if combined_three_punishment is not None:
        summary_tags.append("combined:three_punishment")

    return {
        "subject_year": year_rel,
        "subject_day": day_rel,
        "combined_trine": combined_trine,
        "combined_three_punishment": combined_three_punishment,
        "summary_tags": summary_tags,
    }


def _term_local_date(term: SolarTerm) -> date:
    if term.has_defined_local_clock:
        year, month, day = term.calendar.local_parts[:3]
        return date(year, month, day)
    return date.fromordinal(term.calendar.utc.ordinal)


def _intra_day_jie_transition(
    term: SolarTerm,
    day_branch: str,
) -> IntraDayJieTransition:
    after_branch = BAZI_MONTH_START_TERMS[term.name]
    before_branch = BAZI_MONTH_SEQUENCE[
        (BAZI_MONTH_SEQUENCE.index(after_branch) - 1) % 12
    ]
    civil_year = term.calendar.local_parts[0]
    if term.name == "立春":
        before_year, after_year = civil_year - 1, civil_year
    elif term.name == "小寒":
        before_year, after_year = civil_year - 1, civil_year - 1
    else:
        before_year, after_year = civil_year, civil_year

    before_month_stem, _ = BaZiCalendar.calculate_month_pillar_by_branch(
        before_year, before_branch
    )
    after_month_stem, _ = BaZiCalendar.calculate_month_pillar_by_branch(
        after_year, after_branch
    )
    moment_str = (
        term.calendar.isoformat()
        if term.has_defined_local_clock
        else term.calendar.utc.isoformat()
    )
    return {
        "jie_name": term.name,
        "moment": moment_str,
        "primary_reference_clock": "12:00:00",
        "before_month_pillar": _pillar_fact(before_month_stem, before_branch),
        "after_month_pillar": _pillar_fact(after_month_stem, after_branch),
        "before_jianchu_12": _compute_jianchu(day_branch, before_branch),
        "after_jianchu_12": _compute_jianchu(day_branch, after_branch),
        "before_huangdao_12": _compute_huangdao(day_branch, before_branch),
        "after_huangdao_12": _compute_huangdao(day_branch, after_branch),
    }


def _resolve_local_noon(civil_date: date, zone: tzinfo) -> datetime | None:
    start = datetime.combine(civil_date, datetime.min.time())
    noon = start.replace(hour=12)
    instants = local_clock_instants(noon, zone)
    if instants:
        return instants[0]
    support = local_interval_preimages(start, start + timedelta(days=1), zone)
    if not support:
        return None
    resolved = resolve_imaginary(noon.replace(tzinfo=zone))
    assert isinstance(resolved, datetime)
    if resolved.date() != civil_date:
        return ZonedCalendar(support[0][0], zone).require_datetime()
    return resolved


@dataclass(frozen=True)
class _ZejiFilters:
    norm_year_branch: str | None
    norm_day_branch: str | None
    norm_jianchu_filter: list[JianchuSlug] | None
    norm_exclude_jianchu: list[JianchuSlug] | None
    norm_exclude_clash: list[str] | None
    norm_day_pillars: list[str] | None
    norm_day_stems: list[str] | None
    norm_day_branches: list[str] | None
    norm_month_branches: list[str] | None
    norm_mansions_28: list[str] | None
    day_pillar_set: frozenset[str] | None
    day_stem_set: frozenset[str] | None
    day_branch_set: frozenset[str] | None
    month_branch_set: frozenset[str] | None
    mansion_28_set: frozenset[str] | None
    jianchu_filter_set: frozenset[JianchuSlug] | None
    exclude_jianchu_set: frozenset[JianchuSlug] | None
    exclude_clash_set: frozenset[str] | None
    only_solar_term_days: bool
    huangdao_only: bool
    lunar_month: int | None
    lunar_day: int | None


def _norm_opt_list(
    values: Sequence[str] | None,
    normalizer: Callable[..., _T],
    path: str,
) -> tuple[list[_T] | None, frozenset[_T] | None]:
    if not values:
        return None, None
    normed = [normalizer(item, path=path) for item in values]
    return normed, frozenset(normed)


def _parse_zeji_filters(
    *,
    subject_year_branch: str | None,
    subject_day_branch: str | None,
    jianchu_in: Sequence[str] | None,
    exclude_jianchu: Sequence[str] | None,
    exclude_clash_branches: Sequence[str] | None,
    only_solar_term_days: bool,
    huangdao_only: bool,
    day_pillar_in: Sequence[str] | None,
    day_stem_in: Sequence[str] | None,
    day_branch_in: Sequence[str] | None,
    month_branch_in: Sequence[str] | None,
    mansion_28_in: Sequence[str] | None,
    lunar_month: int | None,
    lunar_day: int | None,
) -> _ZejiFilters:
    if lunar_month is not None and not 1 <= lunar_month <= 12:
        raise ParameterError(
            f"lunar_month 须在 1–12 之间，收到 {lunar_month}",
            [{"path": "lunar_month", "code": "invalid_lunar_month"}],
        )
    if lunar_day is not None and not 1 <= lunar_day <= 30:
        raise ParameterError(
            f"lunar_day 须在 1–30 之间，收到 {lunar_day}",
            [{"path": "lunar_day", "code": "invalid_lunar_day"}],
        )
    norm_day_pillars, day_pillar_set = _norm_opt_list(
        day_pillar_in, normalize_ganzhi_zh, "day_pillar_in"
    )
    norm_day_stems, day_stem_set = _norm_opt_list(
        day_stem_in, normalize_stem_zh, "day_stem_in"
    )
    norm_day_branches, day_branch_set = _norm_opt_list(
        day_branch_in, normalize_branch_zh, "day_branch_in"
    )
    norm_month_branches, month_branch_set = _norm_opt_list(
        month_branch_in, normalize_branch_zh, "month_branch_in"
    )
    norm_mansions_28, mansion_28_set = _norm_opt_list(
        mansion_28_in, normalize_mansion_28_zh, "mansion_28_in"
    )
    norm_jianchu_filter, jianchu_filter_set = _norm_opt_list(
        jianchu_in, normalize_jianchu_slug, "jianchu_in"
    )
    norm_exclude_jianchu, exclude_jianchu_set = _norm_opt_list(
        exclude_jianchu, normalize_jianchu_slug, "exclude_jianchu"
    )
    if (
        jianchu_filter_set
        and exclude_jianchu_set
        and (jianchu_filter_set & exclude_jianchu_set)
    ):
        overlap = sorted(jianchu_filter_set & exclude_jianchu_set)
        raise ParameterError(
            f"jianchu_in 与 exclude_jianchu 存在交集: {overlap}",
            [{"path": "exclude_jianchu", "code": "conflicting_jianchu_filters"}],
        )
    norm_exclude_clash, exclude_clash_set = _norm_opt_list(
        exclude_clash_branches, normalize_branch_zh, "exclude_clash_branches"
    )
    return _ZejiFilters(
        norm_year_branch=(
            normalize_branch_zh(subject_year_branch, path="subject_year_branch")
            if subject_year_branch is not None
            else None
        ),
        norm_day_branch=(
            normalize_branch_zh(subject_day_branch, path="subject_day_branch")
            if subject_day_branch is not None
            else None
        ),
        norm_jianchu_filter=norm_jianchu_filter,
        norm_exclude_jianchu=norm_exclude_jianchu,
        norm_exclude_clash=norm_exclude_clash,
        norm_day_pillars=norm_day_pillars,
        norm_day_stems=norm_day_stems,
        norm_day_branches=norm_day_branches,
        norm_month_branches=norm_month_branches,
        norm_mansions_28=norm_mansions_28,
        day_pillar_set=day_pillar_set,
        day_stem_set=day_stem_set,
        day_branch_set=day_branch_set,
        month_branch_set=month_branch_set,
        mansion_28_set=mansion_28_set,
        jianchu_filter_set=jianchu_filter_set,
        exclude_jianchu_set=exclude_jianchu_set,
        exclude_clash_set=exclude_clash_set,
        only_solar_term_days=only_solar_term_days,
        huangdao_only=huangdao_only,
        lunar_month=lunar_month,
        lunar_day=lunar_day,
    )


def _make_term_on_date_lookup(timezone: str) -> Callable[[date], SolarTerm | None]:
    terms_by_year: dict[int, dict[date, SolarTerm]] = {}

    def _term_on_date(civil_date: date) -> SolarTerm | None:
        year = civil_date.year
        cached = terms_by_year.get(year)
        if cached is None:
            year_map: dict[date, SolarTerm] = {}
            for scan_year in (year - 1, year, year + 1):
                for term in get_solar_terms_for_year(scan_year, timezone):
                    term_date = _term_local_date(term)
                    if term_date.year == year and term_date not in year_map:
                        year_map[term_date] = term
            terms_by_year[year] = year_map
            cached = year_map
        return cached.get(civil_date)

    return _term_on_date


def _evaluate_zeji_day(
    cur: date,
    noon: datetime,
    *,
    timezone: str,
    filters: _ZejiFilters,
    term_on_date: Callable[[date], SolarTerm | None],
) -> AlmanacDayFact | None:
    day_gz = get_day_ganzhi(cur.year, cur.month, cur.day)
    day_stem, day_branch = day_gz[0], day_gz[1]
    if filters.day_pillar_set is not None and day_gz not in filters.day_pillar_set:
        return None
    if filters.day_stem_set is not None and day_stem not in filters.day_stem_set:
        return None
    if filters.day_branch_set is not None and day_branch not in filters.day_branch_set:
        return None

    clash_branch = BRANCH_CONFLICTS[day_branch]
    if (
        filters.exclude_clash_set is not None
        and clash_branch in filters.exclude_clash_set
    ):
        return None

    mansion_fact: LunarMansionFact | None = None
    if filters.mansion_28_set is not None:
        mansion_fact = compute_lunar_mansion_28(cur)
        if mansion_fact["mansion"] not in filters.mansion_28_set:
            return None

    lunar_raw: dict[str, object] | None = None
    if filters.lunar_month is not None or filters.lunar_day is not None:
        lunar_raw = dict(fast_lunar_dict(cur))
        if (
            filters.lunar_month is not None
            and int(str(lunar_raw["month"])) != filters.lunar_month
        ):
            return None
        if (
            filters.lunar_day is not None
            and int(str(lunar_raw["day"])) != filters.lunar_day
        ):
            return None

    day_term: SolarTerm | None = term_on_date(cur)
    if filters.only_solar_term_days and day_term is None:
        return None

    month_branch = str(get_bazi_month_context(noon, timezone)["branch"])
    if (
        filters.month_branch_set is not None
        and month_branch not in filters.month_branch_set
    ):
        return None

    jianchu = _compute_jianchu(day_branch, month_branch)
    if (
        filters.jianchu_filter_set is not None
        and jianchu["slug"] not in filters.jianchu_filter_set
    ):
        return None
    if (
        filters.exclude_jianchu_set is not None
        and jianchu["slug"] in filters.exclude_jianchu_set
    ):
        return None

    huangdao = _compute_huangdao(day_branch, month_branch)
    if filters.huangdao_only and not huangdao["is_huangdao"]:
        return None

    bazi_year = get_bazi_year(noon, timezone)
    year_stem, year_branch = BaZiCalendar.calculate_year_pillar(bazi_year)
    month_stem, _ = BaZiCalendar.calculate_month_pillar_by_branch(
        bazi_year, month_branch
    )

    if lunar_raw is None:
        lunar_raw = dict(fast_lunar_dict(cur))
    l_year = int(str(lunar_raw["year"]))
    l_month = int(str(lunar_raw["month"]))
    l_day = int(str(lunar_raw["day"]))
    l_leap = bool(lunar_raw["is_leap_month"])
    month_cn = f"{'闰' if l_leap else ''}{LUNAR_MONTH_NAMES[l_month]}"
    day_cn = LUNAR_DAY_NAMES[l_day]
    if mansion_fact is None:
        mansion_fact = compute_lunar_mansion_28(cur)

    star_res = daily_stars(noon, timezone)
    center_info = star_res["palaces"]["c"]["daily_star"]
    solar_term_payload: dict[str, object] | None = None
    jie_transition: IntraDayJieTransition | None = None
    if day_term is not None:
        solar_term_payload = {
            **day_term.as_dict(),
            "kind": "jie" if day_term.name in BAZI_MONTH_START_TERMS else "qi",
        }
        if day_term.name in BAZI_MONTH_START_TERMS:
            jie_transition = _intra_day_jie_transition(day_term, day_branch)

    return {
        "date": cur.isoformat(),
        "weekday_iso": cur.isoweekday(),
        "lunar_date": {
            "year": l_year,
            "month": l_month,
            "day": l_day,
            "is_leap_month": l_leap,
            "year_cn": _format_lunar_year(l_year),
            "month_cn": month_cn,
            "day_cn": day_cn,
            "display": f"{month_cn}{day_cn}",
        },
        "day_pillar": _pillar_fact(day_stem, day_branch),
        "month_pillar": _pillar_fact(month_stem, month_branch),
        "year_pillar": _pillar_fact(year_stem, year_branch),
        "clash_branch": clash_branch,
        "solar_term_event": solar_term_payload,
        "intra_day_jie_transition": jie_transition,
        "jianchu_12": jianchu,
        "huangdao_12": huangdao,
        "lunar_mansion_28": mansion_fact,
        "daily_flying_star": {
            "center_star_number": star_res["center_star_number"],
            "center_star_name": center_info["name"],
            "center_star_element": center_info["element"],
            "dun_half": star_res["segment"]["dun_half"],
            "anchor_term": star_res["segment"]["anchor_term"],
            "within_palace_flight": star_res["within_palace_flight"],
            "palace_stars": {
                direction: entry["daily_star_number"]
                for direction, entry in star_res["palaces"].items()
            },
        },
        "branch_relations": _compute_branch_relations(
            day_branch,
            subject_year_branch=filters.norm_year_branch,
            subject_day_branch=filters.norm_day_branch,
        ),
    }


def scan_almanac_window(
    *,
    start_date: str,
    end_date: str | None = None,
    timezone: str = "Asia/Shanghai",
    subject_year_branch: str | None = None,
    subject_day_branch: str | None = None,
    jianchu_in: Sequence[str] | None = None,
    exclude_jianchu: Sequence[str] | None = None,
    exclude_clash_branches: Sequence[str] | None = None,
    only_solar_term_days: bool = False,
    huangdao_only: bool = False,
    day_pillar_in: Sequence[str] | None = None,
    day_stem_in: Sequence[str] | None = None,
    day_branch_in: Sequence[str] | None = None,
    month_branch_in: Sequence[str] | None = None,
    mansion_28_in: Sequence[str] | None = None,
    lunar_month: int | None = None,
    lunar_day: int | None = None,
    max_days: int = DEFAULT_ALMANAC_MAX_DAYS,
) -> AlmanacWindowResult:
    """Scan deterministic daily Chinese almanac and Zeji facts over [start_date, end_date]."""
    try:
        zone = parse_timezone_name(timezone)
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

    if end_date is None:
        end = start + timedelta(days=DEFAULT_ALMANAC_SPAN_DAYS - 1)
    else:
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

    filters = _parse_zeji_filters(
        subject_year_branch=subject_year_branch,
        subject_day_branch=subject_day_branch,
        jianchu_in=jianchu_in,
        exclude_jianchu=exclude_jianchu,
        exclude_clash_branches=exclude_clash_branches,
        only_solar_term_days=only_solar_term_days,
        huangdao_only=huangdao_only,
        day_pillar_in=day_pillar_in,
        day_stem_in=day_stem_in,
        day_branch_in=day_branch_in,
        month_branch_in=month_branch_in,
        mansion_28_in=mansion_28_in,
        lunar_month=lunar_month,
        lunar_day=lunar_day,
    )

    has_reverse_filter = bool(filters.day_pillar_set) or (
        lunar_month is not None and lunar_day is not None
    )
    allowed_span_days = (
        MAX_ALMANAC_REVERSE_WINDOW_DAYS
        if has_reverse_filter
        else MAX_ALMANAC_WINDOW_DAYS
    )
    span_days = (end - start).days + 1
    if span_days > allowed_span_days:
        raise ParameterError(
            f"查询窗口跨度为 {span_days} 天，超过当前模式限制 {allowed_span_days} 天"
            "（指定 day_pillar_in 或同时指定 lunar_month+lunar_day 时可扫描最长 3660 天）",
            [{"path": "end_date", "code": "window_span_exceeded"}],
        )

    if start < LUNAR_SUPPORTED_SOLAR_START or end > LUNAR_SUPPORTED_SOLAR_END:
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

    if not 1 <= max_days <= MAX_ALMANAC_WINDOW_DAYS:
        raise ParameterError(
            f"max_days 须在 1–{MAX_ALMANAC_WINDOW_DAYS} 之间，收到 {max_days}",
            [{"path": "max_days", "code": "invalid_max_days"}],
        )

    term_on_date = _make_term_on_date_lookup(timezone)
    matched_days: list[AlmanacDayFact] = []
    skipped_dates: list[str] = []
    for offset in range(span_days):
        cur = start + timedelta(days=offset)
        noon = _resolve_local_noon(cur, zone)
        if noon is None:
            skipped_dates.append(cur.isoformat())
            continue
        fact = _evaluate_zeji_day(
            cur,
            noon,
            timezone=timezone,
            filters=filters,
            term_on_date=term_on_date,
        )
        if fact is not None:
            matched_days.append(fact)

    total_matched = len(matched_days)
    truncated = total_matched > max_days
    returned_days = matched_days[:max_days] if truncated else matched_days

    return {
        "analysis_type": "almanac_window",
        "status": "complete",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "timezone": timezone,
        "scanned_days_count": span_days - len(skipped_dates),
        "skipped_civil_dates": skipped_dates,
        "total_matched_count": total_matched,
        "returned_count": len(returned_days),
        "truncated": truncated,
        "days": returned_days,
        "filters_applied": {
            "subject_year_branch": filters.norm_year_branch,
            "subject_day_branch": filters.norm_day_branch,
            "jianchu_in": filters.norm_jianchu_filter,
            "exclude_jianchu": filters.norm_exclude_jianchu,
            "exclude_clash_branches": filters.norm_exclude_clash,
            "only_solar_term_days": only_solar_term_days,
            "huangdao_only": huangdao_only,
            "day_pillar_in": filters.norm_day_pillars,
            "day_stem_in": filters.norm_day_stems,
            "day_branch_in": filters.norm_day_branches,
            "month_branch_in": filters.norm_month_branches,
            "mansion_28_in": filters.norm_mansions_28,
            "lunar_month": lunar_month,
            "lunar_day": lunar_day,
            "max_days": max_days,
        },
        "provenance": {
            "method_id": ALMANAC_WINDOW_METHOD_ID,
            "primary_reference_clock": "12:00:00",
            "jianchu_rule": "day_branch_minus_jieqi_month_branch_mod_12",
            "huangdao_12_rule": "qinglong_start_by_jieqi_month_branch_group_mod_12",
            "mansion_28_rule": "continuous_28_day_cycle_anchored_1970_01_01_dou",
            "mansion_28_epoch": "1970-01-01=斗木獬(7)",
            "mansion_28_source": "《协纪辨方书》二十八宿值日轮值与七政对应（1970-01-01 星期四 斗木獬，2000-01-01 星期六 胃土雉，2024-01-01 星期一 毕月乌）",
            "daily_flying_star_rule": "zibai_nearest_jiazi_solstice_v1",
        },
    }
