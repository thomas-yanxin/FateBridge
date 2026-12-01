"""Lilly's selected 1647 dignity table and directional reception conditions.

The p.104 heading says 'according to Ptolomy'; its cells are not the same
as Robbins' 1940 table. Keep this edition separate from both that table and
the Egyptian/Dorothean eclectic layer.
"""

from __future__ import annotations

from typing import Any, Iterable

from fatebridge.core.astro.geometry import Angle, angle_fraction, longitude_float

RULESET = "lilly_christian_astrology_1647_p104_112_v1"
SIGNS = (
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
DOMICILES = (
    "mars",
    "venus",
    "mercury",
    "moon",
    "sun",
    "mercury",
    "venus",
    "mars",
    "jupiter",
    "saturn",
    "saturn",
    "jupiter",
)
EXALTATIONS = {
    "sun": (0, 19),
    "moon": (1, 3),
    "jupiter": (3, 15),
    "mercury": (5, 15),
    "saturn": (6, 21),
    "mars": (9, 28),
    "venus": (11, 27),
}
PLANETS = frozenset(EXALTATIONS)
KINDS = ("rulership", "exaltation", "triplicity", "bound", "face")
# Cumulative endpoints manually read from Lilly p.104, not another edition.
TERMS = (
    (("jupiter", 6), ("venus", 14), ("mercury", 21), ("mars", 26), ("saturn", 30)),
    (("venus", 8), ("mercury", 15), ("jupiter", 22), ("saturn", 26), ("mars", 30)),
    (("mercury", 7), ("jupiter", 14), ("venus", 21), ("saturn", 25), ("mars", 30)),
    (("mars", 6), ("jupiter", 13), ("mercury", 20), ("venus", 27), ("saturn", 30)),
    (("saturn", 6), ("mercury", 13), ("venus", 19), ("jupiter", 25), ("mars", 30)),
    (("mercury", 7), ("venus", 13), ("jupiter", 18), ("saturn", 24), ("mars", 30)),
    (("saturn", 6), ("venus", 11), ("jupiter", 19), ("mercury", 24), ("mars", 30)),
    (("mars", 6), ("jupiter", 14), ("venus", 21), ("mercury", 27), ("saturn", 30)),
    (("jupiter", 8), ("venus", 14), ("mercury", 19), ("saturn", 25), ("mars", 30)),
    (("venus", 6), ("mercury", 12), ("jupiter", 19), ("mars", 25), ("saturn", 30)),
    (("saturn", 6), ("mercury", 12), ("venus", 20), ("jupiter", 25), ("mars", 30)),
    (("venus", 8), ("jupiter", 14), ("mercury", 20), ("mars", 26), ("saturn", 30)),
)
TRIPLICITIES = (
    ("sun", "jupiter"),
    ("venus", "moon"),
    ("saturn", "mercury"),
    ("mars", "mars"),
)
FACES = (
    ("mars", "sun", "venus"),
    ("mercury", "moon", "saturn"),
    ("jupiter", "mars", "sun"),
    ("venus", "mercury", "moon"),
    ("saturn", "jupiter", "mars"),
    ("sun", "venus", "mercury"),
    ("moon", "saturn", "jupiter"),
    ("mars", "sun", "venus"),
    ("mercury", "moon", "saturn"),
    ("jupiter", "mars", "sun"),
    ("venus", "mercury", "moon"),
    ("saturn", "jupiter", "mars"),
)


def dignity_at(planet: str, longitude: Angle, sect: str | None) -> dict[str, Any]:
    """Five positive dignities and separate debilities, at unrounded longitude.

    Exaltation dignity is sign-wide; the table's particular exaltation degree
    is recorded separately. Unspecified sect cannot become an invented night
    chart. Peregrine means no positive dignity, even when also fallen (p.112).
    """
    if planet not in PLANETS or sect not in {"day", "night", None}:
        raise ValueError(
            "Lilly dignity requires a traditional planet and explicit or unknown sect"
        )
    value = angle_fraction(longitude) % 360
    index, degree = int(value // 30), value % 30
    start = 0
    for term_lord, end in TERMS[index]:
        if degree < end:
            break
        start = end
    day, night = TRIPLICITIES[index % 4]
    triplicity = (
        day
        if sect == "day"
        else night if sect == "night" else day if day == night else None
    )
    triplicity_holds = (
        planet == triplicity
        if triplicity is not None
        else None if planet in {day, night} else False
    )
    exalted = next(
        (body for body, (sign, _) in EXALTATIONS.items() if sign == index), None
    )
    lords = {
        "rulership": DOMICILES[index],
        "exaltation": exalted,
        "triplicity": triplicity,
        "bound": term_lord,
        "face": FACES[index][int(degree // 10)],
    }
    holds: dict[str, bool | None] = {
        kind: planet == lord for kind, lord in lords.items()
    }
    holds["triplicity"] = triplicity_holds
    known = [kind for kind in KINDS if holds[kind] is True]
    unknown = [kind for kind in KINDS if holds[kind] is None]
    opposite = (index + 6) % 12
    debilities = []
    if DOMICILES[opposite] == planet:
        debilities.append("detriment")
    if EXALTATIONS[planet][0] == opposite:
        debilities.append("fall")
    return {
        "rule_id": RULESET,
        "status": "partial" if unknown else "computed",
        "id": planet,
        "longitude": longitude_float(value),
        "sign": SIGNS[index],
        "degree_in_sign": longitude_float(degree),
        "chart_sect": sect,
        "dignities": known,
        "unknown_dignities": unknown,
        "debilities": debilities,
        "peregrine": False if known else None if unknown else True,
        "lords": lords,
        "bound_start_degree": start,
        "bound_end_degree": end,
        "exaltation_degree_in_sign": EXALTATIONS[exalted][1] if exalted else None,
        "source_pages": [104, 105, 112],
        "boundary_policy": "Exact supplied longitude; half-open term/face/sign intervals; exaltation sign-wide, degree separately recorded",
    }


def reception(
    receiver: str,
    guest: str,
    guest_longitude: Angle,
    sect: str | None,
    *,
    allowed: Iterable[str] = KINDS,
) -> dict[str, Any]:
    """Receiver holds dignity at guest's place; do not reverse this direction."""
    if guest not in PLANETS or receiver == guest:
        raise ValueError(
            "Distinct traditional planets required for directional reception"
        )
    allowed = tuple(allowed)
    if not set(allowed) <= set(KINDS):
        raise ValueError("Unknown essential dignity")
    placement = dignity_at(receiver, guest_longitude, sect)
    held = [kind for kind in placement["dignities"] if kind in allowed]
    unknown = [kind for kind in placement["unknown_dignities"] if kind in allowed]
    return {
        "rule_id": RULESET,
        "receiver": receiver,
        "guest": guest,
        "guest_longitude": placement["longitude"],
        "guest_sign": placement["sign"],
        "chart_sect": sect,
        "allowed_dignities": list(allowed),
        "dignities": held,
        "unknown_dignities": unknown,
        "receives": True if held else None if unknown else False,
        "source_pages": [104, 105, 112],
    }


def pair_reception(
    first: str,
    first_longitude: Angle,
    second: str,
    second_longitude: Angle,
    sect: str | None,
) -> dict[str, Any]:
    if (
        first not in PLANETS
        or second not in PLANETS
        or sect not in {"day", "night", None}
    ):
        raise ValueError("Traditional planets and explicit or unknown sect required")
    angle_fraction(first_longitude)
    angle_fraction(second_longitude)
    if first == second:
        return {
            "rule_id": RULESET,
            "status": "same_body_not_bilateral",
            "directions": [],
            "mutual": None,
            "mutual_same_kind": [],
        }
    directions = [
        reception(first, second, second_longitude, sect),
        reception(second, first, first_longitude, sect),
    ]
    values = [row["receives"] for row in directions]
    return {
        "rule_id": RULESET,
        "status": "partial" if None in values else "computed",
        "directions": directions,
        "mutual": False if False in values else None if None in values else True,
        "mutual_same_kind": [
            kind
            for kind in KINDS
            if all(kind in row["dignities"] for row in directions)
        ],
    }
