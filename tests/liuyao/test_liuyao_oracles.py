"""Liuyao oracle tests: 伏神 (base-only), 卦身, 暗动/日破, 神煞, 进退神, 多爻取用, and payload budget."""

from __future__ import annotations

import json
import time

import pytest

from fatebridge.core.liuyao.najia import compute_shensha
from fatebridge.core.liuyao.strength import (
    ADVANCES,
    branch_facts,
    classify_day_clash,
    month_strength,
)
from fatebridge.services.yijing import calculate_liuyao_analysis
from tests.support.transports import SPECS, business


@pytest.mark.parametrize(
    ("base_code", "changed_code", "expected_hidden"),
    [
        ("100000", "100100", [("父母", "巳", True, [4])]),
        ("000001", "000101", [("兄弟", "申", True, [4])]),
        ("111011", "101011", [("官鬼", "酉", False, [])]),
        ("111111", "111011", []),
    ],
)
def test_hidden_spirits_depend_strictly_on_base_hexagram(
    base_code: str,
    changed_code: str,
    expected_hidden: list[tuple[str, str, bool, list[int]]],
) -> None:
    res = calculate_liuyao_analysis(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=14,
        analysis_minute=30,
        analysis_timezone="Asia/Shanghai",
        gua_code=base_code,
        changed_code=changed_code,
    )
    assert "conditional_analysis" not in res["liuyao_evidence"]
    actual = [
        (
            h["liuqin"],
            h["branch"],
            h["present_in_changed"],
            h["changed_positions"],
        )
        for h in res["liuyao_evidence"]["hidden_spirits"]
    ]
    assert actual == expected_hidden


@pytest.mark.parametrize(
    ("gua_code", "expected_branch", "expected_yin_yang", "expected_positions"),
    [
        ("111111", "巳", "阳", []),
        ("000000", "亥", "阴", [5]),
        ("010000", "申", "阴", []),
        ("111011", "子", "阳", [1]),
    ],
)
def test_gua_shen_calculation(
    gua_code: str,
    expected_branch: str,
    expected_yin_yang: str,
    expected_positions: list[int],
) -> None:
    res = calculate_liuyao_analysis(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=14,
        analysis_minute=30,
        analysis_timezone="Asia/Shanghai",
        gua_code=gua_code,
        changed_code=gua_code,
    )
    gs = res["hexagram_info"]["gua_shen"]
    assert gs["branch"] == expected_branch
    assert gs["shi_yin_yang"] == expected_yin_yang
    assert gs["present_positions"] == expected_positions


def test_dark_moving_vs_day_broken_flags() -> None:
    facts = branch_facts("卯", "卯", "酉", ["戌", "亥"])
    monthly = month_strength("卯", "卯")
    dark = classify_day_clash(
        branch="卯", is_moving=False, month="卯", day="酉", facts=facts, monthly=monthly
    )
    assert dark["is_dark_moving"] is True
    assert dark["is_day_broken"] is False
    assert dark["day_clash_status"] == "dark_moving"

    monthly_weak = month_strength("卯", "申")
    broken = classify_day_clash(
        branch="卯",
        is_moving=False,
        month="申",
        day="酉",
        facts=facts,
        monthly=monthly_weak,
    )
    assert broken["is_dark_moving"] is False
    assert broken["is_day_broken"] is True
    assert broken["day_clash_status"] == "day_broken"

    moving = classify_day_clash(
        branch="卯",
        is_moving=True,
        month="申",
        day="酉",
        facts=facts,
        monthly=monthly_weak,
    )
    assert moving["day_clash_status"] == "moving_line_clashed"
    assert moving["is_dark_moving"] is False
    assert moving["is_day_broken"] is False


