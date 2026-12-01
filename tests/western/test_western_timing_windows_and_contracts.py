"""Tests for Western timing windows, transit range scan, ZR flags/views, PD snake_case, and summaries."""

from __future__ import annotations

import json
import math
import re
from datetime import datetime

import pytest
from pydantic import ValidationError

from fatebridge.application.description import describe_brief_spec
from fatebridge.application.discovery import discover_specs
from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.core.astro.ephemeris import _swisseph_planet_state
from fatebridge.core.astro.time_scales import ephemeris_time
from fatebridge.core.astro.western_points import ASPECT_DEGREES, TRANSIT_POINT_NAMES
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.core.predictive._common import (
    build_natal_subject,
    build_predictive_birth_info,
    extract_named_longitudes,
)
from fatebridge.core.requests.western_timing import (
    WesternTimingRequest,
    WesternTransitRequest,
    WesternZodiacalReleasingRequest,
)
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.services.western_timing import calculate_timing_tool
from fatebridge.utils.civil_time import utc_calendar

DEMO = dict(
    name="DemoAlpha",
    birth_year=1990,
    birth_month=5,
    birth_day=15,
    birth_hour=10,
    birth_minute=30,
    birth_timezone="Asia/Shanghai",
    birth_longitude=116.4074,
    birth_latitude=39.9042,
)
AS_OF = "2026-10-12T12:00:00+08:00"
SPECS = {spec.name: spec for spec in all_catalog()}
SNAKE_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def _walk_non_snake_case(obj: object, *, path: str = "$") -> list[tuple[str, str]]:
    bad: list[tuple[str, str]] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "physical_ephemeris_source":
                continue
            key_str = str(key)
            if not SNAKE_RE.match(key_str):
                bad.append((path, key_str))
            bad.extend(_walk_non_snake_case(value, path=f"{path}.{key_str}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            bad.extend(_walk_non_snake_case(item, path=f"{path}[{idx}]"))
    return bad


def test_zodiacal_releasing_flags_hierarchical_windows_lots_max_level_and_views() -> (
    None
):
    spec = SPECS["zodiacal_releasing"]
    brief = describe_brief_spec(spec)
    assert "evidence_views" in brief
    assert "_more_views" not in brief["evidence_views"]
    for view_name in ("level_1_timeline", "level_2_timeline", "peak_signs"):
        assert view_name in brief["evidence_views"]

    discovered = discover_specs(
        all_catalog(), tool="zodiacal_releasing", detail="brief"
    )
    assert "_more_views" not in discovered["evidence_views"]
    for view_name in ("level_1_timeline", "level_2_timeline", "peak_signs"):
        assert view_name in discovered["evidence_views"]

    # 1. 5-year window crossing L1 boundary for CapricornLot (spirit switches L1 in 2025/2027)
    cap_profile = {
        "name": "CapricornLot",
        "birth_year": 1990,
        "birth_month": 1,
        "birth_day": 15,
        "birth_hour": 6,
        "birth_minute": 0,
        "birth_timezone": "Asia/Shanghai",
        "birth_longitude": 116.4074,
        "birth_latitude": 39.9042,
        "window_start": "2025-01-01",
        "window_end": "2030-01-01",
    }
    req = spec.request_model.model_validate(cap_profile)
    raw = execute_with_receipt(spec, req, options=ExecutionOptions(as_of=AS_OF))
    default_out = deliver_response(raw, spec=spec)
    default_bytes = len(
        json.dumps(default_out, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
    )
    assert default_bytes <= 16384

    l1_l2_out = deliver_response(
        raw, spec=spec, include=["level_1_timeline", "level_2_timeline"]
    )
    l1_l2_bytes = len(
        json.dumps(l1_l2_out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    assert l1_l2_bytes <= 16384

    zr = l1_l2_out
    assert len(zr["spirit"]["level_1_timeline"]) == 2
    # Hierarchical traversal must expand BOTH overlapping L1 parents into L2!
    assert len(zr["spirit"]["level_2_timeline"]) >= 5
    for lot_name in ("spirit", "fortune", "eros"):
        track = zr[lot_name]
        assert isinstance(track["start_sign_adjusted"], bool)
        assert "window_periods" not in track
        for p in (
            *track["level_1_timeline"],
            *track["level_2_timeline"],
        ):
            for flag in (
                "is_loosening_of_bond",
                "is_post_loosening_of_bond",
                "is_culmination",
                "is_active",
                "is_peak_period",
            ):
                assert isinstance(p[flag], bool)
            for old_flag in (
                "loosing_of_bond",
                "post_loosing_of_bond",
                "culmination",
                "active",
            ):
                assert old_flag not in p

    # 2. lots & max_level filtering + summary without spirit
    fortune_req = WesternZodiacalReleasingRequest(
        **DEMO,
        window_start="2026-01-01",
        window_end="2026-06-30",
        lots=["fortune"],
        max_level=3,
    )
    fortune_raw = execute_with_receipt(
        spec, fortune_req, options=ExecutionOptions(as_of=AS_OF)
    )
    fortune_full = deliver_response(fortune_raw, spec=spec, include=["*"])
    assert "spirit" not in fortune_full
    assert "eros" not in fortune_full
    assert fortune_full["fortune"]["level_3_timeline"]
    assert "level_4_timeline" not in fortune_full["fortune"]
    assert "Fortune" in fortune_full["summary"]
    assert "Spirit" not in fortune_full["summary"]

    # 3. Unresolved ascendant (singular ascendant) sets start_sign_adjusted=False
    from tests.fixtures.surface_payloads import J2000_UNRESOLVED_ASC_SITE

    pole = calculate_timing_tool(
        "zodiacal_releasing",
        name="SingularAsc",
        birth_year=2000,
        birth_month=1,
        birth_day=1,
        birth_hour=12,
        birth_minute=0,
        birth_timezone="UTC",
        **J2000_UNRESOLVED_ASC_SITE,
        house_system="whole_sign",
        window_start="2026-01-01",
        window_end="2026-12-31",
    )
    assert pole["status"] == "underdetermined_ascendant"
    assert pole["spirit"]["start_sign_adjusted"] is False


def test_transit_chart_range_scan_accuracy_budget_and_validations() -> None:
    spec = SPECS["transit_chart"]
    req = spec.request_model.model_validate(
        {**DEMO, "window_start": "2026-06-01", "window_end": "2026-06-30"}
    )
    raw = execute_with_receipt(spec, req, options=ExecutionOptions(as_of=AS_OF))
    delivered = deliver_response(raw, spec=spec)
    size_bytes = len(
        json.dumps(delivered, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    assert size_bytes <= 16384

    tc = delivered
    assert tc["ingresses"]
    assert tc["aspect_events"]
    assert tc["lunar_ingresses_included"] is False
    assert tc["lunar_aspects_included"] is False
    assert "aspect_events_truncated" not in tc
    assert all(ing["id"] != "moon" for ing in tc["ingresses"])
    assert all(ev["source"] != "moon" for ev in tc["aspect_events"])
    assert tc.get("grazing_events")  # Mercury stations inside orb of natal Ascendant

    # Verify Swiss Ephemeris root precision < 0.01 deg
    bi = build_predictive_birth_info(**DEMO)
    ns = build_natal_subject(bi)
    targets = extract_named_longitudes(ns, TRANSIT_POINT_NAMES)
    aspect_deg_map = {k: deg for k, _, deg in ASPECT_DEGREES}
    for ing in tc["ingresses"]:
        if ing["kind"] == "sign":
            dt = datetime.fromisoformat(ing["at"].replace("Z", "+00:00"))
            jd = ephemeris_time(utc_calendar(dt)).jd_tt
            assert jd is not None
            state = _swisseph_planet_state(
                ing["id"], julian_day_tt=jd, include_declination=False
            )
            assert state is not None
            lon = float(state[0]["longitude"]) % 360.0
            assert min(lon % 30.0, 30.0 - (lon % 30.0)) < 0.01

    for ev in tc["aspect_events"]:
        dt = datetime.fromisoformat(ev["peak_at"].replace("Z", "+00:00"))
        jd = ephemeris_time(utc_calendar(dt)).jd_tt
        assert jd is not None
        state = _swisseph_planet_state(
            ev["source"], julian_day_tt=jd, include_declination=False
        )
        assert state is not None
        lon = float(state[0]["longitude"]) % 360.0
        err = abs(
            abs(math.remainder(lon - targets[ev["target"]], 360.0))
            - aspect_deg_map[ev["aspect"]]
        )
        assert err < 0.01

    # Opt-in lunar ingresses without lunar aspects
    lunar_ing_res = calculate_timing_tool(
        "transit_chart",
        **DEMO,
        window_start="2026-06-01",
        window_end="2026-06-30",
        include_lunar_ingresses=True,
    )
    assert lunar_ing_res["lunar_ingresses_included"] is True
    assert lunar_ing_res["lunar_aspects_included"] is False
    assert any(
        ing["kind"] == "sign" and ing["id"] == "moon"
        for ing in lunar_ing_res["ingresses"]
    )
    assert any(
        ing["kind"] == "house" and ing["id"] == "moon"
        for ing in lunar_ing_res["ingresses"]
    )
    assert all(ev["source"] != "moon" for ev in lunar_ing_res["aspect_events"])

    # Opt-in lunar aspects & transit_bodies filter
    lunar_res = calculate_timing_tool(
        "transit_chart",
        **DEMO,
        window_start="2026-06-01",
        window_end="2026-06-05",
        include_lunar_aspects=True,
        transit_bodies=["moon"],
    )
    assert lunar_res["lunar_ingresses_included"] is True
    assert lunar_res["lunar_aspects_included"] is True
    assert any(ev["source"] == "moon" for ev in lunar_res["aspect_events"])
    assert all(ing["id"] == "moon" for ing in lunar_res["ingresses"])

    # Outer-planet-only 5-year window succeeds and produces clean outer-only events
    outer_bodies = ["jupiter", "saturn", "uranus", "neptune", "pluto"]
    outer_req = spec.request_model.model_validate(
        {
            **DEMO,
            "window_start": "2025-01-01",
            "window_end": "2029-12-31",
            "transit_bodies": outer_bodies,
        }
    )
    outer_raw = execute_with_receipt(
        spec, outer_req, options=ExecutionOptions(as_of=AS_OF)
    )
    outer_tc = deliver_response(outer_raw, spec=spec, request=outer_req)
    spec.output_model.model_validate(outer_tc)
    assert outer_tc["lunar_ingresses_included"] is False
    assert outer_tc["lunar_aspects_included"] is False
    assert "aspect_events_truncated" not in outer_tc
    assert outer_tc["aspect_events"]
    assert all(ing["id"] in set(outer_bodies) for ing in outer_tc["ingresses"])
    assert all(ev["source"] in set(outer_bodies) for ev in outer_tc["aspect_events"])

    # Explicit truncation flags in range scan and single-instant snapshot
    trunc_range_req = spec.request_model.model_validate(
        {
            **DEMO,
            "window_start": "2026-06-01",
            "window_end": "2026-06-30",
            "max_hits": 2,
        }
    )
    trunc_range_out = deliver_response(
        execute_with_receipt(
            spec, trunc_range_req, options=ExecutionOptions(as_of=AS_OF)
        ),
        spec=spec,
        request=trunc_range_req,
    )
    spec.output_model.model_validate(trunc_range_out)
    assert len(trunc_range_out["aspect_events"]) == 2
    assert trunc_range_out["aspect_events_total_count"] > 2
    assert trunc_range_out["aspect_events_truncated"] is True
    assert "已截断" in trunc_range_out["summary"]

    trunc_snap_req = spec.request_model.model_validate(
        {
            **DEMO,
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "orb_limit": 10.0,
            "max_hits": 2,
        }
    )
    trunc_snap_out = deliver_response(
        execute_with_receipt(
            spec, trunc_snap_req, options=ExecutionOptions(as_of=AS_OF)
        ),
        spec=spec,
        request=trunc_snap_req,
    )
    spec.output_model.model_validate(trunc_snap_out)
    assert len(trunc_snap_out["aspects"]) == 2
    assert trunc_snap_out["aspects_total_count"] > 2
    assert trunc_snap_out["aspects_truncated"] is True
    assert "已截断" in trunc_snap_out["summary"]

    # Validation checks: mutex, non-range mode, outer-only 5y vs inner 366d cap
    with pytest.raises(ValidationError):
        WesternTransitRequest(**DEMO, scan_days=7, window_start="2026-06-01")
    with pytest.raises(ValidationError):
        WesternTransitRequest(**DEMO, include_lunar_ingresses=True)
    with pytest.raises(ValidationError):
        WesternTransitRequest(
            **DEMO, window_start="2026-01-01", window_end="2027-06-01"
        )
    with pytest.raises(ValidationError):
        WesternTransitRequest(
            **DEMO,
            window_start="2025-01-01",
            window_end="2027-01-01",
            transit_bodies=["mars", "jupiter"],
        )
    with pytest.raises(ValidationError):
        WesternTransitRequest(
            **DEMO,
            window_start="2024-01-01",
            window_end="2030-06-01",
            transit_bodies=outer_bodies,
        )
    with pytest.raises(ValidationError):
        WesternTransitRequest(**DEMO, transit_bodies=["chiron"])  # type: ignore[list-item]


def test_remaining_timing_tools_windows_pd_snake_case_and_views() -> None:
    # 1. PD & PD Chart recursive snake_case under include=["*"]
    for tool_name in ("primary_directions", "primary_directions_chart"):
        sp = SPECS[tool_name]
        req = sp.request_model.model_validate(
            {**DEMO, "window_start": "2025-01-01", "window_end": "2030-12-31"}
        )
        raw = execute_with_receipt(sp, req, options=ExecutionOptions(as_of=AS_OF))
        full = deliver_response(raw, spec=sp, include=["*"])
        assert _walk_non_snake_case(full) == []

    # 2. Firdaria far-future window past initial 12 periods (birth 1990, 2070-2085)
    fird_res = calculate_timing_tool(
        "firdaria",
        **DEMO,
        window_start="2070-01-01",
        window_end="2085-12-31",
    )
    assert fird_res["timeline"]
    assert all(
        p["end"] >= "2070-01-01" and p["start"] <= "2085-12-31"
        for p in fird_res["timeline"]
    )

    # 3. Decennials window past initial 7 periods (birth 1990, 2070-2080)
    dec_res = calculate_timing_tool(
        "decennials",
        **DEMO,
        window_start="2070-01-01",
        window_end="2080-12-31",
    )
    assert dec_res["timeline"]

    # 4. solar_return, lunar_return, profection, chart_for_year, solar_arc windows
    sr = calculate_timing_tool(
        "solar_return", **DEMO, window_start="2025-01-01", window_end="2027-12-31"
    )
    assert len(sr["returns_in_window"]) >= 2

    lr = calculate_timing_tool(
        "lunar_return", **DEMO, window_start="2026-06-01", window_end="2026-08-31"
    )
    assert len(lr["returns_in_window"]) >= 2

    prof = calculate_timing_tool(
        "profection", **DEMO, window_start="2025-01-01", window_end="2028-12-31"
    )
    assert len(prof["profections"]) >= 4

    cfy = calculate_timing_tool(
        "chart_for_year",
        **DEMO,
        analysis_year=2026,
        analysis_month=10,
        analysis_day=14,
        window_start="2026-06-01",
        window_end="2026-12-31",
    )
    assert cfy["monthly_profections"]
    assert all(
        m["end"] >= "2026-06-01" and m["start"] <= "2026-12-31"
        for m in cfy["monthly_profections"]
    )

    sa = calculate_timing_tool(
        "solar_arc",
        **DEMO,
        window_start="2020-01-01",
        window_end="2030-12-31",
    )
    assert sa["aspect_events"]

    # 5. Summary projection fallback when fields=["analysis_context", "summary"]
    wt_spec = SPECS["western_timing"]
    wt_req = wt_spec.request_model.model_validate(DEMO)
    wt_raw = execute_with_receipt(
        wt_spec, wt_req, options=ExecutionOptions(as_of=AS_OF)
    )
    wt_proj = deliver_response(
        wt_raw, spec=wt_spec, fields=["analysis_context", "summary"]
    )
    assert wt_proj["summary"].endswith("西占时运分析。")


def test_western_timing_windowed_default_techniques_and_partial_views() -> None:
    wt_spec = SPECS["western_timing"]
    win_req = wt_spec.request_model.model_validate(
        {**DEMO, "window_start": "2026-06-01", "window_end": "2026-06-30"}
    )
    win_raw = execute_with_receipt(
        wt_spec, win_req, options=ExecutionOptions(as_of=AS_OF)
    )
    win_default = deliver_response(win_raw, spec=wt_spec)
    win_full = deliver_response(win_raw, spec=wt_spec, include=["*"])

    for payload in (win_default, win_full):
        ct = payload["transits"]["current_transit"]
        assert "ingresses" in ct and "aspect_events" in ct
        assert "aspects" not in ct
        assert "行运区间扫描" in payload["summary"]
        assert _walk_non_snake_case(payload) == []

    # Subset techniques with window_start/window_end + secondary_progression summary
    sp_req = wt_spec.request_model.model_validate(
        {
            **DEMO,
            "techniques": ["secondary_progression"],
            "window_start": "2026-06-01",
            "window_end": "2026-06-30",
        }
    )
    sp_raw = execute_with_receipt(
        wt_spec, sp_req, options=ExecutionOptions(as_of=AS_OF)
    )
    sp_out = deliver_response(sp_raw, spec=wt_spec, include=["*"])
    assert "次限太阳" in sp_out["summary"]

    # Views (given_year/career) expand given_year cleanly without false "未解析"
    unwin_req = wt_spec.request_model.model_validate(DEMO)
    unwin_raw = execute_with_receipt(
        wt_spec, unwin_req, options=ExecutionOptions(as_of=AS_OF)
    )
    for view_name in ("given_year", "career"):
        view_out = deliver_response(unwin_raw, spec=wt_spec, include=[view_name])
        assert "指定年盘上升 未解析" not in view_out["summary"]
        assert "未解析" not in view_out["summary"]


def test_transit_chart_all_2026_30_day_months_within_16kb_budget() -> None:
    spec = SPECS["transit_chart"]
    profiles = (
        DEMO,
        {
            "name": "Alice",
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 17,
            "birth_hour": 15,
            "birth_minute": 30,
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 121.4737,
            "birth_latitude": 31.2304,
        },
    )
    for prof in profiles:
        for month in range(1, 13):
            ws = f"2026-{month:02d}-01"
            we = f"2026-{month:02d}-28" if month == 2 else f"2026-{month:02d}-30"
            req = spec.request_model.model_validate(
                {**prof, "window_start": ws, "window_end": we}
            )
            raw = execute_with_receipt(spec, req, options=ExecutionOptions(as_of=AS_OF))
            delivered = deliver_response(raw, spec=spec)
            size_bytes = len(
                json.dumps(delivered, ensure_ascii=False, separators=(",", ":")).encode(
                    "utf-8"
                )
            )
            assert size_bytes <= 16384, (
                f"{prof['name']} {ws}..{we} exceeded 16384 B: {size_bytes} B"
            )
            tc = delivered
            assert tc["ingresses"] and tc["aspect_events"]
            for ev in tc["aspect_events"]:
                assert "source_label" not in ev
                assert "target_label" not in ev
                assert "aspect_label" not in ev


def test_window_policy_conditional_notes_on_western_requests() -> None:
    assert (
        WesternTransitRequest.window_policy.compact_badge()
        == "<=5y (<=366d unless outer-only transit_bodies)"
    )
    assert (
        WesternTimingRequest.window_policy.compact_badge()
        == "<=20y (<=366d with transit)"
    )
    assert (
        WesternZodiacalReleasingRequest.window_policy.compact_badge()
        == "<=100y (L3<=5y, L4<=90d)"
    )
    for model in (
        WesternTransitRequest,
        WesternTimingRequest,
        WesternZodiacalReleasingRequest,
    ):
        note = model.window_policy.conditional_note
        assert note is not None
        assert model.window_policy.to_schema_dict()["conditional_note"] == note
        assert note in model.window_policy.describe()
