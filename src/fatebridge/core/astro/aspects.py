"""Natal and directional relationship aspects, midpoints and antiscia."""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Any, Iterable

from fatebridge.core.astro import runtime
from fatebridge.core.astro.ephemeris import fast_swe_call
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
    PHYSICAL_BODIES,
    TRADITIONAL_PLANET_IDS,
)
from fatebridge.core.astro.relationship_geometry import midpoint_candidates_fraction

MODERN_SYNASTRY_IDS = frozenset(
    (*PHYSICAL_BODIES, "north_node", "ascendant", "midheaven")
)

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

    if aspect_name == "sextile":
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
    if items:
        from fatebridge.core.astro.western_points import _is_aspect_applying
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
            spd_a = first.get("longitude_speed")
            spd_b = second.get("longitude_speed")
            if (
                isinstance(spd_a, (int, float))
                and isinstance(spd_b, (int, float))
                and math.isfinite(float(spd_a))
                and math.isfinite(float(spd_b))
            ):
                fact["applying"] = _is_aspect_applying(
                    float(first["longitude"]),
                    float(second["longitude"]),
                    float(matched[2]),
                    float(spd_a) - float(spd_b),
                )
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


def _candidate_max_orb(
    source_id: str | None,
    target_id: str | None,
    aspect_name: str,
    orb: float,
    minor: bool,
) -> float:
    if minor:
        return min(orb, 2.0)
    if source_id and target_id:
        return _get_dynamic_orb(source_id, target_id, aspect_name, default_orb=orb)
    return orb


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
    if not math.isfinite(orb) or not 0 <= orb <= 180:
        raise ValueError("Aspect orb must be finite and within 0..180 degrees")
    if not isinstance(longitude_a, Fraction) and not isinstance(longitude_b, Fraction):
        if not math.isfinite(longitude_a) or not math.isfinite(longitude_b):
            raise ValueError("Angle must be finite")
        diff_f = abs((longitude_a - longitude_b) % 360.0)
        if diff_f > 180.0:
            diff_f = 360.0 - diff_f
        if not any(
            abs(diff_f - exact_angle)
            <= _candidate_max_orb(source_id, target_id, aspect_name, orb, minor) + 1e-9
            for aspect_name, exact_angle in candidates
        ):
            return None
    difference = angular_separation_fraction(longitude_a, longitude_b)
    matched: AspectMatch | None = None
    float_diff = float(difference)
    for aspect_name, exact_angle in candidates:
        dynamic_max_orb = _candidate_max_orb(
            source_id, target_id, aspect_name, orb, minor
        )
        if abs(float_diff - exact_angle) > dynamic_max_orb + 1e-9:
            continue
        current_orb = abs(difference - Fraction(exact_angle))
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
        if source_planet["id"] not in MODERN_SYNASTRY_IDS:
            continue

        matches: list[tuple[Fraction, dict[str, Any]]] = []
        for target_planet in target_planets:
            if target_planet["id"] not in MODERN_SYNASTRY_IDS:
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
        item for item in target_planets if item["id"] in MODERN_SYNASTRY_IDS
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
        if source_planet["id"] not in MODERN_SYNASTRY_IDS:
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
        if source_planet["id"] not in MODERN_SYNASTRY_IDS:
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


def _build_aspect_adjacency(
    by_id: dict[str, dict[str, Any]],
    aspects: Iterable[dict[str, Any]],
    minor_aspects: Iterable[dict[str, Any]],
) -> dict[str, dict[str, set[str]]]:
    adj: dict[str, dict[str, set[str]]] = {
        name: {pid: set() for pid in by_id}
        for name in ("trine", "sextile", "square", "opposition", "quincunx")
    }
    for row in (*aspects, *minor_aspects):
        kind = row.get("aspect")
        a, b = row.get("source"), row.get("target")
        if (
            isinstance(kind, str)
            and isinstance(a, str)
            and isinstance(b, str)
            and kind in adj
            and a in by_id
            and b in by_id
            and a != b
        ):
            adj[kind][a].add(b)
            adj[kind][b].add(a)
    return adj