def test_shensha_table_all_nine_stars() -> None:
    lines = [
        {"position": 1, "branch": "子"},
        {"position": 2, "branch": "寅"},
        {"position": 3, "branch": "辰"},
        {"position": 4, "branch": "巳"},
        {"position": 5, "branch": "未"},
        {"position": 6, "branch": "酉"},
    ]
    table, per_line = compute_shensha(day_gan="甲", day_branch="子", lines=lines)
    assert table["tianyi_guiren"] == {"branches": ["丑", "未"], "positions": [5]}
    assert table["yima"] == {"branches": ["寅"], "positions": [2]}
    assert table["taohua"] == {"branches": ["酉"], "positions": [6]}
    assert table["lushen"] == {"branches": ["寅"], "positions": [2]}
    assert table["yangren"] == {"branches": ["卯"], "positions": []}
    assert table["jiangxing"] == {"branches": ["子"], "positions": [1]}
    assert table["jiesha"] == {"branches": ["巳"], "positions": [4]}
    assert table["mouxing"] == {"branches": ["戌"], "positions": []}
    assert table["huagai"] == {"branches": ["辰"], "positions": [3]}
    assert set(per_line[2]) == {"驿马", "禄神"}


def test_advance_and_retreat_pairs() -> None:
    assert ADVANCES == {
        "亥": "子",
        "寅": "卯",
        "巳": "午",
        "申": "酉",
        "丑": "辰",
        "辰": "未",
        "未": "戌",
    }
    res = calculate_liuyao_analysis(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=14,
        analysis_minute=30,
        analysis_timezone="Asia/Shanghai",
        gua_code="110110",
        changed_code="100110",
    )
    trans = res["liuyao_evidence"]["lines"][1]["transformation"]
    assert trans["branch"] == "寅"
    assert trans["retreat"] is True
    assert trans["advance"] is False


def test_liuyao_audit_payload_budget_and_transports(surface_calls) -> None:
    payload = {
        "analysis_year": 2024,
        "analysis_month": 5,
        "analysis_day": 20,
        "analysis_hour": 14,
        "analysis_minute": 30,
        "analysis_timezone": "Asia/Shanghai",
        "gua_code": "100000",
        "changed_code": "100100",
    }
    calculate_liuyao_analysis(**payload)
    t0 = time.perf_counter()
    res = calculate_liuyao_analysis(**payload)
    dt_ms = (time.perf_counter() - t0) * 1000
    size_bytes = len(json.dumps(res, ensure_ascii=False).encode("utf-8"))
    assert size_bytes < 25_000
    assert dt_ms < 15.0

    fields = [
        "hexagram_info.gua_shen",
        "liuyao_evidence.hidden_spirits",
        "liuyao_evidence.shensha",
    ]
    controls = {"fields": fields}
    http, mcp, code, cli = surface_calls(
        SPECS["liuyao"],
        payload,
        params=controls,
        options=controls,
        flags=("--fields", *fields),
    )
    assert http.status_code == 200 and code == 0 and not mcp.is_error
    assert business(http.json()) == business(cli) == business(mcp.structured_content)


def test_liuyao_retires_conditional_analysis_and_event_horizon() -> None:
    from pydantic import ValidationError

    from fatebridge.core.contracts.divination import LiuyaoEvidence
    from fatebridge.core.requests.divination import LiuyaoRequest

    retired_evidence_fields = {
        "conditional_analysis",
        "source_kind",
        "conformance_scope",
        "source_revisions",
        "textual_corrections",
        "pattern_detection_scope",
        "pending_judgments",
    }
    assert retired_evidence_fields.isdisjoint(LiuyaoEvidence.model_fields)
    assert "event_horizon" not in LiuyaoRequest.model_fields

    with pytest.raises(ValidationError):
        LiuyaoRequest(
            analysis_year=2024,
            analysis_month=5,
            analysis_day=20,
            analysis_hour=14,
            analysis_minute=30,
            event_horizon="near",
        )

    res = calculate_liuyao_analysis(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=14,
        analysis_minute=30,
        analysis_timezone="Asia/Shanghai",
        gua_code="100000",
        changed_code="100100",
    )
    assert "event_horizon" not in res["analysis_context"]
    assert retired_evidence_fields.isdisjoint(res["liuyao_evidence"])


