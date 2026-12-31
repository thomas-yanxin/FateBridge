"""Tests for Western timing windows, transit range scan, ZR flags/views, PD snake_case, and summaries."""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from fatebridge import run
from fatebridge.application.description import describe_brief_spec
from fatebridge.application.discovery import discover_specs
from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.application.tool_catalog import all_catalog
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
    WesternHellenisticTimingRequest,
    WesternTimingRequest,
    WesternTransitRequest,
)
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


@pytest.mark.parametrize(
    ("year_basis", "at"),
    [
        ("fixed_365_2425", "2018-07-21T06:27:36Z"),
        ("calendar_anniversary", "2018-07-20T21:42:00Z"),
    ],
)
def test_firdaria_window_at_major_transition_matches_current_period(
    year_basis: str, at: str
) -> None:
    result = run(
        "hellenistic_timing",
        {
            "technique": "firdaria",
            "birth_date": "2000-07-20",
            "birth_hour": 17,
            "birth_minute": 42,
            "birth_timezone": "America/New_York",
            "birth_longitude": -73.98,
            "birth_latitude": 40.76,
            "analysis_datetime": at,
            "firdaria_year_basis": year_basis,
            "window_start": at,
            "window_end": at,
        },
        format="json",
    )
    assert result["current_major"]["planet"] == "mercury"
    assert [row["planet"] for row in result["timeline"]] == ["mercury"]
    assert [row["planet"] for row in result["timeline"][0]["subperiods"]] == ["mercury"]


@pytest.mark.parametrize(
    ("month", "day", "window", "samples"),
    (
        (3, 10, ["02:55", "03:10"], ["03:00:00-04:00", "03:10:00-04:00"]),
        (3, 10, ["01:55", "02:30"], ["01:55:00-05:00", "01:59:59-05:00"]),
        (11, 3, ["01:30", "01:30"], ["01:30:00-04:00", "01:30:00-05:00"]),
    ),
)
def test_transit_birth_window_samples_only_valid_endpoints(
    month: int, day: int, window: list[str], samples: list[str]
) -> None:
    result = run(
        "transit_chart",
        {
            "birth_year": 2024,
            "birth_month": month,
            "birth_day": day,
            "birth_timezone": "America/New_York",
            "birth_time_window": window,
            "transit_bodies": ["sun"],
        },
        as_of=AS_OF,
        include=["*"],
        format="json",
    )
    assert result["status"] == "partial"
    assert result["coverage"]["sample_count"] == 2
    assert result["coverage"]["sampled_birth_datetimes"] == [
        f"2024-{month:02d}-{day:02d}T{sample}" for sample in samples
    ]
    assert "natal_reference" not in result
    assert "birth_datetime" not in result["analysis_context"]
    assert "age_years" not in result["analysis_context"]
    assert result["location"]["longitude"] is None
    assert result["location"]["latitude"] is None


def test_transit_birth_day_matches_passages_before_capping() -> None:
    request = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_timezone": "Asia/Shanghai",
        "birth_time_unknown": True,
        "transit_bodies": ["jupiter"],
        "window_start": "2026-01-01T00:00:00Z",
        "window_end": "2027-01-01T00:00:00Z",
    }
    as_of = "2026-01-26T00:00:00Z"
    result = run("transit_chart", request, as_of=as_of, include=["*"], format="json")
    events = result["aspect_events"]
    trines = [
        event
        for event in events
        if event["target"] == "mars" and event["aspect"] == "trine"
    ]
    assert [event["retrograde"] for event in trines] == [True, False]
    assert [event["peak_at_earliest"][:10] for event in trines] == [
        "2026-01-23",
        "2026-04-21",
    ]
    assert [event["peak_at_latest"][:10] for event in trines] == [
        "2026-01-29",
        "2026-04-27",
    ]
    assert "applying" not in trines[0]
    assert trines[1]["applying"] is True
    assert all("_passage" not in event for event in events)

    capped = run(
        "transit_chart",
        request | {"max_hits": 1},
        as_of=as_of,
        include=["*"],
        format="json",
    )
    assert capped["aspect_events"] == events[:1]
    assert capped["aspect_events_total_count"] == len(events)
    assert capped["aspect_events_truncated"] is True

    clipped = run(
        "transit_chart",
        request
        | {
            "window_start": "2026-01-14T00:00:00Z",
            "window_end": "2026-02-01T00:00:00Z",
        },
        as_of=as_of,
        include=["*"],
        format="json",
    )
    crossing = next(
        event
        for event in clipped["aspect_events"]
        if event["target"] == "mars" and event["aspect"] == "trine"
    )
    for field in ("peak_at_earliest", "peak_at_latest"):
        clipped_peak = datetime.fromisoformat(crossing[field].replace("Z", "+00:00"))
        full_peak = datetime.fromisoformat(trines[0][field].replace("Z", "+00:00"))
        # Different scan windows shift the coarse grid; scalar float64 JD roots
        # converge within _brent_root's 1e-8 day (864 us) / 1-ULP (~40 us) bound.
        assert abs(clipped_peak - full_peak) <= timedelta(milliseconds=1)
    assert not any(field.startswith("entry_at") for field in crossing)


