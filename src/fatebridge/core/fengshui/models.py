"""Consolidated Feng Shui Pydantic request and per-tool response models."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
from numbers import Integral, Real
from typing import Annotated, Any, ClassVar, Literal, NoReturn, get_args, get_origin

from dateutil.tz import datetime_exists
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from fatebridge.core.contracts.base import FULL_FACT, PartialOutput, ProjectedOutput
from fatebridge.core.fengshui.calendar import year_context
from fatebridge.core.fengshui.directions import (
    MOUNTAIN_BY_NAME,
    SLUG_TO_MOUNTAIN,
    TRIGRAM_TO_ZH,
    ZH_TO_TRIGRAM,
    sitting_from_mountain,
    sitting_support,
)
from fatebridge.core.lunar_birth import resolve_lunar_birth_inputs
from fatebridge.core.receipt_models import Object, RunMetadata
from fatebridge.core.time_window import TimeWindowMixin, WindowPolicy
from fatebridge.utils.birth_input import expand_prefixed_birth_time
from fatebridge.utils.civil_clock import resolve_civil_clock
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.input_guards import (
    _allows_bool_literal,
    _contains_number_type,
    _number_kind,
)
from fatebridge.utils.places import apply_place_location
from fatebridge.utils.timezones import parse_timezone_name
from fatebridge.utils.typing_utils import UNION_ORIGINS, unwrap_annotated

Direction = Literal[
    "north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"
]
Trigram = Literal["kan", "gen", "zhen", "xun", "li", "kun", "dui", "qian"]
NorthReference = Literal["magnetic", "true"]
Basis = Literal["measured", "user_confirmed"]
ObsBasis = Literal["measured", "user_confirmed", "image_observed"]
Method = Literal["bazhai", "jinsuo", "annual_stars", "monthly_stars", "xuankong_natal"]
_Status = Literal["complete", "partial"]
_HourRule = Literal["nearest_jiazi", "solstice_split"]
Year = int


def _normalize_mountain_slug(value: object) -> object:
    if isinstance(value, str):
        text = value.strip()
        if text in MOUNTAIN_BY_NAME:
            return next(s for s, zh in SLUG_TO_MOUNTAIN.items() if zh == text)
        return text.lower()
    return value


Mountain = Annotated[
    Literal[
        "zi",
        "gui",
        "chou",
        "gen",
        "yin",
        "jia",
        "mao",
        "yi",
        "chen",
        "xun",
        "si",
        "bing",
        "wu",
        "ding",
        "wei",
        "kun",
        "shen",
        "geng",
        "you",
        "xin",
        "xu",
        "qian",
        "hai",
        "ren",
    ],
    BeforeValidator(_normalize_mountain_slug),
]

_Year = Annotated[Year | None, Field(ge=1800, le=2199)]
_YearStrict = Annotated[StrictInt | None, Field(ge=1800, le=2199)]
_PeriodNum = Annotated[StrictInt | None, Field(ge=1, le=9)]
_PeriodInt = Annotated[int | None, Field(ge=1, le=9)]
_SolarMo = Annotated[StrictInt | None, Field(ge=1, le=12)]
_ObjId = Annotated[str | None, Field(min_length=1, max_length=100)]
_Evidence1k = Annotated[str | None, Field(min_length=1, max_length=1000, pattern=r"\S")]
_Evidence2k = Annotated[str | None, Field(min_length=1, max_length=2000, pattern=r"\S")]
_Bearing = Annotated[float | None, Field(ge=0, le=360, allow_inf_nan=False)]
_Uncert = Annotated[float | None, Field(ge=0, le=180, allow_inf_nan=False)]
_BirthYr = Annotated[Year | None, Field(ge=1801, le=2199)]
_BirthMo = Annotated[StrictInt | None, Field(ge=1, le=12)]
_BirthDy = Annotated[StrictInt | None, Field(ge=1, le=31)]
_BirthHr = Annotated[StrictInt | None, Field(ge=0, le=23)]
_BirthMin = Annotated[StrictInt | None, Field(ge=0, le=59)]
_NUM_ERR = {
    "integer": ("int_type", "Input should be a valid integer"),
    "number": ("float_type", "Input should be a valid number"),
    None: ("float_type", "Input should be a valid number"),
}
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_DT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}")
_TZ_DESC = "IANA 时区或 UTC 偏移；用于对应历法边界"


def _fail(code: str, message: str, path: str, **ctx: Any) -> NoReturn:
    raise PydanticCustomError(code, message, {"path": path, **ctx})


def _check_unique(values: Sequence[object], code: str, message: str, path: str) -> None:
    if len(set(values)) != len(values):
        _fail(code, message, path)


def _next_auto_id(prefix: str, used: set[str]) -> str:
    idx = 1
    while f"{prefix}_{idx}" in used:
        idx += 1
    used.add(cid := f"{prefix}_{idx}")
    return cid


def _assign_ids(
    items: Sequence[BaseModel], attr: str, prefix: str, extra: Iterable[str] = ()
) -> list[str]:
    used = {v for it in items if (v := getattr(it, attr)) is not None} | set(extra)
    out: list[str] = []
    for it in items:
        if (oid := getattr(it, attr)) is None:
            setattr(it, attr, oid := _next_auto_id(prefix, used))
        out.append(oid)
    return out


def _assign_feature_ids(features: list[EnvironmentFeature]) -> list[str]:
    return _assign_ids(features, "object_id", "feature")


def _temporal_kind(ann: Any) -> str | None:
    ann = unwrap_annotated(ann)
    if ann is datetime:
        return "datetime"
    if ann is date:
        return "date"
    if get_origin(ann) in UNION_ORIGINS:
        ks = {_temporal_kind(a) for a in get_args(ann) if a is not type(None)}
        return next(iter(ks)) if len(ks) == 1 else None
    return None


def _has_temporal(ann: Any) -> bool:
    ann = unwrap_annotated(ann)
    return _temporal_kind(ann) is not None or any(
        _has_temporal(a) for a in get_args(ann) if a is not Ellipsis
    )


def _contains_number(ann: Any) -> bool:
    return _contains_number_type(ann) or _has_temporal(ann)


def _finite(v: Any) -> bool:
    if isinstance(v, (Integral, Fraction)):
        return True
    return v.is_finite() if isinstance(v, Decimal) else math.isfinite(v)


def _normalize(ann: Any, value: Any) -> Any:
    ann = unwrap_annotated(ann)
    if value is None:
        return value
    tk = _temporal_kind(ann)
    if tk == "date":
        if (isinstance(value, date) and not isinstance(value, datetime)) or (
            isinstance(value, str) and _DATE_RE.fullmatch(value)
        ):
            return value
        raise PydanticCustomError(
            "date_type", "Input should be an ISO calendar date (YYYY-MM-DD)"
        )
    if tk == "datetime":
        if isinstance(value, datetime) or (
            isinstance(value, str) and _DT_RE.match(value)
        ):
            return value
        raise PydanticCustomError(
            "datetime_type", "Input should be an explicit ISO date and clock"
        )
    kind = _number_kind(ann)
    if isinstance(value, bool) and _contains_number(ann):
        if _allows_bool_literal(ann, value):
            return value
        raise PydanticCustomError(*_NUM_ERR[kind])
    if kind is not None:
        if not isinstance(value, (Real, Decimal)):
            raise PydanticCustomError(*_NUM_ERR[kind])
        if not _finite(value):
            raise PydanticCustomError(
                "finite_number", "Input should be a finite number"
            )
        if kind == "integer" and value == (iv := int(math.trunc(value))):
            return iv
        return value
    origin, args = get_origin(ann), get_args(ann)
    if origin in UNION_ORIGINS:
        ch = [a for a in args if a is not type(None)]
        return _normalize(ch[0], value) if len(ch) == 1 else value
    if origin is list and isinstance(value, list) and args:
        return [_normalize(args[0], item) for item in value]
    if origin is dict and isinstance(value, dict) and len(args) == 2:
        return {k: _normalize(args[1], item) for k, item in value.items()}
    return value


@dataclass(frozen=True)
class _NumericGuard:
    annotation: Any

    def __call__(self, value: Any) -> Any:
        return _normalize(self.annotation, value)


class FengshuiInput(BaseModel):
    """Attach strict numeric/calendar guards to Feng Shui inputs."""

    model_config = ConfigDict(defer_build=True, extra="forbid")
    input_profile: ClassVar[str | None] = None
    profile_fields: ClassVar[tuple[str, ...] | None] = None

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        changed = False
        for info in cls.model_fields.values():
            if _contains_number(info.annotation):
                info.metadata = [
                    m
                    for m in info.metadata
                    if not (
                        isinstance(m, BeforeValidator)
                        and isinstance(m.func, _NumericGuard)
                    )
                ] + [BeforeValidator(_NumericGuard(info.annotation))]
                changed = True
        if changed and cls.__pydantic_complete__:
            cls.model_rebuild(force=True)


class _ObsBase(FengshuiInput):
    observation_basis: ObsBasis = "user_confirmed"
    evidence: _Evidence1k = None


class _AwareClockInput(FengshuiInput):
    @field_validator("analysis_datetime", "event_at", check_fields=False)
    @classmethod
    def existing_aware_clock(cls, value: datetime | None) -> datetime | None:
        if (
            value is not None
            and value.utcoffset() is not None
            and not datetime_exists(value)
        ):
            raise ValueError("nonexistent local time：该地区时区不存在此钟时")
        return value


def _validate_analysis_dt(dt: datetime | None, *, sep: str = " ") -> None:
    if dt is None:
        return
    if dt.tzinfo is None or dt.utcoffset() is None:
        _fail(
            "naive_analysis_datetime",
            f"analysis_datetime{sep}必须包含时区",
            "analysis_datetime",
        )
    if not 1801 <= dt.year <= 2199:
        _fail(
            "analysis_datetime_out_of_range",
            f"analysis_datetime{sep}支持{sep}1801–2199{sep}年",
            "analysis_datetime",
        )


def _forbid_mode_fields(
    model: BaseModel,
    fields: Sequence[str],
    allowed: str,
    *,
    skip: frozenset[str] = frozenset(),
) -> None:
    for name in fields:
        val = getattr(model, name)
        if name in model.model_fields_set or (
            name not in skip and val is not None and val != []
        ):
            _fail("invalid_mode_parameters", f"{name} 仅可用于 {allowed}", name)


class TimeInput(_AwareClockInput):
    input_profile: ClassVar[str | None] = None
    analysis_timezone: str = Field(default="Asia/Shanghai", description=_TZ_DESC)

    @field_validator("analysis_timezone")
    @classmethod
    def timezone_exists(cls, value: str) -> str:
        parse_timezone_name(value)
        return value


class _StarTimeFieldsMixin(TimeWindowMixin, TimeInput):
    effective_year: _Year = None
    analysis_datetime: datetime | None = None


class GeomagneticReference(FengshuiInput):
    """Geodetic coordinates & epoch for WMM2025 (2025-2030) or IGRF-14 (1900-2030)."""

    model_id: Literal["auto", "wmm2025_v1", "igrf14_v1"] = Field(
        default="auto", description="地磁模型：auto / wmm2025_v1 / igrf14_v1"
    )
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    height_km_wgs84: float = Field(
        default=0.0, ge=-1, le=850, allow_inf_nan=False, description="WGS84椭球高(km)"
    )
    model_date: date | None = Field(
        default=None,
        ge=date(1900, 1, 1),
        le=date(2030, 1, 1),
        description="UTC参考日期(YYYY-MM-DD)；与decimal_year二选一",
    )
    decimal_year: float | None = Field(
        default=None, ge=1900, le=2030, allow_inf_nan=False
    )
    evidence: str | None = Field(
        default=None, min_length=1, pattern=r"\S", description="地点与参考日期来源"
    )

    @field_validator("model_date", mode="before")
    @classmethod
    def explicit_date(cls, value: object) -> object:
        if value is None or (
            isinstance(value, date) and not isinstance(value, datetime)
        ):
            return value
        if isinstance(value, str) and _DATE_RE.fullmatch(value):
            return value
        raise ValueError("model_date须为YYYY-MM-DD日期")

    @model_validator(mode="after")
    def validate_time_and_model(self) -> GeomagneticReference:
        if (self.model_date is None) == (self.decimal_year is None):
            _fail(
                "invalid_geomagnetic_epoch",
                "model_date和decimal_year须且只能提供一项",
                "model_date",
            )
        yr = self.year_value()
        if self.model_id == "wmm2025_v1" and not 2025.0 <= yr < 2030.0:
            _fail(
                "geomagnetic_model_out_of_range",
                "wmm2025_v1 仅支持 [2025.0, 2030.0)；其余年份请用 auto 或 igrf14_v1",
                "model_id",
            )
        if not 1900.0 <= yr <= 2030.0:
            _fail(
                "geomagnetic_year_out_of_range",
                "地磁模型仅支持 1900.0–2030.0",
                "decimal_year" if self.decimal_year is not None else "model_date",
            )
        return self

    def year_value(self) -> float:
        if self.decimal_year is not None:
            return self.decimal_year
        assert self.model_date is not None
        y = self.model_date.year
        return (
            y
            + (self.model_date - date(y, 1, 1)).days
            / (date(y + 1, 1, 1) - date(y, 1, 1)).days
        )


class DirectionsRequest(FengshuiInput):
    input_constraints: ClassVar[tuple[str, ...]] = (
        "bearing_degrees requires north_reference",
    )
    geomagnetic_reference: GeomagneticReference | None = Field(
        default=None, description="可选地磁参考（WMM2025/IGRF-14）"
    )
    bearing_degrees: _Bearing = Field(
        default=None, description="实际方位角，0°北、顺时针，360°归一为0°"
    )
    north_reference: NorthReference | None = Field(
        default=None, description="角度参考北：magnetic 或 true"
    )

    @model_validator(mode="after")
    def validate_reference(self) -> DirectionsRequest:
        if self.bearing_degrees is not None and self.north_reference is None:
            _fail(
                "missing_north_reference",
                "角度输入必须明确 north_reference",
                "north_reference",
                required_with=["bearing_degrees"],
            )
        return self


class MingguaRequest(_AwareClockInput):
    input_constraints: ClassVar[tuple[str, ...]] = (
        "effective_birth_year and (birth_date / birth_year+month+day) are mutually exclusive",
    )
    birth_timezone: str = Field(default="Asia/Shanghai", description=_TZ_DESC)
    birth_place: str | None = Field(
        default=None, description="出生地（可选，自动解析时区）"
    )
    birth_date: date | None = Field(
        default=None, description="出生日期 YYYY-MM-DD（默认公历；支持农历自动换算）"
    )
    birth_calendar: Literal["solar", "lunar"] | None = Field(
        default=None, description="出生日历体系：solar | lunar"
    )
    birth_is_leap_month: bool | None = Field(default=None, description="农历闰月标志")
    birth_year: _BirthYr = None
    birth_month: _BirthMo = None
    birth_day: _BirthDy = None
    birth_hour: _BirthHr = None
    birth_minute: _BirthMin = None
    birth_second: _BirthMin = None
    birth_time: str | None = Field(default=None, description="出生时刻简写 HH:MM[:SS]")
    birth_utc_offset: str | None = None
    birth_time_unknown: StrictBool | None = None
    effective_birth_year: _Year = Field(
        default=None, description="已确认换年后的有效生年"
    )
    gender: Literal["male", "female", "unknown"] = Field(
        default="unknown", description="传统男女起算法；unknown 返回双候选"
    )
    year_boundary: Literal["lichun", "january_1"] = Field(
        default="lichun", description="命卦换年约定"
    )

    @model_validator(mode="before")
    @classmethod
    def _resolve_lunar_birth(cls, data: object) -> object:
        return expand_prefixed_birth_time(
            resolve_lunar_birth_inputs(data), prefix="", allow_second_field=True
        )

    @field_validator("birth_timezone")
    @classmethod
    def timezone_exists(cls, value: str) -> str:
        parse_timezone_name(value)
        return value

    def resolved_birth_date(self) -> date | None:
        if self.birth_date is not None:
            return self.birth_date
        if (
            self.birth_year is not None
            and self.birth_month is not None
            and self.birth_day is not None
        ):
            return date(self.birth_year, self.birth_month, self.birth_day)
        return None

    def resolved_birth_at(self) -> datetime | None:
        d = self.resolved_birth_date()
        if d is None or self.birth_hour is None or self.birth_time_unknown is True:
            return None
        wall = datetime(
            d.year,
            d.month,
            d.day,
            self.birth_hour,
            self.birth_minute or 0,
            self.birth_second or 0,
        )
        return resolve_civil_clock(
            wall,
            self.birth_timezone,
            explicit_offset=self.birth_utc_offset,
            offset_field="birth_utc_offset",
            timezone_field="birth_timezone",
        )

    @model_validator(mode="after")
    def validate_birth(self) -> MingguaRequest:
        apply_place_location(
            self,
            place_field="birth_place",
            lon_field=None,
            lat_field=None,
            tz_field="birth_timezone",
        )
        ymd_cnt = sum(
            v is not None for v in (self.birth_year, self.birth_month, self.birth_day)
        )
        if ymd_cnt not in {0, 3}:
            _fail(
                "incomplete_birth_date",
                "birth_year、birth_month、birth_day 须同时提供或同时省略",
                "birth_year",
            )
        ymd_date: date | None = None
        if ymd_cnt == 3:
            assert (
                self.birth_year is not None
                and self.birth_month is not None
                and self.birth_day is not None
            )
            try:
                ymd_date = date(self.birth_year, self.birth_month, self.birth_day)
            except ValueError as exc:
                raise PydanticCustomError(
                    "invalid_calendar_date",
                    "出生年月日不是有效的公历日期",
                    {"path": "birth_day"},
                ) from exc
        if (
            self.birth_date is not None
            and ymd_date is not None
            and self.birth_date != ymd_date
        ):
            _fail(
                "conflicting_birth_date",
                "birth_date 与 birth_year/birth_month/birth_day 不一致",
                "birth_date",
            )
        self.birth_date = self.birth_date or ymd_date
        if self.birth_date is not None and not 1801 <= self.birth_date.year <= 2199:
            _fail(
                "birth_date_out_of_range", "birth_date 支持 1801–2199 年", "birth_date"
            )
        t_fields = (self.birth_hour, self.birth_minute, self.birth_second)
        if self.birth_time_unknown is True and any(v is not None for v in t_fields):
            _fail(
                "conflicting_unknown_birth_time",
                "birth_time_unknown=True 时不能同时提供 birth_hour / birth_minute / birth_second",
                "birth_hour",
            )
        if self.birth_second is not None and self.birth_minute is None:
            _fail(
                "birth_second_requires_minute",
                "birth_second 需要显式提供 birth_minute；不能替未知分钟填 0",
                "birth_minute",
                required_with="birth_second",
            )
        if self.effective_birth_year is not None and (
            self.birth_date is not None or any(v is not None for v in t_fields)
        ):
            _fail(
                "conflicting_birth_fields",
                "effective_birth_year 与出生日期/时辰字段只能提供一类",
                "effective_birth_year",
            )
        if self.birth_hour is not None and self.birth_date is None:
            _fail(
                "missing_birth_date",
                "提供 birth_hour 时必须同时提供 birth_date 或 birth_year/month/day",
                "birth_date",
            )
        if (resolved := self.resolved_birth_at()) is not None:
            if not datetime_exists(resolved):
                _fail(
                    "nonexistent_local_time",
                    "nonexistent local time：该地区时区不存在此钟时",
                    "birth_hour",
                )
            if not 1801 <= resolved.year <= 2199:
                _fail(
                    "birth_date_out_of_range", "出生时刻支持 1801–2199 年", "birth_year"
                )
        return self


class Occupant(MingguaRequest):
    subject_id: _ObjId = Field(default=None, description="住户稳定标识")


class House(FengshuiInput):
    object_id: str = Field(default="house", min_length=1, max_length=100)
    sitting_trigram: Trigram | None = Field(
        default=None, description="已确认住宅坐山卦"
    )
    facing_degrees: _Bearing = Field(default=None, description="宅向角度，0°北顺时针")
    facing_mountain: Mountain | None = Field(
        default=None, description="已确认住宅朝向二十四山"
    )
    bearing_uncertainty_degrees: _Uncert = Field(
        default=None, description="宅向测量误差半径（度）"
    )
    north_reference: NorthReference | None = Field(
        default=None, description="参考北：magnetic 或 true"
    )
    orientation_basis: Basis = "user_confirmed"

    @model_validator(mode="after")
    def bearing_reference(self) -> House:
        if self.facing_degrees is not None and self.facing_mountain is not None:
            _fail(
                "conflicting_facing_fields",
                "facing_degrees 与 facing_mountain 不能同时提供",
                "facing_mountain",
            )
        if self.bearing_uncertainty_degrees is not None and self.facing_degrees is None:
            _fail(
                "missing_facing_degrees",
                "宅向误差半径须同时提供 facing_degrees",
                "bearing_uncertainty_degrees",
                required_with=["facing_degrees"],
            )
        if self.facing_degrees is not None and self.north_reference is None:
            self.north_reference = "magnetic"
        self.check_sitting_trigram(self.bearing_uncertainty_degrees or 0.0)
        return self

    def check_sitting_trigram(self, radius: float) -> None:
        if self.sitting_trigram is None:
            return
        sitting_zh = TRIGRAM_TO_ZH[self.sitting_trigram]
        if self.facing_degrees is not None:
            assert self.north_reference is not None
            if sitting_zh not in {
                c["sitting_trigram"]
                for c in sitting_support(
                    self.facing_degrees, radius, self.north_reference
                )
            }:
                _fail(
                    "sitting_trigram_mismatch",
                    "宅向推导的坐山与 sitting_trigram 不一致",
                    "sitting_trigram",
                )
        if self.facing_mountain is not None:
            derived = sitting_from_mountain(SLUG_TO_MOUNTAIN[self.facing_mountain])[
                "trigram"
            ]
            if sitting_zh != derived:
                _fail(
                    "sitting_trigram_mismatch",
                    "facing_mountain 推导的坐山与 sitting_trigram 不一致",
                    "sitting_trigram",
                    expected=ZH_TO_TRIGRAM[derived],
                )


FacingRole = Literal["door_facing", "headboard", "desk_facing", "fire_mouth"]
PLACEMENT_FACING_ROLES: dict[str, FacingRole] = {
    "door": "door_facing",
    "bed": "headboard",
    "desk": "desk_facing",
    "stove": "fire_mouth",
}
PLACEMENT_SCHEMA_CONSTRAINTS: dict[str, Any] = {
    "allOf": [
        {
            "anyOf": [
                {"required": [f], "properties": {f: {"type": "string"}}}
                for f in ("location_direction", "facing_direction")
            ]
        },
        {
            "anyOf": [
                {
                    "required": ["facing_direction"],
                    "properties": {"facing_direction": {"type": "string"}},
                },
                {"properties": {"facing_role": {"type": "null"}}},
            ]
        },
        *[
            {
                "if": {"properties": {"purpose": {"const": p}}},
                "then": {"properties": {"facing_role": {"enum": [None, r]}}},
            }
            for p, r in PLACEMENT_FACING_ROLES.items()
        ],
        {
            "anyOf": [
                {"properties": {"subject_id": {"type": "null"}}},
                {"properties": {"subject_ids": {"type": "null"}}},
            ]
        },
    ]
}


class Placement(FengshuiInput):
    """门床桌灶已确认方位。至少提供位置或朝向；提供朝向时可省略 facing_role 自动匹配。"""

    model_config = ConfigDict(json_schema_extra=PLACEMENT_SCHEMA_CONSTRAINTS)

    object_id: _ObjId = None
    purpose: Literal["door", "bed", "desk", "stove"]
    location_direction: Direction | None = Field(default=None, description="已确认落宫")
    facing_direction: Direction | None = Field(default=None, description="已确认朝向")
    facing_role: FacingRole | None = None
    subject_id: str | None = None
    subject_ids: list[str] | None = Field(default=None, min_length=1, max_length=50)
    is_primary: bool | None = Field(
        default=None, description="同用途多处安置时标记唯一主门/主卧/主灶"
    )
    observation_basis: Basis = "user_confirmed"

    def applies_to_occupant(self, subject_id: str) -> bool:
        return (
            subject_id in self.subject_ids
            if self.subject_ids is not None
            else (self.subject_id is None or self.subject_id == subject_id)
        )

    @model_validator(mode="after")
    def facing_semantics(self) -> Placement:
        if self.subject_id is not None and self.subject_ids is not None:
            _fail(
                "conflicting_subject_fields",
                "subject_id 和 subject_ids 只能提供一项",
                "subject_ids",
            )
        if self.subject_ids is not None:
            _check_unique(
                self.subject_ids,
                "duplicate_subject_ids",
                "对象共用住户 subject_ids 必须唯一",
                "subject_ids",
            )
        if self.location_direction is None and self.facing_direction is None:
            _fail(
                "missing_placement_direction",
                "布局对象至少提供位置或朝向",
                "location_direction",
            )
        if self.facing_direction is None and self.facing_role is not None:
            _fail(
                "missing_facing_direction",
                "无 facing_direction 时不得单独提供 facing_role",
                "facing_role",
                required_with=["facing_direction"],
            )
        expected = PLACEMENT_FACING_ROLES[self.purpose]
        if self.facing_direction is not None and self.facing_role is None:
            self.facing_role = expected
        if self.facing_role is not None and self.facing_role != expected:
            _fail(
                "facing_role_mismatch",
                "facing_role 与 purpose 不匹配",
                "facing_role",
                expected=expected,
            )
        return self


class _BazhaiFieldsMixin(FengshuiInput):
    house: House | None = None
    occupants: list[Occupant] = Field(default_factory=list, max_length=50)
    placements: list[Placement] = Field(default_factory=list, max_length=200)


class BazhaiRequest(_BazhaiFieldsMixin):
    @model_validator(mode="after")
    def unique_ids(self) -> BazhaiRequest:
        if self.house is not None:
            self.house.check_sitting_trigram(
                self.house.bearing_uncertainty_degrees or 0
            )
        hid = (self.house.object_id,) if self.house is not None else ()
        ids = _assign_ids(self.occupants, "subject_id", "occupant", hid)
        objs = _assign_ids(self.placements, "object_id", "placement", hid)
        _check_unique(
            ids, "duplicate_object_ids", "住户及布局对象 ID 必须分别唯一", "occupants"
        )
        _check_unique(
            objs, "duplicate_object_ids", "住户及布局对象 ID 必须分别唯一", "placements"
        )
        if self.house is not None and self.house.object_id in ids:
            _fail("duplicate_object_ids", "住宅 ID 不得与住户 ID 重复", "occupants")
        if self.house is not None and self.house.object_id in objs:
            _fail(
                "duplicate_object_ids", "布局对象 ID 不得与住宅 ID 重复", "placements"
            )
        known = set(ids)
        refs = [
            r
            for p in self.placements
            for r in (
                p.subject_ids
                if p.subject_ids is not None
                else [p.subject_id] if p.subject_id is not None else []
            )
        ]
        if any(r not in known for r in refs):
            _fail(
                "unknown_subject_reference",
                "布局对象引用了未提供的住户",
                "placements",
                available=sorted(known),
            )
        return self


class EnvironmentFeature(FengshuiInput):
    object_id: _ObjId = None
    direction: Direction | None = Field(default=None, description="已确认八宫方位")
    mountain: Mountain | None = Field(default=None, description="已确认二十四山位")
    classification: Literal["sand", "water", "mixed", "unknown"]
    classification_basis: Basis = "user_confirmed"
    evidence: _Evidence1k = None
    label: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def resolve_sector_and_mountain(self) -> EnvironmentFeature:
        if self.direction is None and self.mountain is None:
            _fail(
                "missing_feature_direction",
                "环境特征须提供 direction 或 mountain",
                "direction",
            )
        if self.mountain is not None:
            m_dir: Direction = MOUNTAIN_BY_NAME[SLUG_TO_MOUNTAIN[self.mountain]][
                "direction"
            ]
            if self.direction is not None and self.direction != m_dir:
                _fail(
                    "direction_mountain_mismatch",
                    "mountain {mountain} 属 {expected} 宫，与 direction={actual} 冲突",
                    "direction",
                    mountain=self.mountain,
                    expected=m_dir,
                    actual=self.direction,
                )
            self.direction = m_dir
        return self


class JinsuoRequest(FengshuiInput):
    features: list[EnvironmentFeature] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def unique_features(self) -> JinsuoRequest:
        _check_unique(
            _assign_feature_ids(self.features),
            "duplicate_feature_ids",
            "环境特征 object_id 必须唯一",
            "features",
        )
        return self


class AnnualRequest(_StarTimeFieldsMixin):
    input_constraints: ClassVar[tuple[str, ...]] = (
        "effective_year and analysis_datetime are mutually exclusive",
    )
    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=50,
        require_both_bounds=True,
        min_year=1801,
        max_year=2199,
        default_timezone_field="analysis_timezone",
    )

    @model_validator(mode="after")
    def validate_query(self) -> AnnualRequest:
        if self.effective_year is not None and self.analysis_datetime is not None:
            _fail(
                "conflicting_year_query",
                "effective_year 与 analysis_datetime 不能同时提供",
                "analysis_datetime",
            )
        _validate_analysis_dt(self.analysis_datetime, sep=" ")
        return self


class MonthlyRequest(_StarTimeFieldsMixin):
    input_constraints: ClassVar[tuple[str, ...]] = (
        "effective_year and solar_month_number must be paired and are mutually exclusive with analysis_datetime",
    )
    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_months=36,
        require_both_bounds=True,
        min_year=1801,
        max_year=2199,
        default_timezone_field="analysis_timezone",
    )
    analysis_datetime: datetime | None = Field(
        default=None, description="含时区查询时刻；按十二节换月、同时计算日/时紫白"
    )
    effective_year: _YearStrict = None
    solar_month_number: _SolarMo = None
    hourly_dun_rule: _HourRule = Field(
        default="nearest_jiazi",
        description="时家紫白阴阳遁口径：nearest_jiazi 或 solstice_split",
    )

    @model_validator(mode="after")
    def selected_month_clock(self) -> MonthlyRequest:
        if (self.effective_year is None) != (self.solar_month_number is None):
            m, p = (
                ("effective_year", "solar_month_number")
                if self.effective_year is None
                else ("solar_month_number", "effective_year")
            )
            _fail(
                "incomplete_solar_month",
                "effective_year与solar_month_number必须成对",
                m,
                required_with=[p],
            )
        if self.analysis_datetime is not None and self.effective_year is not None:
            _fail(
                "conflicting_month_query",
                "analysis_datetime与已确认有效年/节月不能同时提供",
                "analysis_datetime",
            )
        _validate_analysis_dt(self.analysis_datetime, sep="")
        return self


class HousePeriod(TimeInput):
    basis: (
        Literal[
            "construction_completion",
            "first_occupancy",
            "confirmed_major_renovation",
            "expert_confirmed",
        ]
        | None
    ) = None
    evidence: _Evidence2k = None
    period_number: _PeriodInt = None
    event_year: _Year = None
    event_at: datetime | None = None
    qualifies_for_period_reset: bool | None = None

    @model_validator(mode="after")
    def selected_event(self) -> HousePeriod:
        if (
            sum(
                x is not None
                for x in (self.period_number, self.event_year, self.event_at)
            )
            != 1
        ):
            _fail(
                "invalid_period_selection",
                "定运需且仅需 period_number、event_year、event_at 之一",
                "period_number",
            )
        self.basis = self.basis or (
            "expert_confirmed"
            if self.period_number is not None
            else "construction_completion"
        )
        if self.event_at is not None:
            AnnualRequest(
                analysis_datetime=self.event_at,
                analysis_timezone=self.analysis_timezone,
            )
        if self.basis == "expert_confirmed" and self.period_number is None:
            _fail(
                "missing_period_number",
                "expert_confirmed 必须显式确认 period_number",
                "period_number",
            )
        if self.basis == "confirmed_major_renovation":
            if self.qualifies_for_period_reset is None:
                self.qualifies_for_period_reset = True
            elif self.qualifies_for_period_reset is not True:
                _fail(
                    "invalid_period_reset",
                    "大修换运须明确 qualifies_for_period_reset=true",
                    "qualifies_for_period_reset",
                    expected=True,
                )
        elif self.qualifies_for_period_reset is not None:
            _fail(
                "unexpected_period_reset",
                "qualifies_for_period_reset 仅用于已确认的大修换运",
                "qualifies_for_period_reset",
            )
        return self


class CityGateObservation(_ObsBase):
    mountain: Mountain
    evidence: _Evidence2k = None
    water_present: StrictBool | None = None
    multiple_openings_present: StrictBool | None = None
    encircling_form_present: StrictBool | None = None
    sole_opening_with_water: StrictBool | None = None
    three_way_water_junction_present: StrictBool | None = None
    water_reflects_towards_site: StrictBool | None = None

    @model_validator(mode="after")
    def coherent_observation(self) -> CityGateObservation:
        wf = (
            self.sole_opening_with_water,
            self.three_way_water_junction_present,
            self.water_reflects_towards_site,
        )
        if not any(
            v is not None
            for v in (
                self.water_present,
                self.multiple_openings_present,
                self.encircling_form_present,
                *wf,
            )
        ):
            _fail(
                "empty_city_gate_observation",
                "城门观察须至少提供一项明确形势事实",
                "water_present",
            )
        if self.water_present is False and any(v is True for v in wf):
            _fail(
                "conflicting_water_observation",
                "无水与明确水口/三叉水/水光事实不得冲突",
                "water_present",
            )
        if (
            self.sole_opening_with_water is True
            and self.multiple_openings_present is True
        ):
            _fail(
                "conflicting_opening_observation",
                "唯一缺口与多个缺口不得同时为真",
                "sole_opening_with_water",
            )
        return self


class CityGateRequest(FengshuiInput):
    reference_period_number: _PeriodNum = None
    period_evidence: _Evidence2k = None
    observations: list[CityGateObservation] = Field(default_factory=list, max_length=24)

    @model_validator(mode="after")
    def unique_mountains(self) -> CityGateRequest:
        _check_unique(
            [o.mountain for o in self.observations],
            "duplicate_city_gate_mountains",
            "同一城门山位不可重复",
            "observations",
        )
        return self


class LingzhengObservation(_ObsBase):
    direction: Direction
    high_solid_terrain_present: StrictBool | None = None
    low_lying_terrain_present: StrictBool | None = None
    river_water_present: StrictBool | None = None

    @model_validator(mode="after")
    def observed_facts(self) -> LingzhengObservation:
        if all(
            v is None
            for v in (
                self.high_solid_terrain_present,
                self.low_lying_terrain_present,
                self.river_water_present,
            )
        ):
            _fail(
                "empty_lingzheng_observation",
                "零正形势须至少有一项明确存在或不存在的事实",
                "high_solid_terrain_present",
            )
        return self


class FixedLingzhengRequest(FengshuiInput):
    five_period_half: Literal["first_decade", "second_decade"] | None = None
    half_evidence: _Evidence1k = None
    observations: list[LingzhengObservation] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def explicit_half_and_unique_directions(self) -> FixedLingzhengRequest:
        if self.five_period_half is None and self.half_evidence is not None:
            _fail(
                "missing_five_period_half",
                "未指定五运分段时不得单独提供 half_evidence",
                "half_evidence",
                required_with=["five_period_half"],
            )
        _check_unique(
            [o.direction for o in self.observations],
            "duplicate_lingzheng_directions",
            "零正外局同一方向不可重复",
            "observations",
        )
        return self


class ExternalFormObservation(_ObsBase):
    direction: Direction
    mountain_present: StrictBool | None = None
    water_present: StrictBool | None = None

    @model_validator(mode="after")
    def explicit_observation(self) -> ExternalFormObservation:
        if self.mountain_present is None and self.water_present is None:
            _fail(
                "empty_external_form_observation",
                "外局须至少明确山形或水形的一项观察",
                "mountain_present",
            )
        return self


class XuankongInterpretationRequest(FengshuiInput):
    fixed_lingzheng: FixedLingzhengRequest | None = None
    current_period_number: _PeriodNum = None
    period_evidence: _Evidence1k = None
    external_forms: list[ExternalFormObservation] = Field(
        default_factory=list, max_length=8
    )

    @model_validator(mode="after")
    def distinct_confirmed_facts(self) -> XuankongInterpretationRequest:
        if self.fixed_lingzheng is not None:
            if (
                self.fixed_lingzheng.five_period_half is not None
                and self.current_period_number not in (None, 5)
            ):
                _fail(
                    "invalid_five_period_half",
                    "零正五运分段仅可用于明确评价五运",
                    "fixed_lingzheng",
                )
            old_water = {o.direction: o.water_present for o in self.external_forms}
            for obs in self.fixed_lingzheng.observations:
                if (
                    obs.river_water_present is True
                    and old_water.get(obs.direction) is False
                ):
                    _fail(
                        "conflicting_water_observation",
                        "同一全宅方向的有水事实不能在飞星与固定零正观察中冲突",
                        "fixed_lingzheng",
                    )
        _check_unique(
            [o.direction for o in self.external_forms],
            "duplicate_external_form_directions",
            "同一全宅外局方向不能重复",
            "external_forms",
        )
        return self


class _XuankongFieldsMixin(FengshuiInput):
    house: House | None = None
    period: HousePeriod | None = None
    current_period_number: _PeriodNum = Field(
        default=None, description="可选当前评价运，计算当令分布与令星入囚"
    )
    interpretation: XuankongInterpretationRequest | None = None
    city_gate: CityGateRequest | None = None


class XuankongRequest(_XuankongFieldsMixin):
    @model_validator(mode="after")
    def magnetic_reference(self) -> XuankongRequest:
        if (h := self.house) is not None:
            if (
                h.bearing_uncertainty_degrees is not None
                and h.bearing_uncertainty_degrees > 7.5
            ):
                _fail(
                    "bearing_uncertainty_too_large",
                    "本玄空版本的宅向误差半径最多支持7.5度",
                    "house.bearing_uncertainty_degrees",
                    le=7.5,
                )
            h.check_sitting_trigram(self.effective_bearing_uncertainty)
            if (h.facing_degrees is not None and h.north_reference != "magnetic") or (
                h.facing_mountain is not None and h.north_reference == "true"
            ):
                _fail(
                    "invalid_north_reference",
                    "本玄空版本使用磁北宅向；真北需先完成磁偏角校正",
                    "house.north_reference",
                    expected="magnetic",
                )
        interp, cp = self.interpretation, self.current_period_number
        if (
            cp is not None
            and interp is not None
            and interp.current_period_number not in (None, cp)
        ):
            _fail(
                "conflicting_period_number",
                "current_period_number 与 interpretation.current_period_number 不一致",
                "current_period_number",
            )
        if cp is not None:
            if interp is not None and interp.current_period_number is None:
                interp.current_period_number = cp
            if (
                self.city_gate is not None
                and self.city_gate.reference_period_number is None
            ):
                self.city_gate.reference_period_number = cp
        if (
            interp is not None
            and interp.fixed_lingzheng is not None
            and interp.fixed_lingzheng.five_period_half is not None
            and interp.current_period_number not in (None, 5)
        ):
            _fail(
                "invalid_five_period_half",
                "零正五运分段仅可用于明确评价五运",
                "interpretation.fixed_lingzheng",
            )
        return self

    @property
    def effective_bearing_uncertainty(self) -> float:
        return (
            self.house.bearing_uncertainty_degrees
            if self.house is not None
            and self.house.bearing_uncertainty_degrees is not None
            else 0.0
        )


class FlyingStarsRequest(_XuankongFieldsMixin, _StarTimeFieldsMixin):
    """Unified request model for annual stars, monthly stars, and Xuankong house chart."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "annual/monthly only: effective_year/analysis_datetime mutually exclusive; monthly pairs effective_year+solar_month_number",
        "house_chart forbids annual/monthly time fields; annual/monthly forbid house_chart fields",
    )
    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=50,
        require_both_bounds=True,
        min_year=1801,
        max_year=2199,
        default_timezone_field="analysis_timezone",
        conditional_note="annual<=50y; monthly<=36m",
    )
    scope: Literal["annual", "monthly", "house_chart"] = Field(
        description="飞星分析模式：annual / monthly / house_chart"
    )
    analysis_datetime: datetime | None = Field(
        default=None, description="含时区查询时刻；annual 按立春，monthly 按十二节"
    )
    solar_month_number: _SolarMo = None
    hourly_dun_rule: _HourRule = Field(
        default="nearest_jiazi",
        description="时家紫白阴阳遁口径（仅 scope='monthly' 生效）",
    )
    current_period_number: _PeriodNum = Field(
        default=None, description="可选当前评价运（仅 scope='house_chart' 生效）"
    )

    @classmethod
    def batch_context_fields(
        cls, arguments: Mapping[str, object]
    ) -> frozenset[str] | None:
        if arguments.get("scope") == "house_chart":
            return frozenset()
        if (
            arguments.get("effective_year") is not None
            or arguments.get("solar_month_number") is not None
        ):
            return frozenset(cls.model_fields) - {"analysis_datetime"}
        return None

    def _base_star_kw(self) -> dict[str, Any]:
        return {
            "effective_year": self.effective_year,
            "analysis_datetime": self.analysis_datetime,
            "analysis_timezone": self.analysis_timezone,
            "window_start": self.window_start,
            "window_end": self.window_end,
        }

    @model_validator(mode="after")
    def validate_scope_inputs(self) -> FlyingStarsRequest:
        if self.scope != "house_chart":
            _forbid_mode_fields(
                self,
                (
                    "house",
                    "period",
                    "current_period_number",
                    "interpretation",
                    "city_gate",
                ),
                "scope='house_chart'",
            )
        else:
            _forbid_mode_fields(
                self,
                (
                    "effective_year",
                    "analysis_datetime",
                    "analysis_timezone",
                    "window_start",
                    "window_end",
                ),
                "scope='annual' 或 'monthly'",
                skip=frozenset({"analysis_timezone"}),
            )
        if self.scope != "monthly":
            _forbid_mode_fields(
                self,
                ("solar_month_number", "hourly_dun_rule"),
                "scope='monthly'",
                skip=frozenset({"hourly_dun_rule"}),
            )
        if self.scope == "annual":
            self.to_annual_request()
        elif self.scope == "monthly":
            self.to_monthly_request()
        else:
            xr = self.to_xuankong_request()
            self.house, self.period, self.interpretation, self.city_gate = (
                xr.house,
                xr.period,
                xr.interpretation,
                xr.city_gate,
            )
        return self

    def to_annual_request(self) -> AnnualRequest:
        return AnnualRequest(**self._base_star_kw())

    def to_monthly_request(self) -> MonthlyRequest:
        return MonthlyRequest(
            **self._base_star_kw(),
            solar_month_number=self.solar_month_number,
            hourly_dun_rule=self.hourly_dun_rule,
        )

    def to_xuankong_request(self) -> XuankongRequest:
        return XuankongRequest(
            house=self.house,
            period=self.period,
            current_period_number=self.current_period_number,
            interpretation=self.interpretation,
            city_gate=self.city_gate,
        )


