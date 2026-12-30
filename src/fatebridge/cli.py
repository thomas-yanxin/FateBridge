"""Run catalog tools, capability discovery and diagnostics through the installed CLI."""

from __future__ import annotations

import difflib
import json
import shlex
import sys
from collections.abc import Mapping
from contextlib import AbstractContextManager, nullcontext
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, cast

from fatebridge.utils.runtime import load_runtime_env

load_runtime_env()

from fatebridge.application.execution import result_is_error  # noqa: E402
from fatebridge.application.tool_catalog import (  # noqa: E402
    all_catalog,
    get_spec,
    known_tool_names,
    select_specs_for_batch,
    select_specs_for_discovery,
)
from fatebridge.cli_arguments import (  # noqa: E402
    BUILTIN_CLI_COMMANDS,
    build_parser,
    emit_error,
)
from fatebridge.cli_inputs import (  # noqa: E402
    load_json_input,
    load_json_object,
    preload_request,
)
from fatebridge.core.ephemeris_runtime import configure_ephemeris_path  # noqa: E402
from fatebridge.utils.errors import (
    EPHEMERIS_DOWNLOAD_ERROR_CODE,
    ParameterError,
    usage_error_payload,
)
from fatebridge.utils.formatting import format_json_response

if TYPE_CHECKING:
    from pydantic import JsonValue

    from fatebridge.application.delivery_flags import OutputFormat
    from fatebridge.application.tool_spec import ServiceResult, ToolSpec

__all__ = ["build_parser", "main", "run"]


def _emit_json(payload: object, *, pretty: bool = False) -> None:
    """Serialize CLI JSON compactly by default, or indented with --pretty."""
    print(format_json_response(payload, compact=not pretty, default_str=True))


def _cli_command_token(argv: list[str] | None) -> str:
    tokens = sys.argv[1:] if argv is None else argv
    for token in tokens:
        if token in {"-h", "--help"}:
            return "__root__"
        if token in {"-V", "--version"}:
            return "__version__"
        if not token.startswith("-"):
            return token
    return "__root__"


def _cli_example(spec: ToolSpec, inputs: ServiceResult) -> str:
    parts = ["fatebridge", spec.name]
    for name, value in inputs.items():
        parts.append("--" + name.replace("_", "-"))
        if isinstance(value, bool):
            parts.append(str(value).lower())
        elif isinstance(value, (dict, list)) and (
            isinstance(value, dict) or any(isinstance(item, dict) for item in value)
        ):
            parts.append(json.dumps(value, ensure_ascii=False))
        elif isinstance(value, list):
            parts.extend("null" if item is None else str(item) for item in value)
        else:
            parts.append(str(value))
    return shlex.join(parts)


def _print_tools(
    specs: list[ToolSpec] | None = None, *, include_footer: bool = True
) -> None:
    selected = all_catalog() if specs is None else specs
    grouped: dict[str, list[ToolSpec]] = {}
    for spec in selected:
        grouped.setdefault(spec.family, []).append(spec)
    lines = ["可用工具命令："]
    for family, items in grouped.items():
        lines.append(f"\n[{family}] ({len(items)})")
        for spec in items:
            lines.append(f"  {spec.name:<30} {spec.operation_label_zh}")
    if include_footer:
        lines.append("\n[commands] 辅助与批量命令")
        lines.append(
            "  batch                          多对象多工具批量计算（--schema / --example / --request-file PATH|-）"
        )
        lines.append(
            "  read <file> [call_id ...]      读取批量或工具 JSON，解析 $ref、按 --fields 投影并以 Markdown 或 JSON 输出"
        )
        lines.append(
            "  discover [tool ...]            查看工具契约与示例（支持多工具、--detail brief 与 batch）"
        )
        lines.append("  doctor                         检查安装、依赖与 MCP 连通性")
        lines.append(
            "  fetch-data [dataset ...]       从 GitHub Releases 下载并校验高精度离线星历"
        )
    print("\n".join(lines))


