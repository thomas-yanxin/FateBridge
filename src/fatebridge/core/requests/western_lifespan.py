"""Request contracts for western lifespan."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import ClassVar, Literal

from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.requests.base import (
    AnalysisDateFields,
    AstroHouseValidatorMixin,
    WesternChartSystemFields,
)
from fatebridge.core.requests.birth import AstroBirthRequest
from fatebridge.core.time_window import (
    TimeWindowMixin,
    WindowPolicy,
    parse_window_bound,
)
from fatebridge.utils.astro_vocab import ClassicalPlanet

WesternLifespanTechnique = Literal[
    "planetary_ages",
    "triplicity_ruler_periods",
    "lunar_phase_progressions",
    "bounds_directions",
    "balbillus_periods",
    "numeric_aspect_periods",
    "planetary_periods_129_years",
    "planetary_arc_directions",
    "persian_directions",
    "age_point",
    "sidereal_progressions",
    "declination_progressions",
]

_ANALYSIS_DATE_TECHNIQUES = frozenset(
    {
        "planetary_ages",
        "planetary_arc_directions",
        "sidereal_progressions",
        "declination_progressions",
    }
)
_WINDOWED_TECHNIQUES = frozenset(
    {
        "lunar_phase_progressions",
        "bounds_directions",
        "balbillus_periods",
        "numeric_aspect_periods",
        "planetary_periods_129_years",
        "planetary_arc_directions",
        "persian_directions",
        "age_point",
        "sidereal_progressions",
        "declination_progressions",
    }
)
_SHORT_WINDOW_TECHNIQUES = frozenset(
    {
        "planetary_arc_directions",
        "sidereal_progressions",
        "declination_progressions",
    }
)
_MAX_AGE_TECHNIQUES = frozenset(
    {
        "triplicity_ruler_periods",
        "lunar_phase_progressions",
        "bounds_directions",
        "balbillus_periods",
        "numeric_aspect_periods",
        "planetary_periods_129_years",
        "persian_directions",
        "age_point",
    }
)
_ORB_TECHNIQUES = frozenset(
    {
        "planetary_arc_directions",
        "sidereal_progressions",
        "declination_progressions",
    }
)
_MAX_HITS_TECHNIQUES = frozenset(
    {
        "planetary_arc_directions",
        "persian_directions",
        "sidereal_progressions",
        "declination_progressions",
    }
)
_TECHNIQUE_FIELD_GUARDS: tuple[tuple[frozenset[str], frozenset[str], str], ...] = (
    (
        frozenset({"analysis_year", "analysis_month", "analysis_day"}),
        _ANALYSIS_DATE_TECHNIQUES,
        "planetary_ages / planetary_arc_directions / sidereal_progressions / declination_progressions",
    ),
    (
        frozenset({"window_start", "window_end"}),
        _WINDOWED_TECHNIQUES,
        "时间窗支持的推运技法（planetary_ages / triplicity_ruler_periods 不支持时间窗）",
    ),
    (
        frozenset({"division"}),
        frozenset({"triplicity_ruler_periods"}),
        "triplicity_ruler_periods",
    ),
    (
        frozenset({"time_key"}),
        frozenset({"bounds_directions"}),
        "bounds_directions",
    ),
    (
        frozenset({"start_planet"}),
        frozenset({"balbillus_periods", "planetary_periods_129_years"}),
        "balbillus_periods 或 planetary_periods_129_years",
    ),
    (
        frozenset({"mode"}),
        frozenset({"balbillus_periods"}),
        "balbillus_periods",
    ),
    (
        frozenset({"release_mode"}),
        frozenset({"numeric_aspect_periods"}),
        "numeric_aspect_periods",
    ),
    (
        frozenset({"arc_source"}),
        frozenset({"planetary_arc_directions"}),
        "planetary_arc_directions",
    ),
    (
        frozenset({"max_age_years"}),
        _MAX_AGE_TECHNIQUES,
        "triplicity_ruler_periods / lunar_phase_progressions / bounds_directions / balbillus_periods / numeric_aspect_periods / planetary_periods_129_years / persian_directions / age_point",
    ),
    (
        frozenset({"orb_limit"}),
        _ORB_TECHNIQUES,
        "planetary_arc_directions / sidereal_progressions / declination_progressions",
    ),
    (
        frozenset({"max_hits"}),
        _MAX_HITS_TECHNIQUES,
        "planetary_arc_directions / persian_directions / sidereal_progressions / declination_progressions",
    ),
)


class AstroLifespanRequest(
    AstroHouseValidatorMixin,
    WesternChartSystemFields,
    AstroBirthRequest,
):
    """Shared base for western *lifespan* techniques cast from a single natal chart."""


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


class WesternLifespanTechniqueRequest(
    TimeWindowMixin,
    AnalysisDateFields,
    AstroLifespanRequest,
):
    """Unified parameterized request contract for all 12 Western lifespan timing techniques."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "age_point forbids house_system (fixed Koch) and caps window at <=72y",
        "sidereal_progressions forbids zodiac_type (fixed sidereal)",
        "planetary_arc_directions/sidereal_progressions/declination_progressions cap window at <=20y",
        "technique-specific optional fields are rejected for incompatible techniques",
    )

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=120,
        default_span_days=1826,
        conditional_note="age_point<=72y; arc/sidereal/declination<=20y",
    )

    technique: WesternLifespanTechnique = Field(
        description=(
            "Lifespan timing technique: planetary_ages | triplicity_ruler_periods | "
            "lunar_phase_progressions | bounds_directions | balbillus_periods | "
            "numeric_aspect_periods | planetary_periods_129_years | "
            "planetary_arc_directions | persian_directions | age_point | "
            "sidereal_progressions | declination_progressions"
        ),
    )
    division: Literal["thirds", "halves"] = Field(
        default="thirds",
        description="[triplicity_ruler_periods] Stage split: 'thirds' or 'halves'",
    )
    time_key: Literal["ptolemy", "naibod"] = Field(
        default="ptolemy",
        description="[bounds_directions] Time key for directing the Ascendant: ptolemy or naibod",
    )
    start_planet: ClassicalPlanet = Field(
        default="sun",
        description="[balbillus_periods, planetary_periods_129_years] Starting planet for period chain",
    )
    mode: Literal["nearest", "forward"] = Field(
        default="nearest",
        description="[balbillus_periods] Exaltation-distance reading mode: nearest or forward",
    )
    release_mode: Literal["soul", "body"] = Field(
        default="soul",
        description="[numeric_aspect_periods] Release point: 'soul' (Moon) or 'body' (Ascendant)",
    )
    arc_source: ClassicalPlanet | Literal["ascendant", "midheaven"] = Field(
        default="moon",
        description="[planetary_arc_directions] Body whose secondary-progressed arc directs the chart",
    )
    max_age_years: float | None = Field(
        default=None,
        gt=0,
        le=200,
        description=(
            "Upper age bound in years (technique defaults: triplicity=75, lunar_phase/bounds/persian=90, "
            "balbillus/numeric_aspect=120 [integer 1..120], 129_years=129, age_point=72)"
        ),
    )
    orb_limit: float | None = Field(
        default=None,
        ge=0,
        le=15,
        description=(
            "[planetary_arc_directions, sidereal_progressions, declination_progressions] "
            "Aspect/declination orb limit in degrees (declination_progressions <= 5)"
        ),
    )
    max_hits: int | None = Field(
        default=None,
        ge=1,
        le=2000,
        description=(
            "[planetary_arc_directions, persian_directions, sidereal_progressions, declination_progressions] "
            "Optional cap on returned aspect hits (max 500 except persian_directions <= 2000)"
        ),
    )

    @classmethod
    def batch_context_fields(
        cls, arguments: Mapping[str, object]
    ) -> Collection[str] | None:
        """Restrict shared batch AnalysisContext clock and window fields to compatible techniques."""
        technique = arguments.get("technique")
        if not isinstance(technique, str):
            return None
        excluded: set[str] = set()
        if technique not in _ANALYSIS_DATE_TECHNIQUES:
            excluded.update({"analysis_year", "analysis_month", "analysis_day"})
        if technique not in _WINDOWED_TECHNIQUES:
            excluded.update({"window_start", "window_end"})
        if excluded:
            return tuple(name for name in cls.model_fields if name not in excluded)
        return None

    @model_validator(mode="after")
    def _validate_technique_constraints(self) -> WesternLifespanTechniqueRequest:
        tech = self.technique
        fields_set = self.model_fields_set

        if tech == "age_point" and "house_system" in fields_set:
            raise PydanticCustomError(
                "invalid_mode_parameters",
                "age_point 固定使用 Koch 宫位制，不接受 house_system 参数",
                {"path": "house_system"},
            )
        if tech == "sidereal_progressions" and "zodiac_type" in fields_set:
            raise PydanticCustomError(
                "invalid_mode_parameters",
                "sidereal_progressions 固定使用 Lahiri 恒星黄道，不接受 zodiac_type 参数",
                {"path": "zodiac_type"},
            )

        for guarded_fields, allowed_techniques, tech_label in _TECHNIQUE_FIELD_GUARDS:
            if tech not in allowed_techniques:
                bad = sorted(fields_set & guarded_fields)
                if bad:
                    raise PydanticCustomError(
                        "invalid_mode_parameters",
                        f"{bad[0]} 仅适用于 {tech_label}，不能用于 {tech}",
                        {"path": bad[0]},
                    )

        if (
            tech in {"numeric_aspect_periods", "balbillus_periods"}
            and self.max_age_years is not None
        ):
            if (
                self.max_age_years < 1
                or self.max_age_years > 120
                or not float(self.max_age_years).is_integer()
            ):
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    f"{tech} 的 max_age_years 须为 1..120 的整数",
                    {"path": "max_age_years"},
                )

        if tech == "declination_progressions" and self.orb_limit is not None:
            if self.orb_limit > 5:
                raise PydanticCustomError(
                    "less_than_equal",
                    "declination_progressions 的 orb_limit 不能超过 5 度",
                    {"path": "orb_limit", "le": 5},
                )

        if (
            tech != "persian_directions"
            and self.max_hits is not None
            and self.max_hits > 500
        ):
            raise PydanticCustomError(
                "less_than_equal",
                f"{tech} 的 max_hits 不能超过 500",
                {"path": "max_hits", "le": 500},
            )

        if self.window_start is not None and self.window_end is not None:
            span_seconds = (
                parse_window_bound(self.window_end, is_end=True)
                - parse_window_bound(self.window_start, is_end=False)
            ).total_seconds()
            if tech == "age_point" and span_seconds > 72 * 366 * 86400:
                raise PydanticCustomError(
                    "time_window_too_wide",
                    "age_point 时间窗口跨度不能超过 72 年",
                    {"path": "window_end", "max_span_years": 72},
                )
            if tech in _SHORT_WINDOW_TECHNIQUES and span_seconds > 20 * 366 * 86400:
                raise PydanticCustomError(
                    "time_window_too_wide",
                    f"{tech} 时间窗口跨度不能超过 20 年",
                    {"path": "window_end", "max_span_years": 20},
                )

        return self
