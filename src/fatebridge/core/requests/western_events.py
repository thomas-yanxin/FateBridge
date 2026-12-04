"""Request contracts for western events."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.requests.base import (
    AnalysisDateFields,
    AstroHouseValidatorMixin,
    CardinalIngress,
    FateBridgeBaseRequest,
    WesternChartSystemFields,
    apply_place_location,
)
from fatebridge.core.requests.western_lifespan import AstroLifespanRequest
from fatebridge.core.time_window import TimeWindowMixin, WindowPolicy
from fatebridge.core.western_clock_origin import event_wall_datetime
from fatebridge.utils.house_systems import TWELVE_HOUSE_SYSTEM_NOTE, HouseSystem


class AstroMundaneRequest(
    AstroHouseValidatorMixin, WesternChartSystemFields, FateBridgeBaseRequest
):
    """Request model for the 世俗入宫盘 (mundane ingress) tool — cast at a solar ingress, no birth data."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "requires analysis_place OR (analysis_longitude and analysis_latitude)",
    )

    name: str | None = Field(default=None, description="Optional chart name")
    analysis_year: int = Field(description="Civil year of the ingress, e.g. 2026")
    ingress_term: CardinalIngress = Field(
        default="vernal_equinox",
        description="Cardinal ingress: vernal_equinox (春分) / summer_solstice (夏至) / autumnal_equinox (秋分) / winter_solstice (冬至)",
    )
    analysis_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="Observation longitude (e.g. capital / place of interest; optional when analysis_place is given)",
    )
    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Observation latitude (optional when analysis_place is given)",
    )
    analysis_place: str | None = Field(
        default=None,
        description="起盘地点名称（支持离线地名库自动补全 analysis_longitude / analysis_latitude / analysis_timezone）",
    )
    analysis_timezone: str = Field(
        default="+08:00", description="Observation timezone (IANA name or UTC offset)"
    )
    high_latitude_fallback: Literal["error", "porphyry", "whole_sign"] = Field(
        default="error",
        description="Fallback when quadrant houses fail at high latitudes (|lat| >= 66.5°): error (default), porphyry, or whole_sign.",
    )

    @model_validator(mode="after")
    def _resolve_mundane_place(self) -> "AstroMundaneRequest":
        apply_place_location(
            self,
            place_field="analysis_place",
            lon_field="analysis_longitude",
            lat_field="analysis_latitude",
            tz_field="analysis_timezone",
        )
        if self.analysis_longitude is None or self.analysis_latitude is None:
            missing_path = (
                "analysis_longitude"
                if self.analysis_longitude is None
                else "analysis_latitude"
            )
            raise PydanticCustomError(
                "missing_coordinates",
                "需要 analysis_longitude / analysis_latitude，或提供 FateBridge 支持的 analysis_place 以补全坐标",
                {"path": missing_path},
            )
        return self

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"analysis_place"})


