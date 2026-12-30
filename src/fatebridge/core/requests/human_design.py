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
    validate_optional_birth_hour,
)
from fatebridge.core.requests.mixins import (
    DESC_BIRTH_DAY,
    DESC_BIRTH_MINUTE,
    DESC_BIRTH_MONTH,
    BirthDateFieldsMixin,
)
from fatebridge.utils.civil_clock import resolve_civil_clock
from fatebridge.utils.errors import LocalClockError, ParameterError
from fatebridge.utils.input_guards import StrictNumericBaseModel

_DESC_TZ = "IANA 时区、UTC 偏移或十进制小时数；省略时可由 birth_place 自动补全"
_DESC_SEC = "省略按第0秒计算；60仅接受冻结IERS已公布的UTC正闰秒"
_DESC_OFFSET = "已确认的出生民用 UTC 偏移（±HH:MM 或 ±HH:MM:SS），用于消歧重复钟时"


def _raise_hd_err(exc: LocalClockError) -> None:
    raise ParameterError(
        str(exc), exc.issues or [{"path": "birth_utc_offset", "code": exc.code}]
    ) from None


def _err(code: str, msg: str, path: str) -> PydanticCustomError:
    return PydanticCustomError(code, msg, {"path": path})


def _validate_hd_birth_clock(model: BaseModel) -> None:
    from fatebridge.core.human_design.time import resolve_birth_clock

    apply_place_location(
        model,
        place_field="birth_place",
        lon_field=None,
        lat_field=None,
        tz_field="birth_timezone",
    )
    tz = getattr(model, "birth_timezone", None)
    if tz is None or not str(tz).strip():
        raise _err(
            "missing_birth_timezone",
            "必须提供 birth_timezone 或支持的 birth_place",
            "birth_timezone",
        )
    year, month, day = (getattr(model, f"birth_{k}") for k in ("year", "month", "day"))
    utc_offset = getattr(model, "birth_utc_offset", None)
    if getattr(model, "birth_time_unknown", False):
        validate_optional_birth_hour(model, forbid_uncertainty=True)
        try:
            for h, m, s in ((0, 0, 0), (23, 59, 59)):
                resolve_civil_clock(
                    datetime(year, month, day, h, m, s),
                    tz,
                    explicit_offset=utc_offset,
                    offset_field="birth_utc_offset",
                    timezone_field="birth_timezone",
                )
        except LocalClockError as exc:
            _raise_hd_err(exc)
        return
    if getattr(model, "birth_time_window", None) is not None:
        return
    hour = getattr(model, "birth_hour", None)
    if hour is None:
        raise _err(
            "missing_birth_hour",
            "缺少出生时辰 birth_hour；如确实未知请显式设置 birth_time_unknown=True",
            "birth_hour",
        )
    try:
        resolve_birth_clock(
            birth_year=year,
            birth_month=month,
            birth_day=day,
            birth_hour=hour,
            birth_minute=getattr(model, "birth_minute"),
            birth_second=getattr(model, "birth_second"),
            birth_timezone=tz,
            birth_utc_offset=utc_offset,
        )
    except LocalClockError as exc:
        _raise_hd_err(exc)


class _HumanDesignBirthFields(BirthDateFieldsMixin):
    """Shared Human Design civil-clock birth fields (1800-2399, no coordinates)."""

    name: str | None = Field(default=None, description="显示名称，不参与计算")
    birth_year: int = Field(ge=1800, le=2399, description="公历年；不自动转换儒略历")
    birth_month: int = Field(ge=1, le=12, description=DESC_BIRTH_MONTH)
    birth_day: int = Field(ge=1, le=31, description=DESC_BIRTH_DAY)
    birth_minute: int = Field(default=0, ge=0, le=59, description=DESC_BIRTH_MINUTE)
    birth_second: int = Field(default=0, ge=0, le=60, description=_DESC_SEC)
    birth_place: str | None = Field(default=None, description="出生地名称")
    birth_timezone: str | None = Field(default=None, description=_DESC_TZ)
    birth_utc_offset: str | None = Field(default=None, description=_DESC_OFFSET)


class HumanDesignPartner(_HumanDesignBirthFields, StrictNumericBaseModel):
    """合盘对象出生时间参数（与主盘同口径，不采纳地理坐标或宫位制）。"""

    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, description="合盘对象显示名称，不参与计算")
    birth_hour: int = Field(ge=0, le=23, description="当地民用出生时")

    @model_validator(mode="after")
    def _validate_clock(self) -> "HumanDesignPartner":
        _validate_hd_birth_clock(self)
        return self


class HumanDesignRequest(
    BirthTimeShorthandMixin,
    BirthTimeWindowMixin,
    CanonicalBirthPersonMixin,
    _HumanDesignBirthFields,
    FateBridgeBaseRequest,
):
    input_constraints: ClassVar[tuple[str, ...]] = (
        "birth_time_unknown=true requires omitting birth_hour, birth_minute, birth_second, and birth_time_uncertainty_minutes; otherwise birth_hour or birth_time_window is required",
    )

    birth_hour: OptionalUnknownBirthHour = None
    birth_time_unknown: bool = Field(default=False, description="明确声明出生时刻未知")
    node_mode: Literal["true", "mean"] = Field(default="true", description="交点")
    ephemeris_policy: Literal["auto", "require_data_files"] = Field(
        default="auto", description="星历数据策略"
    )
    birth_time_uncertainty_minutes: int | None = Field(
        default=None, ge=0, le=120, description="出生时间正负误差分钟（0–120）"
    )
    cycle_reference_datetime: str | None = Field(default=None, description="回归时刻")
    analysis_datetime: str | None = Field(default=None, description="行运时刻")
    partner: HumanDesignPartner | None = Field(default=None, description="合盘对象")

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
            for field, msg in (
                (
                    "cycle_reference_datetime",
                    f"{label} 时不能同时计算依赖精确出生时刻的 cycle_reference_datetime",
                ),
                ("analysis_datetime", f"{label} 时不能同时指定 analysis_datetime"),
                ("partner", f"{label} 时不能同时指定 partner 合盘"),
            ):
                if getattr(self, field) is not None:
                    raise _err("conflicting_unknown_birth_time", msg, field)
            return self
        if self.cycle_reference_datetime is not None:
            from fatebridge.core.human_design.cycles import validate_cycle_reference

            assert self.birth_timezone is not None and self.birth_hour is not None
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
