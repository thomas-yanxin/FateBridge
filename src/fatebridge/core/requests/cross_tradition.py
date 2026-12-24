"""Request contracts for cross-tradition subject profile and compatibility bridges."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import ClassVar, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.psychometrics.compare import (
    SCALE_TOTAL_ITEMS,
    PsychometricScale,
)
from fatebridge.core.requests.base import FateBridgeBaseRequest, apply_place_location
from fatebridge.core.requests.birth import (
    BirthDateShorthandMixin,
    BirthTimeWindowMixin,
    PersonPairBirthDateShorthandMixin,
    PersonPairBirthTimeWindowMixin,
    _expand_prefixed_birth_time,
)
from fatebridge.core.requests.psychometrics import LikertScore
from fatebridge.core.requests.rectification import RectificationEvent
from fatebridge.utils.birth_input import (
    MAX_PERSON_BIRTH_YEAR,
    MIN_PERSON_BIRTH_YEAR,
    Gender,
)
from fatebridge.utils.data import (
    dedupe_preserving_order,
    normalize_psychometric_response_keys,
    parse_psychometric_item_id,
    psychometric_answer_map,
)
from fatebridge.utils.input_guards import StrictNumericBaseModel
from fatebridge.utils.places import resolve_place_location

ProfileTradition = Literal[
    "bazi", "ziwei", "western", "vedic", "human_design", "psychometrics"
]
CompatibilityTradition = Literal[
    "bazi", "ziwei", "western", "vedic", "sukuyo", "psychometrics"
]


class PsychometricResponseInput(StrictNumericBaseModel):
    """Per-scale questionnaire answers embedded inside cross-tradition bridge requests."""

    responses: dict[str, LikertScore | None] | None = Field(
        default=None,
        description="按题号（'1'..'N'）映射的1-5分整数作答；缺题可省略或设为 null，不可与 ratings 同时提供。",
    )
    ratings: list[LikertScore | None] | None = Field(
        default=None,
        min_length=1,
        description="按第1..N题顺序提交的1-5分整数列表；缺题可设为 null，不可与 responses 同时提供。",
    )

    @field_validator("responses", mode="before")
    @classmethod
    def _normalize_response_keys(cls, value: object) -> object:
        return normalize_psychometric_response_keys(value)

    def to_answer_map(self) -> dict[int, int]:
        return psychometric_answer_map(self.responses, self.ratings)

    @model_validator(mode="after")
    def _validate_answers(self) -> PsychometricResponseInput:
        if self.responses is not None and self.ratings is not None:
            raise PydanticCustomError(
                "conflicting_inputs",
                "responses 与 ratings 不能同时提供，请二选一",
                {"path": "ratings"},
            )
        if self.responses is None and self.ratings is None:
            raise PydanticCustomError(
                "missing_responses",
                "必须提供 responses 或 ratings",
                {"path": "responses"},
            )
        if not self.to_answer_map():
            raise PydanticCustomError(
                "empty_responses",
                "至少需要提供 1 道有效（1-5 整数）作答",
                {"path": "responses" if self.responses is not None else "ratings"},
            )
        return self


def _validate_psychometrics_bundle(
    bundle: Mapping[PsychometricScale, PsychometricResponseInput] | None,
    *,
    path_prefix: str,
) -> None:
    if not bundle:
        return
    for scale, entry in bundle.items():
        max_items = SCALE_TOTAL_ITEMS[scale]
        if entry.responses is not None:
            for raw_key in entry.responses:
                if parse_psychometric_item_id(raw_key, max_items=max_items) is None:
                    raise PydanticCustomError(
                        "invalid_item_id",
                        f"{path_prefix}.{scale} 题号 {raw_key!r} 超出量表范围（1..{max_items}）",
                        {
                            "path": f"{path_prefix}.{scale}.responses",
                            "max_items": max_items,
                        },
                    )
        if entry.ratings is not None and len(entry.ratings) > max_items:
            raise PydanticCustomError(
                "invalid_item_id",
                f"{path_prefix}.{scale} ratings 长度 {len(entry.ratings)} 超出量表总题数 {max_items}",
                {"path": f"{path_prefix}.{scale}.ratings", "max_items": max_items},
            )


def _validate_birth_party(
    model: FateBridgeBaseRequest,
    *,
    prefix: str,
    fields_set: set[str],
    require_hour_when_dated: bool = True,
) -> bool:
    """Validate an optional birth-clock block and resolve place coordinates/timezone."""
    y = getattr(model, f"{prefix}birth_year")
    m = getattr(model, f"{prefix}birth_month")
    d = getattr(model, f"{prefix}birth_day")
    date_parts = (y is not None, m is not None, d is not None)
    has_date = all(date_parts)
    if any(date_parts) and not has_date:
        missing = next(
            f"{prefix}birth_{name}"
            for name, present in zip(("year", "month", "day"), date_parts)
            if not present
        )
        raise PydanticCustomError(
            "incomplete_birth_date",
            f"提供出生日期分量时必须完整提供 {prefix}birth_year / birth_month / birth_day",
            {"path": missing},
        )
    if has_date:
        assert isinstance(y, int) and isinstance(m, int) and isinstance(d, int)
        try:
            date(y, m, d)
        except ValueError as exc:
            raise PydanticCustomError(
                "invalid_calendar_date",
                f"{prefix}birth_year/month/day 不是有效的公历日期",
                {"path": f"{prefix}birth_day"},
            ) from exc

    place_field = f"{prefix}birth_place"
    lon_field = f"{prefix}birth_longitude"
    lat_field = f"{prefix}birth_latitude"
    tz_field = f"{prefix}birth_timezone"
    place_val = getattr(model, place_field)
    place_text = (place_val or "").strip() if isinstance(place_val, str) else ""
    if place_text and place_text != "未提供":
        has_lon = getattr(model, lon_field) is not None
        has_lat = getattr(model, lat_field) is not None
        has_tz = bool((getattr(model, tz_field) or "").strip())
        if not (has_lon and has_lat and has_tz):
            apply_place_location(
                model,
                place_field=place_field,
                lon_field=lon_field,
                lat_field=lat_field,
                tz_field=tz_field,
            )
    lon = getattr(model, lon_field)
    lat = getattr(model, lat_field)
    if (lon is None) != (lat is None):
        missing_axis = lat_field if lon is not None else lon_field
        raise PydanticCustomError(
            "incomplete_birth_location",
            f"提供了单轴坐标时必须成对提供经纬度，缺少 {missing_axis}",
            {"path": missing_axis},
        )
    if (
        place_text
        and place_text != "未提供"
        and lon is None
        and not (getattr(model, tz_field) or "").strip()
    ):
        resolve_place_location(place_text, place_field=place_field)

    unknown_flag = getattr(model, f"{prefix}birth_time_unknown")
    win_val = getattr(model, f"{prefix}birth_time_window")
    hour_val = getattr(model, f"{prefix}birth_hour")
    minute_set = f"{prefix}birth_minute" in fields_set
    second_val = getattr(model, f"{prefix}birth_second")
    if unknown_flag:
        if hour_val is not None or minute_set or second_val is not None:
            raise PydanticCustomError(
                "conflicting_unknown_birth_time",
                f"{prefix}birth_time_unknown=True 时不能同时提供 {prefix}birth_hour / birth_minute / birth_second",
                {"path": f"{prefix}birth_hour"},
            )
        if win_val is not None:
            raise PydanticCustomError(
                "conflicting_unknown_birth_time",
                f"{prefix}birth_time_unknown=True 与 {prefix}birth_time_window 互斥",
                {"path": f"{prefix}birth_time_window"},
            )
    elif win_val is not None:
        if hour_val is not None or minute_set or second_val is not None:
            raise PydanticCustomError(
                "conflicting_birth_time_window",
                f"{prefix}birth_time_window 不能与精确出生时刻同时提供",
                {"path": f"{prefix}birth_time_window"},
            )
    elif has_date and require_hour_when_dated:
        if hour_val is None:
            raise PydanticCustomError(
                "missing_birth_hour",
                f"缺少 {prefix}birth_hour；如未知请显式设置 {prefix}birth_time_unknown=True 或提供 {prefix}birth_time_window",
                {"path": f"{prefix}birth_hour"},
            )
        if second_val is not None and not minute_set:
            raise PydanticCustomError(
                "birth_second_requires_minute",
                f"{prefix}birth_second 需要显式提供 {prefix}birth_minute",
                {"path": f"{prefix}birth_minute"},
            )
    return has_date


class CrossTraditionProfileRequest(
    BirthTimeWindowMixin, BirthDateShorthandMixin, FateBridgeBaseRequest
):
    """Request contract for unified cross-tradition subject profile index (birth + psychometrics + observations)."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "provide birth_year/month/day (or birth_date) and/or non-empty psychometrics",
        "when birth date is supplied, provide birth_hour, birth_time_window, or birth_time_unknown=true",
    )

    name: str | None = Field(default=None, description="姓名（可选）")
    gender: Gender = Field(
        default="unknown",
        description="性别：male / female / unknown（未知时紫微等依赖顺逆排法的流派会标注为不可用）",
    )
    birth_year: int | None = Field(
        default=None,
        ge=MIN_PERSON_BIRTH_YEAR,
        le=MAX_PERSON_BIRTH_YEAR,
        description="公历出生年（1900–2100）",
    )
    birth_month: int | None = Field(
        default=None, ge=1, le=12, description="公历出生月（1-12）"
    )
    birth_day: int | None = Field(
        default=None, ge=1, le=31, description="公历出生日（1-31）"
    )
    birth_hour: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="出生小时（0-23）；仅在 birth_time_unknown=True 或提供 birth_time_window 时省略",
    )
    birth_minute: int = Field(default=0, ge=0, le=59, description="出生分钟（0-59）")
    birth_second: int | None = Field(
        default=None,
        ge=0,
        le=59,
        strict=True,
        description="已知出生秒数（0-59）；提供时须同时显式提供 birth_minute",
    )
    birth_time: str | None = Field(
        default=None,
        description="出生时刻简写 HH:MM 或 HH:MM:SS（可选）",
    )
    birth_time_unknown: bool = Field(
        default=False,
        description="明确声明出生时辰未知",
    )
    birth_place: str | None = Field(default=None, description="出生地名称（可选）")
    birth_timezone: str | None = Field(
        default=None, description="出生 IANA 时区或 UTC 偏移"
    )
    birth_utc_offset: str | None = Field(
        default=None,
        strict=True,
        description="已确认的出生民用 UTC 偏移（±HH:MM 或 ±HH:MM:SS）",
    )
    birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="出生地经度（可选）"
    )
    birth_latitude: float | None = Field(
        default=None, ge=-90, le=90, description="出生地纬度（可选）"
    )
    use_true_solar_time: bool = Field(
        default=True,
        description="是否在东方命理中启用真太阳时修正（默认开启）",
    )
    high_latitude_fallback: Literal["error", "porphyry", "whole_sign"] = Field(
        default="error",
        description="西占高纬度象限宫制失败时的回退策略：error（默认，将西占隔离为不可用） / porphyry / whole_sign",
    )
    psychometrics: dict[PsychometricScale, PsychometricResponseInput] | None = Field(
        default=None,
        description="可选心理测量作答映射（ipip_big_five / jungian_type / romantic_competence / enneagram）",
    )
    life_events: list[RectificationEvent] = Field(
        default_factory=list,
        max_length=10,
        description="可选历史观测事件列表（YYYY-MM-DD + label）",
    )
    traditions: list[ProfileTradition] | None = Field(
        default=None,
        min_length=1,
        description="指定纳入画像的体系列表：bazi / ziwei / western / vedic / human_design / psychometrics",
    )

    @model_validator(mode="before")
    @classmethod
    def _expand_birth_time(cls, data: object) -> object:
        return _expand_prefixed_birth_time(data, prefix="", allow_second_field=True)

    @field_validator("traditions")
    @classmethod
    def _dedupe_traditions(
        cls, value: list[ProfileTradition] | None
    ) -> list[ProfileTradition] | None:
        return dedupe_preserving_order(value)

    @model_validator(mode="after")
    def _validate_profile_inputs(self) -> CrossTraditionProfileRequest:
        has_date = _validate_birth_party(
            self, prefix="", fields_set=self.model_fields_set
        )
        _validate_psychometrics_bundle(self.psychometrics, path_prefix="psychometrics")
        has_psych = bool(self.psychometrics)
        if not has_date and not has_psych:
            raise PydanticCustomError(
                "missing_profile_inputs",
                "至少需要提供出生日期（birth_year/month/day 或 birth_date）或 psychometrics 心理测量作答",
                {"path": "birth_year"},
            )
        return self

    def service_inputs(self) -> dict[str, object]:
        data = self.model_dump(
            exclude={
                "birth_date",
                "birth_time",
                "birth_calendar",
                "birth_is_leap_month",
            }
        )
        if self.psychometrics is not None:
            data["psychometrics"] = {
                scale: entry.to_answer_map()
                for scale, entry in self.psychometrics.items()
            }
        data["true_solar_explicit"] = "use_true_solar_time" in self.model_fields_set
        return data


