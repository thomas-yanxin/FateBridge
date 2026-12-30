"""Explicit Mei Hua casting inputs; no inferred sounds, tones or observations."""

from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, Field, StrictBool, StrictInt, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.meihua.relations import ensure_observation_method_context
from fatebridge.core.meihua.topics import WeatherPriorCondition, WeatherSeason
from fatebridge.core.requests.base import (
    EarthlyBranch,
    FateBridgeBaseRequest,
    TrigramSlug,
)

Count = Annotated[StrictInt, Field(ge=1, le=1_000_000)]
PositiveUnit = Annotated[StrictInt, Field(ge=1, le=9)]
Unit = Annotated[StrictInt, Field(ge=0, le=9)]
Tone = Annotated[StrictInt, Field(ge=1, le=4)]
ShortLabel = Annotated[str, Field(min_length=1, max_length=240)]
LineSumBasis = Literal["raw_counts", "trigram_numbers"]
Direction = Literal[
    "north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"
]
_ConstTrue = Annotated[StrictBool, Field(json_schema_extra={"const": True})]
_WeatherList = list[Literal["clear", "rain", "snow", "rain_or_snow", "wind", "thunder"]]
_SettingList = list[
    Literal[
        "bamboo_woodland",
        "rivers_streams_or_pools",
        "metal_place",
        "kiln_stove_or_fire",
        "earth_or_tiles",
    ]
]
_HumanList = list[
    Literal[
        "elderly_man",
        "elderly_woman",
        "young_boy",
        "young_girl",
        "heard_laughter",
        "weeping_encountered",
    ]
]
_Manifestation = Literal[
    "furnace_flame",
    "candle_flame",
    "red_purple_color",
    "sharp_metal_tool",
    "metal_ornament_or_utensil",
    "actual_water",
    "black_or_damp_appearance",
    "soil",
    "fired_pottery",
    "cut_firewood",
    "living_tree",
    "gold_silver_treasure",
    "weapon",
]


def _err(code: str, msg: str, path: str, **ctx: object) -> PydanticCustomError:
    return PydanticCustomError(code, msg, {"path": path, **ctx})


def _require_nonblank(
    value: str, message: str, *, code: str | None = None, path: str | None = None
) -> None:
    if not value.strip():
        if code is not None and path is not None:
            raise _err(code, message, path)
        raise ValueError(message)


def _require_matching_len(text: str | None, items: list[int], message: str) -> None:
    if text is not None and len(text) != len(items):
        raise _err("mismatched_text_length", message, "text", expected=len(items))


class _NonBlankMixin(BaseModel):
    _nonblank_specs: ClassVar[tuple[tuple[str, str, str | None], ...]] = ()

    @model_validator(mode="after")
    def _validate_nonblank_fields(self) -> "_NonBlankMixin":
        for field_name, msg, code in self._nonblank_specs:
            _require_nonblank(
                getattr(self, field_name),
                msg,
                code=code,
                path=field_name if code else None,
            )
        return self


class SoundGroups(FateBridgeBaseRequest):
    method: Literal["sound_groups"]
    first_count: Count = Field(description="First actually heard group of sounds")
    second_count: Count = Field(
        description="Second actually heard group; keep the order"
    )
    hour_branch: EarthlyBranch
    line_sum_basis: LineSumBasis = Field(
        default="raw_counts",
        description="Explicit convention for counts above eight; the worked example does not uniquely adjudicate this boundary",
    )


class ObjectCount(FateBridgeBaseRequest):
    method: Literal["object_count"]
    count: Count = Field(
        description="Confirmed quantity of countable objects; no inferred scene count or arbitrary replacement number"
    )
    hour_branch: EarthlyBranch = Field(
        description="Confirmed hour branch; no current-clock fallback"
    )
    line_sum_basis: LineSumBasis = Field(
        default="raw_counts",
        description="Declared reading of 卦數 above eight: raw_counts uses count + hour number; trigram_numbers uses reduced UPPER trigram number + original hour number. Never reduce the hour to the lower-trigram number for the moving line. Both candidates are retained when they differ",
    )


