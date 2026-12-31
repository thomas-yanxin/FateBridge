"""Request contracts for birth."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import MAXYEAR, MINYEAR
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, Field, GetJsonSchemaHandler, model_validator
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema, PydanticCustomError

from fatebridge.core.bazi.policies import ChangshengSchool, DutyProfile, ZiHourPolicy
from fatebridge.core.lunar_birth import resolve_lunar_birth_inputs
from fatebridge.core.requests.base import FateBridgeBaseRequest
from fatebridge.core.requests.mixins import (
    DESC_BIRTH_MINUTE,
    DESC_BIRTH_TIMEZONE,
    BirthDateFieldsMixin,
)
from fatebridge.utils.birth_input import (
    MAX_PERSON_BIRTH_YEAR,
    MIN_PERSON_BIRTH_YEAR,
    BirthClockWarningsMixin,
    Gender,
    expand_prefixed_birth_time,
)
from fatebridge.utils.birth_time_window import validate_birth_time_window
from fatebridge.utils.civil_time import parse_strict_date_text

_SOLAR_LUNAR = Literal["solar", "lunar"]
_ALL_PREFIXES = tuple(
    "birth_ person1_birth_ person2_birth_ inner_birth_ outer_birth_".split()
)
_SHORTHAND_EXCLUDE = (
    "birth_date",
    "birth_calendar",
    "birth_is_leap_month",
    "birth_time",
)
_EASTERN_WINDOW_ENDPOINTS = (
    "八字和紫微的时辰窗口在起止相同时取 HH:MM:00 单点，起止不同时包含整个结束分钟。"
)
_expand_prefixed_birth_time = expand_prefixed_birth_time


def _err(code: str, msg: str, path: str, **extra: object) -> PydanticCustomError:
    return PydanticCustomError(code, msg, {"path": path, **extra})


def _pair_keys(p1: str, p2: str, *suffixes: str) -> tuple[str, ...]:
    return tuple(f"{p}{s}" for p in (p1, p2) for s in suffixes)


def _allow_geocentric(model: BaseModel) -> bool:
    return bool(
        getattr(model, "birth_time_unknown", False)
        or getattr(model, "birth_time_window", None) is not None
    ) and not getattr(model, "use_true_solar_time", False)


def _expand_prefixed_birth_date(data: object, *, prefix: str) -> object:
    if not isinstance(data, Mapping):
        return data
    date_field = f"{prefix}birth_date"
    raw_date = data.get(date_field)
    if not isinstance(raw_date, str):
        return data
    try:
        parsed = parse_strict_date_text(raw_date)
    except ValueError as exc:
        if "格式" in str(exc):
            raise _err(
                "invalid_birth_date_format",
                f"{date_field} 须为 YYYY-MM-DD 格式",
                date_field,
            ) from exc
        raise _err(
            "invalid_calendar_date", f"{date_field} 不是有效的公历日期", date_field
        ) from exc
    updated = dict(data)
    for comp, expected in (
        ("year", parsed.year),
        ("month", parsed.month),
        ("day", parsed.day),
    ):
        field_name = f"{prefix}birth_{comp}"
        existing = updated.get(field_name)
        if existing is None:
            updated[field_name] = expected
        elif (
            not isinstance(existing, bool)
            and isinstance(existing, int)
            and existing != expected
        ):
            raise _err(
                "conflicting_birth_date",
                f"{date_field} 与 {field_name} 不一致",
                date_field,
            )
    return updated


def _expand_pair_birth_dates(data: object, prefixes: tuple[str, str]) -> object:
    cur = data
    for prefix in prefixes:
        cur = _expand_prefixed_birth_date(
            resolve_lunar_birth_inputs(cur, prefix=prefix), prefix=prefix
        )
    return cur


def _expand_pair_birth_times(
    data: object, prefixes: tuple[str, str], *, allow_second_fields: tuple[bool, bool]
) -> object:
    cur = data
    for prefix, allow_sec in zip(prefixes, allow_second_fields, strict=True):
        cur = _expand_prefixed_birth_time(
            cur, prefix=prefix, allow_second_field=allow_sec
        )
    return cur


def _strip_fields(data: dict[str, object], *excluded: str) -> dict[str, object]:
    for key in excluded:
        data.pop(key, None)
    return data


def _strip_super_inputs(
    model: BaseModel, owner: type[BaseModel], *excluded: str
) -> dict[str, object]:
    parent_fn = getattr(super(owner, model), "service_inputs", None)
    data = dict(parent_fn()) if callable(parent_fn) else model.model_dump()
    return _strip_fields(data, *excluded)


def _d_date(label: str, p: str) -> str:
    return f"{label}出生日期简写 YYYY-MM-DD（{p}birth_calendar='lunar' 时按农历换算）。"


def _d_time(label: str, p: str) -> str:
    return f"{label}出生时刻简写 HH:MM[:SS]（自动补全 {p}birth_hour/minute/second）。"


def _d_win(label: str, p: str, *, eastern: bool = True) -> str:
    extra = _EASTERN_WINDOW_ENDPOINTS if eastern else ""
    fields = f"{p}birth_hour/minute/second" if eastern else f"{p}birth_hour/minute"
    return f'{label}已知大概出生时段 ["HH:MM", "HH:MM"]（00:00–23:59）。{extra}须省略 {fields}。'


_D_GENDER = "性别（可选；规范值：male / female / unknown；不区分性别的工具自动忽略）。"
_D_GENDER_OPT = (
    "性别（影响大运顺逆与部分六亲）。规范值：male / female / unknown；默认 unknown。"
)
_D_BIRTH_YEAR_RANGE = (
    "Birth year (1900–2100, the existing individual-birth service range)"
)
_D_TST_ON = "Rebase birth clock onto true solar time (default on; set false for raw civil clock)."
_D_OFF = "已确认的出生民用UTC偏移（±HH:MM[:SS]）；用于消歧重复钟时，未知请省略。"
_D_SEC_BAZI = "已知出生秒数0–59；提供时须显式提供birth_minute；不接受闰秒60。"
_D_ZI = "早晚子时（23:00–23:59）流派：day_rollover_at_23 | night_zi_same_day_next_hour_stem | night_zi_same_day_same_hour_stem。"
_D_CS = "十二长生流派：fire_earth_same_palace | water_earth_same_palace | five_element_same_stage。"
_D_DUTY = "人元司令分野分日表：sanming | yuanhai | 6tail | ditian。"
_D_UNKNOWN_HOUR = "明确声明出生时辰未知；仅在为 true 时允许省略 birth_hour。"
_D_ASTRO_TZ = (
    "Birth timezone (IANA or UTC offset; may resolve from supported birth_place)."
)
_D_LEAP_SINGLE = (
    "农历闰月标志（仅 birth_calendar='lunar' 时有效；遇闰月且省略时返回候选公历日期）。"
)
_D_WIN_SINGLE = (
    '已知大概出生时段 ["HH:MM", "HH:MM"]（同一公历日 00:00–23:59 闭区间）；'
    f"{_EASTERN_WINDOW_ENDPOINTS}须省略 birth_time / birth_hour / birth_minute / birth_second。"
)


class _BirthShorthandMixin(BirthClockWarningsMixin):
    @classmethod
    def birth_shorthand_requirements(cls) -> dict[str, tuple[str, ...]]:
        """Return shorthand alternatives to required, normalized components."""
        fields = cls.model_fields
        alts: dict[str, tuple[str, ...]] = {}
        for prefix in _ALL_PREFIXES:
            for suffix, comps in (
                ("date", ("year", "month", "day")),
                ("time", ("hour",)),
            ):
                shorthand = prefix + suffix
                if shorthand in fields:
                    names = tuple(prefix + c for c in comps)
                    if all(n in fields and fields[n].is_required() for n in names):
                        alts[shorthand] = names
        return alts

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        schema = super().__get_pydantic_json_schema__(core_schema, handler)
        if handler.mode != "validation":
            return schema
        resolved = handler.resolve_ref_schema(schema)
        for field, details in resolved.get("properties", {}).items():
            if field.endswith("birth_time"):
                prefix = field.removesuffix("time")
                if f"{prefix}second" not in cls.model_fields:
                    details["description"] = (
                        f"出生时刻简写 HH:MM，自动补全 {prefix}hour 和 {prefix}minute。"
                        "仅支持分钟精度，交界时刻不可直接截掉非零秒。"
                    )
        for shorthand, comps in cls.birth_shorthand_requirements().items():
            resolved["properties"][shorthand]["minLength"] = 1
            for name in comps:
                resolved["required"].remove(name)
            resolved.setdefault("allOf", []).append(
                {
                    "anyOf": [
                        {
                            "required": [shorthand],
                            "properties": {shorthand: {"type": "string"}},
                        },
                        {"required": list(comps)},
                    ]
                }
            )
        return schema


class _ShorthandServiceMixin(_BirthShorthandMixin):
    _strip_keys: ClassVar[tuple[str, ...]] = ()

    def service_inputs(self) -> dict[str, object]:
        keys: list[str] = []
        for cls in type(self).__mro__:
            own_keys = cls.__dict__.get("_strip_keys")
            if isinstance(own_keys, tuple):
                keys.extend(own_keys)
        return _strip_super_inputs(self, _ShorthandServiceMixin, *keys)


class BirthDateShorthandMixin(_ShorthandServiceMixin):
    """Allow optional birth_date shorthand and native birth_calendar='lunar' conversion."""

    input_constraints: ClassVar[tuple[str, ...]] = ("birth_date uses YYYY-MM-DD",)
    _strip_keys: ClassVar[tuple[str, ...]] = (
        "birth_date",
        "birth_calendar",
        "birth_is_leap_month",
    )
    birth_date: str | None = Field(default=None, description=_d_date("", ""))
    birth_calendar: _SOLAR_LUNAR | None = Field(default=None, description="solar|lunar")
    birth_is_leap_month: bool | None = Field(default=None, description=_D_LEAP_SINGLE)

    @model_validator(mode="before")
    @classmethod
    def _expand_birth_date(cls, data: object) -> object:
        return _expand_prefixed_birth_date(resolve_lunar_birth_inputs(data), prefix="")


class _PairBirthDateShorthandBase(_ShorthandServiceMixin):
    _date_prefixes: ClassVar[tuple[str, str]]

    @model_validator(mode="before")
    @classmethod
    def _expand_pair_dates(cls, data: object) -> object:
        return _expand_pair_birth_dates(data, cls._date_prefixes)


class PersonPairBirthDateShorthandMixin(_PairBirthDateShorthandBase):
    """Allow optional person1/person2 birth_date shorthands and native lunar birthdays."""

    _date_prefixes: ClassVar[tuple[str, str]] = ("person1_", "person2_")
    _strip_keys: ClassVar[tuple[str, ...]] = _pair_keys(
        "person1_", "person2_", "birth_date", "birth_calendar", "birth_is_leap_month"
    )
    person1_birth_date: str | None = Field(default=None, description="第一人YYYY-MM-DD")
    person1_birth_calendar: _SOLAR_LUNAR | None = Field(default=None, description="Cal")
    person1_birth_is_leap_month: bool | None = Field(default=None, description="闰月")
    person2_birth_date: str | None = Field(default=None, description="第二人YYYY-MM-DD")
    person2_birth_calendar: _SOLAR_LUNAR | None = Field(default=None, description="Cal")
    person2_birth_is_leap_month: bool | None = Field(default=None, description="闰月")


class RelativePairBirthDateShorthandMixin(_PairBirthDateShorthandBase):
    """Allow optional inner/outer birth_date shorthands and native lunar birthdays."""

    _date_prefixes: ClassVar[tuple[str, str]] = ("inner_", "outer_")
    _strip_keys: ClassVar[tuple[str, ...]] = _pair_keys(
        "inner_", "outer_", "birth_date", "birth_calendar", "birth_is_leap_month"
    )
    inner_birth_date: str | None = Field(default=None, description="内盘YYYY-MM-DD")
    inner_birth_calendar: _SOLAR_LUNAR | None = Field(default=None, description="日历")
    inner_birth_is_leap_month: bool | None = Field(default=None, description="闰月")
    outer_birth_date: str | None = Field(default=None, description="外盘YYYY-MM-DD")
    outer_birth_calendar: _SOLAR_LUNAR | None = Field(default=None, description="日历")
    outer_birth_is_leap_month: bool | None = Field(default=None, description="闰月")


class BirthTimeShorthandMixin(_ShorthandServiceMixin):
    """Allow optional birth_time HH:MM[:SS] shorthand expanding into clock fields."""

    _strip_keys: ClassVar[tuple[str, ...]] = ("birth_time",)
    birth_time: str | None = Field(default=None, description=_d_time("", ""))

    @model_validator(mode="before")
    @classmethod
    def _expand_birth_time(cls, data: object) -> object:
        return _expand_prefixed_birth_time(
            data, prefix="", allow_second_field=("birth_second" in cls.model_fields)
        )


class _PairBirthTimeShorthandBase(_ShorthandServiceMixin):
    _time_prefixes: ClassVar[tuple[str, str]]

    @model_validator(mode="before")
    @classmethod
    def _expand_pair_times(cls, data: object) -> object:
        p1, p2 = cls._time_prefixes
        return _expand_pair_birth_times(
            data,
            cls._time_prefixes,
            allow_second_fields=(
                f"{p1}birth_second" in cls.model_fields,
                f"{p2}birth_second" in cls.model_fields,
            ),
        )


class PersonPairBirthTimeShorthandMixin(_PairBirthTimeShorthandBase):
    """Allow optional person1/person2 birth_time HH:MM[:SS] shorthands."""

    _time_prefixes: ClassVar[tuple[str, str]] = ("person1_", "person2_")
    _strip_keys: ClassVar[tuple[str, ...]] = (
        "person1_birth_time",
        "person2_birth_time",
    )
    person1_birth_time: str | None = Field(default=None, description="第一人HH:MM[:SS]")
    person2_birth_time: str | None = Field(default=None, description="第二人HH:MM[:SS]")


class RelativePairBirthTimeShorthandMixin(_PairBirthTimeShorthandBase):
    """Allow optional inner/outer birth_time HH:MM[:SS] shorthands."""

    _time_prefixes: ClassVar[tuple[str, str]] = ("inner_", "outer_")
    _strip_keys: ClassVar[tuple[str, ...]] = ("inner_birth_time", "outer_birth_time")
    inner_birth_time: str | None = Field(default=None, description="内盘HH:MM[:SS]")
    outer_birth_time: str | None = Field(default=None, description="外盘HH:MM[:SS]")


class CanonicalBirthPersonMixin(BirthDateShorthandMixin):
    """Canonical optional gender and birth_date shorthand stripped by service_inputs()."""

    gender: Gender | None = Field(default=None, description=_D_GENDER)

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"gender", *_SHORTHAND_EXCLUDE})


class _BirthClockFieldsBase(
    BirthTimeShorthandMixin,
    CanonicalBirthPersonMixin,
    BirthDateFieldsMixin,
    FateBridgeBaseRequest,
):
    """Shared birth clock and optional place/longitude fields (excluding birth_hour)."""

    name: str | None = Field(default=None, description="姓名（可选，仅用于结果标识）")
    birth_minute: int = Field(default=0, ge=0, le=59, description=DESC_BIRTH_MINUTE)
    birth_place: str | None = Field(default=None, description="Birth place (optional)")
    birth_timezone: str | None = Field(default=None, description=DESC_BIRTH_TIMEZONE)
    birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="Lon"
    )

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude=set(_SHORTHAND_EXCLUDE))


class BirthClockBase(_BirthClockFieldsBase):
    """Shared birth clock and optional place/longitude fields across domains."""

    input_profile: ClassVar[str | None] = "birth_clock"
    profile_fields: ClassVar[tuple[str, ...] | None] = tuple(
        "birth_year birth_month birth_day birth_hour birth_minute birth_timezone birth_place".split()
    )
    birth_hour: int = Field(ge=0, le=23, description="Birth hour (0-23)")


def validate_solar_birth_place(model: BaseModel, *, prefix: str = "") -> None:
    place_field = f"{prefix}birth_place"
    place = (getattr(model, place_field) or "").strip()
    if not place or place == "未提供":
        return
    lon = getattr(model, f"{prefix}birth_longitude")
    tz = (getattr(model, f"{prefix}birth_timezone") or "").strip()
    if tz and (lon is not None or not getattr(model, f"{prefix}use_true_solar_time")):
        return
    from fatebridge.utils.places import resolve_place_location

    resolve_place_location(
        place, place_field=place_field, longitude=lon, allow_unknown=bool(tz)
    )


class _FateBridgeRequestFields(_BirthClockFieldsBase):
    """Shared individual destiny request fields (excluding birth_hour)."""

    gender: Gender | None = Field(default="unknown", description=_D_GENDER_OPT)
    birth_year: int = Field(
        ge=MIN_PERSON_BIRTH_YEAR,
        le=MAX_PERSON_BIRTH_YEAR,
        description=_D_BIRTH_YEAR_RANGE,
    )
    use_true_solar_time: bool = Field(default=True, description=_D_TST_ON)

    @model_validator(mode="after")
    def _validate_birth_place_lookup(self) -> _FateBridgeRequestFields:
        validate_solar_birth_place(self)
        return self


class BaziClockRequest(_FateBridgeRequestFields):
    """Known clock components and explicit civil-offset selection for BaZi."""

    input_profile: ClassVar[str | None] = "bazi_clock"
    profile_fields: ClassVar[tuple[str, ...] | None] = tuple(
        "birth_second birth_utc_offset zi_hour_policy changsheng_school duty_profile".split()
    )
    input_constraints: ClassVar[tuple[str, ...]] = (
        "birth_second requires explicit birth_minute",
    )
    birth_utc_offset: str | None = Field(default=None, strict=True, description=_D_OFF)
    birth_second: int | None = Field(
        default=None, ge=0, le=59, strict=True, description=_D_SEC_BAZI
    )
    zi_hour_policy: ZiHourPolicy = Field(
        default="day_rollover_at_23", description=_D_ZI
    )
    changsheng_school: ChangshengSchool = Field(
        default="fire_earth_same_palace", description=_D_CS
    )
    duty_profile: DutyProfile = Field(default="sanming", description=_D_DUTY)

    @model_validator(mode="after")
    def seconds_require_minute(self) -> BaziClockRequest:
        if (
            self.birth_second is not None
            and "birth_minute" not in self.model_fields_set
        ):
            raise _err(
                "birth_second_requires_minute",
                "birth_second需要显式提供birth_minute；不能替未知分钟填0",
                "birth_minute",
                required_with="birth_second",
            )
        return self


OptionalUnknownBirthHour = Annotated[
    int | None,
    Field(
        ge=0,
        le=23,
        description=(
            "Birth hour (0-23). For a known time, birth_time can replace the clock components. "
            "Use birth_time_unknown=true for an unknown time, or birth_time_window if supported."
        ),
    ),
]


def validate_optional_birth_hour(
    model: BaseModel,
    *,
    check_second_set: bool = True,
    forbid_uncertainty: bool = False,
) -> None:
    """Validate birth_time_unknown / birth_hour / birth_time_window exclusivity."""
    if getattr(model, "birth_time_unknown", False):
        fset = model.model_fields_set
        has_sec = "birth_second" in fset and (
            check_second_set or getattr(model, "birth_second", None) is not None
        )
        if (
            getattr(model, "birth_hour", None) is not None
            or "birth_minute" in fset
            or has_sec
        ):
            raise _err(
                "conflicting_unknown_birth_time",
                "birth_time_unknown=True 时不能同时提供 birth_hour / birth_minute / birth_second",
                "birth_hour",
            )
        if (
            forbid_uncertainty
            and getattr(model, "birth_time_uncertainty_minutes", None) is not None
        ):
            raise _err(
                "conflicting_uncertainty_with_unknown_birth_time",
                "birth_time_unknown=True 时不能同时指定 birth_time_uncertainty_minutes",
                "birth_time_uncertainty_minutes",
            )
    elif (
        getattr(model, "birth_hour", None) is None
        and getattr(model, "birth_time_window", None) is None
    ):
        raise _err(
            "missing_birth_hour",
            "缺少出生时辰 birth_hour；如确实未知请显式设置 birth_time_unknown=True",
            "birth_hour",
        )


class OptionalUnknownBirthHourMixin(BaseModel):
    """Allow omitting birth_hour strictly when birth_time_unknown=True."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "provide birth_time or birth_hour for a known time; use birth_time_window if supported, "
        "or birth_time_unknown=true; a window or an unknown time requires omitting the known clock fields",
    )
    birth_hour: int | None
    birth_time_unknown: bool = Field(default=False, description=_D_UNKNOWN_HOUR)

    @model_validator(mode="after")
    def _validate_unknown_birth_hour(self) -> OptionalUnknownBirthHourMixin:
        validate_optional_birth_hour(self, check_second_set=False)
        return self


