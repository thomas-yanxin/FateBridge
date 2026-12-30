"""Unit tests for almanac_window reverse lookup and cross-tradition date_window_search."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

import fatebridge
from fatebridge.core.requests.calendar import (
    AlmanacWindowRequest,
    DateWindowSearchRequest,
)
from fatebridge.utils.errors import ParameterError


def test_almanac_window_ten_year_reverse_lookup_by_day_pillar_and_lunar_date() -> None:
    pillar_res = fatebridge.run(
        "almanac_window",
        {
            "start_date": "2020-01-01",
            "end_date": "2029-12-31",
            "day_pillar_in": ["甲子"],
            "max_days": 80,
        },
        format="json",
    )
    assert pillar_res["status"] == "complete"
    assert pillar_res["scanned_days_count"] == 3653
    assert pillar_res["total_matched_count"] >= 60
    assert all(day["day_pillar"]["ganzhi"] == "甲子" for day in pillar_res["days"])
    assert pillar_res["filters_applied"]["day_pillar_in"] == ["甲子"]

    lunar_res = fatebridge.run(
        "almanac_window",
        {
            "start_date": "2020-01-01",
            "end_date": "2029-12-31",
            "lunar_month": 8,
            "lunar_day": 15,
            "max_days": 20,
        },
        format="json",
    )
    assert lunar_res["total_matched_count"] >= 10
    assert all(
        day["lunar_date"]["month"] == 8 and day["lunar_date"]["day"] == 15
        for day in lunar_res["days"]
    )


@pytest.mark.parametrize(
    ("civil_date", "zone", "sun_sign", "count"),
    [
        ("2024-11-03", "America/New_York", "scorpio", 25),
        ("2024-03-10", "America/New_York", "pisces", 23),
        ("2011-12-30", "Pacific/Apia", "capricorn", 0),
    ],
)
def test_date_window_search_counts_physical_hours(
    civil_date: str,
    zone: str,
    sun_sign: str,
    count: int,
) -> None:
    request = {
        "start_date": civil_date,
        "end_date": civil_date,
        "timezone": zone,
        "granularity": "hour",
        "western": {"planet_in_sign": {"sun": [sun_sign]}},
    }
    result = fatebridge.run("date_window_search", request, format="json")
    assert result["scanned_count"] == count
    assert len(result["matches"]) == count
    if count == 25:
        assert [row["datetime_local"] for row in result["matches"][1:3]] == [
            "2024-11-03T01:00:00-04:00",
            "2024-11-03T01:00:00-05:00",
        ]
    rejected = fatebridge.run(
        "date_window_search", request | {"almanac": {"lunar_month": 5}}, format="json"
    )
    assert rejected["scanned_count"] == count
    assert rejected["matches"] == []


def test_date_window_search_keeps_lord_howe_half_hour_fold() -> None:
    result = fatebridge.run(
        "date_window_search",
        {
            "start_date": "2024-04-07",
            "end_date": "2024-04-07",
            "timezone": "Australia/Lord_Howe",
            "reference_clock": "01:45:00",
            "western": {"planet_in_sign": {"sun": ["aries"]}},
        },
        format="json",
    )
    assert result["scanned_count"] == 2
    assert [row["datetime_local"] for row in result["matches"]] == [
        "2024-04-07T01:45:00+11:00",
        "2024-04-07T01:45:00+10:30",
    ]


def test_almanac_window_mansion_stem_branch_and_span_rejection() -> None:
    filtered = fatebridge.run(
        "almanac_window",
        {
            "start_date": "2026-01-01",
            "end_date": "2026-04-30",
            "day_stem_in": ["jia"],
            "month_branch_in": ["yin"],
            "mansion_28_in": ["角", "心宿", "斗木獬"],
        },
        format="json",
    )
    assert filtered["status"] == "complete"
    assert filtered["filters_applied"]["day_stem_in"] == ["甲"]
    assert filtered["filters_applied"]["month_branch_in"] == ["寅"]
    assert filtered["filters_applied"]["mansion_28_in"] == ["角", "心", "斗"]
    for day in filtered["days"]:
        assert day["day_pillar"]["stem"] == "甲"
        assert day["month_pillar"]["branch"] == "寅"
        assert day["lunar_mansion_28"]["mansion"] in {"角", "心", "斗"}

    with pytest.raises(ValidationError):
        AlmanacWindowRequest(
            start_date="2020-01-01",
            end_date="2022-01-01",
            day_stem_in=["jia"],
        )


def test_date_window_search_cross_tradition_conjunction_and_voc() -> None:
    base = fatebridge.run(
        "date_window_search",
        {
            "start_date": "2026-02-01",
            "end_date": "2026-02-28",
            "almanac": {"huangdao_only": True, "jianchu_in": ["cheng", "kai"]},
            "western": {"planet_in_sign": {"sun": ["aquarius", "pisces"]}},
            "vedic": {"paksha_in": ["shukla"]},
        },
        format="json",
    )
    assert base["status"] == "complete"
    assert base["returned_count"] >= 1
    assert (
        len(json.dumps(base, ensure_ascii=False, separators=(",", ":")).encode())
        <= 10_240
    )
    for row in base["matches"]:
        assert row["almanac"]["is_huangdao"] is True
        assert row["almanac"]["jianchu"] in {"cheng", "kai"}
        assert row["western"]["signs"]["sun"] in {"aquarius", "pisces"}
        assert row["vedic"]["panchanga"]["paksha"] == "shukla"

    voc_filtered = fatebridge.run(
        "date_window_search",
        {
            "start_date": "2026-02-01",
            "end_date": "2026-02-28",
            "western": {
                "exclude_moon_void_of_course": True,
                "moon_phase_in": ["waxing_gibbous", "full_moon"],
            },
        },
        format="json",
    )
    assert voc_filtered["returned_count"] >= 1
    for row in voc_filtered["matches"]:
        assert row["western"]["moon_void_of_course"] is False
        assert row["western"]["moon_phase"] in {"waxing_gibbous", "full_moon"}


def test_date_window_search_granularity_and_ten_year_outer_planets() -> None:
    shichen_res = fatebridge.run(
        "date_window_search",
        {
            "start_date": "2026-02-04",
            "end_date": "2026-02-06",
            "granularity": "shichen",
            "almanac": {"hour_branch_in": ["si"], "huangdao_only": True},
        },
        format="json",
    )
    assert shichen_res["granularity"] == "shichen"
    assert shichen_res["returned_count"] >= 1
    assert all(row["shichen"] == "巳" for row in shichen_res["matches"])

    hour_res = fatebridge.run(
        "date_window_search",
        {
            "start_date": "2026-02-04",
            "end_date": "2026-02-04",
            "granularity": "hour",
            "almanac": {"hour_branch_in": ["wu"]},
            "max_results": 5,
        },
        format="json",
    )
    assert hour_res["granularity"] == "hour"
    assert hour_res["total_matched_count"] == 2

    outer_res = fatebridge.run(
        "date_window_search",
        {
            "start_date": "2022-01-01",
            "end_date": "2026-12-31",
            "western": {"planet_in_sign": {"jupiter": ["aries"]}},
            "max_results": 10,
        },
        format="json",
    )
    assert outer_res["scanned_count"] > 1000
    assert outer_res["returned_count"] == 10
    assert outer_res["truncated"] is True


def test_date_window_search_validation_guards() -> None:
    with pytest.raises(ValidationError):
        DateWindowSearchRequest(start_date="2026-02-01", end_date="2026-02-10")

    with pytest.raises(ParameterError) as exc_info:
        from fatebridge.core.date_window_search import search_date_window

        search_date_window(
            start_date="2026-02-01",
            end_date="2026-02-10",
            granularity="day",
        )
    assert exc_info.value.issues[0]["code"] == "missing_search_predicates"


def test_date_window_search_day_rollover_at_23_matches_hour_stem() -> None:
    feb2_noon = fatebridge.run(
        "date_window_search",
        {
            "start_date": "2026-02-02",
            "end_date": "2026-02-02",
            "granularity": "day",
            "reference_clock": "12:00:00",
            "almanac": {"lunar_month": 12},
        },
        format="json",
    )["matches"][0]
    feb2_day_pillar = feb2_noon["almanac"]["day_pillar"]

    res = fatebridge.run(
        "date_window_search",
        {
            "start_date": "2026-02-01",
            "end_date": "2026-02-02",
            "granularity": "day",
            "reference_clock": "23:30:00",
            "almanac": {
                "day_pillar_in": [feb2_day_pillar],
                "hour_branch_in": ["zi"],
            },
        },
        format="json",
    )
    feb1 = next(
        m for m in res["matches"] if str(m["datetime_local"]).startswith("2026-02-01")
    )
    assert feb1["almanac"]["day_pillar"] == feb2_day_pillar
    assert str(feb1["almanac"]["hour_pillar"]).endswith("子")
