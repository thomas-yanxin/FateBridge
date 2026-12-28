"""Comprehensive test suite for FateBridge psychometric scales and shared engine."""

from __future__ import annotations

import asyncio
import json
import math
import re

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client
from jsonschema import Draft202012Validator
from pydantic import ValidationError

import fatebridge
import fatebridge.api as api_module
import fatebridge.mcp_server as mcp_module
from fatebridge.cli import run as cli_run
from fatebridge.core.psychometrics.engine import (
    DimensionSpec,
    ScaleItem,
    ScaleSpec,
    list_scale_items,
    score_likert_scale,
)
from fatebridge.core.psychometrics.enneagram import (
    DISINTEGRATION_ARROW,
    ENNEAGRAM_ITEMS,
    INTEGRATION_ARROW,
    ITEMS_BY_TYPE,
    TYPE_ORDER,
    list_enneagram_items,
    score_enneagram,
)
from fatebridge.core.psychometrics.jungian_type import (
    AXIS_METADATA,
    AXIS_ORDER,
    ITEMS_BY_AXIS,
    JUNGIAN_ITEMS,
    list_jungian_type_items,
    score_jungian_type,
)
from fatebridge.core.psychometrics.romantic_competence import (
    DIMENSION_ORDER as ROMANTIC_DIMENSION_ORDER,
)
from fatebridge.core.psychometrics.romantic_competence import (
    ITEMS_BY_DIMENSION as ROMANTIC_ITEMS_BY_DIMENSION,
)
from fatebridge.core.psychometrics.romantic_competence import (
    ROMANTIC_COMPETENCE_ITEMS,
    list_romantic_competence_items,
    score_romantic_competence,
)
from fatebridge.core.requests.psychometrics import (
    EnneagramRequest,
    JungianTypeRequest,
    RomanticCompetenceRequest,
)
from fatebridge.services.psychometrics import (
    calculate_enneagram,
    calculate_ipip_big_five,
    calculate_jungian_type,
    calculate_romantic_competence,
)
from fatebridge.services.tool_catalog import all_catalog, get_spec
from fatebridge.utils.errors import ParameterError
from tests.support.transports import call_calculation, describe_capability

