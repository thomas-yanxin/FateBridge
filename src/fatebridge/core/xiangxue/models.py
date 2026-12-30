"""Pydantic request and output contracts for physiognomy and palmistry."""

from __future__ import annotations

from datetime import date
from math import isfinite
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, StrictBool, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.contracts.base import FULL_FACT, ProjectedOutput, audit_field
from fatebridge.core.receipt_models import RunMetadata
from fatebridge.utils.input_guards import StrictNumericBaseModel


class XiangxueInput(StrictNumericBaseModel):
    """Base input contract for xiangxue models without importing core.requests."""

    model_config = ConfigDict(defer_build=True, extra="forbid", allow_inf_nan=False)


ObservationBasis = Literal["measured", "user_confirmed", "image_observed"]
ElementCode = Literal["wood", "fire", "earth", "metal", "water"]
GenderCode = Literal["male", "female"]

FaceLateralityPolicy = Literal["male_left_female_right", "left_first", "right_first"]
TwelfthPalaceSchool = Literal["parent_palace", "appearance_palace"]
AgeSystem = Literal["nominal_sui", "completed_age"]

FacePalaceId = Literal[
    "ming_gong",
    "cai_bo",
    "xiong_di",
    "tian_zhai",
    "zi_nv",
    "nu_pu",
    "fu_qi",
    "ji_e",
    "qian_yi",
    "guan_lu",
    "fu_de",
    "fu_mu",
    "xiang_mao",
]
FeatureStatus = Literal[
    "full_bright",
    "balanced",
    "depressed_narrow",
    "marked_scarred",
]
MountainId = Literal[
    "south_forehead",
    "north_chin",
    "east_left_cheekbone",
    "west_right_cheekbone",
    "central_nose",
]
RiverId = Literal["ear_jiang", "eye_he", "mouth_huai", "nose_ji"]
OfficialId = Literal[
    "ear_caiting",
    "brow_baoshou",
    "eye_jiancha",
    "nose_shenbian",
    "mouth_chuna",
]
TenCharacterFaceId = Literal[
    "jia", "you", "shen", "tian", "tong", "wang", "yuan", "mu", "yong", "feng"
]
ComplexionColor = Literal[
    "qing_green_blue",
    "chi_red",
    "huang_yellow",
    "bai_white",
    "hei_black",
    "zi_purple",
]
ComplexionLuster = Literal["luminous", "neutral", "dull_dark"]
ComplexionSeason = Literal["spring", "summer", "late_season_earth", "autumn", "winter"]
ThreeDivisionCategory = Literal[
    "balanced", "upper_dominant", "middle_dominant", "lower_dominant"
]

PalmLateralityPolicy = Literal[
    "dominant_acquired", "male_left_female_right", "left_innate_right_acquired"
]
TrigramLayoutSchool = Literal["houtian_standard", "kan_wrist_qian_radial"]
HandShapeSystem = Literal[
    "both", "chinese_five_elements", "western_four_elements", "cheiro_seven_types"
]
PalmTimingSchool = Literal[
    "cheiro_benham_anchors", "traditional_chinese_sancai", "benham_saturn_crossings"
]
TrigramRegionId = Literal[
    "qian", "kan", "gen", "zhen", "xun", "li", "kun", "dui", "mingtang"
]
WesternMountId = Literal[
    "jupiter",
    "saturn",
    "sun",
    "mercury",
    "venus",
    "luna",
    "mars_lower",
    "mars_upper",
    "plain_of_mars",
]
MountProminence = Literal["prominent", "balanced", "flat", "depressed"]
TimingLineId = Literal["life_line", "head_line", "heart_line", "fate_line"]
LineQuality = Literal["deep_clear", "balanced", "faint_broken", "chained", "absent"]
LineOriginPattern = Literal[
    "joined_life_head", "separated_life_head", "three_independent"
]
LineEventType = Literal[
    "break", "island", "branch_up", "branch_down", "intersection", "fork"
]
FingertipShape = Literal["square", "spatulate", "conic", "pointed", "mixed"]
FingerPattern = Literal["whorl", "loop", "arch"]
FingerKey = Literal[
    "left_thumb",
    "left_index",
    "left_middle",
    "left_ring",
    "left_pinky",
    "right_thumb",
    "right_index",
    "right_middle",
    "right_ring",
    "right_pinky",
]


