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
    """The project's four-element thresholds use exact ratios and mark borderlines."""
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
    assert shape["western_four_element"]["classification_basis"] == "derived"


def test_reported_hand_type_does_not_imply_other_classifications() -> None:
    out = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            subject_element="metal",
            palm_geometry={"western_element_type": "water"},
        )
    )
    shape = out["hand_shape"]
    assert shape["western_four_element"]["element"] == "water"
    assert "chinese_five_element" not in shape
    assert "cheiro_seven_type" not in shape
    assert shape["western_four_element"]["classification_basis"] == "reported"
    assert out["status"] == "partial"
    assert {c["rule_id"] for c in out["classical_citations"]} == {"western_hand_water"}
    assert {"hand_shape.chinese_five_element", "hand_shape.cheiro_seven_type"} <= set(
        out["unavailable_fields"]
    )


def test_conflicting_geometry_and_reported_label_are_flagged() -> None:
    out = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            hand_shape_system="western_four_elements",
            palm_geometry={
                "palm_length": 10,
                "palm_width": 10,
                "middle_finger_length": 7,
                "western_element_type": "water",
            },
        )
    )
    assert out["status"] == "partial"
    assert "western_four_element" not in out["hand_shape"]
    conflict = out["conflicts"][0]
    assert conflict["reported"] == "water"
    assert conflict["candidates"] == ["earth"]
    assert not out["classical_citations"]


def test_distinctive_shape_features_and_ambiguous_matches() -> None:
    geometry = dict(
        palm_length=12,
        palm_width=10,
        middle_finger_length=11,
        fingertip_shape="pointed",
    )
    out = evaluate_palm_reading(
        PalmReadingRequest.model_validate(
            {
                "dominant_hand": "right",
                "palm_geometry": geometry,
                "subject_element": "wood",
            }
        )
    )
    assert out["status"] == "complete"
    assert out["hand_shape"]["cheiro_seven_type"]["id"] == "psychic"
    chinese = out["hand_shape"]["chinese_five_element"]
    assert chinese["element"] == "fire"
    assert chinese["subject_element_relation"]["relation"] == "generates_target"

    ambiguous = evaluate_palm_reading(
        PalmReadingRequest.model_validate(
            {
                "dominant_hand": "right",
                "palm_geometry": {**geometry, "joint_knottiness": "knotty"},
            }
        )
    )
    assert ambiguous["status"] == "partial"
    assert "chinese_five_element" not in ambiguous["hand_shape"]
    assert "cheiro_seven_type" not in ambiguous["hand_shape"]
    assert {frozenset(c["candidates"]) for c in ambiguous["conflicts"]} == {
        frozenset({"wood", "fire"}),
        frozenset({"psychic", "philosophic"}),
    }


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
    assert tm["mingtang_balance"] == "mingtang_depressed_only"
    assert tm["mingtang_evidence"]["outer_observed_count"] == 2
    assert any(c["code"] == "trigram_layout_school_variant" for c in out["conflicts"])
    by_id = {r["trigram_id"]: r for r in tm["regions"]}
    assert by_id["qian"]["western_mount_id"] == "neptune"
    assert by_id["xun"]["western_mount_id"] == "jupiter"


_OUTER = ("qian", "kan", "gen", "zhen", "xun", "li", "kun", "dui")


@pytest.mark.parametrize(
    "school,mount_id,mount_name",
    [
        ("kan_wrist_qian_radial", "neptune", "海王星丘"),
        ("houtian_standard", "luna", "月丘（太阴丘）"),
    ],
)
def test_resolved_region_table_matches_all_observations(
    school: str, mount_id: str, mount_name: str
) -> None:
    args = {"include_reference_tables": True, "trigram_layout_school": school}
    ref_out = evaluate_palm_reading(PalmReadingRequest.model_validate(args))
    assert ref_out["status"] == "complete"
    ref = ref_out["reference_tables"]["palm_trigrams_and_mounts"]
    assert ref["qian"]["western_mount_id"] == mount_id
    assert ref["qian"]["western_mount_zh"] == mount_name
    assert ("桡侧" in ref["qian"]["anatomical_zone_zh"]) == (mount_id == "neptune")
    out = evaluate_palm_reading(
        PalmReadingRequest.model_validate(
            {
                **args,
                "dominant_hand": "right",
                "trigram_observations": [
                    {"trigram_id": t, "prominence": "balanced"}
                    for t in (*_OUTER, "mingtang")
                ],
            }
        )
    )
    regions = out["trigrams_and_mounts"]["regions"]
    assert len(regions) == len(ref) == 9
    for region in regions:
        for key in ("western_mount_id", "western_mount_zh", "anatomical_zone_zh"):
            assert region[key] == ref[region["trigram_id"]][key]


