"""Construct a Liu Ren board with compact audit evidence."""

from __future__ import annotations

from typing import Any, TypedDict

from fatebridge.core.almanac import localize_datetime
from fatebridge.core.batch_cache import batch_cached, metaphysics_seed_key
from fatebridge.core.metaphysics.common import (
    BRANCH_SLUG_TO_ZH,
    GUI_REN_SEQUENCE,
    MetaphysicsSeed,
    liuqin_against_day,
)
from fatebridge.core.metaphysics.liuren.stars import STEM_HOUSES as DAY_STEM_HOUSE
from fatebridge.core.metaphysics.liuren.stars import (
    branch_relations,
    build_auxiliary_stars,
    build_life_stages,
    cross_harmony,
    day_placement_patterns,
    emptiness_evidence,
    god_yin_spirits,
    seasonal_evidence,
)
from fatebridge.core.metaphysics.liuren.transmissions import (
    ShehaiMethod,
    classify_transmission_pattern,
    select_transmissions,
    transmission_progression,
    transmission_relations,
)
from fatebridge.core.metaphysics.ren_calendar import (
    LIUREN_MONTH_GENERAL_BY_TERM,
    MonthGeneralMode,
    compact_calendar_policy,
    compute_month_general,
    ruleset_metadata,
    symbolic_calendar_policy,
    xun_dun_stems,
)
from fatebridge.core.metaphysics.ren_diurnal import DiurnalMode, resolve_diurnal
from fatebridge.core.metaphysics.ren_gods import (
    DEFAULT_GUIREN_PROFILE,
    GuirenProfile,
    noble_start,
)
from fatebridge.utils.birth_input import canonical_gender
from fatebridge.utils.data import (
    BRANCH_COMBINATIONS,
    BRANCH_CONFLICTS,
    BRANCH_HARMS,
    EARTHLY_BRANCHES,
    ELEMENT_CONTROLS,
    ELEMENT_GENERATES,
    HEAVENLY_STEMS,
    branch_element_text,
    ganzhi_text,
    kongwang_for_ganzhi,
    rotate_sequence,
    stem_element_text,
    xun_head_for_ganzhi,
)

LIUREN_GUIREN_REVERSED_EARTH = frozenset("巳午未申酉戌")


def _liuren_month_general_on_hour(
    *, hour_branch: str, month_general_branch: str
) -> dict[str, str]:
    earth_order = rotate_sequence(EARTHLY_BRANCHES, hour_branch)
    sky_order = rotate_sequence(EARTHLY_BRANCHES, month_general_branch)
    return {
        earth_branch: sky_order[index] for index, earth_branch in enumerate(earth_order)
    }


class TwelveGodLayout(TypedDict):
    sky_by_earth: dict[str, str]
    god_by_sky: dict[str, str]
    noble_start_branch: str
    noble_earth_branch: str
    is_reverse: bool


def twelve_god_layout(
    *,
    hour_branch: str,
    month_general_branch: str,
    day_stem: str,
    is_diurnal: bool,
    guiren_profile: GuirenProfile = DEFAULT_GUIREN_PROFILE,
) -> TwelveGodLayout:
    if (
        hour_branch not in tuple(EARTHLY_BRANCHES)
        or month_general_branch not in tuple(EARTHLY_BRANCHES)
        or day_stem not in tuple(HEAVENLY_STEMS)
        or type(is_diurnal) is not bool
    ):
        raise ValueError("十二神将布置需要明确的时支、月将、日干与昼夜条件")
    start = noble_start(day_stem, is_diurnal, guiren_profile)
    sky = _liuren_month_general_on_hour(
        hour_branch=hour_branch, month_general_branch=month_general_branch
    )
    earth = next(branch for branch, upper in sky.items() if upper == start)
    reverse = earth in LIUREN_GUIREN_REVERSED_EARTH
    branches = rotate_sequence(EARTHLY_BRANCHES, start, reverse=reverse)
    return {
        "sky_by_earth": sky,
        "god_by_sky": dict(zip(branches, GUI_REN_SEQUENCE)),
        "noble_start_branch": start,
        "noble_earth_branch": earth,
        "is_reverse": reverse,
    }


