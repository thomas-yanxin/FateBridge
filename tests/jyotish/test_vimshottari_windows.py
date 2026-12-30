from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from functools import partial
from typing import Any

import pytest

import fatebridge
from fatebridge.core.jyotish.dasha import (
    ashtottari_dasha,
    chara_dasha,
    vimshottari,
    yogini_dasha,
)

BIRTH_ARGUMENTS = {
    "birth_year": 2000,
    "birth_month": 4,
    "birth_day": 28,
    "birth_timezone": "UTC",
    "birth_longitude": -74.006,
    "birth_latitude": 40.7128,
    "analysis_year": 2025,
    "analysis_timezone": "UTC",
    "year_basis": "savana_360",
}


@pytest.mark.parametrize(
    ("offset", "before", "after"),
    [
        (timedelta(days=2520), ("ketu", "mercury", "saturn"), ("venus",) * 3),
        (timedelta(days=147), ("ketu", "ketu", "mercury"), ("ketu", "venus", "venus")),
        (
            timedelta(days=8, hours=13, minutes=48),
            ("ketu", "ketu", "ketu"),
            ("ketu", "ketu", "venus"),
        ),
    ],
    ids=["mahadasha", "antardasha", "pratyantardasha"],
)
def test_vimshottari_period_ends_are_exclusive(
    offset: timedelta, before: tuple[str, ...], after: tuple[str, ...]
) -> None:
    birth = datetime(2000, 1, 1, tzinfo=timezone.utc)
    edge = birth + offset
    just_before = edge - timedelta(microseconds=1)
    just_after = edge + timedelta(microseconds=1)
    for start, end, expected in (
        (just_before, just_before, [before]),
        (edge, edge, [after]),
        (just_after, just_after, [after]),
        (just_before, edge, [before, after]),
    ):
        result = vimshottari(
            birth,
            0.0,
            end,
            year_basis="savana_360",
            dasha_depth=3,
            window_start=start.isoformat(),
            window_end=end.isoformat(),
        )
        assert [
            (major["lord"], sub["lord"], sub_sub["lord"])
            for major in result["timeline"]
            for sub in major["antardashas"]
            for sub_sub in sub["pratyantardashas"]
        ] == expected


@pytest.mark.parametrize(
    ("calculate", "offset_days", "before", "after", "subperiod"),
    [
        (partial(yogini_dasha, moon_longitude=0.0), 160, "mars", "mercury", True),
        (partial(yogini_dasha, moon_longitude=0.0), 1440, "mars", "mercury", False),
        (partial(ashtottari_dasha, moon_longitude=0.0), 2160, "rahu", "venus", False),
        (
            partial(
                chara_dasha,
                longitudes={
                    "sun": 5.0,
                    "moon": 40.0,
                    "mars": 35.0,
                    "mercury": 15.0,
                    "jupiter": 75.0,
                    "venus": 45.0,
                    "saturn": 105.0,
                    "rahu": 10.0,
                    "ketu": 190.0,
                },
                ascendant=5.0,
            ),
            360,
            "mars",
            "venus",
            False,
        ),
    ],
    ids=["yogini-sub", "yogini-major", "ashtottari-major", "chara-major"],
)
def test_alternate_dasha_period_ends_are_exclusive(
    calculate: Callable[..., dict[str, Any]],
    offset_days: int,
    before: str,
    after: str,
    subperiod: bool,
) -> None:
    birth = datetime(2000, 1, 1, tzinfo=timezone.utc)
    edge = birth + timedelta(days=offset_days)
    just_before = edge - timedelta(microseconds=1)
    just_after = edge + timedelta(microseconds=1)
    for start, end, expected in (
        (just_before, just_before, [before]),
        (edge, edge, [after]),
        (just_after, just_after, [after]),
        (just_before, edge, [before, after]),
    ):
        result = calculate(
            birth,
            analysis=end,
            year_basis="savana_360",
            window_start=start.isoformat(),
            window_end=end.isoformat(),
        )
        active = result["current_sub" if subperiod else "current_major"]
        timeline = result["timeline"]
        rows = (
            [sub for major in timeline for sub in major["antardashas"]]
            if subperiod
            else timeline
        )
        assert active["lord"] == expected[-1]
        assert [row["lord"] for row in rows] == expected


