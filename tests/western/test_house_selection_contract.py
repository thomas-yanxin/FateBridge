"""Canonical snake_case house-system selection must never accept legacy shims or guess."""

import pytest
from pydantic import ValidationError

from fatebridge.core.astro.profiles import _coerce_house_system_code
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.utils.house_systems import (
    HOUSE_SYSTEM_NAME_TO_LETTER,
    OFFLINE_HOUSE_SYSTEM_NAME_TO_CODE,
    InvalidHouseCodeError,
    InvalidHouseSystemError,
    UnsupportedGauquelinError,
    house_system_fields,
    normalize_house_system,
    resolve_offline_house_code,
)
from tests.fixtures.house_system import HOUSE_CODE_SPECS as CODE_SPECS
from tests.fixtures.house_system import HOUSE_SYSTEM_SPECS as HOUSE_SPECS
from tests.fixtures.house_system import house_system_payload as inputs


@pytest.mark.parametrize(
    "name,letter",
    sorted(HOUSE_SYSTEM_NAME_TO_LETTER.items()),
)
def test_canonical_names_resolve_to_internal_swiss_letters(
    name: str, letter: str
) -> None:
    assert normalize_house_system(name) == letter


@pytest.mark.parametrize(
    "value",
    [
        "unknown-name",
        "Placiduss",
        "Placidus",
        "Alcabitus",
        "Whole Signs",
        "WHOLE_SIGNS",
        "whole-sign",
        "equal-house",
        "P",
        "W",
        "R",
        "E",
        "e",
        "I",
        "i",
        "整宫制",
        "普拉西德",
        "天顶为第10宫宫头的等宫制",
        " placidus ",
        "",
        "  ",
        "0",
        "3",
        "9",
        "-1",
        "++3",
        "3.7",
        "8.0",
        0,
        3,
        8,
        99,
        -1,
        True,
        False,
        3.7,
        8.0,
        float("nan"),
        float("inf"),
        [],
        {},
    ],
)
def test_explicit_invalid_or_legacy_selection_is_rejected(value: object) -> None:
    with pytest.raises(InvalidHouseSystemError):
        normalize_house_system(value)


def test_gauquelin_raises_unsupported_error() -> None:
    with pytest.raises(UnsupportedGauquelinError):
        normalize_house_system("gauquelin")
    with pytest.raises(UnsupportedGauquelinError):
        resolve_offline_house_code("gauquelin")


@pytest.mark.parametrize(
    "value",
    [
        True,
        False,
        8.0,
        3.7,
        0,
        3,
        99,
        -1,
        "0",
        "3",
        "P",
        "W",
        "Placidus",
        "普拉西德",
        "unknown",
        "",
        "  ",
    ],
)
def test_both_request_families_reject_invalid_and_legacy_values_before_dispatch(
    value: object,
) -> None:
    for specs, expected in (
        (HOUSE_SPECS, "invalid_house_system"),
        (CODE_SPECS, "invalid_house_code"),
    ):
        assert specs
        for spec in specs:
            with pytest.raises(ValidationError) as caught:
                spec.request_model.model_validate(
                    {**inputs(spec), "house_system": value}
                )
            issue = caught.value.errors(include_input=False)[0]
            assert issue["loc"] == ("house_system",), spec.name
            assert issue["type"] == expected, (spec.name, issue)


def test_defaults_require_a_missing_override_and_validate_configuration() -> None:
    assert normalize_house_system(None) == "P"
    assert normalize_house_system(None, default="regiomontanus") == "R"
    assert normalize_house_system("whole_sign", default="regiomontanus") == "W"
    for value in (None, "placidus"):
        with pytest.raises(InvalidHouseSystemError):
            normalize_house_system(value, default="unknown")  # type: ignore[arg-type]
    for spec in HOUSE_SPECS:
        with pytest.raises(ValidationError):
            spec.request_model.model_validate({**inputs(spec), "house_system": None})


@pytest.mark.parametrize(
    "name,code",
    sorted(OFFLINE_HOUSE_SYSTEM_NAME_TO_CODE.items()),
)
def test_offline_canonical_names_resolve_to_internal_codes(
    name: str, code: int
) -> None:
    assert resolve_offline_house_code(name) == code
    assert _coerce_house_system_code(name) == code


def test_internal_offline_coercion_rejects_legacy_and_non_offline_values() -> None:
    for value in (
        True,
        False,
        0,
        3,
        8,
        "0",
        "3",
        "P",
        "W",
        "E",
        "Placidus",
        "Whole Signs",
        "整宫制",
        "campanus",
        "meridian",
        3.7,
        8.0,
        99,
        "unknown",
    ):
        assert _coerce_house_system_code(value) is None
        with pytest.raises(InvalidHouseCodeError):
            resolve_offline_house_code(value)
    assert _coerce_house_system_code(None) is None
    assert _coerce_house_system_code("whole_sign") == 0
    assert _coerce_house_system_code("alcabitus") == 1
    assert _coerce_house_system_code("equal") == 9


def test_previously_unlabelled_systems_have_named_metadata_and_distinct_sunshine_modes() -> (
    None
):
    for letter, key in {
        "F": "carter_poli_equatorial",
        "I": "sunshine",
        "i": "sunshine_alternative",
        "L": "pullen_sd",
        "N": "equal_aries",
        "Q": "pullen_sr",
    }.items():
        info = house_system_fields(key)
        assert info["house_system"] == key
        assert normalize_house_system(key) == letter
        assert info["house_system_label_zh"] != letter


def test_every_representative_request_and_optional_missing_house_system_remains_valid() -> (
    None
):
    for spec in all_catalog():
        spec.request_model.model_validate(inputs(spec))
    from fatebridge.core.requests.astrology import AstroChartRequest

    spec = next(s for s in all_catalog() if s.name == "astrology_chart")
    assert (
        AstroChartRequest.model_validate(
            {**inputs(spec), "house_system": None}
        ).house_system
        is None
    )


def test_offline_request_schema_advertises_strict_snake_case_enum_only() -> None:
    expected_enum = set(OFFLINE_HOUSE_SYSTEM_NAME_TO_CODE)
    for spec in CODE_SPECS:
        field = spec.request_model.model_json_schema()["properties"]["house_system"]
        shapes = field.get("anyOf", [field])
        types = {v.get("type") for v in shapes}
        assert "integer" not in types, spec.name
        enum_branch = next((v for v in shapes if "enum" in v), None)
        assert enum_branch is not None, spec.name
        assert set(enum_branch["enum"]) == expected_enum, spec.name

    spec = next(s for s in CODE_SPECS if s.name == "interpret_astrology_dice")
    for accepted in ("placidus", "whole_sign", "equal_mc", "equal"):
        validated = spec.request_model.model_validate(
            {**inputs(spec), "house_system": accepted}
        )
        assert validated.house_system == accepted
    for rejected in (3, "3", "P", "Placidus", "普拉西德"):
        with pytest.raises(ValidationError):
            spec.request_model.model_validate(
                {**inputs(spec), "house_system": rejected}
            )