class ImageQualityMetadata(XiangxueInput):
    """Optional imaging metadata used to gate reliability of visual observations."""

    lighting_calibrated: StrictBool | None = None
    beauty_filter_detected: StrictBool | None = None
    pose_frontal: StrictBool | None = None
    focus_clear: StrictBool | None = None
    notes: str | None = Field(default=None, max_length=500)

    @property
    def poor_imaging(self) -> bool:
        return (
            self.focus_clear is False
            or self.pose_frontal is False
            or self.beauty_filter_detected is True
            or self.lighting_calibrated is False
        )


def _check_scale(path: str, dimensions: tuple[float | None, ...]) -> None:
    values = [v for v in dimensions if v is not None]
    if values and not isfinite(max(values) / min(values)):
        raise PydanticCustomError(
            "unrepresentable_measurement_ratio",
            "尺寸比例超出可表示范围，请核对测量单位和数值",
            {"path": path},
        )


class ThreeDivisionsInput(XiangxueInput):
    """Upper/middle/lower facial division measurements or category."""

    upper: float | None = Field(
        default=None,
        gt=0,
        description="发际正中至眉间。三段须同单位，发际不可见时不要用眉眼距离替代。",
    )
    middle: float | None = Field(default=None, gt=0, description="眉间至鼻下点。")
    lower: float | None = Field(default=None, gt=0, description="鼻下点至颏下点。")
    category: ThreeDivisionCategory | None = None
    observation_basis: ObservationBasis | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_complete(self) -> ThreeDivisionsInput:
        nums = (self.upper, self.middle, self.lower)
        has_any_num = any(v is not None for v in nums)
        has_all_num = all(v is not None for v in nums)
        if has_any_num and not has_all_num:
            raise PydanticCustomError(
                "incomplete_three_divisions",
                "three_divisions 必须同时提供 upper、middle、lower 三项正数",
                {"path": "three_divisions"},
            )
        _check_scale("three_divisions", nums)
        if not has_all_num and self.category is None:
            raise PydanticCustomError(
                "empty_three_divisions",
                "three_divisions 须提供三停长度/比例或 category",
                {"path": "three_divisions"},
            )
        return self


class FiveEyesInput(XiangxueInput):
    """Five consecutive horizontal lengths at eye level, from the subject's left."""

    left_temple: float = Field(
        gt=0,
        description="本人左脸缘至左眼外眦。正面平视，五段沿同一水平轴测量，单位相同。",
    )
    left_eye: float = Field(gt=0, description="本人左眼外眦至内眦。")
    intercanthal: float = Field(gt=0, description="两眼内眦间距。")
    right_eye: float = Field(gt=0, description="本人右眼内眦至外眦。")
    right_temple: float = Field(gt=0, description="本人右眼外眦至右脸缘。")
    observation_basis: ObservationBasis | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @property
    def widths(self) -> dict[str, float]:
        return {
            "left_temple": self.left_temple,
            "left_eye": self.left_eye,
            "intercanthal": self.intercanthal,
            "right_eye": self.right_eye,
            "right_temple": self.right_temple,
        }

    @model_validator(mode="after")
    def _validate_scale(self) -> FiveEyesInput:
        _check_scale("five_eyes", tuple(self.widths.values()))
        return self


