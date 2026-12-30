"""Oracle tests for deterministic classical physiognomy (面相) rule calculation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fatebridge.core.xiangxue import (
    FaceReadingOutput,
    FaceReadingRequest,
    evaluate_face_reading,
)


def test_annual_age_sites_cover_1_to_100_and_wrap_above_100() -> None:
    """Every age from 1 to 100 resolves deterministically with citation, and 101 wraps to 1."""
    for age in range(1, 101):
        req = FaceReadingRequest(nominal_age=age, gender="male")
        out = evaluate_face_reading(req)
        FaceReadingOutput.model_validate(out, context={"full_result": True})
        site = out["annual_age_site"]["current_site"]
        assert site["age"] == age
        assert site["effective_age"] == age
        assert site["cycle_index"] == 1
        assert site["name_zh"]
        assert site["verse_quote"]
        assert site["source_ids"]
        assert site["anatomical_side"] in {"center", "left", "right"}

    out_101 = evaluate_face_reading(FaceReadingRequest(nominal_age=101, gender="male"))
    annual = out_101["annual_age_site"]
    assert annual["wrapped_above_100"] is True
    assert annual["current_site"]["effective_age"] == 1
    assert annual["current_site"]["cycle_index"] == 2
    assert annual["current_site"]["name_zh"] == "天轮"


def test_face_laterality_male_left_female_right_and_missing_gender_partial() -> None:
    """Bilateral sites swap sides by gender and never guess when gender is omitted."""
    male_3 = evaluate_face_reading(FaceReadingRequest(nominal_age=3, gender="male"))
    female_3 = evaluate_face_reading(FaceReadingRequest(nominal_age=3, gender="female"))
    assert male_3["annual_age_site"]["current_site"]["anatomical_side"] == "left"
    assert female_3["annual_age_site"]["current_site"]["anatomical_side"] == "right"

    male_10 = evaluate_face_reading(FaceReadingRequest(nominal_age=10, gender="male"))
    female_10 = evaluate_face_reading(
        FaceReadingRequest(nominal_age=10, gender="female")
    )
    assert male_10["annual_age_site"]["current_site"]["anatomical_side"] == "right"
    assert female_10["annual_age_site"]["current_site"]["anatomical_side"] == "left"

    male_49 = evaluate_face_reading(FaceReadingRequest(nominal_age=49, gender="male"))
    female_49 = evaluate_face_reading(
        FaceReadingRequest(nominal_age=49, gender="female")
    )
    assert male_49["annual_age_site"]["current_site"]["name_zh"] == "兰台"
    assert male_49["annual_age_site"]["current_site"]["anatomical_side"] == "left"
    assert female_49["annual_age_site"]["current_site"]["anatomical_side"] == "right"

    unknown_gender = evaluate_face_reading(FaceReadingRequest(nominal_age=17))
    assert unknown_gender["status"] == "partial"
    assert unknown_gender["annual_age_site"]["current_site"]["anatomical_side"] is None
    assert (
        "annual_age_site.current_site.anatomical_side"
        in unknown_gender["unavailable_fields"]
    )


def test_three_divisions_normalization_and_thresholds() -> None:
    """Three-division lengths normalize to sum 1.0 and classify balance deterministically."""
    bal = evaluate_face_reading(
        FaceReadingRequest(three_divisions={"upper": 100, "middle": 100, "lower": 100})
    )
    td_bal = bal["three_divisions"]
    assert td_bal["balance_grade"] == "balanced"
    assert td_bal["dominant_division"] == "balanced"
    assert abs(sum(td_bal["ratios"].values()) - 1.0) < 1e-6

    dom = evaluate_face_reading(
        FaceReadingRequest(three_divisions={"upper": 120, "middle": 90, "lower": 90})
    )
    td_dom = dom["three_divisions"]
    assert td_dom["balance_grade"] == "mild_imbalance"
    assert td_dom["dominant_division"] == "upper_dominant"

    severe = evaluate_face_reading(
        FaceReadingRequest(three_divisions={"upper": 150, "middle": 75, "lower": 75})
    )
    assert severe["three_divisions"]["balance_grade"] == "pronounced_imbalance"
    assert severe["three_divisions"]["dominant_division"] == "upper_dominant"


def test_face_shape_geometry_and_subject_element_relation() -> None:
    """Geometric widths classify Five-Element shapes and compute Five-Element relation."""
    metal_out = evaluate_face_reading(
        FaceReadingRequest(
            face_geometry={
                "forehead_width": 13.0,
                "cheekbone_width": 14.0,
                "jaw_width": 12.2,
                "face_length": 17.8,
                "bony_prominence": "moderate",
                "flesh_fullness": "moderate",
            },
            subject_element="earth",
        )
    )
    shape = metal_out["face_shape"]
    assert shape["primary_element"] == "metal"
    assert shape["primary_name_zh"] == "金形"
    assert shape["subject_element_relation"]["relation"] == "generates_target"

    wood_out = evaluate_face_reading(
        FaceReadingRequest(
            face_geometry={
                "forehead_width": 12.0,
                "cheekbone_width": 13.0,
                "jaw_width": 10.5,
                "face_length": 19.5,
                "bony_prominence": "high",
                "flesh_fullness": "lean",
            }
        )
    )
    assert wood_out["face_shape"]["primary_element"] == "wood"


def test_twelfth_palace_school_divergence_and_structures() -> None:
    """Twelfth palace school reports divergence/mismatch explicitly alongside Five Officials and Mountains."""
    out = evaluate_face_reading(
        FaceReadingRequest(
            twelfth_palace_school="parent_palace",
            palaces=[
                {"palace_id": "ming_gong", "status": "full_bright"},
                {"palace_id": "xiang_mao", "status": "balanced"},
            ],
            five_mountains={
                "south_forehead": "full_bright",
                "north_chin": "balanced",
                "east_left_cheekbone": "balanced",
                "west_right_cheekbone": "balanced",
                "central_nose": "full_bright",
            },
            five_officials={
                "ear_caiting": "balanced",
                "brow_baoshou": "full_bright",
                "eye_jiancha": "balanced",
                "nose_shenbian": "full_bright",
                "mouth_chuna": "depressed_narrow",
            },
        )
    )
    assert any(c["code"] == "twelfth_palace_school_mismatch" for c in out["conflicts"])
    st = out["palaces_and_structures"]
    assert st["five_mountains"]["alignment"] == "complete_facing"
    assert st["five_officials"]["well_formed_count"] == 4


def test_complexion_solar_term_season_and_imaging_reliability_guard() -> None:
    """Complexion maps astronomical solar-term seasons (including 18-day earth) and degrades uncalibrated images."""
    spring_out = evaluate_face_reading(
        FaceReadingRequest(
            analysis_year=2026,
            analysis_month=2,
            analysis_day=10,
            complexion={"color": "qing_green_blue", "luster": "luminous"},
        )
    )
    cx_spring = spring_out["complexion_timing"]
    assert cx_spring["season"] == "spring"
    assert cx_spring["five_element_state"] == "wang_prosperous"
    assert cx_spring["luster_assessment"] == "auspicious_bright"

    earth_out = evaluate_face_reading(
        FaceReadingRequest(
            analysis_year=2026,
            analysis_month=7,
            analysis_day=30,
            complexion={"color": "huang_yellow", "luster": "luminous"},
        )
    )
    assert earth_out["complexion_timing"]["season"] == "late_season_earth"
    assert earth_out["complexion_timing"]["five_element_state"] == "wang_prosperous"

    filtered_out = evaluate_face_reading(
        FaceReadingRequest(
            analysis_year=2026,
            analysis_month=11,
            analysis_day=15,
            observation_basis="image_observed",
            image_quality={
                "beauty_filter_detected": True,
                "lighting_calibrated": False,
            },
            complexion={"color": "chi_red", "luster": "dull_dark"},
        )
    )
    assert filtered_out["status"] == "partial"
    assert filtered_out["complexion_timing"]["candidate_only"] is True
    assert (
        filtered_out["complexion_timing"]["reliability"] == "unreliable_due_to_imaging"
    )
    assert filtered_out["complexion_timing"]["five_element_state"] == "si_clashed"
    assert "complexion_timing.verified_diagnosis" in filtered_out["unavailable_fields"]


def test_empty_face_request_rejected() -> None:
    """Empty input without timing, observations, or reference flag raises ValidationError."""
    with pytest.raises(ValidationError):
        FaceReadingRequest()
