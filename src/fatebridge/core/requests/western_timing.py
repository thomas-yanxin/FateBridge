"""Request contracts for western timing."""

from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar, Literal

from pydantic import BaseModel, Field, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.requests.base import (
    AnalysisLocationMixin,
    AstroHouseValidatorMixin,
    OptionalAnalysisClockFields,
    WesternChartSystemFields,
)
from fatebridge.core.requests.birth import (
    BirthTimeWindowMixin,
    OptionalUnknownBirthHour,
    OptionalUnknownBirthHourMixin,
    _AstroBirthRequestFields,
)
from fatebridge.core.time_window import (
    TimeWindowMixin,
    WindowPolicy,
    parse_window_bound,
)
from fatebridge.utils.astro_vocab import TransitBodyName
from fatebridge.utils.civil_time import parse_strict_datetime_text

WesternTimingTechnique = Literal[
    "firdaria",
    "profection",
    "solar_return",
    "lunar_return",
    "transit",
    "given_year",
    "secondary_progression",
    "tertiary_progression",
    "solar_arc",
    "primary_directions",
    "primary_direction_chart",
    "decennials",
    "zodiacal_releasing",
]


class _WesternTimingFields(
    TimeWindowMixin,
    AstroHouseValidatorMixin,
    OptionalAnalysisClockFields,
    WesternChartSystemFields,
    _AstroBirthRequestFields,
):
    """Shared base request fields for western predictive timing techniques (excluding birth_hour)."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=20,
        default_span_days=1826,
    )

    high_latitude_fallback: Literal["error", "porphyry", "whole_sign"] = Field(
        default="error",
        description="Fallback when quadrant houses fail at high latitudes: error (default), porphyry, or whole_sign.",
    )
    analysis_datetime: str | None = Field(
        default=None,
        description="Optional ISO-8601 analysis timestamp (YYYY-MM-DDTHH:MM[:SS][Z|±HH:MM]); preserves explicit UTC offset independently of relocation analysis_timezone.",
    )

    @model_validator(mode="after")
    def _validate_analysis_datetime(self) -> _WesternTimingFields:
        if self.analysis_datetime is None:
            return self
        try:
            parsed_date, (hour_i, min_i, _), _ = parse_strict_datetime_text(
                self.analysis_datetime
            )
        except ValueError as exc:
            raise PydanticCustomError(
                "invalid_analysis_datetime",
                "analysis_datetime 须为 YYYY-MM-DDTHH:MM[:SS][±HH:MM] 格式的有效日期时间",
                {"path": "analysis_datetime"},
            ) from exc
        conflicts = (
            (self.analysis_year is not None and self.analysis_year != parsed_date.year)
            or (
                self.analysis_month is not None
                and self.analysis_month != parsed_date.month
            )
            or (self.analysis_day is not None and self.analysis_day != parsed_date.day)
            or (self.analysis_hour is not None and self.analysis_hour != hour_i)
            or (self.analysis_minute is not None and self.analysis_minute != min_i)
        )
        if conflicts:
            raise PydanticCustomError(
                "conflicting_analysis_datetime",
                "analysis_datetime 与 analysis_year/month/day/hour/minute 不一致",
                {"path": "analysis_datetime"},
            )
        return self


class WesternTimingBaseRequest(_WesternTimingFields):
    """Shared base request model for western predictive timing techniques."""

    birth_hour: int = Field(ge=0, le=23, description="Birth hour (0-23)")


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


class _WesternReturnTimingFields(
    AnalysisLocationMixin, WesternAspectHitsFields, WesternTimingBaseRequest
):
    """Shared fields for solar and lunar return timing techniques."""

    max_returns: int | None = Field(
        default=None,
        ge=1,
        le=500,
        description="Optional cap on returned solar/lunar return entries in window mode (default None returns all passes).",
    )


class WesternSolarReturnRequest(_WesternReturnTimingFields):
    """Request model for solar return timing."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=15,
        default_span_days=366,
    )


