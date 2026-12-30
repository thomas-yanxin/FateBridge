"""Regression checks for the evidence exposed by face_reading."""

from __future__ import annotations

from itertools import permutations
from typing import Any

import pytest

from fatebridge.core.xiangxue import FaceReadingRequest, evaluate_face_reading


def _read(**kwargs: Any) -> dict[str, Any]:
    return evaluate_face_reading(FaceReadingRequest.model_validate(kwargs))


@pytest.mark.parametrize(
    "options,first",
    [
        ({"gender": "male"}, "left"),
        ({"gender": "female"}, "right"),
        ({"gender": "female", "laterality_policy": "left_first"}, "left"),
        ({"gender": "male", "laterality_policy": "right_first"}, "right"),
        ({}, None),
    ],
)
def test_directional_age_names_and_ids_agree_with_the_anatomical_side(
    options: dict[str, str], first: str | None
) -> None:
    for age in (20, 23, 29, 46, 52, 56, 58, 62, 66, 68, 72, 74):
        for offset, side in enumerate(
            (first, {"left": "right", "right": "left"}.get(first or ""))
        ):
            out = _read(nominal_age=age + offset, **options)
            row = out["annual_age_site"]["current_site"]
            assert row["anatomical_side"] == side
            if side is None:
                assert out["status"] == "partial"
                assert not row["site_id"].endswith(("_left", "_right"))
                assert not set("左右").intersection(row["name_zh"])
            else:
                assert row["site_id"].endswith("_" + side)
                assert ("左" if side == "left" else "右") in row["name_zh"]
            assert row["name_zh"] in out["classical_citations"][0]["label_zh"]


def test_age_window_reports_each_missing_side_and_retains_source_names() -> None:
    out = _read(nominal_age=28, age_window_span=1)
    assert out["status"] == "partial"
    assert set(out["unavailable_fields"]) == {
        "annual_age_site.age_window[0].anatomical_side",
        "annual_age_site.age_window[2].anatomical_side",
    }
    assert out["annual_age_site"]["age_window"][2]["name_zh"] == "山林"
    out = _read(nominal_age=46, age_window_span=1, gender="female")
    row = out["annual_age_site"]["current_site"]
    assert out["annual_age_site"]["age_window"][1] == row
    assert (row["name_zh"], row["site_id"]) == ("右颧", "quan_right")
    assert (row["source_name_zh"], row["source_site_id"]) == ("左颧", "quan_left")


def test_completed_age_does_not_change_with_redundant_nominal_age() -> None:
    args = dict(
        birth_year=2000,
        birth_month=12,
        birth_day=31,
        analysis_year=2026,
        analysis_month=1,
        analysis_day=1,
        age_system="completed_age",
        gender="female",
        age_window_span=1,
    )
    annual = _read(nominal_age=27, **args)["annual_age_site"]
    assert annual == _read(**args)["annual_age_site"]
    assert annual["completed_age"] == 25
    assert annual["current_site"]["name_zh"] == "中正"
    assert [row["age"] for row in annual["age_window"]] == [24, 25, 26]
    years_only = _read(birth_year=2000, analysis_year=2026)["annual_age_site"]
    assert years_only["completed_age"] is None


@pytest.mark.parametrize(
    "lengths,deviation,grade",
    [
        ((1, 1, 1), 0, "balanced"),
        ((379, 379, 442), 0.035, "balanced"),
        ((358, 358, 484), 0.07, "mild_imbalance"),
        ((357.999, 358, 484.001), 0.07000083333333333, "pronounced_imbalance"),
    ],
)
def test_division_grades_are_permutation_invariant_at_thresholds(
    lengths: tuple[float, float, float], deviation: float, grade: str
) -> None:
    for values in set(permutations(lengths)):
        measurements = dict(zip(("upper", "middle", "lower"), values))
        td = _read(three_divisions=measurements)["three_divisions"]
        assert td["balance_grade"] == grade
        assert td["max_deviation_from_third"] == pytest.approx(deviation)
        assert td["ratios"] == pytest.approx(
            {key: v / sum(values) for key, v in measurements.items()}
        )


def test_division_ties_and_disagreement_do_not_discard_the_reported_category() -> None:
    out = _read(
        three_divisions=dict(upper=350, middle=350, lower=200, category="balanced")
    )
    td = out["three_divisions"]
    assert td["dominant_division"] is None
    assert set(td["dominant_candidates"]) == {"upper", "middle"}
    assert td["reported_category"] == "balanced"
    assert out["conflicts"]
    assert out["status"] == "partial"


def _dimensions(jaw: float = 79, length: float = 125) -> dict[str, float]:
    return dict(
        forehead_width=100, cheekbone_width=100, jaw_width=jaw, face_length=length
    )


@pytest.mark.parametrize("jaw,leaders", [(79, set()), (90, {"earth", "metal"})])
def test_no_five_element_winner_without_unique_positive_evidence(
    jaw: int, leaders: set[str]
) -> None:
    out = _read(face_geometry=_dimensions(jaw), subject_element="earth")
    shape = out["face_shape"]
    assert out["status"] == "partial"
    assert shape["primary_element"] is None and shape["secondary_element"] is None
    assert set(shape["primary_candidates"]) == leaders
    assert max(shape["scores"].values()) == (2 if leaders else 0)
    assert "subject_element_relation" not in shape
    assert "favorable_pair_zh" not in shape
    assert all("verse_quote" not in c for c in out["classical_citations"])


