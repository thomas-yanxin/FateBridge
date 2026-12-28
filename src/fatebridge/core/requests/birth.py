"""Request contracts for birth."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import MAXYEAR, MINYEAR
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, Field, GetJsonSchemaHandler, model_validator
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema, PydanticCustomError

from fatebridge.core.bazi.policies import (
    ChangshengSchool,
    DutyProfile,
    ZiHourPolicy,
)
from fatebridge.core.lunar_birth import resolve_lunar_birth_inputs
from fatebridge.core.requests.base import FateBridgeBaseRequest
from fatebridge.utils.birth_input import (
    MAX_PERSON_BIRTH_YEAR,
    MIN_PERSON_BIRTH_YEAR,
    Gender,
    expand_prefixed_birth_time,
)
from fatebridge.utils.birth_time_window import validate_birth_time_window
from fatebridge.utils.civil_time import parse_strict_date_text


def _expand_prefixed_birth_date(
    data: object,
    *,
    prefix: str,
) -> object:
    if not isinstance(data, Mapping):
        return data
    date_field = f"{prefix}birth_date"
    raw_date = data.get(date_field)
    if raw_date is None or not isinstance(raw_date, str):
        return data
    try:
        parsed = parse_strict_date_text(raw_date)
    except ValueError as exc:
        if "格式" in str(exc):
            raise PydanticCustomError(
                "invalid_birth_date_format",
                f"{date_field} 须为 YYYY-MM-DD 格式",
                {"path": date_field},
            ) from exc
        raise PydanticCustomError(
            "invalid_calendar_date",
            f"{date_field} 不是有效的公历日期",
            {"path": date_field},
        ) from exc
    updated = dict(data)
    for component, expected in (
        ("year", parsed.year),
        ("month", parsed.month),
        ("day", parsed.day),
    ):
        field_name = f"{prefix}birth_{component}"
        existing = updated.get(field_name)
        if existing is None:
            updated[field_name] = expected
        elif not isinstance(existing, bool) and isinstance(existing, int):
            if existing != expected:
                raise PydanticCustomError(
                    "conflicting_birth_date",
                    f"{date_field} 与 {field_name} 不一致",
                    {"path": date_field},
                )
    return updated


def _expand_pair_birth_dates(
    data: object,
    prefixes: tuple[str, str],
) -> object:
    current = data
    for prefix in prefixes:
        current = _expand_prefixed_birth_date(
            resolve_lunar_birth_inputs(current, prefix=prefix), prefix=prefix
        )
    return current


_expand_prefixed_birth_time = expand_prefixed_birth_time


def _expand_pair_birth_times(
    data: object,
    prefixes: tuple[str, str],
    *,
    allow_second_fields: tuple[bool, bool],
) -> object:
    current = data
    for prefix, allow_second in zip(prefixes, allow_second_fields, strict=True):
        current = _expand_prefixed_birth_time(
            current, prefix=prefix, allow_second_field=allow_second
        )
    return current


def _strip_fields(
    data: dict[str, object],
    *excluded: str,
) -> dict[str, object]:
    for key in excluded:
        data.pop(key, None)
    return data


class _BirthShorthandMixin(BaseModel):
    @classmethod
    def birth_shorthand_requirements(cls) -> dict[str, tuple[str, ...]]:
        """Return shorthand alternatives to required, normalized components."""
        fields = cls.model_fields
        alternatives: dict[str, tuple[str, ...]] = {}
        for prefix in (
            "birth_",
            "person1_birth_",
            "person2_birth_",
            "inner_birth_",
            "outer_birth_",
        ):
            for suffix, components in (
                ("date", ("year", "month", "day")),
                ("time", ("hour",)),
            ):
                shorthand = prefix + suffix
                if shorthand in fields:
                    names = tuple(prefix + component for component in components)
                    if all(
                        name in fields and fields[name].is_required() for name in names
                    ):
                        alternatives[shorthand] = names
        return alternatives

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        schema = super().__get_pydantic_json_schema__(core_schema, handler)
        if handler.mode == "validation":
            resolved = handler.resolve_ref_schema(schema)
            for field, details in resolved.get("properties", {}).items():
                if not field.endswith("birth_time"):
                    continue
                prefix = field.removesuffix("time")
                if f"{prefix}second" not in cls.model_fields:
                    details["description"] = (
                        f"出生时刻简写 HH:MM，自动补全 {prefix}hour 和 {prefix}minute。"
                        "仅支持分钟精度，交界时刻不可直接截掉非零秒。"
                    )
            for shorthand, components in cls.birth_shorthand_requirements().items():
                resolved["properties"][shorthand]["minLength"] = 1
                for name in components:
                    resolved["required"].remove(name)
                resolved.setdefault("allOf", []).append(
                    {
                        "anyOf": [
                            {
                                "required": [shorthand],
                                "properties": {shorthand: {"type": "string"}},
                            },
                            {"required": list(components)},
                        ]
                    }
                )
        return schema


class BirthDateShorthandMixin(_BirthShorthandMixin):
    """Allow optional birth_date shorthand and native birth_calendar='lunar' conversion."""

    input_constraints: ClassVar[tuple[str, ...]] = ("birth_date uses YYYY-MM-DD",)

    birth_date: str | None = Field(
        default=None,
        description="出生日期简写 YYYY-MM-DD（默认公历；若 birth_calendar='lunar' 则按农历日期自动换算公历并补全 birth_year/month/day）。",
    )
    birth_calendar: Literal["solar", "lunar"] | None = Field(
        default=None,
        description="出生日历体系：solar（默认公历）| lunar（农历，自动换算公历年月日）。",
    )
    birth_is_leap_month: bool | None = Field(
        default=None,
        description="农历闰月标志（仅 birth_calendar='lunar' 时有效；遇闰月且省略时返回候选公历日期列表）。",
    )

    @model_validator(mode="before")
    @classmethod
    def _expand_birth_date(cls, data: object) -> object:
        return _expand_prefixed_birth_date(resolve_lunar_birth_inputs(data), prefix="")

    def service_inputs(self) -> dict[str, object]:
        parent_fn = getattr(super(), "service_inputs", None)
        data = dict(parent_fn()) if callable(parent_fn) else self.model_dump()
        return _strip_fields(
            data, "birth_date", "birth_calendar", "birth_is_leap_month"
        )


class PersonPairBirthDateShorthandMixin(_BirthShorthandMixin):
    """Allow optional person1/person2 birth_date shorthands and native lunar birthdays."""

    person1_birth_date: str | None = Field(
        default=None,
        description="第一人出生日期简写 YYYY-MM-DD（默认公历；若 person1_birth_calendar='lunar' 则按农历日期自动换算公历并补全年月日）。",
    )
    person1_birth_calendar: Literal["solar", "lunar"] | None = Field(
        default=None,
        description="第一人出生日历体系：solar（默认公历）| lunar（农历，自动换算公历年月日）。",
    )
    person1_birth_is_leap_month: bool | None = Field(
        default=None,
        description="第一人农历闰月标志（仅 person1_birth_calendar='lunar' 时有效）。",
    )
    person2_birth_date: str | None = Field(
        default=None,
        description="第二人出生日期简写 YYYY-MM-DD（默认公历；若 person2_birth_calendar='lunar' 则按农历日期自动换算公历并补全年月日）。",
    )
    person2_birth_calendar: Literal["solar", "lunar"] | None = Field(
        default=None,
        description="第二人出生日历体系：solar（默认公历）| lunar（农历，自动换算公历年月日）。",
    )
    person2_birth_is_leap_month: bool | None = Field(
        default=None,
        description="第二人农历闰月标志（仅 person2_birth_calendar='lunar' 时有效）。",
    )

    @model_validator(mode="before")
    @classmethod
    def _expand_person_pair_birth_dates(cls, data: object) -> object:
        return _expand_pair_birth_dates(data, ("person1_", "person2_"))

    def service_inputs(self) -> dict[str, object]:
        parent_fn = getattr(super(), "service_inputs", None)
        data = dict(parent_fn()) if callable(parent_fn) else self.model_dump()
        return _strip_fields(
            data,
            "person1_birth_date",
            "person1_birth_calendar",
            "person1_birth_is_leap_month",
            "person2_birth_date",
            "person2_birth_calendar",
            "person2_birth_is_leap_month",
        )


class RelativePairBirthDateShorthandMixin(_BirthShorthandMixin):
    """Allow optional inner/outer birth_date shorthands and native lunar birthdays."""

    inner_birth_date: str | None = Field(
        default=None,
        description="内盘出生日期简写 YYYY-MM-DD（默认公历；若 inner_birth_calendar='lunar' 则按农历日期自动换算公历并补全年月日）。",
    )
    inner_birth_calendar: Literal["solar", "lunar"] | None = Field(
        default=None,
        description="内盘出生日历体系：solar（默认公历）| lunar（农历，自动换算公历年月日）。",
    )
    inner_birth_is_leap_month: bool | None = Field(
        default=None,
        description="内盘农历闰月标志（仅 inner_birth_calendar='lunar' 时有效）。",
    )
    outer_birth_date: str | None = Field(
        default=None,
        description="外盘出生日期简写 YYYY-MM-DD（默认公历；若 outer_birth_calendar='lunar' 则按农历日期自动换算公历并补全年月日）。",
    )
    outer_birth_calendar: Literal["solar", "lunar"] | None = Field(
        default=None,
        description="外盘出生日历体系：solar（默认公历）| lunar（农历，自动换算公历年月日）。",
    )
    outer_birth_is_leap_month: bool | None = Field(
        default=None,
        description="外盘农历闰月标志（仅 outer_birth_calendar='lunar' 时有效）。",
    )

    @model_validator(mode="before")
    @classmethod
    def _expand_relative_pair_birth_dates(cls, data: object) -> object:
        return _expand_pair_birth_dates(data, ("inner_", "outer_"))

    def service_inputs(self) -> dict[str, object]:
        parent_fn = getattr(super(), "service_inputs", None)
        data = dict(parent_fn()) if callable(parent_fn) else self.model_dump()
        return _strip_fields(
            data,
            "inner_birth_date",
            "inner_birth_calendar",
            "inner_birth_is_leap_month",
            "outer_birth_date",
            "outer_birth_calendar",
            "outer_birth_is_leap_month",
        )


class BirthTimeShorthandMixin(_BirthShorthandMixin):
    """Allow optional birth_time HH:MM[:SS] shorthand expanding into clock fields."""

    birth_time: str | None = Field(
        default=None,
        description="出生时刻简写 HH:MM 或 HH:MM:SS（可选；自动补全 birth_hour/minute/second，若同时提供则须一致）。",
    )

    @model_validator(mode="before")
    @classmethod
    def _expand_birth_time(cls, data: object) -> object:
        return _expand_prefixed_birth_time(
            data, prefix="", allow_second_field=("birth_second" in cls.model_fields)
        )

    def service_inputs(self) -> dict[str, object]:
        parent_fn = getattr(super(), "service_inputs", None)
        data = dict(parent_fn()) if callable(parent_fn) else self.model_dump()
        return _strip_fields(data, "birth_time")


class PersonPairBirthTimeShorthandMixin(_BirthShorthandMixin):
    """Allow optional person1/person2 birth_time HH:MM[:SS] shorthands."""

    person1_birth_time: str | None = Field(
        default=None,
        description="第一人出生时刻简写 HH:MM 或 HH:MM:SS（可选；自动补全 person1_birth_hour/minute/second，若同时提供则须一致）。",
    )
    person2_birth_time: str | None = Field(
        default=None,
        description="第二人出生时刻简写 HH:MM 或 HH:MM:SS（可选；自动补全 person2_birth_hour/minute/second，若同时提供则须一致）。",
    )

    @model_validator(mode="before")
    @classmethod
    def _expand_person_pair_birth_times(cls, data: object) -> object:
        return _expand_pair_birth_times(
            data,
            ("person1_", "person2_"),
            allow_second_fields=(
                "person1_birth_second" in cls.model_fields,
                "person2_birth_second" in cls.model_fields,
            ),
        )

    def service_inputs(self) -> dict[str, object]:
        parent_fn = getattr(super(), "service_inputs", None)
        data = dict(parent_fn()) if callable(parent_fn) else self.model_dump()
        return _strip_fields(data, "person1_birth_time", "person2_birth_time")


class RelativePairBirthTimeShorthandMixin(_BirthShorthandMixin):
    """Allow optional inner/outer birth_time HH:MM[:SS] shorthands."""

    inner_birth_time: str | None = Field(
        default=None,
        description="内盘出生时刻简写 HH:MM 或 HH:MM:SS（可选；自动补全 inner_birth_hour/minute/second，若同时提供则须一致）。",
    )
    outer_birth_time: str | None = Field(
        default=None,
        description="外盘出生时刻简写 HH:MM 或 HH:MM:SS（可选；自动补全 outer_birth_hour/minute/second，若同时提供则须一致）。",
    )

    @model_validator(mode="before")
    @classmethod
    def _expand_relative_pair_birth_times(cls, data: object) -> object:
        return _expand_pair_birth_times(
            data,
            ("inner_", "outer_"),
            allow_second_fields=(
                "inner_birth_second" in cls.model_fields,
                "outer_birth_second" in cls.model_fields,
            ),
        )

    def service_inputs(self) -> dict[str, object]:
        parent_fn = getattr(super(), "service_inputs", None)
        data = dict(parent_fn()) if callable(parent_fn) else self.model_dump()
        return _strip_fields(data, "inner_birth_time", "outer_birth_time")


class CanonicalBirthPersonMixin(BirthDateShorthandMixin):
    """Canonical optional gender and birth_date shorthand stripped by service_inputs()."""

    gender: Gender | None = Field(
        default=None,
        description="性别（可选；规范值：male / female / unknown；不参与性别区分的工具自动忽略）。",
    )

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(
            exclude={
                "gender",
                "birth_date",
                "birth_calendar",
                "birth_is_leap_month",
                "birth_time",
            }
        )


class _BirthClockFieldsBase(
    BirthTimeShorthandMixin, CanonicalBirthPersonMixin, FateBridgeBaseRequest
):
    """Shared birth clock and optional place/longitude fields (excluding birth_hour)."""

    name: str | None = Field(
        default=None,
        description="姓名（可选，仅用于结果标识，不参与计算）",
    )
    birth_year: int = Field(description="Birth year")
    birth_month: int = Field(ge=1, le=12, description="Birth month (1-12)")
    birth_day: int = Field(ge=1, le=31, description="Birth day (1-31)")
    birth_minute: int = Field(default=0, ge=0, le=59, description="Birth minute (0-59)")
    birth_place: str | None = Field(default=None, description="Birth place (optional)")
    birth_timezone: str | None = Field(
        default=None, description="Birth timezone (IANA name or UTC offset)"
    )
    birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="Birth longitude (optional)"
    )

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(
            exclude={
                "birth_date",
                "birth_calendar",
                "birth_is_leap_month",
                "birth_time",
            }
        )


class BirthClockBase(_BirthClockFieldsBase):
    """Shared birth clock and optional place/longitude fields across domains."""

    input_profile: ClassVar[str | None] = "birth_clock"
    profile_fields: ClassVar[tuple[str, ...] | None] = (
        "birth_year",
        "birth_month",
        "birth_day",
        "birth_hour",
        "birth_minute",
        "birth_timezone",
        "birth_place",
    )

    birth_hour: int = Field(ge=0, le=23, description="Birth hour (0-23)")


class _FateBridgeRequestFields(_BirthClockFieldsBase):
    """Shared individual destiny request fields (excluding birth_hour)."""

    gender: Gender | None = Field(
        default="unknown",
        description=(
            "性别（可选但建议提供：影响大运顺逆排布与部分六亲判断）。"
            "规范值：male / female / unknown；省略默认 unknown。"
        ),
    )
    birth_year: int = Field(
        ge=MIN_PERSON_BIRTH_YEAR,
        le=MAX_PERSON_BIRTH_YEAR,
        description="Birth year (1900–2100, the existing individual-birth service range)",
    )
    use_true_solar_time: bool = Field(
        default=True,
        description=(
            "Rebase the birth clock onto true solar time (longitude + equation of "
            "time). Default on in the current software policy; this option does "
            "not certify a classical text's clock rule. Set false for the raw civil clock."
        ),
    )

    @model_validator(mode="after")
    def _validate_birth_place_lookup(self) -> _FateBridgeRequestFields:
        place_text = (self.birth_place or "").strip()
        has_explicit_timezone = (
            "birth_timezone" in self.model_fields_set
            and isinstance(self.birth_timezone, str)
            and bool(self.birth_timezone.strip())
        )
        if (
            place_text
            and place_text != "未提供"
            and self.birth_longitude is None
            and not has_explicit_timezone
        ):
            from fatebridge.utils.places import resolve_place_location

            resolve_place_location(place_text, place_field="birth_place")
        return self


class FateBridgeRequest(_FateBridgeRequestFields):
    """Request model for individual destiny analysis"""

    birth_hour: int = Field(ge=0, le=23, description="Birth hour (0-23)")


class BaziClockRequest(_FateBridgeRequestFields):
    """Known clock components and explicit civil-offset selection for BaZi."""

    input_profile: ClassVar[str | None] = "bazi_clock"
    profile_fields: ClassVar[tuple[str, ...] | None] = (
        "birth_second",
        "birth_utc_offset",
        "zi_hour_policy",
        "changsheng_school",
        "duty_profile",
    )
    input_constraints: ClassVar[tuple[str, ...]] = (
        "birth_second requires explicit birth_minute",
    )

    birth_utc_offset: str | None = Field(
        default=None,
        strict=True,
        description=(
            "已确认的出生民用UTC偏移，格式±HH:MM或±HH:MM:SS；用于消歧重复钟时。"
            "必须与解析出的birth_timezone在该钟时的规则一致；不据此猜测时区，"
            "不替未知的重复小时选边，不能使跳过的钟时有效。保留原IANA时区用于"
            "后续交运边界；不认证出生记录精度。未知请省略或传null。"
        ),
    )

    birth_second: int | None = Field(
        default=None,
        ge=0,
        le=59,
        strict=True,
        description=(
            "已知出生秒数0–59；提供时必须显式提供birth_minute。"
            "未知请省略或传null；确定性计算按00秒处理并返回省略分量说明，"
            "不代表已知出生在整分、不推定误差区间或记录精度。不接受闰秒60。"
        ),
    )
    zi_hour_policy: ZiHourPolicy = Field(
        default="day_rollover_at_23",
        description=(
            "早晚子时（23:00–23:59）流派：day_rollover_at_23（sect=1，23时换日柱，五鼠遁按次日干）"
            " | night_zi_same_day_next_hour_stem（sect=2，夜子时日柱不换，时干按次日五鼠遁）"
            " | night_zi_same_day_same_hour_stem（夜子时日柱不换，时干按当日五鼠遁）。"
        ),
    )
    changsheng_school: ChangshengSchool = Field(
        default="fire_earth_same_palace",
        description=(
            "十二长生流派：fire_earth_same_palace（火土同宫，戊随丙、己随丁）"
            " | water_earth_same_palace（水土同宫，戊随壬、己随癸）"
            " | five_element_same_stage（五行同生同死）。"
        ),
    )
    duty_profile: DutyProfile = Field(
        default="sanming",
        description="人元司令分野分日表：sanming（三命通会）| yuanhai（渊海子平）| 6tail | ditian（滴天髓）。",
    )

    @model_validator(mode="after")
    def seconds_require_minute(self) -> BaziClockRequest:
        if (
            self.birth_second is not None
            and "birth_minute" not in self.model_fields_set
        ):
            raise PydanticCustomError(
                "birth_second_requires_minute",
                "birth_second需要显式提供birth_minute；不能替未知分钟填0",
                {"path": "birth_minute", "required_with": "birth_second"},
            )
        return self


OptionalUnknownBirthHour = Annotated[
    int | None,
    Field(
        ge=0,
        le=23,
        description=(
            "Birth hour (0-23). For a known time, birth_time can replace the clock components. "
            "Use birth_time_unknown=true for an unknown time, or birth_time_window for an "
            "approximate time on tools that support it."
        ),
    ),
]


class OptionalUnknownBirthHourMixin(BaseModel):
    """Allow omitting birth_hour strictly when birth_time_unknown=True."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "provide birth_time or birth_hour for a known time; use birth_time_window if supported, "
        "or birth_time_unknown=true; a window or an unknown time requires omitting the known clock fields",
    )

    birth_hour: int | None
    birth_time_unknown: bool = Field(
        default=False,
        description="明确声明出生时辰未知；仅在为 true 时允许省略 birth_hour，按三柱/日级口径推算并标注边界提示",
    )

    @model_validator(mode="after")
    def _validate_unknown_birth_hour(self) -> OptionalUnknownBirthHourMixin:
        if self.birth_time_unknown:
            if (
                self.birth_hour is not None
                or "birth_minute" in self.model_fields_set
                or (
                    "birth_second" in self.model_fields_set
                    and getattr(self, "birth_second", None) is not None
                )
            ):
                raise PydanticCustomError(
                    "conflicting_unknown_birth_time",
                    "birth_time_unknown=True 时不能同时提供 birth_hour / birth_minute / birth_second",
                    {"path": "birth_hour"},
                )
        elif (
            self.birth_hour is None and getattr(self, "birth_time_window", None) is None
        ):
            raise PydanticCustomError(
                "missing_birth_hour",
                "缺少出生时辰 birth_hour；如确实未知请显式设置 birth_time_unknown=True",
                {"path": "birth_hour"},
            )
        return self


