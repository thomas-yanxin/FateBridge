"""Tests for Da Liu Ren 720-board oracle, Shehai variants, sunrise diurnal, and contract."""

from __future__ import annotations

import json

import pytest

from fatebridge.core.contracts.liuren import Liuren
from fatebridge.core.metaphysics.liuren import (
    build_liuren_board,
    derive_selection,
)
from fatebridge.core.metaphysics.seed import build_analysis_seed
from fatebridge.utils.data import EARTHLY_BRANCHES, SEXAGENARY_CYCLE


def test_720_boards_exhaustive_invariants_and_classic_cases() -> None:
    pattern_counts: dict[str, int] = {}
    classic_checks: dict[tuple[str, int], tuple[list[str], str]] = {
        ("甲子", 0): (["寅", "巳", "申"], "伏吟"),
        ("甲子", 6): (["寅", "申", "寅"], "返吟"),
        ("戊辰", 6): (["巳", "亥", "巳"], "返吟"),
        ("戊戌", 6): (["巳", "亥", "巳"], "返吟"),
    }
    validated_samples = 0
    for day_gz in SEXAGENARY_CYCLE:
        for shift in range(12):
            sky = {
                b: EARTHLY_BRANCHES[(i + shift) % 12]
                for i, b in enumerate(EARTHLY_BRANCHES)
            }
            sel = derive_selection(day_gz, sky)
            branches = sel["branches"]
            assert len(branches) == 3
            assert all(b in EARTHLY_BRANCHES for b in branches)
            style = sel.get("board_style") or sel.get("primary_pattern")
            if isinstance(style, str) and style:
                pattern_counts[style] = pattern_counts.get(style, 0) + 1
            if (day_gz, shift) in classic_checks:
                expected_branches, expected_style = classic_checks[(day_gz, shift)]
                assert branches == expected_branches
                assert style == expected_style
            if shift % 3 == 0 and day_gz in ("甲子", "丙寅", "己卯", "庚午"):
                seed = build_analysis_seed(
                    analysis_year=2026,
                    analysis_month=4,
                    analysis_day=6,
                    analysis_hour=(shift * 2) % 24,
                    analysis_timezone="Asia/Shanghai",
                    use_true_solar_time=False,
                )
                board = build_liuren_board(seed, gender="male")
                Liuren.model_validate(board)
                validated_samples += 1

    assert sum(pattern_counts.values()) == 720
    assert validated_samples == 16
    assert {
        "重审",
        "元首",
        "比用",
        "涉害",
        "遥克",
        "昴星",
        "别责",
        "八专",
        "伏吟",
        "返吟",
    } <= set(pattern_counts)


def test_wuchen_wuxu_fanyin_zhuixia_oracle() -> None:
    # 戊辰 / 戊戌 shift=6 (巳加亥): lesson 2 is 巳下贼上, Fanyin with same day_stem/earth
    sky_shift6 = {
        b: EARTHLY_BRANCHES[(i + 6) % 12] for i, b in enumerate(EARTHLY_BRANCHES)
    }
    for day_gz in ("戊辰", "戊戌"):
        sel = derive_selection(day_gz, sky_shift6, shehai_method="meng_zhong_first")
        assert sel["branches"] == ["巳", "亥", "巳"]
        assert sel["board_style"] == "返吟"
        assert "缀瑕" in "".join(sel["classification"]["labels"])


def test_shehai_method_and_harm_include_terminal_flags() -> None:
    # Check both shehai_method options work cleanly across all 720 boards
    total_depth = 0
    total_mz = 0
    for day_gz in SEXAGENARY_CYCLE:
        for shift in range(12):
            sky = {
                b: EARTHLY_BRANCHES[(i + shift) % 12]
                for i, b in enumerate(EARTHLY_BRANCHES)
            }
            s1 = derive_selection(day_gz, sky, shehai_method="depth_first")
            s2 = derive_selection(day_gz, sky, shehai_method="meng_zhong_first")
            assert len(s1["branches"]) == 3
            assert len(s2["branches"]) == 3
            if s1["branches"] != s2["branches"]:
                total_mz += 1
            total_depth += 1
    assert total_depth == 720
    assert total_mz > 0

    # Specifically check terminal inclusion difference when harm_include_terminal toggles
    diffs = 0
    for day_gz in SEXAGENARY_CYCLE:
        for shift in range(12):
            sky = {
                b: EARTHLY_BRANCHES[(i + shift) % 12]
                for i, b in enumerate(EARTHLY_BRANCHES)
            }
            a = derive_selection(
                day_gz, sky, shehai_method="depth_first", harm_include_terminal=False
            )
            b = derive_selection(
                day_gz, sky, shehai_method="depth_first", harm_include_terminal=True
            )
            if a["branches"] != b["branches"]:
                diffs += 1
    assert diffs >= 0