_SNAKE_CASE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _assert_strict_snake_case_keys(obj: object, path: str = "$") -> None:
    if isinstance(obj, dict):
        if path.endswith(".response_scale"):
            assert set(obj.keys()) == {"1", "2", "3", "4", "5"}
            return
        for key, value in obj.items():
            assert isinstance(key, str), f"Non-string key at {path}: {key!r}"
            assert not _CJK_RE.search(key), f"CJK key at {path}: {key!r}"
            assert _SNAKE_CASE_RE.match(key), f"Non-snake_case key at {path}: {key!r}"
            _assert_strict_snake_case_keys(value, f"{path}.{key}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_strict_snake_case_keys(item, f"{path}[{idx}]")


def _client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    api_module._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api_module,
        "API_KEY_AUTHENTICATOR",
        api_module.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    return TestClient(api_module.app)


# ---------------------------------------------------------------------------
# 1. Shared Engine Tests
# ---------------------------------------------------------------------------


def test_shared_engine_list_and_score_contract() -> None:
    spec = ScaleSpec(
        scale_id="mini_test",
        method_id="fatebridge.mini_test.v1",
        scale_name="Mini Test",
        scale_name_zh="微测试",
        author="FateBridge",
        license="Public Domain",
        dimensions=(
            DimensionSpec(
                key="alpha",
                name="Alpha",
                label_zh="甲",
                total_items=3,
                min_answered=2,
            ),
        ),
        items=(
            ScaleItem(1, "alpha", 1, "Forward 1", "正向1"),
            ScaleItem(2, "alpha", -1, "Reverse 2", "反向2"),
            ScaleItem(3, "alpha", 1, "Forward 3", "正向3"),
        ),
        response_scale={"1": "Low", "5": "High"},
        reverse_scoring_rule="6 - raw",
        missing_item_policy="prorate>=2",
        items_per_dimension=3,
        min_answered_per_dimension=2,
    )
    listed = list_scale_items(spec)
    assert listed["item_count"] == 3
    assert listed["provenance"]["scale_id"] == "mini_test"
    with pytest.raises(ValueError):
        list_scale_items(spec, dimension="nonexistent")

    scored = score_likert_scale(spec, {1: 5, 2: 1})
    dim = scored["dimensions"]["alpha"]
    assert dim["status"] == "prorated"
    assert dim["raw_sum"] == 10
    assert dim["prorated_sum"] == 15.0
    assert dim["mean"] == 5.0
    assert dim["missing_item_ids"] == [3]


# ---------------------------------------------------------------------------
# 2. Jungian Type (32-item) Tests
# ---------------------------------------------------------------------------


def _jungian_answers_for_type(type_code: str, high_val: int = 5) -> dict[int, int]:
    """Generate deterministic 32-item answers targeting a specific 4-letter type."""
    target_poles = {
        "ie": type_code[0],
        "sn": type_code[1],
        "tf": type_code[2],
        "jp": type_code[3],
    }
    low_val = 6 - high_val
    answers: dict[int, int] = {}
    for axis in AXIS_ORDER:
        low_pole, high_pole, _, _ = AXIS_METADATA[axis]
        want_high = target_poles[axis] == high_pole
        assert want_high or target_poles[axis] == low_pole
        for item in ITEMS_BY_AXIS[axis]:
            if item.keying == 1:
                answers[item.item_id] = high_val if want_high else low_val
            else:
                answers[item.item_id] = low_val if want_high else high_val
    return answers


def test_jungian_items_structure_and_filtering() -> None:
    assert len(JUNGIAN_ITEMS) == 32
    assert [item.item_id for item in JUNGIAN_ITEMS] == list(range(1, 33))
    for axis in AXIS_ORDER:
        axis_items = ITEMS_BY_AXIS[axis]
        assert len(axis_items) == 8
        assert sum(1 for item in axis_items if item.keying == 1) == 4
        assert sum(1 for item in axis_items if item.keying == -1) == 4
        subset = list_jungian_type_items(axis=axis)
        assert subset["axis_filter"] == axis
        assert subset["item_count"] == 8
        assert all(row["low_anchor"] and row["high_anchor"] for row in subset["items"])
    assert list_jungian_type_items()["item_count"] == 32


@pytest.mark.parametrize(
    ("target_type", "expected_temp", "expected_ego"),
    [
        ("INTJ", "NT", ["Ni", "Te", "Fi", "Se"]),
        ("INFJ", "NF", ["Ni", "Fe", "Ti", "Se"]),
        ("ENTP", "NT", ["Ne", "Ti", "Fe", "Si"]),
        ("ENFP", "NF", ["Ne", "Fi", "Te", "Si"]),
        ("ISTJ", "SJ", ["Si", "Te", "Fi", "Ne"]),
        ("ISFJ", "SJ", ["Si", "Fe", "Ti", "Ne"]),
        ("ESTP", "SP", ["Se", "Ti", "Fe", "Ni"]),
        ("ESFP", "SP", ["Se", "Fi", "Te", "Ni"]),
        ("ENTJ", "NT", ["Te", "Ni", "Se", "Fi"]),
        ("ENFJ", "NF", ["Fe", "Ni", "Se", "Ti"]),
        ("INTP", "NT", ["Ti", "Ne", "Si", "Fe"]),
        ("INFP", "NF", ["Fi", "Ne", "Si", "Te"]),
        ("ESTJ", "SJ", ["Te", "Si", "Ne", "Fi"]),
        ("ESFJ", "SJ", ["Fe", "Si", "Ne", "Ti"]),
        ("ISTP", "SP", ["Ti", "Se", "Ni", "Fe"]),
        ("ISFP", "SP", ["Fi", "Se", "Ni", "Te"]),
    ],
)
def test_jungian_all_16_types_and_grant_stacks(
    target_type: str,
    expected_temp: str,
    expected_ego: list[str],
) -> None:
    res = score_jungian_type(_jungian_answers_for_type(target_type, high_val=5))
    _assert_strict_snake_case_keys(res)
    assert res["scale_id"] == "jungian_type_32"
    assert res["status"] == "complete"
    assert res["type_code"] == target_type
    assert res["ie_classification"] == target_type[0]
    assert res["has_tie"] is False
    assert res["candidate_type_codes"] == [target_type]
    assert res["temperament_code"] == expected_temp
    diag = res["response_diagnostics"]
    assert diag["answered_count"] == 32
    assert diag["distinct_values_used"] == 2
    assert diag["min_value"] == 1
    assert diag["max_value"] == 5
    assert diag["extreme_response_ratio"] == 1.0
    assert diag["is_straightlined"] is False
    assert diag["raw_std"] > 0.0

    stack = res["cognitive_function_stack"]
    assert stack is not None
    assert len(stack) == 8
    assert [row["function"] for row in stack[:4]] == expected_ego
    assert len({row["function"] for row in stack}) == 8

    for axis in AXIS_ORDER:
        d = res["dichotomies"][axis]
        assert d["midpoint"] == 3.0
        assert "clarity_band" not in d
        assert res["engineering_indices"]["clarity_bands"][axis] == "very_clear"
        assert d["margin_from_midpoint"] == 2.0
        assert d["low_pole_pct"] + d["high_pole_pct"] == 100.0
        assert abs(d["polarity_score"]) == 1.0


def test_jungian_ties_clarity_bands_and_proration() -> None:
    # All 3s -> complete tie across all 4 axes (XXXX, 16 candidates, no Grant stack).
    all_mid = score_jungian_type({i: 3 for i in range(1, 33)})
    assert all_mid["ie_classification"] == "tie"
    assert all_mid["type_code"] == "XXXX"
    assert all_mid["has_tie"] is True
    assert len(all_mid["candidate_type_codes"]) == 16
    assert all_mid["temperament_code"] is None
    assert all_mid["cognitive_function_stack"] is None
    assert all_mid["response_diagnostics"]["is_straightlined"] is True
    assert all_mid["response_diagnostics"]["all_answered_identical"] is True
    assert all_mid["response_diagnostics"]["max_consecutive_identical_run"] == 32
    assert all_mid["response_diagnostics"]["midpoint_ratio"] == 1.0
    assert all_mid["response_diagnostics"]["distinct_values_used"] == 1
    assert all_mid["response_diagnostics"]["raw_std"] == 0.0
    jungian_spec = get_spec("jungian_type")
    assert jungian_spec is not None
    assert "oejts" not in jungian_spec.keywords
    audited_j = fatebridge.run(
        "jungian_type", {"action": "list_items"}, include=["audit"]
    )
    assert audited_j["provenance"]["license"] == "Apache-2.0"
    for axis in AXIS_ORDER:
        assert "clarity_band" not in all_mid["dichotomies"][axis]
        assert all_mid["engineering_indices"]["clarity_bands"][axis] == "tie"
        assert all_mid["dichotomies"][axis]["polarity_score"] == 0.0

    # Single-axis tie on ie, slight/moderate/clear on sn/tf/jp.
    answers = _jungian_answers_for_type(
        "ENFP", high_val=4
    )  # mean=4.0 -> clear (margin 1.0)
    for item in ITEMS_BY_AXIS["ie"]:
        answers[item.item_id] = 3  # tie on ie -> XNFP
    one_tie = score_jungian_type(answers)
    assert one_tie["ie_classification"] == "tie"
    assert one_tie["type_code"] == "XNFP"
    assert one_tie["has_tie"] is True
    assert one_tie["candidate_type_codes"] == ["INFP", "ENFP"]
    assert one_tie["temperament_code"] == "NF"
    assert one_tie["cognitive_function_stack"] is None
    assert one_tie["engineering_indices"]["clarity_bands"]["sn"] == "clear"

    # Proration: 6/8 on ie (prorated), 5/8 on jp (insufficient -> type_code=None).
    partial_ans = _jungian_answers_for_type("INTJ", high_val=5)
    for item in ITEMS_BY_AXIS["ie"][6:]:
        del partial_ans[item.item_id]
    for item in ITEMS_BY_AXIS["jp"][5:]:
        del partial_ans[item.item_id]
    partial = score_jungian_type(partial_ans)
    assert partial["status"] == "partial"
    assert partial["has_tie"] is None
    assert partial["dichotomies"]["ie"]["status"] == "prorated"
    assert partial["dichotomies"]["ie"]["mean"] == 1.0
    assert partial["dichotomies"]["jp"]["status"] == "insufficient_items"
    assert partial["dichotomies"]["jp"]["mean"] is None
    assert partial["type_code"] is None
    assert partial["candidate_type_codes"] == []
    assert partial["cognitive_function_stack"] is None
    assert partial["temperament_code"] == "NT"

    # Partial with a scored axis tied -> has_tie is True (Kleene OR).
    partial_tie_ans = dict(partial_ans)
    for item in ITEMS_BY_AXIS["sn"]:
        partial_tie_ans[item.item_id] = 3
    partial_tie = score_jungian_type(partial_tie_ans)
    assert partial_tie["has_tie"] is True


# ---------------------------------------------------------------------------
# 3. Romantic Competence (30-item) Tests
# ---------------------------------------------------------------------------


def _romantic_answers_by_dim(
    target_means: dict[str, int],
) -> dict[int, int]:
    answers: dict[int, int] = {}
    for dim in ROMANTIC_DIMENSION_ORDER:
        target = target_means[dim]
        for item in ROMANTIC_ITEMS_BY_DIMENSION[dim]:
            answers[item.item_id] = target if item.keying == 1 else (6 - target)
    return answers


def test_romantic_competence_items_and_quadrants() -> None:
    assert len(ROMANTIC_COMPETENCE_ITEMS) == 30
    for dim in ROMANTIC_DIMENSION_ORDER:
        dim_items = ROMANTIC_ITEMS_BY_DIMENSION[dim]
        assert len(dim_items) == 6
        assert sum(1 for item in dim_items if item.keying == 1) == 3
        assert sum(1 for item in dim_items if item.keying == -1) == 3
        assert list_romantic_competence_items(dimension=dim)["item_count"] == 6
    assert list_romantic_competence_items()["item_count"] == 30

    # Secure quadrant: security=5, intimacy=5 -> anxiety=1.0, avoidance=1.0, dist=0.0
    sec_ans = _romantic_answers_by_dim(
        {
            "attachment_security": 5,
            "intimacy_openness": 5,
            "communication_repair": 4,
            "empathy_attunement": 4,
            "boundary_autonomy": 4,
        }
    )
    sec = score_romantic_competence(sec_ans)
    _assert_strict_snake_case_keys(sec)
    assert sec["status"] == "complete"
    assert sec["dimensions"]["attachment_security"]["normalized_100"] == 100.0
    assert sec["dimensions"]["attachment_security"]["rank"] == 1
    assert sec["attachment_model"]["anxiety_score"] == 1.0
    assert sec["attachment_model"]["avoidance_score"] == 1.0
    assert sec["attachment_model"]["quadrant"] == "secure"
    assert sec["attachment_model"]["is_borderline"] is False
    assert sec["attachment_model"]["candidate_quadrants"] == ["secure"]
    assert sec["attachment_model"]["model_of_self"] == 2.0
    assert sec["attachment_model"]["model_of_other"] == 2.0
    assert sec["attachment_model"]["circumplex_angle_deg"] == 45.0
    assert "security_index_100" not in sec["attachment_model"]
    assert "distance_from_secure_origin" not in sec["attachment_model"]
    assert sec["engineering_indices"]["security_index_100"] == 100.0
    assert sec["engineering_indices"]["distance_from_secure_origin"] == 0.0
    assert sec["composite"]["is_complete"] is True
    assert sec["composite"]["scored_dimensions"] == list(ROMANTIC_DIMENSION_ORDER)
    assert sec["composite"]["unscored_dimensions"] == []
    assert sec["response_diagnostics"]["answered_count"] == 30
    assert sec["response_diagnostics"]["is_straightlined"] is False
    assert "overall_mean" not in sec["composite"]
    assert "overall_index_100" not in sec["composite"]
    assert sec["engineering_indices"]["overall_mean"] == 4.4
    assert sec["engineering_indices"]["overall_index_100"] == 85.0
    assert sec["composite"]["dimension_spread"] == 1.0
    assert sec["composite"]["highest_dimensions"] == [
        "attachment_security",
        "intimacy_openness",
    ]
    assert sec["composite"]["lowest_dimensions"] == [
        "communication_repair",
        "empathy_attunement",
        "boundary_autonomy",
    ]

    # Preoccupied: low security (1 -> anxiety=5), high intimacy (5 -> avoidance=1)
    pre_ans = _romantic_answers_by_dim(
        {
            "attachment_security": 1,
            "intimacy_openness": 5,
            "communication_repair": 3,
            "empathy_attunement": 3,
            "boundary_autonomy": 3,
        }
    )
    pre = score_romantic_competence(pre_ans)
    assert pre["attachment_model"]["quadrant"] == "preoccupied"
    assert pre["attachment_model"]["anxiety_margin"] == 2.0
    assert pre["attachment_model"]["avoidance_margin"] == 2.0
    assert pre["engineering_indices"]["distance_from_secure_origin"] == 4.0

    # Dismissing avoidant: high security (5 -> anxiety=1), low intimacy (1 -> avoidance=5)
    dis_ans = _romantic_answers_by_dim(
        {
            "attachment_security": 5,
            "intimacy_openness": 1,
            "communication_repair": 3,
            "empathy_attunement": 3,
            "boundary_autonomy": 3,
        }
    )
    assert (
        score_romantic_competence(dis_ans)["attachment_model"]["quadrant"]
        == "dismissing_avoidant"
    )

    # Fearful avoidant: low security (1 -> anxiety=5), low intimacy (1 -> avoidance=5)
    fear_ans = _romantic_answers_by_dim({dim: 1 for dim in ROMANTIC_DIMENSION_ORDER})
    fear = score_romantic_competence(fear_ans)
    assert fear["attachment_model"]["quadrant"] == "fearful_avoidant"
    assert fear["engineering_indices"]["distance_from_secure_origin"] == round(
        math.hypot(4.0, 4.0), 4
    )
    assert fear["engineering_indices"]["overall_index_100"] == 0.0

    # Borderline: single axis on midpoint (anxiety=3.0, avoidance=2.0 -> 2 candidates)
    border_pair_ans = _romantic_answers_by_dim(
        {
            "attachment_security": 3,  # anxiety=3.0
            "intimacy_openness": 4,  # avoidance=2.0
            "communication_repair": 4,
            "empathy_attunement": 4,
            "boundary_autonomy": 4,
        }
    )
    border_pair = score_romantic_competence(border_pair_ans)["attachment_model"]
    assert border_pair["quadrant"] == "borderline"
    assert border_pair["is_borderline"] is True
    assert border_pair["candidate_quadrants"] == ["secure", "preoccupied"]

    # Borderline: both axes on midpoint 3.0 -> all 4 quadrants & straightlined diagnostics
    border_ans = _romantic_answers_by_dim({dim: 3 for dim in ROMANTIC_DIMENSION_ORDER})
    border_res = score_romantic_competence(border_ans)
    assert border_res["attachment_model"]["quadrant"] == "borderline"
    assert border_res["attachment_model"]["is_borderline"] is True
    assert border_res["attachment_model"]["candidate_quadrants"] == [
        "secure",
        "preoccupied",
        "dismissing_avoidant",
        "fearful_avoidant",
    ]
    assert border_res["attachment_model"]["circumplex_angle_deg"] is None
    assert border_res["response_diagnostics"]["is_straightlined"] is True
    assert (
        fatebridge.run(
            "romantic_competence", {"action": "list_items"}, include=["audit"]
        )["provenance"]["license"]
        == "Apache-2.0"
    )


def test_romantic_competence_proration_and_insufficient() -> None:
    ans = _romantic_answers_by_dim({dim: 4 for dim in ROMANTIC_DIMENSION_ORDER})
    # 5/6 on attachment_security -> prorated; 4/6 on boundary_autonomy -> insufficient
    del ans[ROMANTIC_ITEMS_BY_DIMENSION["attachment_security"][5].item_id]
    for item in ROMANTIC_ITEMS_BY_DIMENSION["boundary_autonomy"][4:]:
        del ans[item.item_id]

    res = score_romantic_competence(ans)
    assert res["status"] == "partial"
    assert res["dimensions"]["attachment_security"]["status"] == "prorated"
    assert res["dimensions"]["attachment_security"]["mean"] == 4.0
    assert res["dimensions"]["attachment_security"]["prorated_sum"] == 24.0
    assert res["dimensions"]["boundary_autonomy"]["status"] == "insufficient_items"
    assert res["dimensions"]["boundary_autonomy"]["mean"] is None
    assert res["dimensions"]["boundary_autonomy"]["rank"] is None
    assert res["composite"]["scored_dimension_count"] == 4
    assert res["composite"]["is_complete"] is False
    assert res["composite"]["scored_dimensions"] == [
        "attachment_security",
        "intimacy_openness",
        "communication_repair",
        "empathy_attunement",
    ]
    assert res["composite"]["unscored_dimensions"] == ["boundary_autonomy"]
    assert res["engineering_indices"]["overall_mean"] is None

    # Kleene OR for is_borderline when one attachment axis is missing.
    anx_only_non_mid = _romantic_answers_by_dim(
        {dim: 4 for dim in ROMANTIC_DIMENSION_ORDER}
    )
    for item in ROMANTIC_ITEMS_BY_DIMENSION["intimacy_openness"][4:]:
        del anx_only_non_mid[item.item_id]
    res_unknown_borderline = score_romantic_competence(anx_only_non_mid)
    assert res_unknown_borderline["attachment_model"]["anxiety_score"] == 2.0
    assert res_unknown_borderline["attachment_model"]["avoidance_score"] is None
    assert res_unknown_borderline["attachment_model"]["is_borderline"] is None

    anx_only_mid = _romantic_answers_by_dim(
        {**{dim: 4 for dim in ROMANTIC_DIMENSION_ORDER}, "attachment_security": 3}
    )
    for item in ROMANTIC_ITEMS_BY_DIMENSION["intimacy_openness"][4:]:
        del anx_only_mid[item.item_id]
    res_true_borderline = score_romantic_competence(anx_only_mid)
    assert res_true_borderline["attachment_model"]["anxiety_score"] == 3.0
    assert res_true_borderline["attachment_model"]["avoidance_score"] is None
    assert res_true_borderline["attachment_model"]["is_borderline"] is True


# ---------------------------------------------------------------------------
# 4. Enneagram (45-item) Tests
# ---------------------------------------------------------------------------


def _enneagram_answers_by_type(scores: dict[int, int]) -> dict[int, int]:
    answers: dict[int, int] = {}
    for type_num in range(1, 10):
        val = scores[type_num]
        for item in ITEMS_BY_TYPE[f"type_{type_num}"]:
            answers[item.item_id] = val
    return answers


def test_enneagram_items_and_full_profile() -> None:
    assert len(ENNEAGRAM_ITEMS) == 45
    assert all(item.keying == 1 for item in ENNEAGRAM_ITEMS)
    for type_key in TYPE_ORDER:
        assert len(ITEMS_BY_TYPE[type_key]) == 5
        assert list_enneagram_items(type_key=type_key)["item_count"] == 5
    assert list_enneagram_items()["item_count"] == 45

    # Primary=4 (5.0), right wing 5 (4.0) > left wing 3 (2.0) -> 4w5;
    # gut top = 9 (4.4), heart top = 4 (5.0), head top = 5 (4.0) -> Tritype 495.
    ans = _enneagram_answers_by_type(
        {
            1: 2,
            2: 3,
            3: 2,
            4: 5,
            5: 4,
            6: 2,
            7: 1,
            8: 2,
            9: 4,
        }
    )
    # Bump type 9 slightly by +2 raw points (mean 4.4)
    t9_items = ITEMS_BY_TYPE["type_9"]
    ans[t9_items[0].item_id] = 5
    ans[t9_items[1].item_id] = 5

    res = score_enneagram(ans)
    _assert_strict_snake_case_keys(res)
    assert res["status"] == "complete"
    assert set(res["types"].keys()) == {f"type_{i}" for i in range(1, 10)}
    assert res["primary_type"] == 4
    assert res["primary_type_candidates"] == [4]
    assert res["has_primary_tie"] is False
    assert res["top_margin"] == 0.6  # 5.0 - 4.4

    assert res["wing"]["wing_type"] == 5
    assert res["wing"]["wing_code"] == "4w5"
    assert res["wing"]["left_type"] == 3
    assert res["wing"]["left_mean"] == 2.0
    assert res["wing"]["right_type"] == 5
    assert res["wing"]["right_mean"] == 4.0
    assert res["wing"]["wing_margin"] == 2.0
    assert res["wing"]["is_balanced_wing"] is False

    assert res["tritype"]["gut_top"] == 9
    assert res["tritype"]["heart_top"] == 4
    assert res["tritype"]["head_top"] == 5
    assert res["tritype"]["ordered_types"] == [4, 9, 5]
    assert res["tritype"]["tritype_code"] == "495"
    assert res["tritype"]["dominant_center"] == "heart"

    assert res["arrows"]["integration_type"] == INTEGRATION_ARROW[4] == 1
    assert res["arrows"]["integration_mean"] == 2.0
    assert res["arrows"]["disintegration_type"] == DISINTEGRATION_ARROW[4] == 2
    assert res["arrows"]["disintegration_mean"] == 3.0

    ips_sum = sum(res["types"][k]["ipsative_share"] for k in TYPE_ORDER)
    z_sum = sum(res["types"][k]["z_score"] for k in TYPE_ORDER)
    assert abs(ips_sum - 1.0) < 0.005
    assert abs(z_sum) < 0.005
    assert [row["type_number"] for row in res["ranking"]][:3] == [4, 9, 5]
    assert res["profile_differentiation"] == 4.0  # 5.0 - 1.0
    assert res["response_diagnostics"]["answered_count"] == 45
    assert res["response_diagnostics"]["is_straightlined"] is False

    expected_obj_rel = {
        "type_1": "frustration",
        "type_2": "rejection",
        "type_3": "attachment",
        "type_4": "frustration",
        "type_5": "rejection",
        "type_6": "attachment",
        "type_7": "frustration",
        "type_8": "rejection",
        "type_9": "attachment",
    }
    for tk, exp_group in expected_obj_rel.items():
        assert res["types"][tk]["object_relations_group"] == exp_group

    triads = res["triad_profiles"]
    assert triads["centers"]["dominant"] == "heart"
    assert triads["centers"]["means"] == {
        "gut": 2.8,
        "heart": 3.3333,
        "head": 2.3333,
    }
    assert triads["hornevian"]["dominant"] == "withdrawn"
    assert triads["hornevian"]["means"]["withdrawn"] == 4.4667
    assert triads["harmonic"]["dominant"] == "reactive"
    assert triads["harmonic"]["means"]["reactive"] == 3.0
    assert triads["object_relations"]["dominant"] == "rejection"
    assert triads["object_relations"]["means"]["rejection"] == 3.0


def test_enneagram_wing_wraparound_ties_and_proration() -> None:
    # Wrap 9 -> 1 (9w1) and 1 -> 9 (1w9).
    ans_9w1 = _enneagram_answers_by_type({i: 2 for i in range(1, 10)})
    ans_9w1.update(
        _enneagram_answers_by_type(
            {9: 5, 1: 4, 8: 2, 2: 1, 3: 1, 4: 1, 5: 3, 6: 1, 7: 1}
        )
    )
    res_9w1 = score_enneagram(ans_9w1)
    assert res_9w1["primary_type"] == 9
    assert res_9w1["wing"]["left_type"] == 8
    assert res_9w1["wing"]["right_type"] == 1
    assert res_9w1["wing"]["wing_type"] == 1
    assert res_9w1["wing"]["wing_code"] == "9w1"

    ans_1w9 = _enneagram_answers_by_type(
        {1: 5, 9: 4, 2: 2, 3: 1, 4: 1, 5: 3, 6: 1, 7: 1, 8: 1}
    )
    res_1w9 = score_enneagram(ans_1w9)
    assert res_1w9["primary_type"] == 1
    assert res_1w9["wing"]["left_type"] == 9
    assert res_1w9["wing"]["right_type"] == 2
    assert res_1w9["wing"]["wing_type"] == 9
    assert res_1w9["wing"]["wing_code"] == "1w9"

    # Balanced wing when left == right.
    ans_bal = _enneagram_answers_by_type(
        {1: 5, 9: 3, 2: 3, 3: 1, 4: 1, 5: 2, 6: 1, 7: 1, 8: 1}
    )
    res_bal = score_enneagram(ans_bal)
    assert res_bal["wing"]["is_balanced_wing"] is True
    assert res_bal["wing"]["wing_type"] is None
    assert res_bal["wing"]["wing_code"] is None
    assert res_bal["wing"]["wing_candidates"] == [2, 9]

    # Flat profile -> lossless tie across all 9 types, z_score == 0.0.
    flat = score_enneagram({i: 3 for i in range(1, 46)})
    assert flat["primary_type"] is None
    assert flat["has_primary_tie"] is True
    assert flat["primary_type_candidates"] == list(range(1, 10))
    assert flat["top_margin"] == 0.0
    assert flat["wing"] is None
    assert flat["arrows"] is None
    assert flat["profile_differentiation"] == 0.0
    assert flat["response_diagnostics"]["is_straightlined"] is True
    assert all(flat["types"][k]["z_score"] == 0.0 for k in TYPE_ORDER)

    # Two-way primary tie + tied tritype ordering permutations
    tie_45_ans = _enneagram_answers_by_type(
        {1: 2, 2: 2, 3: 2, 4: 5, 5: 5, 6: 2, 7: 2, 8: 2, 9: 3}
    )
    tie_45 = score_enneagram(tie_45_ans)
    assert tie_45["has_primary_tie"] is True
    assert tie_45["primary_type"] is None
    assert tie_45["primary_type_candidates"] == [4, 5]
    assert tie_45["wing"] is None
    assert tie_45["arrows"] is None
    assert [row["type_number"] for row in tie_45["candidate_profiles"]] == [4, 5]
    assert tie_45["candidate_profiles"][0]["wing"]["wing_code"] == "4w5"
    assert tie_45["candidate_profiles"][0]["arrows"]["integration_type"] == 1
    assert tie_45["candidate_profiles"][1]["wing"]["wing_code"] == "5w4"
    assert tie_45["tritype"]["has_tritype_tie"] is True
    assert tie_45["tritype"]["tritype_code"] is None
    assert tie_45["tritype"]["ordered_types"] == []
    assert set(tie_45["tritype"]["tritype_candidates"]) == {"459", "549"}
    assert (
        fatebridge.run("enneagram", {"action": "list_items"}, include=["audit"])[
            "provenance"
        ]["license"]
        == "Apache-2.0"
    )

    # Proration: 4/5 on type_1 -> prorated; 3/5 on type_2 -> insufficient.
    partial_ans = dict(ans_1w9)
    del partial_ans[ITEMS_BY_TYPE["type_1"][4].item_id]
    del partial_ans[ITEMS_BY_TYPE["type_2"][3].item_id]
    del partial_ans[ITEMS_BY_TYPE["type_2"][4].item_id]
    partial = score_enneagram(partial_ans)
    assert partial["status"] == "partial"
    assert partial["types"]["type_1"]["status"] == "prorated"
    assert partial["types"]["type_1"]["mean"] == 5.0
    assert partial["types"]["type_2"]["status"] == "insufficient_items"
    assert partial["primary_type"] is None
    assert partial["has_primary_tie"] is None
    assert partial["ranking"] == []


# ---------------------------------------------------------------------------
# 5. Request Validation, Services & Transport Parity (REST / MCP / CLI)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("model_cls", "max_items", "filter_field", "filter_val"),
    [
        (JungianTypeRequest, 32, "axis", "ie"),
        (RomanticCompetenceRequest, 30, "dimension", "attachment_security"),
        (EnneagramRequest, 45, "type_key", "type_4"),
    ],
)
def test_request_validation_and_service_guards(
    model_cls: type[JungianTypeRequest | RomanticCompetenceRequest | EnneagramRequest],
    max_items: int,
    filter_field: str,
    filter_val: str,
) -> None:
    for bad in (
        {},
        {"action": "score"},
        {"responses": {}},
        {"responses": {"1": 0}},
        {"responses": {"1": 6}},
        {"responses": {str(max_items + 1): 3}},
        {"ratings": [3] * (max_items + 1)},
        {"responses": {"1": 3}, "ratings": [3]},
        {"responses": {"1": 3}, filter_field: filter_val},
        {"action": "list_items", "responses": {"1": 3}},
    ):
        with pytest.raises(ValidationError):
            model_cls.model_validate(bad)

    for fn in (
        calculate_ipip_big_five,
        calculate_jungian_type,
        calculate_romantic_competence,
        calculate_enneagram,
    ):
        with pytest.raises(ParameterError):
            fn(action="score", answers=None)