def _detect_trines_and_kites(
    ids: list[str],
    by_id: dict[str, dict[str, Any]],
    adj: dict[str, dict[str, set[str]]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    grand_trines: list[dict[str, Any]] = []
    seen_trines: set[tuple[str, str, str]] = set()
    for a in ids:
        for b in sorted(adj["trine"][a]):
            if b <= a:
                continue
            for c in sorted(adj["trine"][a] & adj["trine"][b]):
                if c <= b or (a, b, c) in seen_trines:
                    continue
                tri = (a, b, c)
                seen_trines.add(tri)
                elements = sorted(
                    {str(by_id[p].get("element") or "") for p in tri} - {""}
                )
                grand_trines.append(
                    {
                        "bodies": list(tri),
                        "element": elements[0] if len(elements) == 1 else None,
                        "elements": elements,
                    }
                )
    kites: list[dict[str, Any]] = []
    for tri in sorted(seen_trines):
        tri_set = set(tri)
        for d in ids:
            if d in tri_set:
                continue
            for apex in tri:
                wings = sorted(p for p in tri if p != apex)
                if (
                    d in adj["opposition"][apex]
                    and d in adj["sextile"][wings[0]]
                    and d in adj["sextile"][wings[1]]
                ):
                    kites.append(
                        {
                            "bodies": sorted([*tri, d]),
                            "apex": apex,
                            "focus": d,
                            "wings": wings,
                        }
                    )
    return grand_trines, kites


def _detect_opposition_patterns(
    ids: list[str], adj: dict[str, dict[str, set[str]]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    t_squares: list[dict[str, Any]] = []
    opp_pairs: list[tuple[str, str]] = []
    for a in ids:
        for b in sorted(adj["opposition"][a]):
            if b <= a:
                continue
            opp_pairs.append((a, b))
            for apex in sorted(adj["square"][a] & adj["square"][b]):
                t_squares.append(
                    {
                        "bodies": sorted([a, b, apex]),
                        "apex": apex,
                        "opposition": [a, b],
                    }
                )
    grand_crosses: list[dict[str, Any]] = []
    seen_crosses: set[tuple[str, str, str, str]] = set()
    for idx, (a, c) in enumerate(opp_pairs):
        for b, d in opp_pairs[idx + 1 :]:
            if len({a, b, c, d}) < 4:
                continue
            if (
                b in adj["square"][a]
                and d in adj["square"][a]
                and b in adj["square"][c]
                and d in adj["square"][c]
            ):
                key = tuple(sorted((a, b, c, d)))
                if len(key) == 4 and key not in seen_crosses:
                    seen_crosses.add((key[0], key[1], key[2], key[3]))
                    grand_crosses.append(
                        {"bodies": list(key), "oppositions": [[a, c], [b, d]]}
                    )
    return t_squares, grand_crosses


def _detect_yods(
    ids: list[str], adj: dict[str, dict[str, set[str]]]
) -> list[dict[str, Any]]:
    return [
        {"bodies": sorted([a, b, apex]), "apex": apex, "base": [a, b]}
        for a in ids
        for b in sorted(adj["sextile"][a])
        if b > a
        for apex in sorted(adj["quincunx"][a] & adj["quincunx"][b])
    ]


def _detect_stelliums(physical: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_sign: dict[str, list[dict[str, Any]]] = {}
    for item in physical:
        sign = item.get("sign")
        if isinstance(sign, str) and sign:
            by_sign.setdefault(sign, []).append(item)
    stelliums: list[dict[str, Any]] = []
    for sign, group in by_sign.items():
        if len(group) >= 3:
            degrees = [float(item["degree_in_sign"]) for item in group]
            stelliums.append(
                {
                    "sign": sign,
                    "bodies": [str(item["id"]) for item in group],
                    "count": len(group),
                    "span_degrees": round(max(degrees) - min(degrees), 4),
                }
            )
    return stelliums


def detect_aspect_patterns(
    planets: Iterable[dict[str, Any]],
    aspects: Iterable[dict[str, Any]],
    minor_aspects: Iterable[dict[str, Any]] = (),
) -> dict[str, list[dict[str, Any]]]:
    """Detect Grand Trine, T-Square, Grand Cross, Yod, Kite, and Stellium."""
    physical = [item for item in planets if item.get("id") in PHYSICAL_BODIES]
    by_id = {item["id"]: item for item in physical}
    ids = sorted(by_id)
    adj = _build_aspect_adjacency(by_id, aspects, minor_aspects)
    grand_trines, kites = _detect_trines_and_kites(ids, by_id, adj)
    t_squares, grand_crosses = _detect_opposition_patterns(ids, adj)
    return {
        "grand_trines": grand_trines,
        "t_squares": t_squares,
        "grand_crosses": grand_crosses,
        "yods": _detect_yods(ids, adj),
        "kites": kites,
        "stelliums": _detect_stelliums(physical),
    }


def build_declination_aspects(
    planets: Iterable[dict[str, Any]], *, orb: float = 1.0
) -> list[dict[str, Any]]:
    """Compute natal declination parallels and contra-parallels within orb."""
    _checked_orb(orb)
    items = [
        item
        for item in planets
        if item.get("declination") is not None
        and math.isfinite(float(item["declination"]))
    ]
    hits: list[tuple[float, dict[str, Any]]] = []
    for idx, first in enumerate(items):
        d_a = float(first["declination"])
        for second in items[idx + 1 :]:
            d_b = float(second["declination"])
            diff_p = abs(d_a - d_b)
            diff_c = abs(d_a + d_b)
            if diff_p <= orb and (d_a * d_b >= 0 or diff_p <= diff_c):
                hits.append(
                    (
                        diff_p,
                        {
                            "source": first["id"],
                            "target": second["id"],
                            "aspect": "parallel",
                            "orb": round(diff_p, 4),
                        },
                    )
                )
            elif diff_c <= orb:
                hits.append(
                    (
                        diff_c,
                        {
                            "source": first["id"],
                            "target": second["id"],
                            "aspect": "contra_parallel",
                            "orb": round(diff_c, 4),
                        },
                    )
                )
    hits.sort(key=lambda row: (row[0], row[1]["source"], row[1]["target"]))
    return [row for _, row in hits]


def build_natal_antiscia(
    planets: Iterable[dict[str, Any]], *, orb: float = 1.5
) -> list[dict[str, Any]]:
    """Compute natal antiscia (solstice axis) and contra-antiscia contacts."""
    limit = _checked_orb(orb)
    limit_guard = float(limit) + 1e-9
    items = [item for item in planets if item.get("longitude") is not None]
    matched: list[tuple[Fraction, dict[str, Any]]] = []
    for idx, first in enumerate(items):
        lon_a = first["longitude"]
        is_frac_a = isinstance(lon_a, Fraction)
        lon_a_f = float(lon_a) if not is_frac_a else 0.0
        for second in items[idx + 1 :]:
            lon_b = second["longitude"]
            if not is_frac_a and not isinstance(lon_b, Fraction):
                lon_b_f = float(lon_b)
                if math.isfinite(lon_a_f) and math.isfinite(lon_b_f):
                    d1 = (lon_a_f - (180.0 - lon_b_f)) % 360.0
                    if d1 > 180.0:
                        d1 = 360.0 - d1
                    d2 = (lon_a_f + lon_b_f) % 360.0
                    if d2 > 180.0:
                        d2 = 360.0 - d2
                    if d1 > limit_guard and d2 > limit_guard:
                        continue
            target = angle_fraction(lon_b)
            for aspect_name, reference in (
                ("antiscia", 180 - target),
                ("contra_antiscia", -target),
            ):
                diff = angular_separation_fraction(lon_a, reference)
                if diff <= limit:
                    matched.append(
                        (
                            diff,
                            {
                                "source": first["id"],
                                "target": second["id"],
                                "aspect": aspect_name,
                                "orb": float(diff),
                            },
                        )
                    )
    matched.sort(key=lambda row: (row[0], row[1]["source"], row[1]["target"]))
    return [row for _, row in matched]


_LUNAR_PHASES: tuple[tuple[float, str, str], ...] = (
    (45.0, "new_moon", "新月"),
    (90.0, "waxing_crescent", "娥眉月"),
    (135.0, "first_quarter", "上弦月"),
    (180.0, "waxing_gibbous", "盈凸月"),
    (225.0, "full_moon", "满月"),
    (270.0, "waning_gibbous", "亏凸月"),
    (315.0, "last_quarter", "下弦月"),
    (360.0, "waning_crescent", "残月"),
)


def compute_lunar_phase(
    planets: Iterable[dict[str, Any]],
    *,
    julian_day_ut: float | None = None,
) -> dict[str, Any] | None:
    """Compute the 8-fold natal Sun-Moon phase from ecliptic longitudes and illumination."""
    by_id = {item.get("id"): item for item in planets}
    sun = by_id.get("sun")
    moon = by_id.get("moon")
    if not sun or not moon:
        return None
    elongation = (float(moon["longitude"]) - float(sun["longitude"])) % 360.0
    if elongation >= 360.0:
        elongation = 0.0
    phase_key, phase_zh = next(
        (key, label) for upper, key, label in _LUNAR_PHASES if elongation < upper
    )
    illumination: float | None = None
    illumination_source = "elongation_cosine_approximation"
    if julian_day_ut is not None and runtime.swe is not None:
        try:
            with runtime.preserve_ephemeris_path():
                pheno = fast_swe_call(
                    "pheno_ut",
                    float(julian_day_ut),
                    runtime.swe.MOON,
                    runtime.swe.FLG_SWIEPH,
                )
            frac = (
                pheno[1]
                if isinstance(pheno, (tuple, list)) and len(pheno) > 1
                else None
            )
            if isinstance(frac, (int, float)) and math.isfinite(float(frac)):
                illumination = round(float(frac), 6)
                illumination_source = "swisseph_pheno_ut"
        except runtime.native_ephemeris_errors():
            illumination = None
    if illumination is None:
        illumination = round((1.0 - math.cos(math.radians(elongation))) / 2.0, 4)
    return {
        "phase": phase_key,
        "phase_label_zh": phase_zh,
        "elongation_degrees": round(elongation, 4),
        "waxing": elongation < 180.0,
        "illumination_fraction": illumination,
        "illumination_source": illumination_source,
    }