def _branch_relation(
    left_branch: str, right_branch: str, *, same_label: str = "同支"
) -> str:
    if left_branch == right_branch:
        return same_label
    if BRANCH_COMBINATIONS.get(left_branch) == right_branch:
        return "六合"
    if BRANCH_CONFLICTS.get(left_branch) == right_branch:
        return "六冲"
    if BRANCH_HARMS.get(left_branch) == right_branch:
        return "六害"
    return "平"


def _liuren_judge_lesson(
    *, upper_branch: str, lower_branch: str, relation: str
) -> tuple[str, str]:
    with_lower = _branch_relation(upper_branch, lower_branch, same_label="伏吟")
    if with_lower == "伏吟":
        return "伏吟", "上神与下神同位，伏吟取象。"
    if with_lower == "六冲":
        return "返吟", "上神与下神相冲，取返吟往复之象。"
    if with_lower == "六害":
        return "六害", "上下见六害关系。"
    if relation == "官鬼":
        return "官鬼", "上神与日干为官鬼关系。"
    if with_lower == "六合":
        return "六合", "上下六合。"
    return "课内关系", "本课关系供取传参照。"


def _liuren_upper_lower_relation(upper_branch: str, lower_branch: str) -> str:
    upper_element = branch_element_text(upper_branch)
    lower_element = (
        stem_element_text(lower_branch)
        if lower_branch in HEAVENLY_STEMS
        else branch_element_text(lower_branch)
    )
    if upper_element == lower_element:
        return "比和"
    if ELEMENT_CONTROLS[upper_element] == lower_element:
        return "上克下"
    if ELEMENT_CONTROLS[lower_element] == upper_element:
        return "下贼上"
    if ELEMENT_GENERATES[upper_element] == lower_element:
        return "上生下"
    return "下生上"


def _build_four_lessons(
    day_stem: str,
    day_branch: str,
    day_element: str,
    sky_to_earth: dict[str, str],
    day_stages: dict[str, str],
) -> list[dict[str, Any]]:
    house = DAY_STEM_HOUSE[day_stem]
    l1_up = sky_to_earth[house]
    l3_up = sky_to_earth[day_branch]
    specs = (
        (house, l1_up, house),
        (l1_up, sky_to_earth[l1_up], house),
        (day_branch, l3_up, day_branch),
        (l3_up, sky_to_earth[l3_up], day_branch),
    )
    lessons: list[dict[str, Any]] = []
    for index, (lower_branch, upper_branch, anchor_branch) in enumerate(specs, start=1):
        relation = liuqin_against_day(day_element, branch_element_text(upper_branch))
        style_hint, style_basis = _liuren_judge_lesson(
            upper_branch=upper_branch, lower_branch=lower_branch, relation=relation
        )
        lower_label = day_stem if index == 1 else lower_branch
        lessons.append(
            {
                "index": index,
                "upper_branch": upper_branch,
                "upper_day_stem_life_stage": day_stages[upper_branch],
                "lower_branch": lower_branch,
                "anchor_branch": anchor_branch,
                "text": f"{upper_branch}加{lower_label}",
                "relation": relation,
                "upper_lower_relation": _liuren_upper_lower_relation(
                    upper_branch, lower_label
                ),
                "style_hint": style_hint,
                "style_basis": style_basis,
                "use_candidate": False,
            }
        )
    return lessons


