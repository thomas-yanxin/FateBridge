"""Provide shared stem, branch, element and Ten God rules."""

import json
from collections.abc import Iterable, Mapping, Sequence
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import TypeVar

from pydantic_core import PydanticCustomError

_PACKAGE_DATA_ROOT = Path(__file__).resolve().parents[1] / "data"


@lru_cache(maxsize=None)
def load_package_json(*parts: str) -> object:
    """Load and cache a JSON resource packaged under `fatebridge/data`."""
    return json.loads(_PACKAGE_DATA_ROOT.joinpath(*parts).read_text(encoding="utf-8"))


HEAVENLY_STEMS = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]

EARTHLY_BRANCHES = [
    "子",
    "丑",
    "寅",
    "卯",
    "辰",
    "巳",
    "午",
    "未",
    "申",
    "酉",
    "戌",
    "亥",
]

ZIWEI_BRANCH_SEQUENCE = [
    "寅",
    "卯",
    "辰",
    "巳",
    "午",
    "未",
    "申",
    "酉",
    "戌",
    "亥",
    "子",
    "丑",
]


class Element(Enum):
    WOOD = "木"
    FIRE = "火"
    EARTH = "土"
    METAL = "金"
    WATER = "水"


class Polarity(Enum):
    YANG = "阳"
    YIN = "阴"


STEM_ELEMENTS = {
    "甲": (Element.WOOD, Polarity.YANG),
    "乙": (Element.WOOD, Polarity.YIN),
    "丙": (Element.FIRE, Polarity.YANG),
    "丁": (Element.FIRE, Polarity.YIN),
    "戊": (Element.EARTH, Polarity.YANG),
    "己": (Element.EARTH, Polarity.YIN),
    "庚": (Element.METAL, Polarity.YANG),
    "辛": (Element.METAL, Polarity.YIN),
    "壬": (Element.WATER, Polarity.YANG),
    "癸": (Element.WATER, Polarity.YIN),
}

BRANCH_ELEMENTS = {
    "子": (Element.WATER, Polarity.YANG),
    "丑": (Element.EARTH, Polarity.YIN),
    "寅": (Element.WOOD, Polarity.YANG),
    "卯": (Element.WOOD, Polarity.YIN),
    "辰": (Element.EARTH, Polarity.YANG),
    "巳": (Element.FIRE, Polarity.YIN),
    "午": (Element.FIRE, Polarity.YANG),
    "未": (Element.EARTH, Polarity.YIN),
    "申": (Element.METAL, Polarity.YANG),
    "酉": (Element.METAL, Polarity.YIN),
    "戌": (Element.EARTH, Polarity.YANG),
    "亥": (Element.WATER, Polarity.YIN),
}

GENERATION_CYCLE = {
    Element.WOOD: Element.FIRE,
    Element.FIRE: Element.EARTH,
    Element.EARTH: Element.METAL,
    Element.METAL: Element.WATER,
    Element.WATER: Element.WOOD,
}

DESTRUCTION_CYCLE = {
    Element.WOOD: Element.EARTH,
    Element.FIRE: Element.METAL,
    Element.EARTH: Element.WATER,
    Element.METAL: Element.WOOD,
    Element.WATER: Element.FIRE,
}

BRANCH_HIDDEN_STEMS = {
    "子": ["癸"],
    "丑": ["己", "癸", "辛"],
    "寅": ["甲", "丙", "戊"],
    "卯": ["乙"],
    "辰": ["戊", "乙", "癸"],
    "巳": ["丙", "庚", "戊"],
    "午": ["丁", "己"],
    "未": ["己", "丁", "乙"],
    "申": ["庚", "壬", "戊"],
    "酉": ["辛"],
    "戌": ["戊", "辛", "丁"],
    "亥": ["壬", "甲"],
}


_T = TypeVar("_T")


