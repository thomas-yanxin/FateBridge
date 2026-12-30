"""Valid observation, calendar and output boundaries for both xiangxue tools."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

import fatebridge
from fatebridge.core.public_output import public_payload
from fatebridge.core.xiangxue import (
    FaceReadingRequest,
    PalmReadingOutput,
    PalmReadingRequest,
)


@pytest.mark.parametrize("model", [FaceReadingRequest, PalmReadingRequest])
@pytest.mark.parametrize(
    "invalid",
    [
        {"birth_year": 2001, "birth_month": 2, "birth_day": 29},
        {"birth_year": 2000, "birth_day": 5},
        {"birth_month": 1, "birth_day": 5},
        {"analysis_month": 12, "analysis_day": 1},
        {"analysis_year": 2025, "analysis_month": 4, "analysis_day": 31},
        {"birth_year": 2027, "analysis_year": 2026},
        {
            "birth_year": 2026,
            "birth_month": 2,
            "birth_day": 1,
            "analysis_year": 2026,
            "analysis_month": 1,
            "analysis_day": 31,
        },
        {"birth_year": 2000, "analysis_year": 2026, "nominal_age": 25},
    ],
)
def test_dates_checked_even_with_an_independent_reference_request(model, invalid):
    with pytest.raises(ValidationError):
        model(**invalid, include_reference_tables=True)


@pytest.mark.parametrize("model", [FaceReadingRequest, PalmReadingRequest])
def test_year_only_nominal_age_and_leap_day_are_supported(model):
    model(birth_year=2000, analysis_year=2026, nominal_age=27)
    model(birth_year=2000, birth_month=2, birth_day=29, analysis_year=2026)


@pytest.mark.parametrize(
    "args",
    [
        {"nominal_age": 30},
        {"birth_year": 2001, "analysis_year": 2026},
        {"birth_year": 2001, "birth_month": 3, "birth_day": 1, "analysis_year": 2026},
    ],
)
def test_completed_age_needs_both_complete_dates(args):
    with pytest.raises(ValidationError):
        FaceReadingRequest(age_system="completed_age", **args)


@pytest.mark.parametrize(
    "tool, payload",
    [
        ("face_reading", {"palaces": []}),
        ("face_reading", {"five_mountains": {}}),
        ("face_reading", {"four_rivers": {}}),
        ("face_reading", {"five_officials": {}}),
        (
            "face_reading",
            {"palaces": [{"palace_id": "fu_mu", "status": "balanced"}] * 2},
        ),
        ("palm_reading", {"trigram_observations": []}),
        (
            "palm_reading",
            {
                "trigram_observations": [
                    {"trigram_id": "kan", "prominence": "balanced"}
                ]
                * 2
            },
        ),
        ("palm_reading", {"fingerprints": {}}),
        ("palm_reading", {"line_events": []}),
        ("palm_reading", {"major_lines": {"confidence": 1}}),
        ("palm_reading", {"hand": "both", "major_lines": {"life_line": "balanced"}}),
    ],
)
def test_empty_ambiguous_or_duplicate_observations_fail_public_validation(
    tool, payload
):
    response = fatebridge.run(tool, payload, format="json")
    assert response.get("error_code") == "validation_error", response


def test_ten_finger_lookup_projection_and_schema_preserve_business_data_only():
    request = {
        "hand": "both",
        "dominant_hand": "right",
        "fingerprints": {
            f"{side}_{finger}": "whorl"
            for side in ("left", "right")
            for finger in ("thumb", "index", "middle", "ring", "pinky")
        },
    }
    result = fatebridge.run("palm_reading", request, format="json", include=["*"])
    assert result["fingerprints"]["whorl_count"] == 10
    assert "fingerprints" in PalmReadingOutput.model_json_schema()["properties"]
    projection = fatebridge.run(
        "palm_reading", request, format="json", fields=["fingerprints.whorl_count"]
    )
    assert projection["fingerprints"] == {"whorl_count": 10}
    assert public_payload(
        {
            "fingerprints": "private",
            "nested": {"fingerprints": 1, "doc_hash": "private"},
        }
    ) == {"nested": {}}
    assert public_payload(
        {
            "fingerprints": {"source_hash": "private", "whorl_count": 10},
            "source_fingerprint": "private",
        },
        output_model=PalmReadingOutput,
    ) == {"fingerprints": {"whorl_count": 10}}


@pytest.mark.parametrize("tool", ["face_reading", "palm_reading"])
def test_reference_input_actually_delivers_requested_tables(tool):
    result = fatebridge.run(tool, {"include_reference_tables": True}, format="json")
    assert result["reference_tables"]
    assert "reference_tables" not in result["run_metadata"].get("omitted_views", {})


@pytest.mark.parametrize("model", [FaceReadingRequest, PalmReadingRequest])
@pytest.mark.parametrize(
    "birth,analysis,expected",
    [
        ((2000, 12, 31), (2026, 2, 16), 26),
        ((2000, 12, 31), (2026, 2, 17), 27),
        ((2000, 2, 4), (2026, 2, 17), 28),
        ((2000, 2, 5), (2026, 2, 17), 27),
    ],
)
def test_lunar_new_year_at_both_ends(model, birth, analysis, expected):
    dates = dict(
        birth_year=birth[0],
        birth_month=birth[1],
        birth_day=birth[2],
        analysis_year=analysis[0],
        analysis_month=analysis[1],
        analysis_day=analysis[2],
    )
    assert model(**dates).resolved_nominal_age == 27
    assert (
        model(**dates, nominal_age_basis="lunar_new_year").resolved_nominal_age
        == expected
    )
    with pytest.raises(ValidationError, match="nominal_age"):
        model(**dates, nominal_age_basis="lunar_new_year", nominal_age=expected + 1)


@pytest.mark.parametrize("model", [FaceReadingRequest, PalmReadingRequest])
@pytest.mark.parametrize(
    "args",
    [
        {"nominal_age": 30},
        {"birth_year": 2000, "analysis_year": 2026},
        {
            "birth_year": 1810,
            "birth_month": 1,
            "birth_day": 1,
            "analysis_year": 1820,
            "analysis_month": 1,
            "analysis_day": 1,
        },
    ],
)
def test_lunar_age_requires_supported_complete_dates(model, args):
    with pytest.raises(ValidationError):
        model(**args, nominal_age_basis="lunar_new_year")


@pytest.mark.parametrize(
    "tool,args",
    [
        (
            "face_reading",
            {
                "face_geometry": {
                    "forehead_width": 1e308,
                    "cheekbone_width": 1e-300,
                    "face_length": 1,
                    "jaw_width": 1,
                }
            },
        ),
        (
            "palm_reading",
            {
                "palm_geometry": {
                    "palm_length": 1e308,
                    "palm_width": 1e-300,
                    "middle_finger_length": 1,
                }
            },
        ),
    ],
)
def test_extreme_ratios_fail_validation_instead_of_overflowing(tool, args):
    result = fatebridge.run(tool, args, format="json")
    assert result.get("error_code") == "validation_error"
