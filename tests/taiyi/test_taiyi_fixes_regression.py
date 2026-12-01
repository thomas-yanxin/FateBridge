"""Regression tests for Taiyi gender fate, hour heshen, key-day default, and enclosures."""

from __future__ import annotations

import pytest

from fatebridge.core.contracts.taiyi import Taiyi
from fatebridge.core.metaphysics.seed import build_analysis_seed
from fatebridge.core.metaphysics.taiyi import (
    DEFAULT_DAY_PROFILE,
    build_taiyi_board,
    cyclic_core,
    structural_patterns,
)
from fatebridge.core.requests.sanshi import TaiyiOptions


def test_taiyi_fate_unknown_gender_returns_none_run_year_origin() -> None:
    seed = build_analysis_seed(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=14,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    unk = build_taiyi_board(seed, "unknown", calculation_mode="fate")
    male = build_taiyi_board(seed, "male", calculation_mode="fate")
    female = build_taiyi_board(seed, "female", calculation_mode="fate")
    assert unk["fate_palaces"]["run_year_origin_branch"] is None
    assert male["fate_palaces"]["run_year_origin_branch"] == "寅"
    assert female["fate_palaces"]["run_year_origin_branch"] == "申"
    Taiyi.model_validate(unk)


def test_taiyi_jinjing_hour_uses_hour_branch_heshen() -> None:
    branches = "子丑寅卯辰巳午未申酉戌亥"
    seen = set()
    for hour in (0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22):
        seed = build_analysis_seed(
            analysis_year=2026,
            analysis_month=5,
            analysis_day=15,
            analysis_hour=hour,
            analysis_timezone="Asia/Shanghai",
            use_true_solar_time=False,
        )
        board = build_taiyi_board(
            seed,
            "unknown",
            calculation_mode="hour",
            hour_profile="jinjing_hour_solstice_v1",
        )
        ruler = board["core_board"]["ruler_branch"]
        assert ruler == seed.pillars["hour"][1]
        expected_heshen = branches[(1 - branches.index(ruler)) % 12]
        assert board["core_board"]["heshen"] == expected_heshen
        seen.add(expected_heshen)
    assert len(seen) == 12


def test_taiyi_day_default_is_key_day_winter_jiazi_and_retires_jinjing_day() -> None:
    assert DEFAULT_DAY_PROFILE == "key_day_winter_jiazi_v1"
    seed = build_analysis_seed(
        analysis_year=2026,
        analysis_month=5,
        analysis_day=15,
        analysis_hour=12,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    board = build_taiyi_board(seed, "unknown", calculation_mode="day")
    assert board["calendar_rules"]["day_profile"] == "key_day_winter_jiazi_v1"
    assert "winter_origin" in board["solar_anchors"]
    assert "ten_jing" in board
    Taiyi.model_validate(board)

    with pytest.raises(ValueError):
        build_taiyi_board(
            seed, "unknown", calculation_mode="day", day_profile="jinjing_day_v1"
        )
    with pytest.raises(Exception):
        TaiyiOptions(calculation_mode="day", day_profile="jinjing_day_v1")  # type: ignore[arg-type]


def test_taiyi_144_boards_include_eye_and_general_enclosures() -> None:
    eye_hits = 0
    general_hits = 0
    for yin in (False, True):
        for ju in range(1, 73):
            core = cyclic_core(ju, yin=yin)
            pats = structural_patterns(core)
            eye_hits += sum(1 for p in pats if p["variant"] == "二目挟太乙")
            general_hits += sum(
                1
                for p in pats
                if p["variant"].endswith("挟太乙") and p["variant"] != "二目挟太乙"
            )
    assert eye_hits == 5
    assert general_hits == 37
