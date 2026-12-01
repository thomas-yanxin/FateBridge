"""Request contracts for calendar."""

from __future__ import annotations

from pydantic import Field, field_validator, model_validator

from fatebridge.core.requests.base import (
    FateBridgeBaseRequest,
    RequiredAnalysisClockFields,
    apply_place_location,
)
from fatebridge.utils.birth_input import Gender
from fatebridge.utils.coordinates import parse_geo_coordinate


class JieqiYearRequest(FateBridgeBaseRequest):
    """Request model for annual jieqi helper output."""

    analysis_year: int = Field(description="Target year, e.g. 2028")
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
    gender: Gender | None = Field(
        default=None,
        description=(
            "性别（可选，仅作元数据透传回显，不参与农历/节气/干支计算）。"
            "规范值：male / female / unknown；省略则不回显。"
        ),
    )
    time_alg: int = Field(
        default=0,
        ge=0,
        le=1,
        description="Time algorithm: 0=true solar time (requires analysis_longitude), 1=direct clock time",
    )
    ad: int = Field(
        default=1,
        description="Common era flag; offline nongli conversion supports ad=1 only within 1900-01-01 to 2100-12-31",
    )

    @field_validator("analysis_latitude", mode="before")
    @classmethod
    def _parse_analysis_latitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="latitude")

    @field_validator("analysis_longitude", mode="before")
    @classmethod
    def _parse_analysis_longitude(cls, value: object) -> float | None:
        return parse_geo_coordinate(value, axis="longitude")
