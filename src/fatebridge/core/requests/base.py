"""Request contracts for base."""

from __future__ import annotations

import types
from datetime import datetime
from typing import Annotated, Literal, Union, get_args, get_origin

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_core import InitErrorDetails, PydanticCustomError

from fatebridge.core.civil_calendar import gregorian_date
from fatebridge.core.consultation_policy import POLICY_ID, restricted_intent_path
from fatebridge.core.time_window import TimeWindowMixin as TimeWindowMixin
from fatebridge.core.western_clock_origin import event_wall_datetime
from fatebridge.utils.house_systems import (
    GAUQUELIN_UNSUPPORTED_MESSAGE,
    INVALID_HOUSE_CODE_MESSAGE,
    INVALID_HOUSE_SYSTEM_MESSAGE,
    TWELVE_HOUSE_SYSTEM_NOTE,
    InvalidHouseCodeError,
    InvalidHouseSystemError,
    UnsupportedGauquelinError,
    normalize_house_system,
    normalize_zodiac_type,
    resolve_offline_house_code,
)


def _allows_none(annotation: object) -> bool:
    origin = get_origin(annotation)
    if origin is Annotated:
        return _allows_none(get_args(annotation)[0])
    if origin in (Union, types.UnionType):
        return any(_allows_none(arg) for arg in get_args(annotation))
    return annotation is type(None)


def apply_place_location(
    model: BaseModel,
    *,
    place_field: str = "place",
    lon_field: str | None = "longitude",
    lat_field: str | None = "latitude",
    tz_field: str | None = "timezone",
    resolve_tz: bool = True,
) -> None:
    """Fill missing coordinate and timezone fields lazily from offline place catalog."""
    place_text = (getattr(model, place_field, None) or "").strip()
    if not place_text or place_text == "未提供":
        return
    fields_set = model.model_fields_set
    need_lon = (
        lon_field is not None
        and hasattr(model, lon_field)
        and (getattr(model, lon_field) is None or lon_field not in fields_set)
    )
    need_lat = (
        lat_field is not None
        and hasattr(model, lat_field)
        and (getattr(model, lat_field) is None or lat_field not in fields_set)
    )
    need_tz = (
        resolve_tz
        and tz_field is not None
        and hasattr(model, tz_field)
        and (getattr(model, tz_field) is None or tz_field not in fields_set)
    )
    if not (need_lon or need_lat or need_tz):
        return
    from fatebridge.utils.places import resolve_place_location

    resolved = resolve_place_location(place_text, place_field=place_field)
    if need_lon and lon_field is not None:
        setattr(model, lon_field, resolved.longitude)
    if need_lat and lat_field is not None:
        setattr(model, lat_field, resolved.latitude)
    if need_tz and tz_field is not None and resolved.timezone is not None:
        setattr(model, tz_field, resolved.timezone)


