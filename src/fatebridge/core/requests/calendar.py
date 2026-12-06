"""Request contracts for calendar."""

from __future__ import annotations

from pydantic import Field, StrictBool, field_validator, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.requests.base import (
    BRANCH_TO_ZH,
    EarthlyBranch,
    FateBridgeBaseRequest,
    RequiredAnalysisClockFields,
    apply_place_location,
)
from fatebridge.core.zeji import (
    BRANCH_ZH_TO_EN,
    DEFAULT_ALMANAC_MAX_DAYS,
    MAX_ALMANAC_WINDOW_DAYS,
    JianchuSlug,
    normalize_jianchu_slug,
)
from fatebridge.utils.civil_time import parse_strict_date_text
from fatebridge.utils.coordinates import parse_geo_coordinate
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.timezones import parse_timezone_name


class JieqiYearRequest(FateBridgeBaseRequest):
    """Request model for annual jieqi helper output."""

    analysis_year: int = Field(
        ge=1, le=9999, description="Target year in 1..9999, e.g. 2028"
    )
    analysis_timezone: str | None = Field(
        default="Asia/Shanghai",
        description="Timezone spec (IANA name or UTC offset, e.g. Asia/Shanghai or +08:00)",
    )
    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Latitude in decimal degrees (e.g. 31.23)",
    )
    analysis_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="Longitude in decimal degrees (e.g. 121.47)",
    )
    analysis_place: str | None = Field(
        default=None,
        description="地点名称（支持离线地名库自动补全 analysis_longitude / analysis_latitude / analysis_timezone）",
    )
    jieqis: list[str] = Field(
        default_factory=list, description="Optional focused jieqi names"
    )

    @field_validator("analysis_latitude", mode="before")
    @classmethod
    def _parse_analysis_latitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="latitude")

    @field_validator("analysis_longitude", mode="before")
    @classmethod
    def _parse_analysis_longitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="longitude")

    @model_validator(mode="after")
    def _resolve_analysis_place(self) -> "JieqiYearRequest":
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


class NongliTimeRequest(RequiredAnalysisClockFields, FateBridgeBaseRequest):
    """Request model for nongli-time helper output."""

    analysis_timezone: str | None = Field(
        default="Asia/Shanghai",
        description="Timezone spec (IANA name or UTC offset, e.g. Asia/Shanghai or +08:00)",
    )
    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Analysis latitude in decimal degrees (e.g. 31.23)",
    )
    use_true_solar_time: bool = Field(
        default=True,
        description="是否按分析经度折算真太阳时（True=真太阳时，False=直接地方时；未提供经度时自动使用直接时间）",
    )

    @field_validator("analysis_latitude", mode="before")
    @classmethod
    def _parse_analysis_latitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="latitude")

    @field_validator("analysis_longitude", mode="before")
    @classmethod
    def _parse_analysis_longitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="longitude")


def _normalize_branch_input(value: object) -> object:
    if isinstance(value, str):
        stripped = value.strip()
        if stripped in BRANCH_ZH_TO_EN:
            return BRANCH_ZH_TO_EN[stripped]
        lowered = stripped.lower()
        if lowered in BRANCH_TO_ZH:
            return lowered
    return value


class LunarToSolarRequest(FateBridgeBaseRequest):
    """Request model for deterministic Lunar-to-Solar conversion."""

    lunar_year: int = Field(
        ge=1899,
        le=2100,
        description="农历年份（1899–2100，对应公历 1900-01-01 至 2100-12-31）",
    )
    lunar_month: int = Field(ge=1, le=12, description="农历月份（1–12）")
    lunar_day: int = Field(ge=1, le=30, description="农历日期（1–30）")
    is_leap_month: StrictBool | None = Field(
        default=None,
        description="是否为闰月；省略或为 null 时若当年存在对应闰月则返回 status='partial' 与双候选",
    )
    timezone: str = Field(
        default="Asia/Shanghai",
        description="参考时区（IANA 时区名或 UTC 偏移，默认 Asia/Shanghai）",
    )

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        try:
            parse_timezone_name(value)
        except ValueError as error:
            raise PydanticCustomError(
                "invalid_timezone",
                f"无效时区: {value!r}",
                {"path": "timezone"},
            ) from error
        return value


