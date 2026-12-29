"""Regression tests for Vedic astrology, Human Design, numerology, and psychometrics."""

from __future__ import annotations

import os
import subprocess
import sys

import fatebridge as fb
from fatebridge.cli_arguments import _parse_json_argument
from fatebridge.cli_inputs import CliInputError, load_json_input

_BASE_BIRTH = {
    "birth_date": "1990-05-15",
    "birth_time": "10:30",
    "birth_timezone": "Asia/Shanghai",
    "birth_longitude": 116.4,
    "birth_latitude": 39.9,
}

_ANALYSIS = {
    "analysis_year": 2026,
    "analysis_month": 12,
    "analysis_day": 28,
    "analysis_hour": 12,
    "analysis_minute": 0,
    "analysis_timezone": "UTC",
}


def test_vedic_dst_spring_forward_window_stays_inside_window() -> None:
    kwargs = {
        "birth_date": "2007-03-11",
        "birth_time_window": ["02:25", "03:10"],
        "birth_timezone": "America/New_York",
        "birth_latitude": 40.7128,
        "birth_longitude": -74.006,
    }
    vc = fb.run("vedic_chart", kwargs, include=["*"])
    assert vc["evaluated_instants"]
    for inst in vc["evaluated_instants"]:
        # Only valid preimages inside 03:00..03:10-04:00 (not 03:25 or 03:55).
        assert "T03:0" in inst or "T03:10:00" in inst, vc["evaluated_instants"]
    assert [c["name"] for c in vc["moon_nakshatra_candidates"]] == ["Anuradha"]

    # Pre-gap window ending right at DST cut must include valid preimage end (01:59:59).
    pre_gap = fb.run(
        "vedic_chart",
        {
            "birth_date": "2006-04-02",
            "birth_time_window": ["01:31", "02:00"],
            "birth_timezone": "America/New_York",
            "birth_latitude": 40.7128,
            "birth_longitude": -74.006,
        },
        include=["*"],
    )
    naks = {c["name"] for c in pre_gap["moon_nakshatra_candidates"]}
    assert {"Krittika", "Rohini"}.issubset(naks), pre_gap["moon_nakshatra_candidates"]


def test_vedic_moshier_fallback_true_node_true_citra_pushya(tmp_path) -> None:
    env = dict(os.environ, FATEBRIDGE_HOME=str(tmp_path / "empty_ephe"))
    for tool, ayan in (
        ("vedic_chart", "true_citra"),
        ("vimshottari_dasha", "true_pushya"),
    ):
        cmd = [
            sys.executable,
            "-m",
            "fatebridge",
            tool,
            "--birth-date",
            "1990-05-15",
            "--birth-time",
            "10:30",
            "--birth-timezone",
            "Asia/Shanghai",
            "--birth-longitude",
            "116.4",
            "--birth-latitude",
            "39.9",
            "--ayanamsa",
            ayan,
            "--node-mode",
            "true",
        ]
        if tool == "vimshottari_dasha":
            cmd += [
                "--analysis-year",
                "2026",
                "--analysis-month",
                "12",
                "--analysis-day",
                "28",
                "--analysis-hour",
                "12",
                "--analysis-timezone",
                "UTC",
            ]
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
        assert proc.returncode == 0, f"{tool}/{ayan}: {proc.stderr or proc.stdout}"


def test_vimshottari_polar_window_keeps_chara_and_ashtottari_unavailable() -> None:
    kwargs = {
        **_BASE_BIRTH,
        **_ANALYSIS,
        "birth_latitude": 90.0,
        "birth_time_window": ["10:30", "10:31"],
    }
    kwargs.pop("birth_time")
    res = fb.run("vimshottari_dasha", kwargs, include=["chara", "ashtottari"])
    assert res.get("chara") is None
    assert res["ashtottari"]["applicable"] is None


