"""Shared request field mixins, description constants, and declarative place resolution.

Eliminates repeated clock, date, location, and pair-birth field declarations across
`core/requests/*.py` while preserving exact JSON Schema property names, bounds,
defaults, and error semantics. Zero explicit `Any` (enforced by architecture ratchet).
"""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, Field, StrictInt, model_validator

from fatebridge.core.requests.base import apply_place_location

DESC_BIRTH_YEAR = "Birth year (Gregorian)"
DESC_BIRTH_MONTH = "Birth month (1-12)"
DESC_BIRTH_DAY = "Birth day (1-31)"
DESC_BIRTH_HOUR = "Birth hour (0-23)"
DESC_BIRTH_MINUTE = "Birth minute (0-59)"
DESC_BIRTH_SECOND = "Optional birth second (0-59)"
DESC_BIRTH_TIMEZONE = (
    "Birth timezone (IANA name or UTC offset; auto-resolved when birth_place is given)"
)
DESC_BIRTH_UTC_OFFSET = (
    "Optional confirmed birth UTC offset ±HH:MM[:SS]. With an IANA zone, verifies "
    "or selects the occurrence of a repeated birth clock while retaining regional "
    "rules for later boundaries. Never infer an unknown offset; cannot make a "
    "nonexistent local time valid or replace birth-record precision."
)
DESC_BIRTH_PLACE = "出生城市/地点名称（支持离线地名库自动补全 birth_longitude / birth_latitude / birth_timezone）"
DESC_BIRTH_LON = "Birth longitude (-180 to 180)"
DESC_BIRTH_LAT = "Birth latitude (-90 to 90)"
DESC_USE_TRUE_SOLAR = (
    "Apply true solar time correction using birth longitude before calculation."
)
DESC_HIGH_LAT_FALLBACK = (
    "Fallback when the requested quadrant houses cannot be computed: "
    "error (default), porphyry, or whole_sign."
)
DESC_ANALYSIS_YEAR = "Analysis year (Gregorian)"
DESC_ANALYSIS_MONTH = "Analysis month (1-12)"
DESC_ANALYSIS_DAY = "Analysis day (1-31)"
DESC_ANALYSIS_HOUR = "Analysis hour (0-23)"
DESC_ANALYSIS_MINUTE = "Analysis minute (0-59)"
DESC_ANALYSIS_SECOND = "Optional analysis second (0-59)"
DESC_ANALYSIS_TIMEZONE = "Civil-clock timezone (IANA name or UTC offset)"
DESC_ANALYSIS_UTC_OFFSET = (
    "Optional explicit UTC offset ±HH:MM[:SS] verified jointly with analysis_timezone."
)
DESC_ANALYSIS_PLACE = "分析地点名称（支持离线地名库自动补全 analysis_longitude / analysis_latitude / analysis_timezone）"
DESC_ANALYSIS_LON = "Analysis longitude (-180 to 180)"
DESC_ANALYSIS_LAT = "Analysis latitude (-90 to 90)"

HighLatFallback = Literal["error", "porphyry", "whole_sign"]


class PlaceResolutionMixin(BaseModel):
    """Declaratively resolve `(place, lon, lat, tz)` tuples on validation."""

    _place_specs: ClassVar[
        tuple[tuple[str, str | None, str | None, str | None], ...]
    ] = ()

    @model_validator(mode="after")
    def _resolve_declared_places(self) -> "PlaceResolutionMixin":
        for place_f, lon_f, lat_f, tz_f in self._place_specs:
            apply_place_location(
                self,
                place_field=place_f,
                lon_field=lon_f,
                lat_field=lat_f,
                tz_field=tz_f,
            )
        return self


class BirthDateFieldsMixin(BaseModel):
    """Required Gregorian birth date fields (`birth_year/month/day`)."""

    birth_year: int = Field(description=DESC_BIRTH_YEAR)
    birth_month: int = Field(ge=1, le=12, description=DESC_BIRTH_MONTH)
    birth_day: int = Field(ge=1, le=31, description=DESC_BIRTH_DAY)


class BirthClockFieldsMixin(BirthDateFieldsMixin):
    """Required Gregorian birth date + required hour + optional minute (default 0)."""

    birth_hour: int = Field(ge=0, le=23, description=DESC_BIRTH_HOUR)
    birth_minute: int = Field(default=0, ge=0, le=59, description=DESC_BIRTH_MINUTE)


class BirthClockWithSecondFieldsMixin(BirthClockFieldsMixin):
    """Required birth date/hour + optional minute and second (default 0)."""

    birth_second: int = Field(default=0, ge=0, le=59, description=DESC_BIRTH_SECOND)


class OptionalBirthClockFieldsMixin(BirthDateFieldsMixin):
    """Required birth date + optional hour/minute (for unknown-birth-time models)."""

    birth_hour: int | None = Field(
        default=None, ge=0, le=23, description=DESC_BIRTH_HOUR
    )
    birth_minute: int | None = Field(
        default=None, ge=0, le=59, description=DESC_BIRTH_MINUTE
    )


class BirthLocationFieldsMixin(BaseModel):
    """Optional birth place, coordinates, timezone, and UTC offset."""

    birth_place: str | None = Field(default=None, description=DESC_BIRTH_PLACE)
    birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description=DESC_BIRTH_LON
    )
    birth_latitude: float | None = Field(
        default=None, ge=-90, le=90, description=DESC_BIRTH_LAT
    )
    birth_timezone: str | None = Field(default=None, description=DESC_BIRTH_TIMEZONE)
    birth_utc_offset: str | None = Field(
        default=None, description=DESC_BIRTH_UTC_OFFSET
    )


