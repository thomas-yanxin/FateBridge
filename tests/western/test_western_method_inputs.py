"""An explicit method selection must not silently compute a different method."""

import pytest
from pydantic import ValidationError

from tests.support.transports import SPECS
from tests.support.transports import inputs as representative_inputs

METHODS: list[tuple[str, dict[str, str], str, str, list[str]]] = [
    (
        "western_lifespan_technique",
        {"technique": "triplicity_ruler_periods"},
        "division",
        "halfs",
        ["thirds", "halves"],
    ),
    (
        "western_lifespan_technique",
        {"technique": "bounds_directions"},
        "time_key",
        "invalid",
        ["ptolemy", "naibod"],
    ),
    (
        "western_lifespan_technique",
        {"technique": "balbillus_periods"},
        "start_planet",
        "neptune",
        ["sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn"],
    ),
    (
        "western_lifespan_technique",
        {"technique": "balbillus_periods"},
        "mode",
        "nearset",
        ["nearest", "forward"],
    ),
    (
        "western_lifespan_technique",
        {"technique": "numeric_aspect_periods"},
        "release_mode",
        "spirit",
        ["soul", "body"],
    ),
    (
        "western_lifespan_technique",
        {"technique": "planetary_periods_129_years"},
        "start_planet",
        "pluto",
        ["sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn"],
    ),
    (
        "western_lifespan_technique",
        {"technique": "planetary_arc_directions"},
        "arc_source",
        "neptune",
        [
            "sun",
            "moon",
            "mercury",
            "venus",
            "mars",
            "jupiter",
            "saturn",
            "ascendant",
            "midheaven",
        ],
    ),
    (
        "primary_directions",
        {},
        "pd_time_key",
        "invalid",
        ["ptolemy", "naibod", "cardan"],
    ),
    (
        "western_event_chart",
        {"event_kind": "mundane_ingress"},
        "ingress_term",
        "春分",
        ["vernal_equinox", "summer_solstice", "autumnal_equinox", "winter_solstice"],
    ),
]


def _tool_inputs(spec, extra):
    if spec.name == "western_event_chart":
        base = {
            "event_kind": "mundane_ingress",
            "analysis_year": 2026,
            "ingress_term": "vernal_equinox",
            "analysis_longitude": 116.4,
            "analysis_latitude": 39.9,
            "analysis_timezone": "Asia/Shanghai",
        }
    elif spec.name == "primary_directions":
        base = {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "birth_latitude": 39.9,
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 12,
        }
    else:
        base = representative_inputs(spec)
    return {**base, **extra}


@pytest.mark.parametrize("tool,extra,field,invalid,valid", METHODS)
def test_supported_methods_survive_and_unsupported_methods_fail_at_the_request_boundary(
    tool, extra, field, invalid, valid
) -> None:
    spec = SPECS[tool]
    base = _tool_inputs(spec, extra)
    for value in valid:
        model = spec.request_model.model_validate({**base, field: value})
        assert getattr(model, field) == value
    with pytest.raises(ValidationError) as failure:
        spec.request_model.model_validate({**base, field: invalid})
    assert all(error["loc"][0] == field for error in failure.value.errors())


@pytest.mark.parametrize("tool,extra,field,invalid,_valid", METHODS)
def test_unknown_methods_are_rejected_by_rest_mcp_and_cli(
    tool, extra, field, invalid, _valid, surface_calls
) -> None:
    spec = SPECS[tool]
    inputs = {**_tool_inputs(spec, extra), field: invalid}
    http, protocol, code, cli = surface_calls(spec, inputs)
    assert http.status_code == 422, http.text
    assert code != 0 and "error" in cli
    assert protocol.is_error