def _validate_prefixed_birth_time_window(model: BaseModel, *, prefix: str = "") -> None:
    win_field = f"{prefix}birth_time_window"
    raw = getattr(model, win_field, None)
    if raw is None:
        return
    start_hm, end_hm = validate_birth_time_window(raw, path=win_field)
    setattr(model, win_field, [start_hm, end_hm])
    if getattr(model, f"{prefix}birth_time_unknown", False):
        raise _err(
            "conflicting_unknown_birth_time",
            f"{win_field} 与 {prefix}birth_time_unknown=True 互斥",
            win_field,
        )
    hour_f, min_f, sec_f = (
        f"{prefix}birth_hour",
        f"{prefix}birth_minute",
        f"{prefix}birth_second",
    )
    if (
        getattr(model, hour_f, None) is not None
        or (min_f in model.model_fields_set and getattr(model, min_f, None) is not None)
        or (sec_f in model.model_fields_set and getattr(model, sec_f, None) is not None)
    ):
        raise _err(
            "conflicting_birth_time_window",
            f"{win_field} 不能与 {hour_f} / {min_f} / {sec_f} 同时提供",
            win_field,
        )
    if getattr(model, f"{prefix}birth_time_uncertainty_minutes", None) is not None:
        raise _err(
            "conflicting_birth_time_window",
            f"{win_field} 不能与 {prefix}birth_time_uncertainty_minutes 同时提供",
            win_field,
        )


