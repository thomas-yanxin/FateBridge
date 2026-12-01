"""Shared zodiac and dignity tables without chart or predictive dependencies.

Egyptian bounds retain the horosa data/dignities.js provenance and values.
"""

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

# Chaldean (slowest-first) traditional planetary order.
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


EGYPTIAN_BOUNDS_BY_SIGN = {
    "aries": [
        ("jupiter", 0.0, 6.0),
        ("venus", 6.0, 12.0),
        ("mercury", 12.0, 20.0),
        ("mars", 20.0, 25.0),
        ("saturn", 25.0, 30.0),
    ],
    "taurus": [
        ("venus", 0.0, 8.0),
        ("mercury", 8.0, 14.0),
        ("jupiter", 14.0, 22.0),
        ("saturn", 22.0, 27.0),
        ("mars", 27.0, 30.0),
    ],
    "gemini": [
        ("mercury", 0.0, 6.0),
        ("jupiter", 6.0, 12.0),
        ("venus", 12.0, 17.0),
        ("mars", 17.0, 24.0),
        ("saturn", 24.0, 30.0),
    ],
    "cancer": [
        ("mars", 0.0, 7.0),
        ("venus", 7.0, 13.0),
        ("mercury", 13.0, 19.0),
        ("jupiter", 19.0, 26.0),
        ("saturn", 26.0, 30.0),
    ],
    "leo": [
        ("jupiter", 0.0, 6.0),
        ("venus", 6.0, 11.0),
        ("saturn", 11.0, 18.0),
        ("mercury", 18.0, 24.0),
        ("mars", 24.0, 30.0),
    ],
    "virgo": [
        ("mercury", 0.0, 7.0),
        ("venus", 7.0, 17.0),
        ("jupiter", 17.0, 21.0),
        ("mars", 21.0, 28.0),
        ("saturn", 28.0, 30.0),
    ],
    "libra": [
        ("saturn", 0.0, 6.0),
        ("mercury", 6.0, 14.0),
        ("jupiter", 14.0, 21.0),
        ("venus", 21.0, 28.0),
        ("mars", 28.0, 30.0),
    ],
    "scorpio": [
        ("mars", 0.0, 7.0),
        ("venus", 7.0, 11.0),
        ("mercury", 11.0, 19.0),
        ("jupiter", 19.0, 24.0),
        ("saturn", 24.0, 30.0),
    ],
    "sagittarius": [
        ("jupiter", 0.0, 12.0),
        ("venus", 12.0, 17.0),
        ("mercury", 17.0, 21.0),
        ("saturn", 21.0, 26.0),
        ("mars", 26.0, 30.0),
    ],
    "capricorn": [
        ("mercury", 0.0, 7.0),
        ("jupiter", 7.0, 14.0),
        ("venus", 14.0, 22.0),
        ("saturn", 22.0, 26.0),
        ("mars", 26.0, 30.0),
    ],
    "aquarius": [
        ("mercury", 0.0, 7.0),
        ("venus", 7.0, 13.0),
        ("jupiter", 13.0, 20.0),
        ("mars", 20.0, 25.0),
        ("saturn", 25.0, 30.0),
    ],
    "pisces": [
        ("venus", 0.0, 12.0),
        ("jupiter", 12.0, 16.0),
        ("mercury", 16.0, 19.0),
        ("mars", 19.0, 28.0),
        ("saturn", 28.0, 30.0),
    ],
}