def _validate_prefixed_birth_time_window(model: BaseModel, *, prefix: str = "") -> None:
    win_field = f"{prefix}birth_time_window"
    raw = getattr(model, win_field, None)
    if raw is None:
        return
    start_hm, end_hm = validate_birth_time_window(raw, path=win_field)
    setattr(model, win_field, [start_hm, end_hm])
    if getattr(model, f"{prefix}birth_time_unknown", False):
        raise PydanticCustomError(
            "conflicting_unknown_birth_time",
            f"{win_field} 与 {prefix}birth_time_unknown=True 互斥",
            {"path": win_field},
        )
    hour_field = f"{prefix}birth_hour"
    minute_field = f"{prefix}birth_minute"
    second_field = f"{prefix}birth_second"
    if (
        getattr(model, hour_field, None) is not None
        or (
            minute_field in model.model_fields_set
            and getattr(model, minute_field, None) is not None
        )
        or (
            second_field in model.model_fields_set
            and getattr(model, second_field, None) is not None
        )
    ):
        raise PydanticCustomError(
            "conflicting_birth_time_window",
            f"{win_field} 不能与 {hour_field} / {minute_field} / {second_field} 同时提供",
            {"path": win_field},
        )
    if getattr(model, f"{prefix}birth_time_uncertainty_minutes", None) is not None:
        raise PydanticCustomError(
            "conflicting_birth_time_window",
            f"{win_field} 不能与 {prefix}birth_time_uncertainty_minutes 同时提供",
            {"path": win_field},
        )