def test_transit_point_window_separates_birth_time_and_location_coverage() -> None:
    request = {
        "birth_date": "1990-01-01",
        "birth_time_window": ["12:00", "12:00"],
        "birth_timezone": "Asia/Shanghai",
        "analysis_longitude": 121.47,
        "analysis_latitude": 31.23,
        "analysis_timezone": "Asia/Shanghai",
        "transit_bodies": ["jupiter"],
    }
    partial = run("transit_chart", request, as_of=AS_OF, include=["*"], format="json")
    complete = run(
        "transit_chart",
        request | {"birth_latitude": 31.23, "birth_longitude": 121.47},
        as_of=AS_OF,
        include=["*"],
        format="json",
    )
    assert partial["status"] == "partial"
    assert complete["status"] == "complete"
    assert partial["coverage"]["sample_count"] == 1
    assert "natal_angles" in partial["unavailable_fields"]
    assert "natal_houses" in partial["unavailable_fields"]
    assert partial["analysis_context"]["birth_datetime"] == "1990-01-01T12:00:00+08:00"
    assert partial["natal_reference"]["ascendant"]["longitude"] is None
    assert (
        partial["natal_reference"]["moon"]["longitude"]
        == complete["natal_reference"]["moon"]["longitude"]
    )
    contract = describe_brief_spec(SPECS["transit_chart"])
    assert any(
        "allow omitting both coordinates" in value
        for value in contract["input"]["constraints"]
    )


def test_transit_natal_conjunction_stays_inside_point_window() -> None:
    at = "1996-05-15T02:30:00Z"
    result = run(
        "transit_chart",
        {
            **DEMO,
            "birth_year": 1996,
            "transit_bodies": ["moon"],
            "window_start": at,
            "window_end": at,
        },
        as_of=AS_OF,
        format="json",
    )
    (event,) = result["aspect_events"]
    assert event["target"] == "moon"
    assert event["peak_at"] == at


@pytest.mark.parametrize("orb_limit", [1e-5, 1e-7])
def test_transit_subsecond_orb_distinguishes_entry_peak_and_exit(
    orb_limit: float,
) -> None:
    start = "1996-05-15T02:29:59.800000Z"
    end = "1996-05-15T02:30:00.200000Z"
    result = run(
        "transit_chart",
        {
            **DEMO,
            "birth_year": 1996,
            "transit_bodies": ["moon"],
            "orb_limit": orb_limit,
            "window_start": start,
            "window_end": end,
        },
        as_of=AS_OF,
        format="json",
    )
    (event,) = result["aspect_events"]
    assert event["target"] == "moon"
    instants = [start, event["entry_at"], event["peak_at"], event["exit_at"], end]
    low, entry, peak, exit_at, high = (
        datetime.fromisoformat(t.replace("Z", "+00:00")) for t in instants
    )
    assert low < entry < peak < exit_at < high


@pytest.mark.parametrize("bound", ["window_start", "window_end"])
def test_transit_single_bound_retains_the_full_default_span(bound: str) -> None:
    result = run(
        "transit_chart",
        {**DEMO, bound: "2025-01-01T10:30:00.250000+08:00", "transit_bodies": ["sun"]},
        as_of=AS_OF,
        format="json",
    )
    start, end = (
        datetime.fromisoformat(result[field].replace("Z", "+00:00"))
        for field in ("window_start", "window_end")
    )
    assert end - start == timedelta(days=30, microseconds=-1)


