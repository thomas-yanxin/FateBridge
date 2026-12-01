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
    RECEIPT_TELEMETRY_KEYS,
    is_audit_entry,
)
from fatebridge.core.receipt_models import RunMetadata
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


def test_default_delivery_determinism_and_clock_free_batch_across_all_82_tools() -> (
    None
):
    """Clock-free/seed-free tools are byte-identical without as_of; all seed-free tools are byte-identical with pinned as_of."""
    catalog = all_catalog()
    assert len(catalog) == 82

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
            {"id": "ov", "tool": "bazi_overview", "subject": "p1"},
            {"id": "mg", "tool": "fengshui_minggua", "subject": "p1"},
        ],
    }
    b1 = fatebridge.batch(**batch_kwargs)
    b2 = fatebridge.batch(**batch_kwargs)
    assert b1["failed"] == 0 and b2["failed"] == 0
    assert "as_of" not in b1
    assert _compact_json(b1) == _compact_json(b2)


def test_zero_telemetry_and_audit_leakage_and_lossless_roundtrip_across_all_82_tools() -> (
    None
):
    """All 82 tools stay telemetry/audit-free by default, round-trip losslessly via audit/*, and meet budgets."""
    catalog = all_catalog()
    assert len(catalog) == 82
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
        total_default_bytes <= 305_000
    ), f"Aggregate 82-tool default bytes exceeded 305 KB guardrail: {total_default_bytes}"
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

    # 1. Clean clock-free fields projection -> no run_metadata at all
    clean = fatebridge.run("bazi_overview", bazi_birth, fields=["day_master"])
    assert set(clean) == {"day_master"}

    # 2. Explicit receipt field projection -> returns exact requested run_metadata leaf
    explicit_id = fatebridge.run(
        "bazi_overview", bazi_birth, fields=["run_metadata.run_id"]
    )
    assert set(explicit_id) == {"run_metadata"}
    assert set(explicit_id["run_metadata"]) == {"run_id"}
    assert isinstance(explicit_id["run_metadata"]["run_id"], str)
    assert explicit_id["run_metadata"]["run_id"]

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

    # 4. Typo on include=["audi"] raises ParameterError suggesting "audit"
    with pytest.raises(ParameterError) as typo_exc:
        fatebridge.run("bazi_overview", bazi_birth, include=["audi"])
    issue = typo_exc.value.issues[0]
    assert issue["code"] == "unknown_projection_path"
    assert AUDIT_VIEW_NAME in issue["constraints"]["available"]
    assert AUDIT_VIEW_NAME in issue["constraints"]["suggestions"]

    # 5. Include + fields mutual exclusion still enforced with audit
    with pytest.raises(ParameterError) as conflict_exc:
        fatebridge.run(
            "bazi_overview",
            bazi_birth,
            include=[AUDIT_VIEW_NAME],
            fields=["day_master"],
        )
    assert conflict_exc.value.issues[0]["code"] == "conflicting_delivery_controls"
