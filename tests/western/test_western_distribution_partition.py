"""Bound walks partition the supplied zodiacal arc without epsilon jumps."""

import math
from fractions import Fraction

import pytest

from fatebridge.core.astro.astrology_lifespan import (
    _bound_segments_from,
    _true_obliquity_tt,
    build_distributions_payload,
)
from fatebridge.core.astro.geometry import oblique_ascension_for_longitude
from fatebridge.core.astro.western_points import resolve_egyptian_bound
from fatebridge.core.predictive._common import (
    build_natal_subject,
    build_predictive_birth_info,
)
from tests.support.transports import SPECS, business

ASCENDANT = 3.038038378856752
SIGNS = (
    "aries",
    "taurus",
    "gemini",
    "cancer",
    "leo",
    "virgo",
    "libra",
    "scorpio",
    "sagittarius",
    "capricorn",
    "aquarius",
    "pisces",
)


def test_ordinary_origin_does_not_skip_mars_and_saturn_bound_periods() -> None:
    segments = _bound_segments_from(ASCENDANT, 90)
    aries = [row for row in segments if row["sign"] == "aries"]
    assert [row["bound"]["bound_lord"] for row in aries] == [
        "jupiter",
        "venus",
        "mercury",
        "mars",
        "saturn",
    ]
    for row, boundary in zip(aries, [6, 12, 20, 25, 30]):
        assert row["exit_arc"] == Fraction(boundary) - Fraction(ASCENDANT)
    assert aries[3]["exit_arc"] - aries[3]["enter_arc"] == 5
    assert aries[4]["exit_arc"] - aries[4]["enter_arc"] == 5


def test_body_on_a_bound_boundary_belongs_to_the_entered_half_open_period() -> None:
    value = build_distributions_payload(
        {"ascendant": {"longitude": ASCENDANT}, "sun": {"longitude": 20.0}},
        time_key="ptolemy",
        max_age_years=30,
    )
    containing = [
        row
        for row in value["periods"]
        if any(p["planet"] == "sun" for p in row["participants"])
    ]
    assert len(containing) == 1
    assert containing[0]["distributor"] == "mars"
    assert containing[0]["start_age_years"] == round(20 - ASCENDANT, 3)


def test_southern_polar_bounds_follow_the_rising_horizon() -> None:
    value = build_distributions_payload(
        {
            "ascendant": {"longitude": 172.7062603297054},
            "sun": {"longitude": 171.0},
        },
        time_key="ptolemy",
        max_age_years=40,
        birth_latitude=-80,
        obliquity=23.437679625569384,
    )
    assert value["direction_model"] == "oblique_ascension"
    assert [row["distributor"] for row in value["periods"]] == [
        "mars",
        "jupiter",
        "venus",
        "mercury",
    ]
    assert [row["start_age_years"] for row in value["periods"]] == [
        0.0,
        2.472,
        8.704,
        31.911,
    ]
    assert [row["distributor"] for row in value["periods"] if row["participants"]] == [
        "jupiter"
    ]


def test_bounds_keep_the_explicit_fallback_past_the_polar_tangency() -> None:
    value = build_distributions_payload(
        {"ascendant": {"longitude": 172.7062603297054}},
        time_key="ptolemy",
        max_age_years=160,
        birth_latitude=-80,
        obliquity=23.437679625569384,
    )
    assert value["direction_model"] == "zodiacal_circumpolar_fallback"
    assert value["periods"][-1]["end_age_years"] == 160


def test_a_positive_initial_remainder_is_never_replaced_with_the_rest_of_the_sign() -> (
    None
):
    asc = math.nextafter(6.0, 0.0)
    rows = _bound_segments_from(asc, 2)
    assert rows[0]["bound"]["bound_lord"] == "jupiter"
    assert rows[0]["exit_arc"] == Fraction(6) - Fraction(asc) > 0
    assert rows[1]["bound"]["bound_lord"] == "venus"


