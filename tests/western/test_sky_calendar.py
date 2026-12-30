"""Behavior tests for the pure astronomical sky calendar."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

import fatebridge


def test_sky_calendar_2026_eclipses_equinox_and_mercury_station(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    out = fatebridge.run(
        "sky_calendar",
        {
            "start_date": "2026-02-15",
            "end_date": "2026-03-25",
            "timezone": "Asia/Shanghai",
        },
        include=["audit"],
        format="json",
    )
    events = out["events"]
    assert events == sorted(events, key=lambda ev: ev["at_utc"])
    assert out["events_total_count"] == len(events)
    assert out["events_truncated"] is False

    solar_eclipses = [
        e
        for e in events
        if e["event_type"] == "eclipse" and e["eclipse_body"] == "solar"
    ]
    assert len(solar_eclipses) == 1
    assert solar_eclipses[0]["at_utc"].startswith("2026-02-17T12:11")
    assert solar_eclipses[0]["eclipse_kind"] == "annular"
    assert solar_eclipses[0]["sign"] == "aquarius"

    lunar_eclipses = [
        e
        for e in events
        if e["event_type"] == "eclipse" and e["eclipse_body"] == "lunar"
    ]
    assert len(lunar_eclipses) == 1
    assert lunar_eclipses[0]["at_utc"].startswith("2026-03-03T11:33")
    assert lunar_eclipses[0]["eclipse_kind"] == "total"
    assert lunar_eclipses[0]["sign"] == "virgo"

    sun_aries = [
        e
        for e in events
        if e["event_type"] == "ingress"
        and e["body"] == "sun"
        and e["to_sign"] == "aries"
    ]
    assert len(sun_aries) == 1
    solar_terms = fatebridge.run(
        "solar_terms_for_year",
        {"analysis_year": 2026, "analysis_timezone": "UTC", "jieqis": ["春分"]},
        format="json",
    )
    spring_dt = datetime.fromisoformat(
        solar_terms["solar_terms"][0]["datetime_with_offset"]
    )
    ingress_dt = datetime.fromisoformat(sun_aries[0]["at_utc"].replace("Z", "+00:00"))
    assert abs((ingress_dt - spring_dt).total_seconds()) < 60.0

    merc_stations = [
        e for e in events if e["event_type"] == "station" and e["body"] == "mercury"
    ]
    assert {e["station_type"] for e in merc_stations} == {
        "station_retrograde",
        "station_direct",
    }


def test_sky_calendar_filters_sidereal_and_byte_budget() -> None:
    march_default = fatebridge.run(
        "sky_calendar",
        {
            "start_date": "2026-03-01",
            "end_date": "2026-03-31",
            "timezone": "Asia/Shanghai",
        },
        format="json",
    )
    byte_len = len(
        json.dumps(march_default, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
    )
    assert byte_len <= 10_240, f"sky_calendar March default too large: {byte_len}"

    only_lun = fatebridge.run(
        "sky_calendar",
        {
            "start_date": "2026-03-01",
            "end_date": "2026-03-31",
            "event_types": ["lunation"],
        },
        format="json",
    )
    assert only_lun["events"]
    assert all(e["event_type"] == "lunation" for e in only_lun["events"])

    no_moon_aspects = fatebridge.run(
        "sky_calendar",
        {
            "start_date": "2026-03-01",
            "end_date": "2026-03-10",
            "event_types": ["mundane_aspect"],
            "include_lunar_aspects": False,
        },
        format="json",
    )
    with_moon_aspects = fatebridge.run(
        "sky_calendar",
        {
            "start_date": "2026-03-01",
            "end_date": "2026-03-10",
            "event_types": ["mundane_aspect"],
            "include_lunar_aspects": True,
        },
        format="json",
    )
    assert len(with_moon_aspects["events"]) > len(no_moon_aspects["events"])
    assert all(
        "moon" not in (e["body_a"], e["body_b"]) for e in no_moon_aspects["events"]
    )

    trop_ing = fatebridge.run(
        "sky_calendar",
        {
            "start_date": "2026-03-01",
            "end_date": "2026-03-31",
            "event_types": ["ingress"],
            "bodies": ["sun"],
            "zodiac_type": "tropical",
        },
        format="json",
    )
    sid_ing = fatebridge.run(
        "sky_calendar",
        {
            "start_date": "2026-03-01",
            "end_date": "2026-03-31",
            "event_types": ["ingress"],
            "bodies": ["sun"],
            "zodiac_type": "sidereal",
        },
        format="json",
    )
    assert trop_ing["events"][0]["to_sign"] == "aries"
    assert sid_ing["events"][0]["to_sign"] == "pisces"

    too_wide = fatebridge.run(
        "sky_calendar",
        {"start_date": "2026-01-01", "end_date": "2027-06-01"},
        format="json",
    )
    assert too_wide["error_code"] == "validation_error"
    assert too_wide["issues"][0]["code"] == "time_window_too_wide"
