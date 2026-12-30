"""Request schemas for standalone Jyotish (Vedic Chart & Dasha) calculations."""

from datetime import datetime, timezone
from typing import ClassVar, Literal

from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.astro.leap_seconds import ConfirmedLeapSecond
from fatebridge.core.requests.base import FateBridgeBaseRequest, apply_place_location
from fatebridge.core.requests.birth import (
    BirthTimeShorthandMixin,
    BirthTimeWindowMixin,
    CanonicalBirthPersonMixin,
    OptionalUnknownBirthHour,
    OptionalUnknownBirthHourMixin,
    validate_optional_birth_hour,
)
from fatebridge.core.requests.mixins import (
    DESC_ANALYSIS_YEAR,
    DESC_BIRTH_MINUTE,
    BirthDateFieldsMixin,
    BirthLocationFieldsMixin,
)
from fatebridge.core.time_window import TimeWindowMixin, WindowPolicy
from fatebridge.utils.civil_clock import resolve_civil_clock
from fatebridge.utils.errors import LocalClockError, ParameterError

_Ayanamsa = Literal["lahiri", "true_citra", "raman", "kp", "true_pushya"]
_DESC_SEC = "出生秒（0-60；60 仅用于冻结 IERS 已公布 UTC 正闰秒）"
_DESC_UNC = (
    "可选出生时间正负误差分钟（0–120）；提供后将在 ±误差窗口内采样评估边界敏感度"
)


def _err(code: str, msg: str, path: str) -> PydanticCustomError:
    return PydanticCustomError(code, msg, {"path": path})


def _validate_jyotish_leap_second(model: FateBridgeBaseRequest) -> None:
    if (
        getattr(model, "birth_time_unknown", False)
        or getattr(model, "birth_time_window", None) is not None
        or getattr(model, "birth_second", 0) != 60
    ):
        return
    tz = getattr(model, "birth_timezone", None)
    if not tz or not str(tz).strip():
        raise _err(
            "invalid_leap_second",
            "闰秒 60 必须提供明确的 birth_timezone 或可解析时区的 birth_place",
            "birth_second",
        )
    try:
        wall = datetime(
            getattr(model, "birth_year"),
            getattr(model, "birth_month"),
            getattr(model, "birth_day"),
            getattr(model, "birth_hour"),
            getattr(model, "birth_minute"),
            59,
        )
        local_dt = resolve_civil_clock(
            wall,
            str(tz),
            getattr(model, "birth_utc_offset", None),
            offset_field="birth_utc_offset",
            timezone_field="birth_timezone",
        )
        ConfirmedLeapSecond.from_utc_anchor(local_dt.astimezone(timezone.utc))
    except ParameterError:
        raise
    except (LocalClockError, ValueError) as exc:
        raise _err("invalid_leap_second", str(exc), "birth_second") from exc


def _resolve_jyotish_birth_location(model: FateBridgeBaseRequest) -> None:
    apply_place_location(
        model,
        place_field="birth_place",
        lon_field="birth_longitude",
        lat_field="birth_latitude",
        tz_field="birth_timezone",
    )
    lon, lat = getattr(model, "birth_longitude", None), getattr(
        model, "birth_latitude", None
    )
    if (lon is None) != (lat is None):
        missing = "birth_latitude" if lon is not None else "birth_longitude"
        raise _err(
            "incomplete_birth_location",
            f"提供了单轴坐标时必须成对提供经纬度，缺少 {missing}。",
            missing,
        )
    _validate_jyotish_leap_second(model)


class _JyotishBirthBase(
    BirthLocationFieldsMixin, BirthDateFieldsMixin, FateBridgeBaseRequest
):
    """Shared Jyotish birth, coordinate, and sidereal ephemeris settings."""

    name: str | None = Field(default=None, description="姓名或备注，不参与计算")
    birth_year: int = Field(ge=1800, le=2399, description="公历出生年")
    birth_minute: int = Field(default=0, ge=0, le=59, description=DESC_BIRTH_MINUTE)
    birth_second: int = Field(default=0, ge=0, le=60, description=_DESC_SEC)
    ayanamsa: _Ayanamsa = Field(default="lahiri", description="恒星岁差体系")
    node_mode: Literal["mean", "true"] = Field(default="mean", description="交点模式")
    ephemeris_policy: Literal["auto", "require_data_files"] = Field(
        default="auto", description="星历数据策略"
    )
    birth_time_uncertainty_minutes: float | None = Field(
        default=None, ge=0, le=120, allow_inf_nan=False, description=_DESC_UNC
    )


class VedicChartRequest(
    BirthTimeShorthandMixin,
    BirthTimeWindowMixin,
    CanonicalBirthPersonMixin,
    _JyotishBirthBase,
):
    input_constraints: ClassVar[tuple[str, ...]] = (
        "birth_time_unknown=true requires omitting birth_hour, birth_minute, birth_second, and birth_time_uncertainty_minutes; otherwise birth_hour or birth_time_window is required",
    )

    birth_hour: OptionalUnknownBirthHour = None
    birth_time_unknown: bool = Field(default=False, description="明确声明出生时刻未知")
    ashtakavarga_profile: Literal["rao", "aiyar"] = Field(
        default="rao", description="八分"
    )
    saptavargaja_profile: Literal["santhanam_27", "raman_30"] = Field(
        default="santhanam_27", description="七分盘力量表口径"
    )
    drekkana_profile: Literal["santhanam_27_6", "raman_36"] = Field(
        default="santhanam_27_6", description="三分盘力量口径"
    )
    cheshta_model: Literal["simon1994_j2000", "unadjudicated"] = Field(
        default="simon1994_j2000", description="五星运动力平位置模型"
    )

    @model_validator(mode="after")
    def _resolve_birth_location(self) -> "VedicChartRequest":
        validate_optional_birth_hour(self, forbid_uncertainty=True)
        _resolve_jyotish_birth_location(self)
        return self


class VimshottariDashaRequest(
    BirthTimeShorthandMixin,
    BirthTimeWindowMixin,
    OptionalUnknownBirthHourMixin,
    TimeWindowMixin,
    CanonicalBirthPersonMixin,
    _JyotishBirthBase,
):
    window_policy: ClassVar[WindowPolicy] = WindowPolicy(max_span_years=120)

    birth_hour: OptionalUnknownBirthHour = None
    year_basis: Literal[
        "julian_365_25", "sidereal_365_25636", "tropical_365_2425", "savana_360"
    ] = Field(default="julian_365_25", description="达沙年长口径")
    dasha_depth: int = Field(default=2, ge=2, le=6, description="达沙递归层数（2-6）")
    analysis_timezone: str | None = Field(default=None, description="分析时刻时区")
    analysis_utc_offset: str | None = Field(default=None, description="UTC偏移")
    analysis_year: int | None = Field(default=None, description=DESC_ANALYSIS_YEAR)
    analysis_month: int | None = Field(default=None, ge=1, le=12, description="月")
    analysis_day: int | None = Field(default=None, ge=1, le=31, description="日")
    analysis_hour: int | None = Field(default=None, ge=0, le=23, description="时")
    analysis_minute: int | None = Field(default=None, ge=0, le=59, description="分")

    @model_validator(mode="after")
    def _resolve_birth_location(self) -> "VimshottariDashaRequest":
        _resolve_jyotish_birth_location(self)
        return self