class BirthTrueSolarFieldMixin(BaseModel):
    """Optional `use_true_solar_time` toggle defaulting to False."""

    use_true_solar_time: bool = Field(default=False, description=DESC_USE_TRUE_SOLAR)


class OptionalAnalysisFullClockFieldsMixin(BaseModel):
    """Optional analysis date, hour, minute, second, timezone, and UTC offset."""

    analysis_year: int | None = Field(default=None, description=DESC_ANALYSIS_YEAR)
    analysis_month: int | None = Field(
        default=None, ge=1, le=12, description=DESC_ANALYSIS_MONTH
    )
    analysis_day: int | None = Field(
        default=None, ge=1, le=31, description=DESC_ANALYSIS_DAY
    )
    analysis_hour: int | None = Field(
        default=None, ge=0, le=23, description=DESC_ANALYSIS_HOUR
    )
    analysis_minute: int | None = Field(
        default=None, ge=0, le=59, description=DESC_ANALYSIS_MINUTE
    )
    analysis_second: StrictInt | None = Field(
        default=None, ge=0, le=59, description=DESC_ANALYSIS_SECOND
    )
    analysis_timezone: str | None = Field(
        default=None, description=DESC_ANALYSIS_TIMEZONE
    )
    analysis_utc_offset: str | None = Field(
        default=None, description=DESC_ANALYSIS_UTC_OFFSET
    )


class OptionalAnalysisLocationFieldsMixin(BaseModel):
    """Optional analysis place, longitude, latitude, and timezone."""

    analysis_place: str | None = Field(default=None, description=DESC_ANALYSIS_PLACE)
    analysis_longitude: float | None = Field(
        default=None, ge=-180, le=180, description=DESC_ANALYSIS_LON
    )
    analysis_latitude: float | None = Field(
        default=None, ge=-90, le=90, description=DESC_ANALYSIS_LAT
    )
    analysis_timezone: str | None = Field(
        default=None, description=DESC_ANALYSIS_TIMEZONE
    )


class HighLatFallbackMixin(BaseModel):
    """Standard quadrant-house high-latitude fallback option."""

    high_latitude_fallback: HighLatFallback = Field(
        default="error", description=DESC_HIGH_LAT_FALLBACK
    )


class PairPerson1BirthFieldsMixin(BaseModel):
    """Required person1 birth date/clock + optional location/offset fields."""

    person1_birth_year: int = Field(description="Person 1 birth year")
    person1_birth_month: int = Field(
        ge=1, le=12, description="Person 1 birth month (1-12)"
    )
    person1_birth_day: int = Field(ge=1, le=31, description="Person 1 birth day (1-31)")
    person1_birth_hour: int | None = Field(
        default=None, ge=0, le=23, description="Person 1 birth hour (0-23)"
    )
    person1_birth_minute: int | None = Field(
        default=None, ge=0, le=59, description="Person 1 birth minute (0-59)"
    )
    person1_birth_second: int | None = Field(
        default=None, ge=0, le=59, description="Person 1 birth second (0-59)"
    )
    person1_birth_timezone: str | None = Field(
        default=None, description="Person 1 birth timezone (IANA or UTC offset)"
    )
    person1_birth_utc_offset: str | None = Field(
        default=None, description="Person 1 confirmed birth UTC offset ±HH:MM[:SS]"
    )
    person1_birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="Person 1 birth longitude"
    )
    person1_birth_latitude: float | None = Field(
        default=None, ge=-90, le=90, description="Person 1 birth latitude"
    )
    person1_birth_place: str | None = Field(
        default=None,
        description="第一人出生城市/地点名称（支持离线地名库自动补全经纬度与时区）",
    )


class PairPerson2BirthFieldsMixin(BaseModel):
    """Required person2 birth date/clock + optional location/offset fields."""

    person2_birth_year: int = Field(description="Person 2 birth year")
    person2_birth_month: int = Field(
        ge=1, le=12, description="Person 2 birth month (1-12)"
    )
    person2_birth_day: int = Field(ge=1, le=31, description="Person 2 birth day (1-31)")
    person2_birth_hour: int | None = Field(
        default=None, ge=0, le=23, description="Person 2 birth hour (0-23)"
    )
    person2_birth_minute: int | None = Field(
        default=None, ge=0, le=59, description="Person 2 birth minute (0-59)"
    )
    person2_birth_second: int | None = Field(
        default=None, ge=0, le=59, description="Person 2 birth second (0-59)"
    )
    person2_birth_timezone: str | None = Field(
        default=None, description="Person 2 birth timezone (IANA or UTC offset)"
    )
    person2_birth_utc_offset: str | None = Field(
        default=None, description="Person 2 confirmed birth UTC offset ±HH:MM[:SS]"
    )
    person2_birth_longitude: float | None = Field(
        default=None, ge=-180, le=180, description="Person 2 birth longitude"
    )
    person2_birth_latitude: float | None = Field(
        default=None, ge=-90, le=90, description="Person 2 birth latitude"
    )
    person2_birth_place: str | None = Field(
        default=None,
        description="第二人出生城市/地点名称（支持离线地名库自动补全经纬度与时区）",
    )