def test_liuyao_focus_errors_expose_exact_paths_and_constraints() -> None:
    from pydantic import ValidationError

    from fatebridge.core.liuyao.evidence import resolve_focus
    from fatebridge.core.requests.divination import LiuyaoRequest
    from fatebridge.utils.errors import ParameterError, validation_error_result

    base = {
        "analysis_year": 2024,
        "analysis_month": 5,
        "analysis_day": 20,
        "analysis_hour": 14,
        "analysis_minute": 30,
        "analysis_timezone": "Asia/Shanghai",
    }
    cases = [
        ({**base, "lines": [{"value": 1}]}, "lines", "invalid_lines_count"),
        (
            {**base, "focus_kind": "day", "focus_line": 2},
            "focus_line",
            "conflicting_focus_line",
        ),
        ({**base, "focus_kind": "visible"}, "focus_kind", "missing_focus_target"),
        ({**base, "timing_days": 5}, "timing_days", "missing_focus_for_timing"),
    ]
    for payload, expected_path, expected_code in cases:
        with pytest.raises(ValidationError) as exc_info:
            LiuyaoRequest.model_validate(payload)
        envelope = validation_error_result(exc_info.value)
        assert envelope["issues"][0]["path"] == expected_path
        assert envelope["issues"][0]["code"] == expected_code

    with pytest.raises(ParameterError) as static_exc:
        calculate_liuyao_analysis(
            analysis_year=2024,
            analysis_month=5,
            analysis_day=20,
            analysis_hour=14,
            analysis_minute=30,
            analysis_timezone="Asia/Shanghai",
            gua_code="100000",
            changed_code="100100",
            focus_kind="changed",
            focus_line=1,
        )
    assert static_exc.value.issues == [
        {
            "path": "focus_line",
            "code": "focus_line_not_available",
            "constraints": {"available": [4]},
        }
    ]

    with pytest.raises(ParameterError) as mismatch_exc:
        calculate_liuyao_analysis(
            analysis_year=2024,
            analysis_month=5,
            analysis_day=20,
            analysis_hour=14,
            analysis_minute=30,
            analysis_timezone="Asia/Shanghai",
            gua_code="100000",
            changed_code="100100",
            focus_line=1,
            focus_kinship="official_ghost",
        )
    assert mismatch_exc.value.issues == [
        {
            "path": "focus_kinship",
            "code": "focus_kinship_mismatch",
            "constraints": {"expected": "wealth"},
        }
    ]

    with pytest.raises(ParameterError) as bad_kind:
        resolve_focus(
            focus_line=None,
            focus_kinship=None,
            lines=[],
            hidden=[],
            palace="坤",
            month="巳",
            day="甲子",
            focus_kind="bogus",
        )
    assert bad_kind.value.issues[0]["path"] == "focus_kind"
    assert "visible" in bad_kind.value.issues[0]["constraints"]["allowed"]


def test_liuyao_classical_and_calendar_view_and_projection() -> None:
    from fatebridge.application.execution import run_tool

    spec = SPECS["liuyao"]
    args = {
        "analysis_year": 2024,
        "analysis_month": 5,
        "analysis_day": 20,
        "analysis_hour": 14,
        "analysis_minute": 30,
        "analysis_timezone": "Asia/Shanghai",
        "gua_code": "100000",
        "changed_code": "100100",
    }
    default_out = run_tool(spec, args).payload
    assert "summary" not in default_out
    assert "moving_focus_guidance" not in default_out["liuyao_evidence"]
    assert "hidden_spirits" not in default_out["liuyao_evidence"]

    full_out = run_tool(spec, args, include=["*"]).payload
    assert "hidden_spirits" in full_out["liuyao_evidence"]
    assert set(full_out["descriptions"]) == {"current", "changed"}
    assert "guaci" in full_out["descriptions"]["current"]
    assert "daxiang" in full_out["descriptions"]["current"]

    view_out = run_tool(spec, args, include=["classical_and_calendar"]).payload
    assert "descriptions" in view_out and "calendar_context" in view_out

    projected = run_tool(
        spec,
        args,
        fields=["current_hexagram.name", "changed_hexagram.name"],
    ).payload
    assert projected["current_hexagram"]["name"] == "地雷复"
    assert projected["changed_hexagram"]["name"] == "震为雷"


