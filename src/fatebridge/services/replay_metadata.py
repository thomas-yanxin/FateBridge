"""Slim deterministic execution receipts for shared tool execution."""

from pydantic import BaseModel, JsonValue
from typing_extensions import NotRequired, TypedDict

from fatebridge.application.tool_spec import ServiceResult, ToolSpec
from fatebridge.core.execution_context import CallClock
from fatebridge.core.reproducibility import policy_for


class ExecutionReceipt(TypedDict):
    as_of: str
    clock_timezones: NotRequired[list[str]]
    warnings: list[str]
    replay_overrides: NotRequired[dict[str, JsonValue]]
    duration_ms: float


def execution_receipt(
    spec: ToolSpec,
    request: BaseModel,
    result: ServiceResult,
    *,
    clock: CallClock,
    elapsed_ms: float,
    generated_seed: bool,
    replay_overrides: dict[str, JsonValue],
) -> ExecutionReceipt:
    policy = spec.reproducibility or policy_for(
        spec.request_model,
        has_time_defaults=spec.resolve_time_defaults is not None,
    )
    as_of = clock.instant.isoformat().replace("+00:00", "Z")
    time_defaults = [
        field
        for field in policy.current_time_fields
        if getattr(request, field, None) is None
    ]
    if spec.resolve_time_defaults is not None:
        time_defaults = spec.resolve_time_defaults(result, time_defaults)
    warnings = (
        ["current_time_frozen"]
        if clock.reads and (time_defaults or policy.implicit_current_time)
        else []
    ) + (["random_seed_generated"] if generated_seed else [])
    receipt: ExecutionReceipt = {
        "as_of": as_of,
        "warnings": warnings,
        "duration_ms": round(elapsed_ms, 3),
    }
    clock_timezones = sorted(clock.reads)
    if clock_timezones:
        receipt["clock_timezones"] = clock_timezones
    if replay_overrides:
        receipt["replay_overrides"] = replay_overrides
    return receipt
