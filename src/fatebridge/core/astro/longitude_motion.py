"""Source-derived nutation-in-obliquity rotation rate for native apparent motion."""

from __future__ import annotations

import math
from importlib.metadata import version
from typing import Any

from fatebridge.core.astro import runtime
from fatebridge.core.astro.lunar_motion import SOURCE_VERSION
from fatebridge.core.astro.native_identity import binding_distribution_version
from fatebridge.utils.errors import EphemerisSourceError

NUTATION_STEP_DAYS = 0.0001  # NUT_SPEED_INTV in the inspected native source.


def nutation_obliquity_rate(
    julian_day_tt: float, context: dict[str, Any]
) -> float | None:
    swe = runtime.swe
    native_version = str(getattr(swe, "version", "unavailable"))
    binding_version = binding_distribution_version(swe, version)
    previous = context.get("tropical_rotation")
    if (
        previous is not None
        and previous["epoch_jd_tt"] == julian_day_tt
        and previous.get("native_version") == native_version
        and previous.get("binding_version") == binding_version
    ):
        cached = previous.get("nutation_obliquity_rate_degrees_per_day")
        return float(cached) if cached is not None else None
    policy: dict[str, Any] = {
        "method_id": "native_nutation_ecliptic_rotation_derivative_v1",
        "epoch_jd_tt": julian_day_tt,
        "native_version": native_version,
        "binding_version": binding_version,
        "source_function": "pyswisseph2.10.3.2/libswe/sweph.c:app_pos_rest,swi_nutate",
        "step_days": NUTATION_STEP_DAYS,
        "scope": "Nutation-in-obliquity part of the final ecliptic rotation derivative. Native NONUT/sidereal rates do not receive this term. Not a complete precession or apparent-speed certification.",
    }
    if swe is None or (native_version, binding_version) != SOURCE_VERSION:
        context["tropical_rotation"] = {
            **policy,
            "status": "not_applied",
            "reason": "unverified_native_version",
        }
        return None
    values = []
    for epoch in (julian_day_tt, julian_day_tt - NUTATION_STEP_DAYS):
        coordinates, flags = runtime.ephemeris_call(
            "calc", epoch, swe.ECL_NUT, swe.FLG_SWIEPH
        )
        if (
            flags < 0
            or len(coordinates) < 4
            or not all(math.isfinite(x) for x in coordinates[:4])
        ):
            raise EphemerisSourceError("coordinate_values_unavailable")
        values.append(float(coordinates[3]))
    rate = (values[0] - values[1]) / NUTATION_STEP_DAYS
    context["tropical_rotation"] = {
        **policy,
        "status": "applied",
        "nutation_obliquity_rate_degrees_per_day": rate,
    }
    return rate
