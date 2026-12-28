"""Comprehensive tests for Western & Life Path Numerology."""

from __future__ import annotations

import re
from typing import Any

import pytest
from pydantic import ValidationError

from fatebridge import run
from fatebridge.application import execution
from fatebridge.core.contracts.life_numerology import NumerologyOutput
from fatebridge.core.life_numerology import (
    CHALDEAN_LETTER_VALUES,
    PYTHAGOREAN_LETTER_VALUES,
    calculate_numerology_profile,
    normalize_numerology_name,
    reduce_number,
)
from fatebridge.core.requests.life_numerology import NumerologyRequest
from fatebridge.services.catalog.life_numerology import SPECS
from fatebridge.services.life_numerology import calculate_numerology
from fatebridge.utils.errors import ParameterError

SNAKE_CASE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _assert_strict_snake_case_and_no_cjk_keys(node: Any, path: str = "$") -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            key_str = str(key)
            next_path = f"{path}.{key_str}"
            assert not CJK_RE.search(key_str), f"CJK key at {next_path}"
            assert SNAKE_CASE_RE.match(key_str), f"Non-snake_case key at {next_path}"
            _assert_strict_snake_case_and_no_cjk_keys(value, next_path)
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _assert_strict_snake_case_and_no_cjk_keys(item, f"{path}[{idx}]")


def test_number_reduction_master_and_karmic_debt() -> None:
    r11 = reduce_number(29)
    assert r11.raw_sum == 29
    assert r11.reduction_chain == (29, 11, 2)
    assert r11.value == 11
    assert r11.single_digit == 2
    assert r11.is_master_number is True
    assert r11.karmic_debt is None

    r22 = reduce_number(1993)
    assert r22.reduction_chain == (1993, 22, 4)
    assert r22.value == 22
    assert r22.single_digit == 4
    assert r22.is_master_number is True
    assert r22.karmic_debt is None

    r33 = reduce_number(33)
    assert r33.reduction_chain == (33, 6)
    assert r33.value == 33
    assert r33.single_digit == 6
    assert r33.is_master_number is True

    for karmic, expected_single in ((13, 4), (14, 5), (16, 7), (19, 1)):
        red = reduce_number(karmic)
        assert red.karmic_debt == karmic
        assert red.value == expected_single
        assert red.is_master_number is False

    # Karmic debt detected in intermediate step of chain (1990 -> 19 -> 10 -> 1)
    r_1990 = reduce_number(1990)
    assert r_1990.reduction_chain == (1990, 19, 10, 1)
    assert r_1990.karmic_debt == 19
    assert r_1990.value == 1

    # No master preservation option
    r_no_master = reduce_number(29, preserve_master=False)
    assert r_no_master.value == 2
    assert r_no_master.is_master_number is False


def test_life_path_methods_agree_and_disagree_and_talent_digits() -> None:
    # 1990-05-15: component-first = 5 + 6 + 1 = 12 -> 3; straight = 30 -> 3
    res_agree = calculate_numerology_profile(
        birth_year=1990, birth_month=5, birth_day=15
    )
    assert res_agree["life_path"]["value"] == 3
    assert res_agree["life_path_straight_sum"]["raw_sum"] == 30
    assert res_agree["life_path_straight_sum"]["value"] == 3
    assert res_agree["life_path_methods_agree"] is True
    assert res_agree["talent_digits"] == [3, 0]
    assert res_agree["birthday_number"]["raw_sum"] == 15
    assert res_agree["birthday_number"]["value"] == 6
    assert res_agree["attitude_number"]["raw_sum"] == 20
    assert res_agree["attitude_number"]["value"] == 2
    assert res_agree["generation_number"]["karmic_debt"] == 19
    assert res_agree["generation_number"]["value"] == 1

    # 1984-05-06: component-first = 5 + 6 + 22 = 33; straight = 33 -> agree on Master 33
    res_33 = calculate_numerology_profile(birth_year=1984, birth_month=5, birth_day=6)
    assert res_33["life_path"]["value"] == 33
    assert res_33["life_path"]["is_master_number"] is True
    assert res_33["life_path_straight_sum"]["value"] == 33
    assert res_33["life_path_methods_agree"] is True
    assert res_33["talent_digits"] == [3, 3]

    # 1983-11-08: component-first = 11 + 8 + 3 = 22 (Master 22); straight = 31 -> 4
    res_disagree = calculate_numerology_profile(
        birth_year=1983, birth_month=11, birth_day=8
    )
    assert res_disagree["life_path"]["value"] == 22
    assert res_disagree["life_path_straight_sum"]["value"] == 4
    assert res_disagree["life_path_methods_agree"] is False

    # Single-digit straight sum edge case (2000-01-01 = 4)
    res_single = calculate_numerology_profile(
        birth_year=2000, birth_month=1, birth_day=1
    )
    assert res_single["life_path_straight_sum"]["raw_sum"] == 4
    assert res_single["talent_digits"] == []
    assert res_single["natal_grid"]["full_digit_counts"]["digit_4"] == 1


