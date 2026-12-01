"""Natal and directional relationship aspects, midpoints and antiscia."""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Any, Iterable

from fatebridge.core.astro.geometry import (
    Angle,
    angle_fraction,
    angular_separation_fraction,
    longitude_float,
)
from fatebridge.core.astro.reference import (
    ASPECTS,
    DEFAULT_PLANET_ORBS,
    MINOR_ASPECTS,
    TRADITIONAL_PLANET_IDS,
)
from fatebridge.core.astro.relationship_geometry import midpoint_candidates_fraction

AspectMatch = tuple[str, Fraction, float, float, Fraction]


def _checked_orb(orb: float) -> Fraction:
    if not math.isfinite(orb) or not 0 <= orb <= 180:
        raise ValueError("Aspect orb must be finite and within 0..180 degrees")
    return Fraction(orb)


def _get_dynamic_orb(
    source_id: str, target_id: str, aspect_name: str, default_orb: float = 6.0
) -> float:
    orb_a = DEFAULT_PLANET_ORBS.get(source_id, default_orb)
    orb_b = DEFAULT_PLANET_ORBS.get(target_id, default_orb)
    base_orb = (orb_a + orb_b) / 2.0

    if aspect_name in {"sextile", "square"}:
        return base_orb * 0.8
    return base_orb


def _build_aspects_from_candidates(
    planets: Iterable[dict[str, Any]],
    candidates: list[tuple[str, float]],
    *,
    orb: float = 6.0,
    include_evidence: bool = False,
    minor: bool = False,
) -> list[dict[str, Any]]:
    _checked_orb(orb)
    items = list(planets)
    ranked: list[tuple[Fraction, dict[str, Any]]] = []
    for index, first in enumerate(items):
        for second in items[index + 1 :]:
            matched = _match_cross_aspect_fraction(
                first["longitude"],
                second["longitude"],
                orb=orb,
                source_id=first["id"],
                target_id=second["id"],
                candidates=candidates,
                minor=minor,
            )
            if matched is None:
                continue
            fact: dict[str, Any] = {
                "source": first["id"],
                "target": second["id"],
                "aspect": matched[0],
                "orb": float(matched[1]),
            }
            if include_evidence:
                fact.update(
                    {
                        "exact_angle": matched[2],
                        "orb_limit": matched[3],
                        "separation": float(matched[4]),
                        "rule_id": "fatebridge_modern_dynamic_orbs_v1",
                    }
                )
            ranked.append((matched[1], fact))
    ranked.sort(key=lambda row: (row[0], row[1]["source"], row[1]["target"]))
    return [fact for _, fact in ranked]


def _build_aspects(
    planets: Iterable[dict[str, Any]],
    orb: float = 6.0,
    *,
    include_evidence: bool = False,
) -> list[dict[str, Any]]:
    return _build_aspects_from_candidates(
        planets, ASPECTS, orb=orb, include_evidence=include_evidence, minor=False
    )


def _build_minor_aspects(
    planets: Iterable[dict[str, Any]],
    orb: float = 6.0,
    *,
    include_evidence: bool = False,
) -> list[dict[str, Any]]:
    return _build_aspects_from_candidates(
        planets, MINOR_ASPECTS, orb=orb, include_evidence=include_evidence, minor=True
    )


def _match_cross_aspect_fraction(
    longitude_a: Angle,
    longitude_b: Angle,
    orb: float = 4.0,
    source_id: str | None = None,
    target_id: str | None = None,
    *,
    candidates: list[tuple[str, float]] = ASPECTS,
    minor: bool = False,
) -> AspectMatch | None:
    _checked_orb(orb)
    difference = angular_separation_fraction(longitude_a, longitude_b)
    matched: AspectMatch | None = None
    for aspect_name, exact_angle in candidates:
        current_orb = abs(difference - Fraction(exact_angle))
        if minor:
            dynamic_max_orb = min(orb, 2.0)
        else:
            dynamic_max_orb = orb
            if source_id and target_id:
                dynamic_max_orb = _get_dynamic_orb(
                    source_id, target_id, aspect_name, default_orb=orb
                )

        if current_orb <= Fraction(dynamic_max_orb) and (
            matched is None or current_orb < matched[1]
        ):
            matched = (
                aspect_name,
                current_orb,
                exact_angle,
                dynamic_max_orb,
                difference,
            )

    return matched


