"""Shared Western chart point, label, bound, arc, and aspect-hit primitives."""

from __future__ import annotations

import math
from collections.abc import Mapping
from fractions import Fraction
from typing import Any

from fatebridge.core.astro.astrology_tables import (
    EGYPTIAN_BOUNDS_BY_SIGN,
    SIGN_LABELS_ZH,
    SIGNS,
)
from fatebridge.core.astro.geometry import (
    Angle,
    angular_separation_fraction,
    longitude_float,
    normalize_angle,
)
from fatebridge.core.astro.native_chart import NativePoint, NativeSubject
from fatebridge.core.astro.reference import PLANET_SWISSEPH_IDS
from fatebridge.utils.astro_vocab import (
    canonical_body_id,
    canonical_house_label,
    canonical_sign_id,
    engine_body_name,
)

TIMING_POINT_NAMES = [
    "sun",
    "moon",
    "mercury",
    "venus",
    "mars",
    "jupiter",
    "saturn",
    "ascendant",
    "midheaven",
]
TRANSIT_POINT_NAMES = [
    *TIMING_POINT_NAMES,
    "uranus",
    "neptune",
    "pluto",
]

# Maps canonical snake_case body/angle IDs to NativeSubject attribute keys.
POINT_ATTRIBUTE_NAMES = {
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
    "north_node": "mean_north_lunar_node",
    "ascendant": "ascendant",
    "midheaven": "medium_coeli",
    "descendant": "descendant",
    "imum_coeli": "imum_coeli",
    "house_1": "first_house",
    "house_2": "second_house",
    "house_3": "third_house",
    "house_4": "fourth_house",
    "house_5": "fifth_house",
    "house_6": "sixth_house",
    "house_7": "seventh_house",
    "house_8": "eighth_house",
    "house_9": "ninth_house",
    "house_10": "tenth_house",
    "house_11": "eleventh_house",
    "house_12": "twelfth_house",
}

SIGN_ABBREVIATIONS = {
    "ari": "aries",
    "tau": "taurus",
    "gem": "gemini",
    "can": "cancer",
    "leo": "leo",
    "vir": "virgo",
    "lib": "libra",
    "sco": "scorpio",
    "sag": "sagittarius",
    "cap": "capricorn",
    "aqu": "aquarius",
    "pis": "pisces",
}

PLANET_LABELS = {
    "sun": "太阳",
    "moon": "月亮",
    "mercury": "水星",
    "venus": "金星",
    "mars": "火星",
    "jupiter": "木星",
    "saturn": "土星",
    "uranus": "天王星",
    "neptune": "海王星",
    "pluto": "冥王星",
    "ascendant": "上升点",
    "midheaven": "天顶",
    "descendant": "下降点",
    "imum_coeli": "天底",
    "north_node": "北交点",
    "south_node": "南交点",
    "chiron": "凯龙星",
    "fortune": "幸运点",
    "spirit": "精神点",
    "eros": "爱神点",
}

HOUSE_NAME_TO_NUMBER = {
    "house_1": 1,
    "house_2": 2,
    "house_3": 3,
    "house_4": 4,
    "house_5": 5,
    "house_6": 6,
    "house_7": 7,
    "house_8": 8,
    "house_9": 9,
    "house_10": 10,
    "house_11": 11,
    "house_12": 12,
}

ASPECT_DEGREES = [
    ("conjunction", "合相", 0.0),
    ("sextile", "六合", 60.0),
    ("square", "刑", 90.0),
    ("trine", "拱", 120.0),
    ("opposition", "冲", 180.0),
]
# Degree -> (key, label) for O(1) aspect-meta lookup. ASPECT_DEGREES above stays
# the single source of truth; this index is derived from it once at import.
ASPECT_DEGREE_TO_META = {
    int(value): (key, label) for key, label, value in ASPECT_DEGREES
}
SWISSEPH_PLANET_IDS = {
    "sun": 0,
    "moon": 1,
    "mercury": 2,
    "venus": 3,
    "mars": 4,
    "jupiter": 5,
    "saturn": 6,
}


def normalize_sign_name(sign_name: str) -> str:
    return canonical_sign_id(sign_name)


def sign_label(sign_name: str) -> str:
    normalized = normalize_sign_name(sign_name)
    return f"{SIGN_LABELS_ZH.get(normalized, normalized)}座"


def planet_label(planet_name: str) -> str:
    canonical = canonical_body_id(planet_name)
    return PLANET_LABELS.get(canonical, planet_name)


def resolve_egyptian_bound(sign_name: str, degree_in_sign: float) -> dict[str, Any]:
    normalized_sign = normalize_sign_name(sign_name)
    for lord, start_degree, end_degree in EGYPTIAN_BOUNDS_BY_SIGN.get(
        normalized_sign, []
    ):
        if start_degree <= degree_in_sign < end_degree:
            return {
                "bound_lord": lord,
                "bound_lord_label": planet_label(lord),
                "segment_start_degree": round(start_degree, 4),
                "segment_end_degree": round(end_degree, 4),
            }
    raise ValueError("Egyptian bounds require a known sign and a degree in [0, 30)")


def house_number(house_name: str | None) -> int | None:
    if house_name is None:
        return None
    return HOUSE_NAME_TO_NUMBER.get(canonical_house_label(house_name))


def house_label(house_name: str | None) -> str | None:
    number = house_number(house_name)
    if number is None:
        return None
    return f"第{number}宫"