def test_natal_grid_counts_and_all_primary_and_minor_lines() -> None:
    # 1990-05-15 -> digits: 1,9,9,5,1,5 + talent [3,0] + straight 3 -> 1(2), 3(2), 5(2), 9(2)
    # Present: [1, 3, 5, 9] -> forms 1_5_9!
    res = calculate_numerology_profile(birth_year=1990, birth_month=5, birth_day=15)
    grid = res["natal_grid"]
    assert set(grid["innate_digit_counts"].keys()) == {
        f"digit_{d}" for d in range(1, 10)
    }
    assert set(grid["full_digit_counts"].keys()) == {f"digit_{d}" for d in range(1, 10)}
    assert grid["innate_digit_counts"]["digit_1"] == 2
    assert grid["innate_digit_counts"]["digit_3"] == 0
    assert grid["full_digit_counts"]["digit_3"] == 2
    assert grid["present_numbers"] == [1, 3, 5, 9]
    assert grid["missing_numbers"] == [2, 4, 6, 7, 8]
    assert grid["primary_lines"] == ["1_5_9"]
    assert grid["minor_diagonals"] == []

    # 1975-03-11 -> 1,9,7,5,3,1,1 + sum=27 -> 2,7 & 9 -> [1, 2, 3, 5, 7, 9] -> 1_2_3, 1_5_9, and 3_5_7!
    res_diag = calculate_numerology_profile(
        birth_year=1975, birth_month=3, birth_day=11
    )
    assert res_diag["natal_grid"]["primary_lines"] == ["1_2_3", "1_5_9", "3_5_7"]

    # Date covering 1,2,3,4,5,6,7,8,9: e.g. 1978-06-24 -> 1,9,7,8,6,2,4 + sum=37 -> 3,7 & 1
    # Contains 1,2,3,4,6,7,8,9 (missing 5): forms 1_2_3, 7_8_9, 1_4_7, 3_6_9 + all 4 minor diagonals!
    res_lines = calculate_numerology_profile(
        birth_year=1978, birth_month=6, birth_day=24
    )
    grid2 = res_lines["natal_grid"]
    assert grid2["present_numbers"] == [1, 2, 3, 4, 6, 7, 8, 9]
    assert grid2["missing_numbers"] == [5]
    assert grid2["primary_lines"] == ["1_2_3", "7_8_9", "1_4_7", "3_6_9"]
    assert grid2["minor_diagonals"] == ["2_4", "2_6", "4_8", "6_8"]

    # Date with 4,5,6 and 2,5,8: 1945-06-28 -> 1,9,4,5,6,2,8 + sum=35 -> 3,5 & 8 -> all 1..6,8,9 (missing 7)
    res_mid = calculate_numerology_profile(birth_year=1945, birth_month=6, birth_day=28)
    grid3 = res_mid["natal_grid"]
    assert "4_5_6" in grid3["primary_lines"]
    assert "2_5_8" in grid3["primary_lines"]


