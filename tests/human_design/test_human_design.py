"""Human Design mechanics, PHS/Environment/Cognition, Cross, Composite, Transit, and Oracle tests."""

import json
import subprocess
import time
from copy import deepcopy

import pytest

from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.core.human_design import depth, mechanics
from fatebridge.services.human_design import calculate_human_design
from fatebridge.services.tool_catalog import all_catalog


def test_rave_mandala_exact_boundaries() -> None:
    cases = [
        (302.0, 41, 1, 1, 1, 1),
        (301.9999, 60, 6, 6, 6, 5),
        (307.625, 19, 1, 1, 1, 1),
        (0.0, 25, 2, 6, 2, 2),
    ]
    for lon, gate, line, color, tone, base in cases:
        act = mechanics.longitude_activation(lon)
        assert (act["gate"], act["line"], act["color"], act["tone"], act["base"]) == (
            gate,
            line,
            color,
            tone,
            base,
        )


def test_reference_tables_integrity_in_unit_tests() -> None:
    ref = depth.depth_reference()
    assert len(ref["gates"]) == 64
    for row in ref["gates"]:
        assert len(row["line_polarities"]) == 6
        assert set(row["cross_identifiers"]) == {"right", "juxtaposition", "left"}
    assert len(mechanics.CHANNELS) == 36
    assert len(mechanics.GATE_CENTER) == 64


