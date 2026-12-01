"""Symbolic astrodice rules; never invent a degree, aspect or event time.

Duvendack documents the twelve faces; Ptolemy documents sign relationships.
FateBridge owns the synthesis policy, which is not an ancient dice method.
"""

from __future__ import annotations

import re
from typing import Any

from fatebridge.core.astro.astrology_tables import (
    DOMICILE_RULERS,
    ELEMENT_BY_SIGN,
    EXALTATION_SIGNS,
    MODALITY_BY_SIGN,
    RULER_BY_SIGN,
    SIGN_LABELS_ZH,
    SIGNS,
)
from fatebridge.core.astro.ptolemy import triplicity_assigned_rulers, triplicity_rulers
from fatebridge.core.classical_western import planet_sect
from fatebridge.utils.astro_vocab import canonical_body_id
from fatebridge.utils.coordinates import parse_geo_coordinate

METHOD_ID = "astrodice_symbolic_v7"
SIGN_RULESET = "ptolemy_ashmand_1822_signs"
EDITORIAL_RULESET = "fatebridge_astrodice_editorial_v7"
DETRIMENT_RULESET = "houlding_opposite_domicile_definition_v1"
HOUSE_RULESET = "lilly_1647_house_joys_v1"
TRIPLICITY_RULESET = "ptolemy_robbins_1940_symbolic_triangles_v2"
PLANET_SECT_RULESET = "ptolemy_robbins_1940_planet_sect_v1"
# Christian Astrology, 1647, pp. 51-56; these are joys, not sign dignities.
JOY_HOUSES = {
    "mercury": 1,
    "moon": 3,
    "venus": 5,
    "mars": 6,
    "sun": 9,
    "jupiter": 11,
    "saturn": 12,
}

PLANETS = (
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
    "north_node",
    "south_node",
)
PLANET_LABELS_ZH = dict(
    zip(
        PLANETS,
        (
            "太阳",
            "月亮",
            "水星",
            "金星",
            "火星",
            "木星",
            "土星",
            "天王星",
            "海王星",
            "冥王星",
            "北交点",
            "南交点",
        ),
    )
)
PLANET_GLYPHS = dict(
    zip(
        PLANETS,
        (
            "☉",
            "☽",
            "☿",
            "♀",
            "♂",
            "♃",
            "♄",
            "♅",
            "♆",
            "♇",
            "☊",
            "☋",
        ),
    )
)
SIGN_GLYPHS = dict(zip(SIGNS, "♈♉♊♋♌♍♎♏♐♑♒♓"))