def test_life_code_triangle_exact_calculation() -> None:
    # 1990-05-15 -> DD=15, MM=05, CC=19, YY=90
    res = calculate_numerology_profile(birth_year=1990, birth_month=5, birth_day=15)
    tri = res["life_code_triangle"]
    assert tri["row_1"] == [1, 5, 0, 5, 1, 9, 9, 0]
    assert tri["row_2"] == [6, 5, 1, 9]
    assert tri["row_3"] == [2, 1]
    assert tri["main_code"] == 3
    assert tri["zero_pair_rule_applied"] is False
    assert tri["codes"] == {
        "i_code": 6,
        "j_code": 5,
        "k_code": 1,
        "l_code": 9,
        "m_code": 2,
        "n_code": 1,
        "o_code": 3,
    }
    assert tri["outer_codes"] == {
        "p_code": 5,
        "q_code": 4,
        "r_code": 9,
        "s_code": 6,
        "t_code": 3,
        "u_code": 1,
        "v_code": 2,
        "w_code": 7,
        "x_code": 8,
    }
    assert tri["combined_codes"] == {
        "inner": ["652", "191", "213"],
        "left": ["628", "527", "876"],
        "right": ["112", "911", "213"],
        "top_outer": ["235", "134", "549"],
        "all_12": [
            "652",
            "191",
            "213",
            "628",
            "527",
            "876",
            "112",
            "911",
            "213",
            "235",
            "134",
            "549",
        ],
    }
    assert tri["subconscious_code"] == 9

    # 2000-05-15 -> year_last_two="00" triggers 0 + 0 = 5 rule -> L=5
    res_2000 = calculate_numerology_profile(
        birth_year=2000, birth_month=5, birth_day=15
    )
    tri_2000 = res_2000["life_code_triangle"]
    assert tri_2000["zero_pair_rule_applied"] is True
    assert tri_2000["row_2"] == [6, 5, 2, 5]
    assert tri_2000["codes"]["l_code"] == 5
    assert len(tri_2000["combined_codes"]["all_12"]) == 12
    assert all(
        all(ch in "123456789" for ch in code)
        for code in tri_2000["combined_codes"]["all_12"]
    )


def test_lifespan_cycles_exact_boundaries() -> None:
    # 1990-05-15 -> LP=3 -> p1_end = 36 - 3 = 33
    res = calculate_numerology_profile(birth_year=1990, birth_month=5, birth_day=15)
    cycles = res["lifespan_cycles"]
    pinnacles = cycles["pinnacles"]
    challenges = cycles["challenges"]
    periods = cycles["life_period_cycles"]

    assert [(p["start_age"], p["end_age"]) for p in pinnacles] == [
        (0, 33),
        (34, 42),
        (43, 51),
        (52, None),
    ]
    # M=5, D=6, Y=1 -> P1=11, P2=7, P3=18->9, P4=6
    assert [p["number"]["value"] for p in pinnacles] == [11, 7, 9, 6]

    assert [(c["start_age"], c["end_age"]) for c in challenges] == [
        (0, 33),
        (34, 42),
        (43, 51),
        (52, None),
    ]
    # C1=|5-6|=1, C2=|6-1|=5, C3=|1-5|=4, C4=|5-1|=4
    assert [c["number"] for c in challenges] == [1, 5, 4, 4]

    assert [(p["start_age"], p["end_age"]) for p in periods] == [
        (0, 33),
        (34, 60),
        (61, None),
    ]
    assert [p["number"]["value"] for p in periods] == [5, 6, 1]


