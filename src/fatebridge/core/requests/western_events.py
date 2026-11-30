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
    TimeWindowMixin,
    WesternChartSystemFields,
    apply_place_location,
)
from fatebridge.core.requests.western_lifespan import AstroLifespanRequest
from fatebridge.core.time_window import WindowPolicy
from fatebridge.utils.house_systems import TWELVE_HOUSE_SYSTEM_NOTE


class AstroMundaneRequest(
    AstroHouseValidatorMixin, WesternChartSystemFields, FateBridgeBaseRequest
):
    """Request model for the 世俗入宫盘 (mundane ingress) tool — cast at a solar ingress, no birth data."""

    name: str | None = Field(default=None, description="Optional chart name")
    year: int = Field(description="Civil year of the ingress, e.g. 2026")
    ingress_term: CardinalIngress = Field(
        default="vernal_equinox",
        description="Cardinal ingress: vernal_equinox (春分) / summer_solstice (夏至) / autumnal_equinox (秋分) / winter_solstice (冬至)",
    )
    longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="Observation longitude (e.g. capital / place of interest; optional when place is given)",
    )
    latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Observation latitude (optional when place is given)",
    )
    place: str | None = Field(
        default=None,
        description="起盘地点名称（支持离线地名库自动补全 longitude / latitude / timezone_name）",
    )
    timezone_name: str = Field(
        default="+08:00", description="Observation timezone (IANA name or UTC offset)"
    )

    @model_validator(mode="after")
    def _resolve_mundane_place(self) -> "AstroMundaneRequest":
        apply_place_location(self, tz_field="timezone_name")
        if self.longitude is None or self.latitude is None:
            missing_path = "longitude" if self.longitude is None else "latitude"
            raise PydanticCustomError(
                "missing_coordinates",
                "需要 longitude / latitude，或提供 FateBridge 支持的 place 以补全坐标",
                {"path": missing_path},
            )
        return self

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"place"})


class AstroExtraReturnsRequest(
    TimeWindowMixin, AnalysisDateFields, AstroLifespanRequest
):
    """Request model for the 多重回归 (Saturn/Jupiter/node returns) tool."""

    window_policy: ClassVar[WindowPolicy] = WindowPolicy(
        max_span_years=30,
        max_items=10,
        default_span_days=3653,
    )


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
    """Shared location, UT1 earth-rotation, and Regiomontanus defaults for horary/election."""

    name: str | None = Field(default=None, description="Optional chart name")
    ut1_source: Literal["swiss_delta_t", "iers_c04"] = Field(
        default="swiss_delta_t",
        description="Earth-rotation source: modeled Swiss Delta T(default), or pinned IERS20 C04 final daily data,1962-01-01T00:00UTC..2026-09-19T00:00UTC. C04 uses declared TT interpolation and tidal corrections; managed houses/horizons also apply polar motion and source-qualified celestial-pole offsets. No out-of-range prediction,extrapolation or model fallback; no clock-record or absolute-accuracy certification. Geocentric TT longitude-event searches need no trial UT1; houses and horizons require covered epochs.",
    )
    timezone_name: str | None = Field(
        default=None,
        description="Civil timezone (IANA or UTC offset). Required under civil clock_basis unless resolved from place. Solar clock bases must omit/null this field to prevent double correction.",
    )
    longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        description="Longitude where the chart is cast (optional when place is given)",
    )
    latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        description="Latitude where the chart is cast (optional when place is given)",
    )
    place: str | None = Field(
        default=None,
        description="起盘地点名称（支持离线地名库自动补全 longitude / latitude 及民用时钟下的 timezone_name）",
    )
    house_system: int | str = Field(
        default="R",
        description="House system, any convention (SE letter / key / integer "
        "code 0..8); Regiomontanus (R, code 2) is traditional for horary and elections."
        + TWELVE_HOUSE_SYSTEM_NOTE,
    )

    @model_validator(mode="after")
    def _resolve_event_place(self) -> "WesternEventClockFields":
        clock_basis = getattr(
            self,
            "question_clock_basis",
            getattr(self, "candidate_clock_basis", "civil"),
        )
        apply_place_location(
            self, tz_field="timezone_name", resolve_tz=clock_basis == "civil"
        )
        if self.longitude is None or self.latitude is None:
            missing_path = "longitude" if self.longitude is None else "latitude"
            raise PydanticCustomError(
                "missing_coordinates",
                "需要 longitude / latitude，或提供 FateBridge 支持的 place 以补全坐标",
                {"path": missing_path},
            )
        if clock_basis == "civil" and not (
            self.timezone_name and self.timezone_name.strip()
        ):
            raise PydanticCustomError(
                "missing_timezone",
                "民用时钟需要明确提供 timezone_name，或提供 FateBridge 支持的 place 以补全时区",
                {"path": "timezone_name"},
            )
        return self

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"place"})


