"""Deterministic Chinese Zodiac (十二生肖) with dual boundary handling (立春 vs 农历正月初一)."""

from __future__ import annotations

from datetime import date, datetime

from fatebridge.core.almanac import (
    DEFAULT_TIMEZONE,
    get_lunar_context,
    get_solar_term,
)
from fatebridge.utils.civil_clock import resolve_civil_clock
from fatebridge.utils.data import (
    BRANCH_COMBINATIONS,
    BRANCH_CONFLICTS,
    BRANCH_ELEMENTS,
    BRANCH_HARMS,
    BRANCH_SELF_PUNISHMENTS,
    BRANCH_THREE_PUNISHMENTS,
    BRANCH_TRIPLE_COMBINATIONS,
    EARTHLY_BRANCHES,
    year_ganzhi,
)

# 地支六破 (standard twelve-branch destruction pairs)
_BRANCH_DESTRUCTION_PAIRS: tuple[tuple[str, str], ...] = (
    ("子", "酉"),
    ("丑", "辰"),
    ("寅", "亥"),
    ("卯", "午"),
    ("巳", "申"),
    ("未", "戌"),
)
_BRANCH_DESTRUCTIONS: dict[str, str] = {
    left: right
    for a, b in _BRANCH_DESTRUCTION_PAIRS
    for left, right in ((a, b), (b, a))
}

_ZODIAC_META: dict[str, tuple[str, str, int, str]] = {
    "子": ("鼠", "rat", 1, "yang"),
    "丑": ("牛", "ox", 2, "yin"),
    "寅": ("虎", "tiger", 3, "yang"),
    "卯": ("兔", "rabbit", 4, "yin"),
    "辰": ("龙", "dragon", 5, "yang"),
    "巳": ("蛇", "snake", 6, "yin"),
    "午": ("马", "horse", 7, "yang"),
    "未": ("羊", "goat", 8, "yin"),
    "申": ("猴", "monkey", 9, "yang"),
    "酉": ("鸡", "rooster", 10, "yin"),
    "戌": ("狗", "dog", 11, "yang"),
    "亥": ("猪", "pig", 12, "yin"),
}

_TRINE_BY_BRANCH: dict[str, tuple[str, str]] = {}
for _group_str, _elem_label in BRANCH_TRIPLE_COMBINATIONS.items():
    for _ch in _group_str:
        _TRINE_BY_BRANCH[_ch] = (_group_str, _elem_label)

_PUNISHMENT_GROUP_BY_BRANCH: dict[str, tuple[str, ...]] = {}
for _pg in BRANCH_THREE_PUNISHMENTS:
    for _ch in _pg:
        _PUNISHMENT_GROUP_BY_BRANCH[_ch] = _pg


def _zodiac_profile_for_year(year: int) -> dict[str, object]:
    stem, branch = year_ganzhi(year)
    zodiac_zh, zodiac_en, index, _yin_yang = _ZODIAC_META[branch]
    trine_chars, trine_label = _TRINE_BY_BRANCH[branch]
    punish_partners: list[str] = []
    if branch in BRANCH_SELF_PUNISHMENTS:
        punish_partners.append(branch)
    for member in _PUNISHMENT_GROUP_BY_BRANCH.get(branch, ()):
        if member != branch and member not in punish_partners:
            punish_partners.append(member)
    elem, polarity = BRANCH_ELEMENTS[branch]
    return {
        "year": year,
        "year_ganzhi": f"{stem}{branch}",
        "stem": stem,
        "branch": branch,
        "zodiac_zh": zodiac_zh,
        "zodiac_en": zodiac_en,
        "index": index,
        "element": elem.value,
        "yin_yang": "yang" if polarity.value == "阳" else "yin",
        "trine_group": list(trine_chars),
        "trine_zodiacs": [_ZODIAC_META[b][0] for b in trine_chars],
        "trine_element": trine_label,
        "six_harmony_branch": BRANCH_COMBINATIONS[branch],
        "six_harmony_zodiac": _ZODIAC_META[BRANCH_COMBINATIONS[branch]][0],
        "six_clash_branch": BRANCH_CONFLICTS[branch],
        "six_clash_zodiac": _ZODIAC_META[BRANCH_CONFLICTS[branch]][0],
        "six_harm_branch": BRANCH_HARMS[branch],
        "six_harm_zodiac": _ZODIAC_META[BRANCH_HARMS[branch]][0],
        "six_destruction_branch": _BRANCH_DESTRUCTIONS[branch],
        "six_destruction_zodiac": _ZODIAC_META[_BRANCH_DESTRUCTIONS[branch]][0],
        "punishment_branches": punish_partners,
    }


