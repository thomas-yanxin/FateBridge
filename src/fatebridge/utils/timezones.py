"""Shared timezone parsing for input normalization and calendar calculations."""

import math
import re
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation, localcontext
from functools import lru_cache
from io import BytesIO
from zoneinfo import ZoneInfo

import pytz
from dateutil import tz
from pydantic_core import PydanticCustomError

from fatebridge.utils.civil_time import UTCCalendar, utc_calendar
from fatebridge.utils.errors import (
    UNRESOLVED_OFFSET_MESSAGE,
    EphemerisSourceError,
    LocalClockError,
    ParameterError,
)
from fatebridge.utils.tzif_transitions import TZifTransitions, read_tzif_transitions

OFFSET = re.compile(r"^(?:UTC|GMT)?([+-]?)(\d{1,2})(?::?(\d{2}))?$", re.IGNORECASE)
SECOND_OFFSET = re.compile(
    r"^(?:UTC|GMT)?([+-]?)(\d{1,2}):(\d{2}):(\d{2})$", re.IGNORECASE
)
HOURS = re.compile(r"^[+-]?\d{1,2}(?:\.\d+)?$")
UNSPECIFIED_LOCAL_DESIGNATIONS = ("-00", "zzz")


@dataclass(frozen=True)
class _ParsedTimezone:
    zone: tzinfo
    package_version: str | None = None
    iana_version: str | None = None
    decimal_hour_rounded: bool = False
    transitions: TZifTransitions | None = None


class _InvalidTimezoneError(ValueError):
    pass


def format_utc_offset(offset: timedelta) -> str:
    """Render the actual offset at the same precision as an ISO clock label."""
    return time(tzinfo=timezone(offset)).isoformat().removeprefix("00:00:00")


def _timezone_bytes(value: str) -> bytes:
    try:
        with pytz.open_resource(value) as resource:
            tzif_bytes = resource.read()
            assert isinstance(tzif_bytes, bytes), "pytz TZif resources are binary"
            return tzif_bytes
    except OSError as error:
        raise EphemerisSourceError("timezone_rules_unavailable") from error


def invalid_timezone_message(value: str, *, field: str | None = None) -> str:
    return (
        f"Invalid {field or 'birth timezone'}: {value!r}. "
        "Use an IANA name (e.g. 'Asia/Shanghai'), a UTC offset "
        "(e.g. '+08:00', 'UTC+8' or '+00:19:32'), or a bare offset in hours "
        "(e.g. '8', '-5', '5.5')."
    )


def parse_timezone_name(timezone_name: str, *, issue_path: str | None = None) -> tzinfo:
    """Parse a named zone or a validated UTC offset shared by all engines."""
    try:
        return _parse_timezone_name_cached(timezone_name.strip()).zone
    except _InvalidTimezoneError:
        if issue_path is None:
            raise
        raise ParameterError(
            invalid_timezone_message(timezone_name, field=issue_path),
            [{"path": issue_path, "code": "invalid_timezone"}],
            status_code=400,
        ) from None


def are_equivalent_timezones(first: str, second: str) -> bool:
    """Return whether two timezone identifiers denote identical TZDB rules."""
    left, right = first.strip(), second.strip()
    if left == right:
        return True
    try:
        z_left = parse_timezone_name(left)
        z_right = parse_timezone_name(right)
    except _InvalidTimezoneError:
        return False
    if isinstance(z_left, ZoneInfo) and isinstance(z_right, ZoneInfo):
        if (
            z_left.key is not None
            and z_right.key is not None
            and z_left.key in pytz._all_timezones_unchecked
            and z_right.key in pytz._all_timezones_unchecked
        ):
            return _timezone_bytes(z_left.key) == _timezone_bytes(z_right.key)
        return z_left.key == z_right.key
    return z_left == z_right


