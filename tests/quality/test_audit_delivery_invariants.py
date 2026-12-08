"""First-principles invariants for universal Tier-2 `audit` view and deterministic default delivery."""

from __future__ import annotations

import json
from typing import Any

import pytest

import fatebridge
from fatebridge.application.examples import example_input
from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.core.public_output import (
    AUDIT_EXACT_KEYS,
    AUDIT_VIEW_NAME,
    is_audit_entry,
)
from fatebridge.core.receipt_models import RECEIPT_TELEMETRY_KEYS, RunMetadata
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.utils.errors import ParameterError

PINNED_AS_OF = "2026-10-12T12:00:00+08:00"
FULL_RECEIPT_KEYS = frozenset(
    {"run_id", "tool_name", "generated_at", "engine", "as_of", "duration_ms"}
)


def _compact_json(payload: object) -> str:
    return json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    )


def _walk_audit_leaks(node: Any, *, path: str = "", depth: int = 0) -> list[str]:
    leaks: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if depth == 0 and key == "run_metadata":
                continue
            child_path = f"{path}.{key}" if path else str(key)
            if is_audit_entry(str(key), value, depth=depth):
                leaks.append(child_path)
                continue
            if isinstance(value, (dict, list)):
                leaks.extend(_walk_audit_leaks(value, path=child_path, depth=depth + 1))
    elif isinstance(node, list):
        for idx, elem in enumerate(node):
            if isinstance(elem, (dict, list)):
                leaks.extend(
                    _walk_audit_leaks(elem, path=f"{path}[{idx}]", depth=depth + 1)
                )
    return leaks


def _assert_isomorphic_subset(subset: Any, superset: Any, *, path: str = "") -> None:
    if isinstance(subset, dict):
        assert isinstance(superset, dict), f"{path}: expected dict"
        for key, sub_val in subset.items():
            assert key in superset, f"{path}.{key} missing from superset"
            _assert_isomorphic_subset(
                sub_val,
                superset[key],
                path=f"{path}.{key}" if path else str(key),
            )
    elif isinstance(subset, list):
        assert isinstance(superset, list), f"{path}: expected list"
        assert len(subset) == len(superset), f"{path}: list length mismatch"
        for idx, (sub_item, super_item) in enumerate(zip(subset, superset)):
            _assert_isomorphic_subset(sub_item, super_item, path=f"{path}[{idx}]")
    else:
        assert subset == superset, f"{path}: {subset!r} != {superset!r}"


def _business_body(payload: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in payload.items() if k not in {"run_metadata", "summary"}}


def test_default_delivery_determinism_and_clock_free_batch_across_all_tools() -> None:
    """Clock-free/seed-free tools are byte-identical without as_of; all seed-free tools are byte-identical with pinned as_of."""
    catalog = all_catalog()
    assert len(catalog) == 62

    nondeterministic_unpinned: list[str] = []
    nondeterministic_pinned: list[str] = []

    for spec in catalog:
        args = dict(example_input(spec) or {})

        # 1. Unpinned consecutive runs
        out1 = fatebridge.run(spec.name, args)
        out2 = fatebridge.run(spec.name, args)
        meta1 = out1.get("run_metadata") or {}
        clock_read = bool(meta1.get("clock_timezones")) or (
            "current_time_frozen" in (meta1.get("warnings") or [])
        )
        has_seed_override = bool(meta1.get("replay_overrides"))
        if not clock_read and not has_seed_override:
            if _compact_json(out1) != _compact_json(out2):
                nondeterministic_unpinned.append(spec.name)

        # 2. Pinned as_of consecutive runs
        p1 = fatebridge.run(spec.name, args, as_of=PINNED_AS_OF)
        p2 = fatebridge.run(spec.name, args, as_of=PINNED_AS_OF)
        p_meta1 = p1.get("run_metadata") or {}
        if not p_meta1.get("replay_overrides"):
            if _compact_json(p1) != _compact_json(p2):
                nondeterministic_pinned.append(spec.name)

    assert not nondeterministic_unpinned, (
        f"Clock-free/seed-free tools emitted nondeterministic default JSON without as_of: "
        f"{nondeterministic_unpinned}"
    )
    assert not nondeterministic_pinned, (
        f"Seed-free tools emitted nondeterministic default JSON with pinned as_of: "
        f"{nondeterministic_pinned}"
    )

    # 3. Clock-free batch without as_of omits top-level as_of and is byte-identical
    batch_kwargs: dict[str, Any] = {
        "subjects": {
            "p1": {
                "gender": "male",
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 10,
                "birth_minute": 30,
                "birth_timezone": "Asia/Shanghai",
                "birth_place": "北京",
            }
        },
        "calls": [
            {
                "id": "ov",
                "tool": "bazi_birth_chart",
                "subject": "p1",
                "arguments": {"analysis_year": 2025},
            },
            {"id": "mg", "tool": "fengshui_minggua", "subject": "p1"},
        ],
    }
    b1 = fatebridge.batch(**batch_kwargs)
    b2 = fatebridge.batch(**batch_kwargs)
    assert b1["failed"] == 0 and b2["failed"] == 0
    assert "as_of" not in b1
    assert _compact_json(b1) == _compact_json(b2)


