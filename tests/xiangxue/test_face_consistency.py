from __future__ import annotations

from typing import Any

import pytest

from fatebridge.core.xiangxue import FaceReadingRequest, evaluate_face_reading


def _read(**kwargs: Any) -> dict[str, Any]:
    return evaluate_face_reading(FaceReadingRequest.model_validate(kwargs))


@pytest.mark.parametrize(
    "tag,forehead,jaw,length,element,conflict",
    [
        ("jia", 11.7, 12.3, 18.5, "fire", True),
        ("jia", 12.5, 12.3, 18.5, "fire", False),
        ("you", 14.3, 13.3, 17.5, "earth", True),
        ("you", 13.1, 13.3, 17.5, "earth", False),
        ("shen", 15.1, 13.3, 21.5, "wood", True),
        ("shen", 13.1, 15.1, 21.5, "wood", True),
        ("shen", 13.1, 13.3, 21.5, "wood", False),
        ("feng", 13.1, 13.3, 17.5, "earth", True),
        ("feng", 13.1, 15.0, 17.5, "earth", True),
        ("feng", 13.1, 15.2, 17.5, "earth", False),
    ],
)
def test_reported_width_order_is_independent_of_five_element_agreement(
    tag: str, forehead: float, jaw: float, length: float, element: str, conflict: bool
) -> None:
    out = _read(
        subject_element="earth",
        face_geometry={
            "ten_character_type": tag,
            "forehead_width": forehead,
            "cheekbone_width": 15,
            "jaw_width": jaw,
            "face_length": length,
            "bony_prominence": "high" if tag == "jia" else None,
        },
    )
    shape = out["face_shape"]
    assert shape["ten_character_type"]["id"] == tag
    assert shape["ten_character_type"]["mapped_element"] == element
    assert shape["primary_candidates"] == [element]
    assert shape["scores"][element] > 0
    if conflict:
        assert out["status"] == "partial"
        assert out["conflicts"][0]["code"] == "ten_character_geometry_mismatch"
        assert shape["primary_element"] is None and shape["secondary_element"] is None
        assert shape["candidate_only"]
        assert "subject_element_relation" not in shape
    else:
        assert out["conflicts"] == []
        assert shape["primary_element"] == element


@pytest.mark.parametrize("tag,conflict", [("wood", True), ("metal", False)])
def test_only_an_excluded_tag_conflicts_with_a_tie(tag: str, conflict: bool) -> None:
    out = _read(
        face_geometry={
            "five_element_type": tag,
            "forehead_width": 13.5,
            "cheekbone_width": 15,
            "jaw_width": 13.5,
            "face_length": 18,
        }
    )
    shape = out["face_shape"]
    assert shape["reported_five_element_type"] == tag
    assert set(shape["primary_candidates"]) == {"metal", "earth"}
    assert shape["primary_element"] is None
    assert [c["code"] for c in out["conflicts"]] == (
        ["face_shape_mismatch"] if conflict else []
    )


@pytest.mark.parametrize("season", ["summer", "winter"])
def test_explicit_season_takes_priority_and_date_remains_visible(season: str) -> None:
    out = _read(
        analysis_year=2026,
        analysis_month=1,
        analysis_day=5,
        complexion={"season": season, "color": "chi_red", "luster": "luminous"},
    )
    cx = out["complexion_timing"]
    resolution = cx["season_resolution"]
    assert cx["season"] == season and resolution["method"] == "explicit"
    assert resolution["calendar_season"] == "winter"
    assert resolution["calendar_resolution"]["target_date"] == "2026-01-05"
    if season == "summer":
        assert out["status"] == "partial"
        assert out["conflicts"][0]["code"] == "complexion_season_mismatch"
        assert cx["candidate_only"]
        assert cx["five_element_state"] == "wang_prosperous"
    else:
        assert out["conflicts"] == []
        assert not cx["candidate_only"]
        assert cx["five_element_state"] == "si_clashed"


def test_missing_side_paths_point_to_both_current_and_window_records() -> None:
    out = _read(nominal_age=5, age_window_span=1)
    assert set(out["unavailable_fields"]) == {
        "annual_age_site.current_site.anatomical_side",
        "annual_age_site.age_window[0].anatomical_side",
        "annual_age_site.age_window[1].anatomical_side",
        "annual_age_site.age_window[2].anatomical_side",
    }