@lru_cache(maxsize=256)
def zone_defined_utc_offsets(tz_name: str) -> frozenset[timedelta]:
    """Return all defined UTC offsets declared by a timezone's rules."""
    try:
        parsed = _parse_timezone_name_cached(tz_name.strip())
    except (ValueError, ParameterError, PydanticCustomError):
        return frozenset()
    zone = parsed.zone
    if isinstance(zone, timezone):
        off = zone.utcoffset(None)
        return frozenset({off}) if off is not None else frozenset()
    offsets: set[timedelta] = set()
    if isinstance(zone, ZoneInfo) and zone.key is not None:
        if zone.key in pytz._all_timezones_unchecked:
            data = _timezone_bytes(zone.key)
            if (
                len(data) >= 44
                and data[:4] == b"TZif"
                and data[4:5] in {b"\0", b"2", b"3", b"4"}
            ):
                try:
                    counts = struct.unpack_from(">6I", data, 20)
                    at, size = 44, 4
                    if data[4:5] != b"\0":
                        isut, isstd, leaps, times, types, chars = counts
                        at += times * 5 + types * 6 + chars + leaps * 8 + isstd + isut
                        counts = struct.unpack_from(">6I", data, at + 20)
                        at, size = at + 44, 8
                    _isut, _isstd, _leaps, times, types, chars = counts
                    tt_start = at + times * (size + 1)
                    chars_start = tt_start + types * 6
                    chars_end = chars_start + chars
                    if chars_end <= len(data):
                        for idx in range(types):
                            utoff_sec, _isdst, desigidx = struct.unpack_from(
                                ">iBB", data, tt_start + idx * 6
                            )
                            end_nul = data.find(
                                b"\0", chars_start + desigidx, chars_end
                            )
                            if end_nul == -1:
                                end_nul = chars_end
                            abbr = data[chars_start + desigidx : end_nul].decode(
                                "ascii", errors="ignore"
                            )
                            if abbr not in UNSPECIFIED_LOCAL_DESIGNATIONS:
                                offsets.add(timedelta(seconds=utoff_sec))
                except (ValueError, struct.error):
                    pass
        for month in (1, 7):
            probe = datetime(2024, month, 15, 12, 0)
            for fold in (0, 1):
                cand = probe.replace(tzinfo=zone, fold=fold)
                if (
                    not is_unspecified_local_time(cand)
                    and (cand_off := cand.utcoffset()) is not None
                ):
                    offsets.add(cand_off)
    return frozenset(offsets)


def timezone_transition_candidates(
    zone: tzinfo, lower: datetime, upper: datetime
) -> tuple[datetime, ...] | None:
    """Enumerate (lower, upper] where the loaded transition index is complete.

    Supported TZif footers extend the index past its last explicit row.
    Other footers and objects without a bound index use the loaded-clock scan.
    """
    if lower.utcoffset() != timedelta(0) or upper.utcoffset() != timedelta(0):
        raise ValueError("Clock transition bounds require UTC instants")
    points = timezone_transition_calendar_candidates(
        zone, utc_calendar(lower), utc_calendar(upper)
    )
    if points is None:
        return None
    instants: list[datetime] = []
    for point in points:
        instant = point.as_datetime()
        assert instant is not None, "UTC cut must lie within the representable bounds"
        instants.append(instant)
    return tuple(instants)


def timezone_transition_calendar_candidates(
    zone: tzinfo, lower: UTCCalendar, upper: UTCCalendar
) -> tuple[UTCCalendar, ...] | None:
    """Index the loaded zone on the integer UTC calendar, including auxiliary years."""
    if not isinstance(zone, ZoneInfo):
        return None
    zone_name = zone.key
    if zone_name is None or zone_name not in pytz._all_timezones_unchecked:
        return None
    parsed = _parse_timezone_name_cached(zone_name)
    index = parsed.transitions
    if parsed.zone is not zone or index is None:
        return None
    return index.between(lower, upper)


def is_unspecified_local_time(moment: datetime) -> bool:
    """Recognize RFC 9636's placeholder and the legacy zzz spelling."""
    return moment.tzname() in UNSPECIFIED_LOCAL_DESIGNATIONS


def format_local_time_or_utc(
    moment: datetime, *, sep: str = "T", timespec: str = "auto"
) -> str:
    """Format a projected instant, using RFC 9557 Z when its offset is unknown."""
    if is_unspecified_local_time(moment):
        utc_label = moment.astimezone(timezone.utc).isoformat(
            sep=sep, timespec=timespec
        )
        return utc_label.removesuffix("+00:00") + "Z"
    return moment.isoformat(sep=sep, timespec=timespec)


