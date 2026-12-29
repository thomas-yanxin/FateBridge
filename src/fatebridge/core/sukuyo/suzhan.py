"""Build a Su Zhan chart and its source-bound calendrical reading."""

from __future__ import annotations

from datetime import datetime as _dt
from typing import Any, Literal

from fatebridge.core.astro.local_chart import (
    build_local_astro_birth_info,
    build_local_chart_response,
)
from fatebridge.core.sukuyo.astronomy import (
    METHOD,
    apply_equatorial_mansions,
    build_equatorial_mansions,
)
from fatebridge.core.sukuyo.calendar import calendar_mansion, day_evidence
from fatebridge.core.sukuyo.sanjiu import DistanceRule
from fatebridge.utils.civil_clock import resolve_civil_clock
from fatebridge.utils.civil_time import normalize_date_text, normalize_time_text
from fatebridge.utils.coordinates import parse_geo_coordinate
from fatebridge.utils.house_systems import (
    InvalidHouseCodeError,
    OfflineHouseSystem,
    UnsupportedGauquelinError,
    resolve_offline_house_code,
)
from fatebridge.utils.places import DEFAULT_BIRTH_TIMEZONE


def _resolve_suzhan_chart_options(
    house_system: OfflineHouseSystem, zodiac_type: str
) -> tuple[OfflineHouseSystem, OfflineHouseSystem, int, str]:
    if isinstance(house_system, bool):
        raise ValueError("house_system不能为布尔值")
    try:
        resolve_offline_house_code(house_system)
    except (InvalidHouseCodeError, UnsupportedGauquelinError) as exc:
        raise ValueError(str(exc)) from exc
    if not isinstance(zodiac_type, str):
        raise ValueError("zodiac_type必须为tropical或sidereal。")
    token = zodiac_type.strip().casefold()
    if token == "tropical":
        return house_system, house_system, 0, "tropical"
    if token == "sidereal":
        return house_system, house_system, 1, "sidereal"
    raise ValueError("zodiac_type必须为tropical或sidereal。")


