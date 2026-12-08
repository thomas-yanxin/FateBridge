"""Provide shared stem, branch, element and Ten God rules."""

from collections.abc import Iterable, Iterator, Mapping, Sequence
from enum import Enum
from typing import NamedTuple, TypeVar

from pydantic_core import PydanticCustomError

# 天干 (Heavenly Stems)
HEAVENLY_STEMS = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]

# 地支 (Earthly Branches)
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

# 紫微斗数宫位地支顺序：寅=0 起，顺数至丑=11。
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


# 五行 (Five Elements)
class Element(Enum):
    WOOD = "木"
    FIRE = "火"
    EARTH = "土"
    METAL = "金"
    WATER = "水"


# 阴阳 (Yin Yang)
class Polarity(Enum):
    YANG = "阳"
    YIN = "阴"


# 天干对应的五行和阴阳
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

# 地支对应的五行和阴阳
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

# 五行相生关系 (Generation Cycle)
GENERATION_CYCLE = {
    Element.WOOD: Element.FIRE,  # 木生火
    Element.FIRE: Element.EARTH,  # 火生土
    Element.EARTH: Element.METAL,  # 土生金
    Element.METAL: Element.WATER,  # 金生水
    Element.WATER: Element.WOOD,  # 水生木
}

# 五行相克关系 (Destruction Cycle)
DESTRUCTION_CYCLE = {
    Element.WOOD: Element.EARTH,  # 木克土
    Element.FIRE: Element.METAL,  # 火克金
    Element.EARTH: Element.WATER,  # 土克水
    Element.METAL: Element.WOOD,  # 金克木
    Element.WATER: Element.FIRE,  # 水克火
}

# 地支藏干 (Hidden Stems in Branches)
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


VISIBLE_STEM_WEIGHT_UNITS = 10
BRANCH_ELEMENT_WEIGHT_UNITS = 5
HIDDEN_STEM_WEIGHT_UNITS = 3


def count_element_distribution_units(
    pillars: Mapping[str, tuple[str, str]],
) -> dict[Element, int]:
    """Tally the structural weights used by career, health and wealth analysis."""
    counts: dict[Element, int] = {element: 0 for element in Element}
    for stem, branch in pillars.values():
        counts[STEM_ELEMENTS[stem][0]] += VISIBLE_STEM_WEIGHT_UNITS
        counts[BRANCH_ELEMENTS[branch][0]] += BRANCH_ELEMENT_WEIGHT_UNITS
        for hidden_stem in BRANCH_HIDDEN_STEMS[branch]:
            counts[STEM_ELEMENTS[hidden_stem][0]] += HIDDEN_STEM_WEIGHT_UNITS
    return counts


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


# 十神 (Ten Gods) - relationships between day stem and other stems
class TenGod(Enum):
    COMPARE = "比肩"  # Same element, same polarity
    ROB_WEALTH = "劫财"  # Same element, different polarity
    FOOD_GOD = "食神"  # Generated by day stem, same polarity
    HURT_OFFICER = "伤官"  # Generated by day stem, different polarity
    POSITIVE_WEALTH = "正财"  # Destroyed by day stem, different polarity
    PARTIAL_WEALTH = "偏财"  # Destroyed by day stem, same polarity
    POSITIVE_OFFICER = "正官"  # Destroys day stem, different polarity
    SEVEN_KILLER = "七杀"  # Destroys day stem, same polarity
    POSITIVE_SEAL = "正印"  # Generates day stem, different polarity
    PARTIAL_SEAL = "偏印"  # Generates day stem, same polarity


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
        # This shouldn't happen with valid inputs
        raise ValueError(f"Invalid relationship between {day_stem} and {other_stem}")


def get_hour_branch(hour: int) -> str:
    """Get the earthly branch for a given hour (0-23)."""
    # 传统时辰划分（每个时辰2小时）：
    # 子时: 23:00-01:00, 丑时: 01:00-03:00, 寅时: 03:00-05:00, 卯时: 05:00-07:00
    # 辰时: 07:00-09:00, 巳时: 09:00-11:00, 午时: 11:00-13:00, 未时: 13:00-15:00
    # 申时: 15:00-17:00, 酉时: 17:00-19:00, 戌时: 19:00-21:00, 亥时: 21:00-23:00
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
        raise ValueError(f"Invalid hour: {hour}")  # 这种情况不应该出现


# 纳音表 (Nayin Table) - 六十甲子纳音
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


# 地支字面配对与双向查表共用一个所有者；配对不裁定实际效力。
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

# 天干五合的字面配对及候选化神；配对不等于已成化。
STEM_COMBINATIONS = (
    ("甲", "己", "土"),
    ("乙", "庚", "金"),
    ("丙", "辛", "水"),
    ("丁", "壬", "木"),
    ("戊", "癸", "火"),
)

# 所选四冲口径，区别于五行相克及第三方的其他天干冲表。
STEM_FOUR_CLASHES = (("甲", "庚"), ("乙", "辛"), ("丙", "壬"), ("丁", "癸"))

# 地支六合关系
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

# 地支三合关系
BRANCH_TRIPLE_COMBINATIONS = {
    "申子辰": "水局",  # 申子辰三合水局
    "亥卯未": "木局",  # 亥卯未三合木局
    "寅午戌": "火局",  # 寅午戌三合火局
    "巳酉丑": "金局",  # 巳酉丑三合金局
}

# 地支六害关系（穿）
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