def test_name_profile_pythagorean_vs_chaldean_and_y_vowel_rules() -> None:
    # Accent folding
    assert normalize_numerology_name("José María García") == [
        "JOSE",
        "MARIA",
        "GARCIA",
    ]

    with pytest.raises(ParameterError):
        normalize_numerology_name("张三")
    with pytest.raises(ParameterError):
        normalize_numerology_name("   12345!  ")

    # Pythagorean on "John Doe"
    # J(1) O(6) H(8) N(5)  D(4) O(6) E(5)
    # All = 1+6+8+5+4+6+5 = 35 -> 8
    # Vowels: O(6), O(6), E(5) = 17 -> 8
    # Consonants: J(1), H(8), N(5), D(4) = 18 -> 9
    # Balance: J(1) + D(4) = 5
    # Cornerstone: J(1), Capstone: N(5), First vowel: O(6)
    py_res = calculate_numerology_profile(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        full_name="John Doe",
        system="pythagorean",
    )
    np_py = py_res["name_profile"]
    assert np_py["normalized_name"] == "JOHN DOE"
    assert np_py["expression_number"]["raw_sum"] == 35
    assert np_py["expression_number"]["value"] == 8
    assert np_py["soul_urge_number"]["raw_sum"] == 17
    assert np_py["soul_urge_number"]["value"] == 8
    assert np_py["personality_number"]["raw_sum"] == 18
    assert np_py["personality_number"]["value"] == 9
    # Maturity: LP(3) + Exp(8) = 11 (Master 11)
    assert np_py["maturity_number"]["raw_sum"] == 11
    assert np_py["maturity_number"]["value"] == 11
    assert np_py["balance_number"]["value"] == 5
    assert np_py["cornerstone"] == {"letter": "J", "value": 1}
    assert np_py["capstone"] == {"letter": "N", "value": 5}
    assert np_py["first_vowel"] == {"letter": "O", "value": 6}
    # Counts in JOHN DOE: 1(J), 4(D), 5(N,E -> 2), 6(O,O -> 2), 8(H)
    assert np_py["hidden_passion_numbers"] == [5, 6]
    assert np_py["karmic_lesson_numbers"] == [2, 3, 7, 9]
    assert np_py["subconscious_self_number"] == 5

    # Chaldean on "John Doe"
    # J(1) O(7) H(5) N(5)  D(4) O(7) E(5) -> sum = 34 -> 7
    ch_res = calculate_numerology_profile(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        full_name="John Doe",
        system="chaldean",
    )
    np_ch = ch_res["name_profile"]
    assert len(PYTHAGOREAN_LETTER_VALUES) == 26
    assert len(CHALDEAN_LETTER_VALUES) == 26
    assert 9 not in CHALDEAN_LETTER_VALUES.values()
    assert np_ch["expression_number"]["raw_sum"] == 34
    assert np_ch["expression_number"]["value"] == 7
    assert np_ch["soul_urge_number"]["raw_sum"] == 19
    assert np_ch["soul_urge_number"]["karmic_debt"] is None
    assert np_ch["personality_number"]["raw_sum"] == 15
    assert 9 not in np_ch["karmic_lesson_numbers"]
    assert "digit_9" not in np_ch["digit_counts"]

    # Deterministic Y vowel classification
    y_cases = [
        ("Mary", [False, True, False, True]),
        ("Lynn", [False, True, False, False]),
        ("Yolanda", [False, True, False, True, False, False, True]),
        ("Ray", [False, True, False]),
        ("Yvonne", [True, False, True, False, False, True]),
    ]
    for name, expected_vowels in y_cases:
        out = calculate_numerology_profile(
            birth_year=1990, birth_month=1, birth_day=1, full_name=name
        )
        breakdown = out["name_profile"]["letter_breakdown"]
        assert [entry["is_vowel"] for entry in breakdown] == expected_vowels, name


@pytest.mark.parametrize(
    ("composed", "decomposed", "normalized", "system", "expected"),
    [
        ("Ǿrn", "Ø\u0301rn", "ORN", "pythagorean", (20, 2)),
        ("Ǿrn", "Ø\u0301rn", "ORN", "chaldean", (14, 5)),
        ("Ǣgir", "Æ\u0304gir", "AEGIR", "pythagorean", (31, 4)),
        ("Ǣgir", "Æ\u0304gir", "AEGIR", "chaldean", (12, 3)),
    ],
)
def test_numerology_scores_canonical_spellings_equally(
    composed: str,
    decomposed: str,
    normalized: str,
    system: str,
    expected: tuple[int, int],
) -> None:
    for name in (composed, decomposed, normalized):
        result = run(
            "numerology",
            {
                "birth_year": 1990,
                "birth_month": 8,
                "birth_day": 12,
                "full_name": name,
                "system": system,
            },
            as_of="2026-12-15T00:00:00Z",
        )
        profile = result["name_profile"]
        expression = profile["expression_number"]
        assert profile["normalized_name"] == normalized
        assert (expression["raw_sum"], expression["value"]) == expected