def derive_selection(
    day_ganzhi: str,
    sky_to_earth: dict[str, str],
    *,
    shehai_method: ShehaiMethod = "depth_first",
    harm_include_terminal: bool = False,
) -> dict[str, Any]:
    """One domain derivation for the producer and output consistency checks."""
    day_stem, day_branch = day_ganzhi[0], day_ganzhi[1]
    day_element = stem_element_text(day_stem)
    day_stages = {
        BRANCH_SLUG_TO_ZH[k]: v
        for k, v in build_life_stages(day_stem, sky_to_earth)["stage_by_branch"].items()
    }
    four_lessons = _build_four_lessons(
        day_stem, day_branch, day_element, sky_to_earth, day_stages
    )

    (
        style,
        style_detail,
        transmission_method,
        transmission_branches,
        selected_lesson_index,
    ) = select_transmissions(
        day_stem,
        day_branch,
        sky_to_earth,
        four_lessons,
        shehai_method=shehai_method,
        harm_include_terminal=harm_include_terminal,
    )
    classification = classify_transmission_pattern(
        day_ganzhi=day_ganzhi,
        style=style,
        detail=style_detail,
        method=transmission_method,
        lessons=four_lessons,
        transmissions=transmission_branches,
        selected_lesson=selected_lesson_index,
    )
    style_detail = classification["detail"]
    transmission_method = classification["transmission_method"]
    initial_lesson = next(
        (lesson for lesson in four_lessons if lesson["index"] == selected_lesson_index),
        None,
    )
    if initial_lesson is not None:
        initial_lesson["use_candidate"] = True
    return {
        "four_lessons": four_lessons,
        "board_style": style,
        "board_style_detail": style_detail,
        "classification": classification,
        "transmission_method": transmission_method,
        "branches": transmission_branches,
        "selected_lesson_index": selected_lesson_index,
        "selected_lesson_relation": (
            initial_lesson.get("upper_lower_relation") if initial_lesson else None
        ),
    }


def _liuren_board_cache_key(
    seed: MetaphysicsSeed,
    gender: str = "unknown",
    month_general_override: str | None = None,
    is_diurnal_override: bool | None = None,
    guiren_profile: GuirenProfile = DEFAULT_GUIREN_PROFILE,
    *,
    shehai_method: ShehaiMethod = "depth_first",
    harm_include_terminal: bool = False,
    diurnal_mode: DiurnalMode = "clock",
    month_general_mode: MonthGeneralMode = "solar_term",
    latitude: float | None = None,
    longitude: float | None = None,
) -> tuple[object, ...]:
    return (
        metaphysics_seed_key(seed),
        gender,
        month_general_override,
        is_diurnal_override,
        guiren_profile,
        shehai_method,
        harm_include_terminal,
        diurnal_mode,
        month_general_mode,
        latitude,
        longitude,
    )


def _build_transmission_payload(
    method: str,
    branches: list[str],
    day_ganzhi: str,
    day_element: str,
    sky_to_earth: dict[str, str],
    guiren_map: dict[str, str],
    day_stages: dict[str, str],
) -> dict[str, Any]:
    payload: dict[str, Any] = {"method": method}
    dun = xun_dun_stems(day_ganzhi)
    earth_by_sky = {sky: earth for earth, sky in sky_to_earth.items()}
    for label, branch in zip(("initial", "middle", "final"), branches):
        earth = earth_by_sky[branch]
        payload[label] = {
            "branch": branch,
            "relation": liuqin_against_day(day_element, branch_element_text(branch)),
            "god": guiren_map[branch],
            "ganzhi": f"{dun[branch]}{branch}" if branch in dun else None,
            "dun_stem": dun.get(branch),
            "xun_kong": branch not in dun,
            "earth_branch": earth,
            "seated_kong": earth not in dun,
            "day_stem_life_stage": day_stages[branch],
            "seated_day_stem_life_stage": day_stages[earth],
        }
    return payload


def _build_board_patterns(
    guiren_reverse: bool,
    guiren_start: str,
    style: str,
    style_detail: str,
    method: str,
    branches: list[str],
    classification: dict[str, Any],
) -> list[dict[str, str]]:
    order_char = "逆" if guiren_reverse else "顺"
    patterns = [
        {
            "name": f"贵人{order_char}行格",
            "basis": f"贵人起{guiren_start}，{order_char}布神将。",
        },
        {"name": f"{style}课", "basis": f"依九宗门取{style}，发用为{branches[0]}。"},
    ]
    if style_detail != style:
        patterns.append(
            {
                "name": f"{style_detail}课",
                "basis": f"细课体{style_detail}，取传法为{method}。",
            }
        )
    joined = "".join(branches)
    patterns.extend(
        {"name": p, "basis": f"三传{joined}结构命中{p}"}
        for p in classification.get("named_patterns", [])
    )
    return patterns


def _liuren_diurnal_basis(
    diurnal: dict[str, Any], is_diurnal_override: bool | None
) -> str:
    if is_diurnal_override is not None:
        return "explicit_override"
    if diurnal["astronomical_boundary_computed"]:
        return "sunrise_sunset_ephemeris"
    return "卯至申昼、酉至寅夜的时支约定"


