"""Hamburg School / Uranian True Solar Arc biwheel (distinct from predictive/solar_arc.py).

The symbolic key is declared: one TT ephemeris day per 365.25 UTC calendar
days. Directed factors are rotations of natal factors, not future observations.
All contacts use exact rational arithmetic on the supplied IEEE coordinates.
"""

from __future__ import annotations

import bisect
import math
from datetime import datetime
from fractions import Fraction
from itertools import combinations
from typing import Any, Mapping

from fatebridge.core.astro.birth import AstroBirthInfo
from fatebridge.core.astro.day_meridian import RULESET as DAY_MERIDIAN_RULESET
from fatebridge.core.astro.day_meridian import (
    build_day_meridian,
    day_meridian_coordinates,
    target_sun_state,
)
from fatebridge.core.astro.midpoints import HYPOTHETICAL_BODIES
from fatebridge.core.astro.mixed_pairs import (
    mixed_pair_geometry,
    unavailable_mixed_pairs,
)
from fatebridge.core.astro.mixed_sensitivity import mixed_pair_sensitivity
from fatebridge.core.astro.physical_sources import PhysicalSourceCohort
from fatebridge.core.astro.progression_key_sources import (
    progression_key_source_comparison,
)
from fatebridge.core.astro.reference_angles import qualify_reference_geometry
from fatebridge.core.astro.sensitivity_grid import RecordedBirthSample
from fatebridge.core.astro.sensitivity_timing import (
    SpecialtySampleTime,
    SpecialtySampleTimes,
)
from fatebridge.core.astro.solar_arc_state import (
    MAX_KEY_YEARS,
    SolarArcSampleUnavailable,
    SolarArcState,
    SolarArcTimeRangeError,
    resolve_solar_arc_state,
)
from fatebridge.core.astro.solar_ephemeris import SolarEphemerisBatch
from fatebridge.core.astro.source_pattern import (
    source_pattern_sample,
    source_pattern_summary,
)
from fatebridge.core.astro.time_scales import ephemeris_time, utc_clock
from fatebridge.core.astro.witte1925_table import source_table_analysis

RULESET = "hamburg_true_solar_arc_v1"


SOURCES = [
    {
        "id": "bonert_2007_true_solar_arc",
        "author": "Klaus Bonert",
        "title": "Sonnenbogen-Direktionen im Lebenslauf, Chiron 2007, author excerpt",
        "sections": ["Der wahre Sonnenbogen", "Die Sonne und der Sonnenbogen"],
        "scope": "Progressed-Sun displacement applied to rotate natal factors",
    },
    {
        "id": "witte_al319_static_biwheel",
        "author": "Witte-Verlag Hamburg",
        "title": "AstrologicPC Installation, Registrierung und Hinweise, PDF created 2023-01-19",
        "sections": ["p.7: static natal/8-degree solar-arc example"],
        "scope": "Static natal and 8-degree solar-arc rotation example",
    },
]


def _display(value: Fraction) -> float:
    return min(float(value % 360), math.nextafter(360.0, 0.0))


def _residual(a: Fraction, b: Fraction, period: int) -> Fraction:
    return (a - b + Fraction(period, 2)) % period - Fraction(period, 2)


def solar_arc_state(
    birth_utc: datetime,
    birth_jd_tt: float,
    analysis_datetime: datetime,
    *,
    _batch: SolarEphemerisBatch | None = None,
) -> dict[str, Any]:
    """Calculate actual tropical solar displacement, with no one-degree shortcut."""
    if _batch is None:
        with SolarEphemerisBatch() as batch:
            result = dict(
                resolve_solar_arc_state(
                    birth_utc, birth_jd_tt, analysis_datetime, batch=batch
                ).to_record()
            )
        result["sun_ephemeris_source"] = batch.result
        return result
    return dict(
        resolve_solar_arc_state(
            birth_utc, birth_jd_tt, analysis_datetime, batch=_batch
        ).to_record()
    )


