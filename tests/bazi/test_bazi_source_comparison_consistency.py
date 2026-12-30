"""Public literal-pillar checks using 年上起月 and 推時法 from 〈初學捷徑〉."""

import pytest

import fatebridge

TOOL = "bazi_source_comparison"


@pytest.mark.parametrize(
    ("month", "hour", "expected_hours", "mismatches"),
    [
        ("乙亥", "戊戌", ["戊戌"], []),
        ("己亥", "甲戌", ["戊戌"], ["month_pillar", "hour_pillar"]),
        ("己亥", "戊戌", ["戊戌"], ["month_pillar"]),
        ("乙亥", "甲戌", ["戊戌"], ["hour_pillar"]),
        ("乙亥", "庚子", ["戊子", "庚子"], []),
        ("乙亥", "壬子", ["戊子", "庚子"], ["hour_pillar"]),
    ],
    ids=["matches", "both", "month", "hour", "late-zi-compatible", "zi-mismatch"],
)
def test_literal_pillar_link_checks(
    month: str, hour: str, expected_hours: list[str], mismatches: list[str]
) -> None:
    result = fatebridge.run(
        TOOL,
        year_pillar="甲申",
        month_pillar=month,
        day_pillar="丙寅",
        hour_pillar=hour,
        format="json",
    )
    context = result["analysis_context"]
    assert context["pillars"] == ["甲申", month, "丙寅", hour]
    assert context["valid_sexagenary_characters"] is True
    assert context["birth_datetime_reconstructed"] is False
    assert context["month_pillar_consistency"] == {
        "rule": "五虎遁",
        "expected_pillars": ["乙亥"],
        "matches": "month_pillar" not in mismatches,
    }
    assert context["hour_pillar_consistency"] == {
        "rule": "五鼠遁",
        "expected_pillars": expected_hours,
        "matches": "hour_pillar" not in mismatches,
    }
    assert result["status"] == "partial"
    assert result["source_comparison"]["status"] == "no_registered_literal_case"
    conflicts = result["conflicts"]
    assert [conflict["scope"] for conflict in conflicts] == mismatches
    for conflict in conflicts:
        scope = conflict["scope"]
        assert conflict["kind"] == "literal_pillar_vs_modern_rule"
        assert (
            conflict["computed_value"]
            == context[f"{scope}_consistency"]["expected_pillars"]
        )
        assert conflict["reference_values"] == [
            month if scope == "month_pillar" else hour
        ]


def test_indexed_hour_discrepancy_preserves_the_literal_case() -> None:
    result = fatebridge.run(
        TOOL,
        year_pillar="己卯",
        month_pillar="丙寅",
        day_pillar="戊辰",
        hour_pillar="癸卯",
        format="json",
    )
    comparison = result["source_comparison"]
    record = next(
        row for row in comparison["records"] if row["case_id"] == "DTCW1947-CD-FORM-01"
    )
    assert record["pillars"] == ["己卯", "丙寅", "戊辰", "癸卯"]
    assert record["retained_anchor"] == "如丙寅戊辰月日己卯癸卯年时者"
    assert record["retained_strength_annotation"] is None
    assert comparison["calculation_overridden"] is False
    assert result["four_pillars"]["hour"] == {"stem": "癸", "branch": "卯"}
    assert result["analysis_context"]["hour_pillar_consistency"] == {
        "rule": "五鼠遁",
        "expected_pillars": ["乙卯"],
        "matches": False,
    }


def test_qualified_editorial_strength_dispute_stays_intact() -> None:
    result = fatebridge.run(
        TOOL,
        year_pillar="癸酉",
        month_pillar="甲子",
        day_pillar="丙寅",
        hour_pillar="乙未",
        format="json",
    )
    comparison = result["source_comparison"]
    assert comparison["status"] == "known_annotation_mismatch"
    assert comparison["retained_expected_strengths"] == ["strong"]
    assert "弱中之旺" in comparison["records"][0]["retained_anchor"]
    assert comparison["computed_strength"] == "weak"
    assert [conflict["conflict_id"] for conflict in result["conflicts"]] == [
        "bazi_strength_vs_classical"
    ]