def _attach_cli_examples(
    manifest: ServiceResult,
    *,
    specs_by_name: dict[str, ToolSpec] | None = None,
) -> ServiceResult:
    from fatebridge.application.examples import example_input

    def _annotate_entry(entry: dict[str, object], by_name: dict[str, ToolSpec]) -> None:
        tool_id = entry.get("tool")
        if not isinstance(tool_id, str) or tool_id == "batch":
            return
        spec = by_name.get(tool_id) or get_spec(tool_id)
        if spec is None:
            return
        example = entry.get("example_input") or example_input(spec)
        if isinstance(example, dict):
            entry["cli_example"] = _cli_example(spec, example)
            entry["example_note"] = "虚构演示资料；使用时替换为已确认的用户输入。"
        elif "input_schema" in entry:
            entry["cli_example"] = f"fatebridge {spec.name} --request-file request.json"

    by_name = specs_by_name if specs_by_name is not None else {}
    if "tools" in manifest:
        if not by_name:
            by_name = {spec.name: spec for spec in all_catalog()}
        for entry in manifest.get("tools", []):
            if isinstance(entry, dict):
                _annotate_entry(entry, by_name)
    elif isinstance(manifest.get("tool"), str):
        _annotate_entry(manifest, by_name)
    return manifest


def _is_batch_response(data: object) -> bool:
    if not isinstance(data, dict):
        return False
    results = data.get("results")
    if not isinstance(results, list):
        return False
    if not isinstance(data.get("succeeded"), int) or not isinstance(
        data.get("failed"), int
    ):
        return False
    if data.get("status") not in {"ok", "partial_error", "error"}:
        return False
    return all(
        isinstance(item, dict) and "tool" in item and isinstance(item.get("ok"), bool)
        for item in results
    )


def _resolve_shared_refs(node: object, shared: Mapping[str, object]) -> object:
    if isinstance(node, dict):
        if set(node.keys()) == {"$ref"} and isinstance(node["$ref"], str):
            ref = node["$ref"]
            if ref.startswith("#/shared/"):
                key = ref[len("#/shared/") :].replace("~1", "/").replace("~0", "~")
                if key in shared:
                    return _resolve_shared_refs(deepcopy(shared[key]), shared)
        return {k: _resolve_shared_refs(v, shared) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve_shared_refs(item, shared) for item in node]
    return node


def _index_batch_results(
    resolved_results: list[object],
) -> list[tuple[str, str | None, bool, object]]:
    """Assign one deterministic canonical key to every batch result entry."""
    indexed: list[tuple[str, str | None, bool, object]] = []
    used_keys: set[str] = set()
    for idx, entry in enumerate(resolved_results):
        if not isinstance(entry, dict):
            continue
        raw_id = entry.get("id")
        tool_val = entry.get("tool")
        tool_name = tool_val if isinstance(tool_val, str) and tool_val else None
        key = (
            raw_id
            if isinstance(raw_id, str) and raw_id and raw_id not in used_keys
            else f"{tool_name or 'call'}#{idx}"
        )
        while key in used_keys:
            key = f"{key}#{idx}"
        used_keys.add(key)
        is_ok = bool(entry.get("ok"))
        body = entry.get("result") if is_ok else entry.get("error")
        indexed.append((key, tool_name, is_ok, body))
    return indexed


def _spec_for_saved_payload(
    payload: Mapping[str, object],
    *,
    tool_name: str | None = None,
) -> ToolSpec | None:
    if tool_name:
        spec = get_spec(tool_name)
        if spec is not None:
            return spec
    raw_meta = payload.get("run_metadata")
    if isinstance(raw_meta, Mapping):
        meta_tool = raw_meta.get("tool_name")
        if isinstance(meta_tool, str) and meta_tool:
            return get_spec(meta_tool)
    return None