class FaceGeometryInput(XiangxueInput):
    """Facial geometric ratios or explicit classical shape tags."""

    forehead_width: float | None = Field(
        default=None,
        gt=0,
        description="两侧额颞点间宽度。四项尺寸同单位，先校正头部偏转。",
    )
    cheekbone_width: float | None = Field(
        default=None, gt=0, description="左右颧点间的最大面宽。"
    )
    jaw_width: float | None = Field(
        default=None, gt=0, description="左右下颌角点之间的宽度。"
    )
    face_length: float | None = Field(
        default=None, gt=0, description="发际正中至颏下点的面高。"
    )
    bony_prominence: Literal["low", "moderate", "high"] | None = None
    flesh_fullness: Literal["lean", "moderate", "full"] | None = None
    five_element_type: ElementCode | None = None
    ten_character_type: TenCharacterFaceId | None = None
    observation_basis: ObservationBasis | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_geometry(self) -> FaceGeometryInput:
        dims = (
            self.forehead_width,
            self.cheekbone_width,
            self.jaw_width,
            self.face_length,
        )
        has_dims = all(v is not None for v in dims)
        has_any_dim = any(v is not None for v in dims)
        _check_scale("face_geometry", dims)
        if has_any_dim and not has_dims:
            raise PydanticCustomError(
                "incomplete_face_geometry",
                "face_geometry 几何测量须同时提供 forehead_width、cheekbone_width、jaw_width 与 face_length",
                {"path": "face_geometry"},
            )
        if (
            not has_dims
            and self.five_element_type is None
            and self.ten_character_type is None
        ):
            raise PydanticCustomError(
                "empty_face_geometry",
                "face_geometry 须提供四项几何尺寸或 five_element_type/ten_character_type",
                {"path": "face_geometry"},
            )
        return self


class FacePalaceObservation(XiangxueInput):
    """Observation for one of the twelve facial palaces."""

    palace_id: FacePalaceId
    status: FeatureStatus
    notes: str | None = Field(default=None, max_length=300)
    observation_basis: ObservationBasis | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class ComplexionObservation(XiangxueInput):
    """Observed facial complexion color, luster, target palace, and optional season."""

    color: ComplexionColor
    luster: ComplexionLuster = "neutral"
    target_palace: FacePalaceId | None = None
    season: ComplexionSeason | None = None
    observation_basis: ObservationBasis | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


def _reading_date(
    prefix: str, year: int | None, month: int | None, day: int | None
) -> date | None:
    if month is None and day is None:
        return None
    if year is None or month is None or day is None:
        missing = "year" if year is None else "month" if month is None else "day"
        raise PydanticCustomError(
            f"incomplete_{prefix}_date",
            f"{prefix} 可只填年份，提供月或日时须补齐年月日",
            {"path": f"{prefix}_{missing}"},
        )
    try:
        return date(year, month, day)
    except ValueError as exc:
        raise PydanticCustomError(
            f"invalid_{prefix}_date",
            f"无效的 {prefix} 日期，{exc}",
            {"path": f"{prefix}_day"},
        ) from None


