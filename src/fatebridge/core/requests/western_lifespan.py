"""Request contracts for western lifespan."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from fatebridge.core.requests.base import (
    AnalysisDateFields,
    AstroHouseValidatorMixin,
    TimeWindowMixin,
    WesternChartSystemFields,
)
from fatebridge.core.requests.birth import AstroBirthRequest

ClassicalPlanet = Literal[
    "Sun", "Moon", "Mercury", "Venus", "Mars", "Jupiter", "Saturn"
]


class AstroLifespanRequest(
    AstroHouseValidatorMixin,
    WesternChartSystemFields,
    AstroBirthRequest,
):
    """Shared base for western *lifespan* techniques cast from a single natal chart."""


class AstroTimedLifespanRequest(TimeWindowMixin, AstroLifespanRequest):
    """Shared base for time-indexed western lifespan techniques supporting window filtering."""


class AstroHarmonicRequest(AstroLifespanRequest):
    """Request model for the 调波盘 (harmonic chart) tool."""

    harmonic: int = Field(
        default=9,
        ge=1,
        le=360,
        description="Harmonic number H (1-360); natal longitudes are multiplied by H mod 360",
    )
    orb: float = Field(
        default=2.0,
        ge=0,
        le=15,
        description="Conjunction orb in degrees for detecting 同频合相 (harmonic conjunctions)",
    )


class AstroPlanetaryAgesRequest(AnalysisDateFields, AstroLifespanRequest):
    """Request model for the 行星年龄 (Ptolemy seven ages) tool."""


class AstroTriplicityRulersRequest(AstroLifespanRequest):
    """Request model for the 三分主星推运 (triplicity rulers) tool."""

    lifespan: float = Field(
        default=75.0,
        gt=0,
        le=200,
        description="Nominal lifespan (years) the stages divide — a dividing convention, not a prediction",
    )
    division: Literal["thirds", "halves"] = Field(
        default="thirds",
        description="Stage split: 'thirds' (three equal stages) or 'halves' (main/secondary halves + participating throughout)",
    )


class AstroLunationPhaseRequest(AstroTimedLifespanRequest):
    """Actual postbirth ephemeris phases under the shared day/year clock."""

    max_age_years: float = Field(
        default=90.0,
        gt=0,
        le=200,
        description=(
            "Upper symbolic age bound: one nominal UTC day after birth per year; "
            "actual Sun/Moon ephemeris crossings, strictly after birth through "
            "the inclusive bound. Uses the shared fixed-year progression clock."
        ),
    )


class AstroDistributionsRequest(AstroTimedLifespanRequest):
    """Request model for the 界推运 / 分配法 (distributions) tool."""

    time_key: Literal["Ptolemy", "Naibod"] = Field(
        default="Ptolemy",
        description="Time key for directing the Ascendant: Ptolemy (1°/yr) or Naibod",
    )
    max_age_years: float = Field(
        default=90.0,
        gt=0,
        le=200,
        description="Upper age bound (years) for the distribution timeline",
    )


class AstroBalbillusRequest(AstroTimedLifespanRequest):
    """Request model for the Balbillus 129年系统 tool."""

    start_planet: ClassicalPlanet = Field(
        default="Sun",
        description="Starting planet for the period chain (Sun/Moon/Mercury/Venus/Mars/Jupiter/Saturn)",
    )
    mode: Literal["nearest", "forward"] = Field(
        default="nearest",
        description="Continuous exaltation-distance reading: nearest angular distance or forward from exaltation to natal longitude; proportional small-year reduction without fitted offsets. Historical degree conventions and the complete procedure remain unadjudicated.",
    )
    max_age_years: float = Field(
        default=120.0,
        gt=0,
        le=200,
        description="Upper age bound (years) for the period table",
    )


class AstroKeypointsRequest(AstroTimedLifespanRequest):
    """Request model for the 数字相位推运 (120-year keypoints) tool."""

    release_mode: Literal["soul", "body"] = Field(
        default="soul",
        description="Release point: 'soul' (from the Moon) or 'body' (from the Ascendant)",
    )
    max_age_years: int = Field(
        default=120,
        ge=1,
        le=120,
        description="Upper age bound (years, capped at 120) for the activation timeline",
    )


class AstroYearSystem129Request(AstroTimedLifespanRequest):
    """Request model for the 129年系统 tool."""

    start_planet: ClassicalPlanet = Field(
        default="Sun",
        description="Starting planet for the small-year rotation (Sun/Moon/Mercury/Venus/Mars/Jupiter/Saturn)",
    )
    max_age_years: float = Field(
        default=129.0,
        gt=0,
        le=200,
        description="Upper age bound (years) for the rotation timeline",
    )


class AstroPlanetaryArcRequest(AnalysisDateFields, AstroTimedLifespanRequest):
    """Request model for the 行星弧方向 (planetary arc directions) tool."""

    arc_source: ClassicalPlanet | Literal["Ascendant", "Medium_Coeli"] = Field(
        default="Moon",
        description="Body whose secondary-progressed arc directs the whole chart (default Moon)",
    )
    orb: float = Field(
        default=1.0,
        ge=0,
        le=15,
        description="Aspect orb in degrees for directed-to-natal hits",
    )
    max_hits: int | None = Field(
        default=None,
        ge=1,
        le=500,
        description="Optional cap on returned aspect hits (default None returns all hits within orb).",
    )


class AstroPersianDirectedRequest(AstroTimedLifespanRequest):
    """Request model for the 波斯向运 (Persian Directed) tool."""

    max_age_years: float = Field(
        default=90.0,
        gt=0,
        le=200,
        description="Upper age bound (years) for the symbolic 1°/year hit list",
    )
    limit: int | None = Field(
        default=120,
        ge=1,
        le=2000,
        description="Maximum hits returned in chronological order (default 120; null returns all hits up to max_age_years).",
    )


class AstroAgePointRequest(AstroTimedLifespanRequest):
    """Request model for the 年龄推进点 (Age Point / Huber) tool.

    Huber's Age Point is defined on Koch houses, so the tool always casts Koch
    regardless of house_system; the inherited field is accepted but ignored.
    """

    max_age_years: float = Field(
        default=72.0,
        gt=0,
        le=200,
        description="Upper age bound (years); one full Age Point cycle is 72 years",
    )


class AstroVedicProgRequest(AnalysisDateFields, AstroTimedLifespanRequest):
    """Request model for the 恒星推运 (Vedic sidereal secondary progression) tool.

    The technique is read sidereally, so the tool always casts Sidereal regardless
    of zodiac_type; the inherited field is accepted but ignored.
    """

    orb: float = Field(
        default=1.5,
        ge=0,
        le=15,
        description="Aspect orb (degrees) for progressed→natal hits",
    )
    max_hits: int | None = Field(
        default=None,
        ge=1,
        le=500,
        description="Optional cap on returned aspect hits (default None returns all hits within orb).",
    )


class AstroJaynesProgRequest(AnalysisDateFields, AstroTimedLifespanRequest):
    """Request model for the 赤纬推运 (Jayne declination progression) tool."""

    orb: float = Field(
        default=1.0, ge=0, le=5, description="Declination orb (degrees) for parallels"
    )
