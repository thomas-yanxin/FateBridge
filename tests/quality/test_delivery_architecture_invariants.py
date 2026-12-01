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
from fatebridge.core.public_output import AUDIT_VIEW_NAME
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
        valid_views = set(spec_by_name[tool_name].omit_views) | {AUDIT_VIEW_NAME}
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
                    set(spec_by_name[other_tool].omit_views) | {AUDIT_VIEW_NAME}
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
        assert AUDIT_VIEW_NAME not in spec.omit_views, spec.name
        derived = evidence_views(spec) or {}
        assert set(derived.keys()) == set(spec.omit_views.keys()) | {AUDIT_VIEW_NAME}
        assert derived[AUDIT_VIEW_NAME]["fields"] == []
        assert derived[AUDIT_VIEW_NAME]["purpose"].strip()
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


def test_vedic_chart_divisions_controlled_via_include() -> None:
    vedic_birth = {k: v for k, v in _BIRTH_SAMPLE.items() if k != "gender"}
    res_default = fatebridge.run("vedic_chart", vedic_birth)
    assert "d9" in res_default["run_metadata"].get("omitted_views", [])
    assert "divisions" in res_default["run_metadata"].get("omitted_views", [])

    res = fatebridge.run("vedic_chart", vedic_birth, include=["divisions"])
    charts = res["charts"]
    assert "d2" in charts
    assert "d9" in charts
    omitted_views = set(res["run_metadata"].get("omitted_views", []))
    assert "d9" not in omitted_views
    assert "divisions" not in omitted_views


def test_windowed_timelines_and_optional_dasha_via_include() -> None:
    firdaria_win = fatebridge.run(
        "firdaria",
        {
            **_BIRTH_SAMPLE,
            "window_start": "2026-01-01",
            "window_end": "2028-12-31",
        },
    )
    assert "timeline" in firdaria_win
    assert "timeline" not in firdaria_win["run_metadata"].get("omitted_views", [])

    vedic_birth = {k: v for k, v in _BIRTH_SAMPLE.items() if k != "gender"}
    dasha = fatebridge.run(
        "vimshottari_dasha",
        vedic_birth,
        include=["yogini"],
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
    for hidden in (
        "run_id",
        "generated_at",
        "duration_ms",
        "tool_name",
        "engine",
        "as_of",
        "warnings",
        "clock_timezones",
        "replay_overrides",
        "engine_is_approximate",
    ):
        assert hidden not in meta, hidden
    assert AUDIT_VIEW_NAME in meta["omitted_views"]

    audited = fatebridge.run("bazi_overview", dict(_BIRTH_SAMPLE), include=["audit"])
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


# ---------------------------------------------------------------------------
# 6. Batch $ref Hoisting, Redundant Metadata Strip & Ergonomics
# ---------------------------------------------------------------------------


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
        for hidden in (
            "tool_name",
            "as_of",
            "run_id",
            "generated_at",
            "duration_ms",
            "engine",
        ):
            assert hidden not in meta, hidden

    # Verify lossless resolution against standalone call
    standalone_chart = _normalize_geocoder_source(
        fatebridge.run("bazi_birth_chart", dict(_BIRTH_SAMPLE), as_of=as_of)
    )
    resolved_chart = _normalize_geocoder_source(
        _resolve_batch_refs(batch["results"][1]["result"], batch["shared"])
    )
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
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "Asia/Shanghai",
            "analysis_place": "上海",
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
    sr_asc = batch["results"][0]["result"]["ascendant"]["longitude"]
    wt_asc = batch["results"][1]["result"]["returns"]["solar_return"]["ascendant"][
        "longitude"
    ]
    bj_asc = sr_standalone_bj["ascendant"]["longitude"]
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
                "arguments": {"analysis_year": 2026},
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
                "arguments": {"analysis_year": 2026},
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
                "analysis_year": 2026,
            }
        ]
    )
    assert call_res["error_code"] == "validation_error"
    assert any("arguments" in issue["message"] for issue in call_res["issues"])

    # 4. AnalysisContext extra_forbidden hints analysis_year synonym
    ctx_res = fatebridge.batch(
        calls=[{"id": "st", "tool": "solar_terms_for_year"}],
        context={"year": 2026},
    )
    assert ctx_res["error_code"] == "validation_error"
    assert any(
        "analysis_year" in (issue.get("constraints", {}).get("suggestions") or [])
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
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "Asia/Shanghai",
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
                "arguments": {"analysis_place": "纽约"},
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
            "analysis_place": "纽约",
        },
    )
    assert batch["results"][0]["result"]["ascendant"]["longitude"] == pytest.approx(
        sr_standalone_ny["ascendant"]["longitude"], abs=1e-4
    )


