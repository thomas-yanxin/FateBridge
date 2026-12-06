"""Opaque-box E2E tests for 82-tool delivery, isomorphism, <=10 KiB budget & scope limits."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

from tests.e2e.conftest import (
    AUGMENTED_TOOL_INPUTS,
    EXTRA_DOMAIN_INPUTS,
    assert_dotted_path_restored,
    assert_isomorphic_subset,
    augmented_inputs_for,
    call_cli_tool,
    call_mcp_tool,
    call_python_run,
    call_rest,
    find_bloat_keys,
    get_all_full_specs,
    has_dotted_path,
    rest_path_for,
    strip_run_metadata,
)
from tests.support.budget import DEFAULT_PAYLOAD_BUDGET_BYTES, compact_json_bytes

ALL_TOOL_NAMES: tuple[str, ...] = tuple(sorted(get_all_full_specs()))

SUPPLEMENTAL_MODES: tuple[tuple[str, str, dict[str, Any]], ...] = (
    ("ipip_big_five_score", "ipip_big_five", AUGMENTED_TOOL_INPUTS["ipip_big_five"]),
    ("ipip_big_five_list", "ipip_big_five", EXTRA_DOMAIN_INPUTS["ipip_big_five_list"]),
    (
        "fengshui_monthly_stars_instant",
        "fengshui_flying_stars",
        EXTRA_DOMAIN_INPUTS["fengshui_monthly_stars_instant"],
    ),
)

HORIZON_AND_ORB_PARAMS: frozenset[str] = frozenset(
    {
        "max_age_years",
        "pd_max_age_years",
        "orb",
        "orb_limit",
        "search_window_hours",
    }
)


def _assert_default_vs_full_invariants(
    label: str,
    default_payload: dict[str, Any],
    full_payload: dict[str, Any],
) -> None:
    assert find_bloat_keys(default_payload) == [], f"{label} default leaked bloat keys"
    assert find_bloat_keys(full_payload) == [], f"{label} full leaked bloat keys"

    default_bytes = compact_json_bytes(default_payload)
    assert (
        default_bytes <= DEFAULT_PAYLOAD_BUDGET_BYTES
    ), f"{label} default payload size {default_bytes}B exceeds {DEFAULT_PAYLOAD_BUDGET_BYTES}B"

    default_biz = strip_run_metadata(default_payload)
    full_biz = strip_run_metadata(full_payload)
    assert_isomorphic_subset(default_biz, full_biz)

    assert not full_payload.get("run_metadata", {}).get(
        "omitted_fields"
    ), f"{label} include=['*'] must not report omitted_fields"
    assert not full_payload.get("run_metadata", {}).get(
        "omitted_views"
    ), f"{label} include=['*'] must not report omitted_views"

    default_meta = default_payload.get("run_metadata", {})
    default_omitted_views = default_meta.get("omitted_views") or []
    default_omitted_fields = default_meta.get("omitted_fields") or []
    if default_biz != full_biz:
        assert (
            default_omitted_views or default_omitted_fields
        ), f"{label}: default differs from include=['*'] without omitted_views/omitted_fields"
    for omitted_path in default_omitted_fields:
        assert isinstance(omitted_path, str) and omitted_path
        assert not has_dotted_path(
            default_biz, omitted_path
        ), f"{label}: {omitted_path!r} still in default"
        assert has_dotted_path(
            full_biz, omitted_path
        ), f"{label}: {omitted_path!r} missing in include=['*']"


# ---------------------------------------------------------------------------
# 82-Tool & 6-Mode Isomorphism, `omitted_fields`, Hygiene & <=10 KiB Budget
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tool_name", ALL_TOOL_NAMES)
def test_all_tools_default_vs_full_budget_and_hygiene(
    tool_name: str,
    all_tool_specs: dict[str, dict[str, Any]],
    e2e_as_of: str,
) -> None:
    example = all_tool_specs[tool_name].get("example_input")
    assert isinstance(example, dict), f"{tool_name} missing dict example_input"

    default_out = call_python_run(tool_name, example, as_of=e2e_as_of)
    full_out = call_python_run(tool_name, example, as_of=e2e_as_of, include=["*"])
    assert default_out.ok, f"{tool_name} default failed: {default_out.payload}"
    assert full_out.ok, f"{tool_name} include=['*'] failed: {full_out.payload}"
    _assert_default_vs_full_invariants(tool_name, default_out.payload, full_out.payload)


@pytest.mark.parametrize(
    ("case_id", "tool_name", "payload"),
    SUPPLEMENTAL_MODES,
    ids=[case[0] for case in SUPPLEMENTAL_MODES],
)
def test_supplemental_modes_default_vs_full_budget_and_hygiene(
    case_id: str,
    tool_name: str,
    payload: dict[str, Any],
    e2e_as_of: str,
) -> None:
    default_out = call_python_run(tool_name, payload, as_of=e2e_as_of)
    full_out = call_python_run(tool_name, payload, as_of=e2e_as_of, include=["*"])
    assert default_out.ok, f"{case_id} default failed: {default_out.payload}"
    assert full_out.ok, f"{case_id} include=['*'] failed: {full_out.payload}"
    _assert_default_vs_full_invariants(case_id, default_out.payload, full_out.payload)


# ---------------------------------------------------------------------------
# Evidence Views & Wildcard `default_omit` Restoration
# ---------------------------------------------------------------------------


def test_all_tools_evidence_views_and_wildcard_default_omit(
    all_tool_specs: dict[str, dict[str, Any]],
    e2e_as_of: str,
) -> None:
    for tool_name, spec in sorted(all_tool_specs.items()):
        views = spec.get("evidence_views") or {}
        if not views:
            continue
        example_payload = dict(spec.get("example_input") or {})
        full_out = call_python_run(
            tool_name, example_payload, as_of=e2e_as_of, include=["*"]
        )
        assert full_out.ok, f"{tool_name} include=['*'] failed: {full_out.payload}"

        for view_name, view_card in sorted(views.items()):
            fields_list = list(view_card.get("fields") or [])
            if view_name == "audit":
                assert fields_list == [], f"{tool_name}.audit should be dynamic ([])"
            else:
                assert fields_list, f"{tool_name}.{view_name} empty fields"
            if "when" in view_card:
                continue
            inc_out = call_python_run(
                tool_name, example_payload, as_of=e2e_as_of, include=[view_name]
            )
            assert inc_out.ok, f"{tool_name} include=[{view_name!r}] failed"
            assert_isomorphic_subset(inc_out.payload, full_out.payload)
            inc_meta = inc_out.payload.get("run_metadata", {})
            inc_omitted = inc_meta.get("omitted_fields") or []
            inc_omitted_views = inc_meta.get("omitted_views") or []
            assert (
                view_name not in inc_omitted_views
            ), f"{tool_name} include=[{view_name!r}] left view in omitted_views"
            if view_name == "audit":
                for receipt_key in (
                    "run_id",
                    "tool_name",
                    "generated_at",
                    "engine",
                    "as_of",
                    "duration_ms",
                ):
                    assert (
                        receipt_key in inc_meta
                    ), f"{tool_name} include=['audit'] missing run_metadata.{receipt_key}"
            for fp in fields_list:
                parts = fp.split(".")
                parent_omitted = any(
                    not has_dotted_path(inc_out.payload, ".".join(parts[:idx]))
                    and has_dotted_path(full_out.payload, ".".join(parts[:idx]))
                    for idx in range(1, len(parts))
                    if parts[idx - 1] != "*"
                )
                if parent_omitted:
                    continue
                if has_dotted_path(full_out.payload, fp):
                    assert has_dotted_path(
                        inc_out.payload, fp
                    ), f"{tool_name} include=[{view_name!r}] missing {fp!r}"
                    assert (
                        fp not in inc_omitted
                    ), f"{tool_name} include=[{view_name!r}] left {fp!r} in omitted_fields"

    for tool_name, extra, wildcard_path in (
        ("ziwei_timing", {}, "scopes.*.palace_map"),
        (
            "western_specialized_chart",
            {"chart_kind": "hamburg_midpoint"},
            "midpoint_analysis.factors",
        ),
    ):
        payload = {**augmented_inputs_for(tool_name, all_tool_specs), **extra}
        default_out = call_python_run(tool_name, payload, as_of=e2e_as_of)
        full_out = call_python_run(tool_name, payload, as_of=e2e_as_of, include=["*"])
        assert default_out.ok and full_out.ok
        restored = call_python_run(
            tool_name, payload, as_of=e2e_as_of, include=[wildcard_path]
        )
        assert restored.ok
        assert_dotted_path_restored(
            strip_run_metadata(default_out.payload),
            strip_run_metadata(restored.payload),
            strip_run_metadata(full_out.payload),
            wildcard_path,
        )
        assert wildcard_path not in (
            restored.payload["run_metadata"].get("omitted_fields") or []
        )


# ---------------------------------------------------------------------------
# 5-Surface Delivery Parity (default / view / dotted / * / fields)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_five_surface_delivery_parity_across_modes(
    mcp_client: Client,
    rest_client: TestClient,
    all_tool_specs: dict[str, dict[str, Any]],
    e2e_as_of: str,
) -> None:
    tool_name = "bazi_birth_chart"
    payload = augmented_inputs_for(tool_name, all_tool_specs)
    rest_path = rest_path_for(tool_name, all_tool_specs)
    view_name = "calendar_basis"
    view_fields = list(all_tool_specs[tool_name]["evidence_views"][view_name]["fields"])
    proj_fields = ["four_pillars", "day_master"]

    py_default = call_python_run(tool_name, payload, as_of=e2e_as_of)
    py_full = call_python_run(tool_name, payload, as_of=e2e_as_of, include=["*"])
    assert py_default.ok and py_full.ok
    omitted_views = py_default.payload["run_metadata"].get("omitted_views") or []
    assert view_name in omitted_views
    dotted_path = view_fields[0]

    modes: list[tuple[str, dict[str, Any], list[tuple[str, str]], dict[str, Any]]] = [
        ("default", {}, [("as_of", e2e_as_of)], {}),
        (
            "view",
            {"include": [view_name]},
            [("as_of", e2e_as_of), ("include", view_name)],
            {"include": [view_name]},
        ),
        (
            "dotted",
            {"include": [dotted_path]},
            [("as_of", e2e_as_of), ("include", dotted_path)],
            {"include": [dotted_path]},
        ),
        (
            "audit",
            {"include": ["audit"]},
            [("as_of", e2e_as_of), ("include", "audit")],
            {"include": ["audit"]},
        ),
        (
            "star",
            {"include": ["*"]},
            [("as_of", e2e_as_of), ("include", "*")],
            {"include": ["*"]},
        ),
        (
            "fields",
            {"fields": proj_fields},
            [("as_of", e2e_as_of)] + [("fields", f) for f in proj_fields],
            {"fields": proj_fields},
        ),
    ]

    for mode_name, py_kw, rest_params, mcp_ctrl in modes:
        py_out = call_python_run(tool_name, payload, as_of=e2e_as_of, **py_kw)
        mcp_out = await call_mcp_tool(
            mcp_client,
            "run_calculation",
            {"tool": tool_name, "arguments": payload, "as_of": e2e_as_of, **mcp_ctrl},
        )
        rest_out = call_rest(
            rest_client, "POST", rest_path, json_body=payload, params=rest_params
        )
        cli_out = call_cli_tool(tool_name, payload, as_of=e2e_as_of, **py_kw)
        batch_out = await call_mcp_tool(
            mcp_client,
            "run_batch",
            {
                "calls": [
                    {"id": "c1", "tool": tool_name, "arguments": payload, **mcp_ctrl}
                ],
                "as_of": e2e_as_of,
            },
        )

        for out in (py_out, mcp_out, rest_out, cli_out, batch_out):
            assert out.ok, f"{mode_name} failed: {out.payload}"

        assert batch_out.payload["as_of"] == e2e_as_of
        batch_result = batch_out.payload["results"][0]["result"]
        expected_biz = strip_run_metadata(py_out.payload)
        for is_batch, surface_payload in (
            (False, py_out.payload),
            (False, mcp_out.payload),
            (False, rest_out.payload),
            (False, cli_out.payload),
            (True, batch_result),
        ):
            assert strip_run_metadata(surface_payload) == expected_biz
            assert_isomorphic_subset(surface_payload, py_full.payload)
            meta = surface_payload.get("run_metadata") or {}
            if is_batch and mode_name not in {"star", "audit"}:
                assert "as_of" not in meta and "tool_name" not in meta
            elif mode_name in {"star", "audit"} or "as_of" in meta:
                assert meta["as_of"] == e2e_as_of
            if mode_name in {"star", "audit"}:
                assert isinstance(meta["duration_ms"], (int, float))
                assert "audit" not in (meta.get("omitted_views") or [])
            else:
                assert "duration_ms" not in meta
                assert "run_id" not in meta
            if mode_name in {"star", "fields"}:
                assert not meta.get("omitted_views")
                assert not meta.get("omitted_fields")
            if mode_name == "view":
                assert view_name not in (meta.get("omitted_views") or [])
                for fp in view_fields:
                    assert has_dotted_path(surface_payload, fp)
                    assert fp not in (meta.get("omitted_fields") or [])
            if mode_name == "dotted":
                assert has_dotted_path(surface_payload, dotted_path)
                assert dotted_path not in (meta.get("omitted_fields") or [])
            if mode_name == "fields":
                assert set(strip_run_metadata(surface_payload)) == {
                    "four_pillars",
                    "day_master",
                }


# ---------------------------------------------------------------------------
# Scope Parameters & Explicit `*_total_count` Bounds
# ---------------------------------------------------------------------------


def _iter_dict_nodes_with_ancestors(
    obj: Any,
    prefix: str = "",
    ancestors: tuple[tuple[str, dict[str, Any]], ...] = (),
) -> Iterator[tuple[str, dict[str, Any], tuple[tuple[str, dict[str, Any]], ...]]]:
    if isinstance(obj, dict):
        yield prefix, obj, ancestors
        next_ancestors = ((prefix, obj), *ancestors)
        for key, value in obj.items():
            yield from _iter_dict_nodes_with_ancestors(
                value, f"{prefix}.{key}" if prefix else str(key), next_ancestors
            )
    elif isinstance(obj, list):
        for index, item in enumerate(obj):
            yield from _iter_dict_nodes_with_ancestors(
                item, f"{prefix}[{index}]", ancestors
            )


def _assert_total_count_invariants(
    tool_name: str, payload: dict[str, Any], *, expect_equal_when_no_limit: bool
) -> None:
    for path, node, ancestors in _iter_dict_nodes_with_ancestors(
        strip_run_metadata(payload)
    ):
        for key, value in node.items():
            if key.endswith("_total_count"):
                stem = key[: -len("_total_count")]
            elif key.startswith("total_") and key.endswith("_count"):
                stem = key[len("total_") : -len("_count")]
            else:
                continue
            assert isinstance(value, int) and value >= 0
            candidates = (
                stem,
                f"{stem}_contacts",
                f"{stem}_hits",
                f"{stem}_intervals",
                f"{stem}_windows",
                f"{stem}_aspects",
                f"{stem}_activations",
            )
            matched = [node[c] for c in candidates if isinstance(node.get(c), list)]
            if not matched:
                for _, anc_node in ancestors:
                    anc_matched = [
                        anc_node[c]
                        for c in candidates
                        if isinstance(anc_node.get(c), list)
                    ]
                    if anc_matched:
                        matched = anc_matched
                        break
            assert matched, f"{tool_name} {path}.{key}={value} missing list"
            for items in matched:
                assert len(items) <= value
                if expect_equal_when_no_limit:
                    assert len(items) == value


def test_astro_and_western_scope_limits_and_total_counts(
    all_tool_specs: dict[str, dict[str, Any]],
    e2e_as_of: str,
) -> None:
    # 1. astrology_chart max_aspects
    astro_base = augmented_inputs_for("astrology_chart", all_tool_specs)
    astro_full = call_python_run(
        "astrology_chart", astro_base, as_of=e2e_as_of, include=["*"]
    )
    astro_cap = call_python_run(
        "astrology_chart", {**astro_base, "max_aspects": 5}, as_of=e2e_as_of
    )
    assert astro_full.ok and astro_cap.ok
    _assert_total_count_invariants(
        "astrology_chart", astro_full.payload, expect_equal_when_no_limit=True
    )
    _assert_total_count_invariants(
        "astrology_chart", astro_cap.payload, expect_equal_when_no_limit=False
    )
    assert len(astro_cap.payload["aspects"]) == 5
    assert astro_cap.payload["chart_profile"]["aspects_total_count"] == len(
        astro_full.payload["aspects"]
    )

    # 2. transit_chart window (1d vs 90d valid, >366d default -> 422) & max_hits (2 vs all, 0/201 -> 422)
    tr_base = augmented_inputs_for("transit_chart", all_tool_specs)
    tr_1 = call_python_run(
        "transit_chart",
        {**tr_base, "window_start": "2026-10-12", "window_end": "2026-10-13"},
        as_of=e2e_as_of,
        include=["*"],
    )
    tr_90 = call_python_run(
        "transit_chart",
        {**tr_base, "window_start": "2026-10-12", "window_end": "2027-01-10"},
        as_of=e2e_as_of,
        include=["*"],
    )
    tr_full = call_python_run("transit_chart", tr_base, as_of=e2e_as_of, include=["*"])
    tr_cap = call_python_run(
        "transit_chart", {**tr_base, "max_hits": 2}, as_of=e2e_as_of, include=["*"]
    )
    assert tr_1.ok and tr_90.ok and tr_full.ok and tr_cap.ok
    tr_1_tc = tr_1.payload
    tr_90_tc = tr_90.payload
    assert "transit_timeline" not in tr_1_tc and "transit_timeline" not in tr_90_tc
    assert isinstance(tr_1_tc["ingresses"], list) and isinstance(
        tr_1_tc["aspect_events"], list
    )
    assert len(tr_90_tc["ingresses"]) > len(tr_1_tc["ingresses"])
    assert tr_90_tc["aspect_events_total_count"] > tr_1_tc["aspect_events_total_count"]
    assert tr_90_tc["ingresses_total_count"] == len(tr_90_tc["ingresses"])
    assert tr_90_tc["aspect_events_total_count"] == len(tr_90_tc["aspect_events"])
    _assert_total_count_invariants(
        "transit_chart", tr_full.payload, expect_equal_when_no_limit=True
    )
    _assert_total_count_invariants(
        "transit_chart", tr_cap.payload, expect_equal_when_no_limit=False
    )
    assert len(tr_cap.payload["aspects"]) == 2
    assert tr_cap.payload["aspects_total_count"] == len(tr_full.payload["aspects"])
    err_wide = call_python_run(
        "transit_chart",
        {**tr_base, "window_start": "2026-01-01", "window_end": "2027-06-01"},
        as_of=e2e_as_of,
    )
    assert not err_wide.ok and err_wide.status_code == 422
    for invalid_hits in (0, 201):
        err = call_python_run(
            "transit_chart", {**tr_base, "max_hits": invalid_hits}, as_of=e2e_as_of
        )
        assert not err.ok and err.status_code == 422

    # 3. western_event_chart(election) search_window_hours (0 vs 24 valid, -1/169 -> 422)
    el_base = {
        **augmented_inputs_for("western_event_chart", all_tool_specs),
        "event_kind": "election",
        "topic_id": "general",
    }
    el_base.pop("category", None)
    el_0 = call_python_run(
        "western_event_chart",
        {**el_base, "search_window_hours": 0},
        as_of=e2e_as_of,
        include=["*"],
    )
    el_24 = call_python_run(
        "western_event_chart",
        {**el_base, "search_window_hours": 24},
        as_of=e2e_as_of,
        include=["*"],
    )
    assert el_0.ok and el_24.ok
    assert not el_0.payload.get("candidate_windows")
    assert el_24.payload["candidate_windows_total_count"] >= len(
        el_24.payload["candidate_windows"]
    )
    for invalid in (-1, 169):
        err = call_python_run(
            "western_event_chart",
            {**el_base, "search_window_hours": invalid},
            as_of=e2e_as_of,
        )
        assert not err.ok and err.status_code == 422

    # 4. orb_limit & max_age_years monotonic scope & boundaries
    base = augmented_inputs_for("western_lifespan_technique", all_tool_specs)
    for tech in (
        "planetary_arc_directions",
        "sidereal_progressions",
    ):
        c0 = len(
            call_python_run(
                "western_lifespan_technique",
                {**base, "technique": tech, "orb_limit": 0.0},
                as_of=e2e_as_of,
                include=["*"],
            ).payload["aspects"]
        )
        c15 = len(
            call_python_run(
                "western_lifespan_technique",
                {**base, "technique": tech, "orb_limit": 15.0},
                as_of=e2e_as_of,
                include=["*"],
            ).payload["aspects"]
        )
        assert c0 < c15
        for bad_orb in (-0.1, 15.1):
            err = call_python_run(
                "western_lifespan_technique",
                {**base, "technique": tech, "orb_limit": bad_orb},
                as_of=e2e_as_of,
            )
            assert not err.ok and err.status_code == 422

    persian_base = {
        k: v
        for k, v in base.items()
        if k
        not in {
            "analysis_year",
            "analysis_month",
            "analysis_day",
            "window_start",
            "window_end",
            "division",
            "time_key",
            "start_planet",
            "mode",
            "release_mode",
            "arc_source",
            "orb_limit",
            "max_hits",
        }
    }
    assert "max_age_years" not in {
        k
        for k in all_tool_specs["western_lifespan_technique"]["input_schema"][
            "properties"
        ]
        if k not in HORIZON_AND_ORB_PARAMS and k.startswith("max_")
    }
    p10 = call_python_run(
        "western_lifespan_technique",
        {**persian_base, "technique": "persian_directions", "max_age_years": 10.0},
        as_of=e2e_as_of,
        include=["*"],
    )
    p200 = call_python_run(
        "western_lifespan_technique",
        {**persian_base, "technique": "persian_directions", "max_age_years": 200.0},
        as_of=e2e_as_of,
        include=["*"],
    )
    assert p10.ok and p200.ok
    assert len(p10.payload["aspects"]) < len(p200.payload["aspects"])
    for bad_age in (0.0, 200.1):
        err = call_python_run(
            "western_lifespan_technique",
            {
                **persian_base,
                "technique": "persian_directions",
                "max_age_years": bad_age,
            },
            as_of=e2e_as_of,
        )
        assert not err.ok and err.status_code == 422


def test_bazi_knowledge_and_solar_terms_scope_boundaries(
    all_tool_specs: dict[str, dict[str, Any]],
    e2e_as_of: str,
) -> None:
    # bazi_timing(scope=yearly) window span (<= 20 years)
    yt_base = {**augmented_inputs_for("bazi_timing", all_tool_specs), "scope": "yearly"}
    y0 = int(yt_base["analysis_year"])
    assert call_python_run(
        "bazi_timing",
        {**yt_base, "window_start": f"{y0}-03-01", "window_end": f"{y0 + 19}-06-01"},
        as_of=e2e_as_of,
    ).ok
    yt_err = call_python_run(
        "bazi_timing",
        {**yt_base, "window_start": f"{y0}-01-01", "window_end": f"{y0 + 21}-01-01"},
        as_of=e2e_as_of,
    )
    assert not yt_err.ok and yt_err.status_code == 422

    # bazi_timing(scope=monthly) window span (<= 36 months)
    mt_base = {
        **augmented_inputs_for("bazi_timing", all_tool_specs),
        "scope": "monthly",
    }
    assert (
        len(
            call_python_run(
                "bazi_timing",
                {**mt_base, "window_start": "2026-10-12", "window_end": "2026-10-15"},
                as_of=e2e_as_of,
            ).payload["monthly_timeline"]
        )
        == 1
    )
    assert (
        len(
            call_python_run(
                "bazi_timing",
                {**mt_base, "window_start": "2026-01-01", "window_end": "2028-11-30"},
                as_of=e2e_as_of,
            ).payload["monthly_timeline"]
        )
        == 36
    )
    for bad_ws, bad_we in (("2026-01-01", "2029-01-31"),):
        err = call_python_run(
            "bazi_timing",
            {**mt_base, "window_start": bad_ws, "window_end": bad_we},
            as_of=e2e_as_of,
        )
        assert not err.ok and err.status_code == 422

    # bazi_timing(scope=daily) window span (<= 31 days; under day_rollover_at_23 civil 23:00..23:59 overlaps next day)
    dt_base = {**augmented_inputs_for("bazi_timing", all_tool_specs), "scope": "daily"}
    assert (
        len(
            call_python_run(
                "bazi_timing",
                {
                    **dt_base,
                    "window_start": "2026-10-12",
                    "window_end": "2026-10-12",
                },
                as_of=e2e_as_of,
            ).payload["daily_timeline"]
        )
        == 2
    )
    assert (
        len(
            call_python_run(
                "bazi_timing",
                {
                    **dt_base,
                    "zi_hour_policy": "night_zi_same_day_next_hour_stem",
                    "window_start": "2026-10-12",
                    "window_end": "2026-10-12",
                },
                as_of=e2e_as_of,
            ).payload["daily_timeline"]
        )
        == 1
    )
    assert (
        len(
            call_python_run(
                "bazi_timing",
                {
                    **dt_base,
                    "zi_hour_policy": "night_zi_same_day_next_hour_stem",
                    "window_start": "2026-10-12",
                    "window_end": "2026-11-11",
                },
                as_of=e2e_as_of,
            ).payload["daily_timeline"]
        )
        == 31
    )
    err = call_python_run(
        "bazi_timing",
        {**dt_base, "window_start": "2026-10-12", "window_end": "2026-11-13"},
        as_of=e2e_as_of,
    )
    assert not err.ok and err.status_code == 422

    # solar_terms_for_year jieqis filter
    st = call_python_run(
        "solar_terms_for_year",
        {"analysis_year": 2026, "jieqis": ["立春", "春分"]},
        as_of=e2e_as_of,
        include=["*"],
    )
    assert st.ok
    term_lists = [
        v
        for v in strip_run_metadata(st.payload).values()
        if isinstance(v, list) and v and isinstance(v[0], dict)
    ]
    assert len(term_lists) == 1 and len(term_lists[0]) == 2


def test_audit_and_business_array_union_and_nested_omit_precedence(
    e2e_as_of: str,
) -> None:
    """Single-pass audit+business selection preserves dict array length/order and nested omit precedence."""
    from fatebridge.application.columnar import decode_columnar, encode_columnar
    from fatebridge.application.projection import project_fields, prune_omitted_paths

    astro_birth = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_place": "北京",
    }
    full = call_python_run(
        "astrology_chart", astro_birth, as_of=e2e_as_of, include=["*"]
    )
    assert full.ok
    union = call_python_run(
        "astrology_chart",
        astro_birth,
        as_of=e2e_as_of,
        fields=["audit", "planets.*.id"],
    )
    assert union.ok
    assert len(union.payload["planets"]) == 11
    assert [p["id"] for p in union.payload["planets"]] == [
        p["id"] for p in full.payload["planets"]
    ]
    assert union.payload["planets"][0]["dignity"]["scope"]
    assert_isomorphic_subset(
        strip_run_metadata(union.payload), strip_run_metadata(full.payload)
    )

    audit_only = call_python_run(
        "astrology_chart", astro_birth, as_of=e2e_as_of, fields=["audit"]
    )
    assert audit_only.ok
    assert len(audit_only.payload["planets"]) == 11
    assert all(isinstance(p, dict) for p in audit_only.payload["planets"])
    assert audit_only.payload["planets"][7] == {}
    assert_isomorphic_subset(
        strip_run_metadata(audit_only.payload), strip_run_metadata(full.payload)
    )
    encoded_planets = encode_columnar(audit_only.payload["planets"])
    assert decode_columnar(encoded_planets) == audit_only.payload["planets"]

    # Nested-omit precedence in _omit_node
    sample = {
        "dayun": [
            {"index": 1, "pillar": "甲子", "verses": ["v1"]},
            {"index": 2, "pillar": "乙丑", "verses": ["v2"]},
        ],
        "core": {"ok": True},
    }
    omitted_child, omitted_paths = prune_omitted_paths(
        sample,
        default_omit=("dayun", "dayun.*.verses"),
        include_paths=("dayun",),
    )
    assert omitted_child["dayun"] == [
        {"index": 1, "pillar": "甲子"},
        {"index": 2, "pillar": "乙丑"},
    ]
    assert omitted_paths == ["dayun.*.verses"]

    both_included, none_omitted = prune_omitted_paths(
        sample,
        default_omit=("dayun", "dayun.*.verses"),
        include_paths=("dayun", "dayun.*.verses"),
    )
    assert both_included == sample
    assert none_omitted == []

    # Including only child path without omitted parent list must not leak unlabelled shells.
    no_shells, parent_omitted = prune_omitted_paths(
        sample,
        default_omit=("dayun", "dayun.*.verses"),
        include_paths=("dayun.*.verses",),
    )
    assert "dayun" not in no_shells
    assert parent_omitted == ["dayun"]

    # Explicit fields projection of child path works directly.
    explicit = project_fields(sample, ["dayun.*.verses"])
    assert explicit == {"dayun": [{"verses": ["v1"]}, {"verses": ["v2"]}]}