@pytest.mark.parametrize(
    ("birth_fields", "mode", "sample_count", "pada_candidates"),
    [
        ({"birth_time_window": ["10:00", "18:00"]}, "birth_time_window", 17, [3, 4]),
        ({"birth_time_window": ["14:00", "15:00"]}, "birth_time_window", 3, [4]),
        (
            {"birth_month": 5, "birth_day": 25, "birth_time_unknown": True},
            "birth_time_unknown",
            13,
            [1, 2, 3, 4],
        ),
    ],
    ids=["wide", "narrow", "date-only"],
)
def test_vimshottari_uncertain_birth_preserves_sample_agreement(
    birth_fields: dict[str, object],
    mode: str,
    sample_count: int,
    pada_candidates: list[int],
) -> None:
    result = fatebridge.run(
        "vimshottari_dasha", {**BIRTH_ARGUMENTS, **birth_fields}, format="json"
    )
    assert result["status"] == "partial"
    assert result["seed"] == {
        "index": 23,
        "name": "Dhanishta",
        "lord": "mars",
        "pada": pada_candidates[0] if len(pada_candidates) == 1 else None,
        "fraction_elapsed": None,
        "moon_longitude": None,
    }
    assert result["birth_balance"]["lord"] == "mars"
    assert result["timeline_scope"] == {
        "cycle_index": 0,
        "cycle_years": 120,
        "start": None,
        "end": None,
    }
    coverage = result["coverage"]
    assert coverage["mode"] == mode
    assert coverage["sample_count"] == sample_count
    assert len(coverage["evaluated_instants"]) == sample_count
    assert coverage["stability_basis"] == "sampled_instants"
    assert coverage["birth_lord_stable_in_samples"] is True
    assert coverage["seed_pada_candidates"] == pada_candidates
    unavailable = result["unavailable_fields"]
    assert ("seed.pada" in unavailable) == (len(pada_candidates) > 1)
    assert {"timeline_scope.start", "timeline_scope.end"} <= set(unavailable)


def test_vimshottari_uncertain_birth_does_not_publish_sample_cycle_count() -> None:
    result = fatebridge.run(
        "vimshottari_dasha",
        {
            **BIRTH_ARGUMENTS,
            "birth_time_window": ["10:00", "18:00"],
            "window_start": "2112-01-01",
            "window_end": "2113-01-01",
        },
        format="json",
    )
    assert result["timeline_scope"] == dict.fromkeys(
        ("cycle_index", "cycle_years", "start", "end")
    )
    assert {"timeline_scope.cycle_index", "timeline_scope.cycle_years"} <= set(
        result["unavailable_fields"]
    )


def test_uncertain_birth_does_not_publish_alternate_dasha_seeds() -> None:
    result = fatebridge.run(
        "vimshottari_dasha",
        {**BIRTH_ARGUMENTS, "birth_day": 29, "birth_time_unknown": True},
        include=["yogini", "ashtottari"],
        format="json",
    )
    assert result["seed"]["name"] is None
    for view in ("yogini", "ashtottari"):
        assert result[view]["seed_nakshatra"] is None
        assert f"{view}.seed_nakshatra" in result["unavailable_fields"]
    assert result["coverage"]["seed_nakshatra_candidates"] == [
        "Shatabhisha",
        "Purva Bhadrapada",
    ]


def test_uncertain_birth_retains_chara_period_identity_without_sample_dates() -> None:
    result = fatebridge.run(
        "vimshottari_dasha",
        {**BIRTH_ARGUMENTS, "birth_time_window": ["14:00", "14:01"]},
        include=["chara"],
        format="json",
    )
    assert result["chara"]["current_major"] == {
        "sign": "pisces",
        "sign_index": 11,
        "lord": "jupiter",
        "duration_years": 11,
        "start": None,
        "end": None,
    }
    assert all(
        row["start"] is None and row["end"] is None
        for row in result["chara"]["timeline"]
    )
    assert "chara.current_major.start" in result["unavailable_fields"]


def test_uncertain_birth_retains_consistent_ashtottari_applicability() -> None:
    result = fatebridge.run(
        "vimshottari_dasha",
        {
            **BIRTH_ARGUMENTS,
            "birth_time_window": ["05:00", "05:30"],
            "birth_longitude": 100.0,
            "birth_latitude": 0.0,
        },
        include=["ashtottari"],
        format="json",
    )
    assert result["ashtottari"]["applicable"] is False
    assert result["ashtottari"]["applicability_evidence"] == {
        "lagna_lord": "moon",
        "rahu_in_lagna": True,
        "house_from_lagna_lord": None,
    }
    assert (
        "ashtottari.applicability_evidence.house_from_lagna_lord"
        in result["unavailable_fields"]
    )
