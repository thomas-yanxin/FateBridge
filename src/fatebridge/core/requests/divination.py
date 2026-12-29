"""Request contracts for divination."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, ClassVar, Literal

from pydantic import (
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from fatebridge.core.requests.base import (
    EarthlyBranch,
    FateBridgeBaseRequest,
    LiuqinKinship,
    OfflineHouseValidatorMixin,
    RequiredAnalysisClockFields,
    TrigramSlug,
    apply_place_location,
)
from fatebridge.core.requests.birth import (
    BirthDateShorthandMixin,
    BirthTimeShorthandMixin,
)
from fatebridge.core.requests.meihua import (
    MeihuaCasting,
    MeihuaCastRequest,
    MeihuaDayQiContext,
    MeihuaInterpretationOptions,
)
from fatebridge.core.sukuyo.sanjiu import DistanceRule
from fatebridge.core.sukuyo.sukuyo_calendar_basis import SukuyoCalendarBasis
from fatebridge.core.sukuyo.texts import (
    SukuyoActivityDetail,
    validate_activity_details,
)
from fatebridge.core.time_window import TimeWindowMixin, WindowPolicy
from fatebridge.utils.astro_vocab import ZodiacType
from fatebridge.utils.civil_time import UTCCalendar, parse_civil_iso_clock
from fatebridge.utils.coordinates import parse_geo_coordinate
from fatebridge.utils.house_systems import OFFLINE_HOUSE_CODE_NOTE, OfflineHouseSystem

MonthAssignmentMethod = Literal["intro_preferred_v1", "volume_one_table_v1"]
DEFAULT_MONTH_ASSIGNMENT: MonthAssignmentMethod = "intro_preferred_v1"
NUMEROLOGY_DEFAULT_TIMEZONE = "+08:00"
BIRTH_OFFSET_DESCRIPTION = (
    "Optional confirmed birth UTC offset ±HH:MM[:SS]. With an IANA zone, verifies "
    "or selects the occurrence of a repeated birth clock while retaining regional "
    "rules for later boundaries. Never infer an unknown offset; cannot make a "
    "nonexistent local time valid or replace birth-record precision."
)
NUMEROLOGY_DATE_DESCRIPTION = (
    "Birth date YYYY-MM-DD in the proleptic Gregorian calendar, including before "
    "1582; no automatic Julian/Gregorian cutover or historical lunar/era conversion. "
    "Historical source dates require a separately evidenced conversion."
)
NUMEROLOGY_TIME_DESCRIPTION = (
    "Known birth local time HH:MM[:SS[.ffffff]], up to six fractional digits; "
    "required, blank is not midnight; timezone goes in timezone. Supplied components "
    "are retained separately from zero calculation defaults. Textual digits "
    "do not certify birth-record precision or imply an uncertainty interval."
)


class MeihuaAnalysisRequest(MeihuaInterpretationOptions):
    """Request model for time-seeded Mei Hua Yi Shu analysis."""

    analysis_year: int = Field(
        description="Gregorian analysis year; supported civil dates: 1900-01-01 to 2100-12-31"
    )
    analysis_month: int = Field(ge=1, le=12, description="Analysis month (1-12)")
    analysis_day: int = Field(ge=1, le=31, description="Analysis day (1-31)")
    analysis_hour: int = Field(ge=0, le=23, description="Analysis hour (0-23)")
    analysis_minute: StrictInt | None = Field(
        default=None,
        ge=0,
        le=59,
        description="Confirmed civil minute (strict integer 0-59), when known. Omitted/null means unavailable; numerical00 is only the nominal calculation reference, not a claim that the event occurred on the hour. No rounding or measurement-error interval is inferred. Minute and second never add to the cast seed.",
    )
    analysis_second: StrictInt | None = Field(
        default=None,
        ge=0,
        le=59,
        description="Optional civil second (0-59), only when known; preserves the instant for solar-term boundaries, never an additional cast seed. Omitted/null keeps the existing minute anchored at second 00. Input precision does not certify clock or ephemeris accuracy; leap-second label 60 is unsupported.",
    )
    analysis_timezone: str | None = Field(
        default=None,
        description="Civil-clock timezone (IANA or UTC offset; defaults to Asia/Shanghai). Keep the named zone when using analysis_utc_offset to select a repeated clock. Nonexistent clocks remain invalid. A regional rule whose selected local time is unspecified cannot be treated as UTC; use a confirmed fixed offset as analysis_timezone when available.",
    )
    analysis_utc_offset: str | None = Field(
        default=None,
        description="Optional explicit UTC offset, ±HH:MM or ±HH:MM:SS. Verified jointly with analysis_timezone at the supplied local clock; selects a fold without replacing the named calendar zone. Cannot rescue a DST gap or skipped date. Omit to keep rejecting ambiguous clocks. An offset cannot certify an unspecified regional time type; a confirmed fixed offset belongs in analysis_timezone.",
    )
    analysis_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="Optional longitude in decimal degrees; required when use_true_solar_time is True.",
    )
    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Optional analysis latitude in decimal degrees.",
    )
    analysis_place: str | None = Field(
        default=None,
        description="起卦地点名称（支持离线地名库自动补全 analysis_longitude / analysis_latitude / analysis_timezone）",
    )
    use_true_solar_time: bool = Field(
        default=False,
        description="Apply true solar time correction before resolving the lunar cast hour (default False).",
    )

    @model_validator(mode="after")
    def _resolve_meihua_analysis_place(self) -> "MeihuaAnalysisRequest":
        apply_place_location(
            self,
            place_field="analysis_place",
            lon_field="analysis_longitude",
            lat_field="analysis_latitude",
            tz_field="analysis_timezone",
        )
        return self

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"analysis_place", "analysis_latitude"})


class MeihuaUnifiedRequest(MeihuaInterpretationOptions):
    """Unified request contract for time-seeded or explicit Mei Hua casting."""

    mode: Literal["time", "explicit"] = Field(
        default="time",
        description="梅花起卦模式：time（按分析时刻农历取数，默认）| explicit（按显式物数/声音/笔画/卦码起卦）。",
    )
    analysis_year: int | None = Field(
        default=None,
        description="Gregorian analysis year (mode='time'); supported 1900-01-01 to 2100-12-31",
    )
    analysis_month: int | None = Field(
        default=None, ge=1, le=12, description="Analysis month (1-12)"
    )
    analysis_day: int | None = Field(
        default=None, ge=1, le=31, description="Analysis day (1-31)"
    )
    analysis_hour: int | None = Field(
        default=None, ge=0, le=23, description="Analysis hour (0-23)"
    )
    analysis_minute: StrictInt | None = Field(
        default=None, ge=0, le=59, description="Confirmed civil minute (0-59)"
    )
    analysis_second: StrictInt | None = Field(
        default=None, ge=0, le=59, description="Optional civil second (0-59)"
    )
    analysis_timezone: str | None = Field(
        default=None, description="Civil-clock timezone (IANA or UTC offset)"
    )
    analysis_utc_offset: str | None = Field(
        default=None, description="Confirmed civil UTC offset"
    )
    analysis_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="Optional longitude"
    )
    analysis_latitude: float | None = Field(
        default=None, ge=-90, le=90, description="Optional latitude"
    )
    analysis_place: str | None = Field(
        default=None, description="起卦地点名称（mode='time'）"
    )
    use_true_solar_time: bool = Field(
        default=False, description="Apply true solar time correction (mode='time')"
    )

    casting: MeihuaCasting | None = Field(
        default=None, description="Confirmed casting input (mode='explicit')"
    )
    day_qi_context: MeihuaDayQiContext | None = Field(
        default=None, description="Confirmed day branch context (mode='explicit')"
    )
    season_month_branch: EarthlyBranch | None = Field(
        default=None, description="Solar-term month branch (mode='explicit')"
    )

    @classmethod
    def batch_context_fields(
        cls, arguments: Mapping[str, object]
    ) -> frozenset[str] | None:
        if arguments.get("mode") == "explicit":
            return frozenset()
        return None

    @model_validator(mode="after")
    def _validate_mode_inputs(self) -> "MeihuaUnifiedRequest":
        time_fields = (
            "analysis_year",
            "analysis_month",
            "analysis_day",
            "analysis_hour",
            "analysis_minute",
            "analysis_second",
            "analysis_timezone",
            "analysis_utc_offset",
            "analysis_longitude",
            "analysis_latitude",
            "analysis_place",
            "use_true_solar_time",
        )
        explicit_fields = ("casting", "day_qi_context", "season_month_branch")
        shared_fields = set(MeihuaInterpretationOptions.model_fields)
        if self.mode == "time":
            for ef in explicit_fields:
                if getattr(self, ef) is not None or ef in self.model_fields_set:
                    raise PydanticCustomError(
                        "invalid_mode_parameters",
                        f"mode='time' 不接受显式起卦字段 {ef}；请改用 mode='explicit'",
                        {"path": ef},
                    )
            time_payload: dict[str, object] = {}
            for k in (*shared_fields, *time_fields):
                if k in self.model_fields_set or getattr(self, k) is not None:
                    time_payload[k] = getattr(self, k)
            validated_time = MeihuaAnalysisRequest.model_validate(time_payload)
            for k in time_fields:
                setattr(self, k, getattr(validated_time, k))
            return self
        for tf in time_fields:
            if tf in self.model_fields_set:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    f"mode='explicit' 不接受时间起卦字段 {tf}；请改用 mode='time'",
                    {"path": tf},
                )
        explicit_payload: dict[str, object] = {}
        for k in (*shared_fields, *explicit_fields):
            if k in self.model_fields_set or getattr(self, k) is not None:
                explicit_payload[k] = getattr(self, k)
        MeihuaCastRequest.model_validate(explicit_payload)
        return self

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"analysis_place", "analysis_latitude"})


class GuaLookupRequest(FateBridgeBaseRequest):
    """Request model for trigram/hexagram lookup."""

    queries: list[str] = Field(
        min_length=1,
        description="Trigram or hexagram names (source short name or common full name, simplified/traditional forms), or 3/6-bit codes from bottom to top. In auto mode the eight pure trigram names select trigrams; use hexagram for their six-line identities.",
    )
    lookup_mode: Literal["auto", "hexagram", "trigram"] = Field(
        default="auto",
        description="Lookup mode: auto, hexagram, or trigram. auto keeps the eight pure names as trigrams; hexagram explicitly selects their six-line figures.",
    )

    @field_validator("queries")
    @classmethod
    def require_non_empty_queries(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if item and item.strip()]
        if not cleaned:
            raise ValueError("queries 至少需要提供一个非空卦名或卦码。")
        return cleaned


class TongSheFaRequest(FateBridgeBaseRequest):
    """Request model for tongshefa."""

    taiyin: TrigramSlug = Field(description="Taiyin trigram")
    taiyang: TrigramSlug = Field(description="Taiyang trigram")
    shaoyang: TrigramSlug = Field(description="Shaoyang trigram")
    shaoyin: TrigramSlug = Field(description="Shaoyin trigram")


class LiuyaoLineRequest(FateBridgeBaseRequest):
    """One six-yao line item."""

    value: StrictInt = Field(ge=0, le=1, description="0 for yin, 1 for yang")
    change: StrictBool = Field(default=False, description="Whether the line is moving")


class LiuyaoRequest(RequiredAnalysisClockFields, FateBridgeBaseRequest):
    """Request model for liuyao."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "lines must have length 6; focus_kind in ('month','day') forbids focus_line; focus_kind in ('visible','changed','hidden') requires focus_line OR focus_kinship",
    )

    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Analysis latitude in decimal degrees (optional)",
    )
    question: str | None = Field(default=None, description="Question or topic")
    focus_line: StrictInt | None = Field(
        default=None,
        ge=1,
        le=6,
        description="调用方明确选定的用神爻位，初爻为1；默认取本爻，focus_kind可选变爻或已列伏神",
    )
    focus_kind: Literal["visible", "changed", "hidden", "month", "day"] | None = Field(
        default=None,
        description="明确取本爻visible、实际变爻changed、已列伏神hidden、月建month或日辰day；日月不带爻位，未指定时保留本变候选",
    )
    focus_kinship: LiuqinKinship | None = Field(
        default=None,
        description="明确选用的六亲；多现保留候选，与focus_line并用时须一致",
    )
    timing_days: StrictInt = Field(
        default=0,
        ge=0,
        le=60,
        description="按已明确的用爻列未来0至60个干支日的条件候选；0不展开，不是事件发生保证",
    )
    gua_code: str | None = Field(
        default=None,
        pattern=r"^[01]{6}$",
        description="Current hexagram code, initial line first",
    )
    changed_code: str | None = Field(
        default=None,
        pattern=r"^[01]{6}$",
        description="Changed hexagram code, initial line first",
    )
    lines: list[LiuyaoLineRequest] = Field(
        default_factory=list,
        max_length=6,
        description="Optional six lines, initial line first",
    )
    method: Literal["auto", "coin", "time"] = Field(
        default="auto",
        description=(
            "起卦方式：auto（默认，缺卦则按时刻时间起卦）/ coin（真·摇钱起卦，"
            "系统随机六掷）/ time（时间起卦）。提供 coins/lines/gua_code 时优先使用所提供的卦，重复输入必须一致。"
        ),
    )
    coins: list[Annotated[StrictInt, Field(ge=6, le=9)]] | None = Field(
        default=None,
        min_length=6,
        max_length=6,
        description=(
            "摇钱起卦六掷之和（初爻→上爻），每掷为三枚铜钱之和 6/7/8/9"
            "（字面=2、背面=3）。提供则按真实摇出的铜钱结果装卦。"
        ),
    )
    seed: StrictInt | None = Field(
        default=None,
        description="随机摇钱起卦的随机种子（method=coin 且未提供 coins 时），用于复现同一卦。",
    )

    @field_validator("analysis_latitude", mode="before")
    @classmethod
    def _parse_liuyao_latitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="latitude")

    @field_validator("analysis_longitude", mode="before")
    @classmethod
    def _parse_liuyao_longitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="longitude")

    @model_validator(mode="after")
    def complete_lines(self) -> "LiuyaoRequest":
        if self.lines and len(self.lines) != 6:
            raise PydanticCustomError(
                "invalid_lines_count",
                "六爻 lines 必须恰为 6 条，按初爻至上爻排列",
                {"path": "lines", "expected": 6},
            )
        if self.method == "time" and (
            self.coins is not None
            or self.seed is not None
            or bool(self.lines)
            or self.gua_code is not None
        ):
            if self.coins is not None:
                conflict_field = "coins"
            elif self.seed is not None:
                conflict_field = "seed"
            elif self.lines:
                conflict_field = "lines"
            else:
                conflict_field = "gua_code"
            raise PydanticCustomError(
                "conflicting_casting_input",
                f"method='time' 不能同时传入 {conflict_field}；请改用 method='auto' / 'coin' 或移除 {conflict_field}",
                {"path": conflict_field},
            )
        if self.focus_kind in ("month", "day") and self.focus_line is not None:
            raise PydanticCustomError(
                "conflicting_focus_line",
                "日月取用不能同时指定爻位",
                {"path": "focus_line"},
            )
        if (
            self.focus_kind in ("visible", "changed", "hidden")
            and self.focus_line is None
            and self.focus_kinship is None
        ):
            raise PydanticCustomError(
                "missing_focus_target",
                "指定爻类取用还须提供focus_line或focus_kinship",
                {
                    "path": "focus_kind",
                    "required_with": ["focus_line", "focus_kinship"],
                },
            )
        if (
            self.timing_days
            and self.focus_line is None
            and self.focus_kinship is None
            and self.focus_kind is None
        ):
            raise PydanticCustomError(
                "missing_focus_for_timing",
                "展开日级候选需要先明确focus_line或focus_kinship",
                {
                    "path": "timing_days",
                    "required_with": ["focus_line", "focus_kinship"],
                },
            )
        return self


