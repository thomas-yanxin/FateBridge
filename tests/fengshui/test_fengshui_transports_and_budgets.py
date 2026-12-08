"""Three-surface parity (REST/MCP/CLI), include/default_omit delivery, latency, and budget tests."""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pytest
from fastmcp import Client
from pydantic import ValidationError

import fatebridge.mcp_server as mcp
from fatebridge.application.description import describe_brief_spec
from fatebridge.application.examples import evidence_views, example_input
from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.cli import run
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.core.fengshui.bazhai import minggua
from fatebridge.core.fengshui.models import (
    AnnualRequest,
    MingguaRequest,
    MonthlyRequest,
)
from fatebridge.core.fengshui.zibai import annual_stars, monthly_stars
from fatebridge.core.schema_cache import model_schema
from fatebridge.services.tool_catalog import all_catalog
from tests.fixtures.fengshui import payload
from tests.support.fengshui_transports import SPECS, mcp_call
from tests.support.transports import business as without_transport
from tests.support.transports import rest_client

AS_OF = "2026-10-12T12:00:00+08:00"

STANDALONE_TOOLS = (
    "fengshui_directions",
    "fengshui_minggua",
    "fengshui_school_analysis",
    "fengshui_flying_stars",
)

LIGHT_STANDALONE_TOOLS = (
    "fengshui_directions",
    "fengshui_minggua",
    "fengshui_flying_stars",
)

_CASE_TOOL_OVERRIDES: dict[str, tuple[str, dict[str, object]]] = {
    "bazhai": ("school_analysis", {"school": "bazhai"}),
    "jinsuo": ("school_analysis", {"school": "jinsuo"}),
    "annual_stars": ("flying_stars", {"scope": "annual"}),
    "monthly_stars": ("flying_stars", {"scope": "monthly"}),
    "xuankong_house_chart": ("flying_stars", {"scope": "house_chart"}),
}


def _spec_and_inputs(name: str) -> tuple[Any, dict[str, Any]]:
    if name in _CASE_TOOL_OVERRIDES:
        tool_key, extra = _CASE_TOOL_OVERRIDES[name]
        return SPECS[tool_key], {**extra, **payload(name)}
    return SPECS[name], payload(name)


TARGETED_INCLUDES: dict[str, list[str]] = {
    "directions": ["layers.directions.directions"],
    "minggua": ["layers.minggua.time_context"],
    "bazhai": ["layers.bazhai.occupants.*.candidates.*.sectors"],
    "jinsuo": ["layers.jinsuo.twenty_four_mountains"],
    "annual_stars": ["layers.annual_stars.time_context.timing"],
    "monthly_stars": ["layers.monthly_stars.daily_stars.palaces"],
    "xuankong_house_chart": [
        "layers.xuankong_natal.candidates.*.structure.classical_patterns"
    ],
    "assess": ["layout_analysis.element_relationships"],
}


def _assert_isomorphic_subset(subset: object, full: object, *, path: str = "") -> None:
    if isinstance(subset, dict) and isinstance(full, dict):
        for key, value in subset.items():
            if path == "run_metadata" and key in {"omitted_fields", "omitted_views"}:
                continue
            if path == "" and key == "summary":
                continue
            assert key in full, f"unexpected key {path}.{key} absent from full output"
            _assert_isomorphic_subset(
                value,
                full[key],
                path=f"{path}.{key}" if path else str(key),
            )
        return
    if isinstance(subset, list) and isinstance(full, list):
        assert len(subset) == len(full), f"length mismatch at {path}"
        for idx, (left, right) in enumerate(zip(subset, full)):
            _assert_isomorphic_subset(left, right, path=f"{path}[{idx}]")
        return
    assert subset == full, f"value mismatch at {path}: {subset!r} != {full!r}"


