"""Location, place, timezone, UTC-offset, and civil-clock normalization helpers."""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Mapping
from datetime import date, datetime, timedelta, timezone
from typing import TypeVar
from zoneinfo import ZoneInfo

from pydantic import BaseModel, TypeAdapter, ValidationError
from pydantic.config import JsonDict
from pydantic.fields import FieldInfo
from pydantic_core import PydanticCustomError

from fatebridge.core.schema_cache import compact_json_schema
from fatebridge.utils.civil_clock import (
    format_utc_offset,
    parse_explicit_utc_offset,
    resolve_civil_clock,
)
from fatebridge.utils.civil_time import (
    parse_iso_datetime,
    parse_strict_date_text,
)
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.places import (
    BirthPlaceResolution,
    resolve_place_location,
)
from fatebridge.utils.timezones import parse_timezone_name

_DATETIME_OFFSET_SUFFIX_RE = re.compile(r"(?:Z|[+-]\d{2}:\d{2}(?::\d{2})?)$")
_WINDOW_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_WINDOW_ISO_DATETIME_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?"
    r"(?:[Zz]|[+-]\d{2}:\d{2}(?::\d{2})?)?$"
)
_CLK_PARTS = ("year", "month", "day", "hour", "minute", "second")
_CLK_BOUNDS: dict[str, tuple[int, int]] = {
    "year": (1, 9999),
    "month": (1, 12),
    "day": (1, 31),
    "hour": (0, 23),
    "minute": (0, 59),
    "second": (0, 59),
}
_INT_ADAPTER: TypeAdapter[int] = TypeAdapter(int)
_LOC_AXES = ("place", "longitude", "latitude", "timezone", "utc_offset")
_T = TypeVar("_T")


def _coerce_int_if_allowed(value: object, *, strict: bool) -> int | None:
    if isinstance(value, bool):
        return None
    if strict:
        return value if isinstance(value, int) else None
    try:
        return _INT_ADAPTER.validate_python(value)
    except ValidationError:
        return None


def _param_error(message: str, path: str, code: str, **kw: object) -> ParameterError:
    return ParameterError(
        message, [{"path": path, "code": code, **({"constraints": kw} if kw else {})}]
    )


def _is_valid_calendar_date(
    year: int, month: int, day: int, *, allow_julian: bool
) -> bool:
    if allow_julian and month == 2 and day == 29 and year % 4 == 0:
        return True
    try:
        date(year, month, day)
        return True
    except ValueError:
        return False