def dedupe_preserving_order(items: list[_T] | None) -> list[_T] | None:
    """Deduplicate list items while preserving first-seen order."""
    if items is None:
        return None
    return list(dict.fromkeys(items))


def parse_psychometric_item_id(
    key: object,
    *,
    max_items: int | None = None,
) -> int | None:
    """Parse a positive canonical integer item key, optionally bounded by max_items."""
    if isinstance(key, bool):
        return None
    if isinstance(key, int):
        item_id = key
    elif (
        isinstance(key, str)
        and key.isascii()
        and key.isdigit()
        and str(int(key)) == key
    ):
        item_id = int(key)
    else:
        return None
    if item_id < 1 or (max_items is not None and item_id > max_items):
        return None
    return item_id


def normalize_psychometric_response_keys(
    value: object,
    *,
    max_items: int | None = None,
    int_keys: bool = False,
) -> object:
    """Validate and normalize Likert response dict keys into str or int item IDs."""
    if value is None or not isinstance(value, dict):
        return value
    normalized: dict[str | int, object] = {}
    for raw_key, raw_score in value.items():
        item_id = parse_psychometric_item_id(raw_key, max_items=max_items)
        if item_id is None:
            if max_items is not None:
                raise PydanticCustomError(
                    "invalid_item_id",
                    "题号必须为 '1' 到 '{max_items}' 的规范整数：{item_key}",
                    {"item_key": str(raw_key), "max_items": max_items},
                )
            msg = (
                "题号必须为正整数：{item_key}"
                if isinstance(raw_key, bool)
                else "题号必须为规范正整数：{item_key}"
            )
            raise PydanticCustomError(
                "invalid_item_id",
                msg,
                {"item_key": str(raw_key)},
            )
        canonical_key: str | int = item_id if int_keys else str(item_id)
        if canonical_key in normalized:
            raise PydanticCustomError(
                "duplicate_item_id",
                "存在重复题号：{item_id}",
                {"item_id": item_id},
            )
        normalized[canonical_key] = raw_score
    return normalized


def psychometric_answer_map(
    responses: Mapping[str, int | None] | None,
    ratings: Sequence[int | None] | None,
) -> dict[int, int]:
    """Convert validated responses mapping or 1-indexed ratings sequence into {item_id: score}."""
    if responses is not None:
        return {
            int(key): score for key, score in responses.items() if score is not None
        }
    if ratings is not None:
        return {
            index + 1: score for index, score in enumerate(ratings) if score is not None
        }
    return {}


class TenGod(Enum):
    COMPARE = "比肩"
    ROB_WEALTH = "劫财"
    FOOD_GOD = "食神"
    HURT_OFFICER = "伤官"
    POSITIVE_WEALTH = "正财"
    PARTIAL_WEALTH = "偏财"
    POSITIVE_OFFICER = "正官"
    SEVEN_KILLER = "七杀"
    POSITIVE_SEAL = "正印"
    PARTIAL_SEAL = "偏印"


def get_ten_god(day_stem: str, other_stem: str) -> TenGod:
    """Calculate the Ten God relationship between day stem and another stem."""
    day_element, day_polarity = STEM_ELEMENTS[day_stem]
    other_element, other_polarity = STEM_ELEMENTS[other_stem]

    if day_element == other_element:
        if day_polarity == other_polarity:
            return TenGod.COMPARE
        else:
            return TenGod.ROB_WEALTH
    elif GENERATION_CYCLE[day_element] == other_element:
        if day_polarity == other_polarity:
            return TenGod.FOOD_GOD
        else:
            return TenGod.HURT_OFFICER
    elif DESTRUCTION_CYCLE[day_element] == other_element:
        if day_polarity == other_polarity:
            return TenGod.PARTIAL_WEALTH
        else:
            return TenGod.POSITIVE_WEALTH
    elif DESTRUCTION_CYCLE[other_element] == day_element:
        if day_polarity == other_polarity:
            return TenGod.SEVEN_KILLER
        else:
            return TenGod.POSITIVE_OFFICER
    elif GENERATION_CYCLE[other_element] == day_element:
        if day_polarity == other_polarity:
            return TenGod.PARTIAL_SEAL
        else:
            return TenGod.POSITIVE_SEAL
    else:
        raise ValueError(f"Invalid relationship between {day_stem} and {other_stem}")