def test_rest_mcp_cli_strict_contracts_and_omit_views(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    client = _client(monkeypatch)

    tools_manifest = client.get("/api/tools", params={"family": "psychometrics"}).json()
    assert [t["tool"] for t in tools_manifest["tools"]] == [
        "ipip_big_five",
        "jungian_type",
        "romantic_competence",
        "enneagram",
        "psychometrics_compare",
    ]

    cases = [
        (
            "jungian_type",
            "/api/psychometrics/jungian-type",
            {"ratings": [5 if i.keying == 1 else 1 for i in JUNGIAN_ITEMS]},
            32,
        ),
        (
            "romantic_competence",
            "/api/psychometrics/romantic-competence",
            {"ratings": [5 if i.keying == 1 else 1 for i in ROMANTIC_COMPETENCE_ITEMS]},
            30,
        ),
        (
            "enneagram",
            "/api/psychometrics/enneagram",
            {"responses": {str(i): (5 if i % 9 == 4 else 2) for i in range(1, 46)}},
            45,
        ),
    ]

    catalog_by_name = {s.name: s for s in all_catalog()}
    for tool_name, rest_path, score_payload, item_total in cases:
        spec = catalog_by_name[tool_name]
        assert spec.output_model is not None

        # REST list_items + full score
        rest_list = client.post(
            rest_path, params={"include": "*"}, json={"action": "list_items"}
        )
        assert rest_list.status_code == 200
        rest_list_body = rest_list.json()
        assert rest_list_body["item_count"] == item_total
        Draft202012Validator(spec.output_model.model_json_schema()).validate(
            rest_list_body
        )

        rest_default = client.post(rest_path, json=score_payload)
        assert rest_default.status_code == 200
        default_body = rest_default.json()
        assert "item_breakdown" not in default_body
        assert "provenance" not in default_body
        assert "engineering_indices" not in default_body
        expected_omitted = (
            ["item_breakdown", "audit"]
            if tool_name == "enneagram"
            else ["engineering_indices", "item_breakdown", "audit"]
        )
        assert list(default_body["run_metadata"]["omitted_views"]) == expected_omitted
        if tool_name == "enneagram":
            assert "tritype_candidates" in default_body["tritype"]

        if tool_name in {"jungian_type", "romantic_competence"}:
            rest_eng = client.post(
                rest_path, params={"include": "engineering_indices"}, json=score_payload
            )
            assert rest_eng.status_code == 200
            eng_body = rest_eng.json()
            assert "engineering_indices" in eng_body
            assert "formulas" in eng_body["engineering_indices"]
            assert "cutpoints" in eng_body["engineering_indices"]

        rest_full = client.post(rest_path, params={"include": "*"}, json=score_payload)
        assert rest_full.status_code == 200
        rest_full_body = rest_full.json()
        assert len(rest_full_body["item_breakdown"]) == item_total
        assert rest_full_body["provenance"]["scale_id"] == rest_full_body["scale_id"]
        Draft202012Validator(spec.output_model.model_json_schema()).validate(
            rest_full_body
        )
        _assert_strict_snake_case_keys(rest_full_body)

        # CLI parity
        assert cli_run([tool_name, "--action", "list_items", "--include", "*"]) == 0
        cli_list_body = json.loads(capsys.readouterr().out)
        assert cli_list_body["item_count"] == item_total

        if "ratings" in score_payload:
            cli_args = [
                tool_name,
                "--ratings",
                *[str(v) for v in score_payload["ratings"]],
                "--include",
                "*",
            ]
        else:
            cli_args = [
                tool_name,
                "--responses",
                json.dumps(score_payload["responses"]),
                "--include",
                "*",
            ]
        assert cli_run(cli_args) == 0
        cli_full_body = json.loads(capsys.readouterr().out)

        def strip_meta(payload: dict[str, object]) -> dict[str, object]:
            return {k: v for k, v in payload.items() if k != "run_metadata"}

        assert strip_meta(rest_list_body) == strip_meta(cli_list_body)
        assert strip_meta(rest_full_body) == strip_meta(cli_full_body)

    async def run_mcp_checks() -> None:
        async with Client(mcp_module.create_mcp_app()) as mcp_client:
            filtered = await mcp_client.call_tool(
                "discover_tools", {"family": "psychometrics"}
            )
            assert [item["tool"] for item in filtered.structured_content["tools"]] == [
                "ipip_big_five",
                "jungian_type",
                "romantic_competence",
                "enneagram",
                "psychometrics_compare",
            ]
            for tool_name, _rest_path, score_payload, item_total in cases:
                contract = await describe_capability(
                    mcp_client, tool_name, detail="full"
                )
                assert contract["family"] == "psychometrics"
                assert "item_breakdown" in contract["evidence_views"]
                mcp_default = await mcp_client.call_tool(
                    "run_calculation",
                    {"tool": tool_name, "arguments": score_payload},
                )
                assert not mcp_default.is_error
                assert "item_breakdown" not in mcp_default.structured_content
                assert "provenance" not in mcp_default.structured_content
                mcp_full = await call_calculation(
                    mcp_client, tool_name, {**score_payload, "include": ["*"]}
                )
                assert not mcp_full.is_error
                assert len(mcp_full.structured_content["item_breakdown"]) == item_total

    asyncio.run(run_mcp_checks())


def test_wave5_psychometrics_norms_and_unavailable_fields() -> None:
    from fatebridge.core.psychometrics.enneagram import ITEMS_BY_TYPE as ENN_ITEMS
    from fatebridge.core.psychometrics.enneagram import score_enneagram
    from fatebridge.core.psychometrics.romantic_competence import (
        ITEMS_BY_DIMENSION as RC_ITEMS,
    )
    from fatebridge.core.psychometrics.romantic_competence import (
        score_romantic_competence,
    )

    enn_ans = {
        item.item_id: (5 if t == "type_4" else 2)
        for t, items in ENN_ITEMS.items()
        for item in items
    }
    enn = score_enneagram(enn_ans)
    assert enn["norms_available"] is False
    assert enn["z_score_basis"] == "within_person_ipsative"

    # Omit attachment_security items -> dependent attachment_model & overall indices listed in unavailable_fields
    rc_ans = {
        item.item_id: 4
        for dim, items in RC_ITEMS.items()
        if dim != "attachment_security"
        for item in items
    }
    rc = score_romantic_competence(rc_ans)
    assert rc["status"] == "partial"
    assert "attachment_model.quadrant" in rc["unavailable_fields"]
    assert "engineering_indices.overall_mean" in rc["unavailable_fields"]


def test_compare_preserves_equal_differences_before_rounding() -> None:
    first = {str(i): 3 for i in range(1, 46) if i % 5 in (1, 2, 4)}
    first.update({"1": 5, "2": 2, "4": 5, "9": 1, "14": 4})
    second = first | {"1": 4, "2": 3, "4": 4}
    result = fatebridge.run(
        "psychometrics_compare",
        dict(scale="ipip_big_five", person1_answers=first, person2_answers=second),
    )
    tied = {"extraversion", "agreeableness", "emotional_stability"}
    pairing = result["structural_pairing"]
    for name in tied:
        assert result["dimensions"][name]["abs_delta"] == round(1 / 9, 4)
    assert set(pairing["largest_abs_delta_dimensions"]) == tied
    assert set(pairing["smallest_abs_delta_dimensions"]) == tied
    stability = result["dimensions"]["emotional_stability"]
    assert pairing["neuroticism_mirror_delta"] == -stability["delta"]


def test_unscorable_questionnaire_and_disjoint_dimensions_have_no_scored_dimensions() -> (
    None
):
    single = fatebridge.run("ipip_big_five", {"responses": {"1": 1}})
    pair = fatebridge.run(
        "psychometrics_compare",
        dict(
            scale="ipip_big_five",
            person1_answers={str(i): 4 for i in range(1, 51, 5)},
            person2_answers={str(i): 2 for i in range(2, 51, 5)},
        ),
    )
    assert all(d["delta"] is None for d in pair["dimensions"].values())
    for result in (single, pair):
        assert result["coverage"]["scored_dimensions"] == []
        assert len(result["coverage"]["unscored_dimensions"]) == 5
