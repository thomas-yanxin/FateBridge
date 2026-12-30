"""Request contracts for western timing."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, ClassVar, Literal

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
from fatebridge.core.requests.mixins import HighLatFallbackMixin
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
_TertiaryMonthBasis = Literal["tropical_month", "sidereal_month", "synodic_month"]
_TertiaryHouseMethod = Literal["quotidian_at_progressed_utc", "naibod_in_ra"]
_DecStart = Literal[
    "sect_light", "saturn", "jupiter", "mars", "sun", "venus", "mercury", "moon"
]
_PdMethod = Literal["placidus", "regiomontanus", "campanus", "alcabitius", "equatorial"]
_PdKey = Literal["ptolemy", "naibod", "cardan", "solar_arc", "van_dam"]
_OUTER_TRANSIT_BODIES = frozenset("jupiter saturn uranus neptune pluto".split())
_PLANETARY_FORBIDDEN = frozenset(
    "orb_limit max_hits analysis_datetime analysis_hour analysis_minute "
    "analysis_place analysis_longitude analysis_latitude analysis_timezone high_latitude_fallback".split()
)
_TRANSIT_CLOCK = "A date or datetime without an offset is interpreted in UTC. Use an explicit UTC offset for a local time."
_D_NO = Literal["nodes_at_end", "nodes_after_mars"]
_D_YB = Literal["fixed_365_2425", "calendar_anniversary"]
_D_DO = Literal["zodiacal", "chaldean"]
_D_DC = Literal["calendar_360", "calendar_365_25"]
_D_PDM = Literal["zodiacal", "mundane"]
_D_PDT = Literal["direct", "converse"]
_D_HT = Literal["profection", "zodiacal_releasing", "firdaria", "decennials"]
_D_PT = Literal[
    "solar_arc", "secondary_progression", "tertiary_progression", "given_year"
]
_D_LOTS = list[Literal["spirit", "fortune", "eros"]] | None
_D_RET_MAX = Annotated[int | None, Field(ge=1, le=500)]
_D_LVL = Annotated[int | None, Field(ge=1, le=4)]
_D_PD_AGE = Annotated[float, Field(gt=0.0, le=150.0)]
_D_PD_WIN = Annotated[int, Field(ge=1, le=50)]
_D_TECH = "Optional timing subset"
_D_WS = "Inclusive ISO date or datetime (starts UTC midnight). " + _TRANSIT_CLOCK
_D_WE = "Inclusive ISO date or datetime (ends UTC day). " + _TRANSIT_CLOCK


def _err(code: str, msg: str, path: str, **extra: object) -> PydanticCustomError:
    return PydanticCustomError(code, msg, {"path": path, **extra})


def _check_span(
    model: TimeWindowMixin,
    *,
    max_days: int | None = None,
    max_years: int | None = None,
    msg: str,
    **extra: object,
) -> None:
    if model.window_start is None or model.window_end is None:
        return
    span = (
        parse_window_bound(model.window_end, is_end=True)
        - parse_window_bound(model.window_start, is_end=False)
    ).total_seconds()
    limit = (
        (max_years * 366 * 86400) if max_years is not None else (max_days or 0) * 86400
    )
    if span > limit:
        raise _err("time_window_too_wide", msg, "window_end", **extra)


def _reject(fset: set[str], disallowed: frozenset[str], msg: str) -> None:
    if bad := sorted(fset & disallowed):
        raise _err("invalid_mode_parameters", msg.format(field=bad[0]), bad[0])


class _WesternTimingFields(
    TimeWindowMixin,
    HighLatFallbackMixin,
    AstroHouseValidatorMixin,
    OptionalAnalysisClockFields,
    WesternChartSystemFields,
    _AstroBirthRequestFields,
):
    """Shared base request fields for western predictive timing techniques (excluding birth_hour)."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=20, default_span_days=1826
    )
    analysis_datetime: str | None = Field(default=None, description="ISO timestamp")

    @model_validator(mode="after")
    def _validate_analysis_datetime(self) -> _WesternTimingFields:
        if self.analysis_datetime is None:
            return self
        try:
            d, (h, m, _), _ = parse_strict_datetime_text(self.analysis_datetime)
        except ValueError as exc:
            raise _err(
                "invalid_analysis_datetime",
                "analysis_datetime 须为 YYYY-MM-DDTHH:MM[:SS][±HH:MM] 格式的有效日期时间",
                "analysis_datetime",
            ) from exc
        if any(
            v is not None and v != exp
            for v, exp in (
                (self.analysis_year, d.year),
                (self.analysis_month, d.month),
                (self.analysis_day, d.day),
                (self.analysis_hour, h),
                (self.analysis_minute, m),
            )
        ):
            raise _err(
                "conflicting_analysis_datetime",
                "analysis_datetime 与 analysis_year/month/day/hour/minute 不一致",
                "analysis_datetime",
            )
        return self