class AstroHoraryRequest(WesternEventClockFields):
    """Request model for the 卜卦 (horary) tool — chart cast at the question moment."""

    question_hour_origin: Literal["midnight", "noon"] = Field(
        default="midnight",
        description="Hour-label origin, independent of civil/LMT/LAT: midnight(default) hour0=00:00; noon hour0=same-date12:00 and hour12..23=next-date00:00..11:00. Select noon only for confirmed noon-based labels, e.g. Lilly1647 pp30-31 ephemeris tables, not all charts. Nominal labels, not elapsed duration, timezone or JD epoch correction. Calendar and day carry normalize before timezone validation.",
    )
    question_year: int = Field(description="Year the question was asked")
    question_calendar: Literal["proleptic_gregorian", "julian"] = Field(
        default="proleptic_gregorian",
        description="Explicit calendar for question date labels; CE year starts Jan1. No country reform, March25 year rollover or historical clock inferred. Converted before the supplied timezone is applied.",
    )
    question_month: int = Field(
        ge=1, le=12, description="Month the question was asked (1-12)"
    )
    question_day: int = Field(
        ge=1, le=31, description="Day the question was asked (1-31)"
    )
    question_hour: int = Field(
        ge=0, le=23, description="Hour the question was asked (0-23)"
    )
    question_minute: int = Field(
        default=0, ge=0, le=59, description="Minute the question was asked"
    )
    question_second: int = Field(
        default=0,
        ge=0,
        le=59,
        strict=True,
        description="Confirmed whole second of the question clock label (0-59); omitted defaults to0. Fractional seconds and second60 are unsupported. Input resolution does not certify the original record's accuracy.",
    )
    question_clock_basis: Literal[
        "civil", "local_mean_solar", "local_apparent_solar"
    ] = Field(
        default="civil",
        description="Explicit question clock: civil zone clock, local mean solar (UT1 + east longitude/360), or geocentric local apparent solar (adds EOT). Do not infer an original author's clock by fitting the chart. Solar labels require timezone_name omitted/null.",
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
    include_inactive_fortitude_rows: bool = Field(
        default=False,
        description="Whether audit output expands all 0-contribution inactive fortitude rows per planet (default false keeps row_catalog + active/unknown rows + inactive_row_codes).",
    )

    @model_validator(mode="after")
    def _exclusive_question_clock(self) -> "AstroHoraryRequest":
        if self.question_clock_basis != "civil" and self.timezone_name is not None:
            raise PydanticCustomError(
                "conflicting_solar_clock_timezone",
                "Solar question clock must omit timezone_name",
                {"path": "timezone_name"},
            )
        return self


class AstroElectionRequest(WesternEventClockFields):
    """Request model for the 择日 (electional) tool — chart cast at the candidate moment."""

    candidate_hour_origin: Literal["midnight", "noon"] = Field(
        default="midnight",
        description="Explicit hour-label origin: midnight(default) hour0=00:00; noon hour0=same-date12:00 and hour12..23=next-date00:00..11:00. Confirm the source convention first; independent of civil/LMT/LAT, never an elapsed duration, timezone offset or automatic historical inference. Normalize calendar/day carry before applying timezone.",
    )
    candidate_calendar: Literal["proleptic_gregorian", "julian"] = Field(
        default="proleptic_gregorian",
        description="Explicit calendar for candidate date labels; CE Jan1 years, no automatic regional reform or old-style year/clock reconstruction. Normalize date labels before applying timezone.",
    )
    candidate_year: int = Field(
        description="Year of the candidate moment being evaluated"
    )
    candidate_month: int = Field(
        ge=1, le=12, description="Month of the candidate moment (1-12)"
    )
    candidate_day: int = Field(
        ge=1, le=31, description="Day of the candidate moment (1-31)"
    )
    candidate_hour: int = Field(
        ge=0, le=23, description="Hour of the candidate moment (0-23)"
    )
    candidate_minute: int = Field(
        default=0, ge=0, le=59, description="Minute of the candidate moment"
    )
    candidate_second: int = Field(
        default=0,
        ge=0,
        le=59,
        strict=True,
        description="Confirmed whole second of the candidate clock label (0-59); omitted defaults to0. Fractional seconds and second60 are unsupported. Input resolution does not certify the original record's accuracy.",
    )
    candidate_clock_basis: Literal[
        "civil", "local_mean_solar", "local_apparent_solar"
    ] = Field(
        default="civil",
        description="Explicit candidate clock: civil, local mean solar (UT1 + east longitude/360), or geocentric local apparent solar (adds EOT). Solar labels require timezone_name omitted/null; unknown original clocks stay unknown.",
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
        default="marriage",
        description=(
            "Undertaking type, selecting the rule pack: marriage/business/move_in/"
            "buy_property/trade/buy_car/contract/travel/job_hunt/general; 不提供医疗择时"
        ),
    )
    search_window_hours: int = Field(
        default=0,
        ge=0,
        le=168,
        description=(
            "Optional candidate window scanner duration (hours, 0..168). When > 0, "
            "scans forward in steps of max(1, search_window_hours // 24) hours from "
            "candidate datetime (0..search_window_hours inclusive) for top non-VOC, "
            "benefic-supported windows."
        ),
    )
    max_candidate_windows: int | None = Field(
        default=5,
        ge=1,
        le=169,
        description="Maximum candidate windows returned when search_window_hours > 0 (default 5; null returns all scanned windows).",
    )

    @model_validator(mode="after")
    def _exclusive_candidate_clock(self) -> "AstroElectionRequest":
        if self.candidate_clock_basis != "civil" and self.timezone_name is not None:
            raise PydanticCustomError(
                "conflicting_solar_clock_timezone",
                "Solar candidate clock must omit timezone_name",
                {"path": "timezone_name"},
            )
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
