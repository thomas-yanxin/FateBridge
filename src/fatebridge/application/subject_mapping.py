"""Subject, analysis-context, and location mapping helpers for batch execution."""

from __future__ import annotations

import calendar
from collections.abc import Collection, Mapping
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Annotated, get_args, get_origin
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Strict
from pydantic.fields import FieldInfo
from pydantic_core import PydanticCustomError

from fatebridge.application.location_clock import (
    _CLK_BOUNDS,
    _CLK_PARTS,
    _coerce_int_if_allowed,
    _context_aware_datetime_string,
    _date_string,
    _effective_place_location,
    _is_fixed_offset_zone,
    _is_named_iana_zone,
    _nonblank_str,
    _param_error,
    _resolve_context_clock_instant,
    _resolve_location_mapping,
    _strip_overridden_location_fields,
)
from fatebridge.application.subject_models import (
    AnalysisContext,
    BatchCallLike,
    SubjectProfile,
    SubjectPsychometricResponseSet,
)
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    ToolSpec,
    birth_time_rectifier_constraints,
)
from fatebridge.utils.civil_clock import parse_explicit_utc_offset
from fatebridge.utils.civil_time import parse_strict_time_text
from fatebridge.utils.errors import LocalClockError, ParameterError
from fatebridge.utils.places import resolve_birth_place_context, resolve_place_location
from fatebridge.utils.timezones import (
    are_equivalent_timezones,
    format_utc_offset,
    is_unspecified_local_time,
    local_clock_instants,
    parse_timezone_name,
    timezone_transition_candidates,
    zone_defined_utc_offsets,
)
from fatebridge.utils.typing_utils import non_none_branches, unwrap_optional

__all__ = [
    "resolve_call_arguments",
    "resolve_call_with_clock",
]


def _field_is_strict_int(field_info: FieldInfo) -> bool:
    if any(
        isinstance(meta, Strict) and meta.strict is not False
        for meta in field_info.metadata
    ):
        return True
    stack = [field_info.annotation]
    while stack:
        ann = stack.pop()
        if get_origin(ann) is Annotated:
            args = get_args(ann)
            if any(
                isinstance(meta, Strict) and meta.strict is not False
                for meta in args[1:]
            ):
                return True
            if args:
                stack.append(args[0])
        elif args := get_args(ann):
            stack.extend(args)
    return False


_GREGORIAN_ORDINAL_TO_JDN = 1721425


def _normalize_civil_wall_clock(
    year: int,
    month: int,
    day: int,
    hour: int,
    minute: int,
    second: int,
    calendar: str,
    hour_origin: str,
) -> datetime | None:
    if calendar not in {"proleptic_gregorian", "julian"}:
        return None
    if hour_origin not in {"midnight", "noon"}:
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
        return None
    if calendar == "proleptic_gregorian":
        try:
            jdn = date(year, month, day).toordinal() + _GREGORIAN_ORDINAL_TO_JDN
        except (ValueError, OverflowError):
            return None
    else:
        if not (1 <= year <= 9999 and 1 <= month <= 12):
            return None
        length = (
            31,
            29 if year % 4 == 0 else 28,
            31,
            30,
            31,
            30,
            31,
            31,
            30,
            31,
            30,
            31,
        )
        if not 1 <= day <= length[month - 1]:
            return None
        a = (14 - month) // 12
        y, m = year + 4800 - a, month + 12 * a - 3
        jdn = day + (153 * m + 2) // 5 + 365 * y + y // 4 - 32083
    noon = hour_origin == "noon"
    carry = int(noon and hour >= 12)
    final_ordinal = jdn - _GREGORIAN_ORDINAL_TO_JDN + carry
    if not 1 <= final_ordinal <= date.max.toordinal():
        return None
    final_date = date.fromordinal(final_ordinal)
    norm_hour = (hour + 12) % 24 if noon else hour
    return datetime(
        final_date.year, final_date.month, final_date.day, norm_hour, minute, second
    )


def _subject_birth_clock_matches(
    profile: SubjectProfile,
    target: datetime,
    *,
    ignore_keys: Collection[str] = (),
) -> bool:
    return all(
        getattr(profile, f"birth_{k}") == getattr(target, k)
        for k in _CLK_PARTS
        if k not in ignore_keys and getattr(profile, f"birth_{k}") is not None
    )


def _subject_birth_wall_clock(profile: SubjectProfile) -> datetime | None:
    y, m, d, h, mi, s = (
        profile.birth_year,
        profile.birth_month,
        profile.birth_day,
        profile.birth_hour,
        profile.birth_minute,
        profile.birth_second,
    )
    if y is None or m is None or d is None or h is None or mi is None or s is None:
        return None
    try:
        return datetime(y, m, d, h, mi, s)
    except (ValueError, OverflowError):
        return None


def _subject_birth_date(profile: SubjectProfile) -> date | None:
    if (bd := _nonblank_str(profile.birth_date)) is not None:
        try:
            return date.fromisoformat(bd)
        except ValueError:
            return None
    y, m, d = profile.birth_year, profile.birth_month, profile.birth_day
    if type(y) is int and type(m) is int and type(d) is int:
        try:
            return date(y, m, d)
        except (ValueError, OverflowError):
            return None
    return None


def _offset_valid_for_date(
    offset_text: str, sub_date: date, tz_name: str | None
) -> bool:
    if tz_name is None:
        return True
    for h, m, s in ((0, 0, 0), (12, 0, 0), (23, 59, 59)):
        wall = datetime(sub_date.year, sub_date.month, sub_date.day, h, m, s)
        if _offset_valid_for_wall(offset_text, wall, tz_name):
            return True
    return False


def _offset_valid_for_date_range(
    offset_text: str, start_date: date, end_date: date, tz_name: str
) -> bool:
    off_td = _parse_offset_timedelta(offset_text)
    if off_td is None:
        return False
    try:
        z_obj = parse_timezone_name(tz_name)
    except ValueError:
        return False
    mid_ord = (start_date.toordinal() + end_date.toordinal()) // 2
    for d_probe in (start_date, date.fromordinal(mid_ord), end_date):
        if _offset_valid_for_date(offset_text, d_probe, tz_name):
            return True
    try:
        lo_d = start_date - timedelta(days=1) if start_date > date.min else start_date
        hi_d = end_date + timedelta(days=1) if end_date < date.max else end_date
        lo_utc = datetime(lo_d.year, lo_d.month, lo_d.day, 0, 0, 0, tzinfo=timezone.utc)
        hi_utc = datetime(
            hi_d.year, hi_d.month, hi_d.day, 23, 59, 59, 999999, tzinfo=timezone.utc
        )
        cands = timezone_transition_candidates(z_obj, lo_utc, hi_utc)
    except (ValueError, OverflowError):
        cands = None
    if cands:
        for tr_utc in cands:
            for delta in (timedelta(seconds=-1), timedelta(seconds=1)):
                try:
                    probe = (tr_utc + delta).astimezone(z_obj)
                except (ValueError, OverflowError):
                    continue
                if (
                    start_date <= probe.date() <= end_date
                    and not is_unspecified_local_time(probe)
                    and probe.utcoffset() == off_td
                ):
                    return True
    return False


def _tod_interval_matches_clock(
    t_lo: tuple[int, int, int],
    t_hi: tuple[int, int, int],
    bh: int | None,
    bmi: int | None,
    bs: int | None,
    win_bounds: tuple[tuple[int, int, int], tuple[int, int, int]] | None,
) -> bool:
    lo_sec = t_lo[0] * 3600 + t_lo[1] * 60 + t_lo[2]
    hi_sec = t_hi[0] * 3600 + t_hi[1] * 60 + t_hi[2]
    if hi_sec < lo_sec:
        return False
    if win_bounds is not None:
        st_hms, en_hms = win_bounds
        st_sec = st_hms[0] * 3600 + st_hms[1] * 60 + st_hms[2]
        en_sec = en_hms[0] * 3600 + en_hms[1] * 60 + en_hms[2]
        if st_sec <= en_sec:
            return lo_sec <= en_sec and hi_sec >= st_sec
        return hi_sec >= st_sec or lo_sec <= en_sec
    if bh is not None and bmi is not None and bs is not None:
        s = bh * 3600 + bmi * 60 + bs
        return lo_sec <= s <= hi_sec
    if bh is not None and bmi is not None:
        s0 = bh * 3600 + bmi * 60
        return s0 <= hi_sec and s0 + 59 >= lo_sec
    if bh is not None and bs is not None:
        base = bh * 3600 + bs
        return any(lo_sec <= base + m * 60 <= hi_sec for m in range(60))
    if bh is not None:
        s0 = bh * 3600
        return s0 <= hi_sec and s0 + 3599 >= lo_sec
    if bmi is not None and bs is not None:
        return any(
            lo_sec <= h * 3600 + bmi * 60 + bs <= hi_sec
            for h in range(t_lo[0], t_hi[0] + 1)
        )
    if bmi is not None:
        return any(
            h * 3600 + bmi * 60 <= hi_sec and h * 3600 + bmi * 60 + 59 >= lo_sec
            for h in range(t_lo[0], t_hi[0] + 1)
        )
    if bs is not None:
        if hi_sec - lo_sec >= 60:
            return True
        if lo_sec // 60 == hi_sec // 60:
            return lo_sec % 60 <= bs <= hi_sec % 60
        return bs >= lo_sec % 60 or bs <= hi_sec % 60
    return True


def _instant_diff_seconds(a: datetime, b: datetime) -> float:
    oa = a.utcoffset() or timedelta(0)
    ob = b.utcoffset() or timedelta(0)
    wall_diff = (a.toordinal() - b.toordinal()) * 86400 + (
        (a.hour - b.hour) * 3600
        + (a.minute - b.minute) * 60
        + (a.second - b.second)
        + (a.microsecond - b.microsecond) / 1_000_000
    )
    return wall_diff - (oa - ob).total_seconds()


def _safe_astimezone(inst: datetime, tz_obj: tzinfo) -> datetime | None:
    try:
        return inst.astimezone(tz_obj)
    except OverflowError:
        pass
    src_off = inst.utcoffset()
    if src_off is None:
        return None
    base_wall = inst.replace(tzinfo=None)
    # Seed from local offset at base_wall to avoid UTC overflow at year 0001/9999.
    seed_offs: list[timedelta] = []
    for fold in (0, 1):
        cand = base_wall.replace(tzinfo=tz_obj, fold=fold)
        cand_off = cand.utcoffset()
        if cand_off is None:
            continue
        if _instant_diff_seconds(inst, cand) == 0:
            return cand
        if cand_off not in seed_offs:
            seed_offs.append(cand_off)
    if src_off not in seed_offs:
        seed_offs.append(src_off)
    for start_off in seed_offs:
        est_off = start_off
        for _ in range(3):
            try:
                probe_wall = base_wall + (est_off - src_off)
            except OverflowError:
                break
            progressed = False
            for fold in (0, 1):
                cand = probe_wall.replace(tzinfo=tz_obj, fold=fold)
                cand_off = cand.utcoffset()
                if cand_off is None:
                    continue
                if _instant_diff_seconds(inst, cand) == 0:
                    return cand
                if cand_off != est_off:
                    est_off = cand_off
                    progressed = True
            if not progressed:
                break
    return None


def _projected_same_hour_offset(
    resolved_instant: datetime, target_wall: datetime, tz_name: str | None
) -> str | None:
    if tz_name is None:
        return None
    try:
        z_obj = parse_timezone_name(tz_name)
    except ValueError:
        return None
    ctx_local = _safe_astimezone(resolved_instant, z_obj)
    if ctx_local is None:
        return None
    if is_unspecified_local_time(ctx_local):
        return None
    same_hour = (
        ctx_local.year,
        ctx_local.month,
        ctx_local.day,
        ctx_local.hour,
    ) == (
        target_wall.year,
        target_wall.month,
        target_wall.day,
        target_wall.hour,
    )
    if not same_hour:
        ctx_wall = ctx_local.replace(tzinfo=None)
        try:
            inst_ctx = local_clock_instants(ctx_wall, z_obj)
            inst_tgt = local_clock_instants(target_wall, z_obj)
        except (ParameterError, PydanticCustomError, ValueError, OverflowError):
            return None
        if len(inst_ctx) != 2 or len(inst_tgt) != 2:
            return None
        ctx_offs = {i.utcoffset() for i in inst_ctx}
        tgt_offs = {i.utcoffset() for i in inst_tgt}
        if None in ctx_offs or ctx_offs != tgt_offs:
            return None
        o0, o1 = inst_ctx[0].utcoffset(), inst_ctx[1].utcoffset()
        assert o0 is not None and o1 is not None
        if abs((target_wall - ctx_wall).total_seconds()) >= abs(
            (o0 - o1).total_seconds()
        ):
            return None
    off = ctx_local.utcoffset()
    if off is None or off.microseconds != 0:
        return None
    off_text = format_utc_offset(off)
    if not _offset_valid_for_wall(off_text, target_wall, tz_name):
        return None
    return off_text


def _resolve_edited_context_instant(
    context: AnalysisContext,
    partial_clock_overrides: Mapping[str, object],
    tz_name: str | None,
    ctx_eff_tz: str | None,
    *,
    strict_clock_keys: Collection[str] = (),
    coerce_numeric_overrides: bool = True,
    allow_ambiguous_hour_change: bool = False,
) -> datetime | None:
    if context._resolved_instant is None or not partial_clock_overrides:
        return None
    try:
        edited_inst = _resolve_context_clock_instant(
            context,
            clock_overrides=partial_clock_overrides,
            utc_offset_override=None,
            strict_clock_keys=strict_clock_keys,
            coerce_numeric_overrides=coerce_numeric_overrides,
        )
    except (ParameterError, ValueError, OverflowError):
        return None
    if edited_inst is None:
        return None
    if tz_name is None:
        return edited_inst
    try:
        tz_obj = parse_timezone_name(tz_name)
    except ValueError:
        return None
    ctx_local = _safe_astimezone(context._resolved_instant, tz_obj)
    ed_local = _safe_astimezone(edited_inst, tz_obj)
    if ctx_local is None or ed_local is None:
        return None
    ed_wall = ed_local.replace(tzinfo=None)
    if ed_local.utcoffset() == edited_inst.utcoffset() and (
        allow_ambiguous_hour_change
        or not _wall_is_ambiguous(ed_wall, ctx_eff_tz)
        or not _wall_is_ambiguous(ed_wall, tz_name)
        or ed_local.hour == ctx_local.hour
    ):
        return edited_inst
    return None


