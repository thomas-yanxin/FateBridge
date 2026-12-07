"""Birth coordinates and civil/solar-time normalization."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fatebridge.core.astro.birth_clock import resolve_solar_epoch
from fatebridge.core.astro.leap_seconds import ConfirmedLeapSecond
from fatebridge.core.astro.physical_epoch import PhysicalEpoch, local_leap_second_label
from fatebridge.core.astro.time_scales import EphemerisTime, ephemeris_time
from fatebridge.core.solar_time import (
    SOLAR_TIME_STRATEGY_APPARENT,
    calculate_solar_time_adjustment,
)
from fatebridge.utils.civil_clock import resolve_civil_clock
from fatebridge.utils.civil_time import UTCCalendar, utc_calendar
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.places import BirthPlaceResolution, resolve_birth_place_context


def require_resolved_birth_timezone(source: str) -> None:
    """Do not turn an unresolved civil clock into an asserted UTC instant."""
    if source not in ("birth_timezone", "birth_place", "solar_clock_conversion"):
        raise ValueError(
            "未知出生时区不能默认为UTC；请提供明确 birth_timezone"
            "（IANA名称或UTC偏移），或可唯一识别时区的 birth_place。坐标不能代替民用时区。"
        )


class _AstroInstantMixin:
    """Shared time-scale and formatting properties for birth clock carriers."""

    local_datetime: datetime
    utc_datetime: datetime | None
    native_epoch: PhysicalEpoch | None

    @property
    def time_scales(self) -> EphemerisTime:
        """Use a retained solved epoch; a civil carrier is only its display."""
        return (
            self.native_epoch.time
            if self.native_epoch is not None
            else ephemeris_time(self.physical_datetime)
        )

    @property
    def physical_datetime(self) -> datetime:
        """The same physical instant in any representable aware civil zone."""
        return (
            self.utc_datetime if self.utc_datetime is not None else self.local_datetime
        )

    @property
    def is_leap_second(self) -> bool:
        return bool(
            self.native_epoch is not None and self.native_epoch.utc_is_leap_second
        )

    @property
    def utc_calendar(self) -> UTCCalendar:
        return utc_calendar(self.physical_datetime)

    @property
    def effective_utc_calendar(self) -> UTCCalendar:
        if self.is_leap_second:
            return utc_calendar(self.physical_datetime + timedelta(seconds=1))
        return self.utc_calendar

    @property
    def local_isoformat(self) -> str:
        if self.is_leap_second and self.native_epoch is not None:
            if (
                self.native_epoch.utc_label is not None
                and self.local_datetime.tzinfo is not None
            ):
                rendered = local_leap_second_label(
                    self.native_epoch.utc_label, self.local_datetime.tzinfo
                )
                if rendered is not None:
                    return rendered
            text = self.local_datetime.isoformat()
            return text.replace(":59+", ":60+").replace(":59.", ":60.")
        return self.local_datetime.isoformat()

    @property
    def utc_isoformat(self) -> str:
        if (
            self.is_leap_second
            and self.native_epoch is not None
            and self.native_epoch.utc_label
        ):
            return self.native_epoch.utc_label
        return self.utc_calendar.isoformat()

    @property
    def require_utc_datetime(self) -> datetime:
        """Guard algorithms that specifically require a Python UTC datetime."""
        if self.utc_datetime is None:
            raise ValueError(
                "This algorithm requires a representable UTC datetime; "
                f"the unchanged physical instant has UTC label {self.utc_isoformat}"
            )
        return self.utc_datetime


@dataclass(frozen=True)
class GeocentricBirthInfo(_AstroInstantMixin):
    """Birth clock carrier without geographic coordinates (horizon angles excluded)."""

    name: str
    birth_place: str
    timezone: str
    local_datetime: datetime
    utc_datetime: datetime | None
    applied_true_solar: bool = False
    solar_correction_minutes: float = 0.0
    solar_datetime: datetime | None = None
    recorded_datetime: datetime | None = None
    clock_conversion: dict[str, Any] | None = None
    timezone_source: Literal[
        "birth_timezone", "birth_place", "default_utc", "solar_clock_conversion"
    ] = "birth_timezone"
    coordinate_source: Literal["explicit", "birth_place", "none"] = "none"
    place_resolution: BirthPlaceResolution | None = None
    native_epoch: PhysicalEpoch | None = None


@dataclass(frozen=True)
class AstroBirthInfo(_AstroInstantMixin):
    name: str
    birth_place: str
    timezone: str
    longitude: float
    latitude: float
    local_datetime: datetime
    utc_datetime: datetime | None
    applied_true_solar: bool = False
    solar_correction_minutes: float = 0.0
    solar_datetime: datetime | None = None
    recorded_datetime: datetime | None = None
    clock_conversion: dict[str, Any] | None = None
    timezone_source: Literal[
        "birth_timezone", "birth_place", "default_utc", "solar_clock_conversion"
    ] = "birth_timezone"
    coordinate_source: Literal["explicit", "birth_place", "none"] = "explicit"
    place_resolution: BirthPlaceResolution | None = None
    native_epoch: PhysicalEpoch | None = None


@dataclass(frozen=True, kw_only=True)
class NativeSolarBirthInfo(AstroBirthInfo):
    """Opt-in primary TT/UT1, with an ordinal solar-label reference only.

    local_datetime is an aware label reference, not the physical instant.
    Legacy consumers must not turn that label into a fabricated UTC epoch.
    A target replacement clears native_epoch before using a real datetime.
    """

    def __post_init__(self) -> None:
        if self.native_epoch is None:
            return
        if (
            self.native_epoch.utc_datetime is not None
            or self.utc_datetime is not None
            or self.recorded_datetime is not None
            or self.clock_conversion is None
            or self.timezone_source != "solar_clock_conversion"
        ):
            raise ValueError("Native solar epoch cannot also contain a civil instant")
        label = datetime.fromisoformat(self.clock_conversion["input_wall_datetime"])
        if (
            label.tzinfo is not None
            or self.local_datetime.utcoffset() != timedelta(0)
            or self.local_datetime.replace(tzinfo=None) != label
        ):
            raise ValueError(
                "Native birth label reference must preserve the solar input"
            )

    @property
    def physical_datetime(self) -> datetime:
        if self.native_epoch is not None and self.native_epoch.utc_datetime is None:
            raise ValueError("Physical TT/UT1 epoch has no UTC datetime carrier")
        return super().physical_datetime


def _resolve_civil_birth_instant(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_minute: int,
    resolved_second: int,
    birth_microsecond: int,
    birth_timezone: str | None,
    birth_utc_offset: str | None,
    place_context: BirthPlaceResolution,
    require_resolved_timezone: bool,
    resolved_local_datetime: datetime | None,
) -> tuple[
    str,
    Literal["birth_timezone", "birth_place", "default_utc"],
    datetime,
    datetime | None,
    PhysicalEpoch | None,
]:
    timezone_name = birth_timezone or place_context.timezone or "UTC"
    timezone_source: Literal["birth_timezone", "birth_place", "default_utc"] = (
        "birth_timezone"
        if birth_timezone
        else "birth_place" if place_context.timezone else "default_utc"
    )
    if require_resolved_timezone:
        require_resolved_birth_timezone(timezone_source)
    carrier_second = 59 if resolved_second == 60 else resolved_second
    if resolved_local_datetime is not None:
        local_datetime = resolved_local_datetime
    else:
        wall_local = datetime(
            birth_year,
            birth_month,
            birth_day,
            birth_hour,
            birth_minute,
            carrier_second,
            birth_microsecond,
        )
        local_datetime = resolve_civil_clock(
            wall_local,
            timezone_name,
            birth_utc_offset,
            offset_field="birth_utc_offset",
            timezone_field="birth_timezone",
        )
    native_epoch: PhysicalEpoch | None = None
    utc_datetime: datetime | None
    if resolved_second == 60:
        utc_anchor = local_datetime.astimezone(timezone.utc)
        leap = ConfirmedLeapSecond.from_utc_anchor(utc_anchor)
        native_epoch = PhysicalEpoch.from_tt(leap.tt)
        utc_datetime = None
    else:
        utc_datetime = utc_calendar(local_datetime).as_datetime()
    return timezone_name, timezone_source, local_datetime, utc_datetime, native_epoch


def build_geocentric_birth_info(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_minute: int = 0,
    birth_second: int | None = 0,
    birth_microsecond: int = 0,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    name: str | None = None,
    birth_place: str | None = None,
    require_resolved_timezone: bool = True,
    resolved_local_datetime: datetime | None = None,
) -> GeocentricBirthInfo:
    """Resolve civil birth clock without fabricating geographic coordinates."""
    resolved_second = 0 if birth_second is None else int(birth_second)
    if not 0 <= resolved_second <= 60:
        raise ValueError("出生秒须为0至60的整数；60仅用于已公布UTC闰秒")
    place_context = resolve_birth_place_context(birth_place)
    (
        timezone_name,
        timezone_source,
        local_datetime,
        utc_datetime,
        native_epoch,
    ) = _resolve_civil_birth_instant(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        resolved_second=resolved_second,
        birth_microsecond=birth_microsecond,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        place_context=place_context,
        require_resolved_timezone=require_resolved_timezone,
        resolved_local_datetime=resolved_local_datetime,
    )
    return GeocentricBirthInfo(
        name=(name or "未提供").strip() or "未提供",
        birth_place=(birth_place or "未提供").strip() or "未提供",
        timezone=timezone_name,
        local_datetime=local_datetime,
        utc_datetime=utc_datetime,
        recorded_datetime=local_datetime,
        timezone_source=timezone_source,
        coordinate_source="none",
        place_resolution=(
            place_context
            if place_context.canonical_name is not None
            and timezone_source == "birth_place"
            else None
        ),
        native_epoch=native_epoch,
    )


def build_astro_birth_info(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_minute: int = 0,
    birth_second: int | None = 0,
    birth_microsecond: int = 0,
    birth_clock_basis: str = "civil",
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    birth_longitude: float | None = None,
    birth_latitude: float | None = None,
    name: str | None = None,
    birth_place: str | None = None,
    use_true_solar_time: bool = False,
    solar_clock_ephemeris_policy: str = "auto",
    require_resolved_timezone: bool = False,
    allow_native_solar_epoch: bool = False,
    resolved_local_datetime: datetime | None = None,
) -> AstroBirthInfo:
    resolved_second = 0 if birth_second is None else int(birth_second)
    if not 0 <= resolved_second <= 60:
        raise ValueError("出生秒须为0至60的整数；60仅用于已公布UTC闰秒")
    place_context = resolve_birth_place_context(birth_place)
    timezone_name = birth_timezone or place_context.timezone or "UTC"
    timezone_source: Literal["birth_timezone", "birth_place", "default_utc"] = (
        "birth_timezone"
        if birth_timezone
        else "birth_place" if place_context.timezone else "default_utc"
    )
    if require_resolved_timezone and birth_clock_basis == "civil":
        require_resolved_birth_timezone(timezone_source)
    effective_longitude = (
        birth_longitude if birth_longitude is not None else place_context.longitude
    )
    effective_latitude = (
        birth_latitude if birth_latitude is not None else place_context.latitude
    )
    if effective_longitude is None or effective_latitude is None:
        msg = "核心星盘需要 birth_longitude / birth_latitude，或提供 FateBridge 支持的 birth_place 以自动补全坐标。"
        missing_path = (
            "birth_longitude" if effective_longitude is None else "birth_latitude"
        )
        raise ParameterError(
            msg,
            [{"path": missing_path, "code": "missing_coordinates", "message": msg}],
        )
    if birth_longitude is not None and birth_latitude is not None:
        coordinate_source: Literal["explicit", "birth_place", "none"] = "explicit"
    elif effective_longitude is not None and effective_latitude is not None:
        coordinate_source = "birth_place"
    else:
        coordinate_source = "none"
    resolved_place_context = (
        place_context
        if place_context.canonical_name is not None
        and (coordinate_source == "birth_place" or timezone_source == "birth_place")
        else None
    )
    effective_second = 0 if birth_second is None else birth_second
    if birth_clock_basis != "civil":
        if birth_utc_offset is not None:
            raise ParameterError(
                "Local solar birth clocks cannot specify birth_utc_offset",
                [{"path": "birth_utc_offset", "code": "conflicting_birth_clock_basis"}],
            )
        if birth_timezone is not None or use_true_solar_time:
            raise ValueError(
                "Local solar birth clocks require birth_timezone omitted and use_true_solar_time=false"
            )
        if resolved_second == 60:
            raise ValueError("UTC闰秒60仅适用于民用UTC时钟")
        if birth_utc_offset is not None:
            raise ParameterError(
                "Local solar birth clocks require birth_utc_offset omitted",
                [{"path": "birth_utc_offset", "code": "invalid_parameter"}],
            )
        wall = datetime(
            birth_year,
            birth_month,
            birth_day,
            birth_hour,
            birth_minute,
            resolved_second,
            birth_microsecond,
        )
        epoch, conversion = resolve_solar_epoch(
            wall,
            effective_longitude,
            birth_clock_basis,
            ephemeris_policy=solar_clock_ephemeris_policy,
        )
        if allow_native_solar_epoch and epoch.utc_datetime is None:
            return NativeSolarBirthInfo(
                name=(name or "未提供").strip() or "未提供",
                birth_place=(birth_place or "未提供").strip() or "未提供",
                timezone="UTC",
                longitude=effective_longitude,
                latitude=effective_latitude,
                local_datetime=wall.replace(tzinfo=timezone.utc),
                utc_datetime=None,
                recorded_datetime=None,
                clock_conversion=conversion,
                timezone_source="solar_clock_conversion",
                coordinate_source=coordinate_source,
                place_resolution=resolved_place_context,
                native_epoch=epoch,
            )
        moment = epoch.require_datetime()
        return AstroBirthInfo(
            name=(name or "未提供").strip() or "未提供",
            birth_place=(birth_place or "未提供").strip() or "未提供",
            timezone="UTC",
            longitude=effective_longitude,
            latitude=effective_latitude,
            local_datetime=moment,
            utc_datetime=moment,
            recorded_datetime=moment,
            clock_conversion=conversion,
            timezone_source="solar_clock_conversion",
            coordinate_source=coordinate_source,
            place_resolution=resolved_place_context,
            native_epoch=epoch,
        )
    carrier_second = 59 if resolved_second == 60 else resolved_second
    (
        timezone_name,
        timezone_source,
        local_datetime,
        utc_datetime,
        native_epoch,
    ) = _resolve_civil_birth_instant(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        resolved_second=resolved_second,
        birth_microsecond=birth_microsecond,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        place_context=place_context,
        require_resolved_timezone=require_resolved_timezone,
        resolved_local_datetime=resolved_local_datetime,
    )
    recorded_datetime = local_datetime
    _ = carrier_second
    # Always preserve the physical civil instant; solar_datetime is a wall-clock
    # label only, never a shifted zone timestamp.
    correction_minutes = 0.0
    solar_datetime = None
    if use_true_solar_time:
        adjustment = calculate_solar_time_adjustment(
            local_datetime,
            timezone_name,
            effective_longitude,
            strategy=SOLAR_TIME_STRATEGY_APPARENT,
        )
        correction_minutes = adjustment["total_correction_minutes"]
        solar_delta = timedelta(minutes=correction_minutes) + (
            timedelta(seconds=1) if resolved_second == 60 else timedelta(0)
        )
        try:
            solar_datetime = local_datetime + solar_delta
        except OverflowError:
            solar_datetime = None
    return AstroBirthInfo(
        name=(name or "未提供").strip() or "未提供",
        birth_place=(birth_place or "未提供").strip() or "未提供",
        timezone=timezone_name,
        longitude=effective_longitude,
        latitude=effective_latitude,
        local_datetime=local_datetime,
        utc_datetime=utc_datetime,
        applied_true_solar=use_true_solar_time,
        solar_correction_minutes=round(correction_minutes, 4),
        solar_datetime=solar_datetime,
        recorded_datetime=recorded_datetime,
        timezone_source=timezone_source,
        coordinate_source=coordinate_source,
        place_resolution=resolved_place_context,
        native_epoch=native_epoch,
    )


def resolve_astro_birth_request_inputs(
    payload: dict[str, Any],
    *,
    allow_geocentric: bool = False,
) -> dict[str, Any]:
    """Lazily resolve birth_place into coordinates/timezone while preserving precision and offset inputs."""
    resolved = dict(payload)
    birth_place = resolved.get("birth_place")
    longitude = resolved.get("birth_longitude")
    latitude = resolved.get("birth_latitude")
    timezone_name = resolved.get("birth_timezone")
    if (longitude is None or latitude is None or not timezone_name) and birth_place:
        place_context = resolve_birth_place_context(birth_place)
        if longitude is None:
            longitude = place_context.longitude
            resolved["birth_longitude"] = longitude
        if latitude is None:
            latitude = place_context.latitude
            resolved["birth_latitude"] = latitude
        if not timezone_name:
            timezone_name = place_context.timezone
            resolved["birth_timezone"] = timezone_name
    if (longitude is None) != (latitude is None) or (
        (longitude is None or latitude is None) and not allow_geocentric
    ):
        msg = "核心星盘需要 birth_longitude / birth_latitude，或提供 FateBridge 支持的 birth_place 以自动补全坐标。"
        missing_path = "birth_longitude" if longitude is None else "birth_latitude"
        raise ParameterError(
            msg,
            [{"path": missing_path, "code": "missing_coordinates", "message": msg}],
        )
    if not timezone_name:
        msg = "未知出生时区不能默认为UTC；请提供明确 birth_timezone（IANA名称或UTC偏移），或可唯一识别时区的 birth_place。坐标不能代替民用时区。"
        raise ParameterError(
            msg,
            [{"path": "birth_timezone", "code": "missing_timezone", "message": msg}],
        )
    return resolved