class AstroExtraReturnsRequest(
    TimeWindowMixin, AnalysisDateFields, AstroLifespanRequest
):
    """Request model for the 多重回归 (Saturn/Jupiter/node returns) tool."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=30,
        default_span_days=3653,
    )
    max_returns: int | None = Field(
        default=None,
        ge=1,
        le=500,
        description="Optional cap on returns_in_window per body when window_start or window_end is set (default null returns all passes in window).",
    )

    @model_validator(mode="after")
    def _validate_extra_returns_window_options(self) -> "AstroExtraReturnsRequest":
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


class LillyRadicalityContext(BaseModel):
    """Optional caller reports for source exceptions, never inferred facts."""

    model_config = ConfigDict(extra="forbid")
    figure_origin: Literal["propounded_question", "timed_event", "unknown"] | None = (
        Field(
            default=None,
            description="Optional reported origin; timed_event only supplies context for the p122 exception, not a complete event-astrology method. Omission uses this API's question-instant convention.",
        )
    )
    very_young_querent_reported: StrictBool | None = None
    rising_description_agreement_reported: StrictBool | None = None
    age_degree_agreement_reported: StrictBool | None = None
    event_time_certain_reported: StrictBool | None = Field(
        default=None,
        description="Caller reports a certain event instant; a valid date or known question time does not establish this.",
    )
    principal_significators_very_strong_reported: StrictBool | None = None
    seventh_cusp_afflicted_reported: StrictBool | None = None
    seventh_lord_impeded_reported: StrictBool | None = None
    seventh_lord_unfortunate_reported: StrictBool | None = None
    equal_fortune_infortune_testimonies_reported: StrictBool | None = Field(
        default=None,
        description="Reported testimony balance; not derived from p115 weighted score0. All context reports are unverified and optional.",
    )


class WesternEventClockFields(
    AstroHouseValidatorMixin, WesternChartSystemFields, FateBridgeBaseRequest
):
    """Shared analysis clock, location, UT1 earth-rotation, and Regiomontanus defaults for horary/election."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "requires analysis_place OR (analysis_longitude and analysis_latitude)",
        "analysis_clock_basis='civil' requires analysis_timezone (or analysis_place); otherwise omit analysis_timezone",
    )

    input_profile: ClassVar[str | None] = "location"
    profile_fields: ClassVar[tuple[str, ...] | None] = (
        "analysis_timezone",
        "analysis_place",
        "analysis_longitude",
        "analysis_latitude",
        "analysis_clock_basis",
        "analysis_calendar",
        "analysis_hour_origin",
        "ut1_source",
    )

    name: str | None = Field(default=None, description="Optional chart name")
    analysis_hour_origin: Literal["midnight", "noon"] = Field(
        default="midnight",
        description="Hour-label origin, independent of civil/LMT/LAT: midnight(default) hour0=00:00; noon hour0=same-date12:00 and hour12..23=next-date00:00..11:00. Select noon only for confirmed noon-based labels, e.g. Lilly1647 pp30-31 ephemeris tables, not all charts. Nominal labels, not elapsed duration, timezone or JD epoch correction. Calendar and day carry normalize before timezone validation.",
    )
    analysis_calendar: Literal["proleptic_gregorian", "julian"] = Field(
        default="proleptic_gregorian",
        description="Explicit calendar for event date labels; CE year starts Jan1. No country reform, March25 year rollover or historical clock inferred. Converted before the supplied timezone is applied.",
    )
    analysis_year: int = Field(description="Year of the event moment")
    analysis_month: int = Field(
        ge=1, le=12, description="Month of the event moment (1-12)"
    )
    analysis_day: int = Field(ge=1, le=31, description="Day of the event moment (1-31)")
    analysis_hour: int = Field(
        ge=0, le=23, description="Hour of the event moment (0-23)"
    )
    analysis_minute: int = Field(
        default=0, ge=0, le=59, description="Minute of the event moment"
    )
    analysis_second: int = Field(
        default=0,
        ge=0,
        le=59,
        strict=True,
        description="Confirmed whole second of the event clock label (0-59); omitted defaults to 0. Fractional seconds and second 60 are unsupported.",
    )
    analysis_clock_basis: Literal[
        "civil", "local_mean_solar", "local_apparent_solar"
    ] = Field(
        default="civil",
        description="Explicit event clock: civil zone clock, local mean solar (UT1 + east longitude/360), or geocentric local apparent solar (adds EOT). Do not infer an original author's clock by fitting the chart. Solar labels require analysis_timezone omitted/null.",
    )
    ut1_source: Literal["swiss_delta_t", "iers_c04"] = Field(
        default="swiss_delta_t",
        description="Earth-rotation source: modeled Swiss Delta T(default), or pinned IERS20 C04 final daily data,1962-01-01T00:00UTC..2026-09-19T00:00UTC. C04 uses declared TT interpolation and tidal corrections; managed houses/horizons also apply polar motion and source-qualified celestial-pole offsets. No out-of-range prediction, extrapolation or model fallback. Geocentric TT longitude-event searches need no trial UT1; houses and horizons require covered epochs.",
    )
    analysis_timezone: str | None = Field(
        default=None,
        description="Civil timezone (IANA or UTC offset). Required under civil analysis_clock_basis unless resolved from analysis_place. Solar clock bases must omit/null this field to prevent double correction.",
    )
    analysis_utc_offset: str | None = Field(
        default=None,
        description="Confirmed civil UTC offset (±HH:MM or ±HH:MM:SS) for disambiguating DST folds under civil analysis_clock_basis; solar clock bases must omit/null this field.",
    )
    analysis_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="Longitude where the chart is cast (optional when analysis_place is given)",
    )
    analysis_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Latitude where the chart is cast (optional when analysis_place is given)",
    )
    analysis_place: str | None = Field(
        default=None,
        description="起盘地点名称（支持离线地名库自动补全 analysis_longitude / analysis_latitude 及民用时钟下的 analysis_timezone）",
    )
    house_system: HouseSystem = Field(
        default="regiomontanus",
        description="Canonical snake_case house system name; 'regiomontanus' is traditional for horary and elections."
        + TWELVE_HOUSE_SYSTEM_NOTE,
    )

    @model_validator(mode="after")
    def _resolve_event_place_and_clock(self) -> "WesternEventClockFields":
        if self.analysis_hour_origin == "noon":
            try:
                event_wall_datetime(
                    self.analysis_year,
                    self.analysis_month,
                    self.analysis_day,
                    self.analysis_hour,
                    self.analysis_minute,
                    self.analysis_calendar,
                    "noon",
                    second=self.analysis_second,
                )
            except (ValueError, TypeError):
                raise PydanticCustomError(
                    "invalid_clock_origin_datetime",
                    "无效的正午起算日期／小时标签，或最终钟面超出支持范围",
                    {"path": "analysis_datetime"},
                ) from None
        if self.analysis_clock_basis != "civil" and self.analysis_timezone is not None:
            raise PydanticCustomError(
                "conflicting_solar_clock_timezone",
                "Solar clock must omit analysis_timezone",
                {"path": "analysis_timezone"},
            )
        if (
            self.analysis_clock_basis != "civil"
            and self.analysis_utc_offset is not None
        ):
            raise PydanticCustomError(
                "conflicting_solar_clock_offset",
                "Solar clock must omit analysis_utc_offset",
                {"path": "analysis_utc_offset"},
            )
        apply_place_location(
            self,
            place_field="analysis_place",
            lon_field="analysis_longitude",
            lat_field="analysis_latitude",
            tz_field="analysis_timezone",
            resolve_tz=self.analysis_clock_basis == "civil",
        )
        if self.analysis_longitude is None or self.analysis_latitude is None:
            missing_path = (
                "analysis_longitude"
                if self.analysis_longitude is None
                else "analysis_latitude"
            )
            raise PydanticCustomError(
                "missing_coordinates",
                "需要 analysis_longitude / analysis_latitude，或提供 FateBridge 支持的 analysis_place 以补全坐标",
                {"path": missing_path},
            )
        if self.analysis_clock_basis == "civil" and not (
            self.analysis_timezone and self.analysis_timezone.strip()
        ):
            raise PydanticCustomError(
                "missing_timezone",
                "民用时钟需要明确提供 analysis_timezone，或提供 FateBridge 支持的 analysis_place 以补全时区",
                {"path": "analysis_timezone"},
            )
        return self

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"analysis_place"})


