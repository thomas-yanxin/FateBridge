"""Output contracts for Cross-Tradition Subject Profile and Compatibility bridges."""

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
from fatebridge.core.contracts.epistemic import (
    EpistemicConflict,
    UnavailableTraditionEntry,
)
from fatebridge.core.receipt_models import RunMetadata

_BridgeStatus = Literal["complete", "partial", "unavailable"]


class CrossTraditionBridgeProvenance(AuditOutput):
    """Tier-2 audit metadata for cross-tradition profile and compatibility bridges."""

    method_id: str | None = None
    tradition_order: list[str] | None = None
    ephemeris_models: list[str] | None = None
    psychometric_scales: list[str] | None = None


class CrossTraditionCoverage(PartialOutput):
    """Unified epistemic coverage envelope for cross-tradition bridge operators."""

    mode: str | None = None
    requested_analysis_status: _BridgeStatus | None = None
    requested_traditions: list[str] | None = None
    included_traditions: list[str] | None = None
    unavailable_count: int | None = None
    psychometric_scales: list[str] | None = None
    unpaired_psychometric_scales: list[str] | None = None
    birth_time_unknown: bool | None = None
    missing_inputs: list[str] | None = None


class _CrossTraditionBridgeOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: Annotated[_BridgeStatus | None, FULL_FACT] = None
    traditions: dict[str, dict[str, JsonValue]] | None = None
    coverage: CrossTraditionCoverage | None = None
    unavailable_fields: list[str] | None = None
    unavailable_traditions: list[UnavailableTraditionEntry] | None = None
    conflicts: list[EpistemicConflict] | None = None
    provenance: CrossTraditionBridgeProvenance | None = AUDIT_FACT


class CrossTraditionProfileOutput(_CrossTraditionBridgeOutput):
    """Output contract for cross_tradition_profile (Subject Profile axis)."""

    subject_profile: dict[str, JsonValue] | None = None
    structural_index: dict[str, JsonValue] | None = None
    life_events: list[dict[str, JsonValue]] | None = None


class CrossTraditionCompatibilityOutput(_CrossTraditionBridgeOutput):
    """Output contract for cross_tradition_compatibility (Relationship axis)."""

    relationship_type: str | None = None
    pair_profile: dict[str, JsonValue] | None = None
    relationship_index: dict[str, JsonValue] | None = None
