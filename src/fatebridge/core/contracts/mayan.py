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

_Kin = Annotated[int | None, Field(ge=1, le=260)]
_Tone = Annotated[int | None, Field(ge=1, le=13)]
_Seal = Annotated[int | None, Field(ge=1, le=20)]
_Dist = Annotated[int | None, Field(ge=0, le=130)]
_Delta = Annotated[int | None, Field(ge=0, le=259)]
_Quarter = Annotated[int | None, Field(ge=1, le=4)]


class _SealRefBase(PartialOutput):
    seal_number: _Seal = None
    seal_code: str | None = None
    seal_name_en: str | None = None
    seal_name_zh: str | None = None
    color: ColorType | None = None


class _KinSpanBase(PartialOutput):
    start_kin: _Kin = None
    end_kin: _Kin = None


class _KinCoreBase(PartialOutput):
    kin: _Kin = None
    tone: ToneOutput | None = None
    seal: SealOutput | None = None
    color: ColorType | None = None
    direction: DirectionType | None = None
    earth_family: EarthFamilyType | None = None
    wavespell: WavespellOutput | None = None
    castle: CastleOutput | None = None


class _KinFullBase(_KinCoreBase):
    oracle: DreamspellOracleOutput | None = None
    harmonic: HarmonicOutput | None = None
    chromatic: ChromaticOutput | None = None
    is_gap_portal: bool | None = None
    is_mystic_column: bool | None = None


class _KinCompareFlagsBase(PartialOutput):
    kin_distance: _Dist = None
    kin_delta_forward: _Delta = None
    same_wavespell: bool | None = None
    same_castle: bool | None = None
    same_tone: bool | None = None
    same_seal: bool | None = None
    same_color: bool | None = None
    same_earth_family: bool | None = None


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
    number: _Tone = None
    code: str | None = None
    name_en: str | None = None
    name_zh: str | None = None
    dimensional_pulsar: DimensionalPulsarType | None = None
    overtone_pulsar: OvertonePulsarType | None = None


class SealOutput(PartialOutput):
    number: _Seal = None
    code: str | None = None
    name_en: str | None = None
    name_zh: str | None = None
    maya_name: str | None = None
    clan: ClanType | None = None
    clan_name_en: str | None = None
    clan_name_zh: str | None = None


class OracleMemberOutput(_SealRefBase):
    kin: _Kin = None
    tone_number: _Tone = None
    tone_code: str | None = None


class DreamspellOracleOutput(PartialOutput):
    destiny: OracleMemberOutput | None = None
    guide: OracleMemberOutput | None = None
    analog: OracleMemberOutput | None = None
    antipode: OracleMemberOutput | None = None
    occult: OracleMemberOutput | None = None


class WavespellOutput(_SealRefBase, _KinSpanBase):
    number: _Seal = None
    position: _Tone = None


class CastleOutput(PartialOutput):
    number: int | None = Field(default=None, ge=1, le=5)
    position: int | None = Field(default=None, ge=1, le=52)
    wavespell_in_castle: _Quarter = None
    code: str | None = None
    name_en: str | None = None
    name_zh: str | None = None
    color: Literal["red", "white", "blue", "yellow", "green"] | None = None


class HarmonicOutput(_KinSpanBase):
    number: int | None = Field(default=None, ge=1, le=65)
    position: _Quarter = None
    time_cell: TimeCellType | None = None
    time_cell_name_en: str | None = None
    time_cell_name_zh: str | None = None


class ChromaticOutput(_KinSpanBase):
    number: int | None = Field(default=None, ge=1, le=52)
    position: int | None = Field(default=None, ge=1, le=5)
    color: ColorType | None = None
    clan: ClanType | None = None
    clan_name_en: str | None = None
    clan_name_zh: str | None = None


class YearBearerOutput(OracleMemberOutput):
    year_start_date: str | None = None
    year_end_date: str | None = None


class ThirteenMoonDateOutput(PartialOutput):
    moon_number: _Tone = None
    moon_tone_code: str | None = None
    moon_name_en: str | None = None
    moon_name_zh: str | None = None
    day_of_moon: int | None = Field(default=None, ge=1, le=28)
    week_number: _Quarter = None
    week_color: ColorType | None = None
    is_day_out_of_time: bool | None = None
    is_hunab_ku: bool | None = None
    plasma: int | None = Field(default=None, ge=1, le=7)
    plasma_code: str | None = None
    plasma_name_en: str | None = None
    plasma_name_zh: str | None = None
    year_bearer: YearBearerOutput | None = None


class DreamspellProfileOutput(_KinFullBase):
    is_hunab_ku_leap_day: bool | None = None
    leap_day_policy: Literal["hunab_ku_0_0_no_kin_advance"] | None = None
    adjacent_before_kin: _Kin = None
    adjacent_after_kin: _Kin = None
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
    kin_number: _Kin = None
    number: _Tone = None
    day_sign_number: _Seal = None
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


class KinRelationOutput(_KinCompareFlagsBase):
    oracle_role: OracleRoleType | None = None
    oracle_roles: list[OracleRoleType] | None = None
    tone_delta: int | None = None


class SolarReturnOutput(_KinCoreBase):
    status: str | None = None
    birthday_year: int | None = None
    is_leap_birthday_year: bool | None = None
    solar_return_date: str | None = None
    age_years: int | None = None
    destiny_cycle_year: int | None = Field(default=None, ge=0, le=51)
    destiny_castle_quarter: _Quarter = None
    destiny_castle_quarter_color: ColorType | None = None
    destiny_castle_quarter_position: _Tone = None
    is_hunab_ku_leap_day: bool | None = None
    adjacent_before_kin: _Kin = None
    adjacent_after_kin: _Kin = None
    relation_to_natal_kin: KinRelationOutput | None = None


class MayanTimingOutput(PartialOutput):
    analysis_date: str | None = None
    transit_date: MayanDateSnapshotOutput | None = None
    solar_return: SolarReturnOutput | None = None
    transit_relation_to_natal: KinRelationOutput | None = None


class CombinedKinOutput(_KinFullBase):
    pass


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
    tzolkin_distance: _Dist = None
    tzolkin_delta_forward: _Delta = None
    same_day_sign: bool | None = None
    same_tzolkin_number: bool | None = None
    same_haab_month: bool | None = None
    same_lord_of_the_night: bool | None = None


class MayanCompatibilityOutput(_KinCompareFlagsBase):
    person2: MayanDateSnapshotOutput | None = None
    combined_kin: CombinedKinOutput | None = None
    oracle_roles: PairOracleRolesOutput | None = None
    classic_maya_comparison: ClassicMayaComparisonOutput | None = None


class DestinyCycleYearEntryOutput(PartialOutput):
    cycle_year: Annotated[int | None, FULL_FACT, Field(ge=0, le=51)] = None
    gregorian_year: Annotated[int | None, FULL_FACT] = None
    solar_return_date: str | None = None
    destiny_castle_quarter: Annotated[int | None, FULL_FACT, Field(ge=1, le=4)] = None
    destiny_castle_quarter_color: Annotated[ColorType | None, FULL_FACT] = None
    destiny_castle_quarter_position: Annotated[
        int | None, FULL_FACT, Field(ge=1, le=13)
    ] = None
    is_hunab_ku_leap_day: Annotated[bool | None, FULL_FACT] = None
    adjacent_before_kin: _Kin = None
    adjacent_after_kin: _Kin = None
    kin: _Kin = None
    tone_number: _Tone = None
    tone_code: str | None = None
    seal_number: _Seal = None
    seal_code: str | None = None
    color: ColorType | None = None
    wavespell_number: _Seal = None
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