class CrossTraditionCompatibilityRequest(
    PersonPairBirthTimeWindowMixin,
    PersonPairBirthDateShorthandMixin,
    FateBridgeBaseRequest,
):
    """Request contract for cross-tradition two-person relationship index (astro/bazi/ziwei/vedic/sukuyo + psychometrics)."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "provide both person1/person2 birth dates and/or person1_psychometrics + person2_psychometrics",
        "when birth date is supplied for a person, provide birth_hour, birth_time_window, or birth_time_unknown=true",
    )

    relationship_type: Literal[
        "general", "marriage", "friendship", "business", "family"
    ] = Field(default="general", description="关系类型语境")
    person1_name: str | None = Field(default=None, description="第一人姓名（可选）")
    person1_gender: Gender = Field(default="unknown", description="第一人性别")
    person1_birth_year: int | None = Field(
        default=None,
        ge=MIN_PERSON_BIRTH_YEAR,
        le=MAX_PERSON_BIRTH_YEAR,
        description="第一人公历出生年",
    )
    person1_birth_month: int | None = Field(
        default=None, ge=1, le=12, description="第一人公历出生月"
    )
    person1_birth_day: int | None = Field(
        default=None, ge=1, le=31, description="第一人公历出生日"
    )
    person1_birth_hour: int | None = Field(
        default=None, ge=0, le=23, description="第一人出生小时（0-23）"
    )
    person1_birth_minute: int = Field(
        default=0, ge=0, le=59, description="第一人出生分钟（0-59）"
    )
    person1_birth_second: int | None = Field(
        default=None, ge=0, le=59, strict=True, description="第一人出生秒数（0-59）"
    )
    person1_birth_time: str | None = Field(
        default=None, description="第一人出生时刻简写 HH:MM 或 HH:MM:SS"
    )
    person1_birth_time_unknown: bool = Field(
        default=False, description="第一人出生时辰未知"
    )
    person1_birth_place: str | None = Field(default=None, description="第一人出生地")
    person1_birth_timezone: str | None = Field(
        default=None, description="第一人出生时区"
    )
    person1_birth_utc_offset: str | None = Field(
        default=None, strict=True, description="第一人出生 UTC 偏移"
    )
    person1_birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="第一人出生地经度"
    )
    person1_birth_latitude: float | None = Field(
        default=None, ge=-90, le=90, description="第一人出生地纬度"
    )
    person1_use_true_solar_time: bool = Field(
        default=True, description="第一人是否启用真太阳时"
    )
    person1_psychometrics: dict[PsychometricScale, PsychometricResponseInput] | None = (
        Field(default=None, description="第一人心理测量作答映射")
    )

    person2_name: str | None = Field(default=None, description="第二人姓名（可选）")
    person2_gender: Gender = Field(default="unknown", description="第二人性别")
    person2_birth_year: int | None = Field(
        default=None,
        ge=MIN_PERSON_BIRTH_YEAR,
        le=MAX_PERSON_BIRTH_YEAR,
        description="第二人公历出生年",
    )
    person2_birth_month: int | None = Field(
        default=None, ge=1, le=12, description="第二人公历出生月"
    )
    person2_birth_day: int | None = Field(
        default=None, ge=1, le=31, description="第二人公历出生日"
    )
    person2_birth_hour: int | None = Field(
        default=None, ge=0, le=23, description="第二人出生小时（0-23）"
    )
    person2_birth_minute: int = Field(
        default=0, ge=0, le=59, description="第二人出生分钟（0-59）"
    )
    person2_birth_second: int | None = Field(
        default=None, ge=0, le=59, strict=True, description="第二人出生秒数（0-59）"
    )
    person2_birth_time: str | None = Field(
        default=None, description="第二人出生时刻简写 HH:MM 或 HH:MM:SS"
    )
    person2_birth_time_unknown: bool = Field(
        default=False, description="第二人出生时辰未知"
    )
    person2_birth_place: str | None = Field(default=None, description="第二人出生地")
    person2_birth_timezone: str | None = Field(
        default=None, description="第二人出生时区"
    )
    person2_birth_utc_offset: str | None = Field(
        default=None, strict=True, description="第二人出生 UTC 偏移"
    )
    person2_birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="第二人出生地经度"
    )
    person2_birth_latitude: float | None = Field(
        default=None, ge=-90, le=90, description="第二人出生地纬度"
    )
    person2_use_true_solar_time: bool = Field(
        default=True, description="第二人是否启用真太阳时"
    )
    person2_psychometrics: dict[PsychometricScale, PsychometricResponseInput] | None = (
        Field(default=None, description="第二人心理测量作答映射")
    )

    traditions: list[CompatibilityTradition] | None = Field(
        default=None,
        min_length=1,
        description="指定纳入合盘索引的体系列表：bazi / ziwei / western / vedic / sukuyo / psychometrics",
    )
    high_latitude_fallback: Literal["error", "porphyry", "whole_sign"] = Field(
        default="error",
        description="西占高纬度象限宫制失败时的回退策略：error（默认，将西占隔离为不可用） / porphyry / whole_sign",
    )

    @model_validator(mode="before")
    @classmethod
    def _expand_pair_birth_times(cls, data: object) -> object:
        cur = _expand_prefixed_birth_time(
            data, prefix="person1_", allow_second_field=True
        )
        return _expand_prefixed_birth_time(
            cur, prefix="person2_", allow_second_field=True
        )

    @field_validator("traditions")
    @classmethod
    def _dedupe_traditions(
        cls, value: list[CompatibilityTradition] | None
    ) -> list[CompatibilityTradition] | None:
        return dedupe_preserving_order(value)

    @model_validator(mode="after")
    def _validate_compatibility_inputs(self) -> CrossTraditionCompatibilityRequest:
        has_p1_date = _validate_birth_party(
            self, prefix="person1_", fields_set=self.model_fields_set
        )
        has_p2_date = _validate_birth_party(
            self, prefix="person2_", fields_set=self.model_fields_set
        )
        _validate_psychometrics_bundle(
            self.person1_psychometrics, path_prefix="person1_psychometrics"
        )
        _validate_psychometrics_bundle(
            self.person2_psychometrics, path_prefix="person2_psychometrics"
        )
        if has_p1_date != has_p2_date:
            missing_prefix = "person2_" if has_p1_date else "person1_"
            raise PydanticCustomError(
                "incomplete_pair_birth_date",
                f"提供双人生辰合盘时必须同时提供 {missing_prefix}birth_year / birth_month / birth_day",
                {"path": f"{missing_prefix}birth_year"},
            )
        has_psych = bool(self.person1_psychometrics or self.person2_psychometrics)
        if not (has_p1_date and has_p2_date) and not has_psych:
            raise PydanticCustomError(
                "missing_compatibility_inputs",
                "至少需要提供双方出生日期或心理测量作答数据",
                {"path": "person1_birth_year"},
            )
        return self

    def service_inputs(self) -> dict[str, object]:
        data = self.model_dump(
            exclude={
                "person1_birth_date",
                "person1_birth_time",
                "person1_birth_calendar",
                "person1_birth_is_leap_month",
                "person2_birth_date",
                "person2_birth_time",
                "person2_birth_calendar",
                "person2_birth_is_leap_month",
            }
        )
        if self.person1_psychometrics is not None:
            data["person1_psychometrics"] = {
                scale: entry.to_answer_map()
                for scale, entry in self.person1_psychometrics.items()
            }
        if self.person2_psychometrics is not None:
            data["person2_psychometrics"] = {
                scale: entry.to_answer_map()
                for scale, entry in self.person2_psychometrics.items()
            }
        data["person1_true_solar_explicit"] = (
            "person1_use_true_solar_time" in self.model_fields_set
        )
        data["person2_true_solar_explicit"] = (
            "person2_use_true_solar_time" in self.model_fields_set
        )
        return data