def swe_body_key(body: str) -> str:
    """Resolve canonical body ID to the key expected by PLANET_SWISSEPH_IDS / _swisseph_planet_state."""
    canonical = canonical_body_id(body)
    if canonical in PLANET_SWISSEPH_IDS:
        return canonical
    return engine_body_name(canonical)


def point_attribute_name(point_name: str) -> str:
    canonical = canonical_body_id(point_name)
    if canonical in POINT_ATTRIBUTE_NAMES:
        return POINT_ATTRIBUTE_NAMES[canonical]
    house_key = canonical_house_label(point_name)
    if house_key in POINT_ATTRIBUTE_NAMES:
        return POINT_ATTRIBUTE_NAMES[house_key]
    return canonical


def point_absolute_position(subject: NativeSubject, point_name: str) -> float:
    point = getattr(subject, point_attribute_name(point_name))
    return float(point.abs_pos)


def point_to_dict(point_name: str, point: NativePoint) -> dict[str, Any]:
    body_id = canonical_body_id(point_name)
    sign_name = normalize_sign_name(point.sign)
    house_name = point.house
    return {
        "id": body_id,
        "label_zh": planet_label(body_id),
        "sign": sign_name,
        "sign_zh": sign_label(sign_name),
        "degree_in_sign": float(point.position),
        "longitude": float(point.abs_pos),
        "house": house_number(house_name),
        "house_label": house_label(house_name),
        "retrograde": point.retrograde,
    }


def longitude_to_point_dict(point_name: str, absolute_degree: Angle) -> dict[str, Any]:
    body_id = canonical_body_id(point_name)
    if isinstance(absolute_degree, Fraction):
        sign_index, degree = divmod(absolute_degree % 360, 30)
        normalized_degree = longitude_float(absolute_degree)
        displayed_degree = float(degree)
        # Preserve ownership of whole-degree table intervals in the public record.
        if int(displayed_degree) != int(degree):
            displayed_degree = math.nextafter(displayed_degree, -math.inf)
    else:
        normalized_degree = normalize_angle(absolute_degree)
        sign_index = int(normalized_degree // 30)
        displayed_degree = normalized_degree % 30
    sign_name = SIGNS[sign_index]
    return {
        "id": body_id,
        "label_zh": planet_label(body_id),
        "sign": sign_name,
        "sign_zh": sign_label(sign_name),
        "degree_in_sign": displayed_degree,
        "longitude": normalized_degree,
    }


def source_arc_positions(
    natal_longitudes: Mapping[str, float],
    natal_source: float,
    progressed_source: float,
) -> tuple[Fraction, dict[str, Fraction]]:
    """Retain one source displacement through rotations and aspect decisions."""
    arc = (Fraction(progressed_source) - Fraction(natal_source)) % 360
    directed = {
        name: (Fraction(longitude) + arc) % 360
        for name, longitude in natal_longitudes.items()
    }
    return arc, directed


def _is_aspect_applying(
    source_lon: float,
    target_lon: float,
    aspect_degree: float,
    relative_speed: float,
) -> bool:
    """Return True when the aspect orb is decreasing under instantaneous relative speed."""
    if relative_speed == 0.0:
        return False
    delta = math.remainder(source_lon - target_lon, 360.0)
    separation = abs(delta)
    if separation == 0.0 or separation == 180.0 or separation == aspect_degree:
        return False
    d_sep_dt = relative_speed if delta > 0.0 else -relative_speed
    d_orb_dt = d_sep_dt if separation > aspect_degree else -d_sep_dt
    return d_orb_dt < 0.0


def collect_aspect_hits(
    *,
    source_longitudes: Mapping[str, Angle],
    target_longitudes: Mapping[str, Angle],
    orb_limit: float = 1.5,
    source_speeds: Mapping[str, float] | None = None,
    target_speeds: Mapping[str, float] | None = None,
) -> list[dict[str, Any]]:
    if not math.isfinite(orb_limit) or not 0 <= orb_limit <= 180:
        raise ValueError("Aspect orb must be finite and within 0..180 degrees")
    limit = Fraction(orb_limit)
    hits = []
    for source_name, source_longitude in source_longitudes.items():
        source_id = canonical_body_id(source_name)
        src_speed = (
            source_speeds.get(source_name, source_speeds.get(source_id))
            if source_speeds is not None
            else None
        )
        for target_name, target_longitude in target_longitudes.items():
            target_id = canonical_body_id(target_name)
            tgt_speed = (
                target_speeds.get(target_name, target_speeds.get(target_id, 0.0))
                if target_speeds is not None
                else 0.0
            )
            difference = angular_separation_fraction(source_longitude, target_longitude)
            for aspect_key, aspect_label_text, aspect_degree in ASPECT_DEGREES:
                orb = abs(difference - Fraction(aspect_degree))
                if orb <= limit:
                    hit: dict[str, Any] = {
                        "source": source_id,
                        "source_label": planet_label(source_id),
                        "target": target_id,
                        "target_label": planet_label(target_id),
                        "aspect": aspect_key,
                        "aspect_label": aspect_label_text,
                        "orb": float(orb),
                    }
                    if (
                        src_speed is not None
                        and math.isfinite(src_speed)
                        and math.isfinite(tgt_speed)
                    ):
                        hit["applying"] = _is_aspect_applying(
                            float(source_longitude),
                            float(target_longitude),
                            aspect_degree,
                            float(src_speed) - float(tgt_speed),
                        )
                    hits.append((orb, hit))
    hits.sort(key=lambda item: item[0])
    return [row for _, row in hits]