def test_timing_and_letter_transits_and_essence() -> None:
    # Born 1990-05-15; analysis 2026-05-14 -> age 35 (before birthday!)
    res_before = calculate_numerology_profile(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        full_name="John Fitzgerald Kennedy",
        analysis_year=2026,
        analysis_month=5,
        analysis_day=14,
    )
    t_before = res_before["timing"]
    assert t_before["age"] == 35
    assert t_before["active_pinnacle_index"] == 2  # LP=3: P1 0..33, P2 34..42
    assert t_before["active_challenge_index"] == 2
    assert t_before["active_period_cycle_index"] == 2  # C1 0..33, C2 34..60
    assert t_before["universal_year"]["value"] == 1  # 2026 -> 10 -> 1
    assert t_before["universal_month"]["value"] == 6  # 1 + 5
    assert t_before["universal_day"]["value"] == 11  # 6 + 5 = 11 (Master 11)
    assert t_before["personal_year"]["value"] == 3  # 5 + 6 + 1 = 12 -> 3
    assert t_before["personal_month"]["value"] == 8  # 3 + 5
    assert (
        t_before["personal_day"]["value"] == 13
        or t_before["personal_day"]["karmic_debt"] == 13
    )
    assert t_before["personal_day"]["value"] == 4  # 8 + 5 = 13 -> 4

    # Verify transit letters (JOHN total=20, age=35 -> offset=15 -> N(5) covering 35..39)
    transits = {item["track"]: item for item in t_before["transit_letters"]}
    assert set(transits.keys()) == {"physical", "mental", "spiritual"}
    assert transits["physical"]["letter"] == "N"
    assert transits["physical"]["start_age"] == 35
    assert transits["physical"]["end_age"] == 39
    assert transits["physical"]["cycle_number"] == 2
    expected_essence_sum = sum(item["value"] for item in transits.values())
    assert t_before["essence_number"]["raw_sum"] == expected_essence_sum

    # On birthday 2026-05-15 -> age 36, and analysis_datetime matches
    res_on = calculate_numerology_profile(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        analysis_datetime="2026-05-15T12:00:00+08:00",
    )
    assert res_on["timing"]["age"] == 36
    assert res_on["timing"]["analysis_date"] == "2026-05-15"

    # Analysis before birth raises ParameterError
    with pytest.raises(ParameterError):
        calculate_numerology_profile(
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            analysis_year=1989,
            analysis_month=12,
            analysis_day=31,
        )


def test_compatibility_and_grid_complementarity() -> None:
    res = calculate_numerology_profile(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        full_name="John Doe",
        person2_birth_year=1992,
        person2_birth_month=3,
        person2_birth_day=2,
        person2_full_name="Jane Smith",
    )
    compat = res["compatibility"]
    p1_present = set(res["natal_grid"]["present_numbers"])
    p1_missing = set(res["natal_grid"]["missing_numbers"])
    p2_present = set(compat["person2_core"]["natal_grid"]["present_numbers"])
    p2_missing = set(compat["person2_core"]["natal_grid"]["missing_numbers"])

    assert compat["shared_present_numbers"] == sorted(p1_present & p2_present)
    assert compat["shared_missing_numbers"] == sorted(p1_missing & p2_missing)
    assert compat["person1_fills_for_person2"] == sorted(p1_present & p2_missing)
    assert compat["person2_fills_for_person1"] == sorted(p2_present & p1_missing)
    assert compat["combined_grid_missing_numbers"] == sorted(
        set(range(1, 10)) - (p1_present | p2_present)
    )
    assert compat["person2_name_profile"]["normalized_name"] == "JANE SMITH"
    # p1 LP = 3, p2 (1992-03-02): 3 + 2 + 3 = 8 -> sum = 11 (Master 11), diff = 5
    assert compat["person2_core"]["life_path"]["value"] == 8
    assert compat["life_path_sum_reduction"]["value"] == 11
    assert compat["life_path_difference"] == 5


