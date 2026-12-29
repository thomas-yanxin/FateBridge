"""年龄推进点 / Age Point (Huber) — verified by the technique's geometric invariants.

星阙/horosa computes Age Point in a closed backend with no readable source and no
golden fixture, so — unlike 波斯向运 — there is no byte-oracle to lock against. The
Huber technique is, however, fully public and geometrically determined: the point
leaves the Ascendant, sweeps the 12 Koch houses 6 years apiece, and returns to the
Ascendant after 72 years. We verify exactly those invariants on a synthetic chart
(exact cusps, so the assertions are exact) plus a real end-to-end cast.
"""

from __future__ import annotations

import math

import pytest

from fatebridge.core.astro.astrology_lifespan import (
    _house_containing,
    build_age_point_payload,
)
from fatebridge.services.western_lifespan import calculate_age_point

_EQUAL_CUSPS = [i * 30.0 for i in range(12)]


def _point_at(points: list[dict], age: int) -> dict:
    return next(p for p in points if p["age"] == age)


def test_starts_at_ascendant() -> None:
    payload = build_age_point_payload({}, _EQUAL_CUSPS, max_age_years=72.0)
    start = _point_at(payload["points"], 0)
    assert start["longitude"] == 0.0
    assert start["house"] == 1


def test_six_years_per_house_and_cycle_closure() -> None:
    payload = build_age_point_payload({}, _EQUAL_CUSPS, max_age_years=72.0)
    points = payload["points"]
    assert _point_at(points, 6)["house"] == 2
    assert _point_at(points, 6)["longitude"] == 30.0
    assert _point_at(points, 36)["house"] == 7
    assert _point_at(points, 72)["longitude"] == 0.0
    assert _point_at(points, 72)["house"] == 1


def test_equal_house_speed_is_five_degrees_per_year() -> None:
    payload = build_age_point_payload({}, _EQUAL_CUSPS, max_age_years=12.0)
    assert _point_at(payload["points"], 3)["longitude"] == 15.0


def test_conjunction_age_is_exact() -> None:
    payload = build_age_point_payload({"sun": 15.0}, _EQUAL_CUSPS, max_age_years=72.0)
    contacts = payload["contacts"]
    assert contacts[0]["id"] == "sun"
    assert contacts[0]["age"] == 3.0
    assert _point_at(payload["points"], 3)["aspect_to"] == "sun"


def test_conjunction_recurs_each_72_year_cycle() -> None:
    payload = build_age_point_payload({"sun": 15.0}, _EQUAL_CUSPS, max_age_years=80.0)
    sun_ages = [c["age"] for c in payload["contacts"] if c["id"] == "sun"]
    assert sun_ages == [3.0, 75.0]


_BIRTH = dict(
    birth_year=2000,
    birth_month=12,
    birth_day=10,
    birth_hour=9,
    birth_minute=55,
    birth_timezone="Asia/Shanghai",
    birth_longitude=120.45,
    birth_latitude=32.54,
)


def test_end_to_end_age_point() -> None:
    result = calculate_age_point(max_age_years=72.0, **_BIRTH)
    assert result.get("error") is None, result
    points = result["points"]
    assert len(points) == 73
    assert points[0]["house"] == 1
    assert points[0]["age"] == 0
    assert points[72]["longitude"] == points[0]["longitude"]
    assert all(1 <= p["house"] <= 12 for p in points)
    assert result["analysis_context"]["house_system"] == "koch"


@pytest.mark.parametrize("ascendant", [0, 1, 3.038038378856752, 60, 120])
def test_age_point_keeps_the_preceding_float_in_the_preceding_house(
    ascendant: float | int,
) -> None:
    cusps = [(ascendant + index * 30) % 360 for index in range(12)]
    for house, cusp in enumerate(cusps):
        assert _house_containing(cusp, cusps)[0] == house
        containing, fraction = _house_containing(math.nextafter(cusp, -math.inf), cusps)
        assert containing == (house - 1) % 12
        assert 0 < fraction < 1


def test_age_point_orders_near_cycle_end_before_the_exact_cycle_closure() -> None:
    cusps = [1 + index * 30 for index in range(12)]
    result = build_age_point_payload(
        {"sun": 1, "moon": math.nextafter(1.0, -math.inf)},
        cusps,
        max_age_years=72,
    )
    assert [row["id"] for row in result["contacts"]] == ["moon", "sun"]


def test_age_point_year_annotation_does_not_round_the_contact_twice() -> None:
    result = build_age_point_payload(
        {"sun": 12.505}, [index * 30 for index in range(12)], max_age_years=6
    )
    assert result["contacts"][0]["age"] == 2.5
    assert result["points"][2]["aspect_to"] is None
    assert result["points"][3]["aspect_to"] == "sun"
