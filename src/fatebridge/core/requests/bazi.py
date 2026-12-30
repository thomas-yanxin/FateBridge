"""Request contracts for bazi."""

from __future__ import annotations

from datetime import date
from typing import Annotated, ClassVar

from pydantic import (
    BaseModel,
    Field,
    PrivateAttr,
    StrictInt,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from fatebridge.core.requests.base import AnalysisDateFields, FateBridgeBaseRequest
from fatebridge.core.requests.birth import (
    BaziClockRequest,
    BirthDateShorthandMixin,
    BirthTimeShorthandMixin,
    BirthTimeWindowMixin,
    OptionalUnknownBirthHour,
    OptionalUnknownBirthHourMixin,
    _expand_prefixed_birth_time,
    _strip_fields,
)
from fatebridge.utils.data import SEXAGENARY_INDEX
from fatebridge.utils.errors import ParameterError

LITERAL_PILLAR_PATTERN = "^[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥]$"
_Pillar = Annotated[
    str, Field(min_length=2, max_length=2, pattern=LITERAL_PILLAR_PATTERN)
]
_Year1900 = Annotated[int, Field(ge=1900, le=2100)]
_Month = Annotated[int, Field(ge=1, le=12)]
_Day = Annotated[int, Field(ge=1, le=31)]
_OptMinute = Annotated[int | None, Field(ge=0, le=59)]
_OptStrictSec = Annotated[StrictInt | None, Field(ge=0, le=59)]


def _err(code: str, msg: str, path: str) -> PydanticCustomError:
    return PydanticCustomError(code, msg, {"path": path})


def _validate_zodiac_clock(model: BaseModel, prefix: str = "") -> None:
    p = f"{prefix}birth_"
    unknown: bool = getattr(model, f"{p}time_unknown")
    hour, minute, second = (
        getattr(model, f"{p}hour"),
        getattr(model, f"{p}minute"),
        getattr(model, f"{p}second"),
    )
    utc_offset: str | None = getattr(model, f"{p}utc_offset")
    if unknown and (hour is not None or minute is not None or second is not None):
        raise _err(
            "conflicting_unknown_birth_time",
            f"{p}time_unknown=True 时不能同时提供 {p}hour / {p}minute / {p}second",
            f"{p}hour",
        )
    if hour is None and (minute is not None or second is not None):
        raise _err(
            "orphan_birth_minute",
            f"提供 {p}minute 或 {p}second 时必须同时提供 {p}hour",
            f"{p}hour",
        )
    if second is not None and minute is None:
        raise _err(
            "birth_second_requires_minute",
            f"{p}second 需要显式提供 {p}minute",
            f"{p}minute",
        )
    if utc_offset is not None:
        from fatebridge.utils.civil_clock import parse_explicit_utc_offset

        try:
            parse_explicit_utc_offset(utc_offset, f"{p}utc_offset")
        except ParameterError as exc:
            raise _err(
                "invalid_utc_offset", f"无效 UTC 偏移：{utc_offset}", f"{p}utc_offset"
            ) from exc


class BaziSourceCompareRequest(FateBridgeBaseRequest):
    """Retain literal text even when modern calendar checks disagree."""

    year_pillar: _Pillar = Field(
        description="原样年柱，天干与地支各一字；不推造出生日期"
    )
    month_pillar: _Pillar = Field(
        description="原样月柱；现代起月干关系另行核对，不擅改录文"
    )
    day_pillar: _Pillar = Field(description="原样日柱，天干与地支各一字")
    hour_pillar: _Pillar = Field(
        description="原样时柱，必须已经明确。按日干另行核对，不推造出生时间。"
    )

    @field_validator("year_pillar", "month_pillar", "day_pillar", "hour_pillar")
    @classmethod
    def _validate_sixty_jiazi(cls, value: str) -> str:
        if value not in SEXAGENARY_INDEX:
            raise ValueError(
                f"无效干支组合「{value}」：须符合六十甲子阴阳配对（阳干配阳支、阴干配阴支）。"
            )
        return value


class BaziBirthRequest(
    BirthTimeWindowMixin,
    OptionalUnknownBirthHourMixin,
    AnalysisDateFields,
    BaziClockRequest,
):
    """Request model for standalone BaZi birth output."""

    birth_hour: OptionalUnknownBirthHour = None


class ChineseZodiacRequest(
    BirthTimeShorthandMixin, BirthDateShorthandMixin, FateBridgeBaseRequest
):
    """Request model for dual-boundary Chinese zodiac (立春 vs 农历正月初一), 太岁 and pair relations."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "birth_time_unknown=true requires omitting birth_hour and birth_minute",
        "person2_birth_year, person2_birth_month, and person2_birth_day must be provided all-or-none",
    )

    birth_year: _Year1900 = Field(description="出生公历年份（1900–2100）")
    birth_month: _Month = Field(description="出生公历月份（1–12）")
    birth_day: _Day = Field(description="出生公历日期（1–31）")
    birth_hour: OptionalUnknownBirthHour = None
    birth_minute: _OptMinute = Field(default=None, description="出生分钟（0–59，可选）")
    birth_second: _OptStrictSec = Field(
        default=None, description="出生秒数（0–59，可选）"
    )
    birth_time_unknown: bool = Field(
        default=False,
        description="明确声明出生时刻未知；若生于立春当日将返回双候选与 status='partial'",
    )
    birth_timezone: str = Field(
        default="Asia/Shanghai", description="出生时区（默认 Asia/Shanghai）"
    )
    birth_utc_offset: str | None = Field(
        default=None, description="可选出生民用 UTC 偏移（用于消歧夏令时重复钟时）"
    )
    analysis_year: _Year1900 | None = Field(
        default=None,
        description="可选分析年份，用于计算值/冲/刑/害/破太岁与合太岁结构关系",
    )
    person2_birth_year: _Year1900 | None = Field(
        default=None, description="可选第二人出生年份"
    )
    person2_birth_month: _Month | None = Field(
        default=None, description="可选第二人出生月份"
    )
    person2_birth_day: _Day | None = Field(
        default=None, description="可选第二人出生日期"
    )
    person2_birth_hour: OptionalUnknownBirthHour = None
    person2_birth_minute: _OptMinute = Field(
        default=None, description="可选第二人出生分钟"
    )
    person2_birth_second: _OptStrictSec = Field(
        default=None, description="可选第二人出生秒数"
    )
    person2_birth_time_unknown: bool = Field(
        default=False, description="可选声明第二人出生时刻未知"
    )
    person2_birth_timezone: str | None = Field(
        default=None, description="可选第二人出生时区"
    )
    person2_birth_utc_offset: str | None = Field(
        default=None, description="可选第二人出生 UTC 偏移"
    )
    person2_birth_time: str | None = Field(
        default=None,
        description="可选第二人出生时刻简写 HH:MM（自动补全 person2_birth_hour/minute）",
    )

    _birth_lunar_explicit: bool = PrivateAttr(default=False)
    _person2_lunar_explicit: bool = PrivateAttr(default=False)

    @model_validator(mode="before")
    @classmethod
    def _expand_person2_birth_time(cls, data: object) -> object:
        return _expand_prefixed_birth_time(
            data, prefix="person2_", allow_second_field=True
        )

    def service_inputs(self) -> dict[str, object]:
        out = _strip_fields(super().service_inputs(), "person2_birth_time")
        if self.birth_calendar == "lunar" or self._birth_lunar_explicit:
            out["birth_lunar_explicit"] = True
        if self._person2_lunar_explicit:
            out["person2_birth_lunar_explicit"] = True
        return out

    @model_validator(mode="after")
    def _validate_zodiac_request(self) -> "ChineseZodiacRequest":
        date(self.birth_year, self.birth_month, self.birth_day)
        _validate_zodiac_clock(self, "")
        _validate_zodiac_clock(self, "person2_")
        p2 = (
            ("person2_birth_year", self.person2_birth_year),
            ("person2_birth_month", self.person2_birth_month),
            ("person2_birth_day", self.person2_birth_day),
        )
        missing = [k for k, v in p2 if v is None]
        if 0 < len(missing) < 3:
            raise _err(
                "incomplete_person2_birth_date",
                "person2_birth_year/month/day 必须同时提供或同时省略",
                missing[0],
            )
        if not missing:
            assert (
                self.person2_birth_year is not None
                and self.person2_birth_month is not None
                and self.person2_birth_day is not None
            )
            date(
                self.person2_birth_year,
                self.person2_birth_month,
                self.person2_birth_day,
            )
        return self
