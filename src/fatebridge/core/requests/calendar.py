"""Request contracts for calendar."""

from __future__ import annotations

from pydantic import Field, field_validator, model_validator

from fatebridge.core.requests.base import (
    FateBridgeBaseRequest,
    RequiredAnalysisClockFields,
    apply_place_location,
)
from fatebridge.utils.coordinates import parse_geo_coordinate


class JieqiYearRequest(FateBridgeBaseRequest):
    """Request model for annual jieqi helper output."""

    analysis_year: int = Field(
        ge=1, le=9999, description="Target year in 1..9999, e.g. 2028"
    )
    analysis_timezone: str | None = Field(
        default="Asia/Shanghai",
        description="Timezone spec (IANA name or UTC offset, e.g. Asia/Shanghai or +08:00)",
    )
    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Latitude in decimal degrees (e.g. 31.23)",
    )
    analysis_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="Longitude in decimal degrees (e.g. 121.47)",
    )
    analysis_place: str | None = Field(
        default=None,
        description="地点名称（支持离线地名库自动补全 analysis_longitude / analysis_latitude / analysis_timezone）",
    )
    jieqis: list[str] = Field(
        default_factory=list, description="Optional focused jieqi names"
    )

    @field_validator("analysis_latitude", mode="before")
    @classmethod
    def _parse_analysis_latitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="latitude")

    @field_validator("analysis_longitude", mode="before")
    @classmethod
    def _parse_analysis_longitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="longitude")

    @model_validator(mode="after")
    def _resolve_analysis_place(self) -> "JieqiYearRequest":
        apply_place_location(
            self,
            place_field="analysis_place",
            lon_field="analysis_longitude",
            lat_field="analysis_latitude",
            tz_field="analysis_timezone",
        )
        return self

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"analysis_place"})


class NongliTimeRequest(RequiredAnalysisClockFields, FateBridgeBaseRequest):
    """Request model for nongli-time helper output."""

    analysis_timezone: str | None = Field(
        default="Asia/Shanghai",
        description="Timezone spec (IANA name or UTC offset, e.g. Asia/Shanghai or +08:00)",
    )
    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Analysis latitude in decimal degrees (e.g. 31.23)",
    )
    use_true_solar_time: bool = Field(
        default=True,
        description="是否按分析经度折算真太阳时（True=真太阳时，False=直接地方时；未提供经度时自动使用直接时间）",
    )

    @field_validator("analysis_latitude", mode="before")
    @classmethod
    def _parse_analysis_latitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="latitude")

    @field_validator("analysis_longitude", mode="before")
    @classmethod
    def _parse_analysis_longitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="longitude")
