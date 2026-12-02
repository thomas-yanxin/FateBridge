"""Fixed reference frame: 8 directions, LuoShu, 24 mountains, KongWang, and interval support."""

from __future__ import annotations

from bisect import bisect_right
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import Literal, overload

from pydantic import TypeAdapter
from typing_extensions import TypedDict

from fatebridge.utils.data import get_nayin

_Direction = Literal["n", "ne", "e", "se", "s", "sw", "w", "nw"]

ELEMENT_TO_EN: dict[str, str] = {
    "木": "wood",
    "火": "fire",
    "土": "earth",
    "金": "metal",
    "水": "water",
}

EN_ELEMENT_GENERATES: dict[str, str] = {
    "wood": "fire",
    "fire": "earth",
    "earth": "metal",
    "metal": "water",
    "water": "wood",
}

EN_ELEMENT_CONTROLS: dict[str, str] = {
    "wood": "earth",
    "earth": "water",
    "water": "fire",
    "fire": "metal",
    "metal": "wood",
}

MOUNTAIN_TO_SLUG: dict[str, str] = {
    "子": "zi",
    "癸": "gui",
    "丑": "chou",
    "艮": "gen",
    "寅": "yin",
    "甲": "jia",
    "卯": "mao",
    "乙": "yi",
    "辰": "chen",
    "巽": "xun",
    "巳": "si",
    "丙": "bing",
    "午": "wu",
    "丁": "ding",
    "未": "wei",
    "坤": "kun",
    "申": "shen",
    "庚": "geng",
    "酉": "you",
    "辛": "xin",
    "戌": "xu",
    "乾": "qian",
    "亥": "hai",
    "壬": "ren",
}
SLUG_TO_MOUNTAIN: dict[str, str] = {slug: zh for zh, slug in MOUNTAIN_TO_SLUG.items()}
TRIGRAM_TO_ZH: dict[str, str] = {
    "qian": "乾",
    "dui": "兑",
    "li": "离",
    "zhen": "震",
    "xun": "巽",
    "kan": "坎",
    "gen": "艮",
    "kun": "坤",
}
ZH_TO_TRIGRAM: dict[str, str] = {zh: slug for slug, zh in TRIGRAM_TO_ZH.items()}


class MountainEntry(TypedDict):
    name: str
    center_degrees: int
    direction: _Direction
    yuan: str
    polarity: str


class RulesetMeta(TypedDict):
    version: str
    method: str
    source_ids: list[str]
    scope: str


class DirectionInfo(TypedDict):
    direction: str
    label: str
    trigram: str
    palace_number: int
    element: str
    center_degrees: int


class BazhaiStarInfo(TypedDict):
    name: str
    polarity: str
    element: str


class AnnualStarInfo(TypedDict):
    name: str
    element: str


class RulesBundle(TypedDict):
    bundle_version: str
    rulesets: dict[str, RulesetMeta]
    directions: dict[str, DirectionInfo]
    mountains: list[str]
    bazhai_stars: dict[str, BazhaiStarInfo]
    annual_stars: dict[str, AnnualStarInfo]
    flight_path: list[str]
    unavailable_layers: list[str]


class SittingFromMountainResult(TypedDict):
    facing_mountain: str
    facing_direction: _Direction
    facing_trigram: str
    mountain: str
    direction: _Direction
    trigram: str


class FacingBandResult(TypedDict):
    mountain_index: int
    mountain: MountainEntry
    offset_degrees: float
    facing_subband: str
    adjacent_mountain: str | None
    kongwang: str | None
    kongwang_seam_degrees: float | None


class Fenjin120Entry(TypedDict):
    ganzhi: str
    stem: str
    branch: str
    twin_mountain: str
    nayin: str
    nayin_element: str
    classification: Literal["wangxiang", "guijia", "guxu"]
    subclassification: Literal["wang", "xiang", "guijia", "gu", "xu"]
    usable: bool
    slot_index: int
    from_degrees: float
    until_degrees: float


