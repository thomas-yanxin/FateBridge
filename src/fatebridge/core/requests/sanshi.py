"""Request contracts for SanShi (Liuren, Qimen, Taiyi) and Jinkou."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import ClassVar, Literal

from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.metaphysics.liuren.transmissions import ShehaiMethod
from fatebridge.core.metaphysics.taiyi.calendars import (
    TaiyiHourProfile,
    TaiyiMonthProfile,
    TaiyiYearProfile,
)
from fatebridge.core.metaphysics.taiyi.core import (
    TaiyiShijiProfile,
    TaiyiTablePolicy,
)
from fatebridge.core.requests.base import (
    BRANCH_TO_ZH,
    EarthlyBranch,
    FateBridgeBaseRequest,
    RequiredAnalysisClockFields,
)
from fatebridge.core.requests.birth import (
    BirthDateShorthandMixin,
    BirthTimeShorthandMixin,
    OptionalUnknownBirthHour,
    OptionalUnknownBirthHourMixin,
    _FateBridgeRequestFields,
)
from fatebridge.core.time_window import TimeWindowMixin, WindowPolicy
from fatebridge.utils.birth_input import Gender

MonthGeneralMode = Literal["solar_term", "true_solar_longitude"]
DiurnalMode = Literal["clock", "sunrise_sunset"]
GuirenProfile = Literal["liuren_common_v1", "tanyuan_xieji_v1"]
DEFAULT_GUIREN_PROFILE: GuirenProfile = "liuren_common_v1"


class QimenOptions(FateBridgeBaseRequest):
    """Typed Qi Men Dun Jia configuration options."""

    layout: Literal["direct", "fei"] = Field(
        default="direct",
        description="排盘法：direct（转盘）或 fei（飞盘）。",
    )
    ju_method: Literal["zhirun", "chaibu", "maoshan"] = Field(
        default="zhirun",
        description="定局法：zhirun（默认置闰）、chaibu（拆补）或 maoshan（茅山）。",
    )
    lodging_policy: Literal["kun2", "gen8", "yin_gen_yang_kun"] = Field(
        default="kun2",
        description="转盘中五寄宫：kun2（默认寄坤二）、gen8（寄艮八）或 yin_gen_yang_kun（阳遁寄坤阴遁寄艮）。",
    )
    god_profile: Literal["yanyi_text", "yanyi_diagrams"] = Field(
        default="yanyi_text",
        description="八神表：yanyi_text（默认卷三正文）或 yanyi_diagrams（卷四圆图）。",
    )
    season_profile: Literal[
        "yanyi_vol1_verse", "yanyi_vol3_table", "yanyi_vol3_prose"
    ] = Field(
        default="yanyi_vol1_verse",
        description="九星旺衰表：yanyi_vol1_verse（默认卷一烟波钓叟赋）、yanyi_vol3_table（卷三表）或 yanyi_vol3_prose（卷三正文）。",
    )


class TaiyiOptions(FateBridgeBaseRequest):
    """Typed Taiyi Shenshu calculation mode and edition-profile options."""

    calculation_mode: Literal["year", "month", "day", "hour", "minute", "fate"] = Field(
        default="year",
        description="year年计；month按十二节月；day按日计（金镜/金钥匙）；hour按所选时计；minute刻家太乙；fate太乙命法十二宫。",
    )
    hour_profile: TaiyiHourProfile | None = Field(
        default=None,
        description="仅hour时计：省略用jinjing_hour_solstice_v1（至点置一）；key_hour_winter_jiazi_v1按金钥匙冬至前甲子日连续积时、时支合神和阴阳四门。",
    )
    month_profile: TaiyiMonthProfile | None = Field(
        default=None,
        description="仅month：省略为jinjing_month_jie_360_v1；key_month_tianzheng_jie_v1采用金钥匙完年乘十二、加天地二正和本月名义序。",
    )
    year_profile: TaiyiYearProfile | None = Field(
        default=None,
        description="仅year：省略或jinjing_year_lunar_civil_v1用通用现代农历岁首；jinjing_year_historical_table_v1选381—385晋历主表；jinjing_year_qiliang_table_v1选501—505齐梁史历表。",
    )
    shiji_profile: TaiyiShijiProfile | None = Field(
        default=None,
        description=(
            "始击来源。默认 jinjing_vol2_rotation_v1 按《金镜》卷二推演。"
            "jinjing_vol3_table_v1 对阴遁37、43、44局采用卷三表列始击并按卷二重算客算。"
            "jinjing_vol3_table_literal_v1 对这三局采用卷三表列始击和客算。"
        ),
    )
    table_policy: TaiyiTablePolicy = Field(
        default="computed",
        description="局表口径：computed（默认依算法推算）或 printed_table（采印本刊本表列异数）。",
    )

    @model_validator(mode="after")
    def _validate_mode_profiles(self) -> "TaiyiOptions":
        if self.year_profile is not None and self.calculation_mode != "year":
            raise ValueError("year_profile仅用于year年计")
        if self.month_profile is not None and self.calculation_mode != "month":
            raise ValueError("month_profile仅用于month月计")
        if self.hour_profile is not None and self.calculation_mode != "hour":
            raise ValueError(
                "hour_profile仅用于hour时计，不能用于年计、月计、日计、刻计或命法"
            )
        return self


class LiurenChartRequest(RequiredAnalysisClockFields, FateBridgeBaseRequest):
    """Request model for Liu Ren divination."""

    guiren_profile: GuirenProfile = Field(
        default=DEFAULT_GUIREN_PROFILE,
        description="大六壬昼夜贵人表：liuren_common_v1 为既有表；tanyuan_xieji_v1 按探原日夜贵人歌。",
    )
    is_diurnal: bool | None = Field(
        default=None,
        description="显式昼贵/夜贵：true 昼、false 夜；省略按 diurnal_mode（默认卯至申昼、酉至寅夜）。",
    )
    diurnal_mode: DiurnalMode = Field(
        default="clock",
        description="昼夜贵人分界：clock（默认卯至申昼）或 sunrise_sunset（需经纬度按日出日没定昼夜）。",
    )
    month_general_mode: MonthGeneralMode = Field(
        default="solar_term",
        description="月将换将规则：solar_term（默认中气换将）或 true_solar_longitude（太阳真黄经30度过宫）。",
    )
    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="起课纬度（与 analysis_longitude 合用供 sunrise_sunset 昼夜界定）",
    )
    shehai_method: ShehaiMethod = Field(
        default="depth_first",
        description="涉害取传法：depth_first（默认深浅度法）或 meng_zhong_first（孟仲季法）。",
    )
    harm_include_terminal: bool = Field(
        default=False,
        description="涉害计数是否包含地支本位终点（默认 false）。",
    )
    gender: Gender | None = Field(
        default="unknown",
        description="性别（可选）。规范值：male / female / unknown；省略默认 unknown。",
    )
    use_true_solar_time: bool = Field(
        default=True,
        description="Enable true solar time correction (default on — 式占 keys off the apparent-solar 时辰)",
    )
    birth_date: str | None = Field(
        default=None,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="问课对象公历出生日期（YYYY-MM-DD），自动换算出生年干支、本命年支与行年岁序",
    )
    year_boundary_policy: Literal["lunar_new_year", "lichun"] = Field(
        default="lunar_new_year",
        description="换年口径：lunar_new_year（正月初一，默认）或 lichun（立春）；跨界时报告分歧",
    )


class LiurenYearlyTimingRequest(
    TimeWindowMixin,
    OptionalUnknownBirthHourMixin,
    RequiredAnalysisClockFields,
    _FateBridgeRequestFields,
):
    """Request model for Liu Ren runyear analysis."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(max_span_years=100)

    birth_hour: OptionalUnknownBirthHour = None

    birth_timezone: str | None = Field(
        default=None,
        description="出生民用时区；显式值优先，否则按唯一解析的birth_place补全。出生与分析瞬间均转换到该时区计算农历虚岁，不移动分析课盘。",
    )
    birth_utc_offset: str | None = Field(
        default=None,
        description="出生民用钟时的明确UTC偏移，格式±HH:MM或±HH:MM:SS；与出生时区核对并选择重复时刻，不替换命名时区。",
    )
    guiren_profile: GuirenProfile = Field(
        default=DEFAULT_GUIREN_PROFILE,
        description="大六壬昼夜贵人表：liuren_common_v1 或 tanyuan_xieji_v1。",
    )
    is_diurnal: bool | None = Field(
        default=None, description="分析时刻是否按昼贵起课；省略按时支区分昼夜。"
    )
    diurnal_mode: DiurnalMode = Field(
        default="clock",
        description="昼夜贵人分界：clock（默认卯至申昼）或 sunrise_sunset（需经纬度按日出日没定昼夜）。",
    )
    month_general_mode: MonthGeneralMode = Field(
        default="solar_term",
        description="月将换将规则：solar_term（默认中气换将）或 true_solar_longitude（太阳真黄经过宫）。",
    )
    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="起课纬度（与 analysis_longitude 合用供 sunrise_sunset 昼夜界定）",
    )
    shehai_method: ShehaiMethod = Field(
        default="depth_first",
        description="涉害取传法：depth_first（默认）或 meng_zhong_first。",
    )
    harm_include_terminal: bool = Field(
        default=False,
        description="涉害计数是否包含地支本位终点（默认 false）。",
    )
    use_true_solar_time: bool = Field(
        default=True,
        description="Enable true solar time correction (default on — 式占 keys off the apparent-solar 时辰)",
    )
    year_boundary_policy: Literal["lunar_new_year", "lichun"] = Field(
        default="lunar_new_year",
        description="换年口径：lunar_new_year（正月初一，默认）或 lichun（立春）。",
    )