@pytest.mark.parametrize("prominent", [2, 7, 8])
def test_mingtang_outer_full_requires_all_eight(prominent: int) -> None:
    out = evaluate_palm_reading(
        PalmReadingRequest.model_validate(
            {
                "dominant_hand": "right",
                "trigram_observations": [
                    {"trigram_id": "mingtang", "prominence": "depressed"},
                    *[
                        {
                            "trigram_id": t,
                            "prominence": "prominent" if i < prominent else "depressed",
                        }
                        for i, t in enumerate(_OUTER)
                    ],
                ],
            }
        )
    )
    tm = out["trigrams_and_mounts"]
    assert tm["mingtang_balance"] == (
        "mingtang_depressed_and_outer_full"
        if prominent == 8
        else "mingtang_depressed_only"
    )
    evidence = tm["mingtang_evidence"]
    assert evidence["outer_observed_count"] == evidence["outer_required_for_full"] == 8
    assert evidence["outer_prominent_count"] == prominent
    assert evidence["outer_depressed_count"] == 8 - prominent


def test_compound_patterns_detection() -> None:
    """Independent origins are compatible with separate head and heart lines."""
    out = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            major_lines={
                "life_line": "deep_clear",
                "head_line": "deep_clear",
                "heart_line": "balanced",
                "fate_line": "balanced",
                "life_head_origin": "three_independent",
                "head_and_heart_merged": False,
                "ingot_closed": True,
                "m_pattern_present": True,
                "fuzi_eye_present": True,
            },
        )
    )
    pattern_ids = {p["id"] for p in out["lines_and_patterns"]["compound_patterns"]}
    assert pattern_ids == {
        "chuan_palm",
        "ingot_pattern",
        "m_pattern",
        "fuzi_eye",
    }
    merged = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right", major_lines={"head_and_heart_merged": True}
        )
    )
    assert [p["id"] for p in merged["lines_and_patterns"]["compound_patterns"]] == [
        "simian_crease"
    ]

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


@pytest.mark.parametrize(
    "flags",
    [
        {"head_and_heart_merged": True, "pseudo_simian_bridge": True},
        {"head_and_heart_merged": True, "life_head_origin": "three_independent"},
        {"head_and_heart_merged": True, "m_pattern_present": True},
        {"heart_line": "absent", "pseudo_simian_bridge": True},
        {"heart_line": "absent", "head_and_heart_merged": True},
        {"heart_line": "absent", "life_head_origin": "three_independent"},
        {"life_line": "absent", "life_head_origin": "joined_life_head"},
        {"head_line": "absent", "m_pattern_present": True},
    ],
)
def test_contradictory_patterns_only_suppress_affected_claims(
    flags: dict[str, object],
) -> None:
    out = evaluate_palm_reading(
        PalmReadingRequest.model_validate(
            {
                "dominant_hand": "right",
                "major_lines": {**flags, "fuzi_eye_present": True},
            }
        )
    )
    assert out["status"] == "partial"
    assert out["conflicts"]
    assert [p["id"] for p in out["lines_and_patterns"]["compound_patterns"]] == [
        "fuzi_eye"
    ]
    assert [c["rule_id"] for c in out["classical_citations"]] == ["fuzi_eye"]


def test_absent_line_blocks_dependent_pattern_event_and_inverse_only() -> None:
    out = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            nominal_age=35,
            major_lines={"fate_line": "absent", "m_pattern_present": True},
            line_events=[
                {"line": "fate_line", "position_ratio": 0.72, "event_type": "break"},
                {"line": "life_line", "position_ratio": 0.45, "event_type": "island"},
            ],
        )
    )
    assert out["status"] == "partial"
    assert out["conflicts"]
    lines = out["lines_and_patterns"]
    assert lines["reported_lines"][0]["quality"] == "absent"
    assert not lines["compound_patterns"]
    assert not any(c["rule_id"] == "m_pattern" for c in out["classical_citations"])
    timing = out["line_timing"]
    assert [e["estimated_age"] for e in timing["event_anchors"]] == [35.0]
    assert "fate_line" not in timing["expected_ratios_for_age"]
    assert timing["expected_ratios_for_age"]["life_line"] == 0.45


