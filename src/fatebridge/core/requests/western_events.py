"""Request contracts for western events."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from typing import Annotated, ClassVar, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    model_validator,
)
from pydantic_core import PydanticCustomError

from fatebridge.core.requests.base import (
    AstroHouseValidatorMixin,
    CardinalIngress,
    FateBridgeBaseRequest,
    WesternChartSystemFields,
    apply_place_location,
)
from fatebridge.core.requests.mixins import (
    DESC_ANALYSIS_LAT,
    DESC_ANALYSIS_LON,
    DESC_ANALYSIS_PLACE,
    HighLatFallbackMixin,
    PlaceResolutionMixin,
)
from fatebridge.core.western_clock_origin import event_wall_datetime
from fatebridge.utils.astro_vocab import TransitBodyName
from fatebridge.utils.house_systems import TWELVE_HOUSE_SYSTEM_NOTE, HouseSystem

_Mo = Annotated[int, Field(ge=1, le=12)]
_Dy = Annotated[int, Field(ge=1, le=31)]
_Hr = Annotated[int, Field(ge=0, le=23)]
_Mn = Annotated[int, Field(ge=0, le=59)]
_Sec = Annotated[StrictInt, Field(ge=0, le=59)]
_OMo = Annotated[int | None, Field(ge=1, le=12)]
_ODy = Annotated[int | None, Field(ge=1, le=31)]
_OHr = Annotated[int | None, Field(ge=0, le=23)]
_OHouse = Annotated[int | None, Field(ge=1, le=12)]
_OLon = Annotated[float | None, Field(ge=-180, le=180)]
_OLat = Annotated[float | None, Field(ge=-90, le=90)]

_HoraryCategory = Literal[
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
]
_ElectionTopicId = Literal[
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
]
_CalEvent = Literal["ingress", "station", "lunation", "eclipse", "mundane_aspect"]
_OrbProfile = Literal["lilly_1647_p107_first", "lilly_1647_p107_second"]
_ClockBasis = Literal["civil", "local_mean_solar", "local_apparent_solar"]
_EventCalendar = Literal["proleptic_gregorian", "julian"]
_HourOrigin = Literal["midnight", "noon"]
_Ut1Source = Literal["swiss_delta_t", "iers_c04"]
_EVENT_LOCATION_PROFILE = tuple(
    "analysis_timezone analysis_place analysis_longitude analysis_latitude "
    "analysis_clock_basis analysis_calendar analysis_hour_origin ut1_source".split()
)
_COMMON_CLOCK_FIELDS = (
    "name analysis_hour_origin analysis_calendar analysis_year analysis_month "
    "analysis_day analysis_hour analysis_minute analysis_second analysis_clock_basis "
    "ut1_source analysis_timezone analysis_utc_offset analysis_longitude "
    "analysis_latitude analysis_place house_system zodiac_type"
).split()
_FORBIDDEN_MUNDANE_CLOCK = frozenset(
    "analysis_month analysis_day analysis_hour analysis_minute analysis_second "
    "analysis_clock_basis analysis_calendar analysis_hour_origin ut1_source analysis_utc_offset".split()
)
_D_BODIES = (
    "可选星体子集（默认十大星体 sun..pluto），用于换座、留逆和星体间相位。"
    "月相 lunation 与日月食 eclipse 独立计算，需用 event_types 筛选。"
)
_D_HOUSE_UNIFIED = "House system (regiomontanus/placidus)." + TWELVE_HOUSE_SYSTEM_NOTE


def _err(code: str, msg: str, path: str, **extra: object) -> PydanticCustomError:
    return PydanticCustomError(code, msg, {"path": path, **extra})


def _require_coords_tz(model: BaseModel, *, need_tz: bool, tz_msg: str) -> None:
    lon, lat = getattr(model, "analysis_longitude", None), getattr(
        model, "analysis_latitude", None
    )
    if lon is None or lat is None:
        raise _err(
            "missing_coordinates",
            "需要 analysis_longitude / analysis_latitude，或提供 FateBridge 支持的 analysis_place 以补全坐标",
            "analysis_longitude" if lon is None else "analysis_latitude",
        )
    if need_tz and not (getattr(model, "analysis_timezone", None) or "").strip():
        raise _err("missing_timezone", tz_msg, "analysis_timezone")


_ANALYSIS_PLACE_SPEC: tuple[tuple[str, str | None, str | None, str | None], ...] = (
    ("analysis_place", "analysis_longitude", "analysis_latitude", "analysis_timezone"),
)


class _MundaneOptionsMixin(HighLatFallbackMixin):
    ingress_term: CardinalIngress = Field(default="vernal_equinox", description="Term")


class _EventAnalysisPlaceMixin(BaseModel):
    analysis_longitude: _OLon = Field(default=None, description=DESC_ANALYSIS_LON)
    analysis_latitude: _OLat = Field(default=None, description=DESC_ANALYSIS_LAT)
    analysis_place: str | None = Field(default=None, description=DESC_ANALYSIS_PLACE)
    analysis_timezone: str | None = Field(default=None, description="TZ")


class AstroMundaneRequest(
    PlaceResolutionMixin,
    _MundaneOptionsMixin,
    _EventAnalysisPlaceMixin,
    AstroHouseValidatorMixin,
    WesternChartSystemFields,
    FateBridgeBaseRequest,
):
    """Request model for the 世俗入宫盘 (mundane ingress) tool — cast at a solar ingress, no birth data."""

    _place_specs: ClassVar[
        tuple[tuple[str, str | None, str | None, str | None], ...]
    ] = _ANALYSIS_PLACE_SPEC
    input_constraints: ClassVar[tuple[str, ...]] = (
        "requires analysis_place OR (analysis_longitude and analysis_latitude)",
    )
    name: str | None = Field(default=None, description="Optional chart name")
    analysis_year: int = Field(description="Civil year of the ingress, e.g. 2026")

    @model_validator(mode="after")
    def _resolve_mundane_place(self) -> AstroMundaneRequest:
        _require_coords_tz(
            self, need_tz=True, tz_msg="需要 analysis_timezone 或 analysis_place"
        )
        return self

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"analysis_place"})


class LillyRadicalityContext(BaseModel):
    """Optional caller reports for source exceptions, never inferred facts."""

    model_config = ConfigDict(extra="forbid")
    figure_origin: Literal["propounded_question", "timed_event", "unknown"] | None = (
        Field(default=None, description="Optional reported origin")
    )
    very_young_querent_reported: StrictBool | None = None
    rising_description_agreement_reported: StrictBool | None = None
    age_degree_agreement_reported: StrictBool | None = None
    event_time_certain_reported: StrictBool | None = Field(
        default=None, description="Caller reports certain event instant"
    )
    principal_significators_very_strong_reported: StrictBool | None = None
    seventh_cusp_afflicted_reported: StrictBool | None = None
    seventh_lord_impeded_reported: StrictBool | None = None
    seventh_lord_unfortunate_reported: StrictBool | None = None
    equal_fortune_infortune_testimonies_reported: StrictBool | None = Field(
        default=None, description="Reported testimony balance"
    )


class _EventClockSharedFields(_EventAnalysisPlaceMixin):
    name: str | None = Field(default=None, description="Optional chart name")
    analysis_hour_origin: _HourOrigin = Field(default="midnight", description="Origin")
    analysis_calendar: _EventCalendar = Field(
        default="proleptic_gregorian", description="Cal"
    )
    analysis_year: int = Field(description="Event year")
    analysis_minute: _Mn = Field(default=0, description="Event minute")
    analysis_second: _Sec = Field(default=0, description="Event second (0-59)")
    analysis_clock_basis: _ClockBasis = Field(default="civil", description="Basis")
    ut1_source: _Ut1Source = Field(default="swiss_delta_t", description="UT1 source")
    analysis_utc_offset: str | None = Field(default=None, description="UTC offset")


class _HoraryOptionsMixin(BaseModel):
    category: _HoraryCategory = Field(default="general", description="Topic")
    quesited_house: _OHouse = Field(default=None, description="Quesited house (1-12)")
    orb_profile: _OrbProfile = Field(default="lilly_1647_p107_first", description="Orb")
    radicality_context: LillyRadicalityContext | None = Field(
        default=None, description="Lilly"
    )
    turned_from_house: _OHouse = Field(default=None, description="Turned base (1-12)")
    turned_house: _OHouse = Field(default=None, description="Turned offset (1-12)")


class _ElectionOptionsMixin(BaseModel):
    topic_id: _ElectionTopicId = Field(default="general", description="Rule pack")
    search_window_hours: int = Field(default=0, ge=0, le=168, description="Scan hours")
    max_candidate_windows: int | None = Field(
        default=None, ge=1, le=169, description="Cap"
    )


class WesternEventClockFields(
    _EventClockSharedFields,
    AstroHouseValidatorMixin,
    WesternChartSystemFields,
    FateBridgeBaseRequest,
):
    """Shared analysis clock, location, UT1 earth-rotation, and Regiomontanus defaults for horary/election."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "requires analysis_place OR (analysis_longitude and analysis_latitude)",
        "analysis_clock_basis='civil' requires analysis_timezone (or analysis_place); otherwise omit analysis_timezone",
    )
    input_profile: ClassVar[str | None] = "location"
    profile_fields: ClassVar[tuple[str, ...] | None] = _EVENT_LOCATION_PROFILE
    analysis_month: _Mo = Field(description="Event month (1-12)")
    analysis_day: _Dy = Field(description="Event day (1-31)")
    analysis_hour: _Hr = Field(description="Event hour (0-23)")
    house_system: HouseSystem = Field(default="regiomontanus", description="House")

    @model_validator(mode="after")
    def _resolve_event_place_and_clock(self) -> WesternEventClockFields:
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
                raise _err(
                    "invalid_clock_origin_datetime",
                    "无效的正午起算日期／小时标签，或最终钟面超出支持范围",
                    "analysis_datetime",
                ) from None
        if self.analysis_clock_basis != "civil":
            if self.analysis_timezone is not None:
                raise _err(
                    "conflicting_solar_clock_timezone",
                    "Solar clock must omit analysis_timezone",
                    "analysis_timezone",
                )
            if self.analysis_utc_offset is not None:
                raise _err(
                    "conflicting_solar_clock_offset",
                    "Solar clock must omit analysis_utc_offset",
                    "analysis_utc_offset",
                )
        apply_place_location(
            self,
            place_field="analysis_place",
            lon_field="analysis_longitude",
            lat_field="analysis_latitude",
            tz_field="analysis_timezone",
            resolve_tz=self.analysis_clock_basis == "civil",
        )
        _require_coords_tz(
            self,
            need_tz=self.analysis_clock_basis == "civil",
            tz_msg="民用时钟需要明确提供 analysis_timezone，或提供 FateBridge 支持的 analysis_place 以补全时区",
        )
        return self

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"analysis_place"})