class BearingContextResult(TypedDict):
    bearing_degrees: float
    north_reference: str
    direction: str
    trigram: str
    mountain: str
    facing_subband: str
    adjacent_mountain: str | None
    kongwang: str | None
    kongwang_seam_degrees: float | None
    fenjin_120: Fenjin120Entry
    boundary_policy: str


class SittingRegion(TypedDict):
    from_facing_degrees_exact: str
    until_facing_degrees_exact: str
    endpoints_included: bool


class SittingSupportCandidate(TypedDict):
    sitting_direction: str
    sitting_trigram: str
    regions: list[SittingRegion]


_RULES_BUNDLE_ADAPTER = TypeAdapter(RulesBundle)


_KONGWANG_SEAM_HALF_WIDTH = 0.5
_ZHENGXIANG_HALF_WIDTH = 1.5
_JIANXIANG_LOWER_HALF_WIDTH = 4.5
_DIRECTION_BOUNDARIES = [22.5 + 45 * i for i in range(8)]
_MOUNTAIN_BOUNDARIES = [7.5 + 15 * i for i in range(24)]
_FENJIN_BRANCHES = tuple("子丑寅卯辰巳午未申酉戌亥")
_FENJIN_YANG_STEMS = ("甲", "丙", "戊", "庚", "壬")
_FENJIN_YIN_STEMS = ("乙", "丁", "己", "辛", "癸")
_FENJIN_STEM_META: dict[
    str,
    tuple[
        Literal["wangxiang", "guijia", "guxu"],
        Literal["wang", "xiang", "guijia", "gu", "xu"],
        bool,
    ],
] = {
    "甲": ("guxu", "gu", False),
    "乙": ("guxu", "gu", False),
    "丙": ("wangxiang", "wang", True),
    "丁": ("wangxiang", "wang", True),
    "戊": ("guijia", "guijia", False),
    "己": ("guijia", "guijia", False),
    "庚": ("wangxiang", "xiang", True),
    "辛": ("wangxiang", "xiang", True),
    "壬": ("guxu", "xu", False),
    "癸": ("guxu", "xu", False),
}

