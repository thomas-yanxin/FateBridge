"""Attribute runtime engine and approximation facts to an execution receipt."""

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TypeGuard
from uuid import uuid4

from pydantic import JsonValue

from fatebridge.application.tool_spec import ApproximationDetector, ServiceResult

DEFAULT_ENGINE = "fatebridge-offline"


@dataclass(frozen=True, kw_only=True)
class RuntimeInspection:
    engine: str
    has_downgraded_model: bool
    ephemeris_model: str | None = None
    has_truncated_hits: bool = False


DOWNGRADED_EPHEMERIS_MODELS = frozenset(
    {
        "moshier",
        "mixed",
        "fatebridge_analytic_solar_v1",
        "fatebridge_complete_moshier_solar_v2",
        # note (ephemeris): Bounded DE441 source coverage keeps the downgraded status.
        "fatebridge_de441_solar_v1",
    }
)


_TRUNCATED_HIT_LIST_KEYS = (
    "aspect_events",
    "aspects",
    "parallels",
    "activations",
    "candidate_windows",
    "exact_aspects",
    "ingresses",
)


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
    for list_key in _TRUNCATED_HIT_LIST_KEYS:
        items = current.get(list_key)
        total = current.get(f"{list_key}_total_count")
        if isinstance(items, list) and _is_int(total) and len(items) < total:
            return True
    return False


def _inspect_runtime(
    payload: dict[str, JsonValue],
    *,
    should_check_downgrade: bool = True,
    approximate_record: ApproximationDetector | None = None,
) -> RuntimeInspection:
    """Extract runtime engine, ephemeris_model, downgrade status, and hit truncation in one BFS pass."""
    queue: deque[JsonValue] = deque([payload])
    seen_dictionary_ids: set[int] = set()
    engine: str | None = None
    has_downgraded_model = False
    ephemeris_model: str | None = None
    has_truncated_hits_flag = False

    while queue:
        current = queue.popleft()
        if isinstance(current, dict):
            record_identity = id(current)
            if record_identity in seen_dictionary_ids:
                continue
            seen_dictionary_ids.add(record_identity)

            if engine is None:
                direct_engine = current.get("engine")
                if isinstance(direct_engine, str) and direct_engine:
                    engine = direct_engine
                else:
                    for profile_field in ("relationship_profile", "chart_profile"):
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

            model = current.get("ephemeris_model")
            if isinstance(model, str) and model:
                model_is_downgraded = model.lower() in DOWNGRADED_EPHEMERIS_MODELS
                if ephemeris_model is None or (
                    model_is_downgraded
                    and ephemeris_model.lower() not in DOWNGRADED_EPHEMERIS_MODELS
                ):
                    ephemeris_model = model
                if should_check_downgrade and not has_downgraded_model:
                    has_downgraded_model = model_is_downgraded

            if should_check_downgrade and not has_downgraded_model:
                if approximate_record is not None and approximate_record(current):
                    has_downgraded_model = True

            if not has_truncated_hits_flag:
                if _is_truncated_record(current):
                    has_truncated_hits_flag = True

            queue.extend(
                value
                for value in current.values()
                if isinstance(value, (dict, list, tuple))
            )
            continue

        if isinstance(current, (list, tuple)):
            queue.extend(
                value for value in current if isinstance(value, (dict, list, tuple))
            )

    return RuntimeInspection(
        engine=engine or DEFAULT_ENGINE,
        has_downgraded_model=has_downgraded_model,
        ephemeris_model=ephemeris_model,
        has_truncated_hits=has_truncated_hits_flag,
    )


def has_truncated_hits(payload: dict[str, JsonValue]) -> bool:
    """Return True when any dict in payload reports truncated aspect/hit events."""
    return _inspect_runtime(payload, should_check_downgrade=False).has_truncated_hits


def engine_is_approximate(engine: str) -> bool:
    """Identify orbital-approximation and mixed-precision engine labels."""
    lowered = engine.lower()
    return "approximate" in lowered or lowered.startswith("mixed")


def build_run_metadata(
    payload: dict[str, JsonValue],
    *,
    tool_name: str,
    approximate_record: ApproximationDetector | None = None,
) -> dict[str, JsonValue]:
    existing = payload.get("run_metadata")
    if isinstance(existing, dict):
        return existing

    run_id = uuid4().hex
    inspection = _inspect_runtime(payload, approximate_record=approximate_record)
    metadata: dict[str, JsonValue] = {
        "run_id": run_id,
        "tool_name": tool_name,
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "engine": inspection.engine,
        "engine_is_approximate": engine_is_approximate(inspection.engine)
        or inspection.has_downgraded_model,
    }
    if inspection.ephemeris_model is not None:
        metadata["ephemeris_model"] = inspection.ephemeris_model
    return metadata


def attach_run_metadata(
    payload: dict[str, JsonValue],
    *,
    tool_name: str,
    approximate_record: ApproximationDetector | None = None,
) -> ServiceResult:
    if isinstance(payload.get("run_metadata"), dict):
        return payload
    return {
        **payload,
        "run_metadata": build_run_metadata(
            payload, tool_name=tool_name, approximate_record=approximate_record
        ),
    }
