"""Tests for Taiyi solar-anchor selection, provenance, and cache immutability."""

import asyncio
import json
from copy import deepcopy
from datetime import datetime

import pytest
import swisseph as swe
from fastapi.testclient import TestClient
from fastmcp import Client

import fatebridge.api as api
from fatebridge.application.examples import evidence_views
from fatebridge.application.tool_catalog import all_catalog
from fatebridge.cli import run
from fatebridge.core.contracts.taiyi import Taiyi
from fatebridge.core.ephemeris_runtime import ephemeris_call
from fatebridge.mcp_server import create_mcp_app
from fatebridge.services.sanshi import (
    calculate_sanshiunited_analysis,
    calculate_taiyi_analysis,
)
from tests.support.transports import call_calculation

PROFILES = [
    ("month", None),
    ("month", "key_month_tianzheng_jie_v1"),
    ("day", None),
    ("hour", None),
    ("hour", "key_hour_winter_jiazi_v1"),
]
FALLBACK_PROVIDER = "swisseph"
FALLBACK_MODEL = "moshier"


@pytest.fixture(autouse=True)
def controlled_de441_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("FATEBRIDGE_SOLAR_TERM_MODEL", "native")
    monkeypatch.setenv("SE_EPHE_PATH", str(tmp_path))
    monkeypatch.delenv("FATEBRIDGE_JPL_FILE", raising=False)
    monkeypatch.delenv("FATEBRIDGE_DE441_DIR", raising=False)


def options(mode, profile):
    return {
        "calculation_mode": mode,
        **(
            {("hour_profile" if mode == "hour" else "month_profile"): profile}
            if profile
            else {}
        ),
    }


def inputs(tool, mode, profile):
    selected = options(mode, profile)
    if tool == "taiyi":
        return dict(
            analysis_year=2026,
            analysis_month=10,
            analysis_day=25,
            analysis_hour=12,
            analysis_timezone="+08:00",
            use_true_solar_time=False,
            **selected,
        )
    return dict(
        analysis_year=2026,
        analysis_month=10,
        analysis_day=25,
        analysis_hour=12,
        analysis_timezone="+08:00",
        use_true_solar_time=False,
        taiyi_options=selected,
    )


@pytest.mark.parametrize("mode,profile", PROFILES)
@pytest.mark.parametrize("tool", ["taiyi", "sanshiunited"])
def test_all_source_anchor_profiles_keep_same_run_models_and_text(
    tool: str, mode, profile
) -> None:
    fn = (
        calculate_taiyi_analysis if tool == "taiyi" else calculate_sanshiunited_analysis
    )
    result = fn(**inputs(tool, mode, profile))
    board = result if tool == "taiyi" else result["taiyi"]
    Taiyi.model_validate(board)
    anchors = board["solar_anchors"]
    winter_expected = profile == "key_hour_winter_jiazi_v1" or mode == "day"
    assert set(anchors) == (
        {"boundary", "winter_origin"} if winter_expected else {"boundary"}
    )
    for value in anchors.values():
        assert value["resolution_provider"] == FALLBACK_PROVIDER
        assert value["ephemeris_model"] == FALLBACK_MODEL
        assert "civil_point" in value
        assert "comparison_policy" in value
    assert anchors["boundary"]["name"] == board["calendar_rules"]["anchor_name"]
    assert (
        anchors["boundary"]["datetime_with_offset"]
        == board["calendar_rules"]["anchor_utc"]
    )
    assert board["calendar_summary"]["anchor_ephemeris_model"] == FALLBACK_MODEL
    assert (
        "winter_anchor_ephemeris_model" in board["calendar_summary"]
    ) == winter_expected


def test_source_record_mutation_cannot_poison_the_cached_term() -> None:
    args = inputs("taiyi", "day", None)
    first = calculate_taiyi_analysis(**args)
    expected = deepcopy(first["solar_anchors"])
    for value in first["solar_anchors"].values():
        value["name"] = "tampered"
    second = calculate_taiyi_analysis(**args)
    assert second["solar_anchors"] == expected


def test_year_count_does_not_invent_an_unused_solar_anchor() -> None:
    result = calculate_taiyi_analysis(**inputs("taiyi", "year", None))
    assert "solar_anchors" not in result
    assert "anchor_ephemeris_model" not in result["calendar_summary"]


@pytest.mark.parametrize("tool", ["taiyi", "sanshi_combined_chart"])
@pytest.mark.parametrize(
    "mode,profile", [("day", None), ("hour", "key_hour_winter_jiazi_v1")]
)
def test_actual_rest_mcp_cli_and_same_run_source_view(
    tool: str,
    mode: str,
    profile: str | None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    spec = next(s for s in all_catalog() if s.name == tool)
    values = inputs("taiyi" if tool == "taiyi" else "sanshiunited", mode, profile)
    fields = (
        evidence_views(spec)["solar_anchors"]["fields"]
        if tool == "taiyi"
        else ["taiyi.solar_anchors", "taiyi.solar_anchor_scope"]
    )
    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    with TestClient(api.app) as client:
        r = client.post(
            spec.rest_path,
            json=values,
            params=[("fields", f) for f in fields] + [("format", "json")],
        )
    assert r.status_code == 200, r.text
    extract = (
        (lambda payload: {k: v for k, v in payload.items() if k != "run_metadata"})
        if tool == "taiyi"
        else (lambda payload: payload["taiyi"])
    )
    expected = extract(r.json())
    argv = [spec.name, "--fields", *fields, "--format", "json"]
    for key, value in values.items():
        if key == "use_true_solar_time":
            argv += ["--use-true-solar-time", "false"]
        else:
            argv += [
                "--" + key.replace("_", "-"),
                json.dumps(value) if isinstance(value, dict) else str(value),
            ]
    assert run(argv) == 0
    assert extract(json.loads(capsys.readouterr().out)) == expected

    async def call():
        async with Client(create_mcp_app()) as client:
            response = await call_calculation(
                client,
                spec.name,
                {**values, "fields": fields},
                raise_on_error=False,
            )
            full = response.structured_content
            assert extract(full) == expected

    asyncio.run(call())


def test_native_moshier_probe_selects_the_de441_calendar_anchor() -> None:
    result = calculate_taiyi_analysis(
        analysis_year=2026,
        analysis_month=10,
        analysis_day=25,
        analysis_hour=12,
        analysis_timezone="+08:00",
        use_true_solar_time=False,
        calculation_mode="day",
    )
    board = result
    assert "solar_anchors" in board
    boundary = board["solar_anchors"]["boundary"]
    dt = datetime.fromisoformat(boundary["datetime_with_offset"])
    jd_tt = swe.julday(dt.year, dt.month, dt.day, dt.hour + dt.minute / 60.0)
    _, native_flags = ephemeris_call("calc", jd_tt, swe.SUN, swe.FLG_SWIEPH)
    assert native_flags == swe.FLG_MOSEPH
    assert boundary["resolution_provider"] == FALLBACK_PROVIDER
    assert boundary["ephemeris_model"] == FALLBACK_MODEL
    assert board["calendar_summary"]["anchor_ephemeris_model"] == FALLBACK_MODEL
