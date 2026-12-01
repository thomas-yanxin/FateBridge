"""Check natal structure and cross-participant BaZi evidence."""

from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from fatebridge.application import execution
from fatebridge.application.examples import example_input
from fatebridge.core.bazi.compatibility import (
    analyze_cross_shensha,
    analyze_day_pillar_synergy,
    analyze_element_complementarity,
    analyze_nayin_compatibility,
    cross_chart_relations,
)
from fatebridge.core.bazi.relations import (
    check_clash_patterns,
    check_harmony_patterns,
)
from fatebridge.core.bazi.strength import analyze_elements_and_structure
from fatebridge.services.bazi import calculate_bazi_overview
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.utils.birth_input import create_person_info


def test_build_structure_profile_detects_yang_ren_jia_sha() -> None:
    pillars = {
        "year": ("庚", "申"),
        "month": ("己", "卯"),
        "day": ("甲", "寅"),
        "hour": ("庚", "午"),
    }

    element_analysis = analyze_elements_and_structure(pillars)
    structure_profile = element_analysis["structure_profile"]

    assert structure_profile["assessment_status"] == "adjudicated"
    assert structure_profile["useful_elements"]
    dominant = structure_profile["dominant_structure"]
    assert dominant["key"] == "yue_ren"
    assert dominant["label"] == "月刃格"
    assert dominant["formation_status"] == "formed"
    assert "羊刃驾杀" in dominant["rescues"]
    assert any(
        item["key"] == "yang_ren_jia_sha" and item["formation_status"] == "formed"
        for item in structure_profile["recognized_structures"]
    )


def test_analyze_harmony_patterns_detects_three_harmony() -> None:
    pillars = {
        "year": ("甲", "寅"),
        "month": ("丙", "午"),
        "day": ("戊", "戌"),
        "hour": ("辛", "卯"),
    }
    element_analysis = analyze_elements_and_structure(pillars)
    harmonies = check_harmony_patterns(pillars)

    assert any(
        triple["branches"] == ["寅", "午", "戌"]
        and triple["type"] == "three_harmony_fire"
        for triple in harmonies["three_harmony"]
    )
    assert element_analysis["favorable_elements"]


def test_cross_chart_includes_six_breaks_and_hidden_combinations() -> None:
    first = {
        "year": ("甲", "子"),
        "month": ("丙", "寅"),
        "day": ("甲", "午"),
        "hour": ("庚", "辰"),
    }
    second = {
        "year": ("乙", "酉"),
        "month": ("丁", "丑"),
        "day": ("己", "亥"),
        "hour": ("辛", "未"),
    }
    merged = cross_chart_relations(first, second)
    kinds = {row["kind"] for row in merged["pairs"]}
    assert "six_break" in kinds  # 子-酉
    assert "hidden_harmony" in kinds  # 寅-丑, 午-亥

    assert ["子", "酉"] in check_clash_patterns(
        {
            "year": ("甲", "子"),
            "month": ("乙", "酉"),
            "day": ("丙", "寅"),
            "hour": ("丁", "卯"),
        }
    )["six_break"]
    assert check_harmony_patterns(
        {
            "year": ("甲", "寅"),
            "month": ("乙", "丑"),
            "day": ("丙", "午"),
            "hour": ("丁", "亥"),
        }
    )["hidden_harmony"]


def test_nayin_day_pillar_synergy_complementarity_and_cross_shensha() -> None:
    first = {
        "year": ("庚", "午"),
        "month": ("辛", "巳"),
        "day": ("甲", "子"),
        "hour": ("庚", "辰"),
    }
    second = {
        "year": ("辛", "未"),
        "month": ("丁", "亥"),
        "day": ("己", "丑"),
        "hour": ("丙", "寅"),
    }
    nayin = analyze_nayin_compatibility(first, second)
    assert nayin["person1_year_nayin"] == "路旁土"
    assert nayin["person2_year_nayin"] == "路旁土"
    assert nayin["relation"] == "same_element"

    synergy = analyze_day_pillar_synergy(first, second)
    assert synergy["stem_combination"] is True  # 甲己合
    assert synergy["branch_six_harmony"] is True  # 子丑合
    assert synergy["yuanyang_he"] is True

    comp = analyze_element_complementarity(
        ["water", "wood"],
        ["fire", "earth"],
        {"metal": 20.0, "wood": 10.0, "water": 10.0, "fire": 40.0, "earth": 20.0},
        ["fire", "earth"],
        ["water", "wood"],
        {"metal": 15.0, "wood": 30.0, "water": 35.0, "fire": 10.0, "earth": 10.0},
    )
    assert "water" in comp["person2_supports_person1_useful"]
    assert "fire" in comp["person1_supports_person2_useful"]

    shensha = analyze_cross_shensha(first, second)
    assert "person1_activated_by_person2" in shensha
    assert "person2_activated_by_person1" in shensha


