"""Consolidated Feng Shui Pydantic request and per-tool response models."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
from numbers import Integral, Real
from typing import Annotated, Any, ClassVar, Literal, get_args, get_origin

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
from fatebridge.utils.places import apply_place_location
from fatebridge.utils.timezones import parse_timezone_name
from fatebridge.utils.typing_utils import UNION_ORIGINS

Direction = Literal[
    "north",
    "northeast",
    "east",
    "southeast",
    "south",
    "southwest",
    "west",
    "northwest",
]
Trigram = Literal["kan", "gen", "zhen", "xun", "li", "kun", "dui", "qian"]
NorthReference = Literal["magnetic", "true"]
Basis = Literal["measured", "user_confirmed"]
Method = Literal["bazhai", "jinsuo", "annual_stars", "monthly_stars", "xuankong_natal"]


def _normalize_mountain_slug(value: object) -> object:
    if isinstance(value, str):
        text = value.strip()
        if text in MOUNTAIN_BY_NAME:
            for slug, zh in SLUG_TO_MOUNTAIN.items():
                if zh == text:
                    return slug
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
Year = int


def _unwrap(annotation: Any) -> Any:
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    return annotation


def _kind(annotation: Any) -> str | None:
    annotation = _unwrap(annotation)
    if annotation is int:
        return "integer"
    if annotation is float:
        return "number"
    origin, args = get_origin(annotation), get_args(annotation)
    if origin is Literal and args and all(type(v) in (int, float) for v in args):
        return "number" if any(type(v) is float for v in args) else "integer"
    if origin in UNION_ORIGINS:
        kinds = [_kind(arg) for arg in args if arg is not type(None)]
        if kinds and all(kinds):
            return "number" if "number" in kinds else "integer"
    return None


def _temporal_kind(annotation: Any) -> str | None:
    annotation = _unwrap(annotation)
    if annotation is datetime:
        return "datetime"
    if annotation is date:
        return "date"
    if get_origin(annotation) in UNION_ORIGINS:
        kinds = [_temporal_kind(a) for a in get_args(annotation) if a is not type(None)]
        if kinds and len(set(kinds)) == 1:
            return kinds[0]
    return None


def _contains_number(annotation: Any) -> bool:
    annotation = _unwrap(annotation)
    if _kind(annotation) is not None or _temporal_kind(annotation) is not None:
        return True
    return any(_contains_number(a) for a in get_args(annotation) if a is not Ellipsis)


def _allows_bool(annotation: Any, value: bool) -> bool:
    annotation = _unwrap(annotation)
    if annotation is bool:
        return True
    if get_origin(annotation) is Literal:
        return any(type(arg) is bool and arg is value for arg in get_args(annotation))
    if get_origin(annotation) in UNION_ORIGINS:
        return any(_allows_bool(arg, value) for arg in get_args(annotation))
    return False


def _finite(value: Any) -> bool:
    if isinstance(value, (Integral, Fraction)):
        return True
    if isinstance(value, Decimal):
        return value.is_finite()
    return math.isfinite(value)


def _normalize(annotation: Any, value: Any) -> Any:
    annotation = _unwrap(annotation)
    if value is None:
        return value
    temporal = _temporal_kind(annotation)
    if temporal == "date":
        if (isinstance(value, date) and not isinstance(value, datetime)) or (
            isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)
        ):
            return value
        raise PydanticCustomError(
            "date_type", "Input should be an ISO calendar date (YYYY-MM-DD)"
        )
    if temporal == "datetime":
        if isinstance(value, datetime) or (
            isinstance(value, str)
            and re.match(r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}", value)
        ):
            return value
        raise PydanticCustomError(
            "datetime_type", "Input should be an explicit ISO date and clock"
        )
    kind = _kind(annotation)
    if isinstance(value, bool) and _contains_number(annotation):
        if _allows_bool(annotation, value):
            return value
        raise PydanticCustomError(
            "int_type" if kind == "integer" else "float_type",
            (
                "Input should be a valid integer"
                if kind == "integer"
                else "Input should be a valid number"
            ),
        )
    if kind is not None:
        if not isinstance(value, (Real, Decimal)):
            raise PydanticCustomError(
                "int_type" if kind == "integer" else "float_type",
                (
                    "Input should be a valid integer"
                    if kind == "integer"
                    else "Input should be a valid number"
                ),
            )
        if not _finite(value):
            raise PydanticCustomError(
                "finite_number", "Input should be a finite number"
            )
        if kind == "integer":
            integer = int(math.trunc(value))
            if value == integer:
                return integer
        return value
    origin, args = get_origin(annotation), get_args(annotation)
    if origin in UNION_ORIGINS:
        choices = [arg for arg in args if arg is not type(None)]
        if len(choices) == 1:
            return _normalize(choices[0], value)
    if origin is list and isinstance(value, list) and args:
        return [_normalize(args[0], item) for item in value]
    if origin is dict and isinstance(value, dict) and len(args) == 2:
        return {key: _normalize(args[1], item) for key, item in value.items()}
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
                    item
                    for item in info.metadata
                    if not (
                        isinstance(item, BeforeValidator)
                        and isinstance(item.func, _NumericGuard)
                    )
                ] + [BeforeValidator(_NumericGuard(info.annotation))]
                changed = True
        if changed and cls.__pydantic_complete__:
            cls.model_rebuild(force=True)


class _AwareClockInput(FengshuiInput):
    @field_validator("analysis_datetime", "event_at", check_fields=False)
    @classmethod
    def existing_aware_clock(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() is not None:
            if not datetime_exists(value):
                raise ValueError("nonexistent local time：该地区时区不存在此钟时")
        return value


class TimeInput(_AwareClockInput):
    input_profile: ClassVar[str | None] = None

    analysis_timezone: str = Field(
        default="Asia/Shanghai", description="IANA 时区或 UTC 偏移；用于对应历法边界"
    )

    @field_validator("analysis_timezone")
    @classmethod
    def timezone_exists(cls, value: str) -> str:
        parse_timezone_name(value)
        return value


class GeomagneticReference(FengshuiInput):
    """Geodetic coordinates & epoch for WMM2025 (2025-2030) or IGRF-14 (1900-2030)."""

    model_id: Literal["auto", "wmm2025_v1", "igrf14_v1"] = Field(
        default="auto",
        description="地磁模型：auto（2025-2030用WMM2025，1900-2025用IGRF-14）、wmm2025_v1 或 igrf14_v1",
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
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return value
        raise ValueError("model_date须为YYYY-MM-DD日期")

    @model_validator(mode="after")
    def validate_time_and_model(self) -> "GeomagneticReference":
        if (self.model_date is None) == (self.decimal_year is None):
            raise PydanticCustomError(
                "invalid_geomagnetic_epoch",
                "model_date和decimal_year须且只能提供一项",
                {"path": "model_date"},
            )
        year = self.year_value()
        if self.model_id == "wmm2025_v1" and not (2025.0 <= year < 2030.0):
            raise PydanticCustomError(
                "geomagnetic_model_out_of_range",
                "wmm2025_v1 仅支持 [2025.0, 2030.0)；其余年份请用 auto 或 igrf14_v1",
                {"path": "model_id"},
            )
        if not (1900.0 <= year <= 2030.0):
            raise PydanticCustomError(
                "geomagnetic_year_out_of_range",
                "地磁模型仅支持 1900.0–2030.0",
                {
                    "path": (
                        "decimal_year"
                        if self.decimal_year is not None
                        else "model_date"
                    )
                },
            )
        return self

    def year_value(self) -> float:
        if self.decimal_year is not None:
            return self.decimal_year
        assert self.model_date is not None
        year = self.model_date.year
        return (
            year
            + (self.model_date - date(year, 1, 1)).days
            / (date(year + 1, 1, 1) - date(year, 1, 1)).days
        )


class DirectionsRequest(FengshuiInput):
    input_constraints: ClassVar[tuple[str, ...]] = (
        "bearing_degrees requires north_reference",
    )
    geomagnetic_reference: GeomagneticReference | None = Field(
        default=None,
        description="可选地磁参考（WMM2025/IGRF-14）；只给换算候选，不自动修改宅盘朝向",
    )
    bearing_degrees: float | None = Field(
        default=None,
        ge=0,
        le=360,
        allow_inf_nan=False,
        description="实际方位角，0°北、顺时针，360°归一为0°",
    )
    north_reference: NorthReference | None = Field(
        default=None, description="角度参考北：magnetic 或 true；提供角度时必填"
    )

    @model_validator(mode="after")
    def validate_reference(self) -> "DirectionsRequest":
        if self.bearing_degrees is not None and self.north_reference is None:
            raise PydanticCustomError(
                "missing_north_reference",
                "角度输入必须明确 north_reference",
                {"path": "north_reference", "required_with": ["bearing_degrees"]},
            )
        return self


class MingguaRequest(_AwareClockInput):
    input_constraints: ClassVar[tuple[str, ...]] = (
        "effective_birth_year and (birth_date / birth_year+month+day) are mutually exclusive",
    )
    birth_timezone: str = Field(
        default="Asia/Shanghai", description="IANA 时区或 UTC 偏移；用于对应历法边界"
    )
    birth_place: str | None = Field(
        default=None, description="出生地（可选，自动解析时区）"
    )
    birth_date: date | None = Field(
        default=None,
        description="出生日期 YYYY-MM-DD（默认公历；若 birth_calendar='lunar' 则按农历日期自动换算公历）；可改传 birth_year/month/day，与 effective_birth_year 互斥",
    )
    birth_calendar: Literal["solar", "lunar"] | None = Field(
        default=None,
        description="出生日历体系：solar（默认公历）| lunar（农历，自动换算公历年月日）。",
    )
    birth_is_leap_month: bool | None = Field(
        default=None,
        description="农历闰月标志（仅 birth_calendar='lunar' 时有效）。",
    )
    birth_year: Year | None = Field(default=None, ge=1801, le=2199)
    birth_month: StrictInt | None = Field(default=None, ge=1, le=12)
    birth_day: StrictInt | None = Field(default=None, ge=1, le=31)
    birth_hour: StrictInt | None = Field(default=None, ge=0, le=23)
    birth_minute: StrictInt | None = Field(default=None, ge=0, le=59)
    birth_second: StrictInt | None = Field(default=None, ge=0, le=59)
    birth_time: str | None = Field(
        default=None,
        description="出生时刻简写 HH:MM 或 HH:MM:SS（可选；自动补全 birth_hour/minute/second，若同时提供则须一致）。",
    )
    birth_utc_offset: str | None = None
    birth_time_unknown: StrictBool | None = None
    effective_birth_year: Year | None = Field(
        default=None, ge=1800, le=2199, description="已确认换年后的有效生年"
    )
    gender: Literal["male", "female", "unknown"] = Field(
        default="unknown",
        description="传统男女起算法（male/female/unknown）；unknown 时标为 partial 并返回两个候选",
    )
    year_boundary: Literal["lichun", "january_1"] = Field(
        default="lichun", description="命卦换年约定"
    )

    @model_validator(mode="before")
    @classmethod
    def _resolve_lunar_birth(cls, data: object) -> object:
        return expand_prefixed_birth_time(
            resolve_lunar_birth_inputs(data),
            prefix="",
            allow_second_field=True,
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
    def validate_birth(self) -> "MingguaRequest":
        apply_place_location(
            self,
            place_field="birth_place",
            lon_field=None,
            lat_field=None,
            tz_field="birth_timezone",
        )
        ymd_count = sum(
            v is not None for v in (self.birth_year, self.birth_month, self.birth_day)
        )
        if ymd_count not in {0, 3}:
            raise PydanticCustomError(
                "incomplete_birth_date",
                "birth_year、birth_month、birth_day 须同时提供或同时省略",
                {"path": "birth_year"},
            )
        ymd_date: date | None = None
        if ymd_count == 3:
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
            raise PydanticCustomError(
                "conflicting_birth_date",
                "birth_date 与 birth_year/birth_month/birth_day 不一致",
                {"path": "birth_date"},
            )
        if self.birth_date is None and ymd_date is not None:
            self.birth_date = ymd_date
        if self.birth_date is not None and not 1801 <= self.birth_date.year <= 2199:
            raise PydanticCustomError(
                "birth_date_out_of_range",
                "birth_date 支持 1801–2199 年",
                {"path": "birth_date"},
            )
        if self.birth_time_unknown is True and (
            self.birth_hour is not None
            or self.birth_minute is not None
            or self.birth_second is not None
        ):
            raise PydanticCustomError(
                "conflicting_unknown_birth_time",
                "birth_time_unknown=True 时不能同时提供 birth_hour / birth_minute / birth_second",
                {"path": "birth_hour"},
            )
        if self.birth_second is not None and self.birth_minute is None:
            raise PydanticCustomError(
                "birth_second_requires_minute",
                "birth_second 需要显式提供 birth_minute；不能替未知分钟填 0",
                {"path": "birth_minute", "required_with": "birth_second"},
            )
        has_time_fields = any(
            v is not None
            for v in (self.birth_hour, self.birth_minute, self.birth_second)
        )
        if self.effective_birth_year is not None and (
            self.birth_date is not None or has_time_fields
        ):
            raise PydanticCustomError(
                "conflicting_birth_fields",
                "effective_birth_year 与出生日期/时辰字段只能提供一类",
                {"path": "effective_birth_year"},
            )
        if self.birth_hour is not None and self.birth_date is None:
            raise PydanticCustomError(
                "missing_birth_date",
                "提供 birth_hour 时必须同时提供 birth_date 或 birth_year/month/day",
                {"path": "birth_date"},
            )
        resolved_at = self.resolved_birth_at()
        if resolved_at is not None:
            if not datetime_exists(resolved_at):
                raise PydanticCustomError(
                    "nonexistent_local_time",
                    "nonexistent local time：该地区时区不存在此钟时",
                    {"path": "birth_hour"},
                )
            if not 1801 <= resolved_at.year <= 2199:
                raise PydanticCustomError(
                    "birth_date_out_of_range",
                    "出生时刻支持 1801–2199 年",
                    {"path": "birth_year"},
                )
        return self


class Occupant(MingguaRequest):
    subject_id: str | None = Field(
        default=None, min_length=1, max_length=100, description="住户稳定标识"
    )


class House(FengshuiInput):
    object_id: str = Field(default="house", min_length=1, max_length=100)
    sitting_trigram: Trigram | None = Field(
        default=None, description="已确认住宅坐山卦"
    )
    facing_degrees: float | None = Field(
        default=None,
        ge=0,
        le=360,
        allow_inf_nan=False,
        description="宅向角度，0°北顺时针",
    )
    facing_mountain: Mountain | None = Field(
        default=None,
        description="已确认住宅朝向二十四山（未提供 facing_degrees 时可选）",
    )
    bearing_uncertainty_degrees: float | None = Field(
        default=None,
        ge=0,
        le=180,
        allow_inf_nan=False,
        description="宅向测量误差半径（度）",
    )
    north_reference: NorthReference | None = Field(
        default=None, description="参考北：magnetic 或 true；提供角度时默认 magnetic"
    )
    orientation_basis: Basis = "user_confirmed"

    @model_validator(mode="after")
    def bearing_reference(self) -> "House":
        if self.facing_degrees is not None and self.facing_mountain is not None:
            raise PydanticCustomError(
                "conflicting_facing_fields",
                "facing_degrees 与 facing_mountain 不能同时提供",
                {"path": "facing_mountain"},
            )
        if self.bearing_uncertainty_degrees is not None and self.facing_degrees is None:
            raise PydanticCustomError(
                "missing_facing_degrees",
                "宅向误差半径须同时提供 facing_degrees",
                {
                    "path": "bearing_uncertainty_degrees",
                    "required_with": ["facing_degrees"],
                },
            )
        if self.facing_degrees is not None and self.north_reference is None:
            self.north_reference = "magnetic"
        self.check_sitting_trigram(self.bearing_uncertainty_degrees or 0.0)
        return self

    def check_sitting_trigram(self, radius: float) -> None:
        sitting_zh = (
            TRIGRAM_TO_ZH[self.sitting_trigram]
            if self.sitting_trigram is not None
            else None
        )
        if self.facing_degrees is not None and sitting_zh is not None:
            assert self.north_reference is not None
            supported = sitting_support(
                self.facing_degrees, radius, self.north_reference
            )
            if sitting_zh not in {c["sitting_trigram"] for c in supported}:
                raise PydanticCustomError(
                    "sitting_trigram_mismatch",
                    "宅向推导的坐山与 sitting_trigram 不一致",
                    {"path": "sitting_trigram"},
                )
        if self.facing_mountain is not None and sitting_zh is not None:
            derived = sitting_from_mountain(SLUG_TO_MOUNTAIN[self.facing_mountain])[
                "trigram"
            ]
            if sitting_zh != derived:
                raise PydanticCustomError(
                    "sitting_trigram_mismatch",
                    "facing_mountain 推导的坐山与 sitting_trigram 不一致",
                    {"path": "sitting_trigram", "expected": ZH_TO_TRIGRAM[derived]},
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

    object_id: str | None = Field(default=None, min_length=1, max_length=100)
    purpose: Literal["door", "bed", "desk", "stove"]
    location_direction: Direction | None = Field(default=None, description="已确认落宫")
    facing_direction: Direction | None = Field(default=None, description="已确认朝向")
    facing_role: (
        Literal["door_facing", "headboard", "desk_facing", "fire_mouth"] | None
    ) = None
    subject_id: str | None = None
    subject_ids: list[str] | None = Field(default=None, min_length=1, max_length=50)
    is_primary: bool | None = Field(
        default=None,
        description="同用途多处安置（多扇门/多张床/多灶）时标记唯一主门/主卧/主灶，用于三要选主。",
    )
    observation_basis: Basis = "user_confirmed"

    def applies_to_occupant(self, subject_id: str) -> bool:
        if self.subject_ids is not None:
            return subject_id in self.subject_ids
        return self.subject_id is None or self.subject_id == subject_id

    @model_validator(mode="after")
    def facing_semantics(self) -> "Placement":
        if self.subject_id is not None and self.subject_ids is not None:
            raise PydanticCustomError(
                "conflicting_subject_fields",
                "subject_id 和 subject_ids 只能提供一项",
                {"path": "subject_ids"},
            )
        if self.subject_ids is not None and len(set(self.subject_ids)) != len(
            self.subject_ids
        ):
            raise PydanticCustomError(
                "duplicate_subject_ids",
                "对象共用住户 subject_ids 必须唯一",
                {"path": "subject_ids"},
            )
        if self.location_direction is None and self.facing_direction is None:
            raise PydanticCustomError(
                "missing_placement_direction",
                "布局对象至少提供位置或朝向",
                {"path": "location_direction"},
            )
        if self.facing_direction is None and self.facing_role is not None:
            raise PydanticCustomError(
                "missing_facing_direction",
                "无 facing_direction 时不得单独提供 facing_role",
                {"path": "facing_role", "required_with": ["facing_direction"]},
            )
        expected_role = PLACEMENT_FACING_ROLES[self.purpose]
        if self.facing_direction is not None and self.facing_role is None:
            self.facing_role = expected_role
        if self.facing_role is not None and self.facing_role != expected_role:
            raise PydanticCustomError(
                "facing_role_mismatch",
                "facing_role 与 purpose 不匹配",
                {"path": "facing_role", "expected": expected_role},
            )
        return self


def _next_auto_id(prefix: str, used: set[str]) -> str:
    idx = 1
    while f"{prefix}_{idx}" in used:
        idx += 1
    candidate = f"{prefix}_{idx}"
    used.add(candidate)
    return candidate


class BazhaiRequest(FengshuiInput):
    house: House | None = None
    occupants: list[Occupant] = Field(default_factory=list, max_length=50)
    placements: list[Placement] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def unique_ids(self) -> "BazhaiRequest":
        if self.house is not None:
            self.house.check_sitting_trigram(
                self.house.bearing_uncertainty_degrees or 0
            )
        used_subjects = {
            o.subject_id for o in self.occupants if o.subject_id is not None
        }
        if self.house is not None:
            used_subjects.add(self.house.object_id)
        ids: list[str] = []
        for o in self.occupants:
            sid = o.subject_id
            if sid is None:
                sid = _next_auto_id("occupant", used_subjects)
                o.subject_id = sid
            ids.append(sid)

        used_objects = {p.object_id for p in self.placements if p.object_id is not None}
        if self.house is not None:
            used_objects.add(self.house.object_id)
        objects: list[str] = []
        for p in self.placements:
            oid = p.object_id
            if oid is None:
                oid = _next_auto_id("placement", used_objects)
                p.object_id = oid
            objects.append(oid)
        if len(set(ids)) != len(ids):
            raise PydanticCustomError(
                "duplicate_object_ids",
                "住户及布局对象 ID 必须分别唯一",
                {"path": "occupants"},
            )
        if len(set(objects)) != len(objects):
            raise PydanticCustomError(
                "duplicate_object_ids",
                "住户及布局对象 ID 必须分别唯一",
                {"path": "placements"},
            )
        if self.house is not None and self.house.object_id in ids:
            raise PydanticCustomError(
                "duplicate_object_ids",
                "住宅 ID 不得与住户 ID 重复",
                {"path": "occupants"},
            )
        if self.house is not None and self.house.object_id in objects:
            raise PydanticCustomError(
                "duplicate_object_ids",
                "布局对象 ID 不得与住宅 ID 重复",
                {"path": "placements"},
            )
        known_subjects = set(ids)
        if any(
            ref not in known_subjects
            for p in self.placements
            for ref in (
                p.subject_ids
                if p.subject_ids is not None
                else [p.subject_id] if p.subject_id is not None else []
            )
        ):
            raise PydanticCustomError(
                "unknown_subject_reference",
                "布局对象引用了未提供的住户",
                {"path": "placements", "available": sorted(known_subjects)},
            )
        return self


class EnvironmentFeature(FengshuiInput):
    object_id: str | None = Field(default=None, min_length=1, max_length=100)
    direction: Direction | None = Field(default=None, description="已确认八宫方位")
    mountain: Mountain | None = Field(default=None, description="已确认二十四山位")
    classification: Literal["sand", "water", "mixed", "unknown"]
    classification_basis: Basis = "user_confirmed"
    evidence: str | None = Field(
        default=None, min_length=1, max_length=1000, pattern=r"\S"
    )
    label: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def resolve_sector_and_mountain(self) -> "EnvironmentFeature":
        if self.direction is None and self.mountain is None:
            raise PydanticCustomError(
                "missing_feature_direction",
                "环境特征须提供 direction 或 mountain",
                {"path": "direction"},
            )
        if self.mountain is not None:
            m_dir: Direction = MOUNTAIN_BY_NAME[SLUG_TO_MOUNTAIN[self.mountain]][
                "direction"
            ]
            if self.direction is not None and self.direction != m_dir:
                raise PydanticCustomError(
                    "direction_mountain_mismatch",
                    "mountain {mountain} 属 {expected} 宫，与 direction={actual} 冲突",
                    {
                        "path": "direction",
                        "mountain": self.mountain,
                        "expected": m_dir,
                        "actual": self.direction,
                    },
                )
            self.direction = m_dir
        return self


def _assign_feature_ids(features: list[EnvironmentFeature]) -> list[str]:
    used = {f.object_id for f in features if f.object_id is not None}
    ids: list[str] = []
    for f in features:
        oid = f.object_id
        if oid is None:
            oid = _next_auto_id("feature", used)
            f.object_id = oid
        ids.append(oid)
    return ids


class JinsuoRequest(FengshuiInput):
    features: list[EnvironmentFeature] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def unique_features(self) -> "JinsuoRequest":
        ids = _assign_feature_ids(self.features)
        if len(set(ids)) != len(ids):
            raise PydanticCustomError(
                "duplicate_feature_ids",
                "环境特征 object_id 必须唯一",
                {"path": "features"},
            )
        return self


class AnnualRequest(TimeWindowMixin, TimeInput):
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

    effective_year: Year | None = Field(default=None, ge=1800, le=2199)
    analysis_datetime: datetime | None = None

    @model_validator(mode="after")
    def validate_query(self) -> "AnnualRequest":
        if self.effective_year is not None and self.analysis_datetime is not None:
            raise PydanticCustomError(
                "conflicting_year_query",
                "effective_year 与 analysis_datetime 不能同时提供",
                {"path": "analysis_datetime"},
            )
        if self.analysis_datetime is not None:
            if (
                self.analysis_datetime.tzinfo is None
                or self.analysis_datetime.utcoffset() is None
            ):
                raise PydanticCustomError(
                    "naive_analysis_datetime",
                    "analysis_datetime 必须包含时区",
                    {"path": "analysis_datetime"},
                )
            if not 1801 <= self.analysis_datetime.year <= 2199:
                raise PydanticCustomError(
                    "analysis_datetime_out_of_range",
                    "analysis_datetime 支持 1801–2199 年",
                    {"path": "analysis_datetime"},
                )
        return self


class MonthlyRequest(TimeWindowMixin, TimeInput):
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
        default=None, description="含时区的查询时刻；按十二节换月、同时计算日/时紫白"
    )
    effective_year: StrictInt | None = Field(default=None, ge=1800, le=2199)
    solar_month_number: StrictInt | None = Field(default=None, ge=1, le=12)
    hourly_dun_rule: Literal["nearest_jiazi", "solstice_split"] = Field(
        default="nearest_jiazi",
        description="时家紫白阴阳遁交界口径：nearest_jiazi（默认沿用日紫白近冬夏至甲子）或 solstice_split（按冬至/夏至精确交节时刻换遁）。",
    )

    @model_validator(mode="after")
    def selected_month_clock(self) -> "MonthlyRequest":
        if (self.effective_year is None) != (self.solar_month_number is None):
            missing = (
                "effective_year"
                if self.effective_year is None
                else "solar_month_number"
            )
            present = (
                "solar_month_number"
                if self.effective_year is None
                else "effective_year"
            )
            raise PydanticCustomError(
                "incomplete_solar_month",
                "effective_year与solar_month_number必须成对",
                {"path": missing, "required_with": [present]},
            )
        if self.analysis_datetime is not None:
            if self.effective_year is not None:
                raise PydanticCustomError(
                    "conflicting_month_query",
                    "analysis_datetime与已确认有效年/节月不能同时提供",
                    {"path": "analysis_datetime"},
                )
            if (
                self.analysis_datetime.tzinfo is None
                or self.analysis_datetime.utcoffset() is None
            ):
                raise PydanticCustomError(
                    "naive_analysis_datetime",
                    "analysis_datetime必须包含时区",
                    {"path": "analysis_datetime"},
                )
            if not 1801 <= self.analysis_datetime.year <= 2199:
                raise PydanticCustomError(
                    "analysis_datetime_out_of_range",
                    "analysis_datetime支持1801–2199年",
                    {"path": "analysis_datetime"},
                )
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
    evidence: str | None = Field(
        default=None, min_length=1, max_length=2000, pattern=r"\S"
    )
    period_number: int | None = Field(default=None, ge=1, le=9)
    event_year: int | None = Field(default=None, ge=1800, le=2199)
    event_at: datetime | None = None
    qualifies_for_period_reset: bool | None = None

    @model_validator(mode="after")
    def selected_event(self) -> "HousePeriod":
        if (
            sum(
                x is not None
                for x in (self.period_number, self.event_year, self.event_at)
            )
            != 1
        ):
            raise PydanticCustomError(
                "invalid_period_selection",
                "定运需且仅需 period_number、event_year、event_at 之一",
                {"path": "period_number"},
            )
        if self.basis is None:
            self.basis = (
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
            raise PydanticCustomError(
                "missing_period_number",
                "expert_confirmed 必须显式确认 period_number",
                {"path": "period_number"},
            )
        if self.basis == "confirmed_major_renovation":
            if self.qualifies_for_period_reset is None:
                self.qualifies_for_period_reset = True
            elif self.qualifies_for_period_reset is not True:
                raise PydanticCustomError(
                    "invalid_period_reset",
                    "大修换运须明确 qualifies_for_period_reset=true",
                    {"path": "qualifies_for_period_reset", "expected": True},
                )
        elif self.qualifies_for_period_reset is not None:
            raise PydanticCustomError(
                "unexpected_period_reset",
                "qualifies_for_period_reset 仅用于已确认的大修换运",
                {"path": "qualifies_for_period_reset"},
            )
        return self


class CityGateObservation(FengshuiInput):
    mountain: Mountain
    observation_basis: Literal["measured", "user_confirmed", "image_observed"] = (
        "user_confirmed"
    )
    evidence: str | None = Field(
        default=None, min_length=1, max_length=2000, pattern=r"\S"
    )
    water_present: StrictBool | None = None
    multiple_openings_present: StrictBool | None = None
    encircling_form_present: StrictBool | None = None
    sole_opening_with_water: StrictBool | None = None
    three_way_water_junction_present: StrictBool | None = None
    water_reflects_towards_site: StrictBool | None = None

    @model_validator(mode="after")
    def coherent_observation(self) -> "CityGateObservation":
        fields = (
            "water_present",
            "multiple_openings_present",
            "encircling_form_present",
            "sole_opening_with_water",
            "three_way_water_junction_present",
            "water_reflects_towards_site",
        )
        if not any(getattr(self, k) is not None for k in fields):
            raise PydanticCustomError(
                "empty_city_gate_observation",
                "城门观察须至少提供一项明确形势事实",
                {"path": "water_present"},
            )
        if self.water_present is False and any(
            getattr(self, k) is True
            for k in (
                "sole_opening_with_water",
                "three_way_water_junction_present",
                "water_reflects_towards_site",
            )
        ):
            raise PydanticCustomError(
                "conflicting_water_observation",
                "无水与明确水口/三叉水/水光事实不得冲突",
                {"path": "water_present"},
            )
        if (
            self.sole_opening_with_water is True
            and self.multiple_openings_present is True
        ):
            raise PydanticCustomError(
                "conflicting_opening_observation",
                "唯一缺口与多个缺口不得同时为真",
                {"path": "sole_opening_with_water"},
            )
        return self


class CityGateRequest(FengshuiInput):
    reference_period_number: StrictInt | None = Field(default=None, ge=1, le=9)
    period_evidence: str | None = Field(
        default=None, min_length=1, max_length=2000, pattern=r"\S"
    )
    observations: list[CityGateObservation] = Field(default_factory=list, max_length=24)

    @model_validator(mode="after")
    def unique_mountains(self) -> "CityGateRequest":
        values = [o.mountain for o in self.observations]
        if len(values) != len(set(values)):
            raise PydanticCustomError(
                "duplicate_city_gate_mountains",
                "同一城门山位不可重复",
                {"path": "observations"},
            )
        return self


class LingzhengObservation(FengshuiInput):
    direction: Direction
    high_solid_terrain_present: StrictBool | None = None
    low_lying_terrain_present: StrictBool | None = None
    river_water_present: StrictBool | None = None
    observation_basis: Literal["measured", "user_confirmed", "image_observed"] = (
        "user_confirmed"
    )
    evidence: str | None = Field(
        default=None, min_length=1, max_length=1000, pattern=r"\S"
    )

    @model_validator(mode="after")
    def observed_facts(self) -> "LingzhengObservation":
        if all(
            getattr(self, name) is None
            for name in (
                "high_solid_terrain_present",
                "low_lying_terrain_present",
                "river_water_present",
            )
        ):
            raise PydanticCustomError(
                "empty_lingzheng_observation",
                "零正形势须至少有一项明确存在或不存在的事实",
                {"path": "high_solid_terrain_present"},
            )
        return self


class FixedLingzhengRequest(FengshuiInput):
    five_period_half: Literal["first_decade", "second_decade"] | None = None
    half_evidence: str | None = Field(
        default=None, min_length=1, max_length=1000, pattern=r"\S"
    )
    observations: list[LingzhengObservation] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def explicit_half_and_unique_directions(self) -> "FixedLingzhengRequest":
        if self.five_period_half is None and self.half_evidence is not None:
            raise PydanticCustomError(
                "missing_five_period_half",
                "未指定五运分段时不得单独提供 half_evidence",
                {"path": "half_evidence", "required_with": ["five_period_half"]},
            )
        if len({o.direction for o in self.observations}) != len(self.observations):
            raise PydanticCustomError(
                "duplicate_lingzheng_directions",
                "零正外局同一方向不可重复",
                {"path": "observations"},
            )
        return self


class ExternalFormObservation(FengshuiInput):
    direction: Direction
    mountain_present: StrictBool | None = None
    water_present: StrictBool | None = None
    observation_basis: Literal["measured", "user_confirmed", "image_observed"] = (
        "user_confirmed"
    )
    evidence: str | None = Field(
        default=None, min_length=1, max_length=1000, pattern=r"\S"
    )

    @model_validator(mode="after")
    def explicit_observation(self) -> "ExternalFormObservation":
        if self.mountain_present is None and self.water_present is None:
            raise PydanticCustomError(
                "empty_external_form_observation",
                "外局须至少明确山形或水形的一项观察",
                {"path": "mountain_present"},
            )
        return self


class XuankongInterpretationRequest(FengshuiInput):
    fixed_lingzheng: FixedLingzhengRequest | None = None
    current_period_number: StrictInt | None = Field(default=None, ge=1, le=9)
    period_evidence: str | None = Field(
        default=None, min_length=1, max_length=1000, pattern=r"\S"
    )
    external_forms: list[ExternalFormObservation] = Field(
        default_factory=list, max_length=8
    )

    @model_validator(mode="after")
    def distinct_confirmed_facts(self) -> "XuankongInterpretationRequest":
        if self.fixed_lingzheng is not None:
            if (
                self.fixed_lingzheng.five_period_half is not None
                and self.current_period_number is not None
                and self.current_period_number != 5
            ):
                raise PydanticCustomError(
                    "invalid_five_period_half",
                    "零正五运分段仅可用于明确评价五运",
                    {"path": "fixed_lingzheng"},
                )
            old_water = {o.direction: o.water_present for o in self.external_forms}
            for obs in self.fixed_lingzheng.observations:
                if (
                    obs.river_water_present is True
                    and old_water.get(obs.direction) is False
                ):
                    raise PydanticCustomError(
                        "conflicting_water_observation",
                        "同一全宅方向的有水事实不能在飞星与固定零正观察中冲突",
                        {"path": "fixed_lingzheng"},
                    )
        directions = [o.direction for o in self.external_forms]
        if len(set(directions)) != len(directions):
            raise PydanticCustomError(
                "duplicate_external_form_directions",
                "同一全宅外局方向不能重复",
                {"path": "external_forms"},
            )
        return self


class XuankongRequest(FengshuiInput):
    house: House | None = None
    period: HousePeriod | None = None
    current_period_number: StrictInt | None = Field(
        default=None, ge=1, le=9, description="可选当前评价运，计算当令分布与令星入囚"
    )
    interpretation: XuankongInterpretationRequest | None = None
    city_gate: CityGateRequest | None = None

    @model_validator(mode="after")
    def magnetic_reference(self) -> "XuankongRequest":
        if (
            self.house is not None
            and self.house.bearing_uncertainty_degrees is not None
        ):
            if self.house.bearing_uncertainty_degrees > 7.5:
                raise PydanticCustomError(
                    "bearing_uncertainty_too_large",
                    "本玄空版本的宅向误差半径最多支持7.5度",
                    {"path": "house.bearing_uncertainty_degrees", "le": 7.5},
                )
        if self.house is not None:
            self.house.check_sitting_trigram(self.effective_bearing_uncertainty)
        if self.house is not None and (
            (
                self.house.facing_degrees is not None
                and self.house.north_reference != "magnetic"
            )
            or (
                self.house.facing_mountain is not None
                and self.house.north_reference == "true"
            )
        ):
            raise PydanticCustomError(
                "invalid_north_reference",
                "本玄空版本使用磁北宅向；真北需先完成磁偏角校正",
                {"path": "house.north_reference", "expected": "magnetic"},
            )
        if (
            self.current_period_number is not None
            and self.interpretation is not None
            and self.interpretation.current_period_number is not None
            and self.current_period_number != self.interpretation.current_period_number
        ):
            raise PydanticCustomError(
                "conflicting_period_number",
                "current_period_number 与 interpretation.current_period_number 不一致",
                {"path": "current_period_number"},
            )
        if self.current_period_number is not None:
            if (
                self.interpretation is not None
                and self.interpretation.current_period_number is None
            ):
                self.interpretation.current_period_number = self.current_period_number
            if (
                self.city_gate is not None
                and self.city_gate.reference_period_number is None
            ):
                self.city_gate.reference_period_number = self.current_period_number
        if (
            self.interpretation is not None
            and self.interpretation.fixed_lingzheng is not None
            and self.interpretation.fixed_lingzheng.five_period_half is not None
            and self.interpretation.current_period_number is not None
            and self.interpretation.current_period_number != 5
        ):
            raise PydanticCustomError(
                "invalid_five_period_half",
                "零正五运分段仅可用于明确评价五运",
                {"path": "interpretation.fixed_lingzheng"},
            )
        return self

    @property
    def effective_bearing_uncertainty(self) -> float:
        if (
            self.house is not None
            and self.house.bearing_uncertainty_degrees is not None
        ):
            return self.house.bearing_uncertainty_degrees
        return 0.0


class FlyingStarsRequest(TimeWindowMixin, TimeInput):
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
        description=(
            "飞星分析模式：annual（流年紫白飞星与岁煞）、"
            "monthly（流月及可选日/时紫白飞星）或 house_chart（中州派玄空宅盘）"
        )
    )
    effective_year: Year | None = Field(default=None, ge=1800, le=2199)
    analysis_datetime: datetime | None = Field(
        default=None,
        description="含时区的查询时刻；annual 按立春定年，monthly 按十二节换月并同时计算日/时紫白",
    )
    solar_month_number: StrictInt | None = Field(default=None, ge=1, le=12)
    hourly_dun_rule: Literal["nearest_jiazi", "solstice_split"] = Field(
        default="nearest_jiazi",
        description="时家紫白阴阳遁交界口径（仅 scope='monthly' 生效）：nearest_jiazi 或 solstice_split。",
    )
    house: House | None = None
    period: HousePeriod | None = None
    current_period_number: StrictInt | None = Field(
        default=None,
        ge=1,
        le=9,
        description="可选当前评价运（仅 scope='house_chart' 生效），计算当令分布与令星入囚",
    )
    interpretation: XuankongInterpretationRequest | None = None
    city_gate: CityGateRequest | None = None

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

    @model_validator(mode="after")
    def validate_scope_inputs(self) -> "FlyingStarsRequest":
        house_chart_fields = (
            "house",
            "period",
            "current_period_number",
            "interpretation",
            "city_gate",
        )
        monthly_only_fields = ("solar_month_number", "hourly_dun_rule")
        annual_monthly_fields = (
            "effective_year",
            "analysis_datetime",
            "analysis_timezone",
            "window_start",
            "window_end",
        )
        if self.scope != "house_chart":
            for field_name in house_chart_fields:
                if (
                    field_name in self.model_fields_set
                    or getattr(self, field_name) is not None
                ):
                    raise PydanticCustomError(
                        "invalid_mode_parameters",
                        f"{field_name} 仅可用于 scope='house_chart'",
                        {"path": field_name},
                    )
        else:
            for field_name in annual_monthly_fields:
                if field_name in self.model_fields_set or (
                    field_name != "analysis_timezone"
                    and getattr(self, field_name) is not None
                ):
                    raise PydanticCustomError(
                        "invalid_mode_parameters",
                        f"{field_name} 仅可用于 scope='annual' 或 'monthly'",
                        {"path": field_name},
                    )
        if self.scope != "monthly":
            for field_name in monthly_only_fields:
                if field_name in self.model_fields_set or (
                    field_name == "solar_month_number"
                    and self.solar_month_number is not None
                ):
                    raise PydanticCustomError(
                        "invalid_mode_parameters",
                        f"{field_name} 仅可用于 scope='monthly'",
                        {"path": field_name},
                    )

        if self.scope == "annual":
            AnnualRequest(
                effective_year=self.effective_year,
                analysis_datetime=self.analysis_datetime,
                analysis_timezone=self.analysis_timezone,
                window_start=self.window_start,
                window_end=self.window_end,
            )
        elif self.scope == "monthly":
            MonthlyRequest(
                effective_year=self.effective_year,
                analysis_datetime=self.analysis_datetime,
                analysis_timezone=self.analysis_timezone,
                solar_month_number=self.solar_month_number,
                hourly_dun_rule=self.hourly_dun_rule,
                window_start=self.window_start,
                window_end=self.window_end,
            )
        else:
            xuankong_req = XuankongRequest(
                house=self.house,
                period=self.period,
                current_period_number=self.current_period_number,
                interpretation=self.interpretation,
                city_gate=self.city_gate,
            )
            self.house = xuankong_req.house
            self.period = xuankong_req.period
            self.interpretation = xuankong_req.interpretation
            self.city_gate = xuankong_req.city_gate
        return self

    def to_annual_request(self) -> AnnualRequest:
        return AnnualRequest(
            effective_year=self.effective_year,
            analysis_datetime=self.analysis_datetime,
            analysis_timezone=self.analysis_timezone,
            window_start=self.window_start,
            window_end=self.window_end,
        )

    def to_monthly_request(self) -> MonthlyRequest:
        return MonthlyRequest(
            effective_year=self.effective_year,
            analysis_datetime=self.analysis_datetime,
            analysis_timezone=self.analysis_timezone,
            solar_month_number=self.solar_month_number,
            hourly_dun_rule=self.hourly_dun_rule,
            window_start=self.window_start,
            window_end=self.window_end,
        )

    def to_xuankong_request(self) -> XuankongRequest:
        return XuankongRequest(
            house=self.house,
            period=self.period,
            current_period_number=self.current_period_number,
            interpretation=self.interpretation,
            city_gate=self.city_gate,
        )


class FengshuiSchoolAnalysisRequest(FengshuiInput):
    """Unified request model for Bazhai (八宅) and Jinsuo Yuguan (金锁玉关)."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "school='bazhai' forbids features; school='jinsuo' forbids house/occupants/placements",
    )

    school: Literal["bazhai", "jinsuo"] = Field(
        description="风水单派选择：bazhai（八宅坐山宅盘、住户命卦与阳宅三要）或 jinsuo（金锁玉关二十四山砂水偏好与特征判定）"
    )
    house: House | None = None
    occupants: list[Occupant] = Field(default_factory=list, max_length=50)
    placements: list[Placement] = Field(default_factory=list, max_length=200)
    features: list[EnvironmentFeature] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def validate_school_inputs(self) -> "FengshuiSchoolAnalysisRequest":
        if self.school == "bazhai":
            if "features" in self.model_fields_set or self.features:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    "features 仅可用于 school='jinsuo'",
                    {"path": "features"},
                )
            req = BazhaiRequest(
                house=self.house,
                occupants=self.occupants,
                placements=self.placements,
            )
            self.house = req.house
            self.occupants = req.occupants
            self.placements = req.placements
        else:
            for field_name in ("house", "occupants", "placements"):
                value = getattr(self, field_name)
                if field_name in self.model_fields_set or (
                    value is not None and value != []
                ):
                    raise PydanticCustomError(
                        "invalid_mode_parameters",
                        f"{field_name} 仅可用于 school='bazhai'",
                        {"path": field_name},
                    )
            jreq = JinsuoRequest(features=self.features)
            self.features = jreq.features
        return self

    def to_bazhai_request(self) -> BazhaiRequest:
        return BazhaiRequest(
            house=self.house,
            occupants=self.occupants,
            placements=self.placements,
        )

    def to_jinsuo_request(self) -> JinsuoRequest:
        return JinsuoRequest(features=self.features)


