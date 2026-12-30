"""Shared zodiac and dignity tables without chart or predictive dependencies.

Egyptian bounds retain the horosa data/dignities.js provenance and values.
"""

from typing import cast

from fatebridge.utils.data import load_package_json

SIGNS = [
    "aries",
    "taurus",
    "gemini",
    "cancer",
    "leo",
    "virgo",
    "libra",
    "scorpio",
    "sagittarius",
    "capricorn",
    "aquarius",
    "pisces",
]

CHALDEAN_ORDER: tuple[str, ...] = (
    "saturn",
    "jupiter",
    "mars",
    "sun",
    "venus",
    "mercury",
    "moon",
)


SIGN_LABELS_ZH = {
    "aries": "白羊",
    "taurus": "金牛",
    "gemini": "双子",
    "cancer": "巨蟹",
    "leo": "狮子",
    "virgo": "处女",
    "libra": "天秤",
    "scorpio": "天蝎",
    "sagittarius": "射手",
    "capricorn": "摩羯",
    "aquarius": "水瓶",
    "pisces": "双鱼",
}


ELEMENT_BY_SIGN = {
    "aries": "fire",
    "leo": "fire",
    "sagittarius": "fire",
    "taurus": "earth",
    "virgo": "earth",
    "capricorn": "earth",
    "gemini": "air",
    "libra": "air",
    "aquarius": "air",
    "cancer": "water",
    "scorpio": "water",
    "pisces": "water",
}


MODALITY_BY_SIGN = {
    "aries": "cardinal",
    "cancer": "cardinal",
    "libra": "cardinal",
    "capricorn": "cardinal",
    "taurus": "fixed",
    "leo": "fixed",
    "scorpio": "fixed",
    "aquarius": "fixed",
    "gemini": "mutable",
    "virgo": "mutable",
    "sagittarius": "mutable",
    "pisces": "mutable",
}


DOMICILE_RULERS = {
    "sun": ("leo",),
    "moon": ("cancer",),
    "mercury": ("gemini", "virgo"),
    "venus": ("taurus", "libra"),
    "mars": ("aries", "scorpio"),
    "jupiter": ("sagittarius", "pisces"),
    "saturn": ("capricorn", "aquarius"),
}


EXALTATION_SIGNS = {
    "sun": "aries",
    "moon": "taurus",
    "mercury": "virgo",
    "venus": "pisces",
    "mars": "capricorn",
    "jupiter": "cancer",
    "saturn": "libra",
}


def _opposite_sign(sign: str) -> str:
    return SIGNS[(SIGNS.index(sign) + 6) % 12]


RULER_BY_SIGN = {
    "aries": "mars",
    "taurus": "venus",
    "gemini": "mercury",
    "cancer": "moon",
    "leo": "sun",
    "virgo": "mercury",
    "libra": "venus",
    "scorpio": "mars",
    "sagittarius": "jupiter",
    "capricorn": "saturn",
    "aquarius": "saturn",
    "pisces": "jupiter",
}


EGYPTIAN_BOUNDS_BY_SIGN: dict[str, tuple[tuple[str, int, int], ...]] = {
    sign: tuple((str(lord), int(lo), int(hi)) for lord, lo, hi in rows)
    for sign, rows in cast(
        dict[str, list[tuple[str, int, int]]],
        load_package_json("reference", "astro_egyptian_bounds.json"),
    ).items()
}