def _confirmed_subject_wall_offset(
    profile: SubjectProfile | None,
    raw_offset: str | None,
    wall: datetime,
    tz_name: str | None,
    *,
    uses_context_clock: bool,
    ignore_keys: Collection[str],
) -> str | None:
    if (
        uses_context_clock
        or profile is None
        or raw_offset is None
        or not _offset_valid_for_wall(raw_offset, wall, tz_name)
        or not _subject_birth_clock_matches(profile, wall, ignore_keys=ignore_keys)
    ):
        return None
    return raw_offset


def _resolve_cleanup_context_offset(
    context: AnalysisContext,
    partial_clock_overrides: Mapping[str, object],
    target_wall: datetime,
    tz_name: str | None,
    *,
    strict_clock_keys: Collection[str] = (),
    proj_inst: datetime | None = None,
    subject_valid_off: str | None = None,
) -> tuple[str | None, datetime | None]:
    if context._resolved_instant is None:
        return None, None
    if proj_inst is not None:
        if (
            off := (
                _matching_context_utc_offset(
                    proj_inst,
                    target_wall,
                    tz_name,
                    allow_unambiguous=True,
                )
                or _projected_same_hour_offset(proj_inst, target_wall, tz_name)
            )
        ) is not None:
            return off, proj_inst
    edited_clean: datetime | None = None
    if partial_clock_overrides:
        try:
            edited_clean = _resolve_context_clock_instant(
                context,
                clock_overrides=partial_clock_overrides,
                utc_offset_override=None,
                strict_clock_keys=strict_clock_keys,
                coerce_numeric_overrides=True,
            )
        except (ParameterError, ValueError, OverflowError):
            edited_clean = None
    # Tier 1: exact match on edited source instant.
    if (
        edited_clean is not None
        and (
            off := _matching_context_utc_offset(
                edited_clean,
                target_wall,
                tz_name,
                allow_unambiguous=True,
            )
        )
        is not None
        and (
            subject_valid_off is None
            or (
                _instant_diff_seconds(edited_clean, context._resolved_instant) != 0
                and _offsets_equal(off, subject_valid_off)
            )
        )
    ):
        return off, edited_clean
    # Tier 2: exact match on unedited context instant (beats approximate edited match).
    if (
        off := _matching_context_utc_offset(
            context._resolved_instant,
            target_wall,
            tz_name,
            allow_unambiguous=True,
        )
    ) is not None:
        return off, context._resolved_instant
    # Subject-owned confirmed occurrence beats approximate context projections.
    if subject_valid_off is not None:
        return (
            subject_valid_off,
            (
                target_wall.replace(tzinfo=timezone(sub_td))
                if (sub_td := _parse_offset_timedelta(subject_valid_off)) is not None
                else None
            ),
        )
    # Tier 3b: boundary 1-second physical proximity to a unique valid occurrence of target_wall.
    if (
        edited_clean is not None
        and _instant_diff_seconds(edited_clean, context._resolved_instant) != 0
        and tz_name is not None
    ):
        try:
            tz_obj = parse_timezone_name(tz_name)
        except ValueError:
            tz_obj = None
        if tz_obj is not None:
            near_matches: list[tuple[str, datetime]] = []
            seen_offs: set[timedelta] = set()
            for fold in (0, 1):
                cand = target_wall.replace(tzinfo=tz_obj, fold=fold)
                cand_off = cand.utcoffset()
                if (
                    cand_off is None
                    or cand_off.microseconds != 0
                    or cand_off in seen_offs
                ):
                    continue
                if cand.astimezone(tz_obj).replace(tzinfo=None) != target_wall:
                    continue
                seen_offs.add(cand_off)
                if abs(_instant_diff_seconds(edited_clean, cand)) <= 1:
                    near_matches.append(
                        (
                            format_utc_offset(cand_off),
                            target_wall.replace(tzinfo=timezone(cand_off)),
                        )
                    )
            if len(near_matches) == 1:
                return near_matches[0]
    # Tier 3a: approximate match on edited source instant.
    if (
        edited_clean is not None
        and _instant_diff_seconds(edited_clean, context._resolved_instant) != 0
        and (off := _projected_same_hour_offset(edited_clean, target_wall, tz_name))
        is not None
    ):
        return off, edited_clean
    # Tier 4: approximate match on unedited context instant.
    if (
        off := _projected_same_hour_offset(
            context._resolved_instant, target_wall, tz_name
        )
    ) is not None:
        return off, context._resolved_instant
    return None, None


