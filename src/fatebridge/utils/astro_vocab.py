"""Canonical snake_case astrology vocabulary types and identifier normalizers.

Pure stdlib + typing module shared across requests, contracts, and engines
without introducing any dependency on core/, services/, application/, or transports.
"""

from __future__ import annotations

import re
from typing import Literal

__all__ = [
    "CLASSICAL_PLANETS",
    "DIRECTIONS_8",
    "EXTRA_BODY_NAMES",
    "MODALITIES",
    "TRANSIT_BODY_NAMES",
    "WEEKDAYS",
    "WESTERN_ELEMENTS",
    "ZODIAC_SIGNS",
    "ZODIAC_TYPES",
    "ClassicalPlanet",
    "Direction8",
    "ExtraBodyName",
    "Modality",
    "TransitBodyName",
    "Weekday",
    "WesternElement",
    "ZodiacSign",
    "ZodiacType",
    "canonical_body_id",
    "canonical_element_id",
    "canonical_house_label",
    "canonical_karaka_id",
    "canonical_modality_id",
    "canonical_paksha_id",
    "canonical_sign_id",
    "canonical_varga_key",
    "canonical_weekday_id",
    "engine_body_name",
    "to_snake_key",
]

ZodiacType = Literal["tropical", "sidereal"]
ZodiacSign = Literal[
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
ClassicalPlanet = Literal[
    "sun",
    "moon",
    "mercury",
    "venus",
    "mars",
    "jupiter",
    "saturn",
]
TransitBodyName = Literal[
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
]
ExtraBodyName = Literal[
    "chiron",
    "lilith",
    "ceres",
    "pallas",
    "juno",
    "vesta",
    "true_node",
]
WesternElement = Literal["fire", "earth", "air", "water"]
Modality = Literal["cardinal", "fixed", "mutable"]
Weekday = Literal[
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]
Direction8 = Literal["n", "ne", "e", "se", "s", "sw", "w", "nw"]

ZODIAC_TYPES: tuple[ZodiacType, ...] = ("tropical", "sidereal")
ZODIAC_SIGNS: tuple[ZodiacSign, ...] = (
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
)
CLASSICAL_PLANETS: tuple[ClassicalPlanet, ...] = (
    "sun",
    "moon",
    "mercury",
    "venus",
    "mars",
    "jupiter",
    "saturn",
)
TRANSIT_BODY_NAMES: tuple[TransitBodyName, ...] = (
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
EXTRA_BODY_NAMES: tuple[ExtraBodyName, ...] = (
    "chiron",
    "lilith",
    "ceres",
    "pallas",
    "juno",
    "vesta",
    "true_node",
)
WESTERN_ELEMENTS: tuple[WesternElement, ...] = ("fire", "earth", "air", "water")
MODALITIES: tuple[Modality, ...] = ("cardinal", "fixed", "mutable")
WEEKDAYS: tuple[Weekday, ...] = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
DIRECTIONS_8: tuple[Direction8, ...] = ("n", "ne", "e", "se", "s", "sw", "w", "nw")

_BOUNDARY_ACRONYM_RE = re.compile(r"([A-Z]+)([A-Z][a-z])")
_BOUNDARY_LOWER_UPPER_RE = re.compile(r"([a-z])([A-Z])")
_BOUNDARY_DIGIT_WORD_RE = re.compile(r"([0-9])([A-Z][a-z])")
_SEPARATOR_RE = re.compile(r"[\s\-/]+")
_MULTI_UNDERSCORE_RE = re.compile(r"_+")
_COMPACT_RE = re.compile(r"[\s_\-/]+")
_HOUSE_NUM_RE = re.compile(r"^(?:house|h)?[\s_\-]?([1-9]|1[0-2])$")
_VARGA_RE = re.compile(r"^d[\s_\-]?([1-9][0-9]*)$")


def _compact_token(name: str) -> str:
    return _COMPACT_RE.sub("", name.strip()).casefold()


def to_snake_key(name: str) -> str:
    """Normalize an identifier to canonical ASCII snake_case.

    Already-snake_case keys are preserved verbatim.
    """
    text = name.strip()
    if not text:
        return ""
    text = _SEPARATOR_RE.sub("_", text)
    text = _BOUNDARY_ACRONYM_RE.sub(r"\1_\2", text)
    text = _BOUNDARY_LOWER_UPPER_RE.sub(r"\1_\2", text)
    text = _BOUNDARY_DIGIT_WORD_RE.sub(r"\1_\2", text)
    text = _MULTI_UNDERSCORE_RE.sub("_", text)
    return text.strip("_").lower()


_BODY_LOOKUP: dict[str, str] = {
    "sun": "sun",
    "moon": "moon",
    "mercury": "mercury",
    "venus": "venus",
    "mars": "mars",
    "jupiter": "jupiter",
    "saturn": "saturn",
    "uranus": "uranus",
    "neptune": "neptune",
    "pluto": "pluto",
    "earth": "earth",
    "northnode": "north_node",
    "southnode": "south_node",
    "truenode": "true_node",
    "meannode": "mean_node",
    "rahu": "rahu",
    "ketu": "ketu",
    "chiron": "chiron",
    "lilith": "lilith",
    "ceres": "ceres",
    "pallas": "pallas",
    "juno": "juno",
    "vesta": "vesta",
    "ascendant": "ascendant",
    "asc": "ascendant",
    "descendant": "descendant",
    "dsc": "descendant",
    "desc": "descendant",
    "midheaven": "midheaven",
    "mediumcoeli": "midheaven",
    "mc": "midheaven",
    "imumcoeli": "imum_coeli",
    "ic": "imum_coeli",
    "vertex": "vertex",
    "antivertex": "anti_vertex",
    "fortune": "fortune",
    "partoffortune": "fortune",
    "parsfortuna": "fortune",
    "spirit": "spirit",
    "partofspirit": "spirit",
    "parsspiritus": "spirit",
    "eros": "eros",
    "syzygy": "syzygy",
    "ariespoint": "aries_point",
}

_ENGINE_BODY_NAMES: dict[str, str] = {
    "sun": "Sun",
    "moon": "Moon",
    "mercury": "Mercury",
    "venus": "Venus",
    "mars": "Mars",
    "jupiter": "Jupiter",
    "saturn": "Saturn",
    "uranus": "Uranus",
    "neptune": "Neptune",
    "pluto": "Pluto",
    "earth": "Earth",
    "north_node": "North Node",
    "south_node": "South Node",
    "true_node": "True Node",
    "mean_node": "Mean Node",
    "rahu": "Rahu",
    "ketu": "Ketu",
    "chiron": "Chiron",
    "lilith": "Lilith",
    "ceres": "Ceres",
    "pallas": "Pallas",
    "juno": "Juno",
    "vesta": "Vesta",
    "ascendant": "Ascendant",
    "descendant": "Descendant",
    "midheaven": "Medium_Coeli",
    "imum_coeli": "Imum_Coeli",
    "vertex": "Vertex",
    "anti_vertex": "Anti-Vertex",
    "fortune": "Fortune",
    "spirit": "Spirit",
    "eros": "Eros",
    "syzygy": "Syzygy",
    "aries_point": "Aries Point",
}

_SIGN_LOOKUP: dict[str, ZodiacSign] = {
    "ari": "aries",
    "aries": "aries",
    "tau": "taurus",
    "taurus": "taurus",
    "gem": "gemini",
    "gemini": "gemini",
    "can": "cancer",
    "cancer": "cancer",
    "leo": "leo",
    "vir": "virgo",
    "virgo": "virgo",
    "lib": "libra",
    "libra": "libra",
    "sco": "scorpio",
    "scorpio": "scorpio",
    "sag": "sagittarius",
    "sagittarius": "sagittarius",
    "cap": "capricorn",
    "capricorn": "capricorn",
    "aqu": "aquarius",
    "aquarius": "aquarius",
    "pis": "pisces",
    "pisces": "pisces",
}

_ELEMENT_LOOKUP: dict[str, WesternElement] = {
    "fire": "fire",
    "earth": "earth",
    "air": "air",
    "water": "water",
}

_MODALITY_LOOKUP: dict[str, Modality] = {
    "cardinal": "cardinal",
    "fixed": "fixed",
    "mutable": "mutable",
}

_HOUSE_ORDINAL_LOOKUP: dict[str, str] = {
    "firsthouse": "house_1",
    "1sthouse": "house_1",
    "secondhouse": "house_2",
    "2ndhouse": "house_2",
    "thirdhouse": "house_3",
    "3rdhouse": "house_3",
    "fourthhouse": "house_4",
    "4thhouse": "house_4",
    "fifthhouse": "house_5",
    "5thhouse": "house_5",
    "sixthhouse": "house_6",
    "6thhouse": "house_6",
    "seventhhouse": "house_7",
    "7thhouse": "house_7",
    "eighthhouse": "house_8",
    "8thhouse": "house_8",
    "ninthhouse": "house_9",
    "9thhouse": "house_9",
    "tenthhouse": "house_10",
    "10thhouse": "house_10",
    "eleventhhouse": "house_11",
    "11thhouse": "house_11",
    "twelfthhouse": "house_12",
    "12thhouse": "house_12",
}

_WEEKDAY_LOOKUP: dict[str, Weekday] = {
    "mon": "monday",
    "monday": "monday",
    "tue": "tuesday",
    "tues": "tuesday",
    "tuesday": "tuesday",
    "wed": "wednesday",
    "wednesday": "wednesday",
    "thu": "thursday",
    "thur": "thursday",
    "thurs": "thursday",
    "thursday": "thursday",
    "fri": "friday",
    "friday": "friday",
    "sat": "saturday",
    "saturday": "saturday",
    "sun": "sunday",
    "sunday": "sunday",
}

_KARAKA_LOOKUP: dict[str, str] = {
    "ak": "ak",
    "amk": "amk",
    "bk": "bk",
    "mk": "mk",
    "pk": "pk",
    "gk": "gk",
    "dk": "dk",
}

_PAKSHA_LOOKUP: dict[str, str] = {
    "shukla": "shukla",
    "shuklapaksha": "shukla",
    "krishna": "krishna",
    "krishnapaksha": "krishna",
}


def canonical_body_id(name: str) -> str:
    """Normalize a celestial body, node, angle, or lot identifier to snake_case."""
    token = _compact_token(name)
    if token in _BODY_LOOKUP:
        return _BODY_LOOKUP[token]
    return to_snake_key(name)


def engine_body_name(canonical_id: str) -> str:
    """Map a canonical snake_case body ID back to internal engine TitleCase naming."""
    normalized = canonical_body_id(canonical_id)
    return _ENGINE_BODY_NAMES.get(normalized, canonical_id)


def canonical_sign_id(name: str) -> str:
    """Normalize a zodiac sign name or 3-letter abbreviation to snake_case."""
    token = _compact_token(name)
    if token in _SIGN_LOOKUP:
        return _SIGN_LOOKUP[token]
    return to_snake_key(name)


def canonical_element_id(name: str) -> str:
    """Normalize a Western classical element name to snake_case."""
    token = _compact_token(name)
    if token in _ELEMENT_LOOKUP:
        return _ELEMENT_LOOKUP[token]
    return to_snake_key(name)


def canonical_modality_id(name: str) -> str:
    """Normalize a Western zodiac modality name to snake_case."""
    token = _compact_token(name)
    if token in _MODALITY_LOOKUP:
        return _MODALITY_LOOKUP[token]
    return to_snake_key(name)


def canonical_house_label(name: str) -> str:
    """Normalize house labels ('First_House', 'House1', ...) to 'house_1'..'house_12'."""
    token = _compact_token(name)
    if token in _HOUSE_ORDINAL_LOOKUP:
        return _HOUSE_ORDINAL_LOOKUP[token]
    match = _HOUSE_NUM_RE.fullmatch(name.strip().casefold())
    if match is not None:
        return f"house_{int(match.group(1))}"
    return to_snake_key(name)


def canonical_weekday_id(name: str) -> str:
    """Normalize a weekday name to lowercase snake_case."""
    token = _compact_token(name)
    if token in _WEEKDAY_LOOKUP:
        return _WEEKDAY_LOOKUP[token]
    return to_snake_key(name)


def canonical_varga_key(name: str) -> str:
    """Normalize a Jyotish divisional chart key ('D1'..'D60') to 'd1'..'d60'."""
    match = _VARGA_RE.fullmatch(name.strip().casefold())
    if match is not None:
        return f"d{int(match.group(1))}"
    return to_snake_key(name)


def canonical_karaka_id(name: str) -> str:
    """Normalize a Jaimini Chara Karaka code ('AK', 'AmK', ...) to lowercase."""
    token = _compact_token(name)
    if token in _KARAKA_LOOKUP:
        return _KARAKA_LOOKUP[token]
    return to_snake_key(name)


def canonical_paksha_id(name: str) -> str:
    """Normalize a Vedic lunar fortnight ('Shukla'/'Krishna') to lowercase."""
    token = _compact_token(name)
    if token in _PAKSHA_LOOKUP:
        return _PAKSHA_LOOKUP[token]
    return to_snake_key(name)