_EASTERN_WINDOW_ENDPOINTS = (
    "八字和紫微的时辰窗口在起止相同时取 HH:MM:00 单点，起止不同时包含整个结束分钟。"
)


class BirthTimeWindowMixin(BaseModel):
    """Allow an approximate birth time interval ["HH:MM", "HH:MM"] on a solar day."""

    birth_time_window: list[str] | None = Field(
        default=None,
        description=(
            '已知大概出生时段 ["HH:MM", "HH:MM"]（同一公历日 00:00–23:59 闭区间，如 ["07:00", "08:59"]）；'
            f"{_EASTERN_WINDOW_ENDPOINTS}"
            "提供时须省略 birth_time / birth_hour / birth_minute / birth_second，且不能与 birth_time_unknown=True 同时使用。"
        ),
    )

    @model_validator(mode="after")
    def _validate_birth_time_window(self) -> BirthTimeWindowMixin:
        _validate_prefixed_birth_time_window(self, prefix="")
        return self


class PersonPairBirthTimeWindowMixin(BaseModel):
    """Allow person1/person2 approximate birth time intervals ["HH:MM", "HH:MM"]."""

    person1_birth_time_window: list[str] | None = Field(
        default=None,
        description=f'第一人已知大概出生时段 ["HH:MM", "HH:MM"]（00:00–23:59 闭区间）。{_EASTERN_WINDOW_ENDPOINTS}提供时须省略 person1_birth_hour/minute/second。',
    )
    person2_birth_time_window: list[str] | None = Field(
        default=None,
        description=f'第二人已知大概出生时段 ["HH:MM", "HH:MM"]（00:00–23:59 闭区间）。{_EASTERN_WINDOW_ENDPOINTS}提供时须省略 person2_birth_hour/minute/second。',
    )

    @model_validator(mode="after")
    def _validate_person_pair_birth_time_windows(
        self,
    ) -> PersonPairBirthTimeWindowMixin:
        _validate_prefixed_birth_time_window(self, prefix="person1_")
        _validate_prefixed_birth_time_window(self, prefix="person2_")
        return self


