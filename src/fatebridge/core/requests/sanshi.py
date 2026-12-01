"""Request contracts for SanShi (Liuren, Qimen, Taiyi) and Jinkou."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field, StrictInt, model_validator

from fatebridge.core.requests.base import (
    BRANCH_TO_ZH,
    EarthlyBranch,
    FateBridgeBaseRequest,
    RequiredAnalysisClockFields,
)
from fatebridge.core.requests.birth import (
    OPTIONAL_UNKNOWN_BIRTH_HOUR_FIELD,
    FateBridgeRequest,
    OptionalUnknownBirthHourMixin,
)
from fatebridge.core.time_window import TimeWindowMixin, WindowPolicy
from fatebridge.utils.birth_input import Gender

ShehaiMethod = Literal["depth_first", "meng_zhong_first"]
MonthGeneralMode = Literal["solar_term", "true_solar_longitude"]
DiurnalMode = Literal["clock", "sunrise_sunset"]
TaiyiDayProfile = Literal["jinjing_day_v1", "key_day_winter_jiazi_v1"]
TaiyiTablePolicy = Literal["computed", "printed_table"]
GuirenProfile = Literal["liuren_common_v1", "tanyuan_xieji_v1"]
DEFAULT_GUIREN_PROFILE: GuirenProfile = "liuren_common_v1"
TaiyiHourProfile = Literal["jinjing_hour_solstice_v1", "key_hour_winter_jiazi_v1"]
TaiyiMonthProfile = Literal["jinjing_month_jie_360_v1", "key_month_tianzheng_jie_v1"]
TaiyiYearProfile = Literal[
    "jinjing_year_lunar_civil_v1",
    "jinjing_year_historical_table_v1",
    "jinjing_year_qiliang_table_v1",
]
TaiyiShijiProfile = Literal[
    "jinjing_vol2_rotation_v1",
    "jinjing_vol3_table_v1",
    "jinjing_vol3_table_literal_v1",
]


class QimenOptions(FateBridgeBaseRequest):
    """Typed Qi Men Dun Jia configuration options."""

    layout: Literal["direct", "rotating", "fei"] = Field(
        default="direct",
        description="排盘法：direct/rotating（转盘）或 fei（飞盘）。",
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
    palace_shift: StrictInt = Field(
        default=0,
        ge=0,
        le=0,
        description="宫位偏移（当前仅支持 0）。",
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
    day_profile: TaiyiDayProfile | None = Field(
        default=None,
        description="仅day日计：jinjing_day_v1（默认）或 key_day_winter_jiazi_v1（金钥匙冬至前甲子积日十精异数）。",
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
        if self.day_profile is not None and self.calculation_mode != "day":
            raise ValueError("day_profile仅用于day日计")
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
    birth_year_boundary: Literal["lunar_new_year", "lichun"] = Field(
        default="lunar_new_year",
        description="换年口径：lunar_new_year（正月初一，默认）或 lichun（立春）；跨界时报告分歧",
    )


class LiurenYearlyTimingRequest(
    TimeWindowMixin,
    OptionalUnknownBirthHourMixin,
    RequiredAnalysisClockFields,
    FateBridgeRequest,
):
    """Request model for Liu Ren runyear analysis."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(max_span_years=100)

    birth_hour: int | None = OPTIONAL_UNKNOWN_BIRTH_HOUR_FIELD  # type: ignore[assignment]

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
        default=False,
        description="行年默认按钟表历时起算（false）；设 true 并给经度则改用真太阳时。",
    )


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
        description="奇门选项：ju_method=zhirun（默认置闰）/chaibu（拆补）；god_profile=yanyi_text（默认卷三正文）/yanyi_diagrams（卷四圆图）；season_profile=yanyi_vol1_verse（默认卷一赋）/yanyi_vol3_table/yanyi_vol3_prose；layout=direct/rotating。",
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
    birth_year_boundary: Literal["lunar_new_year", "lichun"] = Field(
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

    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="起局纬度（可选，供大六壬等扩展定位使用）",
    )
    qimen_options: QimenOptions = Field(
        default_factory=QimenOptions,
        description="奇门：ju_method=zhirun（置闰）/chaibu（拆补）；god_profile=yanyi_text（默认卷三正文）/yanyi_diagrams（卷四圆图）；season_profile=yanyi_vol1_verse（默认卷一赋）/yanyi_vol3_table/yanyi_vol3_prose；仅支持转盘layout=direct和零平移",
    )
    taiyi_options: TaiyiOptions = Field(
        default_factory=TaiyiOptions,
        description="太乙calculation_mode=year/month/day/hour，默认year；仅year可设year_profile=jinjing_year_historical_table_v1选381—385晋历主表，或jinjing_year_qiliang_table_v1选501—505齐梁史历表并保留502年闰标分歧；范围外拒绝，其他两术古历不因而认证；默认年计仍为通用现代农历。仅month可设month_profile=jinjing_month_jie_360_v1（默认金镜）/key_month_tianzheng_jie_v1（金钥匙天地二正，现代节月适配，门数分歧及三门未知保留）；day为金钥匙冬至前甲子积日、所选钟面零时换日，附十精及异数；仅hour可设hour_profile=jinjing_hour_solstice_v1（默认现代至点置一）或key_hour_winter_jiazi_v1（金钥匙完整积时/时支合神/四门，三门主体未决）。shiji_profile 可选《金镜》卷二推演、卷三表列始击并重算客算、或卷三表列始击与客算。接受 calculation_mode、shiji_profile 及对应计法的 year_profile、month_profile、hour_profile。阴阳遁与布盘方向由实际计法和日期决定。日计古历日期仍未复原，不按吉凶择法。",
    )
    liuren_yue: str | None = Field(
        default=None,
        description="Optional liuren month-general override",
    )
    liuren_is_diurnal: bool | None = Field(
        default=None,
        description="Optional liuren day/night override",
    )
    liuren_guiren_profile: GuirenProfile = Field(
        default=DEFAULT_GUIREN_PROFILE,
        description="六壬贵人本位：liuren_common_v1（默认通行表）或tanyuan_xieji_v1（探原协纪表）。与金镜明钞／四库当时法的本位逐版对照，不自动择优；昼夜边界、四维寄支及完整合参断法另待验收。",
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