def get_hour_branch(hour: int) -> str:
    """Get the earthly branch for a given hour (0-23)."""
    if hour == 23 or hour == 0:
        return "子"
    elif hour == 1 or hour == 2:
        return "丑"
    elif hour == 3 or hour == 4:
        return "寅"
    elif hour == 5 or hour == 6:
        return "卯"
    elif hour == 7 or hour == 8:
        return "辰"
    elif hour == 9 or hour == 10:
        return "巳"
    elif hour == 11 or hour == 12:
        return "午"
    elif hour == 13 or hour == 14:
        return "未"
    elif hour == 15 or hour == 16:
        return "申"
    elif hour == 17 or hour == 18:
        return "酉"
    elif hour == 19 or hour == 20:
        return "戌"
    elif hour == 21 or hour == 22:
        return "亥"
    else:
        raise ValueError(f"Invalid hour: {hour}")


NAYIN_TABLE = {
    ("甲", "子"): "海中金",
    ("乙", "丑"): "海中金",
    ("丙", "寅"): "炉中火",
    ("丁", "卯"): "炉中火",
    ("戊", "辰"): "大林木",
    ("己", "巳"): "大林木",
    ("庚", "午"): "路旁土",
    ("辛", "未"): "路旁土",
    ("壬", "申"): "剑锋金",
    ("癸", "酉"): "剑锋金",
    ("甲", "戌"): "山头火",
    ("乙", "亥"): "山头火",
    ("丙", "子"): "涧下水",
    ("丁", "丑"): "涧下水",
    ("戊", "寅"): "城头土",
    ("己", "卯"): "城头土",
    ("庚", "辰"): "白蜡金",
    ("辛", "巳"): "白蜡金",
    ("壬", "午"): "杨柳木",
    ("癸", "未"): "杨柳木",
    ("甲", "申"): "泉中水",
    ("乙", "酉"): "泉中水",
    ("丙", "戌"): "屋上土",
    ("丁", "亥"): "屋上土",
    ("戊", "子"): "霹雳火",
    ("己", "丑"): "霹雳火",
    ("庚", "寅"): "松柏木",
    ("辛", "卯"): "松柏木",
    ("壬", "辰"): "长流水",
    ("癸", "巳"): "长流水",
    ("甲", "午"): "沙中金",
    ("乙", "未"): "沙中金",
    ("丙", "申"): "山下火",
    ("丁", "酉"): "山下火",
    ("戊", "戌"): "平地木",
    ("己", "亥"): "平地木",
    ("庚", "子"): "壁上土",
    ("辛", "丑"): "壁上土",
    ("壬", "寅"): "金箔金",
    ("癸", "卯"): "金箔金",
    ("甲", "辰"): "覆灯火",
    ("乙", "巳"): "覆灯火",
    ("丙", "午"): "天河水",
    ("丁", "未"): "天河水",
    ("戊", "申"): "大驿土",
    ("己", "酉"): "大驿土",
    ("庚", "戌"): "钗钏金",
    ("辛", "亥"): "钗钏金",
    ("壬", "子"): "桑柘木",
    ("癸", "丑"): "桑柘木",
    ("甲", "寅"): "大溪水",
    ("乙", "卯"): "大溪水",
    ("丙", "辰"): "沙中土",
    ("丁", "巳"): "沙中土",
    ("戊", "午"): "天上火",
    ("己", "未"): "天上火",
    ("庚", "申"): "石榴木",
    ("辛", "酉"): "石榴木",
    ("壬", "戌"): "大海水",
    ("癸", "亥"): "大海水",
}


