"""Request contracts for bazi."""

from __future__ import annotations

from pydantic import Field, field_validator

from fatebridge.core.requests.base import AnalysisDateFields, FateBridgeBaseRequest
from fatebridge.core.requests.birth import (
    OPTIONAL_UNKNOWN_BIRTH_HOUR_FIELD,
    BaziClockRequest,
    OptionalUnknownBirthHourMixin,
)
from fatebridge.utils.data import SEXAGENARY_INDEX

LITERAL_PILLAR_PATTERN = "^[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥]$"


class BaziSourceCompareRequest(FateBridgeBaseRequest):
    """Retain literal text even when modern calendar checks disagree."""

    year_pillar: str = Field(
        min_length=2,
        max_length=2,
        pattern=LITERAL_PILLAR_PATTERN,
        description="原样年柱，天干与地支各一字；不推造出生日期",
    )
    month_pillar: str = Field(
        min_length=2,
        max_length=2,
        pattern=LITERAL_PILLAR_PATTERN,
        description="原样月柱；现代起月干关系另行核对，不擅改录文",
    )
    day_pillar: str = Field(
        min_length=2,
        max_length=2,
        pattern=LITERAL_PILLAR_PATTERN,
        description="原样日柱，天干与地支各一字",
    )
    hour_pillar: str = Field(
        min_length=2,
        max_length=2,
        pattern=LITERAL_PILLAR_PATTERN,
        description="原样时柱；必须已经明确，不能猜生时或套示例",
    )

    @field_validator("year_pillar", "month_pillar", "day_pillar", "hour_pillar")
    @classmethod
    def _validate_sixty_jiazi(cls, value: str) -> str:
        if value not in SEXAGENARY_INDEX:
            raise ValueError(
                f"无效干支组合「{value}」：须符合六十甲子阴阳配对（阳干配阳支、阴干配阴支）。"
            )
        return value


class BaziOverviewRequest(OptionalUnknownBirthHourMixin, BaziClockRequest):
    """Request model for BaZi overview (supports explicit birth_time_unknown=True 3-pillar mode)."""

    birth_hour: int | None = OPTIONAL_UNKNOWN_BIRTH_HOUR_FIELD  # type: ignore[assignment]


class BaziBirthRequest(
    OptionalUnknownBirthHourMixin, AnalysisDateFields, BaziClockRequest
):
    """Request model for standalone BaZi birth output."""

    birth_hour: int | None = OPTIONAL_UNKNOWN_BIRTH_HOUR_FIELD  # type: ignore[assignment]
