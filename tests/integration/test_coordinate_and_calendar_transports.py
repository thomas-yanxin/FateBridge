"""Coordinate, neutral-score and calendar-option repairs agree across transports."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

import fatebridge.api as api
from fatebridge.application.description import resolve_spec
from fatebridge.cli import run
from fatebridge.mcp_server import app as mcp_app
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.utils.coordinates import parse_geo_coordinate
from fatebridge.utils.places import resolve_coordinates as _resolve_coordinates
from tests.support.output_facts import canonical_json
from tests.support.transports import (
    AS_OF,
    SPECS,
    business,
    call_calculation,
    rest,
    surface_calls,
)

__all__ = ["rest", "surface_calls"]


def test_decimal_and_direction_coordinates() -> None:
    cases = [
        (0, "longitude", 0),
        (0, "latitude", 0),
        ("121e30", "longitude", 121.5),
        ("31s15", "latitude", -31.25),
        ("-180", "longitude", -180),
        ("90N0", "latitude", 90),
        ("31n59.999999999999999", "latitude", 32),
        ("1.0000000000000001n0.000000000000006", "latitude", 1.0000000000000002),
        (None, "latitude", None),
        ("", "longitude", None),
    ]
    for value, axis, expected in cases:
        assert parse_geo_coordinate(value, axis=axis) == expected


def test_invalid_coordinates_never_fall_back_to_a_default() -> None:
    cases = [
        ("31N90", "latitude"),
        ("190", "longitude"),
        ("90.000000000000001", "latitude"),
        ("180E0.000000000000001", "longitude"),
        (-91, "latitude"),
        (float("nan"), "longitude"),
        (float("inf"), "latitude"),
        ("31E13", "latitude"),
        ("121N28", "longitude"),
        ("bad", "longitude"),
        ("-31N0", "latitude"),
        (True, "latitude"),
    ]
    for value, axis in cases:
        with pytest.raises(ValueError):
            parse_geo_coordinate(value, axis=axis)


@pytest.mark.parametrize("latitude,longitude", [(0, 0), (0, 32.5), (51.5, 0)])
def test_zero_coordinates_are_preserved(
    latitude: float | int, longitude: float | int
) -> None:
    assert _resolve_coordinates(lat=latitude, lon=longitude) == (
        latitude,
        longitude,
    )


def invoke(
    tool,
    inputs,
    monkeypatch,
    capsys,
    *,
    include=("*",),
    as_of: str | None = None,
):
    spec = resolve_spec(all_catalog(), tool)
    assert spec is not None
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    include_list = list(include) if include is not None else None
    params: dict[str, object] = {}
    if include_list is not None:
        params["include"] = include_list
    if as_of is not None:
        params["as_of"] = as_of
    response = TestClient(api.app).post(
        spec.rest_path, json=inputs, params=params or None
    )
    args = [tool, *(["--include", *include_list] if include_list is not None else ())]
    if as_of is not None:
        args.extend(["--as-of", as_of])
    for key, value in inputs.items():
        if value is None:
            # CLI optional flags represent JSON null by omission.
            continue
        else:
            pass
        if isinstance(value, list):
            args.extend(["--" + key.replace("_", "-"), *map(str, value)])
            continue
        else:
            pass
        args.extend(
            [
                "--" + key.replace("_", "-"),
                str(value).lower() if isinstance(value, bool) else str(value),
            ]
        )
    code = run(args)
    local = json.loads(capsys.readouterr().out)

    async def call():
        async with Client(mcp_app) as client:
            mcp_args: dict[str, object] = (
                {**inputs, "include": include_list}
                if include_list is not None
                else dict(inputs)
            )
            if as_of is not None:
                mcp_args["as_of"] = as_of
            return await call_calculation(
                client,
                tool,
                mcp_args,
                raise_on_error=False,
            )

    protocol = asyncio.run(call())
    return (
        response,
        code,
        protocol,
        [response.json(), local, protocol.structured_content],
    )


def test_zero_gps_coordinates_drive_the_actual_chart_on_every_transport(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    response, code, protocol, outputs = invoke(
        "suzhan",
        {
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 20,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "UTC",
            "analysis_latitude": 0,
            "analysis_longitude": 0,
        },
        monkeypatch,
        capsys,
    )
    assert response.status_code == 200 and code == 0 and not protocol.is_error
    for output in outputs:
        assert (
            output["params"]["birth_latitude"]
            == output["analysis_context"]["latitude"]
            == 0
        )
        assert (
            output["params"]["birth_longitude"]
            == output["analysis_context"]["longitude"]
            == 0
        )
    assert outputs[0]["chart"] == outputs[1]["chart"] == outputs[2]["chart"]


@pytest.mark.parametrize(
    "coordinates",
    [
        {"analysis_latitude": 31.2167},
        {"analysis_longitude": 121.4667},
        {"house_system": "equal_mc"},
        {"analysis_latitude": 31.2167, "analysis_longitude": None},
        {"analysis_latitude": 0},
        {"analysis_longitude": 0},
    ],
)
def test_timed_suzhan_requires_both_confirmed_coordinate_components(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], coordinates
) -> None:
    response, code, protocol, outputs = invoke(
        "suzhan",
        {
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 20,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "UTC",
            **coordinates,
        },
        monkeypatch,
        capsys,
    )
    assert response.status_code == 400 and code == 1 and protocol.is_error
    for output in outputs:
        assert output["error_code"] == "validation_error"
        assert "完整经纬度" in output["error"]
        assert "run_metadata" not in output


@pytest.mark.parametrize(
    "coordinates",
    [
        {"analysis_latitude": "0", "analysis_longitude": 0},
        {"analysis_latitude": 0, "analysis_longitude": "0"},
    ],
)
def test_timed_suzhan_accepts_mixed_explicit_coordinate_sources(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], coordinates
) -> None:
    response, code, protocol, outputs = invoke(
        "suzhan",
        {
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 20,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "UTC",
            **coordinates,
        },
        monkeypatch,
        capsys,
    )
    assert response.status_code == 200 and code == 0 and not protocol.is_error
    assert outputs[0]["chart"] == outputs[1]["chart"] == outputs[2]["chart"]
    assert all(
        output["params"]["birth_latitude"] == output["params"]["birth_longitude"] == 0
        for output in outputs
    )


@pytest.mark.parametrize(
    "coordinates", [{}, {"analysis_latitude": None, "analysis_longitude": None}]
)
def test_timed_suzhan_keeps_calendar_clock_without_coordinates(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    coordinates: dict[str, None],
) -> None:
    response, code, protocol, outputs = invoke(
        "suzhan",
        {
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 20,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "UTC",
            **coordinates,
        },
        monkeypatch,
        capsys,
    )
    assert response.status_code == 200 and code == 0 and not protocol.is_error
    for output in outputs:
        assert output["chart"] == {} and output["astronomy"] == {}
        assert output["params"]["calculation_mode"] == "calendar_with_clock"
        assert output["params"]["birth_time_imputed"] is False
        assert output["params"]["coordinates_applied"] is False


@pytest.mark.parametrize(
    "unknown_time",
    [
        {},
        {"analysis_hour": None, "analysis_latitude": None, "analysis_longitude": None},
    ],
)
def test_untimed_suzhan_keeps_date_only_mode_without_coordinates(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], unknown_time
) -> None:
    response, code, protocol, outputs = invoke(
        "suzhan",
        {
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 20,
            "analysis_timezone": "UTC",
            **unknown_time,
        },
        monkeypatch,
        capsys,
    )
    assert response.status_code == 200 and code == 0 and not protocol.is_error
    for output in outputs:
        assert output["chart"] == {} and output["astronomy"] == {}
        assert output["params"]["calculation_mode"] == "calendar_date_only"
        assert output["params"]["birth_time_imputed"] is False
        assert output["params"]["coordinates_applied"] is False


@pytest.mark.parametrize(
    "changes",
    [
        {"analysis_longitude": 190},
        {"analysis_latitude": 95},
        {"analysis_longitude": -181},
    ],
)
def test_bad_calendar_coordinates_fail_identically(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], changes
) -> None:
    response, code, protocol, outputs = invoke(
        "lunar_calendar_time",
        {
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 20,
            "analysis_hour": 12,
            "analysis_minute": 0,
            **changes,
        },
        monkeypatch,
        capsys,
    )
    assert response.status_code == 422 and code == 1 and protocol.is_error
    assert all(output["error_code"] == "validation_error" for output in outputs)
    assert all("run_metadata" not in output for output in outputs)


@pytest.mark.parametrize(
    "year,month,day,hour,minute,reason",
    [
        (2024, 3, 10, 2, 30, "nonexistent local time"),
        (2024, 11, 3, 1, 30, "ambiguous local time"),
    ],
)
@pytest.mark.parametrize("use_true_solar_time", [True, False])
def test_nongli_rejects_unresolved_civil_clock_on_every_transport(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    year: int,
    month: int,
    day: int,
    hour: int,
    minute: int,
    reason: str,
    use_true_solar_time: bool,
) -> None:
    response, code, protocol, outputs = invoke(
        "lunar_calendar_time",
        {
            "analysis_year": year,
            "analysis_month": month,
            "analysis_day": day,
            "analysis_hour": hour,
            "analysis_minute": minute,
            "analysis_timezone": "America/New_York",
            "use_true_solar_time": use_true_solar_time,
        },
        monkeypatch,
        capsys,
    )
    assert response.status_code == 400 and code == 1 and protocol.is_error
    for output in outputs:
        assert output["error_code"] == "validation_error"
        assert output["retryable"] is False
        assert reason in output["error"]
        assert "run_metadata" not in output


@pytest.mark.parametrize(
    "year,month,day,hour,minute,lunar_day,year_pillar,month_pillar",
    [
        (2024, 2, 4, 16, 25, (12, 25), "癸卯", "乙丑"),
        (2024, 2, 4, 16, 29, (12, 25), "甲辰", "丙寅"),
        (2024, 2, 10, 0, 10, (1, 1), "甲辰", "丙寅"),
    ],
)
def test_lunar_calendar_separates_civil_season_and_solar_day_across_surfaces(
    year: int,
    month: int,
    day: int,
    hour: int,
    minute: int,
    lunar_day: tuple[int, int],
    year_pillar: str,
    month_pillar: str,
    surface_calls,
) -> None:
    # At 60°E the solar clock is hours behind the civil time in UTC+8.
    response, protocol, code, cli = surface_calls(
        SPECS["lunar_calendar_time"],
        {
            "analysis_year": year,
            "analysis_month": month,
            "analysis_day": day,
            "analysis_hour": hour,
            "analysis_minute": minute,
            "analysis_timezone": "Asia/Shanghai",
            "analysis_longitude": 60,
            "use_true_solar_time": True,
        },
        projection={
            "fields": [
                "year_ganzhi",
                "month_ganzhi",
                "month_int",
                "day_int",
                "analysis_context.corrected_datetime",
            ],
        },
        rest_as_of=AS_OF,
    )
    assert response.status_code == 200 and code == 0 and not protocol.is_error
    assert (
        canonical_json(response.json())
        == canonical_json(protocol.structured_content)
        == canonical_json(cli)
    )
    assert (cli["year_ganzhi"], cli["month_ganzhi"]) == (year_pillar, month_pillar)
    assert (cli["month_int"], cli["day_int"]) == lunar_day
    assert (
        cli["analysis_context"]["corrected_datetime"]
        < f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}"
    )


def test_nongli_uses_selected_fold_for_seasonal_elapsed_time(surface_calls) -> None:
    inputs = {
        "analysis_year": 2024,
        "analysis_month": 11,
        "analysis_day": 3,
        "analysis_hour": 1,
        "analysis_minute": 30,
        "analysis_timezone": "America/New_York",
        "use_true_solar_time": False,
    }
    elapsed_days = []
    for offset in ("-04:00", "-05:00"):
        response, protocol, code, cli = surface_calls(
            SPECS["lunar_calendar_time"],
            {**inputs, "analysis_utc_offset": offset},
            projection={"include": ["*"]},
        )
        assert response.status_code == 200 and code == 0 and not protocol.is_error
        http = response.json()
        assert business(http) == business(cli) == business(protocol.structured_content)
        elapsed_days.append(
            http["calendar_context"]["solar_term_delta"]["days_since_current"]
        )
    assert elapsed_days[1] - elapsed_days[0] == pytest.approx(1 / 24, abs=0.0001)


def test_unknown_gender_still_delivers_hourly_facts_on_every_transport(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    response, code, protocol, outputs = invoke(
        "bazi_timing",
        dict(
            scope="hourly",
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            birth_hour=10,
            gender="unknown",
            birth_timezone="Asia/Shanghai",
            use_true_solar_time=False,
            analysis_year=2026,
            analysis_month=10,
            analysis_day=20,
            analysis_hour=12,
        ),
        monkeypatch,
        capsys,
    )
    assert response.status_code == 200 and code == 0 and not protocol.is_error
    for output in outputs:
        hour = output["liushi"]
        assert hour["branch"] == "午"
        assert hour["pillar"] == hour["stem"] + hour["branch"]
        assert output["analysis_calendar"]["analysis_date_context"]


def test_removed_rollover_switch_is_rejected_on_every_transport(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    response, code, protocol, outputs = invoke(
        "lunar_calendar_time",
        {
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 20,
            "analysis_hour": 23,
            "analysis_minute": 30,
            "after23_new_day": False,
        },
        monkeypatch,
        capsys,
    )
    assert response.status_code == 422 and code == 2 and protocol.is_error
    assert outputs[0]["error_code"] == outputs[2]["error_code"] == "validation_error"
    assert outputs[1]["error_code"] == "usage_error"


@pytest.mark.parametrize(
    "tool,inputs,canonical,removed",
    [
        (
            "solar_terms_for_year",
            {"analysis_year": 2028},
            "solar_terms",
            {"jieqi24", "jieqi_year"},
        ),
        (
            "lunar_calendar_time",
            {
                "analysis_year": 2028,
                "analysis_month": 4,
                "analysis_day": 1,
                "analysis_hour": 9,
                "analysis_minute": 0,
            },
            "time_ganzhi",
            {"year", "time"},
        ),
        ("gua_lookup", {"queries": ["111", "000"]}, "results", {"111", "000"}),
    ],
)
def test_canonical_helper_results_agree_without_duplicate_fields(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tool: str,
    inputs,
    canonical: str,
    removed,
) -> None:
    response, code, protocol, outputs = invoke(tool, inputs, monkeypatch, capsys)
    assert response.status_code == 200 and code == 0 and not protocol.is_error
    assert all(removed.isdisjoint(output) for output in outputs)
    assert outputs[0][canonical] == outputs[1][canonical] == outputs[2][canonical]


def test_default_solar_term_year_preserves_requested_filter(surface_calls) -> None:
    response, protocol, code, cli = surface_calls(
        SPECS["solar_terms_for_year"],
        {"analysis_year": 2028, "jieqis": ["春分", "未知节气", "冬至"]},
    )
    assert response.status_code == 200 and code == 0 and not protocol.is_error
    http = response.json()
    assert business(http) == business(cli) == business(protocol.structured_content)
    assert [term["name"] for term in http["solar_terms"]] == ["春分", "冬至"]
    assert all(term["datetime_with_offset"] for term in http["solar_terms"])
    assert http["warnings"] == ["未识别的节气名称：未知节气"]
    assert "selected_jieqi" not in http and "result_delivery" not in http


def test_birth_strength_uses_one_assessment_on_every_transport(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    response, code, protocol, outputs = invoke(
        "bazi_birth_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "gender": "male",
            "use_true_solar_time": False,
        },
        monkeypatch,
        capsys,
        include=["*"],
        as_of=AS_OF,
    )
    assert response.status_code == 200 and code == 0 and not protocol.is_error
    births = [business(output) for output in outputs]
    assert births[0] == births[1] == births[2]
    for birth in births:
        assert "element_distribution_adjusted" not in birth
        assert "element_relations" not in birth
        assert "classical_adjudication" not in birth["day_master"]
        strength_model = birth["strength_model"]
        assert strength_model["status"] == "adjudicated"
        assert strength_model["strength_level"] == "balanced"
        assert (
            strength_model["basis"] == "engineering_weights_not_unique_classical_rule"
        )
        assert birth["element_seasonal_phase"] == {
            "wood": "resting",
            "fire": "prosperous",
            "earth": "prime",
            "metal": "dead",
            "water": "imprisoned",
        }
