"""Request contracts for timing."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import ClassVar, Literal

from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.bazi.policies import YearBoundaryPolicy
from fatebridge.core.requests.base import OptionalAnalysisClockFields
from fatebridge.core.requests.birth import (
    BaziClockRequest,
    BirthTimeWindowMixin,
    OptionalUnknownBirthHour,
    OptionalUnknownBirthHourMixin,
)
from fatebridge.core.time_window import (
    TimeWindowMixin,
    WindowPolicy,
    validate_window_bounds,
)

_YEAR_BOUNDARY_DESCRIPTION = (
    "年柱换年口径：lichun（默认，立春换年；提供月份/日期时按立春精确时刻判断，"
    "仅传analysis_year时视为该太阳年）或 gregorian（按公历整数年份）。"
)


BaziTimingScope = Literal[
    "comprehensive", "luck_cycles", "yearly", "monthly", "daily", "hourly"
]


class TimingAnalysisRequest(
    BirthTimeWindowMixin,
    OptionalUnknownBirthHourMixin,
    TimeWindowMixin,
    OptionalAnalysisClockFields,
    BaziClockRequest,
):
    """Request model for BaZi timing analysis across comprehensive/luck_cycles/yearly/monthly/daily/hourly scopes."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "analysis_age is mutually exclusive with analysis_* date fields",
        "birth_time_unknown=true cannot be combined with birth_time_uncertainty_minutes",
        "window_start/window_end forbidden for scope='comprehensive'; max_age_years requires scope='luck_cycles'",
    )
    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=120,
        reject_mixed_timezone=True,
        conditional_note="luck_cycles<=120y; yearly<=20y; monthly<=36m; daily<=31d; hourly<=72h",
    )

    birth_hour: OptionalUnknownBirthHour = None

    scope: BaziTimingScope = Field(
        default="comprehensive",
        description=(
            "八字推运粒度：comprehensive（默认：大运/流年/流月/流日/流时全量联合）"
            " | luck_cycles（大运时间轴与童限）"
            " | yearly（流年专项与区间）"
            " | monthly（十二节流月专项与区间）"
            " | daily（流日专项与区间）"
            " | hourly（流时专项与区间）。"
        ),
    )
    analysis_year: int | None = Field(
        default=None,
        description=(
            "省略全部分析日期分量时使用 as_of 或执行开始时的当地瞬间。"
            "部分指定时，以下范围内的缺项取该瞬间的当地分量。"
            "luck_cycles 和 yearly 补到年，comprehensive 和 monthly 补到月，"
            "daily 补到日，hourly 补到时。其余缺项月、日取 1，时分取 0，"
            "但 monthly 缺日取 15。仅传年且按立春换年时，comprehensive、"
            "luck_cycles 和 yearly 锚定该年立春后的首个有效分钟。"
            "不能与 analysis_age 组合。请避开不存在或重复的当地钟时。"
        ),
    )
    analysis_age: int | None = Field(
        default=None,
        ge=0,
        description="显式年龄参考（仅 comprehensive / luck_cycles）；不能与analysis_*分析日期同时传入。",
    )
    birth_time_uncertainty_minutes: int | None = Field(
        default=None,
        ge=0,
        le=120,
        description="仅传用户确认的名义出生参考正负UTC经过分钟范围（comprehensive / luck_cycles）；None表示未提供范围，不表示精确生时。",
    )
    max_age_years: int | None = Field(
        default=None,
        ge=10,
        le=120,
        description="大运时间轴最大年龄上限（仅 scope='luck_cycles' 时可用，默认80）。",
    )
    year_boundary_policy: YearBoundaryPolicy = Field(
        default="lichun", description=_YEAR_BOUNDARY_DESCRIPTION
    )

    @classmethod
    def batch_context_fields(
        cls, arguments: Mapping[str, object]
    ) -> Collection[str] | None:
        """Omit shared window_start/window_end when scope='comprehensive'."""
        if arguments.get("scope", "comprehensive") == "comprehensive":
            return tuple(
                name
                for name in cls.model_fields
                if name not in {"window_start", "window_end"}
            )
        return None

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

    @model_validator(mode="after")
    def _validate_scope_options(self) -> TimingAnalysisRequest:
        if self.analysis_age is not None and self.scope not in {
            "comprehensive",
            "luck_cycles",
        }:
            raise PydanticCustomError(
                "invalid_scope_options",
                f"scope={self.scope!r} 不支持 analysis_age",
                {"path": "analysis_age"},
            )
        if self.birth_time_uncertainty_minutes is not None and self.scope not in {
            "comprehensive",
            "luck_cycles",
        }:
            raise PydanticCustomError(
                "invalid_scope_options",
                f"scope={self.scope!r} 不支持 birth_time_uncertainty_minutes",
                {"path": "birth_time_uncertainty_minutes"},
            )
        if self.max_age_years is not None and self.scope != "luck_cycles":
            raise PydanticCustomError(
                "invalid_scope_options",
                "max_age_years 仅在 scope='luck_cycles' 时有效",
                {"path": "max_age_years"},
            )
        if self.window_start is not None or self.window_end is not None:
            if self.scope == "comprehensive":
                raise PydanticCustomError(
                    "invalid_scope_options",
                    "scope='comprehensive' 不支持 window_start / window_end，请选用 luck_cycles / yearly / monthly / daily / hourly",
                    {"path": "window_start"},
                )
            policy_map: dict[str, WindowPolicy] = {
                "luck_cycles": DayunAnalysisRequest.window_policy,
                "yearly": LiunianAnalysisRequest.window_policy,
                "monthly": LiuyueAnalysisRequest.window_policy,
                "daily": LiuriAnalysisRequest.window_policy,
                "hourly": LiushiAnalysisRequest.window_policy,
            }
            validate_window_bounds(
                self.window_start,
                self.window_end,
                policy_map[self.scope],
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
        "provide birth_hour, birth_time_window, or birth_time_unknown=true (mutually exclusive); birth_time_unknown=true requires omitting birth_hour, birth_minute, and birth_second",
    )

    birth_hour: OptionalUnknownBirthHour = None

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

    birth_hour: OptionalUnknownBirthHour = None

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

    birth_hour: OptionalUnknownBirthHour = None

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
    OptionalUnknownBirthHourMixin,
    TimeWindowMixin,
    OptionalAnalysisClockFields,
    BaziClockRequest,
):
    """Request model for liushi analysis."""

    birth_hour: OptionalUnknownBirthHour = None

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

    birth_hour: int = Field(ge=0, le=23, description="Birth hour (0-23)")
    analysis_year: int | None = Field(default=None, description="Target year")


class LiuyueAnalysisRequest(
    OptionalUnknownBirthHourMixin,
    TimeWindowMixin,
    OptionalAnalysisClockFields,
    BaziClockRequest,
):
    """Request model for liuyue analysis."""

    birth_hour: OptionalUnknownBirthHour = None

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