class _DatedReadingRequest(XiangxueInput):
    """Civil dates shared by the two observation contracts."""

    birth_year: int | None = Field(default=None, ge=1800, le=2200)
    birth_month: int | None = Field(default=None, ge=1, le=12)
    birth_day: int | None = Field(default=None, ge=1, le=31)
    gender: GenderCode | None = None
    analysis_year: int | None = Field(default=None, ge=1800, le=2200)
    analysis_month: int | None = Field(default=None, ge=1, le=12)
    analysis_day: int | None = Field(default=None, ge=1, le=31)
    nominal_age: int | None = Field(
        default=None,
        ge=1,
        le=120,
        description="显式虚岁。提供两端年份时须与选定换岁口径一致。",
    )
    nominal_age_basis: Literal["civil_year", "lunar_new_year"] = Field(
        default="civil_year",
        description="默认按公历年份差加一。lunar_new_year 按农历年差加一，需两端完整公历日期。",
    )

    @property
    def resolved_nominal_age(self) -> int | None:
        if self.nominal_age_basis == "lunar_new_year":
            from fatebridge.core.almanac import fast_lunar_dict

            birth = _reading_date(
                "birth", self.birth_year, self.birth_month, self.birth_day
            )
            analysis = _reading_date(
                "analysis", self.analysis_year, self.analysis_month, self.analysis_day
            )
            if birth is None or analysis is None:
                raise PydanticCustomError(
                    "incomplete_lunar_age",
                    "按农历新年换岁需要完整公历出生日期和分析日期",
                    {"path": "nominal_age_basis"},
                )
            try:
                return (
                    int(fast_lunar_dict(analysis)["year"])
                    - int(fast_lunar_dict(birth)["year"])
                    + 1
                )
            except ValueError as exc:
                raise PydanticCustomError(
                    "unsupported_lunar_age", str(exc), {"path": "nominal_age_basis"}
                ) from None
        if self.birth_year is not None and self.analysis_year is not None:
            return self.analysis_year - self.birth_year + 1
        return self.nominal_age

    @model_validator(mode="after")
    def _check_dates(self) -> _DatedReadingRequest:
        birth = _reading_date(
            "birth", self.birth_year, self.birth_month, self.birth_day
        )
        analysis = _reading_date(
            "analysis", self.analysis_year, self.analysis_month, self.analysis_day
        )
        if (
            self.birth_year is not None
            and self.analysis_year is not None
            and self.analysis_year < self.birth_year
        ) or (birth is not None and analysis is not None and analysis < birth):
            raise PydanticCustomError(
                "analysis_before_birth",
                "分析日期不能早于出生日期",
                {"path": "analysis_year"},
            )
        age = self.resolved_nominal_age
        if self.nominal_age is not None and self.nominal_age != age:
            raise PydanticCustomError(
                "inconsistent_nominal_age",
                "nominal_age 与所选换岁口径推导的虚岁不一致",
                {"path": "nominal_age"},
            )
        return self


class FaceReadingRequest(_DatedReadingRequest):
    """Input contract for deterministic classical physiognomy calculations."""

    age_window_span: int = Field(default=0, ge=0, le=10)
    subject_element: ElementCode | None = None

    laterality_policy: FaceLateralityPolicy = "male_left_female_right"
    twelfth_palace_school: TwelfthPalaceSchool = "parent_palace"
    age_system: AgeSystem = "nominal_sui"

    observation_basis: ObservationBasis = "user_confirmed"
    image_quality: ImageQualityMetadata | None = None
    three_divisions: ThreeDivisionsInput | None = None
    five_eyes: FiveEyesInput | None = None
    face_geometry: FaceGeometryInput | None = None
    palaces: list[FacePalaceObservation] | None = Field(default=None, min_length=1)
    five_mountains: dict[MountainId, FeatureStatus] | None = Field(
        default=None, min_length=1
    )
    four_rivers: dict[RiverId, FeatureStatus] | None = Field(default=None, min_length=1)
    five_officials: dict[OfficialId, FeatureStatus] | None = Field(
        default=None, min_length=1
    )
    complexion: ComplexionObservation | None = None
    include_reference_tables: StrictBool = False

    @model_validator(mode="after")
    def _validate_coherent_inputs(self) -> FaceReadingRequest:
        if self.age_system == "completed_age" and (
            self.birth_day is None or self.analysis_day is None
        ):
            raise PydanticCustomError(
                "incomplete_completed_age",
                "按周岁查流年需要完整公历出生日期和分析日期",
                {"path": "age_system"},
            )
        if self.age_window_span and self.resolved_nominal_age is None:
            raise PydanticCustomError(
                "missing_window_age",
                "年龄窗口需要年龄或起止年份",
                {"path": "age_window_span"},
            )
        if self.palaces and len({p.palace_id for p in self.palaces}) != len(
            self.palaces
        ):
            raise PydanticCustomError(
                "duplicate_palace", "每个面部宫位只可录入一次", {"path": "palaces"}
            )
        has_observation = any(
            v is not None
            for v in (
                self.three_divisions,
                self.five_eyes,
                self.face_geometry,
                self.palaces,
                self.five_mountains,
                self.four_rivers,
                self.five_officials,
                self.complexion,
            )
        )
        if (
            self.resolved_nominal_age is None
            and not has_observation
            and not self.include_reference_tables
        ):
            raise PydanticCustomError(
                "empty_face_reading_input",
                "face_reading 须至少提供年龄/生辰与分析年份、一项形态观测，或设置 include_reference_tables=true",
                {"path": "nominal_age"},
            )
        return self