@pytest.mark.parametrize(
    ("earlier", "middle", "later"),
    [
        (
            "2025-01-01T00:00:00Z",
            "2025-01-01T00:00:00.125Z",
            "2025-01-01T00:00:00.250Z",
        ),
        (
            "2016-12-31T23:59:59.999Z",
            "2016-12-31T23:59:60.125000Z",
            "2017-01-01T00:00:00Z",
        ),
    ],
)
def test_transit_uncertain_times_sort_by_utc_instant(
    monkeypatch: pytest.MonkeyPatch, earlier: str, middle: str, later: str
) -> None:
    peaks = iter((later, earlier))
    common = {"source": "moon", "aspect": "trine"}

    def scan(*args: object, **kwargs: object) -> dict[str, object]:
        return {
            "aspect_events": [
                {**common, "target": "sun", "peak_at": next(peaks)},
                {**common, "target": "mars", "peak_at": middle},
            ]
        }

    monkeypatch.setattr(
        "fatebridge.services.western_timing.build_western_timing_tool_payload", scan
    )
    response = calculate_timing_tool(
        "transit_chart",
        birth_year=1996,
        birth_month=5,
        birth_day=15,
        birth_timezone="UTC",
        birth_time_unknown=True,
        analysis_datetime=AS_OF,
    )
    first, second = response["aspect_events"]
    assert first["peak_at_earliest"] == earlier
    assert first["peak_at_latest"] == later
    assert second["peak_at"] == middle