class BirthTimeWindowMixin(BaseModel):
    """Allow an approximate birth time interval ["HH:MM", "HH:MM"] on a solar day."""

    birth_time_window: list[str] | None = Field(default=None, description=_D_WIN_SINGLE)

    @model_validator(mode="after")
    def _validate_birth_time_window(self) -> BirthTimeWindowMixin:
        _validate_prefixed_birth_time_window(self, prefix="")
        return self


class _PairBirthTimeWindowBase(BaseModel):
    _window_prefixes: ClassVar[tuple[str, str]]

    @model_validator(mode="after")
    def _validate_pair_windows(self) -> _PairBirthTimeWindowBase:
        for prefix in self._window_prefixes:
            _validate_prefixed_birth_time_window(self, prefix=prefix)
        return self


class PersonPairBirthTimeWindowMixin(_PairBirthTimeWindowBase):
    """Allow person1/person2 approximate birth time intervals ["HH:MM", "HH:MM"]."""

    _window_prefixes: ClassVar[tuple[str, str]] = ("person1_", "person2_")
    person1_birth_time_window: list[str] | None = Field(
        default=None, description=_d_win("第一人", "person1_")
    )
    person2_birth_time_window: list[str] | None = Field(
        default=None, description=_d_win("第二人", "person2_")
    )