class AstroHoraryRequest(WesternEventClockFields):
    """Request model for the 卜卦 (horary) tool — chart cast at the question moment."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "quesited_house cannot be combined with a non-general category",
    )

    category: Literal[
        "general",
        "wealth",
        "family",
        "property",
        "marriage",
        "lawsuit",
        "theft",
        "travel",
        "career",
        "hope",
        "enemy",
    ] = Field(
        default="general",
        description=(
            "Question topic, selecting the quesited house: general/wealth/family/"
            "property/marriage/lawsuit/theft/travel/career/hope/enemy; "
            "生死、疾病与生育临床判断不开放"
        ),
    )
    quesited_house: int | None = Field(
        default=None,
        ge=1,
        le=12,
        description="Optional explicit quesited house (1-12) without topic mapping; conflicts with non-general category.",
    )
    orb_profile: Literal["lilly_1647_p107_first", "lilly_1647_p107_second"] = Field(
        default="lilly_1647_p107_first",
        description="Lilly1647 p107 printed full-orb column. Both source variants are supported; pair radius is their half-sum. First column matches the printed Saturn/Venus moiety example.",
    )
    radicality_context: LillyRadicalityContext | None = Field(
        default=None,
        description="Optional already-known reports for Lilly pp121-123 prerequisites and exceptions. Unknown reports remain unknown; do not infer age, appearance, affliction or event certainty to clear a caution.",
    )
    turned_from_house: int | None = Field(
        default=None,
        ge=1,
        le=12,
        description="Optional base house (1-12) for derived/turned horary questions (e.g. 7 for partner).",
    )
    turned_house: int | None = Field(
        default=None,
        ge=1,
        le=12,
        description="Optional derived house offset (1-12) counted from turned_from_house (or quesited_house), e.g. 5th from 7th = 11th radical house.",
    )

    @model_validator(mode="after")
    def _validate_quesited_house_category(self) -> "AstroHoraryRequest":
        if self.quesited_house is not None and self.category != "general":
            raise PydanticCustomError(
                "conflicting_quesited_selector",
                "quesited_house 与非 general 的 category 不能同时指定",
                {"path": "quesited_house"},
            )
        return self


class AstroElectionRequest(WesternEventClockFields):
    """Request model for the 择日 (electional) tool — chart cast at the candidate moment."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "max_candidate_windows requires search_window_hours > 0",
    )

    topic_id: Literal[
        "marriage",
        "business",
        "move_in",
        "buy_property",
        "trade",
        "buy_car",
        "contract",
        "travel",
        "job_hunt",
        "general",
    ] = Field(
        default="general",
        description=(
            "Undertaking type, selecting the rule pack: general (default)/marriage/business/move_in/"
            "buy_property/trade/buy_car/contract/travel/job_hunt"
        ),
    )
    search_window_hours: int = Field(
        default=0,
        ge=0,
        le=168,
        description=(
            "Optional candidate window scanner duration (hours, 0..168). When > 0, "
            "samples forward chronologically in steps of max(1, search_window_hours // 24) hours from "
            "analysis datetime (0..search_window_hours inclusive) and reports observable astronomical conditions."
        ),
    )
    max_candidate_windows: int | None = Field(
        default=None,
        ge=1,
        le=169,
        description="Optional cap on candidate windows returned when search_window_hours > 0 (default null returns all scanned windows).",
    )

    @model_validator(mode="after")
    def _validate_candidate_window_options(self) -> "AstroElectionRequest":
        if (
            self.search_window_hours == 0
            and "max_candidate_windows" in self.model_fields_set
        ):
            raise PydanticCustomError(
                "invalid_mode_parameters",
                "max_candidate_windows 仅在 search_window_hours > 0 时生效，请先设置 search_window_hours 或省略该参数",
                {"path": "max_candidate_windows"},
            )
        return self
