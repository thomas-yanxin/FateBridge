"""Request contracts for western lifespan."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field, field_validator

from fatebridge.core.requests.base import (
    AnalysisDateFields,
    AstroHouseValidatorMixin,
    WesternChartSystemFields,
)
from fatebridge.core.requests.birth import AstroBirthRequest
from fatebridge.core.time_window import TimeWindowMixin, WindowPolicy
from fatebridge.utils.astro_vocab import ClassicalPlanet, ZodiacType
from fatebridge.utils.house_systems import (
    TWELVE_HOUSE_SYSTEM_NOTE,
    HouseSystem,
    normalize_zodiac_type,
)


class AstroLifespanRequest(
    AstroHouseValidatorMixin,
    WesternChartSystemFields,
    AstroBirthRequest,
):
    """Shared base for western *lifespan* techniques cast from a single natal chart."""


class AstroTimedLifespanRequest(TimeWindowMixin, AstroLifespanRequest):
    """Shared base for time-indexed western lifespan techniques supporting window filtering."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=120,
        default_span_days=1826,
    )


class AstroHarmonicRequest(AstroLifespanRequest):
    """Request model for the 调波盘 (harmonic chart) tool."""

    harmonic: int = Field(
        default=9,
        ge=1,
        le=360,
        description="Harmonic number H (1-360); natal longitudes are multiplied by H mod 360",
    )
    orb_limit: float = Field(
        default=2.0,
        ge=0,
        le=15,
        description="Conjunction orb limit in degrees for detecting 同频合相 (harmonic conjunctions)",
    )


class AstroPlanetaryAgesRequest(AnalysisDateFields, AstroLifespanRequest):
    """Request model for the 行星年龄 (Ptolemy seven ages) tool."""


class AstroTriplicityRulersRequest(AstroLifespanRequest):
    """Request model for the 三分主星推运 (triplicity rulers) tool."""

    max_age_years: float = Field(
        default=75.0,
        gt=0,
        le=200,
        description="Nominal lifespan upper age bound (years) used to divide the triplicity stages",
    )
    division: Literal["thirds", "halves"] = Field(
        default="thirds",
        description="Stage split: 'thirds' (three equal stages) or 'halves' (main/secondary halves + participating throughout)",
    )


class AstroLunationPhaseRequest(AstroTimedLifespanRequest):
    """Actual postbirth ephemeris phases under the shared day/year clock."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=120,
        default_span_days=1826,
        unomit_paths=("phase_ingresses",),
    )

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

    time_key: Literal["ptolemy", "naibod"] = Field(
        default="ptolemy",
        description="Time key for directing the Ascendant: ptolemy (1°/yr) or naibod",
    )
    max_age_years: float = Field(
        default=90.0,
        gt=0,
        le=200,
        description="Upper age bound (years) for the distribution timeline",
    )


class AstroBalbillusRequest(AstroTimedLifespanRequest):
    """Request model for the Balbillus 129年系统 tool."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=120,
        default_span_days=1826,
        unomit_paths=("periods.*.subperiods",),
    )

    start_planet: ClassicalPlanet = Field(
        default="sun",
        description="Starting planet for the period chain (sun/moon/mercury/venus/mars/jupiter/saturn)",
    )
    mode: Literal["nearest", "forward"] = Field(
        default="nearest",
        description="Continuous exaltation-distance reading: nearest angular distance or forward from exaltation to natal longitude; proportional small-year reduction without fitted offsets.",
    )
    max_age_years: float = Field(
        default=120.0,
        gt=0,
        le=200,
        description="Upper age bound (years) for the period table",
    )


class AstroKeypointsRequest(AstroTimedLifespanRequest):
    """Request model for the 数字相位推运 (120-year keypoints) tool."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=120,
        default_span_days=1826,
        unomit_paths=("activations",),
    )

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
        default="sun",
        description="Starting planet for the small-year rotation (sun/moon/mercury/venus/mars/jupiter/saturn)",
    )
    max_age_years: float = Field(
        default=129.0,
        gt=0,
        le=200,
        description="Upper age bound (years) for the rotation timeline",
    )


class AstroPlanetaryArcRequest(AnalysisDateFields, AstroTimedLifespanRequest):
    """Request model for the 行星弧方向 (planetary arc directions) tool."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=20,
        default_span_days=1826,
    )

    arc_source: ClassicalPlanet | Literal["ascendant", "midheaven"] = Field(
        default="moon",
        description="Body whose secondary-progressed arc directs the whole chart (default moon)",
    )
    orb_limit: float = Field(
        default=1.0,
        ge=0,
        le=15,
        description="Aspect orb limit in degrees for directed-to-natal aspects",
    )
    max_hits: int | None = Field(
        default=None,
        ge=1,
        le=500,
        description="Optional cap on returned aspect hits (default None returns all hits within orb_limit).",
    )


class AstroPersianDirectedRequest(AstroTimedLifespanRequest):
    """Request model for the 波斯向运 (Persian Directed) tool."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=120,
        default_span_days=1826,
        unomit_paths=("aspects",),
    )

    max_age_years: float = Field(
        default=90.0,
        gt=0,
        le=200,
        description="Upper age bound (years) for the symbolic 1°/year aspect list",
    )
    max_hits: int | None = Field(
        default=None,
        ge=1,
        le=2000,
        description="Optional cap on returned aspect hits in chronological order (default None returns all hits up to max_age_years).",
    )


class AstroAgePointRequest(TimeWindowMixin, AstroBirthRequest):
    """Request model for the 年龄推进点 (Age Point / Huber) tool (fixed Koch houses)."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=72,
        max_items=50,
        default_span_days=1826,
        unomit_paths=("points",),
    )

    zodiac_type: ZodiacType = Field(
        default="tropical", description="Zodiac type: tropical or sidereal"
    )
    max_age_years: float = Field(
        default=72.0,
        gt=0,
        le=200,
        description="Upper age bound (years); one full Age Point cycle is 72 years",
    )

    @field_validator("zodiac_type", mode="before")
    @classmethod
    def _normalize_zodiac_type(cls, value: object) -> object:
        return normalize_zodiac_type(value)


class AstroVedicProgRequest(
    TimeWindowMixin,
    AnalysisDateFields,
    AstroHouseValidatorMixin,
    AstroBirthRequest,
):
    """Request model for the 恒星推运 (Vedic sidereal secondary progression) tool (fixed sidereal)."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=20,
        default_span_days=1826,
    )

    house_system: HouseSystem = Field(
        default="placidus",
        description="Canonical snake_case house system name (e.g. 'placidus', 'regiomontanus', 'whole_sign', 'equal_mc')."
        + TWELVE_HOUSE_SYSTEM_NOTE,
    )
    orb_limit: float = Field(
        default=1.5,
        ge=0,
        le=15,
        description="Aspect orb limit (degrees) for progressed→natal aspects",
    )
    max_hits: int | None = Field(
        default=None,
        ge=1,
        le=500,
        description="Optional cap on returned aspect hits (default None returns all hits within orb_limit).",
    )


class AstroJaynesProgRequest(AnalysisDateFields, AstroTimedLifespanRequest):
    """Request model for the 赤纬推运 (Jayne declination progression) tool."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=20,
        default_span_days=1826,
    )

    orb_limit: float = Field(
        default=1.0,
        ge=0,
        le=5,
        description="Declination orb limit (degrees) for parallels",
    )
