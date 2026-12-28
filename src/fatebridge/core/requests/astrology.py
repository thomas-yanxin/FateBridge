"""Request contracts for astrology."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Annotated, ClassVar, Literal

from pydantic import (
    AwareDatetime,
    Field,
    ValidatorFunctionWrapHandler,
    WrapValidator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from fatebridge.core.requests.base import (
    FateBridgeBaseRequest,
    OfflineHouseValidatorMixin,
    apply_place_location,
)
from fatebridge.core.requests.birth import (
    BirthTimeWindowMixin,
    OptionalUnknownBirthHour,
    RelativePairBirthDateShorthandMixin,
    RelativePairBirthTimeShorthandMixin,
    RelativePairBirthTimeWindowMixin,
    RequiredBirthLocationMixin,
    _AstroBirthBaseFields,
)
from fatebridge.utils.astro_vocab import ExtraBodyName, ZodiacType
from fatebridge.utils.house_systems import (
    OFFLINE_HOUSE_CODE_NOTE,
    OfflineHouseSystem,
)

SUBMICROSECOND_TARGET = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}.[0-9]{2}:[0-9]{2}:[0-9]{2}[.,][0-9]{6}0*[1-9]"
)

NUMERIC_TARGET = re.compile(
    r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
)


def _exact_target_datetime(
    value: object, validate: ValidatorFunctionWrapHandler
) -> datetime:
    # Match only a fractional tail in the original label after Pydantic has
    # accepted its syntax. The parser's minute offset cannot cancel that tail.
    moment: datetime = validate(value)
    if isinstance(value, bytes):
        value = value.decode()
    if isinstance(value, str) and SUBMICROSECOND_TARGET.match(value):
        raise ValueError("Target datetime must be representable to the microsecond")
    if isinstance(value, float):
        timestamp = Decimal.from_float(value)
    elif isinstance(value, str) and NUMERIC_TARGET.fullmatch(value):
        try:
            timestamp = Decimal(value)
        except InvalidOperation as error:
            raise ValueError("Invalid target timestamp") from error
    else:
        return moment

    # Keep Speedate's unit threshold, applied to the supplied value once.
    # The decimal tuple scales exactly, regardless of the caller's context.
    sign, digits, exponent = timestamp.as_tuple()
    if not isinstance(exponent, int):
        raise ValueError("Target timestamp must be finite")
    scale = 3 if timestamp.copy_abs() > 20_000_000_000 else 6
    microseconds = round(Decimal((sign, digits, exponent + scale)))
    try:
        return datetime(1970, 1, 1, tzinfo=moment.tzinfo) + timedelta(
            microseconds=microseconds
        )
    except OverflowError as error:
        raise ValueError("Target timestamp is outside datetime range") from error


_ExactTargetDatetime = Annotated[AwareDatetime, WrapValidator(_exact_target_datetime)]


class _AstroChartFields(
    RequiredBirthLocationMixin, OfflineHouseValidatorMixin, _AstroBirthBaseFields
):
    """Shared offline house-system and zodiac fields for Western chart requests."""

    house_system: OfflineHouseSystem | None = Field(
        default=None,
        description=(
            "Optional canonical offline snake_case house system override; if omitted, "
            "FateBridge keeps each chart variant's historical default."
        )
        + OFFLINE_HOUSE_CODE_NOTE,
    )
    zodiac_type: ZodiacType | None = Field(
        default=None,
        description=(
            "Optional offline zodiac override ('tropical' or 'sidereal'); if omitted, "
            "FateBridge keeps each chart variant's historical default."
        ),
    )


class AstroChartRequest(BirthTimeWindowMixin, _AstroChartFields):
    """Request model for offline astrology chart generation."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        *_AstroChartFields.input_constraints,
        "birth_time_unknown=true requires omitting birth_hour, birth_minute, and birth_second; otherwise birth_hour or birth_time_window is required",
    )

    birth_hour: OptionalUnknownBirthHour = None
    birth_time_unknown: bool = Field(
        default=False,
        description="明确声明出生时刻未知；仅在为 true 时允许省略 birth_hour，按当日民用零点至23:59:59采样行星范围并置空宫位与上升点",
    )
    use_true_solar_time: bool = Field(
        default=False,
        description=(
            "Compute apparent solar time adjustment (longitude + equation of time) while "
            "preserving the recorded civil physical instant. Default OFF; set true to "
            "report true_solar correction alongside the chart."
        ),
    )

    @model_validator(mode="after")
    def _validate_unknown_birth_hour(self) -> "AstroChartRequest":
        if self.birth_time_unknown:
            if (
                self.birth_hour is not None
                or "birth_minute" in self.model_fields_set
                or "birth_second" in self.model_fields_set
            ):
                raise PydanticCustomError(
                    "conflicting_unknown_birth_time",
                    "birth_time_unknown=True 时不能同时提供 birth_hour / birth_minute / birth_second",
                    {"path": "birth_hour"},
                )
        elif self.birth_hour is None and self.birth_time_window is None:
            raise PydanticCustomError(
                "missing_birth_hour",
                "缺少出生时辰 birth_hour；如确实未知请显式设置 birth_time_unknown=True",
                {"path": "birth_hour"},
            )
        return self


