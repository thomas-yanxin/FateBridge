"""Composite tertiary progression (progressed-then-composite and Davison tertiary)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fatebridge.core.astro.aspects import (
    _build_directional_relative_aspects,
    _flatten_directional_relative_aspects,
)
from fatebridge.core.astro.birth import AstroBirthInfo, build_astro_birth_info
from fatebridge.core.astro.parts import _balance, _build_planet_record
from fatebridge.core.astro.profiles import (
    _derive_engine_profile,
    _resolve_relative_house_system,
    _resolve_relative_zodiacal_mode,
)
from fatebridge.core.astro.reference import (
    BALANCE_BASIS,
    PLANET_SEQUENCE,
    RELATIVE_MODE_LABELS_ZH,
)
from fatebridge.core.astro.relationship import _synastry_points
from fatebridge.core.astro.relationship_charts import (
    _build_relative_base_chart,
    _composite_chart,
    chart_angle,
)
from fatebridge.core.astro.relationship_geometry import DAVISON_VARIANTS, davison_birth
from fatebridge.core.astro.time_scales import (
    TERTIARY_MONTH_KEYS,
    TertiaryHouseMethod,
    TertiaryMonthBasis,
)
from fatebridge.core.astro.western_points import point_attribute_name
from fatebridge.core.predictive._common import build_natal_subject
from fatebridge.core.predictive.progressions import (
    build_tertiary_progression_payload,
    calculate_tertiary_progression_clock,
)
from fatebridge.utils.civil_time import ZonedCalendar
from fatebridge.utils.timezones import format_utc_offset, parse_timezone_name

CompositeProgressionMethod = Literal["progressed_then_composite", "davison_tertiary"]


def _astro_birth_at_datetime(
    base_birth: AstroBirthInfo,
    target_local: datetime,
    *,
    name_suffix: str,
) -> AstroBirthInfo:
    offset = target_local.utcoffset()
    offset_text = format_utc_offset(offset) if offset is not None else None
    return build_astro_birth_info(
        birth_year=target_local.year,
        birth_month=target_local.month,
        birth_day=target_local.day,
        birth_hour=target_local.hour,
        birth_minute=target_local.minute,
        birth_second=target_local.second,
        birth_microsecond=target_local.microsecond,
        birth_timezone=base_birth.timezone,
        birth_utc_offset=offset_text,
        birth_longitude=base_birth.longitude,
        birth_latitude=base_birth.latitude,
        name=f"{base_birth.name}-{name_suffix}",
        birth_place=base_birth.birth_place,
        require_resolved_timezone=True,
    )


def _build_tertiary_party_chart(
    birth_info: AstroBirthInfo,
    *,
    analysis_datetime: datetime,
    house_system_info: dict[str, Any],
    zodiacal_info: dict[str, Any],
    month_basis: TertiaryMonthBasis,
    house_method: TertiaryHouseMethod,
    high_latitude_fallback: str,
) -> tuple[dict[str, Any], str]:
    prog_utc, _ = calculate_tertiary_progression_clock(
        birth_info,
        analysis_datetime=analysis_datetime,
        month_basis=month_basis,
    )
    prog_local = ZonedCalendar(
        prog_utc, parse_timezone_name(birth_info.timezone)
    ).require_datetime()
    if house_method == "quotidian_at_progressed_utc":
        prog_birth = _astro_birth_at_datetime(
            birth_info,
            prog_local,
            name_suffix="tertiary",
        )
        chart = _build_relative_base_chart(
            prog_birth,
            house_system_info=house_system_info,
            zodiacal_info=zodiacal_info,
            high_latitude_fallback=high_latitude_fallback,
        )
        return chart, prog_local.isoformat()

    natal_subject = build_natal_subject(
        birth_info,
        house_system=house_system_info["key"],
        zodiac_type=zodiacal_info["zodiac"],
        high_latitude_fallback=high_latitude_fallback,
    )
    prog_payload = build_tertiary_progression_payload(
        birth_info,
        natal_subject,
        analysis_datetime=analysis_datetime,
        house_system=house_system_info["key"],
        zodiac_type=zodiacal_info["zodiac"],
        high_latitude_fallback=high_latitude_fallback,
        month_basis=month_basis,
        house_method=house_method,
    )
    prog_subject = prog_payload.pop("subject")
    houses = prog_payload.get("houses") or []
    asc_raw = (prog_payload.get("ascendant") or {}).get("longitude")
    mc_raw = (prog_payload.get("midheaven") or {}).get("longitude")
    house_cusps = (
        [float(h["cusp_longitude"]) for h in houses] if len(houses) == 12 else None
    )
    planets: list[dict[str, Any]] = []
    positions = prog_payload.get("positions") or {}
    for pid in PLANET_SEQUENCE:
        pt = positions.get(pid)
        if not isinstance(pt, dict) or pt.get("longitude") is None:
            continue
        lon = float(pt["longitude"])
        attr = point_attribute_name(pid)
        native_pt = prog_subject.points.get(attr)
        lat = float(native_pt.latitude) if native_pt is not None else 0.0
        speed = float(native_pt.speed) if native_pt is not None else None
        decl = native_pt.declination if native_pt is not None else None
        planets.append(
            _build_planet_record(
                pid,
                lon,
                lat,
                float(asc_raw) if asc_raw is not None else 0.0,
                house_system_info["key"],
                house_cusps=house_cusps,
                longitude_speed=speed,
                declination=decl,
                houses_resolved=bool(houses),
            )
        )
    chart_profile: dict[str, Any] = {
        "chart_type": "tertiary_progression",
        "house_system": house_system_info["key"],
        "house_system_code": house_system_info.get("code"),
        "house_system_label_zh": house_system_info["label_zh"],
        "zodiac": zodiacal_info["zodiac"],
        "zodiac_label_zh": zodiacal_info["label_zh"],
        "engine_backend": prog_subject.calculation_basis.get("engine_backend"),
        "engine_precision": prog_subject.calculation_basis.get("engine_precision"),
        "ayanamsa_degrees": prog_subject.calculation_basis.get("ayanamsa_degrees"),
    }
    chart = {
        "person_info": {
            "name": f"{birth_info.name}-tertiary",
            "birth_place": birth_info.birth_place,
            "birth_timezone": birth_info.timezone,
        },
        "chart_profile": chart_profile,
        "angles": {
            "ascendant": (
                chart_angle(float(asc_raw))
                if asc_raw is not None
                else {"longitude": None, "sign": None, "sign_zh": None}
            ),
            "midheaven": (
                chart_angle(float(mc_raw))
                if mc_raw is not None
                else {"longitude": None, "sign": None, "sign_zh": None}
            ),
        },
        "houses": houses,
        "planets": planets,
        "aspects": [],
        "aspect_evidence": [],
        "element_balance": _balance(planets, "element"),
        "modality_balance": _balance(planets, "modality"),
        "balance_basis": BALANCE_BASIS,
    }
    return chart, str(prog_payload["progressed_datetime"])


def build_composite_tertiary_payload(
    inner_birth: AstroBirthInfo,
    outer_birth: AstroBirthInfo,
    *,
    analysis_datetime: datetime,
    hsys: str = "placidus",
    zodiacal: int = 0,
    davison_variant: str = "uncorrected",
    composite_house_method: str = "mc_latitude",
    composite_progression_method: CompositeProgressionMethod = "progressed_then_composite",
    tertiary_month_basis: TertiaryMonthBasis = "tropical_month",
    tertiary_house_method: TertiaryHouseMethod = "quotidian_at_progressed_utc",
    high_latitude_fallback: str = "error",
) -> dict[str, Any]:
    """Compute a composite tertiary progression chart plus aspects to the natal composite/Davison chart."""
    if davison_variant not in DAVISON_VARIANTS:
        raise ValueError("davison_variant必须为uncorrected、corrected或spherical")
    if composite_progression_method not in {
        "progressed_then_composite",
        "davison_tertiary",
    }:
        raise ValueError(
            "composite_progression_method must be progressed_then_composite or davison_tertiary"
        )
    relative_house_system = _resolve_relative_house_system(hsys)
    zodiacal_info = _resolve_relative_zodiacal_mode(zodiacal)
    inner_chart = _build_relative_base_chart(
        inner_birth,
        house_system_info=relative_house_system,
        zodiacal_info=zodiacal_info,
        high_latitude_fallback=high_latitude_fallback,
    )
    outer_chart = _build_relative_base_chart(
        outer_birth,
        house_system_info=relative_house_system,
        zodiacal_info=zodiacal_info,
        high_latitude_fallback=high_latitude_fallback,
    )
    month_key = TERTIARY_MONTH_KEYS[tertiary_month_basis]
    progression_context: dict[str, Any] = {
        "analysis_datetime": analysis_datetime.isoformat(),
        "composite_progression_method": composite_progression_method,
        "tertiary_month_basis": tertiary_month_basis,
        "tertiary_house_method": tertiary_house_method,
        "month_key_numerator": month_key.numerator,
        "month_key_denominator": month_key.denominator,
    }

    if composite_progression_method == "progressed_then_composite":
        natal_base_chart = _composite_chart(
            inner_chart,
            outer_chart,
            house_system=relative_house_system["key"],
            zodiacal_info=zodiacal_info,
            composite_house_method=composite_house_method,
            midpoint_latitude=(inner_birth.latitude + outer_birth.latitude) / 2.0,
            high_latitude_fallback=high_latitude_fallback,
        )
        inner_prog_chart, inner_prog_iso = _build_tertiary_party_chart(
            inner_birth,
            analysis_datetime=analysis_datetime,
            house_system_info=relative_house_system,
            zodiacal_info=zodiacal_info,
            month_basis=tertiary_month_basis,
            house_method=tertiary_house_method,
            high_latitude_fallback=high_latitude_fallback,
        )
        outer_prog_chart, outer_prog_iso = _build_tertiary_party_chart(
            outer_birth,
            analysis_datetime=analysis_datetime,
            house_system_info=relative_house_system,
            zodiacal_info=zodiacal_info,
            month_basis=tertiary_month_basis,
            house_method=tertiary_house_method,
            high_latitude_fallback=high_latitude_fallback,
        )
        primary_chart = _composite_chart(
            inner_prog_chart,
            outer_prog_chart,
            house_system=relative_house_system["key"],
            zodiacal_info=zodiacal_info,
            composite_house_method=composite_house_method,
            midpoint_latitude=(inner_birth.latitude + outer_birth.latitude) / 2.0,
            high_latitude_fallback=high_latitude_fallback,
        )
        primary_chart["person_info"][
            "name"
        ] = f"{inner_chart['person_info']['name']} / {outer_chart['person_info']['name']} 组合三限盘"
        primary_chart["chart_profile"]["chart_type"] = "composite_tertiary"
        progression_context["inner_progressed_datetime"] = inner_prog_iso
        progression_context["outer_progressed_datetime"] = outer_prog_iso
        derivation_policy = {
            **primary_chart["chart_profile"]["derivation_policy"],
            "method_id": "composite_tertiary_progressed_then_composite_v1",
            "positions_from_single_instant": False,
        }
        primary_chart["chart_profile"]["derivation_policy"] = derivation_policy
    else:
        relationship_birth, davison_policy = davison_birth(
            inner_birth, outer_birth, variant=davison_variant
        )
        natal_base_chart = _build_relative_base_chart(
            relationship_birth,
            house_system_info=relative_house_system,
            zodiacal_info=zodiacal_info,
            high_latitude_fallback=high_latitude_fallback,
        )
        natal_base_chart["chart_profile"].update(
            chart_type="timespace", derivation_policy=davison_policy
        )
        primary_chart, davison_prog_iso = _build_tertiary_party_chart(
            relationship_birth,
            analysis_datetime=analysis_datetime,
            house_system_info=relative_house_system,
            zodiacal_info=zodiacal_info,
            month_basis=tertiary_month_basis,
            house_method=tertiary_house_method,
            high_latitude_fallback=high_latitude_fallback,
        )
        primary_chart["person_info"][
            "name"
        ] = f"{inner_chart['person_info']['name']} / {outer_chart['person_info']['name']} 时空三限盘"
        progression_context["davison_progressed_datetime"] = davison_prog_iso
        derivation_policy = {
            **davison_policy,
            "method_id": "composite_tertiary_davison_v1",
            "positions_from_single_instant": True,
        }
        primary_chart["chart_profile"].update(
            chart_type="composite_tertiary", derivation_policy=derivation_policy
        )

    inner_synastry_points = _synastry_points(inner_chart)
    outer_synastry_points = _synastry_points(outer_chart)
    primary_synastry_points = _synastry_points(primary_chart)
    natal_base_points = _synastry_points(natal_base_chart)

    composite_tertiary_to_natal_aspects = _build_directional_relative_aspects(
        primary_synastry_points, natal_base_points
    )
    composite_to_inner_aspects = _build_directional_relative_aspects(
        primary_synastry_points, inner_synastry_points
    )
    composite_to_outer_aspects = _build_directional_relative_aspects(
        primary_synastry_points, outer_synastry_points
    )
    inner_to_outer_aspects = _build_directional_relative_aspects(
        inner_synastry_points, outer_synastry_points
    )
    synastry_aspects = sorted(
        [
            {**item, "source_chart": "inner", "target_chart": "outer"}
            for item in _flatten_directional_relative_aspects(
                inner_to_outer_aspects, source_key="source", target_key="target"
            )
        ],
        key=lambda item: (item["orb"], item["source"], item["target"]),
    )
    engine_profile = _derive_engine_profile(
        inner_chart["chart_profile"],
        outer_chart["chart_profile"],
        primary_chart["chart_profile"],
    )
    relationship_profile: dict[str, Any] = {
        "chart_type": "relative",
        "relative_mode_normalized": "composite_tertiary",
        "relative_mode_label_zh": RELATIVE_MODE_LABELS_ZH["composite_tertiary"],
        "house_system": relative_house_system["key"],
        "house_system_label_zh": relative_house_system["label_zh"],
        "zodiac_mode": zodiacal_info["zodiac"],
        "zodiac_label_zh": zodiacal_info["label_zh"],
        **engine_profile,
        "primary_layer": "composite_tertiary_chart",
        "mode_status": "implemented",
        "derivation_policy": derivation_policy,
    }
    if composite_progression_method == "davison_tertiary":
        relationship_profile["davison_variant"] = davison_variant
    return {
        "relationship_profile": relationship_profile,
        "inner_chart": inner_chart,
        "outer_chart": outer_chart,
        "chart": primary_chart,
        "natal_composite_chart": natal_base_chart,
        "progression_context": progression_context,
        "composite_tertiary_to_natal_aspects": composite_tertiary_to_natal_aspects,
        "composite_to_inner_aspects": composite_to_inner_aspects,
        "composite_to_outer_aspects": composite_to_outer_aspects,
        "synastry_aspects": synastry_aspects,
        "in_to_out_aspects": inner_to_outer_aspects,
    }