def _require_defined_local_clock(
    moment: datetime, clock_label: str | None = None
) -> None:
    if not is_unspecified_local_time(moment):
        return
    if clock_label is None:
        raise PydanticCustomError(
            "unresolved_timezone_offset", UNRESOLVED_OFFSET_MESSAGE
        )
    raise ParameterError(
        f"unresolved local time：时区规则未定义{clock_label}的当地 UTC 偏移。",
        [{"path": "request", "code": "unresolved_timezone_offset"}],
    )


def require_defined_gap_offsets(moment: datetime, *, clock_label: str) -> None:
    """Require two defined TZif types before displacing a generated wall label."""
    if not isinstance(moment.tzinfo, ZoneInfo):
        return
    before, after = moment.replace(fold=0), moment.replace(fold=1)
    old, new = before.utcoffset(), after.utcoffset()
    if old is not None and new is not None and new > old:
        _require_defined_local_clock(before, clock_label)
        _require_defined_local_clock(after, clock_label)


def local_clock_instants(wall: datetime, zone: tzinfo) -> tuple[datetime, ...]:
    """Return each defined instant for a nominal clock in earlier-to-later order."""
    first = wall.replace(tzinfo=zone, fold=0)
    if isinstance(zone, timezone):
        return (first,)
    second = first.replace(fold=1)
    before, after = first.utcoffset(), second.utcoffset()
    assert before is not None and after is not None
    if after > before:
        _require_defined_local_clock(first, "候选钟时")
        _require_defined_local_clock(second, "候选钟时")
        return ()
    candidates = (first,) if before == after else (first, second)
    defined = tuple(
        candidate
        for candidate in candidates
        if not is_unspecified_local_time(candidate)
    )
    if not defined:
        _require_defined_local_clock(first, "候选钟时")
    return defined


def validate_local_clock(
    moment: datetime,
    *,
    allow_ambiguous: bool = False,
    clock_label: str | None = None,
    offset_field: str | None = None,
) -> None:
    """Reject nonexistent labels and require a defined, selected local type."""
    # PEP495's offset rules distinguish a gap (offset increases) from a fold
    # (offset decreases), without a UTC round trip that overflows at year1 or
    # 9999. Restrict this path to the fold-aware types returned by our parser;
    # third-party pre-PEP tzinfo implementations retain dateutil validation.
    if isinstance(moment.tzinfo, (ZoneInfo, timezone)):
        first = moment.replace(fold=0)
        second = moment.replace(fold=1)
        before, after = first.utcoffset(), second.utcoffset()
        if before is None or after is None:
            raise ValueError("Local clock validation requires an aware datetime")
        exists = after <= before
        ambiguous = after < before
        if not exists or (ambiguous and not allow_ambiguous):
            # The numeric fold/gap classification may use a TZif placeholder.
            # Only two defined local types can establish a civil clock change.
            _require_defined_local_clock(first, clock_label)
            _require_defined_local_clock(second, clock_label)
    else:
        exists = tz.datetime_exists(moment)
        ambiguous = tz.datetime_ambiguous(moment)
    label = clock_label or "出生钟时"
    issue_path = offset_field or "clock"
    if not exists:
        raise LocalClockError(
            "nonexistent_local_time",
            f"nonexistent local time：{label}处于时区偏移变动造成的跳时区间；请提供有效钟时。",
            moment,
            issues=[{"path": issue_path, "code": "nonexistent_local_time"}],
        )
    _require_defined_local_clock(moment, clock_label)
    if ambiguous and not allow_ambiguous:
        candidate_offsets: list[str] = []
        for candidate in (moment.replace(fold=0), moment.replace(fold=1)):
            if (
                not is_unspecified_local_time(candidate)
                and (off := candidate.utcoffset()) is not None
            ):
                candidate_offsets.append(format_utc_offset(off))
        allowed = sorted(set(candidate_offsets))
        constraints: dict[str, object] = (
            {"valid_offsets": allowed, "expected": allowed} if allowed else {}
        )
        issue: dict[str, object] = {"path": issue_path, "code": "ambiguous_local_time"}
        if constraints:
            issue["constraints"] = constraints
        raise LocalClockError(
            "ambiguous_local_time",
            f"ambiguous local time：{label}处于时区偏移变动造成的重复区间；请用明确 UTC 偏移消除歧义。",
            moment,
            issues=[issue],
        )


