"""William G. Benham, The Laws of Scientific Hand Reading, Book II, fig. 21."""

import pytest

import fatebridge

SCHOOL = "benham_saturn_crossings"
CROSSINGS = {"head_ratio": 0.4, "heart_ratio": 0.55, "normally_placed": True}


def _event(position):
    return {
        "line": "fate_line",
        "event_type": "intersection",
        "position_ratio": position,
    }


def _read(**kwargs):
    request = {
        "dominant_hand": "left",
        "hand": "left",
        "timing_school": SCHOOL,
        "saturn_crossings": CROSSINGS,
        "nominal_age": 45,
        **kwargs,
    }
    return fatebridge.run(
        "palm_reading", request, format="json", include=["classical_citations", "audit"]
    )


def test_benham_uses_observed_crossings_in_both_directions():
    result = _read(
        line_events=[_event(x) for x in (0, 0.2, 0.4, 0.475, 0.55, 0.775, 1)]
    )
    timing = result["line_timing"]
    assert timing["expected_ratios_for_age"] == {"fate_line": 0.55}
    assert [event["estimated_age"] for event in timing["event_anchors"]] == [
        0,
        15,
        30,
        37.5,
        45,
        57.5,
        70,
    ]
    assert all(event["age_band"] is None for event in timing["event_anchors"])
    assert timing["age_band_plus_minus"] is None
    assert timing["source_ids"] == ["p5_benham_1900"]
    assert timing["interpolation"] == "piecewise_linear"
    assert timing["active_anchors"]["fate_line"] == [
        [0, 0],
        [0.4, 30],
        [0.55, 45],
        [1, 70],
    ]
    assert _read(saturn_crossings={**CROSSINGS, "heart_ratio": 0.61})["line_timing"][
        "expected_ratios_for_age"
    ] == {"fate_line": 0.61}


@pytest.mark.parametrize(
    "bad",
    [
        {"saturn_crossings": None},
        {"saturn_crossings": {"head_ratio": 0.4, "heart_ratio": 0.6}},
        {"saturn_crossings": {**CROSSINGS, "normally_placed": False}},
        {"saturn_crossings": {**CROSSINGS, "head_ratio": 0.6}},
        {"saturn_crossings": {**CROSSINGS, "head_ratio": 0.55}},
        {"saturn_crossings": {**CROSSINGS, "heart_ratio": 1}},
        {"saturn_crossings": {**CROSSINGS, "head_ratio": 0}},
        {"timing_school": "cheiro_benham_anchors"},
        {"line_events": [{**_event(0.45), "line": "head_line"}]},
        {"hand": "both"},
    ],
)
def test_crossings_require_normal_placement_and_a_single_saturn_path(bad):
    assert _read(**bad)["error_code"] == "validation_error"


@pytest.mark.parametrize(
    "conditions",
    [
        {"major_lines": {"head_line": "absent"}},
        {"major_lines": {"heart_line": "absent"}},
        {"major_lines": {"fate_line": "absent"}},
        {"major_lines": {"head_and_heart_merged": True}},
        {
            "observation_basis": "image_observed",
            "image_quality": {"focus_clear": False},
        },
    ],
)
def test_unusable_crossings_withhold_event_and_inverse_position(conditions):
    result = _read(**conditions, line_events=[_event(0.4)])
    assert result["status"] == "partial"
    assert result["line_timing"]["expected_ratios_for_age"] == {}
    assert result["line_timing"]["event_anchors"] == []
    assert result["line_timing"]["withheld_events"]


@pytest.mark.parametrize(
    "major",
    [
        {"heart_line": "absent", "confidence": 0},
        {"head_and_heart_merged": True, "observation_basis": "image_observed"},
    ],
)
def test_independent_measured_crossings_survive_unreliable_line_labels(major):
    result = _read(
        major_lines=major,
        observation_basis="measured",
        image_quality={"focus_clear": False},
        line_events=[_event(0.4)],
    )
    assert result["status"] == "partial"
    assert result["line_timing"]["expected_ratios_for_age"] == {"fate_line": 0.55}
    assert result["line_timing"]["event_anchors"][0]["estimated_age"] == 30