def test_vedic_windowed_nested_ascendant_status() -> None:
    kwargs = {**_BASE_BIRTH, "birth_time_window": ["10:15", "10:45"]}
    kwargs.pop("birth_time")
    res = fb.run(
        "vedic_chart",
        kwargs,
        fields=[
            "ascendant_status",
            "profile.ascendant_status",
            "charts.d1.ascendant_status",
        ],
    )
    assert res["ascendant_status"] == "unavailable_birth_time_window"
    assert res["profile"]["ascendant_status"] == "unavailable_birth_time_window"
    assert res["charts"]["d1"]["ascendant_status"] == "unavailable_birth_time_window"


def test_human_design_catches_short_gate_gap_and_reflector() -> None:
    win = fb.run(
        "human_design",
        {
            "birth_date": "1992-07-22",
            "birth_timezone": "UTC",
            "birth_time_window": ["00:00", "23:59"],
        },
        include=["*"],
    )
    assert "projector" in win["type_candidates"]
    assert "self_projected" in win["authority_candidates"]
    assert "3-60" not in win["invariant_channels"]

    refl = fb.run(
        "human_design",
        {
            "birth_date": "1991-09-10",
            "birth_timezone": "UTC",
            "birth_time_unknown": True,
        },
        include=["*"],
    )
    assert "reflector" in refl["type_candidates"]
    assert "lunar_no_inner_authority" in refl["authority_candidates"]

    # Adaptive bisection must never cross disconnected DST folds.
    dst_fold = fb.run(
        "human_design",
        {
            "birth_date": "2019-11-03",
            "birth_timezone": "America/New_York",
            "birth_time_window": ["01:30", "01:31"],
        },
        include=["*"],
    )
    assert dst_fold["sample_count"] == 4

    # NY spring-forward gap window (02:26-03:10) must match valid preimage interval (03:00-03:10).
    sf_gap = fb.run(
        "human_design",
        {
            "birth_date": "2021-03-14",
            "birth_timezone": "America/New_York",
            "birth_time_window": ["02:26", "03:10"],
        },
        include=["*"],
    )
    sf_valid = fb.run(
        "human_design",
        {
            "birth_date": "2021-03-14",
            "birth_timezone": "America/New_York",
            "birth_time_window": ["03:00", "03:10"],
        },
        include=["*"],
    )
    assert sf_gap["invariant_channels"] == sf_valid["invariant_channels"]
    assert "30-41" not in sf_gap["invariant_channels"]

    # Explicit birth_utc_offset on the same spring-forward window must still sample >= 5 times.
    sf_off = fb.run(
        "human_design",
        {
            "birth_date": "2021-03-14",
            "birth_timezone": "America/New_York",
            "birth_utc_offset": "-04:00",
            "birth_time_window": ["02:26", "03:10"],
        },
        include=["*"],
    )
    assert sf_off["sample_count"] >= 5
    assert 41 not in sf_off["invariant_gates"]
    assert "30-41" not in sf_off["invariant_channels"]

    # Windowed invalid timezone must return structured birth_timezone issue.
    bad_tz = fb.run(
        "human_design",
        {
            "birth_date": "2021-03-14",
            "birth_timezone": "Invalid/Zone",
            "birth_time_window": ["02:26", "03:10"],
        },
    )
    assert bad_tz["error_code"] == "validation_error", bad_tz
    assert bad_tz["issues"][0]["path"] == "birth_timezone", bad_tz


def test_chaldean_essence_number_has_no_pythagorean_karmic_debt() -> None:
    res = fb.run(
        "numerology",
        {
            "birth_date": "1990-01-13",
            "full_name": "H H G",
            "system": "chaldean",
            "analysis_datetime": "1990-01-14",
        },
        include=["audit"],
        fields=[
            "name_profile.expression_number",
            "timing.essence_number",
            "provenance.karmic_debt_numbers",
        ],
    )
    assert res["name_profile"]["expression_number"]["karmic_debt"] is None
    assert res["timing"]["essence_number"]["karmic_debt"] is None
    assert res["provenance"]["karmic_debt_numbers"] == []