class _LocalChartSystemFields(OfflineHouseValidatorMixin, FateBridgeBaseRequest):
    """Shared house-system and zodiac-type fields for offline local chart requests."""

    input_profile: ClassVar[str | None] = "offline_chart_system"
    profile_fields: ClassVar[tuple[str, ...] | None] = (
        "house_system",
        "zodiac_type",
    )

    house_system: OfflineHouseSystem = Field(
        default="equal_mc",
        description=(
            "Canonical offline snake_case house system name (default 'equal_mc')."
            + OFFLINE_HOUSE_CODE_NOTE
        ),
    )
    zodiac_type: ZodiacType = Field(
        default="tropical",
        description="Offline zodiac selector: 'tropical' or 'sidereal' (Lahiri).",
    )


class SuZhanRequest(_LocalChartSystemFields):
    """Request model for suzhan."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "calendar_day_part requires calendar_profile='hinoo_t1299_host27'",
        "target_year requires birth_year",
        "nonzero analysis_minute or analysis_second requires analysis_hour",
    )

    calendar_basis: SukuyoCalendarBasis = Field(
        default="chinese_hko_utc08",
        description="宿主历法独立于出生时区和配宿档案。默认现代中国农历UTC+08；japanese_hutime_1002_1_utc09用1872-02-09至2031-01-22的HuTime逐日参考、固定UTC+09；2015起为出版方参考推算，非历史地方时或逐年神宫原刊验收，范围外不回退其他历法。japanese_naoj_historical_utc09为公元0001-01-01至1872-12-31的NAOJ历史月朔参考、固定UTC+09；早期纪年属重建，改历末月仅两天，保留跨出版方异日，非历史地方时或全部颁历验收。",
    )

    textual_pada: StrictInt | None = Field(
        default=None,
        ge=1,
        le=4,
        description="仅按本次历日宿名查T1299分足表的显式第1..4足条件；非已排得出生足位，不能按钟时或现代月亮补造；省略保留四足候选",
    )

    calendar_profile: Literal["t1299_fullmoon27", "hinoo_t1299_host27"] = Field(
        default="t1299_fullmoon27",
        description="历日27宿档案：默认T1299下卷望日逆顺/生日加十三法；hinoo_t1299_host27另用T2465闰月复用及小月分宿研究规则，仍非历史旧历复原",
    )
    calendar_day_part: Literal["first_half", "second_half"] | None = Field(
        default=None,
        description="仅Hinoo档案：已确定的原典日序前/后半；不由出生钟时自动推断，缺项保留候选",
    )
    activity_details: list[SukuyoActivityDetail] = Field(
        default_factory=list,
        description="已确认的事项细节，须与activity对应；不从出生资料、GPS或目的地猜测。本人启程personal_departure不等于因私出行private_journey；王公百官行旅身份royal_or_official_traveler不由出差或使节任务推断。明确结交交友forming_friendship（不限首次相识）与聚会social_gathering分别核对，不互相代填。远行人入宅long_distance_traveler_entering_residence不自动当启程；出家人请教法要monastic_dharma_request需明确身份与动作。借贷、买卖、远近、方向及技艺等条件只在给定时匹配；空列表保留条件文，未列条件不等于已排除。",
    )
    activity: (
        Literal[
            "social",
            "marriage",
            "travel",
            "relocation",
            "commerce",
            "study",
            "clothing",
        ]
        | None
    ) = Field(
        default=None,
        description="按事项核对T1299三九、宿性、逐宿、七曜、日名及专章条文；clothing须区分裁缝tailoring_garments、制作making_garments、修理repairing_garments、穿着wearing_garments和穿新衣wearing_new_garments。royal_wearer仅为明确王者身份，不由穿礼服推断；衣事不等于买衣。其他事项亦读取已确认activity_details，保留冲突、版本异文及钟时缺项",
    )

    leap_month_policy: Literal["unresolved", "repeat_month"] = Field(
        default="unresolved",
        description="闰月配宿默认保留候选；repeat_month显式沿用同名月",
    )
    natal_mansion: str | None = Field(
        default=None,
        description="已核定的农历二十七宿本命宿（不含牛）；提供则计算本命六宫宿位置及命宿到历日宿的三九关系；七曜运行犯宿另未计算，不从黄经星图提取本命宿",
    )
    analysis_year: int = Field(
        description="公历年份；历日宿按显式calendar_basis选择宿主历法与参考日界，默认现代中国农历UTC+08"
    )
    analysis_month: int = Field(ge=1, le=12, description="公历月份 (1-12)")
    analysis_day: int = Field(ge=1, le=31, description="公历日 (1-31)")
    analysis_hour: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="已确认的当地钟时小时 (0-23)，用于按宿主时区定位历日。提供钟时和完整经纬度时计算星图。钟时未知时可省略，保留历法日期或半日候选。",
    )
    analysis_minute: int = Field(
        default=0,
        ge=0,
        le=59,
        description="当地钟时分钟 (0-59，默认 0)",
    )
    analysis_second: int = Field(
        default=0,
        ge=0,
        le=59,
        description="当地钟时秒数 (0-59，默认 0)",
    )
    analysis_place: str | None = Field(
        default=None,
        description="地点名称（支持离线地名库自动补全 analysis_longitude / analysis_latitude / analysis_timezone）",
    )
    analysis_timezone: str | None = Field(
        default=None,
        description="Timezone spec (IANA name or UTC offset, default +08:00 when analysis_place omitted)",
    )
    analysis_utc_offset: str | None = Field(
        default=None,
        description="Optional explicit UTC offset ±HH:MM[:SS]",
    )

    @model_validator(mode="after")
    def _normalize_suzhan_default_timezone(self) -> "SuZhanRequest":
        if (self.analysis_timezone is None or not self.analysis_timezone.strip()) and (
            self.analysis_place is None or not self.analysis_place.strip()
        ):
            self.analysis_timezone = "+08:00"
        return self

    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="星图所需纬度，与经度成对提供，0有效。",
    )
    analysis_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="星图所需经度，与纬度成对提供，0有效。",
    )
    chart_variant: Literal["western", "guolao"] = Field(
        default="western",
        description="宿占星图变体：western（西占星盘，默认）或 guolao（果老盘）。",
    )
    house_orientation: Literal["forward", "reverse"] = Field(
        default="forward",
        description="宫位排列方向：forward（顺排，默认）或 reverse（逆排）。",
    )
    house_start_mode: Literal["cusp", "whole_sign"] = Field(
        default="cusp",
        description="宫位起始模式：cusp（宫头起宫，默认）或 whole_sign（上升所在星座整宫起宫）。",
    )
    distance_rule: DistanceRule = Field(
        default="symmetric",
        description="三九法近/中/远距离规则：symmetric（对称折半，默认）/cyclic（循环序）/none（不分级）",
    )
    birth_year: int | None = Field(
        default=None,
        ge=1,
        le=9999,
        description="出生公历年份（可选）；提供时一并计算九执当年星（kuyou_annual）。",
    )
    target_year: int | None = Field(
        default=None,
        ge=1,
        le=9999,
        description="目标流年公历年份（可选，默认取宿主农历年；需与 birth_year 一同提供）。",
    )
    urgent: bool = Field(
        default=False,
        description="凌犯期间急事标志：为 true 且三九日为衰/危/壊时启用急事反吉判定（罗刹日仍作慎/忌保留）。",
    )

    @field_validator("analysis_latitude", mode="before")
    @classmethod
    def _parse_suzhan_latitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="latitude")

    @field_validator("analysis_longitude", mode="before")
    @classmethod
    def _parse_suzhan_longitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="longitude")

    @property
    def chart_requested(self) -> bool:
        chart_fields = {
            "chart_variant",
            "house_orientation",
            "house_start_mode",
            "house_system",
            "zodiac_type",
        }
        return bool(chart_fields & self.model_fields_set)

    def service_inputs(self) -> dict[str, object]:
        return {
            **self.model_dump(exclude={"analysis_place"}),
            "chart_requested": self.chart_requested,
        }

    @model_validator(mode="after")
    def day_part_requires_hinoo(self) -> "SuZhanRequest":
        if self.analysis_hour is None and (
            self.analysis_minute or self.analysis_second
        ):
            raise PydanticCustomError(
                "missing_analysis_hour",
                "提供非零分钟或秒数时需指定 analysis_hour",
                {"path": "analysis_hour"},
            )
        apply_place_location(
            self,
            place_field="analysis_place",
            lon_field="analysis_longitude",
            lat_field="analysis_latitude",
            tz_field="analysis_timezone",
        )
        if (
            self.calendar_day_part is not None
            and self.calendar_profile != "hinoo_t1299_host27"
        ):
            raise PydanticCustomError(
                "invalid_calendar_day_part",
                "原典日序半日只适用于明确选择的Hinoo研究档案",
                {"path": "calendar_day_part"},
            )
        if self.target_year is not None and self.birth_year is None:
            raise PydanticCustomError(
                "missing_birth_year",
                "target_year 需与 birth_year 一同提供以计算九执当年星",
                {"path": "birth_year"},
            )
        if (
            self.target_year is not None
            and self.birth_year is not None
            and self.target_year < self.birth_year
        ):
            raise PydanticCustomError(
                "invalid_target_year",
                "目标流年不能早于出生年",
                {"path": "target_year"},
            )
        validate_activity_details(self.activity, self.activity_details)
        return self


class NumerologyBirthRequest(
    BirthTimeShorthandMixin, BirthDateShorthandMixin, FateBridgeBaseRequest
):
    """Shared birth clock, timezone, longitude and gender fields for Canping and Heluo."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "use_true_solar_time=true requires birth_longitude (or supported birth_place)",
    )
    input_profile: ClassVar[str | None] = "numerology_birth_clock"
    profile_fields: ClassVar[tuple[str, ...] | None] = (
        "birth_year",
        "birth_month",
        "birth_day",
        "birth_hour",
        "birth_minute",
        "birth_timezone",
        "birth_place",
    )

    birth_year: int = Field(
        description="Birth year in the proleptic Gregorian calendar, e.g., 1990"
    )
    birth_month: int = Field(ge=1, le=12, description="Birth month (1-12)")
    birth_day: int = Field(ge=1, le=31, description="Birth day (1-31)")
    birth_hour: int = Field(
        ge=0,
        le=23,
        description="Known birth local hour (0-23); required, never defaulted.",
    )
    birth_minute: int | None = Field(
        default=None,
        ge=0,
        le=59,
        description="Optional birth local minute (0-59); omitted when unknown (0 used for calculation without claiming minute precision).",
    )
    birth_second: int | None = Field(
        default=None,
        ge=0,
        le=59,
        description="Optional birth local second (0-59), only when known",
    )
    birth_place: str | None = Field(
        default=None,
        description="出生地点名称（支持离线地名库自动补全 birth_longitude / birth_latitude / birth_timezone）",
    )
    birth_timezone: str | None = Field(
        default=None,
        description="IANA zone or UTC offset; when birth_longitude is omitted, omitted/null defaults to fixed +08:00. Blank/invalid zones and nonexistent clocks are rejected. Repeated clocks require a confirmed birth_utc_offset; the IANA zone remains in use for later boundaries.",
    )
    birth_utc_offset: str | None = Field(
        default=None, description=BIRTH_OFFSET_DESCRIPTION
    )
    birth_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Birth latitude in decimal degrees (optional)",
    )
    birth_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="Birth longitude in decimal degrees; required when use_true_solar_time is True",
    )
    gender: Literal["male", "female"] = Field(
        description=(
            "Gender ('male' or 'female') — required for Heluo/Canping rules and luck direction; never defaulted."
        ),
    )
    use_true_solar_time: bool = Field(
        default=True,
        description=(
            "Apply true solar time correction when birth_longitude is available "
            "(defaults to false automatically when omitted without longitude)"
        ),
    )

    @field_validator("birth_latitude", mode="before")
    @classmethod
    def _parse_birth_latitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="latitude")

    @field_validator("birth_longitude", mode="before")
    @classmethod
    def _parse_birth_longitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="longitude")

    @field_validator("birth_utc_offset", mode="before")
    @classmethod
    def confirmed_birth_offset(cls, value: object) -> str | None:
        from fatebridge.core.numerology.numerology_inputs import (
            normalize_numerology_utc_offset,
        )

        return normalize_numerology_utc_offset(value)

    @model_validator(mode="after")
    def require_numerology_longitude(self) -> "NumerologyBirthRequest":
        from fatebridge.core.numerology.numerology_inputs import (
            resolve_numerology_longitude,
            resolve_numerology_timezone,
        )

        apply_place_location(
            self,
            place_field="birth_place",
            lon_field="birth_longitude",
            lat_field="birth_latitude",
            tz_field="birth_timezone",
        )
        if self.birth_timezone is None and self.birth_longitude is not None:
            raise PydanticCustomError(
                "timezone_required_with_longitude",
                "提供了 birth_longitude 时必须同时提供 birth_timezone（或 birth_place）",
                {"path": "birth_timezone"},
            )
        if (
            self.birth_longitude is None
            and "use_true_solar_time" not in self.model_fields_set
        ):
            self.use_true_solar_time = False
        self.birth_timezone = resolve_numerology_timezone(self.birth_timezone)
        resolve_numerology_longitude(self.birth_longitude, self.use_true_solar_time)
        return self

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(
            exclude={
                "birth_place",
                "birth_date",
                "birth_calendar",
                "birth_is_leap_month",
                "birth_time",
            }
        )


