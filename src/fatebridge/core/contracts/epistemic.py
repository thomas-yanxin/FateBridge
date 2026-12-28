"""Shared epistemic state contracts for coverage, conflicts, and unavailable traditions."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import JsonValue

from fatebridge.core.contracts.base import FULL_FACT, PartialOutput
from fatebridge.core.receipt_models import EpistemicClass as EpistemicClass

EpistemicStatus = Literal["complete", "partial", "unavailable"]


class EpistemicConflict(PartialOutput):
    """Structured factual conflict between computed results and/or registered sources."""

    conflict_id: str | None = None
    scope: str | None = None
    kind: str | None = None
    computed_value: JsonValue | None = None
    reference_values: list[JsonValue] | None = None
    sources: list[str] | None = None


class UnavailableTraditionEntry(PartialOutput):
    """Structured record of one tradition omitted due to missing prerequisites."""

    tradition: Annotated[str | None, FULL_FACT] = None
    reason: Annotated[str | None, FULL_FACT] = None
    missing_prerequisites: list[str] | None = None


class PsychometricCoverageOutput(PartialOutput):
    """Unified epistemic coverage envelope for psychometric scoring and comparison."""

    mode: Literal["questionnaire", "questionnaire_pair"] | None = None
    requested_analysis_status: (
        Literal["complete", "partial", "insufficient_items"] | None
    ) = None
    answered_count: int | None = None
    missing_count: int | None = None
    total_items: int | None = None
    scored_dimensions: list[str] | None = None
    prorated_dimensions: list[str] | None = None
    unscored_dimensions: list[str] | None = None
    person1_status: str | None = None
    person2_status: str | None = None
    missing_inputs: list[str] | None = None


class SourceComparisonCoverageOutput(PartialOutput):
    """Unified epistemic coverage envelope for classical source comparison."""

    mode: Literal["classical_source_index"] | None = None
    requested_analysis_status: Literal["complete", "partial"] | None = None
    literal_match_count: int | None = None
    known_annotation_count: int | None = None
    unknown_or_unannotated_count: int | None = None
    missing_inputs: list[str] | None = None
