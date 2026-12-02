"""Canonical snake_case house-system selection, without numerical geometry."""

from dataclasses import dataclass
from typing import Literal, TypedDict

OfflineHouseSystem = Literal[
    "whole_sign",
    "alcabitius",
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
    "alcabitius",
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
    "('whole_sign', 'alcabitius', 'regiomontanus', 'placidus', 'koch', 'vehlow_equal', "
    "'polich_page', 'sripati', 'equal_mc', 'equal')."
)
OFFLINE_HOUSE_CODE_NOTE = (
    " Explicit values must be a supported canonical offline snake_case house system name "
    "(whole_sign, alcabitius, regiomontanus, placidus, koch, vehlow_equal, polich_page, "
    "sripati, equal_mc, equal); numeric codes, single-letter codes and aliases are rejected."
)
GAUQUELIN_UNSUPPORTED_MESSAGE = "Gauquelin ('gauquelin') uses 36 clockwise sectors and is unavailable in the twelve-house interface."


class InvalidHouseSystemError(ValueError):
    """An explicit unknown selection cannot be replaced by a default chart."""


class InvalidHouseCodeError(ValueError):
    """Invalid offline house-system selection, distinct from a missing optional override."""


class UnsupportedGauquelinError(InvalidHouseSystemError):
    """A known 36-sector request must never become an unrelated 12-house chart."""


@dataclass(frozen=True, slots=True)
class HouseSystemSpec:
    """Single source of truth for one supported twelve-house system."""

    key: HouseSystem
    letter: str
    label_zh: str
    offline_code: int | None = None
    public_code: int | None = None
    swisseph_code: bytes | None = None

    @property
    def resolved_swisseph_code(self) -> bytes:
        return (
            self.swisseph_code
            if self.swisseph_code is not None
            else self.letter.encode("ascii")
        )


HOUSE_SYSTEM_SPECS: tuple[HouseSystemSpec, ...] = (
    HouseSystemSpec("whole_sign", "W", "整宫制", offline_code=0, public_code=0),
    HouseSystemSpec("alcabitius", "B", "Alcabitius", offline_code=1, public_code=1),
    HouseSystemSpec(
        "regiomontanus", "R", "Regiomontanus", offline_code=2, public_code=2
    ),
    HouseSystemSpec("placidus", "P", "Placidus", offline_code=3, public_code=3),
    HouseSystemSpec("koch", "K", "Koch", offline_code=4, public_code=4),
    HouseSystemSpec("vehlow_equal", "V", "Vehlow Equal", offline_code=5, public_code=5),
    HouseSystemSpec("polich_page", "T", "Polich Page", offline_code=6, public_code=6),
    HouseSystemSpec("sripati", "S", "Sripati", offline_code=7, public_code=7),
    HouseSystemSpec(
        "equal_mc", "D", "天顶为第10宫宫头的等宫制", offline_code=8, public_code=8
    ),
    HouseSystemSpec(
        "equal",
        "A",
        "等宫制（上升起点）",
        offline_code=9,
        public_code=None,
        swisseph_code=b"E",
    ),
    HouseSystemSpec("campanus", "C", "Campanus"),
    HouseSystemSpec("porphyry", "O", "Porphyry"),
    HouseSystemSpec("morinus", "M", "Morinus"),
    HouseSystemSpec("horizontal", "H", "Horizontal"),
    HouseSystemSpec("meridian", "X", "Meridian"),
    HouseSystemSpec("apc", "Y", "APC"),
    HouseSystemSpec("krusinski", "U", "Krusinski"),
    HouseSystemSpec("carter_poli_equatorial", "F", "Carter poli-equatorial"),
    HouseSystemSpec("sunshine", "I", "Sunshine"),
    HouseSystemSpec("sunshine_alternative", "i", "Sunshine/alt."),
    HouseSystemSpec("pullen_sd", "L", "Pullen SD"),
    HouseSystemSpec("equal_aries", "N", "Equal/1=Aries"),
    HouseSystemSpec("pullen_sr", "Q", "Pullen SR"),
)

HOUSE_SYSTEM_SPECS_BY_KEY: dict[HouseSystem, HouseSystemSpec] = {
    spec.key: spec for spec in HOUSE_SYSTEM_SPECS
}

HOUSE_SYSTEM_SPECS_BY_OFFLINE_CODE: dict[int, HouseSystemSpec] = {
    spec.offline_code: spec
    for spec in HOUSE_SYSTEM_SPECS
    if spec.offline_code is not None
}

# Internal Swiss Ephemeris letter -> (offline numeric code 0..8 or None, canonical key, Chinese label).
HOUSE_SYSTEM_LETTER_INFO: dict[str, tuple[int | None, HouseSystem, str]] = {
    spec.letter: (spec.public_code, spec.key, spec.label_zh)
    for spec in HOUSE_SYSTEM_SPECS
}

HOUSE_SYSTEM_NAME_TO_LETTER: dict[str, str] = {
    spec.key: spec.letter for spec in HOUSE_SYSTEM_SPECS
}

OFFLINE_HOUSE_SYSTEM_NAME_TO_CODE: dict[str, int] = {
    spec.key: spec.offline_code
    for spec in HOUSE_SYSTEM_SPECS
    if spec.offline_code is not None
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
    """Validate zodiac type strictly as canonical 'tropical' or 'sidereal'."""
    if value in ("tropical", "sidereal"):
        return value
    return value


def normalize_offline_zodiac_code(value: object) -> int:
    """Resolve a canonical zodiac type string ('tropical' -> 0, 'sidereal' -> 1)."""
    normalized = normalize_zodiac_type(value)
    if normalized == "tropical":
        return 0
    if normalized == "sidereal":
        return 1
    raise ValueError("zodiac_type must be 'tropical' or 'sidereal'")