class WesternReturnRequest(
    AnalysisLocationMixin, WesternAspectHitsFields, WesternTimingBaseRequest
):
    """Unified request model for solar return, lunar return, and planetary returns."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "return_type='solar'/'lunar' cap window at <=15y; return_type='planetary' caps window at <=30y",
        "return_type='planetary' forbids solar/lunar relocation, orb/hit, analysis hour/minute/datetime options and requires window for max_returns",
    )
    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=30,
        conditional_note="solar/lunar<=15y; planetary<=30y",
    )

    return_type: Literal["solar", "lunar", "planetary"] = Field(
        description=(
            "返照类型：solar（太阳返照）、lunar（月亮返照）或 "
            "planetary（土星/木星/月交点多重回归）"
        )
    )
    max_returns: int | None = Field(
        default=None,
        ge=1,
        le=500,
        description="Optional cap on returned entries in window mode (default None returns all passes).",
    )

    @classmethod
    def batch_context_fields(
        cls, arguments: Mapping[str, object]
    ) -> frozenset[str] | None:
        if arguments.get("return_type") == "planetary":
            return frozenset(
                {
                    "analysis_year",
                    "analysis_month",
                    "analysis_day",
                    "window_start",
                    "window_end",
                }
            )
        return None

    @model_validator(mode="after")
    def _validate_return_options(self) -> WesternReturnRequest:
        planetary_forbidden = frozenset(
            {
                "orb_limit",
                "max_hits",
                "analysis_datetime",
                "analysis_hour",
                "analysis_minute",
                "analysis_place",
                "analysis_longitude",
                "analysis_latitude",
                "analysis_timezone",
                "high_latitude_fallback",
            }
        )
        if self.return_type == "planetary":
            bad = sorted(self.model_fields_set & planetary_forbidden)
            if bad:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    f"{bad[0]} 仅可用于 return_type='solar' 或 'lunar'",
                    {"path": bad[0]},
                )
            if (
                self.window_start is None
                and self.window_end is None
                and "max_returns" in self.model_fields_set
            ):
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    "max_returns 仅在传入 window_start 或 window_end 时生效，未传时间窗口时不能显式指定",
                    {"path": "max_returns"},
                )
            return self
        if self.window_start is not None and self.window_end is not None:
            span_seconds = (
                parse_window_bound(self.window_end, is_end=True)
                - parse_window_bound(self.window_start, is_end=False)
            ).total_seconds()
            if span_seconds > 15 * 366 * 86400:
                raise PydanticCustomError(
                    "time_window_too_wide",
                    f"return_type='{self.return_type}' 时间窗口跨度不能超过 15 年",
                    {"path": "window_end", "max_span_years": 15},
                )
        return self


class WesternHellenisticTimingRequest(WesternTimingBaseRequest):
    """Unified request model for Hellenistic/traditional time-lord techniques."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "technique-specific options are rejected for incompatible techniques",
        "profection/decennials cap window at <=20y; zodiacal_releasing at <=100y (L3<=5y, L4<=90d); firdaria at <=120y",
    )
    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=120,
        default_span_days=1826,
        conditional_note="profection/decennials<=20y; zr<=100y (L3<=5y, L4<=90d); firdaria<=120y",
    )

    technique: Literal["profection", "zodiacal_releasing", "firdaria", "decennials"] = (
        Field(
            description=(
                "希腊/古典分期技法：profection（年小限）、zodiacal_releasing（黄道释放）、"
                "firdaria（法达星限）或 decennials（十年星限）"
            )
        )
    )
    lots: list[Literal["spirit", "fortune", "eros"]] | None = Field(
        default=None,
        min_length=1,
        description="Optional subset of lots for zodiacal_releasing: spirit, fortune, eros.",
    )
    max_level: int | None = Field(
        default=None,
        ge=1,
        le=4,
        description=(
            "Maximum releasing level (1..4) for zodiacal_releasing. "
            "L3 window cap: <=5 years; L4 window cap: <=90 days."
        ),
    )
    firdaria_night_order: Literal["nodes_at_end", "nodes_after_mars"] = Field(
        default="nodes_at_end",
        description="Firdaria night order: nodes_at_end or nodes_after_mars.",
    )
    firdaria_year_basis: Literal["fixed_365_2425", "calendar_anniversary"] = Field(
        default="fixed_365_2425",
        description="Firdaria year basis: fixed_365_2425 or calendar_anniversary.",
    )
    decennial_start_mode: Literal[
        "sect_light",
        "saturn",
        "jupiter",
        "mars",
        "sun",
        "venus",
        "mercury",
        "moon",
    ] = Field(
        default="sect_light",
        description="Decennials starting planet selection: sect_light or explicit traditional planet.",
    )
    decennial_order_type: Literal["zodiacal", "chaldean"] = Field(
        default="zodiacal",
        description="Decennials subperiod planetary sequence: zodiacal or chaldean.",
    )
    decennial_calendar_type: Literal["calendar_360", "calendar_365_25"] = Field(
        default="calendar_360",
        description="Decennials year length basis: calendar_360 or calendar_365_25.",
    )

    @model_validator(mode="after")
    def _validate_hellenistic_timing(self) -> WesternHellenisticTimingRequest:
        guards: tuple[tuple[frozenset[str], str], ...] = (
            (frozenset({"lots", "max_level"}), "zodiacal_releasing"),
            (frozenset({"firdaria_night_order", "firdaria_year_basis"}), "firdaria"),
            (
                frozenset(
                    {
                        "decennial_start_mode",
                        "decennial_order_type",
                        "decennial_calendar_type",
                    }
                ),
                "decennials",
            ),
        )
        for fields, owner in guards:
            if self.technique != owner:
                bad = sorted(self.model_fields_set & fields)
                if bad:
                    raise PydanticCustomError(
                        "invalid_mode_parameters",
                        f"{bad[0]} 仅可用于 technique='{owner}'",
                        {"path": bad[0]},
                    )
        if self.window_start is not None and self.window_end is not None:
            span_seconds = (
                parse_window_bound(self.window_end, is_end=True)
                - parse_window_bound(self.window_start, is_end=False)
            ).total_seconds()
            if self.technique in {"profection", "decennials"}:
                if span_seconds > 20 * 366 * 86400:
                    raise PydanticCustomError(
                        "time_window_too_wide",
                        f"technique='{self.technique}' 时间窗口跨度不能超过 20 年",
                        {"path": "window_end", "max_span_years": 20},
                    )
            elif self.technique == "zodiacal_releasing":
                if span_seconds > 100 * 366 * 86400:
                    raise PydanticCustomError(
                        "time_window_too_wide",
                        "zodiacal_releasing 时间窗口跨度不能超过 100 年",
                        {"path": "window_end", "max_span_years": 100},
                    )
                effective_level = self.max_level if self.max_level is not None else 2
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