def test_zero_telemetry_and_audit_leakage_and_lossless_roundtrip_across_all_tools() -> (
    None
):
    """All catalog tools stay telemetry/audit-free by default, round-trip losslessly via audit/*, and meet budgets."""
    assert len(all_catalog()) == 62
    catalog = all_catalog()
    options = ExecutionOptions(as_of=PINNED_AS_OF)

    telemetry_leaks: dict[str, list[str]] = {}
    audit_leaks: dict[str, list[str]] = {}
    budget_breaches: list[tuple[str, int]] = []
    total_default_bytes = 0
    total_audit_bytes = 0

    for spec in catalog:
        args = dict(example_input(spec) or {})
        request = spec.request_model.model_validate(args)
        raw = execute_with_receipt(spec, request, options=options)

        default_out = deliver_response(raw, spec=spec, request=request)
        audit_out = deliver_response(
            raw, spec=spec, request=request, include=[AUDIT_VIEW_NAME]
        )
        full_out = deliver_response(raw, spec=spec, request=request, include=["*"])

        # Contract validation on all 3 tiers
        assert spec.output_model is not None
        spec.output_model.model_validate(default_out)
        spec.output_model.model_validate(audit_out)
        spec.output_model.model_validate(full_out)

        # 1. Zero high-entropy telemetry in default run_metadata
        meta = default_out.get("run_metadata") or {}
        bad_meta = [k for k in RECEIPT_TELEMETRY_KEYS if k in meta]
        clock_read = bool(meta.get("clock_timezones")) or (
            "current_time_frozen" in (meta.get("warnings") or [])
        )
        if "as_of" in meta and not clock_read:
            bad_meta.append("as_of(clock_not_read)")
        if bad_meta:
            telemetry_leaks[spec.name] = sorted(bad_meta)

        # 2. Zero academic/engineering audit leakage outside run_metadata
        leaks = _walk_audit_leaks(default_out)
        if leaks:
            audit_leaks[spec.name] = leaks[:10]
        assert "analysis_type" not in default_out, spec.name
        assert AUDIT_EXACT_KEYS.isdisjoint(
            k for k in default_out if k != "run_metadata"
        ), spec.name

        # 3. Lossless include=["audit"] round-trip
        audit_meta = audit_out.get("run_metadata") or {}
        assert FULL_RECEIPT_KEYS <= set(audit_meta), (
            spec.name,
            FULL_RECEIPT_KEYS - set(audit_meta),
        )
        RunMetadata.model_validate(audit_meta, context={"full_result": True})
        assert AUDIT_VIEW_NAME not in (audit_meta.get("omitted_views") or []), spec.name

        default_domain_views = [
            v for v in (meta.get("omitted_views") or []) if v != AUDIT_VIEW_NAME
        ]
        audit_domain_views = list(audit_meta.get("omitted_views") or [])
        assert audit_domain_views == default_domain_views, (
            spec.name,
            default_domain_views,
            audit_domain_views,
        )

        # 4. Lossless include=["*"] round-trip
        full_meta = full_out.get("run_metadata") or {}
        assert FULL_RECEIPT_KEYS <= set(full_meta), spec.name
        assert not full_meta.get("omitted_views"), spec.name
        assert not full_meta.get("omitted_fields"), spec.name

        # 5. Monotonic isomorphic nesting: default <= audit <= full
        _assert_isomorphic_subset(
            _business_body(default_out), _business_body(audit_out), path=spec.name
        )
        _assert_isomorphic_subset(
            _business_body(audit_out), _business_body(full_out), path=spec.name
        )

        # 6. Per-tool and aggregate byte budgets
        default_size = len(_compact_json(default_out).encode("utf-8"))
        audit_size = len(_compact_json(audit_out).encode("utf-8"))
        total_default_bytes += default_size
        total_audit_bytes += audit_size
        if default_size > 10_240:
            budget_breaches.append((spec.name, default_size))

    assert not telemetry_leaks, f"Default receipt telemetry leaks: {telemetry_leaks}"
    assert not audit_leaks, f"Default audit-field leaks: {audit_leaks}"
    assert not budget_breaches, f"Tools exceeding 10 KiB default cap: {budget_breaches}"
    assert (
        total_default_bytes <= 355_000
    ), f"Aggregate 62-tool default bytes exceeded 355 KB guardrail: {total_default_bytes}"
    assert (
        total_default_bytes < total_audit_bytes
    ), f"Default ({total_default_bytes}) should be smaller than audit ({total_audit_bytes})"