def build_suzhan_result(
    *,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int | None = None,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_latitude: float | str | None = None,
    analysis_longitude: float | str | None = None,
    chart_variant: Literal["western", "guolao"] = "western",
    house_orientation: Literal["forward", "reverse"] = "forward",
    house_start_mode: Literal["cusp", "whole_sign"] = "cusp",
    house_system: OfflineHouseSystem = "equal_mc",
    zodiac_type: str = "tropical",
    leap_month_policy: str = "unresolved",
    natal_mansion: str | None = None,
    activity: str | None = None,
    activity_details: list[str] | None = None,
    calendar_profile: str = "t1299_fullmoon27",
    calendar_day_part: str | None = None,
    textual_pada: int | None = None,
    calendar_basis: str = "chinese_hko_utc08",
    chart_requested: bool = False,
    distance_rule: DistanceRule = "symmetric",
    birth_year: int | None = None,
    target_year: int | None = None,
    urgent: bool = False,
) -> dict[str, Any]:
    hsys, resolved_house_system, zodiacal, normalized_zodiac_type = (
        _resolve_suzhan_chart_options(house_system, zodiac_type)
    )
    parsed_latitude = parse_geo_coordinate(analysis_latitude, axis="latitude")
    parsed_longitude = parse_geo_coordinate(analysis_longitude, axis="longitude")
    coordinates_supplied = parsed_latitude is not None or parsed_longitude is not None
    compute_chart = analysis_hour is not None and (
        coordinates_supplied or chart_requested
    )
    if compute_chart and (parsed_latitude is None or parsed_longitude is None):
        raise ValueError(
            "计算宿占星图需要完整经纬度，请提供analysis_latitude和analysis_longitude。"
        )
    is_guolao_variant = chart_variant == "guolao"
    local_chart_variant = "guolao_chart" if is_guolao_variant else "chart"
    local_house_start_mode = 2 if house_start_mode == "whole_sign" else 1
    local_shape_mode = 1 if house_orientation == "reverse" else 0
    if compute_chart and is_guolao_variant and (hsys != "equal_mc" or zodiacal != 0):
        raise ValueError("宿占果老盘模式暂仅支持固定离线宫制 / 黄道语义。")
    date_text = normalize_date_text(
        f"{analysis_year:04d}-{analysis_month:02d}-{analysis_day:02d}"
    )
    time_text = (
        normalize_time_text(
            f"{analysis_hour:02d}:{analysis_minute:02d}:{analysis_second:02d}"
        )
        if analysis_hour is not None
        else None
    )
    timezone_name = (
        analysis_timezone.strip()
        if isinstance(analysis_timezone, str) and analysis_timezone.strip()
        else "+08:00"
    )
    if analysis_utc_offset is not None and analysis_hour is not None:
        resolve_civil_clock(
            _dt(
                analysis_year,
                analysis_month,
                analysis_day,
                analysis_hour,
                analysis_minute,
                analysis_second,
            ),
            timezone_name,
            analysis_utc_offset,
            offset_field="analysis_utc_offset",
        )
    input_normalized: dict[str, Any] = {
        "date": date_text,
        "time": time_text,
        "timezone": timezone_name,
        "latitude": parsed_latitude,
        "longitude": parsed_longitude,
        "chart_variant": chart_variant,
        "house_orientation": house_orientation,
        "house_start_mode": house_start_mode,
        "house_system": resolved_house_system,
        "zodiac_type": normalized_zodiac_type,
        "leap_month_policy": leap_month_policy,
        "natal_mansion": natal_mansion,
        "activity": activity,
        "activity_details": activity_details or [],
        "calendar_profile": calendar_profile,
        "calendar_day_part": calendar_day_part,
        "textual_pada": textual_pada,
    }
    if calendar_basis != "chinese_hko_utc08":
        input_normalized["calendar_basis"] = calendar_basis
    if distance_rule != "symmetric":
        input_normalized["distance_rule"] = distance_rule
    if birth_year is not None:
        input_normalized["birth_year"] = birth_year
    if target_year is not None:
        input_normalized["target_year"] = target_year
    if urgent:
        input_normalized["urgent"] = urgent
    if not compute_chart:
        clock_known = analysis_hour is not None
        layer_status = (
            "not_computed_missing_coordinates"
            if clock_known
            else "not_computed_birth_time_unknown"
        )
        reason = (
            "历日宿已按所给钟时和时区计算。排星图及天文宿位需提供完整经纬度。"
            if clock_known
            else "钟时未知，已交付历法与候选证据。排星图及天文宿位需确认钟时和经纬度。"
        )
        calendar = calendar_mansion(
            date_text,
            time_text,
            timezone_name,
            utc_offset=analysis_utc_offset,
            leap_month_policy=leap_month_policy,
            calendar_profile=calendar_profile,
            calendar_day_part=calendar_day_part,
            calendar_basis=calendar_basis,
        )
        evidence = day_evidence(
            calendar,
            natal_mansion=natal_mansion,
            activity=activity,
            activity_details=activity_details,
            textual_pada=textual_pada,
            distance_rule=distance_rule,
            birth_year=birth_year,
            target_year=target_year,
            urgent=urgent,
        )
        validation: dict[str, object] = {
            "calculation_layers": {
                "calendar": calendar["status"],
                "chart": layer_status,
                "astronomy": layer_status,
            },
        }
        params = {
            "calculation_mode": (
                "calendar_with_clock" if clock_known else "calendar_date_only"
            ),
            "birth_time_known": clock_known,
            "birth_time_imputed": False,
            "coordinates_applied": False,
            "chart_computed": False,
            "astronomy_computed": False,
            "su28_method": layer_status,
            "su28_astronomical_accuracy": "not_computed",
        }
        unavail = (
            ["chart", "astronomy"]
            if clock_known
            else ["analysis_hour", "chart", "astronomy"]
        )
        if evidence.get("day_mansion") is None:
            unavail.append("sukuyo.day_mansion")
        return {
            "analysis_type": "宿占 / 宿盘",
            "status": "partial",
            "unavailable_fields": unavail,
            "coverage": {
                "mode": layer_status,
                "birth_time_known": clock_known,
                "coordinates_applied": False,
            },
            "analysis_context": input_normalized,
            "params": params,
            "chart": {},
            "sukuyo": evidence,
            "astronomy": {},
            "validation": validation,
        }
    assert time_text is not None
    response = build_local_chart_response(
        date_text=date_text,
        time_text=time_text,
        timezone_name=timezone_name,
        utc_offset=analysis_utc_offset,
        lat=parsed_latitude,
        lon=parsed_longitude,
        tradition=False,
        chart_variant=local_chart_variant,
        house_start_mode=local_house_start_mode,
        shape_mode=local_shape_mode,
        hsys=hsys,
        zodiacal=zodiacal,
        allow_extended_hsys=not is_guolao_variant,
        extra_params={
            "house_orientation": house_orientation,
            "house_start_mode": house_start_mode,
            "house_system": resolved_house_system,
            "zodiac_type": normalized_zodiac_type,
        },
    )
    chart = response["chart"]
    birth, _, _ = build_local_astro_birth_info(
        date_text=date_text,
        time_text=time_text,
        timezone_name=timezone_name,
        utc_offset=analysis_utc_offset,
        lat=parsed_latitude,
        lon=parsed_longitude,
    )
    astronomy = build_equatorial_mansions(birth)
    apply_equatorial_mansions(chart, astronomy)
    response["sukuyo"] = day_evidence(
        calendar_mansion(
            date_text,
            time_text,
            timezone_name,
            utc_offset=analysis_utc_offset,
            leap_month_policy=leap_month_policy,
            calendar_profile=calendar_profile,
            calendar_day_part=calendar_day_part,
            calendar_basis=calendar_basis,
        ),
        natal_mansion=natal_mansion,
        activity=activity,
        activity_details=activity_details,
        textual_pada=textual_pada,
        distance_rule=distance_rule,
        birth_year=birth_year,
        target_year=target_year,
        urgent=urgent,
    )
    params = dict(response["params"])
    params["su28_method"] = METHOD
    params["su28_astronomical_accuracy"] = (
        "declared_modern_anchor_model" if astronomy else "not_computed"
    )
    calculation_layers = {
        "calendar": response["sukuyo"]["calendar"]["status"],
        "chart": "computed",
        "astronomy": "computed" if astronomy else "not_computed",
    }
    validation = {
        "calculation_layers": calculation_layers,
    }
    if is_guolao_variant:
        validation["chart_source"] = {
            "classical_acceptance_passed": False,
            "full_marks_established": False,
            "limitations": [],
        }
    if params.get("house_geometry_status") == "unavailable_selected_reference":
        calculation_layers.update(
            house_geometry="unavailable_selected_reference", planet_positions="computed"
        )
    calendar_partial = calculation_layers["calendar"] == "partial"
    return {
        "analysis_type": "宿占 / 宿盘",
        "status": "partial" if calendar_partial else "complete",
        **({"unavailable_fields": ["sukuyo.day_mansion"]} if calendar_partial else {}),
        "analysis_context": input_normalized,
        "params": params,
        "chart": chart,
        "sukuyo": response["sukuyo"],
        "astronomy": astronomy,
        "validation": validation,
    }