@batch_cached(
    "liuren.build_liuren_board",
    _liuren_board_cache_key,
    copy_result=True,
)
def build_liuren_board(
    seed: MetaphysicsSeed,
    gender: str = "unknown",
    month_general_override: str | None = None,
    is_diurnal_override: bool | None = None,
    guiren_profile: GuirenProfile = DEFAULT_GUIREN_PROFILE,
    *,
    shehai_method: ShehaiMethod = "depth_first",
    harm_include_terminal: bool = False,
    diurnal_mode: DiurnalMode = "clock",
    month_general_mode: MonthGeneralMode = "solar_term",
    latitude: float | None = None,
    longitude: float | None = None,
) -> dict[str, Any]:
    lunar = seed.calendar_context.get("lunar_calendar") or {}
    current_term_name = seed.calendar_context["current_solar_term"]["name"]
    month_branch = seed.pillars["month"][1]
    day_stem = seed.pillars["day"][0]
    hour_branch = seed.pillars["hour"][1]
    day_element = stem_element_text(day_stem)
    day_ganzhi = ganzhi_text(seed.pillars["day"])
    year_branch = seed.pillars["year"][1]

    diurnal = resolve_diurnal(
        hour_branch,
        is_diurnal_override,
        diurnal_mode=diurnal_mode,
        instant=localize_datetime(seed.input_datetime, seed.timezone),
        latitude=latitude,
        longitude=seed.longitude if longitude is None else longitude,
    )
    is_day = diurnal["is_diurnal"]
    general_info = compute_month_general(
        seed,
        month_general_mode=month_general_mode,
        month_general_override=month_general_override,
    )
    yuejiang_branch, yuejiang_name = general_info["branch"], general_info["name"]

    layout = twelve_god_layout(
        hour_branch=hour_branch,
        month_general_branch=yuejiang_branch,
        day_stem=day_stem,
        is_diurnal=is_day,
        guiren_profile=guiren_profile,
    )
    sky_to_earth = layout["sky_by_earth"]
    guiren_start = layout["noble_start_branch"]
    guiren_earth = layout["noble_earth_branch"]
    guiren_reverse = layout["is_reverse"]
    guiren_map = layout["god_by_sky"]
    life_stages = build_life_stages(day_stem, sky_to_earth)
    day_stages = {
        BRANCH_SLUG_TO_ZH[k]: v for k, v in life_stages["stage_by_branch"].items()
    }

    selection = derive_selection(
        day_ganzhi,
        sky_to_earth,
        shehai_method=shehai_method,
        harm_include_terminal=harm_include_terminal,
    )
    four_lessons = selection["four_lessons"]
    style = selection["board_style"]
    style_detail = selection["board_style_detail"]
    transmission_method = selection["transmission_method"]
    transmission_branches = selection["branches"]
    selected_lesson_index = selection["selected_lesson_index"]
    classification = selection["classification"]
    initial_lesson = next(
        (row for row in four_lessons if row["index"] == selected_lesson_index), None
    )
    transmission_payload = _build_transmission_payload(
        transmission_method,
        transmission_branches,
        day_ganzhi,
        day_element,
        sky_to_earth,
        guiren_map,
        day_stages,
    )
    patterns = _build_board_patterns(
        guiren_reverse,
        guiren_start,
        style,
        style_detail,
        transmission_method,
        transmission_branches,
        classification,
    )

    raw_policy = seed.calendar_context.get("ren_calendar_policy")
    board_policy = (
        dict(raw_policy) if raw_policy is not None else symbolic_calendar_policy()
    )
    if raw_policy is not None and general_info["basis"] != "中气换将":
        board_policy["month_general_boundary"] = general_info["basis"]

    return {
        "month_general": {"branch": yuejiang_branch, "name": yuejiang_name},
        "calendar_policy": board_policy,
        "board_style": style,
        "board_style_detail": style_detail,
        "classification": classification,
        "board_order": "天盘顺布",
        "guiren_order": "逆" if guiren_reverse else "顺",
        "guiren_start_branch": guiren_start,
        "guiren_earth_branch": guiren_earth,
        "ruleset": ruleset_metadata("liuren"),
        "kongwang": kongwang_for_ganzhi(day_ganzhi),
        "xun_head": xun_head_for_ganzhi(day_ganzhi),
        "month_building_element": branch_element_text(month_branch),
        "life_stages": life_stages,
        "auxiliary_stars": build_auxiliary_stars(
            day_ganzhi=day_ganzhi,
            month_branch=month_branch,
            sky_by_earth=sky_to_earth,
            god_by_sky=guiren_map,
            lessons=four_lessons,
            transmissions=transmission_branches,
        ),
        "guiren_system": (
            "探原·协纪辨方昼夜贵人"
            if guiren_profile == "tanyuan_xieji_v1"
            else "六壬通行昼夜贵人表"
        ),
        "four_lessons": four_lessons,
        "three_transmissions": transmission_payload,
        "transmission_relations": transmission_relations(
            day_ganzhi=day_ganzhi,
            lessons=four_lessons,
            transmissions=transmission_payload,
            month_branch=month_branch,
        ),
        "transmission_progression": transmission_progression(
            day_ganzhi, transmission_branches
        ),
        "seasonal_evidence": seasonal_evidence(
            day_ganzhi=day_ganzhi,
            month_branch=month_branch,
            sky_by_earth=sky_to_earth,
            god_by_sky=guiren_map,
        ),
        "god_yin": god_yin_spirits(
            day_ganzhi=day_ganzhi,
            month_branch=month_branch,
            is_diurnal=is_day,
            guiren_profile=guiren_profile,
            sky_by_earth=sky_to_earth,
            god_by_sky=guiren_map,
            lesson_uppers=[row["upper_branch"] for row in four_lessons],
            transmission_branches=transmission_branches,
        ),
        "emptiness_evidence": emptiness_evidence(
            day_ganzhi=day_ganzhi,
            year_branch=year_branch,
            month_branch=month_branch,
            month_general_branch=yuejiang_branch,
            hour_branch=hour_branch,
            sky_by_earth=sky_to_earth,
        ),
        "branch_relations": branch_relations(
            day_ganzhi=day_ganzhi,
            year_branch=year_branch,
            month_branch=month_branch,
            hour_branch=hour_branch,
            month_general_branch=yuejiang_branch,
            sky_by_earth=sky_to_earth,
            lessons=four_lessons,
            transmissions=transmission_branches,
        ),
        "day_placement_patterns": day_placement_patterns(day_ganzhi, sky_to_earth),
        "cross_harmony": cross_harmony(day_ganzhi, sky_to_earth),
        "patterns": patterns,
        "twelve_board": [
            {
                "earth_branch": branch,
                "sky_branch": sky_to_earth[branch],
                "god": guiren_map[sky_to_earth[branch]],
            }
            for branch in EARTHLY_BRANCHES
        ],
        "meta": {
            "guiren_profile": guiren_profile,
            "current_term": current_term_name,
            "month_general_basis": general_info["basis"],
            "month_general_mode": month_general_mode,
            "lunar_display": lunar.get("display"),
            "questioner_gender": canonical_gender(gender),
            "is_diurnal": is_day,
            "diurnal_mode": diurnal_mode,
            "diurnal_evidence": diurnal,
            "shehai_method": shehai_method,
            "harm_include_terminal": harm_include_terminal,
            "selected_lesson_index": (
                initial_lesson["index"] if initial_lesson else None
            ),
            "selected_lesson_relation": (
                initial_lesson.get("upper_lower_relation") if initial_lesson else None
            ),
            "guiren_earth_branch": guiren_earth,
            "guiren_start_branch": guiren_start,
            "diurnal_basis": _liuren_diurnal_basis(diurnal, is_diurnal_override),
        },
    }


__all__ = [
    "DAY_STEM_HOUSE",
    "LIUREN_GUIREN_REVERSED_EARTH",
    "LIUREN_MONTH_GENERAL_BY_TERM",
    "TwelveGodLayout",
    "_liuren_month_general_on_hour",
    "_liuren_upper_lower_relation",
    "build_liuren_board",
    "compact_calendar_policy",
    "compute_month_general",
    "derive_selection",
    "twelve_god_layout",
]
