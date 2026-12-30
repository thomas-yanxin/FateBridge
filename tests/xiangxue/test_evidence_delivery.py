"""User-visible facts and source resolution across FateBridge transports."""

import pytest

import fatebridge
from fatebridge.application.tool_catalog import get_spec
from fatebridge.core.xiangxue import (
    FaceReadingRequest,
    PalmReadingRequest,
    evaluate_face_reading,
    evaluate_palm_reading,
)
from tests.support.transports import AS_OF, business, three_surfaces

FINGERS = {
    f"{hand}_{digit}": "whorl"
    for hand in ("left", "right")
    for digit in ("thumb", "index", "middle", "ring", "pinky")
}


@pytest.mark.parametrize(
    ("tool", "args", "fields", "expected"),
    [
        (
            "face_reading",
            {"gender": "female", "nominal_age": 46},
            [
                "annual_age_site.current_site.name_zh",
                "annual_age_site.current_site.anatomical_side",
            ],
            {
                "annual_age_site": {
                    "current_site": {"name_zh": "右颧", "anatomical_side": "right"}
                }
            },
        ),
        (
            "palm_reading",
            {
                "trigram_layout_school": "kan_wrist_qian_radial",
                "trigram_observations": [{"trigram_id": "qian", "prominence": "flat"}],
            },
            [
                "reference_tables.palm_trigrams_and_mounts.qian.western_mount_zh",
                "reference_tables.palm_trigrams_and_mounts.qian.western_mount_id",
            ],
            {
                "reference_tables": {
                    "palm_trigrams_and_mounts": {
                        "qian": {
                            "western_mount_id": "neptune",
                            "western_mount_zh": "海王星丘",
                        }
                    }
                }
            },
        ),
        (
            "palm_reading",
            {"fingerprints": FINGERS},
            ["fingerprints.whorl_count", "fingerprints.loop_count"],
            {"fingerprints": {"whorl_count": 10, "loop_count": 0}},
        ),
    ],
)
def test_four_transports_deliver_the_same_observations(
    tool, args, fields, expected, tmp_path, monkeypatch, capsys
):
    sdk = fatebridge.run(tool, args, format="json", fields=fields, as_of=AS_OF)
    assert business(sdk) == expected
    assert (
        three_surfaces(
            get_spec(tool), args, fields, AS_OF, tmp_path, monkeypatch, capsys
        )
        == expected
    )


def test_batch_keeps_hands_separate_and_whorls_visible():
    calls = [
        {
            "id": hand,
            "tool": "palm_reading",
            "arguments": {
                "hand": hand,
                "dominant_hand": "right",
                "major_lines": {"life_line": quality},
            },
        }
        for hand, quality in (("left", "absent"), ("right", "deep_clear"))
    ]
    calls.append(
        {
            "id": "ten",
            "tool": "palm_reading",
            "arguments": {"hand": "both", "fingerprints": FINGERS},
        }
    )
    batch = fatebridge.batch(calls, format="json")
    assert batch["succeeded"] == 3
    left, right, ten = [r["result"] for r in batch["results"]]
    assert left["laterality"]["inspected_hand"] == "left"
    assert right["laterality"]["inspected_hand"] == "right"
    assert left["lines_and_patterns"]["reported_lines"][0]["quality"] == "absent"
    assert right["lines_and_patterns"]["reported_lines"][0]["quality"] == "deep_clear"
    assert ten["fingerprints"]["whorl_count"] == 10


def _source_ids(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key.endswith("source_ids"):
                yield from item
            else:
                yield from _source_ids(item)
    elif isinstance(value, list):
        for item in value:
            yield from _source_ids(item)


@pytest.mark.parametrize(
    "tool,args",
    [
        (
            "face_reading",
            {"three_divisions": {"upper": 1, "middle": 1, "lower": 1, "confidence": 0}},
        ),
        ("face_reading", {"five_mountains": {"central_nose": "balanced"}}),
        ("face_reading", {"complexion": {"color": "chi_red", "season": "summer"}}),
        (
            "palm_reading",
            {
                "major_lines": {"fate_line": "absent"},
                "line_events": [
                    {"line": "fate_line", "event_type": "break", "position_ratio": 0.72}
                ],
            },
        ),
        ("palm_reading", {"palm_geometry": {"cheiro_type": "square"}}),
    ],
)
def test_sources_resolve_in_compact_and_expanded_views(tool, args):
    normal = fatebridge.run(tool, args, format="json", include=["classical_citations"])
    assert "reference_tables" not in normal
    assert set(_source_ids(normal)) <= {row["id"] for row in normal["sources"]}
    for by_flag in (False, True):
        expanded = fatebridge.run(
            tool,
            {**args, "include_reference_tables": by_flag},
            format="json",
            include=["audit", "reference_tables"],
        )
        tables = expanded["reference_tables"]
        assert tables["rule_provenance"]
        assert "source_catalog" not in tables
        if by_flag:
            assert set(_source_ids(tables)) <= {
                row["id"] for row in expanded["sources"]
            }
        else:
            assert expanded["sources"] == normal["sources"]
        assert set(_source_ids(expanded)) <= {
            row["id"] for row in expanded["audit_details"]["full_sources"]
        }


def test_modifying_an_evaluation_cannot_change_future_lookups():
    face = FaceReadingRequest(nominal_age=46, gender="female")
    palm = PalmReadingRequest(palm_geometry={"cheiro_type": "square"})
    evaluate_face_reading(face)["reference_tables"]["five_mountains"]["central_nose"][
        "source_ids"
    ].append("changed")
    evaluate_palm_reading(palm)["hand_shape"]["cheiro_seven_type"]["source_ids"].append(
        "changed"
    )
    assert "changed" not in set(_source_ids(evaluate_face_reading(face)))
    assert "changed" not in set(_source_ids(evaluate_palm_reading(palm)))


def test_whorl_references_are_exposed_alongside_classifications():
    result = fatebridge.run(
        "palm_reading", {"include_reference_tables": True}, format="json"
    )
    tables = result["reference_tables"]
    assert set(tables["whorl_table"]) == {str(i) for i in range(11)}
    assert (
        tables["rule_provenance"]["whorl_table"]["evidence_type"]
        == "project_convention"
    )
