"""Chart convention tables, physical constants and approximation parameters."""

from __future__ import annotations

from typing import Any

from fatebridge.core.astro import runtime
from fatebridge.utils.house_systems import (
    HOUSE_SYSTEM_SPECS_BY_KEY,
    HOUSE_SYSTEM_SPECS_BY_OFFLINE_CODE,
    HouseSystem,
)

PHYSICAL_BODIES = (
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
)


DIGNITY_LABELS_ZH = {
    "rulership": "庙",
    "exaltation": "旺",
    "detriment": "陷",
    "fall": "弱",
    "no_major_dignity": "无主要庙旺落陷",
}


NAKSHATRAS = [
    "Ashwini",
    "Bharani",
    "Krittika",
    "Rohini",
    "Mrigashira",
    "Ardra",
    "Punarvasu",
    "Pushya",
    "Ashlesha",
    "Magha",
    "Purva Phalguni",
    "Uttara Phalguni",
    "Hasta",
    "Chitra",
    "Swati",
    "Vishakha",
    "Anuradha",
    "Jyeshtha",
    "Mula",
    "Purva Ashadha",
    "Uttara Ashadha",
    "Shravana",
    "Dhanishta",
    "Shatabhisha",
    "Purva Bhadrapada",
    "Uttara Bhadrapada",
    "Revati",
]


SU28 = [
    "角宿",
    "亢宿",
    "氐宿",
    "房宿",
    "心宿",
    "尾宿",
    "箕宿",
    "斗宿",
    "牛宿",
    "女宿",
    "虚宿",
    "危宿",
    "室宿",
    "壁宿",
    "奎宿",
    "娄宿",
    "胃宿",
    "昴宿",
    "毕宿",
    "觜宿",
    "参宿",
    "井宿",
    "鬼宿",
    "柳宿",
    "星宿",
    "张宿",
    "翼宿",
    "轸宿",
]


PLANET_SEQUENCE = [*PHYSICAL_BODIES, "north_node"]


NODE_BODIES = frozenset({"north_node", "south_node"})

NON_PHYSICAL_BODIES = NODE_BODIES | frozenset({"true_node", "lilith"})


BALANCE_BASIS = "行星本体计入；月亮交点（虚点）不计入元素/模式统计"


PLANET_SWISSEPH_IDS = (
    {
        "sun": runtime.swe.SUN,
        "moon": runtime.swe.MOON,
        "mercury": runtime.swe.MERCURY,
        "venus": runtime.swe.VENUS,
        "mars": runtime.swe.MARS,
        "jupiter": runtime.swe.JUPITER,
        "saturn": runtime.swe.SATURN,
        "uranus": runtime.swe.URANUS,
        "neptune": runtime.swe.NEPTUNE,
        "pluto": runtime.swe.PLUTO,
        "north_node": runtime.swe.MEAN_NODE,
    }
    if runtime.swe is not None
    else {}
)

EXTRA_BODY_SWISSEPH_IDS = (
    {
        "chiron": getattr(runtime.swe, "CHIRON", 15),
        "lilith": getattr(runtime.swe, "MEAN_APOG", 12),
        "ceres": getattr(runtime.swe, "CERES", 17),
        "pallas": getattr(runtime.swe, "PALLAS", 18),
        "juno": getattr(runtime.swe, "JUNO", 19),
        "vesta": getattr(runtime.swe, "VESTA", 20),
        "true_node": runtime.swe.TRUE_NODE,
    }
    if runtime.swe is not None
    else {}
)

STATION_SPEED_THRESHOLDS: dict[str, float] = {
    "mercury": 0.1,
    "venus": 0.1,
    "mars": 0.05,
    "jupiter": 0.02,
    "saturn": 0.015,
    "uranus": 0.008,
    "neptune": 0.005,
    "pluto": 0.004,
    "chiron": 0.005,
    "ceres": 0.02,
    "pallas": 0.02,
    "juno": 0.02,
    "vesta": 0.02,
}


TRADITIONAL_PLANETS = list(PHYSICAL_BODIES[:7])


TRADITIONAL_PLANET_IDS = frozenset(TRADITIONAL_PLANETS)


ASPECTS = [
    ("conjunction", 0.0),
    ("sextile", 60.0),
    ("square", 90.0),
    ("trine", 120.0),
    ("opposition", 180.0),
]

MINOR_ASPECTS = [
    ("semisextile", 30.0),
    ("semisquare", 45.0),
    ("quintile", 72.0),
    ("sesquiquadrate", 135.0),
    ("quincunx", 150.0),
]


RELATIVE_MODE_LABELS_ZH = {
    "compare": "比较盘",
    "composite": "组合盘",
    "influence": "影响盘",
    "timespace": "时空中点盘",
    "marks": "马克斯盘",
    "composite_tertiary": "组合三限盘",
}


RELATIVE_ZODIACAL_LABELS_ZH = {
    0: "回归黄道",
    1: "恒星黄道，岁差:Lahiri",
}


RELATIVE_HOUSE_SYSTEM_SPECS: dict[int, dict[str, Any]] = {
    code: {
        "key": spec.key,
        "label_zh": spec.label_zh,
        "swisseph_code": spec.resolved_swisseph_code,
        **({"public_code": None} if spec.public_code is None else {}),
    }
    for code, spec in HOUSE_SYSTEM_SPECS_BY_OFFLINE_CODE.items()
}


CORE_CHART_DEFAULT_HOUSE_SYSTEMS: dict[str, HouseSystem] = {
    "chart": "placidus",
    "chart13": "equal_mc",
    "hellen_chart": "whole_sign",
    "guolao_chart": "whole_sign",
    "india_chart": "whole_sign",
}


CORE_CHART_DEFAULT_HOUSE_LABELS_ZH: dict[str, str] = {
    key: HOUSE_SYSTEM_SPECS_BY_KEY[key].label_zh
    for key in sorted({"equal", *CORE_CHART_DEFAULT_HOUSE_SYSTEMS.values()})
}


CORE_CHART_DEFAULT_ZODIACAL = {
    "chart": 0,
    "chart13": 0,
    "hellen_chart": 0,
    "guolao_chart": 0,
    "india_chart": 1,
}


DEFAULT_PLANET_ORBS = {
    "sun": 10.0,
    "moon": 10.0,
    "mercury": 7.0,
    "venus": 7.0,
    "mars": 7.5,
    "jupiter": 9.0,
    "saturn": 9.0,
    "uranus": 5.0,
    "neptune": 5.0,
    "pluto": 5.0,
}