class RelativePairBirthTimeWindowMixin(_PairBirthTimeWindowBase):
    """Allow inner/outer approximate birth time intervals ["HH:MM", "HH:MM"]."""

    _window_prefixes: ClassVar[tuple[str, str]] = ("inner_", "outer_")
    inner_birth_time_window: list[str] | None = Field(
        default=None, description=_d_win("内盘", "inner_", eastern=False)
    )
    outer_birth_time_window: list[str] | None = Field(
        default=None, description=_d_win("外盘", "outer_", eastern=False)
    )


AstroBirthYear = Annotated[int, Field(ge=MINYEAR, le=MAXYEAR)]


class _AstroBirthBaseFields(_BirthClockFieldsBase):
    """Shared astrology birth fields with optional coordinates (excluding birth_hour)."""

    name: str | None = Field(default=None, description="Name (optional)")
    birth_year: AstroBirthYear = Field(description="Birth year, e.g., 1990")
    birth_timezone: str | None = Field(default=None, description=_D_ASTRO_TZ)
    birth_utc_offset: str | None = Field(default=None, description=_D_OFF)
    birth_latitude: float | None = Field(
        default=None, ge=-90, le=90, description="Birth latitude (optional)"
    )
    birth_place: str | None = Field(default=None, description="Birth place")

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"gender", *_SHORTHAND_EXCLUDE})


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
        place = (getattr(self, "birth_place", None) or "").strip()
        has_coords = lon is not None and lat is not None
        geocentric = lon is None and lat is None and _allow_geocentric(self)
        has_zone = bool((getattr(self, "birth_timezone", None) or "").strip())
        if geocentric and has_zone:
            return self
        if place and place != "未提供":
            needs_zone = (
                getattr(self, "birth_clock_basis", "civil") == "civil" and not has_zone
            )
            if not has_coords or needs_zone:
                from fatebridge.utils.places import resolve_place_location

                resolve_place_location(
                    place, place_field="birth_place", longitude=lon, latitude=lat
                )
            return self
        if has_coords:
            return self
        if geocentric:
            raise _err(
                "missing_timezone",
                "未知出生时辰且省略坐标时，请提供 birth_timezone（或提供 birth_place）",
                "birth_timezone",
            )
        raise _err(
            "missing_coordinates",
            "需要 birth_longitude / birth_latitude，或提供 FateBridge 支持的 birth_place 以补全坐标",
            "birth_longitude" if lon is None else "birth_latitude",
        )


class _AstroBirthRequestFields(RequiredBirthLocationMixin, _AstroBirthBaseFields):
    """Base birth fields accepting coordinates or a supported birth_place (excluding birth_hour)."""

    birth_second: int | None = Field(default=None, ge=0, le=59, description="秒数0-59")
    birth_place: str | None = Field(default=None, description="Birth place (lazy)")
    birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="Lon"
    )
    birth_latitude: float | None = Field(default=None, ge=-90, le=90, description="Lat")

    def service_inputs(self) -> dict[str, object]:
        from fatebridge.core.astro.birth import resolve_astro_birth_request_inputs

        return resolve_astro_birth_request_inputs(
            self.model_dump(exclude={"gender", *_SHORTHAND_EXCLUDE}),
            allow_geocentric=_allow_geocentric(self),
        )


class AstroBirthRequest(_AstroBirthRequestFields):
    """Base birth request model accepting coordinates or a supported birth_place."""

    birth_hour: int = Field(ge=0, le=23, description="Birth hour (0-23)")