class PalmGeometryInput(XiangxueInput):
    """Hand and finger measurements or explicit classical morphology tags."""

    palm_length: float | None = Field(
        default=None,
        gt=0,
        description="腕横纹中点至中指根部横纹中点。三项长度须同单位。",
    )
    palm_width: float | None = Field(
        default=None, gt=0, description="掌指关节处掌宽，不计拇指。"
    )
    middle_finger_length: float | None = Field(
        default=None, gt=0, description="中指根部横纹中点至指尖。"
    )
    fingertip_shape: FingertipShape | None = None
    palm_thickness: Literal["thin", "moderate", "thick"] | None = None
    joint_knottiness: Literal["smooth", "moderate", "knotty"] | None = None
    chinese_element_type: ElementCode | None = None
    western_element_type: Literal["earth", "air", "fire", "water"] | None = None
    cheiro_type: (
        Literal[
            "elementary",
            "square",
            "spatulate",
            "philosophic",
            "conic",
            "psychic",
            "mixed",
        ]
        | None
    ) = None
    observation_basis: ObservationBasis | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_geometry(self) -> PalmGeometryInput:
        dims = (self.palm_length, self.palm_width, self.middle_finger_length)
        has_any_dim = any(v is not None for v in dims)
        has_all_dim = all(v is not None for v in dims)
        _check_scale("palm_geometry", dims)
        if has_any_dim and not has_all_dim:
            raise PydanticCustomError(
                "incomplete_palm_geometry",
                "palm_geometry 几何测量须同时提供 palm_length、palm_width 与 middle_finger_length",
                {"path": "palm_geometry"},
            )
        if (
            not has_all_dim
            and self.chinese_element_type is None
            and self.western_element_type is None
            and self.cheiro_type is None
            and self.fingertip_shape is None
        ):
            raise PydanticCustomError(
                "empty_palm_geometry",
                "palm_geometry 须提供三项几何尺寸或显式手型类别",
                {"path": "palm_geometry"},
            )
        return self


class PalmRegionObservation(XiangxueInput):

    prominence: MountProminence
    markings: list[str] | None = None
    observation_basis: ObservationBasis | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class TrigramObservation(PalmRegionObservation):
    trigram_id: TrigramRegionId


class MountObservation(PalmRegionObservation):
    mount_id: WesternMountId = Field(
        description="按 Cheiro 图 XII 定位，独立于掌中八卦。太阳丘为 sun。"
    )


class MajorLinesInput(XiangxueInput):
    """Structured flags for major palm lines and compound classical patterns."""

    life_line: LineQuality | None = None
    head_line: LineQuality | None = None
    heart_line: LineQuality | None = None
    fate_line: LineQuality | None = None
    sun_line: LineQuality | None = None
    marriage_lines: LineQuality | None = None
    health_line: LineQuality | None = None
    life_head_origin: LineOriginPattern | None = None
    head_and_heart_merged: StrictBool | None = None
    pseudo_simian_bridge: StrictBool | None = None
    ingot_closed: StrictBool | None = None
    m_pattern_present: StrictBool | None = None
    fuzi_eye_present: StrictBool | None = None
    observation_basis: ObservationBasis | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_observations(self) -> MajorLinesInput:
        if not any(
            getattr(self, field) is not None
            for field in self.model_fields_set - {"observation_basis", "confidence"}
        ):
            raise PydanticCustomError(
                "empty_major_lines",
                "须提供至少一项实际掌纹观测",
                {"path": "major_lines"},
            )
        return self


