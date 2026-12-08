"""Civil-time inputs for Human Design, without irrelevant house coordinates."""

from collections.abc import Mapping
from datetime import datetime
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.requests.base import FateBridgeBaseRequest, apply_place_location
from fatebridge.core.requests.birth import (
    BirthTimeShorthandMixin,
    BirthTimeWindowMixin,
    CanonicalBirthPersonMixin,
    OptionalUnknownBirthHour,
)
from fatebridge.utils.civil_clock import resolve_civil_clock
from fatebridge.utils.errors import LocalClockError, ParameterError
from fatebridge.utils.input_guards import StrictNumericBaseModel


def _validate_hd_birth_clock(model: BaseModel) -> None:
    from fatebridge.core.human_design.time import resolve_birth_clock

    apply_place_location(
        model,
        place_field="birth_place",
        lon_field=None,
        lat_field=None,
        tz_field="birth_timezone",
    )
    birth_timezone = getattr(model, "birth_timezone", None)
    if birth_timezone is None or not str(birth_timezone).strip():
        raise PydanticCustomError(
            "missing_birth_timezone",
            "必须提供 birth_timezone（IANA 时区或 UTC 偏移），或提供支持的 birth_place 自动解析时区",
            {"path": "birth_timezone"},
        )
    if getattr(model, "birth_time_unknown", False):
        if (
            getattr(model, "birth_hour", None) is not None
            or "birth_minute" in model.model_fields_set
            or "birth_second" in model.model_fields_set
        ):
            raise PydanticCustomError(
                "conflicting_unknown_birth_time",
                "birth_time_unknown=True 时不能同时提供 birth_hour / birth_minute / birth_second",
                {"path": "birth_hour"},
            )
        if getattr(model, "birth_time_uncertainty_minutes", None) is not None:
            raise PydanticCustomError(
                "conflicting_uncertainty_with_unknown_birth_time",
                "birth_time_unknown=True 时不能同时指定 birth_time_uncertainty_minutes",
                {"path": "birth_time_uncertainty_minutes"},
            )
        try:
            year = getattr(model, "birth_year")
            month = getattr(model, "birth_month")
            day = getattr(model, "birth_day")
            for h, m, s in ((0, 0, 0), (23, 59, 59)):
                resolve_civil_clock(
                    datetime(year, month, day, h, m, s),
                    birth_timezone,
                    explicit_offset=getattr(model, "birth_utc_offset", None),
                    offset_field="birth_utc_offset",
                    timezone_field="birth_timezone",
                )
        except LocalClockError as exc:
            raise ParameterError(
                str(exc),
                exc.issues or [{"path": "birth_utc_offset", "code": exc.code}],
            ) from None
        return

    birth_hour = getattr(model, "birth_hour", None)
    if getattr(model, "birth_time_window", None) is not None:
        return
    if birth_hour is None:
        raise PydanticCustomError(
            "missing_birth_hour",
            "缺少出生时辰 birth_hour；如确实未知请显式设置 birth_time_unknown=True",
            {"path": "birth_hour"},
        )
    try:
        resolve_birth_clock(
            birth_year=getattr(model, "birth_year"),
            birth_month=getattr(model, "birth_month"),
            birth_day=getattr(model, "birth_day"),
            birth_hour=birth_hour,
            birth_minute=getattr(model, "birth_minute"),
            birth_second=getattr(model, "birth_second"),
            birth_timezone=birth_timezone,
            birth_utc_offset=getattr(model, "birth_utc_offset", None),
        )
    except LocalClockError as exc:
        raise ParameterError(
            str(exc),
            exc.issues or [{"path": "birth_utc_offset", "code": exc.code}],
        ) from None


class HumanDesignPartner(StrictNumericBaseModel):
    """合盘对象出生时间参数（与主盘同口径，不采纳地理坐标或宫位制）。"""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, description="合盘对象显示名称，不参与计算")
    birth_year: int = Field(ge=1800, le=2399, description="公历年；不自动转换儒略历")
    birth_month: int = Field(ge=1, le=12, description="公历出生月，1至12")
    birth_day: int = Field(ge=1, le=31, description="公历出生日，另校验月份实际天数")
    birth_hour: int = Field(
        ge=0, le=23, description="记录的当地民用出生时；未知时不能套默认"
    )
    birth_minute: int = Field(
        default=0, ge=0, le=59, description="出生分钟（0-59），省略默认 0"
    )
    birth_second: int = Field(
        default=0,
        ge=0,
        le=60,
        description="省略按第0秒计算；60仅接受冻结IERS已公布的UTC正闰秒",
    )
    birth_place: str | None = Field(
        default=None,
        description="出生地名称（支持离线地名库自动补全 birth_timezone）",
    )
    birth_timezone: str | None = Field(
        default=None,
        description="IANA 时区、UTC 偏移或十进制小时数；省略时可由 birth_place 自动补全",
    )
    birth_utc_offset: str | None = Field(
        default=None,
        description="已确认的出生民用 UTC 偏移（±HH:MM 或 ±HH:MM:SS），用于消歧重复钟时",
    )

    @model_validator(mode="after")
    def _validate_clock(self) -> "HumanDesignPartner":
        _validate_hd_birth_clock(self)
        return self