def test_fields_projection_cleanliness_actionable_alerts_and_audit_typo_suggestion() -> (
    None
):
    """Strict fields omits run_metadata when clean, preserves actionable alerts, and allows explicit receipt fields."""
    bazi_birth = {
        "gender": "male",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_timezone": "Asia/Shanghai",
        "birth_place": "北京",
    }

    # 1. Clean clock-free fields projection -> no run_metadata at all; explicit run_id -> exact leaf
    clean = fatebridge.run("ziwei_birth_chart", bazi_birth, fields=["ming_gong"])
    assert set(clean) == {"ming_gong"}
    clean_id = fatebridge.run(
        "ziwei_birth_chart", bazi_birth, fields=["run_metadata.run_id"]
    )
    assert set(clean_id) == {"run_metadata"}
    assert set(clean_id["run_metadata"]) == {"run_id"}

    # 2. Explicit receipt field projection preserves any active ephemeris degradation alert alongside run_id
    explicit_id = fatebridge.run(
        "bazi_birth_chart",
        {**bazi_birth, "analysis_year": 2025},
        fields=["run_metadata.run_id"],
    )
    assert set(explicit_id) == {"run_metadata"}
    expected_meta_keys = (
        {"run_id", "engine_is_approximate", "ephemeris_model", "warnings"}
        if explicit_id["run_metadata"].get("engine_is_approximate") is True
        else {"run_id"}
    )
    assert set(explicit_id["run_metadata"]) == expected_meta_keys
    assert isinstance(explicit_id["run_metadata"]["run_id"], str)
    assert explicit_id["run_metadata"]["run_id"]
    assert (RECEIPT_TELEMETRY_KEYS - {"run_id"}).isdisjoint(explicit_id["run_metadata"])
    if explicit_id["run_metadata"].get("engine_is_approximate"):
        assert "ephemeris_model" in explicit_id["run_metadata"]
        assert "warnings" in explicit_id["run_metadata"]

    # 3. Actionable alert preserved on fields projection without telemetry leakage
    clock_alert = fatebridge.run(
        "bazi_birth_chart",
        bazi_birth,
        as_of=PINNED_AS_OF,
        fields=["day_master"],
    )
    assert "day_master" in clock_alert
    meta = clock_alert["run_metadata"]
    assert "current_time_frozen" in meta["warnings"]
    assert meta["as_of"] == "2026-10-12T04:00:00Z"
    assert RECEIPT_TELEMETRY_KEYS.isdisjoint(meta)

    # 4. Typo on include=["audi"] returns unified error envelope suggesting "audit"
    typo_err = fatebridge.run("bazi_birth_chart", bazi_birth, include=["audi"])
    assert typo_err["error_code"] == "validation_error"
    assert typo_err["status_code"] == 422
    assert typo_err["retryable"] is False
    issue = typo_err["issues"][0]
    assert issue["code"] == "unknown_projection_path"
    assert AUDIT_VIEW_NAME in issue["constraints"]["available"]
    assert AUDIT_VIEW_NAME in issue["constraints"]["suggestions"]

    # 5. Composable include=["audit"] + fields=["day_master"] keeps full receipt and strict business slice
    audited_proj = fatebridge.run(
        "bazi_birth_chart",
        bazi_birth,
        include=[AUDIT_VIEW_NAME],
        fields=["day_master"],
    )
    assert set(audited_proj) == {"day_master", "run_metadata"}
    assert FULL_RECEIPT_KEYS <= set(audited_proj["run_metadata"])
    assert AUDIT_VIEW_NAME not in (
        audited_proj["run_metadata"].get("omitted_views") or []
    )

    # 6. fields=["four_pillars", "audit"] returns projected fields + domain audit fields + full receipt
    fields_with_audit = fatebridge.run(
        "bazi_birth_chart",
        bazi_birth,
        fields=["four_pillars", AUDIT_VIEW_NAME],
    )
    assert {"four_pillars", "analysis_type", "run_metadata"} <= set(fields_with_audit)
    assert "day_master" not in fields_with_audit
    assert FULL_RECEIPT_KEYS <= set(fields_with_audit["run_metadata"])

    # 6b. fields=["audit"] returns domain audit fields + full receipt, while fields=["run_metadata"] is receipt-only
    audit_only = fatebridge.run(
        "bazi_birth_chart", bazi_birth, fields=[AUDIT_VIEW_NAME]
    )
    assert {"analysis_type", "run_metadata"} <= set(audit_only)
    assert "four_pillars" not in audit_only
    assert "day_master" not in audit_only
    assert FULL_RECEIPT_KEYS <= set(audit_only["run_metadata"])
    receipt_only = fatebridge.run(
        "bazi_birth_chart", bazi_birth, fields=["run_metadata"]
    )
    assert set(receipt_only) == {"run_metadata"}
    assert FULL_RECEIPT_KEYS <= set(receipt_only["run_metadata"])

    # 7. View-name fields + composable include + fields on bazi_timing and ziwei_timing
    timing_view_proj = fatebridge.run(
        "bazi_timing",
        {**bazi_birth, "analysis_year": 2026, "analysis_month": 6, "analysis_day": 15},
        fields=["four_pillars", "interactions"],
    )
    assert {k for k in timing_view_proj if k != "run_metadata"} == {
        "four_pillars",
        "interaction_analysis",
    }

    composed_timing = fatebridge.run(
        "bazi_timing",
        {**bazi_birth, "analysis_year": 2026, "analysis_month": 6, "analysis_day": 15},
        include=["interactions"],
        fields=["dayun", "interaction_analysis.relations"],
    )
    assert {k for k in composed_timing if k != "run_metadata"} == {
        "dayun",
        "interaction_analysis",
    }
    assert set(composed_timing["interaction_analysis"]) == {"relations"}

    # 8. Wildcard fields and view-name fields on ziwei_timing
    ziwei_birth = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "gender": "male",
        "analysis_year": 2026,
        "analysis_month": 6,
        "analysis_day": 15,
    }
    ziwei_view = fatebridge.run("ziwei_timing", ziwei_birth, fields=["mutagen_links"])
    assert set(ziwei_view) == {"scopes"}
    assert ziwei_view["scopes"]
    assert all(
        set(scope_val) == {"mutagen_natal_links"}
        for scope_val in ziwei_view["scopes"].values()
    )

    # 9. Unknown field path reports root keys + view names in constraints.available
    bad_field_err = fatebridge.run("bazi_birth_chart", bazi_birth, fields=["patternz"])
    assert bad_field_err["error_code"] == "validation_error"
    assert bad_field_err["status_code"] == 422
    assert bad_field_err["retryable"] is False
    bad_issue = bad_field_err["issues"][0]
    assert bad_issue["code"] == "unknown_projection_path"
    assert "patterns" in bad_issue["constraints"]["available"]
    assert "calendar_basis" in bad_issue["constraints"]["available"]
    assert "patterns" in bad_issue["constraints"]["suggestions"]


