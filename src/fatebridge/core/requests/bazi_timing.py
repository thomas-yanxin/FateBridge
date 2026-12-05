"""Request contracts for timing."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.bazi.policies import YearBoundaryPolicy
from fatebridge.core.requests.base import OptionalAnalysisClockFields
from fatebridge.core.requests.birth import (
    OPTIONAL_UNKNOWN_BIRTH_HOUR_FIELD,
    BaziClockRequest,
    OptionalUnknownBirthHourMixin,
)
from fatebridge.core.time_window import TimeWindowMixin, WindowPolicy

_YEAR_BOUNDARY_DESCRIPTION = (
    "年柱换年口径：lichun（默认，立春换年；提供月份/日期时按立春精确时刻判断，"
    "仅传analysis_year时视为该太阳年）或 gregorian（按公历整数年份）。"
)


class TimingAnalysisRequest(
    OptionalUnknownBirthHourMixin, OptionalAnalysisClockFields, BaziClockRequest
):
    """Request model for comprehensive timing analysis."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "analysis_age is mutually exclusive with analysis_* date fields",
        "birth_time_unknown=true cannot be combined with birth_time_uncertainty_minutes",
    )

    birth_hour: int | None = OPTIONAL_UNKNOWN_BIRTH_HOUR_FIELD  # type: ignore[assignment]

    analysis_year: int | None = Field(
        default=None,
        description="完全省略全部analysis_*日期分量时，使用本次as_of或执行开始时刻的完整当地瞬间；提供任一日期分量时沿用部分日期规则：缺年/月取当前年/月，缺日取1、缺时分取0。不能与analysis_age组合。 显式日期的不存在或重复钟时须用有效钟时或明确UTC偏移消歧。",
    )
    analysis_age: int | None = Field(
        default=None,
        ge=0,
        description="显式年龄参考；不能与analysis_*分析日期同时传入。",
    )
    birth_time_uncertainty_minutes: int | None = Field(
        default=None,
        ge=0,
        le=120,
        description="仅传用户确认的名义出生参考正负UTC经过分钟范围；保留分钟网格，并补充计算节令、钟面、大运名义月进位与当前分析日附近未来跳时逆像探针。未认证全部连续交运状态或极值。None表示未提供范围，不表示精确生时。",
    )
    year_boundary_policy: YearBoundaryPolicy = Field(
        default="lichun", description=_YEAR_BOUNDARY_DESCRIPTION
    )

    @model_validator(mode="after")
    def separate_age_and_date(self) -> TimingAnalysisRequest:
        if self.analysis_age is not None and any(
            value is not None
            for value in (
                self.analysis_year,
                self.analysis_month,
                self.analysis_day,
                self.analysis_hour,
                self.analysis_minute,
            )
        ):
            raise PydanticCustomError(
                "conflicting_analysis_reference",
                "analysis_age年龄参考不能与analysis_*分析日期同时使用",
                {"path": "analysis_age"},
            )
        return self

    @model_validator(mode="after")
    def reject_uncertainty_when_hour_unknown(self) -> TimingAnalysisRequest:
        if self.birth_time_unknown and self.birth_time_uncertainty_minutes is not None:
            raise PydanticCustomError(
                "conflicting_uncertainty_with_unknown_birth_time",
                "birth_time_unknown=True 时不能同时指定 birth_time_uncertainty_minutes",
                {"path": "birth_time_uncertainty_minutes"},
            )
        return self