# 24 mountains in clockwise order starting at 0° (子 center), with 3-yuan & polarity.
MOUNTAINS_24: tuple[MountainEntry, ...] = (
    {
        "name": "子",
        "center_degrees": 0,
        "direction": "n",
        "yuan": "heaven",
        "polarity": "yin",
    },
    {
        "name": "癸",
        "center_degrees": 15,
        "direction": "n",
        "yuan": "human",
        "polarity": "yin",
    },
    {
        "name": "丑",
        "center_degrees": 30,
        "direction": "ne",
        "yuan": "earth",
        "polarity": "yin",
    },
    {
        "name": "艮",
        "center_degrees": 45,
        "direction": "ne",
        "yuan": "heaven",
        "polarity": "yang",
    },
    {
        "name": "寅",
        "center_degrees": 60,
        "direction": "ne",
        "yuan": "human",
        "polarity": "yang",
    },
    {
        "name": "甲",
        "center_degrees": 75,
        "direction": "e",
        "yuan": "earth",
        "polarity": "yang",
    },
    {
        "name": "卯",
        "center_degrees": 90,
        "direction": "e",
        "yuan": "heaven",
        "polarity": "yin",
    },
    {
        "name": "乙",
        "center_degrees": 105,
        "direction": "e",
        "yuan": "human",
        "polarity": "yin",
    },
    {
        "name": "辰",
        "center_degrees": 120,
        "direction": "se",
        "yuan": "earth",
        "polarity": "yin",
    },
    {
        "name": "巽",
        "center_degrees": 135,
        "direction": "se",
        "yuan": "heaven",
        "polarity": "yang",
    },
    {
        "name": "巳",
        "center_degrees": 150,
        "direction": "se",
        "yuan": "human",
        "polarity": "yang",
    },
    {
        "name": "丙",
        "center_degrees": 165,
        "direction": "s",
        "yuan": "earth",
        "polarity": "yang",
    },
    {
        "name": "午",
        "center_degrees": 180,
        "direction": "s",
        "yuan": "heaven",
        "polarity": "yin",
    },
    {
        "name": "丁",
        "center_degrees": 195,
        "direction": "s",
        "yuan": "human",
        "polarity": "yin",
    },
    {
        "name": "未",
        "center_degrees": 210,
        "direction": "sw",
        "yuan": "earth",
        "polarity": "yin",
    },
    {
        "name": "坤",
        "center_degrees": 225,
        "direction": "sw",
        "yuan": "heaven",
        "polarity": "yang",
    },
    {
        "name": "申",
        "center_degrees": 240,
        "direction": "sw",
        "yuan": "human",
        "polarity": "yang",
    },
    {
        "name": "庚",
        "center_degrees": 255,
        "direction": "w",
        "yuan": "earth",
        "polarity": "yang",
    },
    {
        "name": "酉",
        "center_degrees": 270,
        "direction": "w",
        "yuan": "heaven",
        "polarity": "yin",
    },
    {
        "name": "辛",
        "center_degrees": 285,
        "direction": "w",
        "yuan": "human",
        "polarity": "yin",
    },
    {
        "name": "戌",
        "center_degrees": 300,
        "direction": "nw",
        "yuan": "earth",
        "polarity": "yin",
    },
    {
        "name": "乾",
        "center_degrees": 315,
        "direction": "nw",
        "yuan": "heaven",
        "polarity": "yang",
    },
    {
        "name": "亥",
        "center_degrees": 330,
        "direction": "nw",
        "yuan": "human",
        "polarity": "yang",
    },
    {
        "name": "壬",
        "center_degrees": 345,
        "direction": "n",
        "yuan": "earth",
        "polarity": "yang",
    },
)
MOUNTAIN_BY_NAME: dict[str, MountainEntry] = {m["name"]: m for m in MOUNTAINS_24}


@lru_cache(maxsize=1)
def _bundle() -> RulesBundle:
    path = Path(__file__).parents[2] / "data" / "fengshui" / "rules-v1.json"
    raw = _RULES_BUNDLE_ADAPTER.validate_json(path.read_bytes())
    return {
        **raw,
        "directions": {
            k.lower(): {
                **v,
                "direction": v["direction"].lower(),
                "element": ELEMENT_TO_EN[v["element"]],
            }
            for k, v in raw["directions"].items()
        },
        "bazhai_stars": {
            k: {**v, "element": ELEMENT_TO_EN[v["element"]]}
            for k, v in raw["bazhai_stars"].items()
        },
        "annual_stars": {
            k: {**v, "element": ELEMENT_TO_EN[v["element"]]}
            for k, v in raw["annual_stars"].items()
        },
        "flight_path": [d.lower() for d in raw["flight_path"]],
    }


@overload
def raw_rule_data(key: Literal["bundle_version"]) -> str: ...


@overload
def raw_rule_data(key: Literal["rulesets"]) -> dict[str, RulesetMeta]: ...


@overload
def raw_rule_data(key: Literal["directions"]) -> dict[str, DirectionInfo]: ...


@overload
def raw_rule_data(key: Literal["mountains"]) -> list[str]: ...


@overload
def raw_rule_data(key: Literal["bazhai_stars"]) -> dict[str, BazhaiStarInfo]: ...


@overload
def raw_rule_data(key: Literal["annual_stars"]) -> dict[str, AnnualStarInfo]: ...


@overload
def raw_rule_data(
    key: Literal["flight_path", "unavailable_layers"],
) -> list[str]: ...