class ObservedTrigrams(FateBridgeBaseRequest):
    method: Literal["observed_trigrams"]
    upper_trigram: TrigramSlug = Field(
        description="Confirmed trigram of the observed object/person; do not infer from an unseen scene"
    )
    lower_trigram: TrigramSlug = Field(
        description="Confirmed trigram of the observed direction; use pre-heaven trigram numbers, not Luo Shu numbers"
    )
    hour_branch: EarthlyBranch


class ObservedCategories(_NonBlankMixin, FateBridgeBaseRequest):
    _nonblank_specs: ClassVar[tuple[tuple[str, str, str | None], ...]] = (
        (
            "subject_description",
            "物象描述不能用空白替代未知事实",
            "blank_subject_description",
        ),
    )
    method: Literal["observed_categories"]
    subject_category: Literal[
        "elder_person", "young_person", "cow", "chicken", "dry_wood"
    ] = Field(
        description="Caller-confirmed category matching the selected NLC1925 duanfa examples: 老人/少年/牛/雞/槁木. Finite source lookup, no inferred scene classification, age cutoff, generic wood substitution or sound-method switching"
    )
    subject_description: ShortLabel = Field(
        description="Actual caller-provided description or reference for the declared subject; never parsed to override explicit source-category or direction fields"
    )
    single_subject_confirmed: _ConstTrue = Field(
        description="Caller explicitly confirms one selected subject. False, unknown, or group sightings cannot enter this single-subject route."
    )
    direction: Direction = Field(
        description="Confirmed named compass side used for the lower trigram; source chart uses east震/south離/west兌/north坎 and pre-heaven trigram numbers. No GPS bearing sector or north-reference conversion inferred"
    )
    direction_role: Literal["from", "toward", "at"] = Field(
        description="Meaning of the reported compass side: comes from, goes/falls toward, or is located at. Preserve this side; do not replace a source side with the opposite travel heading. Unknown relation must not be guessed"
    )
    hour_branch: EarthlyBranch = Field(
        description="Confirmed hour branch used once in the moving-line sum; no current-clock fallback"
    )

    @model_validator(mode="after")
    def confirmed_single_subject(self) -> "ObservedCategories":
        if not self.single_subject_confirmed:
            raise _err(
                "single_subject_not_confirmed",
                "所选端法类别入口须已确认单一对象；群物或未知不可默认一个对象",
                "single_subject_confirmed",
            )
        return self


class ZhangChi(FateBridgeBaseRequest):
    method: Literal["length_zhang_chi"]
    zhang: Count
    chi: PositiveUnit
    cun: Unit | None = Field(
        default=None, description="Recorded but excluded from casting by 丈尺占"
    )


class ChiCun(FateBridgeBaseRequest):
    method: Literal["length_chi_cun"]
    chi: Count
    cun: PositiveUnit
    fen: Unit | None = Field(
        default=None, description="Recorded but excluded from casting by 尺寸占"
    )
    hour_branch: EarthlyBranch


class MeihuaToneReference(_NonBlankMixin, FateBridgeBaseRequest):
    _nonblank_specs: ClassVar[tuple[tuple[str, str, str | None], ...]] = (
        (
            "system_name",
            "四声依据的音系及来源不能只含空白；未确认时留空整个tone_reference",
            "blank_tone_reference",
        ),
        (
            "source",
            "四声依据的音系及来源不能只含空白；未确认时留空整个tone_reference",
            "blank_tone_reference",
        ),
    )
    system_name: ShortLabel = Field(
        description="Caller-declared phonological system or specific worked-example reading."
    )
    source: str = Field(min_length=1, max_length=1000)
    reading_scope: Literal[
        "lexical_category", "reported_pronunciation", "worked_example"
    ]


