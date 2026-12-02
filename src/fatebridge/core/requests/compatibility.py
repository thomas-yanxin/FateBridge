"""Request contracts for compatibility."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.bazi.policies import ZiHourPolicy
from fatebridge.core.requests.base import FateBridgeBaseRequest
from fatebridge.core.sukuyo.sanjiu import DistanceRule
from fatebridge.core.sukuyo.sukuyo_calendar_basis import SukuyoCalendarBasis
from fatebridge.utils.birth_input import (
    MAX_PERSON_BIRTH_YEAR,
    MIN_PERSON_BIRTH_YEAR,
    Gender,
)
from fatebridge.utils.places import resolve_place_location


class TwoPersonCompatibilityRequest(FateBridgeBaseRequest):
    """Request model for two-person compatibility analysis."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "person1_birth_second requires explicit person1_birth_minute; person2_birth_second requires explicit person2_birth_minute",
        "person1_birth_time_unknown=true requires omitting person1_birth_hour, person1_birth_minute, and person1_birth_second; otherwise person1_birth_hour is required",
        "person2_birth_time_unknown=true requires omitting person2_birth_hour, person2_birth_minute, and person2_birth_second; otherwise person2_birth_hour is required",
    )

    person1_name: str | None = Field(default=None, description="First person name")
    person1_birth_year: int = Field(
        ge=MIN_PERSON_BIRTH_YEAR,
        le=MAX_PERSON_BIRTH_YEAR,
        description="First person birth year, e.g., 1990",
    )
    person1_birth_month: int = Field(
        ge=1, le=12, description="First person birth month"
    )
    person1_birth_day: int = Field(ge=1, le=31, description="First person birth day")
    person1_birth_hour: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="First person birth hour (0-23); omit only when person1_birth_time_unknown=True",
    )
    person1_birth_time_unknown: bool = Field(
        default=False,
        description="明确声明第一人出生时辰未知；仅在为 true 时允许省略 person1_birth_hour，按三柱口径合盘并标注边界提示",
    )
    person1_gender: Gender = Field(
        default="unknown",
        description=(
            "第一人性别（影响大运顺逆与部分六亲判断）。"
            "规范值：male / female / unknown；省略默认 unknown。"
        ),
    )
    person1_birth_place: str | None = Field(
        default=None, description="First person birth place"
    )
    person1_birth_minute: int = Field(
        default=0, ge=0, le=59, description="First person birth minute"
    )
    person1_birth_timezone: str | None = Field(
        default=None, description="First person birth timezone"
    )
    person1_birth_utc_offset: str | None = Field(
        default=None,
        strict=True,
        description="第一人已确认的出生 UTC 偏移，用于消歧重复钟时",
    )
    person1_birth_second: int | None = Field(
        default=None,
        ge=0,
        le=59,
        strict=True,
        description="第一人已知出生秒数，须同时提供出生分钟",
    )
    person1_birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="First person birth longitude"
    )
    person1_use_true_solar_time: bool = Field(
        default=True,
        description="Enable true solar time for first person (八字 default on)",
    )
    person1_zi_hour_policy: ZiHourPolicy = Field(
        default="day_rollover_at_23",
        description="第一人早晚子时（23:00–23:59）流派：day_rollover_at_23 | night_zi_same_day_next_hour_stem | night_zi_same_day_same_hour_stem",
    )
    person2_name: str | None = Field(default=None, description="Second person name")
    person2_birth_year: int = Field(
        ge=MIN_PERSON_BIRTH_YEAR,
        le=MAX_PERSON_BIRTH_YEAR,
        description="Second person birth year, e.g., 1992",
    )
    person2_birth_month: int = Field(
        ge=1, le=12, description="Second person birth month"
    )
    person2_birth_day: int = Field(ge=1, le=31, description="Second person birth day")
    person2_birth_hour: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="Second person birth hour (0-23); omit only when person2_birth_time_unknown=True",
    )
    person2_birth_time_unknown: bool = Field(
        default=False,
        description="明确声明第二人出生时辰未知；仅在为 true 时允许省略 person2_birth_hour，按三柱口径合盘并标注边界提示",
    )
    person2_gender: Gender = Field(
        default="unknown",
        description=(
            "第二人性别（影响大运顺逆与部分六亲判断）。"
            "规范值：male / female / unknown；省略默认 unknown。"
        ),
    )
    person2_birth_place: str | None = Field(
        default=None, description="Second person birth place"
    )
    person2_birth_minute: int = Field(
        default=0, ge=0, le=59, description="Second person birth minute"
    )
    person2_birth_timezone: str | None = Field(
        default=None, description="Second person birth timezone"
    )
    person2_birth_utc_offset: str | None = Field(
        default=None,
        strict=True,
        description="第二人已确认的出生 UTC 偏移，用于消歧重复钟时",
    )
    person2_birth_second: int | None = Field(
        default=None,
        ge=0,
        le=59,
        strict=True,
        description="第二人已知出生秒数，须同时提供出生分钟",
    )
    person2_birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="Second person birth longitude"
    )
    person2_use_true_solar_time: bool = Field(
        default=True,
        description="Enable true solar time for second person (八字 default on)",
    )
    person2_zi_hour_policy: ZiHourPolicy = Field(
        default="day_rollover_at_23",
        description="第二人早晚子时（23:00–23:59）流派：day_rollover_at_23 | night_zi_same_day_next_hour_stem | night_zi_same_day_same_hour_stem",
    )
    relationship_type: Literal[
        "general", "marriage", "friendship", "business", "family"
    ] = Field(
        default="general",
        description=(
            "关系类型：general / marriage / friendship / business / family。"
            "用户未说明关系时保留 general；不能因两人性别或‘我们两个人’推断为婚姻。"
        ),
    )

    @model_validator(mode="after")
    def validate_places_and_seconds(self) -> "TwoPersonCompatibilityRequest":
        for prefix in ("person1_", "person2_"):
            place_text = (getattr(self, f"{prefix}birth_place") or "").strip()
            has_explicit_tz = (
                f"{prefix}birth_timezone" in self.model_fields_set
                and isinstance(getattr(self, f"{prefix}birth_timezone"), str)
                and bool(str(getattr(self, f"{prefix}birth_timezone")).strip())
            )
            if (
                place_text
                and place_text != "未提供"
                and getattr(self, f"{prefix}birth_longitude") is None
                and not has_explicit_tz
            ):
                resolve_place_location(place_text, place_field=f"{prefix}birth_place")
            unknown = bool(getattr(self, f"{prefix}birth_time_unknown"))
            hour = getattr(self, f"{prefix}birth_hour")
            minute_set = f"{prefix}birth_minute" in self.model_fields_set
            second = getattr(self, f"{prefix}birth_second")
            if unknown:
                if hour is not None or minute_set or second is not None:
                    raise PydanticCustomError(
                        "conflicting_unknown_birth_time",
                        f"{prefix}birth_time_unknown=True 时不能同时提供 {prefix}birth_hour / {prefix}birth_minute / {prefix}birth_second",
                        {"path": f"{prefix}birth_hour"},
                    )
            else:
                if hour is None:
                    raise PydanticCustomError(
                        "missing_birth_hour",
                        f"缺少 {prefix}birth_hour；如确实未知请显式设置 {prefix}birth_time_unknown=True",
                        {"path": f"{prefix}birth_hour"},
                    )
                if second is not None and not minute_set:
                    raise PydanticCustomError(
                        "birth_second_requires_minute",
                        f"{prefix}birth_second需要显式提供{prefix}birth_minute；不能替未知分钟填0",
                        {
                            "path": f"{prefix}birth_minute",
                            "required_with": f"{prefix}birth_second",
                        },
                    )
        return self


