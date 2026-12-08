"""Astrodice symbols with a separate, optional astronomical context chart."""

from __future__ import annotations

from typing import Any, Literal

from fatebridge.core.astro.astrology_tables import SIGNS
from fatebridge.core.astro.context_geometry import FORTUNE_METHODS
from fatebridge.core.astro.local_chart import (
    build_local_chart_response,
    build_local_house_ring,
)
from fatebridge.core.astrodice import (
    build_symbolic_evidence,
    normalize_house,
    normalize_planet,
    normalize_sign,
    validate_context,
)
from fatebridge.utils.astro_vocab import canonical_body_id, canonical_sign_id
from fatebridge.utils.civil_time import normalize_date_text, normalize_time_text
from fatebridge.utils.coordinates import parse_geo_coordinate
from fatebridge.utils.house_systems import (
    InvalidHouseCodeError,
    OfflineHouseSystem,
    UnsupportedGauquelinError,
    normalize_zodiac_type,
    resolve_offline_house_code,
)


def _resolve_otherbu_chart_options(
    house_system: OfflineHouseSystem, zodiac_type: str
) -> tuple[OfflineHouseSystem, OfflineHouseSystem, int, str]:
    if isinstance(house_system, bool):
        raise ValueError("house_system不能为布尔值，仅用于附加天象盘")
    try:
        resolve_offline_house_code(house_system)
    except (InvalidHouseCodeError, UnsupportedGauquelinError) as exc:
        raise ValueError(str(exc)) from exc
    if not isinstance(zodiac_type, str):
        raise ValueError("zodiac_type必须为tropical或sidereal，仅用于附加天象盘")
    normalized = normalize_zodiac_type(zodiac_type)
    if normalized == "tropical":
        return house_system, house_system, 0, "tropical"
    if normalized == "sidereal":
        return house_system, house_system, 1, "sidereal"
    raise ValueError("zodiac_type必须为tropical或sidereal，仅用于附加天象盘")


def build_otherbu_result(
    *,
    date: str | None = None,
    time: str | None = None,
    timezone: str | None = None,
    utc_offset: str | None = None,
    latitude: float | str | None = None,
    longitude: float | str | None = None,
    planet_set: Literal["modern", "classical"] = "modern",
    sign: str | None = None,
    house: int | None = None,
    planet: str | None = None,
    question: str | None = None,
    house_system: OfflineHouseSystem = "equal_mc",
    zodiac_type: str = "tropical",
    fortune_method: str = "sect_reversing",
) -> dict[str, Any]:
    normalized_sign = canonical_sign_id(normalize_sign(sign))
    normalized_planet = canonical_body_id(normalize_planet(planet))
    normalized_house = normalize_house(house)
    hsys, resolved_house_system, zodiacal, normalized_zodiac_type = (
        _resolve_otherbu_chart_options(house_system, zodiac_type)
    )
    if fortune_method not in FORTUNE_METHODS:
        raise ValueError("fortune_method必须为sect_reversing或ptolemy_iii10")
    parsed_latitude = parse_geo_coordinate(latitude, axis="latitude")
    parsed_longitude = parse_geo_coordinate(longitude, axis="longitude")
    validate_context(
        date=date,
        time=time,
        timezone=timezone,
        latitude=parsed_latitude,
        longitude=parsed_longitude,
    )
    date_text = normalize_date_text(date) if date is not None else None
    time_text = normalize_time_text(time) if time is not None else None
    inputs = {
        "date": date_text,
        "time": time_text,
        "timezone": timezone,
        "latitude": parsed_latitude,
        "longitude": parsed_longitude,
        "planet_set": planet_set,
        "sign": normalized_sign,
        "house": normalized_house,
        "planet": normalized_planet,
        "question": question,
        "house_system": resolved_house_system,
        "zodiac_type": normalized_zodiac_type,
        "fortune_method": fortune_method,
    }
    evidence = build_symbolic_evidence(
        normalized_planet, normalized_sign, normalized_house
    )
    first_longitude = (
        (SIGNS.index(normalized_sign) - (normalized_house - 1)) % 12
    ) * 30.0
    # A die encodes a sign, not an exact longitude. Never copy sky bodies into it.
    dice_chart = {
        "params": {
            "chart_kind": "symbolic_whole_sign_diagram",
            "house_system_resolved": "symbolic_whole_sign",
            "engine_backend": "symbolic_rules",
            "engine_precision": "sign_and_house_only",
            "dice_house1_longitude": first_longitude,
            "dice_target_house": f"house_{normalized_house}",
            "longitude_meaning": "宫首经度仅为假设整宫轮坐标；非观测宫头或真实上升点。",
        },
        "chart": {
            "ok": True,
            "houses": build_local_house_ring(first_longitude),
            "objects": [
                {
                    "id": normalized_planet,
                    "sign": normalized_sign,
                    "house": normalized_house,
                }
            ],
            "angles": {},
        },
    }
    base_chart = None
    if date_text is not None and time_text is not None:
        base_chart = build_local_chart_response(
            date_text=date_text,
            time_text=time_text,
            timezone_name=timezone,
            utc_offset=utc_offset,
            lat=parsed_latitude,
            lon=parsed_longitude,
            tradition=planet_set == "classical",
            hsys=hsys,
            zodiacal=zodiacal,
            allow_extended_hsys=True,
            include_calculation_metadata=True,
            preserve_context_geometry=True,
            context_fortune_method=fortune_method,
        )
        base_chart["params"]["chart_kind"] = "astronomical_context_only"
        evidence["validation"]["calendar"] = "separate_astronomical_context_computed"
    return {
        "analysis_type": "西洋游戏 / 占星骰子",
        "analysis_context": inputs,
        "planet": normalized_planet,
        "sign": normalized_sign,
        "house": normalized_house,
        "dice_chart": dice_chart,
        "chart": base_chart,
        "question": question,
        **evidence,
    }
