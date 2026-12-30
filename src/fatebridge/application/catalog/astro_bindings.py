"""Astro bindings tool declarations and domain binding helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import (
    ServiceInputProvider,
    resolve_service,
    service_ref,
)
from fatebridge.application.tool_spec import BoundServiceCall, ServiceInput

if TYPE_CHECKING:
    from pydantic import BaseModel

calculate_core_chart_analysis = service_ref(
    "fatebridge.services.astrology", "calculate_core_chart_analysis"
)


calculate_germany_chart_analysis = service_ref(
    "fatebridge.services.astrology", "calculate_germany_chart_analysis"
)


calculate_relative_chart_analysis = service_ref(
    "fatebridge.services.astrology", "calculate_relative_chart_analysis"
)


def bind_astro_natal_chart(
    request: BaseModel,
) -> BoundServiceCall:
    from fatebridge.core.requests.astrology import AstroNatalChartRequest

    assert isinstance(request, AstroNatalChartRequest)
    arguments: dict[str, ServiceInput] = (
        dict(request.service_inputs())
        if isinstance(request, ServiceInputProvider)
        else request.model_dump()
    )
    return BoundServiceCall(
        resolve_service(calculate_core_chart_analysis),
        (),
        {**arguments, "chart_variant": "chart"},
    )


def bind_relationship_chart(
    request: BaseModel,
) -> BoundServiceCall:
    arguments: dict[str, ServiceInput] = request.model_dump()

    def party(prefix: str) -> dict[str, ServiceInput]:
        payload = {
            field: arguments[f"{prefix}_{field}"]
            for field in (
                "name",
                "birth_year",
                "birth_month",
                "birth_day",
                "birth_hour",
                "birth_time_unknown",
                "birth_minute",
                "birth_timezone",
                "birth_longitude",
                "birth_latitude",
                "birth_place",
                "use_true_solar_time",
            )
        }
        for optional_field in (
            "birth_second",
            "birth_utc_offset",
            "birth_time_window",
        ):
            key = f"{prefix}_{optional_field}"
            if key in arguments and arguments[key] is not None:
                payload[optional_field] = arguments[key]
        if not payload["name"]:
            payload["name"] = "内盘" if prefix == "inner" else "外盘"
        return payload

    optional_ct_kwargs: dict[str, ServiceInput] = {}
    if arguments["relative_mode"] == "composite_tertiary":
        for field in (
            "analysis_datetime",
            "analysis_year",
            "analysis_month",
            "analysis_day",
            "analysis_hour",
            "analysis_minute",
            "analysis_timezone",
            "composite_progression_method",
            "tertiary_month_basis",
            "tertiary_house_method",
        ):
            if field in arguments and arguments[field] is not None:
                optional_ct_kwargs[field] = arguments[field]
    return BoundServiceCall(
        resolve_service(calculate_relative_chart_analysis),
        (),
        {
            "inner_payload": party("inner"),
            "outer_payload": party("outer"),
            "relative_mode": arguments["relative_mode"],
            "house_system": arguments["house_system"],
            "zodiac_type": arguments["zodiac_type"],
            "davison_variant": arguments["davison_variant"],
            "composite_house_method": arguments.get(
                "composite_house_method", "mc_latitude"
            ),
            "high_latitude_fallback": arguments.get("high_latitude_fallback", "error"),
            **optional_ct_kwargs,
        },
    )