class CanpingRequest(TimeWindowMixin, NumerologyBirthRequest):
    """Request model for canping (邵子参评数 / 金锁银匙)."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=100,
    )

    method: Literal["gu", "ming"] = Field(
        default="gu",
        description="取法: gu（默认，卷六金锁银匙用八字日支、不用月令）；ming 为月支反向变法，非该段原典算法",
    )
    dayun_method: Literal["bazi_appendix_v1", "bazi_continuous_v1"] = Field(
        default="bazi_appendix_v1",
        description="配运政策：默认卷七附子平月柱顺逆、三日折岁借除整日；continuous为现代连续折算。不是河洛六九年大限。",
    )
    analysis_datetime: str | None = Field(
        default=None,
        description="可选带时区ISO时刻，查询实际交运和立春年界后的当段参评数；无默认当前时刻。",
    )

    @field_validator("analysis_datetime")
    @classmethod
    def aware_canping_query(cls, value: str | None) -> str | None:
        if value is not None:
            at = parse_civil_iso_clock(value.replace("Z", "+00:00"))
            if not isinstance(at, UTCCalendar):
                raise ValueError("analysis_datetime须为带时区的ISO时刻。")
        return value


class HeluoRequest(TimeWindowMixin, NumerologyBirthRequest):
    """Request model for heluo (河洛理数)."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "month_index requires analysis_year; day_index requires month_index",
    )

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=100,
    )

    month_assignment_method: MonthAssignmentMethod = Field(
        default=DEFAULT_MONTH_ASSIGNMENT,
        description="卦属月原文位置：intro_preferred_v1默认优先卦条63项，无妄缺号采用卷首8月；volume_one_table_v1采用卷首64项。晋、节、睽、震、井有底本内异号，输出保留双方；只影响卦月匹配，不解决月界或综合得时。",
    )
    analysis_year: int | None = Field(
        default=None,
        strict=True,
        description="可选：选择干支年对应的公历年标签，如2028；不是公历整年或精确年界区间，不填时不自动选当前年",
    )
    month_index: int | None = Field(
        default=None,
        strict=True,
        ge=1,
        le=12,
        description="原典月卦序号1..12，须传analysis_year；不是公历月份，未确定实际日期映射",
    )
    day_index: int | None = Field(
        default=None,
        strict=True,
        ge=1,
        le=30,
        description="原典三十日定式序号1..30，须传month_index；不是公历或农历生日，不提供精确应期",
    )

    @model_validator(mode="after")
    def require_timing_parent(self) -> "HeluoRequest":
        if self.month_index is not None and self.analysis_year is None:
            raise PydanticCustomError(
                "missing_analysis_year",
                "month_index需要analysis_year年标签。",
                {"path": "month_index", "required_with": ["analysis_year"]},
            )
        if self.day_index is not None and self.month_index is None:
            raise PydanticCustomError(
                "missing_month_index",
                "day_index需要month_index月序号。",
                {"path": "day_index", "required_with": ["month_index"]},
            )
        return self