class DayunAnalysisRequest(
    OptionalUnknownBirthHourMixin,
    TimeWindowMixin,
    OptionalAnalysisClockFields,
    BaziClockRequest,
):
    """Request model for dayun analysis."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "analysis_age is mutually exclusive with analysis_* date fields",
        "birth_time_unknown=true cannot be combined with birth_time_uncertainty_minutes",
        "birth_time_unknown=true requires omitting birth_hour, birth_minute, and birth_second; otherwise birth_hour is required",
    )

    birth_hour: int | None = OPTIONAL_UNKNOWN_BIRTH_HOUR_FIELD  # type: ignore[assignment]

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=120,
        default_span_days=3652,
        reject_mixed_timezone=True,
    )

    gender: Literal["male", "female"] = Field(
        description=(
            "性别（必填：决定大运顺逆/起运方向，无法以默认值替代）。"
            "规范值：male / female。"
        )
    )
    analysis_age: int | None = Field(
        default=None,
        ge=0,
        description="显式年龄参考；省略时按分析时刻及交运边界选运。不能与analysis_*日期同时传入。",
    )
    birth_time_uncertainty_minutes: int | None = Field(
        default=None,
        ge=0,
        le=120,
        description="仅传用户确认的名义出生参考正负UTC经过分钟范围；保留分钟网格，并补充计算节令、钟面、大运名义月进位与当前分析日附近未来跳时逆像探针。未认证全部连续交运状态或极值。None表示未提供范围，不表示精确生时。",
    )
    analysis_year: int | None = Field(
        default=None,
        description="日期全部省略时按本次as_of或执行开始时刻的完整当地瞬间选运；显式部分日期缺年取当前年、缺月日取1、缺时分取0。不能与analysis_age组合。 显式日期的不存在或重复钟时须用有效钟时或明确UTC偏移消歧。",
    )

    @model_validator(mode="after")
    def separate_age_and_date(self) -> DayunAnalysisRequest:
        if self.analysis_age is not None and any(
            value is not None
            for value in (
                self.analysis_year,
                self.analysis_month,
                self.analysis_day,
                self.analysis_hour,
                self.analysis_minute,
            )
        ):
            raise PydanticCustomError(
                "conflicting_analysis_reference",
                "analysis_age年龄参考不能与analysis_*分析日期同时使用",
                {"path": "analysis_age"},
            )
        return self

    @model_validator(mode="after")
    def reject_uncertainty_when_hour_unknown(self) -> DayunAnalysisRequest:
        if self.birth_time_unknown and self.birth_time_uncertainty_minutes is not None:
            raise PydanticCustomError(
                "conflicting_uncertainty_with_unknown_birth_time",
                "birth_time_unknown=True 时不能同时指定 birth_time_uncertainty_minutes",
                {"path": "birth_time_uncertainty_minutes"},
            )
        return self


class LiunianAnalysisRequest(
    OptionalUnknownBirthHourMixin,
    TimeWindowMixin,
    OptionalAnalysisClockFields,
    BaziClockRequest,
):
    """Request model for liunian analysis."""

    birth_hour: int | None = OPTIONAL_UNKNOWN_BIRTH_HOUR_FIELD  # type: ignore[assignment]

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=20,
        max_items=20,
        default_span_days=3652,
        reject_mixed_timezone=True,
    )

    analysis_year: int | None = Field(
        default=None,
        description=(
            "目标分析年份；省略全部analysis_*日期分量时取本次as_of或执行开始时刻。"
            "仅传analysis_year且year_boundary_policy=lichun时，按该太阳年计算流年；"
            "同时传入analysis_month等细分日期时，按该时刻在立春前后的实际归属年。"
        ),
    )
    year_boundary_policy: YearBoundaryPolicy = Field(
        default="lichun", description=_YEAR_BOUNDARY_DESCRIPTION
    )


class LiuriAnalysisRequest(
    OptionalUnknownBirthHourMixin,
    TimeWindowMixin,
    OptionalAnalysisClockFields,
    BaziClockRequest,
):
    """Request model for liuri analysis."""

    birth_hour: int | None = OPTIONAL_UNKNOWN_BIRTH_HOUR_FIELD  # type: ignore[assignment]

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_days=31,
        max_items=32,
        default_span_days=6,
        reject_mixed_timezone=True,
    )

    analysis_year: int | None = Field(
        default=None,
        description="日期全部省略时按本次as_of或执行开始时刻的完整当地瞬间取流日，保留晚子时规则；显式部分日期缺年月日取当前值、缺时分取0。 显式日期的不存在或重复钟时须用有效钟时或明确UTC偏移消歧。",
    )


class LiushiAnalysisRequest(
    TimeWindowMixin, OptionalAnalysisClockFields, BaziClockRequest
):
    """Request model for liushi analysis."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_hours=72,
        default_span_hours=24,
        reject_mixed_timezone=True,
    )

    analysis_year: int | None = Field(
        default=None,
        description="日期全部省略时按本次as_of或执行开始时刻的完整当地瞬间分析；显式部分日期缺年月日时取当前值，缺分钟取0。 显式日期的不存在或重复钟时须用有效钟时或明确UTC偏移消歧。",
    )


class JieqiTimelineRequest(TimeWindowMixin, BaziClockRequest):
    """Request model for jieqi timeline analysis."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_days=732,
        default_span_days=365,
        reject_mixed_timezone=True,
    )

    analysis_year: int | None = Field(default=None, description="Target year")


class LiuyueAnalysisRequest(
    OptionalUnknownBirthHourMixin,
    TimeWindowMixin,
    OptionalAnalysisClockFields,
    BaziClockRequest,
):
    """Request model for liuyue analysis."""

    birth_hour: int | None = OPTIONAL_UNKNOWN_BIRTH_HOUR_FIELD  # type: ignore[assignment]

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_months=36,
        max_items=37,
        default_span_days=365,
        reject_mixed_timezone=True,
    )

    analysis_year: int | None = Field(
        default=None,
        description="日期全部省略时按本次as_of或执行开始时刻的完整当地瞬间取节令月；显式部分日期缺年/月取当前年/月，缺日取15、缺时分取0。 显式日期的不存在或重复钟时须用有效钟时或明确UTC偏移消歧。",
    )
    year_boundary_policy: YearBoundaryPolicy = Field(
        default="lichun", description=_YEAR_BOUNDARY_DESCRIPTION
    )