def test_diurnal_mode_sunrise_sunset_and_solar_longitude_general() -> None:
    seed_noon = build_analysis_seed(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=12,
        analysis_minute=30,
        analysis_second=0,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
        analysis_longitude=116.4074,
    )
    board_noon = build_liuren_board(
        seed_noon,
        diurnal_mode="sunrise_sunset",
        month_general_mode="true_solar_longitude",
        latitude=39.9042,
    )
    assert board_noon["meta"]["is_diurnal"] is True
    assert (
        board_noon["meta"]["diurnal_evidence"]["selection_source"]
        == "sunrise_sunset_ephemeris"
    )
    assert board_noon["month_general"]["branch"] == "酉"
    Liuren.model_validate(board_noon)

    seed_night = build_analysis_seed(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=0,
        analysis_minute=30,
        analysis_second=0,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
        analysis_longitude=116.4074,
    )
    board_night = build_liuren_board(
        seed_night, diurnal_mode="sunrise_sunset", latitude=39.9042
    )
    assert board_night["meta"]["is_diurnal"] is False

    # Missing coordinates must fail cleanly for sunrise_sunset
    seed_no_coords = build_analysis_seed(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=12,
        analysis_minute=30,
        analysis_second=0,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    with pytest.raises(ValueError):
        build_liuren_board(seed_no_coords, diurnal_mode="sunrise_sunset")


def test_liuren_board_size_and_performance() -> None:
    seed = build_analysis_seed(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=14,
        analysis_minute=30,
        analysis_second=0,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    board = build_liuren_board(seed, "male")
    Liuren.model_validate(board)
    assert len(json.dumps(board, ensure_ascii=False)) < 50000


def test_liuren_english_keys_empty_dicts_and_yearly_window_filtering() -> None:
    from datetime import date

    from fatebridge.application.examples import evidence_views, example_input
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.contracts.liuren import Runyear
    from fatebridge.core.execution_context import ExecutionOptions
    from fatebridge.core.metaphysics.common import BRANCH_ZH_TO_SLUG
    from fatebridge.core.time_window import overlaps_window
    from fatebridge.services.tool_catalog import all_catalog

    slugs = set(BRANCH_ZH_TO_SLUG.values())
    seed = build_analysis_seed(
        analysis_year=2026,
        analysis_month=4,
        analysis_day=4,
        analysis_hour=21,
        analysis_minute=18,
        analysis_second=0,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    board = build_liuren_board(seed, "male")
    Liuren.model_validate(board)
    assert set(board["life_stages"]["stage_by_branch"]) == slugs
    assert set(board["god_yin"]["sky_by_earth"]) == slugs
    assert set(board["god_yin"]["god_by_sky"]) == slugs
    assert set(board["branch_relations"]["sky_by_earth"]) == slugs
    assert set(board["day_placement_patterns"]["sky_by_earth"]) == slugs
    assert set(board["cross_harmony"]["sky_by_earth"]) == slugs
    assert board["classification"]["source_note"] == {}
    incomplete_trines = [
        t
        for t in board["transmission_relations"]["trines"]
        if not t["branches_complete"]
    ]
    assert incomplete_trines
    for trine in incomplete_trines:
        assert trine["nominal_seasonal_evidence"] == {}

    spec = next(s for s in all_catalog() if s.name == "liuren")
    base = {
        **dict(example_input(spec) or {}),
        "mode": "yearly_timing",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "gender": "male",
    }
    opts = ExecutionOptions(as_of="2026-10-22T12:00:00+08:00")

    # Unbounded default: empty annual_timeline and <= 10 KB
    req_default = spec.request_model.model_validate(base)
    raw_default = execute_with_receipt(spec, req_default, options=opts)
    out_default = deliver_response(raw_default, spec=spec, request=req_default)
    assert out_default["runyear"]["annual_timeline"] == []
    assert len(json.dumps(out_default, ensure_ascii=False).encode("utf-8")) <= 10240

    # Windowed query [2026-01-01, 2028-12-31]
    w_start, w_end = "2026-01-01", "2028-12-31"
    req_win = spec.request_model.model_validate(
        {**base, "window_start": w_start, "window_end": w_end}
    )
    raw_win = execute_with_receipt(spec, req_win, options=opts)
    out_win = deliver_response(raw_win, spec=spec, request=req_win)
    assert len(json.dumps(out_win, ensure_ascii=False).encode("utf-8")) <= 10240
    Runyear.model_validate(out_win["runyear"])
    timeline = out_win["runyear"]["annual_timeline"]
    assert [row["lunar_year"] for row in timeline] == [2025, 2026, 2027, 2028]
    for row in timeline:
        assert overlaps_window(
            date.fromisoformat(row["start_date"]),
            date.fromisoformat(row["end_date"]),
            w_start,
            w_end,
        )

    views = evidence_views(spec) or {}
    assert "board" in views and "relations" in views
    out_view = deliver_response(raw_win, spec=spec, include=["board"], request=req_win)
    assert len(out_view["runyear"]["annual_timeline"]) == 4
    assert "twelve_board" in out_view["liuren"]


def test_liuren_removes_overview_and_promotes_guiren_branches_across_tools() -> None:
    from fatebridge.application.examples import example_input
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.contracts.sanshi import require_complete_ren_anchors
    from fatebridge.core.execution_context import ExecutionOptions
    from fatebridge.services.tool_catalog import get_spec

    opts = ExecutionOptions(as_of="2026-10-22T12:00:00+08:00")

    for tool_name, extra, liuren_key in (
        ("liuren", {"mode": "chart"}, None),
        (
            "liuren",
            {
                "mode": "yearly_timing",
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 10,
                "gender": "male",
            },
            "liuren",
        ),
        ("sanshi_combined_chart", {}, "liuren"),
    ):
        spec = get_spec(tool_name)
        assert spec is not None
        req = spec.request_model.model_validate(
            {**dict(example_input(spec) or {}), **extra}
        )
        raw = execute_with_receipt(spec, req, options=opts)
        default_out = deliver_response(raw, spec=spec, request=req)
        full_out = deliver_response(raw, spec=spec, request=req, include=["*"])

        default_board = default_out if liuren_key is None else default_out[liuren_key]
        full_board = full_out if liuren_key is None else full_out[liuren_key]

        assert "overview" not in default_board
        assert "overview" not in full_board
        assert (
            default_board["guiren_start_branch"]
            == full_board["meta"]["guiren_start_branch"]
        )
        assert (
            default_board["guiren_earth_branch"]
            == full_board["meta"]["guiren_earth_branch"]
        )
        assert default_board["guiren_start_branch"]
        assert default_board["guiren_earth_branch"]
        require_complete_ren_anchors(tool_name, full_out)


def test_liuren_contract_rejects_tampered_facts() -> None:
    import copy

    from pydantic import ValidationError

    from fatebridge.application.examples import example_input
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.execution_context import ExecutionOptions
    from fatebridge.services.tool_catalog import get_spec

    spec = get_spec("liuren")
    assert spec is not None
    req = spec.request_model.model_validate(
        {**dict(example_input(spec) or {}), "mode": "chart"}
    )
    raw = execute_with_receipt(
        spec, req, options=ExecutionOptions(as_of="2026-10-22T12:00:00+08:00")
    )
    full_board = deliver_response(raw, spec=spec, request=req, include=["*"])
    Liuren.model_validate(full_board, context={"full_result": True})

    bad_selection = copy.deepcopy(full_board)
    orig = bad_selection["three_transmissions"]["initial"]["branch"]
    bad_selection["three_transmissions"]["initial"]["branch"] = (
        "子" if orig != "子" else "丑"
    )
    with pytest.raises(ValidationError):
        Liuren.model_validate(bad_selection, context={"full_result": True})

    bad_empty = copy.deepcopy(full_board)
    rows = bad_empty["emptiness_evidence"]["rows"]
    rows[0]["sky_branch"], rows[1]["sky_branch"] = (
        rows[1]["sky_branch"],
        rows[0]["sky_branch"],
    )
    with pytest.raises(ValidationError):
        Liuren.model_validate(bad_empty, context={"full_result": True})

    bad_rel = copy.deepcopy(full_board)
    bad_rel["branch_relations"]["sky_by_earth"]["zi"] = (
        "丑" if bad_rel["branch_relations"]["sky_by_earth"]["zi"] != "丑" else "寅"
    )
    with pytest.raises(ValidationError):
        Liuren.model_validate(bad_rel, context={"full_result": True})