@pytest.mark.parametrize(
    "name",
    [
        "directions",
        "minggua",
        "bazhai",
        "jinsuo",
        "annual_stars",
        "monthly_stars",
        "xuankong_house_chart",
        "assess",
    ],
)
def test_three_surface_parity_default_full_and_include(
    name: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    spec, inputs = _spec_and_inputs(name)
    targeted = TARGETED_INCLUDES[name]

    modes: list[tuple[str, list[str] | None]] = [
        ("default", None),
        ("full", ["*"]),
        ("targeted", targeted),
    ]
    raw_by_mode: dict[str, dict[str, Any]] = {}

    for mode, include_items in modes:
        params: list[tuple[str, str]] = [("as_of", AS_OF)]
        mcp_req: dict[str, object] = {
            "tool": spec.name,
            "arguments": inputs,
            "as_of": AS_OF,
        }
        cli_flags: list[str] = ["--as-of", AS_OF]
        if include_items is not None:
            params.extend(("include", item) for item in include_items)
            mcp_req["include"] = include_items
            cli_flags.extend(["--include", *include_items])

        http = rest_client(monkeypatch).post(
            spec.rest_path,
            json=inputs,
            params=params,
        )
        assert http.status_code == 200, http.text

        async def _mcp(request_payload: dict[str, object] = mcp_req) -> Any:
            async with Client(mcp.app) as client:
                return await client.call_tool("run_calculation", request_payload)

        protocol = asyncio.run(_mcp())
        assert not protocol.is_error
        req_file = tmp_path / f"{name}_{mode}.json"
        req_file.write_text(json.dumps(inputs), encoding="utf-8")
        capsys.readouterr()
        code = run(
            [
                spec.name,
                "--request-file",
                str(req_file),
                *cli_flags,
            ]
        )
        assert code == 0
        cli_out = json.loads(capsys.readouterr().out)
        rest_json = http.json()
        mcp_json = protocol.structured_content
        assert (
            without_transport(rest_json)
            == without_transport(mcp_json)
            == without_transport(cli_out)
        )
        assert (
            rest_json["run_metadata"].get("omitted_fields")
            == mcp_json["run_metadata"].get("omitted_fields")
            == cli_out["run_metadata"].get("omitted_fields")
        )
        raw_by_mode[mode] = rest_json

    default_out = raw_by_mode["default"]
    full_out = raw_by_mode["full"]
    targeted_out = raw_by_mode["targeted"]

    assert "omitted_fields" not in full_out["run_metadata"]
    _assert_isomorphic_subset(
        without_transport(default_out), without_transport(full_out)
    )
    _assert_isomorphic_subset(
        without_transport(targeted_out), without_transport(full_out)
    )

    default_omitted = default_out["run_metadata"].get("omitted_fields", [])
    targeted_omitted = targeted_out["run_metadata"].get("omitted_fields", [])
    for item in targeted:
        assert item not in targeted_omitted
        if item in default_omitted:
            assert len(targeted_omitted) < len(default_omitted)


def test_invalid_projection_path_reports_constraints_available() -> None:
    res = asyncio.run(
        mcp_call(
            "directions",
            {
                "bearing_degrees": 0,
                "north_reference": "magnetic",
                "fields": ["layers.directions.nonexistent"],
            },
        )
    )
    assert res.is_error
    issue = res.structured_content["issues"][0]
    assert issue["code"] == "unknown_projection_path"
    assert "bearing" in issue["constraints"]["available"]


def test_invalid_include_path_reports_constraints_available_and_suggestions() -> None:
    res = asyncio.run(
        mcp_call(
            "directions",
            {
                "bearing_degrees": 0,
                "north_reference": "magnetic",
                "include": ["layers.directions.bearng"],
            },
        )
    )
    assert res.is_error
    issue = res.structured_content["issues"][0]
    assert issue["code"] == "unknown_projection_path"
    assert "bearing" in issue["constraints"]["available"]
    assert "bearing" in issue["constraints"]["suggestions"]


def test_include_and_fields_compose_and_view_fields_work_across_surfaces(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    spec = SPECS["directions"]
    inputs = payload("directions")

    http = rest_client(monkeypatch).post(
        spec.rest_path,
        json=inputs,
        params={"include": "*", "fields": "status"},
    )
    assert http.status_code == 200, http.text
    assert set(http.json()) == {"status", "run_metadata"}
    assert {"run_id", "tool_name", "engine"} <= set(http.json()["run_metadata"])

    mcp_res = asyncio.run(
        mcp_call(
            "directions",
            {**inputs, "include": ["*"], "fields": ["status"]},
        )
    )
    assert not mcp_res.is_error
    assert set(mcp_res.structured_content) == {"status", "run_metadata"}
    assert {"run_id", "tool_name", "engine"} <= set(
        mcp_res.structured_content["run_metadata"]
    )

    req_file = tmp_path / "compose.json"
    req_file.write_text(json.dumps(inputs), encoding="utf-8")
    capsys.readouterr()
    code = run(
        [
            spec.name,
            "--request-file",
            str(req_file),
            "--include",
            "*",
            "--fields",
            "status",
        ]
    )
    assert code == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert set(cli_out) == {"status", "run_metadata"}
    assert {"run_id", "tool_name", "engine"} <= set(cli_out["run_metadata"])

    # View-name + wildcard fields work directly on fengshui_flying_stars (house_chart)
    xk_spec = SPECS["flying_stars"]
    xk_raw = execute_with_receipt(
        xk_spec,
        xk_spec.request_model.model_validate(
            {"scope": "house_chart", **payload("xuankong_house_chart")}
        ),
        options=ExecutionOptions(as_of=AS_OF),
    )
    xk_proj = cast(
        dict[str, Any],
        deliver_response(xk_raw, spec=xk_spec, fields=["natal_candidates"]),
    )
    assert "flight_details" in xk_proj["layers"]["xuankong_natal"]["candidates"][0]
    assert "timing" in xk_proj["layers"]["xuankong_natal"]["period_context"]


def test_xuankong_evidence_views_via_include() -> None:
    spec = SPECS["flying_stars"]
    options = ExecutionOptions(as_of=AS_OF)
    req = spec.request_model.model_validate(
        {
            "scope": "house_chart",
            "house": {
                "object_id": "home",
                "facing_degrees": 64.5,
                "north_reference": "magnetic",
            },
            "period": {
                "basis": "construction_completion",
                "event_year": 2004,
                "evidence": "边界向与解盘测试",
            },
            "current_period_number": 9,
            "city_gate": {"reference_period_number": 9},
            "interpretation": {
                "fixed_lingzheng": {},
            },
        }
    )
    raw = execute_with_receipt(spec, req, options=options)

    default_out = cast(dict[str, Any], deliver_response(raw, spec=spec))
    assert (
        "palaces"
        not in default_out["layers"]["xuankong_natal"]["interpretation"]["candidates"][
            0
        ]
    )
    assert (
        "flight_details" not in default_out["layers"]["xuankong_natal"]["candidates"][0]
    )

    cand_out = cast(
        dict[str, Any],
        deliver_response(raw, spec=spec, include=["natal_candidates"]),
    )
    assert "flight_details" in cand_out["layers"]["xuankong_natal"]["candidates"][0]
    assert "timing" in cand_out["layers"]["xuankong_natal"]["period_context"]
    assert "layers.xuankong_natal.candidates.*.flight_details" not in cand_out[
        "run_metadata"
    ].get("omitted_fields", [])

    interp_out = cast(
        dict[str, Any],
        deliver_response(raw, spec=spec, include=["natal_interpretation"]),
    )
    assert (
        "palaces"
        in interp_out["layers"]["xuankong_natal"]["interpretation"]["candidates"][0]
    )
    assert "layers.xuankong_natal.interpretation.candidates.*.palaces" not in (
        interp_out["run_metadata"].get("omitted_fields", [])
    )


def test_wildcard_default_omit_over_empty_lists() -> None:
    options = ExecutionOptions(as_of=AS_OF)

    # Empty occupants=[] in fengshui_school_analysis(bazhai) must not emit occupants.* in omitted_fields,
    # and explicitly including the declared wildcard pattern must succeed cleanly.
    bz_spec = SPECS["school_analysis"]
    bz_req = bz_spec.request_model.model_validate(
        {
            "school": "bazhai",
            "house": {
                "object_id": "home",
                "facing_degrees": 180,
                "north_reference": "magnetic",
            },
            "occupants": [],
            "placements": [],
        }
    )
    bz_raw = execute_with_receipt(bz_spec, bz_req, options=options)
    bz_default = cast(dict[str, Any], deliver_response(bz_raw, spec=bz_spec))
    bz_omitted_views = bz_default["run_metadata"].get("omitted_views") or []
    assert "occupant_sectors" not in bz_omitted_views
    bz_inc = cast(
        dict[str, Any],
        deliver_response(
            bz_raw,
            spec=bz_spec,
            include=["layers.bazhai.occupants.*.candidates.*.sectors"],
        ),
    )
    assert bz_inc["layers"]["bazhai"]["occupants"] == []

    # Empty candidates=[] on partial fengshui_flying_stars(house_chart) behaves identically.
    xk_spec = SPECS["flying_stars"]
    xk_req = xk_spec.request_model.model_validate({"scope": "house_chart"})
    xk_raw = execute_with_receipt(xk_spec, xk_req, options=options)
    xk_default = cast(dict[str, Any], deliver_response(xk_raw, spec=xk_spec))
    xk_omitted_fields = xk_default.get("run_metadata", {}).get("omitted_fields") or []
    assert "layers.xuankong_natal.candidates.*.flight_details" not in xk_omitted_fields
    xk_inc = cast(
        dict[str, Any],
        deliver_response(
            xk_raw,
            spec=xk_spec,
            include=["layers.xuankong_natal.candidates.*.flight_details"],
        ),
    )
    assert xk_inc["layers"]["xuankong_natal"]["candidates"] == []


def test_latency_and_payload_and_schema_budgets() -> None:
    options = ExecutionOptions(as_of=AS_OF)
    for spec in [s for s in all_catalog() if s.family == "fengshui"]:
        ex = example_input(spec)
        if ex is None:
            ex = {"analysis_datetime": "2026-02-04T12:00:00+08:00"}
        req = spec.request_model.model_validate(ex)
        svc_fn, pos, kw = spec.bind(req)
        svc_fn(*pos, **kw)
        t0 = time.process_time()
        for _ in range(25):
            svc_fn(*pos, **kw)
        svc_ms = (time.process_time() - t0) * 1000 / 25
        assert svc_ms < 3.0, f"{spec.name} too slow: {svc_ms:.2f} ms"

        raw = execute_with_receipt(spec, req, options=options)
        default_out = cast(dict[str, Any], deliver_response(raw, spec=spec))
        full_out = cast(dict[str, Any], deliver_response(raw, spec=spec, include=["*"]))

        _assert_isomorphic_subset(default_out, full_out)
        assert "omitted_views" not in full_out["run_metadata"]
        assert "omitted_fields" not in full_out["run_metadata"]
        omitted_views = default_out["run_metadata"].get("omitted_views") or []
        omitted_fields = default_out["run_metadata"].get("omitted_fields") or []
        omitted_tokens = [*omitted_views, *omitted_fields]
        if omitted_tokens:
            assert deliver_response(raw, spec=spec, include=omitted_tokens) == full_out
        else:
            assert default_out == full_out

        default_kb = len(json.dumps(default_out, ensure_ascii=False).encode()) / 1024
        assert spec.output_model is not None
        out_schema_kb = (
            len(
                json.dumps(model_schema(spec.output_model), ensure_ascii=False).encode()
            )
            / 1024
        )
        assert out_schema_kb < 6.0, f"{spec.name} out schema {out_schema_kb:.1f}KB"
        assert default_kb <= 10.0, f"{spec.name} default {default_kb:.1f}KB"
        if spec.name in LIGHT_STANDALONE_TOOLS:
            assert default_kb < 4.5, f"{spec.name} default {default_kb:.1f}KB"

        for removed_key in (
            "rulesets",
            "source_catalog",
            "rule_trace",
            "source_citations",
            "conventions",
        ):
            assert removed_key not in full_out, f"{spec.name} full leaked {removed_key}"
            assert (
                removed_key not in default_out
            ), f"{spec.name} default leaked {removed_key}"
        for layer in full_out["layers"].values():
            assert "ruleset" not in layer
        for layer in default_out["layers"].values():
            assert "ruleset" not in layer

        if spec.name == "fengshui_assess":
            assert set(default_out) == {
                "status",
                "layers",
                "palace_overlay",
                "layout_analysis",
                "conflicts",
                "run_metadata",
            }
            audit_out = deliver_response(raw, spec=spec, include=["audit"])
            assert {"analysis_type", "engine", "coverage"} <= set(audit_out)
            assert set(full_out) == {
                "analysis_type",
                "engine",
                "status",
                "layers",
                "palace_overlay",
                "layout_analysis",
                "coverage",
                "conflicts",
                "run_metadata",
            }

        if spec.name in STANDALONE_TOOLS:
            full_kb = len(json.dumps(full_out, ensure_ascii=False).encode()) / 1024
            assert full_kb < 20.0, f"{spec.name} full {full_kb:.1f}KB"


_SNAKE_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_ELEMENT_KEYS = frozenset(
    {
        "element",
        "from_element",
        "to_element",
        "palace_element",
        "star_element",
        "mountain_element",
        "facing_element",
        "same_element",
        "generating_element",
        "draining_element",
        "controlling_element",
        "controlled_element",
    }
)
_EN_ELEMENTS = frozenset({"wood", "fire", "earth", "metal", "water"})


def _walk_non_snake_keys(obj: object, path: str = "$") -> list[tuple[str, str]]:
    bad: list[tuple[str, str]] = []
    if isinstance(obj, Mapping):
        for raw_key, value in obj.items():
            key = str(raw_key)
            if not _SNAKE_KEY_RE.match(key):
                bad.append((path, key))
            bad.extend(_walk_non_snake_keys(value, f"{path}.{key}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            bad.extend(_walk_non_snake_keys(item, f"{path}[{idx}]"))
    return bad


def _walk_bad_elements(obj: object, path: str = "$") -> list[tuple[str, object]]:
    bad: list[tuple[str, object]] = []
    if isinstance(obj, Mapping):
        for key, value in obj.items():
            child_path = f"{path}.{key}"
            if key in _ELEMENT_KEYS and value not in _EN_ELEMENTS:
                bad.append((child_path, value))
            bad.extend(_walk_bad_elements(value, child_path))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            bad.extend(_walk_bad_elements(item, f"{path}[{idx}]"))
    return bad


def test_minggua_gender_defaults_to_unknown_and_rejects_chinese() -> None:
    req = MingguaRequest(effective_birth_year=1990)
    assert req.gender == "unknown"
    res = minggua(req)
    assert res["status"] == "partial"
    assert res["missing_inputs"] == ["occupants.occupant.gender"]
    assert [c["gender"] for c in res["candidates"]] == ["male", "female"]

    for bad_gender in ("男", "女"):
        with pytest.raises(ValidationError):
            MingguaRequest.model_validate(
                {"effective_birth_year": 1990, "gender": bad_gender}
            )


def test_annual_and_monthly_stars_time_window_filtering_and_range_scan() -> None:
    # Single-point match
    matched = annual_stars(
        AnnualRequest(
            effective_year=2026,
            window_start="2026-01-01",
            window_end="2028-12-31",
        )
    )
    assert matched["window_matched"] is True
    assert matched["effective_year"] == 2026
    assert matched["palaces"]

    # Single-point mismatch
    unmatched = annual_stars(
        AnnualRequest(
            effective_year=2024,
            window_start="2026-01-01",
            window_end="2028-12-31",
        )
    )
    assert unmatched["window_matched"] is False
    assert unmatched["palaces"] == {}
    assert unmatched["periods"] == []

    # Half-open end exclusion: 2025 Lichun year ends at 2026 Lichun (~2026-02-04T04:01+08:00),
    # so starting at 2026-02-05 excludes 2025.
    excluded = annual_stars(
        AnnualRequest(
            effective_year=2025,
            window_start="2026-02-05",
            window_end="2028-12-31",
        )
    )
    assert excluded["window_matched"] is False

    # Annual range scan without effective_year
    annual_scan = annual_stars(
        AnnualRequest(window_start="2026-03-01", window_end="2028-12-31")
    )
    assert annual_scan["palaces"] == {}
    periods = annual_scan["periods"]
    assert [p["effective_year"] for p in periods] == [2026, 2027, 2028]
    assert all(p["start"] and p["end"] and p["palaces"] for p in periods)

    # Monthly range scan without query_at / effective_solar_year
    monthly_scan = monthly_stars(
        MonthlyRequest(window_start="2026-02-10", window_end="2026-04-20")
    )
    assert monthly_scan["palaces"] == {}
    m_periods = monthly_scan["periods"]
    assert [
        (p["effective_solar_year"], p["solar_month_number"]) for p in m_periods
    ] == [
        (2026, 1),
        (2026, 2),
        (2026, 3),
    ]
    assert all(p["start"] and p["end"] and p["palaces"] for p in m_periods)

    # Monthly single-point mismatch
    m_unmatched = monthly_stars(
        MonthlyRequest(
            effective_year=2026,
            solar_month_number=1,
            window_start="2026-06-01",
            window_end="2026-08-01",
        )
    )
    assert m_unmatched["window_matched"] is False
    assert m_unmatched["palaces"] == {}
    assert m_unmatched["periods"] == []

    # Validation guards: single-sided bound, inverted window, bad syntax, over-span
    for bad in (
        {"window_start": "2026-01-01"},
        {"window_start": "2028-01-01", "window_end": "2026-01-01"},
        {"window_start": "not-a-date", "window_end": "2026-12-31"},
        {"window_start": "2000-01-01", "window_end": "2060-12-31"},
    ):
        with pytest.raises(ValidationError):
            AnnualRequest.model_validate(bad)
    for bad in (
        {"window_end": "2026-12-31"},
        {"window_start": "2026-01-01", "window_end": "2030-12-31"},
    ):
        with pytest.raises(ValidationError):
            MonthlyRequest.model_validate(bad)


def test_fengshui_snake_case_english_elements_and_structured_empty_objects() -> None:
    options = ExecutionOptions(as_of=AS_OF)
    specs = {s.name: s for s in all_catalog() if s.family == "fengshui"}
    scenarios: list[tuple[str, dict[str, Any]]] = [
        ("fengshui_directions", {}),
        (
            "fengshui_directions",
            {
                "geomagnetic_reference": {
                    "latitude": 90.0,
                    "longitude": 0.0,
                    "decimal_year": 2026.0,
                    "evidence": "pole",
                }
            },
        ),
        ("fengshui_minggua", {"effective_birth_year": 1990}),
        (
            "fengshui_school_analysis",
            {"school": "bazhai", "occupants": [{"effective_birth_year": 1990}]},
        ),
        ("fengshui_school_analysis", {"school": "jinsuo"}),
        (
            "fengshui_flying_stars",
            {
                "scope": "annual",
                "window_start": "2026-01-01",
                "window_end": "2027-12-31",
            },
        ),
        (
            "fengshui_flying_stars",
            {
                "scope": "monthly",
                "window_start": "2026-02-10",
                "window_end": "2026-04-20",
            },
        ),
        ("fengshui_flying_stars", {"scope": "house_chart"}),
        (
            "fengshui_assess",
            {"house": {"facing_degrees": 180.0, "north_reference": "magnetic"}},
        ),
    ]
    for spec in specs.values():
        ex = example_input(spec)
        if ex is not None:
            scenarios.append((spec.name, ex))

    for name, arg in scenarios:
        spec = specs[name]
        req = spec.request_model.model_validate(arg)
        raw = execute_with_receipt(spec, req, options=options)
        for out in (
            deliver_response(raw, spec=spec),
            deliver_response(raw, spec=spec, include=["*"]),
        ):
            assert not _walk_non_snake_keys(out), (
                name,
                arg,
                _walk_non_snake_keys(out)[:5],
            )
            assert not _walk_bad_elements(out), (name, arg, _walk_bad_elements(out)[:5])

    # Specific structured dict/list non-null checks
    dir_empty = deliver_response(
        execute_with_receipt(
            specs["fengshui_directions"],
            specs["fengshui_directions"].request_model.model_validate({}),
            options=options,
        ),
        spec=specs["fengshui_directions"],
    )
    assert dir_empty["layers"]["directions"]["bearing"] == {}

    dir_geo = deliver_response(
        execute_with_receipt(
            specs["fengshui_directions"],
            specs["fengshui_directions"].request_model.model_validate(
                {
                    "geomagnetic_reference": {
                        "latitude": 90.0,
                        "longitude": 0.0,
                        "decimal_year": 2026.0,
                        "evidence": "pole",
                    }
                }
            ),
            options=options,
        ),
        spec=specs["fengshui_directions"],
    )
    assert (
        dir_geo["layers"]["directions"]["geomagnetic_reference"]["conversion"][
            "candidate"
        ]
        == {}
    )

    bz_empty = deliver_response(
        execute_with_receipt(
            specs["fengshui_school_analysis"],
            specs["fengshui_school_analysis"].request_model.model_validate(
                {"school": "bazhai"}
            ),
            options=options,
        ),
        spec=specs["fengshui_school_analysis"],
    )
    assert bz_empty["layers"]["bazhai"]["house"] == {}

    xk_empty = deliver_response(
        execute_with_receipt(
            specs["fengshui_flying_stars"],
            specs["fengshui_flying_stars"].request_model.model_validate(
                {"scope": "house_chart"}
            ),
            options=options,
        ),
        spec=specs["fengshui_flying_stars"],
    )
    assert xk_empty["layers"]["xuankong_natal"]["period_context"] == {}
    assert "chart" not in xk_empty["layers"]["xuankong_natal"]
    assert xk_empty["layers"]["xuankong_natal"]["candidates"] == []

    xk_full = deliver_response(
        execute_with_receipt(
            specs["fengshui_flying_stars"],
            specs["fengshui_flying_stars"].request_model.model_validate(
                {"scope": "house_chart", **payload("xuankong_house_chart")}
            ),
            options=options,
        ),
        spec=specs["fengshui_flying_stars"],
        include=["*"],
    )
    assert "chart" not in xk_full["layers"]["xuankong_natal"]
    assert len(xk_full["layers"]["xuankong_natal"]["candidates"]) == 1
    qixing = xk_full["layers"]["xuankong_natal"]["candidates"][0]["structure"][
        "classical_patterns"
    ]["qixing_dajie"]
    assert qixing["li_gong_dajie"]["matched_group"] == []
    assert qixing["kan_gong_dajie"]["matched_group"] == []

    assess_full = deliver_response(
        execute_with_receipt(
            specs["fengshui_assess"],
            specs["fengshui_assess"].request_model.model_validate(payload("assess")),
            options=options,
        ),
        spec=specs["fengshui_assess"],
        include=["*"],
    )
    for finding in assess_full["layout_analysis"]["placement_findings"]:
        if finding.get("subject_kind") == "house":
            assert "gender" not in finding
    assert "adjustment_options" not in assess_full["layout_analysis"]
    assert "environment_adjustments" not in assess_full["layout_analysis"]


def test_fengshui_evidence_views_and_summary_truthfulness() -> None:
    options = ExecutionOptions(as_of=AS_OF)
    for spec in [s for s in all_catalog() if s.family == "fengshui"]:
        ex = example_input(spec)
        assert ex is not None
        req = spec.request_model.model_validate(ex)
        raw = execute_with_receipt(spec, req, options=options)
        views = evidence_views(spec) or {}
        if spec.default_omit:
            assert views, f"{spec.name} has default_omit but no evidence_views"
            brief = describe_brief_spec(spec)
            assert "evidence_views" in brief
            assert "_more_views" not in brief["evidence_views"]
            for vname, purpose in brief["evidence_views"].items():
                assert isinstance(purpose, str) and purpose, (spec.name, vname)
        for vname, vcard in views.items():
            assert vcard.get("purpose"), f"{spec.name}.{vname} missing purpose"
            inc = deliver_response(raw, spec=spec, include=[vname])
            _assert_isomorphic_subset(
                inc, deliver_response(raw, spec=spec, include=["*"])
            )

    assess_spec = next(s for s in all_catalog() if s.name == "fengshui_assess")
    assess_req = assess_spec.request_model.model_validate(payload("assess"))
    assess_raw = execute_with_receipt(assess_spec, assess_req, options=options)

    proj_bazhai = cast(
        dict[str, Any],
        deliver_response(assess_raw, spec=assess_spec, fields=["layers.bazhai"]),
    )
    assert "summary" not in proj_bazhai
    assert "bazhai" in proj_bazhai["layers"]
    for omitted_layer in ("jinsuo", "annual_stars", "layout"):
        assert omitted_layer not in proj_bazhai["layers"]

    proj_status = cast(
        dict[str, Any],
        deliver_response(assess_raw, spec=assess_spec, fields=["status"]),
    )
    assert proj_status["status"] == "complete"

    annual_spec = next(s for s in all_catalog() if s.name == "fengshui_flying_stars")
    annual_scan_raw = execute_with_receipt(
        annual_spec,
        annual_spec.request_model.model_validate(
            {
                "scope": "annual",
                "window_start": "2026-01-01",
                "window_end": "2028-12-31",
            }
        ),
        options=options,
    )
    annual_scan_out = cast(
        dict[str, Any], deliver_response(annual_scan_raw, spec=annual_spec)
    )
    # 2025 Lichun solar year ends at 2026-02-04 Lichun, overlapping 2026-01-01.
    assert "summary" not in annual_scan_out
    assert len(annual_scan_out["layers"]["annual_stars"]["periods"]) == 4
