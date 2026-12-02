"""Tests for BaZi timing boundary handling and unknown-hour qualification."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from fatebridge.analysis.bazi_timing_effects import BaziTimingEffectsAnalysis
from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.core.bazi.calendar import BaZiCalendar
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.core.requests.bazi_timing import TimingAnalysisRequest
from fatebridge.services.tool_catalog import get_specs
from tests.support.budget import DEFAULT_PAYLOAD_BUDGET_BYTES, compact_json_bytes


def test_dayun_lichun_day_unknown_hour_uses_each_endpoint_month_pillar() -> None:
    tz = ZoneInfo("Asia/Shanghai")
    noon_dt = datetime(2003, 2, 4, 12, 0, tzinfo=tz)
    natal_noon = BaZiCalendar.get_four_pillars(noon_dt)
    natal_three = {k: v for k, v in natal_noon.items() if k != "hour"}
    analysis_dt = datetime(2026, 10, 12, 10, 0, tzinfo=tz)

    # Prior to 立春 (~14:05 CST on 2003-02-04), month pillar is 癸丑; after, 甲寅.
    # analyze_dayun_effects must pass early/late endpoint month pillars to tl_early/tl_late.
    res = BaziTimingEffectsAnalysis.analyze_dayun_effects(
        natal_three,
        noon_dt,
        gender="male",
        analysis_age=23,
        timezone_name="Asia/Shanghai",
        analysis_moment=analysis_dt,
    )
    assert res["status"] == "dayun_boundary_uncertain"
    assert res["first_dayun"] is None
    assert [c["dayun_pillar"] for c in res["candidates"]] == ["丙辰", "辛亥"]


def test_bazi_timing_lichun_unknown_hour_dayun_endpoints_differ() -> None:
    specs = {s.name: s for s in get_specs(["bazi_timing"])}
    req = TimingAnalysisRequest(
        birth_year=2003,
        birth_month=2,
        birth_day=4,
        birth_time_unknown=True,
        birth_timezone="Asia/Shanghai",
        birth_place="北京",
        gender="male",
        analysis_year=2026,
        analysis_month=10,
        analysis_day=12,
    )
    out = deliver_response(
        execute_with_receipt(
            specs["bazi_timing"],
            req,
            options=ExecutionOptions(as_of="2026-10-12T02:00:00Z"),
        ),
        spec=specs["bazi_timing"],
        request=req,
    )
    assert compact_json_bytes(out) <= DEFAULT_PAYLOAD_BUDGET_BYTES
    dayun = out["dayun"]
    assert dayun["status"] == "dayun_boundary_uncertain"
    assert dayun["first_dayun"] is None
    assert [c["dayun_pillar"] for c in dayun["candidates"]] == ["丙辰", "辛亥"]


def test_day_sensitive_timing_relations_and_shensha_are_qualified() -> None:
    tz = ZoneInfo("Asia/Shanghai")
    natal = BaZiCalendar.get_four_pillars(datetime(1990, 5, 15, 12, 0, tzinfo=tz))
    early = BaZiCalendar.get_four_pillars(datetime(1990, 5, 15, 0, 0, tzinfo=tz))
    late = BaZiCalendar.get_four_pillars(datetime(1990, 5, 15, 23, 30, tzinfo=tz))
    cands = [early, natal, late]

    ln = BaziTimingEffectsAnalysis.analyze_liunian_effects(
        natal,
        2026,
        boundary_sensitive_pillars=["day"],
        candidate_pillars=cands,
    )["liunian_info"]
    assert ln["status"] == "boundary_ambiguous"
    assert ln["stem_ten_god"] is None
    assert ln["ten_god_status"] == "boundary_ambiguous"
    assert len(ln["ten_god_candidates"]) == 2
    assert all(r["boundary_sensitive"] is False for r in ln["natal_relations"])

    ly = BaziTimingEffectsAnalysis.analyze_liuyue_effects(
        natal,
        2026,
        10,
        boundary_sensitive_pillars=["day"],
        candidate_pillars=cands,
    )["detailed_analysis"]
    assert ly["status"] == "boundary_ambiguous"
    assert ly["shishen_analysis"]["stem_relation"] is None
    assert ly["shishen_analysis"]["ten_god_status"] == "boundary_ambiguous"

    lr = BaziTimingEffectsAnalysis.analyze_liuri_effects(
        natal,
        datetime(2026, 10, 12, 12, 0, tzinfo=tz),
        boundary_sensitive_pillars=["day"],
        candidate_pillars=cands,
    )["detailed_analysis"]
    assert lr["status"] == "boundary_ambiguous"
    assert lr["shishen_analysis"]["stem_relation"] is None
    tianyi = [s for s in lr["shensha"] if s["name"] == "tianyi_noble"]
    assert tianyi and tianyi[0]["boundary_sensitive"] is True
    assert tianyi[0]["status"] == "boundary_ambiguous"

    ls = BaziTimingEffectsAnalysis.analyze_liushi_effects(
        natal,
        datetime(2026, 10, 12, 10, 0, tzinfo=tz),
        boundary_sensitive_pillars=["day"],
        candidate_pillars=cands,
    )["detailed_analysis"]
    assert ls["status"] == "boundary_ambiguous"
    assert ls["shishen_analysis"]["stem_relation"] is None
    assert ls["shishen_analysis"]["ten_god_status"] == "boundary_ambiguous"