def get_nayin(stem: str, branch: str) -> str:
    """获取干支的纳音"""
    return NAYIN_TABLE.get((stem, branch), "未知纳音")


BRANCH_CLASH_PAIRS = (
    ("子", "午"),
    ("丑", "未"),
    ("寅", "申"),
    ("卯", "酉"),
    ("辰", "戌"),
    ("巳", "亥"),
)
BRANCH_CONFLICTS = {
    left: right for a, b in BRANCH_CLASH_PAIRS for left, right in ((a, b), (b, a))
}

STEM_COMBINATIONS = (
    ("甲", "己", "土"),
    ("乙", "庚", "金"),
    ("丙", "辛", "水"),
    ("丁", "壬", "木"),
    ("戊", "癸", "火"),
)

STEM_FOUR_CLASHES = (("甲", "庚"), ("乙", "辛"), ("丙", "壬"), ("丁", "癸"))

BRANCH_HARMONY_PAIRS = (
    ("子", "丑"),
    ("寅", "亥"),
    ("卯", "戌"),
    ("辰", "酉"),
    ("巳", "申"),
    ("午", "未"),
)
BRANCH_COMBINATIONS = {
    left: right for a, b in BRANCH_HARMONY_PAIRS for left, right in ((a, b), (b, a))
}

BRANCH_TRIPLE_COMBINATIONS = {
    "申子辰": "水局",
    "亥卯未": "木局",
    "寅午戌": "火局",
    "巳酉丑": "金局",
}

BRANCH_HARM_PAIRS = (
    ("子", "未"),
    ("丑", "午"),
    ("寅", "巳"),
    ("卯", "辰"),
    ("申", "亥"),
    ("酉", "戌"),
)
BRANCH_HARMS = {
    left: right for a, b in BRANCH_HARM_PAIRS for left, right in ((a, b), (b, a))
}

BRANCH_THREE_PUNISHMENTS = (
    ("寅", "巳", "申"),
    ("丑", "戌", "未"),
    ("子", "卯"),
)
BRANCH_SELF_PUNISHMENTS = frozenset({"辰", "午", "酉", "亥"})
BRANCH_PUNISHMENT_TARGETS = {
    branch: group[(index + 1) % len(group)]
    for group in BRANCH_THREE_PUNISHMENTS
    for index, branch in enumerate(group)
}
BRANCH_PUNISHMENT_TARGETS.update({branch: branch for branch in BRANCH_SELF_PUNISHMENTS})
BRANCH_PUNISHMENT_GROUPS = BRANCH_THREE_PUNISHMENTS + tuple(
    (branch,) for branch in EARTHLY_BRANCHES if branch in BRANCH_SELF_PUNISHMENTS
)

BRANCH_SEASONAL_COMBINATIONS = {
    "寅卯辰": "木局",
    "巳午未": "火局",
    "申酉戌": "金局",
    "亥子丑": "水局",
}

BUREAU_ELEMENT = {
    "水局": Element.WATER,
    "木局": Element.WOOD,
    "火局": Element.FIRE,
    "金局": Element.METAL,
    "土局": Element.EARTH,
}
BRANCH_TRIPLE_ELEMENTS = {
    tuple(group): BUREAU_ELEMENT[bureau]
    for group, bureau in BRANCH_TRIPLE_COMBINATIONS.items()
}

BRANCH_COMBINATION_ELEMENT = {
    frozenset({"子", "丑"}): Element.EARTH,
    frozenset({"寅", "亥"}): Element.WOOD,
    frozenset({"卯", "戌"}): Element.FIRE,
    frozenset({"辰", "酉"}): Element.METAL,
    frozenset({"巳", "申"}): Element.WATER,
    frozenset({"午", "未"}): Element.EARTH,
}

