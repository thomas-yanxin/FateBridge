"""Enforceable architectural invariants for delivery, OmitView SSoT, metadata, and batch."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, get_args

import pytest

import fatebridge
from fatebridge.application.examples import evidence_views
from fatebridge.application.response_delivery import deliver_response
from fatebridge.application.tool_spec import Intent, OmitView, Tradition
from fatebridge.services.tool_catalog import all_catalog, all_plugins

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


# ---------------------------------------------------------------------------
# 1. Taxonomy & Plugin/Family SSoT
# ---------------------------------------------------------------------------


def test_every_tool_spec_has_valid_tradition_intent_and_plugin_family() -> None:
    assert len(all_catalog()) == 82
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
    for tool_name, entry in raw.items():
        if isinstance(entry, dict):
            assert (
                "evidence_views" not in entry
            ), f"{tool_name} still carries dual-source evidence_views in agent_examples.json"


def _iter_guidance_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _iter_guidance_strings(v)]
    if isinstance(value, list):
        return [s for item in value for s in _iter_guidance_strings(item)]
    return []


def test_call_guidance_references_only_live_omit_views_and_omitted_views_metadata() -> (
    None
):
    raw = json.loads(
        Path("src/fatebridge/data/agent_examples.json").read_text(encoding="utf-8")
    )
    spec_by_name = {spec.name: spec for spec in all_catalog()}
    call_guidance = raw.get("call_guidance", {})
    assert call_guidance

    for tool_name, guidance in call_guidance.items():
        assert tool_name in spec_by_name, f"Unknown tool {tool_name!r} in call_guidance"
        valid_views = set(spec_by_name[tool_name].omit_views)
        for text in _iter_guidance_strings(guidance):
            assert (
                "first_view" not in text
            ), f"{tool_name} call_guidance still references removed first_view: {text}"
            if "run_metadata.omitted_fields" in text:
                assert "omitted_views" in text, (
                    f"{tool_name} call_guidance cites run_metadata.omitted_fields "
                    f"without omitted_views: {text}"
                )
            for match in re.finditer(r"evidence_views\.([a-z0-9_/]+)", text):
                for view_name in match.group(1).split("/"):
                    assert view_name in valid_views, (
                        f"{tool_name} call_guidance cites non-existent "
                        f"evidence_views.{view_name} (live: {sorted(valid_views)})"
                    )
            for match in re.finditer(
                r"evidence_views(?:\s*视图名)?[（(]([a-z0-9_、,/，\s]+)[）)]",
                text,
            ):
                for view_name in re.findall(r"[a-z][a-z0-9_]*", match.group(1)):
                    assert view_name in valid_views, (
                        f"{tool_name} call_guidance lists non-existent view "
                        f"{view_name!r} in evidence_views(...) "
                        f"(live: {sorted(valid_views)})"
                    )
            for match in re.finditer(
                r"(?:([a-z][a-z0-9_]*)\s*的\s*)?"
                r"([a-z][a-z0-9_]*(?:\s*(?:/|与|和|、|或)\s*[a-z][a-z0-9_]*)*)\s*视图",
                text,
            ):
                other_tool = match.group(1)
                target_views = (
                    set(spec_by_name[other_tool].omit_views)
                    if other_tool in spec_by_name
                    else valid_views
                )
                for view_name in re.findall(r"[a-z][a-z0-9_]*", match.group(2)):
                    if view_name == "evidence_views":
                        continue
                    assert view_name in target_views, (
                        f"{tool_name} call_guidance cites non-existent view "
                        f"{view_name!r} (live: {sorted(target_views)}) in: {text}"
                    )


# ---------------------------------------------------------------------------
# 2. Zero Zombie OmitViews & SSoT Alignment
# ---------------------------------------------------------------------------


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
        derived = evidence_views(spec) or {}
        assert set(derived.keys()) == set(spec.omit_views.keys())
        for view_name, view in spec.omit_views.items():
            assert derived[view_name]["fields"] == list(view.paths)


# ---------------------------------------------------------------------------
# 3. Zero Parent/Child Omitted Contradictions
# ---------------------------------------------------------------------------


def test_astrology_chart_partial_classical_include_has_no_contradiction() -> None:
    res = fatebridge.run(
        "astrology_chart",
        dict(_BIRTH_SAMPLE),
        include=["classical.sect"],
    )
    assert "classical" in res
    assert "sect" in res["classical"]
    meta = res["run_metadata"]
    assert "classical_detail" not in meta.get("omitted_views", [])
    omitted_fields = meta.get("omitted_fields", [])
    assert "classical" not in omitted_fields
    assert any(path.startswith("classical.") for path in omitted_fields)
    assert "classical.sect" not in omitted_fields


# ---------------------------------------------------------------------------
# 4. Request-Intent Precedence (unomit_when)
# ---------------------------------------------------------------------------


def test_western_timing_explicit_techniques_auto_unomit() -> None:
    res = fatebridge.run(
        "western_timing",
        {
            **_BIRTH_SAMPLE,
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "techniques": [
                "solar_arc",
                "primary_directions",
                "zodiacal_releasing",
            ],
        },
    )
    assert "solar_arc" in res["directions"]
    assert "primary_directions" in res["directions"]
    assert "zodiacal_releasing" in res["time_lords"]
    omitted_views = set(res["run_metadata"].get("omitted_views", []))
    assert not (
        {"solar_arc", "primary_directions", "zodiacal_releasing"} & omitted_views
    )


def test_vedic_chart_explicit_divisions_auto_unomit() -> None:
    vedic_birth = {k: v for k, v in _BIRTH_SAMPLE.items() if k != "gender"}
    res = fatebridge.run(
        "vedic_chart",
        {
            **vedic_birth,
            "divisions": [2, 9],
        },
    )
    charts = res["vedic_chart"]["charts"]
    assert "D2" in charts
    assert "D9" in charts
    omitted_views = set(res["run_metadata"].get("omitted_views", []))
    assert "d9" not in omitted_views
    assert "divisions" not in omitted_views


def test_windowed_timelines_and_optional_dasha_auto_unomit() -> None:
    firdaria_win = fatebridge.run(
        "firdaria",
        {
            **_BIRTH_SAMPLE,
            "window_start": "2026-01-01",
            "window_end": "2028-12-31",
        },
    )
    assert "timeline" in firdaria_win["firdaria"]
    assert "timeline" not in firdaria_win["run_metadata"].get("omitted_views", [])

    vedic_birth = {k: v for k, v in _BIRTH_SAMPLE.items() if k != "gender"}
    dasha = fatebridge.run(
        "vimshottari_dasha",
        {
            **vedic_birth,
            "include_yogini": True,
        },
    )
    assert "yogini" in dasha
    assert "timeline" in dasha["yogini"]
    assert "yogini" not in dasha["run_metadata"].get("omitted_views", [])


def test_astrology_chart_non_native_apparent_model_auto_unomits() -> None:
    spec = next(item for item in all_catalog() if item.name == "astrology_chart")
    native_req = spec.request_model(**_BIRTH_SAMPLE, apparent_model="native")
    opaque_req = spec.request_model(**_BIRTH_SAMPLE, apparent_model="opaque_solar")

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


# ---------------------------------------------------------------------------
# 5. Slim run_metadata Contract
# ---------------------------------------------------------------------------


def test_slim_run_metadata_omits_empty_boilerplate_and_replay_shell() -> None:
    res = fatebridge.run("bazi_overview", dict(_BIRTH_SAMPLE))
    meta = res["run_metadata"]
    assert "replay" not in meta
    assert "effective_time" not in meta
    assert isinstance(meta["as_of"], str) and meta["as_of"]
    assert "warnings" not in meta
    assert "clock_timezones" not in meta
    assert "replay_overrides" not in meta
    assert "engine_is_approximate" not in meta


# ---------------------------------------------------------------------------
# 6. Batch $ref Hoisting, Redundant Metadata Strip & Ergonomics
# ---------------------------------------------------------------------------


def test_batch_hoists_shared_blocks_losslessly_and_strips_redundant_meta() -> None:
    as_of = "2026-10-12T12:00:00+08:00"
    batch = fatebridge.batch(
        calls=[
            {"id": "ov", "tool": "bazi_overview", "subject": "p1"},
            {"id": "chart", "tool": "bazi_birth_chart", "subject": "p1"},
            {"id": "tm", "tool": "bazi_timing", "subject": "p1"},
        ],
        subjects={"p1": dict(_BIRTH_SAMPLE)},
        as_of=as_of,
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
        assert "tool_name" not in meta
        assert "as_of" not in meta

    # Verify lossless resolution against standalone call
    standalone_chart = fatebridge.run(
        "bazi_birth_chart", dict(_BIRTH_SAMPLE), as_of=as_of
    )
    resolved_chart = _resolve_batch_refs(batch["results"][1]["result"], batch["shared"])
    for key, val in standalone_chart.items():
        if key != "run_metadata":
            assert resolved_chart[key] == val


def test_batch_context_injects_return_location_and_blocks_birth_leak() -> None:
    batch = fatebridge.batch(
        calls=[
            {"id": "sr", "tool": "solar_return", "subject": "p1"},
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
            "year": 2026,
            "month": 6,
            "day": 15,
            "hour": 12,
            "minute": 0,
            "timezone": "Asia/Shanghai",
            "place": "上海",
            "use_true_solar_time": True,
        },
    )
    assert batch["failed"] == 0
    sr_standalone_bj = fatebridge.run(
        "solar_return",
        {
            **_BIRTH_SAMPLE,
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "analysis_hour": 12,
            "analysis_minute": 0,
        },
    )
    sr_asc = batch["results"][0]["result"]["solar_return"]["ascendant"]["longitude"]
    wt_asc = batch["results"][1]["result"]["returns"]["solar_return"]["ascendant"][
        "longitude"
    ]
    bj_asc = sr_standalone_bj["solar_return"]["ascendant"]["longitude"]
    assert sr_asc == pytest.approx(wt_asc, abs=1e-4)
    assert abs(sr_asc - bj_asc) > 5.0  # Relocated from Beijing to Shanghai

    # context.use_true_solar_time=True must NOT leak into birth_fields tool astrology_chart
    ac_standalone = fatebridge.run("astrology_chart", dict(_BIRTH_SAMPLE))
    assert batch["results"][2]["result"]["angles"]["ascendant"][
        "longitude"
    ] == pytest.approx(ac_standalone["angles"]["ascendant"]["longitude"], abs=1e-6)


def test_batch_rejects_unsupported_subject_unused_defaults_and_gives_ergonomic_hints() -> (
    None
):
    # 1. subject on subject_mode="none" tool
    sub_res = fatebridge.batch(
        calls=[
            {
                "id": "st",
                "tool": "solar_terms_for_year",
                "subject": "p1",
                "arguments": {"year": 2026},
            }
        ],
        subjects={"p1": dict(_BIRTH_SAMPLE)},
    )
    assert sub_res["failed"] == 1
    assert any(
        issue["code"] == "unsupported_subject"
        for issue in sub_res["results"][0]["error"]["issues"]
    )

    # 2. unused key in request.defaults
    def_res = fatebridge.batch(
        calls=[
            {
                "id": "st",
                "tool": "solar_terms_for_year",
                "arguments": {"year": 2026},
            }
        ],
        defaults={"nonexistent_flag": True},
    )
    assert def_res["error_code"] == "validation_error"
    assert any(
        issue["code"] == "unused_default_argument" for issue in def_res["issues"]
    )

    # 3. BatchCall extra_forbidden hints "arguments"
    call_res = fatebridge.batch(
        calls=[
            {
                "id": "st",
                "tool": "solar_terms_for_year",
                "year": 2026,
            }
        ]
    )
    assert call_res["error_code"] == "validation_error"
    assert any("arguments" in issue["message"] for issue in call_res["issues"])

    # 4. AnalysisContext extra_forbidden hints year synonym
    ctx_res = fatebridge.batch(
        calls=[{"id": "st", "tool": "solar_terms_for_year"}],
        context={"analysis_year": 2026},
    )
    assert ctx_res["error_code"] == "validation_error"
    assert any(
        "year" in (issue.get("constraints", {}).get("suggestions") or [])
        for issue in ctx_res["issues"]
    )

    # 5. SubjectProfile timezone suggests birth_timezone
    tz_res = fatebridge.batch(
        calls=[{"id": "ov", "tool": "bazi_overview", "subject": "p1"}],
        subjects={"p1": {"birth_year": 1990, "timezone": "Asia/Shanghai"}},
    )
    assert tz_res["error_code"] == "validation_error"
    assert any(
        "birth_timezone" in (issue.get("constraints", {}).get("suggestions") or [])
        for issue in tz_res["issues"]
    )


def test_bazi_timing_person_info_hoists_identically_with_natal_tools_in_batch() -> None:
    batch = fatebridge.batch(
        calls=[
            {"id": "ov", "tool": "bazi_overview", "subject": "p1"},
            {"id": "tm", "tool": "bazi_timing", "subject": "p1"},
        ],
        subjects={"p1": dict(_BIRTH_SAMPLE)},
        context={
            "year": 2026,
            "month": 6,
            "day": 15,
            "hour": 12,
            "minute": 0,
            "timezone": "Asia/Shanghai",
        },
    )
    assert batch["failed"] == 0
    ov_pi = batch["results"][0]["result"]["person_info"]
    tm_pi = batch["results"][1]["result"]["person_info"]
    assert isinstance(ov_pi, dict) and set(ov_pi.keys()) == {"$ref"}
    assert ov_pi == tm_pi
    resolved_pi = _resolve_batch_refs(tm_pi, batch["shared"])
    assert "analysis_datetime" not in resolved_pi
    assert "分析时刻" in batch["results"][1]["result"]["summary"]


def test_batch_explicit_return_place_overrides_context_location_atomically() -> None:
    batch = fatebridge.batch(
        calls=[
            {
                "id": "sr_ny",
                "tool": "solar_return",
                "subject": "p1",
                "arguments": {"return_place": "纽约"},
            },
        ],
        subjects={"p1": dict(_BIRTH_SAMPLE)},
        context={
            "year": 2026,
            "month": 6,
            "day": 15,
            "hour": 12,
            "minute": 0,
            "timezone": "Asia/Shanghai",
            "place": "上海",
        },
    )
    assert batch["failed"] == 0
    sr_standalone_ny = fatebridge.run(
        "solar_return",
        {
            **_BIRTH_SAMPLE,
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "return_place": "纽约",
        },
    )
    assert batch["results"][0]["result"]["solar_return"]["ascendant"][
        "longitude"
    ] == pytest.approx(
        sr_standalone_ny["solar_return"]["ascendant"]["longitude"], abs=1e-4
    )
