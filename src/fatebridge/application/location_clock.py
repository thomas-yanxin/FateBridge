"""Location, place, timezone, UTC-offset, and civil-clock normalization helpers."""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Mapping
from datetime import date, datetime, timedelta, timezone, tzinfo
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
from fatebridge.utils.civil_time import parse_iso_datetime, parse_strict_date_text
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.places import BirthPlaceResolution, resolve_place_location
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
    issue: dict[str, object] = {"path": path, "code": code}
    if kw:
        issue["constraints"] = kw
    return ParameterError(message, [issue])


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


def _try_parse_zone(zone: str | None) -> tzinfo | None:
    if zone is None:
        return None
    try:
        return parse_timezone_name(zone)
    except ValueError:
        return None


def _norm_z(off: str | None) -> str | None:
    return "+00:00" if off == "Z" else off


def _resolve_ctx_civil(wall: datetime, zone: str, off: str | None) -> datetime:
    return resolve_civil_clock(
        wall,
        zone,
        off,
        offset_field="analysis_utc_offset",
        timezone_field="analysis_timezone",
    )


def _reconcile_fields(
    model: BaseModel,
    pairs: tuple[tuple[str, int | None], ...],
    *,
    code: str,
    label: str,
    path: str,
) -> None:
    for name, expected in pairs:
        if expected is None:
            continue
        cur = getattr(model, name)
        if cur is None:
            setattr(model, name, expected)
        elif cur != expected:
            raise PydanticCustomError(code, f"{label} 与 {name} 不一致", {"path": path})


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
    text = _nonblank_str(place)
    if (
        not text
        or text == "未提供"
        or (
            longitude is not None and latitude is not None and timezone_name is not None
        )
    ):
        return None, longitude, latitude, timezone_name, filled
    res = resolve_place_location(
        text, place_field=place_field, longitude=longitude, latitude=latitude
    )
    if longitude is None:
        longitude = res.longitude
        filled.add("longitude")
    if latitude is None:
        latitude = res.latitude
        filled.add("latitude")
    if timezone_name is None and res.timezone is not None:
        timezone_name = res.timezone
        filled.add("timezone")
    return res, longitude, latitude, timezone_name, filled


def _resolve_model_place(
    model: BaseModel, prefix: str
) -> tuple[BirthPlaceResolution | None, str | None, set[str]]:
    prev = getattr(model, "_resolved_place", None)
    prev_filled = getattr(model, "_place_filled", None)
    if prev is not None and prev_filled:
        return prev, getattr(model, f"{prefix}timezone"), set(prev_filled)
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


def _model_effective_tz(model: BaseModel, prefix: str) -> str | None:
    return _effective_place_location(
        getattr(model, f"{prefix}longitude"),
        getattr(model, f"{prefix}latitude"),
        getattr(model, f"{prefix}timezone"),
        getattr(model, "_resolved_place", None),
    )[2]


def _strip_schema_titles(schema: JsonDict) -> None:
    """Strip redundant JSON Schema metadata from nested batch $defs to keep MCP wire size compact."""
    schema.pop("title", None)
    schema.pop("description", None)
    if isinstance(props := schema.get("properties"), dict):
        for ps in props.values():
            if isinstance(ps, dict):
                ps.pop("title", None)
                if ps.get("default", False) is None:
                    ps.pop("default", None)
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
        hms = (23, 59, 59, 999999) if is_end else (0, 0, 0, 0)
        return text, datetime(d.year, d.month, d.day, *hms, tzinfo=timezone.utc)
    if _WINDOW_ISO_DATETIME_RE.fullmatch(text) is None:
        raise PydanticCustomError(
            "invalid_time_window_bound",
            "时间窗口边界须为 YYYY-MM-DD 或 ISO-8601 日期时间",
            {"path": path},
        )
    try:
        parsed = parse_iso_datetime(
            text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
        )
    except ValueError as exc:
        raise PydanticCustomError(
            "invalid_time_window_bound", str(exc), {"path": path}
        ) from None
    return text, (
        parsed.replace(tzinfo=timezone.utc)
        if parsed.tzinfo is None
        else parsed.astimezone(timezone.utc)
    )


