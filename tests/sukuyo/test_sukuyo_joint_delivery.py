"""Delivery controls frozen before v81 production edits; no new calendar oracle."""

from copy import deepcopy

import pytest

from fatebridge.core.sukuyo.calendar import calendar_mansion
from fatebridge.core.sukuyo.sanjiu import candidate_relation_analysis
from fatebridge.services.sukuyo import calculate_sukuyo_compatibility


@pytest.fixture(scope="module")
def hinoo():
    return calendar_mansion(
        "1341-05-24",
        zone="+09:00",
        calendar_basis="japanese_naoj_historical_utc09",
        calendar_profile="hinoo_t1299_host27",
        calendar_day_part="first_half",
    )


def test_null_half_is_not_invented_from_model_independent_support(hinoo) -> None:
    resolved = deepcopy(hinoo)
    resolved["calendar_day_part"] = "second_half"
    resolved["natal_su27"] = "毕"
    other = deepcopy(resolved)
    other["calendar_date"] = "1341-05-25"
    other["calendar_day_part"] = None
    other["profile_calculation"]["short_month_assignment"] = {}
    analysis = candidate_relation_analysis(resolved, other)
    supports = analysis["shared_reconstruction_analysis"]["resolved_support"]
    assert len(supports) == 2
    for support in supports:
        assert support["person2"]["calendar_date"] == "1341-05-25"
        assert support["person2"]["calendar_day_part"] is None
        assert support["person2"]["natal_su27"] == "毕"


def test_service_uses_state_specific_contract_and_resolved_support() -> None:
    result = calculate_sukuyo_compatibility(
        person1_birth_year=1341,
        person1_birth_month=5,
        person1_birth_day=24,
        person1_birth_timezone="+09:00",
        person2_birth_year=1341,
        person2_birth_month=5,
        person2_birth_day=24,
        person2_birth_timezone="+09:00",
        calendar_basis="japanese_naoj_historical_utc09",
        calendar_profile="hinoo_t1299_host27",
        person1_calendar_day_part="second_half",
        person2_calendar_day_part="second_half",
    )
    assert "rulesets" not in result and "interpretation_contract" not in result
    supports = result["candidate_relation_analysis"]["shared_reconstruction_analysis"][
        "resolved_support"
    ]
    assert len(supports) == 2
    assert any(
        item["reconstruction_id"] == "adjacent_month_short_day_assignment"
        for item in supports
    )
    assert (
        result["pair"] == "命" and result["candidate_relation_analysis"]["rows"] == []
    )
