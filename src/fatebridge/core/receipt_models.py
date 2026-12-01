"""Shared execution receipt output contracts, independent of domain models."""

from pydantic import JsonValue

from fatebridge.core.contracts.base import PartialOutput, audit_field

Object = dict[str, JsonValue]


class RunMetadata(PartialOutput):
    run_id: str | None = audit_field(full_result="non_null")
    tool_name: str | None = audit_field()
    generated_at: str | None = audit_field(full_result="non_null")
    engine: str | None = audit_field(full_result="non_null")
    engine_is_approximate: bool | None = None
    ephemeris_model: str | None = None
    as_of: str | None = None
    clock_timezones: list[str] | None = None
    replay_overrides: Object | None = None
    duration_ms: float | None = audit_field(ge=0)
    warnings: list[str] | None = None
    omitted_views: list[str] | None = None
    omitted_fields: list[str] | None = None