class TextTones(FateBridgeBaseRequest):
    method: Literal["text_tones"]
    tones: list[Tone] = Field(
        min_length=4,
        max_length=10,
        description="One caller-supplied 平/上/去/入 category per character, encoded 1/2/3/4. Historical sound systems and the selected Meihua worked example can differ. Do not replace categories with modern Mandarin tone numbers or silently change the source system",
    )
    text: str | None = Field(
        default=None,
        min_length=4,
        max_length=10,
        description="Optional original characters, only for matching the supplied categories",
    )
    tone_reference: MeihuaToneReference | None = Field(
        default=None,
        description="Optional declared sound system, source, and reading scope. Absent means unknown; no automatic tone assignment or online dictionary lookup.",
    )

    @model_validator(mode="after")
    def matching_characters(self) -> "TextTones":
        _require_matching_len(
            self.text, self.tones, "原字与四声类别须逐字对应；不自动猜音或删标点"
        )
        return self


class TextStrokes(FateBridgeBaseRequest):
    method: Literal["text_strokes"]
    strokes: list[Count] = Field(
        min_length=2,
        max_length=3,
        description="Confirmed strokes of each actual glyph; never replace an unusual glyph with a modern dictionary count",
    )
    text: str | None = Field(default=None, min_length=2, max_length=3)

    @model_validator(mode="after")
    def matching_characters(self) -> "TextStrokes":
        _require_matching_len(self.text, self.strokes, "原字与所报笔画须逐字对应")
        return self


class SingleCharacter(FateBridgeBaseRequest):
    method: Literal["single_character_strokes"]
    left_strokes: Count
    right_strokes: Count
    total_strokes: Count
    text: str | None = Field(default=None, min_length=1, max_length=1)

    @model_validator(mode="after")
    def complete_partition(self) -> "SingleCharacter":
        if self.left_strokes + self.right_strokes != self.total_strokes:
            raise _err(
                "stroke_partition_mismatch",
                "所报左右阴阳画须完整分配全字笔画，不猜或重复计画",
                "total_strokes",
                expected=self.left_strokes + self.right_strokes,
            )
        return self


class TextCount(FateBridgeBaseRequest):
    method: Literal["text_count"]
    character_count: StrictInt = Field(
        ge=11,
        le=1_000_000,
        description="Confirmed character count without silent exclusions. The default fixed transcription supports up to 100 characters; explicit nlc1925_selected_span preserves 百餘字 with counts above 100 marked as software extensions (upper bound 1,000,000).",
    )
    text_basis: Literal["fixed_transcription_2690596", "nlc1925_selected_span"] = Field(
        default="fixed_transcription_2690596",
        description="Explicit source choice: fixed transcription百字 or selected facsimile百餘字. Never switch source after seeing a result",
    )
    line_sum_basis: LineSumBasis = Field(
        default="raw_counts",
        description="Declared reading of合二卦總數: sum raw character halves or their reduced trigram numbers; no hour added. Both distinct casts retained; not uniquely adjudicated by the selected span",
    )

    @model_validator(mode="after")
    def text_extent(self) -> "TextCount":
        if (
            self.text_basis == "fixed_transcription_2690596"
            and self.character_count > 100
        ):
            raise _err(
                "character_count_exceeds_basis",
                "固定转录工作范围至100；影印百餘字须显式选择nlc1925_selected_span，且其精确上限未裁定",
                "character_count",
                le=100,
            )
        return self


class ExistingCast(FateBridgeBaseRequest):
    method: Literal["existing"]
    hexagram_code: str = Field(
        pattern=r"^[01]{6}$", description="Actual existing cast, bottom line first"
    )
    moving_line: StrictInt = Field(
        ge=1, le=6, description="The one actual moving line, bottom=1; never draw again"
    )


class LunarTimeAddedCount(FateBridgeBaseRequest):
    method: Literal["lunar_time_added_count"]
    year_branch: EarthlyBranch = Field(
        description="Confirmed lunar year branch; not a Gregorian year or Li Chun year pillar"
    )
    lunar_month: StrictInt = Field(
        ge=1,
        le=12,
        description="Caller-confirmed lunar month number; no date conversion or leap-month adjudication",
    )
    lunar_day: StrictInt = Field(
        ge=1,
        le=30,
        description="Caller-confirmed lunar day; this branch alone cannot validate the actual month's length",
    )
    hour_branch: EarthlyBranch
    added_count: Count = Field(
        description="Confirmed added count, e.g. supplied surname count(s); never inferred from modern glyph strokes. Upper raw sum includes it, lower and moving-line sum add the original hour number once"
    )