class WesternLunarReturnRequest(_WesternReturnTimingFields):
    """Request model for lunar return timing."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=15,
        default_span_days=60,
    )


class WesternDecennialsRequest(WesternTimingBaseRequest):
    """Request model for Hellenistic Decennials planetary periods."""

    decennial_start_mode: Literal[
        "sect_light",
        "saturn",
        "jupiter",
        "mars",
        "sun",
        "venus",
        "mercury",
        "moon",
    ] = Field(
        default="sect_light",
        description="Starting planet selection: sect_light (default) or explicit traditional planet.",
    )
    decennial_order_type: Literal["zodiacal", "chaldean"] = Field(
        default="zodiacal",
        description="Planetary sequence for L1 major periods and subperiods: zodiacal (default) or chaldean.",
    )
    decennial_calendar_type: Literal["calendar_360", "calendar_365_25"] = Field(
        default="calendar_360",
        description="Year length basis: calendar_360 (360-day schematic year, default) or calendar_365_25 (365.25-day Julian year).",
    )


class WesternFirdariaRequest(WesternTimingBaseRequest):
    """Request model for Firdaria planetary period timing."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=120,
        default_span_days=7305,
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
    pd_type: Literal["direct", "converse"] = Field(
        default="direct",
        description="Primary direction mode: 'direct' (default) or 'converse'.",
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


class WesternPrimaryDirectionsRequest(WesternPrimaryDirectionsBaseRequest):
    """Request model for primary directions (table and chart modes)."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=100,
    )

    mode: Literal["table", "chart"] = Field(
        default="table",
        description="主限输出模式：table（主限法时间表与前后窗口，默认）或 chart（主限推进法盘与界主星/希腊签）",
    )


class WesternPrimaryDirectionsChartRequest(WesternPrimaryDirectionsBaseRequest):
    """Internal base contract preserved for WesternTimingRequest compatibility."""


class WesternAspectTimingRequest(
    AnalysisLocationMixin, WesternAspectHitsFields, WesternTimingBaseRequest
):
    """Request model for standalone aspect-hit timing tools."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=20,
        default_span_days=1826,
    )


