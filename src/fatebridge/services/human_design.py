"""Shared Human Design service orchestration."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, TypedDict, cast

from fatebridge.core.astro import runtime
from fatebridge.core.astro.time_scales import ephemeris_time
from fatebridge.core.human_design.cycles import calculate_cycle_context, cycle_summary
from fatebridge.core.human_design.depth import depth_evidence
from fatebridge.core.human_design.mechanics import (
    BODY_IDS,
    GATE_41_START_DEGREES,
    composite_bodygraph,
    positions_at_tt,
    transit_overlay,
)
from fatebridge.core.human_design.sensitivity import (
    assess_birth_interval,
    unassessed_interval,
)
from fatebridge.core.human_design.time import (
    chart_at,
    chart_at_tt,
    resolve_birth_clock,
)
from fatebridge.core.requests.human_design import HumanDesignPartner
from fatebridge.utils.birth_time_window import parse_hhmm_minutes, sample_window_times
from fatebridge.utils.civil_clock import (
    local_interval_preimages,
    parse_explicit_utc_offset,
    resolve_civil_day_probes,
)
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.places import resolve_place_location
from fatebridge.utils.timezones import parse_timezone_name


def _resolve_timezone(
    birth_timezone: str | None,
    birth_place: str | None,
    *,
    place_field: str = "birth_place",
    tz_label: str = "birth_timezone",
) -> str:
    if isinstance(birth_timezone, str) and birth_timezone.strip():
        return birth_timezone
    if isinstance(birth_place, str) and birth_place.strip():
        resolved = resolve_place_location(birth_place, place_field=place_field)
        if resolved.timezone is not None:
            return resolved.timezone
    raise ParameterError(
        f"必须提供 {tz_label}（IANA 时区或 UTC 偏移），或提供支持的 {place_field} 自动解析时区",
        [
            {
                "path": tz_label,
                "code": "missing_required_parameter",
                "constraints": {"required_any_of": [tz_label, place_field]},
            }
        ],
    )


def _single_chart(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_minute: int = 0,
    birth_timezone: str,
    birth_utc_offset: str | None = None,
    birth_second: int = 0,
    node_mode: str = "true",
    require_swiss_files: bool = False,
) -> tuple[Any, dict[str, Any]]:
    clock = resolve_birth_clock(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
    )
    if clock.leap_second:
        assert clock.jd_tt is not None
        chart = chart_at_tt(
            clock.jd_tt, node_mode, require_swiss_files=require_swiss_files
        )
        chart["birth_clock_evidence"] = clock.evidence
        chart["birth_utc"] = clock.utc_label
        chart["time_scales"]["personality"].update(
            utc_is_leap_second=True, utc_label_status="inserted_UTC_leap_second"
        )
        chart["design_solver"]["civil_elapsed_days"] = None
    else:
        chart = chart_at(
            clock.utc_anchor, node_mode, require_swiss_files=require_swiss_files
        )
    return clock, chart


class _HDCenterEntry(TypedDict):
    status: str
    activated_gates: list[int]


class _HDBodygraphEntry(TypedDict):
    type: str
    subtype: str | None
    authority: str
    definition: dict[str, object]
    centers: dict[str, _HDCenterEntry]
    channels: list[dict[str, object]]
    activated_gates: list[int]


class _HDChartSample(TypedDict):
    bodygraph: _HDBodygraphEntry
    profile: str
    incarnation_cross: dict[str, object]
    activations: dict[str, list[dict[str, object]]]


def _calculate_unknown_birth_time_human_design(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    resolved_timezone: str,
    birth_utc_offset: str | None,
    name: str | None,
    node_mode: str,
    ephemeris_policy: Literal["auto", "require_data_files"],
    require_swiss_files: bool,
    probe_times: Sequence[tuple[int, int, int]] | None = None,
    birth_time_window: list[str] | None = None,
) -> dict[str, object]:
    sample_clocks = (
        list(probe_times)
        if probe_times is not None
        else [
            *((mins // 60, mins % 60, 0) for mins in range(0, 24 * 60, 30)),
            (23, 59, 59),
        ]
    )
    zone_obj = parse_timezone_name(resolved_timezone, issue_path="birth_timezone")
    if birth_time_window is not None:
        w_start_h, w_start_m = divmod(parse_hhmm_minutes(birth_time_window[0]), 60)
        w_end_h, w_end_m = divmod(parse_hhmm_minutes(birth_time_window[1]), 60)
        start_wall = datetime(birth_year, birth_month, birth_day, w_start_h, w_start_m)
        end_excl_wall = datetime(
            birth_year, birth_month, birth_day, w_end_h, w_end_m
        ) + timedelta(minutes=1)
    else:
        start_wall = datetime(birth_year, birth_month, birth_day, 0, 0, 0)
        end_excl_wall = start_wall + timedelta(days=1)
    connected_spans: list[tuple[datetime, datetime]] = []
    for s_cal, e_cal in local_interval_preimages(start_wall, end_excl_wall, zone_obj):
        s_dt = s_cal.as_datetime()
        e_dt = e_cal.as_datetime()
        if s_dt is not None and e_dt is not None:
            connected_spans.append((s_dt, e_dt))

    probes = resolve_civil_day_probes(
        birth_year,
        birth_month,
        birth_day,
        resolved_timezone,
        sample_clocks,
        explicit_offset=birth_utc_offset,
    )
    chart_by_utc: dict[datetime, _HDChartSample] = {}
    ordered_utcs: list[datetime] = []
    seed_utcs: list[datetime] = [
        local_dt.astimezone(timezone.utc) for _, local_dt in probes
    ]
    expected_offset = (
        parse_explicit_utc_offset(birth_utc_offset, "birth_utc_offset")
        if birth_utc_offset is not None
        else None
    )
    if birth_time_window is not None:
        # Ensure DST spring-forward windows sample the valid preimage start and grid.
        span_step = timedelta(
            seconds=(
                1800
                if (end_excl_wall - start_wall).total_seconds() > 12 * 3600
                else 900
            )
        )
        for s_dt, e_dt in connected_spans:
            last_valid = e_dt - timedelta(minutes=1)
            if last_valid < s_dt:
                continue
            local_step = (
                min(span_step, max(timedelta(minutes=2), (last_valid - s_dt) / 4))
                if last_valid > s_dt
                else span_step
            )
            cur = s_dt
            while cur <= last_valid:
                if (
                    expected_offset is None
                    or cur.astimezone(zone_obj).utcoffset() == expected_offset
                ):
                    seed_utcs.append(cur)
                cur += local_step
            if expected_offset is None or (
                last_valid.astimezone(zone_obj).utcoffset() == expected_offset
            ):
                seed_utcs.append(last_valid)
    for utc_dt in sorted(set(seed_utcs)):
        if utc_dt in chart_by_utc:
            continue
        ordered_utcs.append(utc_dt)
        chart_by_utc[utc_dt] = cast(
            _HDChartSample,
            chart_at(utc_dt, node_mode, require_swiss_files=require_swiss_files),
        )

    # Adaptively bisect adjacent samples only when both endpoints lie inside the
    # same connected civil-clock preimage interval (never crossing DST folds).
    sorted_initial = sorted(ordered_utcs)
    pending: list[tuple[datetime, datetime, int]] = []
    for i in range(len(sorted_initial) - 1):
        t0, t1 = sorted_initial[i], sorted_initial[i + 1]
        if any(s_dt <= t0 and t1 <= e_dt for s_dt, e_dt in connected_spans):
            pending.append((t0, t1, 0))
    while pending:
        t0, t1, depth = pending.pop()
        if depth >= 4 or (t1 - t0).total_seconds() <= 120.0:
            continue
        g0 = set(chart_by_utc[t0]["bodygraph"]["activated_gates"])
        g1 = set(chart_by_utc[t1]["bodygraph"]["activated_gates"])
        if g0 == g1:
            continue
        mid = t0 + (t1 - t0) / 2
        if (
            expected_offset is not None
            and mid.astimezone(zone_obj).utcoffset() != expected_offset
        ):
            continue
        if mid not in chart_by_utc:
            chart_by_utc[mid] = cast(
                _HDChartSample,
                chart_at(mid, node_mode, require_swiss_files=require_swiss_files),
            )
            pending.append((t0, mid, depth + 1))
            pending.append((mid, t1, depth + 1))

    sample_charts: list[_HDChartSample] = [
        chart_by_utc[ts] for ts in sorted(chart_by_utc)
    ]

    gate_sets = [set(c["bodygraph"]["activated_gates"]) for c in sample_charts]
    invariant_gates = sorted(set.intersection(*gate_sets))
    all_gates = sorted(set.union(*gate_sets))
    invariant_gate_set = set(invariant_gates)

    channel_sets = [
        {str(ch["id"]) for ch in c["bodygraph"]["channels"]} for c in sample_charts
    ]
    invariant_channel_ids_set = set.intersection(*channel_sets)
    first_channels = sample_charts[0]["bodygraph"]["channels"]
    invariant_channels = [
        str(ch["id"])
        for ch in first_channels
        if str(ch["id"]) in invariant_channel_ids_set
    ]
    invariant_channel_objs = [
        ch for ch in first_channels if str(ch["id"]) in invariant_channel_ids_set
    ]

    center_names = list(sample_charts[0]["bodygraph"]["centers"].keys())
    invariant_centers: dict[str, str] = {}
    time_varying_centers: list[str] = []
    centers_out: dict[str, dict[str, object]] = {}
    for center_name in center_names:
        statuses = {
            str(c["bodygraph"]["centers"][center_name]["status"]) for c in sample_charts
        }
        center_gates = sorted(
            set.intersection(
                *(
                    set(c["bodygraph"]["centers"][center_name]["activated_gates"])
                    for c in sample_charts
                )
            )
        )
        if len(statuses) == 1:
            only_status = next(iter(statuses))
            invariant_centers[center_name] = only_status
            centers_out[center_name] = {
                "status": only_status,
                "activated_gates": center_gates,
            }
        else:
            time_varying_centers.append(center_name)
            centers_out[center_name] = {
                "status": "time_sensitive",
                "activated_gates": center_gates,
            }

    type_candidates: list[str] = []
    authority_candidates: list[str] = []
    profile_candidates: list[str] = []
    subtype_candidates: list[str | None] = []
    definition_candidates: list[str] = []
    cross_sigs: list[tuple[tuple[int, ...], str | None]] = []
    for c in sample_charts:
        bg = c["bodygraph"]
        t = str(bg["type"])
        if t not in type_candidates:
            type_candidates.append(t)
        auth = str(bg["authority"])
        if auth not in authority_candidates:
            authority_candidates.append(auth)
        sub = bg.get("subtype")
        sub_val = str(sub) if sub is not None else None
        if sub_val not in subtype_candidates:
            subtype_candidates.append(sub_val)
        defn = str(bg["definition"]["kind"])
        if defn not in definition_candidates:
            definition_candidates.append(defn)
        prof = str(c["profile"])
        if prof not in profile_candidates:
            profile_candidates.append(prof)
        cross = c["incarnation_cross"]
        raw_gates = cross["gates"]
        assert isinstance(raw_gates, list)
        raw_angle = cross.get("angle")
        sig = (
            tuple(int(g) for g in raw_gates),
            str(raw_angle) if raw_angle is not None else None,
        )
        if sig not in cross_sigs:
            cross_sigs.append(sig)

    invariant_profile = profile_candidates[0] if len(profile_candidates) == 1 else None
    invariant_cross = (
        sample_charts[0]["incarnation_cross"] if len(cross_sigs) == 1 else None
    )
    unavailable_fields = [
        "birth_utc",
        "design_utc",
        "design_solver",
        "time_scales",
        "activations",
        "variables",
        "depth_evidence",
    ]
    if invariant_profile is None:
        unavailable_fields.append("profile")
    if len(type_candidates) > 1:
        unavailable_fields.append("bodygraph.type")
    if len(subtype_candidates) > 1:
        unavailable_fields.append("bodygraph.subtype")
    if len(authority_candidates) > 1:
        unavailable_fields.append("bodygraph.authority")
    if invariant_cross is None:
        unavailable_fields.append("incarnation_cross")
    if len(all_gates) > len(invariant_gates):
        unavailable_fields.append("time_varying_gates")
    if set.union(*channel_sets) != invariant_channel_ids_set:
        unavailable_fields.append("time_varying_channels")
    if time_varying_centers:
        unavailable_fields.append("time_varying_centers")

    models = sorted(
        {
            str(a["ephemeris_model"])
            for values in sample_charts[0]["activations"].values()
            for a in values
            if a["id"] in BODY_IDS
        }
    )
    return {
        "status": "partial",
        "engine": "human_design_swiss_ephemeris",
        "method_id": "human_design_public_mechanics_v2",
        "name": name,
        "sampling_policy": (
            f"birth_time_window_{birth_time_window[0]}_{birth_time_window[1]}"
            if birth_time_window is not None
            else "civil_day_30m_adaptive_bisect_plus_235959"
        ),
        "sample_count": len(sample_charts),
        **(
            {
                "birth_time_window": {
                    "window": list(birth_time_window),
                    "sample_count": len(sample_charts),
                },
                "coverage": {
                    "mode": "birth_time_window",
                    "window": list(birth_time_window),
                    "sample_count": len(sample_charts),
                },
            }
            if birth_time_window is not None
            else {
                "coverage": {
                    "mode": "birth_time_unknown",
                    "sample_count": len(sample_charts),
                }
            }
        ),
        "unavailable_fields": unavailable_fields,
        "invariant_gates": invariant_gates,
        "invariant_channels": invariant_channels,
        "invariant_centers": invariant_centers,
        "type_candidates": type_candidates,
        "authority_candidates": authority_candidates,
        "profile_candidates": profile_candidates,
        "birth_utc": None,
        "design_utc": None,
        "design_solver": None,
        "time_scales": None,
        "activations": None,
        "variables": None,
        "profile": invariant_profile,
        "incarnation_cross": invariant_cross,
        "depth_evidence": None,
        "bodygraph": {
            "type": type_candidates[0] if len(type_candidates) == 1 else None,
            "subtype": (
                subtype_candidates[0]
                if len(subtype_candidates) == 1 and subtype_candidates[0] is not None
                else None
            ),
            "authority": (
                authority_candidates[0] if len(authority_candidates) == 1 else None
            ),
            "definition": {
                "kind": (
                    definition_candidates[0]
                    if len(definition_candidates) == 1
                    else "time_sensitive"
                )
            },
            "centers": centers_out,
            "channels": invariant_channel_objs,
            "activated_gates": invariant_gates,
        },
        "calculation_policy": {
            "calendar": "proleptic_gregorian",
            "birth_local": (
                f"{birth_year:04d}-{birth_month:02d}-{birth_day:02d} "
                f"({f'{birth_time_window[0]}-{birth_time_window[1]}' if birth_time_window is not None else 'birth_time_unknown'})"
            ),
            "birth_timezone": resolved_timezone,
            "birth_time_unknown": birth_time_window is None,
            "node_mode": node_mode,
            "ephemeris_model": "+".join(models),
            "ephemeris_version": runtime.swe.version if runtime.swe else None,
            "ephemeris_policy": ephemeris_policy,
            "gate_41_start_degrees": GATE_41_START_DEGREES,
        },
    }


@runtime.preserve_ephemeris_path()
def calculate_human_design(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int | None = None,
    birth_time_unknown: bool = False,
    birth_time_window: list[str] | None = None,
    birth_minute: int = 0,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    birth_place: str | None = None,
    birth_second: int = 0,
    name: str | None = None,
    node_mode: str = "true",
    ephemeris_policy: Literal["auto", "require_data_files"] = "auto",
    birth_time_uncertainty_minutes: int | None = None,
    cycle_reference_datetime: str | None = None,
    analysis_datetime: str | None = None,
    partner: HumanDesignPartner | dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute a complete deterministic Human Design chart in-process (<10 ms)."""
    if ephemeris_policy not in ("auto", "require_data_files"):
        raise ParameterError(
            "ephemeris_policy 必须为 auto 或 require_data_files",
            [
                {
                    "path": "ephemeris_policy",
                    "code": "enum",
                    "constraints": {"allowed": ["auto", "require_data_files"]},
                }
            ],
        )
    require_swiss_files = ephemeris_policy == "require_data_files"
    resolved_timezone = _resolve_timezone(birth_timezone, birth_place)
    exact_window_meta: dict[str, Any] | None = None
    if birth_time_window is not None:
        if birth_time_uncertainty_minutes is not None:
            raise ParameterError(
                "birth_time_window 不能同时指定 birth_time_uncertainty_minutes",
                [
                    {
                        "path": "birth_time_window",
                        "code": "conflicting_birth_time_window",
                    }
                ],
            )
        if (
            cycle_reference_datetime is not None
            or analysis_datetime is not None
            or partner is not None
        ):
            raise ParameterError(
                "birth_time_window 时不支持 cycle_reference_datetime / analysis_datetime / partner",
                [
                    {
                        "path": "birth_time_window",
                        "code": "unsupported_option_when_unknown",
                    }
                ],
            )
        span_min = parse_hhmm_minutes(birth_time_window[1]) - parse_hhmm_minutes(
            birth_time_window[0]
        )
        step_minutes = 30 if span_min > 12 * 60 else 15
        pts = tuple(
            (h, m, 0)
            for h, m in sample_window_times(
                birth_time_window[0], birth_time_window[1], step_minutes=step_minutes
            )
        )
        if len(pts) > 1:
            return _calculate_unknown_birth_time_human_design(
                birth_year=birth_year,
                birth_month=birth_month,
                birth_day=birth_day,
                resolved_timezone=resolved_timezone,
                birth_utc_offset=birth_utc_offset,
                name=name,
                node_mode=node_mode,
                ephemeris_policy=ephemeris_policy,
                require_swiss_files=require_swiss_files,
                probe_times=pts,
                birth_time_window=birth_time_window,
            )
        birth_hour, birth_minute, birth_second = pts[0]
        exact_window_meta = {
            "birth_time_window": {"window": list(birth_time_window), "sample_count": 1},
            "coverage": {
                "mode": "birth_time_window",
                "window": list(birth_time_window),
                "sample_count": 1,
            },
        }
    if birth_time_unknown:
        if birth_time_uncertainty_minutes is not None:
            raise ParameterError(
                "birth_time_unknown=True 时不能同时指定 birth_time_uncertainty_minutes",
                [
                    {
                        "path": "birth_time_uncertainty_minutes",
                        "code": "conflicting_uncertainty_with_unknown_birth_time",
                    }
                ],
            )
        if (
            cycle_reference_datetime is not None
            or analysis_datetime is not None
            or partner is not None
        ):
            raise ParameterError(
                "birth_time_unknown=True 时不支持 cycle_reference_datetime / analysis_datetime / partner",
                [
                    {
                        "path": "birth_time_unknown",
                        "code": "unsupported_option_when_unknown",
                    }
                ],
            )
        return _calculate_unknown_birth_time_human_design(
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            resolved_timezone=resolved_timezone,
            birth_utc_offset=birth_utc_offset,
            name=name,
            node_mode=node_mode,
            ephemeris_policy=ephemeris_policy,
            require_swiss_files=require_swiss_files,
        )
    if birth_hour is None:
        raise ParameterError(
            "缺少出生时辰 birth_hour；如确实未知请显式设置 birth_time_unknown=True",
            [{"path": "birth_hour", "code": "missing_birth_hour"}],
        )
    clock, chart = _single_chart(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_timezone=resolved_timezone,
        birth_utc_offset=birth_utc_offset,
        node_mode=node_mode,
        require_swiss_files=require_swiss_files,
    )
    cycles = (
        calculate_cycle_context(
            chart, cycle_reference_datetime, require_swiss_files=require_swiss_files
        )
        if cycle_reference_datetime is not None
        else {"status": "not_requested"}
    )
    sensitivity = (
        assess_birth_interval(
            chart,
            birth_time_uncertainty_minutes,
            node_mode,
            require_swiss_files=require_swiss_files,
        )
        if birth_time_uncertainty_minutes
        else unassessed_interval()
    )
    depth = depth_evidence(chart)
    models = {
        a["ephemeris_model"]
        for values in chart["activations"].values()
        for a in values
        if a["id"] in BODY_IDS
    }
    if cycles.get("status") != "not_requested":
        for row in cycles.get("bodies", ()):
            if isinstance(row, dict):
                for m in row.get("observed_ephemeris_models") or ():
                    models.add(m)
    sorted_models = sorted(models)
    bg = chart["bodygraph"]
    result: dict[str, Any] = {
        "engine": "human_design_swiss_ephemeris",
        "method_id": "human_design_public_mechanics_v2",
        "name": name,
        **chart,
        "depth_evidence": depth,
        "cycle_context": cycles,
        "cycle_summary": cycle_summary(cycles, chart["profile"]),
        "birth_time_sensitivity": sensitivity,
        "calculation_policy": {
            "calendar": "proleptic_gregorian",
            "birth_local": clock.local_label,
            "birth_timezone": resolved_timezone,
            "node_mode": node_mode,
            "ephemeris_model": "+".join(sorted_models),
            "ephemeris_version": runtime.swe.version if runtime.swe else None,
            "ephemeris_policy": ephemeris_policy,
            "gate_41_start_degrees": GATE_41_START_DEGREES,
        },
    }
    if analysis_datetime is not None:
        from fatebridge.core.human_design.cycles import reference_epoch

        try:
            transit_utc_label, t_tt = reference_epoch(
                analysis_datetime, field_name="analysis_datetime"
            )
        except ValueError as exc:
            raise ParameterError(
                str(exc),
                [{"path": "analysis_datetime", "code": "invalid_datetime"}],
            ) from exc
        t_pos = positions_at_tt(
            t_tt, node_mode, require_swiss_files=require_swiss_files
        )
        for item in t_pos.values():
            if item.get("ephemeris_model"):
                models.add(str(item["ephemeris_model"]))
        result["calculation_policy"]["ephemeris_model"] = "+".join(sorted(models))
        result["transit_overlay"] = {
            "transit_utc": transit_utc_label,
            **transit_overlay(chart, t_pos),
        }
    if partner is not None:
        partner_data = (
            partner.model_dump()
            if isinstance(partner, HumanDesignPartner)
            else dict(partner)
        )
        partner_timezone = _resolve_timezone(
            partner_data.get("birth_timezone"),
            partner_data.get("birth_place"),
            place_field="partner.birth_place",
            tz_label="partner.birth_timezone",
        )
        _, partner_chart = _single_chart(
            birth_year=partner_data["birth_year"],
            birth_month=partner_data["birth_month"],
            birth_day=partner_data["birth_day"],
            birth_hour=partner_data["birth_hour"],
            birth_minute=partner_data.get("birth_minute", 0),
            birth_second=partner_data.get("birth_second", 0),
            birth_timezone=partner_timezone,
            birth_utc_offset=partner_data.get("birth_utc_offset"),
            node_mode=node_mode,
            require_swiss_files=require_swiss_files,
        )
        result["composite"] = composite_bodygraph(chart, partner_chart)
    if exact_window_meta is not None:
        result.update(exact_window_meta)
    return result
