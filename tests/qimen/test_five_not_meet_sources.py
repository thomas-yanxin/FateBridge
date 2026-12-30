from __future__ import annotations

import json

import pytest

from fatebridge.cli import run


@pytest.mark.parametrize(
    ("day", "hour", "ganzhi", "selected", "case_id"),
    [
        (1, 22, "乙亥", True, "vol2-ji-yihai-five-not-meet"),
        (2, 20, "丙戌", True, "vol2-geng-bingxu-five-not-meet"),
        (1, 1, "乙丑", True, None),
        (2, 0, "丙子", True, None),
        (1, 20, "甲戌", False, None),
        (2, 22, "丁亥", False, None),
    ],
)
def test_five_not_meet_retains_only_documented_rule_disagreements(
    day: int,
    hour: int,
    ganzhi: str,
    selected: bool,
    case_id: str | None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    args = [
        "qimen",
        "--analysis-year",
        "2026",
        "--analysis-month",
        "12",
        "--analysis-day",
        str(day),
        "--analysis-hour",
        str(hour),
        "--analysis-minute",
        "30",
        "--analysis-timezone",
        "+08:00",
        "--no-use-true-solar-time",
        "--no-auto-download-ephemeris",
        "--as-of",
        "2026-12-15T12:00:00+08:00",
        "--format",
        "json",
    ]
    assert run(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["time_ganzhi"] == ganzhi
    assert result["structure"]["five_not_meet"] is selected
    disagreements = [
        row
        for row in result["source_disagreements"]
        if row["field"] == "structure.five_not_meet"
    ]
    if case_id is None:
        assert disagreements == []
    else:
        assert disagreements == [
            {
                "case_id": case_id,
                "field": "structure.five_not_meet",
                "source_value": False,
                "computed_value": True,
                "status": "documented_rule_variant",
            }
        ]

    assert run([*args, "--include", "audit"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["rule_profiles"]["five_not_meet"]["id"] == (
        "same_polarity_hour_stem_controls_day_stem"
    )
    if case_id is not None:
        row = next(
            row for row in result["source_disagreements"] if row["case_id"] == case_id
        )
        assert row["source_title"] == "《遁甲演义》文渊阁四库全书本"
        assert row["source_section"] == "卷二〈五不遇〉"