def test_oracle_1990_05_15_and_new_phs_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_subprocess(*args, **kwargs):
        raise AssertionError("Subprocess spawning is forbidden in Human Design")

    monkeypatch.setattr(subprocess, "Popen", no_subprocess)

    t0 = time.perf_counter()
    res = calculate_human_design(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        node_mode="true",
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert "error" not in res
    assert elapsed_ms < 25.0  # well under target (<10ms warm)

    expected_design_prefix = (
        "1990-02-15T02:19:39"
        if res["calculation_policy"]["ephemeris_model"] == "swieph"
        else "1990-02-15T02:19:40"
    )
    assert res["design_utc"].startswith(expected_design_prefix)
    p_sun = next(a for a in res["activations"]["personality"] if a["id"] == "sun")
    d_sun = next(a for a in res["activations"]["design"] if a["id"] == "sun")
    assert res["calculation_policy"]["ephemeris_policy"] == "auto"
    assert "require_swiss_files" not in res["calculation_policy"]
    expected_ids = {
        "sun",
        "earth",
        "north_node",
        "south_node",
        "moon",
        "mercury",
        "venus",
        "mars",
        "jupiter",
        "saturn",
        "uranus",
        "neptune",
        "pluto",
    }
    for side in ("personality", "design"):
        acts = res["activations"][side]
        assert {a["id"] for a in acts} == expected_ids
        assert all("body" not in a for a in acts)
        derived = {a["id"]: a["derived_from"] for a in acts if a.get("derived_from")}
        assert derived == {"earth": "sun", "south_node": "north_node"}
    assert [a["body_pair"] for a in res["variables"]["arrows"]] == [
        ["sun", "earth"],
        ["north_node", "south_node"],
        ["sun", "earth"],
        ["north_node", "south_node"],
    ]
    for fixing in res["depth_evidence"]["line_fixings"]:
        assert fixing["body"] in expected_ids
        for role_key in ("exaltation_planet", "detriment_planet"):
            if fixing[role_key] is not None:
                assert fixing[role_key] in expected_ids
        for role in ("exaltation", "detriment"):
            for trigger in fixing["fixing_planets"][role]:
                assert trigger["body"] in expected_ids
    assert (p_sun["longitude"] - d_sun["longitude"]) % 360 == pytest.approx(
        88.0, abs=1e-7
    )
    assert (
        p_sun["gate"],
        p_sun["line"],
        p_sun["color"],
        p_sun["tone"],
        p_sun["base"],
    ) == (23, 6, 4, 4, 5)
    assert (
        d_sun["gate"],
        d_sun["line"],
        d_sun["color"],
        d_sun["tone"],
        d_sun["base"],
    ) == (30, 2, 5, 3, 4)
    assert res["bodygraph"]["type"] == "projector"
    assert res["bodygraph"]["authority"] == "emotional"
    assert res["profile"] == "6/2"
    assert res["bodygraph"]["definition"]["kind"] == "split"
    assert res["incarnation_cross"]["gates"] == [23, 43, 30, 29]
    assert res["incarnation_cross"]["name"] == "Left Angle Cross of Dedication"
    assert res["variables"]["code"] == "PRR DLL"

    # PHS Determination, Environment, Motivation, View, Cognition, Sense
    v = res["variables"]
    assert v["phs_determination"]["color"] == 5
    assert v["phs_determination"]["determination"] == "Sound"
    assert v["phs_determination"]["sub_type"] == "High"
    assert v["environment"]["color"] in range(1, 7)
    assert v["cognition"] == {"tone": 3, "name": "Outer Vision"}
    assert v["sense"] == {"tone": 4, "name": "Meditation"}
    assert v["motivation"]["source_term"] == "Need"

    # No prose leakage
    assert "interpretation" not in res
    assert all("reading" not in row for row in res["depth_evidence"]["line_fixings"])

    hd_spec = next(s for s in all_catalog() if s.name == "human_design")
    hd_raw = execute_with_receipt(
        hd_spec,
        hd_spec.request_model.model_validate(
            {
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 14,
                "birth_minute": 30,
                "birth_timezone": "Asia/Shanghai",
                "node_mode": "true",
            }
        ),
    )
    hd_default = deliver_response(deepcopy(hd_raw), spec=hd_spec)
    default_bytes = len(json.dumps(hd_default, ensure_ascii=False).encode("utf-8"))
    assert default_bytes <= 10240
    assert "activations" in hd_default["run_metadata"]["omitted_views"]
    assert "depth_evidence" in hd_default["run_metadata"]["omitted_views"]
    hd_full = deliver_response(deepcopy(hd_raw), spec=hd_spec, include=["*"])
    assert {k: v for k, v in hd_full.items() if k != "run_metadata"} == {
        k: v for k, v in hd_raw.items() if k != "run_metadata"
    }
    hd_act = deliver_response(deepcopy(hd_raw), spec=hd_spec, include=["activations"])
    assert hd_act["activations"] == hd_raw["activations"]
    assert hd_act["bodygraph"]["centers"] == hd_raw["bodygraph"]["centers"]
    assert hd_act["profile"] == hd_raw["profile"]


def test_composite_transit_cycles_and_sensitivity() -> None:
    res = calculate_human_design(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        birth_time_uncertainty_minutes=5,
        cycle_reference_datetime="2020-01-01T00:00:00Z",
        analysis_datetime="2026-06-01T00:00:00Z",
        partner={
            "birth_year": 1992,
            "birth_month": 8,
            "birth_day": 20,
            "birth_hour": 9,
            "birth_minute": 15,
            "birth_timezone": "Asia/Shanghai",
        },
    )
    assert res["birth_time_sensitivity"]["sample_count"] == 21
    for variant in res["birth_time_sensitivity"]["activation_variants"]:
        assert variant["body"] == variant["body"].lower()
    assert res["cycle_summary"]["status"] in {"computed_finite_search", "partial"}
    saturn = next(b for b in res["cycle_summary"]["bodies"] if b["body"] == "saturn")
    assert {b["body"] for b in res["cycle_context"]["bodies"]} == {
        "saturn",
        "uranus",
        "chiron",
    }
    assert (
        saturn["status"] == "sampled_search_completed" and saturn["contact_count"] >= 1
    )
    assert "newly_activated_channels" in res["transit_overlay"]
    assert all(
        "id" in a and "body" not in a and a["id"] == a["id"].lower()
        for a in res["transit_overlay"]["transit_activations"]
    )
    assert "electromagnetic" in res["composite"]["connection_channels"]

    hd_spec = next(s for s in all_catalog() if s.name == "human_design")
    heavy_raw = execute_with_receipt(
        hd_spec,
        hd_spec.request_model.model_validate(
            {
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 14,
                "birth_minute": 30,
                "birth_timezone": "Asia/Shanghai",
                "birth_time_uncertainty_minutes": 5,
                "cycle_reference_datetime": "2020-01-01T00:00:00Z",
                "analysis_datetime": "2026-06-01T00:00:00Z",
                "partner": {
                    "birth_year": 1992,
                    "birth_month": 8,
                    "birth_day": 20,
                    "birth_hour": 9,
                    "birth_minute": 15,
                    "birth_timezone": "Asia/Shanghai",
                },
            }
        ),
    )
    heavy_default = deliver_response(deepcopy(heavy_raw), spec=hd_spec)
    assert len(json.dumps(heavy_default, ensure_ascii=False).encode("utf-8")) <= 10240
    heavy_full = deliver_response(deepcopy(heavy_raw), spec=hd_spec, include=["*"])
    assert {k: v for k, v in heavy_full.items() if k != "run_metadata"} == {
        k: v for k, v in heavy_raw.items() if k != "run_metadata"
    }


def test_default_birth_minute_and_birth_place_resolution() -> None:
    from pydantic import ValidationError

    from fatebridge.core.requests.human_design import HumanDesignRequest

    req = HumanDesignRequest.model_validate(
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 14,
            "birth_place": "北京",
        }
    )
    assert req.birth_minute == 0
    assert req.birth_timezone == "Asia/Shanghai"
    assert req.ephemeris_policy == "auto"

    with pytest.raises(ValidationError):
        HumanDesignRequest.model_validate(
            {
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 14,
            }
        )

    with pytest.raises(ValidationError):
        HumanDesignRequest.model_validate(
            {
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 14,
                "birth_timezone": "Asia/Shanghai",
                "require_swiss_files": False,
            }
        )

    hd_spec = next(s for s in all_catalog() if s.name == "human_design")
    via_place = execute_with_receipt(hd_spec, req)
    via_explicit = calculate_human_design(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_minute=0,
        birth_timezone="Asia/Shanghai",
        ephemeris_policy="auto",
    )
    assert via_place["birth_utc"] == via_explicit["birth_utc"]
    assert via_place["profile"] == via_explicit["profile"]
    assert via_place["calculation_policy"]["birth_timezone"] == "Asia/Shanghai"
    assert via_place["calculation_policy"]["ephemeris_policy"] == "auto"

    # Direct service call with birth_place, omitted birth_minute, and partner birth_place
    direct = calculate_human_design(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_place="北京",
        partner={
            "birth_year": 1992,
            "birth_month": 8,
            "birth_day": 20,
            "birth_hour": 9,
            "birth_place": "北京",
        },
    )
    assert "error" not in direct
    assert direct["birth_utc"] == via_explicit["birth_utc"]
    assert "electromagnetic" in direct["composite"]["connection_channels"]