class WesternTimingBaseRequest(_WesternTimingFields):
    """Shared base request model for western predictive timing techniques."""

    birth_hour: int = Field(ge=0, le=23, description="Birth hour (0-23)")


class WesternAspectHitsFields(BaseModel):
    """Shared aspect-orb and optional hit-count cap fields."""

    orb_limit: float = Field(default=1.5, ge=0.0, le=15.0, description="Max orb")
    max_hits: int | None = Field(default=None, ge=1, le=200, description="Hit cap")


class _FirdariaOptionsMixin(BaseModel):
    firdaria_night_order: _D_NO = Field(default="nodes_at_end", description="Order")
    firdaria_year_basis: _D_YB = Field(default="fixed_365_2425", description="Basis")


class _DecennialsOptionsMixin(BaseModel):
    decennial_start_mode: _DecStart = Field(default="sect_light", description="Start")
    decennial_order_type: _D_DO = Field(default="zodiacal", description="Sequence")
    decennial_calendar_type: _D_DC = Field(default="calendar_360", description="Yr")


class _TertiaryOptionsMixin(BaseModel):
    tertiary_month_basis: _TertiaryMonthBasis = Field(
        default="tropical_month", description="月"
    )
    tertiary_house_method: _TertiaryHouseMethod = Field(
        default="quotidian_at_progressed_utc", description="轴"
    )


class _WesternReturnTimingFields(
    AnalysisLocationMixin, WesternAspectHitsFields, WesternTimingBaseRequest
):
    """Shared fields for solar and lunar return timing techniques."""

    max_returns: _D_RET_MAX = Field(default=None, description="Cap on return entries.")


