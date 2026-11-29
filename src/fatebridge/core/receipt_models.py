"""Shared execution receipt output contracts, independent of domain models."""

from pydantic import Field, JsonValue

from fatebridge.core.contracts.base import PartialOutput

Object = dict[str, JsonValue]


class RunMetadata(PartialOutput):
    run_id: str
    tool_name: str | None = None
    generated_at: str
    engine: str
    engine_is_approximate: bool | None = None
    as_of: str | None = None
    clock_timezones: list[str] | None = None
    replay_overrides: Object | None = None
    duration_ms: float | None = Field(default=None, ge=0)
    warnings: list[str] | None = None
    omitted_views: list[str] | None = None
    omitted_fields: list[str] | None = None