MeihuaCasting = Annotated[
    SoundGroups
    | ObjectCount
    | ObservedTrigrams
    | ObservedCategories
    | ZhangChi
    | ChiCun
    | TextTones
    | TextStrokes
    | SingleCharacter
    | TextCount
    | ExistingCast
    | LunarTimeAddedCount,
    Field(discriminator="method"),
]


class MeihuaDayQiContext(_NonBlankMixin, FateBridgeBaseRequest):
    _nonblank_specs: ClassVar[tuple[tuple[str, str, str | None], ...]] = (
        ("label", "日气资料label不能仅为空白", None),
    )
    label: ShortLabel
    day_branch: EarthlyBranch = Field(
        description="Caller-confirmed day branch, never the hour/year branch or lunar day number"
    )
    declared_day_boundary: Literal["local_midnight", "zi_start"] | None = Field(
        default=None,
        description="Optional caller-declared day boundary convention; recorded as provided without inferring another date or branch.",
    )


class MeihuaQuerentPosition(_NonBlankMixin, FateBridgeBaseRequest):
    _nonblank_specs: ClassVar[tuple[tuple[str, str, str | None], ...]] = (
        ("reference_label", "方应须有已报方位参照，不能用空白代替未知", None),
    )
    direction: Direction = Field(
        description="Reported compass side occupied by the person asking at this cast; not movement heading, facing, address or the casting object's direction. No compass bearing or north-reference conversion inferred"
    )
    reference_label: ShortLabel = Field(
        description="Caller-reported reference/origin for this occupied compass side; recorded verbatim without geocoding."
    )


class MeihuaResponseContext(_NonBlankMixin, FateBridgeBaseRequest):
    _nonblank_specs: ClassVar[tuple[tuple[str, str, str | None], ...]] = (
        ("label", "十应现场资料label不能仅为空白", None),
    )
    label: ShortLabel
    same_casting_episode_confirmed: _ConstTrue = Field(
        description="Caller explicitly confirms these conditions were observed during this casting episode."
    )
    querent_position: MeihuaQuerentPosition | None = None
    weather: _WeatherList | None = Field(
        default=None,
        min_length=1,
        max_length=6,
        description="Reported present conditions corresponding to 晴明/雨/雪/雨雪未分/風/雷 for human-matter 天時應. Both rain and snow map to 坎, while 坎體宜雨 specifies rain only (rain_or_snow keeps that preference pending). Omit or pass null if unknown; multiple observations are retained.",
    )
    setting: _SettingList | None = Field(
        default=None,
        min_length=1,
        max_length=5,
        description="Reported place at the cast: 竹林/江河溪澗池沼/五金/窰竈爐火/土瓦. Keep all source trigram candidates; never infer setting from address, objects, question or unseen scene",
    )
    human: _HumanList | None = Field(
        default=None,
        min_length=1,
        max_length=6,
        description="Caller-reported source classes 老人/老婦/少男/少女 or observed 笑語/哭泣. No numerical age cutoffs or automatic person classification; laughter and weeping do not map to a trigram.",
    )

    @model_validator(mode="after")
    def confirmed_and_unique(self) -> "MeihuaResponseContext":
        if not self.same_casting_episode_confirmed:
            raise ValueError("十应资料须明确确认是同次起卦时已报现场条件")
        for name in ("weather", "setting", "human"):
            values = getattr(self, name)
            if values is not None and len(set(values)) != len(values):
                raise ValueError("同类现场条目不得重复以增加象义票数")
        return self

    def validate_quiet_context(self, context: dict[str, object] | None) -> None:
        if context is None:
            return
        if any(
            getattr(self, n) is not None
            for n in ("querent_position", "weather", "setting", "human")
        ) and all(
            context.get(n) is True
            for n in ("quiet_room", "nothing_heard", "nothing_seen")
        ):
            raise ValueError("同次静室无所闻见的完整声明不能同时附带十应现场事实")
        if (
            "heard_laughter" in (self.human or [])
            and context.get("nothing_heard") is True
        ):
            raise ValueError("同次已闻笑语与nothing_heard=true相冲突")


