"""Native ephemeris calls and explicit approximation fallback."""

from __future__ import annotations

import math
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from fatebridge.core.astro import runtime
from fatebridge.core.astro.angle_definitions import (
    native_ecliptic_horizon_angle_definition,
)
from fatebridge.core.astro.geometry import normalize_angle
from fatebridge.core.astro.house_axes import canonical_house_axes
from fatebridge.core.astro.iers_ut1 import active_ut1
from fatebridge.core.astro.native_coordinates import require_spherical_coordinates
from fatebridge.core.astro.native_motion import require_longitude_speed
from fatebridge.core.astro.orbits import (
    MEAN_NODE_MODEL,
    ORBITAL_MODEL,
    ApproximateEphemeris,
)
from fatebridge.core.astro.physical_sources import (
    PhysicalEphemerisTrace,
    assert_physical_configuration,
    capture_file_data_slots,
)
from fatebridge.core.astro.profiles import (
    native_factor_model,
    physical_ephemeris_summary,
)
from fatebridge.core.astro.reference import (
    EXTRA_BODY_SWISSEPH_IDS,
    NON_PHYSICAL_BODIES,
    PLANET_SEQUENCE,
    PLANET_SWISSEPH_IDS,
    TRADITIONAL_PLANETS,
)
from fatebridge.core.astro.tt_epoch import TTInstant
from fatebridge.core.astro.ut1_epoch import UT1Instant
from fatebridge.core.batch_cache import batch_cache_scope
from fatebridge.core.ephemeris_runtime import (
    EPHEMERIS_LOCK,
    _ensure_thread_ephemeris_path,
    configured_ephemeris_path,
)
from fatebridge.core.ephemeris_runtime import ephemeris_call as _ORIG_EPHEMERIS_CALL
from fatebridge.core.jpl_ephemeris import configured_jpl_file
from fatebridge.utils.errors import EphemerisSourceError


def fast_swe_call(operation: str, *args: Any, **kwargs: Any) -> Any:
    """Invoke Swiss Ephemeris directly under EPHEMERIS_LOCK for non-ephemeris metadata queries."""
    if (
        operation not in {"calc", "calc_ut"}
        and runtime.ephemeris_call is _ORIG_EPHEMERIS_CALL
        and configured_jpl_file() is None
        and active_ut1.get() is None
        and runtime.swe is not None
    ):
        with EPHEMERIS_LOCK:
            _ensure_thread_ephemeris_path()
            clean_args = tuple(
                arg.as_float() if hasattr(arg, "as_float") else arg for arg in args
            )
            clean_kwargs = {k: v for k, v in kwargs.items() if not k.startswith("_")}
            return getattr(runtime.swe, operation)(*clean_args, **clean_kwargs)
    return runtime.ephemeris_call(operation, *args, **kwargs)


def _swisseph_angles(
    julian_day: float | UT1Instant,
    longitude: float,
    latitude: float,
    *,
    julian_day_tt: float | TTInstant | None = None,
) -> dict[str, Any] | None:
    if runtime.swe is None:
        return None
    try:
        with runtime.preserve_ephemeris_path():
            _, ascmc = runtime.ephemeris_call(
                "houses_ex",
                julian_day,
                latitude,
                longitude,
                b"E",
                _julian_day_tt=julian_day_tt,
            )
    except EphemerisSourceError:
        raise
    except runtime.native_ephemeris_errors() as error:
        runtime._log_swe_runtime_failure("houses_ex", error)
        return None
    with runtime.preserve_ephemeris_path():
        ascmc, convention = canonical_house_axes(
            julian_day_ut1=julian_day,
            julian_day_tt=julian_day_tt,
            latitude=latitude,
            longitude=longitude,
            house_code=b"E",
            native_angles=ascmc,
        )
        definition = native_ecliptic_horizon_angle_definition(
            julian_day_ut1=julian_day,
            julian_day_tt=julian_day_tt,
            latitude=latitude,
            longitude=longitude,
            armc=float(ascmc[2]),
        )
    result: dict[str, Any] = {
        "ascendant": normalize_angle(float(ascmc[0])),
        "midheaven": normalize_angle(float(ascmc[1])),
    }
    if definition is not None:
        result["angle_definition"] = definition
    if convention is not None:
        result["house_axis_convention"] = convention
    return result


