from __future__ import annotations

import pytest

import fatebridge

LICHUN_BIRTH = {
    "analysis_year": 2025,
    "analysis_month": 1,
    "analysis_day": 29,
    "analysis_hour": 0,
    "analysis_minute": 8,
    "analysis_second": 13,
    "analysis_timezone": "Asia/Shanghai",
    "use_true_solar_time": False,
    "gender": "female",
    "birth_date": "1995-02-04",
    "year_boundary_policy": "lichun",
}


@pytest.mark.parametrize("tool", ["liuren", "jinkou"])
def test_lichun_birth_without_hour_keeps_both_years(tool: str) -> None:
    result = fatebridge.run(tool, LICHUN_BIRTH, include=["*"], format="json")
    derivation = result["birth_year_derivation"]
    assert derivation["status"] == "boundary_ambiguous"
    assert derivation["birth_year_ganzhi"] is None
    assert derivation["natal_branch"] is None
    assert derivation["year_fate_age"] is None
    assert [
        (row["boundary"], row["birth_year_ganzhi"], row["year_fate_age"])
        for row in derivation["birth_year_candidates"]
    ] == [("lichun", "甲戌", 31), ("lichun", "乙亥", 30)]
    assert derivation["alternate_boundary"]["boundary"] == "lunar_new_year"
    if tool == "liuren":
        assert result["god_yin"]["year_fate_uppers"]["natal"] is None
    else:
        assert result["relations"]["si_jue"]["natal"]["right_branch"] is None
        assert result["natal_course"]["status"] == "missing_inputs"
        assert result["year_fate"]["status"] == "missing_inputs"


@pytest.mark.parametrize(
    "facts, ganzhi, age",
    [
        ({"birth_year_ganzhi": "甲戌"}, "甲戌", 31),
        ({"birth_year_ganzhi": "乙亥"}, "乙亥", 30),
        ({"birth_year_ganzhi": "乙亥", "year_fate_age": 30}, "乙亥", 30),
        ({"natal_branch": "hai"}, "乙亥", 30),
        ({"year_fate_age": 30}, "乙亥", 30),
    ],
)
def test_lichun_birth_confirmed_facts_select_one_year(
    facts: dict[str, object], ganzhi: str, age: int
) -> None:
    result = fatebridge.run("jinkou", {**LICHUN_BIRTH, **facts}, format="json")
    assert "error" not in result
    assert result["birth_year_derivation"]["birth_year_ganzhi"] == ganzhi
    assert result["natal_course"]["natal_branch"] == ganzhi[1]
    assert result["year_fate"]["age_ordinal"] == age
    assert result["year_fate"]["status"] == "calculated"


def test_lichun_birth_rejects_mixed_candidates() -> None:
    result = fatebridge.run(
        "jinkou",
        {**LICHUN_BIRTH, "birth_year_ganzhi": "乙亥", "year_fate_age": 31},
        format="json",
    )
    assert result["issues"][0]["path"] == "year_fate_age"
    assert result["issues"][0]["code"] == "conflict_with_birth_date"


def test_lunar_new_year_keeps_lichun_ambiguity_in_alternate_only() -> None:
    result = fatebridge.run(
        "jinkou",
        {**LICHUN_BIRTH, "year_boundary_policy": "lunar_new_year"},
        format="json",
    )
    derivation = result["birth_year_derivation"]
    assert derivation["birth_year_ganzhi"] == "乙亥"
    assert derivation["year_fate_age"] == 31
    assert result["year_fate"]["status"] == "calculated"
    assert derivation["alternate_boundary"]["status"] == "boundary_ambiguous"


def test_lichun_birth_same_day_before_term_excludes_future_birth() -> None:
    result = fatebridge.run(
        "jinkou",
        {
            **LICHUN_BIRTH,
            "birth_date": "2023-02-04",
            "analysis_year": 2023,
            "analysis_month": 2,
            "analysis_day": 4,
        },
        format="json",
    )
    assert result["birth_year_derivation"]["birth_year_ganzhi"] == "壬寅"
    assert result["birth_year_derivation"]["year_fate_age"] == 1


@pytest.mark.parametrize("tool", ["liuren", "jinkou"])
def test_skipped_birth_date_names_the_correct_input(tool: str) -> None:
    result = fatebridge.run(
        tool,
        LICHUN_BIRTH
        | {"birth_date": "2011-12-30", "analysis_timezone": "Pacific/Apia"},
        format="json",
    )
    assert result["issues"][0]["path"] == "birth_date"
    assert result["issues"][0]["code"] == "nonexistent_local_time"