class MeihuaWeatherContext(FateBridgeBaseRequest):
    season: WeatherSeason | None = Field(
        default=None,
        description="Confirmed season in the source's weather context; not inferred from a timezone or Gregorian month",
    )
    prior_condition: WeatherPriorCondition | None = Field(
        default=None,
        description="Caller-confirmed prior weather: prolonged_rain, prolonged_clear, or neither_prolonged only when both prolonged conditions are confirmed false. None means unknown, never confirmed neither. The original gives no number of days for 久. No rainfall alone does not establish clear sky; a completed dry day, a missing observation or a cast cannot supply this fact",
    )
    many_min_count: StrictInt | None = Field(
        default=None,
        ge=2,
        le=6,
        description="Declared software threshold for 多, with both six-position and five-role static-once scope probes retained. The raw six-position status is qualified when scopes disagree; neither scope is claimed as uniquely classical. If absent, potentially applicable 多 conditions remain pending",
    )


class MeihuaExternalObservation(_NonBlankMixin, FateBridgeBaseRequest):
    _nonblank_specs: ClassVar[tuple[tuple[str, str, str | None], ...]] = (
        (
            "label",
            "外应资料须有已报描述，不能用空白代替未知事实",
            "blank_observation_label",
        ),
    )
    manifestation: _Manifestation = Field(
        description="Caller-reported source category; gold_silver_treasure and weapon are explicit NLC1925 內外論 classifications and are not inferred from generic metal ornaments, sharp tools, or free text. Omit if unknown."
    )
    label: ShortLabel = Field(
        description="Caller description or reference for this reported observation."
    )
    motion: Literal["moving", "stationary"] | None = Field(
        default=None,
        description="Optional caller-reported motion of this external observation (moving water or carried soil versus still wells or ground). Omit if unknown; not inferred from material or inner symbolic roles.",
    )
    orientation: Literal["approaching", "departing"] | None = Field(
        default=None,
        description="Caller-reported movement toward or away from the observer at the same instant, for 卷二·向背. Separate from motion and compass direction. Omit if unknown.",
    )

    @model_validator(mode="after")
    def validate_observation(self) -> "MeihuaExternalObservation":
        if self.orientation is not None and self.motion == "stationary":
            raise _err(
                "conflicting_motion_orientation",
                "同一时刻静止的外物不能同时声明趋近或离开",
                "orientation",
            )
        return self


class MeihuaObservationContext(_NonBlankMixin, FateBridgeBaseRequest):
    _nonblank_specs: ClassVar[tuple[tuple[str, str, str | None], ...]] = (
        (
            "label",
            "闻见语境须有已报说明，不能用空白代替未知",
            "blank_observation_label",
        ),
    )
    label: ShortLabel = Field(
        description="Caller reference for the same casting episode and observer; recorded verbatim without parsing."
    )
    quiet_room: StrictBool | None = Field(
        default=None,
        description="Caller declaration of 在静室 for this cast; omit/null if unknown. Physical setting is not mental stillness or a decibel measurement",
    )
    nothing_heard: StrictBool | None = Field(
        default=None,
        description="Caller declaration of no external 所闻 in the selected 静占 sense at this cast; omit/null if unknown. No inference from absent records or unimplemented categories",
    )
    nothing_seen: StrictBool | None = Field(
        default=None,
        description="Caller declaration of no external 所见 in the selected 静占 sense at this cast; omit/null if unknown. No inference from an unseen scene, empty records or unimplemented categories",
    )


