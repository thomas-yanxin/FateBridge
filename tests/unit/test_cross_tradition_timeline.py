"""Unit tests for Cross-Tradition Timeline Alignment (cross_tradition_timeline)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fatebridge.core.contracts.timeline_alignment import CrossTraditionTimelineOutput
from fatebridge.core.requests.timeline_alignment import CrossTraditionTimelineRequest
from fatebridge.services.timeline_alignment import calculate_cross_tradition_timeline
from fatebridge.utils.civil_time import parse_iso_datetime


def test_cross_tradition_timeline_all_five_traditions_sorted_utc() -> None:
    req = CrossTraditionTimelineRequest(
        name="Test Subject",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        gender="male",
        birth_place="北京",
        window_start="2026-01-01",
        window_end="2027-12-31",
        traditions=["bazi", "ziwei", "western", "vedic", "guolao"],
    )
    res = calculate_cross_tradition_timeline(**req.service_inputs())
    validated = CrossTraditionTimelineOutput.model_validate(
        res, context={"full_result": True}
    )
    assert validated.status == "complete"
    assert res["unavailable_traditions"] == []
    assert set(res["coverage"]["included_traditions"]) == {
        "bazi",
        "ziwei",
        "western",
        "vedic",
        "guolao",
    }
    events = res["events"]
    assert len(events) > 0
    assert {ev["tradition"] for ev in events} == {
        "bazi",
        "ziwei",
        "western",
        "vedic",
        "guolao",
    }
    assert {ev["event_kind"] for ev in events} >= {
        "liunian_year",
        "dayun_period",
        "ziwei_decadal",
        "ziwei_yearly",
        "vimshottari_mahadasha",
        "vimshottari_antardasha",
        "firdaria_major",
        "dongwei_daxian",
    }
    timestamps = [parse_iso_datetime(ev["at"]) for ev in events]
    assert timestamps == sorted(timestamps)
    for ev in events:
        assert ev["at"].endswith("Z")
        assert ev["tradition"] in {"bazi", "ziwei", "western", "vedic", "guolao"}
        assert isinstance(ev["facts"], dict)
    assert "summary" not in res
    assert "synthesized_score" not in res


def test_cross_tradition_timeline_unknown_gender_marks_ziwei_unavailable() -> None:
    req = CrossTraditionTimelineRequest(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        gender="unknown",
        birth_place="北京",
        window_start="2026-01-01",
        window_end="2027-12-31",
        traditions=["bazi", "ziwei", "western", "vedic"],
    )
    res = calculate_cross_tradition_timeline(**req.service_inputs())
    validated = CrossTraditionTimelineOutput.model_validate(
        res, context={"full_result": True}
    )
    assert validated.status == "partial"
    assert set(res["coverage"]["included_traditions"]) == {"bazi", "western", "vedic"}
    assert res["unavailable_traditions"] == [
        {
            "tradition": "ziwei",
            "reason": "gender_unknown",
            "missing_prerequisites": ["gender"],
        }
    ]


def test_cross_tradition_timeline_unknown_birth_time_marks_timed_traditions_unavailable() -> (
    None
):
    req = CrossTraditionTimelineRequest(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_time_unknown=True,
        gender="female",
        birth_place="北京",
        window_start="2026-01-01",
        window_end="2027-12-31",
        traditions=["bazi", "ziwei", "western", "vedic", "guolao"],
    )
    res = calculate_cross_tradition_timeline(**req.service_inputs())
    validated = CrossTraditionTimelineOutput.model_validate(
        res, context={"full_result": True}
    )
    assert validated.status == "partial"
    assert res["coverage"]["included_traditions"] == ["bazi"]
    unavailable_map = {row["tradition"]: row for row in res["unavailable_traditions"]}
    assert set(unavailable_map.keys()) == {"ziwei", "western", "vedic", "guolao"}
    for trad, row in unavailable_map.items():
        assert row["reason"] == "birth_time_unknown"
        assert "birth_hour" in row["missing_prerequisites"]


def test_cross_tradition_timeline_request_window_validation() -> None:
    with pytest.raises(ValidationError):
        CrossTraditionTimelineRequest(
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            birth_hour=10,
            birth_place="北京",
            window_start="2020-01-01",
            window_end="2031-01-02",
        )
    with pytest.raises(ValidationError):
        CrossTraditionTimelineRequest(
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            birth_hour=10,
            birth_place="北京",
            window_start="2027-01-01",
            window_end="2026-01-01",
        )
