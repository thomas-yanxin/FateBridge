"""Shared DST-safe, true-solar-time and solar-term aware Eastern window resolution."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import cast

from pydantic import JsonValue

from fatebridge.core.almanac import BAZI_MONTH_START_TERMS, get_solar_terms_for_year
from fatebridge.core.solar_time import normalize_birth_time
from fatebridge.utils.birth_input import PersonInfo
from fatebridge.utils.birth_time_window import (
    _SHICHEN_SLICES,
    ShichenCandidate,
    parse_hhmm_minutes,
    shichen_candidates_for_window,
)
from fatebridge.utils.civil_clock import local_interval_preimages, resolve_civil_clock
from fatebridge.utils.errors import LocalClockError
from fatebridge.utils.places import DEFAULT_BIRTH_TIMEZONE, resolve_birth_place_context
from fatebridge.utils.timezones import (
    format_utc_offset,
    is_unspecified_local_time,
    local_clock_instants,
    parse_timezone_name,
    validate_local_clock,
)


@dataclass(frozen=True)
class EasternWindowResolution:
    candidates: list[ShichenCandidate]
    is_single_invariant: bool
    crosses_solar_term: bool
    solar_term_names: tuple[str, ...]


def window_counts(candidates: Sequence[Mapping[str, object]]) -> dict[str, int]:
    slots = {(c.get("effective_date"), c["shichen"]) for c in candidates}
    return {"shichen_count": len(slots), "candidate_count": len(candidates)}


def candidate_clock_fields(cand: Mapping[str, object]) -> dict[str, JsonValue]:
    return {
        key: cast(JsonValue, cand[key])
        for key in (
            "slot_id",
            "shichen",
            "time_range",
            "overlap_range",
            "effective_date",
            "civil_samples",
        )
        if key in cand
    }


def _resolve_tz_name(person: PersonInfo) -> str:
    if isinstance(person.birth_timezone, str) and person.birth_timezone.strip():
        return person.birth_timezone.strip()
    place_ctx = resolve_birth_place_context(person.birth_place)
    return place_ctx.timezone or DEFAULT_BIRTH_TIMEZONE


def _resolve_minute_on_date(
    year: int,
    month: int,
    day: int,
    minute_of_day: int,
    tz_name: str,
    *,
    explicit_offset: str | None = None,
    prefer_fold: int = 0,
) -> datetime | None:
    hour, minute = divmod(minute_of_day, 60)
    wall = datetime(year, month, day, hour, minute, 0)
    try:
        return resolve_civil_clock(
            wall,
            tz_name,
            explicit_offset=explicit_offset,
            offset_field="birth_utc_offset",
            timezone_field="birth_timezone",
        )
    except LocalClockError as exc:
        if exc.code == "ambiguous_local_time" and explicit_offset is None:
            zone = parse_timezone_name(tz_name, issue_path="birth_timezone")
            candidate = wall.replace(tzinfo=zone, fold=prefer_fold)
            if not is_unspecified_local_time(candidate):
                validate_local_clock(candidate, allow_ambiguous=True)
                return candidate
        return None


def _require_int(value: object, field: str) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raise TypeError(f"Expected int for {field}, got {type(value).__name__}")


def _pick_dst_safe_slot(
    year: int,
    month: int,
    day: int,
    tz_name: str,
    cand: ShichenCandidate,
    *,
    explicit_offset: str | None = None,
) -> ShichenCandidate | None:
    rep_min = _require_int(
        cand["representative_hour"], "representative_hour"
    ) * 60 + _require_int(cand["representative_minute"], "representative_minute")
    ov_parts = str(cand["overlap_range"]).split("-")
    ov_start = parse_hhmm_minutes(ov_parts[0])
    ov_end = parse_hhmm_minutes(ov_parts[1])

    dt = _resolve_minute_on_date(
        year, month, day, rep_min, tz_name, explicit_offset=explicit_offset
    )
    if dt is None:
        for delta in range(1, max(rep_min - ov_start, ov_end - rep_min) + 1):
            for probe_min in (rep_min - delta, rep_min + delta):
                if ov_start <= probe_min <= ov_end:
                    dt = _resolve_minute_on_date(
                        year,
                        month,
                        day,
                        probe_min,
                        tz_name,
                        explicit_offset=explicit_offset,
                    )
                    if dt is not None:
                        break
            if dt is not None:
                break
    if dt is None:
        return None
    off = dt.utcoffset()
    offset_str = format_utc_offset(off) if off is not None else explicit_offset
    updated: ShichenCandidate = {
        "slot_id": cand["slot_id"],
        "shichen": cand["shichen"],
        "branch_en": cand["branch_en"],
        "time_range": cand["time_range"],
        "overlap_range": cand["overlap_range"],
        "representative_hour": dt.hour,
        "representative_minute": dt.minute,
        "is_late_zi": cand["is_late_zi"],
        "birth_utc_offset": offset_str,
    }
    return updated


def _resolve_dst_safe_shichen_candidates(
    person: PersonInfo,
    start_hm: str,
    end_hm: str,
    *,
    birth_utc_offset: str | None = None,
) -> list[ShichenCandidate]:
    """Filter shichen candidates to physically existing DST-safe instants with explicit offsets."""
    tz_name = _resolve_tz_name(person)
    raw_cands = shichen_candidates_for_window(start_hm, end_hm)
    safe: list[ShichenCandidate] = []
    for cand in raw_cands:
        resolved = _pick_dst_safe_slot(
            person.birth_year,
            person.birth_month,
            person.birth_day,
            tz_name,
            cand,
            explicit_offset=birth_utc_offset,
        )
        if resolved is not None:
            safe.append(resolved)
    if not safe:
        start_min = parse_hhmm_minutes(start_hm)
        sh, sm = divmod(start_min, 60)
        resolve_civil_clock(
            datetime(
                person.birth_year, person.birth_month, person.birth_day, sh, sm, 0
            ),
            tz_name,
            explicit_offset=birth_utc_offset,
            offset_field="birth_utc_offset",
            timezone_field="birth_timezone",
        )
    return safe


def _solar_slice_for_dt(moment: datetime) -> tuple[str, str, str, int, int]:
    total_min = moment.hour * 60 + moment.minute
    for slot_id, label, _branch_en, slot_start, slot_end, _late in _SHICHEN_SLICES:
        if slot_start <= total_min <= slot_end:
            return (
                slot_id,
                label,
                f"{slot_start // 60:02d}:{slot_start % 60:02d}-{slot_end // 60:02d}:{slot_end % 60:02d}",
                slot_start,
                slot_end,
            )
    raise AssertionError(f"Unreachable minute of day: {total_min}")


def eastern_window_utc_spans(
    year: int,
    month: int,
    day: int,
    start_hm: str,
    end_hm: str,
    tz_name: str,
    *,
    explicit_offset: str | None = None,
) -> list[tuple[datetime, datetime, bool]]:
    """Return sorted UTC spans covering an Eastern HH:MM window.

    Returns tuples ``(start_utc, end_utc_exclusive_or_point, is_point)``:
    - When ``start_hm == end_hm``, returns degenerate point spans ``(t, t, True)``
      at ``HH:MM:00`` for each valid DST fold matching ``explicit_offset``.
    - When ``start_hm < end_hm``, returns half-open UTC preimages covering the
      inclusive minute range ``[start_hm:00, (end_hm + 1 min):00)`` so ``end_hm:59``
      and intra-minute solar terms inside ``end_hm`` are always included.
    """
    start_min = parse_hhmm_minutes(start_hm)
    end_min = parse_hhmm_minutes(end_hm)
    zone = parse_timezone_name(tz_name, issue_path="birth_timezone")
    expected_td: timedelta | None = None
    if explicit_offset is not None:
        sample = _resolve_minute_on_date(
            year, month, day, start_min, tz_name, explicit_offset=explicit_offset
        )
        if sample is not None:
            expected_td = sample.utcoffset()
        else:
            norm = "+00:00" if explicit_offset == "Z" else explicit_offset
            try:
                expected_td = datetime.fromisoformat(
                    f"2000-01-01T00:00:00{norm}"
                ).utcoffset()
            except ValueError:
                expected_td = None

    if start_min == end_min:
        sh, sm = divmod(start_min, 60)
        wall = datetime(year, month, day, sh, sm, 0)
        pts: list[tuple[datetime, datetime, bool]] = []
        for inst in local_clock_instants(wall, zone):
            if expected_td is not None and inst.utcoffset() != expected_td:
                continue
            u = inst.astimezone(timezone.utc)
            pts.append((u, u, True))
        pts.sort(key=lambda item: item[0])
        return pts

    sh, sm = divmod(start_min, 60)
    win_start_naive = datetime(year, month, day, sh, sm, 0)
    end_excl_naive = datetime(year, month, day, 0, 0, 0) + timedelta(
        minutes=end_min + 1
    )
    preimages = local_interval_preimages(win_start_naive, end_excl_naive, zone)
    spans: list[tuple[datetime, datetime, bool]] = []
    for utc_start, utc_end in preimages:
        s_dt = utc_start.as_datetime()
        e_dt = utc_end.as_datetime()
        if s_dt is None or e_dt is None or e_dt <= s_dt:
            continue
        s_utc = s_dt.astimezone(timezone.utc)
        e_utc = e_dt.astimezone(timezone.utc)
        if expected_td is not None:
            if s_utc.astimezone(zone).utcoffset() != expected_td:
                cur = s_utc
                sub_start: datetime | None = None
                while cur < e_utc:
                    nxt = min(e_utc, cur + timedelta(minutes=1))
                    if cur.astimezone(zone).utcoffset() == expected_td:
                        if sub_start is None:
                            sub_start = cur
                    elif sub_start is not None:
                        spans.append((sub_start, cur, False))
                        sub_start = None
                    cur = nxt
                if sub_start is not None:
                    spans.append((sub_start, e_utc, False))
                continue
        spans.append((s_utc, e_utc, False))
    spans.sort(key=lambda item: item[0])
    return spans


def _solar_terms_in_utc_span(
    start_utc: datetime,
    end_utc: datetime,
    tz_name: str,
    names: Collection[str],
    *,
    end_exclusive: bool = False,
) -> list[tuple[str, datetime]]:
    if end_utc <= start_utc:
        return []
    hits: list[tuple[str, datetime]] = []
    years = {start_utc.year - 1, start_utc.year, start_utc.year + 1, end_utc.year}
    for y in sorted(years):
        for term in get_solar_terms_for_year(y, tz_name):
            if term.name not in names:
                continue
            term_utc = term.calendar.utc.as_datetime()
            if term_utc is None:
                continue
            in_span = (
                (start_utc < term_utc < end_utc)
                if end_exclusive
                else (start_utc < term_utc <= end_utc)
            )
            if in_span:
                hits.append((term.name, term_utc))
    hits.sort(key=lambda item: item[1])
    return hits


def _probe_person_at(
    person: PersonInfo,
    local_dt: datetime,
    *,
    explicit_offset: str | None = None,
) -> PersonInfo:
    off = local_dt.utcoffset()
    offset_str = format_utc_offset(off) if off is not None else explicit_offset
    return person.model_copy(
        update={
            "birth_year": local_dt.year,
            "birth_month": local_dt.month,
            "birth_day": local_dt.day,
            "birth_hour": local_dt.hour,
            "birth_minute": local_dt.minute,
            "birth_second": local_dt.second if local_dt.second else None,
            "birth_time_unknown": False,
            "birth_utc_offset": offset_str,
        }
    )


_SliceInfo = tuple[str, str, str, int, int]
_GroupKey = tuple[date, str, int, timedelta | None]
_GroupItems = list[tuple[datetime, datetime, _SliceInfo]]


def _collect_span_solar_terms(
    spans: Sequence[tuple[datetime, datetime, bool]],
    tz_name: str,
    boundary_terms: Collection[str],
    *,
    is_point: bool,
) -> list[tuple[str, datetime]]:
    if not boundary_terms or is_point:
        return []
    term_hits: list[tuple[str, datetime]] = []
    seen_terms: set[tuple[str, datetime]] = set()
    for sp_start, sp_end, sp_point in spans:
        if sp_point:
            continue
        for hit in _solar_terms_in_utc_span(
            sp_start, sp_end, tz_name, boundary_terms, end_exclusive=True
        ):
            if hit not in seen_terms:
                seen_terms.add(hit)
                term_hits.append(hit)
    term_hits.sort(key=lambda item: item[1])
    return term_hits


def _probe_spans_and_group(
    spans: Sequence[tuple[datetime, datetime, bool]],
    zone: tzinfo,
    person: PersonInfo,
    term_hits: Sequence[tuple[str, datetime]],
    *,
    birth_utc_offset: str | None,
    preserve_civil_offset: bool,
) -> dict[_GroupKey, _GroupItems]:
    by_utc: dict[datetime, tuple[datetime, _GroupKey, datetime, _SliceInfo]] = {}

    def _record_probe(dt_utc: datetime) -> _GroupKey:
        dt_utc_norm = dt_utc.astimezone(timezone.utc)
        existing = by_utc.get(dt_utc_norm)
        if existing is not None:
            return existing[1]
        local_dt = dt_utc_norm.astimezone(zone)
        p_probe = _probe_person_at(person, local_dt, explicit_offset=birth_utc_offset)
        nbt = normalize_birth_time(p_probe, birth_utc_offset=p_probe.birth_utc_offset)
        sol_dt = nbt.corrected_datetime
        sl = _solar_slice_for_dt(sol_dt)
        term_regime = sum(1 for _, tutc in term_hits if dt_utc_norm >= tutc)
        offset = local_dt.utcoffset() if preserve_civil_offset else None
        gkey: _GroupKey = (sol_dt.date(), sl[0], term_regime, offset)
        by_utc[dt_utc_norm] = (local_dt, gkey, sol_dt, sl)
        return gkey

    for sp_start, sp_end, sp_point in spans:
        if sp_point:
            _record_probe(sp_start)
            continue
        last_closed = sp_end - timedelta(seconds=1)
        coarse_pts: list[datetime] = [sp_start]
        cur = sp_start + timedelta(minutes=10)
        while cur < last_closed:
            coarse_pts.append(cur)
            cur += timedelta(minutes=10)
        coarse_pts.append(last_closed)
        prev_pt = coarse_pts[0]
        prev_key = _record_probe(prev_pt)
        for nxt_pt in coarse_pts[1:]:
            nxt_key = _record_probe(nxt_pt)
            if nxt_key != prev_key:
                step = prev_pt.replace(second=0, microsecond=0) + timedelta(minutes=1)
                limit = nxt_pt.replace(second=0, microsecond=0)
                while step <= limit:
                    if sp_start <= step <= last_closed:
                        _record_probe(step)
                    step += timedelta(minutes=1)
            prev_pt, prev_key = nxt_pt, nxt_key

        for _, term_utc in term_hits:
            if sp_start < term_utc < sp_end:
                pre_term = term_utc - timedelta(seconds=1)
                if pre_term >= sp_start:
                    _record_probe(pre_term)
                _record_probe(term_utc)
                post_term = term_utc + timedelta(seconds=1)
                if post_term < sp_end:
                    _record_probe(post_term)

    groups: dict[_GroupKey, _GroupItems] = {}
    for dt_utc in sorted(by_utc):
        dt, gkey, sol_dt, sl = by_utc[dt_utc]
        groups.setdefault(gkey, []).append((dt, sol_dt, sl))
    return groups


def _format_grouped_candidates(
    groups: Mapping[_GroupKey, _GroupItems],
    birth_date_obj: date,
    birth_utc_offset: str | None,
    branch_en_by_slot: Mapping[str, str],
) -> list[ShichenCandidate]:
    slot_dates: dict[str, set[date]] = {}
    slot_regimes: dict[str, set[int]] = {}
    slot_offsets: dict[str, set[timedelta | None]] = {}
    slot_occurrences: dict[str, int] = {}
    for _sol_date, _slot_id, _regime, _offset in groups:
        slot_occurrences[_slot_id] = slot_occurrences.get(_slot_id, 0) + 1
        slot_dates.setdefault(_slot_id, set()).add(_sol_date)
        slot_regimes.setdefault(_slot_id, set()).add(_regime)
        slot_offsets.setdefault(_slot_id, set()).add(_offset)

    resolved_cands: list[ShichenCandidate] = []
    for (_sol_date, _slot_id, _regime, _offset), items in groups.items():
        mid_dt, _, sl = items[len(items) // 2]
        first_sol, last_sol = items[0][1], items[-1][1]
        off = mid_dt.utcoffset()
        off_str = format_utc_offset(off) if off is not None else birth_utc_offset
        if slot_occurrences.get(_slot_id, 0) <= 1:
            slot_id = sl[0]
        else:
            parts = [sl[0]]
            if len(slot_dates.get(_slot_id, set())) > 1:
                parts.append(f"d{(_sol_date - birth_date_obj).days:+d}")
            if len(slot_regimes.get(_slot_id, set())) > 1 or len(parts) == 1:
                parts.append(str(_regime))
            if len(slot_offsets[_slot_id]) > 1 and _offset is not None:
                parts.append(format_utc_offset(_offset))
            slot_id = "_".join(parts)
        resolved_cands.append(
            {
                "slot_id": slot_id,
                "shichen": sl[1],
                "branch_en": branch_en_by_slot.get(sl[0]),
                "time_range": sl[2],
                "overlap_range": f"{first_sol.strftime('%H:%M')}-{last_sol.strftime('%H:%M')}",
                "effective_date": _sol_date.isoformat(),
                "civil_samples": [items[0][0].isoformat(), items[-1][0].isoformat()],
                "representative_hour": mid_dt.hour,
                "representative_minute": mid_dt.minute,
                "representative_second": mid_dt.second,
                "birth_utc_offset": off_str,
                "is_late_zi": sl[0] == "late_zi",
            }
        )
    return resolved_cands


def resolve_eastern_birth_time_window(
    person: PersonInfo,
    birth_time_window: Sequence[str],
    *,
    birth_utc_offset: str | None = None,
    boundary_terms: Collection[str] = BAZI_MONTH_START_TERMS,
    preserve_civil_offset: bool = False,
) -> EasternWindowResolution:
    """Resolve an Eastern birth_time_window with DST, true solar time, and solar-term honesty."""
    start_hm, end_hm = birth_time_window[0], birth_time_window[1]
    tz_name = _resolve_tz_name(person)
    zone = parse_timezone_name(tz_name, issue_path="birth_timezone")
    safe_cands = _resolve_dst_safe_shichen_candidates(
        person, start_hm, end_hm, birth_utc_offset=birth_utc_offset
    )
    spans = eastern_window_utc_spans(
        person.birth_year,
        person.birth_month,
        person.birth_day,
        start_hm,
        end_hm,
        tz_name,
        explicit_offset=birth_utc_offset,
    )
    if not spans:
        return EasternWindowResolution(
            candidates=safe_cands,
            is_single_invariant=len(safe_cands) == 1,
            crosses_solar_term=False,
            solar_term_names=(),
        )

    start_utc = spans[0][0]
    end_span_utc, is_point = spans[-1][1], spans[0][2] and len(spans) == 1
    end_utc_closed = end_span_utc if is_point else (end_span_utc - timedelta(seconds=1))
    start_dt = start_utc.astimezone(zone)
    end_dt = end_utc_closed.astimezone(zone)
    term_hits = _collect_span_solar_terms(
        spans, tz_name, boundary_terms, is_point=is_point
    )
    spans_offset_change = (
        preserve_civil_offset and start_dt.utcoffset() != end_dt.utcoffset()
    )
    if (
        len(safe_cands) > 1
        and not term_hits
        and not person.use_true_solar_time
        and not spans_offset_change
    ):
        return EasternWindowResolution(
            candidates=safe_cands,
            is_single_invariant=False,
            crosses_solar_term=False,
            solar_term_names=(),
        )

    only_cand: ShichenCandidate = {
        "slot_id": safe_cands[0]["slot_id"],
        "shichen": safe_cands[0]["shichen"],
        "branch_en": safe_cands[0]["branch_en"],
        "time_range": safe_cands[0]["time_range"],
        "overlap_range": safe_cands[0]["overlap_range"],
        "representative_hour": safe_cands[0]["representative_hour"],
        "representative_minute": safe_cands[0]["representative_minute"],
        "is_late_zi": safe_cands[0]["is_late_zi"],
    }
    if "birth_utc_offset" in safe_cands[0]:
        only_cand["birth_utc_offset"] = safe_cands[0]["birth_utc_offset"]
    branch_en_by_slot = {row[0]: row[2] for row in _SHICHEN_SLICES}
    start_probe = _probe_person_at(person, start_dt, explicit_offset=birth_utc_offset)
    end_probe = _probe_person_at(person, end_dt, explicit_offset=birth_utc_offset)
    nbt_start = normalize_birth_time(
        start_probe, birth_utc_offset=start_probe.birth_utc_offset
    )
    nbt_end = normalize_birth_time(
        end_probe, birth_utc_offset=end_probe.birth_utc_offset
    )
    solar_start, solar_end = nbt_start.corrected_datetime, nbt_end.corrected_datetime
    s_slice_start = _solar_slice_for_dt(solar_start)
    s_slice_end = _solar_slice_for_dt(solar_end)
    solar_spans_multiple = (len(safe_cands) > 1) or (
        nbt_start.applied
        and (
            solar_start.date() != solar_end.date() or s_slice_start[0] != s_slice_end[0]
        )
    )
    if not solar_spans_multiple and not term_hits and not spans_offset_change:
        if nbt_start.applied:
            only_cand["slot_id"] = s_slice_start[0]
            only_cand["shichen"] = s_slice_start[1]
            only_cand["branch_en"] = branch_en_by_slot.get(s_slice_start[0])
            only_cand["time_range"] = s_slice_start[2]
        return EasternWindowResolution(
            candidates=[only_cand],
            is_single_invariant=True,
            crosses_solar_term=False,
            solar_term_names=(),
        )

    groups = _probe_spans_and_group(
        spans,
        zone,
        person,
        term_hits,
        birth_utc_offset=birth_utc_offset,
        preserve_civil_offset=preserve_civil_offset,
    )
    birth_date_obj = date(person.birth_year, person.birth_month, person.birth_day)
    resolved_cands = _format_grouped_candidates(
        groups, birth_date_obj, birth_utc_offset, branch_en_by_slot
    )
    return EasternWindowResolution(
        candidates=resolved_cands,
        is_single_invariant=len(resolved_cands) == 1 and not term_hits,
        crosses_solar_term=bool(term_hits),
        solar_term_names=tuple(name for name, _ in term_hits),
    )


def apply_candidate_clock(
    person: PersonInfo,
    cand: Mapping[str, object],
    *,
    fallback_offset: str | None = None,
) -> PersonInfo:
    """Return a PersonInfo updated with a resolved candidate's civil clock and offset."""
    cand_offset = cand.get("birth_utc_offset")
    eff_offset = cand_offset if isinstance(cand_offset, str) else fallback_offset
    rep_sec_raw = cand.get("representative_second")
    rep_sec = (
        int(rep_sec_raw)
        if isinstance(rep_sec_raw, (int, float))
        and not isinstance(rep_sec_raw, bool)
        and int(rep_sec_raw) != 0
        else None
    )
    return person.model_copy(
        update={
            "birth_hour": _require_int(
                cand["representative_hour"], "representative_hour"
            ),
            "birth_minute": _require_int(
                cand["representative_minute"], "representative_minute"
            ),
            "birth_second": rep_sec,
            "birth_time_unknown": False,
            "birth_utc_offset": eff_offset,
        }
    )