def test_separated_life_head_is_a_reported_origin_without_a_compound_pattern() -> None:
    out = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            major_lines={"life_head_origin": "separated_life_head"},
        )
    )
    lines = out["lines_and_patterns"]
    assert lines["life_head_origin"] == "separated_life_head"
    assert not lines["compound_patterns"]
    assert not out["conflicts"]
    assert out["status"] == "complete"


@pytest.mark.parametrize("line", ["life_line", "head_line"])
def test_separated_life_head_conflicts_with_explicit_absence(line: str) -> None:
    out = evaluate_palm_reading(
        PalmReadingRequest.model_validate(
            {
                "dominant_hand": "right",
                "major_lines": {
                    "life_head_origin": "separated_life_head",
                    line: "absent",
                },
            }
        )
    )
    assert out["status"] == "partial"
    assert out["conflicts"]
    assert not out["lines_and_patterns"]["compound_patterns"]
    assert not out["classical_citations"]


@pytest.mark.parametrize("age,valid_lines", [(75, 4), (76, 1), (85, 1), (90, 0)])
def test_inverse_age_outside_each_line_domain(age: int, valid_lines: int) -> None:
    out = evaluate_palm_reading(
        PalmReadingRequest(dominant_hand="right", nominal_age=age)
    )
    timing = out["line_timing"]
    ratios = timing["expected_ratios_for_age"]
    assert len(ratios) == valid_lines
    assert len(timing["out_of_range_lines"]) == 4 - valid_lines
    assert set(ratios).isdisjoint(timing["out_of_range_lines"])
    assert timing["line_age_ranges"]["life_line"] == [0, 85]
    assert timing["line_age_ranges"]["fate_line"] == [0, 75]
    assert out["status"] == ("complete" if valid_lines == 4 else "partial")
    if valid_lines < 4:
        assert out["warnings"]
        assert (
            "line_timing.expected_ratios_for_age.fate_line" in out["unavailable_fields"]
        )


def test_line_timing_uses_selected_nominal_age_basis() -> None:
    out = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            birth_year=2000,
            birth_month=12,
            birth_day=31,
            analysis_year=2026,
            analysis_month=2,
            analysis_day=16,
            nominal_age_basis="lunar_new_year",
        )
    )
    assert out["school_policies"]["nominal_age_basis"] == "lunar_new_year"
    assert out["line_timing"]["nominal_age"] == 26
    assert out["line_timing"]["expected_ratios_for_age"]["fate_line"] == 0.35


def test_line_timing_forward_anchors_and_inverse_lookup() -> None:
    """Project anchors match exact milestones in both directions."""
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
    assert "项目" in lt["disclaimer_zh"]
    assert "弧长" in lt["position_ratio_definition_zh"]
    assert lt["line_directions_zh"]["fate_line"]
    assert lt["event_anchors"][1]["age_band"] == [49.0, 55.0]
    assert out["classical_citations"][0]["evidence_type"] == "project_convention"


@pytest.mark.parametrize(
    "school,endpoint,band",
    [("cheiro_benham_anchors", 75, 3), ("traditional_chinese_sancai", 85, 4)],
)
def test_event_endpoints_disclose_truncated_project_bands(
    school: str, endpoint: int, band: int
) -> None:
    out = evaluate_palm_reading(
        PalmReadingRequest.model_validate(
            {
                "dominant_hand": "right",
                "timing_school": school,
                "nominal_age": endpoint,
                "line_events": [
                    {"line": "fate_line", "position_ratio": ratio, "event_type": "fork"}
                    for ratio in (0, 1)
                ],
            }
        )
    )
    timing = out["line_timing"]
    first, last = timing["event_anchors"]
    assert first["age_band"] == [0, band]
    assert last["age_band"] == [endpoint - band, endpoint]
    assert first["age_band_clipped"] and last["age_band_clipped"]
    assert timing["expected_ratios_for_age"]["fate_line"] == 1
    assert timing["evidence_type"] == "project_convention"


def test_explicitly_absent_line_event_without_age_returns_no_estimate() -> None:
    out = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            major_lines={"head_line": "absent"},
            line_events=[
                {"line": "head_line", "position_ratio": 0.5, "event_type": "break"}
            ],
        )
    )
    assert out["status"] == "partial"
    assert out["conflicts"][0]["line"] == "head_line"
    assert out["line_timing"]["event_anchors"] == []
    assert not out["classical_citations"]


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
                "right_pinky": "loop",
            },
        )
    )
    fp = ten["fingerprints"]
    assert fp["whorl_count"] == 5
    assert fp["loop_count"] == 5
    assert fp["arch_count"] == 0
    assert fp["is_complete_ten_fingers"] is True
    assert fp["whorl_table_entry"]["folk_pattern_zh"] == "五斗五箕"
    assert fp["candidate_only"] is True
    assert [c["rule_id"] for c in ten["classical_citations"]] == ["fingerprint_whorl"]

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
    assert not five["classical_citations"]


