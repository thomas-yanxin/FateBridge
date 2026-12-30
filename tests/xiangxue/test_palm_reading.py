"""Oracle tests for deterministic Chinese and Western palmistry (手相) rule calculation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fatebridge.core.xiangxue import (
    PalmReadingOutput,
    PalmReadingRequest,
    evaluate_palm_reading,
)


def test_palm_laterality_conflict_and_missing_dominant_hand_partial() -> None:
    """Right-handed female surfaces school conflict; missing dominant hand returns partial."""
    conflict_out = evaluate_palm_reading(
        PalmReadingRequest(
            nominal_age=30,
            gender="female",
            dominant_hand="right",
            laterality_policy="dominant_acquired",
        )
    )
    PalmReadingOutput.model_validate(conflict_out, context={"full_result": True})
    assert conflict_out["laterality"]["innate_hand"] == "left"
    assert conflict_out["laterality"]["acquired_hand"] == "right"
    assert any(
        c["code"] == "laterality_school_conflict" for c in conflict_out["conflicts"]
    )

    partial_out = evaluate_palm_reading(
        PalmReadingRequest(nominal_age=30, laterality_policy="dominant_acquired")
    )
    assert partial_out["status"] == "partial"
    assert partial_out["laterality"]["acquired_hand"] is None
    assert "laterality.acquired_hand" in partial_out["unavailable_fields"]


@pytest.mark.parametrize(
    "palm_len,palm_w,mid_len,expected_western,expected_borderline",
    [
        (9.5, 9.5, 7.6, "earth", False),
        (9.5, 9.5, 8.6, "air", False),
        (11.5, 9.5, 8.8, "fire", False),
        (11.5, 9.5, 10.6, "water", False),
        (10.8, 10.0, 9.18, "water", True),
    ],
)
def test_western_four_element_hand_geometry_and_borderlines(
    palm_len: float,
    palm_w: float,
    mid_len: float,
    expected_western: str,
    expected_borderline: bool,
) -> None:
    """Gettings 2x2 geometric taxonomy matches exact ratios and marks borderline bands."""
    out = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            palm_geometry={
                "palm_length": palm_len,
                "palm_width": palm_w,
                "middle_finger_length": mid_len,
            },
        )
    )
    shape = out["hand_shape"]
    assert shape["western_four_element"]["element"] == expected_western
    assert bool(shape["borderline_flags"]) == expected_borderline


def test_trigrams_mounts_mapping_and_school_divergence() -> None:
    """Trigram-to-mount mapping reports historical qian/gen correspondence divergence."""
    out = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            trigram_layout_school="kan_wrist_qian_radial",
            trigram_observations=[
                {"trigram_id": "mingtang", "prominence": "depressed"},
                {"trigram_id": "qian", "prominence": "prominent"},
                {"trigram_id": "xun", "prominence": "prominent"},
            ],
        )
    )
    tm = out["trigrams_and_mounts"]
    assert tm["mingtang_balance"] == "mingtang_depressed_and_outer_full"
    assert any(c["code"] == "trigram_layout_school_variant" for c in out["conflicts"])
    by_id = {r["trigram_id"]: r for r in tm["regions"]}
    assert by_id["qian"]["western_mount_id"] == "neptune"
    assert by_id["xun"]["western_mount_id"] == "jupiter"


def test_compound_patterns_detection() -> None:
    """Compound pattern rules detect simian, chuan, ingot, m-pattern, and fuzi eye."""
    out = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            major_lines={
                "life_line": "deep_clear",
                "head_line": "deep_clear",
                "heart_line": "balanced",
                "fate_line": "balanced",
                "life_head_origin": "three_independent",
                "head_and_heart_merged": True,
                "ingot_closed": True,
                "m_pattern_present": True,
                "fuzi_eye_present": True,
            },
        )
    )
    pattern_ids = {p["id"] for p in out["lines_and_patterns"]["compound_patterns"]}
    assert pattern_ids == {
        "simian_crease",
        "chuan_palm",
        "ingot_pattern",
        "m_pattern",
        "fuzi_eye",
    }

    pseudo_out = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            major_lines={
                "head_and_heart_merged": False,
                "pseudo_simian_bridge": True,
                "life_head_origin": "joined_life_head",
            },
        )
    )
    pseudo_ids = {
        p["id"] for p in pseudo_out["lines_and_patterns"]["compound_patterns"]
    }
    assert pseudo_ids == {"pseudo_simian", "joined_origin"}


def test_line_timing_forward_anchors_and_inverse_lookup() -> None:
    """Cheiro/Benham piecewise-linear anchors match exact reference milestones forward and inverse."""
    out = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            nominal_age=35,
            line_events=[
                {
                    "line": "fate_line",
                    "position_ratio": 0.5,
                    "event_type": "intersection",
                },
                {
                    "line": "fate_line",
                    "position_ratio": 0.72,
                    "event_type": "intersection",
                },
                {
                    "line": "life_line",
                    "position_ratio": 0.22,
                    "event_type": "branch_up",
                },
                {"line": "life_line", "position_ratio": 0.45, "event_type": "island"},
                {"line": "life_line", "position_ratio": 0.75, "event_type": "break"},
            ],
        )
    )
    lt = out["line_timing"]
    ages = [e["estimated_age"] for e in lt["event_anchors"]]
    assert ages == [35.0, 52.0, 20.0, 35.0, 60.0]
    assert lt["expected_ratios_for_age"]["fate_line"] == 0.5
    assert lt["expected_ratios_for_age"]["life_line"] == 0.45
    assert "Benham" in lt["disclaimer_zh"]


def test_fingerprints_complete_and_partial_and_image_observed() -> None:
    """Complete 10-finger whorl lookup computes exact totals; 5-finger input returns partial."""
    ten = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            observation_basis="image_observed",
            fingerprints={
                "left_thumb": "whorl",
                "left_index": "whorl",
                "left_middle": "loop",
                "left_ring": "whorl",
                "left_pinky": "loop",
                "right_thumb": "whorl",
                "right_index": "loop",
                "right_middle": "loop",
                "right_ring": "whorl",
                "right_pinky": "arch",
            },
        )
    )
    fp = ten["fingerprints"]
    assert fp["whorl_count"] == 5
    assert fp["loop_count"] == 4
    assert fp["arch_count"] == 1
    assert fp["is_complete_ten_fingers"] is True
    assert fp["whorl_table_entry"]["folk_pattern_zh"] == "五斗五箕"
    assert fp["candidate_only"] is True

    five = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            fingerprints={
                "left_thumb": "whorl",
                "left_index": "loop",
                "left_middle": "loop",
                "left_ring": "loop",
                "left_pinky": "loop",
            },
        )
    )
    assert five["status"] == "partial"
    assert five["fingerprints"]["whorl_table_entry"] is None
    assert "fingerprints.other_hand" in five["unavailable_fields"]


def test_empty_palm_request_rejected() -> None:
    """Empty palm reading request raises ValidationError."""
    with pytest.raises(ValidationError):
        PalmReadingRequest()