class WesternProgressionRequest(WesternAspectTimingRequest):
    """Request for a solar arc, secondary progression, tertiary progression, or given-year chart."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "secondary_progression and tertiary_progression use the natal location and do not accept window_start or window_end",
        "tertiary_month_basis and tertiary_house_method require technique='tertiary_progression'",
    )

    technique: Literal[
        "solar_arc",
        "secondary_progression",
        "tertiary_progression",
        "given_year",
    ] = Field(
        description=(
            "solar_arc（太阳弧推进）、secondary_progression（日换年次限盘）、"
            "tertiary_progression（日换月三限盘）或 given_year（分析日盘及年、月小限）"
        )
    )
    tertiary_month_basis: Literal[
        "tropical_month", "sidereal_month", "synodic_month"
    ] = Field(
        default="tropical_month",
        description="三限月长基准（仅 tertiary_progression）：tropical_month（27.321582日，默认）、sidereal_month 或 synodic_month",
    )
    tertiary_house_method: Literal["quotidian_at_progressed_utc", "naibod_in_ra"] = (
        Field(
            default="quotidian_at_progressed_utc",
            description="三限四轴宫位推算（仅 tertiary_progression）：quotidian_at_progressed_utc（默认）或 naibod_in_ra",
        )
    )

    @classmethod
    def batch_context_fields(
        cls, arguments: Mapping[str, object]
    ) -> frozenset[str] | None:
        if arguments.get("technique") in {
            "secondary_progression",
            "tertiary_progression",
        }:
            return frozenset(cls.model_fields) - {"window_start", "window_end"}
        return None

    @model_validator(mode="after")
    def _validate_progression_options(self) -> WesternProgressionRequest:
        if self.technique in {"secondary_progression", "tertiary_progression"} and (
            self.window_start is not None or self.window_end is not None
        ):
            path = "window_start" if self.window_start is not None else "window_end"
            raise PydanticCustomError(
                "invalid_mode_parameters",
                f"{path} 仅可用于 technique='solar_arc' 或 'given_year'",
                {"path": path},
            )
        if self.technique != "tertiary_progression":
            bad = sorted(
                self.model_fields_set
                & {"tertiary_month_basis", "tertiary_house_method"}
            )
            if bad:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    f"{bad[0]} 仅可用于 technique='tertiary_progression'",
                    {"path": bad[0]},
                )
        return self


_OUTER_TRANSIT_BODIES = frozenset({"jupiter", "saturn", "uranus", "neptune", "pluto"})


class WesternZodiacalReleasingRequest(WesternTimingBaseRequest):
    """Request model for zodiacal releasing timing with optional lot/level/window filters."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "max_level=4 limits window to <=90d; max_level=3 limits window to <=5y",
    )

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=100,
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


_TRANSIT_WINDOW_CLOCK = (
    "A date or datetime without an offset is interpreted in UTC. "
    "Use an explicit UTC offset for a local time."
)


class WesternTransitRequest(
    BirthTimeWindowMixin,
    OptionalUnknownBirthHourMixin,
    AnalysisLocationMixin,
    WesternAspectHitsFields,
    _WesternTimingFields,
):
    """Request model for transit chart and optional multi-day or windowed transit scanning."""

    birth_hour: OptionalUnknownBirthHour = None

    input_constraints: ClassVar[tuple[str, ...]] = (
        "window >366d (up to 5y) requires transit_bodies restricted to jupiter..pluto",
        "window_start and window_end use UTC unless given an explicit offset",
    )

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=5,
        default_span_days=30,
        conditional_note="<=366d unless outer-only transit_bodies",
    )

    window_start: str | None = Field(
        default=None,
        description="Inclusive ISO date or datetime. A date starts at UTC midnight. "
        + _TRANSIT_WINDOW_CLOCK,
    )
    window_end: str | None = Field(
        default=None,
        description="Inclusive ISO date or datetime. A date ends at the end of its UTC day. "
        + _TRANSIT_WINDOW_CLOCK,
    )

    transit_bodies: list[TransitBodyName] | None = Field(
        default=None,
        min_length=1,
        description=(
            "Optional subset of transiting planets (sun..pluto). "
            "In single-instant snapshot mode, omitting transit_bodies evaluates all 10 bodies (sun..pluto). "
            "In range scan mode (window_start/window_end), omitting transit_bodies defaults "
            "to the 9 non-lunar bodies (sun, mercury, venus, mars, jupiter, saturn, uranus, neptune, pluto) — "
            "pass transit_bodies containing 'moon' to include Moon aspects & ingresses, or restrict strictly "
            "to outer planets (jupiter..pluto) for up to 5-year range scans."
        ),
    )

    @model_validator(mode="after")
    def _validate_transit_mode_options(self) -> WesternTransitRequest:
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
_DECENNIALS_FIELDS = frozenset(
    {"decennial_start_mode", "decennial_order_type", "decennial_calendar_type"}
)
_RETURN_FIELDS = frozenset({"max_returns"})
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


