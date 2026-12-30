"""Enforceable architectural invariants for delivery, OmitView SSoT, metadata, and batch."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any, get_args

import pytest

import fatebridge
from fatebridge.application.examples import evidence_views
from fatebridge.application.response_delivery import deliver_response
from fatebridge.application.tool_catalog import all_catalog, all_plugins
from fatebridge.application.tool_spec import Intent, OmitView, Tradition
from fatebridge.core import de440_solar
from fatebridge.core.contracts.base import PartialOutput, ProjectedOutput
from fatebridge.core.ephemeris_runtime import has_swiss_data_files
from fatebridge.core.public_output import AUDIT_VIEW_NAME, schema_audit_paths
from fatebridge.utils.errors import ERROR_CODES, ErrorCode, ErrorEnvelope
from tests.fixtures.surface_payloads import MCP_CASES, REST_POST_CASES

VALID_TRADITIONS = frozenset(get_args(Tradition))
VALID_INTENTS = frozenset(get_args(Intent))

_BIRTH_SAMPLE: dict[str, Any] = {
    "gender": "male",
    "birth_year": 1990,
    "birth_month": 5,
    "birth_day": 15,
    "birth_hour": 10,
    "birth_minute": 30,
    "birth_timezone": "Asia/Shanghai",
    "birth_place": "北京",
}
_CLOCK_BIRTH_SAMPLE: dict[str, Any] = {
    k: v for k, v in _BIRTH_SAMPLE.items() if k != "gender"
}


def _resolve_batch_refs(value: Any, shared: dict[str, Any]) -> Any:
    if isinstance(value, dict):
        if set(value.keys()) == {"$ref"} and isinstance(value["$ref"], str):
            ref = value["$ref"]
            assert ref.startswith("#/shared/")
            return _resolve_batch_refs(shared[ref.removeprefix("#/shared/")], shared)
        return {k: _resolve_batch_refs(v, shared) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve_batch_refs(item, shared) for item in value]
    return value


def test_every_tool_spec_has_valid_tradition_intent_and_plugin_family() -> None:
    assert len(all_catalog()) == 66
    for plugin in all_plugins():
        for spec in plugin.specs:
            assert (
                spec.family == plugin.name
            ), f"{spec.name}: family {spec.family!r} != plugin {plugin.name!r}"
            assert (
                spec.tradition in VALID_TRADITIONS
            ), f"{spec.name}: invalid tradition {spec.tradition!r}"
            assert spec.intent, f"{spec.name}: empty intent"
            assert (
                set(spec.intent) <= VALID_INTENTS
            ), f"{spec.name}: invalid intent {spec.intent!r}"


def test_agent_examples_json_contains_no_dual_source_evidence_views() -> None:
    raw = json.loads(
        Path("src/fatebridge/data/agent_examples.json").read_text(encoding="utf-8")
    )
    assert "evidence_views" not in raw
    assert "suggested_fields" not in raw
    assert "call_guidance" not in raw
    for tool_name, entry in raw.items():
        if isinstance(entry, dict):
            assert (
                "evidence_views" not in entry
            ), f"{tool_name} still carries dual-source evidence_views in agent_examples.json"


def test_omit_views_are_ssot_with_zero_zombies() -> None:
    for spec in all_catalog():
        assert isinstance(spec.omit_views, dict)
        static_omit = set(spec.default_omit)
        for view_name, view in spec.omit_views.items():
            assert isinstance(view, OmitView), f"{spec.name}.{view_name} not OmitView"
            assert view.paths, f"{spec.name}.{view_name} has empty paths"
            assert view.purpose.strip(), f"{spec.name}.{view_name} has empty purpose"
            if view.omit_when is None:
                for path in view.paths:
                    assert (
                        path in static_omit
                    ), f"Zombie OmitView {spec.name}.{view_name}: path {path!r} not in default_omit"
        assert AUDIT_VIEW_NAME not in spec.omit_views, spec.name
        derived = evidence_views(spec) or {}
        assert set(derived.keys()) == set(spec.omit_views.keys()) | {AUDIT_VIEW_NAME}
        assert derived[AUDIT_VIEW_NAME]["fields"] == []
        assert derived[AUDIT_VIEW_NAME]["purpose"].strip()
        for view_name, view in spec.omit_views.items():
            assert derived[view_name]["fields"] == list(view.paths)


def test_astrology_chart_partial_classical_include_has_no_contradiction() -> None:
    res = fatebridge.run(
        "astrology_chart",
        dict(_CLOCK_BIRTH_SAMPLE),
        include=["classical.sect"],
        format="json",
    )
    assert "classical" in res
    assert "sect" in res["classical"]
    meta = res["run_metadata"]
    assert "classical_details" not in meta.get("omitted_views", [])
    omitted_fields = meta.get("omitted_fields", [])
    assert "classical" not in omitted_fields
    assert any(path.startswith("classical.") for path in omitted_fields)
    assert "classical.sect" not in omitted_fields


def test_western_timing_explicit_techniques_auto_unomit() -> None:
    res = fatebridge.run(
        "western_timing",
        {
            **_CLOCK_BIRTH_SAMPLE,
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "techniques": [
                "solar_arc",
                "primary_directions",
                "zodiacal_releasing",
            ],
        },
        format="json",
    )
    assert "solar_arc" in res["directions"]
    assert "primary_directions" in res["directions"]
    assert "zodiacal_releasing" in res["time_lords"]
    omitted_views = set(res["run_metadata"].get("omitted_views", []))
    assert not (
        {"solar_arc", "primary_directions", "zodiacal_releasing"} & omitted_views
    )


def test_vedic_chart_divisions_controlled_via_include() -> None:
    vedic_birth = {k: v for k, v in _BIRTH_SAMPLE.items() if k != "gender"}
    res_default = fatebridge.run("vedic_chart", vedic_birth, format="json")
    assert "d9" in res_default["run_metadata"].get("omitted_views", [])
    assert "divisions" in res_default["run_metadata"].get("omitted_views", [])

    res = fatebridge.run(
        "vedic_chart", vedic_birth, include=["divisions"], format="json"
    )
    charts = res["charts"]
    assert "d2" in charts
    assert "d9" in charts
    omitted_views = set(res["run_metadata"].get("omitted_views", []))
    assert "d9" not in omitted_views
    assert "divisions" not in omitted_views


def test_windowed_timelines_and_optional_dasha_via_include() -> None:
    firdaria_win = fatebridge.run(
        "hellenistic_timing",
        {
            **_CLOCK_BIRTH_SAMPLE,
            "technique": "firdaria",
            "window_start": "2026-01-01",
            "window_end": "2028-12-31",
        },
        format="json",
    )
    assert "timeline" in firdaria_win
    assert "timeline" not in firdaria_win["run_metadata"].get("omitted_views", [])

    dasha = fatebridge.run(
        "vimshottari_dasha",
        dict(_CLOCK_BIRTH_SAMPLE),
        include=["yogini"],
        format="json",
    )
    assert "yogini" in dasha
    assert "timeline" in dasha["yogini"]
    assert "yogini" not in dasha["run_metadata"].get("omitted_views", [])


def test_astrology_chart_non_native_apparent_model_auto_unomits() -> None:
    spec = next(item for item in all_catalog() if item.name == "astrology_chart")
    native_req = spec.request_model(**_CLOCK_BIRTH_SAMPLE, apparent_model="native")
    opaque_req = spec.request_model(
        **_CLOCK_BIRTH_SAMPLE, apparent_model="opaque_solar"
    )

    assert "apparent_model_positions" in spec.effective_omit_paths(native_req)
    assert "apparent_model_positions" not in spec.effective_omit_paths(opaque_req)

    sample_payload: dict[str, Any] = {
        "planets": {"Sun": {"longitude": 54.0, "sign": "Taurus"}},
        "houses": {"1": {"cusp": 120.0}},
        "aspects": [],
        "apparent_model_positions": {"model": "opaque_solar", "planets": {}},
        "run_metadata": {"as_of": "2026-01-01T00:00:00Z"},
    }

    native_delivered = deliver_response(
        dict(sample_payload), spec=spec, request=native_req
    )
    assert "apparent_model_positions" not in native_delivered
    assert "apparent_model_positions" in native_delivered["run_metadata"].get(
        "omitted_views", []
    )

    opaque_delivered = deliver_response(
        dict(sample_payload), spec=spec, request=opaque_req
    )
    assert "apparent_model_positions" in opaque_delivered
    assert "apparent_model_positions" not in opaque_delivered["run_metadata"].get(
        "omitted_views", []
    )


def test_slim_run_metadata_omits_empty_boilerplate_and_replay_shell() -> None:
    res = fatebridge.run(
        "bazi_birth_chart", {**_BIRTH_SAMPLE, "analysis_year": 2025}, format="json"
    )
    meta = res["run_metadata"]
    assert "replay" not in meta
    assert "effective_time" not in meta
    always_hidden = (
        "run_id",
        "generated_at",
        "duration_ms",
        "tool_name",
        "engine",
        "as_of",
        "clock_timezones",
        "replay_overrides",
    )
    for hidden in always_hidden:
        assert hidden not in meta, hidden
    if de440_solar.atlas_available() or has_swiss_data_files():
        for hidden in ("warnings", "engine_is_approximate"):
            assert hidden not in meta, hidden
    assert AUDIT_VIEW_NAME in meta["omitted_views"]

    ziwei_meta = fatebridge.run(
        "ziwei_birth_chart", dict(_BIRTH_SAMPLE), format="json"
    )["run_metadata"]
    for hidden in (*always_hidden, "warnings", "engine_is_approximate"):
        assert hidden not in ziwei_meta, hidden

    audited = fatebridge.run(
        "bazi_birth_chart", dict(_BIRTH_SAMPLE), include=["audit"], format="json"
    )
    audit_meta = audited["run_metadata"]
    for key in (
        "run_id",
        "tool_name",
        "generated_at",
        "engine",
        "as_of",
        "duration_ms",
    ):
        assert key in audit_meta, key
    assert AUDIT_VIEW_NAME not in audit_meta.get("omitted_views", [])


def _normalize_geocoder_source(payload: dict[str, Any]) -> dict[str, Any]:
    """Ignore batch SubjectProfile pre-resolution provenance when comparing business equivalence."""
    person = payload.get("person_info")
    if not isinstance(person, dict) or not isinstance(
        person.get("time_adjustment"), dict
    ):
        return payload
    ta = {
        k: v
        for k, v in person["time_adjustment"].items()
        if k not in {"longitude_source", "resolved_place", "resolution_level"}
    }
    return {**payload, "person_info": {**person, "time_adjustment": ta}}


def test_batch_hoists_shared_blocks_losslessly_and_strips_redundant_meta() -> None:
    as_of = "2026-10-12T12:00:00+08:00"
    batch = fatebridge.batch(
        calls=[
            {"id": "chart", "tool": "bazi_birth_chart", "subject": "p1"},
            {"id": "tm", "tool": "bazi_timing", "subject": "p1"},
        ],
        subjects={"p1": dict(_BIRTH_SAMPLE)},
        as_of=as_of,
        format="json",
    )
    assert batch["failed"] == 0
    assert "shared" in batch and batch["shared"]
    assert any(
        isinstance(val, dict) and set(val.keys()) == {"$ref"}
        for item in batch["results"]
        for val in item["result"].values()
    )
    for item in batch["results"]:
        meta = item["result"]["run_metadata"]
        for hidden in (
            "tool_name",
            "as_of",
            "run_id",
            "generated_at",
            "duration_ms",
            "engine",
        ):
            assert hidden not in meta, hidden

    standalone_chart = _normalize_geocoder_source(
        fatebridge.run(
            "bazi_birth_chart", dict(_BIRTH_SAMPLE), as_of=as_of, format="json"
        )
    )
    resolved_chart = _normalize_geocoder_source(
        _resolve_batch_refs(batch["results"][0]["result"], batch["shared"])
    )
    for key, val in standalone_chart.items():
        if key != "run_metadata":
            assert resolved_chart[key] == val


def test_batch_context_injects_return_location_and_blocks_birth_leak() -> None:
    batch = fatebridge.batch(
        calls=[
            {
                "id": "sr",
                "tool": "western_return",
                "subject": "p1",
                "arguments": {"return_type": "solar"},
            },
            {
                "id": "wt",
                "tool": "western_timing",
                "subject": "p1",
                "arguments": {"techniques": ["solar_return"]},
            },
            {"id": "ac", "tool": "astrology_chart", "subject": "p1"},
        ],
        subjects={"p1": dict(_BIRTH_SAMPLE)},
        context={
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "Asia/Shanghai",
            "analysis_place": "上海",
            "use_true_solar_time": True,
        },
        format="json",
    )
    assert batch["failed"] == 0
    sr_standalone_bj = fatebridge.run(
        "western_return",
        {
            **_CLOCK_BIRTH_SAMPLE,
            "return_type": "solar",
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "analysis_hour": 12,
            "analysis_minute": 0,
        },
        format="json",
    )
    sr_asc = batch["results"][0]["result"]["ascendant"]["longitude"]
    wt_asc = batch["results"][1]["result"]["returns"]["solar_return"]["ascendant"][
        "longitude"
    ]
    bj_asc = sr_standalone_bj["ascendant"]["longitude"]
    assert sr_asc == pytest.approx(wt_asc, abs=1e-4)
    assert abs(sr_asc - bj_asc) > 5.0

    ac_standalone = fatebridge.run(
        "astrology_chart", dict(_CLOCK_BIRTH_SAMPLE), format="json"
    )
    assert batch["results"][2]["result"]["angles"]["ascendant"][
        "longitude"
    ] == pytest.approx(ac_standalone["angles"]["ascendant"]["longitude"], abs=1e-6)


def test_batch_rejects_unsupported_subject_unused_defaults_and_gives_ergonomic_hints() -> (
    None
):
    sub_res = fatebridge.batch(
        calls=[
            {
                "id": "st",
                "tool": "solar_terms_for_year",
                "subject": "p1",
                "arguments": {"analysis_year": 2026},
            }
        ],
        subjects={"p1": dict(_BIRTH_SAMPLE)},
        format="json",
    )
    assert sub_res["failed"] == 1
    assert any(
        issue["code"] == "unsupported_subject"
        for issue in sub_res["results"][0]["error"]["issues"]
    )

    def_res = fatebridge.batch(
        calls=[
            {
                "id": "st",
                "tool": "solar_terms_for_year",
                "arguments": {"analysis_year": 2026},
            }
        ],
        defaults={"nonexistent_flag": True},
        format="json",
    )
    assert def_res["error_code"] == "validation_error"
    assert any(
        issue["code"] == "unused_default_argument" for issue in def_res["issues"]
    )

    call_res = fatebridge.batch(
        calls=[
            {
                "id": "st",
                "tool": "solar_terms_for_year",
                "analysis_year": 2026,
            }
        ],
        format="json",
    )
    assert call_res["error_code"] == "validation_error"
    assert any("arguments" in issue["message"] for issue in call_res["issues"])

    ctx_res = fatebridge.batch(
        calls=[{"id": "st", "tool": "solar_terms_for_year"}],
        context={"year": 2026},
        format="json",
    )
    assert ctx_res["error_code"] == "validation_error"
    assert any(
        "analysis_year" in (issue.get("constraints", {}).get("suggestions") or [])
        for issue in ctx_res["issues"]
    )

    tz_res = fatebridge.batch(
        calls=[{"id": "ov", "tool": "bazi_birth_chart", "subject": "p1"}],
        subjects={"p1": {"birth_year": 1990, "timezone": "Asia/Shanghai"}},
        format="json",
    )
    assert tz_res["error_code"] == "validation_error"
    assert any(
        "birth_timezone" in (issue.get("constraints", {}).get("suggestions") or [])
        for issue in tz_res["issues"]
    )


def test_bazi_timing_person_info_hoists_identically_with_natal_tools_in_batch() -> None:
    batch = fatebridge.batch(
        calls=[
            {"id": "ov", "tool": "bazi_birth_chart", "subject": "p1"},
            {"id": "tm", "tool": "bazi_timing", "subject": "p1"},
        ],
        subjects={"p1": dict(_BIRTH_SAMPLE)},
        context={
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "Asia/Shanghai",
        },
        format="json",
    )
    assert batch["failed"] == 0
    ov_pi = batch["results"][0]["result"]["person_info"]
    tm_pi = batch["results"][1]["result"]["person_info"]
    assert isinstance(ov_pi, dict) and set(ov_pi.keys()) == {"$ref"}
    assert ov_pi == tm_pi
    resolved_pi = _resolve_batch_refs(tm_pi, batch["shared"])
    assert "analysis_datetime" not in resolved_pi
    assert batch["results"][1]["result"]["analysis_context"][
        "analysis_datetime"
    ].startswith("2026-06-15")
    assert "summary" not in batch["results"][1]["result"]


def test_batch_explicit_return_place_overrides_context_location_atomically() -> None:
    batch = fatebridge.batch(
        calls=[
            {
                "id": "sr_ny",
                "tool": "western_return",
                "subject": "p1",
                "arguments": {"return_type": "solar", "analysis_place": "纽约"},
            },
        ],
        subjects={"p1": dict(_BIRTH_SAMPLE)},
        context={
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "Asia/Shanghai",
            "analysis_place": "上海",
        },
        format="json",
    )
    assert batch["failed"] == 0
    sr_standalone_ny = fatebridge.run(
        "western_return",
        {
            **_CLOCK_BIRTH_SAMPLE,
            "return_type": "solar",
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_place": "纽约",
        },
        format="json",
    )
    assert batch["results"][0]["result"]["ascendant"]["longitude"] == pytest.approx(
        sr_standalone_ny["ascendant"]["longitude"], abs=1e-4
    )


def test_removed_dual_switches_deliver_losslessly_via_include_and_fields() -> None:
    vedic_birth = dict(_CLOCK_BIRTH_SAMPLE)
    astro_birth = {
        **_CLOCK_BIRTH_SAMPLE,
        "birth_longitude": 116.4074,
        "birth_latitude": 39.9042,
    }

    ipip_base = {"action": "score", "ratings": [3] * 50}
    ipip_default = fatebridge.run("ipip_big_five", ipip_base, format="json")
    assert "item_breakdown" not in ipip_default
    ipip_full = fatebridge.run(
        "ipip_big_five", ipip_base, include=["item_breakdown"], format="json"
    )
    assert len(ipip_full["item_breakdown"]) == 50

    vd_default = fatebridge.run("vimshottari_dasha", vedic_birth, format="json")
    for key in ("yogini", "ashtottari", "chara"):
        assert key not in vd_default
    vd_inc = fatebridge.run(
        "vimshottari_dasha",
        vedic_birth,
        include=["yogini", "ashtottari", "chara"],
        format="json",
    )
    assert {"yogini", "ashtottari", "chara"} <= set(vd_inc)

    vc = fatebridge.run("vedic_chart", vedic_birth, fields=["d9", "d10"], format="json")
    assert set(vc["charts"]) == {"d9", "d10"}

    pd_full = fatebridge.run(
        "primary_directions", astro_birth, include=["timeline"], format="json"
    )
    assert len(pd_full["timeline"]) == pd_full["total_timeline_count"]

    pdc = fatebridge.run(
        "primary_directions",
        {**astro_birth, "mode": "chart"},
        include=["bounds_overlay"],
        format="json",
    )
    assert pdc["bounds_overlay"]["enabled"] is True

    wt_default = fatebridge.run("western_timing", astro_birth, format="json")
    assert "timeline" not in wt_default["time_lords"]["firdaria"]
    wt_ft = fatebridge.run(
        "western_timing", astro_birth, include=["firdaria_timeline"], format="json"
    )
    assert len(wt_ft["time_lords"]["firdaria"]["timeline"]) >= 9

    fs_m = fatebridge.run(
        "fengshui_flying_stars",
        {"scope": "monthly", "analysis_datetime": "2026-04-06T10:30:00+08:00"},
        include=["daily_hourly_palaces"],
        format="json",
    )
    assert "palaces" in fs_m["layers"]["monthly_stars"]["daily_stars"]
    assert "palaces" in fs_m["layers"]["monthly_stars"]["hourly_stars"]

    fs_a = fatebridge.run(
        "fengshui_assess",
        {
            "methods": ["bazhai"],
            "placements": [{"purpose": "desk", "location_direction": "north"}],
        },
        include=["layout_details"],
        format="json",
    )
    assert fs_a["layout_analysis"]["status"] == "partial"
    assert "element_relationships" in fs_a["layout_analysis"]
    assert "adjustment_options" not in fs_a["layout_analysis"]


def test_unified_single_call_and_batch_receipt_semantics() -> None:
    """Strict CallControls validation, batch run_metadata.as_of/audit projection, distinct run_ids, and no failed as_of leak."""
    for bad_include in ("audit", 123):
        err = fatebridge.run(
            "gua_lookup",
            {"queries": ["乾"]},
            include=bad_include,  # type: ignore[arg-type]
            format="json",
        )
        assert err["error_code"] == "validation_error", bad_include
        assert err["status_code"] == 422, bad_include
        assert err["retryable"] is False, bad_include

    pinned = "2026-10-12T12:00:00+08:00"
    res = fatebridge.batch(
        calls=[
            {
                "id": "only_as_of",
                "tool": "gua_lookup",
                "arguments": {"queries": ["乾"]},
                "fields": ["run_metadata.as_of"],
            },
            {
                "id": "only_audit",
                "tool": "gua_lookup",
                "arguments": {"queries": ["乾"]},
                "fields": ["audit"],
            },
            {
                "id": "dup_1",
                "tool": "gua_lookup",
                "arguments": {"queries": ["乾"]},
                "include": ["audit"],
            },
            {
                "id": "dup_2",
                "tool": "gua_lookup",
                "arguments": {"queries": ["乾"]},
                "include": ["audit"],
            },
        ],
        as_of=pinned,
        format="json",
    )
    assert res["status"] == "ok" and res["failed"] == 0
    by_id = {item["id"]: item["result"] for item in res["results"]}
    assert by_id["only_as_of"] == {"run_metadata": {"as_of": "2026-10-12T04:00:00Z"}}
    assert by_id["only_audit"]["run_metadata"]["as_of"] == "2026-10-12T04:00:00Z"
    assert by_id["only_audit"]["run_metadata"]["run_id"]

    assert (
        by_id["dup_1"]["run_metadata"]["run_id"]
        != by_id["dup_2"]["run_metadata"]["run_id"]
    )

    failed_batch = fatebridge.batch(
        subjects={"p1": dict(_BIRTH_SAMPLE)},
        calls=[
            {
                "id": "bad_proj",
                "tool": "bazi_timing",
                "subject": "p1",
                "fields": ["nonexistent_field_xyz"],
            }
        ],
        format="json",
    )
    assert failed_batch["status"] == "error"
    assert failed_batch["failed"] == 1
    assert "as_of" not in failed_batch


def test_single_fact_ownership_invariants() -> None:
    """Pair policy for mayan/numerology, zero @calculation_guard, receipt keys, CLI help facets, zero CODEX_ env."""
    from fatebridge.application.tool_spec import InputMode
    from fatebridge.cli_arguments import build_parser
    from fatebridge.core.public_output import AUDIT_TIER_EXTRA_KEY, AUDIT_TIER_VALUE
    from fatebridge.core.receipt_models import RECEIPT_TELEMETRY_KEYS, RunMetadata

    batch_pair = fatebridge.batch(
        subjects={
            "p1": {
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "name": "Alice",
            },
            "p2": {"birth_year": 1992, "birth_month": 3, "birth_day": 2, "name": "Bob"},
        },
        calls=[
            {"id": "may", "tool": "mayan_calendar", "subjects": ["p1", "p2"]},
            {"id": "num", "tool": "numerology", "subjects": ["p1", "p2"]},
        ],
        format="json",
    )
    assert batch_pair["status"] == "ok" and batch_pair["failed"] == 0, batch_pair
    assert "compatibility" in batch_pair["results"][0]["result"]
    assert "compatibility" in batch_pair["results"][1]["result"]

    services_dir = Path("src/fatebridge/services")
    guard_hits = [
        path.name
        for path in sorted(services_dir.glob("*.py"))
        if "calculation_guard" in path.read_text(encoding="utf-8")
    ]
    assert not guard_hits, f"services/ still references calculation_guard: {guard_hits}"
    assert "calculation_guard" not in Path("src/fatebridge/utils/errors.py").read_text(
        encoding="utf-8"
    )

    declared_audit_receipt_fields = frozenset(
        fname
        for fname, fi in RunMetadata.model_fields.items()
        if isinstance(fi.json_schema_extra, dict)
        and fi.json_schema_extra.get(AUDIT_TIER_EXTRA_KEY) == AUDIT_TIER_VALUE
    )
    assert RECEIPT_TELEMETRY_KEYS == declared_audit_receipt_fields

    import argparse

    root_parser = build_parser(command="__root__")
    subparsers_action = next(
        action
        for action in root_parser._actions
        if isinstance(action, argparse._SubParsersAction)
    )
    discover_parser = subparsers_action.choices["discover"]
    help_by_flag = {
        opt: action.help or ""
        for action in discover_parser._actions
        for opt in action.option_strings
    }
    for val in get_args(Tradition):
        assert val in help_by_flag["--tradition"], f"CLI --tradition missing {val!r}"
    for val in get_args(Intent):
        assert val in help_by_flag["--intent"], f"CLI --intent missing {val!r}"
    for val in get_args(InputMode):
        assert val in help_by_flag["--input-mode"], f"CLI --input-mode missing {val!r}"

    vendor_env_re = re.compile(
        r"\b(CODEX|CLAUDE|CURSOR|ANTIGRAVITY|WINDSURF)_[A-Z0-9_]+\b"
    )
    vendor_hits: list[tuple[str, str]] = []
    for py_path in sorted(Path("src/fatebridge").rglob("*.py")):
        for match in vendor_env_re.finditer(py_path.read_text(encoding="utf-8")):
            vendor_hits.append((py_path.as_posix(), match.group(0)))
    assert not vendor_hits, f"Vendor-specific env references in src/: {vendor_hits}"


def test_omit_views_do_not_duplicate_declarative_audit_paths() -> None:
    """Catalog omit_views must never manually duplicate schema_audit_paths."""
    duplicates: list[tuple[str, str, list[str]]] = []
    for spec in all_catalog():
        audit_paths = set(schema_audit_paths(spec.output_model))
        for view_name, view in spec.omit_views.items():
            overlap = sorted(set(view.paths) & audit_paths)
            if overlap:
                duplicates.append((spec.name, view_name, overlap))
    assert (
        not duplicates
    ), f"omit_views duplicate AUDIT_FACT/AuditOutput paths: {duplicates}"


def test_all_emitted_error_codes_match_typed_error_code_literal() -> None:
    """Typed ErrorCode Literal is the single source of truth for emitted error_code strings."""
    assert ErrorEnvelope.model_fields["error_code"].annotation is ErrorCode
    assert len(ERROR_CODES) == 15

    src_root = Path(__file__).resolve().parents[2] / "src" / "fatebridge"
    invalid: list[str] = []
    for path in sorted(src_root.rglob("*.py")):
        rel = path.relative_to(src_root).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                for k_node, v_node in zip(node.keys, node.values):
                    if (
                        isinstance(k_node, ast.Constant)
                        and k_node.value == "error_code"
                        and isinstance(v_node, ast.Constant)
                        and isinstance(v_node.value, str)
                        and v_node.value not in ERROR_CODES
                    ):
                        invalid.append(
                            f"{rel}:{node.lineno}: error_code={v_node.value!r}"
                        )
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if (
                        isinstance(target, ast.Name)
                        and target.id.endswith("_ERROR_CODE")
                        and isinstance(node.value, ast.Constant)
                        and isinstance(node.value.value, str)
                        and node.value.value not in ERROR_CODES
                    ):
                        invalid.append(
                            f"{rel}:{node.lineno}: {target.id}={node.value.value!r}"
                        )
    assert not invalid, f"Untyped/unknown error_code literals in src/: {invalid}"


def test_every_catalog_tool_uses_projected_output_lazy_loaders_and_surface_fixtures() -> (
    None
):
    """Playbook A invariants: lazy loaders, ProjectedOutput/PartialOutput contracts, and surface fixtures."""
    catalog = all_catalog()
    for spec in catalog:
        assert spec.request_model_loader is not None, spec.name
        assert spec.output_model_loader is not None, spec.name
        assert spec.output_model is not None, spec.name
        assert issubclass(
            spec.output_model, ProjectedOutput
        ), f"{spec.name} output_model must inherit ProjectedOutput"
        req_fields = spec.request_model.model_fields
        if "birth_time_unknown" in req_fields or any(
            k.endswith("_birth_time_unknown") for k in req_fields
        ):
            assert issubclass(
                spec.output_model, PartialOutput
            ), f"{spec.name} accepts birth_time_unknown so output_model must inherit PartialOutput"

    assert set(MCP_CASES) == {spec.name for spec in catalog}
    assert set(REST_POST_CASES) == {spec.rest_path for spec in catalog}


def test_contracts_open_json_value_ratchet() -> None:
    """Prevent new untyped OpenJsonValue fields in output contracts instead of typed PartialOutput models."""
    contracts_dir = (
        Path(__file__).resolve().parents[2] / "src/fatebridge/core/contracts"
    )
    count = 0
    for path in sorted(contracts_dir.rglob("*.py")):
        if path.name == "base.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == "OpenJsonValue":
                count += 1
            elif isinstance(node, ast.Attribute) and node.attr == "OpenJsonValue":
                count += 1
    assert count <= 199, (
        f"OpenJsonValue usage in core/contracts/ grew to {count} (> 199 ratchet); "
        "define typed PartialOutput sub-models instead of OpenJsonValue."
    )


def test_catalog_cold_start_does_not_import_contracts_or_heavy_libs() -> None:
    """Loading all_plugins() must stay lazy: 0 core.contracts.* and 0 numpy/erfa/swisseph/astronomy."""
    import subprocess
    import sys

    probe = (
        "import sys; "
        "from fatebridge.application.tool_catalog import all_plugins; "
        "plugins = all_plugins(); "
        "contracts = sorted(m for m in sys.modules if m.startswith('fatebridge.core.contracts.')); "
        "requests = sorted(m for m in sys.modules if m.startswith('fatebridge.core.requests.')); "
        "heavy = sorted(m for m in ('numpy', 'erfa', 'swisseph', 'astronomy') if m in sys.modules); "
        "assert len(plugins) == 14, len(plugins); "
        "assert not contracts, f'eager contracts: {contracts}'; "
        "assert not requests, f'eager requests: {requests}'; "
        "assert not heavy, f'eager heavy libs: {heavy}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_optional_pair_prefix_fields_exist_on_request_models() -> None:
    """Prevent partial pair-prefix renames that silently break BatchInputPolicy two-subject mapping."""
    missing: list[str] = []
    for spec in all_catalog():
        policy = spec.batch_policy
        if policy is None or not policy.optional_pair_prefix:
            continue
        prefix = policy.optional_pair_prefix
        fields = spec.request_model.model_fields
        for component in ("birth_year", "birth_month", "birth_day"):
            expected = f"{prefix}{component}"
            if expected not in fields:
                missing.append(f"{spec.name}: missing {expected!r}")
    assert not missing, f"Broken optional_pair_prefix contract: {missing}"


def test_tool_catalog_module_table_matches_full_catalog() -> None:
    """Keep the lazy per-tool dispatch table strictly synchronized with all_catalog()."""
    from fatebridge.application.tool_catalog import (
        _BIRTH_TIME_RECTIFIER_NAME,
        _PSYCHOMETRIC_SCALE_NAMES,
        _TOOL_CATALOG_MODULE,
        _import_raw_module_specs,
    )

    catalog = all_catalog()
    assert set(_TOOL_CATALOG_MODULE) == {spec.name for spec in catalog}
    by_name = {spec.name: spec for spec in catalog}
    for name, (family, module_name) in _TOOL_CATALOG_MODULE.items():
        assert by_name[name].family == family, f"{name}: family mismatch"
        raw_names = {spec.name for spec in _import_raw_module_specs(module_name)}
        assert name in raw_names, f"{name}: missing from catalog.{module_name}"
    rectifiers = [spec.name for spec in catalog if spec.is_birth_time_rectifier]
    assert rectifiers == [_BIRTH_TIME_RECTIFIER_NAME]
    scales = tuple(
        sorted(
            {
                spec.batch_policy.psychometric_scale
                for spec in catalog
                if spec.batch_policy.psychometric_scale
            }
        )
    )
    assert scales == _PSYCHOMETRIC_SCALE_NAMES
