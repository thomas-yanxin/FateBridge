#!/usr/bin/env python3
"""Print a fact-only digest of a FateBridge result before writing an interpretation.

Reads a JSON result from a file or stdin. Handles standalone results, batch
results with shared ``$ref`` objects, and MCP-style ``structuredContent`` or
text ``content`` wrappers. It never invents values: every printed field comes
from the supplied payload.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REF_MARKER = "$ref"


def load_payload(source: str | None) -> Any:
    """Load JSON text from a file path, '-' or stdin."""
    text = (
        Path(source).read_text(encoding="utf-8")
        if source and source != "-"
        else sys.stdin.read()
    )
    payload = json.loads(text)
    if not isinstance(payload, dict):
        return payload
    structured = payload.get("structuredContent")
    if isinstance(structured, dict):
        return structured
    content = payload.get("content")
    if isinstance(content, list):
        for item in content:
            if not isinstance(item, dict):
                continue
            candidate = item.get("text")
            if not isinstance(candidate, str):
                continue
            try:
                parsed = json.loads(candidate)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed
    return payload


def resolve_refs(value: Any, root: Any, seen: frozenset[str] = frozenset()) -> Any:
    """Resolve local ``#/...`` references, including hoisted batch shared objects."""
    if isinstance(value, dict):
        ref = value.get(REF_MARKER)
        if isinstance(ref, str) and ref.startswith("#/") and len(value) == 1:
            if ref in seen:
                return {"unresolved_reference_cycle": ref}
            current: Any = root
            for raw_segment in ref[2:].split("/"):
                segment = raw_segment.replace("~1", "/").replace("~0", "~")
                if not isinstance(current, dict) or segment not in current:
                    return {"unresolved_reference": ref}
                current = current[segment]
            return resolve_refs(current, root, seen | {ref})
        return {
            key: resolve_refs(item, root, seen)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [resolve_refs(item, root, seen) for item in value]
    return value


def as_list(value: Any) -> list[Any]:
    """Normalize absent, scalar and mapping values into a printable list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [f"{key}: {item}" for key, item in value.items()]
    return [value]


def compact(value: Any) -> str:
    """Render a value as a single deterministic JSON line."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest_result(result: Any, label: str) -> dict[str, Any]:
    """Extract fact-only consumption fields from one result object."""
    if not isinstance(result, dict):
        return {"label": label, "status": "unparseable", "facts": {}}

    metadata = result.get("run_metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    coverage = result.get("coverage")
    if not isinstance(coverage, dict):
        coverage = {}

    conflicts = result.get("conflicts")
    if conflicts is None:
        conflicts = metadata.get("conflicts")
    if conflicts is None and metadata.get("has_conflicts"):
        conflicts = True

    error_code = result.get("error_code")
    if error_code is None and result.get("isError"):
        error_code = "isError"

    facts: dict[str, Any] = {
        "status": result.get("status") or metadata.get("result_status") or "unknown",
        "epistemic_class": metadata.get("epistemic_class"),
        "coverage": coverage,
        "unavailable_fields": as_list(result.get("unavailable_fields")),
        "unavailable_traditions": as_list(result.get("unavailable_traditions")),
        "conflicts": conflicts,
        "omitted_views": as_list(metadata.get("omitted_views")),
        "next_tools": as_list(metadata.get("next_tools")),
        "warnings": as_list(metadata.get("warnings")),
    }
    if error_code is not None:
        facts["error_code"] = error_code
        facts["issues"] = as_list(result.get("issues"))
        facts["retryable"] = result.get("retryable")
    return {"label": label, "status": str(facts["status"]), "facts": facts}


def build_digest(payload: Any) -> dict[str, Any]:
    """Build a digest for a standalone result or a batch response."""
    if not isinstance(payload, dict):
        return {"kind": "unparseable", "status": "unknown", "results": []}
    resolved = resolve_refs(payload, payload)

    if isinstance(resolved.get("results"), list):
        results = [
            digest_result(item, str(item.get("id", f"call_{idx}")) if isinstance(item, dict) else f"call_{idx}")
            for idx, item in enumerate(resolved["results"])
        ]
        failed = resolved.get("failed")
        if failed is None:
            failed = sum(1 for item in results if item["status"] not in {"ok", "complete"})
        return {
            "kind": "batch",
            "status": str(resolved.get("status", "unknown")),
            "failed": failed,
            "results": results,
        }

    return {
        "kind": "single",
        "status": str(resolved.get("status", "unknown")),
        "results": [digest_result(resolved, "result")],
    }


def render_text(digest: dict[str, Any]) -> str:
    """Render a digest as readable Chinese fact lines."""
    lines = ["FateBridge 事实清单（仅供承接输出，不含解读）"]
    if digest["kind"] == "batch":
        lines.append(f"批次状态: {digest['status']}；失败数: {digest['failed']}")
    else:
        lines.append(f"顶层状态: {digest['status']}")

    for entry in digest["results"]:
        facts = entry["facts"]
        lines.append("")
        lines.append(f"[{entry['label']}] 状态: {facts.get('status', 'unknown')}")
        if "error_code" in facts:
            lines.append(f"[{entry['label']}] 错误码: {facts['error_code']}；可重试: {facts.get('retryable')}")
            lines.append(f"[{entry['label']}] 问题明细: {compact(facts.get('issues', []))}")
        lines.append(
            f"[{entry['label']}] 认识论类别: {facts.get('epistemic_class') or '未提供'}"
        )
        lines.append(f"[{entry['label']}] 计算范围: {compact(facts.get('coverage', {}))}")
        lines.append(f"[{entry['label']}] 不可用字段: {compact(facts.get('unavailable_fields', []))}")
        lines.append(f"[{entry['label']}] 不可用体系: {compact(facts.get('unavailable_traditions', []))}")
        lines.append(f"[{entry['label']}] 流派分歧: {compact(facts.get('conflicts'))}")
        lines.append(f"[{entry['label']}] 折叠视图: {compact(facts.get('omitted_views', []))}")
        lines.append(f"[{entry['label']}] 下一步工具: {compact(facts.get('next_tools', []))}")
        lines.append(f"[{entry['label']}] 运行警告: {compact(facts.get('warnings', []))}")

        status = str(facts.get("status", "unknown"))
        if status == "partial":
            lines.append(
                f"[{entry['label']}] 使用约束: 只引用已返回字段；禁止脑补不可用字段，并把留白写进回答。"
            )
        elif "error_code" in facts:
            lines.append(
                f"[{entry['label']}] 使用约束: 本次无可用事实；按 issues 修正入参，仅在可重试时重试。"
            )
        else:
            lines.append(f"[{entry['label']}] 使用约束: 只引用本次返回的字段，不追加未调用的体系结论。")

        if facts.get("epistemic_class") == "empirical_psychometrics":
            lines.append(
                f"[{entry['label']}] 分层约束: 心理测量结果与符号体系必须分开陈述。"
            )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", default="-", help="JSON file path, or '-' for stdin")
    parser.add_argument("--json", action="store_true", help="emit machine-readable digest JSON")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="exit 2 when any result is partial, failed or erroneous",
    )
    args = parser.parse_args(argv)

    try:
        payload = load_payload(args.source)
    except (OSError, json.JSONDecodeError) as error:
        print(f"无法读取 FateBridge 结果: {error}", file=sys.stderr)
        return 1

    digest = build_digest(payload)
    print(json.dumps(digest, ensure_ascii=False, indent=2) if args.json else render_text(digest))

    if args.strict:
        statuses = [entry["status"] for entry in digest["results"]]
        problematic = digest["status"] not in {"ok", "unknown"} or any(
            status not in {"ok", "complete"} for status in statuses
        )
        if problematic:
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