def test_secondary_shape_requires_unique_positive_evidence() -> None:
    shape = _read(face_geometry=_dimensions(length=150))["face_shape"]
    assert shape["primary_element"] == "wood"
    assert shape["secondary_element"] is None
    tied = _read(
        face_geometry={
            **_dimensions(),
            "bony_prominence": "high",
            "flesh_fullness": "moderate",
        }
    )
    assert tied["status"] == "partial"
    assert tied["face_shape"]["primary_element"] == "wood"
    assert tied["face_shape"]["secondary_element"] is None
    assert set(tied["face_shape"]["secondary_candidates"]) == {"metal", "fire"}


def test_face_shape_preserves_distinct_observed_and_derived_tags() -> None:
    reported = _read(face_geometry={"ten_character_type": "jia"})["face_shape"]
    assert reported["primary_element"] == "fire"
    assert reported["classification_method"] == "mapped_from_ten_character"
    assert reported["ten_character_type"]["evidence_type"] == "project_convention"
    out = _read(
        face_geometry={
            **_dimensions(length=150),
            "five_element_type": "earth",
            "ten_character_type": "jia",
        }
    )
    assert out["status"] == "partial" and out["conflicts"]
    shape = out["face_shape"]
    assert shape["reported_five_element_type"] == "earth"
    assert shape["ten_character_type"]["mapped_element"] == "fire"
    assert shape["primary_candidates"] == ["wood"]
    assert shape["primary_element"] is None


@pytest.mark.parametrize(
    "school,selected,excluded",
    [
        ("parent_palace", "fu_mu", "xiang_mao"),
        ("appearance_palace", "xiang_mao", "fu_mu"),
    ],
)
def test_twelfth_palace_reference_and_interpretation_use_one_school(
    school: str, selected: str, excluded: str
) -> None:
    out = _read(
        twelfth_palace_school=school,
        palaces=[dict(palace_id=selected, status="balanced")],
        include_reference_tables=True,
    )
    assert out["conflicts"] == []
    reference = out["reference_tables"]["twelve_palaces"]
    assert len(reference) == 12 and selected in reference and excluded not in reference
    assert (
        reference[selected]["name_zh"]
        == out["palaces_and_structures"]["twelfth_palace_definition"]["name_zh"]
    )
    mismatch = _read(
        twelfth_palace_school=school,
        palaces=[dict(palace_id=excluded, status="balanced")],
    )
    assert mismatch["status"] == "partial"
    assert mismatch["conflicts"][0]["code"] == "twelfth_palace_school_mismatch"
    assert mismatch["palaces_and_structures"]["palaces"][0].get("assessment") is None


@pytest.mark.parametrize(
    "flag,value",
    [
        ("focus_clear", False),
        ("pose_frontal", False),
        ("beauty_filter_detected", True),
        ("lighting_calibrated", False),
    ],
)
def test_unreliable_images_keep_observations_without_personal_assessments(
    flag: str, value: bool
) -> None:
    out = _read(
        nominal_age=46,
        gender="female",
        observation_basis="image_observed",
        image_quality={"lighting_calibrated": True, flag: value},
        complexion=dict(color="chi_red", luster="luminous", season="summer"),
        face_geometry={**_dimensions(length=150), "confidence": 1.0},
        three_divisions=dict(upper=1, middle=1, lower=2),
        palaces=[
            dict(palace_id="fu_mu", status="balanced"),
            dict(
                palace_id="ming_gong", status="balanced", observation_basis="measured"
            ),
        ],
        five_mountains=dict(central_nose="full_bright"),
        four_rivers=dict(ear_jiang="balanced"),
        five_officials=dict(ear_caiting="balanced"),
    )
    assert out["status"] == "partial"
    assert out["annual_age_site"]["current_site"]["anatomical_side"] == "right"
    cx = out["complexion_timing"]
    assert cx["color"] == "chi_red" and cx["luster"] == "luminous"
    assert cx["reliability"] == "unreliable_due_to_imaging"
    assert cx.get("luster_assessment") is None and cx.get("state_note_zh") is None
    assert out["face_shape"]["ratios"]["length_to_width"] == 1.5
    assert out["face_shape"].get("primary_element") is None
    assert out["three_divisions"]["ratios"]["lower"] == 0.5
    assert out["three_divisions"].get("balance_grade") is None
    st = out["palaces_and_structures"]
    assert st["palaces"][0].get("assessment") is None
    assert st["palaces"][1]["assessment"] == "favorable"
    assert st["five_mountains"].get("alignment") is None
    assert st["four_rivers"].get("clarity") is None
    assert st["five_officials"].get("well_formed_count") is None
    assert st["five_officials"]["items"][0]["status"] == "balanced"


