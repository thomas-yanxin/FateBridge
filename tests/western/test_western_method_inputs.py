"""An explicit method selection must not silently compute a different method."""

import pytest
from pydantic import ValidationError

from tests.support.transports import SPECS
from tests.support.transports import inputs as representative_inputs

METHODS = [
    ("triplicity_ruler_periods", "division", "halfs", ["thirds", "halves"]),
    ("bounds_directions", "time_key", "invalid", ["Ptolemy", "Naibod"]),
    (
        "balbillus_periods",
        "start_planet",
        "Neptune",
        ["Sun", "Moon", "Mercury", "Venus", "Mars", "Jupiter", "Saturn"],
    ),
    ("balbillus_periods", "mode", "nearset", ["nearest", "forward"]),
    ("numeric_aspect_periods", "release_mode", "spirit", ["soul", "body"]),
    (
        "planetary_periods_129_years",
        "start_planet",
        "Pluto",
        ["Sun", "Moon", "Mercury", "Venus", "Mars", "Jupiter", "Saturn"],
    ),
    (
        "planetary_arc_directions",
        "arc_source",
        "Neptune",
        [
            "Sun",
            "Moon",
            "Mercury",
            "Venus",
            "Mars",
            "Jupiter",
            "Saturn",
            "Ascendant",
            "Medium_Coeli",
        ],
    ),
    ("primary_directions", "pd_time_key", "invalid", ["Ptolemy", "Naibod", "Cardan"]),
    (
        "mundane_ingress_chart",
        "ingress_term",
        "春分",
        ["vernal_equinox", "summer_solstice", "autumnal_equinox", "winter_solstice"],
    ),
]


def _base_inputs(spec) -> dict:
    # M5 will update tests/fixtures/surface_payloads.py from "春分" to CardinalIngress;
    # construct the valid English base here so mundane_ingress_chart boundary checks stay active.
    if spec.name == "mundane_ingress_chart":
        return {
            "year": 2026,
            "ingress_term": "vernal_equinox",
            "longitude": 116.4074,
            "latitude": 39.9042,
            "timezone_name": "Asia/Shanghai",
        }
    return representative_inputs(spec)


@pytest.mark.parametrize("tool,field,invalid,valid", METHODS)
def test_supported_methods_survive_and_unsupported_methods_fail_at_the_request_boundary(
    tool, field, invalid, valid
) -> None:
    spec = SPECS[tool]
    base = _base_inputs(spec)
    for value in valid:
        model = spec.request_model.model_validate({**base, field: value})
        assert getattr(model, field) == value
    with pytest.raises(ValidationError) as failure:
        spec.request_model.model_validate({**base, field: invalid})
    assert all(error["loc"][0] == field for error in failure.value.errors())


@pytest.mark.parametrize("tool,field,invalid,_valid", METHODS)
def test_unknown_methods_are_rejected_by_rest_mcp_and_cli(
    tool, field, invalid, _valid, surface_calls
) -> None:
    spec = SPECS[tool]
    inputs = {**_base_inputs(spec), field: invalid}
    http, protocol, code, cli = surface_calls(spec, inputs)
    assert http.status_code == 422, http.text
    assert code != 0 and "error" in cli
    assert protocol.is_error