def rotate_factors(
    longitudes: Mapping[str, float], arc: float | Fraction
) -> dict[str, float]:
    if not isinstance(arc, Fraction) and not math.isfinite(arc):
        raise ValueError("Solar arc must be finite")
    result = {}
    for name, value in longitudes.items():
        if not math.isfinite(value):
            raise ValueError("Natal coordinates must be finite")
        result[name] = _display(Fraction(value) + Fraction(arc))
    return result


def _biwheel_contact(
    equation: str,
    delta: float | Fraction,
    names: tuple[str, ...],
    identity: bool,
    **refs: Any,
) -> dict[str, Any]:
    orb_val = float(abs(delta)) if isinstance(delta, Fraction) else abs(delta)
    return {
        "rule_id": "hamburg.solar_arc.biwheel_geometry.v1",
        "equation": equation,
        "orb": orb_val,
        "signed_orb": float(delta),
        "contains_hypothetical": any(name in HYPOTHETICAL_BODIES for name in names),
        "zero_arc_identity": identity,
        **refs,
    }


def _dial_wrap_ranges(
    value_mod: float, period: int, orb_guard: float
) -> list[tuple[float, float]]:
    lo_key = value_mod - orb_guard
    hi_key = value_mod + orb_guard
    if lo_key < 0.0:
        return [(lo_key + period, float(period)), (0.0, hi_key)]
    if hi_key > period:
        return [(lo_key, float(period)), (0.0, hi_key - period)]
    return [(lo_key, hi_key)]


def _biwheel_two_factor(
    directed: dict[str, Fraction],
    natal: dict[str, Fraction],
    directed_f: dict[str, float],
    natal_f: dict[str, float],
    arc: Fraction,
    orb: Fraction,
    period: int,
    boundary_lo: float,
    boundary_hi: float,
) -> list[dict[str, Any]]:
    half_p_f = period * 0.5
    two: list[dict[str, Any]] = []
    for a, value in directed.items():
        vf = directed_f[a]
        for b, reference in natal.items():
            delta_f = (vf - natal_f[b] + half_p_f) % period - half_p_f
            if abs(delta_f) > boundary_hi:
                continue
            delta: float | Fraction = delta_f
            if abs(delta_f) >= boundary_lo:
                delta = _residual(value, reference, period)
                if abs(delta) > orb:
                    continue
            two.append(
                _biwheel_contact(
                    f"{a}.solar_arc={b}.natal",
                    delta,
                    (a, b),
                    arc == 0 and a == b,
                    id_a=a,
                    id_b=b,
                    layer_a="solar_arc",
                    layer_b="natal",
                )
            )
    return two


def _biwheel_three_factor(
    natal: dict[str, Fraction],
    directed: dict[str, Fraction],
    natal_f: dict[str, float],
    directed_f: dict[str, float],
    sorted_axes: list[tuple[float, str, str, Fraction, float]],
    arc: Fraction,
    arc_f: float,
    orb: Fraction,
    period: int,
    boundary_lo: float,
    orb_guard: float,
) -> list[dict[str, Any]]:
    half_p_f = period * 0.5
    n_ax = len(sorted_axes)
    three: list[dict[str, Any]] = []
    for point in natal:
        for is_solar_point, p_val_f in (
            (True, directed_f[point]),
            (False, natal_f[point]),
        ):
            target_mod = (
                (p_val_f % period) if is_solar_point else ((p_val_f - arc_f) % period)
            )
            point_layer = "solar_arc" if is_solar_point else "natal"
            axis_layer = "natal" if is_solar_point else "solar_arc"
            for r_start, r_end in _dial_wrap_ranges(target_mod, period, orb_guard):
                idx = bisect.bisect_left(sorted_axes, r_start, key=lambda item: item[0])
                while idx < n_ax and sorted_axes[idx][0] <= r_end:
                    _ax_mod, a, b, axis, ax_f = sorted_axes[idx]
                    idx += 1
                    r_val_f = ax_f if is_solar_point else (ax_f + arc_f) % 180.0
                    delta_f = (p_val_f - r_val_f + half_p_f) % period - half_p_f
                    if abs(delta_f) > orb_guard:
                        continue
                    delta_three: float | Fraction = delta_f
                    if abs(delta_f) >= boundary_lo:
                        delta_three = (
                            _residual(directed[point], axis, period)
                            if is_solar_point
                            else _residual(natal[point], (axis + arc) % 180, period)
                        )
                        if abs(delta_three) > orb:
                            continue
                    three.append(
                        _biwheel_contact(
                            f"{point}.{point_layer}={a}.{axis_layer}/{b}.{axis_layer}",
                            delta_three,
                            (point, a, b),
                            False,
                            point=point,
                            point_layer=point_layer,
                            id_a=a,
                            id_b=b,
                            axis_layer=axis_layer,
                        )
                    )
    return three


