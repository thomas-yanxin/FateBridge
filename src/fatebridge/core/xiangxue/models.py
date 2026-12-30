"""Pydantic request and output contracts for physiognomy and palmistry."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, StrictBool, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.contracts.base import FULL_FACT, ProjectedOutput, audit_field
from fatebridge.core.receipt_models import RunMetadata
from fatebridge.utils.input_guards import StrictNumericBaseModel


class XiangxueInput(StrictNumericBaseModel):
    """Base input contract for xiangxue models without importing core.requests."""

    model_config = ConfigDict(defer_build=True, extra="forbid")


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
PalmTimingSchool = Literal["cheiro_benham_anchors", "traditional_chinese_sancai"]
TrigramRegionId = Literal[
    "qian", "kan", "gen", "zhen", "xun", "li", "kun", "dui", "mingtang"
]
MountProminence = Literal["prominent", "balanced", "flat", "depressed"]
PalmLineId = Literal[
    "life_line",
    "head_line",
    "heart_line",
    "fate_line",
    "sun_line",
    "marriage_lines",
    "health_line",
]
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


class ThreeDivisionsInput(XiangxueInput):
    """Upper/middle/lower facial division measurements or category."""

    upper: float | None = Field(default=None, gt=0)
    middle: float | None = Field(default=None, gt=0)
    lower: float | None = Field(default=None, gt=0)
    category: ThreeDivisionCategory | None = None
    observation_basis: ObservationBasis | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_complete(self) -> "ThreeDivisionsInput":
        nums = (self.upper, self.middle, self.lower)
        has_any_num = any(v is not None for v in nums)
        has_all_num = all(v is not None for v in nums)
        if has_any_num and not has_all_num:
            raise PydanticCustomError(
                "incomplete_three_divisions",
                "three_divisions 必须同时提供 upper、middle、lower 三项正数",
                {"path": "three_divisions"},
            )
        if not has_all_num and self.category is None:
            raise PydanticCustomError(
                "empty_three_divisions",
                "three_divisions 须提供三停长度/比例或 category",
                {"path": "three_divisions"},
            )
        return self


class FaceGeometryInput(XiangxueInput):
    """Facial geometric ratios or explicit classical shape tags."""

    forehead_width: float | None = Field(default=None, gt=0)
    cheekbone_width: float | None = Field(default=None, gt=0)
    jaw_width: float | None = Field(default=None, gt=0)
    face_length: float | None = Field(default=None, gt=0)
    bony_prominence: Literal["low", "moderate", "high"] | None = None
    flesh_fullness: Literal["lean", "moderate", "full"] | None = None
    five_element_type: ElementCode | None = None
    ten_character_type: TenCharacterFaceId | None = None
    observation_basis: ObservationBasis | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_geometry(self) -> "FaceGeometryInput":
        has_dims = all(
            v is not None
            for v in (
                self.forehead_width,
                self.cheekbone_width,
                self.jaw_width,
                self.face_length,
            )
        )
        has_any_dim = any(
            v is not None
            for v in (
                self.forehead_width,
                self.cheekbone_width,
                self.jaw_width,
                self.face_length,
            )
        )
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


class FaceReadingRequest(XiangxueInput):
    """Input contract for deterministic classical physiognomy calculations."""

    birth_year: int | None = Field(default=None, ge=1800, le=2200)
    birth_month: int | None = Field(default=None, ge=1, le=12)
    birth_day: int | None = Field(default=None, ge=1, le=31)
    gender: GenderCode | None = None
    analysis_year: int | None = Field(default=None, ge=1800, le=2200)
    analysis_month: int | None = Field(default=None, ge=1, le=12)
    analysis_day: int | None = Field(default=None, ge=1, le=31)
    nominal_age: int | None = Field(default=None, ge=1, le=120)
    age_window_span: int = Field(default=0, ge=0, le=10)
    subject_element: ElementCode | None = None

    laterality_policy: FaceLateralityPolicy = "male_left_female_right"
    twelfth_palace_school: TwelfthPalaceSchool = "parent_palace"
    age_system: AgeSystem = "nominal_sui"

    observation_basis: ObservationBasis = "user_confirmed"
    image_quality: ImageQualityMetadata | None = None
    three_divisions: ThreeDivisionsInput | None = None
    face_geometry: FaceGeometryInput | None = None
    palaces: list[FacePalaceObservation] | None = None
    five_mountains: dict[MountainId, FeatureStatus] | None = None
    four_rivers: dict[RiverId, FeatureStatus] | None = None
    five_officials: dict[OfficialId, FeatureStatus] | None = None
    complexion: ComplexionObservation | None = None
    include_reference_tables: StrictBool = False

    @model_validator(mode="after")
    def _validate_coherent_inputs(self) -> "FaceReadingRequest":
        if (self.analysis_month is None) != (self.analysis_day is None):
            raise PydanticCustomError(
                "incomplete_analysis_date",
                "analysis_month 与 analysis_day 必须同时提供",
                {"path": "analysis_month"},
            )
        if (
            self.analysis_year is not None
            and self.analysis_month is not None
            and self.analysis_day is not None
        ):
            try:
                date(self.analysis_year, self.analysis_month, self.analysis_day)
            except ValueError as exc:
                raise PydanticCustomError(
                    "invalid_analysis_date",
                    f"无效的 analysis 日期: {exc}",
                    {"path": "analysis_day"},
                ) from None
        if (
            self.birth_year is not None
            and self.birth_month is not None
            and self.birth_day is not None
        ):
            try:
                date(self.birth_year, self.birth_month, self.birth_day)
            except ValueError as exc:
                raise PydanticCustomError(
                    "invalid_birth_date",
                    f"无效的 birth 日期: {exc}",
                    {"path": "birth_day"},
                ) from None

        has_age = self.nominal_age is not None or (
            self.birth_year is not None and self.analysis_year is not None
        )
        has_observation = any(
            v is not None
            for v in (
                self.three_divisions,
                self.face_geometry,
                self.palaces,
                self.five_mountains,
                self.four_rivers,
                self.five_officials,
                self.complexion,
            )
        )
        if not has_age and not has_observation and not self.include_reference_tables:
            raise PydanticCustomError(
                "empty_face_reading_input",
                "face_reading 须至少提供年龄/生辰与分析年份、一项形态观测，或设置 include_reference_tables=true",
                {"path": "nominal_age"},
            )
        return self


class PalmGeometryInput(XiangxueInput):
    """Hand and finger measurements or explicit classical morphology tags."""

    palm_length: float | None = Field(default=None, gt=0)
    palm_width: float | None = Field(default=None, gt=0)
    middle_finger_length: float | None = Field(default=None, gt=0)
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
    def _check_geometry(self) -> "PalmGeometryInput":
        dims = (self.palm_length, self.palm_width, self.middle_finger_length)
        has_any_dim = any(v is not None for v in dims)
        has_all_dim = all(v is not None for v in dims)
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


class TrigramObservation(XiangxueInput):
    """Observation for one palm trigram palace / Western mount."""

    trigram_id: TrigramRegionId
    prominence: MountProminence
    markings: list[str] | None = None
    observation_basis: ObservationBasis | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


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


class LineEventInput(XiangxueInput):
    """One observed event along a palm line for deterministic age anchoring."""

    line: TimingLineId
    position_ratio: float = Field(ge=0.0, le=1.0)
    event_type: LineEventType
    notes: str | None = Field(default=None, max_length=300)
    observation_basis: ObservationBasis | None = None


class PalmReadingRequest(XiangxueInput):
    """Input contract for deterministic Chinese and Western palmistry rules."""

    birth_year: int | None = Field(default=None, ge=1800, le=2200)
    birth_month: int | None = Field(default=None, ge=1, le=12)
    birth_day: int | None = Field(default=None, ge=1, le=31)
    gender: GenderCode | None = None
    analysis_year: int | None = Field(default=None, ge=1800, le=2200)
    analysis_month: int | None = Field(default=None, ge=1, le=12)
    analysis_day: int | None = Field(default=None, ge=1, le=31)
    nominal_age: int | None = Field(default=None, ge=1, le=120)
    hand: Literal["left", "right", "both"] = "right"
    dominant_hand: Literal["left", "right"] | None = None
    subject_element: ElementCode | None = None

    laterality_policy: PalmLateralityPolicy = "dominant_acquired"
    trigram_layout_school: TrigramLayoutSchool = "houtian_standard"
    hand_shape_system: HandShapeSystem = "both"
    timing_school: PalmTimingSchool = "cheiro_benham_anchors"

    observation_basis: ObservationBasis = "user_confirmed"
    image_quality: ImageQualityMetadata | None = None
    palm_geometry: PalmGeometryInput | None = None
    trigram_observations: list[TrigramObservation] | None = None
    major_lines: MajorLinesInput | None = None
    line_events: list[LineEventInput] | None = None
    fingerprints: dict[FingerKey, FingerPattern] | None = None
    include_reference_tables: StrictBool = False

    @model_validator(mode="after")
    def _validate_coherent_inputs(self) -> "PalmReadingRequest":
        if (self.analysis_month is None) != (self.analysis_day is None):
            raise PydanticCustomError(
                "incomplete_analysis_date",
                "analysis_month 与 analysis_day 必须同时提供",
                {"path": "analysis_month"},
            )
        if (
            self.analysis_year is not None
            and self.analysis_month is not None
            and self.analysis_day is not None
        ):
            try:
                date(self.analysis_year, self.analysis_month, self.analysis_day)
            except ValueError as exc:
                raise PydanticCustomError(
                    "invalid_analysis_date",
                    f"无效的 analysis 日期: {exc}",
                    {"path": "analysis_day"},
                ) from None
        has_age = self.nominal_age is not None or (
            self.birth_year is not None and self.analysis_year is not None
        )
        has_observation = any(
            v is not None
            for v in (
                self.palm_geometry,
                self.trigram_observations,
                self.major_lines,
                self.line_events,
                self.fingerprints,
            )
        )
        if not has_age and not has_observation and not self.include_reference_tables:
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
    lines_and_patterns: dict[str, object] | None = None
    line_timing: dict[str, object] | None = None
    fingerprints: dict[str, object] | None = None
    classical_citations: list[dict[str, object]] | None = None
    reference_tables: dict[str, object] | None = None
    unavailable_fields: list[str] | None = None
    engine: str | None = audit_field(full_result="non_null")
    audit_details: dict[str, object] | None = audit_field(full_result="non_null")
    run_metadata: RunMetadata | None = None
