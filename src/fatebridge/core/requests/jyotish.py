"""Request schemas for standalone Jyotish (Vedic Chart & Dasha) calculations."""

from datetime import datetime, timezone
from typing import ClassVar, Literal

from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.astro.leap_seconds import ConfirmedLeapSecond
from fatebridge.core.requests.base import (
    FateBridgeBaseRequest,
    apply_place_location,
)
from fatebridge.core.requests.birth import (
    OPTIONAL_UNKNOWN_BIRTH_HOUR_FIELD,
    BirthTimeWindowMixin,
    CanonicalBirthPersonMixin,
)
from fatebridge.core.time_window import TimeWindowMixin, WindowPolicy
from fatebridge.utils.civil_clock import resolve_civil_clock
from fatebridge.utils.errors import LocalClockError, ParameterError


def _validate_jyotish_leap_second(model: FateBridgeBaseRequest) -> None:
    if (
        getattr(model, "birth_time_unknown", False)
        or getattr(model, "birth_time_window", None) is not None
    ):
        return
    if getattr(model, "birth_second", 0) != 60:
        return
    birth_timezone = getattr(model, "birth_timezone", None)
    if not birth_timezone or not str(birth_timezone).strip():
        raise PydanticCustomError(
            "invalid_leap_second",
            "闰秒 60 必须提供明确的 birth_timezone（IANA 时区或 UTC 偏移），或提供可解析时区的 birth_place",
            {"path": "birth_second"},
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
            str(birth_timezone),
            getattr(model, "birth_utc_offset", None),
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


def _resolve_jyotish_birth_location(model: FateBridgeBaseRequest) -> None:
    apply_place_location(
        model,
        place_field="birth_place",
        lon_field="birth_longitude",
        lat_field="birth_latitude",
        tz_field="birth_timezone",
    )
    lon = getattr(model, "birth_longitude", None)
    lat = getattr(model, "birth_latitude", None)
    if (lon is None) != (lat is None):
        missing = "birth_latitude" if lon is not None else "birth_longitude"
        raise PydanticCustomError(
            "incomplete_birth_location",
            f"提供了单轴坐标时必须成对提供经纬度，缺少 {missing}。",
            {"path": missing},
        )
    _validate_jyotish_leap_second(model)


class VedicChartRequest(
    BirthTimeWindowMixin, CanonicalBirthPersonMixin, FateBridgeBaseRequest
):
    input_constraints: ClassVar[tuple[str, ...]] = (
        "birth_time_unknown=true requires omitting birth_hour, birth_minute, birth_second, and birth_time_uncertainty_minutes; otherwise birth_hour or birth_time_window is required",
    )

    name: str | None = Field(default=None, description="姓名或备注，不参与计算")
    birth_year: int = Field(ge=1800, le=2399, description="公历出生年")
    birth_month: int = Field(ge=1, le=12, description="公历出生月")
    birth_day: int = Field(ge=1, le=31, description="公历出生日")
    birth_hour: int | None = OPTIONAL_UNKNOWN_BIRTH_HOUR_FIELD  # type: ignore[assignment]
    birth_time_unknown: bool = Field(
        default=False,
        description="明确声明出生时刻未知；仅在为 true 时允许省略 birth_hour，按当日全天区间评估月宿与星座不变性并置空宫位与分盘",
    )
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
    birth_place: str | None = Field(default=None, description="出生地名称")
    birth_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="出生地经度（定时排盘须提供经纬度或可识别 birth_place）",
    )
    birth_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="出生地纬度（定时排盘须提供经纬度或可识别 birth_place）",
    )
    ayanamsa: Literal["lahiri", "true_citra", "raman", "kp", "true_pushya"] = Field(
        default="lahiri", description="恒星岁差体系"
    )
    node_mode: Literal["mean", "true"] = Field(
        default="mean", description="罗睺/计都交点模式"
    )

    ashtakavarga_profile: Literal["rao", "aiyar"] = Field(
        default="rao", description="八分表计算口径：rao 或 aiyar"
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
    ephemeris_policy: Literal["auto", "require_data_files"] = Field(
        default="auto", description="星历数据策略：auto 或 require_data_files"
    )
    birth_time_uncertainty_minutes: float | None = Field(
        default=None,
        ge=0,
        le=120,
        allow_inf_nan=False,
        description="可选出生时间正负误差分钟（0–120）；提供后将在 ±误差窗口内采样评估分盘与星宿边界敏感度",
    )

    @model_validator(mode="after")
    def _resolve_birth_location(self) -> "VedicChartRequest":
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
            if self.birth_time_uncertainty_minutes is not None:
                raise PydanticCustomError(
                    "conflicting_uncertainty_with_unknown_birth_time",
                    "birth_time_unknown=True 时不能同时指定 birth_time_uncertainty_minutes",
                    {"path": "birth_time_uncertainty_minutes"},
                )
        elif self.birth_hour is None and self.birth_time_window is None:
            raise PydanticCustomError(
                "missing_birth_hour",
                "缺少出生时辰 birth_hour；如确实未知请显式设置 birth_time_unknown=True",
                {"path": "birth_hour"},
            )
        _resolve_jyotish_birth_location(self)
        return self


class VimshottariDashaRequest(
    BirthTimeWindowMixin,
    TimeWindowMixin,
    CanonicalBirthPersonMixin,
    FateBridgeBaseRequest,
):
    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=120,
    )

    name: str | None = Field(default=None, description="姓名或备注，不参与计算")
    birth_year: int = Field(ge=1800, le=2399, description="公历出生年")
    birth_month: int = Field(ge=1, le=12, description="公历出生月")
    birth_day: int = Field(ge=1, le=31, description="公历出生日")
    birth_hour: int | None = OPTIONAL_UNKNOWN_BIRTH_HOUR_FIELD  # type: ignore[assignment]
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
    birth_place: str | None = Field(default=None, description="出生地名称")
    birth_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="出生地经度（省略时仍计算月宿大运，但降级 omit Chara Dasha 与 Ashtottari 适用性）",
    )
    birth_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="出生地纬度（省略时仍计算月宿大运，但降级 omit Chara Dasha 与 Ashtottari 适用性）",
    )
    ayanamsa: Literal["lahiri", "true_citra", "raman", "kp", "true_pushya"] = Field(
        default="lahiri", description="恒星岁差体系"
    )
    node_mode: Literal["mean", "true"] = Field(
        default="mean", description="罗睺/计都交点模式（用于 Chara Dasha 等）"
    )
    ephemeris_policy: Literal["auto", "require_data_files"] = Field(
        default="auto", description="星历数据策略：auto 或 require_data_files"
    )
    year_basis: Literal[
        "julian_365_25", "sidereal_365_25636", "tropical_365_2425", "savana_360"
    ] = Field(default="julian_365_25", description="达沙年长口径")
    dasha_depth: int = Field(default=2, ge=2, le=6, description="达沙递归层数（2-6）")
    analysis_timezone: str | None = Field(default=None, description="分析时刻时区")
    analysis_utc_offset: str | None = Field(
        default=None,
        description="已确认的分析民用 UTC 偏移，格式 ±HH:MM 或 ±HH:MM:SS，用于消歧重复钟时。",
    )
    analysis_year: int | None = Field(default=None, description="分析公历年")
    analysis_month: int | None = Field(
        default=None, ge=1, le=12, description="分析公历月"
    )
    analysis_day: int | None = Field(
        default=None, ge=1, le=31, description="分析公历日"
    )
    analysis_hour: int | None = Field(default=None, ge=0, le=23, description="分析小时")
    analysis_minute: int | None = Field(
        default=None, ge=0, le=59, description="分析分钟"
    )
    birth_time_uncertainty_minutes: float | None = Field(
        default=None,
        ge=0,
        le=120,
        allow_inf_nan=False,
        description="可选出生时间正负误差分钟（0–120）；提供后将在 ±误差窗口内采样评估月宿与主运星边界敏感度",
    )

    @model_validator(mode="after")
    def _resolve_birth_location(self) -> "VimshottariDashaRequest":
        if self.birth_hour is None and self.birth_time_window is None:
            raise PydanticCustomError(
                "missing_birth_hour",
                "缺少出生时辰 birth_hour；如仅知大概时段请提供 birth_time_window",
                {"path": "birth_hour"},
            )
        _resolve_jyotish_birth_location(self)
        return self