def _punishment_kind(branch_a: str, branch_b: str) -> str | None:
    if branch_a == branch_b:
        return "self_punishment" if branch_a in BRANCH_SELF_PUNISHMENTS else None
    for group in BRANCH_THREE_PUNISHMENTS:
        if branch_a in group and branch_b in group:
            return "group_punishment"
    return None


def describe_branch_pair_relations(branch_a: str, branch_b: str) -> dict[str, object]:
    """Compute strictly structural twelve-branch relations between two zodiac branches."""
    if branch_a not in EARTHLY_BRANCHES or branch_b not in EARTHLY_BRANCHES:
        raise ValueError(f"Invalid earthly branch pair: {branch_a!r}, {branch_b!r}")
    same = branch_a == branch_b
    six_harmony = BRANCH_COMBINATIONS[branch_a] == branch_b
    trine_a, trine_label = _TRINE_BY_BRANCH[branch_a]
    three_harmony = (not same) and (branch_b in trine_a)
    six_clash = BRANCH_CONFLICTS[branch_a] == branch_b
    six_harm = BRANCH_HARMS[branch_a] == branch_b
    six_destruction = _BRANCH_DESTRUCTIONS[branch_a] == branch_b
    punishment = _punishment_kind(branch_a, branch_b)

    active: list[str] = []
    if same:
        active.append("same_branch")
    if six_harmony:
        active.append("six_harmony")
    if three_harmony:
        active.append("three_harmony")
    if six_clash:
        active.append("six_clash")
    if six_harm:
        active.append("six_harm")
    if six_destruction:
        active.append("six_destruction")
    if punishment is not None:
        active.append(punishment)

    return {
        "branch_a": branch_a,
        "zodiac_a": _ZODIAC_META[branch_a][0],
        "branch_b": branch_b,
        "zodiac_b": _ZODIAC_META[branch_b][0],
        "same_branch": same,
        "six_harmony": six_harmony,
        "three_harmony": three_harmony,
        "trine_element": trine_label if three_harmony else None,
        "six_clash": six_clash,
        "six_harm": six_harm,
        "six_destruction": six_destruction,
        "punishment": punishment,
        "active_relations": active,
    }


def _tai_sui_tags(subject_branch: str, target_branch: str) -> dict[str, object]:
    rel = describe_branch_pair_relations(subject_branch, target_branch)
    tags: list[str] = []
    if rel["same_branch"]:
        tags.append("zhi_tai_sui")
    if rel["six_clash"]:
        tags.append("chong_tai_sui")
    if rel["punishment"] is not None:
        tags.append("xing_tai_sui")
    if rel["six_harm"]:
        tags.append("hai_tai_sui")
    if rel["six_destruction"]:
        tags.append("po_tai_sui")
    if rel["six_harmony"]:
        tags.append("he_tai_sui")
    if rel["three_harmony"]:
        tags.append("san_he_tai_sui")
    return {
        "subject_branch": subject_branch,
        "subject_zodiac": _ZODIAC_META[subject_branch][0],
        "target_branch": target_branch,
        "target_zodiac": _ZODIAC_META[target_branch][0],
        "tai_sui_tags": tags,
        "has_conflict_with_tai_sui": any(
            t
            in {
                "zhi_tai_sui",
                "chong_tai_sui",
                "xing_tai_sui",
                "hai_tai_sui",
                "po_tai_sui",
            }
            for t in tags
        ),
        "relations": rel,
    }