def raw_rule_data(key: str) -> object:
    """Read-only cached lookup into rules-v1.json without deep-copy overhead."""
    bundle = _bundle()
    if key == "bundle_version":
        return bundle["bundle_version"]
    if key == "rulesets":
        return bundle["rulesets"]
    if key == "directions":
        return bundle["directions"]
    if key == "mountains":
        return bundle["mountains"]
    if key == "bazhai_stars":
        return bundle["bazhai_stars"]
    if key == "annual_stars":
        return bundle["annual_stars"]
    if key == "flight_path":
        return bundle["flight_path"]
    if key == "unavailable_layers":
        return bundle["unavailable_layers"]
    raise KeyError(key)


def sitting_from_mountain(mountain: str) -> SittingFromMountainResult:
    directions = _bundle()["directions"]
    mountains = _bundle()["mountains"]
    idx = mountains.index(mountain)
    facing_info = MOUNTAIN_BY_NAME[mountain]
    sitting_name = mountains[(idx + 12) % 24]
    sitting_info = MOUNTAIN_BY_NAME[sitting_name]
    s_dir = sitting_info["direction"]
    return {
        "facing_mountain": mountain,
        "facing_direction": facing_info["direction"],
        "facing_trigram": directions[facing_info["direction"]]["trigram"],
        "mountain": sitting_name,
        "direction": s_dir,
        "trigram": directions[s_dir]["trigram"],
    }


def wrap9(number: int) -> int:
    return (number - 1) % 9 + 1


def classify_facing_band(degrees: float | Fraction) -> FacingBandResult:
    """Classify 24-mountain sub-band (zhengxiang/jianxiang) and KongWang void seams."""
    raw = degrees if isinstance(degrees, Fraction) else Fraction(degrees)
    angle_frac = raw % 360
    index = bisect_right([Fraction(b) for b in _MOUNTAIN_BOUNDARIES], angle_frac) % 24
    mountain = MOUNTAINS_24[index]
    offset_frac = (angle_frac - Fraction(mountain["center_degrees"]) + 180) % 360 - 180
    offset = float(offset_frac)
    abs_offset_frac = abs(offset_frac)

    adjacent_mountain: str | None = None
    kongwang: str | None = None
    seam_degrees: float | None = None
    same_palace_same_polarity = False
    if abs_offset_frac > Fraction(_ZHENGXIANG_HALF_WIDTH):
        step = -1 if offset_frac <= 0 else 1
        neighbour = MOUNTAINS_24[(index + step) % 24]
        adjacent_mountain = neighbour["name"]
        same_palace_same_polarity = (
            mountain["direction"] == neighbour["direction"]
            and mountain["polarity"] == neighbour["polarity"]
        )
        if Fraction(15, 2) - abs_offset_frac <= Fraction(_KONGWANG_SEAM_HALF_WIDTH):
            seam_degrees = (mountain["center_degrees"] + step * 7.5) % 360.0
            if mountain["direction"] != neighbour["direction"]:
                kongwang = "da_kongwang"
            elif mountain["polarity"] != neighbour["polarity"]:
                kongwang = "yinyang_chacuo"
            else:
                kongwang = "xiao_kongwang"

    if abs_offset_frac <= Fraction(_ZHENGXIANG_HALF_WIDTH):
        subband = "zhengxiang"
    elif (
        abs_offset_frac < Fraction(_JIANXIANG_LOWER_HALF_WIDTH)
        or same_palace_same_polarity
    ):
        subband = "jianxiang_lower"
    else:
        subband = "jianxiang_replacement"

    return {
        "mountain_index": index,
        "mountain": mountain,
        "offset_degrees": round(offset, 6),
        "facing_subband": subband,
        "adjacent_mountain": adjacent_mountain,
        "kongwang": kongwang,
        "kongwang_seam_degrees": seam_degrees,
    }