def test_request_validation_and_strict_output_contract_and_omit_views(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    spec = SPECS[0]
    assert spec.name == "numerology"
    assert spec.tradition == "numerology"
    assert spec.rest_path == "/api/numerology/profile"

    # Invalid calendar dates and mismatched groups rejected
    with pytest.raises(ValidationError):
        NumerologyRequest(birth_year=2025, birth_month=2, birth_day=29)
    with pytest.raises(ValidationError):
        NumerologyRequest(
            birth_year=1990, birth_month=5, birth_day=15, analysis_year=2026
        )
    with pytest.raises(ValidationError):
        NumerologyRequest(
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            analysis_year=2026,
            analysis_month=10,
            analysis_day=12,
            analysis_datetime="2026-10-13T00:00:00",
        )
    with pytest.raises(ValidationError):
        NumerologyRequest(
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            person2_full_name="Jane Smith",
        )

    args = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "full_name": "John Fitzgerald Kennedy",
        "analysis_year": 2026,
        "analysis_month": 10,
        "analysis_day": 12,
        "person2_birth_year": 1992,
        "person2_birth_month": 3,
        "person2_birth_day": 2,
        "person2_full_name": "Jane Smith",
    }

    # Default run_tool omits letter_breakdown, lifespan_cycles, and provenance (audit)
    default_outcome = execution.run_tool(spec, args)
    assert not default_outcome.failed
    default_payload = default_outcome.payload
    assert "lifespan_cycles" not in default_payload
    assert "letter_breakdown" not in default_payload["name_profile"]
    assert (
        "letter_breakdown"
        not in default_payload["compatibility"]["person2_name_profile"]
    )
    assert "lifespan_cycles" not in default_payload["compatibility"]["person2_core"]
    assert "provenance" not in default_payload
    assert set(default_payload["run_metadata"]["omitted_views"]) == {
        "audit",
        "letter_breakdown",
        "lifespan_cycles",
    }
    _assert_strict_snake_case_and_no_cjk_keys(default_payload)

    # include=["*"] returns full payload including provenance, lifespan_cycles, letter_breakdown
    full_outcome = execution.run_tool(spec, args, include=["*"])
    assert not full_outcome.failed
    full_payload = full_outcome.payload
    assert "lifespan_cycles" in full_payload
    assert "letter_breakdown" in full_payload["name_profile"]
    assert "provenance" in full_payload
    NumerologyOutput.model_validate(full_payload, context={"full_result": True})
    _assert_strict_snake_case_and_no_cjk_keys(full_payload)

    # include=["audit"] returns provenance while keeping omit_views omitted
    audit_outcome = execution.run_tool(spec, args, include=["audit"])
    assert not audit_outcome.failed
    assert "provenance" in audit_outcome.payload
    assert "lifespan_cycles" not in audit_outcome.payload

    # fields projection works cleanly
    proj_outcome = execution.run_tool(
        spec, args, fields=["life_path", "natal_grid.primary_lines"]
    )
    assert not proj_outcome.failed
    assert set(proj_outcome.payload.keys()) == {"life_path", "natal_grid"}

    # Direct service call with non-ASCII full_name raises ParameterError; SDK run returns 422 envelope
    import fatebridge
    from fatebridge.utils.errors import ParameterError

    with pytest.raises(ParameterError) as exc_info:
        calculate_numerology(
            birth_year=1990, birth_month=5, birth_day=15, full_name="张三"
        )
    assert exc_info.value.status_code == 422
    err_result = fatebridge.run(
        "numerology",
        {"birth_year": 1990, "birth_month": 5, "birth_day": 15, "full_name": "张三"},
    )
    assert err_result["error_code"] == "validation_error"
    assert err_result["status_code"] == 422


def _walk_schema_properties(
    schema: dict[str, Any],
    defs: dict[str, Any],
    path: str = "",
    seen: frozenset[str] = frozenset(),
) -> list[str]:
    hits: list[str] = []
    if "$ref" in schema:
        ref = schema["$ref"].split("/")[-1]
        if ref in seen:
            return hits
        return _walk_schema_properties(defs.get(ref, {}), defs, path, seen | {ref})
    for key, prop in schema.get("properties", {}).items():
        next_path = f"{path}.{key}" if path else key
        if not SNAKE_CASE_RE.match(key):
            hits.append(next_path)
        if isinstance(prop, dict):
            hits.extend(_walk_schema_properties(prop, defs, next_path, seen))
    for sub_key in ("items", "additionalProperties"):
        sub = schema.get(sub_key)
        if isinstance(sub, dict):
            hits.extend(_walk_schema_properties(sub, defs, path, seen))
    for comb in ("anyOf", "oneOf", "allOf"):
        for opt in schema.get(comb, ()):
            if isinstance(opt, dict):
                hits.extend(_walk_schema_properties(opt, defs, path, seen))
    return hits