def test_time_adjustment_resolution_advisory_stays_in_tier1() -> None:
    """Degradation advisory on time_adjustment is never stripped into Tier-2 audit."""
    from fatebridge.core.public_output import is_audit_entry

    assert not is_audit_entry(
        "time_adjustment",
        {"applied": False, "resolution_advisory": "未提供出生地"},
        depth=1,
    )
    assert is_audit_entry("time_adjustment", {"applied": False}, depth=1)

    res = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "gender": "male",
        },
    )
    adj = res["person_info"].get("time_adjustment")
    assert isinstance(adj, dict) and adj.get("applied") is False
    assert adj.get("resolution_advisory")


def test_hits_truncated_and_ephemeris_model_metadata_invariants() -> None:
    """Explicit hits_truncated warning and ephemeris_model appear on degraded/truncated runs and survive fields."""
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.tool_spec import ToolSpec
    from fatebridge.core.contracts.base import PartialOutput

    class _DummyReq(PartialOutput):
        limit: int = 2

    truncated_spec = ToolSpec(
        name="dummy_truncated",
        bind=lambda req: (
            lambda limit: {
                "chart_profile": {"ephemeris_model": "swieph"},
                "aspect_events": [{"id": 1}, {"id": 2}],
                "aspect_events_total_count": 5,
                "aspect_events_truncated": True,
            },
            (),
            {"limit": req.limit},
        ),
        summary="dummy",
        operation_label_zh="测试截断",
        family="western",
        request_model=_DummyReq,
    )
    req = _DummyReq(limit=2)
    raw_trunc = execute_with_receipt(truncated_spec, req)
    assert "hits_truncated" in raw_trunc["run_metadata"]["warnings"]
    assert raw_trunc["run_metadata"]["ephemeris_model"] == "swieph"

    # Non-approximate core delivery omits ephemeris_model while preserving hits_truncated warning
    default_trunc = deliver_response(raw_trunc, spec=truncated_spec, request=req)
    assert "ephemeris_model" not in default_trunc["run_metadata"]
    assert "hits_truncated" in default_trunc["run_metadata"]["warnings"]

    proj_trunc = deliver_response(
        raw_trunc, spec=truncated_spec, request=req, fields=["aspect_events"]
    )
    assert set(proj_trunc) == {"aspect_events", "run_metadata"}
    assert "hits_truncated" in proj_trunc["run_metadata"]["warnings"]
    assert "ephemeris_model" not in proj_trunc["run_metadata"]

    # Degraded Moshier run retains ephemeris_model in default and fields projection
    degraded_spec = ToolSpec(
        name="dummy_degraded",
        bind=lambda req: (
            lambda: {
                "chart_profile": {"ephemeris_model": "moshier"},
                "aspect_events": [{"id": 1}],
                "aspect_events_total_count": 1,
            },
            (),
            {},
        ),
        summary="dummy degraded",
        operation_label_zh="测试降级",
        family="western",
        request_model=_DummyReq,
    )
    raw_deg = execute_with_receipt(degraded_spec, req)
    assert raw_deg["run_metadata"]["engine_is_approximate"] is True
    assert raw_deg["run_metadata"]["ephemeris_model"] == "moshier"
    assert "approximate_engine" in raw_deg["run_metadata"]["warnings"]

    proj_deg = deliver_response(
        raw_deg, spec=degraded_spec, request=req, fields=["aspect_events"]
    )
    assert proj_deg["run_metadata"]["engine_is_approximate"] is True
    assert proj_deg["run_metadata"]["ephemeris_model"] == "moshier"
    assert "approximate_engine" in proj_deg["run_metadata"]["warnings"]