class OtherBuRequest(_LocalChartSystemFields):
    """Three actual dice faces, optionally accompanied by a separate sky chart."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "partial analysis_* date requires full analysis_year/month/day/hour, timezone, and coordinates",
    )

    analysis_year: int | None = Field(
        default=None,
        description="Optional Gregorian year for a separate sky chart; provide full date/time/timezone/coordinates",
    )
    analysis_month: int | None = Field(
        default=None,
        ge=1,
        le=12,
        description="Optional Gregorian month (1-12) for a separate sky chart",
    )
    analysis_day: int | None = Field(
        default=None,
        ge=1,
        le=31,
        description="Optional Gregorian day (1-31) for a separate sky chart",
    )
    analysis_hour: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="Optional civil hour (0-23) for a separate sky chart",
    )
    analysis_minute: int = Field(
        default=0,
        ge=0,
        le=59,
        description="Optional civil minute (0-59, default 0) for a separate sky chart",
    )
    analysis_second: int = Field(
        default=0,
        ge=0,
        le=59,
        description="Optional civil second (0-59, default 0) for a separate sky chart",
    )
    analysis_place: str | None = Field(
        default=None,
        description="Optional place name for the separate sky chart (auto-resolves coordinates & timezone)",
    )
    analysis_timezone: str | None = Field(
        default=None,
        description="Explicit IANA timezone or UTC offset for the separate sky chart",
    )
    analysis_utc_offset: str | None = Field(
        default=None,
        description="Optional explicit UTC offset ±HH:MM[:SS] for the separate sky chart",
    )
    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Latitude in decimal degrees; no assumed location",
    )
    analysis_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="Longitude in decimal degrees; no assumed location",
    )
    planet_set: Literal["modern", "classical"] = Field(
        default="modern",
        description="Planet set for the separate sky chart only: 'modern' (default) or 'classical' (seven traditional planets); never alters the rolled face.",
    )
    sign: str = Field(
        description="Actual dice sign: canonical snake_case ('aries'..'pisces'), English/Chinese name, or zodiac glyph; never guessed"
    )
    house: int = Field(
        ge=1,
        le=12,
        strict=True,
        description="Astrology dice house number (1-12)",
    )
    planet: str = Field(
        description="Actual face: sun/moon/mercury/venus/mars/jupiter/saturn/uranus/neptune/pluto/north_node/south_node; Chinese names and glyphs accepted"
    )
    question: str | None = Field(default=None, description="Question or topic")
    fortune_method: Literal["sect_reversing", "ptolemy_iii10"] = Field(
        default="sect_reversing",
        description="Separate sky Fortune only: sect_reversing uses day/night reversal; ptolemy_iii10 follows Robbins 1940 III.10 (ASC+Moon-Sun both day and night). Does not alter dice interpretation.",
    )

    @field_validator("analysis_latitude", mode="before")
    @classmethod
    def _parse_otherbu_latitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="latitude")

    @field_validator("analysis_longitude", mode="before")
    @classmethod
    def _parse_otherbu_longitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="longitude")

    @field_validator("sign")
    @classmethod
    def actual_sign(cls, value: str) -> str:
        from fatebridge.core.astrodice import normalize_sign

        return normalize_sign(value)

    @field_validator("planet")
    @classmethod
    def actual_planet(cls, value: str) -> str:
        from fatebridge.core.astrodice import normalize_planet

        return normalize_planet(value)

    @model_validator(mode="after")
    def explicit_sky_context(self) -> "OtherBuRequest":
        from fatebridge.core.astrodice import validate_context

        apply_place_location(
            self,
            place_field="analysis_place",
            lon_field="analysis_longitude",
            lat_field="analysis_latitude",
            tz_field="analysis_timezone",
        )
        has_full_date = (
            self.analysis_year is not None
            and self.analysis_month is not None
            and self.analysis_day is not None
        )
        has_any_date = any(
            v is not None
            for v in (self.analysis_year, self.analysis_month, self.analysis_day)
        )
        if has_any_date and not has_full_date:
            raise ValueError(
                "附加天象盘需要同时提供analysis_year/analysis_month/analysis_day/analysis_hour/analysis_timezone和经纬度"
            )
        date_str = (
            f"{self.analysis_year:04d}-{self.analysis_month:02d}-{self.analysis_day:02d}"
            if (
                self.analysis_year is not None
                and self.analysis_month is not None
                and self.analysis_day is not None
            )
            else None
        )
        time_str = (
            f"{self.analysis_hour:02d}:{self.analysis_minute:02d}:{self.analysis_second:02d}"
            if self.analysis_hour is not None
            else None
        )
        if (
            date_str is None
            and time_str is None
            and (
                self.analysis_utc_offset is not None
                or "analysis_minute" in self.model_fields_set
                or "analysis_second" in self.model_fields_set
            )
        ):
            raise ValueError(
                "附加天象盘需要同时提供analysis_year/analysis_month/analysis_day/analysis_hour/analysis_timezone和经纬度；仅骰面解读请省略这些参数"
            )
        validate_context(
            date=date_str,
            time=time_str,
            timezone=self.analysis_timezone,
            latitude=self.analysis_latitude,
            longitude=self.analysis_longitude,
        )
        return self

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"analysis_place"})
