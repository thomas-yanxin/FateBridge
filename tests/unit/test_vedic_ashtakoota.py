"""Unit tests for Vedic Ashtakoota (vedic_compatibility) engine, request, and service."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fatebridge.core.contracts.compatibility_extended import VedicCompatibilityOutput
from fatebridge.core.jyotish.ashtakoota import (
    compute_ashtakoota,
    evaluate_manglik_from_houses,
    moon_lunar_state,
)
from fatebridge.core.requests.compatibility import VedicCompatibilityRequest
from fatebridge.services.compatibility import calculate_vedic_compatibility


def test_ashtakoota_identical_nakshatra_and_pada_nadi_dosha_without_cancellation() -> (
    None
):
    # Both Moon at 1° Aries (Ashwini pada 1, Aries, Ketu lord / Mars rashi lord)
    s1 = moon_lunar_state(1.0)
    s2 = moon_lunar_state(2.0)
    res = compute_ashtakoota(
        s1,
        s2,
        person1_gender="male",
        person2_gender="female",
        manglik_dosha="unavailable_unknown_birth_time",
    )
    assert res["kootas"]["varna"]["points"] == 1.0
    assert res["kootas"]["vashya"]["points"] == 2.0
    assert res["kootas"]["tara"]["points"] == 3.0
    assert res["kootas"]["yoni"]["points"] == 4.0
    assert res["kootas"]["graha_maitri"]["points"] == 5.0
    assert res["kootas"]["gana"]["points"] == 6.0
    assert res["kootas"]["bhakoot"]["points"] == 7.0
    assert res["kootas"]["nadi"]["points"] == 0.0
    assert res["koota_points_total"] == 28.0
    assert res["doshas"]["nadi_dosha"] is True
    assert res["doshas"]["bhakoot_dosha"] is False
    assert res["parihara_cancellations"] == []


def test_ashtakoota_parihara_cancellations_nadi_bhakoot_manglik() -> None:
    # Ashwini pada 1 (1°) vs Ashwini pada 2 (4°) -> same nakshatra, different pada
    s1 = moon_lunar_state(1.0)
    s2 = moon_lunar_state(4.0)
    res_nadi = compute_ashtakoota(
        s1,
        s2,
        manglik_dosha=evaluate_manglik_from_houses(1, 7),
    )
    assert res_nadi["doshas"]["nadi_dosha"] is True
    assert (
        "nadi_dosha_cancelled_same_nakshatra_different_pada"
        in res_nadi["parihara_cancellations"]
    )
    assert (
        "manglik_dosha_cancelled_mutual_mars_placement"
        in res_nadi["parihara_cancellations"]
    )

    # Aries (1°, Mars) vs Scorpio (225°, Mars) -> 6/8 Bhakoot dosha cancelled by same rashi lord
    s_aries = moon_lunar_state(1.0)
    s_scorpio = moon_lunar_state(225.0)
    res_bhakoot = compute_ashtakoota(
        s_aries,
        s_scorpio,
        manglik_dosha="unavailable_unknown_birth_time",
    )
    assert res_bhakoot["kootas"]["bhakoot"]["rashi_pair"] == "6/8"
    assert res_bhakoot["kootas"]["bhakoot"]["points"] == 0.0
    assert res_bhakoot["doshas"]["bhakoot_dosha"] is True
    assert (
        "bhakoot_dosha_cancelled_same_rashi_lord"
        in res_bhakoot["parihara_cancellations"]
    )


def test_vedic_compatibility_timed_pair_contract_and_no_prose() -> None:
    req = VedicCompatibilityRequest(
        person1_birth_year=1990,
        person1_birth_month=5,
        person1_birth_day=15,
        person1_birth_hour=10,
        person1_birth_minute=30,
        person1_gender="male",
        person1_birth_place="北京",
        person2_birth_year=1992,
        person2_birth_month=8,
        person2_birth_day=20,
        person2_birth_hour=14,
        person2_birth_minute=15,
        person2_gender="female",
        person2_birth_place="上海",
    )
    res = calculate_vedic_compatibility(**req.service_inputs())
    validated = VedicCompatibilityOutput.model_validate(
        res, context={"full_result": True}
    )
    assert validated.status == "complete"
    assert res["max_points"] == 36.0
    assert 0.0 <= float(res["koota_points_total"]) <= 36.0
    assert isinstance(res["doshas"]["manglik_dosha"], dict)
    assert "person1_mars_house" in res["doshas"]["manglik_dosha"]
    assert "person2_mars_house" in res["doshas"]["manglik_dosha"]
    assert "summary" not in res
    assert "verdict" not in res


def test_vedic_compatibility_unknown_birth_time_invariant_lunar_day() -> None:
    # 1995-01-15 in Asia/Kolkata: Moon stays in Gemini / Ardra (Manav) across the civil day
    req = VedicCompatibilityRequest(
        person1_birth_year=1995,
        person1_birth_month=1,
        person1_birth_day=15,
        person1_birth_time_unknown=True,
        person1_gender="male",
        person1_birth_timezone="Asia/Kolkata",
        person2_birth_year=1992,
        person2_birth_month=8,
        person2_birth_day=20,
        person2_birth_hour=14,
        person2_birth_minute=0,
        person2_gender="female",
        person2_birth_timezone="Asia/Kolkata",
    )
    res = calculate_vedic_compatibility(**req.service_inputs())
    validated = VedicCompatibilityOutput.model_validate(
        res, context={"full_result": True}
    )
    assert validated.status == "partial"
    assert "doshas.manglik_dosha" in (validated.unavailable_fields or [])
    assert res["doshas"]["manglik_dosha"] == "unavailable_unknown_birth_time"
    assert res["person1_lunar"]["nakshatra"] == "Ardra"
    assert res["coverage"]["mode"] == "untimed_lunar_invariant"
    assert res["coverage"]["unknown_birth_time_persons"] == ["person1"]
    assert isinstance(res["koota_points_total"], float)


def test_vedic_compatibility_unknown_birth_time_boundary_crossing_returns_partial() -> (
    None
):
    # 1995-03-01 in Asia/Kolkata: Moon crosses Shatabhisha -> Purva Bhadrapada
    req = VedicCompatibilityRequest(
        person1_birth_year=1995,
        person1_birth_month=3,
        person1_birth_day=1,
        person1_birth_time_unknown=True,
        person1_gender="male",
        person1_birth_timezone="Asia/Kolkata",
        person2_birth_year=1992,
        person2_birth_month=8,
        person2_birth_day=20,
        person2_birth_hour=14,
        person2_birth_minute=0,
        person2_gender="female",
        person2_birth_timezone="Asia/Kolkata",
    )
    res = calculate_vedic_compatibility(**req.service_inputs())
    validated = VedicCompatibilityOutput.model_validate(
        res, context={"full_result": True}
    )
    assert validated.status == "partial"
    assert res["doshas"]["manglik_dosha"] == "unavailable_unknown_birth_time"
    assert res["coverage"]["mode"] == "untimed_lunar_boundary_crossing"
    assert res["coverage"]["boundary_crossing_persons"] == ["person1"]
    assert len(res["candidates"]) >= 2
    assert res["koota_points_range"]["min"] <= res["koota_points_range"]["max"]


def test_vedic_compatibility_request_validation() -> None:
    with pytest.raises(ValidationError):
        VedicCompatibilityRequest(
            person1_birth_year=1990,
            person1_birth_month=5,
            person1_birth_day=15,
            person1_birth_hour=10,
            person1_birth_time_unknown=True,
            person1_birth_timezone="Asia/Shanghai",
            person2_birth_year=1992,
            person2_birth_month=8,
            person2_birth_day=20,
            person2_birth_hour=14,
            person2_birth_timezone="Asia/Shanghai",
        )
    with pytest.raises(ValidationError):
        VedicCompatibilityRequest(
            person1_birth_year=1990,
            person1_birth_month=5,
            person1_birth_day=15,
            person1_birth_hour=10,
            person2_birth_year=1992,
            person2_birth_month=8,
            person2_birth_day=20,
            person2_birth_hour=14,
        )


def test_vedic_compatibility_timed_omitted_coordinates_degrades_manglik() -> None:
    req = VedicCompatibilityRequest(
        person1_birth_year=1990,
        person1_birth_month=5,
        person1_birth_day=15,
        person1_birth_hour=10,
        person1_birth_timezone="Asia/Shanghai",
        person2_birth_year=1992,
        person2_birth_month=8,
        person2_birth_day=20,
        person2_birth_hour=14,
        person2_birth_timezone="Asia/Shanghai",
    )
    res = calculate_vedic_compatibility(**req.service_inputs())
    validated = VedicCompatibilityOutput.model_validate(
        res, context={"full_result": True}
    )
    assert validated.status == "partial"
    assert res["person_info"]["person1"]["location_source"] == "omitted"
    assert res["person_info"]["person1"]["birth_longitude"] is None
    assert res["person_info"]["person2"]["location_source"] == "omitted"
    assert res["doshas"]["manglik_dosha"] == "unavailable_missing_coordinates"
    assert res["coverage"]["missing_coordinates_persons"] == ["person1", "person2"]
    assert isinstance(res["koota_points_total"], float)