def _planet_set(
    chart_variant: str,
    extra_bodies: tuple[str, ...] | list[str] = (),
    *,
    node_mode: str = "mean",
) -> list[str]:
    base = (
        list(TRADITIONAL_PLANETS)
        if chart_variant in {"hellen_chart", "guolao_chart"}
        else list(PLANET_SEQUENCE)
    )
    if extra_bodies:
        seen = set(base)
        redundant_node_alias = "true_node" if node_mode == "true" else "mean_node"
        for body in extra_bodies:
            if body == redundant_node_alias and "north_node" in seen:
                continue
            if body not in seen and (
                body in PLANET_SWISSEPH_IDS
                or body in EXTRA_BODY_SWISSEPH_IDS
                or body == "south_node"
            ):
                base.append(body)
                seen.add(body)
    return base


def _resolve_swe_body_id(planet: str, *, node_mode: str = "mean") -> int | None:
    if runtime.swe is None:
        return None
    if planet == "north_node":
        return int(
            runtime.swe.TRUE_NODE if node_mode == "true" else runtime.swe.MEAN_NODE
        )
    if planet in PLANET_SWISSEPH_IDS:
        return int(PLANET_SWISSEPH_IDS[planet])
    if planet in EXTRA_BODY_SWISSEPH_IDS:
        return int(EXTRA_BODY_SWISSEPH_IDS[planet])
    return None


_UNSET_BATCH_PATH: object = object()
_BATCH_SELECTED_PATH: ContextVar[object] = ContextVar(
    "fatebridge_astro_batch_selected_path", default=_UNSET_BATCH_PATH
)
_BATCH_TRACE: ContextVar[PhysicalEphemerisTrace | None] = ContextVar(
    "fatebridge_astro_batch_trace", default=None
)


@contextmanager
def astro_scan_ephemeris_scope() -> Iterator[None]:
    """Share one ephemeris path check, batch cache, and trace across multi-step scans."""
    if (
        _BATCH_TRACE.get() is not None
        and _BATCH_SELECTED_PATH.get() is not _UNSET_BATCH_PATH
    ):
        with batch_cache_scope():
            yield
        return
    selected = configured_ephemeris_path()
    trace = PhysicalEphemerisTrace()
    tok_path = _BATCH_SELECTED_PATH.set(selected)
    tok_trace = _BATCH_TRACE.set(trace)
    try:
        with batch_cache_scope():
            yield
        assert_physical_configuration(selected)
        trace.finish()
    finally:
        _BATCH_TRACE.reset(tok_trace)
        _BATCH_SELECTED_PATH.reset(tok_path)