def _nonblank_str(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _reconcile_fields(
    model: BaseModel,
    pairs: tuple[tuple[str, int | None], ...],
    *,
    code: str,
    label: str,
    path: str,
) -> None:
    for field_name, expected in pairs:
        if expected is None:
            continue
        current = getattr(model, field_name)
        if current is None:
            setattr(model, field_name, expected)
        elif current != expected:
            raise PydanticCustomError(
                code, f"{label} 与 {field_name} 不一致", {"path": path}
            )


def _parse_clock_part(
    parser: Callable[[str], _T],
    text: str,
    path: str,
    fmt_code: str,
    val_code: str,
    date_code: str | None = None,
) -> _T:
    try:
        return parser(text)
    except ValueError as exc:
        msg = str(exc)
        code = (
            fmt_code
            if "格式" in msg
            else (val_code if (date_code is None or "范围" in msg) else date_code)
        )
        raise PydanticCustomError(code, msg, {"path": path}) from exc


def resolve_optional_place_location(
    place: str | None,
    longitude: float | None,
    latitude: float | None,
    timezone_name: str | None,
    *,
    place_field: str,
) -> tuple[
    BirthPlaceResolution | None, float | None, float | None, str | None, set[str]
]:
    """Resolve missing coordinates/timezone once from place catalog and record filled axes."""
    filled: set[str] = set()
    place_text = _nonblank_str(place)
    if (
        not place_text
        or place_text == "未提供"
        or (
            longitude is not None and latitude is not None and timezone_name is not None
        )
    ):
        return None, longitude, latitude, timezone_name, filled
    resolved = resolve_place_location(place_text, place_field=place_field)
    if longitude is None:
        longitude = resolved.longitude
        filled.add("longitude")
    if latitude is None:
        latitude = resolved.latitude
        filled.add("latitude")
    if timezone_name is None and resolved.timezone is not None:
        timezone_name = resolved.timezone
        filled.add("timezone")
    return resolved, longitude, latitude, timezone_name, filled


def _resolve_model_place(
    model: BaseModel, prefix: str
) -> tuple[BirthPlaceResolution | None, str | None, set[str]]:
    existing_resolved = getattr(model, "_resolved_place", None)
    existing_filled = getattr(model, "_place_filled", None)
    if existing_resolved is not None and existing_filled:
        return (
            existing_resolved,
            getattr(model, f"{prefix}timezone"),
            set(existing_filled),
        )
    res, lon, lat, tz, filled = resolve_optional_place_location(
        getattr(model, f"{prefix}place"),
        getattr(model, f"{prefix}longitude"),
        getattr(model, f"{prefix}latitude"),
        getattr(model, f"{prefix}timezone"),
        place_field=f"{prefix}place",
    )
    setattr(model, f"{prefix}longitude", lon)
    setattr(model, f"{prefix}latitude", lat)
    return res, tz, filled


def _effective_place_location(
    lon: float | None,
    lat: float | None,
    tz: str | None,
    resolved: BirthPlaceResolution | None,
) -> tuple[float | None, float | None, str | None]:
    if resolved is None:
        return lon, lat, tz
    return (
        resolved.longitude if lon is None else lon,
        resolved.latitude if lat is None else lat,
        resolved.timezone if tz is None and resolved.timezone is not None else tz,
    )


def _strip_schema_titles(schema: JsonDict) -> None:
    """Strip redundant JSON Schema metadata from nested batch $defs to keep MCP wire size compact."""
    schema.pop("title", None)
    schema.pop("description", None)
    props = schema.get("properties")
    if isinstance(props, dict):
        for prop_schema in props.values():
            if isinstance(prop_schema, dict):
                prop_schema.pop("title", None)
                if "default" in prop_schema and prop_schema["default"] is None:
                    prop_schema.pop("default", None)
    compact_json_schema(schema)


def _parse_context_window_bound(
    value: str, *, is_end: bool, path: str
) -> tuple[str, datetime]:
    text = value.strip()
    if not text:
        raise PydanticCustomError(
            "invalid_time_window_bound",
            "时间窗口边界不能为空字符串；不需要过滤请省略或传 null",
            {"path": path},
        )
    if _WINDOW_ISO_DATE_RE.fullmatch(text):
        try:
            d = parse_strict_date_text(text)
        except ValueError as exc:
            raise PydanticCustomError(
                "invalid_time_window_bound", str(exc), {"path": path}
            ) from None
        if is_end:
            return text, datetime(
                d.year, d.month, d.day, 23, 59, 59, 999999, tzinfo=timezone.utc
            )
        return text, datetime(d.year, d.month, d.day, 0, 0, 0, 0, tzinfo=timezone.utc)
    if _WINDOW_ISO_DATETIME_RE.fullmatch(text) is None:
        raise PydanticCustomError(
            "invalid_time_window_bound",
            "时间窗口边界须为 YYYY-MM-DD 或 ISO-8601 日期时间",
            {"path": path},
        )
    iso_text = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = parse_iso_datetime(iso_text)
    except ValueError as exc:
        raise PydanticCustomError(
            "invalid_time_window_bound", str(exc), {"path": path}
        ) from None
    utc_dt = (
        parsed.replace(tzinfo=timezone.utc)
        if parsed.tzinfo is None
        else parsed.astimezone(timezone.utc)
    )
    return text, utc_dt


def _date_string(
    date_text: str | None, year: int | None, month: int | None, day: int | None
) -> str | None:
    if date_text is not None:
        return date_text
    return (
        f"{year:04d}-{month:02d}-{day:02d}"
        if (year is not None and month is not None and day is not None)
        else None
    )


def _resolve_location_mapping(
    source: BaseModel,
    *,
    source_prefix: str,
    field_prefix: str,
    explicit_args: Mapping[str, object],
    target_fields: Mapping[str, FieldInfo],
    include_utc_offset: bool = True,
) -> dict[str, object | None]:
    if _nonblank_str(explicit_args.get(f"{field_prefix}place")) is not None:
        return {}
    lon = getattr(source, f"{source_prefix}longitude")
    lat = getattr(source, f"{source_prefix}latitude")
    tz = getattr(source, f"{source_prefix}timezone")
    place = getattr(source, f"{source_prefix}place")
    resolved_place: BirthPlaceResolution | None = getattr(
        source, "_resolved_place", None
    )
    place_filled: set[str] = getattr(source, "_place_filled", set())
    if (
        explicit_args.get(f"{field_prefix}longitude") is not None
        or explicit_args.get(f"{field_prefix}latitude") is not None
    ):
        result: dict[str, object | None] = {
            f"{field_prefix}longitude": lon,
            f"{field_prefix}latitude": lat,
            f"{field_prefix}timezone": tz,
        }
    else:
        eff_lon, eff_lat, eff_tz = _effective_place_location(
            lon, lat, tz, resolved_place
        )
        defer = f"{field_prefix}place" in target_fields and bool(
            place and place.strip()
        )
        result = {
            f"{field_prefix}place": place,
            f"{field_prefix}longitude": (
                None if defer and "longitude" in place_filled else eff_lon
            ),
            f"{field_prefix}latitude": (
                None if defer and "latitude" in place_filled else eff_lat
            ),
            f"{field_prefix}timezone": (
                None if defer and "timezone" in place_filled else eff_tz
            ),
        }
    if include_utc_offset:
        result[f"{field_prefix}utc_offset"] = getattr(
            source, f"{source_prefix}utc_offset"
        )
    return result


def _strip_overridden_location_fields(
    resolved: dict[str, object],
    explicit_args: Mapping[str, object],
    *,
    prefix: str,
    place_filled: set[str] | frozenset[str] = frozenset(),
) -> None:
    pk, lonk, latk, tzk, offk = (f"{prefix}{s}" for s in _LOC_AXES)
    has_place = _nonblank_str(explicit_args.get(pk)) is not None
    has_coords = (
        explicit_args.get(lonk) is not None or explicit_args.get(latk) is not None
    )
    if has_place:
        for k in (lonk, latk, tzk, offk):
            if k not in explicit_args:
                resolved.pop(k, None)
    elif has_coords:
        if pk not in explicit_args:
            resolved.pop(pk, None)
        for cond, axis, k in (
            (explicit_args.get(lonk) is None, "longitude", lonk),
            (explicit_args.get(latk) is None, "latitude", latk),
            (True, "timezone", tzk),
        ):
            if cond and axis in place_filled and k not in explicit_args:
                resolved.pop(k, None)


def _format_aware_iso(dt: datetime) -> str:
    uo = dt.utcoffset()
    if uo is None:
        return dt.strftime("%Y-%m-%dT%H:%M:%S")
    return f"{dt.strftime('%Y-%m-%dT%H:%M:%S')}{format_utc_offset(uo)}"


def _is_named_iana_zone(zone: str | None) -> bool:
    if zone is None:
        return False
    try:
        return isinstance(parse_timezone_name(zone), ZoneInfo)
    except ValueError:
        return False


def _is_fixed_offset_zone(zone: str | None) -> bool:
    if zone is None:
        return False
    try:
        return isinstance(parse_timezone_name(zone), timezone)
    except ValueError:
        return False


def _resolve_context_clock_instant(
    context: BaseModel,
    *,
    clock_overrides: Mapping[str, object] | None = None,
    timezone_override: str | None = None,
    utc_offset_override: str | None = None,
    has_location_override: bool = False,
    strict_clock_keys: Collection[str] = (),
    coerce_numeric_overrides: bool = False,
) -> datetime | None:
    eff_lon, eff_lat, eff_tz = _effective_place_location(
        getattr(context, "analysis_longitude"),
        getattr(context, "analysis_latitude"),
        getattr(context, "analysis_timezone"),
        getattr(context, "_resolved_place", None),
    )
    _ = (eff_lon, eff_lat)
    resolved_instant: datetime | None = getattr(context, "_resolved_instant", None)
    ctx_off: str | None = getattr(context, "analysis_utc_offset", None)
    eff_zone = timezone_override if timezone_override is not None else eff_tz
    tz_changed = timezone_override is not None and timezone_override != eff_tz
    norm_off = (
        utc_offset_override
        if utc_offset_override is not None
        else (
            None
            if (has_location_override or tz_changed)
            else ("+00:00" if ctx_off == "Z" else ctx_off)
        )
    )

    valid_overrides: dict[str, int] = {}
    if clock_overrides:
        for k, v in clock_overrides.items():
            if v is None:
                continue
            coerced = _coerce_int_if_allowed(
                v, strict=not coerce_numeric_overrides or k in strict_clock_keys
            )
            if coerced is None:
                return None
            bounds = _CLK_BOUNDS.get(k)
            if bounds is not None and not (bounds[0] <= coerced <= bounds[1]):
                return None
            valid_overrides[k] = coerced

    if resolved_instant is not None and resolved_instant.utcoffset() is not None:
        base_local = (
            resolved_instant.astimezone(parse_timezone_name(eff_tz))
            if eff_tz is not None and _is_named_iana_zone(eff_tz)
            else resolved_instant
        )
        all_match = all(getattr(base_local, k) == v for k, v in valid_overrides.items())
        if not valid_overrides or all_match:
            if utc_offset_override is not None:
                target_zone = eff_zone or norm_off
                if target_zone:
                    wall = base_local.replace(tzinfo=None)
                    return resolve_civil_clock(
                        wall,
                        target_zone,
                        norm_off,
                        offset_field="analysis_utc_offset",
                        timezone_field="analysis_timezone",
                    )
            if timezone_override is not None:
                return resolved_instant.astimezone(
                    parse_timezone_name(timezone_override)
                )
            return resolved_instant
        merged_parts = {
            k: valid_overrides.get(k, getattr(base_local, k)) for k in _CLK_PARTS
        }
        try:
            wall = datetime(
                merged_parts["year"],
                merged_parts["month"],
                merged_parts["day"],
                merged_parts["hour"],
                merged_parts["minute"],
                merged_parts["second"],
            )
        except (ValueError, OverflowError):
            return None
        zone = eff_zone or (
            format_utc_offset(
                resolved_instant.utcoffset() or timezone.utc.utcoffset(None)
            )
        )
        if utc_offset_override is not None:
            merge_off: str | None = utc_offset_override
        elif not _is_named_iana_zone(zone):
            merge_off = norm_off
        else:
            merge_off = None
            if norm_off is not None:
                try:
                    norm_td: timedelta | None = parse_explicit_utc_offset(
                        norm_off, "analysis_utc_offset"
                    )
                except ParameterError:
                    try:
                        norm_td = parse_timezone_name(norm_off).utcoffset(None)
                    except ValueError:
                        norm_td = None
                if norm_td is not None:
                    z_obj = parse_timezone_name(zone)
                    u0 = wall.replace(tzinfo=z_obj, fold=0).utcoffset()
                    u1 = wall.replace(tzinfo=z_obj, fold=1).utcoffset()
                    if (
                        u0 is not None
                        and u1 is not None
                        and u0 != u1
                        and norm_td in (u0, u1)
                    ):
                        merge_off = format_utc_offset(norm_td)
        return resolve_civil_clock(
            wall,
            zone,
            (
                merge_off
                if utc_offset_override is not None
                else ("+00:00" if merge_off == "Z" else merge_off)
            ),
            offset_field="analysis_utc_offset",
            timezone_field="analysis_timezone",
        )

    dstr = _date_string(
        None,
        valid_overrides.get("year", getattr(context, "analysis_year")),
        valid_overrides.get("month", getattr(context, "analysis_month")),
        valid_overrides.get("day", getattr(context, "analysis_day")),
    )
    analysis_hour = valid_overrides.get("hour", getattr(context, "analysis_hour"))
    if dstr is None or analysis_hour is None:
        return None
    mm = valid_overrides.get("minute", getattr(context, "analysis_minute") or 0)
    ss = valid_overrides.get("second", getattr(context, "analysis_second") or 0)
    try:
        wall = datetime.fromisoformat(f"{dstr}T{analysis_hour:02d}:{mm:02d}:{ss:02d}")
    except ValueError:
        return None
    resolved_zone = eff_zone or norm_off
    if not resolved_zone:
        return None
    merge_off = (
        utc_offset_override
        if utc_offset_override is not None
        else (
            None
            if (valid_overrides and _is_named_iana_zone(resolved_zone))
            else norm_off
        )
    )
    return resolve_civil_clock(
        wall,
        resolved_zone,
        "+00:00" if merge_off == "Z" else merge_off,
        offset_field="analysis_utc_offset",
        timezone_field="analysis_timezone",
    )


def _context_aware_datetime_string(
    context: BaseModel,
    *,
    clock_overrides: Mapping[str, object] | None = None,
    timezone_override: str | None = None,
    utc_offset_override: str | None = None,
    has_location_override: bool = False,
) -> str | None:
    resolved_instant: datetime | None = getattr(context, "_resolved_instant", None)
    no_ovr = (
        not clock_overrides
        and not has_location_override
        and timezone_override is None
        and utc_offset_override is None
    )
    if (
        no_ovr
        and resolved_instant is not None
        and resolved_instant.utcoffset() is not None
    ):
        return _format_aware_iso(resolved_instant)
    analysis_dt: str | None = getattr(context, "analysis_datetime")
    dt_has_off = bool(
        no_ovr and analysis_dt and _DATETIME_OFFSET_SUFFIX_RE.search(analysis_dt)
    )
    merged = _resolve_context_clock_instant(
        context,
        clock_overrides=clock_overrides,
        timezone_override=timezone_override,
        utc_offset_override=utc_offset_override,
        has_location_override=has_location_override,
    )
    if merged is not None:
        if dt_has_off:
            return analysis_dt
        return _format_aware_iso(merged)
    return analysis_dt if dt_has_off else None


def _parse_context_aware_datetime(text: str) -> datetime | None:
    return (
        parse_iso_datetime(f"{text[:-1]}+00:00" if text.endswith("Z") else text)
        if _DATETIME_OFFSET_SUFFIX_RE.search(text)
        else None
    )
