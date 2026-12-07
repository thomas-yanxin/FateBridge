"""Tests for Jin Kou Jue decoupling, §7 oracle, 64/64 pattern resolution, and size."""

import json

from fatebridge.core.contracts.jinkou import Jinkou, JinkouCourse
from fatebridge.core.metaphysics.jinkou import build_jinkou_board
from fatebridge.core.metaphysics.jinkou.patterns import structural_patterns
from fatebridge.core.metaphysics.jinkou.year_fate import (
    build_jinkou_year_fate,
    build_natal_course,
)
from fatebridge.core.metaphysics.seed import build_analysis_seed


def test_jinkou_oracle_2024_05_20_1430_and_decoupling() -> None:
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
    # Build directly without passing liuren board
    board = build_jinkou_board(seed, None, di_fen="申", gender="male")
    JinkouCourse.model_validate(board)

    assert board["overview"]["month_general"]["branch"] == "酉"
    assert board["overview"]["di_fen"] == "申"
    assert board["overview"]["use_position"] == "贵神"
    rows = {r["label"]: r for r in board["rows"]}
    assert rows["人元"]["content"] == "壬"
    assert rows["贵神"]["content"] == "申"
    assert rows["贵神"]["shenjiang"] == "白虎"
    assert rows["贵神"]["dun_stem"] == "壬"
    assert rows["将神"]["content"] == "戌"
    assert rows["将神"]["shenjiang"] == "河魁"
    assert rows["地分"]["content"] == "申"
    assert [m["name"] for m in board["motions"]] == ["父母动"]

    # Size budget check (< 20 KB)
    assert len(json.dumps(board, ensure_ascii=False)) < 20480


def test_all_64_patterns_resolved_including_formerly_unresolved_ids() -> None:
    rows = [
        {
            "label": "人元",
            "content": "丁",
            "element": "火",
            "dun_stem": None,
            "xun_kong": False,
            "si_da_kong": False,
        },
        {
            "label": "贵神",
            "content": "巳",
            "element": "火",
            "dun_stem": "己",
            "xun_kong": False,
            "si_da_kong": False,
        },
        {
            "label": "将神",
            "content": "卯",
            "element": "木",
            "dun_stem": "丁",
            "xun_kong": False,
            "si_da_kong": False,
        },
        {
            "label": "地分",
            "content": "亥",
            "element": "水",
            "dun_stem": None,
            "xun_kong": False,
            "si_da_kong": False,
        },
    ]
    res = structural_patterns(
        rows, day_ganzhi="甲子", hour_branch="巳", is_diurnal=True
    )
    assert res["catalog_count"] == 64
    assert res["evaluation_counts"]["unresolved"] == 0
    assert res["unresolved"] == []
    assert res["complete_classical_conformance"] is True
    by_id = {e["id"]: e for e in res["evaluations"]}
    for pid in ("P52", "P53", "P56", "P57", "P58", "P59"):
        assert type(by_id[pid]["matched"]) is bool


