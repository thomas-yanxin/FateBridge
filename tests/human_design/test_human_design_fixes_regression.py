"""Regression tests for Human Design typed partner discovery, composite/transit labels, and 6th-line cycle phases."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fatebridge.application.description import describe_brief_spec
from fatebridge.core.human_design.cycles import cycle_summary
from fatebridge.core.human_design.mechanics import composite_bodygraph, transit_overlay
from fatebridge.core.requests.human_design import HumanDesignRequest
from fatebridge.services.human_design import calculate_human_design
from fatebridge.services.tool_catalog import all_catalog


def test_human_design_partner_typed_discovery_and_validation() -> None:
    hd_spec = next(s for s in all_catalog() if s.name == "human_design")
    brief = describe_brief_spec(hd_spec)
    assert "HumanDesignPartner" in brief["input_models"]
    assert "birth_year*:int" in brief["input_models"]["HumanDesignPartner"]

    req = HumanDesignRequest.model_validate(
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 14,
            "birth_minute": 30,
            "birth_timezone": "Asia/Shanghai",
            "partner": {
                "birth_year": 1992,
                "birth_month": 8,
                "birth_day": 20,
                "birth_hour": 9,
                "birth_place": "北京",
            },
        }
    )
    assert req.partner is not None
    assert req.partner.birth_timezone == "Asia/Shanghai"

    with pytest.raises(ValidationError):
        HumanDesignRequest.model_validate(
            {
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 14,
                "birth_timezone": "Asia/Shanghai",
                "partner": {
                    "birth_year": 1992,
                    "birth_month": 8,
                    "birth_day": 20,
                    "birth_hour": 9,
                },
            }
        )


def test_composite_and_transit_do_not_reuse_personality_design_labels() -> None:
    res = calculate_human_design(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        analysis_datetime="2026-06-01T00:00:00Z",
        partner={
            "birth_year": 1992,
            "birth_month": 8,
            "birth_day": 20,
            "birth_hour": 9,
            "birth_minute": 15,
            "birth_timezone": "Asia/Shanghai",
        },
    )
    comp_bg = res["composite"]["composite_bodygraph"]
    for ch in comp_bg["channels"]:
        assert "personality_complete" not in ch
        assert "design_complete" not in ch
        assert "mixed_only" not in ch
        assert "person_a_complete" in ch and "person_b_complete" in ch
        assert ch["connection_type"] in {
            "companionship",
            "dominance_person_a",
            "dominance_person_b",
            "compromise_person_a",
            "compromise_person_b",
            "electromagnetic",
        }
    for sources in comp_bg["gate_sources"].values():
        assert set(sources) <= {"person_a", "person_b"}

    # Direct transit_overlay check
    overlay = transit_overlay(res, {"sun": {"longitude": 70.0}})
    assert "combined_type" in overlay and "combined_authority" in overlay


def test_sixth_line_phase_wired_from_saturn_and_chiron_contacts() -> None:
    # Live pre-Saturn return (1990-05-15 at 2015-01-01, 6/2 profile) -> pre_saturn_return
    pre_saturn = calculate_human_design(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        cycle_reference_datetime="2015-01-01T00:00:00Z",
    )
    assert pre_saturn["profile"] == "6/2"
    assert pre_saturn["cycle_summary"]["sixth_line"]["phase_status"] == "resolved"
    assert (
        pre_saturn["cycle_summary"]["sixth_line"]["current_phase"]
        == "pre_saturn_return"
    )

    # All 3 resolved phases + 2 retrograde transition windows + non-6th profile
    def _ctx(sat_rel: str | None, chi_rel: str | None) -> dict[str, object]:
        return {
            "status": "computed_finite_search",
            "reference_utc": "2030-01-01T00:00:00+00:00",
            "bodies": [
                {
                    "body": "saturn",
                    "status": "sampled_search_completed",
                    "reference_relation": sat_rel,
                    "contacts": [],
                },
                {
                    "body": "chiron",
                    "status": "sampled_search_completed" if chi_rel else "unavailable",
                    "reference_relation": chi_rel,
                    "contacts": [],
                },
            ],
        }

    assert (
        cycle_summary(
            _ctx("after_last_observed_contact", "before_first_observed_contact"), "6/2"
        )["sixth_line"]["current_phase"]
        == "saturn_to_chiron"
    )
    assert (
        cycle_summary(
            _ctx("after_last_observed_contact", "after_last_observed_contact"), "3/6"
        )["sixth_line"]["current_phase"]
        == "post_chiron_return"
    )
    assert (
        cycle_summary(
            _ctx("between_observed_contacts", "before_first_observed_contact"), "4/6"
        )["sixth_line"]["current_phase"]
        == "saturn_return_transition"
    )
    assert (
        cycle_summary(
            _ctx("after_last_observed_contact", "between_observed_contacts"), "6/3"
        )["sixth_line"]["current_phase"]
        == "chiron_return_transition"
    )
    assert (
        cycle_summary(
            _ctx("after_last_observed_contact", "after_last_observed_contact"), "1/3"
        )["sixth_line"]["phase_status"]
        == "not_applicable_no_sixth_profile_line"
    )
