"""Tests for bazi_monthly_timing sampling metadata & intra-month transitions (Issue 2)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.core.requests.bazi_timing import TimingAnalysisRequest
from fatebridge.services.bazi_timing import calculate_dayun_analysis
from fatebridge.services.tool_catalog import get_specs
from fatebridge.utils.birth_input import create_person_info


def test_monthly_timing_sampling_metadata_and_gregorian_liunian_transition() -> None:
    spec = get_specs(["bazi_timing"])[0]
    base_kwargs = {
        "scope": "monthly",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_place": "北京",
        "gender": "male",
        "window_start": "2025-12-10",
        "window_end": "2026-01-20",
    }

    greg_req = TimingAnalysisRequest(**base_kwargs, year_boundary_policy="gregorian")
    greg_canon = execute_with_receipt(spec, greg_req)
    greg_out = deliver_response(greg_canon, spec=spec, request=greg_req)
    spec.output_model.model_validate(greg_out)

    sampling = greg_out["timeline_sampling"]
    assert sampling == {
        "month_boundary": "solar_term_jie",
        "interval_semantics": "half_open_start_inclusive_end_exclusive",
        "sample_rule": "first_valid_local_minute_after_start_term",
        "sample_field": "analysis_datetime",
        "timezone": "Asia/Shanghai",
        "year_boundary_policy": "gregorian",
        "pillar_invariance": "liuyue_pillar_constant_across_interval",
        "point_sampled_layers": ["dayun", "liunian"],
    }

    zi_months = [row for row in greg_out["monthly_timeline"] if row["branch"] == "子"]
    assert len(zi_months) == 1
    zi_transitions = zi_months[0]["intra_month_transitions"]
    assert len(zi_transitions) == 1
    assert zi_transitions[0] == {
        "layer": "liunian",
        "at_start": {"year": 2025, "pillar": "乙巳"},
        "at_end": {"year": 2026, "pillar": "丙午"},
        "boundary": "2026-01-01T00:00:00",
    }
    # Non-transitioning month omits intra_month_transitions
    chou_months = [row for row in greg_out["monthly_timeline"] if row["branch"] == "丑"]
    assert len(chou_months) == 1
    assert "intra_month_transitions" not in chou_months[0]

    # With lichun policy, 丑月 (大雪 -> 小寒) does not cross a liunian boundary
    lichun_req = TimingAnalysisRequest(**base_kwargs, year_boundary_policy="lichun")
    lichun_canon = execute_with_receipt(spec, lichun_req)
    lichun_out = deliver_response(lichun_canon, spec=spec, request=lichun_req)
    assert lichun_out["timeline_sampling"]["year_boundary_policy"] == "lichun"
    for row in lichun_out["monthly_timeline"]:
        assert "intra_month_transitions" not in row

    assert len(json.dumps(greg_out, ensure_ascii=False).encode("utf-8")) <= 10240


def test_monthly_timing_intra_month_dayun_transition_and_before_dayun() -> None:
    person = create_person_info(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_place="北京",
        gender="male",
        use_true_solar_time=True,
    )
    dayun = calculate_dayun_analysis(person, analysis_age=5)
    periods = dayun["dayun_timeline"]
    first_start = datetime.fromisoformat(periods[0]["start"])
    second_start = datetime.fromisoformat(periods[1]["start"])

    spec = get_specs(["bazi_timing"])[0]
    # Window around first_dayun onset (before_dayun -> active dayun)
    before_req = TimingAnalysisRequest(
        scope="monthly",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_place="北京",
        gender="male",
        window_start=(first_start - timedelta(days=40)).date().isoformat(),
        window_end=(first_start + timedelta(days=40)).date().isoformat(),
    )
    before_out = deliver_response(
        execute_with_receipt(spec, before_req), spec=spec, request=before_req
    )
    spec.output_model.model_validate(before_out)
    before_transitions = [
        t
        for row in before_out["monthly_timeline"]
        for t in row.get("intra_month_transitions", [])
        if t["layer"] == "dayun"
    ]
    assert len(before_transitions) == 1
    assert before_transitions[0]["at_start"]["layer"] == "xiaoyun"
    assert before_transitions[0]["at_start"]["status"] == "before_dayun"
    assert before_transitions[0]["at_end"]["layer"] == "dayun"
    assert before_transitions[0]["at_end"]["status"] == "active"
    assert before_transitions[0]["at_end"]["pillar"] == periods[0]["pillar"]

    # Window around period 0 -> period 1 dayun transition
    next_req = TimingAnalysisRequest(
        scope="monthly",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_place="北京",
        gender="male",
        window_start=(second_start - timedelta(days=40)).date().isoformat(),
        window_end=(second_start + timedelta(days=40)).date().isoformat(),
    )
    next_out = deliver_response(
        execute_with_receipt(spec, next_req), spec=spec, request=next_req
    )
    next_transitions = [
        t
        for row in next_out["monthly_timeline"]
        for t in row.get("intra_month_transitions", [])
        if t["layer"] == "dayun"
    ]
    assert len(next_transitions) == 1
    assert next_transitions[0]["at_start"] == {
        "pillar": periods[0]["pillar"],
        "layer": "dayun",
        "status": "active",
    }
    assert next_transitions[0]["at_end"] == {
        "pillar": periods[1]["pillar"],
        "layer": "dayun",
        "status": "active",
    }


def test_monthly_timing_dst_timezone_end_sample_safe() -> None:
    spec = get_specs(["bazi_timing"])[0]
    req = TimingAnalysisRequest(
        scope="monthly",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_timezone="America/New_York",
        use_true_solar_time=False,
        gender="female",
        window_start="2026-03-01",
        window_end="2026-04-15",
    )
    out = deliver_response(execute_with_receipt(spec, req), spec=spec, request=req)
    spec.output_model.model_validate(out)
    assert out["timeline_sampling"]["timezone"] == "America/New_York"
    assert len(out["monthly_timeline"]) >= 2
