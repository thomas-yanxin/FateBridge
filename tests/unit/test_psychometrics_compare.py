"""Unit tests for psychometric pair comparison (psychometrics_compare)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fatebridge import run
from fatebridge.core.contracts.compatibility_extended import PsychometricsCompareOutput
from fatebridge.core.psychometrics.enneagram import TOTAL_ITEMS as ENNEAGRAM_ITEMS
from fatebridge.core.psychometrics.ipip_big_five import TOTAL_ITEMS as IPIP_ITEMS
from fatebridge.core.psychometrics.jungian_type import TOTAL_ITEMS as JUNGIAN_ITEMS
from fatebridge.core.psychometrics.romantic_competence import (
    TOTAL_ITEMS as ROMANTIC_ITEMS,
)
from fatebridge.core.requests.psychometrics import PsychometricsCompareRequest
from fatebridge.services.psychometrics import calculate_psychometrics_compare


def _uniform_answers(count: int, value: int) -> dict[int, int]:
    return {i: value for i in range(1, count + 1)}


def test_psychometrics_compare_ipip_big_five() -> None:
    p1 = _uniform_answers(IPIP_ITEMS, 5)
    p2 = _uniform_answers(IPIP_ITEMS, 1)
    req = PsychometricsCompareRequest(
        scale="ipip_big_five",
        person1_answers=p1,
        person2_answers=p2,
    )
    res = calculate_psychometrics_compare(**req.model_dump())
    validated = PsychometricsCompareOutput.model_validate(
        res, context={"full_result": True}
    )
    assert validated.status == "complete"
    assert len(res["dimensions"]) == 5
    for row in res["dimensions"].values():
        assert row["delta"] == round(row["person1"] - row["person2"], 4)
        assert row["abs_delta"] == round(abs(row["delta"]), 4)
    assert "neuroticism_mirror_delta" in res["structural_pairing"]
    assert "compatibility_score" not in res
    assert "summary" not in res


def test_psychometrics_compare_jungian_type_letters_and_functions() -> None:
    # Make person1 high on positive-keyed items (keying=+1 -> I/S/T/J? let's verify deltas & letters)
    p1 = {i: (5 if i % 4 in (1, 2) else 1) for i in range(1, JUNGIAN_ITEMS + 1)}
    p2 = {i: (1 if i % 4 in (1, 2) else 5) for i in range(1, JUNGIAN_ITEMS + 1)}
    req = PsychometricsCompareRequest(
        scale="jungian_type",
        person1_answers=p1,
        person2_answers=p2,
    )
    res = calculate_psychometrics_compare(**req.model_dump())
    validated = PsychometricsCompareOutput.model_validate(
        res, context={"full_result": True}
    )
    assert validated.status == "complete"
    pairing = res["structural_pairing"]
    assert set(pairing.keys()) >= {
        "person1_type_code",
        "person2_type_code",
        "shared_letters",
        "differing_letters",
        "shared_ego_functions",
    }
    assert (
        len(pairing["shared_letters"])
        + len(pairing["differing_letters"])
        + len(pairing["tied_or_incomplete_axes"])
        == 4
    )


def test_psychometrics_compare_romantic_competence_quadrants() -> None:
    # Secure-leaning vs uniform midpoint
    p1 = {
        i: (5 if ((i - 1) // 5) % 2 == 0 else 1) for i in range(1, ROMANTIC_ITEMS + 1)
    }
    p2 = _uniform_answers(ROMANTIC_ITEMS, 3)
    req = PsychometricsCompareRequest(
        scale="romantic_competence",
        person1_answers=p1,
        person2_answers=p2,
    )
    res = calculate_psychometrics_compare(**req.model_dump())
    validated = PsychometricsCompareOutput.model_validate(
        res, context={"full_result": True}
    )
    assert validated.status == "complete"
    pairing = res["structural_pairing"]
    assert pairing["person1_quadrant"] == "secure"
    assert pairing["person2_quadrant"] == "borderline"
    assert pairing["same_quadrant"] is None
    assert pairing["anxiety_abs_delta"] == round(abs(pairing["anxiety_delta"]), 4)


@pytest.mark.parametrize("swap", [False, True])
def test_psychometrics_compare_disjoint_borderline_quadrants(swap: bool) -> None:
    lower = _uniform_answers(ROMANTIC_ITEMS, 3)
    upper = lower.copy()
    lower.update({2: 5, 7: 1, 12: 5, 17: 1, 22: 5, 27: 1})
    upper.update({2: 1, 7: 5, 12: 1, 17: 5, 22: 1, 27: 5})
    first, second = (upper, lower) if swap else (lower, upper)
    result = run(
        "psychometrics_compare",
        {
            "scale": "romantic_competence",
            "person1_answers": first,
            "person2_answers": second,
        },
        include=["*"],
    )
    pairing = result["structural_pairing"]
    assert pairing["person1_quadrant"] == pairing["person2_quadrant"] == "borderline"
    assert pairing["same_quadrant"] is False


def test_psychometrics_compare_enneagram_centers_and_partial() -> None:
    p1 = {i: (5 if i % 9 == 1 else 2) for i in range(1, ENNEAGRAM_ITEMS + 1)}
    p2 = {i: (5 if i % 9 == 4 else 2) for i in range(1, ENNEAGRAM_ITEMS + 1)}
    req = PsychometricsCompareRequest(
        scale="enneagram",
        person1_answers=p1,
        person2_answers=p2,
    )
    res = calculate_psychometrics_compare(**req.model_dump())
    validated = PsychometricsCompareOutput.model_validate(
        res, context={"full_result": True}
    )
    assert validated.status == "complete"
    pairing = res["structural_pairing"]
    assert pairing["person1_primary_type"] == 1
    assert pairing["person2_primary_type"] == 4
    assert pairing["person1_dominant_center"] == "gut"
    assert pairing["person2_dominant_center"] == "heart"
    assert pairing["same_dominant_center"] is False
    assert set(pairing["center_deltas"].keys()) == {"gut", "heart", "head"}

    # Partial answers (only items 1..5 for person1)
    partial_req = PsychometricsCompareRequest(
        scale="enneagram",
        person1_answers={"1": 5, "10": 4, "19": 5, "28": 4},
        person2_answers=p2,
    )
    partial_res = calculate_psychometrics_compare(**partial_req.model_dump())
    assert partial_res["status"] == "partial"


def test_psychometrics_compare_request_rejects_out_of_range_items() -> None:
    with pytest.raises(ValidationError):
        PsychometricsCompareRequest(
            scale="jungian_type",
            person1_answers={33: 4},
            person2_answers={1: 3},
        )
    with pytest.raises(ValidationError):
        PsychometricsCompareRequest(
            scale="ipip_big_five",
            person1_answers={},
            person2_answers={1: 3},
        )