def _biwheel_four_factor(
    axes_f: list[tuple[str, str, Fraction, float]],
    sorted_axes: list[tuple[float, str, str, Fraction, float]],
    arc: Fraction,
    arc_f: float,
    orb: Fraction,
    period: int,
    boundary_lo: float,
    orb_guard: float,
) -> list[dict[str, Any]]:
    half_p_f = period * 0.5
    n_ax = len(sorted_axes)
    four: list[dict[str, Any]] = []
    for a, b, axis, ax_f in axes_f:
        shifted_raw = ax_f + arc_f
        for r_start, r_end in _dial_wrap_ranges(
            shifted_raw % period, period, orb_guard
        ):
            idx = bisect.bisect_left(sorted_axes, r_start, key=lambda item: item[0])
            while idx < n_ax and sorted_axes[idx][0] <= r_end:
                _ref_mod, c, d, reference, ref_f = sorted_axes[idx]
                idx += 1
                delta_f = (shifted_raw - ref_f + half_p_f) % period - half_p_f
                if abs(delta_f) > orb_guard:
                    continue
                delta_four: float | Fraction = delta_f
                if abs(delta_f) >= boundary_lo:
                    delta_four = _residual(axis + arc, reference, period)
                    if abs(delta_four) > orb:
                        continue
                four.append(
                    _biwheel_contact(
                        f"{a}.solar_arc/{b}.solar_arc={c}.natal/{d}.natal",
                        delta_four,
                        (a, b, c, d),
                        arc == 0 and a == c and b == d,
                        id_a=a,
                        id_b=b,
                        id_c=c,
                        id_d=d,
                        layer_a="solar_arc",
                        layer_b="solar_arc",
                        layer_c="natal",
                        layer_d="natal",
                    )
                )
    return four