class LineEventInput(XiangxueInput):
    """One observed event along a palm line for deterministic age anchoring."""

    line: TimingLineId
    position_ratio: float = Field(
        ge=0.0,
        le=1.0,
        description="沿参考主干自起点量至事件的弧长占比。Benham 交点法以腕纹至中指根为全程。",
    )
    event_type: LineEventType
    notes: str | None = Field(default=None, max_length=300)
    observation_basis: ObservationBasis | None = None


class SaturnCrossingsInput(XiangxueInput):
    """Observed intersections along one wrist-to-middle-finger path."""

    head_ratio: float = Field(
        gt=0, lt=1, description="事业线由腕纹向中指根，与智慧线交点的弧长占比。"
    )
    heart_ratio: float = Field(
        gt=0, lt=1, description="同一参考路径与感情线交点的弧长占比。"
    )
    normally_placed: StrictBool = Field(
        description="已确认智慧线与感情线位置正常，掌方庭无明显过宽或过窄。"
    )

    @model_validator(mode="after")
    def _check_placement(self) -> SaturnCrossingsInput:
        if not self.normally_placed or self.head_ratio >= self.heart_ratio:
            raise PydanticCustomError(
                "invalid_saturn_crossings",
                "Benham 交点法须确认两线位置正常，且 0 < head_ratio < heart_ratio < 1",
                {"path": "saturn_crossings"},
            )
        return self


class PalmReadingRequest(_DatedReadingRequest):
    """Input contract for deterministic Chinese and Western palmistry rules."""

    hand: Literal["left", "right", "both"] = Field(
        default="right",
        description="按本人解剖侧标记，镜像照片须先还原。掌型、掌区和纹路每次限一只手，十指斗箕可同时录入。",
    )
    dominant_hand: Literal["left", "right"] | None = None
    subject_element: ElementCode | None = None

    laterality_policy: PalmLateralityPolicy = "dominant_acquired"
    trigram_layout_school: TrigramLayoutSchool = "houtian_standard"
    hand_shape_system: HandShapeSystem = "both"
    timing_school: PalmTimingSchool = Field(
        default="cheiro_benham_anchors",
        description="前两套为项目定年表。benham_saturn_crossings 使用事业线实测交点。",
    )
    saturn_crossings: SaturnCrossingsInput | None = None

    observation_basis: ObservationBasis = "user_confirmed"
    image_quality: ImageQualityMetadata | None = None
    palm_geometry: PalmGeometryInput | None = None
    trigram_observations: list[TrigramObservation] | None = Field(
        default=None, min_length=1
    )
    mount_observations: list[MountObservation] | None = Field(
        default=None, min_length=1
    )
    major_lines: MajorLinesInput | None = None
    line_events: list[LineEventInput] | None = Field(default=None, min_length=1)
    fingerprints: dict[FingerKey, FingerPattern] | None = Field(
        default=None, min_length=1
    )
    include_reference_tables: StrictBool = False

    @model_validator(mode="after")
    def _validate_coherent_inputs(self) -> PalmReadingRequest:
        regions = self.trigram_observations
        use_crossings = self.timing_school == "benham_saturn_crossings"
        if use_crossings != (self.saturn_crossings is not None):
            raise PydanticCustomError(
                "missing_or_unused_saturn_crossings",
                "benham_saturn_crossings 和 saturn_crossings 必须同时提供",
                {"path": "saturn_crossings"},
            )
        if use_crossings and any(e.line != "fate_line" for e in self.line_events or []):
            raise PydanticCustomError(
                "unsupported_saturn_line",
                "Benham 交点法仅适用于事业线 fate_line",
                {"path": "line_events"},
            )
        if regions and len({p.trigram_id for p in regions}) != len(regions):
            raise PydanticCustomError(
                "duplicate_trigram",
                "每个掌区只可录入一次",
                {"path": "trigram_observations"},
            )
        mounts = self.mount_observations
        if mounts and len({m.mount_id for m in mounts}) != len(mounts):
            raise PydanticCustomError(
                "duplicate_mount",
                "每个西式掌区只可录入一次",
                {"path": "mount_observations"},
            )
        has_hand_observation = any(
            (
                self.palm_geometry,
                regions,
                mounts,
                self.major_lines,
                self.line_events,
                self.saturn_crossings,
            )
        )
        if self.hand == "both" and has_hand_observation:
            raise PydanticCustomError(
                "ambiguous_observed_hand",
                "掌型、掌区与纹路需要指定本人左手或右手。两手请分别提交，可用 batch 同时计算",
                {"path": "hand"},
            )
        if (
            self.resolved_nominal_age is None
            and not has_hand_observation
            and self.fingerprints is None
            and not self.include_reference_tables
        ):
            raise PydanticCustomError(
                "empty_palm_reading_input",
                "palm_reading 须至少提供年龄/生辰与分析年份、一项手部观测，或设置 include_reference_tables=true",
                {"path": "palm_geometry"},
            )
        return self


