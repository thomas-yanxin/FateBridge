"""Unit tests for Ziwei dual-chart compatibility overlay."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fatebridge.core.contracts.compatibility_extended import ZiweiCompatibilityOutput
from fatebridge.core.requests.compatibility import ZiweiCompatibilityRequest
from fatebridge.services.compatibility import calculate_ziwei_compatibility


def test_ziwei_compatibility_bidirectional_sihua_and_palace_overlay() -> None:
    req = ZiweiCompatibilityRequest(
        person1_name="Alice",
        person1_birth_year=1990,
        person1_birth_month=5,
        person1_birth_day=15,
        person1_birth_hour=10,
        person1_birth_minute=30,
        person1_gender="female",
        person1_birth_place="北京",
        person2_name="Bob",
        person2_birth_year=1989,
        person2_birth_month=11,
        person2_birth_day=2,
        person2_birth_hour=16,
        person2_birth_minute=0,
        person2_gender="male",
        person2_birth_place="上海",
        school="feixing",
        astro_type="heaven",
    )
    res = calculate_ziwei_compatibility(**req.service_inputs())
    validated = ZiweiCompatibilityOutput.model_validate(
        res, context={"full_result": True}
    )
    assert validated.status == "complete"
    assert res["school"] == "feixing"
    assert res["astro_type"] == "heaven"
    assert res["provenance"]["school"] == "feixing"
    assert res["provenance"]["astro_type"] == "heaven"

    for direction in (
        "person1_to_person2_flying_sihua",
        "person2_to_person1_flying_sihua",
    ):
        block = res[direction]
        assert set(block.keys()) == {"ming_palace", "fuqi_palace"}
        for src_key in ("ming_palace", "fuqi_palace"):
            transforms = block[src_key]["transforms"]
            assert [t["transformation"] for t in transforms] == [
                "lu",
                "quan",
                "ke",
                "ji",
            ]
            for t in transforms:
                assert t["star"]
                assert t["target_palace"] is not None

    overlay = res["palace_overlay"]
    assert "ming_to_ming" in overlay
    assert "person1_ming_to_person2_fuqi" in overlay
    assert "person2_ming_to_person1_fuqi" in overlay
    assert len(overlay["branch_palace_overlay"]) == 12
    assert "summary" not in res
    assert "score" not in res
    assert "verdict" not in res


def test_ziwei_compatibility_earth_astro_type_provenance() -> None:
    req = ZiweiCompatibilityRequest(
        person1_birth_year=1991,
        person1_birth_month=3,
        person1_birth_day=12,
        person1_birth_hour=8,
        person1_gender="male",
        person1_use_true_solar_time=False,
        person2_birth_year=1993,
        person2_birth_month=9,
        person2_birth_day=24,
        person2_birth_hour=20,
        person2_gender="female",
        person2_use_true_solar_time=False,
        school="zhongzhou",
        astro_type="earth",
    )
    res = calculate_ziwei_compatibility(**req.service_inputs())
    validated = ZiweiCompatibilityOutput.model_validate(
        res, context={"full_result": True}
    )
    assert validated.status == "complete"
    assert res["school"] == "zhongzhou"
    assert res["astro_type"] == "earth"
    assert res["provenance"]["sihua_source"] == "rule_profile"


def test_ziwei_compatibility_second_requires_minute() -> None:
    with pytest.raises(ValidationError):
        ZiweiCompatibilityRequest(
            person1_birth_year=1990,
            person1_birth_month=5,
            person1_birth_day=15,
            person1_birth_hour=10,
            person1_birth_second=12,
            person2_birth_year=1992,
            person2_birth_month=8,
            person2_birth_day=20,
            person2_birth_hour=14,
        )
