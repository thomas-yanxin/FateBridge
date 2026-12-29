"""Request contracts for western events."""

from __future__ import annotations

from collections.abc import Mapping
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
    analysis_timezone: str | None = Field(
        default=None,
        description="Observation timezone (IANA name or UTC offset; auto-resolved when analysis_place is given)",
    )
    high_latitude_fallback: Literal["error", "porphyry", "whole_sign"] = Field(
        default="error",
        description="Fallback when the requested quadrant houses cannot be computed: error (default), porphyry, or whole_sign.",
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
        if not (self.analysis_timezone and self.analysis_timezone.strip()):
            raise PydanticCustomError(
                "missing_timezone",
                "需要 analysis_timezone（IANA 时区或 UTC 偏移），或提供 FateBridge 支持的 analysis_place 自动补全时区",
                {"path": "analysis_timezone"},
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


class WesternEventChartRequest(WesternChartSystemFields, FateBridgeBaseRequest):
    """Unified request model for horary, electional, and mundane ingress charts."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "requires analysis_place OR (analysis_longitude and analysis_latitude)",
        "house_system defaults to 'regiomontanus' for horary/election and 'placidus' for mundane_ingress",
        "event_kind='horary'/'election' require analysis_month/analysis_day/analysis_hour",
        "event_kind='mundane_ingress' forbids horary/election fields and sub-annual clock overrides",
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

    event_kind: Literal["horary", "election", "mundane_ingress"] = Field(
        description=(
            "事件占星盘型：horary（卜卦盘）、election（择日盘）或 "
            "mundane_ingress（世俗二分二至入宫盘）"
        )
    )
    name: str | None = Field(default=None, description="Optional chart name")
    house_system: HouseSystem | None = Field(  # type: ignore[assignment]
        default=None,
        description=(
            "Canonical snake_case house system name; defaults to 'regiomontanus' for "
            "horary/election and 'placidus' for mundane_ingress."
        )
        + TWELVE_HOUSE_SYSTEM_NOTE,
    )
    analysis_year: int = Field(description="Year of the event / ingress moment")
    analysis_month: int | None = Field(
        default=None,
        ge=1,
        le=12,
        description="Month of the event moment (1-12; horary/election only)",
    )
    analysis_day: int | None = Field(
        default=None,
        ge=1,
        le=31,
        description="Day of the event moment (1-31; horary/election only)",
    )
    analysis_hour: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="Hour of the event moment (0-23; horary/election only)",
    )
    analysis_minute: int = Field(
        default=0, ge=0, le=59, description="Minute of the event moment"
    )
    analysis_second: int = Field(
        default=0,
        ge=0,
        le=59,
        strict=True,
        description="Confirmed whole second of the event clock label (0-59)",
    )
    analysis_clock_basis: Literal[
        "civil", "local_mean_solar", "local_apparent_solar"
    ] = Field(
        default="civil", description="Explicit event clock basis (horary/election only)"
    )
    analysis_calendar: Literal["proleptic_gregorian", "julian"] = Field(
        default="proleptic_gregorian",
        description="Explicit calendar for horary/election event date labels",
    )
    analysis_hour_origin: Literal["midnight", "noon"] = Field(
        default="midnight", description="Hour-label origin for horary/election"
    )
    ut1_source: Literal["swiss_delta_t", "iers_c04"] = Field(
        default="swiss_delta_t", description="Earth-rotation source for horary/election"
    )
    analysis_timezone: str | None = Field(
        default=None,
        description="Civil timezone (IANA or UTC offset); defaults to '+08:00' for mundane_ingress",
    )
    analysis_utc_offset: str | None = Field(
        default=None,
        description="Confirmed civil UTC offset (±HH:MM or ±HH:MM:SS) for DST fold disambiguation",
    )
    analysis_longitude: float | None = Field(default=None, ge=-180, le=180)
    analysis_latitude: float | None = Field(default=None, ge=-90, le=90)
    analysis_place: str | None = Field(
        default=None,
        description="起盘地点名称（支持离线地名库自动补全坐标与民用时区）",
    )
    # horary fields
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
    ] = "general"
    quesited_house: int | None = Field(default=None, ge=1, le=12)
    orb_profile: Literal["lilly_1647_p107_first", "lilly_1647_p107_second"] = (
        "lilly_1647_p107_first"
    )
    radicality_context: LillyRadicalityContext | None = None
    turned_from_house: int | None = Field(default=None, ge=1, le=12)
    turned_house: int | None = Field(default=None, ge=1, le=12)
    # election fields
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
    ] = "general"
    search_window_hours: int = Field(default=0, ge=0, le=168)
    max_candidate_windows: int | None = Field(default=None, ge=1, le=169)
    # mundane fields
    ingress_term: CardinalIngress = Field(
        default="vernal_equinox",
        description="Cardinal ingress (mundane_ingress only): vernal_equinox/summer_solstice/autumnal_equinox/winter_solstice",
    )
    high_latitude_fallback: Literal["error", "porphyry", "whole_sign"] = Field(
        default="error",
        description="High-latitude quadrant fallback (mundane_ingress only)",
    )

    @classmethod
    def batch_context_fields(
        cls, arguments: Mapping[str, object]
    ) -> frozenset[str] | None:
        if arguments.get("event_kind") == "mundane_ingress":
            return frozenset(
                {
                    "analysis_year",
                    "analysis_place",
                    "analysis_longitude",
                    "analysis_latitude",
                    "analysis_timezone",
                }
            )
        return None

    @model_validator(mode="after")
    def _validate_event_kind(self) -> "WesternEventChartRequest":
        horary_fields = frozenset(
            {
                "category",
                "quesited_house",
                "orb_profile",
                "radicality_context",
                "turned_from_house",
                "turned_house",
            }
        )
        election_fields = frozenset(
            {"topic_id", "search_window_hours", "max_candidate_windows"}
        )
        mundane_fields = frozenset({"ingress_term", "high_latitude_fallback"})
        mundane_forbidden_clock = frozenset(
            {
                "analysis_month",
                "analysis_day",
                "analysis_hour",
                "analysis_minute",
                "analysis_second",
                "analysis_clock_basis",
                "analysis_calendar",
                "analysis_hour_origin",
                "ut1_source",
                "analysis_utc_offset",
            }
        )
        fields_set = self.model_fields_set
        for group, owner in (
            (horary_fields, "horary"),
            (election_fields, "election"),
            (mundane_fields, "mundane_ingress"),
        ):
            if self.event_kind != owner:
                bad = sorted(fields_set & group)
                if bad:
                    raise PydanticCustomError(
                        "invalid_mode_parameters",
                        f"{bad[0]} 仅可用于 event_kind='{owner}'",
                        {"path": bad[0]},
                    )
        if self.event_kind == "mundane_ingress":
            bad_clock = sorted(fields_set & mundane_forbidden_clock)
            if bad_clock:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    f"{bad_clock[0]} 不适用于 event_kind='mundane_ingress'",
                    {"path": bad_clock[0]},
                )

        if "house_system" in fields_set and self.house_system is None:
            raise PydanticCustomError(
                "invalid_house_system",
                "house_system must be a supported canonical snake_case house system name.",
            )
        effective_house: HouseSystem = (
            self.house_system
            if self.house_system is not None
            else (
                "placidus" if self.event_kind == "mundane_ingress" else "regiomontanus"
            )
        )
        self.house_system = effective_house

        if self.event_kind == "mundane_ingress":
            mreq = AstroMundaneRequest(
                name=self.name,
                analysis_year=self.analysis_year,
                ingress_term=self.ingress_term,
                analysis_longitude=self.analysis_longitude,
                analysis_latitude=self.analysis_latitude,
                analysis_place=self.analysis_place,
                analysis_timezone=self.analysis_timezone,
                house_system=effective_house,
                zodiac_type=self.zodiac_type,
                high_latitude_fallback=self.high_latitude_fallback,
            )
            self.analysis_longitude = mreq.analysis_longitude
            self.analysis_latitude = mreq.analysis_latitude
            self.analysis_timezone = mreq.analysis_timezone
            return self

        for required_part in ("analysis_month", "analysis_day", "analysis_hour"):
            if getattr(self, required_part) is None:
                raise PydanticCustomError(
                    "missing_event_clock",
                    f"event_kind='{self.event_kind}' 须提供 {required_part}",
                    {"path": required_part},
                )
        assert self.analysis_month is not None
        assert self.analysis_day is not None
        assert self.analysis_hour is not None

        common_clock: dict[str, object] = {
            "name": self.name,
            "analysis_hour_origin": self.analysis_hour_origin,
            "analysis_calendar": self.analysis_calendar,
            "analysis_year": self.analysis_year,
            "analysis_month": self.analysis_month,
            "analysis_day": self.analysis_day,
            "analysis_hour": self.analysis_hour,
            "analysis_minute": self.analysis_minute,
            "analysis_second": self.analysis_second,
            "analysis_clock_basis": self.analysis_clock_basis,
            "ut1_source": self.ut1_source,
            "analysis_timezone": self.analysis_timezone,
            "analysis_utc_offset": self.analysis_utc_offset,
            "analysis_longitude": self.analysis_longitude,
            "analysis_latitude": self.analysis_latitude,
            "analysis_place": self.analysis_place,
            "house_system": effective_house,
            "zodiac_type": self.zodiac_type,
        }
        if self.event_kind == "horary":
            hreq = AstroHoraryRequest.model_validate(
                {
                    **common_clock,
                    "category": self.category,
                    "quesited_house": self.quesited_house,
                    "orb_profile": self.orb_profile,
                    "radicality_context": self.radicality_context,
                    "turned_from_house": self.turned_from_house,
                    "turned_house": self.turned_house,
                }
            )
            self.analysis_longitude = hreq.analysis_longitude
            self.analysis_latitude = hreq.analysis_latitude
            self.analysis_timezone = hreq.analysis_timezone
        else:
            e_kwargs: dict[str, object] = {
                **common_clock,
                "topic_id": self.topic_id,
                "search_window_hours": self.search_window_hours,
            }
            if "max_candidate_windows" in fields_set:
                e_kwargs["max_candidate_windows"] = self.max_candidate_windows
            ereq = AstroElectionRequest.model_validate(e_kwargs)
            self.analysis_longitude = ereq.analysis_longitude
            self.analysis_latitude = ereq.analysis_latitude
            self.analysis_timezone = ereq.analysis_timezone
        return self

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"analysis_place"})


class SkyCalendarRequest(FateBridgeBaseRequest):
    """Request model for pure astronomical sky calendar event streams."""

    start_date: str = Field(
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="起始公历日期（YYYY-MM-DD）",
    )
    end_date: str | None = Field(
        default=None,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="结束公历日期（含当日；省略时默认 start_date 后 29 天，共含 30 个公历日；跨度上限 366 天）",
    )
    timezone: str = Field(
        default="Asia/Shanghai",
        description="本地显示与日界时区（IANA 时区名或 UTC 偏移，默认 Asia/Shanghai）",
    )
    zodiac_type: Literal["tropical", "sidereal"] = Field(
        default="tropical",
        description="黄道制：tropical（回归黄道，默认）或 sidereal（恒星黄道 Lahiri）",
    )
    bodies: (
        list[
            Literal[
                "sun",
                "moon",
                "mercury",
                "venus",
                "mars",
                "jupiter",
                "saturn",
                "uranus",
                "neptune",
                "pluto",
            ]
        ]
        | None
    ) = Field(
        default=None,
        min_length=1,
        description=(
            "可选星体子集（默认十大星体 sun..pluto），用于换座、留逆和星体间相位。"
            "月相 lunation 与日月食 eclipse 独立计算，需用 event_types 筛选。"
        ),
    )
    event_types: (
        list[Literal["ingress", "station", "lunation", "eclipse", "mundane_aspect"]]
        | None
    ) = Field(
        default=None,
        min_length=1,
        description="可选事件类型子集（默认全部 5 类）",
    )
    include_lunar_aspects: StrictBool = Field(
        default=False,
        description="是否在 mundane_aspect 中包含月亮与其他星体的精准相位（默认 false；日月相位由 lunation 覆盖）",
    )
    max_events: int | None = Field(
        default=None,
        ge=1,
        le=1000,
        description="可选返回事件条数上限（1–1000）",
    )

    @model_validator(mode="after")
    def _validate_sky_calendar(self) -> "SkyCalendarRequest":
        from fatebridge.utils.civil_time import parse_strict_date_text
        from fatebridge.utils.timezones import parse_timezone_name

        try:
            parse_timezone_name(self.timezone)
        except ValueError as exc:
            raise PydanticCustomError(
                "invalid_timezone",
                f"无效时区: {self.timezone!r}",
                {"path": "timezone"},
            ) from exc
        try:
            start = parse_strict_date_text(self.start_date)
        except ValueError as exc:
            raise PydanticCustomError(
                "invalid_calendar_date",
                f"无效起始日期: {self.start_date!r}",
                {"path": "start_date"},
            ) from exc
        if start.year < 1900 or start.year > 2100:
            raise PydanticCustomError(
                "date_out_of_range",
                "星象日历当前支持 1900–2100 年",
                {"path": "start_date"},
            )
        if self.end_date is not None:
            try:
                end = parse_strict_date_text(self.end_date)
            except ValueError as exc:
                raise PydanticCustomError(
                    "invalid_calendar_date",
                    f"无效结束日期: {self.end_date!r}",
                    {"path": "end_date"},
                ) from exc
            if end < start:
                raise PydanticCustomError(
                    "invalid_date_window",
                    f"结束日期 {self.end_date} 早于起始日期 {self.start_date}",
                    {"path": "end_date"},
                )
            if (end - start).days + 1 > 366:
                raise PydanticCustomError(
                    "time_window_too_wide",
                    "星象日历窗口跨度不能超过 366 天",
                    {"path": "end_date", "max_span_days": 366},
                )
            if end.year > 2100:
                raise PydanticCustomError(
                    "date_out_of_range",
                    "星象日历当前支持 1900–2100 年",
                    {"path": "end_date"},
                )
        else:
            from datetime import timedelta

            default_end = start + timedelta(days=29)
            if default_end.year > 2100:
                raise PydanticCustomError(
                    "date_out_of_range",
                    "星象日历当前支持 1900–2100 年（默认 end_date 超过 2100-12-31，请显式指定 end_date）",
                    {"path": "end_date"},
                )
        return self
