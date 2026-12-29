"""Cross-tradition unit tests for explicit unknown birth time (birth_time_unknown=True)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.core.contracts.astro import AstrologyChartOutput
from fatebridge.core.contracts.human_design import HumanDesignOutput
from fatebridge.core.contracts.jyotish import VedicChartOutput
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.core.requests.astrology import AstroChartRequest, AstroNatalChartRequest
from fatebridge.core.requests.bazi_timing import TimingAnalysisRequest
from fatebridge.core.requests.human_design import HumanDesignRequest
from fatebridge.core.requests.jyotish import VedicChartRequest
from fatebridge.services.astrology import calculate_core_chart_analysis
from fatebridge.services.human_design import calculate_human_design
from fatebridge.services.jyotish import calculate_vedic_chart
from fatebridge.services.tool_catalog import get_specs


@pytest.mark.parametrize(
    "model_cls,base_kwargs",
    [
        (
            TimingAnalysisRequest,
            {
                "scope": "luck_cycles",
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "gender": "male",
                "birth_timezone": "Asia/Shanghai",
            },
        ),
        (
            TimingAnalysisRequest,
            {
                "scope": "yearly",
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "gender": "male",
                "birth_timezone": "Asia/Shanghai",
            },
        ),
        (
            TimingAnalysisRequest,
            {
                "scope": "daily",
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "gender": "male",
                "birth_timezone": "Asia/Shanghai",
            },
        ),
        (
            AstroChartRequest,
            {
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_place": "上海",
            },
        ),
        (
            AstroNatalChartRequest,
            {
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_place": "上海",
            },
        ),
        (
            VedicChartRequest,
            {
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_timezone": "Asia/Kolkata",
            },
        ),
        (
            HumanDesignRequest,
            {
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_timezone": "Asia/Shanghai",
            },
        ),
    ],
)
def test_unknown_birth_time_request_guards_across_traditions(
    model_cls, base_kwargs: dict[str, object]
) -> None:
    with pytest.raises(ValidationError) as missing_err:
        model_cls(**base_kwargs)
    assert missing_err.value.errors()[0]["type"] == "missing_birth_hour"

    with pytest.raises(ValidationError) as conflict_hour:
        model_cls(**base_kwargs, birth_hour=10, birth_time_unknown=True)
    assert conflict_hour.value.errors()[0]["type"] == "conflicting_unknown_birth_time"

    with pytest.raises(ValidationError) as conflict_min:
        model_cls(**base_kwargs, birth_minute=30, birth_time_unknown=True)
    assert conflict_min.value.errors()[0]["type"] == "conflicting_unknown_birth_time"

    if "birth_second" in model_cls.model_fields:
        with pytest.raises(ValidationError) as conflict_sec:
            model_cls(**base_kwargs, birth_second=0, birth_time_unknown=True)
        assert conflict_sec.value.errors()[0]["type"] in {
            "conflicting_unknown_birth_time",
            "birth_second_requires_minute",
        }

    if "birth_time_uncertainty_minutes" in model_cls.model_fields:
        with pytest.raises(ValidationError) as conflict_unc:
            model_cls(
                **base_kwargs,
                birth_time_unknown=True,
                birth_time_uncertainty_minutes=15,
            )
        assert (
            conflict_unc.value.errors()[0]["type"]
            == "conflicting_uncertainty_with_unknown_birth_time"
        )


def test_bazi_luck_yearly_daily_unknown_time_parity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    specs = {s.name: s for s in get_specs(["bazi_timing"])}
    bazi_timing_spec = specs["bazi_timing"]
    opts = ExecutionOptions(as_of="2026-04-06T09:30:00+08:00")

    # 1) Non-solar-term date (1990-05-15, day boundary ambiguous at 23:00)
    dayun_req = TimingAnalysisRequest(
        scope="luck_cycles",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_time_unknown=True,
        birth_timezone="Asia/Shanghai",
        gender="male",
        analysis_year=2026,
        analysis_month=4,
        analysis_day=6,
    )
    dayun_raw = execute_with_receipt(bazi_timing_spec, dayun_req, options=opts)
    dayun_out = deliver_response(dayun_raw, spec=bazi_timing_spec, request=dayun_req)
    bazi_timing_spec.output_model.model_validate(
        dayun_raw, context={"full_result": True}
    )
    assert dayun_raw["status"] == "partial"
    assert dayun_out["status"] == "partial"
    assert dayun_out["dayun"]["start"] is None
    assert dayun_out["dayun"]["end"] is None
    assert dayun_out["dayun"]["child_limit"] is None
    assert dayun_out["dayun"]["start_age_precise"] is None
    assert dayun_out["dayun_boundary_ranges"]
    p1 = dayun_out["dayun_boundary_ranges"][0]
    assert p1["earliest_start_at"] < p1["latest_start_at"]
    assert "hour_pillar" in dayun_out["unavailable_fields"]
    assert "dayun.start" in dayun_out["unavailable_fields"]
    assert dayun_out["coverage"]["mode"] == "three_pillars_hour_unknown"

    # 2) Solar-term crossing day (2003-02-04 立春) samples pre-term & post-term boundaries
    lichun_req = TimingAnalysisRequest(
        scope="luck_cycles",
        birth_year=2003,
        birth_month=2,
        birth_day=4,
        birth_time_unknown=True,
        birth_timezone="Asia/Shanghai",
        gender="male",
        analysis_year=2026,
        analysis_month=4,
        analysis_day=6,
    )
    lichun_raw = execute_with_receipt(bazi_timing_spec, lichun_req, options=opts)
    assert lichun_raw["status"] == "partial"
    assert "dayun_timeline" in lichun_raw["unavailable_fields"]
    assert "dayun_timeline" not in lichun_raw
    directions = {r["direction"] for r in lichun_raw["dayun_boundary_ranges"]}
    assert directions == {"forward", "backward"}

    # 3) bazi_timing (scope="yearly") unknown time
    yearly_req = TimingAnalysisRequest(
        scope="yearly",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_time_unknown=True,
        birth_timezone="Asia/Shanghai",
        gender="male",
        analysis_year=2026,
        window_start="2025-01-01",
        window_end="2027-12-31",
    )
    yearly_raw = execute_with_receipt(bazi_timing_spec, yearly_req, options=opts)
    bazi_timing_spec.output_model.model_validate(
        yearly_raw, context={"full_result": True}
    )
    assert yearly_raw["status"] == "partial"
    assert yearly_raw["coverage"]["mode"] == "three_pillars_hour_unknown"
    assert "hour_pillar_interactions" in yearly_raw["unavailable_fields"]
    assert yearly_raw["liunian"]["ten_god_status"] == "boundary_ambiguous"
    assert yearly_raw["liunian"]["stem_ten_god"] is None
    assert len(yearly_raw["liunian"]["ten_god_candidates"]) == 2
    assert all(
        rel.get("with_pillar") != "hour"
        for rel in yearly_raw["liunian"]["natal_relations"]
    )
    assert len(yearly_raw["yearly_timeline"]) >= 2

    # 4) bazi_timing (scope="daily") unknown time
    daily_req = TimingAnalysisRequest(
        scope="daily",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_time_unknown=True,
        birth_timezone="Asia/Shanghai",
        gender="male",
        analysis_year=2026,
        analysis_month=4,
        analysis_day=6,
        window_start="2026-04-06",
        window_end="2026-04-08",
    )
    daily_raw = execute_with_receipt(bazi_timing_spec, daily_req, options=opts)
    bazi_timing_spec.output_model.model_validate(
        daily_raw, context={"full_result": True}
    )
    assert daily_raw["status"] == "partial"
    assert daily_raw["coverage"]["mode"] == "three_pillars_hour_unknown"
    assert "hour_pillar_interactions" in daily_raw["unavailable_fields"]
    assert daily_raw["liuri"]["ten_god_status"] == "boundary_ambiguous"
    assert daily_raw["liuri"]["stem_ten_god"] is None
    assert len(daily_raw["liuri"]["ten_god_candidates"]) == 2
    assert len(daily_raw["daily_timeline"]) >= 3


def test_astrology_chart_unknown_birth_time_strict_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    spec = get_specs(["astrology_chart"])[0]
    # 2024-03-11 in Asia/Shanghai: Moon crosses 0 deg Aries (354.7 -> 9.9)
    req = AstroNatalChartRequest(
        birth_year=2024,
        birth_month=3,
        birth_day=11,
        birth_time_unknown=True,
        birth_place="上海",
    )
    raw = execute_with_receipt(spec, req, options=ExecutionOptions())
    delivered = deliver_response(raw, spec=spec, request=req)
    AstrologyChartOutput.model_validate(raw, context={"full_result": True})
    AstrologyChartOutput.model_validate(delivered)

    assert raw["status"] == "partial"
    assert raw["angles"] is None
    assert raw["houses"] is None
    assert "angles" in raw["unavailable_fields"]
    assert "houses" in raw["unavailable_fields"]
    assert "ascendant" in raw["unavailable_fields"]
    assert "midheaven" in raw["unavailable_fields"]
    assert "12:00" not in raw["person_info"]["birth_datetime"]

    by_id = {p["id"]: p for p in raw["planets"]}
    assert by_id["sun"]["longitude"] is None
    assert by_id["sun"]["house"] is None
    assert by_id["sun"]["sign_invariant"] is True
    assert by_id["sun"]["sign"] == "pisces"
    assert by_id["sun"]["longitude_range"]["span_degrees"] > 0.5

    assert by_id["moon"]["longitude"] is None
    assert by_id["moon"]["sign_invariant"] is False
    assert by_id["moon"]["sign"] is None
    assert by_id["moon"]["sign_candidates"] == ["pisces", "aries"]
    assert by_id["moon"]["longitude_range"]["span_degrees"] > 10.0

    # Aspects: invariant aspects stay in aspects, time-varying Moon aspects marked in time_sensitive_aspects
    assert all(a["invariant"] is True for a in raw["aspects"])
    assert isinstance(raw["time_sensitive_aspects"], list)
    assert all(a["invariant"] is False for a in raw["time_sensitive_aspects"])

    # Direct service call also succeeds
    direct = calculate_core_chart_analysis(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_time_unknown=True,
        birth_longitude=121.47,
        birth_latitude=31.23,
        birth_timezone="Asia/Shanghai",
    )
    assert direct["status"] == "partial"
    assert direct["angles"] is None
    assert direct["houses"] is None


def test_vedic_chart_unknown_birth_time_strict_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    spec = get_specs(["vedic_chart"])[0]
    req = VedicChartRequest(
        birth_year=2024,
        birth_month=3,
        birth_day=10,
        birth_time_unknown=True,
        birth_timezone="Asia/Kolkata",
        birth_place="New Delhi",
    )
    raw = execute_with_receipt(spec, req, options=ExecutionOptions())
    delivered = deliver_response(raw, spec=spec, request=req)
    VedicChartOutput.model_validate(raw, context={"full_result": True})
    VedicChartOutput.model_validate(delivered)

    assert raw["status"] == "partial"
    assert raw["houses"] is None
    assert raw["bhava_chalit"] is None
    assert raw["rising_nakshatra"] is None
    assert raw["charts"]["d1"]["houses"] is None
    assert raw["charts"]["d1"]["ascendant"] is None
    assert raw["charts"].get("d9") is None
    assert "houses" in raw["unavailable_fields"]
    assert "bhava_chalit" in raw["unavailable_fields"]
    assert "divisional_charts" in raw["unavailable_fields"]
    assert len(raw["moon_nakshatra_candidates"]) >= 2
    assert raw["moon_nakshatra_invariant"] is False
    assert raw["moon_nakshatra"] is None

    by_id = {p["id"]: p for p in raw["planets"]}
    assert by_id["sun"]["rashi_invariant"] is True
    assert by_id["sun"]["sign"] is not None
    assert "rashi_invariant" in by_id["moon"]

    # Day where Moon stays in one nakshatra (test invariance flag can be True)
    stable = calculate_vedic_chart(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_time_unknown=True,
        birth_timezone="Asia/Shanghai",
    )
    assert stable["status"] == "partial"
    assert isinstance(stable["moon_nakshatra_invariant"], bool)
    assert len(stable["moon_nakshatra_candidates"]) >= 1


def test_human_design_unknown_birth_time_strict_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    spec = get_specs(["human_design"])[0]
    req = HumanDesignRequest(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_time_unknown=True,
        birth_timezone="Asia/Shanghai",
    )
    raw = execute_with_receipt(spec, req, options=ExecutionOptions())
    delivered = deliver_response(raw, spec=spec, request=req)
    HumanDesignOutput.model_validate(raw, context={"full_result": True})
    HumanDesignOutput.model_validate(delivered)

    assert raw["status"] == "partial"
    assert raw["sample_count"] >= 49
    assert raw["sampling_policy"] == "civil_day_30m_adaptive_bisect_plus_235959"
    assert raw["activations"] is None
    assert raw["variables"] is None
    assert raw["birth_utc"] is None
    assert raw["design_utc"] is None
    assert isinstance(raw["invariant_gates"], list)
    assert len(raw["invariant_gates"]) > 0
    assert isinstance(raw["invariant_channels"], list)
    assert isinstance(raw["invariant_centers"], dict)
    assert len(raw["type_candidates"]) >= 1
    assert len(raw["authority_candidates"]) >= 1
    assert len(raw["profile_candidates"]) >= 1
    assert "variables" in raw["unavailable_fields"]
    assert "activations" in raw["unavailable_fields"]

    # Compare against explicit 00:00 and 23:59 charts: every invariant gate must appear in both
    c0 = calculate_human_design(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=0,
        birth_timezone="Asia/Shanghai",
    )
    c23 = calculate_human_design(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=23,
        birth_minute=59,
        birth_timezone="Asia/Shanghai",
    )
    assert set(raw["invariant_gates"]) <= set(c0["bodygraph"]["activated_gates"])
    assert set(raw["invariant_gates"]) <= set(c23["bodygraph"]["activated_gates"])
    assert c0["bodygraph"]["type"] in raw["type_candidates"]
    assert c23["bodygraph"]["type"] in raw["type_candidates"]
    assert c0["profile"] in raw["profile_candidates"]
    assert c23["profile"] in raw["profile_candidates"]


def test_vedic_and_astro_unknown_birth_time_on_midnight_dst_and_fallback() -> None:
    # 2018-11-04 America/Sao_Paulo skips 00:00 -> 01:00 (midnight spring-forward gap).
    vedic_gap = calculate_vedic_chart(
        birth_year=2018,
        birth_month=11,
        birth_day=4,
        birth_time_unknown=True,
        birth_timezone="America/Sao_Paulo",
    )
    assert vedic_gap["status"] == "partial"
    assert len(vedic_gap["evaluated_instants"]) == 13
    assert vedic_gap["evaluated_instants"][0].startswith("2018-11-04T01:00:00")

    # 2024-11-03 America/New_York repeats 01:00-02:00; 2h HD probes hit 01:00? (odd hours) vs 00:00..22:00.
    # Test resolve_civil_day_probes directly for fold=0 and fold=1 preservation.
    from fatebridge.utils.civil_clock import resolve_civil_day_probes

    fold_probes = resolve_civil_day_probes(
        2024, 11, 3, "America/New_York", [(1, 30, 0)]
    )
    assert [dt.utcoffset().total_seconds() for _, dt in fold_probes] == [
        -14400.0,
        -18000.0,
    ]
