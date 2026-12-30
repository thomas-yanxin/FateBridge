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


def _s(names: str) -> frozenset[str]:
    return frozenset(names.split())


def _err(code: str, msg: str, path: str, **extra: object) -> PydanticCustomError:
    return PydanticCustomError(code, msg, {"path": path, **extra})


_ANALYSIS_DATE_TECHS = _s(
    "planetary_ages planetary_arc_directions sidereal_progressions declination_progressions"
)
_WINDOWED_TECHS = _s(
    "lunar_phase_progressions bounds_directions balbillus_periods numeric_aspect_periods "
    "planetary_periods_129_years planetary_arc_directions persian_directions age_point "
    "sidereal_progressions declination_progressions"
)
_SHORT_WINDOW_TECHS = _s(
    "planetary_arc_directions sidereal_progressions declination_progressions"
)
_MAX_AGE_TECHS = _s(
    "triplicity_ruler_periods lunar_phase_progressions bounds_directions balbillus_periods "
    "numeric_aspect_periods planetary_periods_129_years persian_directions age_point"
)
_MAX_HITS_TECHS = _SHORT_WINDOW_TECHS | {"persian_directions"}

_TECHNIQUE_FIELD_GUARDS: tuple[tuple[str, frozenset[str], str], ...] = (
    (
        "analysis_year analysis_month analysis_day",
        _ANALYSIS_DATE_TECHS,
        " / ".join(sorted(_ANALYSIS_DATE_TECHS)),
    ),
    (
        "window_start window_end",
        _WINDOWED_TECHS,
        "时间窗支持的推运技法（planetary_ages / triplicity_ruler_periods 不支持时间窗）",
    ),
    ("division", _s("triplicity_ruler_periods"), "triplicity_ruler_periods"),
    ("time_key", _s("bounds_directions"), "bounds_directions"),
    (
        "start_planet",
        _s("balbillus_periods planetary_periods_129_years"),
        "balbillus_periods 或 planetary_periods_129_years",
    ),
    ("mode", _s("balbillus_periods"), "balbillus_periods"),
    ("release_mode", _s("numeric_aspect_periods"), "numeric_aspect_periods"),
    ("arc_source", _s("planetary_arc_directions"), "planetary_arc_directions"),
    ("max_age_years", _MAX_AGE_TECHS, " / ".join(sorted(_MAX_AGE_TECHS))),
    ("orb_limit", _SHORT_WINDOW_TECHS, " / ".join(sorted(_SHORT_WINDOW_TECHS))),
    ("max_hits", _MAX_HITS_TECHS, " / ".join(sorted(_MAX_HITS_TECHS))),
)


class AstroLifespanRequest(
    AstroHouseValidatorMixin, WesternChartSystemFields, AstroBirthRequest
):
    """Shared base for western *lifespan* techniques cast from a single natal chart."""


class AstroHarmonicRequest(AstroLifespanRequest):
    """Request model for the 调波盘 (harmonic chart) tool."""

    harmonic: int = Field(default=9, ge=1, le=360, description="Harmonic H (1-360)")
    orb_limit: float = Field(default=2.0, ge=0, le=15, description="Conjunction orb")


class WesternLifespanTechniqueRequest(
    TimeWindowMixin, AnalysisDateFields, AstroLifespanRequest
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
    technique: WesternLifespanTechnique = Field(description="Lifespan timing technique")
    division: Literal["thirds", "halves"] = Field(default="thirds", description="Split")
    time_key: Literal["ptolemy", "naibod"] = Field(default="ptolemy", description="Key")
    start_planet: ClassicalPlanet = Field(default="sun", description="Starting planet")
    mode: Literal["nearest", "forward"] = Field(default="nearest", description="Mode")
    release_mode: Literal["soul", "body"] = Field(default="soul", description="Release")
    arc_source: ClassicalPlanet | Literal["ascendant", "midheaven"] = Field(
        default="moon", description="Arc"
    )
    max_age_years: float | None = Field(default=None, gt=0, le=200, description="Max")
    orb_limit: float | None = Field(default=None, ge=0, le=15, description="Orb<=5")
    max_hits: int | None = Field(default=None, ge=1, le=2000, description="Hits cap")

    @classmethod
    def batch_context_fields(
        cls, arguments: Mapping[str, object]
    ) -> Collection[str] | None:
        tech = arguments.get("technique")
        if not isinstance(tech, str):
            return None
        excl: set[str] = set()
        if tech not in _ANALYSIS_DATE_TECHS:
            excl |= {"analysis_year", "analysis_month", "analysis_day"}
        if tech not in _WINDOWED_TECHS:
            excl |= {"window_start", "window_end"}
        return tuple(n for n in cls.model_fields if n not in excl) if excl else None

    @model_validator(mode="after")
    def _validate_technique_constraints(self) -> WesternLifespanTechniqueRequest:
        tech, fset = self.technique, self.model_fields_set
        if tech == "age_point" and "house_system" in fset:
            raise _err(
                "invalid_mode_parameters",
                "age_point 固定使用 Koch 宫位制，不接受 house_system 参数",
                "house_system",
            )
        if tech == "sidereal_progressions" and "zodiac_type" in fset:
            raise _err(
                "invalid_mode_parameters",
                "sidereal_progressions 固定使用 Lahiri 恒星黄道，不接受 zodiac_type 参数",
                "zodiac_type",
            )
        for fields_s, allowed, label in _TECHNIQUE_FIELD_GUARDS:
            if tech not in allowed and (bad := sorted(fset & _s(fields_s))):
                raise _err(
                    "invalid_mode_parameters",
                    f"{bad[0]} 仅适用于 {label}，不能用于 {tech}",
                    bad[0],
                )
        if (
            tech in {"numeric_aspect_periods", "balbillus_periods"}
            and self.max_age_years is not None
        ):
            if not (
                1 <= self.max_age_years <= 120
                and float(self.max_age_years).is_integer()
            ):
                raise _err(
                    "invalid_mode_parameters",
                    f"{tech} 的 max_age_years 须为 1..120 的整数",
                    "max_age_years",
                )
        if (
            tech == "declination_progressions"
            and self.orb_limit is not None
            and self.orb_limit > 5
        ):
            raise _err(
                "less_than_equal",
                "declination_progressions 的 orb_limit 不能超过 5 度",
                "orb_limit",
                le=5,
            )
        if (
            tech != "persian_directions"
            and self.max_hits is not None
            and self.max_hits > 500
        ):
            raise _err(
                "less_than_equal",
                f"{tech} 的 max_hits 不能超过 500",
                "max_hits",
                le=500,
            )
        if self.window_start is not None and self.window_end is not None:
            span = (
                parse_window_bound(self.window_end, is_end=True)
                - parse_window_bound(self.window_start, is_end=False)
            ).total_seconds()
            cap = (
                72
                if tech == "age_point"
                else 20 if tech in _SHORT_WINDOW_TECHS else None
            )
            if cap is not None and span > cap * 366 * 86400:
                raise _err(
                    "time_window_too_wide",
                    f"{tech} 时间窗口跨度不能超过 {cap} 年",
                    "window_end",
                    max_span_years=cap,
                )
        return self