def _resolve_single_subject(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int | None,
    birth_minute: int,
    birth_second: int = 0,
    birth_time_unknown: bool,
    birth_timezone: str,
    birth_utc_offset: str | None,
    field_prefix: str = "",
    lunar_date_explicit: bool = False,
) -> dict[str, object]:
    tz_name = birth_timezone or DEFAULT_TIMEZONE
    target_date = date(birth_year, birth_month, birth_day)
    lichun_term = get_solar_term(birth_year, "立春", tz_name)
    lichun_local = lichun_term.moment
    lichun_date = lichun_local.date()
    lichun_iso = lichun_local.replace(microsecond=0).isoformat()

    effective_time_unknown = birth_time_unknown or (birth_hour is None)
    lichun_sensitive = False
    lichun_profile: dict[str, object] | None = None
    lichun_candidates: list[dict[str, object]] | None = None
    if effective_time_unknown and target_date == lichun_date:
        lichun_sensitive = True
        lichun_candidates = [
            _zodiac_profile_for_year(birth_year - 1),
            _zodiac_profile_for_year(birth_year),
        ]
    else:
        if birth_hour is not None:
            wall = datetime(
                birth_year,
                birth_month,
                birth_day,
                birth_hour,
                birth_minute,
                birth_second,
            )
            civil_dt = resolve_civil_clock(
                wall,
                tz_name,
                birth_utc_offset,
                timezone_field=f"{field_prefix}birth_timezone",
                offset_field=f"{field_prefix}birth_utc_offset",
            )
            bazi_year = birth_year - 1 if civil_dt < lichun_local else birth_year
        else:
            bazi_year = birth_year - 1 if target_date < lichun_date else birth_year
        lichun_profile = _zodiac_profile_for_year(bazi_year)

    from datetime import timedelta
    from datetime import timezone as _tz

    from fatebridge.utils.civil_clock import local_interval_preimages
    from fatebridge.utils.timezones import CN_UTC8_LUNAR_ZONES, parse_timezone_name

    utc8 = _tz(timedelta(hours=8))
    tz_obj = parse_timezone_name(tz_name)
    is_cn_utc8 = (
        tz_name in CN_UTC8_LUNAR_ZONES
        or getattr(tz_obj, "key", None) in CN_UTC8_LUNAR_ZONES
    )
    lunar_profile: dict[str, object] | None = None
    lunar_display: str | None = None
    lunar_sensitive = False
    if effective_time_unknown or birth_hour is None:
        if is_cn_utc8 or lunar_date_explicit:
            utc8_dates = [target_date]
        else:
            day_start = datetime(birth_year, birth_month, birth_day, 0, 0, 0)
            preimages = local_interval_preimages(
                day_start, day_start + timedelta(days=1), tz_obj
            )
            utc8_dates = []
            if preimages:
                s_dt = preimages[0][0].as_datetime()
                e_dt = preimages[-1][1].as_datetime()
                if s_dt is not None and e_dt is not None:
                    d_start = s_dt.astimezone(utc8).date()
                    d_end = (e_dt - timedelta(microseconds=1)).astimezone(utc8).date()
                    utc8_dates = [d_start] if d_start == d_end else [d_start, d_end]
            if not utc8_dates:
                utc8_dates = [target_date]
        ctxs = []
        for ud in utc8_dates:
            u_dt = datetime(ud.year, ud.month, ud.day, 12, 0, 0, tzinfo=utc8)
            ctxs.append(
                get_lunar_context(
                    u_dt,
                    timezone_name="+08:00",
                    civil_datetime=u_dt,
                    hour_unknown=True,
                )
            )
        lunar_years = {
            c.get("year")
            for c in ctxs
            if isinstance(c, dict) and isinstance(c.get("year"), int)
        }
        if len(lunar_years) > 1:
            lunar_sensitive = True
            raw_disp = ctxs[0].get("display") if isinstance(ctxs[0], dict) else None
            lunar_display = str(raw_disp) if raw_disp is not None else None
        elif ctxs:
            display_ctx = next(
                (
                    c
                    for ud, c in zip(utc8_dates, ctxs)
                    if ud == target_date and isinstance(c, dict)
                ),
                ctxs[0],
            )
            if isinstance(display_ctx, dict):
                raw_ly = display_ctx.get("year")
                if isinstance(raw_ly, int):
                    lunar_profile = _zodiac_profile_for_year(raw_ly)
                raw_disp = display_ctx.get("display")
                lunar_display = str(raw_disp) if raw_disp is not None else None
    else:
        lunar_probe_wall = datetime(
            birth_year, birth_month, birth_day, birth_hour, birth_minute, birth_second
        )
        lunar_civil = resolve_civil_clock(
            lunar_probe_wall,
            tz_name,
            birth_utc_offset,
            timezone_field=f"{field_prefix}birth_timezone",
            offset_field=f"{field_prefix}birth_utc_offset",
        )
        if is_cn_utc8:
            lunar_ctx = get_lunar_context(
                lunar_civil,
                timezone_name=tz_name,
                civil_datetime=lunar_civil,
                hour_unknown=False,
            )
        else:
            utc8_civil = lunar_civil.astimezone(utc8)
            lunar_ctx = get_lunar_context(
                utc8_civil,
                timezone_name="+08:00",
                civil_datetime=utc8_civil,
                hour_unknown=False,
            )
        if lunar_ctx is not None:
            raw_ly = lunar_ctx.get("year")
            if isinstance(raw_ly, int):
                lunar_profile = _zodiac_profile_for_year(raw_ly)
            raw_disp = lunar_ctx.get("display")
            lunar_display = str(raw_disp) if raw_disp is not None else None

    boundary_conflict = False
    if lichun_profile is not None and lunar_profile is not None:
        boundary_conflict = lichun_profile["branch"] != lunar_profile["branch"]

    conflicts: list[dict[str, object]] = []
    if boundary_conflict and lichun_profile is not None and lunar_profile is not None:
        conflicts.append(
            {
                "kind": "lichun_vs_lunar_new_year",
                "lichun_zodiac": lichun_profile["zodiac_zh"],
                "lichun_branch": lichun_profile["branch"],
                "lunar_new_year_zodiac": lunar_profile["zodiac_zh"],
                "lunar_new_year_branch": lunar_profile["branch"],
                "lichun_datetime": lichun_iso,
                "lunar_display": lunar_display,
            }
        )
    if lichun_sensitive:
        conflicts.append(
            {
                "kind": "lichun_day_birth_time_unknown",
                "lichun_datetime": lichun_iso,
                "lunar_display": lunar_display,
                "candidate_branches": [
                    str(c["branch"]) for c in (lichun_candidates or [])
                ],
            }
        )

    is_complete = (
        (lichun_profile is not None)
        and (lunar_profile is not None)
        and not lunar_sensitive
    )
    return {
        "birth_date": target_date.isoformat(),
        "birth_timezone": tz_name,
        "birth_time_unknown": birth_time_unknown or (birth_hour is None),
        "lichun_datetime": lichun_iso,
        "lunar_display": lunar_display,
        "lichun": lichun_profile,
        "lunar_new_year": lunar_profile,
        "lichun_boundary_time_sensitive": lichun_sensitive,
        "lichun_candidates": lichun_candidates,
        "boundary_conflict": boundary_conflict,
        "conflicts": conflicts,
        "is_complete": is_complete,
    }