def _build_directional_relative_aspects(
    source_planets: list[dict[str, Any]],
    target_planets: list[dict[str, Any]],
    orb: float = 4.0,
) -> list[dict[str, Any]]:
    _checked_orb(orb)
    grouped: list[dict[str, Any]] = []

    for source_planet in source_planets:
        if source_planet["id"] not in TRADITIONAL_PLANET_IDS:
            continue

        matches: list[tuple[Fraction, dict[str, Any]]] = []
        for target_planet in target_planets:
            if target_planet["id"] not in TRADITIONAL_PLANET_IDS:
                continue
            matched = _match_cross_aspect_fraction(
                source_planet["longitude"],
                target_planet["longitude"],
                orb=orb,
                source_id=source_planet["id"],
                target_id=target_planet["id"],
            )
            if matched is None:
                continue
            matches.append(
                (
                    matched[1],
                    {
                        "target": target_planet["id"],
                        "aspect": matched[0],
                        "orb": float(matched[1]),
                    },
                )
            )

        if not matches:
            continue

        grouped.append(
            {
                "id": source_planet["id"],
                "objects": [
                    row
                    for _, row in sorted(
                        matches, key=lambda item: (item[0], item[1]["target"])
                    )
                ],
            }
        )

    return grouped


def _flatten_directional_relative_aspects(
    grouped_aspects: list[dict[str, Any]],
    *,
    source_key: str,
    target_key: str,
) -> list[dict[str, Any]]:
    flattened: list[dict[str, Any]] = []
    for item in grouped_aspects:
        source_id = item.get("id")
        if not source_id:
            continue
        for target in item.get("objects", []):
            target_id = target.get("target")
            if not target_id:
                continue
            flattened.append(
                {
                    source_key: source_id,
                    target_key: target_id,
                    "aspect": target["aspect"],
                    "orb": target["orb"],
                }
            )
    return flattened


def _relative_midpoint_catalog_fraction(
    target_planets: list[dict[str, Any]],
) -> list[tuple[Fraction, dict[str, Any]]]:
    midpoint_bodies = [
        item for item in target_planets if item["id"] in TRADITIONAL_PLANET_IDS
    ]
    catalog: list[tuple[Fraction, dict[str, Any]]] = []
    for index, first in enumerate(midpoint_bodies):
        for second in midpoint_bodies[index + 1 :]:
            candidates = midpoint_candidates_fraction(
                first["longitude"], second["longitude"]
            )
            for midpoint_longitude in candidates:
                catalog.append(
                    (
                        midpoint_longitude,
                        {
                            "id_a": first["id"],
                            "id_b": second["id"],
                            "longitude": longitude_float(midpoint_longitude),
                            "antipodal_inputs": len(candidates) == 2,
                        },
                    )
                )
    return catalog


def _build_directional_relative_midpoints(
    source_planets: list[dict[str, Any]],
    target_planets: list[dict[str, Any]],
    orb: float = 3.0,
) -> dict[str, list[dict[str, Any]]]:
    _checked_orb(orb)
    target_midpoints = _relative_midpoint_catalog_fraction(target_planets)
    midpoint_hits: dict[str, list[dict[str, Any]]] = {}

    for source_planet in source_planets:
        if source_planet["id"] not in TRADITIONAL_PLANET_IDS:
            continue

        hits: list[tuple[Fraction, dict[str, Any]]] = []
        for exact_midpoint, midpoint in target_midpoints:
            matched = _match_cross_aspect_fraction(
                source_planet["longitude"], exact_midpoint, orb=orb
            )
            if matched is None:
                continue
            hits.append(
                (
                    matched[1],
                    {
                        "midpoint": midpoint,
                        "aspect": matched[0],
                        "orb": float(matched[1]),
                    },
                )
            )

        if hits:
            midpoint_hits[source_planet["id"]] = [
                row
                for _, row in sorted(
                    hits,
                    key=lambda item: (
                        item[0],
                        item[1]["midpoint"]["id_a"],
                        item[1]["midpoint"]["id_b"],
                    ),
                )
            ]

    return midpoint_hits


def _build_directional_relative_antiscia(
    source_planets: list[dict[str, Any]],
    target_planets: list[dict[str, Any]],
    *,
    contra: bool = False,
    orb: float = 3.0,
) -> list[dict[str, Any]]:
    limit = _checked_orb(orb)
    matched_items: list[tuple[Fraction, dict[str, Any]]] = []
    aspect_name = "contra_antiscia" if contra else "antiscia"

    for source_planet in source_planets:
        if source_planet["id"] not in TRADITIONAL_PLANET_IDS:
            continue

        for target_planet in target_planets:
            if target_planet["id"] not in TRADITIONAL_PLANET_IDS:
                continue
            target = angle_fraction(target_planet["longitude"])
            reference_longitude = -target if contra else 180 - target
            difference = angular_separation_fraction(
                source_planet["longitude"], reference_longitude
            )
            if difference > limit:
                continue
            matched_items.append(
                (
                    difference,
                    {
                        "source": source_planet["id"],
                        "target": target_planet["id"],
                        "aspect": aspect_name,
                        "orb": float(difference),
                    },
                )
            )

    return [
        row
        for _, row in sorted(
            matched_items,
            key=lambda item: (item[0], item[1]["source"], item[1]["target"]),
        )
    ]


def _count_directional_relative_midpoint_hits(
    midpoint_hits: dict[str, list[dict[str, Any]]],
) -> int:
    return sum(len(items) for items in midpoint_hits.values())
