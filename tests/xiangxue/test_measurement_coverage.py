import pytest

import fatebridge
from fatebridge.application.tool_catalog import get_spec
from tests.support.transports import AS_OF, business, three_surfaces

WIDTHS = {
    "left_temple": 16,
    "left_eye": 19,
    "intercanthal": 25,
    "right_eye": 22,
    "right_temple": 18,
}
SUN = {"mount_id": "sun", "prominence": "prominent"}


def test_five_widths_use_anatomical_sides_and_a_common_denominator():
    result = fatebridge.run(
        "face_reading",
        {"five_eyes": dict(reversed(WIDTHS.items())), "observation_basis": "measured"},
        format="json",
        include=["classical_citations"],
    )
    section = result["five_eyes"]
    assert section["ratios"] == {key: width / 100 for key, width in WIDTHS.items()}
    assert section["max_deviation_from_fifth"] == 0.05
    assert section["observation_basis"] == "measured"
    assert section["candidate_only"] is False
    assert result["classical_citations"][0]["evidence_type"] == "project_convention"
    assert "face_shape" not in result


@pytest.mark.parametrize("width", [1e-300, 1, 1e308])
def test_equal_widths_are_scale_invariant(width):
    result = fatebridge.run(
        "face_reading", {"five_eyes": dict.fromkeys(WIDTHS, width)}, format="json"
    )
    assert result["five_eyes"]["ratios"] == dict.fromkeys(WIDTHS, 0.2)
    assert result["five_eyes"]["max_deviation_from_fifth"] == 0


@pytest.mark.parametrize("value", [0, -1, True, None, 5e-324])
def test_invalid_width_is_not_replaced_by_an_average(value):
    result = fatebridge.run(
        "face_reading", {"five_eyes": {**WIDTHS, "left_eye": value}}, format="json"
    )
    assert result["error_code"] == "validation_error"


@pytest.mark.parametrize(
    "args",
    [
        {"five_eyes": {**WIDTHS, "confidence": 0}},
        {
            "five_eyes": {**WIDTHS, "observation_basis": "image_observed"},
            "image_quality": {"pose_frontal": False},
        },
    ],
)
def test_unreliable_widths_preserve_measurements_and_withhold_comparison(args):
    result = fatebridge.run("face_reading", args, format="json")
    assert result["five_eyes"]["candidate_only"]
    assert result["five_eyes"]["ratios"]["intercanthal"] == 0.25
    assert result["five_eyes"].get("max_deviation_from_fifth") is None
    assert "five_eyes.max_deviation_from_fifth" in result["unavailable_fields"]


@pytest.mark.parametrize("school", ["houtian_standard", "kan_wrist_qian_radial"])
def test_western_mounts_follow_cheiro_plate_xii_for_either_layout(school):
    result = fatebridge.run(
        "palm_reading",
        {"trigram_layout_school": school, "include_reference_tables": True},
        format="json",
    )
    tables = result["reference_tables"]
    mounts = tables["western_mounts"]
    landmarks = {
        "jupiter": "食指",
        "saturn": "中指",
        "sun": "无名指",
        "mercury": "小指",
        "venus": "拇指",
        "luna": "腕",
        "mars_lower": "虎口",
        "mars_upper": "掌外侧",
        "plain_of_mars": "掌中央",
    }
    assert {k for k in mounts} == set(landmarks)
    for key, landmark in landmarks.items():
        assert landmark in mounts[key]["anatomical_zone_zh"]
    assert mounts["sun"]["name_zh"] == "太阳丘"
    provenance = tables["rule_provenance"]["western_mounts"]
    assert provenance["source_ids"] == ["p4_cheiro_1897"]
    assert "XII" in provenance["locator_zh"]


def test_mount_observations_do_not_count_as_trigram_evidence():
    result = fatebridge.run(
        "palm_reading",
        {
            "hand": "left",
            "dominant_hand": "right",
            "mount_observations": [{**SUN, "confidence": 0}],
            "trigram_observations": [
                {"trigram_id": "mingtang", "prominence": "depressed"}
            ],
        },
        format="json",
    )
    sun = result["western_mounts"]["sun"]
    assert sun["candidate_only"]
    assert sun["prominence"] == "prominent"
    assert sun["anatomical_zone_zh"] == "无名指根部下方"
    assert (
        result["trigrams_and_mounts"]["mingtang_evidence"]["outer_observed_count"] == 0
    )
    assert "p4_cheiro_1897" in {source["id"] for source in result["sources"]}


@pytest.mark.parametrize(
    "args",
    [
        {"mount_observations": [SUN, SUN]},
        {"mount_observations": [SUN], "hand": "both"},
        {"mount_observations": [{**SUN, "mount_id": "qian"}]},
        {"mount_observations": []},
    ],
)
def test_ambiguous_or_unknown_mounts_are_rejected(args):
    assert (
        fatebridge.run("palm_reading", args, format="json")["error_code"]
        == "validation_error"
    )


@pytest.mark.parametrize(
    ("tool", "args", "field", "expected"),
    [
        (
            "face_reading",
            {"five_eyes": WIDTHS},
            "five_eyes.ratios.left_eye",
            {"five_eyes": {"ratios": {"left_eye": 0.19}}},
        ),
        (
            "palm_reading",
            {"mount_observations": [SUN]},
            "western_mounts.sun.name_zh",
            {"western_mounts": {"sun": {"name_zh": "太阳丘"}}},
        ),
    ],
)
def test_measurements_are_selectable_on_all_surfaces(
    tool, args, field, expected, tmp_path, monkeypatch, capsys
):
    sdk = fatebridge.run(tool, args, format="json", fields=[field], as_of=AS_OF)
    assert business(sdk) == expected
    assert (
        three_surfaces(
            get_spec(tool), args, [field], AS_OF, tmp_path, monkeypatch, capsys
        )
        == expected
    )


@pytest.mark.parametrize("omitted", WIDTHS)
def test_five_widths_require_each_landmark_span(omitted):
    partial = {k: v for k, v in WIDTHS.items() if k != omitted}
    response = fatebridge.run("face_reading", {"five_eyes": partial}, format="json")
    assert response["error_code"] == "validation_error"
    assert response["issues"][0]["path"] == f"five_eyes.{omitted}"