def _run_read_command(args: object) -> int:
    from fatebridge.utils.errors import ParameterError

    file_arg: str = getattr(args, "file")
    call_ids: list[str] = list(getattr(args, "call_ids", None) or [])
    explicit_tool: str | None = getattr(args, "tool", None)
    fields: list[str] | None = getattr(args, "fields", None)
    pretty: bool = bool(getattr(args, "pretty", False))
    output_format: str = str(getattr(args, "format", None) or "markdown")

    explicit_spec: ToolSpec | None = None
    if explicit_tool is not None:
        explicit_spec = get_spec(explicit_tool)
        if explicit_spec is None:
            from fatebridge.utils.errors import unknown_tool_error

            return emit_error(
                unknown_tool_error(
                    explicit_tool, known_tool_names(), path="tool"
                ).as_result(),
                2,
            )

    try:
        data = load_json_input(file_arg)
    except ValueError as error:
        err_issues = getattr(error, "issues", None)
        return emit_error(usage_error_payload(str(error), issues=err_issues), 2)

    target: object
    is_batch = _is_batch_response(data)
    specs_by_key: dict[str, ToolSpec | None] = {}
    failed_keys: set[str] = set()
    batch_as_of: str | None = None
    all_selected_failed = False

    if is_batch:
        assert isinstance(data, dict)
        raw_as_of = data.get("as_of")
        batch_as_of = raw_as_of if isinstance(raw_as_of, str) else None
        raw_shared = data.get("shared")
        shared_map = raw_shared if isinstance(raw_shared, dict) else {}
        raw_results = data.get("results")
        resolved_results = _resolve_shared_refs(
            raw_results if isinstance(raw_results, list) else [],
            shared_map,
        )
        assert isinstance(resolved_results, list)
        indexed_entries = _index_batch_results(resolved_results)
        by_key: dict[str, tuple[str | None, bool, object]] = {}
        all_map: dict[str, object] = {}
        available: list[str] = []
        for key, tool_name, is_ok, body in indexed_entries:
            by_key[key] = (tool_name, is_ok, body)
            all_map[key] = body
            available.append(key)
            if not is_ok:
                failed_keys.add(key)
            specs_by_key[key] = (
                _spec_for_saved_payload(body, tool_name=tool_name)
                if isinstance(body, Mapping)
                else (get_spec(tool_name) if tool_name else None)
            )

        if call_ids:
            issues: list[dict[str, object]] = []
            for cid in dict.fromkeys(call_ids):
                if cid not in all_map:
                    suggestions = difflib.get_close_matches(
                        cid, available, n=5, cutoff=0.5
                    )
                    constraints: dict[str, object] = {"available": available}
                    if suggestions:
                        constraints["suggestions"] = suggestions
                    issues.append(
                        {
                            "path": "call_id",
                            "code": "unknown_call_id",
                            "message": f"未知批量调用 ID: {cid}",
                            "constraints": constraints,
                        }
                    )
            if issues:
                return emit_error(
                    ParameterError("批量结果中存在未知的 call_id", issues).as_result(),
                    1,
                )
            unique_ids = list(dict.fromkeys(call_ids))
            all_selected_failed = all(cid in failed_keys for cid in unique_ids)
            if len(call_ids) == 1:
                target = all_map[call_ids[0]]
            else:
                target = {cid: all_map[cid] for cid in unique_ids}
        else:
            target = all_map
            all_selected_failed = bool(available) and all(
                cid in failed_keys for cid in available
            )

        if explicit_spec is not None:
            selected_keys = list(dict.fromkeys(call_ids)) if call_ids else available
            for cid in selected_keys:
                entry_tool, _, _ = by_key[cid]
                resolved_entry_spec = specs_by_key.get(cid)
                recorded_name = (
                    resolved_entry_spec.name
                    if resolved_entry_spec is not None
                    else entry_tool
                )
                if recorded_name and recorded_name != explicit_spec.name:
                    return emit_error(
                        ParameterError(
                            f"--tool {explicit_spec.name} 与批量条目 {cid} 的工具名 {recorded_name} 冲突",
                            [
                                {
                                    "path": "tool",
                                    "code": "conflicting_tool_name",
                                    "constraints": {
                                        "expected": recorded_name,
                                        "actual": explicit_spec.name,
                                        "call_id": cid,
                                    },
                                }
                            ],
                        ).as_result(),
                        1,
                    )
                if specs_by_key.get(cid) is None:
                    specs_by_key[cid] = explicit_spec
    else:
        if call_ids:
            return emit_error(
                ParameterError(
                    "仅 batch 响应 JSON 支持按 call_id 筛选",
                    [{"path": "call_id", "code": "unsupported_call_id_filter"}],
                ).as_result(),
                1,
            )
        if explicit_spec is not None and isinstance(data, Mapping):
            raw_meta = data.get("run_metadata")
            if isinstance(raw_meta, Mapping):
                meta_tool = raw_meta.get("tool_name")
                if (
                    isinstance(meta_tool, str)
                    and meta_tool
                    and meta_tool != explicit_spec.name
                ):
                    return emit_error(
                        ParameterError(
                            f"--tool {explicit_spec.name} 与保存结果中的工具名 {meta_tool} 冲突",
                            [
                                {
                                    "path": "tool",
                                    "code": "conflicting_tool_name",
                                    "constraints": {
                                        "expected": meta_tool,
                                        "actual": explicit_spec.name,
                                    },
                                }
                            ],
                        ).as_result(),
                        1,
                    )
        target = data
        if (
            isinstance(data, Mapping)
            and result_is_error(dict(data))
            and "error_code" in data
        ):
            all_selected_failed = True

    if fields is not None:
        if not isinstance(target, dict):
            return emit_error(
                ParameterError(
                    "仅 JSON 对象支持 --fields 投影",
                    [{"path": "fields", "code": "non_object_projection_path"}],
                ).as_result(),
                1,
            )
        from fatebridge.application.response_delivery import (
            deliver_saved_multi_call,
            deliver_saved_payload,
        )

        try:
            if is_batch and len(call_ids) != 1:
                target = deliver_saved_multi_call(
                    target,
                    fields,
                    specs_by_key=specs_by_key,
                    failed_keys=failed_keys,
                    batch_as_of=batch_as_of,
                    spec_resolver=_spec_for_saved_payload,
                )
                if isinstance(target, dict):
                    all_selected_failed = bool(target) and all(
                        cid in failed_keys for cid in target
                    )
            elif is_batch and len(call_ids) == 1:
                single_cid = call_ids[0]
                if single_cid not in failed_keys:
                    target = deliver_saved_payload(
                        target,
                        fields,
                        spec=specs_by_key.get(single_cid),
                        batch_as_of=batch_as_of,
                    )
                else:
                    target = deliver_saved_payload(
                        target,
                        fields,
                        spec=None,
                        batch_as_of=None,
                    )
            else:
                single_spec = _spec_for_saved_payload(
                    target, tool_name=explicit_spec.name if explicit_spec else None
                )
                target = deliver_saved_payload(
                    target,
                    fields,
                    spec=single_spec,
                    batch_as_of=batch_as_of,
                )
        except ParameterError as exc:
            return emit_error(exc.as_result(), 1)

    if output_format == "markdown":
        from fatebridge.application.rendering import (
            render_error_output,
            render_tool_output,
        )

        if (
            all_selected_failed
            and isinstance(target, Mapping)
            and "error_code" in target
        ):
            print(render_error_output(target))
        elif is_batch and len(call_ids) != 1 and isinstance(target, Mapping):
            sections: list[str] = []
            for cid, entry in target.items():
                if not isinstance(entry, Mapping):
                    sections.append(f"## {cid}\n- {entry}")
                    continue
                if cid in failed_keys:
                    sections.append(f"## {cid} 调用失败\n" + render_error_output(entry))
                else:
                    entry_spec = specs_by_key.get(cid)
                    tname = entry_spec.name if entry_spec is not None else cid
                    sections.append(
                        render_tool_output(
                            tname, entry, title=f"{tname} [{cid}]", fields=fields
                        )
                    )
            print("\n\n".join(sections))
        elif isinstance(target, Mapping):
            single_spec_for_title: ToolSpec | None = (
                explicit_spec
                if explicit_spec is not None
                else (
                    specs_by_key.get(call_ids[0])
                    if is_batch and len(call_ids) == 1
                    else None
                )
            )
            single_name = (
                single_spec_for_title.name if single_spec_for_title is not None else ""
            )
            if not single_name:
                rm = target.get("run_metadata")
                if isinstance(rm, Mapping) and isinstance(rm.get("tool_name"), str):
                    single_name = str(rm["tool_name"])
            print(render_tool_output(single_name or "result", target, fields=fields))
        else:
            print(format_json_response(target, compact=not pretty, default_str=True))
    else:
        _emit_json(target, pretty=pretty)
    return 1 if all_selected_failed else 0


