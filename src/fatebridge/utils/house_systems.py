"""Canonical snake_case house-system selection, without numerical geometry."""

from typing import Literal, TypedDict

OfflineHouseSystem = Literal[
    "whole_sign",
    "alcabitus",
    "regiomontanus",
    "placidus",
    "koch",
    "vehlow_equal",
    "polich_page",
    "sripati",
    "equal_mc",
    "equal",
]

HouseSystem = Literal[
    "whole_sign",
    "alcabitus",
    "regiomontanus",
    "placidus",
    "koch",
    "vehlow_equal",
    "polich_page",
    "sripati",
    "equal_mc",
    "equal",
    "campanus",
    "porphyry",
    "morinus",
    "horizontal",
    "meridian",
    "apc",
    "krusinski",
    "carter_poli_equatorial",
    "sunshine",
    "sunshine_alternative",
    "pullen_sd",
    "equal_aries",
    "pullen_sr",
]

TWELVE_HOUSE_SYSTEM_NOTE = (
    " Explicit values must be a supported canonical snake_case house system name; "
    "numeric codes, single-letter Swiss codes, aliases, booleans and floats are rejected. "
    "Gauquelin ('gauquelin') uses 36 clockwise sectors and is unavailable here."
)
INVALID_HOUSE_SYSTEM_MESSAGE = (
    "house_system must be a supported canonical snake_case house system name "
    "(e.g. 'placidus', 'regiomontanus', 'whole_sign', 'koch', 'equal_mc', 'equal')."
)
INVALID_HOUSE_CODE_MESSAGE = (
    "house_system must be a supported canonical offline snake_case house system name "
    "('whole_sign', 'alcabitus', 'regiomontanus', 'placidus', 'koch', 'vehlow_equal', "
    "'polich_page', 'sripati', 'equal_mc', 'equal')."
)
OFFLINE_HOUSE_CODE_NOTE = (
    " Explicit values must be a supported canonical offline snake_case house system name "
    "(whole_sign, alcabitus, regiomontanus, placidus, koch, vehlow_equal, polich_page, "
    "sripati, equal_mc, equal); numeric codes, single-letter codes and aliases are rejected."
)
GAUQUELIN_UNSUPPORTED_MESSAGE = "Gauquelin ('gauquelin') uses 36 clockwise sectors and is unavailable in the twelve-house interface."


class InvalidHouseSystemError(ValueError):
    """An explicit unknown selection cannot be replaced by a default chart."""


class InvalidHouseCodeError(ValueError):
    """Invalid offline house-system selection, distinct from a missing optional override."""


class UnsupportedGauquelinError(InvalidHouseSystemError):
    """A known 36-sector request must never become an unrelated 12-house chart."""


# Internal Swiss Ephemeris letter -> (offline numeric code 0..8 or None, canonical key, Chinese label).
HOUSE_SYSTEM_LETTER_INFO: dict[str, tuple[int | None, HouseSystem, str]] = {
    "W": (0, "whole_sign", "整宫制"),
    "B": (1, "alcabitus", "Alcabitus"),
    "R": (2, "regiomontanus", "Regiomontanus"),
    "P": (3, "placidus", "Placidus"),
    "K": (4, "koch", "Koch"),
    "V": (5, "vehlow_equal", "Vehlow Equal"),
    "T": (6, "polich_page", "Polich Page"),
    "S": (7, "sripati", "Sripati"),
    "D": (8, "equal_mc", "天顶为第10宫宫头的等宫制"),
    "A": (None, "equal", "等宫制（上升起点）"),
    "C": (None, "campanus", "Campanus"),
    "O": (None, "porphyry", "Porphyry"),
    "M": (None, "morinus", "Morinus"),
    "H": (None, "horizontal", "Horizontal"),
    "X": (None, "meridian", "Meridian"),
    "Y": (None, "apc", "APC"),
    "U": (None, "krusinski", "Krusinski"),
    "F": (None, "carter_poli_equatorial", "Carter poli-equatorial"),
    "I": (None, "sunshine", "Sunshine"),
    "i": (None, "sunshine_alternative", "Sunshine/alt."),
    "L": (None, "pullen_sd", "Pullen SD"),
    "N": (None, "equal_aries", "Equal/1=Aries"),
    "Q": (None, "pullen_sr", "Pullen SR"),
}

