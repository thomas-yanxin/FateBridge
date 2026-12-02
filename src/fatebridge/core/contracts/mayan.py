"""Public output contracts for Mayan Calendar (Dreamspell 13-Moon & Classic Maya GMT)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from fatebridge.core.contracts.base import (
    FULL_FACT,
    AuditOutput,
    PartialOutput,
    ProjectedOutput,
    audit_field,
)
from fatebridge.core.mayan.calendar import (
    ClanType,
    ColorType,
    DimensionalPulsarType,
    DirectionType,
    EarthFamilyType,
    LordOfNightType,
    OracleRoleType,
    OvertonePulsarType,
    TimeCellType,
)
from fatebridge.core.receipt_models import RunMetadata


class MayanProvenance(AuditOutput):
    method_id: str | None = None
    dreamspell_system: str | None = None
    dreamspell_anchor_date: str | None = None
    dreamspell_anchor_kin: int | None = None
    leap_day_policy: str | None = None
    classic_correlation: str | None = None
    gmt_correlation_constant: int | None = None
    classic_epoch_jdn: int | None = None
    classic_epoch_long_count: str | None = None
    classic_epoch_tzolkin: str | None = None
    classic_epoch_haab: str | None = None
    classic_epoch_lord_of_the_night: str | None = None
    calendar_round_epoch_anchor: str | None = None
    calendar_basis: str | None = None
    gap_portal_count: int | None = None
    gap_symmetry_rule: str | None = None


class ToneOutput(PartialOutput):
    number: int | None = Field(default=None, ge=1, le=13)
    code: str | None = None
    name_en: str | None = None
    name_zh: str | None = None
    dimensional_pulsar: DimensionalPulsarType | None = None
    overtone_pulsar: OvertonePulsarType | None = None


class SealOutput(PartialOutput):
    number: int | None = Field(default=None, ge=1, le=20)
    code: str | None = None
    name_en: str | None = None
    name_zh: str | None = None
    maya_name: str | None = None
    clan: ClanType | None = None
    clan_name_en: str | None = None
    clan_name_zh: str | None = None


class OracleMemberOutput(PartialOutput):
    kin: int | None = Field(default=None, ge=1, le=260)
    tone_number: int | None = Field(default=None, ge=1, le=13)
    tone_code: str | None = None
    seal_number: int | None = Field(default=None, ge=1, le=20)
    seal_code: str | None = None
    seal_name_en: str | None = None
    seal_name_zh: str | None = None
    color: ColorType | None = None


class DreamspellOracleOutput(PartialOutput):
    destiny: OracleMemberOutput | None = None
    guide: OracleMemberOutput | None = None
    analog: OracleMemberOutput | None = None
    antipode: OracleMemberOutput | None = None
    occult: OracleMemberOutput | None = None


class WavespellOutput(PartialOutput):
    number: int | None = Field(default=None, ge=1, le=20)
    position: int | None = Field(default=None, ge=1, le=13)
    start_kin: int | None = Field(default=None, ge=1, le=260)
    end_kin: int | None = Field(default=None, ge=1, le=260)
    seal_number: int | None = Field(default=None, ge=1, le=20)
    seal_code: str | None = None
    seal_name_en: str | None = None
    seal_name_zh: str | None = None
    color: ColorType | None = None


class CastleOutput(PartialOutput):
    number: int | None = Field(default=None, ge=1, le=5)
    position: int | None = Field(default=None, ge=1, le=52)
    wavespell_in_castle: int | None = Field(default=None, ge=1, le=4)
    code: str | None = None
    name_en: str | None = None
    name_zh: str | None = None
    color: Literal["red", "white", "blue", "yellow", "green"] | None = None


class HarmonicOutput(PartialOutput):
    number: int | None = Field(default=None, ge=1, le=65)
    position: int | None = Field(default=None, ge=1, le=4)
    start_kin: int | None = Field(default=None, ge=1, le=260)
    end_kin: int | None = Field(default=None, ge=1, le=260)
    time_cell: TimeCellType | None = None
    time_cell_name_en: str | None = None
    time_cell_name_zh: str | None = None


class ChromaticOutput(PartialOutput):
    number: int | None = Field(default=None, ge=1, le=52)
    position: int | None = Field(default=None, ge=1, le=5)
    color: ColorType | None = None
    clan: ClanType | None = None
    clan_name_en: str | None = None
    clan_name_zh: str | None = None
    start_kin: int | None = Field(default=None, ge=1, le=260)
    end_kin: int | None = Field(default=None, ge=1, le=260)


class YearBearerOutput(PartialOutput):
    kin: int | None = Field(default=None, ge=1, le=260)
    tone_number: int | None = Field(default=None, ge=1, le=13)
    tone_code: str | None = None
    seal_number: int | None = Field(default=None, ge=1, le=20)
    seal_code: str | None = None
    seal_name_en: str | None = None
    seal_name_zh: str | None = None
    color: ColorType | None = None
    year_start_date: str | None = None
    year_end_date: str | None = None


class ThirteenMoonDateOutput(PartialOutput):
    moon_number: int | None = Field(default=None, ge=1, le=13)
    moon_tone_code: str | None = None
    moon_name_en: str | None = None
    moon_name_zh: str | None = None
    day_of_moon: int | None = Field(default=None, ge=1, le=28)
    week_number: int | None = Field(default=None, ge=1, le=4)
    week_color: ColorType | None = None
    is_day_out_of_time: bool | None = None
    is_hunab_ku: bool | None = None
    plasma: int | None = Field(default=None, ge=1, le=7)
    plasma_code: str | None = None
    plasma_name_en: str | None = None
    plasma_name_zh: str | None = None
    year_bearer: YearBearerOutput | None = None


class DreamspellProfileOutput(PartialOutput):
    is_hunab_ku_leap_day: bool | None = None
    leap_day_policy: Literal["hunab_ku_0_0_no_kin_advance"] | None = None
    adjacent_before_kin: int | None = Field(default=None, ge=1, le=260)
    adjacent_after_kin: int | None = Field(default=None, ge=1, le=260)
    kin: int | None = Field(default=None, ge=1, le=260)
    tone: ToneOutput | None = None
    seal: SealOutput | None = None
    color: ColorType | None = None
    direction: DirectionType | None = None
    earth_family: EarthFamilyType | None = None
    oracle: DreamspellOracleOutput | None = None
    wavespell: WavespellOutput | None = None
    castle: CastleOutput | None = None
    harmonic: HarmonicOutput | None = None
    chromatic: ChromaticOutput | None = None
    is_gap_portal: bool | None = None
    is_mystic_column: bool | None = None
    thirteen_moon_date: ThirteenMoonDateOutput | None = None


class LongCountOutput(PartialOutput):
    baktun: int | None = None
    katun: int | None = Field(default=None, ge=0, le=19)
    tun: int | None = Field(default=None, ge=0, le=19)
    uinal: int | None = Field(default=None, ge=0, le=17)
    kin: int | None = Field(default=None, ge=0, le=19)
    formatted: str | None = None
    total_days_from_epoch: int | None = None
    julian_day_number: int | None = None


class TzolkinOutput(PartialOutput):
    kin_number: int | None = Field(default=None, ge=1, le=260)
    number: int | None = Field(default=None, ge=1, le=13)
    day_sign_number: int | None = Field(default=None, ge=1, le=20)
    maya_name: str | None = None
    code: str | None = None
    name_zh: str | None = None
    formatted: str | None = None


class HaabOutput(PartialOutput):
    day: int | None = Field(default=None, ge=0, le=19)
    month_index: int | None = Field(default=None, ge=1, le=19)
    month_code: str | None = None
    month_maya: str | None = None
    month_zh: str | None = None
    is_wayeb: bool | None = None
    formatted: str | None = None


class ClassicMayaProfileOutput(PartialOutput):
    correlation_constant: Literal[584283] | None = None
    long_count: LongCountOutput | None = None
    tzolkin: TzolkinOutput | None = None
    haab: HaabOutput | None = None
    year_bearer: TzolkinOutput | None = None
    lord_of_the_night: LordOfNightType | None = None
    calendar_round_day: int | None = Field(default=None, ge=1, le=18980)


class MayanDateSnapshotOutput(PartialOutput):
    gregorian_date: str | None = None
    dreamspell: DreamspellProfileOutput | None = None
    classic_maya: ClassicMayaProfileOutput | None = None


class KinRelationOutput(PartialOutput):
    oracle_role: OracleRoleType | None = None
    oracle_roles: list[OracleRoleType] | None = None
    kin_distance: int | None = Field(default=None, ge=0, le=130)
    kin_delta_forward: int | None = Field(default=None, ge=0, le=259)
    tone_delta: int | None = None
    same_wavespell: bool | None = None
    same_castle: bool | None = None
    same_tone: bool | None = None
    same_seal: bool | None = None
    same_color: bool | None = None
    same_earth_family: bool | None = None


class SolarReturnOutput(PartialOutput):
    status: str | None = None
    birthday_year: int | None = None
    is_leap_birthday_year: bool | None = None
    solar_return_date: str | None = None
    age_years: int | None = None
    destiny_cycle_year: int | None = Field(default=None, ge=0, le=51)
    destiny_castle_quarter: int | None = Field(default=None, ge=1, le=4)
    destiny_castle_quarter_color: ColorType | None = None
    destiny_castle_quarter_position: int | None = Field(default=None, ge=1, le=13)
    is_hunab_ku_leap_day: bool | None = None
    adjacent_before_kin: int | None = Field(default=None, ge=1, le=260)
    adjacent_after_kin: int | None = Field(default=None, ge=1, le=260)
    kin: int | None = Field(default=None, ge=1, le=260)
    tone: ToneOutput | None = None
    seal: SealOutput | None = None
    color: ColorType | None = None
    direction: DirectionType | None = None
    earth_family: EarthFamilyType | None = None
    wavespell: WavespellOutput | None = None
    castle: CastleOutput | None = None
    relation_to_natal_kin: KinRelationOutput | None = None


class MayanTimingOutput(PartialOutput):
    analysis_date: str | None = None
    transit_date: MayanDateSnapshotOutput | None = None
    solar_return: SolarReturnOutput | None = None
    transit_relation_to_natal: KinRelationOutput | None = None


class CombinedKinOutput(PartialOutput):
    kin: int | None = Field(default=None, ge=1, le=260)
    tone: ToneOutput | None = None
    seal: SealOutput | None = None
    color: ColorType | None = None
    direction: DirectionType | None = None
    earth_family: EarthFamilyType | None = None
    oracle: DreamspellOracleOutput | None = None
    wavespell: WavespellOutput | None = None
    castle: CastleOutput | None = None
    harmonic: HarmonicOutput | None = None
    chromatic: ChromaticOutput | None = None
    is_gap_portal: bool | None = None
    is_mystic_column: bool | None = None


class PairOracleRolesOutput(PartialOutput):
    person2_in_person1_oracle: list[OracleRoleType] | None = None
    person1_in_person2_oracle: list[OracleRoleType] | None = None
    person2_primary_role_in_person1: OracleRoleType | None = None
    person1_primary_role_in_person2: OracleRoleType | None = None
    is_destiny_twin: bool | None = None
    is_analog_pair: bool | None = None
    is_antipode_pair: bool | None = None
    is_occult_pair: bool | None = None
    person2_guides_person1: bool | None = None
    person1_guides_person2: bool | None = None


class ClassicMayaComparisonOutput(PartialOutput):
    tzolkin_distance: int | None = Field(default=None, ge=0, le=130)
    tzolkin_delta_forward: int | None = Field(default=None, ge=0, le=259)
    same_day_sign: bool | None = None
    same_tzolkin_number: bool | None = None
    same_haab_month: bool | None = None
    same_lord_of_the_night: bool | None = None


class MayanCompatibilityOutput(PartialOutput):
    person2: MayanDateSnapshotOutput | None = None
    combined_kin: CombinedKinOutput | None = None
    oracle_roles: PairOracleRolesOutput | None = None
    same_wavespell: bool | None = None
    same_castle: bool | None = None
    same_tone: bool | None = None
    same_seal: bool | None = None
    same_color: bool | None = None
    same_earth_family: bool | None = None
    kin_distance: int | None = Field(default=None, ge=0, le=130)
    kin_delta_forward: int | None = Field(default=None, ge=0, le=259)
    classic_maya_comparison: ClassicMayaComparisonOutput | None = None


class DestinyCycleYearEntryOutput(PartialOutput):
    cycle_year: Annotated[int | None, FULL_FACT] = Field(default=None, ge=0, le=51)
    gregorian_year: Annotated[int | None, FULL_FACT] = None
    solar_return_date: str | None = None
    destiny_castle_quarter: Annotated[int | None, FULL_FACT] = Field(
        default=None, ge=1, le=4
    )
    destiny_castle_quarter_color: Annotated[ColorType | None, FULL_FACT] = None
    destiny_castle_quarter_position: Annotated[int | None, FULL_FACT] = Field(
        default=None, ge=1, le=13
    )
    is_hunab_ku_leap_day: Annotated[bool | None, FULL_FACT] = None
    adjacent_before_kin: int | None = Field(default=None, ge=1, le=260)
    adjacent_after_kin: int | None = Field(default=None, ge=1, le=260)
    kin: int | None = Field(default=None, ge=1, le=260)
    tone_number: int | None = Field(default=None, ge=1, le=13)
    tone_code: str | None = None
    seal_number: int | None = Field(default=None, ge=1, le=20)
    seal_code: str | None = None
    color: ColorType | None = None
    wavespell_number: int | None = Field(default=None, ge=1, le=20)
    castle_number: int | None = Field(default=None, ge=1, le=5)
    is_gap_portal: bool | None = None
    oracle_role_to_natal: OracleRoleType | None = None


class MayanCalendarOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    natal: Annotated[MayanDateSnapshotOutput | None, FULL_FACT] = None
    timing: MayanTimingOutput | None = None
    compatibility: MayanCompatibilityOutput | None = None
    destiny_cycle_52_years: Annotated[
        list[DestinyCycleYearEntryOutput] | None, FULL_FACT
    ] = None
    destiny_cycle_52_years_total_count: int | None = None
    destiny_cycle_52_years_truncated: bool | None = None
    provenance: MayanProvenance | None = audit_field(full_result="non_null")