def resolve_chinese_zodiac(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int | None = None,
    birth_minute: int = 0,
    birth_second: int = 0,
    birth_time_unknown: bool = False,
    birth_timezone: str = DEFAULT_TIMEZONE,
    birth_utc_offset: str | None = None,
    birth_lunar_explicit: bool = False,
    analysis_year: int | None = None,
    person2_birth_year: int | None = None,
    person2_birth_month: int | None = None,
    person2_birth_day: int | None = None,
    person2_birth_hour: int | None = None,
    person2_birth_minute: int = 0,
    person2_birth_second: int = 0,
    person2_birth_time_unknown: bool = False,
    person2_birth_timezone: str | None = None,
    person2_birth_utc_offset: str | None = None,
    person2_birth_lunar_explicit: bool = False,
) -> dict[str, object]:
    """Resolve Chinese zodiac under both 立春 and 农历正月初一 conventions honestly."""
    p1 = _resolve_single_subject(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_time_unknown=birth_time_unknown,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        lunar_date_explicit=birth_lunar_explicit,
    )
    raw_conflicts = p1["conflicts"]
    all_conflicts: list[dict[str, object]] = (
        list(raw_conflicts) if isinstance(raw_conflicts, list) else []
    )
    status = "complete" if p1["is_complete"] else "partial"
    coverage: dict[str, object] = {
        "birth_time_unknown": bool(p1["birth_time_unknown"]),
        "lichun_resolved": p1["lichun"] is not None,
        "lunar_new_year_resolved": p1["lunar_new_year"] is not None,
        "lichun_boundary_time_sensitive": bool(p1["lichun_boundary_time_sensitive"]),
    }

    result: dict[str, object] = {
        "analysis_type": "chinese_zodiac",
        "status": status,
        "birth_date": p1["birth_date"],
        "birth_timezone": p1["birth_timezone"],
        "lichun_datetime": p1["lichun_datetime"],
        "lunar_display": p1["lunar_display"],
        "lichun": p1["lichun"],
        "lunar_new_year": p1["lunar_new_year"],
        "lichun_candidates": p1["lichun_candidates"],
        "boundary_conflict": p1["boundary_conflict"],
        "conflicts": all_conflicts,
        "coverage": coverage,
    }

    if analysis_year is not None:
        target_profile = _zodiac_profile_for_year(analysis_year)
        target_branch = str(target_profile["branch"])
        by_conv: dict[str, object] = {}
        p1_lichun = p1["lichun"]
        p1_lunar = p1["lunar_new_year"]
        if isinstance(p1_lichun, dict):
            by_conv["lichun"] = _tai_sui_tags(str(p1_lichun["branch"]), target_branch)
        if isinstance(p1_lunar, dict):
            by_conv["lunar_new_year"] = _tai_sui_tags(
                str(p1_lunar["branch"]), target_branch
            )
        result["annual_tai_sui"] = {
            "analysis_year": analysis_year,
            "target_year_ganzhi": target_profile["year_ganzhi"],
            "target_branch": target_branch,
            "target_zodiac": target_profile["zodiac_zh"],
            "by_convention": by_conv,
        }

    if (
        person2_birth_year is not None
        and person2_birth_month is not None
        and person2_birth_day is not None
    ):
        p2 = _resolve_single_subject(
            birth_year=person2_birth_year,
            birth_month=person2_birth_month,
            birth_day=person2_birth_day,
            birth_hour=person2_birth_hour,
            birth_minute=person2_birth_minute,
            birth_second=person2_birth_second,
            birth_time_unknown=person2_birth_time_unknown,
            birth_timezone=person2_birth_timezone or birth_timezone,
            birth_utc_offset=person2_birth_utc_offset,
            field_prefix="person2_",
            lunar_date_explicit=person2_birth_lunar_explicit,
        )
        if not p2["is_complete"]:
            result["status"] = "partial"
        coverage["person2_lichun_resolved"] = p2["lichun"] is not None
        coverage["person2_lunar_new_year_resolved"] = p2["lunar_new_year"] is not None
        coverage["person2_lichun_boundary_time_sensitive"] = bool(
            p2["lichun_boundary_time_sensitive"]
        )
        rel_by_conv: dict[str, object] = {}
        p1_l = p1["lichun"]
        p2_l = p2["lichun"]
        if isinstance(p1_l, dict) and isinstance(p2_l, dict):
            rel_by_conv["lichun"] = describe_branch_pair_relations(
                str(p1_l["branch"]), str(p2_l["branch"])
            )
        p1_n = p1["lunar_new_year"]
        p2_n = p2["lunar_new_year"]
        if isinstance(p1_n, dict) and isinstance(p2_n, dict):
            rel_by_conv["lunar_new_year"] = describe_branch_pair_relations(
                str(p1_n["branch"]), str(p2_n["branch"])
            )
        result["compatibility"] = {
            "person2_birth_date": p2["birth_date"],
            "person2_lichun": p2["lichun"],
            "person2_lunar_new_year": p2["lunar_new_year"],
            "person2_lichun_candidates": p2["lichun_candidates"],
            "person2_boundary_conflict": p2["boundary_conflict"],
            "relations_by_convention": rel_by_conv,
        }

    return result