def _build_batch_out_receipt(
    payload: Mapping[str, object],
    *,
    output_file: str,
    output_bytes: int,
) -> dict[str, object]:
    from fatebridge.application.response_delivery import NON_COMPLETE_RESULT_STATUSES
    from fatebridge.application.run_metadata import _inspect_runtime

    raw_results = payload.get("results")
    results = raw_results if isinstance(raw_results, list) else []
    calls: list[dict[str, object]] = []
    warnings_count = 0
    truncated_count = 0
    degraded_count = 0
    for entry in results:
        if not isinstance(entry, dict):
            continue
        ok = bool(entry.get("ok"))
        size_target = entry.get("result") if ok else entry.get("error")
        entry_bytes = (
            len(
                json.dumps(
                    size_target,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    default=str,
                ).encode("utf-8")
            )
            if size_target is not None
            else 0
        )
        call_entry: dict[str, object] = {
            "id": entry.get("id"),
            "tool": entry.get("tool"),
            "ok": ok,
            "bytes": entry_bytes,
        }
        if ok:
            result_obj = entry.get("result")
            warnings: list[object] = []
            result_status: str | None = None
            has_conflicts = False
            if isinstance(result_obj, dict):
                raw_st = result_obj.get("status")
                if isinstance(raw_st, str):
                    result_status = raw_st
                has_conflicts = bool(result_obj.get("conflicts"))
                metadata = result_obj.get("run_metadata")
                if isinstance(metadata, dict):
                    if isinstance(metadata.get("warnings"), list):
                        warnings = [w for w in metadata["warnings"] if w is not None]
                    if (
                        isinstance(metadata.get("replay_overrides"), dict)
                        and metadata["replay_overrides"]
                    ):
                        call_entry["replay_overrides"] = metadata["replay_overrides"]
                    if metadata.get("engine_is_approximate") is True:
                        call_entry["engine_is_approximate"] = True
                    if isinstance(metadata.get("ephemeris_model"), str):
                        call_entry["ephemeris_model"] = metadata["ephemeris_model"]
                    if result_status is None and isinstance(
                        metadata.get("result_status"), str
                    ):
                        result_status = metadata["result_status"]
                    if metadata.get("has_conflicts") is True:
                        has_conflicts = True
            if result_status in NON_COMPLETE_RESULT_STATUSES:
                call_entry["result_status"] = result_status
                degraded_count += 1
            if has_conflicts:
                call_entry["has_conflicts"] = True
            if warnings:
                call_entry["warnings"] = warnings
                warnings_count += len(warnings)
            is_truncated = ("hits_truncated" in warnings) or (
                isinstance(result_obj, dict)
                and _inspect_runtime(
                    cast(dict[str, "JsonValue"], result_obj)
                ).has_truncated_hits
            )
            if is_truncated:
                call_entry["truncated"] = True
                truncated_count += 1
        else:
            error_obj = entry.get("error")
            error_code = (
                error_obj.get("error_code") if isinstance(error_obj, dict) else None
            )
            if error_code is not None:
                call_entry["error_code"] = error_code
        calls.append(call_entry)

    ok_count = payload.get("succeeded")
    failed_count = payload.get("failed")
    skipped_count = payload.get("skipped")
    resolved_ok = (
        ok_count
        if isinstance(ok_count, int) and not isinstance(ok_count, bool)
        else sum(1 for c in calls if c["ok"])
    )
    resolved_failed = (
        failed_count
        if isinstance(failed_count, int) and not isinstance(failed_count, bool)
        else sum(1 for c in calls if not c["ok"])
    )
    resolved_skipped = (
        skipped_count
        if isinstance(skipped_count, int) and not isinstance(skipped_count, bool)
        else 0
    )
    receipt: dict[str, object] = {
        "status": payload.get("status"),
        "output_file": output_file,
        "output_bytes": output_bytes,
        "summary": {
            "total": resolved_ok + resolved_failed + resolved_skipped,
            "ok": resolved_ok,
            "failed": resolved_failed,
            "skipped": resolved_skipped,
            "degraded_count": degraded_count,
            "warnings_count": warnings_count,
            "truncated_count": truncated_count,
        },
        "calls": calls,
    }
    if "as_of" in payload and payload["as_of"] is not None:
        receipt["as_of"] = payload["as_of"]
    return receipt


