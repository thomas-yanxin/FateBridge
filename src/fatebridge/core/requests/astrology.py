"""Request contracts for astrology."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Annotated, ClassVar, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    ValidatorFunctionWrapHandler,
    WrapValidator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from fatebridge.core.requests.base import (
    FateBridgeBaseRequest,
    OfflineHouseValidatorMixin,
)
from fatebridge.core.requests.birth import (
    BirthTimeWindowMixin,
    OptionalUnknownBirthHour,
    RelativePairBirthDateShorthandMixin,
    RelativePairBirthTimeShorthandMixin,
    RelativePairBirthTimeWindowMixin,
    RequiredBirthLocationMixin,
    _AstroBirthBaseFields,
    validate_optional_birth_hour,
)
from fatebridge.core.requests.mixins import HighLatFallbackMixin, PlaceResolutionMixin
from fatebridge.utils.astro_vocab import ExtraBodyName, ZodiacType
from fatebridge.utils.house_systems import OFFLINE_HOUSE_CODE_NOTE, OfflineHouseSystem

SUBMICROSECOND_TARGET = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}.[0-9]{2}:[0-9]{2}:[0-9]{2}[.,][0-9]{6}0*[1-9]"
)
NUMERIC_TARGET = re.compile(
    r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
)

_Yr = Annotated[int, Field(ge=1, le=9999)]
_Mo = Annotated[int, Field(ge=1, le=12)]
_Dy = Annotated[int, Field(ge=1, le=31)]
_Hr = Annotated[int, Field(ge=0, le=23)]
_Mn = Annotated[int, Field(ge=0, le=59)]
_OYr = Annotated[int | None, Field(ge=1, le=9999)]
_OMo = Annotated[int | None, Field(ge=1, le=12)]
_ODy = Annotated[int | None, Field(ge=1, le=31)]
_OHr = Annotated[int | None, Field(ge=0, le=23)]
_OMn = Annotated[int | None, Field(ge=0, le=59)]
_OLon = Annotated[float | None, Field(ge=-180, le=180)]
_OLat = Annotated[float | None, Field(ge=-90, le=90)]

_BASE_BIRTH_FIELDS = (
    "birth_year birth_month birth_day birth_hour birth_minute birth_timezone "
    "birth_utc_offset birth_longitude birth_latitude birth_place name"
).split()
_CT_ANALYSIS_FIELDS = frozenset(
    "analysis_datetime analysis_year analysis_month analysis_day "
    "analysis_hour analysis_minute analysis_timezone".split()
)
_CT_FIELDS = _CT_ANALYSIS_FIELDS | {
    "composite_progression_method",
    "tertiary_month_basis",
    "tertiary_house_method",
}
_HAMBURG_FIELDS = frozenset(
    "high_latitude_fallback dial_degrees sensitive_point_query "
    "analysis_datetime max_higher_factor_contacts max_mixed_pair_contacts".split()
)
_D_UNC = "User-confirmed +/- minutes; samples on UTC grid <=30s."
_D_ZODIAC_OPT = "Optional offline zodiac ('tropical' or 'sidereal')."
_D_BASIS = "civil uses birth_timezone; solar bases use longitude (omit timezone)."
_D_SPEC_TIME = (
    "出生时刻简写。hellenistic 仅接受 HH:MM，须省略 birth_second，"
    "即使为零也不可传。其他盘型接受 HH:MM 或 HH:MM:SS。"
)
_D_APPARENT = (
    "native retains native chart; opaque_solar adds standalone geocentric "
    "apparent_model_positions (requires local barycentric ephemeris and jpl extra)."
)
_D_HOUSE_REL = "Offline house system (default 'placidus')." + OFFLINE_HOUSE_CODE_NOTE


def _err(code: str, msg: str, path: str) -> PydanticCustomError:
    return PydanticCustomError(code, msg, {"path": path})


def _inv(msg: str, path: str) -> PydanticCustomError:
    return PydanticCustomError("invalid_mode_parameters", msg, {"path": path})


def _place_spec(p: str) -> tuple[str, str, str, str]:
    return (f"{p}place", f"{p}longitude", f"{p}latitude", f"{p}timezone")


def _reject(fset: set[str], disallowed: frozenset[str], msg: str) -> None:
    if bad := sorted(fset & disallowed):
        raise _inv(msg.format(field=bad[0]), bad[0])


def _exact_target_datetime(
    value: object, validate: ValidatorFunctionWrapHandler
) -> datetime:
    moment: datetime = validate(value)
    if isinstance(value, bytes):
        value = value.decode()
    if isinstance(value, str) and SUBMICROSECOND_TARGET.match(value):
        raise ValueError("Target datetime must be representable to the microsecond")
    if isinstance(value, float):
        ts = Decimal.from_float(value)
    elif isinstance(value, str) and NUMERIC_TARGET.fullmatch(value):
        try:
            ts = Decimal(value)
        except InvalidOperation as error:
            raise ValueError("Invalid target timestamp") from error
    else:
        return moment
    sign, digits, exp = ts.as_tuple()
    if not isinstance(exp, int):
        raise ValueError("Target timestamp must be finite")
    scale = 3 if ts.copy_abs() > 20_000_000_000 else 6
    us = round(Decimal((sign, digits, exp + scale)))
    try:
        return datetime(1970, 1, 1, tzinfo=moment.tzinfo) + timedelta(microseconds=us)
    except OverflowError as error:
        raise ValueError("Target timestamp is outside datetime range") from error


_ExactTargetDatetime = Annotated[AwareDatetime, WrapValidator(_exact_target_datetime)]


class _UncertaintyMinutesMixin(BaseModel):
    birth_time_uncertainty_minutes: float | None = Field(
        default=None, ge=0, le=120, allow_inf_nan=False, description=_D_UNC
    )


class _HamburgDialOptionsMixin(HighLatFallbackMixin):
    dial_degrees: Literal["90", "22.5"] = Field(default="90", description="Modulus")
    sensitive_point_query: str | None = Field(default=None, description="Formula A+B-C")
    analysis_datetime: _ExactTargetDatetime | None = Field(
        default=None, description="Arc"
    )
    max_higher_factor_contacts: int | None = Field(
        default=None, ge=1, le=500, description="Cap on 3/4-factor contacts"
    )
    max_mixed_pair_contacts: int | None = Field(
        default=None, ge=1, le=200, description="Cap on mixed-pair groups"
    )


class _AstroChartFields(
    RequiredBirthLocationMixin, OfflineHouseValidatorMixin, _AstroBirthBaseFields
):
    """Shared offline house-system and zodiac fields for Western chart requests."""

    house_system: OfflineHouseSystem | None = Field(default=None, description="House")
    zodiac_type: ZodiacType | None = Field(default=None, description=_D_ZODIAC_OPT)


class AstroChartRequest(BirthTimeWindowMixin, _AstroChartFields):
    """Request model for offline astrology chart generation."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        *_AstroChartFields.input_constraints,
        "birth_time_unknown=true requires omitting birth_hour, birth_minute, and birth_second; otherwise birth_hour or birth_time_window is required",
    )
    birth_hour: OptionalUnknownBirthHour = None
    birth_time_unknown: bool = Field(default=False, description="明确声明出生时刻未知")
    use_true_solar_time: bool = Field(
        default=False, description="Report true solar time (default OFF)."
    )

    @model_validator(mode="after")
    def _validate_unknown_birth_hour(self) -> AstroChartRequest:
        validate_optional_birth_hour(self)
        return self


