"""Subject, analysis-context, and location mapping helpers for batch execution."""

from __future__ import annotations

import calendar
from collections.abc import Collection, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Annotated, get_args, get_origin
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Strict
from pydantic.fields import FieldInfo
from pydantic_core import PydanticCustomError

from fatebridge.application.location_clock import (
    _CLK_PARTS,
    _coerce_int_if_allowed,
    _context_aware_datetime_string,
    _date_string,
    _is_fixed_offset_zone,
    _is_named_iana_zone,
    _model_effective_tz,
    _nonblank_str,
    _param_error,
    _resolve_context_clock_instant,
    _resolve_location_mapping,
    _strip_overridden_location_fields,
    _try_parse_zone,
    _try_resolve_context_instant,
    _validate_clock_overrides,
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
    timezone_transition_candidates,
    zone_defined_utc_offsets,
)
from fatebridge.utils.typing_utils import non_none_branches, unwrap_optional

__all__ = ["resolve_call_arguments", "resolve_call_with_clock"]

_GREGORIAN_ORDINAL_TO_JDN = 1721425
_YMD = ("year", "month", "day")
_HMS = ("hour", "minute", "second")
_CLOCK_SUB_KEYS = ("year", "month", "day", "date", "hour", "minute", "second", "time")
_DATE_MIN_UTC = datetime(1, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
_DATE_MAX_UTC = datetime(9999, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
_UOFF = "analysis_utc_offset"


@dataclass(slots=True)
class _CallMapCtx:
    spec: ToolSpec
    call: BatchCallLike
    subjects: Mapping[str, SubjectProfile]
    defaults: Mapping[str, object]
    context: AnalysisContext | None
    call_args: Mapping[str, object]
    resolved: dict[str, object]
    out_meta: dict[str, bool] | None
    allowed_ctx: set[str] | None = None
    ctx_mapped: dict[str, object] = field(default_factory=dict)
    ctx_derived_uoff: bool = False
    eff_fields: Mapping[str, FieldInfo] = field(default_factory=dict)
    bound_subjects: list[tuple[str, SubjectProfile]] = field(default_factory=list)
    is_date_clock: bool = False

    @property
    def mf(self) -> Mapping[str, FieldInfo]:
        return self.spec.request_model.model_fields

    @property
    def pol(self) -> BatchInputPolicy:
        return self.spec.batch_policy

    def allows(self, name: str) -> bool:
        return self.allowed_ctx is None or name in self.allowed_ctx

    def uoff_allowed(self) -> bool:
        return _UOFF in self.mf and self.allows(_UOFF)

    def reset_uoff(self) -> None:
        if (dv := self.defaults.get(_UOFF)) is not None:
            self.resolved[_UOFF] = deepcopy(dv)
        else:
            self.resolved.pop(_UOFF, None)

    def fallback_uoff(self, ctx_tz: str | None, tz_name: str | None) -> None:
        if self.ctx_derived_uoff and _same_zone(tz_name, ctx_tz):
            self.resolved[_UOFF] = deepcopy(self.ctx_mapped[_UOFF])
        else:
            self.reset_uoff()


def _same_zone(a: str | None, b: str | None) -> bool:
    return a is not None and b is not None and are_equivalent_timezones(a, b)


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except (ValueError, OverflowError):
        return None


def _safe_dt(y: int, m: int, d: int, h: int, mi: int, s: int) -> datetime | None:
    try:
        return datetime(y, m, d, h, mi, s)
    except (ValueError, OverflowError):
        return None


def _field_is_strict_int(fi: FieldInfo) -> bool:
    if any(isinstance(m, Strict) and m.strict is not False for m in fi.metadata):
        return True
    stack = [fi.annotation]
    while stack:
        ann = stack.pop()
        if get_origin(ann) is Annotated:
            args = get_args(ann)
            if any(isinstance(m, Strict) and m.strict is not False for m in args[1:]):
                return True
            if args:
                stack.append(args[0])
        elif args := get_args(ann):
            stack.extend(args)
    return False


def _normalize_civil_wall_clock(
    y: int, m: int, d: int, h: int, mi: int, s: int, cal: str, origin: str
) -> datetime | None:
    if cal not in {"proleptic_gregorian", "julian"} or origin not in {
        "midnight",
        "noon",
    }:
        return None
    if not (0 <= h <= 23 and 0 <= mi <= 59 and 0 <= s <= 59):
        return None
    if cal == "proleptic_gregorian":
        dt0 = _safe_date(y, m, d)
        if dt0 is None:
            return None
        jdn = dt0.toordinal() + _GREGORIAN_ORDINAL_TO_JDN
    else:
        if not (1 <= y <= 9999 and 1 <= m <= 12):
            return None
        max_d = 29 if m == 2 and y % 4 == 0 else calendar.monthrange(2023, m)[1]
        if not 1 <= d <= max_d:
            return None
        a = (14 - m) // 12
        yy, mm = y + 4800 - a, m + 12 * a - 3
        jdn = d + (153 * mm + 2) // 5 + 365 * yy + yy // 4 - 32083
    noon = origin == "noon"
    ord_ = jdn - _GREGORIAN_ORDINAL_TO_JDN + int(noon and h >= 12)
    if not 1 <= ord_ <= date.max.toordinal():
        return None
    fd = date.fromordinal(ord_)
    return datetime(fd.year, fd.month, fd.day, (h + 12) % 24 if noon else h, mi, s)


def _subject_birth_clock_matches(
    prof: SubjectProfile, target: datetime, *, ignore_keys: Collection[str] = ()
) -> bool:
    return all(
        getattr(prof, f"birth_{k}") == getattr(target, k)
        for k in _CLK_PARTS
        if k not in ignore_keys and getattr(prof, f"birth_{k}") is not None
    )


def _subject_birth_wall_clock(prof: SubjectProfile) -> datetime | None:
    v = [getattr(prof, f"birth_{k}") for k in _CLK_PARTS]
    return (
        None
        if any(x is None for x in v)
        else _safe_dt(v[0], v[1], v[2], v[3], v[4], v[5])
    )


def _subject_birth_date(prof: SubjectProfile) -> date | None:
    if (bd := _nonblank_str(prof.birth_date)) is not None:
        try:
            return date.fromisoformat(bd)
        except ValueError:
            return None
    y, m, d = prof.birth_year, prof.birth_month, prof.birth_day
    return (
        _safe_date(y, m, d)
        if type(y) is int and type(m) is int and type(d) is int
        else None
    )


def _parse_offset_timedelta(text: str) -> timedelta | None:
    s = text.strip()
    if not s:
        return None
    try:
        return parse_explicit_utc_offset(s, _UOFF)
    except ParameterError:
        return None


def _offsets_equal(a: str, b: str) -> bool:
    return a == b or (
        (t := _parse_offset_timedelta(a)) is not None
        and t == _parse_offset_timedelta(b)
    )


def _has_nonstandard_western_clock(res: Mapping[str, object]) -> bool:
    return res.get("analysis_calendar") not in (None, "proleptic_gregorian") or res.get(
        "analysis_hour_origin"
    ) not in (None, "midnight")


def _wall_offsets(
    wall: datetime, tz_name: str | None
) -> tuple[timedelta | None, timedelta | None]:
    if (z := _try_parse_zone(tz_name)) is None:
        return None, None
    return (
        wall.replace(tzinfo=z, fold=0).utcoffset(),
        wall.replace(tzinfo=z, fold=1).utcoffset(),
    )


def _wall_is_ambiguous(wall: datetime, tz_name: str | None) -> bool:
    u0, u1 = _wall_offsets(wall, tz_name)
    return u0 is not None and u1 is not None and u1 < u0


def _unambiguous_wall_utc_offset(wall: datetime, tz_name: str | None) -> str | None:
    u0, u1 = _wall_offsets(wall, tz_name)
    return (
        format_utc_offset(u0)
        if u0 is not None and u0 == u1 and u0.microseconds == 0
        else None
    )


def _offset_valid_for_wall(off_text: str, wall: datetime, tz_name: str | None) -> bool:
    if tz_name is None:
        return True
    off_td = _parse_offset_timedelta(off_text)
    if off_td is None or (z := _try_parse_zone(tz_name)) is None:
        return False
    try:
        return any(i.utcoffset() == off_td for i in local_clock_instants(wall, z))
    except (ParameterError, PydanticCustomError, ValueError, OverflowError):
        return False


def _offset_valid_for_date(off_text: str, d: date, tz_name: str | None) -> bool:
    return tz_name is None or any(
        _offset_valid_for_wall(
            off_text, datetime(d.year, d.month, d.day, h, m, s), tz_name
        )
        for h, m, s in ((0, 0, 0), (12, 0, 0), (23, 59, 59))
    )


def _date_range_utc(
    sd: date, ed: date, *, end_us: int = 0
) -> tuple[datetime, datetime]:
    lo = sd - timedelta(days=1) if sd > date.min else sd
    hi = ed + timedelta(days=1) if ed < date.max else ed
    return (
        datetime(lo.year, lo.month, lo.day, 0, 0, 0, tzinfo=timezone.utc),
        datetime(hi.year, hi.month, hi.day, 23, 59, 59, end_us, tzinfo=timezone.utc),
    )


def _offset_valid_for_date_range(
    off_text: str, sd: date, ed: date, tz_name: str
) -> bool:
    off_td = _parse_offset_timedelta(off_text)
    if off_td is None or (z := _try_parse_zone(tz_name)) is None:
        return False
    mid = date.fromordinal((sd.toordinal() + ed.toordinal()) // 2)
    if any(_offset_valid_for_date(off_text, d, tz_name) for d in (sd, mid, ed)):
        return True
    try:
        cands = timezone_transition_candidates(
            z, *_date_range_utc(sd, ed, end_us=999999)
        )
    except (ValueError, OverflowError):
        cands = None
    for tr in cands or ():
        for dt_s in (-1, 1):
            try:
                p = (tr + timedelta(seconds=dt_s)).astimezone(z)
            except (ValueError, OverflowError):
                continue
            if (
                sd <= p.date() <= ed
                and not is_unspecified_local_time(p)
                and p.utcoffset() == off_td
            ):
                return True
    return False


def _tod_ok(
    t_lo: tuple[int, int, int],
    t_hi: tuple[int, int, int],
    bh: int | None,
    bmi: int | None,
    bs: int | None,
    win: tuple[tuple[int, int, int], tuple[int, int, int]] | None,
) -> bool:
    lo = t_lo[0] * 3600 + t_lo[1] * 60 + t_lo[2]
    hi = t_hi[0] * 3600 + t_hi[1] * 60 + t_hi[2]
    if hi < lo:
        return False
    if win is not None:
        st = win[0][0] * 3600 + win[0][1] * 60 + win[0][2]
        en = win[1][0] * 3600 + win[1][1] * 60 + win[1][2]
        return (lo <= en and hi >= st) if st <= en else (hi >= st or lo <= en)
    if bh is not None and bmi is not None:
        s0 = bh * 3600 + bmi * 60
        return lo <= s0 + bs <= hi if bs is not None else (s0 <= hi and s0 + 59 >= lo)
    if bh is not None:
        if bs is not None:
            return any(lo <= bh * 3600 + m * 60 + bs <= hi for m in range(60))
        return bh * 3600 <= hi and bh * 3600 + 3599 >= lo
    if bmi is not None:
        hs = range(t_lo[0], t_hi[0] + 1)
        if bs is not None:
            return any(lo <= h * 3600 + bmi * 60 + bs <= hi for h in hs)
        return any(
            h * 3600 + bmi * 60 <= hi and h * 3600 + bmi * 60 + 59 >= lo for h in hs
        )
    if bs is not None:
        if hi - lo >= 60:
            return True
        return (
            lo % 60 <= bs <= hi % 60
            if lo // 60 == hi // 60
            else (bs >= lo % 60 or bs <= hi % 60)
        )
    return True


def _instant_diff_s(a: datetime, b: datetime) -> float:
    oa, ob = a.utcoffset() or timedelta(0), b.utcoffset() or timedelta(0)
    wd = (a.toordinal() - b.toordinal()) * 86400 + (
        (a.hour - b.hour) * 3600
        + (a.minute - b.minute) * 60
        + (a.second - b.second)
        + (a.microsecond - b.microsecond) / 1_000_000
    )
    return wd - (oa - ob).total_seconds()


def _safe_astz(inst: datetime, tz: tzinfo) -> datetime | None:
    try:
        return inst.astimezone(tz)
    except OverflowError:
        pass
    src_off = inst.utcoffset()
    if src_off is None:
        return None
    bw = inst.replace(tzinfo=None)
    seeds: list[timedelta] = []
    for f in (0, 1):
        c = bw.replace(tzinfo=tz, fold=f)
        if (co := c.utcoffset()) is not None:
            if _instant_diff_s(inst, c) == 0:
                return c
            if co not in seeds:
                seeds.append(co)
    if src_off not in seeds:
        seeds.append(src_off)
    for est in seeds:
        for _ in range(3):
            try:
                pw = bw + (est - src_off)
            except OverflowError:
                break
            moved = False
            for f in (0, 1):
                c = pw.replace(tzinfo=tz, fold=f)
                if (co := c.utcoffset()) is not None:
                    if _instant_diff_s(inst, c) == 0:
                        return c
                    if co != est:
                        est, moved = co, True
            if not moved:
                break
    return None


def _project_or_raise(inst: datetime, tz: tzinfo) -> datetime:
    if (dt := _safe_astz(inst, tz)) is None:
        raise _param_error(
            "分析时刻换算到目标时区后超出支持年份范围",
            "analysis_datetime",
            "datetime_out_of_range",
        )
    return dt


def _resolved_tz(
    res: Mapping[str, object], *, birth_fallback: bool = False
) -> str | None:
    if birth_fallback:
        return _nonblank_str(res.get("birth_timezone")) or (
            resolve_birth_place_context(p).timezone
            if (p := _nonblank_str(res.get("birth_place")))
            else None
        )
    return _nonblank_str(res.get("analysis_timezone")) or (
        resolve_place_location(p, place_field="analysis_place").timezone
        if (p := _nonblank_str(res.get("analysis_place")))
        else None
    )


def _raise_uoff_mismatch(raw_off: str, subj_tz: str) -> None:
    raise ParameterError(
        f"birth_utc_offset={raw_off!r}与时区{subj_tz!r}的实际偏移不一致。",
        [{"path": _UOFF, "code": "utc_offset_mismatch"}],
        status_code=400,
    )


def _parse_win(
    raw: Sequence[str] | None,
) -> tuple[tuple[int, int, int], tuple[int, int, int]] | None:
    if raw is None or len(raw) != 2:
        return None
    try:
        sh, sm, ss = parse_strict_time_text(raw[0])
        eh, em, es = parse_strict_time_text(raw[1])
    except ValueError:
        return None
    return (sh, sm, ss or 0), (
        eh,
        em,
        es if es is not None else (59 if raw[0].strip() != raw[1].strip() else 0),
    )


def _span_matches(
    llo: datetime,
    lhi: datetime,
    sd: date,
    ed: date,
    clk: tuple[
        int | None,
        int | None,
        int | None,
        tuple[tuple[int, int, int], tuple[int, int, int]] | None,
    ],
) -> bool:
    clo = max(llo, datetime(sd.year, sd.month, sd.day))
    chi = min(lhi, datetime(ed.year, ed.month, ed.day, 23, 59, 59))
    if clo > chi:
        return False
    lt = (clo.hour, clo.minute, clo.second)
    ht = (chi.hour, chi.minute, chi.second)
    if clo.date() == chi.date():
        return _tod_ok(lt, ht, *clk)
    return (
        _tod_ok(lt, (23, 59, 59), *clk)
        or (
            (chi.date() - clo.date()).days >= 2
            and _tod_ok((0, 0, 0), (23, 59, 59), *clk)
        )
        or _tod_ok((0, 0, 0), ht, *clk)
    )


def _iter_offset_segs(
    z: tzinfo, off_td: timedelta, lo_utc: datetime, hi_utc: datetime
) -> list[tuple[datetime, datetime]] | None:
    try:
        cands = timezone_transition_candidates(z, lo_utc, hi_utc)
    except (ValueError, OverflowError):
        return None
    if cands is None:
        return None
    out: list[tuple[datetime, datetime]] = []
    pts = [lo_utc, *cands]
    for i, ss in enumerate(pts):
        se = pts[i + 1] - timedelta(microseconds=1) if i + 1 < len(pts) else hi_utc
        if ss > se:
            continue
        probe: datetime | None = None
        for dt_c in (ss, se, ss + (se - ss) // 2):
            try:
                probe = dt_c.astimezone(z)
                break
            except (ValueError, OverflowError):
                continue
        if (
            probe is None
            or is_unspecified_local_time(probe)
            or probe.utcoffset() != off_td
        ):
            continue
        llo = _clip_seg_bound(ss, z, off_td, is_lo=True)
        lhi = _clip_seg_bound(se, z, off_td, is_lo=False)
        if llo is None or lhi is None:
            continue
        if i == 0 and lo_utc == _DATE_MIN_UTC:
            ml = datetime(1, 1, 1, 0, 0, 0, tzinfo=z)
            if not is_unspecified_local_time(ml) and ml.utcoffset() == off_td:
                llo = datetime(1, 1, 1, 0, 0, 0)
        if i == len(pts) - 1 and hi_utc == _DATE_MAX_UTC:
            xl = datetime(9999, 12, 31, 23, 59, 59, tzinfo=z)
            if not is_unspecified_local_time(xl) and xl.utcoffset() == off_td:
                lhi = datetime(9999, 12, 31, 23, 59, 59)
        if llo <= lhi:
            out.append((llo, lhi))
    return out


def _clip_seg_bound(
    dt_u: datetime, z: tzinfo, off_td: timedelta, *, is_lo: bool
) -> datetime | None:
    try:
        return dt_u.astimezone(z).replace(microsecond=0, tzinfo=None)
    except OverflowError:
        if is_lo:
            return datetime(1, 1, 1, 0, 0, 0) if off_td < timedelta(0) else None
        return datetime(9999, 12, 31, 23, 59, 59) if off_td > timedelta(0) else None
    except ValueError:
        return None


def _valid_on_date_fallback(
    off_text: str,
    d: date,
    tz_name: str,
    clk: tuple[
        int | None,
        int | None,
        int | None,
        tuple[tuple[int, int, int], tuple[int, int, int]] | None,
    ],
) -> bool:
    bh, bmi, bs, win = clk

    def _ok(h: int, m: int, s: int) -> bool:
        w = _safe_dt(d.year, d.month, d.day, h, m, s)
        return w is not None and _offset_valid_for_wall(off_text, w, tz_name)

    if bh is not None and bmi is not None:
        return (
            _ok(bh, bmi, bs)
            if bs is not None
            else any(_ok(bh, bmi, s) for s in (0, 59))
        )
    if bh is not None:
        return (
            any(_ok(bh, m, bs) for m in range(60))
            if bs is not None
            else any(_ok(bh, m, s) for m, s in ((0, 0), (59, 59)))
        )
    if bmi is not None:
        secs = (bs,) if bs is not None else (0, 59)
        return any(_ok(h, bmi, s) for h in range(24) for s in secs)
    if win is not None:
        (sh, sm, ss), (eh, em, es) = win
        hrs = (
            range(sh + 1, eh)
            if (sh, sm, ss) <= (eh, em, es)
            else (*range(sh + 1, 24), *range(0, eh))
        )
        return any(
            _ok(h, m, s)
            for h, m, s in ((sh, sm, ss), (eh, em, es), *((h, 0, 0) for h in hrs))
        )
    return _offset_valid_for_date(off_text, d, tz_name)


def _valid_open_year_segs(
    segs: list[tuple[datetime, datetime]],
    bm: int | None,
    bd: int | None,
    clk: tuple[
        int | None,
        int | None,
        int | None,
        tuple[tuple[int, int, int], tuple[int, int, int]] | None,
    ],
) -> bool:
    full = _tod_ok((0, 0, 0), (23, 59, 59), *clk)
    for llo, lhi in segs:
        if bm is not None and bd is not None:
            if (lhi.year - llo.year >= 9 and full) or any(
                bd <= calendar.monthrange(y, bm)[1]
                and _span_matches(llo, lhi, date(y, bm, bd), date(y, bm, bd), clk)
                for y in range(llo.year, lhi.year + 1)
            ):
                return True
        elif bm is not None:
            if (lhi.year - llo.year >= 2 and full) or any(
                _span_matches(
                    llo,
                    lhi,
                    date(y, bm, 1),
                    date(y, bm, calendar.monthrange(y, bm)[1]),
                    clk,
                )
                for y in range(llo.year, lhi.year + 1)
            ):
                return True
        elif bd is not None:
            if (lhi.date() - llo.date()).days >= 32 and full:
                return True
            cy, cm = llo.year, llo.month
            while (cy, cm) <= (lhi.year, lhi.month):
                if bd <= calendar.monthrange(cy, cm)[1] and _span_matches(
                    llo, lhi, date(cy, cm, bd), date(cy, cm, bd), clk
                ):
                    return True
                cy, cm = (cy + 1, 1) if cm == 12 else (cy, cm + 1)
        elif _span_matches(llo, lhi, llo.date(), lhi.date(), clk):
            return True
    return False


def _offset_valid_for_subject_span(
    prof: SubjectProfile, off_text: str, tz_name: str | None
) -> bool:
    off_td = _parse_offset_timedelta(off_text)
    if off_td is None:
        return False
    sd = _subject_birth_date(prof)
    by = (
        sd.year
        if sd
        else (
            prof.birth_year
            if type(prof.birth_year) is int and 1 <= prof.birth_year <= 9999
            else None
        )
    )
    bm = (
        sd.month
        if sd
        else (
            prof.birth_month
            if type(prof.birth_month) is int and 1 <= prof.birth_month <= 12
            else None
        )
    )
    bd = (
        sd.day
        if sd
        else (
            prof.birth_day
            if type(prof.birth_day) is int and 1 <= prof.birth_day <= 31
            else None
        )
    )
    if (
        bm is not None
        and bd is not None
        and bd > calendar.monthrange(by or 2024, bm)[1]
    ):
        return False
    if tz_name is None:
        return True
    if (
        off_td not in zone_defined_utc_offsets(tz_name)
        or (z := _try_parse_zone(tz_name)) is None
    ):
        return False
    if isinstance(z, timezone):
        return z.utcoffset(None) == off_td
    bh = prof.birth_hour if type(prof.birth_hour) is int else None
    bmi = prof.birth_minute if type(prof.birth_minute) is int else None
    bs = (
        59
        if prof.birth_second == 60
        else (prof.birth_second if type(prof.birth_second) is int else None)
    )
    clk = (bh, bmi, bs, _parse_win(prof.birth_time_window))
    if sd is not None:
        if None not in (bh, bmi, bs):
            assert bh is not None and bmi is not None and bs is not None
            w = _safe_dt(sd.year, sd.month, sd.day, bh, bmi, bs)
            return w is not None and _offset_valid_for_wall(off_text, w, tz_name)
        return _span_range_ok(z, off_td, off_text, tz_name, sd, sd, clk)
    if by is not None:
        if bm is not None:
            return _span_range_ok(
                z,
                off_td,
                off_text,
                tz_name,
                date(by, bm, 1),
                date(by, bm, calendar.monthrange(by, bm)[1]),
                clk,
            )
        segs = _iter_offset_segs(
            z, off_td, *_date_range_utc(date(by, 1, 1), date(by, 12, 31))
        )
        if bd is not None:
            dates = [
                date(by, m, bd)
                for m in range(1, 13)
                if bd <= calendar.monthrange(by, m)[1]
            ]
            if not dates:
                return False
            return (
                any(_valid_on_date_fallback(off_text, d, tz_name, clk) for d in dates)
                if segs is None
                else any(
                    _span_matches(lo, hi, d, d, clk) for lo, hi in segs for d in dates
                )
            )
        return (
            _offset_valid_for_date_range(
                off_text, date(by, 1, 1), date(by, 12, 31), tz_name
            )
            if segs is None
            else any(
                _span_matches(lo, hi, date(by, 1, 1), date(by, 12, 31), clk)
                for lo, hi in segs
            )
        )
    segs = _iter_offset_segs(
        z,
        off_td,
        datetime(1800, 1, 1, tzinfo=timezone.utc),
        datetime(2100, 12, 31, 23, 59, 59, tzinfo=timezone.utc),
    )
    return True if segs is None else _valid_open_year_segs(segs, bm, bd, clk)


def _span_range_ok(
    z: tzinfo,
    off_td: timedelta,
    off_text: str,
    tz_name: str,
    sd: date,
    ed: date,
    clk: tuple[
        int | None,
        int | None,
        int | None,
        tuple[tuple[int, int, int], tuple[int, int, int]] | None,
    ],
) -> bool:
    segs = _iter_offset_segs(z, off_td, *_date_range_utc(sd, ed))
    if segs is None:
        mid = date.fromordinal((sd.toordinal() + ed.toordinal()) // 2)
        return any(
            _valid_on_date_fallback(off_text, d, tz_name, clk) for d in (sd, mid, ed)
        )
    return any(_span_matches(lo, hi, sd, ed, clk) for lo, hi in segs)


def _projected_same_hour_offset(
    inst: datetime, wall: datetime, tz_name: str | None
) -> str | None:
    if (z := _try_parse_zone(tz_name)) is None:
        return None
    cl = _safe_astz(inst, z)
    if cl is None or is_unspecified_local_time(cl):
        return None
    if (cl.year, cl.month, cl.day, cl.hour) != (
        wall.year,
        wall.month,
        wall.day,
        wall.hour,
    ):
        cw = cl.replace(tzinfo=None)
        try:
            ic, it = local_clock_instants(cw, z), local_clock_instants(wall, z)
        except (ParameterError, PydanticCustomError, ValueError, OverflowError):
            return None
        if len(ic) != 2 or len(it) != 2:
            return None
        co = {i.utcoffset() for i in ic}
        if None in co or co != {i.utcoffset() for i in it}:
            return None
        o0, o1 = ic[0].utcoffset(), ic[1].utcoffset()
        assert o0 is not None and o1 is not None
        if abs((wall - cw).total_seconds()) >= abs((o0 - o1).total_seconds()):
            return None
    off = cl.utcoffset()
    if off is None or off.microseconds != 0:
        return None
    txt = format_utc_offset(off)
    return txt if _offset_valid_for_wall(txt, wall, tz_name) else None


def _resolve_edited_context_instant(
    ctx: AnalysisContext,
    ovr: Mapping[str, object],
    tz_name: str | None,
    ctx_tz: str | None,
    *,
    strict_keys: Collection[str] = (),
    coerce_num: bool = True,
    allow_amb_hour: bool = False,
) -> datetime | None:
    if ctx._resolved_instant is None or not ovr:
        return None
    ed = _try_resolve_context_instant(
        ctx,
        clock_overrides=ovr,
        strict_clock_keys=strict_keys,
        coerce_numeric_overrides=coerce_num,
    )
    if ed is None or tz_name is None:
        return ed
    if (tz := _try_parse_zone(tz_name)) is None:
        return None
    cl, el = _safe_astz(ctx._resolved_instant, tz), _safe_astz(ed, tz)
    if cl is None or el is None:
        return None
    ew = el.replace(tzinfo=None)
    if el.utcoffset() == ed.utcoffset() and (
        allow_amb_hour
        or not _wall_is_ambiguous(ew, ctx_tz)
        or not _wall_is_ambiguous(ew, tz_name)
        or el.hour == cl.hour
    ):
        return ed
    return None


def _confirmed_subject_wall_offset(
    prof: SubjectProfile | None,
    raw_off: str | None,
    wall: datetime,
    tz_name: str | None,
    *,
    uses_ctx_clk: bool,
    ignore_keys: Collection[str],
) -> str | None:
    if (
        uses_ctx_clk
        or prof is None
        or raw_off is None
        or not _offset_valid_for_wall(raw_off, wall, tz_name)
        or not _subject_birth_clock_matches(prof, wall, ignore_keys=ignore_keys)
    ):
        return None
    return raw_off


def _resolve_cleanup_offset(
    ctx: AnalysisContext,
    ovr: Mapping[str, object],
    wall: datetime,
    tz_name: str | None,
    *,
    strict_keys: Collection[str] = (),
    proj_inst: datetime | None = None,
    sub_valid_off: str | None = None,
) -> tuple[str | None, datetime | None]:
    ci = ctx._resolved_instant
    if ci is None:
        return None, None
    if proj_inst is not None and (
        off := _matching_ctx_offset(proj_inst, wall, tz_name, allow_unamb=True)
        or _projected_same_hour_offset(proj_inst, wall, tz_name)
    ):
        return off, proj_inst
    ed = (
        _try_resolve_context_instant(
            ctx,
            clock_overrides=ovr,
            strict_clock_keys=strict_keys,
            coerce_numeric_overrides=True,
        )
        if ovr
        else None
    )
    ed_diff = ed is not None and _instant_diff_s(ed, ci) != 0
    if (
        ed is not None
        and (off := _matching_ctx_offset(ed, wall, tz_name, allow_unamb=True))
        and (sub_valid_off is None or (ed_diff and _offsets_equal(off, sub_valid_off)))
    ):
        return off, ed
    if off := _matching_ctx_offset(ci, wall, tz_name, allow_unamb=True):
        return off, ci
    if sub_valid_off is not None:
        td = _parse_offset_timedelta(sub_valid_off)
        return sub_valid_off, (
            wall.replace(tzinfo=timezone(td)) if td is not None else None
        )
    if ed_diff and ed is not None and (tz := _try_parse_zone(tz_name)) is not None:
        near: list[tuple[str, datetime]] = []
        seen: set[timedelta] = set()
        for f in (0, 1):
            c = wall.replace(tzinfo=tz, fold=f)
            co = c.utcoffset()
            if (
                co is None
                or co.microseconds != 0
                or co in seen
                or c.astimezone(tz).replace(tzinfo=None) != wall
            ):
                continue
            seen.add(co)
            if abs(_instant_diff_s(ed, c)) <= 1:
                near.append((format_utc_offset(co), wall.replace(tzinfo=timezone(co))))
        if len(near) == 1:
            return near[0]
    for cand in ((ed,) if ed_diff and ed is not None else ()) + (ci,):
        if off := _projected_same_hour_offset(cand, wall, tz_name):
            return off, cand
    return None, None


def _extract_resolved_wall(
    res: Mapping[str, object], mf: Mapping[str, FieldInfo]
) -> datetime | None:
    cal = (
        "proleptic_gregorian"
        if res.get("analysis_calendar") is None
        else res.get("analysis_calendar")
    )
    orig = (
        "midnight"
        if res.get("analysis_hour_origin") is None
        else res.get("analysis_hour_origin")
    )
    if not isinstance(cal, str) or not isinstance(orig, str):
        return None
    if any(res.get(f"analysis_{k}") is None for k in ("year", "month", "day", "hour")):
        return None
    ints: list[int] = []
    for k in _CLK_PARTS:
        raw = 0 if res.get(f"analysis_{k}") is None else res.get(f"analysis_{k}")
        fi = mf.get(f"analysis_{k}")
        v = _coerce_int_if_allowed(
            raw, strict=fi is not None and _field_is_strict_int(fi)
        )
        if v is None:
            return None
        ints.append(v)
    return _normalize_civil_wall_clock(
        ints[0], ints[1], ints[2], ints[3], ints[4], ints[5], cal, orig
    )


def _matching_ctx_offset(
    inst: datetime, wall: datetime, tz_name: str | None, *, allow_unamb: bool = False
) -> str | None:
    if (z := _try_parse_zone(tz_name)) is None:
        return None
    cl = _safe_astz(inst, z)
    if cl is None or (co := cl.utcoffset()) is None:
        return None
    if tuple(getattr(cl, k) for k in _CLK_PARTS) != tuple(
        getattr(wall, k) for k in _CLK_PARTS
    ):
        return None
    dt0 = wall.replace(tzinfo=z, fold=0)
    u0, u1 = dt0.utcoffset(), wall.replace(tzinfo=z, fold=1).utcoffset()
    if u0 is None or u1 is None:
        return None
    if isinstance(z, (ZoneInfo, timezone)):
        if u1 > u0 or (not allow_unamb and u1 == u0):
            return None
    else:
        if not allow_unamb and u0 == u1:
            return None
        try:
            if dt0.astimezone(timezone.utc).astimezone(z).replace(tzinfo=None) != wall:
                return None
        except OverflowError:
            return None
    return format_utc_offset(co) if co in (u0, u1) and co.microseconds == 0 else None


def _reconcile_ctx_offset(
    st: _CallMapCtx,
    inst: datetime,
    tz_name: str | None,
    *,
    clear_on_mismatch: bool,
    allow_unamb: bool = False,
) -> None:
    rw = _extract_resolved_wall(st.resolved, st.mf)
    matched = (
        _matching_ctx_offset(inst, rw, tz_name, allow_unamb=allow_unamb)
        if rw is not None
        else None
    )
    if matched is not None:
        st.resolved[_UOFF] = matched
    elif clear_on_mismatch:
        st.reset_uoff()


def _all_birth_prefixes(pol: BatchInputPolicy) -> tuple[str, ...]:
    opt = (pol.optional_pair_prefix,) if pol.optional_pair_prefix else ()
    return tuple(dict.fromkeys(("", *pol.pair_prefixes, *opt)))


def _pop_missing(
    res: dict[str, object], ca: Mapping[str, object], keys: Collection[str]
) -> None:
    for k in keys:
        if k not in ca:
            res.pop(k, None)


def _enforce_unknown_birth_time(
    res: dict[str, object],
    ca: Mapping[str, object],
    mf: Mapping[str, FieldInfo],
    *,
    spec_name: str,
    prof: SubjectProfile,
    prefix: str = "",
    subject_key: str | None = None,
    date_clock: bool = False,
    input_modes: tuple[str, ...] = (),
    defaults: Mapping[str, object] | None = None,
    ctx_derived_uoff: bool = False,
) -> None:
    is_unk, has_win = (
        prof.birth_time_unknown is True,
        prof.birth_time_window is not None,
    )
    if not is_unk and not has_win:
        return
    if date_clock:
        _pop_missing(
            res,
            ca,
            (
                "analysis_hour",
                "analysis_minute",
                "analysis_second",
                "analysis_datetime",
            ),
        )
        if _UOFF not in ca and prof.birth_utc_offset is None and ctx_derived_uoff:
            if defaults is not None and defaults.get(_UOFF) is not None:
                res[_UOFF] = deepcopy(defaults[_UOFF])
            else:
                res.pop(_UOFF, None)
        if (
            "analysis_hour" in mf
            and mf["analysis_hour"].is_required()
            and ca.get("analysis_hour") is None
        ):
            label = "birth_time_unknown=True" if is_unk else "birth_time_window"
            code = (
                "birth_time_unknown_unsupported"
                if is_unk
                else "birth_time_window_unsupported"
            )
            kw = birth_time_rectifier_constraints("定盘" if is_unk else "收窄时刻")
            raise _param_error(
                f"对象 {subject_key!r} 声明了 {label}，但工具 {spec_name} 需要确定的小时信息",
                "analysis_hour",
                code,
                **kw,
            )
        return
    uk, wk, hk = (
        f"{prefix}birth_time_unknown",
        f"{prefix}birth_time_window",
        f"{prefix}birth_hour",
    )
    ckeys = (
        hk,
        f"{prefix}birth_minute",
        f"{prefix}birth_second",
        f"{prefix}birth_time",
    )
    if has_win and any(k in ca for k in (*ckeys, uk)):
        _pop_missing(res, ca, (wk,))
        return
    _pop_missing(res, ca, ckeys + ((wk,) if is_unk else ()))
    if (
        is_unk
        and uk not in mf
        and hk in mf
        and (
            mf[hk].is_required() or (wk in mf and "birth_date_only" not in input_modes)
        )
        and ca.get(hk) is None
    ):
        raise _param_error(
            f"工具 {spec_name} 不支持未知时辰（birth_time_unknown=True），且不能由 defaults 补填 {hk}",
            hk,
            "birth_time_unknown_unsupported",
            **birth_time_rectifier_constraints("定盘"),
        )
    if (
        has_win
        and wk not in mf
        and hk in mf
        and ca.get(hk) is None
        and ca.get(uk) is not True
    ):
        raise _param_error(
            f"工具 {spec_name} 不支持 birth_time_window，且不能由 defaults 补填 {hk}",
            hk,
            "birth_time_window_unsupported",
            **birth_time_rectifier_constraints("收窄时刻"),
        )


def _unwrap_list_item_model(annotation: object) -> type[BaseModel] | None:
    for br in non_none_branches(annotation):
        if get_origin(br) is list and (ms := get_args(br)):
            if isinstance((it := unwrap_optional(ms[0])), type) and issubclass(
                it, BaseModel
            ):
                return it
    return None


def _map_subject_with_prefix(
    key: str,
    prof: SubjectProfile,
    tf: Mapping[str, FieldInfo],
    *,
    prefix: str = "",
    target_prefix: str | None = None,
    include_true_solar_time: bool = True,
    explicit_args: Mapping[str, object] | None = None,
    include_subject_id: bool = False,
    reject_unsupported_birth_second: bool = False,
) -> dict[str, object]:
    args = explicit_args or {}
    out: dict[str, object] = (
        {"subject_id": key} if include_subject_id and "subject_id" in tf else {}
    )
    cp, is_an = target_prefix or f"{prefix}birth_", target_prefix == "analysis_"
    nf = f"{prefix}name"
    nv = (
        prof.name
        if prof.name is not None
        else (key if nf in tf and tf[nf].is_required() else None)
    )
    skip = not is_an and (
        f"{prefix}effective_birth_year" in args
        or (prefix == "" and "effective_birth_year" in args)
    )
    partial_ymd = prof.birth_year is not None and (
        prof.birth_month is None or prof.birth_day is None
    )
    allow_partial = is_an or ("birth_year" in tf and tf["birth_year"].is_required())
    cand: dict[str, object | None] = {
        nf: nv,
        f"{prefix}full_name": None if is_an else prof.full_name,
        f"{prefix}gender": prof.gender,
    }
    ov_date = not is_an and any(
        args.get(f"{prefix}birth_{p}") is not None for p in ("date", "calendar")
    )
    ov_ymd = not is_an and any(args.get(f"{prefix}birth_{p}") is not None for p in _YMD)
    ov_tstr = not is_an and args.get(f"{prefix}birth_time") is not None
    ov_time = ov_tstr or (
        not is_an and any(args.get(f"{prefix}birth_{k}") is not None for k in _HMS)
    )
    ov_sec = ov_tstr or (
        not is_an
        and (
            args.get(f"{prefix}birth_second") is not None
            or args.get(f"{prefix}birth_time_unknown") is True
            or args.get(f"{prefix}birth_time_window") is not None
        )
    )
    if not skip:
        if (
            reject_unsupported_birth_second
            and not is_an
            and not ov_sec
            and prof.birth_time_unknown is not True
            and prof.birth_second not in (None, 0)
            and f"{cp}second" not in tf
        ):
            raise _param_error(
                f"对象 {key!r} 包含非零 birth_second={prof.birth_second}，目标工具不支持秒级字段",
                f"{prefix}birth_second",
                "unsupported_birth_second",
            )
        for k in _CLK_PARTS:
            if (ov_date and k in _YMD) or (ov_tstr and k in _HMS):
                continue
            cand[f"{cp}{k}"] = (
                None
                if (k == "year" and partial_ymd and not allow_partial)
                else getattr(prof, f"birth_{k}")
            )
        if not is_an:
            if not ov_date and not ov_ymd:
                cand[f"{prefix}birth_date"] = _date_string(
                    prof.birth_date, prof.birth_year, prof.birth_month, prof.birth_day
                )
            if not ov_time:
                cand[f"{prefix}birth_time_unknown"] = prof.birth_time_unknown
                if (
                    prof.birth_time_window is not None
                    and f"{prefix}birth_time_unknown" not in args
                    and not any(f"{prefix}birth_{k}" in args for k in (*_HMS, "time"))
                ):
                    cand[f"{prefix}birth_time_window"] = list(prof.birth_time_window)
    if include_true_solar_time:
        cand[f"{prefix}use_true_solar_time"] = prof.use_true_solar_time
    if not is_an:
        for attr in ("life_events", "psychometrics"):
            fk, val = f"{prefix}{attr}", getattr(prof, attr)
            if fk in tf and val is not None and fk not in args:
                cand[fk] = (
                    [e.model_dump(exclude_none=True) for e in val]
                    if attr == "life_events"
                    else {s: e.model_dump(exclude_none=True) for s, e in val.items()}
                )
    cand.update(
        _resolve_location_mapping(
            prof,
            source_prefix="birth_",
            field_prefix=cp,
            explicit_args=args,
            target_fields=tf,
            include_utc_offset=not skip,
        )
    )
    out.update({k: v for k, v in cand.items() if k in tf and v is not None})
    return out


def _is_date_clock_target(pol: BatchInputPolicy, tf: Mapping[str, FieldInfo]) -> bool:
    return pol.subject_mode == "date_clock" or (
        "analysis_year" in tf and "birth_year" not in tf and "birth_date" not in tf
    )


def _map_analysis_context(
    ctx: AnalysisContext,
    tf: Mapping[str, FieldInfo],
    *,
    request_model: type[BaseModel],
    pol: BatchInputPolicy,
    args: Mapping[str, object],
    defaults: Mapping[str, object],
    req_full_loc: bool = False,
    hook_args: Mapping[str, object] | None = None,
) -> dict[str, object]:
    basis = (
        args.get(pol.context_clock_basis_field)
        or defaults.get(pol.context_clock_basis_field)
        if pol.context_clock_basis_field
        else None
    )
    is_solar = isinstance(basis, str) and basis in pol.solar_clock_bases
    skip = (
        args.get("analysis_age") is not None or defaults.get("analysis_age") is not None
    )
    loc = _resolve_location_mapping(
        ctx,
        source_prefix="analysis_",
        field_prefix="analysis_",
        explicit_args=args,
        target_fields=tf,
        include_utc_offset=not is_solar,
    )
    if is_solar:
        loc.pop("analysis_timezone", None)
    else:
        tzf = pol.context_timezone_field
        if (
            tzf
            and tzf in tf
            and args.get(tzf) is None
            and (etz := _model_effective_tz(ctx, "analysis_")) is not None
        ):
            loc[tzf] = etz
        if req_full_loc:
            ep = args.get("analysis_place") or loc.get("analysis_place")
            elon = (
                loc.get("analysis_longitude")
                if args.get("analysis_longitude") is None
                else args.get("analysis_longitude")
            )
            elat = (
                loc.get("analysis_latitude")
                if args.get("analysis_latitude") is None
                else args.get("analysis_latitude")
            )
            if (
                _nonblank_str(ep) is None
                and (elon is None or elat is None)
                and "analysis_timezone" not in args
            ):
                loc.pop("analysis_timezone", None)
                loc.pop(_UOFF, None)
    ovr = {
        k: args[f"analysis_{k}"]
        for k in _CLK_PARTS
        if args.get(f"analysis_{k}") is not None
    }
    ov_d, ov_t, ov_dt = (
        args.get(f"analysis_{x}") is not None for x in ("date", "time", "datetime")
    )
    cand: dict[str, object | None] = dict(loc)
    aware_dt: str | None = None
    if "analysis_datetime" in tf and not (ov_dt or skip or ov_d or ov_t):
        ep_s = _nonblank_str(args.get("analysis_place"))
        et_s = _nonblank_str(args.get("analysis_timezone")) or (
            resolve_place_location(ep_s, place_field="analysis_place").timezone
            if ep_s
            else None
        )
        aware_dt = _context_aware_datetime_string(
            ctx,
            clock_overrides=ovr or None,
            timezone_override=et_s,
            utc_offset_override=_nonblank_str(args.get(_UOFF)),
            has_location_override=ep_s is not None
            or args.get("analysis_longitude") is not None
            or args.get("analysis_latitude") is not None,
        )
        if aware_dt is not None:
            cand["analysis_datetime"] = aware_dt
    if not skip and not ov_dt and aware_dt is None:
        has_ymd = bool(ovr)
        for k in _CLK_PARTS:
            if (
                (ov_d or has_ymd)
                and k in _YMD
                and (ov_d or args.get(f"analysis_{k}") is not None)
            ) or (ov_t and k in _HMS):
                continue
            cand[f"analysis_{k}"] = getattr(ctx, f"analysis_{k}")
    if pol.true_solar_time_scope == "analysis":
        cand["use_true_solar_time"] = ctx.use_true_solar_time
    for wk in ("window_start", "window_end"):
        if (wv := getattr(ctx, wk)) is not None and args.get(wk) is None:
            cand[wk] = wv
    hook = getattr(request_model, "batch_context_fields", None)
    hf = hook(hook_args if hook_args is not None else args) if callable(hook) else None
    allowed = set(hf) if hf is not None else None
    return {
        k: v
        for k, v in cand.items()
        if k in tf and v is not None and (allowed is None or k in allowed)
    }


def _subject_key_prefixes_for_call(
    spec: ToolSpec, call: BatchCallLike
) -> list[tuple[str, str]]:
    pol = spec.batch_policy
    if call.subjects is not None:
        if pol.subject_mode == "pair":
            return list(zip(pol.pair_prefixes, call.subjects, strict=True))
        if pol.subject_mode == "birth_fields":
            opt = (
                [(pol.optional_pair_prefix, call.subjects[1])]
                if pol.optional_pair_prefix and len(call.subjects) == 2
                else []
            )
            return [("", call.subjects[0]), *opt]
        return []
    return (
        [("", call.subject)]
        if call.subject is not None
        and not _is_date_clock_target(pol, spec.request_model.model_fields)
        else []
    )


def _require_psych(
    key: str, prof: SubjectProfile, scale: str
) -> SubjectPsychometricResponseSet:
    if (entry := (prof.psychometrics or {}).get(scale)) is None:
        raise _param_error(
            f"对象 {key!r} 缺少量表 {scale!r} 的心理作答数据",
            f"subjects.{key}.psychometrics.{scale}",
            "missing_subject_psychometrics",
            scale=scale,
            available_scales=sorted(prof.psychometrics or {}),
        )
    return entry


def _map_multi_subjects(
    spec: ToolSpec,
    keys: list[str],
    subjects: Mapping[str, SubjectProfile],
    tf: Mapping[str, FieldInfo],
    *,
    args: Mapping[str, object],
    defaults: Mapping[str, object] | None = None,
) -> dict[str, object]:
    pol = spec.batch_policy
    if pol.subject_mode == "subject_list" and pol.list_field and pol.list_field in tf:
        im = _unwrap_list_item_model(tf[pol.list_field].annotation)
        inf = im.model_fields if im is not None else {}
        return {
            pol.list_field: [
                _map_subject_with_prefix(
                    k,
                    subjects[k],
                    inf,
                    include_true_solar_time=False,
                    include_subject_id=True,
                )
                for k in keys
            ]
        }
    is_pair = pol.subject_mode == "pair"
    if is_pair and len(keys) != 2:
        raise _param_error(
            f"工具 {spec.name} 需要恰好 2 个 subjects",
            "subjects",
            "invalid_subject_count",
            expected_count=2,
            actual_count=len(keys),
        )
    if not is_pair and (
        pol.subject_mode != "birth_fields"
        or (pol.partner_field is None and pol.optional_pair_prefix is None)
    ):
        kw: dict[str, object] = (
            {
                "hint": f"工具 {spec.name} 为单对象工具，请改用单数 'subject': '{keys[0]}' 代替 'subjects'",
                "suggested_field": "subject",
            }
            if pol.subject_mode
            in {"birth_fields", "date_clock", "subject_list", "psychometrics"}
            and keys
            else {}
        )
        raise _param_error(
            f"工具 {spec.name} 不支持多对象 subjects 映射",
            "subjects",
            "unsupported_subjects",
            **kw,
        )
    if not is_pair and len(keys) not in {1, 2}:
        raise _param_error(
            f"工具 {spec.name} 需要 1 或 2 个 subjects",
            "subjects",
            "invalid_subject_count",
            min_count=1,
            max_count=2,
            actual_count=len(keys),
        )
    if is_pair:
        return _map_pair(pol, keys, subjects, tf, args, defaults or {})
    merged = _map_subject_with_prefix(
        keys[0],
        subjects[keys[0]],
        tf,
        explicit_args=args,
        reject_unsupported_birth_second=pol.reject_unsupported_birth_second,
    )
    if len(keys) == 2:
        p2k, p2 = keys[1], subjects[keys[1]]
        if pol.partner_field and pol.partner_field in tf:
            merged[pol.partner_field] = _map_partner(
                spec.name, pol.partner_field, p2k, p2, tf
            )
        elif pol.optional_pair_prefix:
            merged.update(
                _map_subject_with_prefix(
                    p2k, p2, tf, prefix=pol.optional_pair_prefix, explicit_args=args
                )
            )
    return merged


def _map_pair(
    pol: BatchInputPolicy,
    keys: list[str],
    subjects: Mapping[str, SubjectProfile],
    tf: Mapping[str, FieldInfo],
    args: Mapping[str, object],
    defaults: Mapping[str, object],
) -> dict[str, object]:
    merged: dict[str, object] = {}
    scale = (
        (
            args.get(pol.psychometric_scale_field)
            or defaults.get(pol.psychometric_scale_field)
        )
        if pol.psychometric_scale_field
        else None
    )
    max_map = dict(pol.psychometric_scale_max_items)
    for key, pfx in zip(keys, pol.pair_prefixes, strict=True):
        prof = subjects[key]
        merged.update(
            _map_subject_with_prefix(
                key,
                prof,
                tf,
                prefix=pfx,
                explicit_args=args,
                reject_unsupported_birth_second=pol.reject_unsupported_birth_second,
            )
        )
        ak = f"{pfx}answers"
        if (
            pol.psychometric_scale_field
            and ak in tf
            and ak not in args
            and isinstance(scale, str)
            and scale
        ):
            entry = _require_psych(key, prof, scale)
            if (mx := max_map.get(scale)) is not None:
                if entry.ratings is not None and len(entry.ratings) > mx:
                    raise _param_error(
                        f"对象 {key!r} 的量表 {scale!r} ratings 长度 {len(entry.ratings)} 超过上限 {mx}",
                        f"subjects.{key}.psychometrics.{scale}.ratings",
                        "too_long",
                        max_length=mx,
                    )
                if entry.responses is not None and (
                    bad := [k for k in entry.responses if int(k) < 1 or int(k) > mx]
                ):
                    raise _param_error(
                        f"对象 {key!r} 的量表 {scale!r} 包含越界题号 {bad[0]!r}",
                        f"subjects.{key}.psychometrics.{scale}.responses",
                        "invalid_item_id",
                        max_items=mx,
                    )
            merged[ak] = entry.to_answer_map()
    return merged


def _map_partner(
    spec_name: str,
    field_name: str,
    key: str,
    prof: SubjectProfile,
    tf: Mapping[str, FieldInfo],
) -> dict[str, object]:
    pm = unwrap_optional(tf[field_name].annotation)
    pf = pm.model_fields if isinstance(pm, type) and issubclass(pm, BaseModel) else tf
    pmap = _map_subject_with_prefix(key, prof, pf, include_true_solar_time=False)
    if prof.birth_time_unknown or prof.birth_time_window is not None:
        if (
            "birth_hour" in pf
            and pf["birth_hour"].is_required()
            and "birth_hour" not in pmap
        ):
            code = (
                "birth_time_unknown_unsupported"
                if prof.birth_time_unknown
                else "birth_time_window_unsupported"
            )
            label = (
                "birth_time_unknown=True"
                if prof.birth_time_unknown
                else "birth_time_window"
            )
            raise _param_error(
                f"工具 {spec_name} 的第二个对象 ({field_name}) 不支持 {label}",
                "subjects.1",
                code,
                **birth_time_rectifier_constraints(
                    "定盘", include_discover_filter=False
                ),
            )
        for ck in ("birth_hour", "birth_minute", "birth_second"):
            pmap.pop(ck, None)
    elif prof.birth_hour is not None and "birth_minute" not in pmap:
        pmap["birth_minute"] = 0
    return pmap


def _map_context_phase(st: _CallMapCtx) -> None:
    if st.context is not None:
        ha: dict[str, object] = {**st.defaults, **st.call_args}
        if st.call.subject is not None:
            sp = st.subjects[st.call.subject]
            if sp.birth_time_unknown is True and "birth_time_unknown" not in ha:
                ha["birth_time_unknown"] = True
            if sp.birth_time_window is not None and "birth_time_window" not in ha:
                ha["birth_time_window"] = list(sp.birth_time_window)
        hook = getattr(st.spec.request_model, "batch_context_fields", None)
        hf = hook(ha) if callable(hook) else None
        st.allowed_ctx = set(hf) if hf is not None else None
        st.ctx_mapped = _map_analysis_context(
            st.context,
            st.mf,
            request_model=st.spec.request_model,
            pol=st.pol,
            args=st.call_args,
            defaults=st.defaults,
            req_full_loc=hasattr(
                st.spec.request_model, "_resolve_and_validate_analysis_location"
            ),
            hook_args=ha,
        )
        st.ctx_derived_uoff = (
            _UOFF in st.ctx_mapped and st.context._resolved_instant is not None
        )
        st.resolved.update(st.ctx_mapped)
    tzf = st.pol.context_timezone_field
    if (
        tzf
        and tzf in st.mf
        and tzf not in st.resolved
        and st.defaults.get("analysis_timezone") is not None
        and tzf not in st.call_args
    ):
        st.resolved[tzf] = st.defaults["analysis_timezone"]
    if st.call.subjects is not None or st.call.subject is not None:
        for r in st.pol.subject_restrictions:
            if (
                st.call_args.get(r.arg_name) or st.defaults.get(r.arg_name)
            ) == r.disallowed_value:
                raise _param_error(
                    r.message,
                    "subjects" if st.call.subjects is not None else "subject",
                    "unsupported_subject",
                )


def _map_subject_phase(st: _CallMapCtx) -> None:
    st.eff_fields = st.mf
    if st.call.subjects is not None:
        st.resolved.update(
            _map_multi_subjects(
                st.spec,
                st.call.subjects,
                st.subjects,
                st.mf,
                args=st.call_args,
                defaults=st.defaults,
            )
        )
    elif st.call.subject is not None:
        mode = st.pol.subject_mode
        if mode in {"none", "pair"}:
            raise _param_error(
                (
                    f"工具 {st.spec.name} 不支持对象 subject 映射"
                    if mode == "none"
                    else f"工具 {st.spec.name} 需要使用 subjects（2 个对象），不能使用单个 subject"
                ),
                "subject",
                "unsupported_subject" if mode == "none" else "pair_subjects_required",
            )
        if mode == "psychometrics":
            action = st.call_args.get("action") or st.defaults.get("action") or "score"
            if (
                action != "list_items"
                and "responses" not in st.call_args
                and "ratings" not in st.call_args
            ):
                sk = st.pol.psychometric_scale
                if not sk:
                    raise _param_error(
                        f"对象 {st.call.subject!r} 缺少量表 {sk!r} 的心理作答数据",
                        f"subjects.{st.call.subject}.psychometrics.{sk}",
                        "missing_subject_psychometrics",
                        scale=sk,
                        available_scales=sorted(
                            st.subjects[st.call.subject].psychometrics or {}
                        ),
                    )
                entry = _require_psych(
                    st.call.subject, st.subjects[st.call.subject], sk
                )
                if entry.responses is not None:
                    st.resolved["responses"] = deepcopy(entry.responses)
                    st.resolved.pop("ratings", None)
                elif entry.ratings is not None:
                    st.resolved["ratings"] = list(entry.ratings)
                    st.resolved.pop("responses", None)
            elif "responses" in st.call_args and "ratings" not in st.call_args:
                st.resolved.pop("ratings", None)
            elif "ratings" in st.call_args and "responses" not in st.call_args:
                st.resolved.pop("responses", None)
        elif mode == "subject_list":
            st.resolved.update(
                _map_multi_subjects(
                    st.spec, [st.call.subject], st.subjects, st.mf, args=st.call_args
                )
            )
        else:
            st.eff_fields = _resolve_effective_subject_fields(
                st.pol, st.mf, st.call_args, st.defaults
            )
            st.resolved.update(
                _map_subject_with_prefix(
                    st.call.subject,
                    st.subjects[st.call.subject],
                    st.eff_fields,
                    target_prefix=(
                        "analysis_"
                        if _is_date_clock_target(st.pol, st.eff_fields)
                        else None
                    ),
                    include_true_solar_time=st.pol.true_solar_time_scope == "birth",
                    explicit_args=st.call_args,
                    reject_unsupported_birth_second=st.pol.reject_unsupported_birth_second,
                )
            )
    if (
        st.call.subjects is not None
        and len(st.call.subjects) == 2
        and st.pol.subject_mode == "birth_fields"
        and st.pol.optional_pair_prefix
    ):
        pp, pv = st.pol.optional_pair_prefix, {**st.resolved, **st.call_args}
        if not all(pv.get(f"{pp}birth_{c}") is not None for c in _YMD) and not (
            f"{pp}full_name" in st.mf
            and _nonblank_str(pv.get(f"{pp}full_name")) is not None
        ):
            raise _param_error(
                f"工具 {st.spec.name} 的第二个对象 {st.call.subjects[1]!r} 缺少合盘所需的出生日期或全名字段",
                "subjects.1",
                "incomplete_pair_subject",
                subject_key=st.call.subjects[1],
                has_name_only=st.subjects[st.call.subjects[1]].name is not None,
            )


def _reconcile_location_phase(st: _CallMapCtx) -> None:
    st.bound_subjects = [
        (p, st.subjects[k]) for p, k in _subject_key_prefixes_for_call(st.spec, st.call)
    ]
    bound_pfxs = {p for p, _ in st.bound_subjects}
    for p in _all_birth_prefixes(st.pol):
        if p not in bound_pfxs:
            _strip_overridden_location_fields(
                st.resolved, st.call_args, prefix=f"{p}birth_"
            )
    for p, prof in st.bound_subjects:
        _strip_overridden_location_fields(
            st.resolved,
            st.call_args,
            prefix=f"{p}birth_",
            place_filled=prof._place_filled,
        )
        _enforce_unknown_birth_time(
            st.resolved,
            st.call_args,
            st.eff_fields if p == "" and st.call.subject is not None else st.mf,
            spec_name=st.spec.name,
            prof=prof,
            prefix=p,
            input_modes=st.spec.input_modes,
        )
    st.is_date_clock = st.call.subject is not None and _is_date_clock_target(
        st.pol, st.mf
    )
    if st.is_date_clock and st.call.subject is not None:
        sp = st.subjects[st.call.subject]
        _strip_overridden_location_fields(
            st.resolved, st.call_args, prefix="analysis_", place_filled=sp._place_filled
        )
        _enforce_unknown_birth_time(
            st.resolved,
            st.call_args,
            st.mf,
            spec_name=st.spec.name,
            prof=sp,
            subject_key=st.call.subject,
            date_clock=True,
            defaults=st.defaults,
            ctx_derived_uoff=st.ctx_derived_uoff,
        )
    else:
        _strip_overridden_location_fields(
            st.resolved,
            st.call_args,
            prefix="analysis_",
            place_filled=st.context._place_filled if st.context else frozenset(),
        )


def _strip_mutex(
    res: dict[str, object], ca: Mapping[str, object], pfx: str, *, is_an: bool
) -> None:
    if is_an:
        if ca.get("analysis_datetime") is not None:
            _pop_missing(
                res, ca, tuple(f"analysis_{k}" for k in (*_CLK_PARTS, "date", "time"))
            )
            return
        for grp, parts in (("date", _YMD), ("time", _HMS)):
            if ca.get(f"analysis_{grp}") is not None:
                _pop_missing(res, ca, tuple(f"analysis_{k}" for k in parts))
            elif any(ca.get(f"analysis_{k}") is not None for k in parts):
                res.pop(f"analysis_{grp}", None)
        return
    bp = f"{pfx}birth_"
    if ca.get(f"{bp}date") is not None:
        _pop_missing(res, ca, tuple(f"{bp}{k}" for k in _YMD))
    elif any(ca.get(f"{bp}{k}") is not None for k in _YMD):
        res.pop(f"{bp}date", None)
    hms = tuple(f"{bp}{k}" for k in _HMS)
    rules = (
        (
            ca.get(f"{bp}time") is not None,
            (*hms, f"{bp}time_unknown", f"{bp}time_window"),
        ),
        (
            any(ca.get(k) is not None for k in hms),
            (f"{bp}time", f"{bp}time_unknown", f"{bp}time_window"),
        ),
        (ca.get(f"{bp}time_unknown") is True, (*hms, f"{bp}time", f"{bp}time_window")),
        (
            ca.get(f"{bp}time_window") is not None,
            (*hms, f"{bp}time", f"{bp}time_unknown"),
        ),
    )
    for cond, drop in rules:
        if cond:
            _pop_missing(res, ca, drop)
            break


def _reconcile_clock_overrides_phase(st: _CallMapCtx) -> None:
    for p in _all_birth_prefixes(st.pol):
        _strip_mutex(st.resolved, st.call_args, p, is_an=False)
    _strip_mutex(st.resolved, st.call_args, "", is_an=True)
    for k, v in st.call_args.items():
        st.resolved[k] = deepcopy(v)
    for p, prof in st.bound_subjects:
        bp = f"{p}birth_"
        if (
            prof.birth_second is None
            or prof.birth_time_unknown is True
            or prof.birth_time_window is not None
            or f"{bp}time" in st.call_args
            or st.resolved.get(f"{bp}second") != prof.birth_second
            or not isinstance(st.resolved.get(f"{bp}time"), str)
        ):
            continue
        raw = str(st.resolved[f"{bp}time"])
        try:
            dh, dm, ds = parse_strict_time_text(raw, allow_leap_second=True)
        except ValueError:
            continue
        sec_ok = (
            raw.strip().count(":") != 2
            or ds is None
            or (
                ds == 0
                and (
                    st.pol.preserve_lunar_calendar_when_clockless
                    or f"{bp}second" not in st.mf
                )
            )
            or (f"{bp}second" in st.mf and prof.birth_second == ds)
        )
        eh, em = st.resolved.get(f"{bp}hour"), st.resolved.get(f"{bp}minute")
        hfi, mfi = st.mf.get(f"{bp}hour"), st.mf.get(f"{bp}minute")
        if (
            sec_ok
            and (
                eh is None
                or _coerce_int_if_allowed(
                    eh, strict=hfi is not None and _field_is_strict_int(hfi)
                )
                == dh
            )
            and (
                em is None
                or _coerce_int_if_allowed(
                    em, strict=mfi is not None and _field_is_strict_int(mfi)
                )
                == dm
            )
        ):
            if eh is None and f"{bp}hour" in st.mf:
                st.resolved[f"{bp}hour"] = dh
            if em is None and f"{bp}minute" in st.mf:
                st.resolved[f"{bp}minute"] = dm
            st.resolved.pop(f"{bp}time", None)
    if st.pol.preserve_lunar_calendar_when_clockless:
        bbp = dict(st.bound_subjects)
        for p in dict.fromkeys(
            (
                "",
                *(
                    (st.pol.optional_pair_prefix,)
                    if st.pol.optional_pair_prefix
                    else ()
                ),
            )
        ):
            lunar_prof = bbp.get(p)
            mk, sk = f"{p}birth_minute", f"{p}birth_second"
            if (
                mk in st.defaults
                and mk not in st.call_args
                and (lunar_prof is None or lunar_prof.birth_minute is None)
                and st.resolved.get(f"{p}birth_time") is None
                and st.resolved.get(f"{p}birth_hour") is None
            ):
                st.resolved.pop(mk, None)
            if (
                sk in st.defaults
                and sk not in st.call_args
                and (lunar_prof is None or lunar_prof.birth_second is None)
                and st.resolved.get(f"{p}birth_time") is None
                and (
                    st.resolved.get(f"{p}birth_hour") is None
                    or st.resolved.get(f"{p}birth_minute") is None
                )
            ):
                st.resolved.pop(sk, None)


def _coherent_proj_date(
    proj: datetime,
    ovr: Mapping[str, object],
    res: Mapping[str, object],
    mf: Mapping[str, FieldInfo],
) -> datetime | None:
    if not ovr:
        return proj

    def _eff(part: str, fb: int) -> int:
        if type(rv := ovr.get(part)) is int:
            return rv
        if type(cv := res.get(f"analysis_{part}")) is int:
            return cv
        fi = mf.get(f"analysis_{part}")
        return fi.default if fi is not None and type(fi.default) is int else fb

    rh, rm, rs = _eff("hour", proj.hour), _eff("minute", 0), _eff("second", 0)
    pn, bd, has_d = proj.replace(tzinfo=None), proj.date(), any(k in ovr for k in _YMD)
    best: tuple[float, datetime] | None = None
    for dd in (0, -1, 1, -2, 2):
        try:
            ad = bd + timedelta(days=dd)
        except OverflowError:
            continue
        if has_d and not all(getattr(ad, k) == ovr[k] for k in _YMD if k in ovr):
            continue
        if (rq := _safe_dt(ad.year, ad.month, ad.day, rh, rm, rs)) is None:
            continue
        diff = abs((rq - pn).total_seconds())
        if best is None or diff < best[0]:
            best = (diff, proj.replace(year=ad.year, month=ad.month, day=ad.day))
    return best[1] if best is not None else None


def _resolve_strict_unk_ed(
    ctx: AnalysisContext,
    ovr: Mapping[str, object],
    dst_tz: str | None,
    src_tz: str | None,
    ca: Mapping[str, object],
    defaults: Mapping[str, object],
) -> datetime | None:
    try:
        return _resolve_context_clock_instant(
            ctx, clock_overrides=ovr, coerce_numeric_overrides=False
        )
    except (ParameterError, LocalClockError) as exc:
        issues = exc.issues or ()
        if any(i.get("code") == "nonexistent_local_time" for i in issues):
            raise
        if any(i.get("code") == "ambiguous_local_time" for i in issues):
            uoff = _nonblank_str(ca.get(_UOFF)) or _nonblank_str(defaults.get(_UOFF))
            if (
                _same_zone(dst_tz, src_tz)
                and uoff is not None
                and _parse_offset_timedelta(uoff) is not None
            ):
                try:
                    return _resolve_context_clock_instant(
                        ctx,
                        clock_overrides=ovr,
                        utc_offset_override=uoff,
                        coerce_numeric_overrides=False,
                    )
                except (ParameterError, LocalClockError, ValueError, OverflowError):
                    return None
            raise
        return None
    except (ValueError, OverflowError):
        return None


def _resolve_unknown_subject_date_phase(
    st: _CallMapCtx, ctx: AnalysisContext, sp: SubjectProfile, ovr: Mapping[str, object]
) -> tuple[bool, datetime | None]:
    ci = ctx._resolved_instant
    assert ci is not None
    dst_tz, src_tz = _resolved_tz(st.resolved), _model_effective_tz(ctx, "analysis_")
    tz_obj = _try_parse_zone(dst_tz)

    def _to_loc(inst: datetime) -> datetime | None:
        return (
            inst
            if dst_tz is None
            else (_safe_astz(inst, tz_obj) if tz_obj is not None else None)
        )

    to_loc = _to_loc
    all_int, has_d = all(type(v) is int for v in ovr.values()), any(
        k in ovr for k in _YMD
    )
    cached, raw_ed = (
        (
            True,
            _resolve_strict_unk_ed(ctx, ovr, dst_tz, src_tz, st.call_args, st.defaults),
        )
        if ovr and all_int
        else (False, None)
    )
    ctx_loc, raw_proj = to_loc(ci), (to_loc(raw_ed) if raw_ed is not None else None)
    if tz_obj is not None and raw_ed is not None and raw_proj is None:
        raise _param_error(
            "分析时刻换算到目标时区后超出支持年份范围",
            "analysis_datetime",
            "datetime_out_of_range",
        )
    sub_d = _subject_birth_date(sp)
    sub_undated = sub_d is None and all(getattr(sp, f"birth_{k}") is None for k in _YMD)
    proj_loc: datetime | None = None
    fill_missing = False
    if ctx_loc is not None and ovr:
        src_obj = _try_parse_zone(src_tz)
        sl = _safe_astz(ci, src_obj) if src_obj is not None else None
        src_d = sl.date() if sl is not None else ci.date()
        def_match = all(
            (fn := f"analysis_{p}") not in st.mf
            or p in ovr
            or getattr(ctx_loc, p)
            == (st.mf[fn].default if isinstance(st.mf[fn].default, int) else 0)
            for p in ("minute", "second")
        )
        if (
            all(
                _coerce_int_if_allowed(v, strict=False) == getattr(ctx_loc, k)
                for k, v in ovr.items()
            )
            and def_match
            and (
                all_int
                or (
                    "year" not in ovr
                    and "month" in ovr
                    and "day" in ovr
                    and ctx_loc.year != src_d.year
                    and (sub_undated or sub_d == src_d)
                )
            )
        ):
            proj_loc = ctx_loc
    if proj_loc is None and raw_proj is not None:
        coh = _coherent_proj_date(raw_proj, ovr, st.resolved, st.mf)
        if coh is not None:
            proj_loc = coh
        elif has_d:
            for cand in (ctx_loc, raw_ed):
                if cand is not None:
                    yy, mm, dd = (
                        ovr.get("year", cand.year),
                        ovr.get("month", cand.month),
                        ovr.get("day", cand.day),
                    )
                    if (
                        type(yy) is int
                        and type(mm) is int
                        and type(dd) is int
                        and _safe_date(yy, mm, dd) is not None
                    ):
                        proj_loc = cand
                        break
    if (
        proj_loc is None
        and ctx_loc is not None
        and any(
            (fn := f"analysis_{p}") in st.mf
            and fn not in st.call_args
            and st.resolved.get(fn) is None
            and st.allows(fn)
            for p in _YMD
        )
    ):
        proj_loc, fill_missing = ctx_loc, True
    if proj_loc is not None:
        restored = False
        for p in _YMD:
            fn = f"analysis_{p}"
            if (
                fn in st.mf
                and fn not in st.call_args
                and (not fill_missing or st.resolved.get(fn) is None)
                and st.allows(fn)
            ):
                st.resolved[fn] = getattr(proj_loc, p)
                restored = True
        if restored and st.out_meta is not None:
            st.out_meta["context_applied_analysis_clock"] = True
    return cached, raw_ed


def _reconcile_unknown_subject_offset_phase(
    st: _CallMapCtx,
    ctx: AnalysisContext,
    sp: SubjectProfile,
    ovr: Mapping[str, object],
    cached: bool,
    cached_ed: datetime | None,
) -> None:
    ci = ctx._resolved_instant
    assert ci is not None
    tz_name, ctx_tz = _resolved_tz(st.resolved), _model_effective_tz(ctx, "analysis_")
    raw_uoff = sp.birth_utc_offset if isinstance(sp.birth_utc_offset, str) else None
    subj_uoff: str | None = None
    foreign_cleaned = False
    rw = (
        _extract_resolved_wall(st.resolved, st.mf)
        if st.call_args.get("analysis_hour") is not None
        else None
    )
    rec_inst = ci
    if rw is not None and ovr:
        allow_amb = not _same_zone(tz_name, ctx_tz)
        ed = (
            (
                cached_ed
                if cached
                else _try_resolve_context_instant(
                    ctx, clock_overrides=ovr, coerce_numeric_overrides=True
                )
            )
            if allow_amb
            else _resolve_edited_context_instant(ctx, ovr, tz_name, ctx_tz)
        )
        if ed is not None and _matching_ctx_offset(ed, rw, tz_name, allow_unamb=True):
            rec_inst = ed
        elif not _matching_ctx_offset(ci, rw, tz_name, allow_unamb=True):
            poff = (
                _projected_same_hour_offset(ed, rw, tz_name)
                if ed is not None and _instant_diff_s(ed, ci) != 0
                else None
            ) or _projected_same_hour_offset(ci, rw, tz_name)
            if poff and (ptd := _parse_offset_timedelta(poff)) is not None:
                rec_inst = rw.replace(tzinfo=timezone(ptd))
    if raw_uoff is not None:
        sub_tz = _model_effective_tz(sp, "birth_")
        same_z = _same_zone(tz_name, sub_tz)
        d_match = rw is not None and _subject_birth_clock_matches(sp, rw)
        cm = (
            _matching_ctx_offset(rec_inst, rw, tz_name, allow_unamb=True)
            if rw is not None
            else None
        )
        is_for = False
        if _parse_offset_timedelta(raw_uoff) is None:
            subj_uoff = raw_uoff if st.resolved.get(_UOFF) is not None else None
        elif sub_tz is not None:
            if not _offset_valid_for_subject_span(sp, raw_uoff, sub_tz):
                if rw is not None and _offset_valid_for_wall(raw_uoff, rw, tz_name):
                    _raise_uoff_mismatch(raw_uoff, sub_tz)
                subj_uoff = raw_uoff if st.resolved.get(_UOFF) is not None else None
            elif same_z and (rw is None or d_match):
                subj_uoff = raw_uoff if st.resolved.get(_UOFF) is not None else None
            else:
                is_for = True
        elif rw is not None:
            tz_chg = (
                _nonblank_str(st.call_args.get("analysis_timezone")) is not None
                or _nonblank_str(st.call_args.get("analysis_place")) is not None
            ) and not _same_zone(tz_name, ctx_tz)
            if _offset_valid_for_subject_span(sp, raw_uoff, tz_name):
                if d_match and not tz_chg:
                    is_for = (
                        _wall_is_ambiguous(rw, tz_name)
                        and cm is not None
                        and _offset_valid_for_wall(raw_uoff, rw, tz_name)
                        and not _offsets_equal(raw_uoff, cm)
                    )
                else:
                    is_for = not _offset_valid_for_wall(raw_uoff, rw, tz_name) or (
                        cm is not None and not _offsets_equal(raw_uoff, cm)
                    )
        if subj_uoff is None:
            if is_for and st.resolved.get(_UOFF) is not None:
                foreign_cleaned = True
                if (
                    rw is not None
                    and (un := _unambiguous_wall_utc_offset(rw, tz_name)) is not None
                ):
                    st.resolved[_UOFF] = un
                else:
                    st.reset_uoff()
            elif not is_for and st.resolved.get(_UOFF) is not None:
                subj_uoff = raw_uoff
    if subj_uoff is None and st.call_args.get("analysis_hour") is not None:
        _reconcile_ctx_offset(
            st,
            rec_inst,
            tz_name,
            clear_on_mismatch=False,
            allow_unamb=st.ctx_derived_uoff
            or _is_fixed_offset_zone(ctx_tz)
            or foreign_cleaned,
        )


def _compute_target_wall(
    st: _CallMapCtx,
    ctx: AnalysisContext,
    ovr: Mapping[str, object],
    *,
    tz_name: str | None,
    ctx_tz: str | None,
    ctx_loc: datetime | None,
    diff_tz: bool,
    defer: bool,
    strict_keys: Collection[str],
    coerce_num: bool,
) -> tuple[datetime | None, bool, datetime | None, set[str]]:
    ci = ctx._resolved_instant
    assert ci is not None
    fb = _extract_resolved_wall(st.resolved, st.mf)
    if defer:
        return fb, False, None, set()
    if not ovr:
        return (
            (ctx_loc.replace(tzinfo=None), True, None, set())
            if ctx_loc is not None
            else (fb, False, None, set())
        )
    valid = _validate_clock_overrides(
        ovr, strict_clock_keys=strict_keys, coerce_numeric_overrides=coerce_num
    )
    if valid is None:
        return fb, False, None, set()
    base = (
        _safe_astz(ci, z)
        if (ctx_tz and _is_named_iana_zone(ctx_tz) and (z := _try_parse_zone(ctx_tz)))
        else (None if ctx_tz and _is_named_iana_zone(ctx_tz) else ci)
    )
    if base is None:
        return fb, False, None, set()
    if all(getattr(base, k) == v for k, v in valid.items()):
        tw = ctx_loc.replace(tzinfo=None) if ctx_loc is not None else None
        return tw, tw is not None, None, set()
    ek = {k for k, v in valid.items() if getattr(base, k) != v}
    p = [valid.get(k, getattr(base, k)) for k in _CLK_PARTS]
    if (bw := _safe_dt(p[0], p[1], p[2], p[3], p[4], p[5])) is None:
        return fb, False, None, ek
    if not diff_tz:
        return bw, True, None, ek
    pi = _try_resolve_context_instant(
        ctx,
        clock_overrides=ovr,
        strict_clock_keys=strict_keys,
        coerce_numeric_overrides=coerce_num,
    )
    zd = _try_parse_zone(tz_name)
    sp = _safe_astz(pi, zd) if pi is not None and zd is not None else None
    return (
        (sp.replace(tzinfo=None), True, pi, ek)
        if sp is not None
        else (fb, False, None, ek)
    )


def _classify_known_offset(
    ctx: AnalysisContext,
    sp: SubjectProfile,
    raw_off: str,
    ovr: Mapping[str, object],
    *,
    tz_name: str | None,
    tw: datetime | None,
    uses_ctx: bool,
    defer: bool,
    proj: datetime | None,
    ek: set[str],
) -> tuple[str | None, bool]:
    ci = ctx._resolved_instant
    assert ci is not None
    if _parse_offset_timedelta(raw_off) is None:
        return raw_off, False
    sub_tz = _model_effective_tz(sp, "birth_")
    same_z = _same_zone(tz_name, sub_tz)
    if sub_tz is not None and not _offset_valid_for_subject_span(sp, raw_off, sub_tz):
        if uses_ctx and tw is not None and _wall_is_ambiguous(tw, tz_name):
            return None, False
        if tw is not None and _offset_valid_for_wall(raw_off, tw, tz_name):
            _raise_uoff_mismatch(raw_off, sub_tz)
        return raw_off, False
    if sub_tz is not None and not same_z:
        return None, True
    eff = proj if proj is not None else ci
    amb = tw is not None and _wall_is_ambiguous(tw, tz_name)
    if same_z:
        drives = uses_ctx or (defer and all(type(v) is int for v in ovr.values()))
        if not drives or tw is None or _subject_birth_clock_matches(sp, tw):
            return raw_off, False
        scm = _matching_ctx_offset(eff, tw, tz_name, allow_unamb=True) if amb else None
        ign: Collection[str] = () if scm is not None else (ek & {"minute", "second"})
        keep = _offset_valid_for_wall(raw_off, tw, tz_name) and (
            not amb or _subject_birth_clock_matches(sp, tw, ignore_keys=ign)
        )
        return (raw_off, False) if keep else (None, True)
    cm = (
        _matching_ctx_offset(eff, tw, tz_name, allow_unamb=True)
        if tw is not None and (uses_ctx or defer)
        else None
    )
    sv = _offset_valid_for_subject_span(sp, raw_off, tz_name)
    opp = (
        amb
        and cm is not None
        and tw is not None
        and _offset_valid_for_wall(raw_off, tw, tz_name)
        and not _offsets_equal(raw_off, cm)
    )
    sk = ek if uses_ctx else ovr.keys()
    e_ign: Collection[str] = sk & (
        {"hour", "minute", "second"}
        if (not amb and _subject_birth_date(sp) is not None and not sv)
        else {"minute", "second"}
    )
    if (
        (not uses_ctx and not defer)
        or (not sv and (not amb or cm is None))
        or (
            (
                tw is not None
                and (
                    _subject_birth_clock_matches(sp, tw)
                    or _subject_birth_clock_matches(sp, tw, ignore_keys=e_ign)
                )
            )
            and not opp
        )
    ):
        return raw_off, False
    sw = _subject_birth_wall_clock(sp)
    ign2: Collection[str] = (
        (sk & {"minute", "second"}) if amb and (uses_ctx or defer) else ovr.keys()
    )
    keep = (
        tw is not None
        and _offset_valid_for_wall(raw_off, tw, tz_name)
        and (
            not amb
            or (
                (sw is None or _offset_valid_for_wall(raw_off, sw, tz_name))
                and _subject_birth_clock_matches(sp, tw, ignore_keys=ign2)
            )
        )
        and (cm is None or _offsets_equal(raw_off, cm))
    )
    return (raw_off, False) if keep else (None, True)


def _known_defer_flags(
    st: _CallMapCtx,
    ctx: AnalysisContext,
    ovr: Mapping[str, object],
    tz_name: str | None,
    tz_obj: tzinfo | None,
    diff_tz: bool,
    nonstd: bool,
    strict_keys: Collection[str],
) -> tuple[bool, bool]:
    sub_has_clk = (
        st.is_date_clock
        and st.call.subject is not None
        and any(
            getattr(st.subjects[st.call.subject], f"birth_{k}") is not None
            for k in _CLOCK_SUB_KEYS
        )
    )
    coerce_num = _is_date_clock_target(st.pol, st.mf) and not sub_has_clk and not nonstd
    defer_w = nonstd and ("hour" in ovr or (not diff_tz and bool(ovr)))
    x_defer = (
        diff_tz
        and "hour" in ovr
        and not (sub_has_clk and not all(k in ovr for k in _YMD))
    )
    if x_defer and not nonstd and tz_obj is not None:
        pi = _try_resolve_context_instant(
            ctx,
            clock_overrides=ovr,
            strict_clock_keys=strict_keys,
            coerce_numeric_overrides=coerce_num,
        )
        pl = _safe_astz(pi, tz_obj) if pi is not None else None
        if pl is not None and pi is not None and pl.utcoffset() == pi.utcoffset():
            x_defer = False
    return coerce_num, x_defer or defer_w


def _apply_direct_clock(
    st: _CallMapCtx,
    ctx: AnalysisContext,
    ovr: Mapping[str, object],
    tz_obj: tzinfo | None,
    *,
    nonstd: bool,
    pass_uoff: str | None,
    strict_keys: Collection[str],
    coerce_num: bool,
    has_ovr: bool,
    foreign_uoff: bool,
    ctx_has_exp_off: bool,
    subj_uoff: str | None,
) -> str | None:
    ci = ctx._resolved_instant
    assert ci is not None
    eff = (
        _resolve_context_clock_instant(
            ctx,
            clock_overrides=ovr,
            utc_offset_override=None if nonstd else pass_uoff,
            strict_clock_keys=strict_keys,
            coerce_numeric_overrides=coerce_num,
        )
        if ovr
        else ci
    )
    if tz_obj is None or eff is None:
        return None
    ldt = _project_or_raise(eff, tz_obj)
    amb = ldt.utcoffset() != ldt.replace(fold=1 - ldt.fold).utcoffset()
    lossy = (ldt.second != 0 and "analysis_second" not in st.mf) or (
        amb and _UOFF not in st.mf
    )
    if (
        not has_ovr
        and lossy
        and "analysis_hour" in st.mf
        and not st.mf["analysis_year"].is_required()
    ):
        for ck in _CLK_PARTS:
            st.resolved.pop(f"analysis_{ck}", None)
        return _context_aware_datetime_string(ctx)
    for ck in _CLK_PARTS:
        fn = f"analysis_{ck}"
        if fn in st.mf and st.allows(fn):
            st.resolved[fn] = getattr(ldt, ck)
    if st.out_meta is not None:
        st.out_meta["context_applied_analysis_clock"] = True
    if (
        (
            amb
            or foreign_uoff
            or (
                ctx_has_exp_off and "hour" in ovr and ldt.utcoffset() == eff.utcoffset()
            )
        )
        and st.uoff_allowed()
        and _UOFF not in st.call_args
        and subj_uoff is None
        and (uo := ldt.utcoffset()) is not None
        and uo.microseconds == 0
    ):
        st.resolved[_UOFF] = format_utc_offset(uo)
    return None


def _reconcile_deferred_clock(
    st: _CallMapCtx,
    ctx: AnalysisContext,
    ovr: Mapping[str, object],
    sp: SubjectProfile | None,
    raw_uoff: str | None,
    tz_name: str | None,
    *,
    nonstd: bool,
    diff_tz: bool,
    uses_ctx: bool,
    clean_inst: datetime | None,
    strict_keys: Collection[str],
    for_unamb: bool,
    ctx_has_exp_off: bool,
    foreign_uoff: bool,
) -> None:
    ci = ctx._resolved_instant
    assert ci is not None
    cu = _nonblank_str(st.resolved.get(_UOFF))
    nw = _extract_resolved_wall(st.resolved, st.mf)
    cv = cu is not None and nw is not None and _offset_valid_for_wall(cu, nw, tz_name)
    di = clean_inst if clean_inst is not None else ci
    if clean_inst is None and not nonstd and ovr and nw is not None:
        dsv = _confirmed_subject_wall_offset(
            sp, raw_uoff, nw, tz_name, uses_ctx_clk=uses_ctx, ignore_keys=ovr.keys()
        )
        _, ed = _resolve_cleanup_offset(
            ctx, ovr, nw, tz_name, strict_keys=strict_keys, sub_valid_off=dsv
        )
        if ed is not None:
            di = ed
    keep_w = nonstd and (not diff_tz or cv)
    _reconcile_ctx_offset(
        st,
        di,
        tz_name,
        clear_on_mismatch=st.ctx_derived_uoff
        and not keep_w
        and not for_unamb
        and not (not nonstd and cv),
        allow_unamb=ctx_has_exp_off or foreign_uoff,
    )


def _reconcile_known_subject_clock_phase(
    st: _CallMapCtx, ctx: AnalysisContext, ovr: Mapping[str, object], *, has_ovr: bool
) -> str | None:
    ci = ctx._resolved_instant
    assert ci is not None
    strict_keys = frozenset(
        c
        for c in ovr
        if (fi := st.mf.get(f"analysis_{c}")) is not None and _field_is_strict_int(fi)
    )
    tz_name = _resolved_tz(st.resolved, birth_fallback="analysis_timezone" not in st.mf)
    ctx_tz = _model_effective_tz(ctx, "analysis_")
    ctx_zk = ctx_tz or (
        format_utc_offset(uo) if (uo := ci.utcoffset()) is not None else None
    )
    diff_tz = (
        tz_name is not None
        and ctx_zk is not None
        and not are_equivalent_timezones(tz_name, ctx_zk)
    )
    tz_obj = _try_parse_zone(tz_name)
    ctx_loc = _safe_astz(ci, tz_obj) if tz_obj is not None else None
    ctx_has_exp_off = st.ctx_derived_uoff or _is_fixed_offset_zone(ctx_tz)
    nonstd = _has_nonstandard_western_clock(st.resolved)
    coerce_num, defer = _known_defer_flags(
        st, ctx, ovr, tz_name, tz_obj, diff_tz, nonstd, strict_keys
    )
    sp: SubjectProfile | None = None
    raw_uoff: str | None = None
    subj_uoff: str | None = None
    foreign_uoff = False
    tw: datetime | None = None
    uses_ctx = False
    proj: datetime | None = None
    clean_inst: datetime | None = None
    for_unamb = False
    if (
        st.is_date_clock
        and st.call.subject is not None
        and _UOFF not in st.call_args
        and st.resolved.get(_UOFF) is not None
    ):
        sp = st.subjects[st.call.subject]
        raw_uoff = sp.birth_utc_offset if isinstance(sp.birth_utc_offset, str) else None
        if raw_uoff is not None:
            tw, uses_ctx, proj, ek = _compute_target_wall(
                st,
                ctx,
                ovr,
                tz_name=tz_name,
                ctx_tz=ctx_tz,
                ctx_loc=ctx_loc,
                diff_tz=diff_tz,
                defer=defer,
                strict_keys=strict_keys,
                coerce_num=coerce_num,
            )
            subj_uoff, foreign_uoff = _classify_known_offset(
                ctx,
                sp,
                raw_uoff,
                ovr,
                tz_name=tz_name,
                tw=tw,
                uses_ctx=uses_ctx,
                defer=defer,
                proj=proj,
                ek=ek,
            )
    if foreign_uoff and st.uoff_allowed():
        if (
            tw is not None
            and (un := _unambiguous_wall_utc_offset(tw, tz_name)) is not None
        ):
            st.resolved[_UOFF] = un
            for_unamb = True
        elif tw is not None:
            svo = _confirmed_subject_wall_offset(
                sp, raw_uoff, tw, tz_name, uses_ctx_clk=uses_ctx, ignore_keys=ovr.keys()
            )
            poff, eff_ci = _resolve_cleanup_offset(
                ctx,
                ovr,
                tw,
                tz_name,
                strict_keys=strict_keys,
                proj_inst=proj,
                sub_valid_off=svo,
            )
            if poff is not None:
                st.resolved[_UOFF], clean_inst = poff, eff_ci
            else:
                st.fallback_uoff(ctx_tz, tz_name)
        else:
            st.fallback_uoff(ctx_tz, tz_name)
    def_uoff = (
        st.resolved.get(_UOFF)
        if not st.ctx_derived_uoff
        and _UOFF not in st.call_args
        and subj_uoff is None
        and st.defaults.get(_UOFF) is not None
        and st.resolved.get(_UOFF) == st.defaults.get(_UOFF)
        else None
    )
    ru = (
        st.call_args.get(_UOFF)
        if _UOFF in st.call_args
        else (subj_uoff if subj_uoff is not None else def_uoff)
    )
    pass_uoff = (
        ru
        if ctx_tz
        and _is_named_iana_zone(ctx_tz)
        and _same_zone(tz_name, ctx_tz)
        and isinstance(ru, str)
        else None
    )
    if defer:
        if st.uoff_allowed() and _UOFF not in st.call_args and subj_uoff is None:
            _reconcile_deferred_clock(
                st,
                ctx,
                ovr,
                sp,
                raw_uoff,
                tz_name,
                nonstd=nonstd,
                diff_tz=diff_tz,
                uses_ctx=uses_ctx,
                clean_inst=clean_inst,
                strict_keys=strict_keys,
                for_unamb=for_unamb,
                ctx_has_exp_off=ctx_has_exp_off,
                foreign_uoff=foreign_uoff,
            )
        return None
    return _apply_direct_clock(
        st,
        ctx,
        ovr,
        tz_obj,
        nonstd=nonstd,
        pass_uoff=pass_uoff,
        strict_keys=strict_keys,
        coerce_num=coerce_num,
        has_ovr=has_ovr,
        foreign_uoff=foreign_uoff,
        ctx_has_exp_off=ctx_has_exp_off,
        subj_uoff=subj_uoff,
    )


def _resolve_context_clock_phase(st: _CallMapCtx) -> str | None:
    ctx = st.context
    if ctx is None or ctx._resolved_instant is None:
        return None
    bf = st.pol.context_clock_basis_field
    basis = (st.call_args.get(bf) or st.defaults.get(bf)) if bf else None
    if isinstance(basis, str) and basis in st.pol.solar_clock_bases:
        return None
    ovr = {
        c: st.call_args[f"analysis_{c}"]
        for c in _CLK_PARTS
        if st.call_args.get(f"analysis_{c}") is not None
    }
    has_np = any(
        k in st.call_args
        for k in ("analysis_date", "analysis_time", "analysis_datetime", "analysis_age")
    )
    eff_ctx = st.allowed_ctx if st.allowed_ctx is not None else st.mf
    sub_unk = (
        st.is_date_clock
        and st.call.subject is not None
        and (
            st.subjects[st.call.subject].birth_time_unknown is True
            or st.subjects[st.call.subject].birth_time_window is not None
        )
    )
    if sub_unk and st.call.subject is not None:
        sp = st.subjects[st.call.subject]
        miss_d = any(
            (fn := f"analysis_{p}") in st.mf
            and fn not in st.call_args
            and st.allows(fn)
            for p in _YMD
        )
        opt_ok = all(
            f"analysis_{p}" not in st.mf
            or not st.mf[f"analysis_{p}"].is_required()
            or st.call_args.get(f"analysis_{p}") is not None
            for p in ("minute", "second")
        )
        cached, cached_ed = (
            _resolve_unknown_subject_date_phase(st, ctx, sp, ovr)
            if not has_np
            and st.defaults.get("analysis_age") is None
            and "analysis_year" in st.mf
            and "analysis_datetime" not in st.mf
            and st.call_args.get("analysis_hour") is not None
            and opt_ok
            and miss_d
            else (False, None)
        )
        if st.uoff_allowed() and _UOFF not in st.call_args:
            _reconcile_unknown_subject_offset_phase(st, ctx, sp, ovr, cached, cached_ed)
        return None
    if (
        has_np
        or st.defaults.get("analysis_age") is not None
        or "analysis_year" not in st.mf
        or "analysis_datetime" in st.mf
        or (
            st.call_args.get("analysis_year") is not None
            and not any(f"analysis_{k}" in eff_ctx for k in ("month", "day", "hour"))
        )
    ):
        return None
    return _reconcile_known_subject_clock_phase(
        st, ctx, ovr, has_ovr=bool(ovr) or has_np
    )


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
    mf = spec.request_model.model_fields
    ca = explicit_arguments if explicit_arguments is not None else call.arguments
    st = _CallMapCtx(
        spec=spec,
        call=call,
        subjects=subjects,
        defaults=defaults,
        context=context,
        call_args=ca,
        resolved={k: deepcopy(v) for k, v in defaults.items() if k in mf},
        out_meta=out_meta,
    )
    _map_context_phase(st)
    _map_subject_phase(st)
    _reconcile_location_phase(st)
    _reconcile_clock_overrides_phase(st)
    return st.resolved, _resolve_context_clock_phase(st)


def _resolve_effective_subject_fields(
    pol: BatchInputPolicy,
    mf: Mapping[str, FieldInfo],
    ca: Mapping[str, object],
    defaults: Mapping[str, object] | None = None,
) -> dict[str, FieldInfo]:
    out = dict(mf)
    for ff in pol.conditional_subject_fields:
        fb = (
            defaults.get(ff.arg_name, ff.default_value)
            if defaults is not None
            else ff.default_value
        )
        if ca.get(ff.arg_name, fb) != ff.when_not_equals:
            out = {k: v for k, v in out.items() if k in ff.allowed_fields}
    return out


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