def test_earth_on_earth_day_clash_evaluates_as_day_broken_when_weak() -> None:
    for earth_branch, clash_branch in [
        ("戌", "辰"),
        ("辰", "戌"),
        ("丑", "未"),
        ("未", "丑"),
    ]:
        facts = branch_facts(earth_branch, "寅", clash_branch, ["申", "酉"])
        weak = month_strength(earth_branch, "寅")
        res = classify_day_clash(
            branch=earth_branch,
            is_moving=False,
            month="寅",
            day=clash_branch,
            facts=facts,
            monthly=weak,
        )
        assert res["day_clash_status"] == "day_broken"
        assert res["is_day_broken"] is True
        assert res["is_dark_moving"] is False

        facts_strong = branch_facts(earth_branch, "巳", clash_branch, ["申", "酉"])
        strong = month_strength(earth_branch, "巳")
        res_strong = classify_day_clash(
            branch=earth_branch,
            is_moving=False,
            month="巳",
            day=clash_branch,
            facts=facts_strong,
            monthly=strong,
        )
        assert res_strong["day_clash_status"] == "dark_moving"
        assert res_strong["is_dark_moving"] is True


def test_three_harmony_disallows_self_triad_and_supports_two_moving_one_static() -> (
    None
):
    from fatebridge.core.liuyao.strength import detect_three_harmony

    single_pos_lines = [
        {"position": 1, "branch": "寅", "change": False},
        {"position": 2, "branch": "丑", "change": False},
        {"position": 3, "branch": "亥", "change": True, "changed_branch": "卯"},
        {"position": 4, "branch": "酉", "change": False},
        {"position": 5, "branch": "午", "change": False},
        {"position": 6, "branch": "巳", "change": False},
    ]
    assert (
        detect_three_harmony(
            lines=single_pos_lines,
            dark_moving_positions=set(),
            month="未",
            day="未",
        )
        == []
    )

    two_moving_one_static = [
        {"position": 1, "branch": "申", "change": True, "changed_branch": "丑"},
        {"position": 2, "branch": "子", "change": True, "changed_branch": "寅"},
        {"position": 3, "branch": "辰", "change": False},
        {"position": 4, "branch": "午", "change": False},
        {"position": 5, "branch": "未", "change": False},
        {"position": 6, "branch": "酉", "change": False},
    ]
    formations = detect_three_harmony(
        lines=two_moving_one_static,
        dark_moving_positions=set(),
        month="巳",
        day="卯",
    )
    assert len(formations) == 1
    assert formations[0]["triad"] == "申子辰"
    assert formations[0]["status"] == "complete_two_moving_one_static"
    assert formations[0]["missing_branches"] == []
    assert any(
        m["position"] == 3 and m["activity"] == "静爻"
        for m in formations[0]["line_members"]
    )


def test_gua_bian_fanyin_all_eight_pure_opposites_and_inner_outer_cuo() -> None:
    pure_pairs = [
        ("111111", "000000"),
        ("000000", "111111"),
        ("010010", "101101"),
        ("101101", "010010"),
        ("100100", "011011"),
        ("011011", "100100"),
        ("001001", "110110"),
        ("110110", "001001"),
    ]
    for base_code, changed_code in pure_pairs:
        res = calculate_liuyao_analysis(
            analysis_year=2024,
            analysis_month=5,
            analysis_day=20,
            analysis_hour=14,
            analysis_minute=30,
            analysis_timezone="Asia/Shanghai",
            gua_code=base_code,
            changed_code=changed_code,
        )
        fanfu = res["liuyao_evidence"]["fanfu"]
        assert fanfu["is_pure_opposite"] is True
        assert fanfu["body_classification"] == "卦变反吟"
        names = {p["name"] for p in res["patterns"]}
        assert {"卦变反吟", "内卦卦变反吟", "外卦卦变反吟"} <= names

    inner_cuo = calculate_liuyao_analysis(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=14,
        analysis_minute=30,
        analysis_timezone="Asia/Shanghai",
        gua_code="111111",
        changed_code="000111",
    )
    assert (
        inner_cuo["liuyao_evidence"]["fanfu"]["regions"][0]["is_cuo_opposite"] is True
    )
    assert (
        inner_cuo["liuyao_evidence"]["fanfu"]["regions"][1]["is_cuo_opposite"] is False
    )
    assert any(p["name"] == "内卦卦变反吟" for p in inner_cuo["patterns"])