def test_cli_and_file_json_reject_duplicate_keys(tmp_path) -> None:
    import argparse

    import pytest

    with pytest.raises(argparse.ArgumentTypeError):
        _parse_json_argument('{"1":1,"1":5}')

    f = tmp_path / "dup.json"
    f.write_text('{"responses": {"1": 1, "1": 5}}', encoding="utf-8")
    with pytest.raises(CliInputError) as exc_info:
        load_json_input(str(f))
    assert exc_info.value.issues[0]["code"] == "duplicate_json_key"


def test_batch_compare_rejects_oversized_null_padded_ratings() -> None:
    res = fb.batch(
        calls=[
            {
                "id": "pair",
                "tool": "psychometrics_compare",
                "subjects": ["a", "b"],
                "arguments": {"scale": "enneagram"},
                "fields": ["status"],
            }
        ],
        subjects={
            "a": {"psychometrics": {"enneagram": {"ratings": [3] * 45 + [None]}}},
            "b": {"psychometrics": {"enneagram": {"ratings": [3] * 45}}},
        },
    )
    assert "error_code" in res or res["results"][0]["ok"] is False


def test_psychometrics_coverage_preserves_insufficient_items() -> None:
    single = fb.run(
        "ipip_big_five",
        {"responses": {"1": 3}},
        fields=[
            "status",
            "coverage.requested_analysis_status",
            "coverage.scored_dimensions",
        ],
    )
    assert single["status"] == "insufficient_items"
    # Pinned single-scale contract (tests/unit/test_cross_tradition_bridges_and_context.py:304).
    assert single["coverage"]["requested_analysis_status"] == "partial"

    comp = fb.run(
        "psychometrics_compare",
        {
            "scale": "ipip_big_five",
            "person1_answers": dict.fromkeys(range(1, 41, 5), 3),
            "person2_answers": dict.fromkeys(range(2, 42, 5), 3),
        },
    )
    assert comp["coverage"]["scored_dimensions"] == []
    assert comp["status"] == "insufficient_items"


def test_psychometrics_unrounded_intermediate_symmetry() -> None:
    pos = fb.run(
        "jungian_type",
        {"responses": dict(zip(range(1, 25, 4), [5, 1, 5, 1, 3, 3]))},
    )
    neg = fb.run(
        "jungian_type",
        {"responses": dict(zip(range(1, 25, 4), [1, 5, 1, 5, 3, 3]))},
    )
    assert pos["dichotomies"]["ie"]["polarity_score"] == 0.6667
    assert neg["dichotomies"]["ie"]["polarity_score"] == -0.6667

    pct = fb.run(
        "jungian_type",
        {"responses": dict(zip(range(1, 29, 4), [5, 1, 5, 1, 5, 1, 2]))},
    )
    assert pct["dichotomies"]["ie"]["high_pole_pct"] == 89.29

    rc1 = fb.run(
        "romantic_competence",
        {"ratings": [4, 4, 4, 4, 3] + [3] * 25},
        include=["engineering_indices"],
    )
    assert rc1["engineering_indices"]["overall_mean"] == 3.1333

    rc2 = fb.run(
        "romantic_competence",
        {"ratings": [4, 2] + [3] * 28},
    )
    assert rc2["composite"]["dimension_spread"] == 0.3333

    comp = fb.run(
        "psychometrics_compare",
        {
            "scale": "romantic_competence",
            "person1_answers": dict(enumerate([4] + [3] * 29, 1)),
            "person2_answers": dict(enumerate([2] + [3] * 29, 1)),
        },
    )
    assert comp["structural_pairing"]["anxiety_delta"] == -0.3333
    assert comp["structural_pairing"]["overall_mean_delta"] == 0.0667