def _date_string(
    date_text: str | None, year: int | None, month: int | None, day: int | None
) -> str | None:
    if date_text is not None:
        return date_text
    return (
        f"{year:04d}-{month:02d}-{day:02d}" if None not in (year, month, day) else None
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
    place, lon, lat, tz = (
        getattr(source, f"{source_prefix}{k}") for k in _LOC_AXES[:4]
    )
    res_place: BirthPlaceResolution | None = getattr(source, "_resolved_place", None)
    filled: set[str] = getattr(source, "_place_filled", set())
    if (
        explicit_args.get(f"{field_prefix}longitude") is not None
        or explicit_args.get(f"{field_prefix}latitude") is not None
    ):
        out: dict[str, object | None] = {
            f"{field_prefix}longitude": lon,
            f"{field_prefix}latitude": lat,
            f"{field_prefix}timezone": tz,
        }
    else:
        eff_lon, eff_lat, eff_tz = _effective_place_location(lon, lat, tz, res_place)
        defer = f"{field_prefix}place" in target_fields and bool(
            place and place.strip()
        )
        out = {
            f"{field_prefix}place": place,
            f"{field_prefix}longitude": (
                None if defer and "longitude" in filled else eff_lon
            ),
            f"{field_prefix}latitude": (
                None if defer and "latitude" in filled else eff_lat
            ),
            f"{field_prefix}timezone": (
                None if defer and "timezone" in filled else eff_tz
            ),
        }
    if include_utc_offset:
        out[f"{field_prefix}utc_offset"] = getattr(source, f"{source_prefix}utc_offset")
    return out


def _strip_overridden_location_fields(
    resolved: dict[str, object],
    explicit_args: Mapping[str, object],
    *,
    prefix: str,
    place_filled: set[str] | frozenset[str] = frozenset(),
) -> None:
    pk, lonk, latk, tzk, offk = (f"{prefix}{s}" for s in _LOC_AXES)
    if _nonblank_str(explicit_args.get(pk)) is not None:
        for k in (lonk, latk, tzk, offk):
            if k not in explicit_args:
                resolved.pop(k, None)
    elif explicit_args.get(lonk) is not None or explicit_args.get(latk) is not None:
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
    base = dt.strftime("%Y-%m-%dT%H:%M:%S")
    return base if uo is None else f"{base}{format_utc_offset(uo)}"


def _is_named_iana_zone(zone: str | None) -> bool:
    return isinstance(_try_parse_zone(zone), ZoneInfo)


def _is_fixed_offset_zone(zone: str | None) -> bool:
    return isinstance(_try_parse_zone(zone), timezone)


def _validate_clock_overrides(
    clock_overrides: Mapping[str, object] | None,
    *,
    strict_clock_keys: Collection[str] = (),
    coerce_numeric_overrides: bool = False,
) -> dict[str, int] | None:
    valid: dict[str, int] = {}
    for k, v in (clock_overrides or {}).items():
        if v is None:
            continue
        coerced = _coerce_int_if_allowed(
            v, strict=not coerce_numeric_overrides or k in strict_clock_keys
        )
        bounds = _CLK_BOUNDS.get(k)
        if coerced is None or (
            bounds is not None and not bounds[0] <= coerced <= bounds[1]
        ):
            return None
        valid[k] = coerced
    return valid


def _disambiguating_merge_offset(
    wall: datetime, zone: str, norm_off: str | None, utc_offset_override: str | None
) -> str | None:
    if utc_offset_override is not None:
        return utc_offset_override
    if not _is_named_iana_zone(zone):
        return _norm_z(norm_off)
    if norm_off is None:
        return None
    try:
        norm_td: timedelta | None = parse_explicit_utc_offset(
            norm_off, "analysis_utc_offset"
        )
    except ParameterError:
        z_norm = _try_parse_zone(norm_off)
        norm_td = z_norm.utcoffset(None) if z_norm is not None else None
    if norm_td is None:
        return None
    z_obj = parse_timezone_name(zone)
    u0 = wall.replace(tzinfo=z_obj, fold=0).utcoffset()
    u1 = wall.replace(tzinfo=z_obj, fold=1).utcoffset()
    if u0 is not None and u1 is not None and u0 != u1 and norm_td in (u0, u1):
        return _norm_z(format_utc_offset(norm_td))
    return None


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
    eff_tz = _model_effective_tz(context, "analysis_")
    res_inst: datetime | None = getattr(context, "_resolved_instant", None)
    eff_zone = timezone_override if timezone_override is not None else eff_tz
    tz_changed = timezone_override is not None and timezone_override != eff_tz
    norm_off = (
        utc_offset_override
        if utc_offset_override is not None
        else (
            None
            if (has_location_override or tz_changed)
            else _norm_z(getattr(context, "analysis_utc_offset", None))
        )
    )
    ovr = _validate_clock_overrides(
        clock_overrides,
        strict_clock_keys=strict_clock_keys,
        coerce_numeric_overrides=coerce_numeric_overrides,
    )
    if ovr is None:
        return None
    if res_inst is not None and res_inst.utcoffset() is not None:
        base_local = (
            res_inst.astimezone(parse_timezone_name(eff_tz))
            if eff_tz and _is_named_iana_zone(eff_tz)
            else res_inst
        )
        if not ovr or all(getattr(base_local, k) == v for k, v in ovr.items()):
            if utc_offset_override is not None and (tz := eff_zone or norm_off):
                return _resolve_ctx_civil(base_local.replace(tzinfo=None), tz, norm_off)
            return (
                res_inst.astimezone(parse_timezone_name(timezone_override))
                if timezone_override is not None
                else res_inst
            )
        p = [ovr.get(k, getattr(base_local, k)) for k in _CLK_PARTS]
        try:
            wall = datetime(p[0], p[1], p[2], p[3], p[4], p[5])
        except (ValueError, OverflowError):
            return None
        zone = eff_zone or format_utc_offset(
            res_inst.utcoffset() or timezone.utc.utcoffset(None)
        )
        return _resolve_ctx_civil(
            wall,
            zone,
            _disambiguating_merge_offset(wall, zone, norm_off, utc_offset_override),
        )
    dstr = _date_string(
        None,
        ovr.get("year", getattr(context, "analysis_year")),
        ovr.get("month", getattr(context, "analysis_month")),
        ovr.get("day", getattr(context, "analysis_day")),
    )
    hour = ovr.get("hour", getattr(context, "analysis_hour"))
    zone_opt: str | None = eff_zone or norm_off
    if dstr is None or hour is None or not zone_opt:
        return None
    mm = ovr.get("minute", getattr(context, "analysis_minute") or 0)
    ss = ovr.get("second", getattr(context, "analysis_second") or 0)
    try:
        wall = datetime.fromisoformat(f"{dstr}T{hour:02d}:{mm:02d}:{ss:02d}")
    except ValueError:
        return None
    merge_off = (
        utc_offset_override
        if utc_offset_override is not None
        else (None if (ovr and _is_named_iana_zone(zone_opt)) else norm_off)
    )
    return _resolve_ctx_civil(wall, zone_opt, _norm_z(merge_off))


def _try_resolve_context_instant(
    context: BaseModel,
    *,
    clock_overrides: Mapping[str, object] | None = None,
    utc_offset_override: str | None = None,
    strict_clock_keys: Collection[str] = (),
    coerce_numeric_overrides: bool = False,
) -> datetime | None:
    try:
        return _resolve_context_clock_instant(
            context,
            clock_overrides=clock_overrides,
            utc_offset_override=utc_offset_override,
            strict_clock_keys=strict_clock_keys,
            coerce_numeric_overrides=coerce_numeric_overrides,
        )
    except (ParameterError, ValueError, OverflowError):
        return None


def _context_aware_datetime_string(
    context: BaseModel,
    *,
    clock_overrides: Mapping[str, object] | None = None,
    timezone_override: str | None = None,
    utc_offset_override: str | None = None,
    has_location_override: bool = False,
) -> str | None:
    res_inst: datetime | None = getattr(context, "_resolved_instant", None)
    no_ovr = (
        not clock_overrides
        and not has_location_override
        and timezone_override is None
        and utc_offset_override is None
    )
    if no_ovr and res_inst is not None and res_inst.utcoffset() is not None:
        return _format_aware_iso(res_inst)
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
        return analysis_dt if dt_has_off else _format_aware_iso(merged)
    return analysis_dt if dt_has_off else None


def _parse_context_aware_datetime(text: str) -> datetime | None:
    return (
        parse_iso_datetime(f"{text[:-1]}+00:00" if text.endswith("Z") else text)
        if _DATETIME_OFFSET_SUFFIX_RE.search(text)
        else None
    )
