"""Request contracts for compatibility."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, Field, StrictBool, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.bazi.policies import ZiHourPolicy
from fatebridge.core.jyotish.ephemeris import AyanamsaMode
from fatebridge.core.requests.base import FateBridgeBaseRequest, apply_place_location
from fatebridge.core.requests.birth import (
    PersonPairBirthDateShorthandMixin,
    PersonPairBirthTimeShorthandMixin,
    PersonPairBirthTimeWindowMixin,
)
from fatebridge.core.requests.cross_tradition import _validate_clock_unknown_and_second
from fatebridge.core.sukuyo.sanjiu import DistanceRule
from fatebridge.core.sukuyo.sukuyo_calendar_basis import SukuyoCalendarBasis
from fatebridge.core.ziwei.tables import (
    BRIGHTNESS_SOURCE_DESCRIPTION,
    DEFAULT_ZIWEI_ASTRO_TYPE,
    DEFAULT_ZIWEI_DAY_DIVIDE,
    DEFAULT_ZIWEI_PROFILE,
    DEFAULT_ZIWEI_SCHOOL,
    DEFAULT_ZIWEI_YEAR_DIVIDE,
    ZiweiAstroType,
    ZiweiBrightnessSource,
    ZiweiDayDivide,
    ZiweiNatalLeapMonthPolicy,
    ZiweiRuleProfile,
    ZiweiSchool,
    ZiweiSihuaSource,
    ZiweiYearDivide,
)
from fatebridge.utils.birth_input import (
    MAX_PERSON_BIRTH_YEAR,
    MIN_PERSON_BIRTH_YEAR,
    Gender,
)
from fatebridge.utils.places import resolve_place_location

_PAIR_TIME_CONSTRAINTS: tuple[str, ...] = (
    "person1_birth_second requires explicit person1_birth_minute; person2_birth_second requires explicit person2_birth_minute",
    "person1_birth_time_unknown=true requires omitting person1_birth_hour, person1_birth_minute, and person1_birth_second; otherwise provide person1_birth_hour or person1_birth_time_window",
    "person2_birth_time_unknown=true requires omitting person2_birth_hour, person2_birth_minute, and person2_birth_second; otherwise provide person2_birth_hour or person2_birth_time_window",
)
_ZIWEI_TIME_CONSTRAINTS: tuple[str, ...] = (
    _PAIR_TIME_CONSTRAINTS[1],
    _PAIR_TIME_CONSTRAINTS[2],
    _PAIR_TIME_CONSTRAINTS[0],
)

_StdYear = Annotated[int, Field(ge=MIN_PERSON_BIRTH_YEAR, le=MAX_PERSON_BIRTH_YEAR)]
_VedicYear = Annotated[int, Field(ge=1800, le=2399)]
_Month = Annotated[int, Field(ge=1, le=12)]
_Day = Annotated[int, Field(ge=1, le=31)]
_HourOpt = Annotated[int | None, Field(ge=0, le=23)]
_Minute = Annotated[int, Field(ge=0, le=59)]
_SecondOpt = Annotated[int | None, Field(ge=0, le=59, strict=True)]
_StrictStrOpt = Annotated[str | None, Field(strict=True)]
_LonOpt = Annotated[float | None, Field(ge=-180, le=180)]
_LatOpt = Annotated[float | None, Field(ge=-90, le=90)]
_PadaOpt = Annotated[int | None, Field(ge=1, le=4, strict=True)]
_DayPart = Literal["first_half", "second_half"] | None
_DESC_ZI = "早晚子时流派：day_rollover_at_23 | night_zi_same_day_next_hour_stem | night_zi_same_day_same_hour_stem"
_DESC_UNK = "明确声明出生时辰未知；为 true 时须省略出生时/分（及秒）"
_DESC_OFF = "已确认 UTC 偏移（±HH:MM[:SS]）"


_PAIR_SHORTHAND_EXCLUDE = frozenset(
    f"{p}{n}"
    for p in ("person1_", "person2_")
    for n in ("birth_date", "birth_calendar", "birth_is_leap_month", "birth_time")
)


class _PairBirthBase(
    PersonPairBirthTimeShorthandMixin,
    PersonPairBirthTimeWindowMixin,
    PersonPairBirthDateShorthandMixin,
    FateBridgeBaseRequest,
):
    """Shared person1/person2 name, month/day/hour/minute, timezone, and UTC offset."""

    person1_name: str | None = Field(default=None, description="P1 name")
    person1_birth_month: _Month = Field(description="P1 birth month (1-12)")
    person1_birth_day: _Day = Field(description="P1 birth day (1-31)")
    person1_birth_hour: _HourOpt = Field(default=None, description="P1 hour (0-23)")
    person1_birth_minute: _Minute = Field(default=0, description="P1 minute (0-59)")
    person1_birth_timezone: str | None = Field(default=None, description="P1 timezone")
    person1_birth_utc_offset: _StrictStrOpt = Field(default=None, description=_DESC_OFF)
    person2_name: str | None = Field(default=None, description="P2 name")
    person2_birth_month: _Month = Field(description="P2 birth month (1-12)")
    person2_birth_day: _Day = Field(description="P2 birth day (1-31)")
    person2_birth_hour: _HourOpt = Field(default=None, description="P2 hour (0-23)")
    person2_birth_minute: _Minute = Field(default=0, description="P2 minute (0-59)")
    person2_birth_timezone: str | None = Field(default=None, description="P2 timezone")
    person2_birth_utc_offset: _StrictStrOpt = Field(default=None, description=_DESC_OFF)

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude=set(_PAIR_SHORTHAND_EXCLUDE))


class _PairExtendedPersonMixin(BaseModel):
    """Shared person1/person2 time_unknown, second, gender, place, and longitude."""

    person1_birth_time_unknown: bool = Field(default=False, description=_DESC_UNK)
    person1_birth_second: _SecondOpt = Field(
        default=None, description="P1 second (0-59)"
    )
    person1_gender: Gender = Field(default="unknown", description="P1 gender")
    person1_birth_place: str | None = Field(default=None, description="P1 birth place")
    person1_birth_longitude: _LonOpt = Field(default=None, description="P1 longitude")
    person2_birth_time_unknown: bool = Field(default=False, description=_DESC_UNK)
    person2_birth_second: _SecondOpt = Field(
        default=None, description="P2 second (0-59)"
    )
    person2_gender: Gender = Field(default="unknown", description="P2 gender")
    person2_birth_place: str | None = Field(default=None, description="P2 birth place")
    person2_birth_longitude: _LonOpt = Field(default=None, description="P2 longitude")


class _PairStdYearMixin(BaseModel):
    person1_birth_year: _StdYear = Field(description="P1 birth year (1900–2100)")
    person2_birth_year: _StdYear = Field(description="P2 birth year (1900–2100)")


class _PairSolarMixin(BaseModel):
    person1_use_true_solar_time: bool = Field(default=True, description="P1 真太阳时")
    person2_use_true_solar_time: bool = Field(default=True, description="P2 真太阳时")


def _validate_pair_birth_clock(
    model: FateBridgeBaseRequest,
    *,
    prefix: str,
    resolve_coordinates: bool,
    require_timezone: bool,
) -> None:
    place_f, lon_f, lat_f, tz_f = (
        f"{prefix}birth_place",
        f"{prefix}birth_longitude",
        f"{prefix}birth_latitude",
        f"{prefix}birth_timezone",
    )
    if resolve_coordinates:
        apply_place_location(
            model, place_field=place_f, lon_field=lon_f, lat_field=lat_f, tz_field=tz_f
        )
        lon, lat = getattr(model, lon_f, None), getattr(model, lat_f, None)
        if (lon is None) != (lat is None):
            missing = lat_f if lon is not None else lon_f
            raise PydanticCustomError(
                "incomplete_birth_location",
                f"提供了单轴坐标时必须成对提供经纬度，缺少 {missing}。",
                {"path": missing},
            )
    else:
        place_text = (getattr(model, place_f) or "").strip()
        tz_val = getattr(model, tz_f)
        has_tz = (
            tz_f in model.model_fields_set
            and isinstance(tz_val, str)
            and bool(tz_val.strip())
        )
        if (
            place_text
            and place_text != "未提供"
            and getattr(model, lon_f) is None
            and not has_tz
        ):
            resolve_place_location(place_text, place_field=place_f)
    if require_timezone:
        tz_val = getattr(model, tz_f, None)
        if not isinstance(tz_val, str) or not tz_val.strip():
            raise PydanticCustomError(
                "missing_timezone",
                f"未知出生时区不能默认为UTC；请提供 {tz_f} 或可唯一识别时区的 {place_f}",
                {"path": tz_f},
            )
    _validate_clock_unknown_and_second(
        model,
        prefix=prefix,
        fields_set=model.model_fields_set,
        require_hour=True,
        check_window=False,
        strict_second_msg=True,
    )


class TwoPersonCompatibilityRequest(
    _PairSolarMixin, _PairStdYearMixin, _PairExtendedPersonMixin, _PairBirthBase
):
    """Request model for two-person compatibility analysis."""

    input_constraints: ClassVar[tuple[str, ...]] = _PAIR_TIME_CONSTRAINTS
    person1_zi_hour_policy: ZiHourPolicy = Field(
        default="day_rollover_at_23", description=_DESC_ZI
    )
    person2_zi_hour_policy: ZiHourPolicy = Field(
        default="day_rollover_at_23", description=_DESC_ZI
    )
    relationship_type: Literal[
        "general", "marriage", "friendship", "business", "family"
    ] = Field(
        default="general",
        description="关系类型：general / marriage / friendship / business / family（未说明时保留 general）",
    )

    @model_validator(mode="after")
    def validate_places_and_seconds(self) -> TwoPersonCompatibilityRequest:
        for prefix in ("person1_", "person2_"):
            _validate_pair_birth_clock(
                self, prefix=prefix, resolve_coordinates=False, require_timezone=False
            )
        return self


class SukuyoCompatibilityRequest(_PairBirthBase):
    """T1299望日定宿及三九法；宿主历法另选，经纬度不定宿。"""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "person1_calendar_day_part and person2_calendar_day_part require calendar_profile='hinoo_t1299_host27'",
    )
    calendar_basis: SukuyoCalendarBasis = Field(
        default="chinese_hko_utc08",
        description=(
            "双方共用宿主历法（默认现代中国农历UTC+08）："
            "japanese_hutime_1002_1_utc09（1872-02-09至2031-01-22 HuTime冻结参考UTC+09）或 "
            "japanese_naoj_historical_utc09（0001-01-01至1872-12-31 NAOJ历史月朔参考UTC+09）。"
        ),
    )
    calendar_profile: Literal["t1299_fullmoon27", "hinoo_t1299_host27"] = Field(
        default="t1299_fullmoon27",
        description="默认T1299下卷望日逆顺及生日加十三法；Hinoo研究档案应用T2465闰月和小月分宿规则",
    )
    leap_month_policy: Literal["unresolved", "repeat_month"] = Field(
        default="unresolved",
        description="闰月默认仅返回候选；repeat_month显式沿用同名月",
    )
    distance_rule: DistanceRule = Field(
        default="symmetric", description="三九法距离口径：symmetric / cyclic / none"
    )
    person1_birth_year: int = Field(description="P1 birth year, e.g. 1990")
    person2_birth_year: int = Field(description="P2 birth year, e.g. 1992")
    person1_birth_time_unknown: StrictBool = Field(default=False, description=_DESC_UNK)
    person2_birth_time_unknown: StrictBool = Field(default=False, description=_DESC_UNK)
    person1_textual_pada: _PadaOpt = Field(
        default=None, description="P1 显式原典分足足序"
    )
    person2_textual_pada: _PadaOpt = Field(
        default=None, description="P2 显式原典分足足序"
    )
    person1_calendar_day_part: _DayPart = Field(
        default=None, description="Hinoo P1 日序半日"
    )
    person2_calendar_day_part: _DayPart = Field(
        default=None, description="Hinoo P2 日序半日"
    )

    @model_validator(mode="after")
    def day_part_requires_hinoo(self) -> SukuyoCompatibilityRequest:
        for p in ("person1_", "person2_"):
            if (
                self.calendar_profile != "hinoo_t1299_host27"
                and getattr(self, f"{p}calendar_day_part") is not None
            ):
                raise PydanticCustomError(
                    "invalid_calendar_day_part",
                    "原典日序半日只适用于明确选择的Hinoo研究档案",
                    {"path": f"{p}calendar_day_part"},
                )
            if getattr(self, f"{p}birth_time_unknown") and (
                getattr(self, f"{p}birth_hour") is not None
                or f"{p}birth_minute" in self.model_fields_set
            ):
                raise PydanticCustomError(
                    "conflicting_unknown_birth_time",
                    f"{p}birth_time_unknown=True 时不能同时提供 {p}birth_hour / {p}birth_minute",
                    {"path": f"{p}birth_hour"},
                )
        return self


class VedicCompatibilityRequest(_PairExtendedPersonMixin, _PairBirthBase):
    """Request contract for Vedic Ashtakoota (8-Koota) + Manglik compatibility."""

    input_constraints: ClassVar[tuple[str, ...]] = _PAIR_TIME_CONSTRAINTS
    person1_birth_year: _VedicYear = Field(description="P1 Gregorian birth year")
    person2_birth_year: _VedicYear = Field(description="P2 Gregorian birth year")
    person1_birth_latitude: _LatOpt = Field(default=None, description="P1 latitude")
    person2_birth_latitude: _LatOpt = Field(default=None, description="P2 latitude")
    ayanamsa: AyanamsaMode = Field(default="lahiri", description="Sidereal ayanamsa")
    node_mode: Literal["mean", "true"] = Field(
        default="mean", description="Rahu/Ketu mode"
    )
    ephemeris_policy: Literal["auto", "require_data_files"] = Field(
        default="auto", description="Ephemeris backend policy"
    )

    @model_validator(mode="after")
    def _validate_vedic_pair(self) -> VedicCompatibilityRequest:
        for prefix in ("person1_", "person2_"):
            _validate_pair_birth_clock(
                self, prefix=prefix, resolve_coordinates=True, require_timezone=True
            )
        return self


class ZiweiCompatibilityRequest(
    _PairSolarMixin, _PairStdYearMixin, _PairExtendedPersonMixin, _PairBirthBase
):
    """Request contract for Ziwei Doushu dual-chart overlay compatibility."""

    input_constraints: ClassVar[tuple[str, ...]] = _ZIWEI_TIME_CONSTRAINTS
    school: ZiweiSchool = Field(default=DEFAULT_ZIWEI_SCHOOL, description="紫微流派")
    astro_type: ZiweiAstroType = Field(
        default=DEFAULT_ZIWEI_ASTRO_TYPE, description="天地人三盘"
    )
    rule_profile: ZiweiRuleProfile = Field(
        default=DEFAULT_ZIWEI_PROFILE, description="紫微规则配置"
    )
    natal_leap_month_policy: ZiweiNatalLeapMonthPolicy | None = Field(
        default=None, description="本命盘闰月口径"
    )
    sihua_source: ZiweiSihuaSource = Field(
        default="rule_profile", description="四化表来源"
    )
    brightness_source: ZiweiBrightnessSource = Field(
        default="rule_profile", description=BRIGHTNESS_SOURCE_DESCRIPTION
    )
    day_divide: ZiweiDayDivide = Field(
        default=DEFAULT_ZIWEI_DAY_DIVIDE, description="晚子分日口径"
    )
    year_boundary_policy: ZiweiYearDivide = Field(
        default=DEFAULT_ZIWEI_YEAR_DIVIDE, description="年界口径"
    )

    @model_validator(mode="after")
    def _validate_ziwei_pair(self) -> ZiweiCompatibilityRequest:
        for prefix in ("person1_", "person2_"):
            _validate_pair_birth_clock(
                self, prefix=prefix, resolve_coordinates=False, require_timezone=False
            )
        return self

    def service_inputs(self) -> dict[str, object]:
        data = super().service_inputs()
        data["person1_true_solar_explicit"] = (
            "person1_use_true_solar_time" in self.model_fields_set
        )
        data["person2_true_solar_explicit"] = (
            "person2_use_true_solar_time" in self.model_fields_set
        )
        return data
