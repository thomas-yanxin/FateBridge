import math

import pytest

import fatebridge

CHEIRO = ("cheiro_seven_types", "cheiro_type")
CHINESE = ("chinese_five_elements", "chinese_element_type")


def _read(**kwargs):
    return fatebridge.run(
        "palm_reading",
        {"dominant_hand": "right", **kwargs},
        format="json",
        include=["classical_citations"],
    )


def _event(line, ratio):
    return {"line": line, "position_ratio": ratio, "event_type": "break"}


@pytest.mark.parametrize(
    "system,field,reported,observations",
    [
        (*CHEIRO, "square", {"fingertip_shape": "pointed"}),
        (*CHEIRO, "psychic", {"fingertip_shape": "square"}),
        (*CHEIRO, "conic", {"fingertip_shape": "pointed"}),
        (*CHEIRO, "philosophic", {"joint_knottiness": "smooth"}),
        (*CHEIRO, "elementary", {"palm_thickness": "thin"}),
        (*CHINESE, "metal", {"fingertip_shape": "conic"}),
        (*CHINESE, "fire", {"fingertip_shape": "square"}),
        (*CHINESE, "wood", {"joint_knottiness": "smooth"}),
        (*CHINESE, "water", {"palm_thickness": "thin"}),
        (*CHINESE, "earth", {"palm_thickness": "thin"}),
        (
            *CHINESE,
            "metal",
            {"palm_length": 11.4, "palm_width": 9.2, "middle_finger_length": 8.5},
        ),
        (
            *CHEIRO,
            "philosophic",
            {"palm_length": 11.4, "palm_width": 9.2, "middle_finger_length": 8.5},
        ),
    ],
)
def test_contradictory_report_even_without_an_alternate_type(
    system, field, reported, observations
):
    result = _read(
        hand_shape_system=system, palm_geometry={field: reported, **observations}
    )
    assert result["status"] == "partial"
    assert system[:-1] not in result["hand_shape"]
    (conflict,) = result["conflicts"]
    assert conflict["reported"] == reported
    assert conflict["candidates"] == []
    assert not result["classical_citations"]


@pytest.mark.parametrize("tip", [None, "square"])
def test_missing_or_matching_tips_allow_a_square_report(tip):
    result = _read(
        hand_shape_system="cheiro_seven_types",
        palm_geometry={"cheiro_type": "square", "fingertip_shape": tip},
    )
    assert (
        result["hand_shape"]["cheiro_seven_type"]["classification_basis"] == "reported"
    )
    assert not result["conflicts"]


@pytest.mark.parametrize(
    "school", ["cheiro_benham_anchors", "traditional_chinese_sancai"]
)
def test_merged_paths_are_unavailable_in_both_directions(school):
    args = {
        "timing_school": school,
        "nominal_age": 21,
        "line_events": [
            _event("head_line", 0.3),
            _event("life_line", 0.35),
            _event("heart_line", 0.7),
            _event("fate_line", 0.5),
        ],
    }
    result = _read(**args, major_lines={"head_and_heart_merged": True})
    timing = result["line_timing"]
    assert [e["event_index"] for e in timing["event_anchors"]] == [1, 3]
    assert [e["event_index"] for e in timing["withheld_events"]] == [0, 2]
    assert (
        set(timing["expected_ratios_for_age"])
        == set(timing["active_anchors"])
        == {"life_line", "fate_line"}
    )
    assert set(result["unavailable_fields"]) == {
        "line_timing.withheld_events.0.estimated_age",
        "line_timing.withheld_events.1.estimated_age",
        "line_timing.expected_ratios_for_age.head_line",
        "line_timing.expected_ratios_for_age.heart_line",
    }
    for major in [
        {"head_and_heart_merged": False},
        {"head_and_heart_merged": True, "confidence": 0},
    ]:
        independent = _read(**args, major_lines=major, observation_basis="measured")[
            "line_timing"
        ]
        assert (
            len(independent["event_anchors"])
            == len(independent["expected_ratios_for_age"])
            == 4
        )


def test_absent_line_path_points_to_withheld_output():
    result = _read(
        major_lines={"head_line": "absent"},
        line_events=[
            _event("life_line", 0.45),
            _event("head_line", 0.8),
            _event("fate_line", 0.5),
        ],
    )
    assert result["unavailable_fields"] == [
        "line_timing.withheld_events.0.estimated_age"
    ]
    assert result["line_timing"]["withheld_events"][0]["event_index"] == 1
    assert result["line_timing"]["event_anchors"][1]["estimated_age"] == 35


def test_inconsistent_merged_grades_keep_original_observations():
    major = {
        "head_and_heart_merged": True,
        "head_line": "deep_clear",
        "heart_line": "faint_broken",
    }
    result = _read(major_lines=major)
    assert result["conflicts"]
    lines = result["lines_and_patterns"]
    assert not lines["compound_patterns"]
    assert {e["quality"] for e in lines["reported_lines"]} == {
        "deep_clear",
        "faint_broken",
    }
    matching = _read(major_lines={**major, "heart_line": "deep_clear"})
    assert not matching["conflicts"]
    assert (
        matching["lines_and_patterns"]["compound_patterns"][0]["id"] == "simian_crease"
    )


