"""Shared Human Design service orchestration."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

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
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.places import resolve_place_location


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


@runtime.preserve_ephemeris_path()
def calculate_human_design(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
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
    transit_datetime: str | None = None,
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
    models = sorted(
        {
            a["ephemeris_model"]
            for values in chart["activations"].values()
            for a in values
            if a["id"] in BODY_IDS
        }
    )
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
            "ephemeris_model": "+".join(models),
            "ephemeris_version": runtime.swe.version if runtime.swe else None,
            "ephemeris_policy": ephemeris_policy,
            "gate_41_start_degrees": GATE_41_START_DEGREES,
        },
    }
    if transit_datetime is not None:
        from fatebridge.core.human_design.cycles import reference_epoch

        try:
            transit_utc_label, t_tt = reference_epoch(transit_datetime)
        except ValueError as exc:
            raise ParameterError(
                str(exc),
                [{"path": "transit_datetime", "code": "invalid_datetime"}],
            ) from exc
        t_pos = positions_at_tt(
            t_tt, node_mode, require_swiss_files=require_swiss_files
        )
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
    return result