class RelativePairBirthTimeWindowMixin(BaseModel):
    """Allow inner/outer approximate birth time intervals ["HH:MM", "HH:MM"]."""

    inner_birth_time_window: list[str] | None = Field(
        default=None,
        description='内盘已知大概出生时段 ["HH:MM", "HH:MM"]（00:00–23:59 闭区间）；提供时须省略 inner_birth_hour/minute。',
    )
    outer_birth_time_window: list[str] | None = Field(
        default=None,
        description='外盘已知大概出生时段 ["HH:MM", "HH:MM"]（00:00–23:59 闭区间）；提供时须省略 outer_birth_hour/minute。',
    )

    @model_validator(mode="after")
    def _validate_relative_pair_birth_time_windows(
        self,
    ) -> RelativePairBirthTimeWindowMixin:
        _validate_prefixed_birth_time_window(self, prefix="inner_")
        _validate_prefixed_birth_time_window(self, prefix="outer_")
        return self


AstroBirthYear = Annotated[int, Field(ge=MINYEAR, le=MAXYEAR)]


class _AstroBirthBaseFields(_BirthClockFieldsBase):
    """Shared astrology birth fields with optional coordinates (excluding birth_hour)."""

    name: str | None = Field(default=None, description="Name (optional)")
    birth_year: AstroBirthYear = Field(description="Birth year, e.g., 1990")
    birth_timezone: str | None = Field(
        default=None,
        description=(
            "Birth timezone (IANA name or UTC offset). Optional: when omitted, "
            "FateBridge may resolve it from a supported birth_place. Western "
            "charts and timing reject an unresolved civil timezone; coordinates "
            "alone do not establish a zone. Supply UTC explicitly when that is "
            "the confirmed recorded basis. Place inference does not certify "
            "historical clock accuracy."
        ),
    )
    birth_utc_offset: str | None = Field(
        default=None,
        description="已确认的出生民用UTC偏移（±HH:MM或±HH:MM:SS，可选，用于消歧重复钟时）。",
    )
    birth_latitude: float | None = Field(
        default=None, ge=-90, le=90, description="Birth latitude (optional)"
    )
    birth_place: str | None = Field(default=None, description="Birth place")

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(
            exclude={
                "gender",
                "birth_date",
                "birth_calendar",
                "birth_is_leap_month",
                "birth_time",
            }
        )


