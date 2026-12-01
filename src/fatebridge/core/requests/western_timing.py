"""Request contracts for western timing."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.requests.base import (
    AnalysisLocationMixin,
    AstroHouseValidatorMixin,
    OptionalAnalysisClockFields,
    WesternChartSystemFields,
)
from fatebridge.core.requests.birth import AstroBirthRequest
from fatebridge.core.time_window import (
    TimeWindowMixin,
    WindowPolicy,
    parse_window_bound,
)
from fatebridge.utils.astro_vocab import TransitBodyName

WesternTimingTechnique = Literal[
    "firdaria",
    "profection",
    "solar_return",
    "lunar_return",
    "transit",
    "given_year",
    "secondary_progression",
    "solar_arc",
    "primary_directions",
    "primary_direction_chart",
    "decennials",
    "zodiacal_releasing",
]


class WesternTimingBaseRequest(
    TimeWindowMixin,
    AstroHouseValidatorMixin,
    OptionalAnalysisClockFields,
    WesternChartSystemFields,
    AstroBirthRequest,
):
    """Shared base request model for western predictive timing techniques."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=20,
        default_span_days=1826,
        unomit_paths=("timeline",),
    )

    high_latitude_fallback: Literal["error", "porphyry", "whole_sign"] = Field(
        default="error",
        description="Fallback when quadrant houses fail at high latitudes: error (default), porphyry, or whole_sign.",
    )


class WesternReturnTimingRequest(AnalysisLocationMixin, WesternTimingBaseRequest):
    """Request model for solar and lunar return timing techniques."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=15,
        max_items=24,
        default_span_days=366,
    )


class WesternFirdariaRequest(WesternTimingBaseRequest):
    """Request model for Firdaria planetary period timing."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=120,
        default_span_days=7305,
        unomit_paths=("timeline",),
    )

    firdaria_night_order: Literal["nodes_at_end", "nodes_after_mars"] = Field(
        default="nodes_at_end",
        description=(
            "Firdaria night order: nodes_at_end (existing default, after Mercury) "
            "or nodes_after_mars (Bonatti-labelled variant). Day order is unchanged."
        ),
    )
    firdaria_year_basis: Literal["fixed_365_2425", "calendar_anniversary"] = Field(
        default="fixed_365_2425",
        description=(
            "Firdaria year basis: fixed_365_2425 (fixed 86400-second days on UTC elapsed time) "
            "or calendar_anniversary (original-birth anniversaries, Feb 29 clamps "
            "to Feb 28 then restores; UTC elapsed subperiods). Calendar mode rejects "
            "ambiguous/nonexistent birth, analysis and generated anniversary clocks."
        ),
    )