class SolarBirthClockFields(_AstroChartFields):
    """Shared birth clock basis and seconds for Germany and 13-sector charts."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "birth_clock_basis != 'civil' requires omitting birth_timezone",
    )

    birth_hour: int = Field(ge=0, le=23, description="Birth hour (0-23)")

    birth_clock_basis: Literal["civil", "local_mean_solar", "local_apparent_solar"] = (
        Field(
            default="civil",
            description=(
                "Confirmed basis of the supplied birth clock label: civil uses birth_timezone; "
                "local_mean_solar (LMT) or local_apparent_solar (LAT) uses longitude and modeled "
                "UT1/TT with birth_timezone omitted."
            ),
        )
    )
    birth_second: int = Field(
        default=0,
        ge=0,
        le=59,
        description=(
            "Recorded birth second (0..59), if known. Omitted seconds use the start of the "
            "supplied minute; this does not certify exact recording precision. Leap-second labels "
            "are not represented."
        ),
    )

    @model_validator(mode="after")
    def _validate_solar_birth_timezone(self) -> "SolarBirthClockFields":
        if self.birth_clock_basis != "civil" and self.birth_timezone is not None:
            raise PydanticCustomError(
                "conflicting_solar_birth_timezone",
                "Explicit solar birth labels must omit birth_timezone",
                {"path": "birth_timezone"},
            )
        return self


class AstroSpecialtyRequest(SolarBirthClockFields):
    """Germany and equal13 charts with explicitly confirmed time uncertainty."""

    birth_time_uncertainty_minutes: float | None = Field(
        default=None,
        ge=0,
        le=120,
        allow_inf_nan=False,
        description="User-confirmed +/- minutes around the recorded birth instant. None means unknown, not exact. Recalculates factors and the published source pattern / equal13 assignments on a UTC grid no wider than 30 seconds; samples are not a continuous-interval proof or probabilities.",
    )


class AstroGermanyRequest(AstroSpecialtyRequest):
    """Optional target instant enables the explicit true-solar-arc layer."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "max_mixed_pair_contacts requires analysis_datetime",
    )

    high_latitude_fallback: Literal["error", "porphyry", "whole_sign"] = Field(
        default="error",
        description="Fallback when the requested quadrant houses cannot be computed: error (default), porphyry, or whole_sign.",
    )
    dial_degrees: Literal["90", "22.5"] = Field(
        default="90",
        description="Dial modulus scope: '90' (default) computes 90° and 45° dials; '22.5' additionally computes the 22.5° dial.",
    )
    sensitive_point_query: str | None = Field(
        default=None,
        description="Optional sensitive point formula 'A+B-C' (e.g. 'Mars+Jupiter-Zeus') to evaluate against all chart factors.",
    )
    analysis_datetime: _ExactTargetDatetime | None = Field(
        default=None,
        description="Optional ISO target instant with timezone offset for true-solar-arc biwheel geometry and the explicitly named Witte-1924 ecliptic day-meridian equation. Uses a 365.25-day Julian symbolic year key, within 0..150 key years after effective birth. Omit for natal only. Symbolic directions/meridians are not physical target positions or event-success probabilities.",
    )
    max_higher_factor_contacts: int | None = Field(
        default=None,
        ge=1,
        le=500,
        description="Optional cap on three-factor and four-factor contacts returned per dial, sorted by tightest orb (default null returns all contacts within orb).",
    )
    max_mixed_pair_contacts: int | None = Field(
        default=None,
        ge=1,
        le=200,
        description="Optional cap on arc-dependent and arc-invariant mixed-pair relation groups returned per dial when analysis_datetime is set (default null returns all groups within orb).",
    )

    @model_validator(mode="after")
    def _validate_germany_mode_options(self) -> "AstroGermanyRequest":
        if (
            self.analysis_datetime is None
            and "max_mixed_pair_contacts" in self.model_fields_set
        ):
            raise PydanticCustomError(
                "invalid_mode_parameters",
                "max_mixed_pair_contacts 仅在传入 analysis_datetime 时生效，未传 analysis_datetime 时不能显式指定",
                {"path": "max_mixed_pair_contacts"},
            )
        return self