def biwheel_geometry(
    longitudes: Mapping[str, float],
    arc_degrees: float | Fraction,
    *,
    orb_degrees: float = 1.0,
    max_higher_factor_contacts: int | None = None,
) -> dict[str, Any]:
    """Two/three/four labelled factor references, with full untruncated hit lists.

    Each midpoint has two different factor names. The same named factor at
    different layers is a different reference; zero-arc identities are flagged.
    This is not all possible interleaved natal/directed four-factor equations.
    """
    if (
        (not isinstance(arc_degrees, Fraction) and not math.isfinite(arc_degrees))
        or not math.isfinite(orb_degrees)
        or not 0 <= orb_degrees <= 5
    ):
        raise ValueError("Finite arc and an inclusive orb within 0..5 degrees required")
    if any(not math.isfinite(v) for v in longitudes.values()):
        raise ValueError("Natal coordinates must be finite")
    natal = {k: Fraction(v) % 360 for k, v in longitudes.items()}
    arc, orb = Fraction(arc_degrees) % 360, Fraction(orb_degrees)
    directed = {k: (v + arc) % 360 for k, v in natal.items()}
    axes_f = [
        (a, b, axis, float(axis))
        for a, b in combinations(natal, 2)
        for axis in [((natal[a] + natal[b]) / 2) % 180]
    ]
    arc_f = float(arc)
    natal_f = {k: float(v) for k, v in natal.items()}
    directed_f = {k: float(v) for k, v in directed.items()}
    orb_f = float(orb_degrees)
    boundary_lo = orb_f - 1e-8
    boundary_hi = orb_f + 1e-8
    dials, counts = {}, {}
    for period in (90, 45):
        sorted_axes = sorted(
            ((ax_f % period, a, b, axis, ax_f) for a, b, axis, ax_f in axes_f),
            key=lambda item: item[0],
        )
        two = _biwheel_two_factor(
            directed,
            natal,
            directed_f,
            natal_f,
            arc,
            orb,
            period,
            boundary_lo,
            boundary_hi,
        )
        three = _biwheel_three_factor(
            natal,
            directed,
            natal_f,
            directed_f,
            sorted_axes,
            arc,
            arc_f,
            orb,
            period,
            boundary_lo,
            boundary_hi,
        )
        four = _biwheel_four_factor(
            axes_f, sorted_axes, arc, arc_f, orb, period, boundary_lo, boundary_hi
        )
        for bucket in (two, three, four):
            bucket.sort(key=lambda r: (r["orb"], r["equation"]))
        zero_count = sum(row["zero_arc_identity"] for row in (*two, *three, *four))
        returned_three = (
            three[:max_higher_factor_contacts]
            if max_higher_factor_contacts is not None
            else three
        )
        returned_four = (
            four[:max_higher_factor_contacts]
            if max_higher_factor_contacts is not None
            else four
        )
        dials[str(period)] = {
            "period_degrees": period,
            "two_factor_contacts": two,
            "three_factor_contacts": returned_three,
            "three_factor_returned_count": len(returned_three),
            "three_factor_total_count": len(three),
            "four_factor_contacts": returned_four,
            "four_factor_returned_count": len(returned_four),
            "four_factor_total_count": len(four),
        }
        counts[str(period)] = {
            "two_factor": len(two),
            "three_factor": len(three),
            "four_factor": len(four),
            "zero_arc_identities": zero_count,
        }
    return {"dials": dials, "contact_counts": counts}


def _unavailable_solar_arc_analysis(layer: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "unavailable",
        "ruleset_id": RULESET,
        "reason": "Native natal factors are required",
        "mixed_pair_geometry": unavailable_mixed_pairs(
            "Native natal factors are required",
            uncertainty_minutes=layer.get("birth_time_sensitivity", {}).get(
                "uncertainty_minutes"
            ),
        ),
        "daily_meridian": {
            "status": "unavailable",
            "ruleset_id": DAY_MERIDIAN_RULESET,
            "reason": "Native natal factors are required",
        },
    }