def test_jinkou_full_contract_with_natal_and_year_fate_and_sunrise_mode() -> None:
    seed = build_analysis_seed(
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
    board = build_jinkou_board(
        seed,
        None,
        di_fen="申",
        gender="male",
        natal_branch="午",
        natal_branch_source="explicit_birth_year_ganzhi",
        diurnal_mode="sunrise_sunset",
        month_general_mode="true_solar_longitude",
        latitude=39.9042,
    )
    assert board["overview"]["is_diurnal"] is True
    assert board["overview"]["month_general"]["branch"] == "酉"
    natal_course = build_natal_course(
        seed,
        None,
        birth_year_ganzhi="庚午",
        gender="male",
        diurnal_mode="sunrise_sunset",
        month_general_mode="true_solar_longitude",
        latitude=39.9042,
    )
    year_fate = build_jinkou_year_fate(
        seed,
        None,
        birth_year_ganzhi="庚午",
        age=35,
        gender="male",
        diurnal_mode="sunrise_sunset",
        month_general_mode="true_solar_longitude",
        latitude=39.9042,
    )
    full = {**board, "natal_course": natal_course, "year_fate": year_fate}
    Jinkou.model_validate(full)


def test_jinkou_birth_date_mode_stays_within_10kb_and_keeps_diurnal_evidence() -> None:
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.execution_context import ExecutionOptions
    from fatebridge.services.tool_catalog import all_catalog

    jinkou_spec = next(entry for entry in all_catalog() if entry.name == "jinkou")
    jinkou_req = jinkou_spec.request_model.model_validate(
        {
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 4,
            "analysis_hour": 12,
            "analysis_timezone": "Asia/Shanghai",
            "use_true_solar_time": False,
            "di_fen": "you",
            "birth_date": "1990-05-01",
        }
    )
    jinkou_raw = execute_with_receipt(
        jinkou_spec,
        jinkou_req,
        options=ExecutionOptions(as_of="2026-10-22T12:00:00+08:00"),
    )
    jinkou_default = deliver_response(jinkou_raw, spec=jinkou_spec)
    assert len(json.dumps(jinkou_default, ensure_ascii=False).encode("utf-8")) <= 10240
    assert "diurnal_evidence" not in jinkou_default["overview"]
    assert "audit" in jinkou_default["run_metadata"]["omitted_views"]
    Jinkou.model_validate(jinkou_default)
    jinkou_audit = deliver_response(jinkou_raw, spec=jinkou_spec, include=["audit"])
    assert "diurnal_evidence" in jinkou_audit["overview"]
    Jinkou.model_validate(jinkou_audit)


def test_jinkou_english_keys_empty_collections_and_branch_slug_requests() -> None:
    import pytest
    from pydantic import ValidationError

    from fatebridge.application.examples import evidence_views
    from fatebridge.core.requests.sanshi import JinkouAnalysisRequest
    from fatebridge.services.sanshi import calculate_jinkou_analysis
    from fatebridge.services.tool_catalog import all_catalog

    with pytest.raises(ValidationError):
        JinkouAnalysisRequest(
            analysis_year=2026,
            analysis_month=4,
            analysis_day=4,
            analysis_hour=12,
            di_fen="酉",  # type: ignore[arg-type]
        )
    with pytest.raises(ValidationError):
        JinkouAnalysisRequest(
            analysis_year=2026,
            analysis_month=4,
            analysis_day=4,
            analysis_hour=12,
            natal_branch="午",  # type: ignore[arg-type]
        )
    from fatebridge.utils.errors import ParameterError

    with pytest.raises(ParameterError, match="di_fen"):
        calculate_jinkou_analysis(
            analysis_year=2026,
            analysis_month=4,
            analysis_day=4,
            analysis_hour=12,
            analysis_timezone="Asia/Shanghai",
            di_fen="酉",  # type: ignore[arg-type]
        )

    req = JinkouAnalysisRequest(
        analysis_year=2026,
        analysis_month=4,
        analysis_day=4,
        analysis_hour=12,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
        di_fen="you",
    )
    res = calculate_jinkou_analysis(**req.service_inputs())
    jk = res
    Jinkou.model_validate(jk)
    assert set(jk["internal_strength"]["powers"]) == {
        "human",
        "god",
        "general",
        "ground",
    }
    assert set(jk["branch_stars"]["input_branches"]) == {"god", "general", "ground"}
    assert jk["natal_course"]["course"] == {}
    assert jk["year_fate"]["course"] == {}
    for row in jk["branch_breaks"]["rows"]:
        assert isinstance(row["source_written_pair"], list)
    assert isinstance(jk["stem_relations"]["pair_facts"]["canonical_stem_pair"], list)

    jinkou_spec = next(entry for entry in all_catalog() if entry.name == "jinkou")
    views = evidence_views(jinkou_spec) or {}
    assert not any(k.startswith("liuren_") for k in views)


def test_jinkou_contract_rejects_tampered_facts() -> None:
    import copy

    import pytest
    from pydantic import ValidationError

    from fatebridge.core.requests.sanshi import JinkouAnalysisRequest
    from fatebridge.services.sanshi import calculate_jinkou_analysis

    req = JinkouAnalysisRequest(
        analysis_year=2026,
        analysis_month=4,
        analysis_day=4,
        analysis_hour=12,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
        di_fen="you",
    )
    baseline = calculate_jinkou_analysis(**req.service_inputs())
    Jinkou.model_validate(baseline)

    bad_power = copy.deepcopy(baseline)
    bad_power["internal_strength"]["powers"]["extra_seat"] = "旺"
    with pytest.raises(ValidationError):
        Jinkou.model_validate(bad_power)

    bad_breaks = copy.deepcopy(baseline)
    bad_breaks["branch_breaks"]["rows"][0]["source_pair_present"] = not bool(
        bad_breaks["branch_breaks"]["rows"][0]["source_pair_present"]
    )
    with pytest.raises(ValidationError):
        Jinkou.model_validate(bad_breaks)

    bad_pattern = copy.deepcopy(baseline)
    bad_pattern["patterns"]["evaluations"][0]["matched"] = not bool(
        bad_pattern["patterns"]["evaluations"][0]["matched"]
    )
    with pytest.raises(ValidationError):
        Jinkou.model_validate(bad_pattern)