def _key(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("必须提供实际骰面，不能使用默认骰面")
    return "".join(
        value.strip()
        .casefold()
        .replace("\ufe0f", "")
        .replace("\ufe0e", "")
        .replace("_", "")
        .replace("-", "")
        .split()
    )


def normalize_sign(value: Any) -> str:
    key = _key(value)
    for sign in SIGNS:
        if key in {
            _key(sign),
            SIGN_LABELS_ZH[sign],
            SIGN_LABELS_ZH[sign] + "座",
            SIGN_GLYPHS[sign],
        }:
            return sign
    raise ValueError("sign必须为十二星座名称、中文名或星座符号")


def normalize_planet(value: Any) -> str:
    key = _key(value)
    aliases = {
        "日": "sun",
        "月": "moon",
        "☾": "moon",
        "⯓": "pluto",
        "北交": "north_node",
        "南交": "south_node",
    }
    if key in aliases:
        return aliases[key]
    for planet in PLANETS:
        if key in {_key(planet), PLANET_LABELS_ZH[planet], PLANET_GLYPHS[planet]}:
            return planet
    raise ValueError("planet必须为日月、八颗行星或南北交点的名称、中文名或符号")


def normalize_house(value: Any) -> int:
    if type(value) is not int or not 0 <= value <= 11:
        raise ValueError("house必须为0..11的整数索引；实际第N宫传N-1，不可截断或钳制")
    return value


def validate_context(
    *,
    date: str | None,
    time: str | None,
    timezone: str | None,
    latitude: float | str | None,
    longitude: float | str | None,
) -> None:
    if date is None and time is None:
        if any(v is not None for v in (timezone, latitude, longitude)):
            raise ValueError(
                "附加天象盘需要同时提供date/time/timezone和经纬度；仅骰面解读请省略这些参数"
            )
        return
    if not all(isinstance(v, str) and v.strip() for v in (date, time, timezone)):
        raise ValueError("附加天象盘需要明确date/time/timezone，不能补默认时刻或时区")
    parsed_lat = parse_geo_coordinate(latitude, axis="latitude")
    parsed_lon = parse_geo_coordinate(longitude, axis="longitude")
    if parsed_lat is None or parsed_lon is None:
        raise ValueError("附加天象盘需要明确经纬度，不能补默认地点")
    assert isinstance(time, str)
    if (
        re.fullmatch(r"\d{1,2}:\d{1,2}(?::\d{1,2}(?:\.\d{1,6})?)?", time.strip())
        is None
    ):
        raise ValueError("time须为本地HH:MM[:SS[.微秒]]，时区单独通过timezone传入")


def sign_condition(planet: str, sign: str) -> dict[str, Any]:
    """Only sign-level facts: no degrees, sect, terms, faces or total score."""
    supported = planet in DOMICILE_RULERS
    domiciles = list(DOMICILE_RULERS[planet]) if supported else []
    exaltations = [EXALTATION_SIGNS[planet]] if supported else []
    definitions = [
        (
            "domicile",
            domiciles,
            SIGN_RULESET,
            "direct_sign_assignment",
        ),
        (
            "exaltation",
            exaltations,
            SIGN_RULESET,
            "direct_sign_assignment",
        ),
        (
            "detriment",
            [SIGNS[(SIGNS.index(s) + 6) % 12] for s in domiciles],
            DETRIMENT_RULESET,
            "opposite_domicile_definition",
        ),
        (
            "fall",
            [SIGNS[(SIGNS.index(s) + 6) % 12] for s in exaltations],
            SIGN_RULESET,
            "opposite_exaltation_explicit_in_source",
        ),
    ]
    evidence = [
        {
            "condition": name,
            "matched": sign in signs if supported else None,
            "basis_signs": signs if supported else [],
            "ruleset_id": ruleset,
            "derivation": derivation,
            "status": (
                "evaluated_sign_only" if supported else "outside_seven_planet_scope"
            ),
        }
        for name, signs, ruleset, derivation in definitions
    ]
    return {
        "status": "evaluated_sign_only" if supported else "outside_seven_planet_scope",
        "conditions": [row["condition"] for row in evidence if row["matched"] is True],
        "condition_evidence": evidence,
        "domicile_ruler": RULER_BY_SIGN[sign],
        "dispositor_status": (
            "self_symbolic" if RULER_BY_SIGN[sign] == planet else "not_in_roll"
        ),
        "unassessed": [
            "applied_triplicity_sect",
            "bound",
            "face",
            "sect",
            "degree",
            "aspects",
            "reception",
        ],
        "note": "仅按星座评估主要尊贵，不含游离与总尊贵分；自定位为符号关系，其他定位星未由本次骰面给出。",
    }


def house_condition(planet: str, house: int) -> dict[str, Any]:
    joy = JOY_HOUSES.get(planet)
    return {
        "status": (
            "evaluated_house_symbol_only"
            if joy is not None
            else "outside_seven_planet_scope"
        ),
        "joy_house_number": joy,
        "in_joy": house + 1 == joy if joy is not None else None,
        "ruleset_id": HOUSE_RULESET,
        "scope": "Dice house label only; symbolic joy check rather than observed planetary placement",
    }


def triplicity_condition(planet: str, sign: str) -> dict[str, Any]:
    """Keep both conditional relationships; the roll has no astronomical sect."""
    rulers = {
        sect: {
            role: canonical_body_id(ruler) if isinstance(ruler, str) else ruler
            for role, ruler in triplicity_rulers(sign, sect).items()
        }
        for sect in ("day", "night")
    }
    assigned = [canonical_body_id(r) for r in triplicity_assigned_rulers(sign)]
    supported = planet in DOMICILE_RULERS

    def conditional_role(rule: dict[str, Any]) -> str:
        if not supported:
            return "outside_seven_planet_scope"
        if planet == rule["primary"]:
            return "primary"
        if planet == rule["co_ruler"]:
            return "co_ruler"
        return "assigned_not_selected" if planet in assigned else "not_assigned"

    roles = {sect: conditional_role(rule) for sect, rule in rulers.items()}
    return {
        "status": (
            "conditional_sect_not_in_roll"
            if supported
            else "outside_seven_planet_scope"
        ),
        "ruleset_id": TRIPLICITY_RULESET,
        "sect": None,
        "assigned_rulers": assigned,
        "in_assigned_group": planet in assigned if supported else None,
        "roles_by_sect": roles,
        "rulers_by_sect": rulers,
        "matches_by_sect": {
            sect: planet in assignment.values() if supported else None
            for sect, assignment in rulers.items()
        },
        "match_definition": "selected_primary_or_explicit_co_ruler_under_named_sect",
        "scope": "Overall triangle assignment and conditional day/night roles; sect is not transferred from optional sky context",
    }


def planet_sect_condition(planet: str) -> dict[str, Any]:
    """I.7 natural assignment is not the unobserved chart's day/night sect.

    Mercury requires a solar phase absent from the dice. Neither its house
    label nor a separate optional sky chart supplies that symbolic-roll fact.
    """
    supported = planet in DOMICILE_RULERS
    return {
        "status": (
            "conditional_on_solar_phase_not_in_roll"
            if planet == "mercury"
            else (
                "natural_assignment_without_chart_sect"
                if supported
                else "outside_seven_planet_scope"
            )
        ),
        "ruleset_id": PLANET_SECT_RULESET,
        "natural_sect": planet_sect(planet, None),
        "assignments_by_solar_phase": (
            {
                "morning_star": planet_sect(planet, "oriental"),
                "evening_star": planet_sect(planet, "occidental"),
            }
            if planet == "mercury"
            else {}
        ),
        "solar_phase": None,
        "applied_chart_sect": None,
        "matches_chart_sect": None,
        "scope": "I.7 natural planet sect assignment only; chart sect and solar phase are not supplied by the dice",
    }


def build_symbolic_evidence(planet: str, sign: str, house: int) -> dict[str, Any]:
    condition = sign_condition(planet, sign)
    house_number = house + 1
    start = (SIGNS.index(sign) - house) % 12
    ring: list[dict[str, Any]] = [
        {
            "house": i + 1,
            "sign": SIGNS[(start + i) % 12],
            "domicile_ruler": RULER_BY_SIGN[SIGNS[(start + i) % 12]],
        }
        for i in range(12)
    ]
    details: dict[str, Any] = {
        "house_number": house_number,
        "planet_kind": (
            "lunar_node"
            if planet in {"north_node", "south_node"}
            else (
                "luminary"
                if planet in {"sun", "moon"}
                else "dwarf_planet" if planet == "pluto" else "planet"
            )
        ),
        "element": ELEMENT_BY_SIGN[sign],
        "modality": MODALITY_BY_SIGN[sign],
        "house_group": ("angular", "succedent", "cadent")[house % 3],
        "sign_condition": condition,
        "house_condition": house_condition(planet, house),
        "triplicity_condition": triplicity_condition(planet, sign),
        "planet_sect_condition": planet_sect_condition(planet),
        "symbolic_house_ring": ring,
        "houses_ruled_by_rolled_planet": [
            row["house"] for row in ring if row["domicile_ruler"] == planet
        ],
    }
    return {
        "method_id": METHOD_ID,
        "symbolic_details": details,
        "validation": {
            "calendar": "not_applicable_to_symbolic_roll",
        },
    }
