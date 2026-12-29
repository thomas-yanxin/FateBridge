"""Attribute runtime engine, approximation, clock, and replay facts to an execution receipt."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TypeGuard
from uuid import uuid4

from pydantic import JsonValue

from fatebridge.core.execution_context import CallClock
from fatebridge.core.solar_model_policy import is_downgraded_ephemeris_model

DEFAULT_ENGINE = "fatebridge-offline"

_EPHEMERIS_MODEL_SINGULAR_KEYS = (
    "ephemeris_model",
    "solar_ephemeris_model",
    "anchor_ephemeris_model",
    "winter_anchor_ephemeris_model",
)
_EPHEMERIS_MODEL_COLLECTION_KEYS = (
    "ephemeris_models",
    "sun_ephemeris_models",
    "solar_ephemeris_models_observed",
    "ephemeris_models_observed",
    "planetary_models",
    "models_by_body",
)
_KNOWN_EPHEMERIS_MODELS = frozenset({"swieph", "swisseph", "jpl", "jpleph", "mixed"})
_NON_PHYSICAL_EPHEMERIS_BODIES = frozenset(
    {
        "north_node",
        "south_node",
        "mean_node",
        "true_node",
        "rahu",
        "ketu",
        "mean_apogee",
        "lilith",
        "part_of_fortune",
        "vertex",
        "east_point",
        "asc",
        "mc",
    }
)
_IGNORED_EPHEMERIS_MODEL_VALUES = frozenset(
    {
        "analytical_mean_node",
        "swisseph_analytical_mean_node",
        "swisseph_analytical_mean_apogee",
    }
)
_ENGINE_PROFILE_FIELDS = (
    "relationship_profile",
    "chart_profile",
    "calculation_basis",
)
_ENGINE_KEYS = frozenset({"engine", *_ENGINE_PROFILE_FIELDS})
_ALL_EPHEMERIS_MODEL_KEYS = frozenset(
    {
        *_EPHEMERIS_MODEL_SINGULAR_KEYS,
        *_EPHEMERIS_MODEL_COLLECTION_KEYS,
        "model",
    }
)


@dataclass(frozen=True, kw_only=True)
class RuntimeInspection:
    engine: str
    has_downgraded_model: bool
    ephemeris_model: str | None = None
    has_truncated_hits: bool = False


def _is_int(value: JsonValue) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_truncated_record(current: dict[str, JsonValue]) -> bool:
    if current.get("truncated") is True or any(
        key.endswith("_truncated") and value is True for key, value in current.items()
    ):
        return True
    for key, value in current.items():
        if not key.endswith("_returned_count") or not _is_int(value):
            continue
        prefix = key.removesuffix("_returned_count")
        total = current.get(f"{prefix}_total_count")
        if _is_int(total) and value < total:
            return True
    for key, total in current.items():
        if not _is_int(total):
            continue
        if key.endswith("_total_count"):
            list_key = key.removesuffix("_total_count")
        elif key.startswith("total_") and key.endswith("_count"):
            list_key = key.removeprefix("total_").removesuffix("_count")
        else:
            continue
        items = current.get(list_key)
        if isinstance(items, list) and len(items) < total:
            return True
    return False


def _inspect_runtime(payload: dict[str, JsonValue]) -> RuntimeInspection:
    """Extract runtime engine, ephemeris_model, downgrade status, and hit truncation in one BFS pass."""
    queue: list[JsonValue] = [payload]
    queue_idx = 0
    seen_dictionary_ids: set[int] = set()
    engine: str | None = None
    has_downgraded_model = False
    ephemeris_model: str | None = None
    has_truncated_hits_flag = False
    singular_keys = _EPHEMERIS_MODEL_SINGULAR_KEYS
    collection_keys = _EPHEMERIS_MODEL_COLLECTION_KEYS
    ignored_models = _IGNORED_EPHEMERIS_MODEL_VALUES
    known_models = _KNOWN_EPHEMERIS_MODELS
    non_physical_bodies = _NON_PHYSICAL_EPHEMERIS_BODIES
    engine_keys = _ENGINE_KEYS
    model_keys = _ALL_EPHEMERIS_MODEL_KEYS

    while queue_idx < len(queue):
        current = queue[queue_idx]
        queue_idx += 1
        if isinstance(current, dict):
            record_identity = id(current)
            if record_identity in seen_dictionary_ids:
                continue
            seen_dictionary_ids.add(record_identity)

            saw_engine = False
            saw_model = False
            saw_trunc_check = False
            for k, v in current.items():
                vt = type(v)
                if (
                    vt is dict
                    or vt is list
                    or vt is tuple
                    or isinstance(v, (dict, list, tuple))
                ):
                    queue.append(v)
                if engine is None and not saw_engine and k in engine_keys:
                    saw_engine = True
                if not saw_model and k in model_keys:
                    saw_model = True
                if not has_truncated_hits_flag and not saw_trunc_check:
                    if v is True and (k == "truncated" or k.endswith("_truncated")):
                        has_truncated_hits_flag = True
                    elif vt is int and (
                        k.endswith("_returned_count")
                        or k.endswith("_total_count")
                        or (k.startswith("total_") and k.endswith("_count"))
                    ):
                        saw_trunc_check = True

            if saw_engine:
                direct_engine = current.get("engine")
                if isinstance(direct_engine, str) and direct_engine:
                    engine = direct_engine
                else:
                    for profile_field in _ENGINE_PROFILE_FIELDS:
                        profile = current.get(profile_field)
                        if isinstance(profile, dict):
                            engine_backend = profile.get("engine_backend")
                            if isinstance(engine_backend, str) and engine_backend:
                                engine = engine_backend
                                break
                            engine_precision = profile.get("engine_precision")
                            if isinstance(engine_precision, str) and engine_precision:
                                engine = engine_precision
                                break

            if saw_model:
                observed_models: list[str] = []
                for key in singular_keys:
                    val = current.get(key)
                    if isinstance(val, str) and val and val not in ignored_models:
                        observed_models.append(val)
                raw_model = current.get("model")
                if isinstance(raw_model, str) and (
                    raw_model in known_models
                    or is_downgraded_ephemeris_model(raw_model)
                ):
                    observed_models.append(raw_model)
                for key in collection_keys:
                    coll = current.get(key)
                    if isinstance(coll, dict):
                        for body_key, val in coll.items():
                            if (
                                isinstance(body_key, str)
                                and body_key in non_physical_bodies
                            ):
                                continue
                            if (
                                isinstance(val, str)
                                and val
                                and val not in ignored_models
                            ):
                                observed_models.append(val)
                    elif isinstance(coll, (list, tuple, set, frozenset)):
                        for val in coll:
                            if (
                                isinstance(val, str)
                                and val
                                and val not in ignored_models
                            ):
                                observed_models.append(val)

                for model in observed_models:
                    model_is_downgraded = is_downgraded_ephemeris_model(model)
                    if ephemeris_model is None or (
                        model_is_downgraded
                        and (
                            not is_downgraded_ephemeris_model(ephemeris_model)
                            or (ephemeris_model == "mixed" and model != "mixed")
                        )
                    ):
                        ephemeris_model = model
                    if not has_downgraded_model:
                        has_downgraded_model = model_is_downgraded

            if saw_trunc_check and not has_truncated_hits_flag:
                if _is_truncated_record(current):
                    has_truncated_hits_flag = True
            continue

        if isinstance(current, (list, tuple)):
            for value in current:
                vt = type(value)
                if (
                    vt is dict
                    or vt is list
                    or vt is tuple
                    or isinstance(value, (dict, list, tuple))
                ):
                    queue.append(value)

    return RuntimeInspection(
        engine=engine or DEFAULT_ENGINE,
        has_downgraded_model=has_downgraded_model,
        ephemeris_model=ephemeris_model,
        has_truncated_hits=has_truncated_hits_flag,
    )


def engine_is_approximate(engine: str) -> bool:
    """Identify orbital-approximation and mixed-precision engine labels."""
    lowered = engine.lower()
    return "approximate" in lowered or lowered.startswith("mixed")


def receipt_read_clock(metadata: Mapping[str, JsonValue]) -> bool:
    """Return True when a run_metadata mapping records an implicit clock read."""
    clock_timezones = metadata.get("clock_timezones")
    warnings = metadata.get("warnings")
    return (isinstance(clock_timezones, list) and bool(clock_timezones)) or (
        isinstance(warnings, list) and "current_time_frozen" in warnings
    )


def build_execution_metadata(
    payload: dict[str, JsonValue],
    *,
    tool_name: str,
    epistemic_class: str | None = None,
    clock: CallClock,
    elapsed_ms: float,
    generated_seed: bool = False,
    replay_overrides: dict[str, JsonValue] | None = None,
    observed_ephemeris_models: Iterable[str] | None = None,
    extra_warnings: Iterable[str] = (),
) -> dict[str, JsonValue]:
    """Build the full RunMetadata dict in a single BFS pass over the service payload."""
    inspection = _inspect_runtime(payload)
    observed_models = [
        model
        for model in (observed_ephemeris_models or ())
        if isinstance(model, str)
        and model
        and model not in {"error", "unknown", "unavailable"}
    ]
    downgraded_observed = any(
        is_downgraded_ephemeris_model(model) for model in observed_models
    )
    resolved_ephemeris_model = inspection.ephemeris_model
    if resolved_ephemeris_model is None and observed_models:
        unique_observed = sorted(set(observed_models))
        resolved_ephemeris_model = (
            unique_observed[0] if len(unique_observed) == 1 else "mixed"
        )
    is_approximate = (
        engine_is_approximate(inspection.engine)
        or inspection.has_downgraded_model
        or downgraded_observed
    )
    warnings: list[JsonValue] = []
    if clock.reads:
        warnings.append("current_time_frozen")
    if generated_seed:
        warnings.append("random_seed_generated")
    if is_approximate:
        warnings.append("approximate_engine")
    if inspection.has_truncated_hits:
        warnings.append("hits_truncated")
    domain_warnings = payload.get("warnings")
    if isinstance(domain_warnings, list):
        for item in domain_warnings:
            if isinstance(item, str) and item and item not in warnings:
                warnings.append(item)
    for item in extra_warnings:
        if isinstance(item, str) and item and item not in warnings:
            warnings.append(item)

    metadata: dict[str, JsonValue] = {
        "run_id": uuid4().hex,
        "tool_name": tool_name,
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "engine": inspection.engine,
        "engine_is_approximate": is_approximate,
        "as_of": clock.instant.isoformat().replace("+00:00", "Z"),
        "warnings": warnings,
        "duration_ms": round(elapsed_ms, 3),
    }
    if epistemic_class is not None:
        metadata["epistemic_class"] = epistemic_class
    if resolved_ephemeris_model is not None:
        metadata["ephemeris_model"] = resolved_ephemeris_model
    clock_timezones: list[JsonValue] = list(sorted(clock.reads))
    if clock_timezones:
        metadata["clock_timezones"] = clock_timezones
    if replay_overrides:
        metadata["replay_overrides"] = dict(replay_overrides)
    return metadata