def test_epistemic_class_declared_for_all_tools_and_projected_cleanly() -> None:
    """All tools declare EpistemicClass, expose it across discovery tiers, and project cleanly."""
    allowed_classes = {
        "empirical_psychometrics",
        "reference_lookup",
        "symbolic_astronomical",
        "symbolic_calendrical",
        "symbolic_divination",
        "cross_tradition_composite",
    }
    specs = all_catalog()
    assert len(specs) == 62
    for spec in specs:
        assert spec.epistemic_class in allowed_classes, spec.name
        if spec.tradition == "psychometrics":
            assert spec.epistemic_class == "empirical_psychometrics", spec.name
        else:
            assert spec.epistemic_class != "empirical_psychometrics", spec.name

    summary = fatebridge.discover(family="bazi", detail="summary")
    assert all(
        row.get("epistemic_class") in allowed_classes for row in summary["tools"]
    )
    brief = fatebridge.discover(tool="bazi_birth_chart", detail="brief")
    assert brief["tools"][0]["epistemic_class"] == "symbolic_calendrical"
    full = fatebridge.discover(tool="ipip_big_five", detail="full")
    assert full["tools"][0]["epistemic_class"] == "empirical_psychometrics"

    bazi_birth = {
        "gender": "male",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_timezone": "Asia/Shanghai",
        "birth_place": "北京",
    }
    default_out = fatebridge.run("bazi_birth_chart", bazi_birth)
    assert default_out["run_metadata"]["epistemic_class"] == "symbolic_calendrical"

    audit_out = fatebridge.run("bazi_birth_chart", bazi_birth, include=["audit"])
    assert audit_out["run_metadata"]["epistemic_class"] == "symbolic_calendrical"

    full_out = fatebridge.run("bazi_birth_chart", bazi_birth, include=["*"])
    assert full_out["run_metadata"]["epistemic_class"] == "symbolic_calendrical"

    epistemic_proj = fatebridge.run(
        "ziwei_birth_chart", bazi_birth, fields=["run_metadata.epistemic_class"]
    )
    assert set(epistemic_proj) == {"run_metadata"}
    assert epistemic_proj["run_metadata"] == {"epistemic_class": "symbolic_calendrical"}

    run_id_only = fatebridge.run(
        "ziwei_birth_chart", bazi_birth, fields=["run_metadata.run_id"]
    )
    assert set(run_id_only["run_metadata"]) == {"run_id"}
