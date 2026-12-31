"""Person input validation, gender normalization and civil birth datetime construction."""

from calendar import monthrange
from collections.abc import Mapping
from datetime import datetime
from typing import Literal

from pydantic import (
    BaseModel,
    Field,
    PrivateAttr,
    TypeAdapter,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError
from typing_extensions import TypedDict

from fatebridge.utils.civil_time import parse_strict_time_text
from fatebridge.utils.input_guards import StrictNumericBaseModel

MIN_PERSON_BIRTH_YEAR = 1900
MAX_PERSON_BIRTH_YEAR = 2100
_BIRTH_INT_ADAPTER: TypeAdapter[int] = TypeAdapter(int)


Gender = Literal["male", "female", "unknown"]
_GENDER_TO_ZH: dict[Gender, Literal["男", "女", "未知"]] = {
    "male": "男",
    "female": "女",
    "unknown": "未知",
}


XINJIANG_CLOCK_WARNING = "xinjiang_clock_assumed_beijing_time"


class BirthClockWarningsMixin(BaseModel):
    _input_warnings: tuple[str, ...] = PrivateAttr(default=())

    def model_post_init(self, context: object) -> None:
        super().model_post_init(context)
        supplied = self.model_fields_set
        for field in sorted(k for k in supplied if k.endswith("birth_place")):
            place = getattr(self, field)
            prefix = field.removesuffix("place")
            timezone_field = prefix + "timezone"
            if (
                getattr(self, prefix + "year", None) is None
                and getattr(self, prefix + "date", None) is None
            ):
                continue
            if (
                not place
                or place == "未提供"
                or (
                    timezone_field in supplied
                    and (getattr(self, timezone_field) or "").strip()
                )
                or (getattr(self, prefix + "utc_offset", None) or "").strip()
                or getattr(self, prefix + "clock_basis", "civil") != "civil"
            ):
                continue
            from fatebridge.utils.places import resolve_birth_place_context

            resolved = resolve_birth_place_context(place)
            if resolved.place_id and resolved.place_id.startswith("CN:65"):
                self._input_warnings += (
                    field.removesuffix("birth_place") + XINJIANG_CLOCK_WARNING,
                )


def canonical_gender(value: object, *, default: Gender = "unknown") -> Gender:
    """Validate gender strictly as canonical 'male' / 'female' / 'unknown'."""
    if value is None:
        return default
    if isinstance(value, str):
        if value == "male":
            return "male"
        if value == "female":
            return "female"
        if value == "unknown":
            return "unknown"
    raise ValueError(
        f"gender must be one of 'male', 'female', 'unknown'; got {value!r}"
    )


def gender_zh(
    value: object, *, default: Gender = "unknown"
) -> Literal["男", "女", "未知"]:
    """Validate canonical gender strictly and map to Chinese '男' / '女' / '未知'."""
    return _GENDER_TO_ZH[canonical_gender(value, default=default)]


def expand_prefixed_birth_time(
    data: object,
    *,
    prefix: str = "",
    allow_second_field: bool = True,
) -> object:
    """Expand a prefixed HH:MM[:SS] birth_time shorthand into numeric clock fields."""
    if not isinstance(data, Mapping):
        return data
    time_field = f"{prefix}birth_time"
    raw_time = data.get(time_field)
    if raw_time is None or not isinstance(raw_time, str):
        return data
    try:
        h, m, s = parse_strict_time_text(raw_time, allow_leap_second=True)
    except ValueError as exc:
        msg = str(exc)
        code = "invalid_birth_time_format" if "格式" in msg else "invalid_birth_time"
        raise PydanticCustomError(code, msg, {"path": time_field}) from exc
    has_second_part = raw_time.strip().count(":") == 2
    if has_second_part and s is not None and s > 0 and not allow_second_field:
        raise PydanticCustomError(
            "invalid_birth_time",
            f"该工具不支持秒级字段 {prefix}birth_second，仅支持 HH:MM。"
            "如处于换日或交节边界，请先核对前后两分钟的结果。",
            {"path": time_field},
        )
    updated = dict(data)
    parts: list[tuple[str, int]] = [("hour", h), ("minute", m)]
    if allow_second_field and has_second_part and s is not None:
        parts.append(("second", s))
    for component, expected in parts:
        field_name = f"{prefix}birth_{component}"
        existing = updated.get(field_name)
        if existing is None:
            updated[field_name] = expected
        elif not isinstance(existing, bool):
            coerced_existing: int | None = None
            if isinstance(existing, int):
                coerced_existing = existing
            else:
                try:
                    coerced_existing = _BIRTH_INT_ADAPTER.validate_python(existing)
                except ValidationError:
                    coerced_existing = None
            if coerced_existing is not None and coerced_existing != expected:
                raise PydanticCustomError(
                    "conflicting_birth_time",
                    f"{time_field} 与 {field_name} 不一致",
                    {"path": time_field},
                )
    return updated


class _BirthClockComponents(TypedDict, total=False):
    birth_minute: int
    birth_second: int


class PersonInfo(StrictNumericBaseModel):
    """个人信息模型"""

    name: str | None = Field(default="未提供", description="姓名（可选）")
    birth_year: int = Field(
        ge=MIN_PERSON_BIRTH_YEAR,
        le=MAX_PERSON_BIRTH_YEAR,
        description="出生年份，如2000",
    )
    birth_month: int = Field(ge=1, le=12, description="出生月份 1-12")
    birth_day: int = Field(ge=1, le=31, description="出生日期 1-31")
    birth_hour: int | None = Field(
        default=None, ge=0, le=23, description="出生时辰 0-23"
    )
    birth_time_unknown: bool = Field(
        default=False,
        description="明确声明出生时辰未知；仅在为 true 时允许省略 birth_hour",
    )
    birth_minute: int = Field(default=0, ge=0, le=59, description="出生分钟 0-59")
    birth_second: int | None = Field(
        default=None,
        ge=0,
        le=59,
        strict=True,
        description="已知出生秒数；None表示未提供，不认证出生记录精度",
    )
    gender: Gender | None = Field(
        default="unknown", description="性别（可选：male / female / unknown）"
    )
    birth_place: str | None = Field(default="未提供", description="出生地（可选）")
    birth_timezone: str | None = Field(
        default=None, description="出生时区（IANA 名称或 UTC 偏移）"
    )
    birth_utc_offset: str | None = Field(
        default=None,
        strict=True,
        description="已确认民用UTC偏移±HH:MM[:SS]，须匹配出生钟时的时区规则",
    )
    birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="出生地经度（可选）"
    )
    use_true_solar_time: bool = Field(default=False, description="是否启用真太阳时修正")
    true_solar_explicit: bool = Field(
        default=True,
        description=(
            "调用方是否「显式」要求了真太阳时（用于缺经度时的失败策略）。True=显式："
            "缺经度则报错(fail-loud)；False=默认值：缺经度则降级为钟表时间并附 advisory。"
            "请求层据 model_fields_set 注入；直接构造默认按显式处理。"
        ),
    )

    @field_validator("birth_day")
    @classmethod
    def validate_birth_day(cls, v: int, info: ValidationInfo) -> int:
        """验证日期是否有效"""
        month = info.data.get("birth_month")
        year = info.data.get("birth_year")

        if month and year:
            max_day = monthrange(year, month)[1]
            if v > max_day:
                raise ValueError(
                    f"无效的日期: {year}年{month}月{v}日 " f"(该月只有{max_day}天)"
                )
        return v

    @model_validator(mode="after")
    def seconds_require_minute(self) -> "PersonInfo":
        if self.birth_time_unknown:
            if (
                self.birth_hour is not None
                or "birth_minute" in self.model_fields_set
                or self.birth_second is not None
            ):
                raise ValueError(
                    "birth_time_unknown=True 时不能同时提供 birth_hour/birth_minute/birth_second"
                )
        else:
            if self.birth_hour is None:
                raise ValueError(
                    "缺少出生时辰 birth_hour；如确实未知请显式设置 birth_time_unknown=True"
                )
            if (
                self.birth_second is not None
                and "birth_minute" not in self.model_fields_set
            ):
                raise ValueError(
                    "birth_second需要显式提供birth_minute；不能替未知分钟填0"
                )
        return self


