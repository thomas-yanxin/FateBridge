"""Solar convention statements follow the returned geometry across transports."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

from fatebridge.cli import run
from fatebridge.mcp_server import create_mcp_app
from tests.fixtures.astrodice_transports import SPEC
from tests.fixtures.astrodice_transports import rest as rest  # noqa: F401
from tests.support.transports import call_calculation


@pytest.mark.local_data
@pytest.mark.parametrize("zodiac_type", ["Tropic", "Sidereal"])
def test_native_extension_is_explained_without_rewriting_the_dice(
    rest: TestClient,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
    zodiac_type: str,
    native_ephemeris_files,
) -> None:
    inputs = dict(
        planet="Mars",
        sign="Aries",
        house=0,
        date="2022-11-08",
        time="21:00",
        timezone="UTC",
        latitude=51.5,
        longitude=0,
        zodiac_type=zodiac_type,
    )
    fields = [
        "planet",
        "sign",
        "house",
        "chart.params.chart_profile.apparent_position_policy",
    ]
    response = rest.post(
        SPEC.rest_path,
        json=inputs,
        params={"fields": fields},
    )
    assert response.status_code == 200, response.text

    async def invoke():
        async with Client(create_mcp_app()) as client:
            result = await call_calculation(
                client,
                "interpret_astrology_dice",
                {
                    **inputs,
                    "fields": fields,
                },
            )
            assert not result.is_error
            return result.structured_content

    mcp = asyncio.run(invoke())
    flags = ["interpret_astrology_dice"]
    for key, value in inputs.items():
        flags.extend(["--" + key.replace("_", "-"), str(value)])
    assert run([*flags, "--fields", *fields]) == 0
    cli = json.loads(capsys.readouterr().out)
    values = [response.json(), mcp, cli]
    for result in values:
        assert (result["planet"], result["sign"], result["house"]) == (
            "Mars",
            "Aries",
            0,
        )
        policy = result["chart"]["params"]["chart_profile"]["apparent_position_policy"]
        assert policy["bodies"]["Mercury"]["unbent_ray_domain"] == "behind_solar_disc"
        assert policy["source_model_regularity"]["axis_continuity_certified"] is False
        import re

        source_contexts = policy["source_contexts"]
        for key in source_contexts:
            assert re.fullmatch(r"[a-z][a-z0-9_]*", key), key
        for target in (
            "mercury",
            "venus",
            "mars",
            "jupiter",
            "saturn",
            "uranus",
            "neptune",
            "pluto",
        ):
            assert f"{target}_solar_policy_unbent_ray" in source_contexts
        result.pop("run_metadata")
    assert values[0] == values[1] == values[2]


def test_astrodice_service_snake_case_params_empty_values_and_view() -> None:
    import re

    from fatebridge.application.execution import run_tool

    snake_re = re.compile(r"^[a-z][a-z0-9_]*$")
    no_sky_args = {"planet": "Jupiter", "sign": "Virgo", "house": 5}
    full_no_sky = run_tool(SPEC, no_sky_args, include=["*"]).payload
    assert full_no_sky["chart"] == {}
    assert (
        full_no_sky["symbolic_details"]["planet_sect_condition"][
            "assignments_by_solar_phase"
        ]
        == {}
    )
    for k in full_no_sky["dice_chart"]["params"]:
        assert snake_re.match(k), k

    outside_seven = run_tool(
        SPEC, {"planet": "Uranus", "sign": "Aries", "house": 0}, include=["*"]
    ).payload
    assert all(
        row["basis_signs"] == []
        for row in outside_seven["symbolic_details"]["sign_condition"][
            "condition_evidence"
        ]
    )

    diagram_view = run_tool(SPEC, no_sky_args, include=["dice_diagram"]).payload
    assert "dice_chart" in diagram_view

    with_sky = run_tool(
        SPEC,
        {
            "planet": "Mercury",
            "sign": "Virgo",
            "house": 5,
            "date": "2024-05-20",
            "time": "14:30:00",
            "timezone": "+08:00",
            "latitude": "31n13",
            "longitude": "121e28",
        },
        include=["astronomical_context"],
    ).payload
    for k in with_sky["chart"]["params"]:
        assert snake_re.match(k), k
    assert "pars_fortuna" in with_sky["chart"]["params"]["auxiliary_point_sources"]