@pytest.mark.parametrize("sign_index", range(12))
def test_all_sign_origins_have_contiguous_nonempty_cells_and_correct_midpoint_labels(
    sign_index,
) -> None:
    origin = Fraction(sign_index * 30 + ASCENDANT)
    rows = _bound_segments_from(float(origin), 90)
    assert rows[0]["enter_arc"] == 0 and rows[-1]["exit_arc"] == 90
    for index, row in enumerate(rows):
        left, right = row["enter_arc"], row["exit_arc"]
        assert left < right
        if index:
            assert rows[index - 1]["exit_arc"] == left
        else:
            pass
        midpoint = (origin + (left + right) / 2) % 360
        assert row["sign"] == SIGNS[int(midpoint // 30)]
        assert (
            row["bound"]["segment_start_degree"]
            <= midpoint % 30
            < row["bound"]["segment_end_degree"]
        )
        assert (
            right - left
            <= row["bound"]["segment_end_degree"] - row["bound"]["segment_start_degree"]
        )


@pytest.mark.parametrize("time_key", ["ptolemy", "naibod"])
def test_correct_bound_sequence_reaches_rest_mcp_cli(
    time_key: str, surface_calls
) -> None:
    spec = SPECS["western_lifespan_technique"]
    inputs = dict(
        technique="bounds_directions",
        birth_year=2001,
        birth_month=5,
        birth_day=22,
        birth_hour=2,
        birth_minute=8,
        birth_timezone="UTC",
        birth_longitude=0,
        birth_latitude=40,
        time_key=time_key,
        max_age_years=90,
    )
    fields = [
        "direction_model",
        "periods",
        "rate_deg_per_year",
        "natal_reference.ascendant.longitude",
    ]
    query = [("fields", field) for field in fields]
    http, protocol, code, cli = surface_calls(
        spec,
        inputs,
        params=query,
        options={"fields": fields},
        flags=["--fields", *fields],
    )
    assert http.status_code == 200, http.text
    assert code == 0 and not protocol.is_error
    values = [http.json(), cli, protocol.structured_content]
    assert business(values[0]) == business(values[1]) == business(values[2])
    birth_info = build_predictive_birth_info(
        **{
            k: v
            for k, v in inputs.items()
            if k
            in {
                "birth_year",
                "birth_month",
                "birth_day",
                "birth_hour",
                "birth_minute",
                "birth_timezone",
                "birth_longitude",
                "birth_latitude",
            }
        }
    )
    natal_subject = build_natal_subject(birth_info)
    obl = _true_obliquity_tt(natal_subject.tt.as_float())
    asc_lon = values[0]["natal_reference"]["ascendant"]["longitude"]
    oa_asc = oblique_ascension_for_longitude(asc_lon, latitude=40.0, obliquity=obl)
    oa_20 = oblique_ascension_for_longitude(20.0, latitude=40.0, obliquity=obl)
    assert oa_asc is not None and oa_20 is not None
    expected_oa_arc = (oa_20 - oa_asc) % 360.0
    for value in values:
        assert value["direction_model"] == "oblique_ascension"
        aries = [row for row in value["periods"] if row["sign"] == "aries"]
        assert [row["distributor"] for row in aries] == [
            "jupiter",
            "venus",
            "mercury",
            "mars",
            "saturn",
        ]
        rate = value["rate_deg_per_year"]
        assert aries[3]["start_age_years"] == round(expected_oa_arc / rate, 3)
        assert aries[3]["start_age_years"] != round((20 - asc_lon) / rate, 3)


@pytest.mark.parametrize("degree", [-1.0, 30.0, math.inf, -math.inf, math.nan])
def test_invalid_bound_coordinate_cannot_become_a_plausible_lord(degree) -> None:
    with pytest.raises(ValueError):
        resolve_egyptian_bound("aries", degree)


@pytest.mark.parametrize(
    "degree,lord",
    [
        (0.0, "jupiter"),
        (math.nextafter(6.0, 0.0), "jupiter"),
        (6.0, "venus"),
        (math.nextafter(30.0, 0.0), "saturn"),
    ],
)
def test_bound_membership_retains_half_open_coordinates(degree, lord: str) -> None:
    assert resolve_egyptian_bound("aries", degree)["bound_lord"] == lord
