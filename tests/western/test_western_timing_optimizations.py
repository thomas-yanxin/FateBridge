"""Tests for western_timing deduplication, selective execution, bounded windows, and transit scanning."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.core.requests.western_timing import (
    WesternPrimaryDirectionsChartRequest,
    WesternPrimaryDirectionsRequest,
    WesternTimingRequest,
    WesternTransitRequest,
)
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.services.western_lifespan import calculate_jaynesprog
from fatebridge.services.western_timing import (
    calculate_timing_tool,
    calculate_western_timing_analysis,
)
from tests.support.transports import business

DEMO = dict(
    name="演示甲",
    birth_year=1990,
    birth_month=5,
    birth_day=15,
    birth_hour=10,
    birth_minute=30,
    birth_timezone="Asia/Shanghai",
    birth_longitude=116.4074,
    birth_latitude=39.9042,
    analysis_year=2026,
    analysis_month=10,
    analysis_day=14,
    analysis_hour=12,
    analysis_minute=0,
)


def test_western_timing_default_bounds_timelines_and_deduplicates_blocks() -> None:
    default_res = calculate_western_timing_analysis(**DEMO)
    assert "error" not in default_res, default_res

    # Transits omit duplicate embedded natal_reference inside western_timing.
    assert "natal_reference" not in default_res["transits"]["current_transit"]
    assert default_res["natal_reference"]["lots"]

    # Primary directions always compute full timeline without timeline_truncated flag.
    pd = default_res["directions"]["primary_directions"]
    assert pd["current_window"]
    assert pd["past_window"]
    assert pd["future_window"]
    assert "exact_window" in pd
    assert "timeline_truncated" not in pd
    assert len(pd["timeline"]) == pd["total_timeline_count"] > 50

    # Primary direction chart always populates bounds_overlay and omits duplicated coordinates when embedded.
    pdc = default_res["directions"]["primary_direction_chart"]
    assert pdc["aspects"]
    assert "show_pd_bounds" not in pdc
    assert pdc["bounds_overlay"]["enabled"] is True
    assert pdc["bounds_overlay"]["points"]
    for dup_key in (
        "coordinate_hits",
        "coordinate_aspects",
        "natal_coordinate_points",
        "natal_coordinate_lots",
        "directed_coordinate_points",
        "directed_coordinate_lots",
        "coordinate_diagnostics",
    ):
        assert dup_key not in pdc

    # Time lords always compute full timelines in raw domain output (omit_views trims default delivery).
    zr = default_res["time_lords"]["zodiacal_releasing"]
    for track_name in ("spirit", "fortune", "eros"):
        track = zr[track_name]
        assert track["lot"]
        assert track["current_level_1"] is not None
        assert len(track["level_1_timeline"]) > 0
        assert len(track["level_4_timeline"]) > 0

    fird = default_res["time_lords"]["firdaria"]
    assert len(fird["timeline"]) == 12
    assert fird["current_major"]["subperiods"]
    assert fird["current_sub"] is not None

    dec = default_res["time_lords"]["decennials"]
    assert len(dec["timeline"]) == 7
    for lvl in ("current_level_1", "current_level_2", "current_level_3"):
        assert dec[lvl] is not None
        assert len(dec[lvl]["sublevel"]) == 7


def test_western_timing_rejects_removed_switches_and_exposes_firdaria_timeline_view() -> (
    None
):
    for bad_key, bad_val in (
        ("include_full_timelines", True),
        ("pd_nearby_years", 5.0),
        ("pd_timeline_limit", 25),
        ("show_pd_bounds", True),
    ):
        with pytest.raises(ValidationError):
            WesternTimingRequest(**DEMO, **{bad_key: bad_val})  # type: ignore[arg-type]
    for bad_key, bad_val in (
        ("include_full_timelines", True),
        ("pd_nearby_years", 5.0),
        ("pd_timeline_limit", 25),
    ):
        with pytest.raises(ValidationError):
            WesternPrimaryDirectionsRequest(**DEMO, **{bad_key: bad_val})  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        WesternPrimaryDirectionsChartRequest(**DEMO, show_pd_bounds=True)  # type: ignore[call-arg]

    spec = next(s for s in all_catalog() if s.name == "western_timing")
    req = spec.request_model.model_validate(DEMO)
    raw = execute_with_receipt(
        spec,
        req,
        options=ExecutionOptions(as_of="2026-10-14T12:00:00+08:00"),
    )
    delivered = deliver_response(raw, spec=spec)
    assert "firdaria_timeline" in delivered["run_metadata"]["omitted_views"]
    assert "timeline" not in delivered["time_lords"]["firdaria"]
    expanded = deliver_response(raw, spec=spec, include=["firdaria_timeline"])
    assert len(expanded["time_lords"]["firdaria"]["timeline"]) == 12


def test_western_timing_selective_techniques_and_validate_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fatebridge.core.predictive.western_timing as wt

    def fail_called(*_args, **_kwargs):
        raise AssertionError("Unrequested technique engine should not be invoked")

    monkeypatch.setattr(wt, "build_return_payload", fail_called)
    monkeypatch.setattr(wt, "build_primary_direction_analysis", fail_called)
    monkeypatch.setattr(wt, "build_zodiacal_releasing_payload", fail_called)
    monkeypatch.setattr(wt, "build_decennials_payload", fail_called)

    spec = next(s for s in all_catalog() if s.name == "western_timing")
    req = WesternTimingRequest(**DEMO, techniques=["firdaria", "transit"])
    raw = execute_with_receipt(
        spec,
        req,
        options=ExecutionOptions(as_of="2026-10-14T12:00:00+08:00"),
    )
    assert "error" not in raw, raw
    assert set(raw.keys()) == {
        "analysis_type",
        "analysis_context",
        "calculation_basis",
        "natal_reference",
        "transits",
        "time_lords",
        "run_metadata",
    }
    assert list(raw["time_lords"].keys()) == ["firdaria"]
    assert list(raw["transits"].keys()) == ["current_transit"]


def test_western_timing_default_delivery_budget_and_isomorphism() -> None:
    spec = next(s for s in all_catalog() if s.name == "western_timing")
    req = spec.request_model.model_validate(DEMO)
    raw = execute_with_receipt(
        spec,
        req,
        options=ExecutionOptions(as_of="2026-10-14T12:00:00+08:00"),
    )
    delivered = deliver_response(raw, spec=spec)
    full = deliver_response(raw, spec=spec, include=["*"])
    size = len(json.dumps(delivered, ensure_ascii=False).encode("utf-8"))
    assert size <= 10240
    assert "solar_arc" in delivered["run_metadata"]["omitted_views"]
    assert "primary_directions" in delivered["run_metadata"]["omitted_views"]
    assert "omitted_views" not in full["run_metadata"]
    assert "omitted_fields" not in full["run_metadata"]
    audited = deliver_response(raw, spec=spec, include=["audit"])
    assert audited["analysis_context"] == full["analysis_context"]
    assert "timeline" not in audited["time_lords"]["firdaria"]
    assert (
        audited["time_lords"]["firdaria"]["current_major"]
        == full["time_lords"]["firdaria"]["current_major"]
    )
    assert (
        audited["time_lords"]["firdaria"]["current_sub"]
        == full["time_lords"]["firdaria"]["current_sub"]
    )
    assert "summary" not in delivered
    assert "summary" not in full
    assert "lunar_return" not in delivered["returns"]
    assert "zodiacal_releasing" not in delivered["time_lords"]
    assert "directions" not in delivered or (
        "primary_directions" not in delivered["directions"]
    )
    assert "solar_return" in delivered["returns"]
    assert "firdaria" in delivered["time_lords"]
    assert "zodiacal_releasing" in full["time_lords"]
    for view_name in ("lunar_return", "solar_arc", "career"):
        view_out = deliver_response(raw, spec=spec, include=[view_name])
        assert "zodiacal_releasing" not in view_out["time_lords"]
        if view_name == "lunar_return":
            assert "lunar_return" in view_out["returns"]
        if view_name == "career":
            assert "solar_arc" in view_out["directions"]
            assert "primary_directions" in view_out["directions"]

    stage_proj = deliver_response(raw, spec=spec, fields=["time_lords.firdaria"])
    assert "firdaria" in stage_proj["time_lords"] and "transits" not in stage_proj


def test_western_timing_rejects_empty_or_invalid_techniques() -> None:
    with pytest.raises(ValidationError):
        WesternTimingRequest(**DEMO, techniques=[])
    with pytest.raises(ValidationError):
        WesternTimingRequest(**DEMO, techniques=["nonexistent_technique"])


def test_transit_chart_window_runs_range_scan_and_validates_bounds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fatebridge.core.predictive.western_timing as wt

    natal_calls = 0
    orig_build_natal = wt.build_natal_subject

    def counted_natal(*args, **kwargs):
        nonlocal natal_calls
        natal_calls += 1
        return orig_build_natal(*args, **kwargs)

    monkeypatch.setattr(wt, "build_natal_subject", counted_natal)
    res = calculate_timing_tool(
        "transit_chart",
        **DEMO,
        window_start="2026-10-14",
        window_end="2026-10-28",
    )
    assert "error" not in res, res
    assert natal_calls == 1
    assert "transit_timeline" not in res
    assert "tight_orb_limit" not in res
    assert res["window_start"] == "2026-10-14"
    assert res["window_end"] == "2026-10-28"
    assert isinstance(res["ingresses"], list) and len(res["ingresses"]) > 0
    assert isinstance(res["aspect_events"], list) and len(res["aspect_events"]) > 0
    assert res["ingresses_total_count"] == len(res["ingresses"])
    assert res["aspect_events_total_count"] == len(res["aspect_events"])

    with pytest.raises(ValidationError):
        WesternTransitRequest(
            **DEMO, window_start="2026-01-01", window_end="2027-06-01"
        )


def test_jaynesprog_reuses_natal_declinations_and_deduplicates_ephemeris(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fatebridge.services.western_lifespan as wl

    decl_calls = 0
    orig_body_decls = wl._body_declinations

    def counted_body_decls(utc):
        nonlocal decl_calls
        decl_calls += 1
        return orig_body_decls(utc)

    monkeypatch.setattr(wl, "_body_declinations", counted_body_decls)
    res = calculate_jaynesprog(**DEMO)
    assert "error" not in res, res
    assert decl_calls == 1
    assert res["parallels"]


def test_shared_analysis_subject_and_earth_attitude_and_firdaria_calendar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fatebridge.core.predictive.firdaria as fird
    import fatebridge.core.predictive.primary_directions as pd
    import fatebridge.core.predictive.profections as prof
    import fatebridge.core.predictive.transit as tr
    import fatebridge.core.predictive.western_timing as wt

    # 1. earth_attitude called once per PrimaryDirectionEquatorialContext (and pair).
    ea_calls = 0
    orig_ea = pd.earth_attitude

    def counted_ea(*args, **kwargs):
        nonlocal ea_calls
        ea_calls += 1
        return orig_ea(*args, **kwargs)

    monkeypatch.setattr(pd, "earth_attitude", counted_ea)
    from datetime import datetime

    from fatebridge.core.predictive._common import build_predictive_birth_info
    from fatebridge.utils.timezones import parse_timezone_name

    birth_info = build_predictive_birth_info(
        birth_year=DEMO["birth_year"],
        birth_month=DEMO["birth_month"],
        birth_day=DEMO["birth_day"],
        birth_hour=DEMO["birth_hour"],
        birth_minute=DEMO["birth_minute"],
        birth_timezone=DEMO["birth_timezone"],
        birth_longitude=DEMO["birth_longitude"],
        birth_latitude=DEMO["birth_latitude"],
        name=DEMO["name"],
    )
    natal_subject = wt.build_natal_subject(birth_info)
    dt = datetime(2026, 10, 14, 12, 0, tzinfo=parse_timezone_name("Asia/Shanghai"))
    wt._build_primary_direction_pair(
        birth_info,
        natal_subject,
        analysis_datetime=dt,
        pd_method="placidus",
        pd_time_key="ptolemy",
        pd_type="direct",
        pd_aspects=None,
    )
    assert ea_calls == 1

    # 2. firdaria calendar_anniversary stops once 12 major periods are built.
    anniv_calls = 0
    orig_anniv = fird._calendar_anniversary

    def counted_anniv(birth, nominal_age):
        nonlocal anniv_calls
        anniv_calls += 1
        return orig_anniv(birth, nominal_age)

    monkeypatch.setattr(fird, "_calendar_anniversary", counted_anniv)
    fird_res = fird.build_firdaria_payload(
        birth_info,
        natal_subject,
        analysis_datetime=dt,
        firdaria_year_basis="calendar_anniversary",
    )
    assert len(fird_res["timeline"]) == 12
    assert anniv_calls == 12

    # 3. transit collect_aspect_hits called once (exact_hits filtered from hits),
    # and given_year reuses analysis_subject + transit_hits + profection dates.
    transit_aspect_calls = 0
    orig_collect_tr = tr.collect_aspect_hits

    def counted_collect_tr(**kwargs):
        nonlocal transit_aspect_calls
        transit_aspect_calls += 1
        return orig_collect_tr(**kwargs)

    birthday_calls = 0
    orig_resolve_bday = prof.resolve_last_birthday

    def counted_resolve_bday(*args, **kwargs):
        nonlocal birthday_calls
        birthday_calls += 1
        return orig_resolve_bday(*args, **kwargs)

    monkeypatch.setattr(tr, "collect_aspect_hits", counted_collect_tr)
    monkeypatch.setattr(prof, "resolve_last_birthday", counted_resolve_bday)
    monkeypatch.setattr(
        prof,
        "build_subject",
        lambda *a, **kw: (_ for _ in ()).throw(
            AssertionError("should reuse analysis_subject")
        ),
    )
    monkeypatch.setattr(
        prof,
        "collect_aspect_hits",
        lambda *a, **kw: (_ for _ in ()).throw(
            AssertionError("should reuse transit_hits")
        ),
    )
    pair_res = wt.build_western_timing_payload(
        birth_info,
        analysis_datetime=dt,
        techniques=["profection", "transit", "given_year"],
    )
    assert birthday_calls == 1
    assert transit_aspect_calls == 1
    assert pair_res["directions"]["given_year"]["aspects"]


def test_transit_scan_rest_mcp_cli_parity(surface_calls) -> None:
    spec = next(s for s in all_catalog() if s.name == "transit_chart")
    payload = {**DEMO, "window_start": "2026-10-14", "window_end": "2026-10-19"}
    http, protocol, code, cli = surface_calls(
        spec,
        payload,
    )
    assert http.status_code == 200, http.text
    assert code == 0 and not protocol.is_error
    assert (
        business(http.json()) == business(protocol.structured_content) == business(cli)
    )
    tc = http.json()
    assert "transit_timeline" not in tc
    assert tc["window_start"] == "2026-10-14"
    assert tc["window_end"] == "2026-10-19"
    assert isinstance(tc["ingresses"], list) and isinstance(tc["aspect_events"], list)
    compact_bytes = len(
        json.dumps(http.json(), ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
    )
    assert compact_bytes <= 16384
