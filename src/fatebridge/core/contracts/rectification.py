"""Output contracts for deterministic birth-time candidate diff and event rectification."""

from __future__ import annotations

from typing import Annotated, Literal

from fatebridge.core.contracts.base import (
    FULL_FACT,
    OpenJsonValue,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.receipt_models import RunMetadata


class RectificationPersonInfo(PartialOutput):
    name: str | None = None
    birth_date: str | None = None
    gender: str | None = None
    birth_place: str | None = None
    birth_timezone: str | None = None
    birth_longitude: float | None = None
    birth_latitude: float | None = None
    use_true_solar_time: bool | None = None


class RectificationSearchWindow(PartialOutput):
    start_hour: int | None = None
    end_hour: int | None = None
    slot_policy: str | None = None
    candidate_count: int | None = None


class RectificationBaziMarkers(PartialOutput):
    year_pillar: str | None = None
    month_pillar: str | None = None
    day_pillar: str | None = None
    hour_pillar: str | None = None
    hour_stem_ten_god: str | None = None
    hour_hidden_stems: list[dict[str, str]] | None = None
    dayun_direction: str | None = None
    dayun_start_age: float | None = None
    dayun_start_at: str | None = None
    first_dayun: str | None = None


class RectificationZiweiMarkers(PartialOutput):
    ming_palace: str | None = None
    ming_branch: str | None = None
    ming_main_stars: list[str] | None = None
    shen_palace: str | None = None
    shen_branch: str | None = None
    wuxing_ju: str | None = None
    daxian_direction: str | None = None


class RectificationWesternMarkers(PartialOutput):
    asc_longitude: float | None = None
    asc_sign: str | None = None
    asc_sign_zh: str | None = None
    mc_longitude: float | None = None
    mc_sign: str | None = None
    mc_sign_zh: str | None = None
    moon_longitude: float | None = None
    moon_sign: str | None = None
    moon_sign_zh: str | None = None


class RectificationVedicMarkers(PartialOutput):
    lagna_sign: str | None = None
    lagna_longitude: float | None = None
    rising_nakshatra: str | None = None
    moon_rashi: str | None = None
    moon_nakshatra: str | None = None
    moon_pada: int | None = None


class RectificationHumanDesignMarkers(PartialOutput):
    type: str | None = None
    authority: str | None = None
    profile: str | None = None
    definition: str | None = None
    incarnation_cross: str | None = None


class RectificationCandidate(PartialOutput):
    slot_id: Annotated[str | None, FULL_FACT] = None
    hour: int | None = None
    minute: int | None = None
    shichen: str | None = None
    local_datetime: str | None = None
    bazi: RectificationBaziMarkers | None = None
    ziwei: RectificationZiweiMarkers | None = None
    western: RectificationWesternMarkers | None = None
    vedic: RectificationVedicMarkers | None = None
    human_design: RectificationHumanDesignMarkers | None = None


class DiscriminatingSlotValue(PartialOutput):
    slot_id: Annotated[str | None, FULL_FACT] = None
    value: OpenJsonValue | None = None


class DiscriminatingAxisOutput(PartialOutput):
    axis: str | None = None
    tradition: str | None = None
    distinct_values: list[OpenJsonValue] | None = None
    slot_values: list[DiscriminatingSlotValue] | None = None


class EventCandidateSlotHit(PartialOutput):
    slot_id: str | None = None
    bazi_hits: list[dict[str, OpenJsonValue]] | None = None
    western_hits: list[dict[str, OpenJsonValue]] | None = None
    ziwei_hits: list[dict[str, OpenJsonValue]] | None = None


class EventCandidateHits(PartialOutput):
    date: str | None = None
    label: str | None = None
    anchor_status: Literal["ambiguous_local_time", "nonexistent_local_time"] | None = (
        None
    )
    liunian_pillar: str | None = None
    ziwei_lunar_year_stem: str | None = None
    candidate_hits: list[EventCandidateSlotHit] | None = None


class BirthTimeRectificationOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: Literal["complete", "partial"] | None = None
    person_info: RectificationPersonInfo | None = None
    traditions: Annotated[list[str] | None, FULL_FACT] = None
    search_window: RectificationSearchWindow | None = None
    candidates: Annotated[list[RectificationCandidate] | None, FULL_FACT] = None
    invariant_markers: dict[str, dict[str, OpenJsonValue]] | None = None
    discriminating_axes: list[DiscriminatingAxisOutput] | None = None
    event_hits: list[EventCandidateHits] | None = None
    unavailable_fields: list[str] | None = None
