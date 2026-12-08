"""Request schema for Guolao Xingzong (七政四余 / 果老星宗) calculations."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import ClassVar, Literal

from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.astro.leap_seconds import ConfirmedLeapSecond
from fatebridge.core.requests.base import (
    FateBridgeBaseRequest,
    OfflineHouseValidatorMixin,
    apply_place_location,
)
from fatebridge.core.requests.birth import (
    BirthTimeShorthandMixin,
    CanonicalBirthPersonMixin,
)
from fatebridge.core.time_window import TimeWindowMixin, WindowPolicy
from fatebridge.utils.astro_vocab import ZodiacType
from fatebridge.utils.civil_clock import resolve_civil_clock
from fatebridge.utils.errors import LocalClockError, ParameterError
from fatebridge.utils.house_systems import OfflineHouseSystem
from fatebridge.utils.input_guards import IsoDatetime


class GuolaoChartRequest(
    BirthTimeShorthandMixin,
    TimeWindowMixin,
    OfflineHouseValidatorMixin,
    CanonicalBirthPersonMixin,
    FateBridgeBaseRequest,
):
    input_constraints: ClassVar[tuple[str, ...]] = (
        "requires birth_place OR (birth_longitude and birth_latitude)",
    )
    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=120,
    )
    name: str | None = Field(default=None, description="姓名或备注标签，不参与计算")
    birth_year: int = Field(ge=1800, le=2399, description="公历出生年")
    birth_month: int = Field(ge=1, le=12, description="公历出生月")
    birth_day: int = Field(ge=1, le=31, description="公历出生日")
    birth_hour: int = Field(ge=0, le=23, description="出生小时（0-23）")
    birth_minute: int = Field(default=0, ge=0, le=59, description="出生分钟（0-59）")
    birth_second: int = Field(
        default=0,
        ge=0,
        le=60,
        description="出生秒（0-60；60 仅用于冻结 IERS 已公布 UTC 正闰秒）",
    )
    birth_timezone: str | None = Field(default=None, description="IANA 时区或 UTC 偏移")
    birth_utc_offset: str | None = Field(
        default=None,
        description="已确认的出生民用 UTC 偏移，格式 ±HH:MM 或 ±HH:MM:SS，用于消歧重复钟时。",
    )
    birth_place: str | None = Field(
        default=None, description="出生地名称（支持离线地名库自动补全经纬度与时区）"
    )
    birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="出生地经度"
    )
    birth_latitude: float | None = Field(
        default=None, ge=-90, le=90, description="出生地纬度"
    )
    use_true_solar_time: bool = Field(default=True, description="是否标记使用真太阳时")
    house_system: OfflineHouseSystem | None = Field(
        default=None, description="参考天文宫位制（规范 snake_case 离线宫制名）"
    )
    zodiac_type: ZodiacType | None = Field(
        default=None, description="黄道体制（tropical 或 sidereal）"
    )
    mansion_frame: Literal[
        "modern_equatorial",
        "modern_ecliptic",
        "shoushi_ecliptic",
        "shoushi_equatorial",
    ] = Field(
        default="modern_equatorial",
        description="宿度体系：modern_equatorial/ecliptic（今度360°）或 shoushi_ecliptic/equatorial（古度365.2575°）",
    )
    life_degree_method: Literal["sun_degree_in_palace", "ascendant"] = Field(
        default="sun_degree_in_palace",
        description="命度算法：sun_degree_in_palace（太阳所在宫度入命宫）或 ascendant",
    )
    analysis_datetime: IsoDatetime = Field(
        default=None,
        description="可选带时区流年推运时刻（计算小限、洞微大限当前限及行运星象）",
    )
    month_basis: Literal["jie_month", "chinese_lunar_utc8"] | None = Field(
        default=None, description="可选月限起算标准：jie_month 或 chinese_lunar_utc8"
    )

    @model_validator(mode="after")
    def _resolve_birth_location(self) -> GuolaoChartRequest:
        apply_place_location(
            self,
            place_field="birth_place",
            lon_field="birth_longitude",
            lat_field="birth_latitude",
            tz_field="birth_timezone",
        )
        if self.birth_longitude is None or self.birth_latitude is None:
            place_text = (self.birth_place or "").strip()
            if not place_text or place_text == "未提供":
                missing_path = (
                    "birth_longitude"
                    if self.birth_longitude is None
                    else "birth_latitude"
                )
                raise PydanticCustomError(
                    "missing_coordinates",
                    "需要 birth_longitude / birth_latitude，或提供 FateBridge 支持的 birth_place 以补全坐标",
                    {"path": missing_path},
                )
        if self.birth_second == 60:
            if not self.birth_timezone or not str(self.birth_timezone).strip():
                raise PydanticCustomError(
                    "invalid_leap_second",
                    "闰秒 60 必须提供明确的 birth_timezone（IANA 时区或 UTC 偏移），或提供可解析时区的 birth_place",
                    {"path": "birth_second"},
                )
            try:
                wall = datetime(
                    self.birth_year,
                    self.birth_month,
                    self.birth_day,
                    self.birth_hour,
                    self.birth_minute,
                    59,
                )
                local_dt = resolve_civil_clock(
                    wall,
                    str(self.birth_timezone),
                    explicit_offset=self.birth_utc_offset,
                    offset_field="birth_utc_offset",
                    timezone_field="birth_timezone",
                )
                ConfirmedLeapSecond.from_utc_anchor(local_dt.astimezone(timezone.utc))
            except ParameterError:
                raise
            except (LocalClockError, ValueError) as exc:
                raise PydanticCustomError(
                    "invalid_leap_second",
                    str(exc),
                    {"path": "birth_second"},
                ) from exc
        return self