class WesternPrimaryDirectionsBaseRequest(WesternTimingBaseRequest):
    """Shared base request model for primary directions and primary directions chart."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(max_span_years=100)

    pd_method: Literal[
        "placidus",
        "regiomontanus",
        "campanus",
        "alcabitius",
        "equatorial",
        "astroapp_alchabitius",
        "fatebridge_mundane_semiarc",
    ] = Field(
        default="placidus",
        description=(
            "Primary direction method: placidus (default), regiomontanus, campanus, "
            "alcabitius, or equatorial (oblique ascension for Asc, RAMC for MC)."
        ),
    )
    pd_time_key: Literal["ptolemy", "naibod", "cardan", "solar_arc", "van_dam"] = Field(
        default="ptolemy",
        description="Primary direction time key: ptolemy, naibod, cardan, solar_arc, or van_dam.",
    )
    pd_direction_mode: Literal["zodiacal", "mundane"] = Field(
        default="zodiacal",
        description="Primary direction mode: 'zodiacal' (ecliptic aspect points) or 'mundane' (in mundo).",
    )
    pd_type: int = Field(
        default=0,
        ge=0,
        le=1,
        description="Primary direction mode: 0 for direct, 1 for converse",
    )
    pd_aspects: list[int] = Field(
        default_factory=lambda: [0, 60, 90, 120, 180],
        description="Primary direction aspects in degrees",
    )
    pd_max_age_years: float = Field(
        default=100.0,
        gt=0.0,
        le=150.0,
        description="Upper age bound (years) for primary directions timeline.",
    )
    pd_window_size: int = Field(
        default=6,
        ge=1,
        le=50,
        description="Maximum events in primary directions current/exact windows.",
    )


class WesternPrimaryDirectionsTimelineFields(BaseModel):
    """Timeline scope controls shared where primary directions timeline is emitted."""

    pd_nearby_years: float = Field(
        default=5.0,
        gt=0.0,
        le=100.0,
        description="Year radius around current age when include_full_timelines is false.",
    )
    pd_timeline_limit: int = Field(
        default=25,
        ge=1,
        le=500,
        description="Maximum nearby timeline entries when include_full_timelines is false.",
    )
    include_full_timelines: bool = Field(
        default=False,
        description=(
            "Whether to include full multi-decade timelines; default False returns "
            "active states and bounded nearby windows."
        ),
    )


class WesternPrimaryDirectionsRequest(
    WesternPrimaryDirectionsTimelineFields,
    WesternPrimaryDirectionsBaseRequest,
):
    """Request model for primary directions timing."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=100,
        unomit_paths=("timeline",),
    )

    @model_validator(mode="after")
    def _validate_pd_timeline_controls(self) -> WesternPrimaryDirectionsRequest:
        has_window = self.window_start is not None or self.window_end is not None
        if has_window:
            for conflict in (
                "include_full_timelines",
                "pd_nearby_years",
                "pd_timeline_limit",
            ):
                if conflict in self.model_fields_set:
                    raise PydanticCustomError(
                        "conflicting_scan_controls",
                        f"{conflict} 与 window_start/window_end 互斥，请仅指定其一",
                        {"path": conflict},
                    )
        elif self.include_full_timelines:
            for conflict in ("pd_nearby_years", "pd_timeline_limit"):
                if conflict in self.model_fields_set:
                    raise PydanticCustomError(
                        "invalid_mode_parameters",
                        f"include_full_timelines=true 时 {conflict} 不生效，请省略",
                        {"path": conflict},
                    )
        return self


class WesternPrimaryDirectionsChartRequest(WesternPrimaryDirectionsBaseRequest):
    """Request model for primary directions chart."""

    show_pd_bounds: bool = Field(
        default=True,
        description="Whether to expose the bounds overlay preference for the primary direction chart",
    )


class WesternAspectHitsFields(BaseModel):
    """Shared aspect-orb and optional hit-count cap fields."""

    orb_limit: float = Field(
        default=1.5,
        ge=0.0,
        le=15.0,
        description="Maximum aspect orb in degrees (0..15, default 1.5).",
    )
    max_hits: int | None = Field(
        default=None,
        ge=1,
        le=200,
        description="Optional cap on returned aspect hits (default None returns all hits within orb_limit).",
    )


class WesternAspectTimingRequest(
    AnalysisLocationMixin, WesternAspectHitsFields, WesternTimingBaseRequest
):
    """Request model for standalone aspect-hit timing tools (solar_arc, chart_for_year)."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=20,
        default_span_days=1826,
    )


_OUTER_TRANSIT_BODIES = frozenset({"jupiter", "saturn", "uranus", "neptune", "pluto"})


class WesternZodiacalReleasingRequest(WesternTimingBaseRequest):
    """Request model for zodiacal releasing timing with optional lot/level/window filters."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=100,
        unomit_paths=(
            "*.level_1_timeline",
            "*.level_2_timeline",
            "*.level_3_timeline",
            "*.level_4_timeline",
        ),
        conditional_note="L3<=5y, L4<=90d",
    )

    lots: list[Literal["spirit", "fortune", "eros"]] | None = Field(
        default=None,
        min_length=1,
        description="Optional subset of lots to include: spirit, fortune, eros.",
    )
    max_level: int | None = Field(
        default=None,
        ge=1,
        le=4,
        description=(
            "Maximum releasing level (1..4). Unwindowed defaults to 4; "
            "windowed queries default to 2 (L3 window cap: <=5 years; L4 window cap: <=90 days)."
        ),
    )

    @model_validator(mode="after")
    def _validate_zr_level_window_caps(self) -> WesternZodiacalReleasingRequest:
        if self.window_start is None or self.window_end is None:
            return self
        effective_level = self.max_level if self.max_level is not None else 2
        span_seconds = (
            parse_window_bound(self.window_end, is_end=True)
            - parse_window_bound(self.window_start, is_end=False)
        ).total_seconds()
        if effective_level >= 4 and span_seconds > 90 * 86400:
            raise PydanticCustomError(
                "time_window_too_wide",
                "zodiacal_releasing L4 (max_level=4) 时间窗口跨度不能超过 90 天",
                {"path": "window_end", "max_span_days": 90, "max_level": 4},
            )
        if effective_level == 3 and span_seconds > 5 * 366 * 86400:
            raise PydanticCustomError(
                "time_window_too_wide",
                "zodiacal_releasing L3 (max_level=3) 时间窗口跨度不能超过 5 年",
                {"path": "window_end", "max_span_years": 5, "max_level": 3},
            )
        return self