class SukuyoCompatibilityRequest(FateBridgeBaseRequest):
    """T1299望日定宿及三九法；宿主历法另选，经纬度不定宿。"""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "person1_calendar_day_part and person2_calendar_day_part require calendar_profile='hinoo_t1299_host27'",
    )

    calendar_basis: SukuyoCalendarBasis = Field(
        default="chinese_hko_utc08",
        description="双方共用一套宿主历法，独立于各自出生时区与配宿档案；默认现代中国农历UTC+08。japanese_hutime_1002_1_utc09为1872-02-09至2031-01-22的HuTime冻结逐日参考、固定UTC+09，2015起属出版方参考推算，非历史地方时或逐年神宫刊本验收；范围外不回退中国历。japanese_naoj_historical_utc09为公元0001-01-01至1872-12-31的NAOJ历史月朔参考、固定UTC+09；早期纪年属重建，改历末月仅两天，保留跨出版方异日，非历史地方时或全部颁历验收。",
    )

    person1_textual_pada: int | None = Field(
        default=None,
        ge=1,
        le=4,
        strict=True,
        description="第一人仅按历日宿名查原典分足表的显式足序；不表示已排得出生足位，省略保留四足",
    )
    person2_textual_pada: int | None = Field(
        default=None,
        ge=1,
        le=4,
        strict=True,
        description="第二人仅按历日宿名查原典分足表的显式足序；不表示已排得出生足位，省略保留四足",
    )

    calendar_profile: Literal["t1299_fullmoon27", "hinoo_t1299_host27"] = Field(
        default="t1299_fullmoon27",
        description="默认T1299下卷望日逆顺及生日加十三法；Hinoo研究档案应用T2465闰月和小月分宿规则，宿主历法由calendar_basis另选",
    )
    person1_calendar_day_part: Literal["first_half", "second_half"] | None = Field(
        default=None,
        description="Hinoo档案下第一人的已确定原典日序前/后半；不按民用钟时猜测",
    )
    person2_calendar_day_part: Literal["first_half", "second_half"] | None = Field(
        default=None,
        description="Hinoo档案下第二人的已确定原典日序前/后半；不按民用钟时猜测",
    )

    leap_month_policy: Literal["unresolved", "repeat_month"] = Field(
        default="unresolved",
        description="闰月默认仅返回候选；repeat_month显式约定沿用同名月，不宣称原典唯一算法",
    )
    distance_rule: DistanceRule = Field(
        default="symmetric",
        description="三九法距离口径：symmetric（对称双九）、cyclic（单向循环）或 none",
    )
    person1_name: str | None = Field(
        default=None, description="First person name / label"
    )
    person1_birth_year: int = Field(description="First person birth year, e.g. 1990")
    person1_birth_month: int = Field(
        ge=1, le=12, description="First person birth month (1-12)"
    )
    person1_birth_day: int = Field(
        ge=1, le=31, description="First person birth day (1-31)"
    )
    person1_birth_hour: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="已知出生小时 (0-23)；未知可省略，按当地日期保留所选宿主历法的全部可能日期，不猜生时",
    )
    person1_birth_minute: int = Field(
        default=0,
        ge=0,
        le=59,
        description="第一人出生分钟 (0-59，默认 0)",
    )
    person1_birth_timezone: str | None = Field(
        default=None,
        description="第一人出生时区，省略默认+08:00；按calendar_basis转换，不因日本参考自动改成东京",
    )
    person2_name: str | None = Field(
        default=None, description="Second person name / label"
    )
    person2_birth_year: int = Field(description="Second person birth year, e.g. 1992")
    person2_birth_month: int = Field(
        ge=1, le=12, description="Second person birth month (1-12)"
    )
    person2_birth_day: int = Field(
        ge=1, le=31, description="Second person birth day (1-31)"
    )
    person2_birth_hour: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="已知出生小时 (0-23)；未知可省略，按当地日期保留所选宿主历法的全部可能日期，不猜生时",
    )
    person2_birth_minute: int = Field(
        default=0,
        ge=0,
        le=59,
        description="第二人出生分钟 (0-59，默认 0)",
    )
    person2_birth_timezone: str | None = Field(
        default=None,
        description="第二人出生时区，省略默认+08:00；按calendar_basis转换，不因日本参考自动改成东京",
    )

    @model_validator(mode="after")
    def day_part_requires_hinoo(self) -> "SukuyoCompatibilityRequest":
        if self.calendar_profile != "hinoo_t1299_host27":
            if self.person1_calendar_day_part is not None:
                raise PydanticCustomError(
                    "invalid_calendar_day_part",
                    "原典日序半日只适用于明确选择的Hinoo研究档案",
                    {"path": "person1_calendar_day_part"},
                )
            if self.person2_calendar_day_part is not None:
                raise PydanticCustomError(
                    "invalid_calendar_day_part",
                    "原典日序半日只适用于明确选择的Hinoo研究档案",
                    {"path": "person2_calendar_day_part"},
                )
        return self