def run(argv: list[str] | None = None) -> int:
    """Load runtime configuration and dispatch the requested CLI command."""
    if load_runtime_env():
        configure_ephemeris_path()
    command = _cli_command_token(argv)
    if command not in BUILTIN_CLI_COMMANDS and get_spec(command) is None:
        from fatebridge.utils.errors import unknown_tool_error

        return emit_error(
            unknown_tool_error(command, known_tool_names()).as_result(), 2
        )
    request_data: dict[str, object] | None = None
    tokens = sys.argv[1:] if argv is None else argv
    wants_help = any(token in {"-h", "--help"} for token in tokens)
    if command not in BUILTIN_CLI_COMMANDS and not wants_help:
        try:
            request_data = preload_request(argv)
        except ValueError as error:
            return emit_error(
                usage_error_payload(str(error), issues=getattr(error, "issues", None)),
                2,
            )
    relaxed = set(request_data) if request_data is not None else set()
    if command not in BUILTIN_CLI_COMMANDS:
        if wants_help:
            matched_spec = get_spec(command)
            active_names: set[str] = (
                set(matched_spec.request_model.model_fields)
                if matched_spec is not None
                else set()
            )
        else:
            active_names = {
                t.split("=", 1)[0].lstrip("-").replace("-", "_")
                for t in tokens
                if t.startswith("--") and t != "--"
            }
        for prefix in ("", "person1_", "person2_", "inner_", "outer_"):
            if f"{prefix}birth_date" in active_names:
                relaxed.update(
                    {
                        f"{prefix}birth_year",
                        f"{prefix}birth_month",
                        f"{prefix}birth_day",
                    }
                )
            if any(
                f"{prefix}{k}" in active_names
                for k in ("birth_time", "birth_time_unknown", "birth_time_window")
            ):
                relaxed.update(
                    {
                        f"{prefix}birth_hour",
                        f"{prefix}birth_minute",
                        f"{prefix}birth_second",
                    }
                )
        if "analysis_datetime" in active_names:
            relaxed.update(
                {
                    "analysis_year",
                    "analysis_month",
                    "analysis_day",
                    "analysis_hour",
                    "analysis_minute",
                    "analysis_second",
                }
            )
        if "analysis_date" in active_names:
            relaxed.update({"analysis_year", "analysis_month", "analysis_day"})
        if "analysis_time" in active_names:
            relaxed.update({"analysis_hour", "analysis_minute", "analysis_second"})
        if "lunar_date" in active_names:
            relaxed.update({"lunar_year", "lunar_month", "lunar_day"})
        if "target_date" in active_names:
            relaxed.update({"target_year", "target_month", "target_day"})
        if not wants_help and "action" in active_names:
            relaxed.update({"ratings", "responses"})
    parser = build_parser(
        relaxed,
        command=command,
        relax_all_required=(request_data is not None),
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if exc.code is not None else 0

    if not args.command:
        _print_tools()
        return 0

    if args.command == "read":
        return _run_read_command(args)

    if args.command == "fetch-data":
        from fatebridge.fetch_data import run_fetch_data

        try:
            report = run_fetch_data(args)
        except ParameterError as error:
            return emit_error(error.as_result(), 2)
        except ValueError as error:
            return emit_error(
                {
                    "error": str(error),
                    "error_code": EPHEMERIS_DOWNLOAD_ERROR_CODE,
                    "status_code": 503,
                    "retryable": False,
                },
                1,
            )
        except OSError as error:
            return emit_error(
                {
                    "error": str(error),
                    "error_code": EPHEMERIS_DOWNLOAD_ERROR_CODE,
                    "status_code": 503,
                    "retryable": True,
                },
                1,
            )
        _emit_json(report, pretty=args.pretty)
        return 0

    if args.command == "batch":
        from fatebridge.application.batch import BatchRequest, execute_batch
        from fatebridge.application.discovery import describe_batch_interface
        from fatebridge.application.execution import run_guarded_operation

        if args.schema:
            _emit_json(describe_batch_interface(), pretty=args.pretty)
            return 0
        if args.example:
            _emit_json(describe_batch_interface()["example_input"], pretty=args.pretty)
            return 0
        if not args.request_file:
            return emit_error(
                usage_error_payload(
                    "batch 需要提供 --request-file PATH|-、--schema 或 --example"
                ),
                2,
            )

        try:
            batch_data = load_json_object(args.request_file, label="request-file")
        except ValueError as error:
            return emit_error(
                usage_error_payload(str(error), issues=getattr(error, "issues", None)),
                2,
            )

        def _execute_cli_batch() -> ServiceResult:
            batch_request = BatchRequest.model_validate(batch_data)
            tool_names = [call.tool for call in batch_request.calls]
            if any(
                p.birth_calendar == "lunar" for p in batch_request.subjects.values()
            ):
                tool_names = [*tool_names, "lunar_to_solar"]
            batch_specs = select_specs_for_batch(tool_names)
            return execute_batch(
                {spec.name: spec for spec in batch_specs},
                batch_request,
                hoist_shared=args.out is None,
            )

        auto_download_flag = getattr(args, "auto_download_ephemeris", None)
        dl_ctx: AbstractContextManager[None]
        if auto_download_flag is not None:
            from fatebridge.core.ephemeris_download import auto_download_ephemeris

            dl_ctx = auto_download_ephemeris(auto_download_flag)
        else:
            dl_ctx = nullcontext()
        with dl_ctx:
            outcome = run_guarded_operation(
                "batch",
                _execute_cli_batch,
                allowed_fields=BatchRequest.model_fields.keys(),
                root_model=BatchRequest,
            )
        if outcome.failed:
            return emit_error(outcome.payload, 1)

        cli_format: str | None = getattr(args, "format", None)
        body_format = batch_data.get("format")
        effective_format = (
            cli_format
            if cli_format in ("markdown", "json")
            else (
                str(body_format) if body_format in ("markdown", "json") else "markdown"
            )
        )
        if args.out is not None:
            serialized = format_json_response(outcome.payload, compact=not args.pretty)
            serialized_bytes = (serialized + "\n").encode("utf-8")
            try:
                out_path = Path(args.out).expanduser()
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(serialized_bytes)
            except (OSError, RuntimeError) as exc:
                return emit_error(
                    usage_error_payload(
                        f"无法写入批量输出文件 {args.out}: {exc}",
                        issues=[
                            {
                                "path": "out",
                                "code": "output_file_unwritable",
                                "message": str(exc),
                            }
                        ],
                    ),
                    2,
                )
            receipt = _build_batch_out_receipt(
                outcome.payload,
                output_file=str(out_path.resolve()),
                output_bytes=len(serialized_bytes),
            )
            if effective_format == "markdown":
                from fatebridge.application.rendering import render_tool_output

                print(
                    render_tool_output("batch_receipt", receipt, title="批量计算回执")
                )
            else:
                _emit_json(receipt, pretty=args.pretty)
            return 1 if outcome.payload.get("status") == "error" else 0

        if effective_format == "markdown":
            from fatebridge.application.rendering import render_batch_output

            raw_subjects = batch_data.get("subjects")
            raw_context = batch_data.get("context")
            print(
                render_batch_output(
                    outcome.payload,
                    subjects=(
                        raw_subjects if isinstance(raw_subjects, Mapping) else None
                    ),
                    context=raw_context if isinstance(raw_context, Mapping) else None,
                )
            )
        else:
            print(format_json_response(outcome.payload, compact=not args.pretty))
        return 1 if outcome.payload.get("status") == "error" else 0

    if args.command in {"list", "discover"}:
        from fatebridge.application.discovery import (
            discover_specs,
            select_specs,
        )

        pos_tools: list[str] = (
            list(getattr(args, "tool_pos", None) or [])
            if args.command == "discover"
            else []
        )
        flag_tool: str | None = args.tool
        flag_tools: str | None = (
            getattr(args, "tools", None) if args.command == "discover" else None
        )
        if pos_tools and (flag_tool is not None or flag_tools is not None):
            return emit_error(
                ParameterError(
                    "位置工具参数不能与 --tool / --tools 同时指定",
                    [{"path": "tools", "code": "conflicting_tool_filters"}],
                ).as_result(),
                1,
            )
        tool_name = pos_tools[0] if len(pos_tools) == 1 else flag_tool
        tools_csv = ",".join(pos_tools) if len(pos_tools) > 1 else flag_tools
        filters = {
            "family": args.family,
            "intent": args.intent,
            "tradition": args.tradition,
            "input_mode": args.input_mode,
            "q": args.q,
            "tool": tool_name,
        }
        try:
            if args.command == "discover":
                requested_exact: list[str] = []
                if tool_name is not None:
                    requested_exact = [tool_name]
                elif tools_csv is not None:
                    requested_exact = [
                        part.strip() for part in tools_csv.split(",") if part.strip()
                    ]
                has_filters = any(
                    value is not None
                    for value in (
                        args.family,
                        args.intent,
                        args.tradition,
                        args.input_mode,
                        args.q,
                    )
                )
                source_specs = select_specs_for_discovery(
                    requested_exact, has_filters=has_filters
                )
                catalog = discover_specs(
                    source_specs,
                    tools=tools_csv,
                    detail=args.detail,
                    include_output_schema=bool(
                        getattr(args, "include_output_schema", False)
                    ),
                    **filters,
                )
                if catalog.get("detail") == "full" or (
                    catalog.get("detail") == "summary"
                    and (tool_name is not None or tools_csv is not None)
                ):
                    _attach_cli_examples(
                        catalog,
                        specs_by_name={spec.name: spec for spec in source_specs},
                    )
                disc_format: str = str(getattr(args, "format", None) or "markdown")
                if disc_format == "markdown":
                    from fatebridge.application.rendering import render_discovery_output

                    print(render_discovery_output(catalog))
                else:
                    _emit_json(catalog, pretty=args.pretty)
            else:
                selected = select_specs(all_catalog(), **filters)
                _print_tools(selected, include_footer=not any(filters.values()))
        except ParameterError as exc:
            return emit_error(exc.as_result(), 2 if exc.status_code == 404 else 1)
        return 0

    if args.command == "doctor":
        from fatebridge.diagnostics import diagnose

        result = diagnose(
            mcp=args.mcp,
            family=args.family,
        )
        _emit_json(result, pretty=args.pretty)
        return 0 if result["ok"] else 1

    spec: ToolSpec | None = getattr(args, "_spec", None)
    if spec is None:
        from fatebridge.utils.errors import unknown_tool_error

        return emit_error(
            unknown_tool_error(args.command, known_tool_names()).as_result(), 2
        )

    from fatebridge.application.execution import run_tool

    field_names = set(spec.request_model.model_fields)
    explicit_fields = {k: v for k, v in vars(args).items() if k in field_names}
    provided = (
        {**request_data, **explicit_fields}
        if request_data is not None
        else explicit_fields
    )

    auto_download_flag = getattr(args, "auto_download_ephemeris", None)
    if auto_download_flag is not None:
        from fatebridge.core.ephemeris_download import auto_download_ephemeris

        dl_ctx = auto_download_ephemeris(auto_download_flag)
    else:
        dl_ctx = nullcontext()
    tool_format: OutputFormat = (
        "json" if getattr(args, "format", None) == "json" else "markdown"
    )
    with dl_ctx:
        outcome = run_tool(
            spec,
            provided,
            include=args.include,
            fields=args.fields,
            as_of=getattr(args, "as_of", None),
            output_format=tool_format,
        )
    if outcome.failed:
        return emit_error(outcome.payload, 1)
    if tool_format == "markdown":
        from fatebridge.application.rendering import render_tool_output

        print(
            render_tool_output(
                spec.name,
                outcome.payload,
                include=args.include,
                fields=args.fields,
            )
        )
    else:
        print(format_json_response(outcome.payload, compact=not args.pretty))
    return 0


def main() -> None:
    raise SystemExit(run())


if __name__ == "__main__":
    main()