def test_zero_confidence_withholds_assessment_without_an_arbitrary_cutoff() -> None:
    out = _read(
        complexion=dict(
            color="chi_red", luster="luminous", season="summer", confidence=0
        )
    )
    assert out["status"] == "partial"
    assert out["complexion_timing"].get("luster_assessment") is None
    out = _read(
        observation_basis="image_observed",
        image_quality=dict(
            lighting_calibrated=True,
            focus_clear=True,
            pose_frontal=True,
            beauty_filter_detected=False,
        ),
        complexion=dict(color="chi_red", luster="luminous", season="summer"),
    )
    assert out["complexion_timing"]["candidate_only"]
    assert out["complexion_timing"]["luster_assessment"] == "auspicious_bright"


def test_citations_distinguish_verified_text_from_rule_summaries() -> None:
    out = _read(
        nominal_age=101,
        gender="female",
        three_divisions=dict(upper=1, middle=1, lower=1),
        face_geometry=dict(five_element_type="metal"),
        five_mountains=dict(central_nose="balanced"),
        four_rivers=dict(ear_jiang="balanced"),
        five_officials=dict(ear_caiting="balanced"),
        complexion=dict(color="chi_red", season="summer"),
    )
    for item in out["classical_citations"]:
        if item["evidence_type"] == "quotation":
            assert item["verse_quote"] and item["locator_zh"]
            assert item["rule_id"] in {
                "annual_age_1",
                "face_shape_metal",
                "complexion_seasons",
            }
        else:
            assert item["evidence_type"] in {"paraphrase", "project_convention"}
            assert item["summary_zh"] and "verse_quote" not in item


def test_metal_width_difference_includes_the_exact_twelve_percent_boundary() -> None:
    shape = _read(face_geometry={**_dimensions(98, 135), "forehead_width": 110})[
        "face_shape"
    ]
    assert (shape["primary_element"], shape["secondary_element"]) == ("metal", "wood")


def test_incomplete_structure_sets_keep_counts_without_overall_judgment() -> None:
    out = _read(
        five_mountains={"central_nose": "balanced"},
        four_rivers={"ear_jiang": "balanced"},
    )
    assert out["status"] == "partial"
    st = out["palaces_and_structures"]
    assert st["five_mountains"].get("alignment") is None
    assert st["four_rivers"].get("clarity") is None
    for key in ["five_mountains", "four_rivers"]:
        assert st[key]["favorable_count"] == st[key]["observed_count"] == 1


def test_lunar_new_year_age_uses_selected_calendar_in_the_window() -> None:
    out = _read(
        birth_year=2000,
        birth_month=12,
        birth_day=31,
        analysis_year=2026,
        analysis_month=1,
        analysis_day=1,
        gender="female",
        nominal_age_basis="lunar_new_year",
        age_window_span=1,
    )
    annual = out["annual_age_site"]
    assert annual["nominal_age"] == 26
    assert annual["completed_age"] == 25
    assert [row["age"] for row in annual["age_window"]] == [25, 26, 27]
    assert out["school_policies"]["nominal_age_basis"] == "lunar_new_year"


def test_winter_season_resolution_identifies_calendar_date_boundaries() -> None:
    out = _read(
        analysis_year=2026,
        analysis_month=1,
        analysis_day=1,
        complexion={"color": "chi_red"},
    )
    season = out["complexion_timing"]["season_resolution"]
    assert season["method"] == "solar_term_date"
    assert season["season_start_date"] == "2025-11-07"
    assert season["next_season_term_date"] == "2026-02-04"


def test_low_quality_tag_preserves_the_character_without_deriving_an_element() -> None:
    shape = _read(
        observation_basis="image_observed",
        image_quality={"focus_clear": False},
        face_geometry={"ten_character_type": "jia"},
    )["face_shape"]
    assert shape["ten_character_type"]["id"] == "jia"
    assert "mapped_element" not in shape["ten_character_type"]
    assert shape["primary_element"] is None


def test_age_window_preserves_inactive_palace_as_a_source_only():
    result = _read(
        nominal_age=17,
        gender="male",
        twelfth_palace_school="appearance_palace",
        age_window_span=2,
    )
    annual = result["annual_age_site"]
    assert result["status"] == "partial"
    assert annual["current_site"]["source_palace_id"] == "fu_mu"
    assert annual["current_site"]["palace_id"] is None
    assert annual["age_window"][2] == annual["current_site"]
    assert "annual_age_site.age_window[3].palace_id" in result["unavailable_fields"]
    assert annual["age_window"][4]["palace_id"] == "guan_lu"


@pytest.mark.parametrize(
    "school,palace", [("appearance_palace", "fu_mu"), ("parent_palace", "xiang_mao")]
)
def test_excluded_palace_cannot_receive_a_complexion_assessment(school, palace):
    result = _read(
        twelfth_palace_school=school,
        complexion={
            "color": "qing_green_blue",
            "luster": "luminous",
            "season": "spring",
            "target_palace": palace,
        },
    )
    assert result["status"] == "partial"
    assert result["conflicts"][0]["code"] == "twelfth_palace_school_mismatch"
    assert result["complexion_timing"]["target_palace"] == palace
    assert result["complexion_timing"].get("luster_assessment") is None
