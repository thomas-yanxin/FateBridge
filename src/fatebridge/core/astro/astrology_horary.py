"""
FateBridge 卜卦 (horary) evidence calculation.

The chart belongs to the question's recorded instant. Native TT motion supplies
lunar sign-exit events and finite seven-planet histories. Instantaneous geometry,
event-epoch reception and named source conditions retain their respective
verification states under the selected Lilly 1647 method.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from fractions import Fraction
from functools import partial
from typing import Any

from fatebridge.core.astro.astrology_events import (
    FileContext,
    build_ephemeris_source_identity,
)
from fatebridge.core.astro.astrology_tables import CHALDEAN_ORDER, RULER_BY_SIGN, SIGNS
from fatebridge.core.astro.event_reference import (
    reference_qualification,
    unresolved_ascendant,
    unresolved_houses,
)
from fatebridge.core.astro.geometry import angular_separation_fraction, normalize_angle
from fatebridge.core.astro.horary_conditions import evaluate_lilly_conditions
from fatebridge.core.astro.horary_events import native_planetary_events
from fatebridge.core.astro.horary_motion import (
    first_lunar_contact,
    native_lunar_contacts,
)
from fatebridge.core.astro.lilly import dignity_at
from fatebridge.core.astro.lilly_fortitude_inputs import collect_fortitude_inputs
from fatebridge.core.astro.lilly_fortitudes import evaluate_fortitudes
from fatebridge.core.astro.lilly_fortune import evaluate_fortune
from fatebridge.core.astro.lilly_house_assignment import (
    assign_from_cusps,
    subject_cusps,
)
from fatebridge.core.astro.lilly_houses import house_condition
from fatebridge.core.astro.lilly_orbs import (
    DEFAULT_ORB_PROFILE,
    orb_receipt,
    pair_radius,
)
from fatebridge.core.astro.lilly_radicality import evaluate_radicality
from fatebridge.core.astro.lilly_radicality_inputs import collect_radicality_hour
from fatebridge.core.astro.lilly_rays import METHOD_ID as LILLY_SIGN_RAYS_METHOD
from fatebridge.core.astro.lilly_rays import directed_sign_relationship
from fatebridge.core.astro.western_points import (
    house_number,
    normalize_sign_name,
    planet_label,
    point_absolute_position,
    sign_label,
)
from fatebridge.core.classical_western import _aspect_phase, build_almuten_figuris
from fatebridge.utils.house_systems import (
    house_system_name_for_letter,
    normalize_zodiac_type,
)


def _subject_house_system(subject: Any) -> str | None:
    raw = getattr(subject, "houses_system_identifier", None)
    if isinstance(raw, str) and raw:
        return house_system_name_for_letter(raw)
    return None


TRADITIONAL_PLANETS = list(CHALDEAN_ORDER)

PTOLEMAIC_ASPECTS: list[tuple[str, str, float]] = [
    ("conjunction", "合", 0.0),
    ("sextile", "六合", 60.0),
    ("square", "刑", 90.0),
    ("trine", "拱", 120.0),
    ("opposition", "冲", 180.0),
]

HOUSE_BY_CATEGORY: dict[str, int] = {
    "general": 1,
    "wealth": 2,
    "family": 3,
    "property": 4,
    "marriage": 7,
    "lawsuit": 7,
    "theft": 7,
    "travel": 9,
    "career": 10,
    "hope": 11,
    "enemy": 12,
}
CATEGORY_LABELS_ZH: dict[str, str] = {
    "general": "综合",
    "wealth": "财物",
    "family": "兄弟/亲属",
    "property": "房产/田宅",
    "marriage": "婚姻/感情",
    "lawsuit": "官非/对手",
    "theft": "失物/盗贼",
    "travel": "旅行",
    "career": "事业/职位",
    "hope": "愿望",
    "enemy": "私敌",
}

HOUSE_ATTRIBUTES = [
    "first_house",
    "second_house",
    "third_house",
    "fourth_house",
    "fifth_house",
    "sixth_house",
    "seventh_house",
    "eighth_house",
    "ninth_house",
    "tenth_house",
    "eleventh_house",
    "twelfth_house",
]

PLANET_ATTRIBUTES: dict[str, str] = {
    "sun": "sun",
    "moon": "moon",
    "mercury": "mercury",
    "venus": "venus",
    "mars": "mars",
    "jupiter": "jupiter",
    "saturn": "saturn",
}


def _aspect_orb(
    planet_a: str, planet_b: str, orb_profile: str = DEFAULT_ORB_PROFILE
) -> float:
    return float(pair_radius(planet_a, planet_b, orb_profile))


def _planet_state(subject: Any, planet: str) -> dict[str, Any]:
    point = getattr(subject, PLANET_ATTRIBUTES[planet])
    longitude = normalize_angle(float(point.abs_pos))
    essential = dignity_at(planet, longitude, _chart_sect(subject))
    sign = essential["sign"]
    raw_speed = getattr(point, "speed", None)
    speed = None if raw_speed is None else float(raw_speed)
    if speed is not None and not math.isfinite(speed):
        raise ValueError("Horary longitude speed must be finite or unknown")
    occupied = house_number(getattr(point, "house", None))
    assignment = assign_from_cusps(
        longitude,
        subject_cusps(subject),
        native_occupied_house=occupied,
        house_system=_subject_house_system(subject),
        zodiac_type=getattr(subject, "zodiac_type", None),
    )
    assigned = assignment.get("assigned_house")
    return {
        "house": assigned if assigned is not None else occupied,
        "geometric_house": occupied,
        "house_assignment": assignment,
        "house_condition": house_condition(
            occupied,
            _subject_house_system(subject),
            getattr(subject, "zodiac_type", None),
        ),
        "id": planet,
        "label_zh": planet_label(planet),
        "sign": sign,
        "sign_zh": sign_label(sign),
        "degree_in_sign": longitude % 30.0,
        "longitude": longitude,
        "longitude_speed": speed,
        "retrograde": None if speed is None else speed < 0.0,
        "dignities": essential["dignities"],
        "essential_condition": essential,
    }


def _chart_sect(subject: Any) -> str | None:
    value = getattr(subject, "is_diurnal", None)
    return "day" if value is True else "night" if value is False else None


def _degree_aspect_candidate(
    state_a: dict[str, Any],
    state_b: dict[str, Any],
    *,
    orb_profile: str = DEFAULT_ORB_PROFILE,
) -> dict[str, Any] | None:
    """Select the existing unsigned degree/orb candidate, without phase calls."""
    lon_a, lon_b = state_a["longitude"], state_b["longitude"]
    orb_limit = _aspect_orb(state_a["id"], state_b["id"], orb_profile)
    separation = angular_separation_fraction(lon_a, lon_b)

    for key, label, angle in PTOLEMAIC_ASPECTS:
        orb = abs(separation - Fraction(angle))
        if orb > Fraction(orb_limit):
            continue
        return {
            "aspect": key,
            "aspect_label": label,
            "angle": angle,
            "orb": float(orb),
            "orb_limit": orb_limit,
            "orb_profile": orb_profile,
            "separation": float(separation),
        }
    return None


def _applying_aspect(
    state_a: dict[str, Any],
    state_b: dict[str, Any],
    *,
    orb_profile: str = DEFAULT_ORB_PROFILE,
) -> dict[str, Any] | None:
    """Existing within-orb candidate and instantaneous real-speed phase."""
    candidate = _degree_aspect_candidate(state_a, state_b, orb_profile=orb_profile)
    if candidate is None:
        return None
    phase = _aspect_phase(
        state_a["longitude"],
        state_a["longitude_speed"],
        state_b["longitude"],
        state_b["longitude_speed"],
        candidate["angle"],
    )
    return {
        **candidate,
        "applying": {"applying": True, "separating": False}.get(phase),
        "phase": phase,
    }


def _house_sign(subject: Any, house_number: int) -> str:
    cusp = getattr(subject, HOUSE_ATTRIBUTES[house_number - 1])
    return normalize_sign_name(getattr(cusp, "sign", ""))


def _moon_void_of_course(
    moon_state: dict[str, Any],
    other_states: list[dict[str, Any]],
    *,
    physical_motion: dict[str, Any] | None = None,
    orb_profile: str = DEFAULT_ORB_PROFILE,
) -> dict[str, Any]:
    """
    Report the declared strict-future longitude-contact query before ingress.

    Keep its physical events and current orb context separate from the source's
    unresolved application/orb variants. Missing motion remains unknown.
    """
    others = {state["id"]: state for state in other_states}
    if physical_motion is None:
        physical_motion = {
            "status": "unavailable",
            "method_id": "native_tt_lunar_contacts_before_ingress_v1",
            "constant_velocity_projection": False,
            "void_of_course": None,
            "contacts": [],
            "unavailable_reason": "Native lunar-event evidence was not supplied",
        }
    for contact in physical_motion["contacts"]:
        contact["other_label"] = others[contact["other"]]["label_zh"]
        exact_orb = abs(
            angular_separation_fraction(
                moon_state["longitude"], others[contact["other"]]["longitude"]
            )
            - Fraction(contact["angle"])
        )
        contact["orb"] = float(exact_orb)
        contact["orb_limit"] = _aspect_orb("moon", contact["other"], orb_profile)
        contact["orb_profile"] = orb_profile
        contact["inside_current_orb"] = exact_orb <= Fraction(contact["orb_limit"])
    first, ordered, _ = first_lunar_contact(physical_motion)
    return {
        "void_of_course": physical_motion["void_of_course"],
        "degrees_left_in_sign": physical_motion.get("degrees_left_in_sign"),
        "next_aspect": first if ordered else None,
        "motion_basis": physical_motion,
    }


def _extract_source_models(source: object) -> dict[str, str]:
    if not isinstance(source, Mapping):
        return {}
    by_factor = source.get("by_factor")
    if not isinstance(by_factor, Mapping):
        return {}
    models: dict[str, str] = {}
    for body, row in by_factor.items():
        if isinstance(row, Mapping) and row.get("model"):
            models[str(body)] = str(row["model"])
    return models


def _extract_file_contexts(source: object) -> FileContext:
    if not isinstance(source, Mapping):
        return ()
    files = source.get("files")
    if not isinstance(files, list | tuple):
        return ()
    contexts: list[tuple[str, float, float, int]] = []
    for row in files:
        if not isinstance(row, Mapping) or not row.get("filename"):
            continue
        start = row.get("start_julian_day_tt", row.get("start_julian_day_tdb", 0.0))
        end = row.get("end_julian_day_tt", row.get("end_julian_day_tdb", 0.0))
        contexts.append(
            (
                str(row["filename"]),
                float(start),
                float(end),
                int(row.get("de_number", 0)),
            )
        )
    return tuple(contexts)


def _horary_ephemeris_source_identity(
    subject: Any, event_history: Mapping[str, Any]
) -> dict[str, Any]:
    raw_basis = getattr(subject, "calculation_basis", None)
    basis: Mapping[str, Any] = raw_basis if isinstance(raw_basis, Mapping) else {}
    chart_source = basis.get("physical_ephemeris_source")
    event_source = event_history.get("physical_ephemeris_source")
    chart_models = _extract_source_models(chart_source)
    event_models = _extract_source_models(event_source)
    planetary_models = chart_models or event_models

    file_contexts = _extract_file_contexts(chart_source) or _extract_file_contexts(
        event_source
    )
    earth_rotation = basis.get("earth_rotation")
    earth_rotation_model: str | None = None
    if isinstance(earth_rotation, Mapping) and earth_rotation.get("method"):
        earth_rotation_model = str(earth_rotation["method"])
    elif basis.get("time_scale"):
        earth_rotation_model = str(basis["time_scale"])

    zodiac = getattr(subject, "zodiac_type", None)
    normalized_zodiac = (
        normalize_zodiac_type(zodiac) if isinstance(zodiac, str) else None
    )
    frame = (
        "sidereal_lahiri"
        if normalized_zodiac == "sidereal"
        else "tropical_true_ecliptic_of_date"
    )
    engine_backend = (
        str(basis["engine_backend"])
        if basis.get("engine_backend")
        else ("swisseph_api" if event_models else "synthetic_subject")
    )
    event_summary: str | None = None
    if event_models:
        unique_event_models = set(event_models.values())
        event_summary = (
            next(iter(unique_event_models))
            if len(unique_event_models) == 1
            else "mixed"
        )
    elif event_history.get("status") == "unavailable":
        event_summary = "unavailable"

    consistent: bool | None = None
    if chart_models and event_models:
        consistent = {p: chart_models.get(p) for p in TRADITIONAL_PLANETS} == {
            p: event_models.get(p) for p in TRADITIONAL_PLANETS
        }

    return build_ephemeris_source_identity(
        planetary_models,
        planetary_time_scale="TT",
        angles_time_scale=(
            "UT1"
            if (
                basis.get("julian_day_ut1") is not None
                or earth_rotation_model
                or getattr(subject, "first_house", None) is not None
            )
            else None
        ),
        earth_rotation_model=earth_rotation_model,
        apparent_position_mode="geocentric_apparent",
        frame=frame,
        engine_backend=engine_backend,
        derived_points=["ascendant", "midheaven", "descendant", "imum_coeli"],
        file_contexts=file_contexts,
        event_search_backend=event_summary,
        consistent_with_chart_ephemeris=consistent,
    )


def _antiscia_contacts(
    states: dict[str, dict[str, Any]],
    asc_longitude: float | None = None,
    orb: float = 1.5,
) -> list[dict[str, Any]]:
    points: dict[str, float] = {
        name: float(state["longitude"]) for name, state in states.items()
    }
    if asc_longitude is not None:
        points["ascendant"] = float(asc_longitude)
    names = list(points)
    hits: list[dict[str, Any]] = []
    for idx, body_a in enumerate(names):
        lon_a = points[body_a]
        antiscion_a = (180.0 - lon_a) % 360.0
        contra_a = (360.0 - lon_a) % 360.0
        for body_b in names[idx + 1 :]:
            lon_b = points[body_b]
            orb_anti = abs(math.remainder(antiscion_a - lon_b, 360.0))
            if orb_anti <= orb:
                hits.append(
                    {
                        "source": body_a,
                        "target": body_b,
                        "aspect": "antiscia",
                        "orb": round(orb_anti, 4),
                    }
                )
            orb_contra = abs(math.remainder(contra_a - lon_b, 360.0))
            if orb_contra <= orb:
                hits.append(
                    {
                        "source": body_a,
                        "target": body_b,
                        "aspect": "contra_antiscia",
                        "orb": round(orb_contra, 4),
                    }
                )
    return hits


def _direct_ingress_and_intervening_info(
    lilly_conditions: dict[str, Any] | None,
) -> tuple[bool | None, int, bool]:
    """Inspect event_paths for direct contact sign-ingress order, intervening hits, and sequence verification."""
    event_paths = (lilly_conditions or {}).get("event_paths") or {}
    direct_path = next(
        (
            p
            for p in (event_paths.get("paths") or [])
            if isinstance(p, dict) and p.get("mode") == "direct"
        ),
        None,
    )
    if not isinstance(direct_path, dict):
        return None, 0, True
    future = direct_path.get("future_contact")
    transitions = direct_path.get("transitions") or []
    intervening = direct_path.get("intervening_contacts") or []
    seq_unverified = direct_path.get("sequence_conditions_satisfied") is not True
    bracket = future.get("root_bracket_tt") if isinstance(future, dict) else None
    if not isinstance(bracket, list | tuple) or not bracket or bracket[0] is None:
        return None, len(intervening), seq_unverified
    future_start = bracket[0]
    future_end = bracket[1] if len(bracket) >= 2 else None
    ingress_before = False
    ingress_overlaps_or_unknown = False
    for transition in transitions:
        if not isinstance(transition, dict) or transition.get("kind") != "ingress":
            continue
        t_bracket = transition.get("root_bracket_tt")
        if (
            not isinstance(t_bracket, list | tuple)
            or len(t_bracket) < 2
            or t_bracket[0] is None
            or t_bracket[1] is None
        ):
            ingress_overlaps_or_unknown = True
            continue
        if t_bracket[1] < future_start:
            ingress_before = True
        elif future_end is None or t_bracket[0] <= future_end:
            ingress_overlaps_or_unknown = True
    if ingress_before:
        before_ingress: bool | None = False
    elif ingress_overlaps_or_unknown:
        before_ingress = None
    else:
        before_ingress = True
    return before_ingress, len(intervening), seq_unverified


def _path_sequence_truth(
    row: dict[str, Any],
) -> tuple[bool | None, list[str], list[str]]:
    """Evaluate strict Kleene 3-valued truth and collect unverified/refuted codes for one path."""
    conds = [c for c in (row.get("conditions") or []) if isinstance(c, dict)]
    cond_values = [c.get("passed") for c in conds]
    unverified_codes = [
        str(c["code"]) for c in conds if c.get("passed") is None and c.get("code")
    ]
    refuted_codes = [
        str(c["code"]) for c in conds if c.get("passed") is False and c.get("code")
    ]
    explicit_seq = row.get("sequence_conditions_satisfied")
    if explicit_seq is False or False in cond_values:
        return False, unverified_codes, refuted_codes
    if explicit_seq is None or None in cond_values:
        return None, unverified_codes, refuted_codes
    return True, unverified_codes, refuted_codes


def _compact_event_path_summary(
    paths: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    event_path_summary: list[dict[str, Any]] = []
    for ep in paths:
        fc = ep.get("future_contact")
        compact_fc = (
            {
                "bodies": fc.get("bodies"),
                "aspect": fc.get("aspect"),
                "julian_day_tt": fc.get("julian_day_tt"),
                "datetime_utc": fc.get("datetime_utc"),
            }
            if isinstance(fc, dict)
            else {}
        )
        event_path_summary.append(
            {
                "mode": ep.get("mode"),
                "actors": ep.get("actors"),
                "status": ep.get("status"),
                "sequence_conditions_satisfied": ep.get(
                    "sequence_conditions_satisfied"
                ),
                "future_contact": compact_fc,
                "transitions_count": len(ep.get("transitions") or []),
                "intervening_contacts_count": len(ep.get("intervening_contacts") or []),
            }
        )
    return event_path_summary


def _classify_perfection_routes(
    paths: list[dict[str, Any]],
    obstructions: list[str],
    before_ingress: bool | None,
    intervening_count: int,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[str],
]:
    unverified_conditions: list[str] = []
    verified_routes: list[dict[str, Any]] = []
    candidate_routes: list[dict[str, Any]] = []
    refuted_routes: list[dict[str, Any]] = []
    for row in paths:
        mode = row.get("mode")
        actors = list(row.get("actors") or [])
        seq_sat, path_unverified, path_refuted = _path_sequence_truth(row)
        for code in path_unverified:
            if code not in unverified_conditions:
                unverified_conditions.append(code)
        if mode == "direct":
            has_contact = row.get("future_contact") is not None
            route_entry: dict[str, Any] = {
                "mode": mode,
                "actors": actors,
                "has_future_contact": has_contact,
                "unverified_conditions": path_unverified,
                "refuted_conditions": path_refuted,
            }
            if seq_sat is False or obstructions:
                refuted_routes.append(route_entry)
            elif (
                seq_sat is True
                and has_contact
                and before_ingress is True
                and intervening_count == 0
            ):
                verified_routes.append(route_entry)
            else:
                candidate_routes.append(route_entry)
        elif mode in {"translation", "collection"}:
            has_contact = (
                row.get("future_contact") is not None
                if mode == "translation"
                else bool(row.get("collection_contacts"))
            )
            route_entry = {
                "mode": mode,
                "actors": actors,
                "has_future_contact": has_contact,
                "unverified_conditions": path_unverified,
                "refuted_conditions": path_refuted,
            }
            if seq_sat is False:
                refuted_routes.append(route_entry)
            elif seq_sat is True and has_contact:
                verified_routes.append(route_entry)
            else:
                candidate_routes.append(route_entry)
    return verified_routes, candidate_routes, refuted_routes, unverified_conditions


def _resolve_perfection_status(
    *,
    querent_planet: str,
    quesited_planet: str,
    moon_map: dict[str, Any],
    ep_status: Any,
    paths: list[dict[str, Any]],
    obstructions: list[str],
    before_ingress: bool | None,
    intervening_count: int,
    verified_routes: list[dict[str, Any]],
    candidate_routes: list[dict[str, Any]],
    unverified_conditions: list[str],
) -> tuple[str, list[str]]:
    if querent_planet == quesited_planet:
        voc = moon_map.get("void_of_course")
        return (
            "same_ruler_unverified" if voc is None else "same_ruler",
            ["co_significator_moon"] if voc is False else [],
        )
    if ep_status == "unavailable" or (not paths and ep_status != "computed_conditions"):
        return "unavailable", []
    if verified_routes:
        primary = verified_routes[0]["mode"]
        status = (
            "perfected_direct_before_ingress"
            if primary == "direct"
            else f"perfected_{primary}"
        )
        return status, list(dict.fromkeys(r["mode"] for r in verified_routes))
    contact_candidates = [r for r in candidate_routes if r.get("has_future_contact")]
    if contact_candidates:
        primary = contact_candidates[0]["mode"]
        if primary == "direct":
            if before_ingress is False:
                return "post_ingress_contact_unverified", []
            if before_ingress is None:
                return "direct_ingress_unverified", []
            if intervening_count > 0:
                return "direct_contact_with_intervening_unverified", []
            return "candidate_direct_unverified", []
        return f"candidate_{primary}_unverified", []
    if obstructions:
        return f"obstructed_{obstructions[0]}", []
    if (
        ep_status == "computed_conditions"
        and not candidate_routes
        and not unverified_conditions
        and paths
    ):
        return "no_perfection", []
    if ep_status == "computed_conditions":
        return "unverified_no_contact_in_window", []
    return "unavailable", []


def _summarize_perfection(
    querent_planet: str,
    quesited_planet: str,
    lilly_conditions: dict[str, Any] | None,
    moon_voc: dict[str, Any] | None,
) -> dict[str, Any]:
    conditions_map = lilly_conditions or {}
    moon_map = moon_voc or {}
    event_paths = conditions_map.get("event_paths") or {}
    ep_status = event_paths.get("status")
    paths = [ep for ep in (event_paths.get("paths") or []) if isinstance(ep, dict)]
    obstructions = [
        name
        for name, key in (
            ("prohibition", "prohibition_patterns"),
            ("refranation", "refranation_patterns"),
            ("frustration", "frustration_patterns"),
        )
        if event_paths.get(key)
    ]
    before_ingress, intervening_count, seq_unverified = (
        _direct_ingress_and_intervening_info(conditions_map)
    )
    verified_routes, candidate_routes, refuted_routes, unverified_conditions = (
        _classify_perfection_routes(
            paths, obstructions, before_ingress, intervening_count
        )
    )
    status, perfection_routes = _resolve_perfection_status(
        querent_planet=querent_planet,
        quesited_planet=quesited_planet,
        moon_map=moon_map,
        ep_status=ep_status,
        paths=paths,
        obstructions=obstructions,
        before_ingress=before_ingress,
        intervening_count=intervening_count,
        verified_routes=verified_routes,
        candidate_routes=candidate_routes,
        unverified_conditions=unverified_conditions,
    )
    return {
        "before_ingress": before_ingress,
        "intervening_contacts_count": intervening_count,
        "sequence_conditions_unverified": seq_unverified,
        "verified_routes": verified_routes,
        "candidate_routes": candidate_routes,
        "refuted_routes": refuted_routes,
        "unverified_conditions": unverified_conditions,
        "principal_reception": conditions_map.get("principal_reception"),
        "event_path_summary": _compact_event_path_summary(paths),
        "status": status,
        "perfection_routes": perfection_routes,
        "obstructions": obstructions,
    }


def _resolve_quesited_house(
    category: str,
    quesited_house: int | None,
    turned_from_house: int | None,
    turned_house: int | None,
) -> int:
    base_house = (
        quesited_house if quesited_house is not None else HOUSE_BY_CATEGORY[category]
    )
    if turned_from_house is not None and turned_house is not None:
        return ((turned_from_house - 1 + turned_house - 1) % 12) + 1
    if turned_house is not None:
        return ((base_house - 1 + turned_house - 1) % 12) + 1
    if turned_from_house is not None:
        return ((turned_from_house - 1 + base_house - 1) % 12) + 1
    return base_house


def _build_horary_almuten(
    states: dict[str, dict[str, Any]],
    fortune: Any,
    sect: str | None,
    *,
    asc_point: dict[str, Any] | None = None,
) -> dict[str, Any]:
    is_day: bool | None = True if sect == "day" else False if sect == "night" else None
    points: dict[str, Any] = {
        "sun": {
            "sign": states["sun"]["sign"],
            "degree_in_sign": states["sun"]["degree_in_sign"],
        },
        "moon": {
            "sign": states["moon"]["sign"],
            "degree_in_sign": states["moon"]["degree_in_sign"],
        },
    }
    if asc_point is not None:
        points["ascendant"] = asc_point
    if (
        isinstance(fortune, Mapping)
        and fortune.get("sign")
        and fortune.get("degree_in_sign") is not None
    ):
        points["fortune"] = {
            "sign": fortune["sign"],
            "degree_in_sign": fortune["degree_in_sign"],
        }
    return build_almuten_figuris(points, is_day)


def _validate_horary_request(category: str, quesited_house: int | None) -> None:
    if category not in HOUSE_BY_CATEGORY:
        raise ValueError("不支持的卜卦类别；生死与临床判断不开放")
    if quesited_house is not None and (
        isinstance(quesited_house, bool) or not 1 <= quesited_house <= 12
    ):
        raise ValueError("quesited_house 须为 1 至 12 的整数")


def _assemble_horary_payload(
    *,
    category: str,
    quesited_house: int,
    turned_from_house: int | None,
    turned_house: int | None,
    asc_sign: str,
    asc_degree: float,
    asc_longitude: float,
    querent_state: dict[str, Any],
    quesited_state: dict[str, Any],
    moon_state: dict[str, Any],
    sign_relationship: dict[str, Any],
    states: dict[str, dict[str, Any]],
    fortitudes: dict[str, Any],
    fortune: dict[str, Any],
    chart_almuten: dict[str, Any],
    radicality: dict[str, Any],
    moon_voc: dict[str, Any],
    perfection_summary: dict[str, Any],
    event_history: dict[str, Any],
    lilly_conditions: dict[str, Any],
    selected_orbs: dict[str, Any],
    calculation_basis: Any,
    source_identity: dict[str, Any],
) -> dict[str, Any]:
    return {
        "system": "horary",
        "system_label": "卜卦证据",
        "category": category,
        "category_label": CATEGORY_LABELS_ZH[category],
        "quesited_house": quesited_house,
        "turned_from_house": turned_from_house,
        "turned_house": turned_house,
        "ascendant": {
            "id": "ascendant",
            "label_zh": "上升点",
            "sign": asc_sign,
            "sign_zh": sign_label(asc_sign),
            "degree_in_sign": asc_degree,
            "longitude": asc_longitude,
        },
        "significators": {
            "querent": {"ruled_house": 1, **querent_state},
            "quesited": {"ruled_house": quesited_house, **quesited_state},
            "moon_co_significator": moon_state,
            "directed_sign_relationship": sign_relationship,
        },
        "planets": states,
        "fortitudes": fortitudes,
        "fortune": fortune,
        "chart_almuten": chart_almuten,
        "antiscia_contacts": _antiscia_contacts(states, asc_longitude=asc_longitude),
        "radicality": radicality,
        "moon": {
            "sign": moon_state["sign"],
            "sign_zh": moon_state["sign_zh"],
            "longitude_speed": moon_state["longitude_speed"],
            **moon_voc,
        },
        "perfection": {
            **perfection_summary,
            "event_history": event_history,
            "lilly_conditions": lilly_conditions,
        },
        "rule_profile": {
            "rule_id": "horary_lilly_consideration_review_v10",
            "sign_relationship_policy": LILLY_SIGN_RAYS_METHOD,
            "source_edition": "William Lilly, Christian Astrology, London 1647",
            "orb_table": selected_orbs,
            "contact_status": perfection_summary["status"],
        },
        "calculation_basis": calculation_basis,
        "ephemeris_source_identity": source_identity,
        "backend_convention": {},
    }


def build_horary_payload(
    subject: Any,
    *,
    category: str,
    quesited_house: int | None = None,
    orb_profile: str = DEFAULT_ORB_PROFILE,
    radicality_context: dict[str, Any] | None = None,
    clock_basis: str = "civil",
    turned_from_house: int | None = None,
    turned_house: int | None = None,
) -> dict[str, Any]:
    """Build horary chart facts, lunar motion, radicality, fortitudes, and perfection."""
    _validate_horary_request(category, quesited_house)
    selected_orbs = orb_receipt(orb_profile)
    phase = partial(_applying_aspect, orb_profile=orb_profile)
    quesited_house = _resolve_quesited_house(
        category, quesited_house, turned_from_house, turned_house
    )
    sect = _chart_sect(subject)
    house_system = _subject_house_system(subject)
    zodiac_type = getattr(subject, "zodiac_type", None)
    states = {planet: _planet_state(subject, planet) for planet in TRADITIONAL_PLANETS}
    fortitudes = evaluate_fortitudes(
        states,
        sect,
        collect_fortitude_inputs(subject),
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    moon_state = states["moon"]
    asc_longitude = normalize_angle(point_absolute_position(subject, "ascendant"))
    fortune = evaluate_fortune(
        asc_longitude,
        states,
        fortitudes["physical_inputs"],
        cusps=subject_cusps(subject),
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    asc_sign = SIGNS[int(Fraction(asc_longitude) // 30)]
    asc_degree = asc_longitude % 30.0
    querent_planet = RULER_BY_SIGN[asc_sign]
    quesited_sign = (
        asc_sign if quesited_house == 1 else _house_sign(subject, quesited_house)
    )
    quesited_planet = RULER_BY_SIGN[quesited_sign]
    querent_state = states[querent_planet]
    quesited_state = states[quesited_planet]
    others_for_moon = [states[p] for p in TRADITIONAL_PLANETS if p != "moon"]
    motion = (
        native_lunar_contacts(subject)
        if getattr(subject, "julian_day_tt", None) is not None
        else None
    )
    moon_voc = _moon_void_of_course(
        moon_state, others_for_moon, physical_motion=motion, orb_profile=orb_profile
    )
    radicality = evaluate_radicality(
        asc_longitude,
        states,
        moon_voc,
        collect_radicality_hour(subject, clock_basis=clock_basis),
        seventh_sign=_house_sign(subject, 7) or None,
        quesited_house=quesited_house,
        sect=sect,
        context=radicality_context,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    event_history = native_planetary_events(subject)
    lilly_conditions = evaluate_lilly_conditions(
        states,
        querent_planet,
        quesited_planet,
        sect,
        phase,
        lunar_motion=motion,
        zodiac_type=zodiac_type,
        event_history=event_history,
    )
    perfection_summary = _summarize_perfection(
        querent_planet, quesited_planet, lilly_conditions, moon_voc
    )
    dwelling = lilly_conditions.get("p126_127_dwelling")
    if isinstance(dwelling, dict):
        if dwelling.get("prior_lunar_contact") is None:
            dwelling["prior_lunar_contact"] = {}
        if dwelling.get("next_lunar_contact") is None:
            dwelling["next_lunar_contact"] = {}
    degree_candidate = _degree_aspect_candidate(
        querent_state, quesited_state, orb_profile=orb_profile
    )
    sign_relationship = directed_sign_relationship(
        querent_planet,
        querent_state["longitude"],
        quesited_planet,
        quesited_state["longitude"],
        selected_degree_aspect=(
            degree_candidate["aspect"] if degree_candidate else None
        ),
        zodiac_type=zodiac_type,
    )
    chart_almuten = _build_horary_almuten(
        states,
        fortune,
        sect,
        asc_point={"sign": asc_sign, "degree_in_sign": asc_degree},
    )
    raw_basis = getattr(subject, "calculation_basis", None)
    source_identity = _horary_ephemeris_source_identity(subject, event_history)
    calculation_basis = (
        {**raw_basis, "ephemeris_source_identity": source_identity}
        if isinstance(raw_basis, dict)
        else raw_basis
    )
    payload = _assemble_horary_payload(
        category=category,
        quesited_house=quesited_house,
        turned_from_house=turned_from_house,
        turned_house=turned_house,
        asc_sign=asc_sign,
        asc_degree=asc_degree,
        asc_longitude=asc_longitude,
        querent_state=querent_state,
        quesited_state=quesited_state,
        moon_state=moon_state,
        sign_relationship=sign_relationship,
        states=states,
        fortitudes=fortitudes,
        fortune=fortune,
        chart_almuten=chart_almuten,
        radicality=radicality,
        moon_voc=moon_voc,
        perfection_summary=perfection_summary,
        event_history=event_history,
        lilly_conditions=lilly_conditions,
        selected_orbs=selected_orbs,
        calculation_basis=calculation_basis,
        source_identity=source_identity,
    )
    if unresolved_ascendant(subject):
        _qualify_unresolved_reference(
            payload, subject, radicality_context=radicality_context
        )
    return payload


def _qualify_unresolved_reference(
    payload: dict[str, Any],
    subject: Any,
    *,
    radicality_context: dict[str, Any] | None,
) -> None:
    """Retain formal replay without promoting an arbitrary ASC to a judgement."""
    dependent_houses = unresolved_houses(subject)
    backend = {
        key: payload[key]
        for key in [
            "ascendant",
            "significators",
            "planets",
            "fortune",
            "fortitudes",
            "chart_almuten",
            "antiscia_contacts",
            "radicality",
            "perfection",
        ]
    }
    house_system = _subject_house_system(subject)
    zodiac_type = getattr(subject, "zodiac_type", None)
    sect = _chart_sect(subject)
    states = {}
    for name, original in payload["planets"].items():
        state = dict(original)
        if dependent_houses:
            state.update(
                house=None,
                geometric_house=None,
                house_assignment=assign_from_cusps(
                    state["longitude"],
                    None,
                    house_system=house_system,
                    zodiac_type=zodiac_type,
                ),
                house_condition=house_condition(None, house_system, zodiac_type),
            )
        states[name] = state
    physical = payload["fortitudes"]["physical_inputs"]
    payload["planets"] = states
    payload["fortitudes"] = evaluate_fortitudes(
        states, sect, physical, house_system=house_system, zodiac_type=zodiac_type
    )
    payload["fortune"] = evaluate_fortune(
        None,
        states,
        physical,
        cusps=None if dependent_houses else subject_cusps(subject),
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    payload["chart_almuten"] = _build_horary_almuten(states, payload["fortune"], sect)
    payload["antiscia_contacts"] = _antiscia_contacts(states, asc_longitude=None)
    payload["radicality"] = evaluate_radicality(
        None,
        states,
        payload["moon"],
        backend["radicality"]["hour_inputs"],
        seventh_sign=None if dependent_houses else _house_sign(subject, 7),
        quesited_house=payload["quesited_house"],
        sect=sect,
        context=radicality_context,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    payload["ascendant"] = {
        "id": "ascendant",
        "label_zh": "上升点",
        "longitude": None,
        "sign": None,
        "sign_zh": None,
        "degree_in_sign": None,
        "status": "underdetermined_reference_geometry",
    }
    independent_quesited: dict[str, Any] = {}
    if not dependent_houses and payload["quesited_house"] != 1:
        ruler = RULER_BY_SIGN[_house_sign(subject, payload["quesited_house"])]
        independent_quesited = {
            "ruled_house": payload["quesited_house"],
            **states[ruler],
        }
    payload["significators"] = {
        "querent": {},
        "quesited": independent_quesited,
        "moon_co_significator": states["moon"],
        "directed_sign_relationship": {},
    }
    payload["perfection"] = {
        "status": "underdetermined_reference_geometry",
        "missing_conditions": ["physically_resolved_ascendant_and_querent_identity"],
        "event_history": backend["perfection"]["event_history"],
        "lilly_conditions": {},
    }
    payload["reference_geometry"] = reference_qualification(subject)
    payload["backend_convention"] = backend
    payload["rule_profile"] = {
        **payload["rule_profile"],
        "contact_status": "reference_geometry_unresolved",
    }


__all__ = [
    "HOUSE_BY_CATEGORY",
    "CATEGORY_LABELS_ZH",
    "build_horary_payload",
]
