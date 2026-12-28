"""Request contracts for calendar."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, StrictBool, ValidationInfo, field_validator, model_validator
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
    MAX_ALMANAC_REVERSE_WINDOW_DAYS,
    MAX_ALMANAC_WINDOW_DAYS,
    JianchuSlug,
    normalize_branch_zh,
    normalize_ganzhi_zh,
    normalize_jianchu_slug,
    normalize_mansion_28_zh,
    normalize_stem_zh,
)
from fatebridge.utils.civil_time import parse_strict_date_text
from fatebridge.utils.coordinates import parse_geo_coordinate
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.timezones import parse_timezone_name


class JieqiYearRequest(FateBridgeBaseRequest):
    """Request model for annual jieqi helper output."""

    analysis_year: int = Field(
        ge=1,
        le=9999,
        description=(
            "Target year in 1..9999, e.g. 2028. Years 1..3002 work offline "
            "(1800..2200 with analytic fallback); 3003..9999 require DE441 ephemeris files."
        ),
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
        default=None,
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

    @model_validator(mode="after")
    def _validate_nongli_clock(self) -> "NongliTimeRequest":
        if self.analysis_timezone is None and self.analysis_longitude is not None:
            raise PydanticCustomError(
                "timezone_required_with_longitude",
                "提供了 analysis_longitude 时必须同时提供 analysis_timezone（或 analysis_place）",
                {"path": "analysis_timezone"},
            )
        if self.analysis_timezone is None:
            self.analysis_timezone = "Asia/Shanghai"
        return self

    def service_inputs(self) -> dict[str, object]:
        data = super().service_inputs()
        data["true_solar_explicit"] = "use_true_solar_time" in self.model_fields_set
        return data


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


def _normalize_str_list(
    value: object,
    normalizer: object,
    *,
    path: str,
) -> object:
    if not isinstance(value, (list, tuple)):
        return value
    if not callable(normalizer):
        return value
    out: list[object] = []
    for item in value:
        if isinstance(item, str):
            try:
                out.append(normalizer(item, path=path))
            except ParameterError as error:
                raw_code = error.issues[0].get("code") if error.issues else None
                code = str(raw_code) if raw_code else "invalid_parameter"
                raise PydanticCustomError(code, str(error), {"path": path}) from error
        else:
            out.append(item)
    return out


class AlmanacWindowRequest(FateBridgeBaseRequest):
    """Request model for deterministic Traditional Chinese Almanac & Zeji range scanning."""

    start_date: str = Field(
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="起始公历日期（YYYY-MM-DD）",
    )
    end_date: str | None = Field(
        default=None,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="结束公历日期（含当日）；省略时默认7天；常规上限366天，指定 day_pillar_in 或农历月+日反查时上限3660天",
    )
    timezone: str = Field(
        default="Asia/Shanghai",
        description=(
            "时区（IANA 时区名或 UTC 偏移，默认 Asia/Shanghai）。"
            "整日不存在的当地日期列入 skipped_civil_dates，不计入扫描或匹配天数。"
        ),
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
    day_pillar_in: list[str] | None = Field(
        default=None,
        description="日柱干支反查过滤（六十甲子，如 ['甲子']）",
    )
    day_stem_in: list[str] | None = Field(
        default=None,
        description="日干过滤（'甲'..'癸' 或 'jia'..'gui'）",
    )
    day_branch_in: list[str] | None = Field(
        default=None,
        description="日支过滤（'子'..'亥' 或 'zi'..'hai'）",
    )
    month_branch_in: list[str] | None = Field(
        default=None,
        description="节气月支过滤（'子'..'亥' 或 'zi'..'hai'）",
    )
    mansion_28_in: list[str] | None = Field(
        default=None,
        description="二十八宿过滤（'角'..'轸' / '角宿' / '角木蛟'）",
    )
    lunar_month: int | None = Field(
        default=None,
        ge=1,
        le=12,
        description="农历月过滤（1–12）",
    )
    lunar_day: int | None = Field(
        default=None,
        ge=1,
        le=30,
        description="农历日过滤（1–30）",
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
    def _normalize_jianchu_list(cls, value: object, info: ValidationInfo) -> object:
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

    @field_validator("day_pillar_in", mode="before")
    @classmethod
    def _normalize_day_pillars(cls, value: object) -> object:
        return _normalize_str_list(value, normalize_ganzhi_zh, path="day_pillar_in")

    @field_validator("day_stem_in", mode="before")
    @classmethod
    def _normalize_day_stems(cls, value: object) -> object:
        return _normalize_str_list(value, normalize_stem_zh, path="day_stem_in")

    @field_validator("day_branch_in", "month_branch_in", mode="before")
    @classmethod
    def _normalize_filter_branches(cls, value: object, info: ValidationInfo) -> object:
        field_path = str(getattr(info, "field_name", None) or "day_branch_in")
        return _normalize_str_list(
            value,
            lambda item, *, path: normalize_branch_zh(item, path=path),
            path=field_path,
        )

    @field_validator("mansion_28_in", mode="before")
    @classmethod
    def _normalize_mansions_28(cls, value: object) -> object:
        return _normalize_str_list(value, normalize_mansion_28_zh, path="mansion_28_in")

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
            has_reverse = bool(self.day_pillar_in) or (
                self.lunar_month is not None and self.lunar_day is not None
            )
            max_span = (
                MAX_ALMANAC_REVERSE_WINDOW_DAYS
                if has_reverse
                else MAX_ALMANAC_WINDOW_DAYS
            )
            if (end - start).days + 1 > max_span:
                raise PydanticCustomError(
                    "window_span_exceeded",
                    f"日期窗口跨度不能超过 {max_span} 天",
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


class AlmanacSearchFilter(FateBridgeBaseRequest):
    """Almanac predicate group for date_window_search."""

    day_pillar_in: list[str] | None = None
    day_stem_in: list[str] | None = None
    day_branch_in: list[str] | None = None
    month_branch_in: list[str] | None = None
    hour_pillar_in: list[str] | None = None
    hour_branch_in: list[str] | None = None
    jianchu_in: list[str] | None = None
    exclude_jianchu: list[str] | None = None
    exclude_clash_branches: list[str] | None = None
    mansion_28_in: list[str] | None = None
    huangdao_only: StrictBool = False
    only_solar_term_days: StrictBool = False
    lunar_month: int | None = Field(default=None, ge=1, le=12)
    lunar_day: int | None = Field(default=None, ge=1, le=30)

    @field_validator("day_pillar_in", "hour_pillar_in", mode="before")
    @classmethod
    def _norm_pillars(cls, value: object, info: ValidationInfo) -> object:
        field_path = str(getattr(info, "field_name", None) or "day_pillar_in")
        return _normalize_str_list(
            value, normalize_ganzhi_zh, path=f"almanac.{field_path}"
        )

    @field_validator("day_stem_in", mode="before")
    @classmethod
    def _norm_stems(cls, value: object) -> object:
        return _normalize_str_list(value, normalize_stem_zh, path="almanac.day_stem_in")

    @field_validator(
        "day_branch_in",
        "month_branch_in",
        "hour_branch_in",
        "exclude_clash_branches",
        mode="before",
    )
    @classmethod
    def _norm_branches(cls, value: object, info: ValidationInfo) -> object:
        field_path = str(getattr(info, "field_name", None) or "day_branch_in")
        return _normalize_str_list(
            value,
            lambda item, *, path: normalize_branch_zh(item, path=path),
            path=f"almanac.{field_path}",
        )

    @field_validator("mansion_28_in", mode="before")
    @classmethod
    def _norm_mansions(cls, value: object) -> object:
        return _normalize_str_list(
            value, normalize_mansion_28_zh, path="almanac.mansion_28_in"
        )


class WesternAspectPredicate(FateBridgeBaseRequest):
    """Orb-constrained longitudinal aspect condition between two bodies."""

    body_a: str
    body_b: str
    aspect: Literal["conjunction", "sextile", "square", "trine", "opposition"]
    max_orb: float = Field(default=3.0, gt=0.0, le=15.0)


class WesternSearchFilter(FateBridgeBaseRequest):
    """Western tropical ephemeris predicate group for date_window_search."""

    planet_in_sign: dict[str, list[str]] | None = Field(
        default=None,
        description="Body ID -> tropical sign slugs (e.g. {'sun': ['aries']}).",
    )
    retrograde_in: list[str] | None = Field(
        default=None,
        description="Body IDs required to be retrograde (e.g. ['mercury']).",
    )
    exclude_retrograde: list[str] | None = Field(
        default=None,
        description="Body IDs required to be direct (not retrograde).",
    )
    moon_phase_in: list[str] | None = Field(
        default=None,
        description=(
            "Allowed slugs: new_moon, waxing_crescent, first_quarter, waxing_gibbous, "
            "full_moon, waning_gibbous, last_quarter, waning_crescent."
        ),
    )
    aspects: list[WesternAspectPredicate] | None = None
    exclude_moon_void_of_course: StrictBool = False


class VedicSearchFilter(FateBridgeBaseRequest):
    """Vedic sidereal & Panchanga predicate group for date_window_search."""

    paksha_in: list[Literal["shukla", "krishna"]] | None = None
    tithi_in: list[int] | None = None
    nakshatra_in: list[str] | None = Field(
        default=None,
        description="Allowed Nakshatra names (e.g. Ashwini, Rohini, Pushya).",
    )
    yoga_in: list[str] | None = Field(
        default=None,
        description="Allowed Panchanga Yoga names (e.g. Siddha, Amrita).",
    )
    karana_in: list[str] | None = Field(
        default=None,
        description="Allowed Karana names (e.g. Bava, Balava, Vishti).",
    )
    sidereal_planet_in_sign: dict[str, list[str]] | None = Field(
        default=None,
        description="Body ID -> sidereal rashi/sign slugs.",
    )


class DateWindowSearchRequest(FateBridgeBaseRequest):
    """Request model for cross-tradition deterministic date & window reverse lookup."""

    start_date: str = Field(
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="起始公历日期（YYYY-MM-DD）",
    )
    end_date: str = Field(
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="结束公历日期（YYYY-MM-DD，含当日）",
    )
    timezone: str = Field(
        default="Asia/Shanghai",
        description="参考时区（默认 Asia/Shanghai）",
    )
    granularity: Literal["day", "shichen", "hour"] = Field(
        default="day",
        description="扫描粒度：day（默认，366/3660天）/ shichen（<=31天）/ hour（<=14天）",
    )
    reference_clock: str = Field(
        default="12:00:00",
        description="day 粒度采样时刻 HH:MM:SS（默认 12:00:00）",
    )
    almanac: AlmanacSearchFilter | None = Field(
        default=None,
        description="黄历与干支条件",
    )
    western: WesternSearchFilter | None = Field(
        default=None,
        description="热带星历行星与月相/相位/空亡条件",
    )
    vedic: VedicSearchFilter | None = Field(
        default=None,
        description="恒星黄道 Panchanga 与宫位条件",
    )
    ayanamsa: Literal["lahiri", "true_citra", "raman", "kp", "true_pushya"] = Field(
        default="lahiri",
        description="印占岁差体系（默认 lahiri）",
    )
    max_results: int = Field(
        default=50,
        ge=1,
        le=200,
        description="最大返回命中条数（1–200，默认 50）",
    )

    @field_validator("timezone")
    @classmethod
    def _validate_search_timezone(cls, value: str) -> str:
        try:
            parse_timezone_name(value)
        except ValueError as error:
            raise PydanticCustomError(
                "invalid_timezone",
                f"无效时区: {value!r}",
                {"path": "timezone"},
            ) from error
        return value

    @model_validator(mode="after")
    def _validate_search_window(self) -> "DateWindowSearchRequest":
        try:
            start = parse_strict_date_text(self.start_date)
        except ValueError as error:
            raise PydanticCustomError(
                "invalid_calendar_date",
                f"无效起始公历日期: {self.start_date!r}",
                {"path": "start_date"},
            ) from error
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
        has_predicates = bool(
            (self.almanac and self.almanac.model_dump(exclude_defaults=True))
            or (self.western and self.western.model_dump(exclude_defaults=True))
            or (self.vedic and self.vedic.model_dump(exclude_defaults=True))
        )
        if not has_predicates:
            raise PydanticCustomError(
                "missing_search_predicates",
                "至少须在 almanac、western 或 vedic 中提供一项过滤条件",
                {"path": "almanac"},
            )
        return self