class AstroHoraryRequest(_HoraryOptionsMixin, WesternEventClockFields):
    """Request model for the 卜卦 (horary) tool — chart cast at the question moment."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "quesited_house cannot be combined with a non-general category",
    )

    @model_validator(mode="after")
    def _validate_quesited_house_category(self) -> AstroHoraryRequest:
        if self.quesited_house is not None and self.category != "general":
            raise _err(
                "conflicting_quesited_selector",
                "quesited_house 与非 general 的 category 不能同时指定",
                "quesited_house",
            )
        return self


class AstroElectionRequest(_ElectionOptionsMixin, WesternEventClockFields):
    """Request model for the 择日 (electional) tool — chart cast at the candidate moment."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "max_candidate_windows requires search_window_hours > 0",
    )

    @model_validator(mode="after")
    def _validate_candidate_window_options(self) -> AstroElectionRequest:
        if (
            self.search_window_hours == 0
            and "max_candidate_windows" in self.model_fields_set
        ):
            raise _err(
                "invalid_mode_parameters",
                "max_candidate_windows 仅在 search_window_hours > 0 时生效，请先设置 search_window_hours 或省略该参数",
                "max_candidate_windows",
            )
        return self


class WesternEventChartRequest(
    _HoraryOptionsMixin,
    _ElectionOptionsMixin,
    _MundaneOptionsMixin,
    _EventClockSharedFields,
    WesternChartSystemFields,
    FateBridgeBaseRequest,
):
    """Unified request model for horary, electional, and mundane ingress charts."""

    input_constraints: ClassVar[tuple[str, ...]] = (
        "requires analysis_place OR (analysis_longitude and analysis_latitude)",
        "house_system defaults to 'regiomontanus' for horary/election and 'placidus' for mundane_ingress",
        "event_kind='horary'/'election' require analysis_month/analysis_day/analysis_hour",
        "event_kind='mundane_ingress' forbids horary/election fields and sub-annual clock overrides",
    )
    input_profile: ClassVar[str | None] = "location"
    profile_fields: ClassVar[tuple[str, ...] | None] = _EVENT_LOCATION_PROFILE
    event_kind: Literal["horary", "election", "mundane_ingress"] = Field(
        description="盘型"
    )
    house_system: HouseSystem | None = Field(default=None, description=_D_HOUSE_UNIFIED)  # type: ignore[assignment]
    analysis_month: _OMo = Field(default=None, description="Month (horary/election)")
    analysis_day: _ODy = Field(default=None, description="Day (horary/election)")
    analysis_hour: _OHr = Field(default=None, description="Hour (horary/election)")

    @classmethod
    def batch_context_fields(
        cls, arguments: Mapping[str, object]
    ) -> frozenset[str] | None:
        if arguments.get("event_kind") == "mundane_ingress":
            return frozenset(
                "analysis_year analysis_place analysis_longitude analysis_latitude analysis_timezone".split()
            )
        return None

    @model_validator(mode="after")
    def _validate_event_kind(self) -> WesternEventChartRequest:
        fset, kind = self.model_fields_set, self.event_kind
        for group, owner in (
            (frozenset(_HoraryOptionsMixin.model_fields), "horary"),
            (frozenset(_ElectionOptionsMixin.model_fields), "election"),
            (frozenset(_MundaneOptionsMixin.model_fields), "mundane_ingress"),
        ):
            if kind != owner and (bad := sorted(fset & group)):
                raise _err(
                    "invalid_mode_parameters",
                    f"{bad[0]} 仅可用于 event_kind='{owner}'",
                    bad[0],
                )
        if kind == "mundane_ingress" and (
            bad_c := sorted(fset & _FORBIDDEN_MUNDANE_CLOCK)
        ):
            raise _err(
                "invalid_mode_parameters",
                f"{bad_c[0]} 不适用于 event_kind='mundane_ingress'",
                bad_c[0],
            )
        if "house_system" in fset and self.house_system is None:
            raise PydanticCustomError(
                "invalid_house_system",
                "house_system must be a supported canonical snake_case house system name.",
            )
        house: HouseSystem = self.house_system or (
            "placidus" if kind == "mundane_ingress" else "regiomontanus"
        )
        self.house_system = house
        if kind == "mundane_ingress":
            m_keys = "name analysis_year ingress_term analysis_longitude analysis_latitude analysis_place analysis_timezone zodiac_type high_latitude_fallback"
            req: BaseModel = AstroMundaneRequest(
                **{k: getattr(self, k) for k in m_keys.split()}, house_system=house
            )
        else:
            for part in ("analysis_month", "analysis_day", "analysis_hour"):
                if getattr(self, part) is None:
                    raise _err(
                        "missing_event_clock",
                        f"event_kind='{kind}' 须提供 {part}",
                        part,
                    )
            common = {k: getattr(self, k) for k in _COMMON_CLOCK_FIELDS}
            if kind == "horary":
                req = AstroHoraryRequest.model_validate(
                    {
                        **common,
                        **{
                            k: getattr(self, k)
                            for k in _HoraryOptionsMixin.model_fields
                        },
                    }
                )
            else:
                e_kw: dict[str, object] = {
                    **common,
                    "topic_id": self.topic_id,
                    "search_window_hours": self.search_window_hours,
                }
                if "max_candidate_windows" in fset:
                    e_kw["max_candidate_windows"] = self.max_candidate_windows
                req = AstroElectionRequest.model_validate(e_kw)
        for attr in ("analysis_longitude", "analysis_latitude", "analysis_timezone"):
            setattr(self, attr, getattr(req, attr))
        return self

    def service_inputs(self) -> dict[str, object]:
        return self.model_dump(exclude={"analysis_place"})