class AlmanacWindowRequest(FateBridgeBaseRequest):
    """Request model for deterministic Traditional Chinese Almanac & Zeji range scanning."""

    start_date: str = Field(
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="起始公历日期（YYYY-MM-DD）",
    )
    end_date: str | None = Field(
        default=None,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="结束公历日期（YYYY-MM-DD，含当日）；省略时默认 7 天（start_date + 6 天）；最大跨度 366 天",
    )
    timezone: str = Field(
        default="Asia/Shanghai",
        description="时区（IANA 时区名或 UTC 偏移，默认 Asia/Shanghai）",
    )
    subject_year_branch: EarthlyBranch | None = Field(
        default=None,
        description="可选本命年支（'zi'..'hai'，亦支持中文 '子'..'亥'），用于计算每日六冲/六合/三合/六害/相刑/相破",
    )
    subject_day_branch: EarthlyBranch | None = Field(
        default=None,
        description="可选本命日支（'zi'..'hai'，亦支持中文 '子'..'亥'），用于计算每日地支关系",
    )
    jianchu_in: list[JianchuSlug] | None = Field(
        default=None,
        description="可选建除十二神过滤列表（'jian'..'bi'，亦支持中文 '建'..'闭'）",
    )
    exclude_jianchu: list[JianchuSlug] | None = Field(
        default=None,
        description="可选需排除的建除十二神列表（'jian'..'bi'，亦支持中文 '建'..'闭'）",
    )
    exclude_clash_branches: list[EarthlyBranch] | None = Field(
        default=None,
        description="可选需避冲的地支列表（排除日冲地支命中列表的日期，如 ['wu'] 或 ['午'] 排除子日）",
    )
    only_solar_term_days: StrictBool = Field(
        default=False,
        description="是否仅返回当日存在二十四节气交节的日期",
    )
    huangdao_only: StrictBool = Field(
        default=False,
        description="是否仅保留青龙/明堂/金匮/天德/玉堂/司命六黄道日（十二建神青龙起例）",
    )
    max_days: int = Field(
        default=DEFAULT_ALMANAC_MAX_DAYS,
        ge=1,
        le=MAX_ALMANAC_WINDOW_DAYS,
        description="返回结果最大天数上限（1–366，默认 60）",
    )

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        try:
            parse_timezone_name(value)
        except ValueError as error:
            raise PydanticCustomError(
                "invalid_timezone",
                f"无效时区: {value!r}",
                {"path": "timezone"},
            ) from error
        return value

    @field_validator("subject_year_branch", "subject_day_branch", mode="before")
    @classmethod
    def _normalize_single_branch(cls, value: object) -> object:
        return _normalize_branch_input(value)

    @field_validator("exclude_clash_branches", mode="before")
    @classmethod
    def _normalize_clash_branches(cls, value: object) -> object:
        if isinstance(value, (list, tuple)):
            return [_normalize_branch_input(item) for item in value]
        return value

    @field_validator("jianchu_in", "exclude_jianchu", mode="before")
    @classmethod
    def _normalize_jianchu_list(cls, value: object, info) -> object:  # type: ignore[no-untyped-def]
        if isinstance(value, (list, tuple)):
            normalized: list[object] = []
            field_path = str(getattr(info, "field_name", None) or "jianchu_in")
            for item in value:
                if isinstance(item, str):
                    try:
                        normalized.append(normalize_jianchu_slug(item, path=field_path))
                    except ParameterError:
                        normalized.append(item)
                else:
                    normalized.append(item)
            return normalized
        return value

    @model_validator(mode="after")
    def _validate_date_window(self) -> "AlmanacWindowRequest":
        try:
            start = parse_strict_date_text(self.start_date)
        except ValueError as error:
            raise PydanticCustomError(
                "invalid_calendar_date",
                f"无效起始公历日期: {self.start_date!r}",
                {"path": "start_date"},
            ) from error
        if self.end_date is not None:
            try:
                end = parse_strict_date_text(self.end_date)
            except ValueError as error:
                raise PydanticCustomError(
                    "invalid_calendar_date",
                    f"无效结束公历日期: {self.end_date!r}",
                    {"path": "end_date"},
                ) from error
            if end < start:
                raise PydanticCustomError(
                    "invalid_date_window",
                    f"结束日期 {self.end_date} 早于起始日期 {self.start_date}",
                    {"path": "end_date"},
                )
            if (end - start).days + 1 > MAX_ALMANAC_WINDOW_DAYS:
                raise PydanticCustomError(
                    "window_span_exceeded",
                    f"日期窗口跨度不能超过 {MAX_ALMANAC_WINDOW_DAYS} 天",
                    {"path": "end_date"},
                )
        if self.jianchu_in and self.exclude_jianchu:
            overlap = sorted(set(self.jianchu_in) & set(self.exclude_jianchu))
            if overlap:
                raise PydanticCustomError(
                    "conflicting_jianchu_filters",
                    f"jianchu_in 与 exclude_jianchu 存在交集: {', '.join(overlap)}",
                    {"path": "exclude_jianchu"},
                )
        return self