HOUSE_SYSTEM_NAME_TO_LETTER: dict[str, str] = {
    key: letter for letter, (_, key, _) in HOUSE_SYSTEM_LETTER_INFO.items()
}

OFFLINE_HOUSE_SYSTEM_NAME_TO_CODE: dict[str, int] = {
    "whole_sign": 0,
    "alcabitus": 1,
    "regiomontanus": 2,
    "placidus": 3,
    "koch": 4,
    "vehlow_equal": 5,
    "polich_page": 6,
    "sripati": 7,
    "equal_mc": 8,
    "equal": 9,
}


class HouseSystemFields(TypedDict):
    house_system: HouseSystem
    house_system_code: int | None
    house_system_label_zh: str


def _resolve_house_identifier(value: object) -> str:
    if value == "gauquelin":
        raise UnsupportedGauquelinError(GAUQUELIN_UNSUPPORTED_MESSAGE)
    if not isinstance(value, str):
        raise InvalidHouseSystemError(INVALID_HOUSE_SYSTEM_MESSAGE)
    letter = HOUSE_SYSTEM_NAME_TO_LETTER.get(value)
    if letter is None:
        raise InvalidHouseSystemError(INVALID_HOUSE_SYSTEM_MESSAGE)
    return letter


def normalize_house_system(
    house_system: object, default: HouseSystem = "placidus"
) -> str:
    """Resolve a canonical snake_case house system name to its internal Swiss Ephemeris letter.

    Only a missing override (None) selects the default. Explicit non-canonical values
    (integers, single-letter Swiss codes, Chinese aliases, typos, bools, floats) raise
    InvalidHouseSystemError; 'gauquelin' raises UnsupportedGauquelinError.
    """
    resolved_default = _resolve_house_identifier(default)
    return (
        resolved_default
        if house_system is None
        else _resolve_house_identifier(house_system)
    )


def canonical_house_system_name(
    house_system: object, default: HouseSystem = "placidus"
) -> HouseSystem:
    """Validate and return the canonical snake_case house system key."""
    letter = normalize_house_system(house_system, default=default)
    return HOUSE_SYSTEM_LETTER_INFO[letter][1]


def house_system_name_for_letter(letter: str) -> HouseSystem:
    """Translate an internal Swiss Ephemeris single-letter house code to its canonical key."""
    info = HOUSE_SYSTEM_LETTER_INFO.get(letter)
    if info is None:
        raise InvalidHouseSystemError(INVALID_HOUSE_SYSTEM_MESSAGE)
    return info[1]


def house_system_fields(
    house_system: object, default: HouseSystem = "placidus"
) -> HouseSystemFields:
    """Describe a canonical house system uniformly across all surfaces."""
    letter = normalize_house_system(house_system, default=default)
    code, key, label_zh = HOUSE_SYSTEM_LETTER_INFO[letter]
    return {
        "house_system": key,
        "house_system_code": code,
        "house_system_label_zh": label_zh,
    }


def resolve_offline_house_code(value: object) -> int:
    """Resolve a canonical offline snake_case house system name to its internal 0..9 code."""
    if value == "gauquelin":
        raise UnsupportedGauquelinError(GAUQUELIN_UNSUPPORTED_MESSAGE)
    if not isinstance(value, str):
        raise InvalidHouseCodeError(INVALID_HOUSE_CODE_MESSAGE)
    code = OFFLINE_HOUSE_SYSTEM_NAME_TO_CODE.get(value)
    if code is None:
        raise InvalidHouseCodeError(INVALID_HOUSE_CODE_MESSAGE)
    return code


def normalize_zodiac_type(value: object) -> object:
    """Normalize zodiac type strings strictly to canonical 'tropical' or 'sidereal'."""
    if isinstance(value, str):
        token = value.strip().casefold()
        if token == "tropical":
            return "tropical"
        if token == "sidereal":
            return "sidereal"
    return value


def normalize_offline_zodiac_code(value: object) -> int:
    """Resolve a canonical zodiac type string ('tropical' -> 0, 'sidereal' -> 1)."""
    normalized = normalize_zodiac_type(value)
    if normalized == "tropical":
        return 0
    if normalized == "sidereal":
        return 1
    raise ValueError("zodiac_type must be 'tropical' or 'sidereal'")