class FaceReadingOutput(ProjectedOutput):
    """Public output contract for face_reading."""

    analysis_type: Annotated[str | None, FULL_FACT] = None
    status: Annotated[str | None, FULL_FACT] = None
    ruleset: Annotated[dict[str, object] | None, FULL_FACT] = None
    school_policies: Annotated[dict[str, object] | None, FULL_FACT] = None
    coverage: Annotated[dict[str, object] | None, FULL_FACT] = None
    conflicts: Annotated[list[dict[str, object]] | None, FULL_FACT] = None
    warnings: list[str] | None = None
    sources: Annotated[list[dict[str, str]] | None, FULL_FACT] = None
    annual_age_site: dict[str, object] | None = None
    three_divisions: dict[str, object] | None = None
    five_eyes: dict[str, object] | None = None
    face_shape: dict[str, object] | None = None
    palaces_and_structures: dict[str, object] | None = None
    complexion_timing: dict[str, object] | None = None
    classical_citations: list[dict[str, object]] | None = None
    reference_tables: dict[str, object] | None = None
    unavailable_fields: list[str] | None = None
    engine: str | None = audit_field(full_result="non_null")
    audit_details: dict[str, object] | None = audit_field(full_result="non_null")
    run_metadata: RunMetadata | None = None


class PalmReadingOutput(ProjectedOutput):
    """Public output contract for palm_reading."""

    analysis_type: Annotated[str | None, FULL_FACT] = None
    status: Annotated[str | None, FULL_FACT] = None
    ruleset: Annotated[dict[str, object] | None, FULL_FACT] = None
    school_policies: Annotated[dict[str, object] | None, FULL_FACT] = None
    coverage: Annotated[dict[str, object] | None, FULL_FACT] = None
    conflicts: Annotated[list[dict[str, object]] | None, FULL_FACT] = None
    warnings: list[str] | None = None
    sources: Annotated[list[dict[str, str]] | None, FULL_FACT] = None
    laterality: dict[str, object] | None = None
    hand_shape: dict[str, object] | None = None
    trigrams_and_mounts: dict[str, object] | None = None
    western_mounts: dict[str, object] | None = None
    lines_and_patterns: dict[str, object] | None = None
    line_timing: dict[str, object] | None = None
    fingerprints: dict[str, object] | None = Field(
        default=None, json_schema_extra={"x-fatebridge-domain-fact": True}
    )
    classical_citations: list[dict[str, object]] | None = None
    reference_tables: dict[str, object] | None = None
    unavailable_fields: list[str] | None = None
    engine: str | None = audit_field(full_result="non_null")
    audit_details: dict[str, object] | None = audit_field(full_result="non_null")
    run_metadata: RunMetadata | None = None