def test_schemas_birth_only_and_individual_omit_views(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    spec = SPECS[0]

    req_schema = NumerologyRequest.model_json_schema()
    assert _walk_schema_properties(req_schema, req_schema.get("$defs", {})) == []

    out_schema = NumerologyOutput.model_json_schema()
    assert _walk_schema_properties(out_schema, out_schema.get("$defs", {})) == []

    # Birth-date-only call passes strict validation and omits only lifespan_cycles + audit
    birth_only = execution.run_tool(
        spec, {"birth_year": 1990, "birth_month": 5, "birth_day": 15}
    )
    assert not birth_only.failed
    assert "name_profile" not in birth_only.payload
    assert "timing" not in birth_only.payload
    assert "compatibility" not in birth_only.payload
    assert set(birth_only.payload["run_metadata"]["omitted_views"]) == {
        "audit",
        "lifespan_cycles",
    }

    # Chaldean + individual omit_view expansion
    chaldean_out = execution.run_tool(
        spec,
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "full_name": "Mary",
            "system": "chaldean",
        },
        include=["letter_breakdown"],
    )
    assert not chaldean_out.failed
    assert "letter_breakdown" in chaldean_out.payload["name_profile"]
    assert "lifespan_cycles" not in chaldean_out.payload
    _assert_strict_snake_case_and_no_cjk_keys(chaldean_out.payload)


def test_expert_numerology_fixes_transits_rollover_grid_and_word_numbers() -> None:
    # 1. Two-word name uses surname fallback for mental transit track (Decoz/Goodwin)
    two_word = calculate_numerology_profile(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        full_name="John Doe",
        analysis_year=2026,
        analysis_month=5,
        analysis_day=14,
    )
    timing = two_word["timing"]
    assert timing["mental_track_source"] == "surname_fallback"
    tracks = {row["track"]: row for row in timing["transit_letters"]}
    assert set(tracks.keys()) == {"physical", "mental", "spiritual"}
    assert tracks["mental"]["source_text"] == "DOE"
    assert tracks["spiritual"]["source_text"] == "DOE"

    # 2. Pre-birthday analysis shows Jan 1 vs birthday-rollover personal year divergence
    assert timing["personal_year"]["value"] == 3
    assert timing["personal_year_birthday_rollover"]["value"] == 2
    assert timing["personal_year_methods_agree"] is False

    # 3. Single-word name uses single_name_fallback across all 3 tracks
    one_word = calculate_numerology_profile(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        full_name="Cher",
        analysis_year=2026,
        analysis_month=5,
        analysis_day=16,
    )
    assert one_word["timing"]["mental_track_source"] == "single_name_fallback"
    assert one_word["timing"]["personal_year_methods_agree"] is True
    assert len(one_word["timing"]["transit_letters"]) == 3

    # 4. word_numbers per word on multi-word name
    assert len(two_word["name_profile"]["word_numbers"]) == 2
    assert two_word["name_profile"]["word_numbers"][0]["word"] == "JOHN"
    assert two_word["name_profile"]["word_numbers"][1]["word"] == "DOE"

    # 5. Grid innate vs full lines, empty lines, and multi-step intermediate_chain_digits
    # 1998-01-01 -> innate digits: 1,9,9,8,1,1 -> present [1,8,9], missing [2,3,4,5,6,7]
    # straight sum = 29 -> 11 -> 2 -> talent_digits=[2,9], intermediate_chain_digits=[1,1]
    res_1998 = calculate_numerology_profile(birth_year=1998, birth_month=1, birth_day=1)
    assert res_1998["talent_digits"] == [2, 9]
    assert res_1998["intermediate_chain_digits"] == [1, 1]
    grid = res_1998["natal_grid"]
    assert grid["innate_present_numbers"] == [1, 8, 9]
    assert grid["innate_primary_lines"] == []
    assert "4_5_6" in grid["innate_empty_lines"]
    assert "3_5_7" in grid["innate_empty_lines"]
    assert "4_5_6" in grid["full_empty_lines"]
    assert "1_2_3" not in grid["full_empty_lines"]  # 2 is filled by straight sum!

    # 6. Timing preserves master numbers in month/day/sum: 1990-11-11 on 2027-11-11 (UY=11, a_m=11 -> UM=22)
    res_master_t = calculate_numerology_profile(
        birth_year=1990,
        birth_month=11,
        birth_day=11,
        analysis_year=2027,
        analysis_month=11,
        analysis_day=11,
    )
    assert res_master_t["timing"]["universal_year"]["value"] == 11
    assert res_master_t["timing"]["universal_month"]["value"] == 22