def _build_solar_arc_sample_entry(
    sample: dict[str, Any],
    state: SolarArcState,
    target: dict[str, Any],
    *,
    unavailable: int,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    computed_flag = {"status": "computed"} if unavailable else {}
    angle_meta = (
        {"angle_definition": sample["angle_definition"]}
        if "angle_definition" in sample
        else {}
    )
    day_entry = {
        **computed_flag,
        "offset_seconds": sample["offset_seconds"],
        "recorded_utc": sample["recorded_utc"],
        "effective_utc": sample["effective_utc"],
        "julian_day_tt": state.birth_julian_day_tt,
        "progressed_julian_day_tt": state.progressed_julian_day_tt,
        "sun_observation_indices": list(state.sun_observation_indices),
        "key_years": state.key_years,
        **angle_meta,
        **day_meridian_coordinates(
            sample["factor_longitudes"]["midheaven"],
            state.natal_tropical_sun,
            state.arc,
            target["target_tropical_sun"],
        ),
    }
    assessment = source_pattern_sample(
        sample["factor_longitudes"],
        sample.get("angle_definition"),
        solar_arc_degrees=state.arc,
    )
    sample_entry = {
        **computed_flag,
        "offset_seconds": sample["offset_seconds"],
        "effective_utc": sample["effective_utc"],
        "julian_day_tt": sample["julian_day_tt"],
        "progressed_julian_day_tt": state.progressed_julian_day_tt,
        "sun_observation_indices": list(state.sun_observation_indices),
        "sun_ephemeris_models": list(state.sun_ephemeris_models),
        "solar_arc_degrees": float(state.arc),
        "directed_midheaven_longitude": assessment["midheaven_longitude"],
        "source_direct_orb_degrees": assessment["direct_orb_degrees"],
        "source_condition_met": assessment["condition_met"],
        **(
            {
                "source_reference_geometry_resolved": False,
                "source_reference_angle_basis": assessment["reference_angle_basis"],
                "backend_convention": {
                    "directed_midheaven_longitude": assessment[
                        "backend_midheaven_longitude"
                    ],
                    "source_direct_orb_degrees": assessment[
                        "backend_direct_orb_degrees"
                    ],
                    "source_condition_met": assessment["backend_condition_met"],
                },
            }
            if not assessment["reference_geometry_resolved"]
            else {}
        ),
    }
    return day_entry, sample_entry, assessment


def _build_solar_arc_sensitivity(
    uncertainty: dict[str, Any],
    sample_states: list[SolarArcState | SolarArcSampleUnavailable],
    target: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    day_samples: list[dict[str, Any]] = []
    sensitivity: dict[str, Any] = {
        "status": uncertainty["status"],
        "uncertainty_minutes": uncertainty["uncertainty_minutes"],
        "continuous_interval_proven": False,
        "scope": "Directed MC source pattern only; full biwheel contact-set stability not evaluated",
        **(
            {"recorded_physical_grid": uncertainty["recorded_physical_grid"]}
            if "recorded_physical_grid" in uncertainty
            else {}
        ),
        **{
            key: uncertainty[key]
            for key in (
                "input_clock_basis",
                "recorded_interval_start_clock",
                "recorded_interval_end_clock",
                "requested_clock_radius_seconds",
                "recorded_interval_start_utc",
                "recorded_interval_end_utc",
            )
            if "input_clock_basis" in uncertainty and key in uncertainty
        },
    }
    if uncertainty["status"] != "sampled":
        return sensitivity, day_samples

    assessments: list[dict[str, Any] | None] = []
    samples: list[dict[str, Any]] = []
    unavailable = sum(
        isinstance(state, SolarArcSampleUnavailable) for state in sample_states
    )
    for sample, state in zip(uncertainty["samples"], sample_states):
        if isinstance(state, SolarArcSampleUnavailable):
            assessments.append(None)
            missing = {
                "offset_seconds": sample["offset_seconds"],
                "effective_utc": sample["effective_utc"],
                "status": "unavailable",
                "reason_code": state.reason_code,
                **(
                    {
                        "key_years": state.key_years,
                        "supported_key_years": [0.0, MAX_KEY_YEARS],
                    }
                    if isinstance(state, SolarArcTimeRangeError)
                    else {}
                ),
            }
            samples.append({**missing, "julian_day_tt": sample["julian_day_tt"]})
            day_samples.append(
                {
                    **missing,
                    "recorded_utc": sample["recorded_utc"],
                    "julian_day_tt": sample["julian_day_tt"],
                    **(
                        {"angle_definition": sample["angle_definition"]}
                        if "angle_definition" in sample
                        else {}
                    ),
                }
            )
            continue
        day_entry, sample_entry, assessment = _build_solar_arc_sample_entry(
            sample, state, target, unavailable=unavailable
        )
        day_samples.append(day_entry)
        samples.append(sample_entry)
        assessments.append(assessment)
    count = uncertainty["sample_count"]
    summary = source_pattern_summary(assessments)
    unresolved = summary.get("unresolved_reference_sample_count", 0)
    sensitivity.update(
        **(
            {
                "status": "partial",
                "computed_sample_count": count - unavailable,
                "unavailable_sample_count": unavailable,
                "sample_scope_policy": "Keep all confirmed birth-time samples; compute only when a nominal calendar coordinate and a supported key are available",
            }
            if unavailable
            else {}
        ),
        sample_count=count,
        samples=samples,
        source_pattern={
            "source_id": "udo_rudolph_1996_abc_excerpt",
            "basis_expression": "mars.natal+jupiter.natal-zeus.natal=midheaven.solar_arc",
            **summary,
            "maximum_direct_orb_degrees": 2.0,
        },
    )
    if unresolved:
        sensitivity.update(
            status="partial", unresolved_reference_sample_count=unresolved
        )
    return sensitivity, day_samples


def _apply_solar_arc_reference_qualifications(
    analysis: dict[str, Any], layer_profile: dict[str, Any]
) -> None:
    if "reference_angle_model" in layer_profile:
        analysis["profile"]["reference_angle_model"] = layer_profile[
            "reference_angle_model"
        ]
    if "angle_definition" not in layer_profile:
        return
    angle_def = layer_profile["angle_definition"]
    analysis["profile"]["angle_definition"] = angle_def
    qualify_reference_geometry(analysis, angle_def)
    mixed = analysis["mixed_pair_geometry"]
    qualify_reference_geometry(
        {
            "dials": {
                key: {
                    "two_factor_contacts": [],
                    "three_factor_contacts": [],
                    "four_factor_contacts": [
                        *dial["arc_dependent_contacts"],
                        *dial["arc_invariant_contacts"],
                    ],
                }
                for key, dial in mixed["dials"].items()
            }
        },
        angle_def,
    )


def _resolve_solar_arc_batch(
    layer: dict[str, Any],
    birth_utc: datetime,
    analysis_datetime: datetime,
    analysis_scales: Any,
    uncertainty: dict[str, Any],
    sample_times: SpecialtySampleTimes | None,
    nominal_clock: SpecialtySampleTime | None,
    nominal_birth_tt: Any,
) -> tuple[
    SolarArcState,
    dict[str, Any],
    list[SolarArcState | SolarArcSampleUnavailable],
    SolarEphemerisBatch,
]:
    sample_states: list[SolarArcState | SolarArcSampleUnavailable] = []
    with SolarEphemerisBatch() as batch:
        nominal_state = resolve_solar_arc_state(
            birth_utc,
            layer["profile"]["julian_day_tt"],
            analysis_datetime,
            batch=batch,
            clock=nominal_clock,
            birth_tt=nominal_birth_tt,
            analysis_tt=analysis_scales.tt,
        )
        natal_index, progressed_index = nominal_state.sun_observation_indices
        batch.check_native(layer["profile"]["physical_ephemeris_source"], natal_index)
        cohorts = (PhysicalSourceCohort(), PhysicalSourceCohort())
        for cohort, index in zip(cohorts, (natal_index, progressed_index)):
            cohort.add(batch.source(index))
        target = target_sun_state(
            analysis_datetime, _batch=batch, _scales=analysis_scales
        )
        if uncertainty["status"] == "sampled":
            for index, sample in enumerate(uncertainty["samples"]):
                clock = (
                    sample_times.samples[index] if sample_times is not None else None
                )
                try:
                    computed_state = resolve_solar_arc_state(
                        (
                            datetime.fromisoformat(sample["effective_utc"])
                            if clock is None
                            else None
                        ),
                        sample["julian_day_tt"],
                        analysis_datetime,
                        batch=batch,
                        clock=clock,
                        analysis_tt=analysis_scales.tt,
                    )
                except SolarArcSampleUnavailable as error:
                    sample_states.append(error)
                    continue
                indices = computed_state.sun_observation_indices
                sample_source = uncertainty["physical_ephemeris_sources"][
                    sample["physical_source_index"]
                ]
                batch.check_native(sample_source, indices[0])
                for cohort, idx in zip(cohorts, indices):
                    cohort.add(batch.source(idx))
                sample_states.append(computed_state)
    return nominal_state, target, sample_states, batch


def enrich_solar_arc(
    payload: dict[str, Any],
    birth: AstroBirthInfo,
    analysis_datetime: datetime | None,
    *,
    sample_times: SpecialtySampleTimes | None = None,
    max_higher_factor_contacts: int | None = None,
    max_mixed_pair_contacts: int | None = None,
) -> None:
    if analysis_datetime is None:
        return
    layer = payload["midpoint_analysis"]
    if layer["status"] != "computed":
        layer["solar_arc_analysis"] = _unavailable_solar_arc_analysis(layer)
        return
    uncertainty = layer["birth_time_sensitivity"]
    analysis_scales = ephemeris_time(analysis_datetime)
    nominal_clock = (
        sample_times.samples[sample_times.nominal_index]
        if sample_times is not None
        else None
    )
    birth_utc = birth.require_utc_datetime
    if (
        nominal_clock is None
        and birth.native_epoch is not None
        and (birth.native_epoch.source_calendar is not None or birth_utc.year >= 1960)
    ):
        recorded = RecordedBirthSample(birth.native_epoch)
        nominal_clock = SpecialtySampleTime(
            recorded, recorded.epoch, recorded.nominal_calendar
        )
    nominal_birth_tt = None
    if nominal_clock is None:
        nominal_birth_tt = (
            birth.native_epoch.time.tt
            if birth.native_epoch is not None
            else utc_clock(birth_utc).tt
        )
    nominal_state, target, sample_states, batch = _resolve_solar_arc_batch(
        layer,
        birth_utc,
        analysis_datetime,
        analysis_scales,
        uncertainty,
        sample_times,
        nominal_clock,
        nominal_birth_tt,
    )
    profile: dict[str, Any] = dict(nominal_state.to_record())
    profile["sun_ephemeris_source"] = batch.result
    profile["key_source_comparison"] = progression_key_source_comparison()
    values = {f["id"]: f["longitude"] for f in layer["factors"]}
    arc = nominal_state.arc
    rotated = rotate_factors(values, arc)
    sensitivity, day_samples = _build_solar_arc_sensitivity(
        uncertainty, sample_states, target
    )
    analysis: dict[str, Any] = {
        "status": "computed",
        "ruleset_id": RULESET,
        "version": "3",
        "author": "FateBridge",
        "profile": {
            **profile,
            "orb_degrees": 1.0,
            "orb_policy": "inclusive midpoint-axis orb; implementation choice",
            "display_frame": "natal chart frame held fixed; tropical solar arc also used for a natal Lahiri display",
            "directed_factors_are_observations": False,
        },
        "directed_factors": [
            {
                "id": f["id"],
                "longitude": rotated[f["id"]],
                "natal_longitude": f["longitude"],
                "kind": f["kind"],
                "natal_model": f["model"],
                "model": "symbolic_solar_arc_rotation",
                **(
                    {key: f[key] for key in ("coordinate_basis", "angle_definition")}
                    if "coordinate_basis" in f
                    else {}
                ),
            }
            for f in layer["factors"]
        ],
        **biwheel_geometry(
            values,
            arc,
            max_higher_factor_contacts=max_higher_factor_contacts,
        ),
        "mixed_pair_geometry": mixed_pair_geometry(
            values,
            arc,
            hypothetical_ids=HYPOTHETICAL_BODIES,
            max_contacts_per_field=max_mixed_pair_contacts,
        ),
        "birth_time_sensitivity": sensitivity,
        "daily_meridian": build_day_meridian(
            natal_upper_meridian=values["midheaven"],
            solar_state=nominal_state,
            sun_observations=batch.observations,
            sample_states=sample_states,
            target=target,
            uncertainty=uncertainty,
            samples=day_samples,
            native_profile=layer["profile"],
            native_factors=layer["factors"],
            nominal_effective_utc=birth_utc.isoformat(),
            supported_key_years=(0.0, MAX_KEY_YEARS),
            sample_times=sample_times,
            nominal_clock=nominal_clock,
            nominal_birth_tt=nominal_birth_tt,
            analysis_tt=analysis_scales.tt,
        ),
        "original_table_1925": source_table_analysis(),
    }
    mixed = analysis["mixed_pair_geometry"]
    mixed["birth_time_sensitivity"] = mixed_pair_sensitivity(
        nominal_state,
        values,
        uncertainty,
        sample_states,
        nominal_angle_definition=layer["profile"].get("angle_definition"),
    )
    if mixed["birth_time_sensitivity"]["status"] in {"sampled", "partial"}:
        mixed["profile"]["birth_time_contact_sensitivity"] = (
            mixed["birth_time_sensitivity"]["status"] + "_finite_grid"
        )
    _apply_solar_arc_reference_qualifications(analysis, layer["profile"])
    layer["solar_arc_analysis"] = analysis