def create_person_info(
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int | None = None,
    name: str | None = "未提供",
    gender: Gender | None = "unknown",
    birth_place: str | None = "未提供",
    *,
    birth_time_unknown: bool = False,
    birth_minute: int | None = None,
    birth_second: int | None = None,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    birth_longitude: float | None = None,
    use_true_solar_time: bool = False,
    true_solar_explicit: bool = True,
) -> PersonInfo:
    """创建PersonInfo对象的工具函数

    Args:
        birth_year: 出生年份
        birth_month: 出生月份
        birth_day: 出生日期
        birth_hour: 出生时辰
        name: 姓名
        gender: 性别
        birth_place: 出生地
        birth_minute: 出生分钟
        birth_second: 已知出生秒数，未知为None；提供秒时须提供分钟
        birth_timezone: 出生时区
        birth_utc_offset: 已确认的民用UTC偏移，用于校验与重复钟时消歧
        birth_longitude: 出生地经度
        use_true_solar_time: 是否启用真太阳时修正

    Returns:
        PersonInfo对象
    """
    clock: _BirthClockComponents = {}
    if birth_minute is not None:
        clock["birth_minute"] = birth_minute
    if birth_second is not None:
        clock["birth_second"] = birth_second
    return PersonInfo(
        name=name,
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_time_unknown=birth_time_unknown,
        gender=gender,
        birth_place=birth_place,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_longitude=birth_longitude,
        use_true_solar_time=use_true_solar_time,
        true_solar_explicit=true_solar_explicit,
        **clock,
    )


def create_birth_datetime(
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_minute: int = 0,
    birth_second: int = 0,
) -> datetime:
    """创建出生时间datetime对象的工具函数

    Args:
        birth_year: 出生年份
        birth_month: 出生月份
        birth_day: 出生日期
        birth_hour: 出生时辰
        birth_minute: 出生分钟
        birth_second: 用于确定性运算的秒数；省略分量的默认规则由输入回执声明

    Returns:
        datetime对象

    Raises:
        ValueError: 如果日期无效
    """
    return datetime(
        birth_year, birth_month, birth_day, birth_hour, birth_minute, birth_second
    )