class AssessRequest(BazhaiRequest):
    """Multi-layer assessment decoupled from AnnualRequest mutual exclusion."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "built_year and period_number are mutually exclusive with each other and with xuankong.period",
    )

    features: list[EnvironmentFeature] = Field(default_factory=list, max_length=500)
    effective_year: Year | None = Field(
        default=None,
        ge=1800,
        le=2199,
        description="显式有效年覆盖（可与 analysis_datetime 并用）",
    )
    analysis_datetime: datetime | None = Field(
        default=None, description="含时区查询时刻，用于月/日/时紫白及默认年星"
    )
    analysis_timezone: str = Field(default="Asia/Shanghai")
    built_year: Year | None = Field(
        default=None,
        ge=1800,
        le=2199,
        description="住宅建成或换运有效年份（扁平简写，等效于 xuankong.period.event_year）",
    )
    period_number: int | None = Field(
        default=None,
        ge=1,
        le=9,
        description="住宅元运 1–9（扁平简写，等效于 xuankong.period.period_number）",
    )
    methods: list[Method] | None = None
    xuankong: XuankongRequest | None = None
    monthly: MonthlyRequest | None = None

    @model_validator(mode="before")
    @classmethod
    def _inherit_parent_timezone(cls, data: Any) -> Any:
        if isinstance(data, Mapping):
            parent_tz = data.get("analysis_timezone")
            monthly = data.get("monthly")
            if (
                isinstance(parent_tz, str)
                and parent_tz.strip()
                and isinstance(monthly, Mapping)
                and "analysis_timezone" not in monthly
            ):
                try:
                    parse_timezone_name(parent_tz)
                except (ParameterError, ValueError):
                    return data
                updated = dict(data)
                updated["monthly"] = {**monthly, "analysis_timezone": parent_tz}
                return updated
        return data

    @field_validator("analysis_timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        parse_timezone_name(value)
        return value

    @field_validator("analysis_datetime")
    @classmethod
    def valid_query_clock(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            if value.utcoffset() is not None:
                if not datetime_exists(value):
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
        selected: list[Method] = []
        if (
            self.xuankong is not None
            or self.built_year is not None
            or self.period_number is not None
        ):
            selected.append("xuankong_natal")
        if self.effective_year is not None or self.analysis_datetime is not None:
            selected.append("annual_stars")
        if self.monthly is not None or self.analysis_datetime is not None:
            selected.append("monthly_stars")
        if self.features:
            selected.append("jinsuo")
        if self.house is not None or self.occupants:
            selected.append("bazhai")
        return selected

    def _inferred_current_period(self) -> int | None:
        if self.effective_year is not None:
            return ((self.effective_year - 1864) // 20) % 9 + 1
        if self.analysis_datetime is not None:
            ctx = year_context(
                None,
                self.analysis_datetime,
                self.analysis_timezone,
                resolve_interval=False,
            )
            raw_years = (
                ctx["candidate_effective_years"]
                if ctx.get("effective_year_status") == "requires_confirmation"
                else (
                    [ctx["effective_year"]]
                    if isinstance(ctx.get("effective_year"), int)
                    else []
                )
            )
            years = [yr for yr in raw_years if isinstance(yr, int)]
            periods = {((yr - 1864) // 20) % 9 + 1 for yr in years}
            if len(periods) == 1:
                return next(iter(periods))
        return None

    @model_validator(mode="after")
    def validate_layers(self) -> "AssessRequest":
        if self.built_year is not None and self.period_number is not None:
            raise PydanticCustomError(
                "conflicting_period_fields",
                "built_year 与 period_number 不能同时提供",
                {"path": "period_number"},
            )
        if not self.selected_methods:
            raise PydanticCustomError(
                "missing_methods",
                "至少选择一层计算",
                {"path": "methods"},
            )
        if len(set(self.selected_methods)) != len(self.selected_methods):
            raise PydanticCustomError(
                "duplicate_methods",
                "methods 不得重复",
                {"path": "methods"},
            )
        _assign_feature_ids(self.features)
        JinsuoRequest(features=self.features)
        flat_period: HousePeriod | None = None
        if self.built_year is not None or self.period_number is not None:
            if self.xuankong is not None and self.xuankong.period is not None:
                raise PydanticCustomError(
                    "conflicting_period_fields",
                    "顶层 built_year/period_number 不能与 xuankong.period 同时提供",
                    {
                        "path": (
                            "built_year"
                            if self.built_year is not None
                            else "period_number"
                        )
                    },
                )
            flat_period = HousePeriod(
                event_year=self.built_year,
                period_number=self.period_number,
                analysis_timezone=self.analysis_timezone,
            )
        if (
            self.xuankong is not None or flat_period is not None
        ) and "xuankong_natal" not in self.selected_methods:
            raise PydanticCustomError(
                "missing_xuankong_method",
                "提供 xuankong/built_year/period_number 时须在 methods 中选择 xuankong_natal",
                {"path": "methods"},
            )
        if self.monthly is not None:
            monthly_updates: dict[str, Any] = {}
            if "analysis_timezone" not in self.monthly.model_fields_set:
                monthly_updates["analysis_timezone"] = self.analysis_timezone
            if (
                self.analysis_datetime is not None
                and self.monthly.analysis_datetime is None
                and self.monthly.effective_year is None
                and self.monthly.solar_month_number is None
            ):
                monthly_updates["analysis_datetime"] = self.analysis_datetime
            if monthly_updates:
                merged_monthly = self.monthly.model_dump(exclude_none=True)
                merged_monthly.update(monthly_updates)
                self.monthly = MonthlyRequest.model_validate(merged_monthly)
        if "xuankong_natal" in self.selected_methods:
            natal = self.xuankong or XuankongRequest()
            natal_period_data: dict[str, Any] | None = None
            if natal.period is not None:
                natal_period_data = natal.period.model_dump()
                if "analysis_timezone" not in natal.period.model_fields_set:
                    natal_period_data["analysis_timezone"] = self.analysis_timezone
            elif flat_period is not None:
                natal_period_data = flat_period.model_dump()
            if self.house is not None and natal.house is not None:
                if self.house.model_dump() != natal.house.model_dump():
                    raise PydanticCustomError(
                        "conflicting_house",
                        "合参顶层 house 与 xuankong.house 必须一致",
                        {"path": "xuankong.house"},
                    )
            inferred_period = self._inferred_current_period()
            current_period = natal.current_period_number
            if current_period is None and inferred_period is not None:
                if (
                    natal.interpretation is None
                    or natal.interpretation.current_period_number is None
                ):
                    current_period = inferred_period
            city_gate_data = (
                natal.city_gate.model_dump() if natal.city_gate is not None else None
            )
            if (
                city_gate_data is not None
                and city_gate_data["reference_period_number"] is None
                and (current_period or inferred_period) is not None
            ):
                city_gate_data["reference_period_number"] = (
                    current_period or inferred_period
                )
            resolved_natal = XuankongRequest.model_validate(
                {
                    **natal.model_dump(),
                    "house": natal.house or self.house,
                    "period": natal_period_data,
                    "current_period_number": current_period,
                    "city_gate": city_gate_data,
                }
            )
            if self.xuankong is not None or flat_period is not None:
                self.xuankong = resolved_natal
        return self


# --- Per-Tool Projection-Compatible Output Models (<6 KB schemas) ---


class Coverage(PartialOutput):
    implemented_layers: list[str] | None = None
    missing_inputs: list[str] | None = None
    unavailable_layers: list[str] | None = None
    not_requested_layers: list[str] | None = None
    requested_analysis_status: str | None = None


class GeomagneticUncertainty(PartialOutput):
    status: Annotated[Literal["available", "unavailable"] | None, FULL_FACT] = None
    unavailable_reason: (
        Literal[
            "model_uncertainty_not_provided",
            "outside_wgs84_ellipsoid_surface",
            "zero_horizontal_intensity",
        ]
        | None
    ) = None
    interpretation: (
        Literal["one_sigma_at_wgs84_ellipsoid_surface_not_hard_bound"] | None
    ) = None
    model_basis: Literal["wmm2025_global_surface_error_formula"] | None = None
    declination_degrees: float | None = Field(
        default=None,
        ge=0.0,
        allow_inf_nan=False,
        description="NOAA NCEI WMM2025 技术报告 §3.4 式 (43) 的偏角一倍标准差（°），适用于 WGS84 椭球高 0 km。",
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


class DirectionsLayer(PartialOutput):
    status: Literal["complete", "partial"] | None = None
    directions: dict[str, Object] | None = None
    bearing: Object | None = None
    geomagnetic_reference: GeomagneticResult | None = None
    missing_inputs: list[str] | None = None


class MingguaLayer(PartialOutput):
    status: Literal["complete", "partial"] | None = None
    subject_id: str | None = None
    time_context: Object | None = None
    candidates: list[Object] | None = None
    missing_inputs: list[str] | None = None


class BazhaiLayer(PartialOutput):
    status: Literal["complete", "partial"] | None = None
    house: Object | None = None
    house_candidates: list[Object] | None = None
    house_orientation_context: Object | None = None
    occupants: list[MingguaLayer] | None = None
    placement_findings: list[Object] | None = None
    yangzhai_sanyao: Object | None = None
    missing_inputs: list[str] | None = None


class JinsuoLayer(PartialOutput):
    status: Literal["complete", "partial"] | None = None
    twenty_four_mountains: dict[str, Object] | None = None
    feature_findings: list[Object] | None = None
    palace_summary: Object | None = None
    missing_inputs: list[str] | None = None


class AnnualStarsLayer(PartialOutput):
    status: Literal["complete", "partial"] | None = None
    effective_year: int | None = None
    time_context: Object | None = None
    center_star_number: int | None = None
    palaces: dict[str, Object] | None = None
    periods: list[Object] | None = None
    annual_afflictions: Object | None = None
    flight_path: list[str] | None = None
    current_period: Object | None = None
    window_matched: bool | None = None
    missing_inputs: list[str] | None = None


class MonthlyStarsLayer(PartialOutput):
    status: Literal["complete", "partial"] | None = None
    time_context: Object | None = None
    year_branch: str | None = None
    year_group: Object | None = None
    center_star_number: int | None = None
    palaces: dict[str, Object] | None = None
    periods: list[Object] | None = None
    daily_stars: Object | None = None
    hourly_stars: Object | None = None
    flight_path: list[str] | None = None
    window_matched: bool | None = None
    missing_inputs: list[str] | None = None


class XuankongLayer(PartialOutput):
    status: Literal["complete", "partial"] | None = None
    school: str | None = None
    subject_id: str | None = None
    period_context: Object | None = None
    orientation_context: Object | None = None
    candidates: list[Object] | None = None
    interpretation: Object | None = None
    city_gate_analysis: Object | None = None
    missing_inputs: list[str] | None = None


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
    status: Annotated[Literal["complete", "partial"] | None, FULL_FACT] = None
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
    def require_declared_layers(self, info: ValidationInfo) -> "FengshuiOutput":
        if info.context and info.context.get("full_result") and self.coverage:
            layers_map = (
                self.layers.model_dump(exclude_none=True)
                if isinstance(self.layers, BaseModel)
                else (self.layers or {})
            )
            actual = {n for n, v in layers_map.items() if v is not None}
            if set(self.coverage.implemented_layers or []) - actual:
                raise ValueError("完整风水结果缺少已声明计算的图层")
        return self