def test_transit_date_bounds_use_utc_and_describe_local_offset() -> None:
    request = {
        "birth_date": "1990-01-01",
        "birth_time": "12:00",
        "birth_timezone": "Asia/Shanghai",
        "birth_latitude": 31.23,
        "birth_longitude": 121.47,
        "transit_bodies": ["jupiter"],
    }
    utc_day = run(
        "transit_chart",
        {**request, "window_start": "2025-04-11", "window_end": "2025-04-11"},
        as_of=AS_OF,
        format="json",
    )
    local_day = run(
        "transit_chart",
        {
            **request,
            "window_start": "2025-04-11T00:00:00+08:00",
            "window_end": "2025-04-11T23:59:59+08:00",
        },
        as_of=AS_OF,
        format="json",
    )
    assert not any(event["is_exact"] for event in utc_day["aspect_events"])
    peaks = [event for event in local_day["aspect_events"] if event["is_exact"]]
    assert len(peaks) == 1
    assert peaks[0]["target"] == "ascendant"
    assert peaks[0]["peak_at"].startswith("2025-04-10T")

    properties = WesternTransitRequest.model_json_schema()["properties"]
    for field in ("window_start", "window_end"):
        assert (
            "without an offset is interpreted in UTC"
            in properties[field]["description"]
        )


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
    spec = SPECS["hellenistic_timing"]
    brief = describe_brief_spec(spec)
    assert "evidence_views" in brief
    assert "_more_views" not in brief["evidence_views"]
    for view_name in ("level_1_timeline", "level_2_timeline", "peak_signs"):
        assert view_name in brief["evidence_views"]

    discovered = discover_specs(
        all_catalog(), tool="hellenistic_timing", detail="brief"
    )
    discovered_views = discovered["tools"][0]["evidence_views"]
    assert "_more_views" not in discovered_views
    for view_name in ("level_1_timeline", "level_2_timeline", "peak_signs"):
        assert view_name in discovered_views

    cap_profile = {
        "technique": "zodiacal_releasing",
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

    fortune_req = WesternHellenisticTimingRequest(
        **DEMO,
        technique="zodiacal_releasing",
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
    assert "summary" not in fortune_full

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


@pytest.mark.parametrize(
    ("birth", "duration_days", "lot", "level", "before_sign", "after_sign"),
    [
        (
            datetime(2000, 1, 1, 15, 0, 17, tzinfo=timezone.utc),
            5400,
            "fortune",
            1,
            "aries",
            "taurus",
        ),
        (
            datetime(2000, 1, 1, 12, tzinfo=timezone.utc),
            6330,
            "spirit",
            2,
            "taurus",
            "sagittarius",
        ),
    ],
    ids=["major-period", "loosing-of-the-bond"],
)
def test_zodiacal_releasing_period_ends_are_exclusive(
    birth: datetime,
    duration_days: int,
    lot: str,
    level: int,
    before_sign: str,
    after_sign: str,
) -> None:
    edge = birth + timedelta(days=duration_days)
    before = edge - timedelta(microseconds=1)
    arguments = {
        "technique": "zodiacal_releasing",
        "birth_year": birth.year,
        "birth_month": birth.month,
        "birth_day": birth.day,
        "birth_hour": birth.hour,
        "birth_minute": birth.minute,
        "birth_second": birth.second,
        "birth_timezone": "UTC",
        "birth_longitude": 0.0,
        "birth_latitude": 0.0,
        "zodiac_type": "tropical",
        "house_system": "whole_sign",
        "lots": [lot],
        "max_level": 4,
        "window_end": edge.isoformat(),
    }
    for start, expected in ((edge, [after_sign]), (before, [before_sign, after_sign])):
        result = run(
            "hellenistic_timing",
            {**arguments, "window_start": start.isoformat()},
            as_of=edge.isoformat(),
            include=["*"],
            format="json",
        )[lot]
        assert [row["sign"] for row in result[f"level_{level}_timeline"]] == expected
        assert result[f"current_level_{level}"]["sign"] == after_sign
        if start == edge:
            for depth in range(1, 5):
                (period,) = result[f"level_{depth}_timeline"]
                active = result[f"current_level_{depth}"]
                assert period["is_active"]
                for field in ("sign", "start", "end"):
                    assert period[field] == active[field]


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
    assert tc["scanned_bodies"] == [
        "sun",
        "mercury",
        "venus",
        "mars",
        "jupiter",
        "saturn",
        "uranus",
        "neptune",
        "pluto",
    ]
    assert "lunar_ingresses_included" not in tc
    assert "lunar_aspects_included" not in tc
    assert "aspect_events_truncated" not in tc
    assert all(ing["id"] != "moon" for ing in tc["ingresses"])
    assert all(ev["source"] != "moon" for ev in tc["aspect_events"])
    assert tc.get("grazing_events")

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

    lunar_res = calculate_timing_tool(
        "transit_chart",
        **DEMO,
        window_start="2026-06-01",
        window_end="2026-06-05",
        transit_bodies=["sun", "moon"],
    )
    assert lunar_res["scanned_bodies"] == ["sun", "moon"]
    assert any(
        ing["kind"] == "sign" and ing["id"] == "moon" for ing in lunar_res["ingresses"]
    )
    assert any(
        ing["kind"] == "house" and ing["id"] == "moon" for ing in lunar_res["ingresses"]
    )
    assert any(ev["source"] == "moon" for ev in lunar_res["aspect_events"])
    assert all(ing["id"] in {"sun", "moon"} for ing in lunar_res["ingresses"])
    assert all(ev["source"] in {"sun", "moon"} for ev in lunar_res["aspect_events"])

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
    assert outer_tc["scanned_bodies"] == outer_bodies
    assert "aspect_events_truncated" not in outer_tc
    assert outer_tc["aspect_events"]
    assert all(ing["id"] in set(outer_bodies) for ing in outer_tc["ingresses"])
    assert all(ev["source"] in set(outer_bodies) for ev in outer_tc["aspect_events"])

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
    assert "hits_truncated" in trunc_range_out["run_metadata"]["warnings"]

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
    assert "hits_truncated" in trunc_snap_out["run_metadata"]["warnings"]

    with pytest.raises(ValidationError):
        WesternTransitRequest(**DEMO, transit_bodies=[])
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
    for mode in ("table", "chart"):
        sp = SPECS["primary_directions"]
        req = sp.request_model.model_validate(
            {
                **DEMO,
                "mode": mode,
                "window_start": "2025-01-01",
                "window_end": "2030-12-31",
            }
        )
        raw = execute_with_receipt(sp, req, options=ExecutionOptions(as_of=AS_OF))
        full = deliver_response(raw, spec=sp, include=["*"])
        assert _walk_non_snake_case(full) == []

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

    dec_res = calculate_timing_tool(
        "decennials",
        **DEMO,
        window_start="2070-01-01",
        window_end="2080-12-31",
    )
    assert dec_res["timeline"]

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

    wt_spec = SPECS["western_timing"]
    wt_req = wt_spec.request_model.model_validate(DEMO)
    wt_raw = execute_with_receipt(
        wt_spec, wt_req, options=ExecutionOptions(as_of=AS_OF)
    )
    wt_proj = deliver_response(wt_raw, spec=wt_spec, fields=["analysis_context"])
    assert "summary" not in wt_proj
    assert "analysis_context" in wt_proj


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
        assert "summary" not in payload
        assert _walk_non_snake_case(payload) == []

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
    assert sp_out["directions"]["secondary_progression"]["sun"]["longitude"] >= 0

    unwin_req = wt_spec.request_model.model_validate(DEMO)
    unwin_raw = execute_with_receipt(
        wt_spec, unwin_req, options=ExecutionOptions(as_of=AS_OF)
    )
    view_out = deliver_response(unwin_raw, spec=wt_spec, include=["given_year"])
    assert "given_year" in view_out["directions"]
    assert view_out["directions"]["given_year"]["ascendant"]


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
            assert (
                size_bytes <= 16384
            ), f"{prof['name']} {ws}..{we} exceeded 16384 B: {size_bytes} B"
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
        == "<=20y (<=366d with transit; transit single-bound default 30d)"
    )
    assert (
        WesternHellenisticTimingRequest.window_policy.compact_badge()
        == "<=120y (profection/decennials<=20y; zr<=100y (L3<=5y, L4<=90d); firdaria<=120y)"
    )
    for model in (
        WesternTransitRequest,
        WesternTimingRequest,
        WesternHellenisticTimingRequest,
    ):
        note = model.window_policy.conditional_note
        assert note is not None
        assert model.window_policy.to_schema_dict()["conditional_note"] == note
        assert note in model.window_policy.describe()


def test_physical_ephemeris_trace_reports_filename_and_bytes_without_digest_overclaim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import types

    import fatebridge.core.astro.physical_sources as ps
    from fatebridge.core.contracts.midpoints import PhysicalEphemerisFile

    manifest = {
        "files": {
            "sepl_18.se1": {"bytes": 24},
        }
    }
    monkeypatch.setattr(ps, "_packaged_manifest", lambda: manifest)

    se1 = tmp_path / "sepl_18.se1"
    se1.write_bytes(b"0" * 24)
    custom = tmp_path / "custom_de440.eph"
    custom.write_bytes(b"1" * 24)

    slots = {
        0: (str(se1), -1000.0, 2000.0, 431),
        1: ("", 0.0, 0.0, 0),
        2: ("", 0.0, 0.0, 0),
    }
    monkeypatch.setattr(
        ps.runtime,
        "swe",
        types.SimpleNamespace(get_current_file_data=lambda slot: slots[slot]),
    )
    monkeypatch.setattr(
        ps,
        "jpl_header",
        lambda path: {
            "start_julian_day_tdb": -1000.0,
            "end_julian_day_tdb": 2000.0,
            "de_number": 440,
        },
    )
    monkeypatch.setattr(ps, "configured_ephemeris_path", lambda: None)

    trace = ps.PhysicalEphemerisTrace()
    trace.observe("sun", "swieph")
    slots[0] = (str(custom), -1000.0, 2000.0, 440)
    trace.observe("moon", "jpl")
    snap = trace.finish()
    assert len(snap["files"]) == 2
    by_name = {f["filename"]: f for f in snap["files"]}

    assert "matches_packaged_manifest" not in by_name["sepl_18.se1"]
    assert "content_digest_status" not in by_name["sepl_18.se1"]
    assert by_name["sepl_18.se1"]["matches_packaged_filename_and_bytes"] is True
    PhysicalEphemerisFile.model_validate(by_name["sepl_18.se1"])

    assert "content_digest_status" not in by_name["custom_de440.eph"]
    assert by_name["custom_de440.eph"]["matches_packaged_filename_and_bytes"] is False
    PhysicalEphemerisFile.model_validate(by_name["custom_de440.eph"])