class WesternTransitRequest(
    AnalysisLocationMixin, WesternAspectHitsFields, WesternTimingBaseRequest
):
    """Request model for transit chart and optional multi-day or windowed transit scanning."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=5,
        default_span_days=30,
        exclusive_with=("scan_days",),
        conditional_note="<=366d unless outer-only transit_bodies",
    )

    scan_days: int | None = Field(
        default=None,
        ge=1,
        le=90,
        description=(
            "Optional forward scan duration in days (1..90) from analysis_datetime "
            "for transit ingresses and exact aspect events. Mutually exclusive with "
            "window_start/window_end."
        ),
    )
    include_lunar_aspects: bool = Field(
        default=False,
        description=(
            "Whether to include Moon aspect events in range scans (default False; "
            "always included if 'moon' is explicitly listed in transit_bodies)."
        ),
    )
    include_lunar_ingresses: bool = Field(
        default=False,
        description=(
            "Whether to include Moon sign/house ingresses in range scans (default False; "
            "always included if 'moon' is explicitly listed in transit_bodies)."
        ),
    )
    transit_bodies: list[TransitBodyName] | None = Field(
        default=None,
        min_length=1,
        description=(
            "Optional subset of transiting planets (sun..pluto) to evaluate. "
            "When restricted strictly to outer planets (jupiter..pluto), range scans support up to 5 years."
        ),
    )

    @model_validator(mode="after")
    def _validate_transit_mode_options(self) -> WesternTransitRequest:
        is_range_mode = (
            self.scan_days is not None
            or self.window_start is not None
            or self.window_end is not None
        )
        if not is_range_mode:
            for opt_field in ("include_lunar_aspects", "include_lunar_ingresses"):
                if opt_field in self.model_fields_set:
                    raise PydanticCustomError(
                        "invalid_mode_parameters",
                        f"{opt_field} 仅在范围扫描模式（scan_days 或 window_start/window_end）下生效；单时刻快照默认包含全部本命/行运相位",
                        {"path": opt_field},
                    )
        if self.window_start is not None and self.window_end is not None:
            outer_only = self.transit_bodies is not None and all(
                body in _OUTER_TRANSIT_BODIES for body in self.transit_bodies
            )
            if not outer_only:
                span_seconds = (
                    parse_window_bound(self.window_end, is_end=True)
                    - parse_window_bound(self.window_start, is_end=False)
                ).total_seconds()
                if span_seconds > 366 * 86400:
                    raise PydanticCustomError(
                        "time_window_too_wide",
                        "包含内行星或未限定仅外行星时，transit_chart 时间窗口跨度不能超过 366 天；仅限定外行星（jupiter/saturn/uranus/neptune/pluto）时最长支持 5 年",
                        {
                            "path": "window_end",
                            "max_span_days": 366,
                            "outer_only_max_span_years": 5,
                        },
                    )
        return self


_ANALYSIS_LOCATION_FIELDS = frozenset(
    {"analysis_place", "analysis_longitude", "analysis_latitude", "analysis_timezone"}
)
_ANALYSIS_LOCATION_TECHNIQUES = frozenset(
    {"solar_return", "lunar_return", "transit", "given_year"}
)
_FIRDARIA_FIELDS = frozenset({"firdaria_night_order", "firdaria_year_basis"})
_PD_SHARED_FIELDS = frozenset(
    {
        "pd_method",
        "pd_time_key",
        "pd_direction_mode",
        "pd_type",
        "pd_aspects",
        "pd_max_age_years",
        "pd_window_size",
    }
)
_PD_TIMELINE_FIELDS = frozenset({"pd_nearby_years", "pd_timeline_limit"})
_FULL_TIMELINE_TECHNIQUES = frozenset(
    {"primary_directions", "firdaria", "decennials", "zodiacal_releasing"}
)


class WesternTimingRequest(
    WesternReturnTimingRequest,
    WesternFirdariaRequest,
    WesternPrimaryDirectionsChartRequest,
    WesternPrimaryDirectionsTimelineFields,
    WesternAspectHitsFields,
):
    """Request model for aggregate western predictive timing analysis."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=20,
        default_span_days=366,
        conditional_note="<=366d with transit",
    )

    techniques: list[WesternTimingTechnique] | None = Field(
        default=None,
        min_length=1,
        description=(
            "Optional subset of western timing techniques to compute; "
            "when omitted, computes all techniques. When 'transit' is included "
            "(or techniques is omitted), time window span is capped at 366 days."
        ),
    )

    @model_validator(mode="after")
    def _validate_western_timing_guards(self) -> WesternTimingRequest:
        effective_techniques = (
            set(self.techniques) if self.techniques is not None else None
        )
        includes_transit = (
            effective_techniques is None or "transit" in effective_techniques
        )
        if (
            includes_transit
            and self.window_start is not None
            and self.window_end is not None
        ):
            span_seconds = (
                parse_window_bound(self.window_end, is_end=True)
                - parse_window_bound(self.window_start, is_end=False)
            ).total_seconds()
            if span_seconds > 366 * 86400:
                raise PydanticCustomError(
                    "time_window_too_wide",
                    "western_timing 包含 transit 时，时间窗口跨度不能超过 366 天；长跨度查询请从 techniques 中排除 transit",
                    {"path": "window_end", "max_span_days": 366},
                )

        if effective_techniques is None:
            return self

        fields_set = self.model_fields_set
        if not (effective_techniques & _ANALYSIS_LOCATION_TECHNIQUES):
            bad = sorted(fields_set & _ANALYSIS_LOCATION_FIELDS)
            if bad:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    f"{bad[0]} 仅在 techniques 包含 solar_return / lunar_return / transit / given_year 时生效",
                    {"path": bad[0]},
                )
        if "firdaria" not in effective_techniques:
            bad = sorted(fields_set & _FIRDARIA_FIELDS)
            if bad:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    f"{bad[0]} 仅在 techniques 包含 firdaria 时生效",
                    {"path": bad[0]},
                )
        if not (
            effective_techniques & {"primary_directions", "primary_direction_chart"}
        ):
            bad = sorted(fields_set & _PD_SHARED_FIELDS)
            if bad:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    f"{bad[0]} 仅在 techniques 包含 primary_directions 或 primary_direction_chart 时生效",
                    {"path": bad[0]},
                )
        if "primary_directions" not in effective_techniques:
            bad = sorted(fields_set & _PD_TIMELINE_FIELDS)
            if bad:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    f"{bad[0]} 仅在 techniques 包含 primary_directions 时生效",
                    {"path": bad[0]},
                )
        if (
            "show_pd_bounds" in fields_set
            and "primary_direction_chart" not in effective_techniques
        ):
            raise PydanticCustomError(
                "invalid_mode_parameters",
                "show_pd_bounds 仅在 techniques 包含 primary_direction_chart 时生效",
                {"path": "show_pd_bounds"},
            )
        if "include_full_timelines" in fields_set and not (
            effective_techniques & _FULL_TIMELINE_TECHNIQUES
        ):
            raise PydanticCustomError(
                "invalid_mode_parameters",
                "include_full_timelines 仅在 techniques 包含 primary_directions / firdaria / decennials / zodiacal_releasing 时生效",
                {"path": "include_full_timelines"},
            )
        return self