def test_liuyao_new_structural_evidence_and_12_shensha() -> None:
    res_comb = calculate_liuyao_analysis(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=14,
        analysis_minute=30,
        analysis_timezone="Asia/Shanghai",
        gua_code="111111",
        changed_code="011111",
    )
    ev = res_comb["liuyao_evidence"]
    assert ev["moving_text"]["base_guaci"]
    assert len(ev["moving_text"]["moving_yaoci"]) == 1
    assert ev["lines"][0]["transformation"]["back_combination"] is True
    res_tomb = calculate_liuyao_analysis(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=14,
        analysis_minute=30,
        analysis_timezone="Asia/Shanghai",
        gua_code="101101",
        changed_code="101000",
    )
    assert (
        res_tomb["liuyao_evidence"]["lines"][3]["transformation"]["growth_stage"]
        == "墓"
    )

    assert res_comb["hexagram_info"]["gua_shen"]["kind"] == "月卦身"
    assert res_comb["hexagram_info"]["shi_shen"]["position"] == 5
    assert set(ev["shensha"]) >= {"tianyi", "tianxi", "wenchang"}

    void_facts = branch_facts("戌", "寅", "辰", ["戌", "亥"])
    weak = month_strength("戌", "寅")
    strong = month_strength("戌", "巳")
    from fatebridge.core.liuyao.strength import classify_xunkong

    assert (
        classify_xunkong(
            branch="戌",
            is_moving=False,
            is_dark_moving=False,
            is_month_broken=False,
            day="辰",
            facts=void_facts,
            monthly=weak,
        )
        == "true_void"
    )
    assert (
        classify_xunkong(
            branch="戌",
            is_moving=False,
            is_dark_moving=False,
            is_month_broken=False,
            day="辰",
            facts=void_facts,
            monthly=strong,
        )
        == "false_void"
    )

    moving_void_clash = classify_day_clash(
        branch="戌",
        is_moving=True,
        month="巳",
        day="辰",
        facts=void_facts,
        monthly=strong,
    )
    assert moving_void_clash["moving_clash_status"] == "冲实"

    nonvoid_facts = branch_facts("卯", "申", "酉", ["戌", "亥"])
    moving_weak_clash = classify_day_clash(
        branch="卯",
        is_moving=True,
        month="申",
        day="酉",
        facts=nonvoid_facts,
        monthly=month_strength("卯", "申"),
    )
    assert moving_weak_clash["moving_clash_status"] == "冲散"

    moving_strong_clash = classify_day_clash(
        branch="卯",
        is_moving=True,
        month="寅",
        day="酉",
        facts=nonvoid_facts,
        monthly=month_strength("卯", "寅"),
    )
    assert moving_strong_clash["moving_clash_status"] == "不散"

    res_hidden = calculate_liuyao_analysis(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=14,
        analysis_minute=30,
        analysis_timezone="Asia/Shanghai",
        gua_code="100000",
        changed_code="100100",
    )
    h0 = res_hidden["liuyao_evidence"]["hidden_spirits"][0]
    assert "flying_status" in h0
    assert h0["flying_status"]["flying_suppresses_hidden"] is False

    table, per_line = compute_shensha(
        day_gan="甲",
        day_branch="子",
        month_branch="寅",
        lines=[
            {"position": 1, "branch": "丑"},
            {"position": 2, "branch": "戌"},
            {"position": 3, "branch": "巳"},
            {"position": 4, "branch": "子"},
            {"position": 5, "branch": "寅"},
            {"position": 6, "branch": "辰"},
        ],
    )
    assert table["tianyi"] == {"branches": ["丑"], "positions": [1]}
    assert table["tianxi"] == {"branches": ["戌"], "positions": [2]}
    assert table["wenchang"] == {"branches": ["巳"], "positions": [3]}
    assert "天医" in per_line[1] and "天喜" in per_line[2] and "文昌" in per_line[3]