class WesternReturnRequest(_WesternReturnTimingFields):
    """Unified request model for solar return, lunar return, and planetary returns."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "return_type='solar'/'lunar' cap window at <=15y; return_type='planetary' caps window at <=30y",
        "return_type='planetary' forbids solar/lunar relocation, orb/hit, analysis hour/minute/datetime options and requires window for max_returns",
    )
    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=30, conditional_note="solar/lunar<=15y; planetary<=30y"
    )
    return_type: Literal["solar", "lunar", "planetary"] = Field(description="返照类型")

    @classmethod
    def batch_context_fields(
        cls, arguments: Mapping[str, object]
    ) -> frozenset[str] | None:
        if arguments.get("return_type") != "planetary":
            return None
        return frozenset(
            "analysis_year analysis_month analysis_day window_start window_end".split()
        )

    @model_validator(mode="after")
    def _validate_return_options(self) -> WesternReturnRequest:
        if self.return_type == "planetary":
            _reject(
                self.model_fields_set,
                _PLANETARY_FORBIDDEN,
                "{field} 仅可用于 return_type='solar' 或 'lunar'",
            )
            if (
                self.window_start is None
                and self.window_end is None
                and "max_returns" in self.model_fields_set
            ):
                raise _err(
                    "invalid_mode_parameters",
                    "max_returns 仅在传入 window_start 或 window_end 时生效，未传时间窗口时不能显式指定",
                    "max_returns",
                )
            return self
        _check_span(
            self,
            max_years=15,
            msg=f"return_type='{self.return_type}' 时间窗口跨度不能超过 15 年",
            max_span_years=15,
        )
        return self


class WesternHellenisticTimingRequest(
    _FirdariaOptionsMixin, _DecennialsOptionsMixin, WesternTimingBaseRequest
):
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
    technique: _D_HT = Field(description="希腊/古典分期技法")
    lots: _D_LOTS = Field(default=None, min_length=1, description="Lots for ZR")
    max_level: _D_LVL = Field(default=None, description="Max releasing level")

    @model_validator(mode="after")
    def _validate_hellenistic_timing(self) -> WesternHellenisticTimingRequest:
        for fields, owner in (
            (frozenset({"lots", "max_level"}), "zodiacal_releasing"),
            (_FIRDARIA_FIELDS, "firdaria"),
            (_DECENNIALS_FIELDS, "decennials"),
        ):
            if self.technique != owner:
                _reject(
                    self.model_fields_set,
                    fields,
                    f"{{field}} 仅可用于 technique='{owner}'",
                )
        if self.technique in {"profection", "decennials"}:
            _check_span(
                self,
                max_years=20,
                msg=f"technique='{self.technique}' 时间窗口跨度不能超过 20 年",
                max_span_years=20,
            )
        elif self.technique == "zodiacal_releasing":
            _check_span(
                self,
                max_years=100,
                msg="zodiacal_releasing 时间窗口跨度不能超过 100 年",
                max_span_years=100,
            )
            lv = self.max_level if self.max_level is not None else 2
            if lv >= 4:
                _check_span(
                    self,
                    max_days=90,
                    msg="zodiacal_releasing L4 (max_level=4) 时间窗口跨度不能超过 90 天",
                    max_span_days=90,
                    max_level=4,
                )
            elif lv == 3:
                _check_span(
                    self,
                    max_years=5,
                    msg="zodiacal_releasing L3 (max_level=3) 时间窗口跨度不能超过 5 年",
                    max_span_years=5,
                    max_level=3,
                )
        return self


class WesternDecennialsRequest(_DecennialsOptionsMixin, WesternTimingBaseRequest):
    """Request model for Hellenistic Decennials planetary periods."""


class WesternFirdariaRequest(_FirdariaOptionsMixin, WesternTimingBaseRequest):
    """Request model for Firdaria planetary period timing."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=120, default_span_days=7305
    )


class WesternPrimaryDirectionsBaseRequest(WesternTimingBaseRequest):
    """Shared base request model for primary directions and primary directions chart."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(max_span_years=100)
    pd_method: _PdMethod = Field(default="placidus", description="PD method")
    pd_time_key: _PdKey = Field(default="ptolemy", description="PD time key")
    pd_direction_mode: _D_PDM = Field(default="zodiacal", description="PD mode")
    pd_type: _D_PDT = Field(default="direct", description="PD direction")
    pd_aspects: list[int] = Field(
        default_factory=lambda: [0, 60, 90, 120, 180], description="PD aspects"
    )
    pd_max_age_years: _D_PD_AGE = Field(default=100.0, description="PD max age")
    pd_window_size: _D_PD_WIN = Field(default=6, description="PD window cap")


class WesternPrimaryDirectionsRequest(WesternPrimaryDirectionsBaseRequest):
    """Request model for primary directions (table and chart modes)."""

    mode: Literal["table", "chart"] = Field(default="table", description="主限输出模式")


class WesternAspectTimingRequest(
    AnalysisLocationMixin, WesternAspectHitsFields, WesternTimingBaseRequest
):
    """Request model for standalone aspect-hit timing tools."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=20, default_span_days=1826
    )