class SolarBirthClockFields(_AstroChartFields):
    """Shared birth clock basis and seconds for Germany and 13-sector charts."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "birth_clock_basis != 'civil' requires omitting birth_timezone",
    )
    birth_hour: _Hr = Field(description="Birth hour (0-23)")
    birth_clock_basis: Literal["civil", "local_mean_solar", "local_apparent_solar"] = (
        Field(default="civil", description=_D_BASIS)
    )
    birth_second: _Mn = Field(default=0, description="Recorded birth second (0..59).")

    @model_validator(mode="after")
    def _validate_solar_birth_timezone(self) -> SolarBirthClockFields:
        if self.birth_clock_basis != "civil" and self.birth_timezone is not None:
            raise _err(
                "conflicting_solar_birth_timezone",
                "Explicit solar birth labels must omit birth_timezone",
                "birth_timezone",
            )
        return self


class AstroSpecialtyRequest(_UncertaintyMinutesMixin, SolarBirthClockFields):
    """Germany and equal13 charts with explicitly confirmed time uncertainty."""


class AstroGermanyRequest(_HamburgDialOptionsMixin, AstroSpecialtyRequest):
    """Optional target instant enables the explicit true-solar-arc layer."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "max_mixed_pair_contacts requires analysis_datetime",
    )

    @model_validator(mode="after")
    def _validate_germany_mode_options(self) -> AstroGermanyRequest:
        if (
            self.analysis_datetime is None
            and "max_mixed_pair_contacts" in self.model_fields_set
        ):
            raise _err(
                "invalid_mode_parameters",
                "max_mixed_pair_contacts 仅在传入 analysis_datetime 时生效，未传 analysis_datetime 时不能显式指定",
                "max_mixed_pair_contacts",
            )
        return self