TRIPLE_COMBINATION_PEAK = {
    "申子辰": "子",
    "亥卯未": "卯",
    "寅午戌": "午",
    "巳酉丑": "酉",
}

SHISHEN_RELATIONS = {
    (day_stem, other_stem): get_ten_god(day_stem, other_stem).value
    for day_stem in HEAVENLY_STEMS
    for other_stem in HEAVENLY_STEMS
}


def get_shishen(day_stem: str, other_stem: str) -> str:
    """获取十神关系"""
    return SHISHEN_RELATIONS.get((day_stem, other_stem), "未知")


SEXAGENARY_CYCLE = [
    f"{HEAVENLY_STEMS[index % 10]}{EARTHLY_BRANCHES[index % 12]}" for index in range(60)
]
SEXAGENARY_INDEX = {value: index for index, value in enumerate(SEXAGENARY_CYCLE)}

ELEMENT_GENERATES = {
    source.value: target.value for source, target in GENERATION_CYCLE.items()
}
ELEMENT_CONTROLS = {
    source.value: target.value for source, target in DESTRUCTION_CYCLE.items()
}

XUN_HEADS = ("甲子", "甲戌", "甲申", "甲午", "甲辰", "甲寅")
KONGWANG_BY_XUN_HEAD = {
    "甲子": "戌亥空",
    "甲戌": "申酉空",
    "甲申": "午未空",
    "甲午": "辰巳空",
    "甲辰": "寅卯空",
    "甲寅": "子丑空",
}

TRIGRAM_LOWER_BRANCHES = {
    "乾": ("子", "寅", "辰"),
    "坎": ("寅", "辰", "午"),
    "艮": ("辰", "午", "申"),
    "震": ("子", "寅", "辰"),
    "巽": ("丑", "亥", "酉"),
    "离": ("卯", "丑", "亥"),
    "坤": ("未", "巳", "卯"),
    "兑": ("巳", "卯", "丑"),
}

TRIGRAM_UPPER_BRANCHES = {
    "乾": ("午", "申", "戌"),
    "坎": ("申", "戌", "子"),
    "艮": ("戌", "子", "寅"),
    "震": ("午", "申", "戌"),
    "巽": ("未", "巳", "卯"),
    "离": ("酉", "未", "巳"),
    "坤": ("丑", "亥", "酉"),
    "兑": ("亥", "酉", "未"),
}


def rotate_sequence(
    values: Iterable[str], start_value: str, reverse: bool = False
) -> list[str]:
    ordered = list(values)
    if not ordered:
        return []
    if reverse:
        ordered = list(reversed(ordered))
    if start_value not in ordered:
        return ordered
    start_index = ordered.index(start_value)
    return ordered[start_index:] + ordered[:start_index]


def stem_element_text(stem: str) -> str:
    return STEM_ELEMENTS[stem][0].value


def branch_element_text(branch: str) -> str:
    return BRANCH_ELEMENTS[branch][0].value


def ganzhi_text(pillar: tuple[str, str]) -> str:
    return f"{pillar[0]}{pillar[1]}"


def year_ganzhi(year: int) -> tuple[str, str]:
    """Derive the heavenly stem and earthly branch for a nominal year."""
    return (
        HEAVENLY_STEMS[(year - 4) % len(HEAVENLY_STEMS)],
        EARTHLY_BRANCHES[(year - 4) % len(EARTHLY_BRANCHES)],
    )


def sexagenary_index_for(text: str) -> int:
    return SEXAGENARY_INDEX[text]


def sexagenary_text(index: int) -> str:
    return SEXAGENARY_CYCLE[index % 60]


def xun_head_for_ganzhi(text: str) -> str:
    cycle_index = sexagenary_index_for(text)
    return XUN_HEADS[cycle_index // 10]


def kongwang_for_ganzhi(text: str) -> str:
    return KONGWANG_BY_XUN_HEAD[xun_head_for_ganzhi(text)]