def _swisseph_planet_state(
    planet: str,
    julian_day: float | None = None,
    *,
    julian_day_tt: float | TTInstant | None = None,
    source_trace: PhysicalEphemerisTrace | None = None,
    include_declination: bool = True,
    node_mode: str = "mean",
) -> tuple[dict[str, float], str] | None:
    """One coherent physical state, with optional shared batch file tracing."""
    if runtime.swe is None:
        return None
    if planet == "south_node":
        north = _swisseph_planet_state(
            "north_node",
            julian_day,
            julian_day_tt=julian_day_tt,
            source_trace=source_trace,
            include_declination=include_declination,
            node_mode=node_mode,
        )
        if north is None:
            return None
        north_state, model = north
        south_state: dict[str, float] = {
            "longitude": normalize_angle(north_state["longitude"] + 180.0),
            "latitude": -float(north_state["latitude"]),
            "longitude_speed": float(north_state["longitude_speed"]),
        }
        if "declination" in north_state:
            south_state["declination"] = -float(north_state["declination"])
        return south_state, model

    body_id = _resolve_swe_body_id(planet, node_mode=node_mode)
    if body_id is None:
        return None
    operation = "calc" if julian_day_tt is not None else "calc_ut"
    if julian_day_tt is not None:
        epoch: float | None = (
            julian_day_tt
            if type(julian_day_tt) is float
            else TTInstant.from_value(julian_day_tt).as_float()
        )
    else:
        epoch = julian_day
    if epoch is None or not math.isfinite(epoch):
        raise ValueError("A finite TT or UT1 Julian day is required")
    active_batch_trace = _BATCH_TRACE.get()
    trace = (
        source_trace
        if source_trace is not None
        else (
            active_batch_trace
            if active_batch_trace is not None
            else PhysicalEphemerisTrace()
        )
    )
    physical = planet not in NON_PHYSICAL_BODIES
    batch_selected = _BATCH_SELECTED_PATH.get()
    check_path = batch_selected is _UNSET_BATCH_PATH
    selected: str | None = (
        configured_ephemeris_path()
        if check_path
        else batch_selected  # type: ignore[assignment]
    )
    captured_file_data: list[tuple[int, str, float, float, int]] | None = None
    captured_eq_file_data: list[tuple[int, str, float, float, int]] | None = None
    getter = getattr(runtime.swe, "get_current_file_data", None)
    try:
        with EPHEMERIS_LOCK:
            coordinates, flag = fast_swe_call(
                operation,
                epoch,
                body_id,
                runtime.swe.FLG_SWIEPH | runtime.swe.FLG_SPEED,
            )
            if physical and flag >= 0 and getter is not None:
                m_tmp = runtime.ephemeris_model_from_retflag(flag)
                if m_tmp in {"swieph", "jpl"}:
                    captured_file_data = capture_file_data_slots(getter, m_tmp)
    except EphemerisSourceError:
        raise
    except runtime.native_ephemeris_errors() as error:
        runtime._log_swe_runtime_failure(operation, error)
        return None
    if check_path:
        assert_physical_configuration(selected)
    if flag < 0:
        runtime._log_swe_runtime_failure(operation, RuntimeError(f"retflag={flag}"))
        return None
    model = runtime.ephemeris_model_from_retflag(flag)
    longitude_speed = require_longitude_speed(coordinates, flag, runtime.swe.FLG_SPEED)
    longitude, latitude, _ = require_spherical_coordinates(
        coordinates, flag, native=runtime.swe
    )
    if physical:
        trace.observe(planet, model, file_data=captured_file_data)
    state: dict[str, float] = {
        "longitude": normalize_angle(longitude),
        "latitude": latitude,
        "longitude_speed": longitude_speed,
    }
    if include_declination:
        try:
            with EPHEMERIS_LOCK:
                equatorial, eq_flag = fast_swe_call(
                    operation,
                    epoch,
                    body_id,
                    runtime.swe.FLG_SWIEPH | runtime.swe.FLG_EQUATORIAL,
                )
                if physical and eq_flag >= 0 and getter is not None:
                    eq_m_tmp = runtime.ephemeris_model_from_retflag(eq_flag)
                    if eq_m_tmp in {"swieph", "jpl"}:
                        captured_eq_file_data = capture_file_data_slots(
                            getter, eq_m_tmp
                        )
        except EphemerisSourceError:
            raise
        except runtime.native_ephemeris_errors() as error:
            runtime._log_swe_runtime_failure(operation + "(equatorial)", error)
        else:
            if eq_flag >= 0:
                if physical:
                    trace.observe(
                        planet,
                        runtime.ephemeris_model_from_retflag(eq_flag),
                        file_data=captured_eq_file_data,
                    )
                _, declination, _ = require_spherical_coordinates(
                    equatorial, eq_flag, native=runtime.swe, equatorial=True
                )
                state["declination"] = declination
    if check_path:
        assert_physical_configuration(selected)
    if source_trace is None and active_batch_trace is None:
        trace.finish()
    return state, native_factor_model(body_id, flag)


def _swisseph_planet_lon_speed_tt(
    planet: str,
    julian_day_tt: float,
    *,
    node_mode: str = "mean",
) -> tuple[float, float, str] | None:
    """Fast dict-free TT (longitude, longitude_speed, model) with identical physical guards."""
    swe = runtime.swe
    if swe is None:
        return None
    if planet == "south_node":
        north = _swisseph_planet_lon_speed_tt(
            "north_node", julian_day_tt, node_mode=node_mode
        )
        if north is None:
            return None
        return normalize_angle(north[0] + 180.0), north[1], north[2]
    body_id = _resolve_swe_body_id(planet, node_mode=node_mode)
    if body_id is None:
        return None
    epoch = (
        julian_day_tt
        if type(julian_day_tt) is float
        else TTInstant.from_value(julian_day_tt).as_float()
    )
    if not math.isfinite(epoch):
        raise ValueError("A finite TT or UT1 Julian day is required")
    active_batch_trace = _BATCH_TRACE.get()
    trace = (
        active_batch_trace
        if active_batch_trace is not None
        else PhysicalEphemerisTrace()
    )
    physical = planet not in NON_PHYSICAL_BODIES
    batch_selected = _BATCH_SELECTED_PATH.get()
    check_path = batch_selected is _UNSET_BATCH_PATH
    selected: str | None = (
        configured_ephemeris_path()
        if check_path
        else batch_selected  # type: ignore[assignment]
    )
    captured_file_data: list[tuple[int, str, float, float, int]] | None = None
    getter = getattr(swe, "get_current_file_data", None)
    try:
        with EPHEMERIS_LOCK:
            coordinates, flag = fast_swe_call(
                "calc",
                epoch,
                body_id,
                swe.FLG_SWIEPH | swe.FLG_SPEED,
            )
            if physical and flag >= 0 and getter is not None:
                m_tmp = runtime.ephemeris_model_from_retflag(flag)
                if m_tmp in {"swieph", "jpl"}:
                    captured_file_data = capture_file_data_slots(getter, m_tmp)
    except EphemerisSourceError:
        raise
    except runtime.native_ephemeris_errors() as error:
        runtime._log_swe_runtime_failure("calc", error)
        return None
    if check_path:
        assert_physical_configuration(selected)
    if flag < 0:
        runtime._log_swe_runtime_failure("calc", RuntimeError(f"retflag={flag}"))
        return None
    model = runtime.ephemeris_model_from_retflag(flag)
    longitude_speed = require_longitude_speed(coordinates, flag, swe.FLG_SPEED)
    longitude, _, _ = require_spherical_coordinates(coordinates, flag, native=swe)
    if physical:
        trace.observe(planet, model, file_data=captured_file_data)
        if active_batch_trace is None:
            trace.finish()
    elif active_batch_trace is None:
        trace.finish()
    return (
        normalize_angle(longitude),
        longitude_speed,
        native_factor_model(body_id, flag),
    )