def test_fingerprint_arch_is_not_a_loop_for_binary_verse() -> None:
    fingers = {
        f"{hand}_{finger}": "whorl" if hand == "left" else "loop"
        for hand in ("left", "right")
        for finger in ("thumb", "index", "middle", "ring", "pinky")
    }
    fingers["right_pinky"] = "arch"
    out = evaluate_palm_reading(
        PalmReadingRequest.model_validate(
            {"dominant_hand": "right", "fingerprints": fingers}
        )
    )
    fp = out["fingerprints"]
    assert fp["is_complete_ten_fingers"] is True
    assert (fp["whorl_count"], fp["loop_count"], fp["arch_count"]) == (5, 4, 1)
    assert fp["whorl_table_entry"] is None
    assert not out["classical_citations"]
    assert out["status"] == "partial"
    assert any("弓纹" in warning for warning in out["warnings"])


@pytest.mark.parametrize(
    "fingers,expected",
    [
        ({"left_thumb": "whorl"}, "W????|?????"),
        ({"right_pinky": "loop", "left_ring": "whorl"}, "???W?|????L"),
    ],
)
def test_partial_fingerprint_signature_keeps_digit_positions(
    fingers: dict[str, str], expected: str
) -> None:
    out = evaluate_palm_reading(
        PalmReadingRequest.model_validate(
            {"dominant_hand": "right", "fingerprints": fingers}
        )
    )
    fp = out["fingerprints"]
    assert fp["canonical_signature"] == expected
    assert fp["recorded_finger_count"] == len(fingers)
    assert not out["classical_citations"]


def test_poor_imaging_keeps_counts_and_independent_measured_events() -> None:
    out = evaluate_palm_reading(
        PalmReadingRequest.model_validate(
            {
                "dominant_hand": "right",
                "observation_basis": "image_observed",
                "image_quality": {"focus_clear": False},
                "palm_geometry": {
                    "palm_length": 10,
                    "palm_width": 10,
                    "middle_finger_length": 7,
                },
                "major_lines": {"life_line": "balanced", "fuzi_eye_present": True},
                "trigram_observations": [
                    {"trigram_id": "mingtang", "prominence": "depressed"}
                ],
                "line_events": [
                    {
                        "line": "life_line",
                        "position_ratio": 0.45,
                        "event_type": "island",
                    },
                    {
                        "line": "fate_line",
                        "position_ratio": 0.5,
                        "event_type": "break",
                        "observation_basis": "measured",
                    },
                ],
                "fingerprints": {
                    f"{hand}_{finger}": "whorl"
                    for hand in ("left", "right")
                    for finger in ("thumb", "index", "middle", "ring", "pinky")
                },
            }
        )
    )
    assert out["status"] == "partial"
    assert out["hand_shape"]["candidate_only"] is True
    assert out["hand_shape"]["unreliable_due_to_imaging"] is True
    assert "western_four_element" not in out["hand_shape"]
    assert out["trigrams_and_mounts"]["mingtang_balance"] == "not_evaluated"
    assert not out["lines_and_patterns"]["compound_patterns"]
    assert out["lines_and_patterns"]["reported_lines"][0]["id"] == "life_line"
    assert [e["line"] for e in out["line_timing"]["event_anchors"]] == ["fate_line"]
    assert out["fingerprints"]["whorl_count"] == 10
    assert out["fingerprints"]["whorl_table_entry"] is None


def test_zero_confidence_does_not_support_classification() -> None:
    out = evaluate_palm_reading(
        PalmReadingRequest(
            dominant_hand="right",
            hand_shape_system="western_four_elements",
            palm_geometry={"western_element_type": "water", "confidence": 0},
        )
    )
    assert out["status"] == "partial"
    assert "western_four_element" not in out["hand_shape"]
    assert not out["classical_citations"]


def test_empty_palm_request_rejected() -> None:
    """Empty palm reading request raises ValidationError."""
    with pytest.raises(ValidationError):
        PalmReadingRequest()
