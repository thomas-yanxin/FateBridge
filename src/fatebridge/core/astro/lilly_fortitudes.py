"""Literal p115 row ledger, distinct from complete Lilly judgement.

The pp178-180 worked totals are an independent acceptance check. They do not
authorize dropping contradictory rows from the printed table. Motion, stars,
occupancy and essential dignity keep their separate input/source policies.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any

from fatebridge.core.astro.astrology_tables import CHALDEAN_ORDER as ORDER
from fatebridge.core.astro.geometry import angle_fraction, angular_separation_fraction
from fatebridge.core.astro.lilly import PLANETS, dignity_at, pair_reception
from fatebridge.core.astro.lilly_orbs import (
    STELLAR_ORB_DEGREES,
    STELLAR_ORB_SOURCE_PAGES,
)
from fatebridge.core.classical_western import combustion_state, solar_condition_policy
from fatebridge.utils.house_systems import (
    canonical_house_system_name,
    normalize_zodiac_type,
)

RULESET = "lilly1647_p115_fortitudes_cusp_virtue_v3"
MEAN_MOTION_ARCSECONDS = {
    "saturn": 121,
    "jupiter": 299,
    "mars": 1887,
    "sun": 3548,
    "venus": 3548,
    "mercury": 3548,
    "moon": 47436,
}
MEAN_MOTION_PAGES = {
    "saturn": 57,
    "jupiter": 61,
    "mars": 65,
    "sun": 69,
    "venus": 72,
    "mercury": 76,
    "moon": 80,
}
PRINTED_STARS = {"regulus": 144, "spica": 198, "algol": 50}
ROW_SPECS = (
    ("e01", "essential", 5, "own_domicile_or_mutual_domicile_reception"),
    ("e02", "essential", 4, "own_exaltation_or_mutual_exaltation_reception"),
    ("e03", "essential", 3, "own_triplicity"),
    ("e04", "essential", 2, "own_term"),
    ("e05", "essential", 1, "own_face"),
    ("e06", "essential", -5, "detriment"),
    ("e07", "essential", -4, "fall"),
    ("e08", "essential", -5, "peregrine"),
    ("f01", "accidental", 5, "house_1_or_10"),
    ("f02", "accidental", 4, "house_7_4_or_11"),
    ("f03", "accidental", 3, "house_2_or_5"),
    ("f04", "accidental", 2, "house_9"),
    ("f05", "accidental", 1, "house_3"),
    ("f06", "accidental", 4, "direct_except_sun_and_moon"),
    ("f07", "accidental", 2, "swift_daily_motion"),
    ("f08", "accidental", 2, "superiors_oriental"),
    ("f09", "accidental", 2, "mercury_venus_occidental"),
    ("f10", "accidental", 2, "moon_increasing_or_occidental"),
    ("f11", "accidental", 5, "free_from_combustion_and_beams"),
    ("f12", "accidental", 5, "cazimi"),
    ("f13", "accidental", 5, "partile_conjunction_jupiter_or_venus"),
    ("f14", "accidental", 4, "partile_conjunction_north_node"),
    ("f15", "accidental", 4, "partile_trine_jupiter_or_venus"),
    ("f16", "accidental", 3, "partile_sextile_jupiter_or_venus"),
    ("f17", "accidental", 6, "regulus_within_six_degrees"),
    ("f18", "accidental", 5, "spica_within_five_degrees"),
    ("d01", "accidental", -5, "house_12"),
    ("d02", "accidental", -2, "house_8_or_6"),
    ("d03", "accidental", -5, "retrograde"),
    ("d04", "accidental", -2, "slow_daily_motion"),
    ("d05", "accidental", -2, "superiors_occidental"),
    ("d06", "accidental", -2, "mercury_venus_oriental"),
    ("d07", "accidental", -2, "moon_decreasing"),
    ("d08", "accidental", -5, "combust"),
    ("d09", "accidental", -4, "under_beams"),
    ("d10", "accidental", -5, "partile_conjunction_saturn_or_mars"),
    ("d11", "accidental", -4, "partile_conjunction_south_node"),
    ("d12", "accidental", -5, "bodily_besieged_saturn_mars"),
    ("d13", "accidental", -4, "partile_opposition_saturn_or_mars"),
    ("d14", "accidental", -3, "partile_square_saturn_or_mars"),
    ("d15", "accidental", -5, "algol_within_five_degrees"),
)
ROW_LABELS_ZH = {
    "e01": "本垣或本垣互纳",
    "e02": "擢升或擢升互纳",
    "e03": "本三分",
    "e04": "本界",
    "e05": "本十度面",
    "e06": "失势（本垣对宫）",
    "e07": "落陷",
    "e08": "游离（无本质尊贵）",
    "f01": "计分归第一或第十宫",
    "f02": "计分归第七、第四或第十一宫",
    "f03": "计分归第二或第五宫",
    "f04": "计分归第九宫",
    "f05": "计分归第三宫",
    "f06": "顺行（日月不计此项）",
    "f07": "24小时位移快于原书中运动",
    "f08": "土木火对日东方黄经阶段",
    "f09": "金水对日西方黄经阶段",
    "f10": "月亮处于日月黄经朔至望段",
    "f11": "脱离日灼与日光束",
    "f12": "日心（Cazimi）",
    "f13": "与木或金黄经精确合相",
    "f14": "与北交点黄经精确合相",
    "f15": "与木或金黄经精确三分相",
    "f16": "与木或金黄经精确六分相",
    "f17": "与轩辕十四黄经相距六度内",
    "f18": "与角宿一黄经相距五度内",
    "d01": "计分归第十二宫",
    "d02": "计分归第八或第六宫",
    "d03": "逆行",
    "d04": "24小时位移慢于原书中运动",
    "d05": "土木火对日西方黄经阶段",
    "d06": "金水对日东方黄经阶段",
    "d07": "月亮处于日月黄经望至朔段",
    "d08": "日灼",
    "d09": "日光束下",
    "d10": "与土或火黄经精确合相",
    "d11": "与南交点黄经精确合相",
    "d12": "位于土火两体黄经短弧之间",
    "d13": "与土或火黄经精确对分相",
    "d14": "与土或火黄经精确四分相",
    "d15": "与大陵五黄经相距五度内",
}


def _any(values: list[bool | None]) -> bool | None:
    return True if True in values else None if None in values else False


def _longitude(state: dict[str, Any]) -> Fraction | None:
    value = state.get("longitude")
    return None if value is None else angle_fraction(value) % 360


def bodily_between(target: Fraction, first: Fraction, second: Fraction) -> bool | None:
    """Strict shorter-arc body containment, without an invented 15-degree cap."""
    arc = (second - first) % 360
    if arc == 180:
        return None
    if arc > 180:
        first, arc = second, 360 - arc
    return 0 < (target - first) % 360 < arc


def evaluate_fortitudes(
    states: dict[str, dict[str, Any]],
    sect: str | None,
    physical_inputs: dict[str, Any],
    *,
    house_system: str | None,
    zodiac_type: str | None,
    include_inactive_rows: bool = True,
) -> dict[str, Any]:
    """Evaluate every printed row; unknown required facts never contribute zero."""
    if not set(states) <= PLANETS:
        raise ValueError("Lilly fortitudes require the seven traditional planets")
    canonical_hs = (
        canonical_house_system_name(house_system)
        if isinstance(house_system, str) and house_system
        else house_system
    )
    canonical_zt = (
        normalize_zodiac_type(zodiac_type)
        if isinstance(zodiac_type, str) and zodiac_type
        else zodiac_type
    )
    longitudes = {p: _longitude(states.get(p, {})) for p in ORDER}
    own = {
        p: dignity_at(p, lon, sect) if lon is not None else None
        for p, lon in longitudes.items()
    }
    sun = longitudes["sun"]
    bodies, summaries = {}, {}
    for planet in ORDER:
        state, lon, essential = states.get(planet, {}), longitudes[planet], own[planet]
        evaluations: dict[str, tuple[bool | None, bool, dict[str, Any], list[int]]] = {}

        def put(
            code: str,
            holds: bool | None,
            facts: dict[str, Any],
            pages: list[int],
            applicable: bool = True,
        ) -> None:
            evaluations[code] = (holds, applicable, facts, pages)

        for code, kind in [("e01", "rulership"), ("e02", "exaltation")]:
            mutual: list[bool | None] = []
            witnesses = []
            for other in ORDER:
                if other == planet:
                    continue
                other_lon = longitudes[other]
                if lon is None or other_lon is None:
                    mutual.append(None)
                    continue
                pair = pair_reception(planet, lon, other, other_lon, sect)
                present = kind in pair["mutual_same_kind"]
                mutual.append(present)
                if present:
                    witnesses.append(other)
            local = None if essential is None else kind in essential["dignities"]
            put(
                code,
                _any([local, _any(mutual)]),
                {
                    "own_dignity": local,
                    "mutual_same_kind_partners": witnesses,
                    "grouped_alternatives_count_once": True,
                },
                [104, 112, 115],
            )
        for code, kind in [("e03", "triplicity"), ("e04", "bound"), ("e05", "face")]:
            value = (
                None
                if essential is None or kind in essential["unknown_dignities"]
                else kind in essential["dignities"]
            )
            put(code, value, {"dignity": kind, "chart_sect": sect}, [104, 115])
        for code, kind in [("e06", "detriment"), ("e07", "fall")]:
            put(
                code,
                None if essential is None else kind in essential["debilities"],
                {"debility": kind},
                [104, 115],
            )
        put(
            "e08",
            None if essential is None else essential["peregrine"],
            {"peregrine_is_separate_from_detriment_and_fall": True},
            [112, 115],
        )
        assignment = state.get("house_assignment")
        geometric_house = state.get("geometric_house", state.get("house"))
        house = (
            assignment.get("assigned_house")
            if assignment is not None
            else geometric_house
        )
        if house is not None and house not in range(1, 13):
            raise ValueError("Occupied house must be1..12 or unknown")
        for code, houses in [
            ("f01", [1, 10]),
            ("f02", [7, 4, 11]),
            ("f03", [2, 5]),
            ("f04", [9]),
            ("f05", [3]),
            ("d01", [12]),
            ("d02", [8, 6]),
        ]:
            put(
                code,
                None if house is None else house in houses,
                {
                    "geometric_house": geometric_house,
                    "scored_house": house,
                    "house_system": canonical_hs,
                    "assignment_policy": (
                        assignment.get("assignment_policy")
                        if assignment is not None
                        else "literal_transcribed_occupancy_no_cusp_inputs_supplied"
                    ),
                    "assignment_status": (
                        None if assignment is None else assignment.get("status")
                    ),
                },
                [33, 115] if assignment is not None else [115],
            )
        motion = physical_inputs.get("motion", {}).get(planet, {})
        direction = motion.get("direction")
        if direction not in {None, "direct", "retrograde", "stationary"}:
            raise ValueError("Invalid motion direction")
        for code, name in [("f06", "direct"), ("d03", "retrograde")]:
            put(
                code,
                None if direction is None else direction == name,
                {"direction": direction, "sun_moon_direct_points_void": True},
                [114, 115],
                planet not in {"sun", "moon"},
            )
        daily = motion.get("daily_motion_degrees")
        exact = motion.get("daily_motion_exact_degrees")
        displacement = (
            Fraction(exact)
            if exact is not None
            else None if daily is None else angle_fraction(daily)
        )
        if (
            exact is not None
            and daily is not None
            and displacement is not None
            and float(displacement) != daily
        ):
            raise ValueError(
                "Daily displacement and its exact supplied-value receipt differ"
            )
        magnitude = None if displacement is None else abs(displacement)
        mean = Fraction(MEAN_MOTION_ARCSECONDS[planet], 3600)
        for code, value in [
            ("f07", None if magnitude is None else magnitude > mean),
            ("d04", None if magnitude is None else magnitude < mean),
        ]:
            put(
                code,
                value,
                {
                    "daily_motion_degrees": None if daily is None else float(daily),
                    "comparison_uses_magnitude": True,
                    "daily_motion_exact_degrees": (
                        None if displacement is None else str(displacement)
                    ),
                    "mean_daily_motion_exact_degrees": str(mean),
                    "equality_awards_neither_swift_nor_slow": True,
                    "instantaneous_rate_is_not_daily_displacement": True,
                },
                [MEAN_MOTION_PAGES[planet], 115, 178],
            )
        elongation = None if lon is None or sun is None else (lon - sun) % 360
        occidental = (
            None if elongation is None or elongation in {0, 180} else elongation < 180
        )
        oriental = None if occidental is None else not occidental
        for code, value, eligible in [
            ("f08", oriental, {"saturn", "jupiter", "mars"}),
            ("d05", occidental, {"saturn", "jupiter", "mars"}),
            ("f09", occidental, {"mercury", "venus"}),
            ("d06", oriental, {"mercury", "venus"}),
            ("f10", occidental, {"moon"}),
            ("d07", oriental, {"moon"}),
        ]:
            put(
                code,
                value,
                {
                    "planet_minus_sun_degrees": (
                        None if elongation is None else float(elongation)
                    ),
                    "new_full_and_exact_solar_opposition_boundary_unknown": True,
                },
                [114, 115],
                planet in eligible,
            )
        solar_known = lon is not None and sun is not None
        solar = (
            combustion_state(lon, sun) if lon is not None and sun is not None else None
        )
        for code, solar_kind in [
            ("f11", None),
            ("f12", "cazimi"),
            ("d08", "combust"),
            ("d09", "under_beams"),
        ]:
            put(
                code,
                None if not solar_known else solar == solar_kind,
                {
                    "solar_condition": (
                        "unknown" if not solar_known else solar or "clear_of_beams"
                    ),
                    "free_requires_clear_of_both_combustion_and_beams": True,
                    "printed_worked_example_discrepancy_not_emended": True,
                },
                [113, 115, 179, 180],
                planet != "sun",
            )

        def contact(
            others: list[str], ray: int
        ) -> tuple[bool | None, list[dict[str, Any]]]:
            candidates, values = [], []
            for other in others:
                if other == planet:
                    continue
                other_lon = longitudes[other]
                gap = (
                    None
                    if lon is None or other_lon is None
                    else angular_separation_fraction(lon, other_lon)
                )
                holds = None if gap is None else gap == ray
                values.append(holds)
                candidates.append(
                    {
                        "other": other,
                        "separation_degrees": None if gap is None else float(gap),
                        "exact_ray": holds,
                    }
                )
            return _any(values), candidates

        for code, others, ray in [
            ("f13", ["jupiter", "venus"], 0),
            ("f15", ["jupiter", "venus"], 120),
            ("f16", ["jupiter", "venus"], 60),
            ("d10", ["saturn", "mars"], 0),
            ("d13", ["saturn", "mars"], 180),
            ("d14", ["saturn", "mars"], 90),
        ]:
            holds, contact_rows = contact(others, ray)
            put(
                code,
                holds,
                {
                    "ray_degrees": ray,
                    "candidates": contact_rows,
                    "partile_policy": "exact_supplied_longitude_ray_no_one_degree_band",
                    "grouped_targets_count_once_self_excluded": True,
                },
                [106, 115],
            )
        north = physical_inputs.get("north_node_longitude")
        for code, opposite in [("f14", False), ("d11", True)]:
            node = (
                None
                if north is None
                else (angle_fraction(north) + (180 if opposite else 0)) % 360
            )
            gap = (
                None
                if node is None or lon is None
                else angular_separation_fraction(lon, node)
            )
            put(
                code,
                None if gap is None else gap == 0,
                {
                    "node_longitude": None if node is None else float(node),
                    "node_model": physical_inputs.get("node_model"),
                    "partile_policy": "exact_supplied_longitude_ray",
                },
                [106, 115],
            )
        saturn, mars = longitudes["saturn"], longitudes["mars"]
        between = (
            None
            if lon is None or saturn is None or mars is None
            else bodily_between(lon, saturn, mars)
        )
        put(
            "d12",
            between,
            {
                "policy": "strict_shorter_arc_corporal_containment",
                "no_arbitrary_fifteen_degree_cap": True,
                "full_historical_enclosure_variants_accepted": False,
            },
            [114, 115],
            planet not in {"saturn", "mars"},
        )
        for code, star in [("f17", "regulus"), ("f18", "spica"), ("d15", "algol")]:
            star_lon = physical_inputs.get("star_longitudes", {}).get(star)
            gap = (
                None
                if star_lon is None or lon is None
                else angular_separation_fraction(lon, star_lon)
            )
            put(
                code,
                None if gap is None else gap <= STELLAR_ORB_DEGREES[star],
                {
                    "star": star,
                    "longitude": None if star_lon is None else float(star_lon),
                    "separation_degrees": None if gap is None else float(gap),
                    "printed_p115_longitude": PRINTED_STARS[star],
                    "position_policy": physical_inputs.get("star_position_policy"),
                    "orb_degrees": STELLAR_ORB_DEGREES[star],
                    "longitude_only_closed_range": True,
                },
                list(STELLAR_ORB_SOURCE_PAGES[star]),
            )
        rows: list[dict[str, Any]] = []
        inactive_row_codes: list[str] = []
        satisfied_count = 0
        unknown_codes: list[str] = []
        positive = 0
        negative = 0
        for code, group, points, condition in ROW_SPECS:
            holds, applicable, facts, pages = evaluations[code]
            status = (
                "not_applicable"
                if not applicable
                else (
                    "unknown"
                    if holds is None
                    else "satisfied" if holds else "not_satisfied"
                )
            )
            contribution = (
                0
                if not applicable or holds is False
                else points if holds is True else None
            )
            if status == "unknown":
                unknown_codes.append(code)
            elif status == "satisfied":
                satisfied_count += 1
                if contribution is not None:
                    if contribution > 0:
                        positive += contribution
                    elif contribution < 0:
                        negative += -contribution
            if include_inactive_rows or status in {"satisfied", "unknown"}:
                row_entry: dict[str, Any] = {
                    "code": code,
                    "applicable": applicable,
                    "satisfied": holds if applicable else None,
                    "contribution": contribution,
                    "status": status,
                    "inputs": facts,
                    "source_pages": pages,
                }
                if include_inactive_rows:
                    row_entry["group"] = group
                    row_entry["condition"] = condition
                    row_entry["label_zh"] = ROW_LABELS_ZH[code]
                    row_entry["points"] = points
                rows.append(row_entry)
            else:
                inactive_row_codes.append(code)
        unknown = unknown_codes
        applied_conditions = [
            {
                "code": code,
                "label_zh": ROW_LABELS_ZH[code],
                "contribution": points,
                "source_pages": evaluations[code][3],
            }
            for code, _group, points, _condition in ROW_SPECS
            if evaluations[code][1] and evaluations[code][0] is True
        ]
        summary = {
            "status": "partial" if unknown else "computed_under_declared_policy",
            "known_fortitudes": positive,
            "known_debilities": negative,
            "known_balance": positive - negative,
            "literal_table_balance": None if unknown else positive - negative,
            "unknown_rows": unknown,
            "applied_conditions": applied_conditions,
            "row_count": len(ROW_SPECS),
        }
        body_payload: dict[str, Any] = {**summary, "rows": rows}
        if not include_inactive_rows:
            body_payload["inactive_row_codes"] = inactive_row_codes
        bodies[planet] = body_payload
        summaries[planet] = summary
    row_catalog = {
        code: {
            "group": group,
            "condition": condition,
            "label_zh": ROW_LABELS_ZH[code],
            "points": points,
        }
        for code, group, points, condition in ROW_SPECS
    }
    return {
        "method_id": RULESET,
        "source_edition": "William Lilly Christian Astrology London1647",
        "source_pages": [
            57,
            61,
            65,
            69,
            72,
            76,
            80,
            104,
            106,
            112,
            113,
            114,
            115,
            178,
            179,
            180,
            181,
        ],
        "row_count_per_planet": len(ROW_SPECS),
        "include_inactive_rows": include_inactive_rows,
        "row_catalog": row_catalog,
        "planets": bodies,
        "summary": summaries,
        "physical_inputs": physical_inputs,
        "solar_policy": solar_condition_policy(),
        "zodiac_type": canonical_zt,
        "house_system": canonical_hs,
        "source_method_scope": (
            "tropical_regiomontanus_literal_rows"
            if canonical_hs == "regiomontanus" and canonical_zt == "tropical"
            else "other_or_unknown_chart_method_modern_extension"
        ),
        "aggregation_policy": "All satisfied printed rows counted once; grouped alternatives and multiple partners do not multiply a row; unknown rows never imputed zero. This literal rule ledger does not reproduce every pp178-180 worked total.",
        "source_conflicts": [
            "p65 printed mean-motion unit typo, resolved by errata and explicit p17831minutes27seconds",
            "p76 Mercury maximum100arcmin conflicts with p178104arcmin example, not used as rejection bound",
            "p115 clear of both combustion and beams conflicts with some pp179-180 worked credits",
            "p104 daytime Sun triplicity row not credited in p179 Sun worked total",
            "p177 Moon19Leo07 lies within p179 Regulus24Leo six-degree range, but p180 omits that credit",
        ],
    }