def test_removed_dual_switches_deliver_losslessly_via_include_and_fields() -> None:
    vedic_birth = {k: v for k, v in _BIRTH_SAMPLE.items() if k != "gender"}
    astro_birth = {
        **_BIRTH_SAMPLE,
        "birth_longitude": 116.4074,
        "birth_latitude": 39.9042,
    }

    # 1. ipip_big_five -> item_breakdown view
    ipip_base = {"action": "score", "ratings": [3] * 50}
    ipip_default = fatebridge.run("ipip_big_five", ipip_base)
    assert "item_breakdown" not in ipip_default
    ipip_full = fatebridge.run("ipip_big_five", ipip_base, include=["item_breakdown"])
    assert len(ipip_full["item_breakdown"]) == 50

    # 2. vimshottari_dasha -> yogini / ashtottari / chara views + summary parity
    vd_default = fatebridge.run("vimshottari_dasha", vedic_birth)
    for key in ("yogini", "ashtottari", "chara"):
        assert key not in vd_default
        assert key not in vd_default["summary"].lower()
    vd_inc = fatebridge.run(
        "vimshottari_dasha", vedic_birth, include=["yogini", "ashtottari", "chara"]
    )
    assert {"yogini", "ashtottari", "chara"} <= set(vd_inc)

    # 3. vedic_chart -> d9 / d10 / divisions views
    vc = fatebridge.run("vedic_chart", vedic_birth, fields=["d9", "d10"])
    assert set(vc["charts"]) == {"d9", "d10"}

    # 4. primary_directions -> full timeline via include=["timeline"]
    pd_full = fatebridge.run("primary_directions", astro_birth, include=["timeline"])
    assert len(pd_full["timeline"]) == pd_full["total_timeline_count"]

    # 5. primary_directions_chart -> bounds_overlay via include=["bounds_overlay"]
    pdc = fatebridge.run(
        "primary_directions_chart", astro_birth, include=["bounds_overlay"]
    )
    assert pdc["bounds_overlay"]["enabled"] is True

    # 6. western_timing -> firdaria_timeline via include=["firdaria_timeline"]
    wt_default = fatebridge.run("western_timing", astro_birth)
    assert "timeline" not in wt_default["time_lords"]["firdaria"]
    wt_ft = fatebridge.run("western_timing", astro_birth, include=["firdaria_timeline"])
    assert len(wt_ft["time_lords"]["firdaria"]["timeline"]) >= 9

    # 7. fengshui_monthly_stars -> daily_hourly_palaces view
    fs_m = fatebridge.run(
        "fengshui_monthly_stars",
        {"query_at": "2026-04-06T10:30:00+08:00"},
        include=["daily_hourly_palaces"],
    )
    assert "palaces" in fs_m["layers"]["monthly_stars"]["daily_stars"]
    assert "palaces" in fs_m["layers"]["monthly_stars"]["hourly_stars"]

    # 8. fengshui_assess -> layout_analysis computed automatically when placements present
    fs_a = fatebridge.run(
        "fengshui_assess",
        {
            "methods": ["bazhai"],
            "placements": [{"purpose": "desk", "location_direction": "n"}],
        },
        include=["layout_details"],
    )
    assert fs_a["layout_analysis"]["status"] == "partial"
    assert "adjustment_options" in fs_a["layout_analysis"]