_TERTIARY_FIELDS = frozenset({"tertiary_month_basis", "tertiary_house_method"})

_ASPECT_HITS_FIELDS = frozenset(WesternAspectHitsFields.model_fields)
_TECHNIQUE_FIELD_GUARDS: tuple[tuple[frozenset[str], frozenset[str], str], ...] = (
    (
        _ANALYSIS_LOCATION_FIELDS,
        _ANALYSIS_LOCATION_TECHNIQUES,
        "solar_return / lunar_return / transit / given_year",
    ),
    (_FIRDARIA_FIELDS, frozenset({"firdaria"}), "firdaria"),
    (_DECENNIALS_FIELDS, frozenset({"decennials"}), "decennials"),
    (
        _TERTIARY_FIELDS,
        frozenset({"tertiary_progression"}),
        "tertiary_progression",
    ),
    (
        _RETURN_FIELDS,
        frozenset({"solar_return", "lunar_return"}),
        "solar_return 或 lunar_return",
    ),
    (
        _PD_SHARED_FIELDS,
        frozenset({"primary_directions", "primary_direction_chart"}),
        "primary_directions 或 primary_direction_chart",
    ),
    (
        _ASPECT_HITS_FIELDS,
        frozenset(
            {
                "solar_return",
                "lunar_return",
                "transit",
                "secondary_progression",
                "tertiary_progression",
                "solar_arc",
                "given_year",
            }
        ),
        "solar_return / lunar_return / transit / secondary_progression / tertiary_progression / solar_arc / given_year",
    ),
)


class WesternTimingRequest(
    _WesternReturnTimingFields,
    WesternFirdariaRequest,
    WesternDecennialsRequest,
    WesternPrimaryDirectionsBaseRequest,
    WesternAspectHitsFields,
):
    """Request model for aggregate western predictive timing analysis."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "window >366d requires omitting 'transit' from techniques",
    )

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=20,
        default_span_days=30,
        conditional_note="<=366d with transit; transit single-bound default 30d",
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
    tertiary_month_basis: Literal[
        "tropical_month", "sidereal_month", "synodic_month"
    ] = Field(
        default="tropical_month",
        description="三限月长基准（仅 techniques 含 tertiary_progression）：tropical_month（默认）、sidereal_month 或 synodic_month",
    )
    tertiary_house_method: Literal["quotidian_at_progressed_utc", "naibod_in_ra"] = (
        Field(
            default="quotidian_at_progressed_utc",
            description="三限四轴宫位推算（仅 techniques 含 tertiary_progression）：quotidian_at_progressed_utc（默认）或 naibod_in_ra",
        )
    )

    @classmethod
    def batch_context_fields(
        cls, arguments: Mapping[str, object]
    ) -> frozenset[str] | None:
        raw_techs = arguments.get("techniques")
        if isinstance(raw_techs, (list, tuple, set, frozenset)):
            techs = {t for t in raw_techs if isinstance(t, str)}
            if techs and not (techs & _ANALYSIS_LOCATION_TECHNIQUES):
                return frozenset(cls.model_fields) - _ANALYSIS_LOCATION_FIELDS
        return None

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
        for guarded_fields, allowed_techniques, tech_label in _TECHNIQUE_FIELD_GUARDS:
            if not (effective_techniques & allowed_techniques):
                bad = sorted(fields_set & guarded_fields)
                if bad:
                    raise PydanticCustomError(
                        "invalid_mode_parameters",
                        f"{bad[0]} 仅在 techniques 包含 {tech_label} 时生效",
                        {"path": bad[0]},
                    )
        return self
