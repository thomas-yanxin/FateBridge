"""O(1) process-generation cache identity for the solar solver."""

from __future__ import annotations

from types import ModuleType
from typing import Any

from fatebridge.core import solar_model_policy
from fatebridge.core.astro import historical_utc, utc_policy
from fatebridge.core.batch_cache import _BATCH_CACHE
from fatebridge.core.ephemeris_runtime import (
    configured_ephemeris_path,
    ephemeris_generation,
    has_swiss_data_files,
)
from fatebridge.core.jpl_ephemeris import configured_jpl_file


def loaded_clock_profile_key() -> tuple[int, int, int, int]:
    """O(1) identity of the loaded clock and leap-second tables."""
    return (
        id(utc_policy.leap_table()),
        id(utc_policy.utc_definition_source()),
        id(historical_utc.utc1960_table()),
        id(historical_utc.historical_utc_table()),
    )


def validate_solar_mode_jpl_compatibility(
    mode: str,
    jpl_file: str | None,
    *,
    swisseph_available: bool,
) -> None:
    """Enforce shared strict-JPL vs explicit solar mode and Swiss runtime rules."""
    if jpl_file is not None and mode in {
        "swiss",
        "analytic",
        "spk",
        "de440",
        "aa1996",
        "vsop2013",
    }:
        label = {"swiss": "Swiss", "vsop2013": "VSOP2013", "aa1996": "AA1996"}.get(
            mode, "analytic/SPK/DE440"
        )
        raise ValueError(
            f"Explicit {label} solar mode conflicts with strict JPL selection"
        )
    if jpl_file is not None and not swisseph_available:
        raise ModuleNotFoundError(
            "Swiss Ephemeris is required for explicitly selected JPL mode"
        )


def solar_term_cache_context(
    module: ModuleType | None, *, year: int | None = None, native_only: bool = False
) -> tuple[Any, ...]:
    """Lightweight O(1) cache key without filesystem glob/stat or json.dumps."""
    batch_cache = _BATCH_CACHE.get()
    if batch_cache is not None:
        bucket = (
            solar_model_policy.solar_year_cache_bucket(year)
            if year is not None and not native_only
            else None
        )
        cache_key = ("_solar_term_cache_context", id(module), bucket, native_only)
        cached = batch_cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[return-value]
    jpl_file = configured_jpl_file()
    mode = "native" if native_only else solar_model_policy.solar_model_policy()
    validate_solar_mode_jpl_compatibility(
        mode, jpl_file, swisseph_available=module is not None
    )
    solar_model = (
        "native_observation_only"
        if native_only
        else (
            solar_model_policy.solar_model_cache_key(year=year)
            if year is not None
            else solar_model_policy.solar_model_cache_key()
        )
    )
    result = (
        id(module),
        str(getattr(module, "version", "unknown")),
        configured_ephemeris_path(),
        ephemeris_generation(),
        has_swiss_data_files() if module is not None else False,
        jpl_file,
        loaded_clock_profile_key(),
        "solar_roots_v4",
        solar_model,
    )
    if batch_cache is not None:
        batch_cache[cache_key] = result
    return result