class WesternProgressionRequest(_TertiaryOptionsMixin, WesternAspectTimingRequest):
    """Request for a solar arc, secondary progression, tertiary progression, or given-year chart."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "secondary_progression and tertiary_progression use the natal location and do not accept window_start or window_end",
        "tertiary_month_basis and tertiary_house_method require technique='tertiary_progression'",
    )
    technique: _D_PT = Field(description="推进技法")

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
            raise _err(
                "invalid_mode_parameters",
                f"{path} 仅可用于 technique='solar_arc' 或 'given_year'",
                path,
            )
        if self.technique != "tertiary_progression":
            _reject(
                self.model_fields_set,
                _TERTIARY_FIELDS,
                "{field} 仅可用于 technique='tertiary_progression'",
            )
        return self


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
    window_start: str | None = Field(default=None, description=_D_WS)
    window_end: str | None = Field(default=None, description=_D_WE)
    transit_bodies: list[TransitBodyName] | None = Field(
        default=None, min_length=1, description="Transiting planets"
    )

    @model_validator(mode="after")
    def _validate_transit_mode_options(self) -> WesternTransitRequest:
        if not (
            self.transit_bodies is not None
            and all(b in _OUTER_TRANSIT_BODIES for b in self.transit_bodies)
        ):
            _check_span(
                self,
                max_days=366,
                msg="包含内行星或未限定仅外行星时，transit_chart 时间窗口跨度不能超过 366 天；仅限定外行星（jupiter/saturn/uranus/neptune/pluto）时最长支持 5 年",
                max_span_days=366,
                outer_only_max_span_years=5,
            )
        return self


_ANALYSIS_LOCATION_FIELDS = frozenset(
    "analysis_place analysis_longitude analysis_latitude analysis_timezone".split()
)
_ANALYSIS_LOCATION_TECHNIQUES = frozenset(
    "solar_return lunar_return transit given_year".split()
)
_FIRDARIA_FIELDS = frozenset(_FirdariaOptionsMixin.model_fields)
_DECENNIALS_FIELDS = frozenset(_DecennialsOptionsMixin.model_fields)
_TERTIARY_FIELDS = frozenset(_TertiaryOptionsMixin.model_fields)
_PD_SHARED_FIELDS = frozenset(
    "pd_method pd_time_key pd_direction_mode pd_type pd_aspects pd_max_age_years pd_window_size".split()
)
_ASPECT_HITS_FIELDS = frozenset(WesternAspectHitsFields.model_fields)
_ASPECT_TECHNIQUES = _ANALYSIS_LOCATION_TECHNIQUES | {
    "secondary_progression",
    "tertiary_progression",
    "solar_arc",
}
_TECHNIQUE_FIELD_GUARDS: tuple[tuple[frozenset[str], frozenset[str], str], ...] = (
    (
        _ANALYSIS_LOCATION_FIELDS,
        _ANALYSIS_LOCATION_TECHNIQUES,
        "solar_return / lunar_return / transit / given_year",
    ),
    (_FIRDARIA_FIELDS, frozenset({"firdaria"}), "firdaria"),
    (_DECENNIALS_FIELDS, frozenset({"decennials"}), "decennials"),
    (_TERTIARY_FIELDS, frozenset({"tertiary_progression"}), "tertiary_progression"),
    (
        frozenset({"max_returns"}),
        frozenset({"solar_return", "lunar_return"}),
        "solar_return 或 lunar_return",
    ),
    (
        _PD_SHARED_FIELDS,
        frozenset({"primary_directions", "primary_direction_chart"}),
        "primary_directions 或 primary_direction_chart",
    ),
    (_ASPECT_HITS_FIELDS, _ASPECT_TECHNIQUES, " / ".join(sorted(_ASPECT_TECHNIQUES))),
)


class WesternTimingRequest(
    _TertiaryOptionsMixin,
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
        default=None, min_length=1, description=_D_TECH
    )

    @classmethod
    def batch_context_fields(
        cls, arguments: Mapping[str, object]
    ) -> frozenset[str] | None:
        raw = arguments.get("techniques")
        if isinstance(raw, (list, tuple, set, frozenset)):
            techs = {t for t in raw if isinstance(t, str)}
            if techs and not (techs & _ANALYSIS_LOCATION_TECHNIQUES):
                return frozenset(cls.model_fields) - _ANALYSIS_LOCATION_FIELDS
        return None

    @model_validator(mode="after")
    def _validate_western_timing_guards(self) -> WesternTimingRequest:
        effective = set(self.techniques) if self.techniques is not None else None
        if effective is None or "transit" in effective:
            _check_span(
                self,
                max_days=366,
                msg="western_timing 包含 transit 时，时间窗口跨度不能超过 366 天；长跨度查询请从 techniques 中排除 transit",
                max_span_days=366,
            )
        if effective is not None:
            for guarded, allowed, label in _TECHNIQUE_FIELD_GUARDS:
                if not (effective & allowed):
                    _reject(
                        self.model_fields_set,
                        guarded,
                        f"{{field}} 仅在 techniques 包含 {label} 时生效",
                    )
        return self