def timezone_rules_metadata(timezone_name: str) -> dict[str, str]:
    """Identify the rules actually used, independently of the host OS database."""
    parsed = _parse_timezone_name_cached(timezone_name.strip())
    if parsed.package_version is not None:
        assert parsed.iana_version is not None
        return {
            "provider": "zoneinfo.from_file",
            "database": "pytz",
            "package_version": parsed.package_version,
            "iana_version": parsed.iana_version,
            "future_policy": "extrapolate_pinned_rules_subject_to_legal_changes",
        }
    fixed = {"provider": "datetime.timezone", "database": "explicit_fixed_offset"}
    if parsed.decimal_hour_rounded:
        fixed.update(
            decimal_hour_rounding="nearest_microsecond_ties_even",
            offset_resolution_seconds="0.000001",
            rounding_error_bound_seconds="0.0000005",
        )
    return fixed


@lru_cache(maxsize=128)
def _parse_timezone_name_cached(value: str) -> _ParsedTimezone:
    if value.upper() == "GMT":
        # GMT is a known zero offset, with its own declared abbreviation.
        # Retain that label without depending on a named-zone resource.
        return _ParsedTimezone(timezone(timedelta(0), "GMT"))
    if value.upper() in {"UTC", "Z"}:
        return _ParsedTimezone(timezone.utc)
    match = SECOND_OFFSET.fullmatch(value) or OFFSET.fullmatch(value)
    if match:
        parts = match.groups()
        sign, hour_text, minute_text = parts[:3]
        hours, minutes = int(hour_text), int(minute_text or 0)
        last_seconds = int(parts[3]) if len(parts) == 4 else 0
        if (
            minutes >= 60
            or last_seconds >= 60
            or hours > 15
            or (hours == 15 and (minutes or last_seconds))
        ):
            raise _InvalidTimezoneError(invalid_timezone_message(value))
        seconds = (hours * 3600 + minutes * 60 + last_seconds) * (
            -1 if sign == "-" else 1
        )
        fixed_zone = (
            timezone(timedelta(0), "GMT")
            if seconds == 0 and value.upper().startswith("GMT")
            else timezone(timedelta(seconds=seconds))
        )
        return _ParsedTimezone(fixed_zone)
    if HOURS.fullmatch(value):
        # Preserve Unicode-digit and arbitrary decimal input scope. Compute
        # exactly before the final, explicitly reported microsecond step.
        decimal_text = "".join(str(int(c)) if c.isdecimal() else c for c in value)
        normalized = (
            decimal_text.rstrip("0").rstrip(".")
            if "." in decimal_text
            else decimal_text
        )
        offset_hours = Decimal(normalized)
        if offset_hours.copy_abs() > Decimal(15):
            raise _InvalidTimezoneError(invalid_timezone_message(value))
        with localcontext() as context:
            # The ten-digit multiplier remains exact for long inputs. Do not
            # inherit a caller's decimal precision or exponent limits.
            context.prec = max(28, len(normalized) + 16)
            context.Emin = min(context.Emin, -len(normalized) - 32)
            context.Emax = max(context.Emax, 32)
            microseconds = offset_hours * Decimal(3_600_000_000)
            rounded = microseconds.to_integral_value(rounding=ROUND_HALF_EVEN)
        return _ParsedTimezone(
            timezone(timedelta(microseconds=int(rounded))),
            decimal_hour_rounded=microseconds != rounded,
        )
    # Never let dateutil normalize malformed offsets (e.g. UTC+08:90).
    if value.upper().startswith(("UTC", "GMT", "+", "-")):
        raise _InvalidTimezoneError(invalid_timezone_message(value))
    # pytz's public lists filter out unreadable files lazily. That would label
    # a missing installed rule file as bad user input on the first cold lookup.
    # Its generated declaration list distinguishes unknown names from damaged
    # data. Keep this dependency detail local to the TZif adapter.
    # pytz distributes the IANA Factory entry outside its declaration list.
    if value != "Factory" and value not in pytz._all_timezones_unchecked:
        raise _InvalidTimezoneError(invalid_timezone_message(value))
    # Read the locked dependency's IANA TZif with the standard-library reader.
    # dateutil.tzfile truncates its transition table to the 32-bit interval:
    # pre-1901 dates can retain LMT and post-2037 dates lose future DST rules.
    # ZoneInfo handles the 64-bit section and POSIX footer. Loading the declared
    # data also avoids OS-dependent rules and missing newly introduced zones.
    data = _timezone_bytes(value)
    try:
        zone = ZoneInfo.from_file(BytesIO(data), key=value)
    except (ValueError, EOFError, struct.error, AssertionError) as error:
        raise EphemerisSourceError("timezone_rules_invalid") from error
    # A fixed designation can be checked before any wall label is supplied.
    # For zones that change over time, qualify the selected local type later.
    if zone.tzname(None) in UNSPECIFIED_LOCAL_DESIGNATIONS:
        raise PydanticCustomError(
            "unresolved_timezone_offset", UNRESOLVED_OFFSET_MESSAGE
        )
    return _ParsedTimezone(
        zone,
        pytz.__version__,
        pytz.OLSON_VERSION,
        transitions=read_tzif_transitions(data),
    )