class FateBridgeBaseRequest(BaseModel):
    """Build request schemas on first use and reject undeclared fields."""

    model_config = ConfigDict(defer_build=True, extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _validate_consultation_scope(cls, data: object) -> object:
        if isinstance(data, dict):
            path = restricted_intent_path(data)
            if path:
                raise PydanticCustomError(
                    "consultation_restricted",
                    "此请求超出允许的咨询范围",
                    {"policy": POLICY_ID, "path": path},
                )
        return data

    @model_validator(mode="after")
    def _validate_calendar_dates(self) -> "FateBridgeBaseRequest":
        # note (civil date): Component ranges alone cannot reject February 30.
        errors: list[InitErrorDetails] = []
        for prefix in (
            "birth_",
            "person1_birth_",
            "person2_birth_",
            "analysis_",
            "candidate_",
            "question_",
            "inner_birth_",
            "outer_birth_",
        ):
            year: int | None = getattr(self, prefix + "year", None)
            month: int | None = getattr(self, prefix + "month", None)
            day: int | None = getattr(self, prefix + "day", None)
            if year is not None and month is not None and day is not None:
                if (
                    prefix in {"candidate_", "question_"}
                    and getattr(self, prefix + "hour_origin", None) == "noon"
                ):
                    try:
                        event_wall_datetime(
                            year,
                            month,
                            day,
                            getattr(self, prefix + "hour"),
                            getattr(self, prefix + "minute", 0),
                            getattr(self, prefix + "calendar", "proleptic_gregorian"),
                            "noon",
                            second=getattr(self, prefix + "second", 0),
                        )
                    except (ValueError, TypeError):
                        raise PydanticCustomError(
                            "invalid_clock_origin_datetime",
                            "无效的正午起算日期／小时标签，或最终钟面超出支持范围",
                            {"path": prefix + "datetime"},
                        ) from None
                    continue
                if getattr(self, prefix + "calendar", None) == "julian":
                    try:
                        gregorian_date(
                            year,
                            month,
                            day,
                            calendar="julian",
                        )
                    except (ValueError, TypeError):
                        raise PydanticCustomError(
                            "invalid_calendar_date",
                            "无效的儒略历日期或换算结果超出支持范围",
                            {"path": prefix + "date"},
                        ) from None
                    continue
                try:
                    datetime(year, month, day)
                except (ValueError, TypeError):
                    errors.append(
                        InitErrorDetails(
                            type=PydanticCustomError(
                                "invalid_calendar_date",
                                "无效的公历日期，请核对年、月、日及闰年。",
                                {"path": prefix + "date"},
                            ),
                            loc=(),
                            input=[year, month, day],
                        )
                    )
        if errors:
            raise ValidationError.from_exception_data(type(self).__name__, errors)
        return self


class AstroHouseValidatorMixin:
    """Mixin for Western request models that accept house_system and zodiac_type."""

    @field_validator("house_system", mode="before", check_fields=False)
    @classmethod
    def _validate_house_system_selection(cls, value: object) -> object:
        try:
            if value is None:
                raise InvalidHouseSystemError(INVALID_HOUSE_SYSTEM_MESSAGE)
            normalize_house_system(value)
        except UnsupportedGauquelinError:
            raise PydanticCustomError(
                "unsupported_house_system",
                GAUQUELIN_UNSUPPORTED_MESSAGE,
                {"system": "Gauquelin", "sector_count": 36},
            ) from None
        except InvalidHouseSystemError:
            raise PydanticCustomError(
                "invalid_house_system", INVALID_HOUSE_SYSTEM_MESSAGE
            ) from None
        return value

    @field_validator("zodiac_type", mode="before", check_fields=False)
    @classmethod
    def _normalize_zodiac_type_selection(cls, value: object) -> object:
        return normalize_zodiac_type(value)


class OfflineHouseValidatorMixin:
    """Mixin for offline chart models restricted to house codes 0..8 and Tropic/Sidereal."""

    @field_validator("house_system", mode="before", check_fields=False)
    @classmethod
    def _validate_offline_house_system(cls, value: object) -> object:
        if value is None:
            field = (
                cls.model_fields.get("house_system")
                if issubclass(cls, BaseModel)
                else None
            )
            if field is not None and _allows_none(field.annotation):
                return None
            raise PydanticCustomError("invalid_house_code", INVALID_HOUSE_CODE_MESSAGE)
        try:
            resolve_offline_house_code(value)
        except UnsupportedGauquelinError:
            raise PydanticCustomError(
                "unsupported_house_system",
                GAUQUELIN_UNSUPPORTED_MESSAGE,
                {"system": "Gauquelin", "sector_count": 36},
            ) from None
        except InvalidHouseCodeError:
            raise PydanticCustomError(
                "invalid_house_code", INVALID_HOUSE_CODE_MESSAGE
            ) from None
        return value

    @field_validator("zodiac_type", mode="before", check_fields=False)
    @classmethod
    def _normalize_offline_zodiac_type(cls, value: object) -> object:
        return normalize_zodiac_type(value)


class AnalysisDateFields(BaseModel):
    """Shared optional analysis calendar date fields (year, month, day)."""

    analysis_year: int | None = Field(default=None, description="Analysis year")
    analysis_month: int | None = Field(
        default=None, ge=1, le=12, description="Analysis month (1-12)"
    )
    analysis_day: int | None = Field(
        default=None, ge=1, le=31, description="Analysis day (1-31)"
    )


class OptionalAnalysisClockFields(AnalysisDateFields):
    """Shared optional analysis clock fields (year, month, day, hour, minute)."""

    analysis_hour: int | None = Field(
        default=None, ge=0, le=23, description="Analysis hour (0-23)"
    )
    analysis_minute: int | None = Field(
        default=None, ge=0, le=59, description="Analysis minute (0-59)"
    )


class RequiredAnalysisClockFields(BaseModel):
    """Shared required analysis clock fields for metaphysics engines."""

    analysis_year: int = Field(description="Analysis year, e.g., 2026")
    analysis_month: int = Field(ge=1, le=12, description="Analysis month (1-12)")
    analysis_day: int = Field(ge=1, le=31, description="Analysis day (1-31)")
    analysis_hour: int = Field(ge=0, le=23, description="Analysis hour (0-23)")
    analysis_minute: int = Field(
        default=0, ge=0, le=59, description="Analysis minute (0-59)"
    )
    analysis_second: int = Field(
        default=0, ge=0, le=59, description="Analysis second (0-59)"
    )
    analysis_timezone: str | None = Field(
        default=None, description="Analysis timezone (IANA name or UTC offset)"
    )
    analysis_utc_offset: str | None = Field(
        default=None,
        description="已确认的民用 UTC 偏移，格式 ±HH:MM 或 ±HH:MM:SS，用于消歧重复钟时。",
    )
    analysis_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="Analysis longitude"
    )
    analysis_place: str | None = Field(
        default=None,
        description="起局/起课地点名称（支持离线地名库自动补全 analysis_longitude / analysis_latitude / analysis_timezone）",
    )

    @model_validator(mode="after")
    def _resolve_analysis_place(self) -> "RequiredAnalysisClockFields":
        apply_place_location(
            self,
            place_field="analysis_place",
            lon_field="analysis_longitude",
            lat_field="analysis_latitude",
            tz_field="analysis_timezone",
        )
        return self

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"analysis_place"})