class LiurenUnifiedRequest(
    BirthTimeShorthandMixin,
    BirthDateShorthandMixin,
    TimeWindowMixin,
    RequiredAnalysisClockFields,
    FateBridgeBaseRequest,
):
    """Unified request contract for Liu Ren chart casting (mode='chart') and runyear timing (mode='yearly_timing')."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(max_span_years=100)

    mode: Literal["chart", "yearly_timing"] = Field(
        default="chart",
        description="六壬模式：chart（默认：起课四课三传天将）| yearly_timing（按出生年干支与虚岁推算行年及起课）。",
    )
    name: str | None = Field(
        default=None, description="姓名（可选，mode='yearly_timing' 使用）"
    )
    gender: Gender | None = Field(
        default="unknown",
        description="性别（可选）。规范值：male / female / unknown；省略默认 unknown。",
    )
    birth_year: int | None = Field(
        default=None,
        description="出生年份（mode='yearly_timing' 必填，或由 birth_date 自动补全）",
    )
    birth_month: int | None = Field(
        default=None, ge=1, le=12, description="出生月份 (1-12)"
    )
    birth_day: int | None = Field(
        default=None, ge=1, le=31, description="出生日 (1-31)"
    )
    birth_hour: OptionalUnknownBirthHour = None
    birth_time_unknown: bool = Field(
        default=False,
        description="明确声明出生时辰未知（仅 mode='yearly_timing'）；为 true 时须省略 birth_hour/minute/second",
    )
    birth_minute: int | None = Field(
        default=None, ge=0, le=59, description="出生分钟 (0-59)"
    )
    birth_second: int | None = Field(
        default=None, ge=0, le=59, strict=True, description="出生秒数 (0-59)"
    )
    birth_place: str | None = Field(
        default=None, description="出生地（mode='yearly_timing' 可解析时区）"
    )
    birth_timezone: str | None = Field(
        default=None,
        description="出生民用时区（mode='yearly_timing'）",
    )
    birth_utc_offset: str | None = Field(
        default=None,
        description="出生民用钟时的明确UTC偏移（±HH:MM 或 ±HH:MM:SS，mode='yearly_timing'）",
    )
    birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="出生经度（可选）"
    )
    guiren_profile: GuirenProfile = Field(
        default=DEFAULT_GUIREN_PROFILE,
        description="大六壬昼夜贵人表：liuren_common_v1 或 tanyuan_xieji_v1。",
    )
    is_diurnal: bool | None = Field(
        default=None,
        description="显式昼贵/夜贵：true 昼、false 夜；省略按 diurnal_mode（默认卯至申昼、酉至寅夜）。",
    )
    diurnal_mode: DiurnalMode = Field(
        default="clock",
        description="昼夜贵人分界：clock（默认卯至申昼）或 sunrise_sunset（需经纬度按日出日没定昼夜）。",
    )
    month_general_mode: MonthGeneralMode = Field(
        default="solar_term",
        description="月将换将规则：solar_term（默认中气换将）或 true_solar_longitude（太阳真黄经30度过宫）。",
    )
    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="起课纬度（与 analysis_longitude 合用供 sunrise_sunset 昼夜界定）",
    )
    shehai_method: ShehaiMethod = Field(
        default="depth_first",
        description="涉害取传法：depth_first（默认深浅度法）或 meng_zhong_first（孟仲季法）。",
    )
    harm_include_terminal: bool = Field(
        default=False,
        description="涉害计数是否包含地支本位终点（默认 false）。",
    )
    use_true_solar_time: bool = Field(
        default=True,
        description="Enable true solar time correction (default on — 式占 keys off the apparent-solar 时辰)",
    )
    year_boundary_policy: Literal["lunar_new_year", "lichun"] = Field(
        default="lunar_new_year",
        description="换年口径：lunar_new_year（正月初一，默认）或 lichun（立春）；跨界时报告分歧",
    )

    @classmethod
    def batch_context_fields(
        cls, arguments: Mapping[str, object]
    ) -> Collection[str] | None:
        """Omit shared window_start/window_end when mode='chart'."""
        if arguments.get("mode", "chart") == "chart":
            return tuple(
                name
                for name in cls.model_fields
                if name not in {"window_start", "window_end"}
            )
        return None

    @model_validator(mode="after")
    def _validate_mode_inputs(self) -> LiurenUnifiedRequest:
        if self.mode == "chart":
            if self.window_start is not None or self.window_end is not None:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    "mode='chart' 不支持 window_start / window_end，请改用 mode='yearly_timing'",
                    {"path": "window_start"},
                )
            if self.birth_hour is not None or self.birth_time_unknown:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    "mode='chart' 不需要 birth_hour / birth_time_unknown，请改用 mode='yearly_timing'",
                    {"path": "birth_hour"},
                )
            return self
        yearly_payload: dict[str, object] = {}
        for k in LiurenYearlyTimingRequest.model_fields:
            if k in self.model_fields_set or getattr(self, k, None) is not None:
                yearly_payload[k] = getattr(self, k)
        validated = LiurenYearlyTimingRequest.model_validate(yearly_payload)
        for k in (
            "birth_year",
            "birth_month",
            "birth_day",
            "birth_hour",
            "birth_minute",
            "birth_place",
            "birth_timezone",
            "birth_longitude",
            "analysis_year",
            "analysis_month",
            "analysis_day",
            "analysis_hour",
            "analysis_timezone",
            "analysis_longitude",
        ):
            setattr(self, k, getattr(validated, k))
        return self

    def service_inputs(self) -> dict[str, object]:
        data = super().service_inputs()
        for k in ("birth_date", "birth_calendar", "birth_is_leap_month", "birth_time"):
            data.pop(k, None)
        if self.mode == "yearly_timing":
            data["true_solar_explicit"] = "use_true_solar_time" in self.model_fields_set
        return data


class QimenAnalysisRequest(RequiredAnalysisClockFields, FateBridgeBaseRequest):
    """Request model for Qi Men analysis."""

    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="起局纬度（可选）",
    )
    qimen_options: QimenOptions = Field(
        default_factory=QimenOptions,
        description="奇门选项：ju_method=zhirun（默认置闰）/chaibu（拆补）/maoshan（茅山）；god_profile=yanyi_text（默认卷三正文）/yanyi_diagrams（卷四圆图）；season_profile=yanyi_vol1_verse（默认卷一赋）/yanyi_vol3_table/yanyi_vol3_prose；layout=direct/fei。",
    )
    use_true_solar_time: bool = Field(
        default=True,
        description="Enable true solar time correction (default on — 奇门 定局 keys off the apparent-solar 时辰)",
    )


class TaiyiAnalysisRequest(RequiredAnalysisClockFields, TaiyiOptions):
    """Request model for Taiyi analysis."""

    analysis_year: int = Field(
        description="推算公历年，例如2026；历史儒略历标签须先明确转换，不按1582年自动切换历制。"
    )
    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="起局纬度（可选）",
    )
    gender: Gender | None = Field(
        default="unknown",
        description=(
            "性别（可选）。规范值：male / female / unknown；"
            "省略默认 unknown；当前年计不使用性别定局。"
        ),
    )
    use_true_solar_time: bool = Field(
        default=False,
        description="年计农历岁首按输入钟表日期；月计按真实节气瞬间；日/时计为true时用真太阳钟，为false时按时区钟表计数。",
    )

    @model_validator(mode="after")
    def _require_explicit_minute_for_minute_mode(self) -> "TaiyiAnalysisRequest":
        if (
            self.calculation_mode == "minute"
            and "analysis_minute" not in self.model_fields_set
        ):
            raise PydanticCustomError(
                "missing_analysis_minute",
                "太乙刻计 (calculation_mode='minute') 须显式提供 analysis_minute，不能按默认 0 分起刻。",
                {"path": "analysis_minute"},
            )
        return self


class JinkouAnalysisRequest(RequiredAnalysisClockFields, FateBridgeBaseRequest):
    """Request model for Jin Kou analysis."""

    is_diurnal: bool | None = Field(
        default=None,
        description="显式昼贵/夜贵：true 昼、false 夜；省略按 diurnal_mode（默认卯至申昼、酉至寅夜）。",
    )
    diurnal_mode: DiurnalMode = Field(
        default="clock",
        description="昼夜贵人分界：clock（默认卯至申昼）或 sunrise_sunset（需经纬度按日出日没定昼夜）。",
    )
    month_general_mode: MonthGeneralMode = Field(
        default="solar_term",
        description="月将换将规则：solar_term（默认中气换将）或 true_solar_longitude（太阳真黄经过宫）。",
    )
    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="起课纬度（与 analysis_longitude 合用供 sunrise_sunset 昼夜界定）",
    )
    gender: Gender | None = Field(
        default="unknown",
        description="性别（可选）。规范值：male / female / unknown；省略默认 unknown。",
    )
    use_true_solar_time: bool = Field(
        default=True,
        description="Enable true solar time correction (default on — 式占 keys off the apparent-solar 时辰)",
    )
    di_fen: EarthlyBranch | None = Field(
        default=None,
        description="地分十二地支（英文拼音：zi..hai）；不填按时支作软件回退。",
    )
    natal_branch: EarthlyBranch | None = Field(
        default=None,
        description="问课对象已确认的本命年支（英文拼音：zi..hai），用于京本将命大绝配对及本命另课。省略且已给birth_year_ganzhi时取其年支；两者并给须一致。",
    )
    birth_year_ganzhi: str | None = Field(
        default=None,
        strict=True,
        description="已确认的完整出生年干支，须属六十甲子；供京本六甲旬起行年、本命年支和本命另课。",
    )
    year_fate_age: int | None = Field(
        default=None,
        strict=True,
        ge=1,
        le=150,
        description="明确提供的一岁起算行年岁序，非周岁。与出生年干支及已知男/女齐备才另起行年课。",
    )
    birth_date: str | None = Field(
        default=None,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="问课对象公历出生日期（YYYY-MM-DD），自动换算出生年干支、本命年支与行年岁序",
    )
    year_boundary_policy: Literal["lunar_new_year", "lichun"] = Field(
        default="lunar_new_year",
        description="换年口径：lunar_new_year（正月初一，默认）或 lichun（立春）；跨界时报告分歧",
    )

    @model_validator(mode="after")
    def consistent_jinkou_natal_facts(self) -> "JinkouAnalysisRequest":
        from fatebridge.core.metaphysics.jinkou.year_fate import (
            confirmed_natal_branch,
        )

        natal_branch_zh = (
            BRANCH_TO_ZH[self.natal_branch] if self.natal_branch is not None else None
        )
        confirmed_natal_branch(
            self.birth_year_ganzhi, natal_branch_zh, self.year_fate_age
        )
        return self


class SanShiUnitedRequest(RequiredAnalysisClockFields, FateBridgeBaseRequest):
    """Request model for sanshi_combined_chart."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "use_true_solar_time=true requires analysis_longitude (or supported analysis_place)",
    )

    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="起局纬度（可选，供大六壬等扩展定位使用）",
    )
    qimen_options: QimenOptions = Field(
        default_factory=QimenOptions,
        description="奇门选项：layout=direct（转盘）或 fei（飞盘）；ju_method=zhirun（置闰）/chaibu（拆补）/maoshan（茅山）；lodging_policy=kun2/gen8/yin_gen_yang_kun；god_profile=yanyi_text/yanyi_diagrams；season_profile=yanyi_vol1_verse/yanyi_vol3_table/yanyi_vol3_prose。",
    )
    taiyi_options: TaiyiOptions = Field(
        default_factory=TaiyiOptions,
        description="太乙选项：calculation_mode=year/month/day/hour/minute/fate（默认year）；year_profile 仅用于 year（默认 jinjing_year_lunar_civil_v1，可选 381—385 晋历主表或 501—505 齐梁史历表）；month_profile 仅用于 month；hour_profile 仅用于 hour；shiji_profile 与 table_policy 控制始击与局表口径。",
    )
    liuren_yue: EarthlyBranch | None = Field(
        default=None,
        description="可选大六壬月将覆盖（英文地支枚举：zi..hai）。",
    )
    liuren_is_diurnal: bool | None = Field(
        default=None,
        description="可选大六壬昼夜贵人覆盖：true 昼、false 夜。",
    )
    liuren_guiren_profile: GuirenProfile = Field(
        default=DEFAULT_GUIREN_PROFILE,
        description="六壬贵人本位：liuren_common_v1（默认通行表）或 tanyuan_xieji_v1（探原协纪表）。",
    )
    liuren_diurnal_mode: DiurnalMode = Field(
        default="clock",
        description="六壬昼夜贵人分界：clock（默认卯至申昼）或 sunrise_sunset（需经纬度按日出日没定昼夜）。",
    )
    liuren_month_general_mode: MonthGeneralMode = Field(
        default="solar_term",
        description="六壬月将换将规则：solar_term（默认中气换将）或 true_solar_longitude（太阳真黄经30度过宫）。",
    )
    liuren_shehai_method: ShehaiMethod = Field(
        default="depth_first",
        description="六壬涉害取传法：depth_first（默认深浅度法）或 meng_zhong_first（孟仲季法）。",
    )
    liuren_harm_include_terminal: bool = Field(
        default=False,
        description="六壬涉害计数是否包含地支本位终点（默认 false）。",
    )
    use_true_solar_time: bool = Field(
        default=True,
        description="Enable local true solar time correction before sanshi aggregation (default on — 式占 keys off the apparent-solar 时辰)",
    )
    corner_lodging: Literal["unassessed", "first_branch", "second_branch", "both"] = (
        Field(
            default="both",
            description="四维及中宫对应六壬地支寄支方式：both（默认并列同宫两支）、first_branch、second_branch 或 unassessed。",
        )
    )

    @model_validator(mode="after")
    def _validate_sanshi_longitude(self) -> "SanShiUnitedRequest":
        if (
            self.analysis_longitude is None
            and "use_true_solar_time" not in self.model_fields_set
        ):
            self.use_true_solar_time = False
        if self.use_true_solar_time and self.analysis_longitude is None:
            raise PydanticCustomError(
                "missing_coordinates",
                "真太阳时修正需要 analysis_longitude，或提供 FateBridge 支持的 analysis_place 自动补全经度",
                {"path": "analysis_longitude"},
            )
        if (
            self.taiyi_options.calculation_mode == "minute"
            and "analysis_minute" not in self.model_fields_set
        ):
            raise PydanticCustomError(
                "missing_analysis_minute",
                "太乙刻计 (calculation_mode='minute') 须显式提供 analysis_minute，不能按默认 0 分起刻。",
                {"path": "analysis_minute"},
            )
        return self