@dataclass(frozen=True)
class PlanetStateBatch:
    states: dict[str, dict[str, float]]
    precision: str
    backend: str
    physical_model: str
    models: dict[str, str]
    fallback: ApproximateEphemeris | None
    unavailable_bodies: tuple[str, ...] = ()


def _build_planet_states(
    chart_variant: str,
    julian_day: float,
    *,
    julian_day_tt: float | TTInstant | None = None,
    source_trace: PhysicalEphemerisTrace | None = None,
    node_mode: str = "mean",
    extra_bodies: tuple[str, ...] | list[str] = (),
    include_declination: bool = True,
) -> PlanetStateBatch:
    """Build one batch; a caller-supplied trace keeps its outer endpoint owner."""
    if configured_jpl_file() is not None and runtime.swe is None:
        raise ModuleNotFoundError(
            "Swiss Ephemeris is required for explicitly selected JPL mode"
        )
    planet_names = _planet_set(
        chart_variant, extra_bodies=extra_bodies, node_mode=node_mode
    )
    ephemeris_states: dict[str, dict[str, float]] = {}
    models: dict[str, str] = {}
    unavailable_bodies: list[str] = []
    native_count = 0
    fallback = None
    active_batch_trace = _BATCH_TRACE.get()
    trace = (
        source_trace
        if source_trace is not None
        else (
            active_batch_trace
            if active_batch_trace is not None
            else PhysicalEphemerisTrace()
        )
    )
    with runtime.preserve_ephemeris_path():
        selected = configured_ephemeris_path()
        token = _BATCH_SELECTED_PATH.set(selected)
        try:
            for planet in planet_names:
                result = _swisseph_planet_state(
                    planet,
                    julian_day,
                    julian_day_tt=julian_day_tt,
                    source_trace=trace,
                    include_declination=include_declination,
                    node_mode=node_mode,
                )
                if result is not None:
                    state, model = result
                    ephemeris_states[planet] = state
                    models[planet] = model
                    native_count += 1
                elif planet in EXTRA_BODY_SWISSEPH_IDS:
                    unavailable_bodies.append(planet)
                else:
                    if fallback is None:
                        fallback = ApproximateEphemeris(julian_day, julian_day_tt)
                    if planet == "south_node":
                        north = fallback.state("north_node")
                        ephemeris_states[planet] = {
                            "longitude": normalize_angle(north["longitude"] + 180.0),
                            "latitude": -float(north["latitude"]),
                            "longitude_speed": float(north["longitude_speed"]),
                        }
                        models[planet] = MEAN_NODE_MODEL
                    else:
                        ephemeris_states[planet] = fallback.state(planet)
                        models[planet] = (
                            MEAN_NODE_MODEL if planet == "north_node" else ORBITAL_MODEL
                        )
                        trace.observe(planet, models[planet])
            assert_physical_configuration(selected)
            if source_trace is None:
                trace.finish()
        finally:
            _BATCH_SELECTED_PATH.reset(token)

    if native_count == len(ephemeris_states):
        return PlanetStateBatch(
            ephemeris_states,
            "ephemeris_runtime_model",
            "swisseph_api",
            physical_ephemeris_summary(models),
            models,
            None,
            tuple(unavailable_bodies),
        )
    return PlanetStateBatch(
        ephemeris_states,
        (
            "mixed_precision_runtime_model"
            if native_count
            else "approximate_orbital_model"
        ),
        (
            "swisseph_api_with_analytic_fallback"
            if native_count
            else "fatebridge_analytic_ephemerides"
        ),
        physical_ephemeris_summary(models),
        models,
        fallback,
        tuple(unavailable_bodies),
    )
