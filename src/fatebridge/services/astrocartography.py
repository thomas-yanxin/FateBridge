"""Astrocartography (ACG), Local Space, Parans, and Relocated Charts service."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from fatebridge.core.astro.astrocartography import build_astrocartography_payload
from fatebridge.core.astro.birth import build_astro_birth_info
from fatebridge.utils.errors import calculation_guard
from fatebridge.utils.house_systems import (
    normalize_offline_zodiac_code,
    resolve_offline_house_code,
)


@calculation_guard("幸运地图分析")
def calculate_astrocartography(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_longitude: float | None = None,
    birth_latitude: float | None = None,
    birth_minute: int = 0,
    birth_timezone: str | None = None,
    name: str | None = None,
    birth_place: str | None = None,
    gender: str | None = None,  # accepted for uniform args; unused in chart math
    house_system: str | None = None,
    zodiac_type: str | None = None,
    use_true_solar_time: bool = False,
    node_mode: str = "mean",
    high_latitude_fallback: str = "error",
    target_places: Sequence[str] = (),
    target_coordinates: Sequence[Any] = (),
    orb_degrees: float = 2.0,
    country: str | None = None,
    continent: str | None = None,
    max_cities: int = 25,
    extra_bodies: Sequence[str] = (),
) -> dict[str, Any]:
    """Compute exact Astrocartography lines, Parans, Local Space, and relocated charts."""
    del gender
    if house_system is not None:
        resolve_offline_house_code(house_system)
    zodiacal = (
        None if zodiac_type is None else normalize_offline_zodiac_code(zodiac_type)
    )
    birth_info = build_astro_birth_info(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_timezone=birth_timezone,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        name=name,
        birth_place=birth_place,
        use_true_solar_time=use_true_solar_time,
        require_resolved_timezone=True,
        allow_native_solar_epoch=False,
    )
    return build_astrocartography_payload(
        birth_info,
        hsys=house_system,
        zodiacal=zodiacal,
        node_mode=node_mode,
        high_latitude_fallback=high_latitude_fallback,
        orb_degrees=orb_degrees,
        target_places=target_places,
        target_coordinates=target_coordinates,
        country=country,
        continent=continent,
        max_cities=max_cities,
        extra_bodies=extra_bodies,
    )
