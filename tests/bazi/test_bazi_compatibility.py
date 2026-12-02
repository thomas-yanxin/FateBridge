"""Tests for BaZi unknown-hour compatibility and source comparison contracts."""

from __future__ import annotations

from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.core.requests.bazi import BaziSourceCompareRequest
from fatebridge.core.requests.compatibility import TwoPersonCompatibilityRequest
from fatebridge.services.tool_catalog import get_specs
from tests.support.budget import DEFAULT_PAYLOAD_BUDGET_BYTES, compact_json_bytes


def test_bazi_compatibility_unknown_hour_invariance_and_no_20pct_cutoff() -> None:
    specs = {s.name: s for s in get_specs(["bazi_compatibility"])}
    req = TwoPersonCompatibilityRequest(
        person1_birth_year=1990,
        person1_birth_month=5,
        person1_birth_day=15,
        person1_birth_time_unknown=True,
        person1_birth_timezone="Asia/Shanghai",
        person1_gender="male",
        person2_birth_year=1992,
        person2_birth_month=3,
        person2_birth_day=2,
        person2_birth_hour=8,
        person2_birth_minute=30,
        person2_birth_timezone="Asia/Shanghai",
        person2_gender="female",
    )
    out = deliver_response(
        execute_with_receipt(
            specs["bazi_compatibility"],
            req,
            options=ExecutionOptions(as_of="2026-10-12T02:00:00Z"),
        ),
        spec=specs["bazi_compatibility"],
        request=req,
    )
    assert compact_json_bytes(out) <= DEFAULT_PAYLOAD_BUDGET_BYTES
    # 1990-05-15 year pillar is invariant (庚午), so nayin is settled.
    assert out["nayin_comparison"]["person1_year_nayin"] == "路旁土"
    assert "status" not in out["nayin_comparison"]

    # Day pillar varies (庚辰 vs 辛巳), so non-invariant day synergy stays unset/qualified.
    synergy = out["day_pillar_synergy"]
    assert synergy["status"] == "boundary_ambiguous"
    assert synergy["person1_day_pillar"] is None
    assert len(synergy["candidates"]) == 2

    # Engineering 20% complementarity cutoff must not appear as settled default core.
    elem_comp = out["element_complementarity"]
    assert elem_comp["basis"] == "element_distribution_without_20pct_engineering_cutoff"
    assert "person1_lacks_filled_by_person2" not in elem_comp
    assert "person2_lacks_filled_by_person1" not in elem_comp


def test_bazi_compatibility_lichun_year_sensitivity_in_nayin() -> None:
    specs = {s.name: s for s in get_specs(["bazi_compatibility"])}
    # 2000-02-04 spans 己卯 (城头土/earth) -> 庚辰 (白蜡金/metal) across 立春.
    req = TwoPersonCompatibilityRequest(
        person1_birth_year=2000,
        person1_birth_month=2,
        person1_birth_day=4,
        person1_birth_time_unknown=True,
        person1_birth_timezone="Asia/Shanghai",
        person1_gender="male",
        person2_birth_year=1992,
        person2_birth_month=3,
        person2_birth_day=2,
        person2_birth_hour=8,
        person2_birth_minute=30,
        person2_birth_timezone="Asia/Shanghai",
        person2_gender="female",
    )
    out = deliver_response(
        execute_with_receipt(
            specs["bazi_compatibility"],
            req,
            options=ExecutionOptions(as_of="2026-10-12T02:00:00Z"),
        ),
        spec=specs["bazi_compatibility"],
        request=req,
    )
    nayin = out["nayin_comparison"]
    assert nayin["status"] == "boundary_ambiguous"
    assert nayin["person1_year_nayin"] is None
    assert nayin["person1_nayin_element"] is None
    assert nayin["relation"] is None
    assert [c["person1_year_pillar"] for c in nayin["candidates"]] == ["己卯", "庚辰"]


def test_bazi_source_comparison_explicitly_labels_engineering_strength_model() -> None:
    specs = {s.name: s for s in get_specs(["bazi_source_comparison"])}
    req = BaziSourceCompareRequest(
        year_pillar="壬申",
        month_pillar="戊申",
        day_pillar="癸巳",
        hour_pillar="己未",
    )
    out = deliver_response(
        execute_with_receipt(
            specs["bazi_source_comparison"],
            req,
            options=ExecutionOptions(as_of="2026-10-12T02:00:00Z"),
        ),
        spec=specs["bazi_source_comparison"],
        request=req,
    )
    curr = out["current_calculation"]
    comp = out["source_comparison"]
    assert (
        curr["strength_model_basis"] == "engineering_weights_not_unique_classical_rule"
    )
    assert curr["strength_model"]["model"] == "bazi_engineering_strength_v1"
    assert (
        curr["strength_model"]["basis"]
        == "engineering_weights_not_unique_classical_rule"
    )
    assert comp["strength_model"] == "bazi_engineering_strength_v1"
    assert (
        comp["strength_model_basis"] == "engineering_weights_not_unique_classical_rule"
    )