class FengshuiSchoolAnalysisRequest(_BazhaiFieldsMixin):
    """Unified request model for Bazhai (八宅) and Jinsuo Yuguan (金锁玉关)."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "school='bazhai' forbids features; school='jinsuo' forbids house/occupants/placements",
    )
    school: Literal["bazhai", "jinsuo"] = Field(
        description="风水单派选择：bazhai 或 jinsuo"
    )
    features: list[EnvironmentFeature] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def validate_school_inputs(self) -> FengshuiSchoolAnalysisRequest:
        if self.school == "bazhai":
            _forbid_mode_fields(self, ("features",), "school='jinsuo'")
            r = self.to_bazhai_request()
            self.house, self.occupants, self.placements = (
                r.house,
                r.occupants,
                r.placements,
            )
        else:
            _forbid_mode_fields(
                self, ("house", "occupants", "placements"), "school='bazhai'"
            )
            self.features = self.to_jinsuo_request().features
        return self

    def to_bazhai_request(self) -> BazhaiRequest:
        return BazhaiRequest(
            house=self.house, occupants=self.occupants, placements=self.placements
        )

    def to_jinsuo_request(self) -> JinsuoRequest:
        return JinsuoRequest(features=self.features)


class AssessRequest(BazhaiRequest):
    """Multi-layer assessment decoupled from AnnualRequest mutual exclusion."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "built_year and period_number are mutually exclusive with each other and with xuankong.period",
    )
    features: list[EnvironmentFeature] = Field(default_factory=list, max_length=500)
    effective_year: _Year = Field(default=None, description="显式有效年覆盖")
    analysis_datetime: datetime | None = Field(
        default=None, description="含时区查询时刻"
    )
    analysis_timezone: str = Field(default="Asia/Shanghai")
    built_year: _Year = Field(
        default=None, description="住宅建成或换运有效年份（扁平简写）"
    )
    period_number: _PeriodInt = Field(
        default=None, description="住宅元运 1–9（扁平简写）"
    )
    methods: list[Method] | None = None
    xuankong: XuankongRequest | None = None
    monthly: MonthlyRequest | None = None

    @model_validator(mode="before")
    @classmethod
    def _inherit_parent_timezone(cls, data: Any) -> Any:
        if isinstance(data, Mapping):
            ptz, mon = data.get("analysis_timezone"), data.get("monthly")
            if (
                isinstance(ptz, str)
                and ptz.strip()
                and isinstance(mon, Mapping)
                and "analysis_timezone" not in mon
            ):
                try:
                    parse_timezone_name(ptz)
                except (ParameterError, ValueError):
                    return data
                return {**data, "monthly": {**mon, "analysis_timezone": ptz}}
        return data

    @field_validator("analysis_timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        parse_timezone_name(value)
        return value

    @field_validator("analysis_datetime")
    @classmethod
    def valid_query_clock(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.utcoffset() is not None and not datetime_exists(value):
            raise ValueError("nonexistent local time：该地区时区不存在此钟时")
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("analysis_datetime 必须包含时区")
        if not 1801 <= value.year <= 2199:
            raise ValueError("analysis_datetime 支持 1801–2199 年")
        return value

    @property
    def selected_methods(self) -> list[Method]:
        if self.methods is not None:
            return self.methods
        flags: tuple[tuple[bool, Method], ...] = (
            (
                self.xuankong is not None
                or self.built_year is not None
                or self.period_number is not None,
                "xuankong_natal",
            ),
            (
                self.effective_year is not None or self.analysis_datetime is not None,
                "annual_stars",
            ),
            (
                self.monthly is not None or self.analysis_datetime is not None,
                "monthly_stars",
            ),
            (bool(self.features), "jinsuo"),
            (self.house is not None or bool(self.occupants), "bazhai"),
        )
        return [m for ok, m in flags if ok]

    def _inferred_current_period(self) -> int | None:
        if self.effective_year is not None:
            return ((self.effective_year - 1864) // 20) % 9 + 1
        if self.analysis_datetime is None:
            return None
        ctx = year_context(
            None, self.analysis_datetime, self.analysis_timezone, resolve_interval=False
        )
        raw = (
            ctx["candidate_effective_years"]
            if ctx.get("effective_year_status") == "requires_confirmation"
            else [ctx.get("effective_year")]
        )
        periods = {((yr - 1864) // 20) % 9 + 1 for yr in raw if isinstance(yr, int)}
        return next(iter(periods)) if len(periods) == 1 else None

    @model_validator(mode="after")
    def validate_layers(self) -> AssessRequest:
        if self.built_year is not None and self.period_number is not None:
            _fail(
                "conflicting_period_fields",
                "built_year 与 period_number 不能同时提供",
                "period_number",
            )
        if not self.selected_methods:
            _fail("missing_methods", "至少选择一层计算", "methods")
        _check_unique(
            self.selected_methods, "duplicate_methods", "methods 不得重复", "methods"
        )
        _assign_feature_ids(self.features)
        JinsuoRequest(features=self.features)
        flat_period: HousePeriod | None = None
        if self.built_year is not None or self.period_number is not None:
            if self.xuankong is not None and self.xuankong.period is not None:
                _fail(
                    "conflicting_period_fields",
                    "顶层 built_year/period_number 不能与 xuankong.period 同时提供",
                    "built_year" if self.built_year is not None else "period_number",
                )
            flat_period = HousePeriod(
                event_year=self.built_year,
                period_number=self.period_number,
                analysis_timezone=self.analysis_timezone,
            )
        if (
            self.xuankong is not None or flat_period is not None
        ) and "xuankong_natal" not in self.selected_methods:
            _fail(
                "missing_xuankong_method",
                "提供 xuankong/built_year/period_number 时须在 methods 中选择 xuankong_natal",
                "methods",
            )
        if self.monthly is not None:
            upd: dict[str, Any] = {}
            if "analysis_timezone" not in self.monthly.model_fields_set:
                upd["analysis_timezone"] = self.analysis_timezone
            if (
                self.analysis_datetime is not None
                and self.monthly.analysis_datetime is None
                and self.monthly.effective_year is None
                and self.monthly.solar_month_number is None
            ):
                upd["analysis_datetime"] = self.analysis_datetime
            if upd:
                self.monthly = MonthlyRequest.model_validate(
                    {**self.monthly.model_dump(exclude_none=True), **upd}
                )
        if "xuankong_natal" in self.selected_methods:
            natal = self.xuankong or XuankongRequest()
            np_data = (
                natal.period.model_dump()
                if natal.period is not None
                else flat_period.model_dump() if flat_period is not None else None
            )
            if (
                natal.period is not None
                and np_data is not None
                and "analysis_timezone" not in natal.period.model_fields_set
            ):
                np_data["analysis_timezone"] = self.analysis_timezone
            if (
                self.house is not None
                and natal.house is not None
                and self.house.model_dump() != natal.house.model_dump()
            ):
                _fail(
                    "conflicting_house",
                    "合参顶层 house 与 xuankong.house 必须一致",
                    "xuankong.house",
                )
            inf = self._inferred_current_period()
            cp = natal.current_period_number
            if (
                cp is None
                and inf is not None
                and (
                    natal.interpretation is None
                    or natal.interpretation.current_period_number is None
                )
            ):
                cp = inf
            cg = natal.city_gate.model_dump() if natal.city_gate is not None else None
            if (
                cg is not None
                and cg["reference_period_number"] is None
                and (cp or inf) is not None
            ):
                cg["reference_period_number"] = cp or inf
            resolved = XuankongRequest.model_validate(
                {
                    **natal.model_dump(),
                    "house": natal.house or self.house,
                    "period": np_data,
                    "current_period_number": cp,
                    "city_gate": cg,
                }
            )
            if self.xuankong is not None or flat_period is not None:
                self.xuankong = resolved
        return self


class Coverage(PartialOutput):
    implemented_layers: list[str] | None = None
    missing_inputs: list[str] | None = None
    unavailable_layers: list[str] | None = None
    not_requested_layers: list[str] | None = None
    requested_analysis_status: str | None = None


_UnavailReason = Literal[
    "model_uncertainty_not_provided",
    "outside_wgs84_ellipsoid_surface",
    "zero_horizontal_intensity",
]


class GeomagneticUncertainty(PartialOutput):
    status: Annotated[Literal["available", "unavailable"] | None, FULL_FACT] = None
    unavailable_reason: _UnavailReason | None = None
    interpretation: (
        Literal["one_sigma_at_wgs84_ellipsoid_surface_not_hard_bound"] | None
    ) = None
    model_basis: Literal["wmm2025_global_surface_error_formula"] | None = None
    declination_degrees: float | None = Field(
        default=None,
        ge=0.0,
        allow_inf_nan=False,
        description="NOAA NCEI WMM2025 §3.4 式(43) 偏角一倍标准差（°）",
    )


class GeomagneticResult(PartialOutput):
    calculation_status: Literal["complete"] | None = None
    selected_model_id: Literal["wmm2025_v1", "igrf14_v1"] | None = None
    input: Object | None = None
    model: Object | None = None
    field: Object | None = None
    heading_context: Object | None = None
    uncertainty: Annotated[GeomagneticUncertainty | None, FULL_FACT] = None
    conversion: Object | None = None


class _LayerBase(PartialOutput):
    status: _Status | None = None
    missing_inputs: list[str] | None = None


class DirectionsLayer(_LayerBase):
    directions: dict[str, Object] | None = None
    bearing: Object | None = None
    geomagnetic_reference: GeomagneticResult | None = None


class MingguaLayer(_LayerBase):
    subject_id: str | None = None
    time_context: Object | None = None
    candidates: list[Object] | None = None


class BazhaiLayer(_LayerBase):
    house: Object | None = None
    house_candidates: list[Object] | None = None
    house_orientation_context: Object | None = None
    occupants: list[MingguaLayer] | None = None
    placement_findings: list[Object] | None = None
    yangzhai_sanyao: Object | None = None


class JinsuoLayer(_LayerBase):
    twenty_four_mountains: dict[str, Object] | None = None
    feature_findings: list[Object] | None = None
    palace_summary: Object | None = None


class _StarLayerBase(_LayerBase):
    time_context: Object | None = None
    center_star_number: int | None = None
    palaces: dict[str, Object] | None = None
    periods: list[Object] | None = None
    flight_path: list[str] | None = None
    window_matched: bool | None = None


class AnnualStarsLayer(_StarLayerBase):
    effective_year: int | None = None
    annual_afflictions: Object | None = None
    current_period: Object | None = None


class MonthlyStarsLayer(_StarLayerBase):
    year_branch: str | None = None
    year_group: Object | None = None
    daily_stars: Object | None = None
    hourly_stars: Object | None = None


class XuankongLayer(_LayerBase):
    school: str | None = None
    subject_id: str | None = None
    period_context: Object | None = None
    orientation_context: Object | None = None
    candidates: list[Object] | None = None
    interpretation: Object | None = None
    city_gate_analysis: Object | None = None


class DirectionsLayers(PartialOutput):
    directions: DirectionsLayer | None = None


class MingguaLayers(PartialOutput):
    minggua: MingguaLayer | None = None


class BazhaiLayers(PartialOutput):
    bazhai: BazhaiLayer | None = None


class JinsuoLayers(PartialOutput):
    jinsuo: JinsuoLayer | None = None


class AnnualStarsLayers(PartialOutput):
    annual_stars: AnnualStarsLayer | None = None


class MonthlyStarsLayers(PartialOutput):
    monthly_stars: MonthlyStarsLayer | None = None


class XuankongLayers(PartialOutput):
    xuankong_natal: XuankongLayer | None = None


class FlyingStarsLayers(PartialOutput):
    annual_stars: AnnualStarsLayer | None = None
    monthly_stars: MonthlyStarsLayer | None = None
    xuankong_natal: XuankongLayer | None = None


class SchoolAnalysisLayers(PartialOutput):
    bazhai: BazhaiLayer | None = None
    jinsuo: JinsuoLayer | None = None


class AssessLayers(PartialOutput):
    bazhai: Object | None = None
    jinsuo: Object | None = None
    annual_stars: Object | None = None
    monthly_stars: Object | None = None
    xuankong_natal: Object | None = None


class BaseFengshuiOutput(ProjectedOutput):
    analysis_type: str | None = None
    engine: str | None = None
    status: Annotated[_Status | None, FULL_FACT] = None
    coverage: Annotated[Coverage | None, FULL_FACT] = None
    conflicts: list[Object] | None = None
    run_metadata: RunMetadata | None = None


class DirectionsOutput(BaseFengshuiOutput):
    layers: Annotated[DirectionsLayers | None, FULL_FACT] = None


class MingguaOutput(BaseFengshuiOutput):
    layers: Annotated[MingguaLayers | None, FULL_FACT] = None


class BazhaiOutput(BaseFengshuiOutput):
    layers: Annotated[BazhaiLayers | None, FULL_FACT] = None


class JinsuoOutput(BaseFengshuiOutput):
    layers: Annotated[JinsuoLayers | None, FULL_FACT] = None


class AnnualStarsOutput(BaseFengshuiOutput):
    layers: Annotated[AnnualStarsLayers | None, FULL_FACT] = None


class MonthlyStarsOutput(BaseFengshuiOutput):
    layers: Annotated[MonthlyStarsLayers | None, FULL_FACT] = None


class XuankongOutput(BaseFengshuiOutput):
    layers: Annotated[XuankongLayers | None, FULL_FACT] = None


class FlyingStarsOutput(BaseFengshuiOutput):
    layers: Annotated[FlyingStarsLayers | None, FULL_FACT] = None


class FengshuiSchoolAnalysisOutput(BaseFengshuiOutput):
    layers: Annotated[SchoolAnalysisLayers | None, FULL_FACT] = None


class AssessOutput(BaseFengshuiOutput):
    layers: AssessLayers | None = None
    palace_overlay: dict[str, Object] | None = None
    layout_analysis: Object | None = None


class FengshuiOutput(AssessOutput):
    @model_validator(mode="after")
    def require_declared_layers(self, info: ValidationInfo) -> FengshuiOutput:
        if info.context and info.context.get("full_result") and self.coverage:
            lm = (
                self.layers.model_dump(exclude_none=True)
                if isinstance(self.layers, BaseModel)
                else (self.layers or {})
            )
            if set(self.coverage.implemented_layers or []) - {
                n for n, v in lm.items() if v is not None
            }:
                raise ValueError("完整风水结果缺少已声明计算的图层")
        return self