class WesternSpecializedChartRequest(SolarBirthClockFields):
    """Unified request model for thirteen_sector, hellenistic, hamburg_midpoint, and harmonic charts."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "chart_kind-specific fields are rejected for incompatible chart_kind values",
        "birth_clock_basis != 'civil' requires chart_kind in {'thirteen_sector', 'hamburg_midpoint'} and omitting birth_timezone",
    )

    birth_time: str | None = Field(
        default=None,
        description=(
            "出生时刻简写。hellenistic 仅接受 HH:MM，须省略 birth_second，"
            "即使为零也不可传。其他盘型接受 HH:MM 或 HH:MM:SS。"
        ),
    )
    chart_kind: Literal[
        "thirteen_sector", "hellenistic", "hamburg_midpoint", "harmonic"
    ] = Field(
        description=(
            "专题西占盘型：thirteen_sector（13等分扇区盘）、hellenistic（古典希腊盘）、"
            "hamburg_midpoint（汉堡学派22因素中点盘）或 harmonic（调波盘）"
        )
    )
    house_system: OfflineHouseSystem | None = Field(
        default=None,
        description=(
            "Optional canonical snake_case house system across the 10 offline house systems "
            "(harmonic defaults to placidus)."
        )
        + OFFLINE_HOUSE_CODE_NOTE,
    )
    use_true_solar_time: bool = Field(
        default=False,
        description="Compute true solar time correction (hellenistic only, civil clock basis).",
    )
    birth_time_uncertainty_minutes: float | None = Field(
        default=None,
        ge=0,
        le=120,
        allow_inf_nan=False,
        description="User-confirmed +/- minutes around recorded birth instant (thirteen_sector / hamburg_midpoint only).",
    )
    # hamburg_midpoint fields
    high_latitude_fallback: Literal["error", "porphyry", "whole_sign"] = Field(
        default="error",
        description="High-latitude house fallback (hamburg_midpoint only).",
    )
    dial_degrees: Literal["90", "22.5"] = Field(
        default="90",
        description="Dial modulus scope (hamburg_midpoint only): '90' or '22.5'.",
    )
    sensitive_point_query: str | None = Field(
        default=None,
        description="Optional sensitive point formula 'A+B-C' (hamburg_midpoint only).",
    )
    analysis_datetime: _ExactTargetDatetime | None = Field(
        default=None,
        description="Optional ISO target instant with offset for solar arc biwheel (hamburg_midpoint only).",
    )
    max_higher_factor_contacts: int | None = Field(
        default=None,
        ge=1,
        le=500,
        description="Optional cap on 3/4-factor dial contacts (hamburg_midpoint only).",
    )
    max_mixed_pair_contacts: int | None = Field(
        default=None,
        ge=1,
        le=200,
        description="Optional cap on mixed-pair groups when analysis_datetime is set (hamburg_midpoint only).",
    )
    # harmonic fields
    harmonic: int = Field(
        default=9,
        ge=1,
        le=360,
        description="Harmonic number H (1-360, harmonic only).",
    )
    orb_limit: float = Field(
        default=2.0,
        ge=0,
        le=15,
        description="Conjunction orb limit in degrees (harmonic only).",
    )

    @classmethod
    def batch_context_fields(
        cls, explicit_args: Mapping[str, object]
    ) -> frozenset[str]:
        return (
            frozenset({"analysis_datetime"})
            if explicit_args.get("chart_kind") == "hamburg_midpoint"
            else frozenset()
        )

    @model_validator(mode="after")
    def _validate_specialized_chart(self) -> "WesternSpecializedChartRequest":
        fields_set = self.model_fields_set
        harmonic_fields = frozenset({"harmonic", "orb_limit"})
        hamburg_fields = frozenset(
            {
                "high_latitude_fallback",
                "dial_degrees",
                "sensitive_point_query",
                "analysis_datetime",
                "max_higher_factor_contacts",
                "max_mixed_pair_contacts",
            }
        )
        if self.chart_kind != "harmonic":
            bad_h = sorted(fields_set & harmonic_fields)
            if bad_h:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    f"{bad_h[0]} 仅可用于 chart_kind='harmonic'",
                    {"path": bad_h[0]},
                )
        if self.chart_kind != "hamburg_midpoint":
            bad_g = sorted(fields_set & hamburg_fields)
            if bad_g:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    f"{bad_g[0]} 仅可用于 chart_kind='hamburg_midpoint'",
                    {"path": bad_g[0]},
                )
        if self.chart_kind not in {"thirteen_sector", "hamburg_midpoint"}:
            if (
                "birth_time_uncertainty_minutes" in fields_set
                and self.birth_time_uncertainty_minutes is not None
            ) or "birth_time_uncertainty_minutes" in fields_set:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    "birth_time_uncertainty_minutes 仅可用于 chart_kind='thirteen_sector' 或 'hamburg_midpoint'",
                    {"path": "birth_time_uncertainty_minutes"},
                )
            if "birth_clock_basis" in fields_set or self.birth_clock_basis != "civil":
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    "birth_clock_basis 仅可用于 chart_kind='thirteen_sector' 或 'hamburg_midpoint'",
                    {"path": "birth_clock_basis"},
                )
        if self.chart_kind != "hellenistic" and (
            "use_true_solar_time" in fields_set or self.use_true_solar_time
        ):
            raise PydanticCustomError(
                "invalid_mode_parameters",
                "use_true_solar_time 仅可用于 chart_kind='hellenistic'",
                {"path": "use_true_solar_time"},
            )
        if self.chart_kind == "hellenistic" and (
            "birth_second" in fields_set or self.birth_second != 0
        ):
            raise PydanticCustomError(
                "invalid_mode_parameters",
                "birth_second 不适用于 chart_kind='hellenistic'，简写请用 HH:MM",
                {"path": "birth_second"},
            )

        base_birth: dict[str, object] = {
            "birth_year": self.birth_year,
            "birth_month": self.birth_month,
            "birth_day": self.birth_day,
            "birth_hour": self.birth_hour,
            "birth_minute": self.birth_minute,
            "birth_timezone": self.birth_timezone,
            "birth_utc_offset": self.birth_utc_offset,
            "birth_longitude": self.birth_longitude,
            "birth_latitude": self.birth_latitude,
            "birth_place": self.birth_place,
            "name": self.name,
        }
        if self.chart_kind == "harmonic":
            from fatebridge.core.requests.western_lifespan import AstroHarmonicRequest

            harmonic_payload: dict[str, object] = {
                **base_birth,
                "birth_second": self.birth_second,
                "harmonic": self.harmonic,
                "orb_limit": self.orb_limit,
            }
            if self.house_system is not None:
                harmonic_payload["house_system"] = self.house_system
            if self.zodiac_type is not None:
                harmonic_payload["zodiac_type"] = self.zodiac_type
            AstroHarmonicRequest.model_validate(harmonic_payload)
            return self

        if self.chart_kind == "hellenistic":
            AstroChartRequest.model_validate(
                {
                    **base_birth,
                    "house_system": self.house_system,
                    "zodiac_type": self.zodiac_type,
                    "use_true_solar_time": self.use_true_solar_time,
                }
            )
            return self

        if self.chart_kind == "thirteen_sector":
            AstroSpecialtyRequest.model_validate(
                {
                    **base_birth,
                    "birth_second": self.birth_second,
                    "birth_clock_basis": self.birth_clock_basis,
                    "house_system": self.house_system,
                    "zodiac_type": self.zodiac_type,
                    "birth_time_uncertainty_minutes": self.birth_time_uncertainty_minutes,
                }
            )
            return self

        germany_payload: dict[str, object] = {
            **base_birth,
            "birth_second": self.birth_second,
            "birth_clock_basis": self.birth_clock_basis,
            "house_system": self.house_system,
            "zodiac_type": self.zodiac_type,
            "birth_time_uncertainty_minutes": self.birth_time_uncertainty_minutes,
            "high_latitude_fallback": self.high_latitude_fallback,
            "dial_degrees": self.dial_degrees,
            "sensitive_point_query": self.sensitive_point_query,
            "analysis_datetime": self.analysis_datetime,
            "max_higher_factor_contacts": self.max_higher_factor_contacts,
        }
        if "max_mixed_pair_contacts" in fields_set:
            germany_payload["max_mixed_pair_contacts"] = self.max_mixed_pair_contacts
        AstroGermanyRequest.model_validate(germany_payload)
        return self


class AstroNatalChartRequest(AstroChartRequest):
    """Natal astrology chart request with optional apparent-solar position layer."""

    birth_second: int = Field(default=0, ge=0, le=59, description="出生秒数 0–59")
    node_mode: Literal["mean", "true"] = Field(
        default="mean",
        description="Lunar node mode: 'mean' (default) or 'true' (osculating true node).",
    )
    high_latitude_fallback: Literal["error", "porphyry", "whole_sign"] = Field(
        default="error",
        description="Fallback when the requested quadrant houses cannot be computed: error (default), porphyry, or whole_sign.",
    )
    max_aspects: int | None = Field(
        default=None,
        ge=1,
        le=200,
        description="Optional cap on returned aspects sorted by tightest orb; null returns all aspects within the selected orb/body filters.",
    )
    extra_bodies: list[ExtraBodyName] = Field(
        default_factory=list,
        description="Optional additional bodies/points to compute alongside the 11 standard chart points.",
    )
    apparent_model: Literal["native", "opaque_solar"] = Field(
        default="native",
        description=(
            "native retains the native chart. opaque_solar additionally returns standalone "
            "geocentric apparent_model_positions, with finite-source solar deflection outside "
            "an opaque 695700 km Sun and zero deflection for intercepted rays. Requires local "
            "barycentric ephemeris files and the jpl extra. This position layer does not "
            "recompute native planets, speeds, houses, aspects or readings; its tropical "
            "IAU2006/2000A frame is explicit even for a sidereal native chart."
        ),
    )


class AstroRelativeFlatRequest(
    OfflineHouseValidatorMixin,
    RelativePairBirthTimeShorthandMixin,
    RelativePairBirthTimeWindowMixin,
    RelativePairBirthDateShorthandMixin,
    FateBridgeBaseRequest,
):
    """Flat (non-nested) relative/synastry chart request for tool surfaces."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "inner and outer each require birth_place OR (birth_longitude and birth_latitude); composite_house_method requires relative_mode in {'composite', 'composite_tertiary'}",
        "composite_tertiary requires exact birth hours for both parties and forbids unknown birth times/windows",
    )

    davison_variant: Literal["uncorrected", "corrected", "spherical"] = Field(
        default="uncorrected",
        description="Davison variant for timespace/marks/davison_tertiary: uncorrected, MC-axis corrected, or spherical geographic midpoint.",
    )

    inner_use_true_solar_time: bool = Field(
        default=False, description="Use apparent solar time for the inner chart"
    )
    outer_use_true_solar_time: bool = Field(
        default=False, description="Use apparent solar time for the outer chart"
    )

    inner_birth_year: int = Field(ge=1, le=9999, description="Inner chart birth year")
    inner_birth_month: int = Field(ge=1, le=12, description="Inner chart birth month")
    inner_birth_day: int = Field(ge=1, le=31, description="Inner chart birth day")
    inner_birth_hour: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="Inner chart birth hour; omit only when inner_birth_time_unknown=True",
    )
    inner_birth_time_unknown: bool = Field(
        default=False,
        description="内盘出生时刻未知声明；为 true 时按当日行星采样评估不变合盘相位",
    )
    inner_birth_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="Inner longitude (optional when inner_birth_place is given)",
    )
    inner_birth_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Inner latitude (optional when inner_birth_place is given)",
    )
    outer_birth_year: int = Field(ge=1, le=9999, description="Outer chart birth year")
    outer_birth_month: int = Field(ge=1, le=12, description="Outer chart birth month")
    outer_birth_day: int = Field(ge=1, le=31, description="Outer chart birth day")
    outer_birth_hour: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="Outer chart birth hour; omit only when outer_birth_time_unknown=True",
    )
    outer_birth_time_unknown: bool = Field(
        default=False,
        description="外盘出生时刻未知声明；为 true 时按当日行星采样评估不变合盘相位",
    )
    outer_birth_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="Outer longitude (optional when outer_birth_place is given)",
    )
    outer_birth_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Outer latitude (optional when outer_birth_place is given)",
    )
    inner_name: str | None = Field(default=None, description="Inner chart name")
    outer_name: str | None = Field(default=None, description="Outer chart name")
    inner_birth_place: str | None = Field(default=None, description="Inner birth place")
    outer_birth_place: str | None = Field(default=None, description="Outer birth place")
    relative_mode: Literal[
        "compare",
        "composite",
        "influence",
        "timespace",
        "marks",
        "composite_tertiary",
    ] = Field(
        default="compare",
        description="Canonical relationship mode: compare, composite, influence, timespace, marks, or composite_tertiary.",
    )
    analysis_datetime: str | None = Field(
        default=None,
        description="Target ISO-8601 datetime (composite_tertiary only; omitted defaults to current UTC).",
    )
    analysis_year: int | None = Field(
        default=None,
        ge=1,
        le=9999,
        description="Target year (composite_tertiary only).",
    )
    analysis_month: int | None = Field(
        default=None, ge=1, le=12, description="Target month (composite_tertiary only)."
    )
    analysis_day: int | None = Field(
        default=None, ge=1, le=31, description="Target day (composite_tertiary only)."
    )
    analysis_hour: int | None = Field(
        default=None, ge=0, le=23, description="Target hour (composite_tertiary only)."
    )
    analysis_minute: int | None = Field(
        default=None,
        ge=0,
        le=59,
        description="Target minute (composite_tertiary only).",
    )
    analysis_timezone: str | None = Field(
        default=None, description="Target timezone (composite_tertiary only)."
    )
    composite_progression_method: Literal[
        "progressed_then_composite", "davison_tertiary"
    ] = Field(
        default="progressed_then_composite",
        description="组合三限算法（仅 composite_tertiary）：progressed_then_composite（默认）或 davison_tertiary。",
    )
    tertiary_month_basis: Literal[
        "tropical_month", "sidereal_month", "synodic_month"
    ] = Field(
        default="tropical_month",
        description="三限月长基准（仅 composite_tertiary）：tropical_month（默认）、sidereal_month 或 synodic_month。",
    )
    tertiary_house_method: Literal["quotidian_at_progressed_utc", "naibod_in_ra"] = (
        Field(
            default="quotidian_at_progressed_utc",
            description="三限四轴宫位推算（仅 composite_tertiary）：quotidian_at_progressed_utc（默认）或 naibod_in_ra。",
        )
    )
    inner_birth_minute: int = Field(
        default=0, ge=0, le=59, description="Inner birth minute"
    )
    outer_birth_minute: int = Field(
        default=0, ge=0, le=59, description="Outer birth minute"
    )
    inner_birth_timezone: str | None = Field(
        default=None,
        description=(
            "Inner timezone (IANA name or UTC offset). Optional: when omitted, "
            "FateBridge may resolve it from supported inner_birth_place; no implicit "
            "UTC is selected when unresolved. A hardcoded 'UTC' default silently "
            "treated an eastern wall-clock time as UTC and rotated the chart."
        ),
    )
    outer_birth_timezone: str | None = Field(
        default=None,
        description=(
            "Outer timezone (IANA name or UTC offset). Optional: when omitted, "
            "FateBridge may resolve it from supported outer_birth_place; no implicit "
            "UTC is selected when unresolved. A hardcoded 'UTC' default silently "
            "treated an eastern wall-clock time as UTC and rotated the chart."
        ),
    )
    inner_birth_utc_offset: str | None = Field(
        default=None,
        description="已确认的内盘出生民用UTC偏移（±HH:MM或±HH:MM:SS，用于消歧重复钟时）。",
    )
    outer_birth_utc_offset: str | None = Field(
        default=None,
        description="已确认的外盘出生民用UTC偏移（±HH:MM或±HH:MM:SS，用于消歧重复钟时）。",
    )
    house_system: OfflineHouseSystem = Field(
        default="placidus",
        description=(
            "Canonical offline snake_case house system name. Defaults to 'placidus' "
            "to match the natal chart."
        )
        + OFFLINE_HOUSE_CODE_NOTE,
    )
    zodiac_type: ZodiacType = Field(
        default="tropical", description="Zodiac type: tropical or sidereal"
    )
    composite_house_method: Literal["cusp_midpoints", "mc_latitude"] = Field(
        default="mc_latitude",
        description="Composite house cusp method: 'mc_latitude' (default, Composite MC + mean latitude derived houses) or 'cusp_midpoints' (short-arc cusp midpoints).",
    )
    high_latitude_fallback: Literal["error", "porphyry", "whole_sign"] = Field(
        default="error",
        description="Fallback when quadrant houses fail at high latitudes: error (default), porphyry, or whole_sign.",
    )

    @classmethod
    def batch_context_fields(
        cls, explicit_args: Mapping[str, object]
    ) -> frozenset[str]:
        if explicit_args.get("relative_mode") == "composite_tertiary":
            return frozenset(
                {
                    "analysis_datetime",
                    "analysis_year",
                    "analysis_month",
                    "analysis_day",
                    "analysis_hour",
                    "analysis_minute",
                    "analysis_timezone",
                }
            )
        return frozenset()

    @model_validator(mode="after")
    def _validate_relative_mode_options(self) -> "AstroRelativeFlatRequest":
        apply_place_location(
            self,
            place_field="inner_birth_place",
            lon_field="inner_birth_longitude",
            lat_field="inner_birth_latitude",
            tz_field="inner_birth_timezone",
        )
        apply_place_location(
            self,
            place_field="outer_birth_place",
            lon_field="outer_birth_longitude",
            lat_field="outer_birth_latitude",
            tz_field="outer_birth_timezone",
        )
        for prefix in ("inner", "outer"):
            unknown = bool(getattr(self, f"{prefix}_birth_time_unknown"))
            hour = getattr(self, f"{prefix}_birth_hour")
            minute_set = f"{prefix}_birth_minute" in self.model_fields_set
            if unknown:
                if hour is not None or minute_set:
                    raise PydanticCustomError(
                        "conflicting_unknown_birth_time",
                        f"{prefix}_birth_time_unknown=True 时不能同时提供 {prefix}_birth_hour / {prefix}_birth_minute",
                        {"path": f"{prefix}_birth_hour"},
                    )
            elif (
                hour is None
                and getattr(self, f"{prefix}_birth_time_window", None) is None
            ):
                raise PydanticCustomError(
                    "missing_birth_hour",
                    f"缺少 {prefix}_birth_hour；如确实未知请显式设置 {prefix}_birth_time_unknown=True",
                    {"path": f"{prefix}_birth_hour"},
                )
            lon_field = f"{prefix}_birth_longitude"
            lat_field = f"{prefix}_birth_latitude"
            lon_val = getattr(self, lon_field)
            lat_val = getattr(self, lat_field)
            if lon_val is None or lat_val is None:
                allow_geocentric = (
                    self.relative_mode not in {"timespace", "marks"}
                    and lon_val is None
                    and lat_val is None
                    and (
                        unknown
                        or getattr(self, f"{prefix}_birth_time_window", None)
                        is not None
                    )
                    and not getattr(self, f"{prefix}_use_true_solar_time", False)
                    and bool(
                        (getattr(self, f"{prefix}_birth_timezone", None) or "").strip()
                    )
                )
                if not allow_geocentric:
                    missing_path = lon_field if lon_val is None else lat_field
                    raise PydanticCustomError(
                        "missing_coordinates",
                        f"需要 {lon_field} / {lat_field}，或提供 FateBridge 支持的 {prefix}_birth_place 以补全坐标",
                        {"path": missing_path},
                    )
        if (
            self.relative_mode not in {"composite", "composite_tertiary"}
            and "composite_house_method" in self.model_fields_set
        ):
            raise PydanticCustomError(
                "invalid_mode_parameters",
                "composite_house_method 仅在 relative_mode='composite' 或 'composite_tertiary' 时生效，不能在其他合盘模式下静默忽略",
                {"path": "composite_house_method"},
            )
        ct_fields = frozenset(
            {
                "analysis_datetime",
                "analysis_year",
                "analysis_month",
                "analysis_day",
                "analysis_hour",
                "analysis_minute",
                "analysis_timezone",
                "composite_progression_method",
                "tertiary_month_basis",
                "tertiary_house_method",
            }
        )
        if self.relative_mode != "composite_tertiary":
            bad_ct = sorted(self.model_fields_set & ct_fields)
            if bad_ct:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    f"{bad_ct[0]} 仅可用于 relative_mode='composite_tertiary'",
                    {"path": bad_ct[0]},
                )
        else:
            for prefix in ("inner", "outer"):
                if getattr(self, f"{prefix}_birth_time_unknown"):
                    raise PydanticCustomError(
                        "invalid_mode_parameters",
                        f"composite_tertiary 需要双方精确出生时刻，不支持 {prefix}_birth_time_unknown=True",
                        {"path": f"{prefix}_birth_time_unknown"},
                    )
                if getattr(self, f"{prefix}_birth_time_window", None) is not None:
                    raise PydanticCustomError(
                        "invalid_mode_parameters",
                        f"composite_tertiary 需要双方精确出生时刻，不支持 {prefix}_birth_time_window",
                        {"path": f"{prefix}_birth_time_window"},
                    )
            if (
                self.composite_progression_method == "davison_tertiary"
                and "composite_house_method" in self.model_fields_set
            ):
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    "composite_house_method 仅适用于 composite_progression_method='progressed_then_composite'",
                    {"path": "composite_house_method"},
                )
            if (
                self.composite_progression_method == "progressed_then_composite"
                and "davison_variant" in self.model_fields_set
            ):
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    "davison_variant 仅适用于 composite_progression_method='davison_tertiary'",
                    {"path": "davison_variant"},
                )
        return self