def test_negative_pattern_observations_are_distinct_from_missing():
    flags = {
        "m_pattern_present": False,
        "head_and_heart_merged": False,
        "ingot_closed": False,
    }
    lines = _read(major_lines=flags)["lines_and_patterns"]
    assert lines["reported_pattern_flags"] == flags
    assert not lines["reported_pattern_ids"]
    assert not lines["compound_patterns"]


def test_ingot_needs_all_possible_lines_ruled_out_to_reject_it():
    absent = dict.fromkeys(
        (
            "life_line",
            "head_line",
            "heart_line",
            "fate_line",
            "sun_line",
            "marriage_lines",
            "health_line",
        ),
        "absent",
    )
    result = _read(major_lines={"ingot_closed": True, **absent})
    assert result["conflicts"][0]["pattern"] == "ingot_pattern"
    assert not result["lines_and_patterns"]["compound_patterns"]
    assert not result["classical_citations"]
    del absent["life_line"]
    for observations in [absent, {}]:
        ungraded = _read(major_lines={"ingot_closed": True, **observations})
        assert (
            ungraded["lines_and_patterns"]["compound_patterns"][0]["id"]
            == "ingot_pattern"
        )


@pytest.mark.parametrize(
    "head,heart,age",
    [
        (0.450001, 0.450002, 45),
        (0.450001, 0.450002, 38),
        (0.000001, 0.999999, 30),
        (0.000001, 0.999999, 69),
    ],
)
def test_inverse_ratio_replays_even_close_to_an_anchor(head, heart, age):
    args = {
        "timing_school": "benham_saturn_crossings",
        "nominal_age": age,
        "saturn_crossings": {
            "head_ratio": head,
            "heart_ratio": heart,
            "normally_placed": True,
        },
    }
    ratio = _read(**args)["line_timing"]["expected_ratios_for_age"]["fate_line"]
    if age in {30, 45}:
        assert ratio == (head if age == 30 else heart)
    replay = _read(**args, line_events=[_event("fate_line", ratio)])
    assert replay["line_timing"]["event_anchors"][0]["estimated_age"] == age


def test_inverse_does_not_report_an_unrepresentable_intermediate_position():
    result = _read(
        timing_school="benham_saturn_crossings",
        nominal_age=38,
        saturn_crossings={
            "head_ratio": 0.45,
            "heart_ratio": math.nextafter(0.45, 1),
            "normally_placed": True,
        },
    )
    assert result["line_timing"]["expected_ratios_for_age"] == {}
    assert (
        "line_timing.expected_ratios_for_age.fate_line" in result["unavailable_fields"]
    )
    assert not result["line_timing"]["out_of_range_lines"]


def test_decimal_position_between_heart_and_middle_finger():
    result = _read(
        nominal_age=60,
        timing_school="benham_saturn_crossings",
        saturn_crossings={
            "head_ratio": 0.4,
            "heart_ratio": 0.55,
            "normally_placed": True,
        },
    )
    assert result["line_timing"]["expected_ratios_for_age"]["fate_line"] == 0.82


@pytest.mark.parametrize(
    "reported,length,finger,extra",
    [
        ("square", 10.9, 7.5, {"fingertip_shape": "square"}),
        ("philosophic", 10, 8.3, {"joint_knottiness": "knotty"}),
        ("psychic", 10, 8.2, {"fingertip_shape": "pointed"}),
    ],
)
def test_borderline_measurement_alone_does_not_exclude_reported_shape(
    reported, length, finger, extra
):
    result = _read(
        hand_shape_system="cheiro_seven_types",
        palm_geometry=dict(
            palm_length=length,
            palm_width=10,
            middle_finger_length=finger,
            cheiro_type=reported,
            **extra,
        ),
    )
    assert result["hand_shape"]["borderline_flags"]
    assert not result["conflicts"]
    shape = result["hand_shape"]["cheiro_seven_type"]
    assert shape["id"] == reported and shape["candidate_only"]


def test_unrounded_ratios_are_consistent_with_the_selected_side_of_the_threshold():
    result = _read(
        hand_shape_system="western_four_elements",
        palm_geometry={
            "palm_length": 1.07999,
            "palm_width": 1,
            "middle_finger_length": 0.91,
        },
    )
    shape = result["hand_shape"]
    assert shape["western_four_element"]["element"] == "earth"
    assert shape["ratios"]["palm_aspect_ratio"] < 1.08


@pytest.mark.parametrize("missing", ["head_line", "heart_line", "fate_line"])
def test_absent_calibration_line_blocks_a_reported_crossing(missing):
    result = _read(
        timing_school="benham_saturn_crossings",
        nominal_age=30,
        major_lines={missing: "absent"},
        line_events=[_event("fate_line", 0.4)],
        saturn_crossings={
            "head_ratio": 0.4,
            "heart_ratio": 0.55,
            "normally_placed": True,
        },
    )
    timing = result["line_timing"]
    assert not timing["active_anchors"]
    assert not timing["event_anchors"]
    assert not timing["expected_ratios_for_age"]
    assert timing["withheld_events"][0]["reason"] == "incompatible_crossings"
    assert result["conflicts"][0]["absent_lines"] == [missing]