def _offset_valid_for_subject_span(
    profile: SubjectProfile, raw_offset: str, tz_name: str | None
) -> bool:
    off_td = _parse_offset_timedelta(raw_offset)
    if off_td is None:
        return False
    sub_date = _subject_birth_date(profile)
    by = (
        sub_date.year
        if sub_date is not None
        else (
            profile.birth_year
            if type(profile.birth_year) is int and 1 <= profile.birth_year <= 9999
            else None
        )
    )
    bm = (
        sub_date.month
        if sub_date is not None
        else (
            profile.birth_month
            if type(profile.birth_month) is int and 1 <= profile.birth_month <= 12
            else None
        )
    )
    bd = (
        sub_date.day
        if sub_date is not None
        else (
            profile.birth_day
            if type(profile.birth_day) is int and 1 <= profile.birth_day <= 31
            else None
        )
    )
    if bm is not None and bd is not None:
        max_day = calendar.monthrange(by if by is not None else 2024, bm)[1]
        if bd > max_day:
            return False
    if tz_name is None:
        return True
    if off_td not in zone_defined_utc_offsets(tz_name):
        return False
    try:
        z_obj = parse_timezone_name(tz_name)
    except ValueError:
        return False
    if isinstance(z_obj, timezone):
        return z_obj.utcoffset(None) == off_td

    bh = profile.birth_hour if type(profile.birth_hour) is int else None
    bmi = profile.birth_minute if type(profile.birth_minute) is int else None
    bs = profile.birth_second if type(profile.birth_second) is int else None
    eff_bs = 59 if bs == 60 else bs
    win_bounds: tuple[tuple[int, int, int], tuple[int, int, int]] | None = None
    if profile.birth_time_window is not None:
        raw_start, raw_end = profile.birth_time_window
        try:
            st_h, st_m, st_s_opt = parse_strict_time_text(raw_start)
            en_h, en_m, en_s_opt = parse_strict_time_text(raw_end)
            st_s = st_s_opt if st_s_opt is not None else 0
            en_s = (
                en_s_opt
                if en_s_opt is not None
                else (59 if raw_start.strip() != raw_end.strip() else 0)
            )
            win_bounds = ((st_h, st_m, st_s), (en_h, en_m, en_s))
        except ValueError:
            win_bounds = None

    def _clock_ok(t_lo: tuple[int, int, int], t_hi: tuple[int, int, int]) -> bool:
        return _tod_interval_matches_clock(t_lo, t_hi, bh, bmi, eff_bs, win_bounds)

    def _wall_tod(dt: datetime) -> tuple[int, int, int]:
        return (dt.hour, dt.minute, dt.second)

    def _span_matches_date_range(
        local_lo: datetime, local_hi: datetime, start_d: date, end_d: date
    ) -> bool:
        clip_lo = max(local_lo, datetime(start_d.year, start_d.month, start_d.day))
        clip_hi = min(
            local_hi, datetime(end_d.year, end_d.month, end_d.day, 23, 59, 59)
        )
        if clip_lo > clip_hi:
            return False
        d_lo, d_hi = clip_lo.date(), clip_hi.date()
        if d_lo == d_hi:
            return _clock_ok(_wall_tod(clip_lo), _wall_tod(clip_hi))
        if _clock_ok(_wall_tod(clip_lo), (23, 59, 59)):
            return True
        if (d_hi - d_lo).days >= 2 and _clock_ok((0, 0, 0), (23, 59, 59)):
            return True
        return _clock_ok((0, 0, 0), _wall_tod(clip_hi))

    def _iter_offset_segments(
        lo_utc: datetime, hi_utc: datetime
    ) -> list[tuple[datetime, datetime]] | None:
        try:
            cands = timezone_transition_candidates(z_obj, lo_utc, hi_utc)
        except (ValueError, OverflowError):
            return None
        if cands is None:
            return None
        bounds: list[tuple[datetime, datetime]] = []
        pts = [lo_utc, *cands]
        for idx, seg_start in enumerate(pts):
            seg_end = (
                pts[idx + 1] - timedelta(microseconds=1)
                if idx + 1 < len(pts)
                else hi_utc
            )
            if seg_start > seg_end:
                continue
            p_probe: datetime | None = None
            for cand_dt in (
                seg_start,
                seg_end,
                seg_start + (seg_end - seg_start) // 2,
            ):
                try:
                    p_probe = cand_dt.astimezone(z_obj)
                    break
                except (ValueError, OverflowError):
                    continue
            if p_probe is None:
                continue
            if is_unspecified_local_time(p_probe) or p_probe.utcoffset() != off_td:
                continue
            try:
                p_lo = seg_start.astimezone(z_obj)
                local_lo = p_lo.replace(microsecond=0, tzinfo=None)
            except OverflowError:
                if off_td < timedelta(0):
                    local_lo = datetime(1, 1, 1, 0, 0, 0)
                else:
                    continue
            except ValueError:
                continue
            try:
                p_hi = seg_end.astimezone(z_obj)
                local_hi = p_hi.replace(microsecond=0, tzinfo=None)
            except OverflowError:
                if off_td > timedelta(0):
                    local_hi = datetime(9999, 12, 31, 23, 59, 59)
                else:
                    continue
            except ValueError:
                continue
            if idx == 0 and lo_utc == datetime(1, 1, 1, 0, 0, 0, tzinfo=timezone.utc):
                min_local = datetime(1, 1, 1, 0, 0, 0, tzinfo=z_obj)
                if (
                    not is_unspecified_local_time(min_local)
                    and min_local.utcoffset() == off_td
                ):
                    local_lo = datetime(1, 1, 1, 0, 0, 0)
            if idx == len(pts) - 1 and hi_utc == datetime(
                9999, 12, 31, 23, 59, 59, tzinfo=timezone.utc
            ):
                max_local = datetime(9999, 12, 31, 23, 59, 59, tzinfo=z_obj)
                if (
                    not is_unspecified_local_time(max_local)
                    and max_local.utcoffset() == off_td
                ):
                    local_hi = datetime(9999, 12, 31, 23, 59, 59)
            if local_lo <= local_hi:
                bounds.append((local_lo, local_hi))
        return bounds

    def _valid_on_date_fallback(d: date) -> bool:
        if bh is not None and bmi is not None and eff_bs is not None:
            try:
                wall = datetime(d.year, d.month, d.day, bh, bmi, eff_bs)
            except (ValueError, OverflowError):
                return False
            return _offset_valid_for_wall(raw_offset, wall, tz_name)
        if bh is not None and bmi is not None:
            return any(
                _offset_valid_for_wall(
                    raw_offset, datetime(d.year, d.month, d.day, bh, bmi, s), tz_name
                )
                for s in (0, 59)
            )
        if bh is not None and eff_bs is not None:
            return any(
                _offset_valid_for_wall(
                    raw_offset, datetime(d.year, d.month, d.day, bh, m, eff_bs), tz_name
                )
                for m in range(60)
            )
        if bh is not None:
            return any(
                _offset_valid_for_wall(
                    raw_offset, datetime(d.year, d.month, d.day, bh, m, s), tz_name
                )
                for m, s in ((0, 0), (59, 59))
            )
        if bmi is not None:
            for h in range(24):
                secs = (eff_bs,) if eff_bs is not None else (0, 59)
                if any(
                    _offset_valid_for_wall(
                        raw_offset, datetime(d.year, d.month, d.day, h, bmi, s), tz_name
                    )
                    for s in secs
                ):
                    return True
            return False
        if win_bounds is not None:
            (st_h, st_m, st_s), (en_h, en_m, en_s) = win_bounds
            probes = [(st_h, st_m, st_s), (en_h, en_m, en_s)]
            if (st_h, st_m, st_s) <= (en_h, en_m, en_s):
                probes.extend((h, 0, 0) for h in range(st_h + 1, en_h))
            else:
                probes.extend((h, 0, 0) for h in range(st_h + 1, 24))
                probes.extend((h, 0, 0) for h in range(0, en_h))
            return any(
                _offset_valid_for_wall(
                    raw_offset, datetime(d.year, d.month, d.day, h, m, s), tz_name
                )
                for h, m, s in probes
            )
        return _offset_valid_for_date(raw_offset, d, tz_name)

    def _date_range_utc(start_d: date, end_d: date) -> tuple[datetime, datetime]:
        lo_d = start_d - timedelta(days=1) if start_d > date.min else start_d
        hi_d = end_d + timedelta(days=1) if end_d < date.max else end_d
        return (
            datetime(lo_d.year, lo_d.month, lo_d.day, 0, 0, 0, tzinfo=timezone.utc),
            datetime(hi_d.year, hi_d.month, hi_d.day, 23, 59, 59, tzinfo=timezone.utc),
        )

    def _valid_in_date_range(start_d: date, end_d: date) -> bool:
        lo_utc, hi_utc = _date_range_utc(start_d, end_d)
        segs = _iter_offset_segments(lo_utc, hi_utc)
        if segs is None:
            mid_ord = (start_d.toordinal() + end_d.toordinal()) // 2
            return any(
                _valid_on_date_fallback(d_p)
                for d_p in (start_d, date.fromordinal(mid_ord), end_d)
            )
        return any(
            _span_matches_date_range(l_lo, l_hi, start_d, end_d) for l_lo, l_hi in segs
        )

    if sub_date is not None:
        if bh is not None and bmi is not None and eff_bs is not None:
            try:
                wall = datetime(
                    sub_date.year, sub_date.month, sub_date.day, bh, bmi, eff_bs
                )
            except (ValueError, OverflowError):
                return False
            return _offset_valid_for_wall(raw_offset, wall, tz_name)
        return _valid_in_date_range(sub_date, sub_date)

    if by is not None:
        if bm is not None:
            last_day = calendar.monthrange(by, bm)[1]
            return _valid_in_date_range(date(by, bm, 1), date(by, bm, last_day))
        lo_utc, hi_utc = _date_range_utc(date(by, 1, 1), date(by, 12, 31))
        segs = _iter_offset_segments(lo_utc, hi_utc)
        if bd is not None:
            dates = [
                date(by, m, bd)
                for m in range(1, 13)
                if bd <= calendar.monthrange(by, m)[1]
            ]
            if not dates:
                return False
            if segs is None:
                return any(_valid_on_date_fallback(d) for d in dates)
            return any(
                _span_matches_date_range(l_lo, l_hi, d, d)
                for l_lo, l_hi in segs
                for d in dates
            )
        if segs is None:
            return _offset_valid_for_date_range(
                raw_offset, date(by, 1, 1), date(by, 12, 31), tz_name
            )
        return any(
            _span_matches_date_range(l_lo, l_hi, date(by, 1, 1), date(by, 12, 31))
            for l_lo, l_hi in segs
        )

    lo_all = datetime(1800, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    hi_all = datetime(2100, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
    segs = _iter_offset_segments(lo_all, hi_all)
    if segs is None:
        return True
    for l_lo, l_hi in segs:
        if bm is not None and bd is not None:
            if l_hi.year - l_lo.year >= 9 and _clock_ok((0, 0, 0), (23, 59, 59)):
                return True
            for y in range(l_lo.year, l_hi.year + 1):
                if bd <= calendar.monthrange(y, bm)[1]:
                    d = date(y, bm, bd)
                    if _span_matches_date_range(l_lo, l_hi, d, d):
                        return True
        elif bm is not None:
            if l_hi.year - l_lo.year >= 2 and _clock_ok((0, 0, 0), (23, 59, 59)):
                return True
            for y in range(l_lo.year, l_hi.year + 1):
                if _span_matches_date_range(
                    l_lo,
                    l_hi,
                    date(y, bm, 1),
                    date(y, bm, calendar.monthrange(y, bm)[1]),
                ):
                    return True
        elif bd is not None:
            if (l_hi.date() - l_lo.date()).days >= 32 and _clock_ok(
                (0, 0, 0), (23, 59, 59)
            ):
                return True
            cur_y, cur_m = l_lo.year, l_lo.month
            while (cur_y, cur_m) <= (l_hi.year, l_hi.month):
                if bd <= calendar.monthrange(cur_y, cur_m)[1]:
                    d = date(cur_y, cur_m, bd)
                    if _span_matches_date_range(l_lo, l_hi, d, d):
                        return True
                if cur_m == 12:
                    cur_y, cur_m = cur_y + 1, 1
                else:
                    cur_m += 1
        else:
            if _span_matches_date_range(l_lo, l_hi, l_lo.date(), l_hi.date()):
                return True
    return False


def _parse_offset_timedelta(offset_text: str) -> timedelta | None:
    text = offset_text.strip()
    if not text:
        return None
    try:
        return parse_explicit_utc_offset(text, "analysis_utc_offset")
    except ParameterError:
        return None


def _offset_valid_for_wall(
    offset_text: str, wall: datetime, tz_name: str | None
) -> bool:
    if tz_name is None:
        return True
    off_td = _parse_offset_timedelta(offset_text)
    if off_td is None:
        return False
    try:
        z_obj = parse_timezone_name(tz_name)
    except ValueError:
        return False
    try:
        instants = local_clock_instants(wall, z_obj)
    except (ParameterError, PydanticCustomError, ValueError, OverflowError):
        return False
    return any(inst.utcoffset() == off_td for inst in instants)


def _wall_is_ambiguous(wall: datetime, tz_name: str | None) -> bool:
    if tz_name is None:
        return False
    try:
        z_obj = parse_timezone_name(tz_name)
    except ValueError:
        return False
    u0 = wall.replace(tzinfo=z_obj, fold=0).utcoffset()
    u1 = wall.replace(tzinfo=z_obj, fold=1).utcoffset()
    return u0 is not None and u1 is not None and u1 < u0


def _has_nonstandard_western_clock(resolved: Mapping[str, object]) -> bool:
    return resolved.get("analysis_calendar") not in (
        None,
        "proleptic_gregorian",
    ) or resolved.get("analysis_hour_origin") not in (None, "midnight")


def _offsets_equal(first: str, second: str) -> bool:
    if first == second:
        return True
    td1 = _parse_offset_timedelta(first)
    td2 = _parse_offset_timedelta(second)
    return td1 is not None and td1 == td2


def _unambiguous_wall_utc_offset(wall: datetime, tz_name: str | None) -> str | None:
    if tz_name is None:
        return None
    try:
        z_obj = parse_timezone_name(tz_name)
    except ValueError:
        return None
    u0 = wall.replace(tzinfo=z_obj, fold=0).utcoffset()
    u1 = wall.replace(tzinfo=z_obj, fold=1).utcoffset()
    if u0 is None or u1 is None or u0 != u1 or u0.microseconds != 0:
        return None
    return format_utc_offset(u0)


def _extract_resolved_wall_clock(
    resolved: Mapping[str, object],
    model_fields: Mapping[str, FieldInfo],
) -> datetime | None:
    raw_cal = resolved.get("analysis_calendar")
    cal = "proleptic_gregorian" if raw_cal is None else raw_cal
    raw_origin = resolved.get("analysis_hour_origin")
    origin = "midnight" if raw_origin is None else raw_origin
    if not isinstance(cal, str) or not isinstance(origin, str):
        return None
    y = resolved.get("analysis_year")
    m = resolved.get("analysis_month")
    d = resolved.get("analysis_day")
    h = resolved.get("analysis_hour")
    mi = resolved.get("analysis_minute")
    s = resolved.get("analysis_second")
    if y is None or m is None or d is None or h is None:
        return None
    raw_parts = (
        ("year", y),
        ("month", m),
        ("day", d),
        ("hour", h),
        ("minute", 0 if mi is None else mi),
        ("second", 0 if s is None else s),
    )
    ints: list[int] = []
    for k, raw_v in raw_parts:
        fi = model_fields.get(f"analysis_{k}")
        val = _coerce_int_if_allowed(
            raw_v, strict=fi is not None and _field_is_strict_int(fi)
        )
        if val is None:
            return None
        ints.append(val)
    return _normalize_civil_wall_clock(
        ints[0], ints[1], ints[2], ints[3], ints[4], ints[5], cal, origin
    )


def _matching_context_utc_offset(
    resolved_instant: datetime,
    resolved_wall: datetime,
    tz_name: str | None,
    *,
    allow_unambiguous: bool = False,
) -> str | None:
    if tz_name is None:
        return None
    wall_tuple = (
        resolved_wall.year,
        resolved_wall.month,
        resolved_wall.day,
        resolved_wall.hour,
        resolved_wall.minute,
        resolved_wall.second,
    )
    try:
        z_obj = parse_timezone_name(tz_name)
    except ValueError:
        return None
    ctx_local = _safe_astimezone(resolved_instant, z_obj)
    if ctx_local is None:
        return None
    ctx_off = ctx_local.utcoffset()
    if (
        ctx_off is None
        or (
            ctx_local.year,
            ctx_local.month,
            ctx_local.day,
            ctx_local.hour,
            ctx_local.minute,
            ctx_local.second,
        )
        != wall_tuple
    ):
        return None
    dt0 = resolved_wall.replace(tzinfo=z_obj, fold=0)
    dt1 = resolved_wall.replace(tzinfo=z_obj, fold=1)
    u0, u1 = dt0.utcoffset(), dt1.utcoffset()
    if u0 is None or u1 is None:
        return None
    if isinstance(z_obj, (ZoneInfo, timezone)):
        if u1 > u0:
            return None
        if not allow_unambiguous and u1 == u0:
            return None
    else:
        if not allow_unambiguous and u0 == u1:
            return None
        try:
            if (
                dt0.astimezone(timezone.utc).astimezone(z_obj).replace(tzinfo=None)
                != resolved_wall
            ):
                return None
        except OverflowError:
            return None
    if ctx_off not in (u0, u1) or ctx_off.microseconds != 0:
        return None
    return format_utc_offset(ctx_off)


def _reconcile_context_utc_offset(
    resolved: dict[str, object],
    *,
    resolved_instant: datetime,
    model_fields: Mapping[str, FieldInfo],
    tz_name: str | None,
    defaults: Mapping[str, object],
    clear_on_mismatch: bool,
    allow_unambiguous: bool = False,
) -> None:
    resolved_wall = _extract_resolved_wall_clock(resolved, model_fields)
    if (
        resolved_wall is not None
        and (
            matched_off := _matching_context_utc_offset(
                resolved_instant,
                resolved_wall,
                tz_name,
                allow_unambiguous=allow_unambiguous,
            )
        )
        is not None
    ):
        resolved["analysis_utc_offset"] = matched_off
    elif clear_on_mismatch:
        if defaults.get("analysis_utc_offset") is not None:
            resolved["analysis_utc_offset"] = deepcopy(defaults["analysis_utc_offset"])
        else:
            resolved.pop("analysis_utc_offset", None)


def _enforce_unknown_birth_time(
    resolved: dict[str, object],
    call_args: Mapping[str, object],
    model_fields: Mapping[str, FieldInfo],
    *,
    spec_name: str,
    profile: SubjectProfile,
    prefix: str = "",
    subject_key: str | None = None,
    date_clock: bool = False,
    input_modes: tuple[str, ...] = (),
    defaults: Mapping[str, object] | None = None,
    context_derived_utc_offset: bool = False,
) -> None:
    is_unknown = profile.birth_time_unknown is True
    has_window = profile.birth_time_window is not None
    if not is_unknown and not has_window:
        return
    if date_clock:
        for ck in (
            "analysis_hour",
            "analysis_minute",
            "analysis_second",
            "analysis_datetime",
        ):
            if ck not in call_args:
                resolved.pop(ck, None)
        if (
            "analysis_utc_offset" not in call_args
            and profile.birth_utc_offset is None
            and context_derived_utc_offset
        ):
            if (
                defaults is not None
                and "analysis_utc_offset" in defaults
                and defaults["analysis_utc_offset"] is not None
            ):
                resolved["analysis_utc_offset"] = deepcopy(
                    defaults["analysis_utc_offset"]
                )
            else:
                resolved.pop("analysis_utc_offset", None)
        if (
            "analysis_hour" in model_fields
            and model_fields["analysis_hour"].is_required()
            and call_args.get("analysis_hour") is None
        ):
            mode_label = (
                "birth_time_unknown=True" if is_unknown else "birth_time_window"
            )
            code = (
                "birth_time_unknown_unsupported"
                if is_unknown
                else "birth_time_window_unsupported"
            )
            constraints = birth_time_rectifier_constraints(
                "定盘" if is_unknown else "收窄时刻"
            )
            raise _param_error(
                f"对象 {subject_key!r} 声明了 {mode_label}，但工具 {spec_name} 需要确定的小时信息",
                "analysis_hour",
                code,
                **constraints,
            )
        return
    unknown_key = f"{prefix}birth_time_unknown"
    win_key = f"{prefix}birth_time_window"
    hour_key = f"{prefix}birth_hour"
    clock_keys = (
        hour_key,
        f"{prefix}birth_minute",
        f"{prefix}birth_second",
        f"{prefix}birth_time",
    )
    if has_window and any(k in call_args for k in (*clock_keys, unknown_key)):
        if win_key not in call_args:
            resolved.pop(win_key, None)
        return
    for ck in clock_keys:
        if ck not in call_args:
            resolved.pop(ck, None)
    if is_unknown and win_key not in call_args:
        resolved.pop(win_key, None)
    if (
        is_unknown
        and unknown_key not in model_fields
        and hour_key in model_fields
        and (
            model_fields[hour_key].is_required()
            or (win_key in model_fields and "birth_date_only" not in input_modes)
        )
        and call_args.get(hour_key) is None
    ):
        constraints = birth_time_rectifier_constraints("定盘")
        raise _param_error(
            f"工具 {spec_name} 不支持未知时辰（birth_time_unknown=True），且不能由 defaults 补填 {hour_key}",
            hour_key,
            "birth_time_unknown_unsupported",
            **constraints,
        )
    if (
        has_window
        and win_key not in model_fields
        and hour_key in model_fields
        and call_args.get(hour_key) is None
        and call_args.get(unknown_key) is not True
    ):
        constraints = birth_time_rectifier_constraints("收窄时刻")
        raise _param_error(
            f"工具 {spec_name} 不支持 birth_time_window，且不能由 defaults 补填 {hour_key}",
            hour_key,
            "birth_time_window_unsupported",
            **constraints,
        )


def _unwrap_list_item_model(annotation: object) -> type[BaseModel] | None:
    from typing import get_args, get_origin

    for branch in non_none_branches(annotation):
        if get_origin(branch) is list and (members := get_args(branch)):
            if isinstance((item := unwrap_optional(members[0])), type) and issubclass(
                item, BaseModel
            ):
                return item
    return None


def _map_subject_with_prefix(
    subject_key: str,
    profile: SubjectProfile,
    target_fields: Mapping[str, FieldInfo],
    *,
    prefix: str = "",
    target_prefix: str | None = None,
    include_true_solar_time: bool = True,
    explicit_args: Mapping[str, object] | None = None,
    include_subject_id: bool = False,
    reject_unsupported_birth_second: bool = False,
) -> dict[str, object]:
    args = explicit_args or {}
    mapped: dict[str, object] = (
        {"subject_id": subject_key}
        if include_subject_id and "subject_id" in target_fields
        else {}
    )
    clk_prefix = target_prefix or f"{prefix}birth_"
    name_field = f"{prefix}name"
    name_val = (
        profile.name
        if profile.name is not None
        else (
            subject_key
            if name_field in target_fields and target_fields[name_field].is_required()
            else None
        )
    )
    is_analysis = target_prefix == "analysis_"
    skip_clock = not is_analysis and (
        f"{prefix}effective_birth_year" in args
        or (prefix == "" and "effective_birth_year" in args)
    )
    partial_ymd = profile.birth_year is not None and (
        profile.birth_month is None or profile.birth_day is None
    )
    allow_partial = is_analysis or (
        "birth_year" in target_fields and target_fields["birth_year"].is_required()
    )

    candidates: dict[str, object | None] = {
        name_field: name_val,
        f"{prefix}full_name": None if is_analysis else profile.full_name,
        f"{prefix}gender": profile.gender,
    }
    overrides_date = not is_analysis and (
        args.get(f"{prefix}birth_date") is not None
        or args.get(f"{prefix}birth_calendar") is not None
    )
    overrides_ymd_part = not is_analysis and any(
        args.get(f"{prefix}birth_{p}") is not None for p in ("year", "month", "day")
    )
    overrides_time_string = (
        not is_analysis and args.get(f"{prefix}birth_time") is not None
    )
    overrides_time = overrides_time_string or (
        not is_analysis
        and any(
            args.get(f"{prefix}birth_{k}") is not None
            for k in ("hour", "minute", "second")
        )
    )
    overrides_second = (
        overrides_time_string
        or (not is_analysis and args.get(f"{prefix}birth_second") is not None)
        or (not is_analysis and args.get(f"{prefix}birth_time_unknown") is True)
        or (not is_analysis and args.get(f"{prefix}birth_time_window") is not None)
    )
    if not skip_clock:
        if (
            reject_unsupported_birth_second
            and not is_analysis
            and not overrides_second
            and profile.birth_time_unknown is not True
            and profile.birth_second not in (None, 0)
            and f"{clk_prefix}second" not in target_fields
        ):
            raise _param_error(
                f"对象 {subject_key!r} 包含非零 birth_second={profile.birth_second}，目标工具不支持秒级字段",
                f"{prefix}birth_second",
                "unsupported_birth_second",
            )
        for k in _CLK_PARTS:
            if overrides_date and k in {"year", "month", "day"}:
                continue
            if overrides_time_string and k in {"hour", "minute", "second"}:
                continue
            candidates[f"{clk_prefix}{k}"] = (
                None
                if (k == "year" and partial_ymd and not allow_partial)
                else getattr(profile, f"birth_{k}")
            )
        if not is_analysis:
            if not overrides_date and not overrides_ymd_part:
                candidates[f"{prefix}birth_date"] = _date_string(
                    profile.birth_date,
                    profile.birth_year,
                    profile.birth_month,
                    profile.birth_day,
                )
            if not overrides_time:
                candidates[f"{prefix}birth_time_unknown"] = profile.birth_time_unknown
                if (
                    profile.birth_time_window is not None
                    and f"{prefix}birth_time_unknown" not in args
                    and not any(
                        f"{prefix}birth_{k}" in args
                        for k in ("hour", "minute", "second", "time")
                    )
                ):
                    candidates[f"{prefix}birth_time_window"] = list(
                        profile.birth_time_window
                    )
    if include_true_solar_time:
        candidates[f"{prefix}use_true_solar_time"] = profile.use_true_solar_time
    if not is_analysis:
        if (
            f"{prefix}life_events" in target_fields
            and profile.life_events is not None
            and f"{prefix}life_events" not in args
        ):
            candidates[f"{prefix}life_events"] = [
                ev.model_dump(exclude_none=True) for ev in profile.life_events
            ]
        if (
            f"{prefix}psychometrics" in target_fields
            and profile.psychometrics is not None
            and f"{prefix}psychometrics" not in args
        ):
            candidates[f"{prefix}psychometrics"] = {
                scale: entry.model_dump(exclude_none=True)
                for scale, entry in profile.psychometrics.items()
            }
    candidates.update(
        _resolve_location_mapping(
            profile,
            source_prefix="birth_",
            field_prefix=clk_prefix,
            explicit_args=args,
            target_fields=target_fields,
            include_utc_offset=not skip_clock,
        )
    )
    mapped.update(
        {k: v for k, v in candidates.items() if k in target_fields and v is not None}
    )
    return mapped


def _is_date_clock_target(
    policy: BatchInputPolicy, target_fields: Mapping[str, FieldInfo]
) -> bool:
    return policy.subject_mode == "date_clock" or (
        "analysis_year" in target_fields
        and "birth_year" not in target_fields
        and "birth_date" not in target_fields
    )


def _map_analysis_context(
    context: AnalysisContext,
    target_fields: Mapping[str, FieldInfo],
    *,
    request_model: type[BaseModel],
    policy: BatchInputPolicy,
    explicit_args: Mapping[str, object],
    defaults: Mapping[str, object],
    requires_full_analysis_location: bool = False,
    hook_args: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Map shared AnalysisContext clock and location fields to a tool's contract."""
    basis = (
        explicit_args.get(policy.context_clock_basis_field)
        or defaults.get(policy.context_clock_basis_field)
        if policy.context_clock_basis_field
        else None
    )
    is_solar = isinstance(basis, str) and basis in policy.solar_clock_bases
    skip_clock = (
        explicit_args.get("analysis_age") is not None
        or defaults.get("analysis_age") is not None
    )
    loc = _resolve_location_mapping(
        context,
        source_prefix="analysis_",
        field_prefix="analysis_",
        explicit_args=explicit_args,
        target_fields=target_fields,
        include_utc_offset=not is_solar,
    )
    if is_solar:
        loc.pop("analysis_timezone", None)
    else:
        if (
            policy.context_timezone_field is not None
            and policy.context_timezone_field in target_fields
            and explicit_args.get(policy.context_timezone_field) is None
        ):
            _, _, eff_ctx_tz = _effective_place_location(
                context.analysis_longitude,
                context.analysis_latitude,
                context.analysis_timezone,
                context._resolved_place,
            )
            if eff_ctx_tz is not None:
                loc[policy.context_timezone_field] = eff_ctx_tz
        if requires_full_analysis_location:
            eff_place = explicit_args.get("analysis_place") or loc.get("analysis_place")
            eff_lon = (
                explicit_args.get("analysis_longitude")
                if explicit_args.get("analysis_longitude") is not None
                else loc.get("analysis_longitude")
            )
            eff_lat = (
                explicit_args.get("analysis_latitude")
                if explicit_args.get("analysis_latitude") is not None
                else loc.get("analysis_latitude")
            )
            if (
                _nonblank_str(eff_place) is None
                and (eff_lon is None or eff_lat is None)
                and "analysis_timezone" not in explicit_args
            ):
                loc.pop("analysis_timezone", None)
                loc.pop("analysis_utc_offset", None)

    clock_overrides = {
        k: explicit_args[f"analysis_{k}"]
        for k in _CLK_PARTS
        if explicit_args.get(f"analysis_{k}") is not None
    }
    has_ymd = bool(clock_overrides)
    overrides_analysis_date = explicit_args.get("analysis_date") is not None
    overrides_analysis_time = explicit_args.get("analysis_time") is not None
    overrides_analysis_dt = explicit_args.get("analysis_datetime") is not None
    candidates: dict[str, object | None] = dict(loc)
    aware_dt: str | None = None
    if (
        "analysis_datetime" in target_fields
        and not overrides_analysis_dt
        and not skip_clock
        and not overrides_analysis_date
        and not overrides_analysis_time
    ):
        exp_place = _nonblank_str(explicit_args.get("analysis_place"))
        exp_tz = _nonblank_str(explicit_args.get("analysis_timezone")) or (
            resolve_place_location(exp_place, place_field="analysis_place").timezone
            if exp_place
            else None
        )
        aware_dt = _context_aware_datetime_string(
            context,
            clock_overrides=clock_overrides if has_ymd else None,
            timezone_override=exp_tz,
            utc_offset_override=_nonblank_str(explicit_args.get("analysis_utc_offset")),
            has_location_override=exp_place is not None
            or explicit_args.get("analysis_longitude") is not None
            or explicit_args.get("analysis_latitude") is not None,
        )
        if aware_dt is not None:
            candidates["analysis_datetime"] = aware_dt
    if not skip_clock and not overrides_analysis_dt and aware_dt is None:
        for k in _CLK_PARTS:
            if (overrides_analysis_date or has_ymd) and k in {"year", "month", "day"}:
                if explicit_args.get(f"analysis_{k}") is not None:
                    continue
                if overrides_analysis_date:
                    continue
            if (overrides_analysis_time or has_ymd) and k in {
                "hour",
                "minute",
                "second",
            }:
                if overrides_analysis_time:
                    continue
            candidates[f"analysis_{k}"] = getattr(context, f"analysis_{k}")
    if policy.true_solar_time_scope == "analysis":
        candidates["use_true_solar_time"] = context.use_true_solar_time
    if context.window_start is not None and explicit_args.get("window_start") is None:
        candidates["window_start"] = context.window_start
    if context.window_end is not None and explicit_args.get("window_end") is None:
        candidates["window_end"] = context.window_end

    hook = getattr(request_model, "batch_context_fields", None)
    hook_fields = (
        hook(hook_args if hook_args is not None else explicit_args)
        if callable(hook)
        else None
    )
    allowed_set = set(hook_fields) if hook_fields is not None else None
    return {
        k: v
        for k, v in candidates.items()
        if k in target_fields
        and v is not None
        and (allowed_set is None or k in allowed_set)
    }


def _subject_key_prefixes_for_call(
    spec: ToolSpec, call: BatchCallLike
) -> list[tuple[str, str]]:
    policy = spec.batch_policy
    if call.subjects is not None:
        if policy.subject_mode == "pair":
            return list(zip(policy.pair_prefixes, call.subjects, strict=True))
        if policy.subject_mode == "birth_fields":
            return [("", call.subjects[0])] + (
                [(policy.optional_pair_prefix, call.subjects[1])]
                if policy.optional_pair_prefix and len(call.subjects) == 2
                else []
            )
        return []
    return (
        [("", call.subject)]
        if call.subject is not None
        and not _is_date_clock_target(policy, spec.request_model.model_fields)
        else []
    )


def _subject_prefixes_for_call(
    spec: ToolSpec, call: BatchCallLike, subjects: Mapping[str, SubjectProfile]
) -> list[tuple[str, SubjectProfile]]:
    return [
        (prefix, subjects[key])
        for prefix, key in _subject_key_prefixes_for_call(spec, call)
    ]


def _lookup_subject_psychometrics(
    profile: SubjectProfile, scale_name: str
) -> SubjectPsychometricResponseSet | None:
    psych_map = profile.psychometrics
    if not psych_map:
        return None
    for key, entry in psych_map.items():
        if key == scale_name:
            return entry
    return None


def _map_multi_subjects(
    spec: ToolSpec,
    subject_keys: list[str],
    subjects: Mapping[str, SubjectProfile],
    target_fields: Mapping[str, FieldInfo],
    *,
    explicit_args: Mapping[str, object],
    defaults: Mapping[str, object] | None = None,
) -> dict[str, object]:
    policy = spec.batch_policy
    if (
        policy.subject_mode == "subject_list"
        and policy.list_field
        and policy.list_field in target_fields
    ):
        im = _unwrap_list_item_model(target_fields[policy.list_field].annotation)
        inf = im.model_fields if im is not None else {}
        return {
            policy.list_field: [
                _map_subject_with_prefix(
                    k,
                    subjects[k],
                    inf,
                    include_true_solar_time=False,
                    include_subject_id=True,
                )
                for k in subject_keys
            ]
        }

    is_pair = policy.subject_mode == "pair"
    if is_pair and len(subject_keys) != 2:
        raise _param_error(
            f"工具 {spec.name} 需要恰好 2 个 subjects",
            "subjects",
            "invalid_subject_count",
            expected_count=2,
            actual_count=len(subject_keys),
        )
    if not is_pair and (
        policy.subject_mode != "birth_fields"
        or (policy.partner_field is None and policy.optional_pair_prefix is None)
    ):
        extra_kw: dict[str, object] = {}
        if (
            policy.subject_mode
            in {"birth_fields", "date_clock", "subject_list", "psychometrics"}
            and subject_keys
        ):
            extra_kw = {
                "hint": f"工具 {spec.name} 为单对象工具，请改用单数 'subject': '{subject_keys[0]}' 代替 'subjects'",
                "suggested_field": "subject",
            }
        raise _param_error(
            f"工具 {spec.name} 不支持多对象 subjects 映射",
            "subjects",
            "unsupported_subjects",
            **extra_kw,
        )
    if not is_pair and len(subject_keys) not in {1, 2}:
        raise _param_error(
            f"工具 {spec.name} 需要 1 或 2 个 subjects",
            "subjects",
            "invalid_subject_count",
            min_count=1,
            max_count=2,
            actual_count=len(subject_keys),
        )

    if is_pair:
        merged: dict[str, object] = {}
        defaults_map = defaults or {}
        scale_val = (
            explicit_args.get(policy.psychometric_scale_field)
            or defaults_map.get(policy.psychometric_scale_field)
            if policy.psychometric_scale_field
            else None
        )
        for key, prefix in zip(subject_keys, policy.pair_prefixes, strict=True):
            profile = subjects[key]
            merged.update(
                _map_subject_with_prefix(
                    key,
                    profile,
                    target_fields,
                    prefix=prefix,
                    explicit_args=explicit_args,
                    reject_unsupported_birth_second=policy.reject_unsupported_birth_second,
                )
            )
            ans_key = f"{prefix}answers"
            if (
                policy.psychometric_scale_field
                and ans_key in target_fields
                and ans_key not in explicit_args
                and isinstance(scale_val, str)
                and scale_val
            ):
                entry = _lookup_subject_psychometrics(profile, scale_val)
                if entry is None:
                    raise _param_error(
                        f"对象 {key!r} 缺少量表 {scale_val!r} 的心理作答数据",
                        f"subjects.{key}.psychometrics.{scale_val}",
                        "missing_subject_psychometrics",
                        scale=scale_val,
                        available_scales=sorted(profile.psychometrics or {}),
                    )
                max_items = dict(policy.psychometric_scale_max_items).get(scale_val)
                if max_items is not None:
                    if entry.ratings is not None and len(entry.ratings) > max_items:
                        raise _param_error(
                            f"对象 {key!r} 的量表 {scale_val!r} ratings 长度 {len(entry.ratings)} 超过上限 {max_items}",
                            f"subjects.{key}.psychometrics.{scale_val}.ratings",
                            "too_long",
                            max_length=max_items,
                        )
                    if entry.responses is not None:
                        bad_ids = [
                            k
                            for k in entry.responses
                            if int(k) < 1 or int(k) > max_items
                        ]
                        if bad_ids:
                            raise _param_error(
                                f"对象 {key!r} 的量表 {scale_val!r} 包含越界题号 {bad_ids[0]!r}",
                                f"subjects.{key}.psychometrics.{scale_val}.responses",
                                "invalid_item_id",
                                max_items=max_items,
                            )
                merged[ans_key] = entry.to_answer_map()
        return merged

    merged = _map_subject_with_prefix(
        subject_keys[0],
        subjects[subject_keys[0]],
        target_fields,
        explicit_args=explicit_args,
        reject_unsupported_birth_second=policy.reject_unsupported_birth_second,
    )
    if len(subject_keys) == 2:
        p2_key, p2 = subject_keys[1], subjects[subject_keys[1]]
        if policy.partner_field and policy.partner_field in target_fields:
            pm = unwrap_optional(target_fields[policy.partner_field].annotation)
            pf = (
                pm.model_fields
                if isinstance(pm, type) and issubclass(pm, BaseModel)
                else target_fields
            )
            pmap = _map_subject_with_prefix(
                p2_key, p2, pf, include_true_solar_time=False
            )
            if p2.birth_time_unknown or p2.birth_time_window is not None:
                if (
                    "birth_hour" in pf
                    and pf["birth_hour"].is_required()
                    and "birth_hour" not in pmap
                ):
                    mode_code = (
                        "birth_time_unknown_unsupported"
                        if p2.birth_time_unknown
                        else "birth_time_window_unsupported"
                    )
                    mode_label = (
                        "birth_time_unknown=True"
                        if p2.birth_time_unknown
                        else "birth_time_window"
                    )
                    constraints = birth_time_rectifier_constraints(
                        "定盘", include_discover_filter=False
                    )
                    raise _param_error(
                        f"工具 {spec.name} 的第二个对象 ({policy.partner_field}) 不支持 {mode_label}",
                        "subjects.1",
                        mode_code,
                        **constraints,
                    )
                for ck in ("birth_hour", "birth_minute", "birth_second"):
                    pmap.pop(ck, None)
            elif p2.birth_hour is not None and "birth_minute" not in pmap:
                pmap["birth_minute"] = 0
            merged[policy.partner_field] = pmap
        elif policy.optional_pair_prefix:
            merged.update(
                _map_subject_with_prefix(
                    p2_key,
                    p2,
                    target_fields,
                    prefix=policy.optional_pair_prefix,
                    explicit_args=explicit_args,
                )
            )
    return merged


def resolve_call_with_clock(
    spec: ToolSpec,
    call: BatchCallLike,
    *,
    subjects: Mapping[str, SubjectProfile],
    defaults: Mapping[str, object],
    context: AnalysisContext | None = None,
    explicit_arguments: Mapping[str, object] | None = None,
    out_meta: dict[str, bool] | None = None,
) -> tuple[dict[str, object], str | None]:
    """Resolve call args (defaults < context < subject(s) < call.arguments) plus aware call as_of."""
    model_fields = spec.request_model.model_fields
    policy = spec.batch_policy
    call_args = explicit_arguments if explicit_arguments is not None else call.arguments
    resolved: dict[str, object] = {
        k: deepcopy(v) for k, v in defaults.items() if k in model_fields
    }
    allowed_context_fields: set[str] | None = None
    ctx_mapped: dict[str, object] = {}
    context_derived_utc_offset = False
    if context is not None:
        hook_args: dict[str, object] = {**defaults, **call_args}
        if call.subject is not None:
            sub_prof = subjects[call.subject]
            if (
                sub_prof.birth_time_unknown is True
                and "birth_time_unknown" not in hook_args
            ):
                hook_args["birth_time_unknown"] = True
            if (
                sub_prof.birth_time_window is not None
                and "birth_time_window" not in hook_args
            ):
                hook_args["birth_time_window"] = list(sub_prof.birth_time_window)
        hook = getattr(spec.request_model, "batch_context_fields", None)
        hook_fields = hook(hook_args) if callable(hook) else None
        allowed_context_fields = set(hook_fields) if hook_fields is not None else None
        ctx_mapped = _map_analysis_context(
            context,
            model_fields,
            request_model=spec.request_model,
            policy=policy,
            explicit_args=call_args,
            defaults=defaults,
            requires_full_analysis_location=hasattr(
                spec.request_model, "_resolve_and_validate_analysis_location"
            ),
            hook_args=hook_args,
        )
        context_derived_utc_offset = (
            "analysis_utc_offset" in ctx_mapped
            and context._resolved_instant is not None
        )
        resolved.update(ctx_mapped)
    if (
        policy.context_timezone_field is not None
        and policy.context_timezone_field in model_fields
        and policy.context_timezone_field not in resolved
        and defaults.get("analysis_timezone") is not None
        and policy.context_timezone_field not in call_args
    ):
        resolved[policy.context_timezone_field] = defaults["analysis_timezone"]

    if call.subjects is not None or call.subject is not None:
        for restriction in policy.subject_restrictions:
            if (
                call_args.get(restriction.arg_name)
                or defaults.get(restriction.arg_name)
            ) == restriction.disallowed_value:
                raise _param_error(
                    restriction.message,
                    "subjects" if call.subjects is not None else "subject",
                    "unsupported_subject",
                )

    if call.subjects is not None:
        resolved.update(
            _map_multi_subjects(
                spec,
                call.subjects,
                subjects,
                model_fields,
                explicit_args=call_args,
                defaults=defaults,
            )
        )
    elif call.subject is not None:
        if policy.subject_mode in {"none", "pair"}:
            code = (
                "unsupported_subject"
                if policy.subject_mode == "none"
                else "pair_subjects_required"
            )
            msg = (
                f"工具 {spec.name} 不支持对象 subject 映射"
                if policy.subject_mode == "none"
                else f"工具 {spec.name} 需要使用 subjects（2 个对象），不能使用单个 subject"
            )
            raise _param_error(msg, "subject", code)
        if policy.subject_mode == "psychometrics":
            effective_subject_fields = model_fields
            action = call_args.get("action") or defaults.get("action") or "score"
            if (
                action != "list_items"
                and "responses" not in call_args
                and "ratings" not in call_args
            ):
                scale_key = policy.psychometric_scale
                subject_profile = subjects[call.subject]
                entry = (
                    _lookup_subject_psychometrics(subject_profile, scale_key)
                    if scale_key
                    else None
                )
                if entry is None:
                    raise _param_error(
                        f"对象 {call.subject!r} 缺少量表 {scale_key!r} 的心理作答数据",
                        f"subjects.{call.subject}.psychometrics.{scale_key}",
                        "missing_subject_psychometrics",
                        scale=scale_key,
                        available_scales=sorted(subject_profile.psychometrics or {}),
                    )
                if entry.responses is not None:
                    resolved["responses"] = deepcopy(entry.responses)
                    resolved.pop("ratings", None)
                elif entry.ratings is not None:
                    resolved["ratings"] = list(entry.ratings)
                    resolved.pop("responses", None)
            elif "responses" in call_args and "ratings" not in call_args:
                resolved.pop("ratings", None)
            elif "ratings" in call_args and "responses" not in call_args:
                resolved.pop("responses", None)
        elif policy.subject_mode == "subject_list":
            effective_subject_fields = model_fields
            resolved.update(
                _map_multi_subjects(
                    spec,
                    [call.subject],
                    subjects,
                    model_fields,
                    explicit_args=call_args,
                )
            )
        else:
            subject_fields = _resolve_effective_subject_fields(
                policy, model_fields, call_args, defaults
            )
            effective_subject_fields = subject_fields
            resolved.update(
                _map_subject_with_prefix(
                    call.subject,
                    subjects[call.subject],
                    subject_fields,
                    target_prefix=(
                        "analysis_"
                        if _is_date_clock_target(policy, subject_fields)
                        else None
                    ),
                    include_true_solar_time=policy.true_solar_time_scope == "birth",
                    explicit_args=call_args,
                    reject_unsupported_birth_second=policy.reject_unsupported_birth_second,
                )
            )
    else:
        effective_subject_fields = model_fields

    if (
        call.subjects is not None
        and len(call.subjects) == 2
        and policy.subject_mode == "birth_fields"
        and policy.optional_pair_prefix
    ):
        pp, preview = policy.optional_pair_prefix, {**resolved, **call_args}
        if not all(
            preview.get(f"{pp}birth_{c}") is not None for c in ("year", "month", "day")
        ) and not (
            f"{pp}full_name" in model_fields
            and _nonblank_str(preview.get(f"{pp}full_name")) is not None
        ):
            raise _param_error(
                f"工具 {spec.name} 的第二个对象 {call.subjects[1]!r} 缺少合盘所需的出生日期或全名字段",
                "subjects.1",
                "incomplete_pair_subject",
                subject_key=call.subjects[1],
                has_name_only=subjects[call.subjects[1]].name is not None,
            )

    bound_subjects = _subject_prefixes_for_call(spec, call, subjects)
    bound_prefixes = {prefix for prefix, _ in bound_subjects}
    for prefix in dict.fromkeys(
        (
            "",
            *policy.pair_prefixes,
            *((policy.optional_pair_prefix,) if policy.optional_pair_prefix else ()),
        )
    ):
        if prefix not in bound_prefixes:
            _strip_overridden_location_fields(
                resolved, call_args, prefix=f"{prefix}birth_"
            )
    for prefix, profile in bound_subjects:
        _strip_overridden_location_fields(
            resolved,
            call_args,
            prefix=f"{prefix}birth_",
            place_filled=profile._place_filled,
        )
        _enforce_unknown_birth_time(
            resolved,
            call_args,
            (
                effective_subject_fields
                if prefix == "" and call.subject is not None
                else model_fields
            ),
            spec_name=spec.name,
            profile=profile,
            prefix=prefix,
            input_modes=spec.input_modes,
        )

    is_date_clock = call.subject is not None and _is_date_clock_target(
        policy, model_fields
    )
    if is_date_clock and call.subject is not None:
        sub_prof = subjects[call.subject]
        _strip_overridden_location_fields(
            resolved, call_args, prefix="analysis_", place_filled=sub_prof._place_filled
        )
        _enforce_unknown_birth_time(
            resolved,
            call_args,
            model_fields,
            spec_name=spec.name,
            profile=sub_prof,
            subject_key=call.subject,
            date_clock=True,
            defaults=defaults,
            context_derived_utc_offset=context_derived_utc_offset,
        )
    elif context is not None:
        _strip_overridden_location_fields(
            resolved, call_args, prefix="analysis_", place_filled=context._place_filled
        )
    else:
        _strip_overridden_location_fields(resolved, call_args, prefix="analysis_")

    # Clear inherited defaults/subject/context date/time fields when call_args provides an alternate form
    for prefix in dict.fromkeys(
        (
            "",
            *policy.pair_prefixes,
            *((policy.optional_pair_prefix,) if policy.optional_pair_prefix else ()),
        )
    ):
        if call_args.get(f"{prefix}birth_date") is not None:
            for part in ("year", "month", "day"):
                if f"{prefix}birth_{part}" not in call_args:
                    resolved.pop(f"{prefix}birth_{part}", None)
        elif any(
            call_args.get(f"{prefix}birth_{part}") is not None
            for part in ("year", "month", "day")
        ):
            resolved.pop(f"{prefix}birth_date", None)
        if call_args.get(f"{prefix}birth_time") is not None:
            for part in ("hour", "minute", "second"):
                if f"{prefix}birth_{part}" not in call_args:
                    resolved.pop(f"{prefix}birth_{part}", None)
            if f"{prefix}birth_time_unknown" not in call_args:
                resolved.pop(f"{prefix}birth_time_unknown", None)
            if f"{prefix}birth_time_window" not in call_args:
                resolved.pop(f"{prefix}birth_time_window", None)
        elif any(
            call_args.get(f"{prefix}birth_{part}") is not None
            for part in ("hour", "minute", "second")
        ):
            for k in ("birth_time", "birth_time_unknown", "birth_time_window"):
                if f"{prefix}{k}" not in call_args:
                    resolved.pop(f"{prefix}{k}", None)
        elif call_args.get(f"{prefix}birth_time_unknown") is True:
            for k in (
                "birth_hour",
                "birth_minute",
                "birth_second",
                "birth_time",
                "birth_time_window",
            ):
                if f"{prefix}{k}" not in call_args:
                    resolved.pop(f"{prefix}{k}", None)
        elif call_args.get(f"{prefix}birth_time_window") is not None:
            for k in (
                "birth_hour",
                "birth_minute",
                "birth_second",
                "birth_time",
                "birth_time_unknown",
            ):
                if f"{prefix}{k}" not in call_args:
                    resolved.pop(f"{prefix}{k}", None)
    if call_args.get("analysis_datetime") is not None:
        for k in (
            "analysis_year",
            "analysis_month",
            "analysis_day",
            "analysis_hour",
            "analysis_minute",
            "analysis_second",
            "analysis_date",
            "analysis_time",
        ):
            if k not in call_args:
                resolved.pop(k, None)
    else:
        if call_args.get("analysis_date") is not None:
            for k in ("analysis_year", "analysis_month", "analysis_day"):
                if k not in call_args:
                    resolved.pop(k, None)
        elif any(
            call_args.get(f"analysis_{k}") is not None for k in ("year", "month", "day")
        ):
            resolved.pop("analysis_date", None)
        if call_args.get("analysis_time") is not None:
            for k in ("analysis_hour", "analysis_minute", "analysis_second"):
                if k not in call_args:
                    resolved.pop(k, None)
        elif any(
            call_args.get(f"analysis_{k}") is not None
            for k in ("hour", "minute", "second")
        ):
            resolved.pop("analysis_time", None)

    for key, value in call_args.items():
        resolved[key] = deepcopy(value)

    for prefix, profile in bound_subjects:
        if (
            profile.birth_second is not None
            and profile.birth_time_unknown is not True
            and profile.birth_time_window is None
            and f"{prefix}birth_time" not in call_args
            and resolved.get(f"{prefix}birth_second") == profile.birth_second
            and isinstance(resolved.get(f"{prefix}birth_time"), str)
        ):
            raw_def_time = str(resolved[f"{prefix}birth_time"])
            try:
                dh, dm, ds = parse_strict_time_text(
                    raw_def_time, allow_leap_second=True
                )
            except ValueError:
                pass
            else:
                has_sec_part = raw_def_time.strip().count(":") == 2
                existing_hour = resolved.get(f"{prefix}birth_hour")
                existing_min = resolved.get(f"{prefix}birth_minute")
                sec_ok = (
                    not has_sec_part
                    or ds is None
                    or (
                        ds == 0
                        and (
                            policy.preserve_lunar_calendar_when_clockless
                            or f"{prefix}birth_second" not in model_fields
                        )
                    )
                    or (
                        f"{prefix}birth_second" in model_fields
                        and profile.birth_second == ds
                    )
                )
                hour_fi = model_fields.get(f"{prefix}birth_hour")
                min_fi = model_fields.get(f"{prefix}birth_minute")
                existing_hour_ok = existing_hour is None or (
                    _coerce_int_if_allowed(
                        existing_hour,
                        strict=hour_fi is not None and _field_is_strict_int(hour_fi),
                    )
                    == dh
                )
                existing_min_ok = existing_min is None or (
                    _coerce_int_if_allowed(
                        existing_min,
                        strict=min_fi is not None and _field_is_strict_int(min_fi),
                    )
                    == dm
                )
                if sec_ok and existing_hour_ok and existing_min_ok:
                    if existing_hour is None and f"{prefix}birth_hour" in model_fields:
                        resolved[f"{prefix}birth_hour"] = dh
                    if existing_min is None and f"{prefix}birth_minute" in model_fields:
                        resolved[f"{prefix}birth_minute"] = dm
                    resolved.pop(f"{prefix}birth_time", None)

    if policy.preserve_lunar_calendar_when_clockless:
        bound_by_prefix = dict(bound_subjects)
        for pfx in dict.fromkeys(
            (
                "",
                *(
                    (policy.optional_pair_prefix,)
                    if policy.optional_pair_prefix
                    else ()
                ),
            )
        ):
            prof_for_pfx = bound_by_prefix.get(pfx)
            min_key = f"{pfx}birth_minute"
            if (
                min_key in defaults
                and min_key not in call_args
                and (prof_for_pfx is None or prof_for_pfx.birth_minute is None)
                and resolved.get(f"{pfx}birth_time") is None
                and resolved.get(f"{pfx}birth_hour") is None
            ):
                resolved.pop(min_key, None)
            sec_key = f"{pfx}birth_second"
            if (
                sec_key in defaults
                and sec_key not in call_args
                and (prof_for_pfx is None or prof_for_pfx.birth_second is None)
                and resolved.get(f"{pfx}birth_time") is None
                and (
                    resolved.get(f"{pfx}birth_hour") is None
                    or resolved.get(f"{pfx}birth_minute") is None
                )
            ):
                resolved.pop(sec_key, None)

    call_as_of: str | None = None
    basis = (
        call_args.get(policy.context_clock_basis_field)
        or defaults.get(policy.context_clock_basis_field)
        if policy.context_clock_basis_field
        else None
    )
    is_solar_call = isinstance(basis, str) and basis in policy.solar_clock_bases
    partial_clock_overrides = {
        c: call_args[f"analysis_{c}"]
        for c in _CLK_PARTS
        if call_args.get(f"analysis_{c}") is not None
    }
    has_non_partial_clock_ovr = any(
        k in call_args
        for k in (
            "analysis_date",
            "analysis_time",
            "analysis_datetime",
            "analysis_age",
        )
    )
    has_clock_ovr = bool(partial_clock_overrides) or has_non_partial_clock_ovr
    effective_ctx_fields = (
        allowed_context_fields if allowed_context_fields is not None else model_fields
    )
    subject_clock_unknown = (
        is_date_clock
        and call.subject is not None
        and (
            subjects[call.subject].birth_time_unknown is True
            or subjects[call.subject].birth_time_window is not None
        )
    )
    has_missing_date_part = any(
        (fn := f"analysis_{part}") in model_fields
        and fn not in call_args
        and (allowed_context_fields is None or fn in allowed_context_fields)
        for part in ("year", "month", "day")
    )
    unk_cached_strict_resolved = False
    unk_cached_strict_ed: datetime | None = None
    if (
        subject_clock_unknown
        and context is not None
        and context._resolved_instant is not None
        and not is_solar_call
        and not has_non_partial_clock_ovr
        and defaults.get("analysis_age") is None
        and "analysis_year" in model_fields
        and "analysis_datetime" not in model_fields
        and call.subject is not None
        and call_args.get("analysis_hour") is not None
        and (
            "analysis_minute" not in model_fields
            or not model_fields["analysis_minute"].is_required()
            or call_args.get("analysis_minute") is not None
        )
        and (
            "analysis_second" not in model_fields
            or not model_fields["analysis_second"].is_required()
            or call_args.get("analysis_second") is not None
        )
        and has_missing_date_part
    ):
        unk_date_tz = _nonblank_str(resolved.get("analysis_timezone")) or (
            resolve_place_location(pn, place_field="analysis_place").timezone
            if (pn := _nonblank_str(resolved.get("analysis_place")))
            else None
        )
        _, _, unk_date_ctx_tz = _effective_place_location(
            context.analysis_longitude,
            context.analysis_latitude,
            context.analysis_timezone,
            context._resolved_place,
        )

        unk_date_tz_obj: tzinfo | None = None
        if unk_date_tz is not None:
            try:
                unk_date_tz_obj = parse_timezone_name(unk_date_tz)
            except ValueError:
                unk_date_tz_obj = None

        def _to_unk_local(inst: datetime) -> datetime | None:
            if unk_date_tz is None:
                return inst
            if unk_date_tz_obj is None:
                return None
            return _safe_astimezone(inst, unk_date_tz_obj)

        def _omitted_clock_defaults_match(local_dt: datetime) -> bool:
            return all(
                (
                    fn not in model_fields
                    or part in partial_clock_overrides
                    or getattr(local_dt, part)
                    == (
                        model_fields[fn].default
                        if isinstance(model_fields[fn].default, int)
                        else 0
                    )
                )
                for part, fn in (
                    ("minute", "analysis_minute"),
                    ("second", "analysis_second"),
                )
            )

        def _valid_merged_date(cand_dt: datetime) -> bool:
            comb_y = partial_clock_overrides.get("year", cand_dt.year)
            comb_m = partial_clock_overrides.get("month", cand_dt.month)
            comb_d = partial_clock_overrides.get("day", cand_dt.day)
            if (
                type(comb_y) is not int
                or type(comb_m) is not int
                or type(comb_d) is not int
            ):
                return False
            try:
                date(comb_y, comb_m, comb_d)
            except ValueError:
                return False
            return True

        all_strict_int_ovr = all(
            type(v) is int for v in partial_clock_overrides.values()
        )
        has_date_override = any(
            k in partial_clock_overrides for k in ("year", "month", "day")
        )

        def _effective_clock_part(part: str, fn: str, fallback: int) -> int:
            raw = partial_clock_overrides.get(part)
            if type(raw) is int:
                return raw
            res_val = resolved.get(fn)
            if type(res_val) is int:
                return res_val
            field_info = model_fields.get(fn)
            if field_info is not None and type(field_info.default) is int:
                return field_info.default
            return fallback

        def _coherent_proj_date(proj_dt: datetime) -> datetime | None:
            if not partial_clock_overrides:
                return proj_dt
            req_h = _effective_clock_part("hour", "analysis_hour", proj_dt.hour)
            req_m = _effective_clock_part("minute", "analysis_minute", 0)
            req_s = _effective_clock_part("second", "analysis_second", 0)
            proj_naive = proj_dt.replace(tzinfo=None)
            base_d = proj_dt.date()
            best_dt: datetime | None = None
            best_diff: float | None = None
            for delta_days in (0, -1, 1, -2, 2):
                try:
                    adj_d = base_d + timedelta(days=delta_days)
                except OverflowError:
                    continue
                if has_date_override and not all(
                    getattr(adj_d, k) == partial_clock_overrides[k]
                    for k in ("year", "month", "day")
                    if k in partial_clock_overrides
                ):
                    continue
                try:
                    req_dt = datetime(
                        adj_d.year, adj_d.month, adj_d.day, req_h, req_m, req_s
                    )
                except ValueError:
                    continue
                diff = abs((req_dt - proj_naive).total_seconds())
                if best_diff is None or diff < best_diff:
                    best_diff = diff
                    best_dt = proj_dt.replace(
                        year=adj_d.year, month=adj_d.month, day=adj_d.day
                    )
            return best_dt

        unk_raw_ed: datetime | None = None
        if partial_clock_overrides and all_strict_int_ovr:
            try:
                unk_raw_ed = _resolve_context_clock_instant(
                    context,
                    clock_overrides=partial_clock_overrides,
                    utc_offset_override=None,
                    coerce_numeric_overrides=False,
                )
            except (ParameterError, LocalClockError) as exc:
                issues = exc.issues or ()
                if any(
                    issue.get("code") == "nonexistent_local_time" for issue in issues
                ):
                    raise
                if any(issue.get("code") == "ambiguous_local_time" for issue in issues):
                    cand_uoff = _nonblank_str(
                        call_args.get("analysis_utc_offset")
                    ) or _nonblank_str(defaults.get("analysis_utc_offset"))
                    if (
                        unk_date_tz is not None
                        and unk_date_ctx_tz is not None
                        and are_equivalent_timezones(unk_date_tz, unk_date_ctx_tz)
                        and cand_uoff is not None
                        and _parse_offset_timedelta(cand_uoff) is not None
                    ):
                        try:
                            unk_raw_ed = _resolve_context_clock_instant(
                                context,
                                clock_overrides=partial_clock_overrides,
                                utc_offset_override=cand_uoff,
                                coerce_numeric_overrides=False,
                            )
                        except (
                            ParameterError,
                            LocalClockError,
                            ValueError,
                            OverflowError,
                        ):
                            unk_raw_ed = None
                    else:
                        raise
                else:
                    unk_raw_ed = None
            except (ValueError, OverflowError):
                unk_raw_ed = None
            unk_cached_strict_resolved = True
            unk_cached_strict_ed = unk_raw_ed
        ctx_proj_local = _to_unk_local(context._resolved_instant)
        unk_raw_proj = _to_unk_local(unk_raw_ed) if unk_raw_ed is not None else None
        if (
            unk_date_tz_obj is not None
            and unk_raw_ed is not None
            and unk_raw_proj is None
        ):
            raise _param_error(
                "分析时刻换算到目标时区后超出支持年份范围",
                "analysis_datetime",
                "datetime_out_of_range",
            )
        unk_coherent_proj = (
            _coherent_proj_date(unk_raw_proj) if unk_raw_proj is not None else None
        )
        unk_sub_prof_date = subjects[call.subject]
        unk_sub_date = _subject_birth_date(unk_sub_prof_date)
        unk_sub_is_undated = (
            unk_sub_date is None
            and unk_sub_prof_date.birth_year is None
            and unk_sub_prof_date.birth_month is None
            and unk_sub_prof_date.birth_day is None
        )
        unk_proj_local: datetime | None = None
        fill_only_missing = False
        # Tier A: exact match against projected unedited context clock.
        if ctx_proj_local is not None:
            unk_src_local: datetime | None = None
            if unk_date_ctx_tz is not None:
                try:
                    unk_src_local = _safe_astimezone(
                        context._resolved_instant,
                        parse_timezone_name(unk_date_ctx_tz),
                    )
                except ValueError:
                    unk_src_local = None
            unk_src_date = (
                unk_src_local.date()
                if unk_src_local is not None
                else context._resolved_instant.date()
            )
            if (
                partial_clock_overrides
                and all(
                    _coerce_int_if_allowed(v, strict=False)
                    == getattr(ctx_proj_local, k)
                    for k, v in partial_clock_overrides.items()
                )
                and _omitted_clock_defaults_match(ctx_proj_local)
                and (
                    all_strict_int_ovr
                    or (
                        "year" not in partial_clock_overrides
                        and "month" in partial_clock_overrides
                        and "day" in partial_clock_overrides
                        and ctx_proj_local.year != unk_src_date.year
                        and (unk_sub_is_undated or unk_sub_date == unk_src_date)
                    )
                )
            ):
                unk_proj_local = ctx_proj_local
        # Tier B: strict-int edited instant projected into destination zone (representation-invariant).
        if unk_proj_local is None and unk_raw_proj is not None:
            if unk_coherent_proj is not None:
                unk_proj_local = unk_coherent_proj
            elif (
                has_date_override
                and ctx_proj_local is not None
                and _valid_merged_date(ctx_proj_local)
            ):
                unk_proj_local = ctx_proj_local
            elif (
                has_date_override
                and unk_raw_ed is not None
                and _valid_merged_date(unk_raw_ed)
            ):
                unk_proj_local = unk_raw_ed
        # Tier C: fill only missing date parts from projected unedited context clock.
        if (
            unk_proj_local is None
            and ctx_proj_local is not None
            and any(
                (fn := f"analysis_{part}") in model_fields
                and fn not in call_args
                and resolved.get(fn) is None
                and (allowed_context_fields is None or fn in allowed_context_fields)
                for part in ("year", "month", "day")
            )
        ):
            unk_proj_local = ctx_proj_local
            fill_only_missing = True
        if unk_proj_local is not None:
            restored_any_date = False
            for part in ("year", "month", "day"):
                fn = f"analysis_{part}"
                if (
                    fn in model_fields
                    and fn not in call_args
                    and (not fill_only_missing or resolved.get(fn) is None)
                    and (allowed_context_fields is None or fn in allowed_context_fields)
                ):
                    resolved[fn] = getattr(unk_proj_local, part)
                    restored_any_date = True
            if restored_any_date and out_meta is not None:
                out_meta["context_applied_analysis_clock"] = True
    if (
        subject_clock_unknown
        and context is not None
        and context._resolved_instant is not None
        and not is_solar_call
        and "analysis_utc_offset" in model_fields
        and "analysis_utc_offset" not in call_args
        and call.subject is not None
        and (
            allowed_context_fields is None
            or "analysis_utc_offset" in allowed_context_fields
        )
    ):
        unk_tz_name = _nonblank_str(resolved.get("analysis_timezone")) or (
            resolve_place_location(pn, place_field="analysis_place").timezone
            if (pn := _nonblank_str(resolved.get("analysis_place")))
            else None
        )
        _, _, unk_ctx_eff_tz = _effective_place_location(
            context.analysis_longitude,
            context.analysis_latitude,
            context.analysis_timezone,
            context._resolved_place,
        )
        unk_sub_prof = subjects[call.subject]
        unk_raw_sub_uoff = (
            unk_sub_prof.birth_utc_offset
            if isinstance(unk_sub_prof.birth_utc_offset, str)
            else None
        )
        unk_subj_uoff: str | None = None
        unk_foreign_cleaned = False
        unk_rw = (
            _extract_resolved_wall_clock(resolved, model_fields)
            if call_args.get("analysis_hour") is not None
            else None
        )
        unk_reconcile_inst = context._resolved_instant
        if unk_rw is not None and partial_clock_overrides:
            unk_allow_amb_hour = (
                unk_ctx_eff_tz is None
                or unk_tz_name is None
                or not are_equivalent_timezones(unk_tz_name, unk_ctx_eff_tz)
            )
            if unk_allow_amb_hour:
                if unk_cached_strict_resolved:
                    unk_edited_inst = unk_cached_strict_ed
                else:
                    try:
                        unk_edited_inst = _resolve_context_clock_instant(
                            context,
                            clock_overrides=partial_clock_overrides,
                            utc_offset_override=None,
                            coerce_numeric_overrides=True,
                        )
                    except (ParameterError, ValueError, OverflowError):
                        unk_edited_inst = None
            else:
                unk_edited_inst = _resolve_edited_context_instant(
                    context,
                    partial_clock_overrides,
                    unk_tz_name,
                    unk_ctx_eff_tz,
                    allow_ambiguous_hour_change=False,
                )
            if (
                unk_edited_inst is not None
                and _matching_context_utc_offset(
                    unk_edited_inst,
                    unk_rw,
                    unk_tz_name,
                    allow_unambiguous=True,
                )
                is not None
            ):
                unk_reconcile_inst = unk_edited_inst
            elif (
                _matching_context_utc_offset(
                    context._resolved_instant,
                    unk_rw,
                    unk_tz_name,
                    allow_unambiguous=True,
                )
                is None
                and (
                    unk_proj_off := (
                        _projected_same_hour_offset(
                            unk_edited_inst, unk_rw, unk_tz_name
                        )
                        if (
                            unk_edited_inst is not None
                            and _instant_diff_seconds(
                                unk_edited_inst, context._resolved_instant
                            )
                            != 0
                        )
                        else None
                    )
                    or _projected_same_hour_offset(
                        context._resolved_instant, unk_rw, unk_tz_name
                    )
                )
                is not None
                and (unk_proj_td := _parse_offset_timedelta(unk_proj_off)) is not None
            ):
                unk_reconcile_inst = unk_rw.replace(tzinfo=timezone(unk_proj_td))
        if unk_raw_sub_uoff is not None:
            _, _, unk_subj_eff_tz = _effective_place_location(
                unk_sub_prof.birth_longitude,
                unk_sub_prof.birth_latitude,
                unk_sub_prof.birth_timezone,
                unk_sub_prof._resolved_place,
            )
            unk_same_zone_subj = (
                unk_subj_eff_tz is not None
                and unk_tz_name is not None
                and are_equivalent_timezones(unk_tz_name, unk_subj_eff_tz)
            )
            unk_date_matches = unk_rw is not None and _subject_birth_clock_matches(
                unk_sub_prof, unk_rw, ignore_keys=()
            )
            unk_cm_off = (
                _matching_context_utc_offset(
                    unk_reconcile_inst,
                    unk_rw,
                    unk_tz_name,
                    allow_unambiguous=True,
                )
                if unk_rw is not None
                else None
            )
            unk_is_foreign = False
            if _parse_offset_timedelta(unk_raw_sub_uoff) is None:
                if resolved.get("analysis_utc_offset") is not None:
                    unk_subj_uoff = unk_raw_sub_uoff
            elif unk_subj_eff_tz is not None:
                if not _offset_valid_for_subject_span(
                    unk_sub_prof, unk_raw_sub_uoff, unk_subj_eff_tz
                ):
                    if unk_rw is not None and _offset_valid_for_wall(
                        unk_raw_sub_uoff, unk_rw, unk_tz_name
                    ):
                        raise ParameterError(
                            f"birth_utc_offset={unk_raw_sub_uoff!r}与时区{unk_subj_eff_tz!r}的实际偏移不一致。",
                            [
                                {
                                    "path": "analysis_utc_offset",
                                    "code": "utc_offset_mismatch",
                                }
                            ],
                            status_code=400,
                        )
                    if resolved.get("analysis_utc_offset") is not None:
                        unk_subj_uoff = unk_raw_sub_uoff
                elif unk_same_zone_subj:
                    if unk_rw is None or unk_date_matches:
                        if resolved.get("analysis_utc_offset") is not None:
                            unk_subj_uoff = unk_raw_sub_uoff
                    else:
                        unk_is_foreign = True
                else:
                    unk_is_foreign = True
            else:
                if unk_rw is not None:
                    unk_wall_amb = _wall_is_ambiguous(unk_rw, unk_tz_name)
                    unk_dest_tz_changed = (
                        _nonblank_str(call_args.get("analysis_timezone")) is not None
                        or _nonblank_str(call_args.get("analysis_place")) is not None
                    ) and (
                        unk_ctx_eff_tz is None
                        or unk_tz_name is None
                        or not are_equivalent_timezones(unk_tz_name, unk_ctx_eff_tz)
                    )
                    if not _offset_valid_for_subject_span(
                        unk_sub_prof, unk_raw_sub_uoff, unk_tz_name
                    ):
                        unk_is_foreign = False
                    elif unk_date_matches and not unk_dest_tz_changed:
                        unk_is_foreign = (
                            unk_wall_amb
                            and unk_cm_off is not None
                            and _offset_valid_for_wall(
                                unk_raw_sub_uoff, unk_rw, unk_tz_name
                            )
                            and not _offsets_equal(unk_raw_sub_uoff, unk_cm_off)
                        )
                    else:
                        unk_is_foreign = not _offset_valid_for_wall(
                            unk_raw_sub_uoff, unk_rw, unk_tz_name
                        ) or (
                            unk_cm_off is not None
                            and not _offsets_equal(unk_raw_sub_uoff, unk_cm_off)
                        )
                else:
                    unk_is_foreign = False
            if unk_subj_uoff is None:
                if unk_is_foreign:
                    if resolved.get("analysis_utc_offset") is not None:
                        unk_foreign_cleaned = True
                        if (
                            unk_rw is not None
                            and (
                                unk_unamb := _unambiguous_wall_utc_offset(
                                    unk_rw, unk_tz_name
                                )
                            )
                            is not None
                        ):
                            resolved["analysis_utc_offset"] = unk_unamb
                        elif defaults.get("analysis_utc_offset") is not None:
                            resolved["analysis_utc_offset"] = deepcopy(
                                defaults["analysis_utc_offset"]
                            )
                        else:
                            resolved.pop("analysis_utc_offset", None)
                elif resolved.get("analysis_utc_offset") is not None:
                    unk_subj_uoff = unk_raw_sub_uoff
        if unk_subj_uoff is None and call_args.get("analysis_hour") is not None:
            unk_ctx_has_explicit_offset = (
                context_derived_utc_offset or _is_fixed_offset_zone(unk_ctx_eff_tz)
            )
            _reconcile_context_utc_offset(
                resolved,
                resolved_instant=unk_reconcile_inst,
                model_fields=model_fields,
                tz_name=unk_tz_name,
                defaults=defaults,
                clear_on_mismatch=False,
                allow_unambiguous=unk_ctx_has_explicit_offset or unk_foreign_cleaned,
            )
    if (
        context is not None
        and context._resolved_instant is not None
        and not is_solar_call
        and not has_non_partial_clock_ovr
        and not subject_clock_unknown
        and defaults.get("analysis_age") is None
        and "analysis_year" in model_fields
        and "analysis_datetime" not in model_fields
        and not (
            call_args.get("analysis_year") is not None
            and "analysis_month" not in effective_ctx_fields
            and "analysis_day" not in effective_ctx_fields
            and "analysis_hour" not in effective_ctx_fields
        )
    ):
        strict_clock_keys = frozenset(
            c
            for c in partial_clock_overrides
            if (fi := model_fields.get(f"analysis_{c}")) is not None
            and _field_is_strict_int(fi)
        )
        if "analysis_timezone" in model_fields:
            tz_name = _nonblank_str(resolved.get("analysis_timezone")) or (
                resolve_place_location(pn, place_field="analysis_place").timezone
                if (pn := _nonblank_str(resolved.get("analysis_place")))
                else None
            )
        else:
            tz_name = _nonblank_str(resolved.get("birth_timezone")) or (
                resolve_birth_place_context(pn).timezone
                if (pn := _nonblank_str(resolved.get("birth_place")))
                else None
            )
        _, _, ctx_eff_tz = _effective_place_location(
            context.analysis_longitude,
            context.analysis_latitude,
            context.analysis_timezone,
            context._resolved_place,
        )
        ctx_zone_key = ctx_eff_tz or (
            format_utc_offset(uo)
            if (uo := context._resolved_instant.utcoffset()) is not None
            else None
        )
        different_tz_from_context = (
            tz_name is not None
            and ctx_zone_key is not None
            and not are_equivalent_timezones(tz_name, ctx_zone_key)
        )
        ctx_local: datetime | None = None
        if tz_name is not None:
            try:
                ctx_local = _safe_astimezone(
                    context._resolved_instant, parse_timezone_name(tz_name)
                )
            except ValueError:
                ctx_local = None
        ctx_has_explicit_offset = context_derived_utc_offset or _is_fixed_offset_zone(
            ctx_eff_tz
        )
        sub_has_date_or_clock = (
            is_date_clock
            and call.subject is not None
            and any(
                getattr(subjects[call.subject], f"birth_{k}") is not None
                for k in (
                    "year",
                    "month",
                    "day",
                    "date",
                    "hour",
                    "minute",
                    "second",
                    "time",
                )
            )
        )
        nonstd_western = _has_nonstandard_western_clock(resolved)
        defer_nonstd_western = nonstd_western and (
            "hour" in partial_clock_overrides
            or (not different_tz_from_context and bool(partial_clock_overrides))
        )
        coerce_num = (
            _is_date_clock_target(policy, model_fields)
            and not sub_has_date_or_clock
            and not nonstd_western
        )
        cross_tz_hour_defer = (
            different_tz_from_context
            and "hour" in partial_clock_overrides
            and not (
                sub_has_date_or_clock
                and not all(
                    k in partial_clock_overrides for k in ("year", "month", "day")
                )
            )
        )
        if cross_tz_hour_defer and not nonstd_western and tz_name is not None:
            try:
                probe_inst = _resolve_context_clock_instant(
                    context,
                    clock_overrides=partial_clock_overrides,
                    utc_offset_override=None,
                    strict_clock_keys=strict_clock_keys,
                    coerce_numeric_overrides=coerce_num,
                )
            except (ParameterError, ValueError, OverflowError):
                probe_inst = None
            if probe_inst is not None:
                try:
                    probe_local = _safe_astimezone(
                        probe_inst, parse_timezone_name(tz_name)
                    )
                except ValueError:
                    probe_local = None
                if (
                    probe_local is not None
                    and probe_local.utcoffset() == probe_inst.utcoffset()
                ):
                    cross_tz_hour_defer = False
        defer_to_resolved = cross_tz_hour_defer or defer_nonstd_western
        known_sub_prof: SubjectProfile | None = None
        raw_sub_uoff: str | None = None
        subj_uoff: str | None = None
        foreign_subject_utc_offset = False
        target_wall: datetime | None = None
        uses_context_clock = False
        proj_inst: datetime | None = None
        foreign_clean_inst: datetime | None = None
        edited_keys: set[str] = set()
        foreign_resolved_unamb = False
        if (
            is_date_clock
            and call.subject is not None
            and "analysis_utc_offset" not in call_args
            and resolved.get("analysis_utc_offset") is not None
        ):
            known_sub_prof = subjects[call.subject]
            sub_prof = known_sub_prof
            raw_sub_uoff = (
                sub_prof.birth_utc_offset
                if isinstance(sub_prof.birth_utc_offset, str)
                else None
            )
            if raw_sub_uoff is not None:
                _, _, subj_eff_tz = _effective_place_location(
                    sub_prof.birth_longitude,
                    sub_prof.birth_latitude,
                    sub_prof.birth_timezone,
                    sub_prof._resolved_place,
                )
                same_named_zone = (
                    subj_eff_tz is not None
                    and tz_name is not None
                    and are_equivalent_timezones(tz_name, subj_eff_tz)
                )
                if defer_to_resolved:
                    target_wall = _extract_resolved_wall_clock(resolved, model_fields)
                    uses_context_clock = False
                elif not partial_clock_overrides:
                    if ctx_local is not None:
                        target_wall = ctx_local.replace(tzinfo=None)
                        uses_context_clock = True
                    else:
                        target_wall = _extract_resolved_wall_clock(
                            resolved, model_fields
                        )
                        uses_context_clock = False
                else:
                    valid_overrides: dict[str, int] = {}
                    overrides_valid = True
                    for ck, cv in partial_clock_overrides.items():
                        if cv is None:
                            continue
                        coerced = _coerce_int_if_allowed(
                            cv,
                            strict=not coerce_num or ck in strict_clock_keys,
                        )
                        if coerced is None:
                            overrides_valid = False
                            break
                        bounds = _CLK_BOUNDS.get(ck)
                        if bounds is not None and not (
                            bounds[0] <= coerced <= bounds[1]
                        ):
                            overrides_valid = False
                            break
                        valid_overrides[ck] = coerced
                    if not overrides_valid:
                        target_wall = _extract_resolved_wall_clock(
                            resolved, model_fields
                        )
                        uses_context_clock = False
                    else:
                        base_local: datetime | None
                        if ctx_eff_tz is not None and _is_named_iana_zone(ctx_eff_tz):
                            try:
                                base_local = _safe_astimezone(
                                    context._resolved_instant,
                                    parse_timezone_name(ctx_eff_tz),
                                )
                            except ValueError:
                                base_local = None
                        else:
                            base_local = context._resolved_instant
                        if base_local is None:
                            target_wall = _extract_resolved_wall_clock(
                                resolved, model_fields
                            )
                            uses_context_clock = False
                        elif all(
                            getattr(base_local, k) == v
                            for k, v in valid_overrides.items()
                        ):
                            target_wall = (
                                ctx_local.replace(tzinfo=None)
                                if ctx_local is not None
                                else None
                            )
                            uses_context_clock = target_wall is not None
                        else:
                            edited_keys = {
                                k
                                for k, v in valid_overrides.items()
                                if getattr(base_local, k) != v
                            }
                            merged_parts = {
                                k: valid_overrides.get(k, getattr(base_local, k))
                                for k in _CLK_PARTS
                            }
                            base_wall: datetime | None
                            try:
                                base_wall = datetime(
                                    merged_parts["year"],
                                    merged_parts["month"],
                                    merged_parts["day"],
                                    merged_parts["hour"],
                                    merged_parts["minute"],
                                    merged_parts["second"],
                                )
                            except (ValueError, OverflowError):
                                base_wall = None
                            if base_wall is None:
                                target_wall = _extract_resolved_wall_clock(
                                    resolved, model_fields
                                )
                                uses_context_clock = False
                            elif not different_tz_from_context:
                                target_wall = base_wall
                                uses_context_clock = True
                            else:
                                proj_wall: datetime | None = None
                                try:
                                    proj_inst = _resolve_context_clock_instant(
                                        context,
                                        clock_overrides=partial_clock_overrides,
                                        utc_offset_override=None,
                                        strict_clock_keys=strict_clock_keys,
                                        coerce_numeric_overrides=coerce_num,
                                    )
                                    if proj_inst is not None and tz_name is not None:
                                        safe_proj = _safe_astimezone(
                                            proj_inst, parse_timezone_name(tz_name)
                                        )
                                        proj_wall = (
                                            safe_proj.replace(tzinfo=None)
                                            if safe_proj is not None
                                            else None
                                        )
                                except (ParameterError, ValueError, OverflowError):
                                    proj_wall = None
                                    proj_inst = None
                                if proj_wall is not None:
                                    target_wall = proj_wall
                                    uses_context_clock = True
                                else:
                                    proj_inst = None
                                    target_wall = _extract_resolved_wall_clock(
                                        resolved, model_fields
                                    )
                                    uses_context_clock = False
                if _parse_offset_timedelta(raw_sub_uoff) is None:
                    subj_uoff = raw_sub_uoff
                elif subj_eff_tz is not None and not _offset_valid_for_subject_span(
                    sub_prof, raw_sub_uoff, subj_eff_tz
                ):
                    if (
                        uses_context_clock
                        and target_wall is not None
                        and _wall_is_ambiguous(target_wall, tz_name)
                    ):
                        pass
                    elif target_wall is not None and _offset_valid_for_wall(
                        raw_sub_uoff, target_wall, tz_name
                    ):
                        raise ParameterError(
                            f"birth_utc_offset={raw_sub_uoff!r}与时区{subj_eff_tz!r}的实际偏移不一致。",
                            [
                                {
                                    "path": "analysis_utc_offset",
                                    "code": "utc_offset_mismatch",
                                }
                            ],
                            status_code=400,
                        )
                    else:
                        subj_uoff = raw_sub_uoff
                elif subj_eff_tz is not None and not same_named_zone:
                    foreign_subject_utc_offset = True
                elif same_named_zone:
                    ctx_drives_same_zone = uses_context_clock or (
                        defer_to_resolved
                        and all(
                            type(v) is int for v in partial_clock_overrides.values()
                        )
                    )
                    if not ctx_drives_same_zone or target_wall is None:
                        subj_uoff = raw_sub_uoff
                    elif _subject_birth_clock_matches(
                        sub_prof, target_wall, ignore_keys=()
                    ):
                        subj_uoff = raw_sub_uoff
                    else:
                        wall_ambiguous = _wall_is_ambiguous(target_wall, tz_name)
                        eff_inst = (
                            proj_inst
                            if proj_inst is not None
                            else context._resolved_instant
                        )
                        same_cm_off = (
                            _matching_context_utc_offset(
                                eff_inst,
                                target_wall,
                                tz_name,
                                allow_unambiguous=True,
                            )
                            if wall_ambiguous
                            else None
                        )
                        same_ignore: Collection[str] = (
                            ()
                            if same_cm_off is not None
                            else (edited_keys & {"minute", "second"})
                        )
                        keep_same_zone = _offset_valid_for_wall(
                            raw_sub_uoff, target_wall, tz_name
                        ) and (
                            not wall_ambiguous
                            or _subject_birth_clock_matches(
                                sub_prof, target_wall, ignore_keys=same_ignore
                            )
                        )
                        if keep_same_zone:
                            subj_uoff = raw_sub_uoff
                        else:
                            foreign_subject_utc_offset = True
                else:
                    wall_ambiguous = target_wall is not None and _wall_is_ambiguous(
                        target_wall, tz_name
                    )
                    eff_inst = (
                        proj_inst
                        if proj_inst is not None
                        else context._resolved_instant
                    )
                    cm_off = (
                        _matching_context_utc_offset(
                            eff_inst,
                            target_wall,
                            tz_name,
                            allow_unambiguous=True,
                        )
                        if target_wall is not None
                        and (uses_context_clock or defer_to_resolved)
                        else None
                    )
                    exact_birth_match = (
                        target_wall is not None
                        and _subject_birth_clock_matches(
                            sub_prof, target_wall, ignore_keys=()
                        )
                    )
                    sub_wall = _subject_birth_wall_clock(sub_prof)
                    sub_date = _subject_birth_date(sub_prof)
                    span_valid = _offset_valid_for_subject_span(
                        sub_prof, raw_sub_uoff, tz_name
                    )
                    opposing_valid_cm_fold = (
                        wall_ambiguous
                        and cm_off is not None
                        and target_wall is not None
                        and _offset_valid_for_wall(raw_sub_uoff, target_wall, tz_name)
                        and not _offsets_equal(raw_sub_uoff, cm_off)
                    )
                    edit_ignore: Collection[str] = (
                        edited_keys
                        if uses_context_clock
                        else partial_clock_overrides.keys()
                    ) & (
                        {"hour", "minute", "second"}
                        if (
                            not wall_ambiguous
                            and sub_date is not None
                            and not span_valid
                        )
                        else {"minute", "second"}
                    )
                    birth_matches_unedited = (
                        target_wall is not None
                        and _subject_birth_clock_matches(
                            sub_prof, target_wall, ignore_keys=edit_ignore
                        )
                    )
                    if (
                        (not uses_context_clock and not defer_to_resolved)
                        or (not span_valid and (not wall_ambiguous or cm_off is None))
                        or (
                            (exact_birth_match or birth_matches_unedited)
                            and not opposing_valid_cm_fold
                        )
                    ):
                        subj_uoff = raw_sub_uoff
                    else:
                        ignore_keys: Collection[str] = (
                            (
                                edited_keys
                                if uses_context_clock
                                else partial_clock_overrides.keys()
                            )
                            & {"minute", "second"}
                            if wall_ambiguous
                            and (uses_context_clock or defer_to_resolved)
                            else partial_clock_overrides.keys()
                        )
                        keep_offset_only_subj = (
                            target_wall is not None
                            and _offset_valid_for_wall(
                                raw_sub_uoff, target_wall, tz_name
                            )
                            and (
                                not wall_ambiguous
                                or (
                                    (
                                        sub_wall is None
                                        or _offset_valid_for_wall(
                                            raw_sub_uoff, sub_wall, tz_name
                                        )
                                    )
                                    and _subject_birth_clock_matches(
                                        sub_prof, target_wall, ignore_keys=ignore_keys
                                    )
                                )
                            )
                            and (cm_off is None or _offsets_equal(raw_sub_uoff, cm_off))
                        )
                        if keep_offset_only_subj:
                            subj_uoff = raw_sub_uoff
                        else:
                            foreign_subject_utc_offset = True
        if (
            foreign_subject_utc_offset
            and "analysis_utc_offset" in model_fields
            and (
                allowed_context_fields is None
                or "analysis_utc_offset" in allowed_context_fields
            )
        ):
            if (
                target_wall is not None
                and (unamb_off := _unambiguous_wall_utc_offset(target_wall, tz_name))
                is not None
            ):
                resolved["analysis_utc_offset"] = unamb_off
                foreign_resolved_unamb = True
            elif target_wall is not None:
                subject_valid_off = _confirmed_subject_wall_offset(
                    known_sub_prof,
                    raw_sub_uoff,
                    target_wall,
                    tz_name,
                    uses_context_clock=uses_context_clock,
                    ignore_keys=partial_clock_overrides.keys(),
                )
                proj_ctx_off, eff_clean_inst = _resolve_cleanup_context_offset(
                    context,
                    partial_clock_overrides,
                    target_wall,
                    tz_name,
                    strict_clock_keys=strict_clock_keys,
                    proj_inst=proj_inst,
                    subject_valid_off=subject_valid_off,
                )
                if proj_ctx_off is not None:
                    resolved["analysis_utc_offset"] = proj_ctx_off
                    foreign_clean_inst = eff_clean_inst
                elif (
                    context_derived_utc_offset
                    and ctx_eff_tz is not None
                    and tz_name is not None
                    and are_equivalent_timezones(tz_name, ctx_eff_tz)
                ):
                    resolved["analysis_utc_offset"] = deepcopy(
                        ctx_mapped["analysis_utc_offset"]
                    )
                elif defaults.get("analysis_utc_offset") is not None:
                    resolved["analysis_utc_offset"] = deepcopy(
                        defaults["analysis_utc_offset"]
                    )
                else:
                    resolved.pop("analysis_utc_offset", None)
            elif (
                context_derived_utc_offset
                and ctx_eff_tz is not None
                and tz_name is not None
                and are_equivalent_timezones(tz_name, ctx_eff_tz)
            ):
                resolved["analysis_utc_offset"] = deepcopy(
                    ctx_mapped["analysis_utc_offset"]
                )
            elif defaults.get("analysis_utc_offset") is not None:
                resolved["analysis_utc_offset"] = deepcopy(
                    defaults["analysis_utc_offset"]
                )
            else:
                resolved.pop("analysis_utc_offset", None)
        default_uoff = (
            resolved.get("analysis_utc_offset")
            if (
                not context_derived_utc_offset
                and "analysis_utc_offset" not in call_args
                and subj_uoff is None
                and defaults.get("analysis_utc_offset") is not None
                and resolved.get("analysis_utc_offset")
                == defaults.get("analysis_utc_offset")
            )
            else None
        )
        raw_uoff = (
            call_args.get("analysis_utc_offset")
            if "analysis_utc_offset" in call_args
            else (subj_uoff if subj_uoff is not None else default_uoff)
        )
        pass_uoff = (
            raw_uoff
            if (
                ctx_eff_tz is not None
                and tz_name is not None
                and _is_named_iana_zone(ctx_eff_tz)
                and are_equivalent_timezones(tz_name, ctx_eff_tz)
                and isinstance(raw_uoff, str)
            )
            else None
        )
        if defer_to_resolved:
            if (
                "analysis_utc_offset" in model_fields
                and "analysis_utc_offset" not in call_args
                and subj_uoff is None
                and (
                    allowed_context_fields is None
                    or "analysis_utc_offset" in allowed_context_fields
                )
            ):
                cur_uoff = _nonblank_str(resolved.get("analysis_utc_offset"))
                norm_wall = _extract_resolved_wall_clock(resolved, model_fields)
                keep_western_ctx_offset = nonstd_western and (
                    not different_tz_from_context
                    or (
                        cur_uoff is not None
                        and norm_wall is not None
                        and _offset_valid_for_wall(cur_uoff, norm_wall, tz_name)
                    )
                )
                cur_valid_for_wall = (
                    not nonstd_western
                    and cur_uoff is not None
                    and norm_wall is not None
                    and _offset_valid_for_wall(cur_uoff, norm_wall, tz_name)
                )
                defer_reconcile_inst = context._resolved_instant
                if foreign_clean_inst is not None:
                    defer_reconcile_inst = foreign_clean_inst
                elif (
                    not nonstd_western
                    and partial_clock_overrides
                    and norm_wall is not None
                ):
                    defer_sub_valid_off = _confirmed_subject_wall_offset(
                        known_sub_prof,
                        raw_sub_uoff,
                        norm_wall,
                        tz_name,
                        uses_context_clock=uses_context_clock,
                        ignore_keys=partial_clock_overrides.keys(),
                    )
                    _, ed_defer_inst = _resolve_cleanup_context_offset(
                        context,
                        partial_clock_overrides,
                        norm_wall,
                        tz_name,
                        strict_clock_keys=strict_clock_keys,
                        subject_valid_off=defer_sub_valid_off,
                    )
                    if ed_defer_inst is not None:
                        defer_reconcile_inst = ed_defer_inst
                _reconcile_context_utc_offset(
                    resolved,
                    resolved_instant=defer_reconcile_inst,
                    model_fields=model_fields,
                    tz_name=tz_name,
                    defaults=defaults,
                    clear_on_mismatch=context_derived_utc_offset
                    and not keep_western_ctx_offset
                    and not foreign_resolved_unamb
                    and not cur_valid_for_wall,
                    allow_unambiguous=ctx_has_explicit_offset
                    or foreign_subject_utc_offset,
                )
        else:
            effective_instant = (
                _resolve_context_clock_instant(
                    context,
                    clock_overrides=partial_clock_overrides,
                    utc_offset_override=None if nonstd_western else pass_uoff,
                    strict_clock_keys=strict_clock_keys,
                    coerce_numeric_overrides=coerce_num,
                )
                if partial_clock_overrides
                else context._resolved_instant
            )
            if tz_name is not None and effective_instant is not None:
                try:
                    tz_obj_eff: tzinfo | None = parse_timezone_name(tz_name)
                except ValueError:
                    tz_obj_eff = None
                local_dt = (
                    _safe_astimezone(effective_instant, tz_obj_eff)
                    if tz_obj_eff is not None
                    else None
                )
                if tz_obj_eff is not None and local_dt is None:
                    raise _param_error(
                        "分析时刻换算到目标时区后超出支持年份范围",
                        "analysis_datetime",
                        "datetime_out_of_range",
                    )
                if local_dt is not None:
                    is_ambiguous = (
                        local_dt.utcoffset()
                        != local_dt.replace(fold=1 - local_dt.fold).utcoffset()
                    )
                    lossy_sec = (
                        local_dt.second != 0 and "analysis_second" not in model_fields
                    )
                    lossy_fold = (
                        is_ambiguous and "analysis_utc_offset" not in model_fields
                    )
                    if (
                        not has_clock_ovr
                        and (lossy_sec or lossy_fold)
                        and "analysis_hour" in model_fields
                        and not model_fields["analysis_year"].is_required()
                    ):
                        for ck in _CLK_PARTS:
                            resolved.pop(f"analysis_{ck}", None)
                        call_as_of = _context_aware_datetime_string(context)
                    else:
                        for ck in _CLK_PARTS:
                            fn = f"analysis_{ck}"
                            if fn in model_fields and (
                                allowed_context_fields is None
                                or fn in allowed_context_fields
                            ):
                                resolved[fn] = getattr(local_dt, ck)
                        if out_meta is not None:
                            out_meta["context_applied_analysis_clock"] = True
                        if (
                            (
                                is_ambiguous
                                or foreign_subject_utc_offset
                                or (
                                    ctx_has_explicit_offset
                                    and "hour" in partial_clock_overrides
                                    and local_dt.utcoffset()
                                    == effective_instant.utcoffset()
                                )
                            )
                            and "analysis_utc_offset" in model_fields
                            and "analysis_utc_offset" not in call_args
                            and subj_uoff is None
                            and (
                                allowed_context_fields is None
                                or "analysis_utc_offset" in allowed_context_fields
                            )
                            and (uo := local_dt.utcoffset()) is not None
                            and uo.microseconds == 0
                        ):
                            resolved["analysis_utc_offset"] = format_utc_offset(uo)

    return resolved, call_as_of


def _resolve_effective_subject_fields(
    policy: BatchInputPolicy,
    model_fields: Mapping[str, FieldInfo],
    call_args: Mapping[str, object],
    defaults: Mapping[str, object] | None = None,
) -> dict[str, FieldInfo]:
    subject_fields = dict(model_fields)
    for field_filter in policy.conditional_subject_fields:
        fallback = (
            defaults.get(field_filter.arg_name, field_filter.default_value)
            if defaults is not None
            else field_filter.default_value
        )
        actual_val = call_args.get(field_filter.arg_name, fallback)
        if actual_val != field_filter.when_not_equals:
            subject_fields = {
                k: v
                for k, v in subject_fields.items()
                if k in field_filter.allowed_fields
            }
    return subject_fields


def resolve_call_arguments(
    spec: ToolSpec,
    call: BatchCallLike,
    *,
    subjects: Mapping[str, SubjectProfile],
    defaults: Mapping[str, object],
    context: AnalysisContext | None = None,
) -> dict[str, object]:
    """Resolve tool arguments with precedence defaults < context < subject(s) < call.arguments."""
    resolved, _ = resolve_call_with_clock(
        spec, call, subjects=subjects, defaults=defaults, context=context
    )
    return resolved