class WesternChartSystemFields(BaseModel):
    """Shared Western chart house-system and zodiac fields."""

    house_system: int | str = Field(
        default="P",
        description="House system, any convention: SE letter ('P'=Placidus, "
        "'R'=Regiomontanus, 'W'=whole sign, 'D'=equal_mc), key ('placidus', "
        "'equal_mc'), or integer code 0..8 (3=Placidus, 8=equal_mc)."
        + TWELVE_HOUSE_SYSTEM_NOTE,
    )
    zodiac_type: Literal["Tropic", "Sidereal"] = Field(
        default="Tropic", description="Zodiac type: Tropic or Sidereal"
    )

    @field_validator("zodiac_type", mode="before")
    @classmethod
    def _normalize_zodiac_type(cls, value: object) -> object:
        return normalize_zodiac_type(value)


class ReturnLocationMixin(BaseModel):
    """Shared atomic relocation/return location fields with place resolution."""

    return_place: str | None = Field(
        default=None,
        description="返照/重定位地点名称（支持离线地名库自动补全 return_longitude / return_latitude / return_timezone）",
    )
    return_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="Return/relocation chart longitude",
    )
    return_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Return/relocation chart latitude",
    )
    return_timezone: str | None = Field(
        default=None,
        description="Return/relocation chart timezone (IANA name or UTC offset)",
    )

    @model_validator(mode="after")
    def _resolve_and_validate_return_location(self) -> "ReturnLocationMixin":
        apply_place_location(
            self,
            place_field="return_place",
            lon_field="return_longitude",
            lat_field="return_latitude",
            tz_field="return_timezone",
        )
        has_any = (
            bool((self.return_place or "").strip())
            or self.return_longitude is not None
            or self.return_latitude is not None
            or self.return_timezone is not None
        )
        if has_any:
            missing = [
                name
                for name, value in (
                    ("return_longitude", self.return_longitude),
                    ("return_latitude", self.return_latitude),
                    ("return_timezone", self.return_timezone),
                )
                if value is None
            ]
            if missing:
                raise PydanticCustomError(
                    "incomplete_return_location",
                    "返照/重定位地点必须同时具备 return_longitude、return_latitude 与 return_timezone（或提供支持的 return_place 自动补全），不能与出生地坐标/时区混用",
                    {"path": missing[0], "missing_fields": missing},
                )
        return self

    def service_inputs(self) -> dict[str, object]:
        parent_fn = getattr(super(), "service_inputs", None)
        data = dict(parent_fn()) if callable(parent_fn) else self.model_dump()
        data.pop("return_place", None)
        return data


EarthlyBranch = Literal[
    "zi",
    "chou",
    "yin",
    "mao",
    "chen",
    "si",
    "wu",
    "wei",
    "shen",
    "you",
    "xu",
    "hai",
]
BRANCH_TO_ZH: dict[EarthlyBranch, str] = {
    "zi": "子",
    "chou": "丑",
    "yin": "寅",
    "mao": "卯",
    "chen": "辰",
    "si": "巳",
    "wu": "午",
    "wei": "未",
    "shen": "申",
    "you": "酉",
    "xu": "戌",
    "hai": "亥",
}

TrigramSlug = Literal["qian", "dui", "li", "zhen", "xun", "kan", "gen", "kun"]
TRIGRAM_TO_ZH: dict[TrigramSlug, str] = {
    "qian": "乾",
    "dui": "兑",
    "li": "离",
    "zhen": "震",
    "xun": "巽",
    "kan": "坎",
    "gen": "艮",
    "kun": "坤",
}

LiuqinKinship = Literal["parent", "sibling", "offspring", "wealth", "official_ghost"]
LIUQIN_TO_ZH: dict[LiuqinKinship, str] = {
    "parent": "父母",
    "sibling": "兄弟",
    "offspring": "子孙",
    "wealth": "妻财",
    "official_ghost": "官鬼",
}

CardinalIngress = Literal[
    "vernal_equinox",
    "summer_solstice",
    "autumnal_equinox",
    "winter_solstice",
]
CARDINAL_INGRESS_TO_ZH: dict[CardinalIngress, str] = {
    "vernal_equinox": "春分",
    "summer_solstice": "夏至",
    "autumnal_equinox": "秋分",
    "winter_solstice": "冬至",
}