def test_analyze_combined_chart_events_detects_cross_person_three_harmony() -> None:
    person1_pillars = {
        "year": ("甲", "申"),
        "month": ("丁", "子"),
        "day": ("甲", "寅"),
        "hour": ("丙", "午"),
    }
    person2_pillars = {
        "year": ("乙", "辰"),
        "month": ("己", "酉"),
        "day": ("辛", "卯"),
        "hour": ("壬", "戌"),
    }

    merged = cross_chart_relations(person1_pillars, person2_pillars)

    event = next(
        item
        for item in merged["groups"]
        if item["kind"] == "three_harmony" and item["branches"] == ["申", "子", "辰"]
    )
    assert event["positions"] == ["person1.year", "person1.month", "person2.year"]
    assert event["natal_matches"] == []
    assert event["source_scope"] == "cross_person"


def test_calculate_destiny_analysis_exposes_structure_profile() -> None:
    person = create_person_info(
        birth_year=1994,
        birth_month=8,
        birth_day=23,
        birth_hour=14,
        name="张三",
        gender="male",
        birth_place="上海",
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
    )

    result = calculate_bazi_overview(person)

    assert "structure_profile" in result
    assert (
        result["favorable_elements"] == result["structure_profile"]["useful_elements"]
    )
    assert result["structure_profile"]["assessment_status"] == "adjudicated"
    assert result["structure_profile"]["dominant_structure"]["key"]
    assert "harmony" in result["patterns"]


def test_cross_chart_day_stem_control_and_branch_clash_are_two_facts() -> None:
    first = dict(
        zip(
            ("year", "month", "day", "hour"),
            map(tuple, ("甲申", "丙子", "甲子", "庚辰")),
        )
    )
    second = {**first, "day": ("戊", "午")}
    relations = cross_chart_relations(first, second)
    assert {
        row["kind"]
        for row in relations["pairs"]
        if row["positions"] == ["person1.day", "person2.day"]
    } >= {"six_clash", "stem_control"}


def _bazi_compatibility_spec():
    return next(spec for spec in all_catalog() if spec.name == "bazi_compatibility")


def _unresolved_pair() -> dict[str, object]:
    spec = _bazi_compatibility_spec()
    inputs = example_input(spec)
    for index, day in ((1, 2), (2, 17)):
        for key, value in {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": day,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_timezone": "Asia/Shanghai",
            "use_true_solar_time": False,
        }.items():
            inputs[f"person{index}_{key}"] = value
    return inputs


@pytest.mark.parametrize("preference_state", ["neutral", "unknown"])
def test_empty_preferences_do_not_become_penalty_support_or_definite_match(
    preference_state: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fatebridge.services import compatibility

    build_payload = compatibility.build_destiny_payload

    def empty_preferences(context):
        payload = deepcopy(build_payload(context))
        profile = payload["structure_profile"]
        preferences = dict(
            useful_elements=[],
            avoid_elements=[],
            conditional_elements=[],
            neutral_elements=(
                ["金", "木", "水", "火", "土"] if preference_state == "neutral" else []
            ),
            useful_ten_gods=[],
            assessment_status="partial",
        )
        profile.update(preferences)
        payload["favorable_elements"] = []
        return payload

    monkeypatch.setattr(compatibility, "build_destiny_payload", empty_preferences)
    spec = _bazi_compatibility_spec()
    result = execution.execute_with_receipt(
        spec, spec.request_model.model_validate(_unresolved_pair())
    )
    assert "error" not in result
    preferences_neutral = (
        ["金", "木", "水", "火", "土"] if preference_state == "neutral" else []
    )
    for person in result["natal_contexts"].values():
        profile = person["preference_assessment"]
        assert profile["useful_elements"] == profile["avoid_elements"] == []
        assert profile["neutral_elements"] == preferences_neutral
    assert result["element_relationship"]["relationship_type"]


def test_compatibility_reports_both_out_of_range_birth_years(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fatebridge.api as api

    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    spec = _bazi_compatibility_spec()
    inputs = example_input(spec) | {
        "person1_birth_year": 1899,
        "person2_birth_year": 2101,
    }

    response = TestClient(api.app).post(spec.rest_path, json=inputs)

    assert response.status_code == 422
    assert response.json()["issues"] == [
        {
            "path": "person1_birth_year",
            "code": "greater_than_equal",
            "message": "Input should be greater than or equal to 1900",
            "constraints": {"ge": 1900},
        },
        {
            "path": "person2_birth_year",
            "code": "less_than_equal",
            "message": "Input should be less than or equal to 2100",
            "constraints": {"le": 2100},
        },
    ]
