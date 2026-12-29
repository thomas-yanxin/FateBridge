"""Output contracts for Cross-Tradition Timeline Alignment."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import JsonValue

from fatebridge.core.contracts.base import (
    AUDIT_FACT,
    FULL_FACT,
    AuditOutput,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.contracts.epistemic import UnavailableTraditionEntry
from fatebridge.core.receipt_models import RunMetadata

TimelineTradition = Literal["bazi", "ziwei", "western", "vedic", "guolao"]
TimelineEventTradition = Literal[
    "bazi", "ziwei", "western", "vedic", "guolao", "observation"
]
UnavailableTradition = UnavailableTraditionEntry


class TimelineEvent(PartialOutput):
    at: Annotated[str | None, FULL_FACT] = None
    end_at: str | None = None
    tradition: Annotated[TimelineEventTradition | None, FULL_FACT] = None
    event_kind: Annotated[str | None, FULL_FACT] = None
    title_fact: Annotated[str | None, FULL_FACT] = None
    facts: dict[str, JsonValue] | None = None


class TimelineCoverage(PartialOutput):
    requested_traditions: list[TimelineTradition] | None = None
    included_traditions: list[TimelineTradition] | None = None
    unavailable_count: int | None = None
    event_count: int | None = None
    events_by_tradition: dict[str, int] | None = None
    window_start_utc: str | None = None
    window_end_utc: str | None = None
    birth_time_unknown: bool | None = None
    birth_time_window: dict[str, JsonValue] | None = None
    gender: str | None = None
    boundary_flags: list[str] | None = None


class TimelineSubjectProfile(PartialOutput):
    name: str | None = None
    birth_date: str | None = None
    birth_time_unknown: bool | None = None
    birth_time_window: dict[str, JsonValue] | None = None
    gender: str | None = None
    birth_place: str | None = None
    birth_timezone: str | None = None
    birth_longitude: float | None = None
    birth_latitude: float | None = None


class TimelineAlignmentProvenance(AuditOutput):
    method_id: str | None = None
    ordering_policy: str | None = None
    timestamp_axis: str | None = None


class CrossTraditionTimelineOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: Annotated[
        Literal["complete", "partial", "unavailable"] | None, FULL_FACT
    ] = None
    birth_time_window: dict[str, JsonValue] | None = None
    subject_profile: TimelineSubjectProfile | None = None
    events: list[TimelineEvent] | None = None
    coverage: TimelineCoverage | None = None
    unavailable_fields: list[str] | None = None
    unavailable_traditions: list[UnavailableTradition] | None = None
    provenance: TimelineAlignmentProvenance | None = AUDIT_FACT