class HumanDesignRequest(
    BirthTimeShorthandMixin,
    BirthTimeWindowMixin,
    CanonicalBirthPersonMixin,
    FateBridgeBaseRequest,
):
    input_constraints: ClassVar[tuple[str, ...]] = (
        "birth_time_unknown=true requires omitting birth_hour, birth_minute, birth_second, and birth_time_uncertainty_minutes; otherwise birth_hour or birth_time_window is required",
    )

    name: str | None = Field(default=None, description="显示名称，不参与计算")
    birth_year: int = Field(ge=1800, le=2399, description="公历年；不自动转换儒略历")
    birth_month: int = Field(ge=1, le=12, description="公历出生月，1至12")
    birth_day: int = Field(ge=1, le=31, description="公历出生日，另校验月份实际天数")
    birth_hour: OptionalUnknownBirthHour = None
    birth_time_unknown: bool = Field(
        default=False,
        description="明确声明出生时刻未知；仅在为 true 时允许省略 birth_hour，按当日全天网格采样不变量与候选集合",
    )
    birth_minute: int = Field(
        default=0, ge=0, le=59, description="出生分钟（0-59），省略默认 0"
    )
    birth_second: int = Field(
        default=0,
        ge=0,
        le=60,
        description="省略按第0秒计算；60仅接受冻结IERS已公布的UTC正闰秒",
    )
    birth_place: str | None = Field(
        default=None,
        description="出生地名称（支持离线地名库自动补全 birth_timezone）",
    )
    birth_timezone: str | None = Field(
        default=None,
        description="IANA 时区、UTC 偏移或十进制小时数；省略时可由 birth_place 自动补全",
    )
    birth_utc_offset: str | None = Field(
        default=None,
        description="已确认的出生民用 UTC 偏移（±HH:MM 或 ±HH:MM:SS），用于消歧重复钟时",
    )
    node_mode: Literal["true", "mean"] = Field(
        default="true",
        description="真交点或平交点",
    )
    ephemeris_policy: Literal["auto", "require_data_files"] = Field(
        default="auto",
        description="星历数据策略：auto 或 require_data_files",
    )
    birth_time_uncertainty_minutes: int | None = Field(
        default=None,
        ge=0,
        le=120,
        description="可选出生时间正负误差分钟（0–120）；None 或 0 表示未评估",
    )
    cycle_reference_datetime: str | None = Field(
        default=None,
        description="可选带时区ISO时刻，计算出生起65儒略年内土星回归、天王星对冲及凯龙星回归",
    )
    analysis_datetime: str | None = Field(
        default=None,
        description="可选带时区ISO行运时刻，叠加当前行运闸门与通道",
    )
    partner: HumanDesignPartner | None = Field(
        default=None,
        description="可选合盘对象出生参数，计算关系合盘通道与中心连接",
    )

    @classmethod
    def batch_context_fields(
        cls, explicit_args: Mapping[str, object]
    ) -> frozenset[str]:
        if (
            explicit_args.get("birth_time_unknown") is True
            or explicit_args.get("birth_time_window") is not None
        ):
            return frozenset()
        return frozenset({"analysis_datetime"})

    @model_validator(mode="after")
    def _validate_clock(self) -> "HumanDesignRequest":
        _validate_hd_birth_clock(self)
        if self.birth_time_unknown or self.birth_time_window is not None:
            label = (
                "birth_time_unknown=True"
                if self.birth_time_unknown
                else "birth_time_window"
            )
            if self.cycle_reference_datetime is not None:
                raise PydanticCustomError(
                    "conflicting_unknown_birth_time",
                    f"{label} 时不能同时计算依赖精确出生时刻的 cycle_reference_datetime",
                    {"path": "cycle_reference_datetime"},
                )
            if self.analysis_datetime is not None:
                raise PydanticCustomError(
                    "conflicting_unknown_birth_time",
                    f"{label} 时不能同时指定 analysis_datetime",
                    {"path": "analysis_datetime"},
                )
            if self.partner is not None:
                raise PydanticCustomError(
                    "conflicting_unknown_birth_time",
                    f"{label} 时不能同时指定 partner 合盘",
                    {"path": "partner"},
                )
            return self
        if self.cycle_reference_datetime is not None:
            from fatebridge.core.human_design.cycles import validate_cycle_reference

            assert self.birth_timezone is not None
            assert self.birth_hour is not None
            validate_cycle_reference(
                birth_year=self.birth_year,
                birth_month=self.birth_month,
                birth_day=self.birth_day,
                birth_hour=self.birth_hour,
                birth_minute=self.birth_minute,
                birth_second=self.birth_second,
                birth_timezone=self.birth_timezone,
                birth_utc_offset=self.birth_utc_offset,
                cycle_reference_datetime=self.cycle_reference_datetime,
            )
        return self