CN_UTC8_LUNAR_ZONES = frozenset(
    {
        "Asia/Shanghai",
        "PRC",
        "Asia/Chongqing",
        "Asia/Chungking",
        "Asia/Harbin",
        "+08:00",
        "UTC+8",
    }
)
_CN_UTC8_LUNAR_ZONES = CN_UTC8_LUNAR_ZONES


def align_overseas_lunar_solar_date(
    target_solar: date,
    tz_name: str,
    *,
    hour: int | None = None,
    minute: int | None = None,
    second: int | None = None,
    time_text: str | None = None,
    time_window: Sequence[str] | None = None,
    unknown: bool = False,
    explicit_offset: str | None = None,
    tz_field: str = "birth_timezone",
    window_field: str = "birth_time_window",
) -> date:
    """Align an overseas civil date so its UTC+8 calendar date matches target_solar."""
    if unknown:
        return target_solar
    tz_obj = parse_timezone_name(tz_name, issue_path=tz_field)
    tz_key = getattr(tz_obj, "key", None)
    if tz_name in _CN_UTC8_LUNAR_ZONES or tz_key in _CN_UTC8_LUNAR_ZONES:
        return target_solar

    def _parse_hms(text: str) -> tuple[int, int, int] | None:
        raw = text.strip()
        if ":" not in raw:
            return None
        parts = raw.split(":")
        if len(parts) not in {2, 3}:
            return None
        try:
            hh_i = int(parts[0])
            mm_i = int(parts[1])
            ss_i = int(parts[2]) if len(parts) == 3 else 0
        except ValueError:
            return None
        if 0 <= hh_i <= 23 and 0 <= mm_i <= 59 and 0 <= ss_i <= 59:
            return hh_i, mm_i, ss_i
        return None

    probes: list[tuple[int, int, int]] = []
    if hour is not None and 0 <= hour <= 23:
        parsed_t = _parse_hms(time_text) if time_text is not None else None
        eff_min = minute
        if eff_min is None:
            eff_min = (
                parsed_t[1] if (parsed_t is not None and parsed_t[0] == hour) else 0
            )
        eff_sec = second
        if eff_sec is None:
            eff_sec = (
                parsed_t[2]
                if (
                    parsed_t is not None
                    and parsed_t[0] == hour
                    and parsed_t[1] == eff_min
                )
                else 0
            )
        if 0 <= eff_min <= 59 and 0 <= eff_sec <= 59:
            probes.append((hour, eff_min, eff_sec))
    elif time_text is not None:
        parsed = _parse_hms(time_text)
        if parsed is not None:
            eff_min = (
                minute if (minute is not None and 0 <= minute <= 59) else parsed[1]
            )
            eff_sec = (
                second if (second is not None and 0 <= second <= 59) else parsed[2]
            )
            probes.append((parsed[0], eff_min, eff_sec))
    elif time_window is not None and len(time_window) == 2:
        p0 = _parse_hms(str(time_window[0]))
        p1 = _parse_hms(str(time_window[1]))
        if p0 is not None and p1 is not None:
            cand_probes: list[tuple[int, int, int]] = [p0]
            if p1 > p0:
                s0 = p0[0] * 3600 + p0[1] * 60 + p0[2]
                s1 = p1[0] * 3600 + p1[1] * 60 + p1[2]
                step_sec = ((s0 // 1800) + 1) * 1800
                while step_sec < s1:
                    cand_probes.append((step_sec // 3600, (step_sec % 3600) // 60, 0))
                    step_sec += 1800
            if p1 != p0:
                cand_probes.append(p1)
                if (
                    p1 > p0
                    and p1[2] == 0
                    and len(str(time_window[1]).strip().split(":")) == 2
                ):
                    cand_probes.append((p1[0], p1[1], 59))
            seen_p: set[tuple[int, int, int]] = set()
            for cp in cand_probes:
                if cp not in seen_p:
                    seen_p.add(cp)
                    probes.append(cp)
    if not probes:
        return target_solar

    expected_off: timedelta | None = None
    if explicit_offset is not None and explicit_offset.strip():
        m_off = re.fullmatch(
            r"([+-])(\d{2}):(\d{2})(?::(\d{2}))?", explicit_offset.strip()
        )
        if m_off is not None:
            sign, h_s, m_s, s_s = m_off.groups()
            hh_o, mm_o, ss_o = int(h_s), int(m_s), int(s_s or 0)
            if hh_o < 24 and mm_o < 60 and ss_o < 60:
                expected_off = timedelta(hours=hh_o, minutes=mm_o, seconds=ss_o) * (
                    1 if sign == "+" else -1
                )

    utc8 = timezone(timedelta(hours=8))
    matched_days: set[date] = set()
    for hh, mm, ss in probes:
        matched_for_probe: date | None = None
        any_valid_inst = False
        all_days_had_insts = True
        target_day_had_insts = False
        for delta_days in (0, -1, 1):
            cand_day = target_solar + timedelta(days=delta_days)
            wall = datetime(cand_day.year, cand_day.month, cand_day.day, hh, mm, ss)
            raw_insts = local_clock_instants(wall, tz_obj)
            if not raw_insts:
                all_days_had_insts = False
                continue
            if delta_days == 0:
                target_day_had_insts = True
            insts = (
                [inst for inst in raw_insts if inst.utcoffset() == expected_off]
                if expected_off is not None
                else raw_insts
            )
            if insts:
                any_valid_inst = True
                if any(inst.astimezone(utc8).date() == target_solar for inst in insts):
                    matched_for_probe = cand_day
                    break
        if matched_for_probe is None:
            if time_window is not None and len(probes) > 1 and not all_days_had_insts:
                continue
            if target_day_had_insts and (expected_off is None or any_valid_inst):
                clock_str = (
                    f"{hh:02d}:{mm:02d}:{ss:02d}" if ss else f"{hh:02d}:{mm:02d}"
                )
                raise ParameterError(
                    f"海外农历日期 {target_solar.isoformat()} 在 {tz_name} 时区 {clock_str} "
                    "不存在对应的北京时间同日时刻（通常因夏令时回拨导致）；请核对出生时刻或改用公历日期输入。",
                    [
                        {
                            "path": tz_field,
                            "code": "nonexistent_overseas_lunar_clock",
                        }
                    ],
                )
            return target_solar
        matched_days.add(matched_for_probe)
    if len(matched_days) == 1:
        return next(iter(matched_days))
    if len(matched_days) > 1:
        dates_sorted = sorted(d.isoformat() for d in matched_days)
        raise ParameterError(
            f"海外农历出生时间窗口跨北京时间零点，对应两个本地公历日期（{', '.join(dates_sorted)}）；"
            "请缩小窗口至同一本地日期或改用公历日期输入。",
            [
                {
                    "path": window_field,
                    "code": "ambiguous_overseas_lunar_date_window",
                    "constraints": {"solar_dates": dates_sorted},
                }
            ],
        )
    return target_solar


def align_overseas_lunar_from_mapping(
    target_solar: date,
    tz_name: str,
    data: Mapping[str, object],
    *,
    prefix: str = "",
    stem: str = "birth_",
    tz_field: str | None = None,
) -> date:
    """Validate raw clock fields in data and align an overseas lunar solar date."""
    raw_hour = data.get(f"{prefix}{stem}hour")
    raw_min = data.get(f"{prefix}{stem}minute")
    raw_sec = data.get(f"{prefix}{stem}second")
    hour_arg = coerce_integral_clock_int(raw_hour)
    min_arg = coerce_integral_clock_int(raw_min)
    sec_arg = coerce_integral_clock_int(raw_sec)
    for part, raw, coerced in (
        ("hour", raw_hour, hour_arg),
        ("minute", raw_min, min_arg),
        ("second", raw_sec, sec_arg),
    ):
        if raw is not None and coerced is None:
            field_path = f"{prefix}{stem}{part}"
            raise ParameterError(
                f"{field_path} 须为有效整数",
                [{"path": field_path, "code": "invalid_lunar_options"}],
            )
    raw_time = data.get(f"{prefix}{stem}time")
    raw_win = data.get(f"{prefix}{stem}time_window")
    raw_unknown = coerce_bool_flag(data.get(f"{prefix}{stem}time_unknown"))
    raw_off = data.get(f"{prefix}{stem}utc_offset")
    return align_overseas_lunar_solar_date(
        target_solar,
        tz_name,
        hour=hour_arg,
        minute=min_arg,
        second=sec_arg,
        time_text=raw_time if isinstance(raw_time, str) else None,
        time_window=(
            [str(x) for x in raw_win]
            if isinstance(raw_win, (list, tuple)) and len(raw_win) == 2
            else None
        ),
        unknown=raw_unknown,
        explicit_offset=(
            raw_off.strip() if isinstance(raw_off, str) and raw_off.strip() else None
        ),
        tz_field=tz_field or f"{prefix}{stem}timezone",
        window_field=f"{prefix}{stem}time_window",
    )


def _tzif_transition_utc_instants(
    tz_obj: tzinfo, lo_utc: datetime, hi_utc: datetime
) -> list[datetime]:
    tz_key = getattr(tz_obj, "key", None)
    if not isinstance(tz_key, str) or not tz_key:
        return []
    try:
        entry = _parse_timezone_name_cached(tz_key)
    except (ValueError, ParameterError, KeyError, PydanticCustomError):
        return []
    if entry.transitions is None:
        return []
    cands = entry.transitions.between(utc_calendar(lo_utc), utc_calendar(hi_utc))
    if not cands:
        return []
    out: list[datetime] = []
    for item in cands:
        dt = item.as_datetime()
        if dt is not None:
            out.append(dt)
    return out


def _effective_local_date(
    t_utc: datetime,
    tz: tzinfo,
    *,
    day_divide: str = "current",
    allow_unspecified: bool = False,
) -> date | None:
    try:
        local = t_utc.astimezone(tz)
    except OverflowError:
        return None
    if not allow_unspecified and local.tzname() in UNSPECIFIED_LOCAL_DESIGNATIONS:
        return None
    if day_divide == "forward" and local.hour >= 23:
        if local.date() == date.max:
            return None
        return local.date() + timedelta(days=1)
    return local.date()


def exact_effective_day_bounds(
    d: date,
    tz: tzinfo,
    *,
    day_divide: str = "current",
    allow_unspecified: bool = False,
) -> tuple[datetime, datetime]:
    """Return exact earliest and latest aware instants whose effective local date equals d."""
    utc_min = datetime.min.replace(tzinfo=timezone.utc)
    utc_max = datetime.max.replace(tzinfo=timezone.utc)
    if day_divide == "current":
        try:
            s = datetime(d.year, d.month, d.day, 0, 0, 0, 0, tzinfo=tz, fold=0)
            e = datetime(d.year, d.month, d.day, 23, 59, 59, 999999, tzinfo=tz, fold=1)
            s_utc = s.astimezone(timezone.utc)
            e_utc = e.astimezone(timezone.utc)
            tr_lo = (
                utc_min
                if s_utc - utc_min < timedelta(hours=2)
                else s_utc - timedelta(hours=2)
            )
            tr_hi = (
                utc_max
                if utc_max - e_utc < timedelta(hours=2)
                else e_utc + timedelta(hours=2)
            )
            if (
                (
                    allow_unspecified
                    or (
                        s.tzname() not in UNSPECIFIED_LOCAL_DESIGNATIONS
                        and e.tzname() not in UNSPECIFIED_LOCAL_DESIGNATIONS
                    )
                )
                and s_utc.astimezone(tz) == s
                and e_utc.astimezone(tz) == e
                and (s_utc - timedelta(microseconds=1)).astimezone(tz).date() < d
                and (e_utc + timedelta(microseconds=1)).astimezone(tz).date() > d
                and (s_utc - timedelta(hours=4)).astimezone(tz).date() < d
                and (e_utc + timedelta(hours=4)).astimezone(tz).date() > d
                and not _tzif_transition_utc_instants(tz, tr_lo, tr_hi)
            ):
                return s, e
        except OverflowError:
            pass

    base = datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=timezone.utc)
    scan_lo = (
        utc_min if base - utc_min < timedelta(hours=18) else base - timedelta(hours=18)
    )
    scan_hi = (
        utc_max if utc_max - base < timedelta(hours=42) else base + timedelta(hours=42)
    )
    samples_set: set[datetime] = set()
    for step in range(121):
        offset = timedelta(minutes=30 * step) - timedelta(hours=18)
        if offset < timedelta(0) and base < utc_min - offset:
            t = utc_min
        elif offset > timedelta(0) and base > utc_max - offset:
            t = utc_max
        else:
            t = base + offset
        samples_set.add(t)
    us = timedelta(microseconds=1)
    for tr in _tzif_transition_utc_instants(tz, scan_lo, scan_hi):
        if tr > utc_min:
            samples_set.add(tr - us)
        samples_set.add(tr)
        if tr < utc_max:
            samples_set.add(tr + us)
    samples = sorted(samples_set)
    first_idx: int | None = None
    last_idx: int | None = None
    for idx, t in enumerate(samples):
        if (
            _effective_local_date(
                t, tz, day_divide=day_divide, allow_unspecified=allow_unspecified
            )
            == d
        ):
            if first_idx is None:
                first_idx = idx
            last_idx = idx
    if first_idx is None or last_idx is None:
        if not allow_unspecified and any(
            _effective_local_date(t, tz, day_divide=day_divide, allow_unspecified=True)
            == d
            for t in samples
        ):
            raise PydanticCustomError(
                "unresolved_timezone_offset", UNRESOLVED_OFFSET_MESSAGE
            )
        raise ValueError(f"日期 {d.isoformat()} 在目标时区不存在")

    lo = samples[first_idx - 1] if first_idx > 0 else utc_min
    hi = samples[first_idx]
    while (hi - lo) > us:
        mid = lo + (hi - lo) // 2
        if (
            _effective_local_date(
                mid, tz, day_divide=day_divide, allow_unspecified=allow_unspecified
            )
            == d
        ):
            hi = mid
        else:
            lo = mid
    start_utc = (
        lo
        if _effective_local_date(
            lo, tz, day_divide=day_divide, allow_unspecified=allow_unspecified
        )
        == d
        else hi
    )

    lo = samples[last_idx]
    hi = samples[last_idx + 1] if last_idx + 1 < len(samples) else utc_max
    while (hi - lo) > us:
        mid = lo + (hi - lo) // 2
        if (
            _effective_local_date(
                mid, tz, day_divide=day_divide, allow_unspecified=allow_unspecified
            )
            == d
        ):
            lo = mid
        else:
            hi = mid
    end_utc = (
        hi
        if _effective_local_date(
            hi, tz, day_divide=day_divide, allow_unspecified=allow_unspecified
        )
        == d
        else lo
    )

    return start_utc.astimezone(tz), end_utc.astimezone(tz)


def exact_civil_day_bounds(d: date, tz: tzinfo) -> tuple[datetime, datetime]:
    """Return exact earliest and latest aware instants whose local date equals d."""
    return exact_effective_day_bounds(d, tz, day_divide="current")


def coerce_bool_flag(raw: object) -> bool:
    """Coerce a bool, numeric flag, or string boolean literal without treating 'false' as True."""
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return bool(raw)
    if isinstance(raw, str):
        token = raw.strip().lower()
        if token in {"", "0", "false", "f", "no", "n", "off"}:
            return False
        if token in {"1", "true", "t", "yes", "y", "on"}:
            return True
    return False


def coerce_integral_clock_int(raw: object) -> int | None:
    """Coerce an int, integral float/Decimal, or ASCII integral numeric string to int."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        return int(raw) if math.isfinite(raw) and raw.is_integer() else None
    if isinstance(raw, Decimal):
        if raw.is_finite() and raw == raw.to_integral_value():
            return int(raw)
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if (
            not text
            or not text.isascii()
            or not re.fullmatch(r"[+-]?\d+(?:\.0+)?", text)
        ):
            return None
        try:
            dec = Decimal(text)
        except InvalidOperation:
            return None
        if dec.is_finite() and dec == dec.to_integral_value():
            return int(dec)
    return None