# 地支刑组的字面成员；有向刑链由下方目标表给出。
# 所选章同时保留无恩／恃势的另一套名称，不由名称判定实际效力。
BRANCH_THREE_PUNISHMENTS = (
    ("寅", "巳", "申"),
    ("丑", "戌", "未"),
    ("子", "卯"),
)
# 自刑地支（同支重见为刑）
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

# 地支三会方局的字面成员（同方位三支）；实际力量与成化另核。
BRANCH_SEASONAL_COMBINATIONS = {
    "寅卯辰": "木局",  # 东方木
    "巳午未": "火局",  # 南方火
    "申酉戌": "金局",  # 西方金
    "亥子丑": "水局",  # 北方水
}

# 局名 → 五行（供三合 / 三会计分复用，避免重复解析 "水局" 字符串）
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

# 六合候选化神；字面配对不代表已成化。
# 午未的候选五行沿用本仓既定取向土；实际是否合化不由此表裁定。
BRANCH_COMBINATION_ELEMENT = {
    frozenset({"子", "丑"}): Element.EARTH,
    frozenset({"寅", "亥"}): Element.WOOD,
    frozenset({"卯", "戌"}): Element.FIRE,
    frozenset({"辰", "酉"}): Element.METAL,
    frozenset({"巳", "申"}): Element.WATER,
    frozenset({"午", "未"}): Element.EARTH,
}

# 三合局旺神（中神）；本项目的半合成员口径含旺神，非完整成化条件。
TRIPLE_COMBINATION_PEAK = {
    "申子辰": "子",
    "亥卯未": "卯",
    "寅午戌": "午",
    "巳酉丑": "酉",
}

# 十神关系映射（用于快速查找）
SHISHEN_RELATIONS = {
    (day_stem, other_stem): get_ten_god(day_stem, other_stem).value
    for day_stem in HEAVENLY_STEMS
    for other_stem in HEAVENLY_STEMS
}


def get_shishen(day_stem: str, other_stem: str) -> str:
    """获取十神关系"""
    return SHISHEN_RELATIONS.get((day_stem, other_stem), "未知")


# 十神扫描原语 (Ten-god scan primitive)
# 各维度分析此前都手写同一段"遍历四柱天干 + 地支藏干，用 get_ten_god 归类、天干计 1.0
# 地支藏干计 0.5"的循环，但归类方式各异（直方图 / 过滤定位 / 分桶 / 计权）。这里抽出
# 一个**低层迭代器**，由各调用方自行过滤、塑形——而不是一个无所不包的大函数。
#
# 关键差异由 ``skip_day_pillar`` 表达：
#   - career / marriage 跳过**整个日柱**（连日支藏干也不计）；
#   - personality / wealth / education / relatives / children 仅跳过**日干本身**，
#     仍计入日支藏干。
# 两类共同点：日干自身从不计入（它对自身是比肩，无分析意义）。


class PillarGod(NamedTuple):
    """四柱扫描中的单个十神条目（一个天干，或一个地支藏干）。"""

    pillar: str  # 柱位 key：year / month / day / hour（或胎元等）
    branch: str  # 该柱的地支（天干条目与藏干条目都携带所属柱的地支）
    location: str  # "天干" 或 "地支藏干"
    char: str  # 被归类的天干字（藏干时为藏干天干）
    ten_god: TenGod  # 相对日干的十神
    weight: float  # 天干 1.0，地支藏干 0.5


def iter_pillar_gods(
    pillars: Mapping[str, tuple[str, str]],
    day_stem: str,
    *,
    skip_day_pillar: bool = False,
    stem_weight: float = 1.0,
    hidden_weight: float = 0.5,
) -> Iterator[PillarGod]:
    """遍历四柱，逐个产出天干与地支藏干的十神条目。

    Args:
        pillars: 四柱 {label: (stem, branch)}，须含 "day" 柱。
        day_stem: 日主天干（取十神的基准）。
        skip_day_pillar: True 则跳过整个日柱的明干和藏干；
            False（默认）跳过日干本身但仍计入日支藏干。
        stem_weight / hidden_weight: 天干 / 地支藏干的计权，默认 1.0 / 0.5。
    """
    for pillar, (stem, branch) in pillars.items():
        is_day = pillar == "day"
        if is_day and skip_day_pillar:
            continue
        if not is_day:
            yield PillarGod(
                pillar, branch, "天干", stem, get_ten_god(day_stem, stem), stem_weight
            )
        for hidden in BRANCH_HIDDEN_STEMS.get(branch, []):
            yield PillarGod(
                pillar,
                branch,
                "地支藏干",
                hidden,
                get_ten_god(day_stem, hidden),
                hidden_weight,
            )


def count_ten_gods(
    pillars: Mapping[str, tuple[str, str]],
    day_stem: str,
    *,
    skip_day_pillar: bool = False,
) -> dict[TenGod, float]:
    """汇总四柱十神直方图（含全部十神 key，未出现者为 0.0）。

    用于只需"各十神总权重"的调用方（如 career / personality）。
    """
    counts: dict[TenGod, float] = {tg: 0.0 for tg in TenGod}
    for entry in iter_pillar_gods(pillars, day_stem, skip_day_pillar=skip_day_pillar):
        counts[entry.ten_god] += entry.weight
    return counts


# ---------------------------------------------------------------------------
# Sexagenary cycle, Xun/Kongwang, element string maps & trigram Najia branches
# ---------------------------------------------------------------------------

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