class MeihuaInterpretationOptions(FateBridgeBaseRequest):
    analysis_mode: Literal["body_use", "weather"] = Field(
        default="body_use",
        description="Explicit structural analysis mode: body_use (default, 体用生克与卦象结构) or weather (天时占，不分体用).",
    )
    weather_context: MeihuaWeatherContext | None = Field(
        default=None,
        description="Optional caller-confirmed season and weather declarations, only with analysis_mode=weather. Omit unknown facts; these conditions qualify the selected classical weather clauses.",
    )
    observation_context: MeihuaObservationContext | None = Field(
        default=None,
        description="Optional same-cast quiet-room and hearing/vision declarations for body_use mode (selected NLC1925 静占 conditions). Omit if uncollected.",
    )
    response_context: MeihuaResponseContext | None = Field(
        default=None,
        description="Optional caller-reported same-cast 方應/天時應/地理應/人事應 for body_use mode. No scene, direction or weather inferred; retain multiple trigram candidates and source variants. Not a casting method or combined ten-response verdict.",
    )
    observer_activity: Literal["seated", "walking", "standing"] | None = Field(
        default=None,
        description="Optional caller-confirmed observer activity corresponding to selected NLC1925 我坐/我行/我立. Omit if unknown; no inference from question or external movement. Selected relative wording only. body_use mode only.",
    )
    external_observations: list[MeihuaExternalObservation] | None = Field(
        default=None,
        min_length=1,
        max_length=12,
        description="Optional caller-reported manifestations for body_use mode; NLC1925 selected material-versus-appearance qualifications plus explicit gold_silver_treasure/weapon original-body symbolic cases. Omit if unknown; max 12 items.",
    )

    @model_validator(mode="after")
    def context_matches_mode(self) -> "MeihuaInterpretationOptions":
        for field_name, msg in (
            ("response_context", "所选十应体用现场条件仅用于体用模式，不能套用天时占"),
            ("observation_context", "所选静占体用语境仅用于体用模式，不能套用天时占"),
            (
                "observer_activity",
                "observer_activity仅用于所选人事动静条款，不能套用天时占",
            ),
            ("external_observations", "所选外应体用资格仅用于体用模式，不能套用天时占"),
        ):
            if (
                getattr(self, field_name) is not None
                and self.analysis_mode == "weather"
            ):
                raise _err("invalid_mode_context", msg, field_name)
        if self.weather_context is not None and self.analysis_mode != "weather":
            raise _err(
                "invalid_mode_context",
                "weather_context须与analysis_mode=weather一起提供",
                "weather_context",
            )
        obs = self.observation_context
        if self.response_context is not None:
            self.response_context.validate_quiet_context(
                obs.model_dump(mode="json") if obs is not None else None
            )
        if (
            obs is not None
            and self.external_observations is not None
            and all(
                getattr(obs, k) is True
                for k in ("quiet_room", "nothing_heard", "nothing_seen")
            )
        ):
            raise _err(
                "conflicting_quiet_observation",
                "同次静室且无所闻见的声明不能同时附带已报外应资料",
                "external_observations",
            )
        return self


class MeihuaCastRequest(MeihuaInterpretationOptions):
    day_qi_context: MeihuaDayQiContext | None = Field(
        default=None,
        description="Optional caller-confirmed day branch for selected NLC1925 日應 clauses (body_use mode only). Omit if unknown; no datetime is inferred from hour, year, or lunar day.",
    )
    casting: MeihuaCasting = Field(
        description="Confirmed casting input. Select method explicitly and supply its observed counts, trigrams or existing hexagram; the method determines the required fields."
    )
    season_month_branch: EarthlyBranch | None = Field(
        default=None,
        description="Optional independently resolved solar-term month branch. If unknown, seasonal strength stays unavailable; no date/time is invented",
    )

    @model_validator(mode="after")
    def observation_matches_casting(self) -> "MeihuaCastRequest":
        if self.day_qi_context is not None and self.analysis_mode == "weather":
            raise _err(
                "invalid_mode_context",
                "所选日气体用条款仅用于体用模式，不能套用天时占",
                "day_qi_context",
            )
        if self.observation_context is not None:
            ensure_observation_method_context(
                self.casting.method, self.observation_context.model_dump(mode="json")
            )
        return self