def _parse_cal_date(raw: str, field: str, label: str) -> date:
    from fatebridge.utils.civil_time import parse_strict_date_text

    try:
        return parse_strict_date_text(raw)
    except ValueError as exc:
        raise _err("invalid_calendar_date", f"无效{label}: {raw!r}", field) from exc


class SkyCalendarRequest(FateBridgeBaseRequest):
    """Request model for pure astronomical sky calendar event streams."""

    start_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$", description="起始日期")
    end_date: str | None = Field(
        default=None, pattern=r"^\d{4}-\d{2}-\d{2}$", description="End"
    )
    timezone: str = Field(default="Asia/Shanghai", description="本地显示与日界时区")
    zodiac_type: Literal["tropical", "sidereal"] = Field(
        default="tropical", description="黄道"
    )
    bodies: list[TransitBodyName] | None = Field(
        default=None, min_length=1, description=_D_BODIES
    )
    event_types: list[_CalEvent] | None = Field(
        default=None, min_length=1, description="类型"
    )
    include_lunar_aspects: StrictBool = Field(default=False, description="月亮相位")
    max_events: int | None = Field(default=None, ge=1, le=1000, description="条数上限")

    @model_validator(mode="after")
    def _validate_sky_calendar(self) -> SkyCalendarRequest:
        from fatebridge.utils.timezones import parse_timezone_name

        try:
            parse_timezone_name(self.timezone)
        except ValueError as exc:
            raise _err(
                "invalid_timezone", f"无效时区: {self.timezone!r}", "timezone"
            ) from exc
        start = _parse_cal_date(self.start_date, "start_date", "起始日期")
        if not (1900 <= start.year <= 2100):
            raise _err(
                "date_out_of_range", "星象日历当前支持 1900–2100 年", "start_date"
            )
        if self.end_date is not None:
            end = _parse_cal_date(self.end_date, "end_date", "结束日期")
            if end < start:
                raise _err(
                    "invalid_date_window",
                    f"结束日期 {self.end_date} 早于起始日期 {self.start_date}",
                    "end_date",
                )
            if (end - start).days + 1 > 366:
                raise _err(
                    "time_window_too_wide",
                    "星象日历窗口跨度不能超过 366 天",
                    "end_date",
                    max_span_days=366,
                )
            if end.year > 2100:
                raise _err(
                    "date_out_of_range", "星象日历当前支持 1900–2100 年", "end_date"
                )
        elif (start + timedelta(days=29)).year > 2100:
            raise _err(
                "date_out_of_range",
                "星象日历当前支持 1900–2100 年（默认 end_date 超过 2100-12-31，请显式指定 end_date）",
                "end_date",
            )
        return self