class WesternSpecializedChartRequest(
    _HamburgDialOptionsMixin, _UncertaintyMinutesMixin, SolarBirthClockFields
):
    """Unified request model for thirteen_sector, hellenistic, hamburg_midpoint, and harmonic charts."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "chart_kind-specific fields are rejected for incompatible chart_kind values",
        "birth_clock_basis != 'civil' requires chart_kind in {'thirteen_sector', 'hamburg_midpoint'} and omitting birth_timezone",
    )
    birth_time: str | None = Field(default=None, description=_D_SPEC_TIME)
    chart_kind: Literal[
        "thirteen_sector", "hellenistic", "hamburg_midpoint", "harmonic"
    ] = Field(description="专题西占盘型")
    house_system: OfflineHouseSystem | None = Field(default=None, description="House")
    use_true_solar_time: bool = Field(default=False, description="TST")
    harmonic: int = Field(default=9, ge=1, le=360, description="Harmonic H")
    orb_limit: float = Field(default=2.0, ge=0, le=15, description="Orb (deg)")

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
    def _validate_specialized_chart(self) -> WesternSpecializedChartRequest:
        fset, kind = self.model_fields_set, self.chart_kind
        if kind != "harmonic":
            _reject(
                fset,
                frozenset({"harmonic", "orb_limit"}),
                "{field} 仅可用于 chart_kind='harmonic'",
            )
        if kind != "hamburg_midpoint":
            _reject(
                fset, _HAMBURG_FIELDS, "{field} 仅可用于 chart_kind='hamburg_midpoint'"
            )
        if kind not in {"thirteen_sector", "hamburg_midpoint"}:
            if "birth_time_uncertainty_minutes" in fset:
                raise _inv(
                    "birth_time_uncertainty_minutes 仅可用于 chart_kind='thirteen_sector' 或 'hamburg_midpoint'",
                    "birth_time_uncertainty_minutes",
                )
            if "birth_clock_basis" in fset or self.birth_clock_basis != "civil":
                raise _inv(
                    "birth_clock_basis 仅可用于 chart_kind='thirteen_sector' 或 'hamburg_midpoint'",
                    "birth_clock_basis",
                )
        if kind != "hellenistic" and (
            "use_true_solar_time" in fset or self.use_true_solar_time
        ):
            raise _inv(
                "use_true_solar_time 仅可用于 chart_kind='hellenistic'",
                "use_true_solar_time",
            )
        if kind == "hellenistic" and ("birth_second" in fset or self.birth_second != 0):
            raise _inv(
                "birth_second 不适用于 chart_kind='hellenistic'，简写请用 HH:MM",
                "birth_second",
            )
        base: dict[str, object] = {k: getattr(self, k) for k in _BASE_BIRTH_FIELDS}
        if kind == "harmonic":
            from fatebridge.core.requests.western_lifespan import AstroHarmonicRequest

            p = {
                **base,
                "birth_second": self.birth_second,
                "harmonic": self.harmonic,
                "orb_limit": self.orb_limit,
            }
            p.update(
                {
                    k: getattr(self, k)
                    for k in ("house_system", "zodiac_type")
                    if getattr(self, k) is not None
                }
            )
            AstroHarmonicRequest.model_validate(p)
        elif kind == "hellenistic":
            AstroChartRequest.model_validate(
                {
                    **base,
                    "house_system": self.house_system,
                    "zodiac_type": self.zodiac_type,
                    "use_true_solar_time": self.use_true_solar_time,
                }
            )
        else:
            p = {
                **base,
                **{
                    k: getattr(self, k)
                    for k in "birth_second birth_clock_basis house_system zodiac_type birth_time_uncertainty_minutes".split()
                },
            }
            if kind == "thirteen_sector":
                AstroSpecialtyRequest.model_validate(p)
            else:
                p.update(
                    {
                        k: getattr(self, k)
                        for k in "high_latitude_fallback dial_degrees sensitive_point_query analysis_datetime max_higher_factor_contacts".split()
                    }
                )
                if "max_mixed_pair_contacts" in fset:
                    p["max_mixed_pair_contacts"] = self.max_mixed_pair_contacts
                AstroGermanyRequest.model_validate(p)
        return self


class AstroNatalChartRequest(HighLatFallbackMixin, AstroChartRequest):
    """Natal astrology chart request with optional apparent-solar position layer."""

    birth_second: _Mn = Field(default=0, description="出生秒数 0–59")
    node_mode: Literal["mean", "true"] = Field(default="mean", description="Node")
    max_aspects: int | None = Field(default=None, ge=1, le=200, description="Max asp")
    extra_bodies: list[ExtraBodyName] = Field(default_factory=list, description="Extra")
    apparent_model: Literal["native", "opaque_solar"] = Field(
        default="native", description=_D_APPARENT
    )


class AstroRelativeFlatRequest(
    PlaceResolutionMixin,
    HighLatFallbackMixin,
    OfflineHouseValidatorMixin,
    RelativePairBirthTimeShorthandMixin,
    RelativePairBirthTimeWindowMixin,
    RelativePairBirthDateShorthandMixin,
    FateBridgeBaseRequest,
):
    """Flat (non-nested) relative/synastry chart request for tool surfaces."""

    _place_specs: ClassVar[
        tuple[tuple[str, str | None, str | None, str | None], ...]
    ] = (_place_spec("inner_birth_"), _place_spec("outer_birth_"))
    input_constraints: ClassVar[tuple[str, ...]] = (
        "inner and outer each require birth_place OR (birth_longitude and birth_latitude); composite_house_method requires relative_mode in {'composite', 'composite_tertiary'}",
        "composite_tertiary requires exact birth hours for both parties and forbids unknown birth times/windows",
    )

    davison_variant: Literal["uncorrected", "corrected", "spherical"] = Field(
        default="uncorrected", description="Davison variant"
    )
    inner_use_true_solar_time: bool = Field(default=False, description="Inner TST")
    outer_use_true_solar_time: bool = Field(default=False, description="Outer TST")
    inner_birth_year: _Yr = Field(description="Inner birth year")
    inner_birth_month: _Mo = Field(description="Inner birth month")
    inner_birth_day: _Dy = Field(description="Inner birth day")
    inner_birth_hour: _OHr = Field(default=None, description="Inner birth hour")
    inner_birth_minute: _Mn = Field(default=0, description="Inner birth minute")
    inner_birth_time_unknown: bool = Field(default=False, description="内盘未知")
    inner_birth_longitude: _OLon = Field(default=None, description="Inner longitude")
    inner_birth_latitude: _OLat = Field(default=None, description="Inner latitude")
    inner_birth_place: str | None = Field(default=None, description="Inner birth place")
    inner_birth_timezone: str | None = Field(default=None, description="Inner timezone")
    inner_birth_utc_offset: str | None = Field(default=None, description="内盘UTC偏移")
    inner_name: str | None = Field(default=None, description="Inner name")
    outer_birth_year: _Yr = Field(description="Outer birth year")
    outer_birth_month: _Mo = Field(description="Outer birth month")
    outer_birth_day: _Dy = Field(description="Outer birth day")
    outer_birth_hour: _OHr = Field(default=None, description="Outer birth hour")
    outer_birth_minute: _Mn = Field(default=0, description="Outer birth minute")
    outer_birth_time_unknown: bool = Field(default=False, description="外盘未知")
    outer_birth_longitude: _OLon = Field(default=None, description="Outer longitude")
    outer_birth_latitude: _OLat = Field(default=None, description="Outer latitude")
    outer_birth_place: str | None = Field(default=None, description="Outer birth place")
    outer_birth_timezone: str | None = Field(default=None, description="Outer timezone")
    outer_birth_utc_offset: str | None = Field(default=None, description="外盘UTC偏移")
    outer_name: str | None = Field(default=None, description="Outer name")
    relative_mode: Literal[
        "compare", "composite", "influence", "timespace", "marks", "composite_tertiary"
    ] = Field(default="compare", description="Relationship mode")
    analysis_datetime: str | None = Field(
        default=None, description="Target ISO datetime"
    )
    analysis_year: _OYr = Field(default=None, description="Target year")
    analysis_month: _OMo = Field(default=None, description="Target month")
    analysis_day: _ODy = Field(default=None, description="Target day")
    analysis_hour: _OHr = Field(default=None, description="Target hour")
    analysis_minute: _OMn = Field(default=None, description="Target minute")
    analysis_timezone: str | None = Field(default=None, description="Target timezone")
    composite_progression_method: Literal[
        "progressed_then_composite", "davison_tertiary"
    ] = Field(default="progressed_then_composite", description="组合三限算法")
    tertiary_month_basis: Literal[
        "tropical_month", "sidereal_month", "synodic_month"
    ] = Field(default="tropical_month", description="三限月长基准")
    tertiary_house_method: Literal["quotidian_at_progressed_utc", "naibod_in_ra"] = (
        Field(default="quotidian_at_progressed_utc", description="三限四轴宫位推算")
    )
    house_system: OfflineHouseSystem = Field(
        default="placidus", description=_D_HOUSE_REL
    )
    zodiac_type: ZodiacType = Field(default="tropical", description="Zodiac type")
    composite_house_method: Literal["cusp_midpoints", "mc_latitude"] = Field(
        default="mc_latitude", description="Composite house method"
    )

    @classmethod
    def batch_context_fields(
        cls, explicit_args: Mapping[str, object]
    ) -> frozenset[str]:
        return (
            _CT_ANALYSIS_FIELDS
            if explicit_args.get("relative_mode") == "composite_tertiary"
            else frozenset()
        )

    @model_validator(mode="after")
    def _validate_relative_mode_options(self) -> AstroRelativeFlatRequest:
        fset, mode = self.model_fields_set, self.relative_mode
        for p in ("inner", "outer"):
            unk = bool(getattr(self, f"{p}_birth_time_unknown"))
            hr, win = getattr(self, f"{p}_birth_hour"), getattr(
                self, f"{p}_birth_time_window", None
            )
            if unk and (hr is not None or f"{p}_birth_minute" in fset):
                raise _err(
                    "conflicting_unknown_birth_time",
                    f"{p}_birth_time_unknown=True 时不能同时提供 {p}_birth_hour / {p}_birth_minute",
                    f"{p}_birth_hour",
                )
            if not unk and hr is None and win is None:
                raise _err(
                    "missing_birth_hour",
                    f"缺少 {p}_birth_hour；如确实未知请显式设置 {p}_birth_time_unknown=True",
                    f"{p}_birth_hour",
                )
            lon, lat = getattr(self, f"{p}_birth_longitude"), getattr(
                self, f"{p}_birth_latitude"
            )
            if lon is None or lat is None:
                allow = (
                    mode not in {"timespace", "marks"}
                    and lon is None
                    and lat is None
                    and (unk or win is not None)
                    and not getattr(self, f"{p}_use_true_solar_time", False)
                    and bool((getattr(self, f"{p}_birth_timezone", None) or "").strip())
                )
                if not allow:
                    raise _err(
                        "missing_coordinates",
                        f"需要 {p}_birth_longitude / {p}_birth_latitude，或提供 FateBridge 支持的 {p}_birth_place 以补全坐标",
                        (
                            f"{p}_birth_longitude"
                            if lon is None
                            else f"{p}_birth_latitude"
                        ),
                    )
        if (
            mode not in {"composite", "composite_tertiary"}
            and "composite_house_method" in fset
        ):
            raise _inv(
                "composite_house_method 仅在 relative_mode='composite' 或 'composite_tertiary' 时生效，不能在其他合盘模式下静默忽略",
                "composite_house_method",
            )
        if mode != "composite_tertiary":
            _reject(
                fset, _CT_FIELDS, "{field} 仅可用于 relative_mode='composite_tertiary'"
            )
            return self
        for p in ("inner", "outer"):
            if getattr(self, f"{p}_birth_time_unknown"):
                raise _inv(
                    f"composite_tertiary 需要双方精确出生时刻，不支持 {p}_birth_time_unknown=True",
                    f"{p}_birth_time_unknown",
                )
            if getattr(self, f"{p}_birth_time_window", None) is not None:
                raise _inv(
                    f"composite_tertiary 需要双方精确出生时刻，不支持 {p}_birth_time_window",
                    f"{p}_birth_time_window",
                )
        for cpm, forbidden, expected in (
            ("davison_tertiary", "composite_house_method", "progressed_then_composite"),
            ("progressed_then_composite", "davison_variant", "davison_tertiary"),
        ):
            if self.composite_progression_method == cpm and forbidden in fset:
                raise _inv(
                    f"{forbidden} 仅适用于 composite_progression_method='{expected}'",
                    forbidden,
                )
        return self
