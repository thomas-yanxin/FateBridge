"""Output contracts for Western astrology dice symbol and sky context."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import JsonValue

from fatebridge.core.contracts.astro import (
    ChartProfile,
    EphemerisReferencePoints,
    FortuneDefinition,
    HouseCondition,
    HousePositionProjection,
    LocalAngles,
    LocalChartBundle,
    LocalHouse,
    LocalObject,
    PlanetSectCondition,
    SignCondition,
    SymbolicHouse,
    TriplicityCondition,
)
from fatebridge.core.contracts.base import FULL_FACT, PartialOutput, ProjectedOutput
from fatebridge.core.receipt_models import RunMetadata


class DiceDetails(PartialOutput):
    house_number: int | None = None
    planet_kind: str | None = None
    element: str | None = None
    modality: str | None = None
    house_group: str | None = None
    sign_condition: SignCondition | None = None
    house_condition: HouseCondition | None = None
    triplicity_condition: TriplicityCondition | None = None
    planet_sect_condition: PlanetSectCondition | None = None
    symbolic_house_ring: list[SymbolicHouse] | None = None
    houses_ruled_by_rolled_planet: list[int] | None = None


class DiceValidation(PartialOutput):
    calendar: str | None = None
    classical: str | None = None


class DiceMotionPolicy(PartialOutput):
    policy_id: str | None = None
    status: Literal["computed", "partial"] | None = None
    uncomputed_points: list[str] | None = None
    reference_frame: str | None = None
    unit: Literal["degree_per_day"] | None = None
    sign_policy: str | None = None
    source_url: str | None = None
    source_sections: str | None = None
    scope: str | None = None


class DiceSkyParams(PartialOutput):
    chart_profile: ChartProfile | None = None
    birth_latitude: float | None = None
    birth_longitude: float | None = None
    coordinate_policy: str | None = None
    house_position_method: str | None = None
    house_position_projection: HousePositionProjection | None = None
    lunar_node_model: str | None = None
    fortune_definition: FortuneDefinition | None = None
    ephemeris_reference_points: EphemerisReferencePoints | None = None
    motion_policy: DiceMotionPolicy | None = None


class DiceLongitudeMotion(PartialOutput):
    longitude_speed: float | None = None
    native_longitude_speed: float | None = None
    model_longitude_speed: float | None = None
    sidereal_origin_correction: float | None = None
    source_url: str | None = None
    light_time_correction: float | None = None
    spatial_aberration_correction: float | None = None
    lunar_source_remainder_correction: float | None = None
    sidereal_origin_wrap_correction: float | None = None
    rotation_correction: float | None = None
    position_derivative_correction: float | None = None
    method_id: str | None = None
    correction_status: (
        Literal["applied", "partial", "native_only", "approximate_model"] | None
    ) = None
    unit: Literal["degree_per_day"] | None = None
    direction: (
        Literal["direct", "retrograde", "zero_instantaneous_rate", "not_computed"]
        | None
    ) = None
    reference_frame: str | None = None
    basis: str | None = None
    source_model: str | None = None


class DiceSkyObject(LocalObject):
    motion: DiceLongitudeMotion | None = None


class DiceSkyGeometry(PartialOutput):
    angles: LocalAngles | None = None
    houses: list[LocalHouse] | None = None
    objects: list[DiceSkyObject] | None = None
    ok: bool | None = None


class DiceSkyChart(PartialOutput):
    chart: DiceSkyGeometry | None = None
    params: DiceSkyParams | None = None


class AstroDiceAnalysisContext(PartialOutput):
    date: str | None = None
    time: str | None = None
    timezone: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    fortune_method: str | None = None
    house_system: str | None = None
    zodiac_type: str | None = None
    planet_set: str | None = None
    planet: str | None = None
    sign: str | None = None
    house: int | None = None
    question: JsonValue | str | None = None


class InterpretAstrologyDiceOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_context: AstroDiceAnalysisContext | None = None
    analysis_type: str | None = None
    chart: DiceSkyChart | None = None
    dice_chart: LocalChartBundle | None = None
    house: Annotated[int | None, FULL_FACT] = None
    method_id: str | None = None
    planet: Annotated[str | None, FULL_FACT] = None
    question: JsonValue | str | None = None
    sign: Annotated[str | None, FULL_FACT] = None
    symbolic_details: DiceDetails | None = None
    validation: DiceValidation | None = None
