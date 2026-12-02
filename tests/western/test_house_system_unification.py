"""House-system parameter unification: strict canonical snake_case across every surface."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fatebridge.utils.house_systems import (
    InvalidHouseSystemError,
    house_system_fields,
    normalize_house_system,
)

_CANONICAL_TO_LETTER = {
    "whole_sign": "W",
    "alcabitius": "B",
    "regiomontanus": "R",
    "placidus": "P",
    "koch": "K",
    "vehlow_equal": "V",
    "polich_page": "T",
    "sripati": "S",
    "equal_mc": "D",
    "equal": "A",
}


@pytest.mark.parametrize("name,letter", sorted(_CANONICAL_TO_LETTER.items()))
def test_normalize_accepts_canonical_snake_case_names(name: str, letter: str) -> None:
    assert normalize_house_system(name) == letter


@pytest.mark.parametrize(
    "legacy", [0, 3, 8, "0", "3", "8", "P", "R", "W", "EQUAL_MC", "普拉西德"]
)
def test_normalize_rejects_legacy_codes_letters_and_aliases(legacy: object) -> None:
    with pytest.raises(InvalidHouseSystemError):
        normalize_house_system(legacy)


def test_unknown_never_substitutes_a_default_chart() -> None:
    # Explicit invalid selectors fail; only a missing override uses a default.
    with pytest.raises(ValueError):
        normalize_house_system(99)
    with pytest.raises(ValueError):
        normalize_house_system("not-a-system")
    assert normalize_house_system(None, default="regiomontanus") == "R"
    assert (
        normalize_house_system("whole_sign", default="regiomontanus") == "W"
    )  # valid name wins over default


@pytest.mark.parametrize(
    "value", ["equal_mc", "regiomontanus", "placidus", "whole_sign"]
)
def test_western_models_accept_canonical_snake_case(value: str) -> None:
    from fatebridge.core.requests.western_events import AstroHoraryRequest
    from fatebridge.core.requests.western_timing import WesternTimingRequest

    common = dict(
        birth_year=2000,
        birth_month=12,
        birth_day=10,
        birth_hour=9,
        birth_longitude=120.0,
        birth_latitude=30.0,
    )
    timing = WesternTimingRequest(**common, house_system=value)
    assert normalize_house_system(timing.house_system) in {
        "W",
        "B",
        "R",
        "P",
        "K",
        "V",
        "T",
        "S",
        "D",
        "A",
    }
    horary = AstroHoraryRequest(
        analysis_year=2000,
        analysis_month=12,
        analysis_day=10,
        analysis_hour=9,
        analysis_timezone="Asia/Shanghai",
        analysis_longitude=121.47,
        analysis_latitude=31.23,
        house_system=value,
    )
    assert horary.house_system == value


@pytest.mark.parametrize("legacy", [8, "8", "R", "P", "Placidus", "普拉西德"])
def test_western_models_reject_legacy_house_systems(legacy: object) -> None:
    from fatebridge.core.requests.western_events import AstroHoraryRequest
    from fatebridge.core.requests.western_timing import WesternTimingRequest

    with pytest.raises(ValidationError):
        WesternTimingRequest.model_validate(
            {
                "birth_year": 2000,
                "birth_month": 12,
                "birth_day": 10,
                "birth_hour": 9,
                "birth_longitude": 120.0,
                "birth_latitude": 30.0,
                "house_system": legacy,
            }
        )
    with pytest.raises(ValidationError):
        AstroHoraryRequest.model_validate(
            {
                "analysis_year": 2000,
                "analysis_month": 12,
                "analysis_day": 10,
                "analysis_hour": 9,
                "analysis_timezone": "Asia/Shanghai",
                "analysis_longitude": 121.47,
                "analysis_latitude": 31.23,
                "house_system": legacy,
            }
        )


def test_western_default_house_system_unchanged() -> None:
    from fatebridge.core.requests.western_events import AstroHoraryRequest
    from fatebridge.core.requests.western_timing import WesternTimingRequest

    timing = WesternTimingRequest(
        birth_year=2000,
        birth_month=12,
        birth_day=10,
        birth_hour=9,
        birth_longitude=120.0,
        birth_latitude=30.0,
    )
    assert timing.house_system == "placidus"
    assert normalize_house_system(timing.house_system) == "P"
    horary = AstroHoraryRequest(
        analysis_year=2000,
        analysis_month=12,
        analysis_day=10,
        analysis_hour=9,
        analysis_timezone="Asia/Shanghai",
        analysis_longitude=121.47,
        analysis_latitude=31.23,
    )
    assert horary.house_system == "regiomontanus"
    assert normalize_house_system(horary.house_system) == "R"


def test_house_system_fields_descriptor() -> None:
    assert house_system_fields("placidus") == {
        "house_system": "placidus",
        "house_system_code": 3,
        "house_system_label_zh": "Placidus",
    }
    assert (
        house_system_fields("equal_mc")["house_system_label_zh"]
        == "天顶为第10宫宫头的等宫制"
    )
    assert house_system_fields("campanus") == {
        "house_system": "campanus",
        "house_system_code": None,
        "house_system_label_zh": "Campanus",
    }


def test_western_results_report_house_system_code_and_label() -> None:
    from fatebridge.services.western_horary import calculate_horary
    from fatebridge.services.western_timing import calculate_western_timing_analysis

    horary = calculate_horary(
        analysis_year=2000,
        analysis_month=12,
        analysis_day=10,
        analysis_hour=9,
        analysis_timezone="Asia/Shanghai",
        analysis_longitude=121.47,
        analysis_latitude=31.23,
    )
    ctx = horary["analysis_context"]
    assert ctx["house_system"] == "regiomontanus"
    assert ctx["house_system_code"] == 2
    assert ctx["house_system_label_zh"] == "Regiomontanus"

    timing = calculate_western_timing_analysis(
        name="x",
        birth_year=2000,
        birth_month=12,
        birth_day=10,
        birth_hour=9,
        birth_minute=55,
        birth_longitude=120.45,
        birth_latitude=32.54,
        birth_timezone="Asia/Shanghai",
    )
    tctx = timing["analysis_context"]
    assert tctx["house_system"] == "placidus"
    assert tctx["house_system_code"] == 3
    assert tctx["house_system_label_zh"] == "Placidus"
