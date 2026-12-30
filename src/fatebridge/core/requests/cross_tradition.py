"""Request contracts for cross-tradition subject profile and compatibility bridges."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Annotated, ClassVar, Literal, NoReturn

from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.psychometrics.compare import SCALE_TOTAL_ITEMS, PsychometricScale
from fatebridge.core.requests.base import FateBridgeBaseRequest, apply_place_location
from fatebridge.core.requests.birth import (
    BirthDateShorthandMixin,
    BirthTimeWindowMixin,
    PersonPairBirthDateShorthandMixin,
    PersonPairBirthTimeWindowMixin,
    _expand_prefixed_birth_time,
)
from fatebridge.core.requests.mixins import (
    DESC_BIRTH_DAY,
    DESC_BIRTH_HOUR,
    DESC_BIRTH_LAT,
    DESC_BIRTH_LON,
    DESC_BIRTH_MINUTE,
    DESC_BIRTH_MONTH,
    DESC_BIRTH_SECOND,
    DESC_BIRTH_TIMEZONE,
    DESC_BIRTH_UTC_OFFSET,
    HighLatFallbackMixin,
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

_OptYear = Annotated[
    int | None, Field(ge=MIN_PERSON_BIRTH_YEAR, le=MAX_PERSON_BIRTH_YEAR)
]
_OptMonth = Annotated[int | None, Field(ge=1, le=12)]
_OptDay = Annotated[int | None, Field(ge=1, le=31)]
_OptHour = Annotated[int | None, Field(ge=0, le=23)]
_Min = Annotated[int, Field(ge=0, le=59)]
_OptSec = Annotated[int | None, Field(ge=0, le=59, strict=True)]
_OptStrictStr = Annotated[str | None, Field(strict=True)]
_OptLon = Annotated[float | None, Field(ge=-180, le=180)]
_OptLat = Annotated[float | None, Field(ge=-90, le=90)]
_RelType = Literal["general", "marriage", "friendship", "business", "family"]


def _fail(code: str, msg: str, path: str, **extra: str | int | list[str]) -> NoReturn:
    ctx: dict[str, str | int | list[str]] = {"path": path}
    ctx.update(extra)
    raise PydanticCustomError(code, msg, ctx)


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
            _fail(
                "conflicting_inputs",
                "responses 与 ratings 不能同时提供，请二选一",
                "ratings",
            )
        if self.responses is None and self.ratings is None:
            _fail("missing_responses", "必须提供 responses 或 ratings", "responses")
        if not self.to_answer_map():
            p = "responses" if self.responses is not None else "ratings"
            _fail("empty_responses", "至少需要提供 1 道有效（1-5 整数）作答", p)
        return self


_PsychBundle = dict[PsychometricScale, PsychometricResponseInput] | None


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
                    _fail(
                        "invalid_item_id",
                        f"{path_prefix}.{scale} 题号 {raw_key!r} 超出量表范围（1..{max_items}）",
                        f"{path_prefix}.{scale}.responses",
                        max_items=max_items,
                    )
        if entry.ratings is not None and len(entry.ratings) > max_items:
            _fail(
                "invalid_item_id",
                f"{path_prefix}.{scale} ratings 长度 {len(entry.ratings)} 超出量表总题数 {max_items}",
                f"{path_prefix}.{scale}.ratings",
                max_items=max_items,
            )


def _validate_clock_unknown_and_second(
    model: FateBridgeBaseRequest,
    *,
    prefix: str,
    fields_set: set[str],
    require_hour: bool,
    check_window: bool,
    strict_second_msg: bool = False,
) -> None:
    unknown = bool(getattr(model, f"{prefix}birth_time_unknown", False))
    win = getattr(model, f"{prefix}birth_time_window", None)
    hour = getattr(model, f"{prefix}birth_hour")
    minute_set = f"{prefix}birth_minute" in fields_set
    second = getattr(model, f"{prefix}birth_second")
    if unknown:
        if hour is not None or minute_set or second is not None:
            _fail(
                "conflicting_unknown_birth_time",
                f"{prefix}birth_time_unknown=True 时不能同时提供 {prefix}birth_hour / {prefix}birth_minute / {prefix}birth_second",
                f"{prefix}birth_hour",
            )
        if check_window and win is not None:
            _fail(
                "conflicting_unknown_birth_time",
                f"{prefix}birth_time_unknown=True 与 {prefix}birth_time_window 互斥",
                f"{prefix}birth_time_window",
            )
        return
    if check_window and win is not None:
        if hour is not None or minute_set or second is not None:
            _fail(
                "conflicting_birth_time_window",
                f"{prefix}birth_time_window 不能与精确出生时刻同时提供",
                f"{prefix}birth_time_window",
            )
        return
    if not require_hour:
        return
    if hour is None and (check_window or win is None):
        hint = " 或提供 " + prefix + "birth_time_window" if check_window else ""
        _fail(
            "missing_birth_hour",
            f"缺少 {prefix}birth_hour；如未知请显式设置 {prefix}birth_time_unknown=True{hint}",
            f"{prefix}birth_hour",
        )
    if second is not None and not minute_set:
        if strict_second_msg:
            _fail(
                "birth_second_requires_minute",
                f"{prefix}birth_second需要显式提供{prefix}birth_minute；不能替未知分钟填0",
                f"{prefix}birth_minute",
                required_with=f"{prefix}birth_second",
            )
        _fail(
            "birth_second_requires_minute",
            f"{prefix}birth_second 需要显式提供 {prefix}birth_minute",
            f"{prefix}birth_minute",
        )


def _validate_birth_party(
    model: FateBridgeBaseRequest,
    *,
    prefix: str,
    fields_set: set[str],
    require_hour_when_dated: bool = True,
) -> bool:
    """Validate an optional birth-clock block and resolve place coordinates/timezone."""
    y, m, d = (
        getattr(model, f"{prefix}birth_year"),
        getattr(model, f"{prefix}birth_month"),
        getattr(model, f"{prefix}birth_day"),
    )
    parts = (y is not None, m is not None, d is not None)
    has_date = all(parts)
    if any(parts) and not has_date:
        missing = next(
            f"{prefix}birth_{n}"
            for n, ok in zip(("year", "month", "day"), parts)
            if not ok
        )
        _fail(
            "incomplete_birth_date",
            f"提供出生日期分量时必须完整提供 {prefix}birth_year / birth_month / birth_day",
            missing,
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

    place_f, lon_f, lat_f, tz_f = (
        f"{prefix}birth_place",
        f"{prefix}birth_longitude",
        f"{prefix}birth_latitude",
        f"{prefix}birth_timezone",
    )
    place_val = getattr(model, place_f)
    place_text = (place_val or "").strip() if isinstance(place_val, str) else ""
    if place_text and place_text != "未提供":
        if not (
            getattr(model, lon_f) is not None
            and getattr(model, lat_f) is not None
            and bool((getattr(model, tz_f) or "").strip())
        ):
            apply_place_location(
                model,
                place_field=place_f,
                lon_field=lon_f,
                lat_field=lat_f,
                tz_field=tz_f,
            )
    lon, lat = getattr(model, lon_f), getattr(model, lat_f)
    if (lon is None) != (lat is None):
        axis = lat_f if lon is not None else lon_f
        _fail(
            "incomplete_birth_location",
            f"提供了单轴坐标时必须成对提供经纬度，缺少 {axis}",
            axis,
        )
    if (
        place_text
        and place_text != "未提供"
        and lon is None
        and not (getattr(model, tz_f) or "").strip()
    ):
        resolve_place_location(place_text, place_field=place_f)

    _validate_clock_unknown_and_second(
        model,
        prefix=prefix,
        fields_set=fields_set,
        require_hour=has_date and require_hour_when_dated,
        check_window=True,
    )
    return has_date


def _dump_with_psychometrics(
    model: BaseModel, prefixes: tuple[str, ...]
) -> dict[str, object]:
    excludes = {
        f"{p}{n}"
        for p in prefixes
        for n in ("birth_date", "birth_time", "birth_calendar", "birth_is_leap_month")
    }
    data: dict[str, object] = model.model_dump(exclude=excludes)
    for p in prefixes:
        key = f"{p}psychometrics"
        bundle = getattr(model, key)
        if bundle is not None:
            data[key] = {
                scale: entry.to_answer_map() for scale, entry in bundle.items()
            }
        data[f"{p}true_solar_explicit"] = (
            f"{p}use_true_solar_time" in model.model_fields_set
        )
    return data


class _SingleClockLocMixin(HighLatFallbackMixin, BaseModel):
    """Shared single-person clock, location, gender, solar, and high-lat fields."""

    name: str | None = Field(default=None, description="姓名（可选）")
    gender: Gender = Field(
        default="unknown", description="性别：male / female / unknown"
    )
    birth_hour: _OptHour = Field(default=None, description=DESC_BIRTH_HOUR)
    birth_minute: _Min = Field(default=0, description=DESC_BIRTH_MINUTE)
    birth_second: _OptSec = Field(default=None, description=DESC_BIRTH_SECOND)
    birth_time_unknown: bool = Field(default=False, description="明确声明出生时辰未知")
    birth_place: str | None = Field(default=None, description="出生地名称（可选）")
    birth_timezone: str | None = Field(default=None, description=DESC_BIRTH_TIMEZONE)
    birth_utc_offset: _OptStrictStr = Field(
        default=None, description=DESC_BIRTH_UTC_OFFSET
    )
    birth_longitude: _OptLon = Field(default=None, description=DESC_BIRTH_LON)
    birth_latitude: _OptLat = Field(default=None, description=DESC_BIRTH_LAT)
    use_true_solar_time: bool = Field(default=True, description="是否启用真太阳时修正")
    life_events: list[RectificationEvent] = Field(
        default_factory=list, max_length=10, description="可选历史观测事件列表"
    )


class CrossTraditionProfileRequest(
    _SingleClockLocMixin,
    BirthTimeWindowMixin,
    BirthDateShorthandMixin,
    FateBridgeBaseRequest,
):
    """Request contract for unified cross-tradition subject profile index (birth + psychometrics + observations)."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "provide birth_year/month/day (or birth_date) and/or non-empty psychometrics",
        "when birth date is supplied, provide birth_hour, birth_time_window, or birth_time_unknown=true",
    )

    birth_year: _OptYear = Field(default=None, description="公历出生年（1900–2100）")
    birth_month: _OptMonth = Field(default=None, description=DESC_BIRTH_MONTH)
    birth_day: _OptDay = Field(default=None, description=DESC_BIRTH_DAY)
    birth_time: str | None = Field(default=None, description="出生时刻简写 HH:MM[:SS]")
    psychometrics: _PsychBundle = Field(
        default=None, description="可选心理测量作答映射"
    )
    traditions: list[ProfileTradition] | None = Field(
        default=None,
        min_length=1,
        description="体系列表：bazi / ziwei / western / vedic / human_design / psychometrics",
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
        if not has_date and not bool(self.psychometrics):
            _fail(
                "missing_profile_inputs",
                "至少需要提供出生日期（birth_year/month/day 或 birth_date）或 psychometrics 心理测量作答",
                "birth_year",
            )
        return self

    def service_inputs(self) -> dict[str, object]:
        return _dump_with_psychometrics(self, ("",))


class CrossTraditionCompatibilityRequest(
    HighLatFallbackMixin,
    PersonPairBirthTimeWindowMixin,
    PersonPairBirthDateShorthandMixin,
    FateBridgeBaseRequest,
):
    """Request contract for cross-tradition two-person relationship index (astro/bazi/ziwei/vedic/sukuyo + psychometrics)."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "provide both person1/person2 birth dates and/or person1_psychometrics + person2_psychometrics",
        "when birth date is supplied for a person, provide birth_hour, birth_time_window, or birth_time_unknown=true",
    )

    relationship_type: _RelType = Field(default="general", description="关系类型语境")
    person1_name: str | None = Field(default=None, description="P1 姓名")
    person1_gender: Gender = Field(default="unknown", description="P1 性别")
    person1_birth_year: _OptYear = Field(default=None, description="P1 出生年")
    person1_birth_month: _OptMonth = Field(default=None, description="P1 出生月")
    person1_birth_day: _OptDay = Field(default=None, description="P1 出生日")
    person1_birth_hour: _OptHour = Field(default=None, description="P1 出生时")
    person1_birth_minute: _Min = Field(default=0, description="P1 出生分")
    person1_birth_second: _OptSec = Field(default=None, description="P1 出生秒")
    person1_birth_time: str | None = Field(default=None, description="P1 时刻简写")
    person1_birth_time_unknown: bool = Field(default=False, description="P1 时辰未知")
    person1_birth_place: str | None = Field(default=None, description="P1 出生地")
    person1_birth_timezone: str | None = Field(default=None, description="P1 时区")
    person1_birth_utc_offset: _OptStrictStr = Field(
        default=None, description="P1 UTC 偏移"
    )
    person1_birth_longitude: _OptLon = Field(default=None, description="P1 经度")
    person1_birth_latitude: _OptLat = Field(default=None, description="P1 纬度")
    person1_use_true_solar_time: bool = Field(default=True, description="P1 真太阳时")
    person1_psychometrics: _PsychBundle = Field(default=None, description="P1 心理测量")
    person2_name: str | None = Field(default=None, description="P2 姓名")
    person2_gender: Gender = Field(default="unknown", description="P2 性别")
    person2_birth_year: _OptYear = Field(default=None, description="P2 出生年")
    person2_birth_month: _OptMonth = Field(default=None, description="P2 出生月")
    person2_birth_day: _OptDay = Field(default=None, description="P2 出生日")
    person2_birth_hour: _OptHour = Field(default=None, description="P2 出生时")
    person2_birth_minute: _Min = Field(default=0, description="P2 出生分")
    person2_birth_second: _OptSec = Field(default=None, description="P2 出生秒")
    person2_birth_time: str | None = Field(default=None, description="P2 时刻简写")
    person2_birth_time_unknown: bool = Field(default=False, description="P2 时辰未知")
    person2_birth_place: str | None = Field(default=None, description="P2 出生地")
    person2_birth_timezone: str | None = Field(default=None, description="P2 时区")
    person2_birth_utc_offset: _OptStrictStr = Field(
        default=None, description="P2 UTC 偏移"
    )
    person2_birth_longitude: _OptLon = Field(default=None, description="P2 经度")
    person2_birth_latitude: _OptLat = Field(default=None, description="P2 纬度")
    person2_use_true_solar_time: bool = Field(default=True, description="P2 真太阳时")
    person2_psychometrics: _PsychBundle = Field(default=None, description="P2 心理测量")
    traditions: list[CompatibilityTradition] | None = Field(
        default=None,
        min_length=1,
        description="体系列表：bazi / ziwei / western / vedic / sukuyo / psychometrics",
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
        has_p1 = _validate_birth_party(
            self, prefix="person1_", fields_set=self.model_fields_set
        )
        has_p2 = _validate_birth_party(
            self, prefix="person2_", fields_set=self.model_fields_set
        )
        _validate_psychometrics_bundle(
            self.person1_psychometrics, path_prefix="person1_psychometrics"
        )
        _validate_psychometrics_bundle(
            self.person2_psychometrics, path_prefix="person2_psychometrics"
        )
        if has_p1 != has_p2:
            missing = "person2_" if has_p1 else "person1_"
            _fail(
                "incomplete_pair_birth_date",
                f"提供双人生辰合盘时必须同时提供 {missing}birth_year / birth_month / birth_day",
                f"{missing}birth_year",
            )
        if not (has_p1 and has_p2) and not (
            self.person1_psychometrics or self.person2_psychometrics
        ):
            _fail(
                "missing_compatibility_inputs",
                "至少需要提供双方出生日期或心理测量作答数据",
                "person1_birth_year",
            )
        return self

    def service_inputs(self) -> dict[str, object]:
        return _dump_with_psychometrics(self, ("person1_", "person2_"))