class RequiredBirthLocationMixin(BaseModel):
    """Require birth_place OR (birth_longitude and birth_latitude) at request validation."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "provide birth_place or both birth_longitude and birth_latitude. "
        "Tools with geocentric birth_time_unknown or birth_time_window support allow omitting "
        "both coordinates when birth_timezone is explicit and true solar time is off.",
    )

    @model_validator(mode="after")
    def _require_coordinates_or_place(self) -> RequiredBirthLocationMixin:
        lon = getattr(self, "birth_longitude", None)
        lat = getattr(self, "birth_latitude", None)
        if lon is None or lat is None:
            place = (getattr(self, "birth_place", None) or "").strip()
            if not place or place == "未提供":
                allow_geocentric = (
                    lon is None
                    and lat is None
                    and (
                        getattr(self, "birth_time_unknown", False)
                        or getattr(self, "birth_time_window", None) is not None
                    )
                    and not getattr(self, "use_true_solar_time", False)
                    and bool((getattr(self, "birth_timezone", None) or "").strip())
                )
                if allow_geocentric:
                    return self
                if (
                    lon is None
                    and lat is None
                    and (
                        getattr(self, "birth_time_unknown", False)
                        or getattr(self, "birth_time_window", None) is not None
                    )
                    and not getattr(self, "use_true_solar_time", False)
                    and not (getattr(self, "birth_timezone", None) or "").strip()
                ):
                    raise PydanticCustomError(
                        "missing_timezone",
                        "未知出生时辰且省略坐标时，请提供 birth_timezone（或提供 birth_place）",
                        {"path": "birth_timezone"},
                    )
                missing_path = "birth_longitude" if lon is None else "birth_latitude"
                raise PydanticCustomError(
                    "missing_coordinates",
                    "需要 birth_longitude / birth_latitude，或提供 FateBridge 支持的 birth_place 以补全坐标",
                    {"path": missing_path},
                )
        return self


class _AstroBirthRequestFields(RequiredBirthLocationMixin, _AstroBirthBaseFields):
    """Base birth fields accepting coordinates or a supported birth_place (excluding birth_hour)."""

    birth_second: int | None = Field(
        default=None,
        ge=0,
        le=59,
        description="出生秒数（0-59，可选，用于跨工具参数对称）。",
    )
    birth_place: str | None = Field(
        default=None,
        description="Birth place (optional; when coordinates/timezone are omitted, resolved lazily via supported city catalog)",
    )
    birth_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="Birth longitude (optional when birth_place is given)",
    )
    birth_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Birth latitude (optional when birth_place is given)",
    )

    def service_inputs(self) -> dict[str, object]:
        from fatebridge.core.astro.birth import resolve_astro_birth_request_inputs

        allow_geocentric = bool(
            (
                getattr(self, "birth_time_unknown", False)
                or getattr(self, "birth_time_window", None) is not None
            )
            and not getattr(self, "use_true_solar_time", False)
        )
        return resolve_astro_birth_request_inputs(
            self.model_dump(
                exclude={
                    "gender",
                    "birth_date",
                    "birth_calendar",
                    "birth_is_leap_month",
                    "birth_time",
                }
            ),
            allow_geocentric=allow_geocentric,
        )


class AstroBirthRequest(_AstroBirthRequestFields):
    """Base birth request model accepting coordinates or a supported birth_place."""

    birth_hour: int = Field(ge=0, le=23, description="Birth hour (0-23)")