def classify_fenjin_120(degrees: float | Fraction) -> Fenjin120Entry:
    """Classify the 120 FenJin (3-degree) subdivision under 正针百二十分金."""
    raw = degrees if isinstance(degrees, Fraction) else Fraction(degrees)
    angle_frac = raw % 360
    index = bisect_right([Fraction(b) for b in _MOUNTAIN_BOUNDARIES], angle_frac) % 24
    mountain = MOUNTAINS_24[index]
    offset_frac = (angle_frac - Fraction(mountain["center_degrees"]) + 180) % 360 - 180
    slot = min(4, max(0, int((offset_frac + Fraction(15, 2)) // 3)))
    twin_idx = ((index + 1) // 2) % 12
    branch = _FENJIN_BRANCHES[twin_idx]
    twin_mountain = (
        f"{MOUNTAINS_24[(2 * twin_idx - 1) % 24]['name']}"
        f"{MOUNTAINS_24[(2 * twin_idx) % 24]['name']}"
    )
    stems = _FENJIN_YANG_STEMS if twin_idx % 2 == 0 else _FENJIN_YIN_STEMS
    stem = stems[slot]
    ganzhi = f"{stem}{branch}"
    nayin = get_nayin(stem, branch)
    classification, subclassification, usable = _FENJIN_STEM_META[stem]
    return {
        "ganzhi": ganzhi,
        "stem": stem,
        "branch": branch,
        "twin_mountain": twin_mountain,
        "nayin": nayin,
        "nayin_element": ELEMENT_TO_EN[nayin[-1]],
        "classification": classification,
        "subclassification": subclassification,
        "usable": usable,
        "slot_index": slot,
        "from_degrees": (mountain["center_degrees"] - 7.5 + 3.0 * slot) % 360.0,
        "until_degrees": (mountain["center_degrees"] - 7.5 + 3.0 * (slot + 1)) % 360.0,
    }


def bearing_context(
    degrees: float | Fraction, north_reference: str
) -> BearingContextResult:
    raw = degrees if isinstance(degrees, Fraction) else Fraction(degrees)
    angle_frac = raw % 360
    directions = _bundle()["directions"]
    index = bisect_right([Fraction(b) for b in _DIRECTION_BOUNDARIES], angle_frac) % 8
    direction = list(directions)[index]
    band = classify_facing_band(angle_frac)
    return {
        "bearing_degrees": float(angle_frac) % 360,
        "north_reference": north_reference,
        "direction": direction,
        "trigram": directions[direction]["trigram"],
        "mountain": band["mountain"]["name"],
        "facing_subband": band["facing_subband"],
        "adjacent_mountain": band["adjacent_mountain"],
        "kongwang": band["kongwang"],
        "kongwang_seam_degrees": band["kongwang_seam_degrees"],
        "fenjin_120": classify_fenjin_120(angle_frac),
        "boundary_policy": "left_closed_right_open",
    }


def sitting_from_facing(
    degrees: float | Fraction, north_reference: str
) -> BearingContextResult:
    raw = degrees if isinstance(degrees, Fraction) else Fraction(degrees)
    return bearing_context((raw + 180) % 360, north_reference)


def sitting_support(
    degrees: float, radius: float, north_reference: str
) -> list[SittingSupportCandidate]:
    """Enumerate every intersecting eight-sector cell using exact input values."""
    directions_map = _bundle()["directions"]
    directions = list(directions_map)
    if radius == 0:
        sitting = sitting_from_facing(degrees, north_reference)
        return [
            {
                "sitting_direction": sitting["direction"],
                "sitting_trigram": sitting["trigram"],
                "regions": [],
            }
        ]
    center = Fraction(degrees) % 360
    lower, upper = center - Fraction(radius), center + Fraction(radius)
    found: dict[str, SittingSupportCandidate] = {}
    for index in range(-4, 13):
        start = max(lower, index * 45 - Fraction(45, 2))
        end = min(upper, index * 45 + Fraction(45, 2))
        if start > end:
            continue
        direction = directions[(index + 4) % 8]
        candidate = found.setdefault(
            direction,
            {
                "sitting_direction": direction,
                "sitting_trigram": directions_map[direction]["trigram"],
                "regions": [],
            },
        )
        candidate["regions"].append(
            {
                "from_facing_degrees_exact": str(start),
                "until_facing_degrees_exact": str(end),
                "endpoints_included": True,
            }
        )
    return list(found.values())
