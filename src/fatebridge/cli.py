"""Run catalog tools, capability discovery and diagnostics through the installed CLI."""

from __future__ import annotations

import difflib
import json
import shlex
import sys
from collections.abc import Mapping
from contextlib import nullcontext
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, cast

from fatebridge.utils.runtime import load_runtime_env

# Load .env before importing modules whose import-time setup configures ephemeris paths.
load_runtime_env()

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
from fatebridge.core.ephemeris_download import auto_download_ephemeris  # noqa: E402
from fatebridge.core.ephemeris_runtime import configure_ephemeris_path  # noqa: E402
from fatebridge.fetch_data import run_fetch_data  # noqa: E402
from fatebridge.services.tool_catalog import (  # noqa: E402
    all_catalog,
    get_spec,
    known_tool_names,
    select_specs_for_batch,
    select_specs_for_discovery,
)
from fatebridge.utils.errors import (
    EPHEMERIS_DOWNLOAD_ERROR_CODE,
    ParameterError,
    usage_error_payload,
)
from fatebridge.utils.formatting import format_json_response
from fatebridge.utils.runtime import ensure_runtime_env_loaded

if TYPE_CHECKING:
    from pydantic import JsonValue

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
            parts.extend(str(item) for item in value)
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
            "  read <file> [call_id ...]      读取批量或工具 JSON，解析 $ref、按 --fields 投影并列式紧凑输出"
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
            spec = get_spec(meta_tool)
            if spec is not None:
                return spec
    analysis_type = payload.get("analysis_type")
    if isinstance(analysis_type, str) and analysis_type:
        return get_spec(analysis_type)
    return None


def _project_saved_payload(
    payload: dict[str, "JsonValue"],
    fields: list[str],
    *,
    spec: ToolSpec | None = None,
    batch_as_of: str | None = None,
) -> dict[str, "JsonValue"]:
    from fatebridge.application.examples import evidence_views
    from fatebridge.application.projection import project_fields
    from fatebridge.application.response_delivery import _build_slim_run_metadata
    from fatebridge.application.run_metadata import receipt_read_clock
    from fatebridge.core.public_output import AUDIT_VIEW_NAME

    views = evidence_views(spec) if spec is not None else None
    default_omit = spec.default_omit if spec is not None else ()
    output_model = spec.output_model if spec is not None else None
    include_audit = AUDIT_VIEW_NAME in fields and AUDIT_VIEW_NAME not in payload
    active_fields = (
        [f for f in fields if f != AUDIT_VIEW_NAME] if include_audit else fields
    )
    raw_meta = payload.get("run_metadata")
    if include_audit and not active_fields:
        return {"run_metadata": raw_meta} if isinstance(raw_meta, dict) else {}
    projected = project_fields(
        payload,
        active_fields,
        views=views,
        default_omit=default_omit,
        output_model=output_model,
    )
    if isinstance(raw_meta, dict):
        meta_for_slim = dict(raw_meta)
        if (
            batch_as_of is not None
            and "as_of" not in meta_for_slim
            and receipt_read_clock(meta_for_slim)
        ):
            meta_for_slim["as_of"] = batch_as_of
        extra_keys = tuple(
            f.removeprefix("run_metadata.")
            for f in active_fields
            if f.startswith("run_metadata.") and f != "run_metadata.*"
        )
        baseline_meta, _ = _build_slim_run_metadata(
            cast(Mapping[str, "JsonValue"], meta_for_slim),
            include_receipt=include_audit
            or any(f in {"run_metadata", "run_metadata.*"} for f in active_fields),
            extra_receipt_keys=extra_keys,
        )
        explicit_meta = projected.get("run_metadata")
        merged_meta: dict[str, JsonValue] = {
            **baseline_meta,
            **(explicit_meta if isinstance(explicit_meta, dict) else {}),
        }
        if merged_meta:
            projected = {**projected, "run_metadata": merged_meta}
        elif "run_metadata" in projected:
            projected = {k: v for k, v in projected.items() if k != "run_metadata"}
    return projected


def _preserve_read_actionable_metadata(
    projected: dict[str, object],
    raw_entry: dict[str, object],
    fields: list[str],
    *,
    batch_as_of: str | None = None,
) -> dict[str, object]:
    from fatebridge.application.response_delivery import _build_slim_run_metadata
    from fatebridge.application.run_metadata import receipt_read_clock

    raw_meta = raw_entry.get("run_metadata")
    if not isinstance(raw_meta, dict):
        return projected
    meta_for_slim = dict(raw_meta)
    if (
        batch_as_of is not None
        and "as_of" not in meta_for_slim
        and receipt_read_clock(meta_for_slim)
    ):
        meta_for_slim["as_of"] = batch_as_of
    requested_full_meta = any(f in {"run_metadata", "run_metadata.*"} for f in fields)
    extra_keys = tuple(
        f.removeprefix("run_metadata.")
        for f in fields
        if f.startswith("run_metadata.") and f != "run_metadata.*"
    )
    slim_meta, _ = _build_slim_run_metadata(
        cast(Mapping[str, "JsonValue"], meta_for_slim),
        include_receipt=requested_full_meta,
        extra_receipt_keys=extra_keys,
    )
    existing_proj_meta = projected.get("run_metadata")
    if isinstance(existing_proj_meta, dict):
        slim_meta = {**slim_meta, **existing_proj_meta}
    if slim_meta:
        return {**projected, "run_metadata": slim_meta}
    return {k: v for k, v in projected.items() if k != "run_metadata"}


def _project_multi_call_fields(
    target: dict[str, object],
    fields: list[str],
    *,
    specs_by_key: Mapping[str, ToolSpec | None] | None = None,
    failed_keys: set[str] | None = None,
    batch_as_of: str | None = None,
) -> dict[str, object]:
    from fatebridge.application.examples import evidence_views
    from fatebridge.application.projection import project_fields, projection_issues
    from fatebridge.core.public_output import AUDIT_VIEW_NAME
    from fatebridge.utils.errors import ParameterError

    if not fields:
        return target
    failed_set = failed_keys or set()
    if any((head := f.split(".", 1)[0]) == "*" or head in target for f in fields):
        ok_target = {cid: val for cid, val in target.items() if cid not in failed_set}
        projected_ok = (
            project_fields(cast(dict[str, "JsonValue"], ok_target), fields)
            if ok_target
            else {}
        )
        out: dict[str, object] = {}
        for cid, raw_entry in target.items():
            if cid in failed_set:
                out[cid] = raw_entry
            elif cid in projected_ok:
                proj_val = projected_ok[cid]
                if isinstance(proj_val, dict) and isinstance(raw_entry, dict):
                    sub_fields = [
                        f.removeprefix("*.").removeprefix(f"{cid}.")
                        for f in fields
                        if f.startswith("*.")
                        or f.startswith(f"{cid}.")
                        or f in {"*", cid}
                    ]
                    out[cid] = _preserve_read_actionable_metadata(
                        proj_val,
                        raw_entry,
                        sub_fields,
                        batch_as_of=batch_as_of,
                    )
                else:
                    out[cid] = proj_val
        return out

    dict_entries = {
        cid: val
        for cid, val in target.items()
        if isinstance(val, dict) and cid not in failed_set
    }
    if not dict_entries:
        if failed_set:
            return dict(target)
        raise ParameterError(
            "仅 JSON 对象支持 --fields 投影",
            [{"path": "fields", "code": "non_object_projection_path"}],
        )

    valid_by_call: dict[str, list[str]] = {cid: [] for cid in dict_entries}
    for path in dict.fromkeys(fields):
        matched_any = False
        unknown_available: list[str] = []
        for cid, entry in dict_entries.items():
            spec = specs_by_key.get(cid) if specs_by_key is not None else None
            if spec is None:
                spec = _spec_for_saved_payload(entry)
            if path == AUDIT_VIEW_NAME and AUDIT_VIEW_NAME not in entry:
                valid_by_call[cid].append(path)
                matched_any = True
                continue
            issues = projection_issues(
                cast(dict[str, "JsonValue"], entry),
                [path],
                views=evidence_views(spec) if spec is not None else None,
                default_omit=spec.default_omit if spec is not None else (),
                output_model=spec.output_model if spec is not None else None,
            )
            if not issues:
                valid_by_call[cid].append(path)
                matched_any = True
                continue
            issue = issues[0]
            if issue.get("code") != "unknown_projection_path":
                raise ParameterError("输出字段投影无效", issues)
            constraints = issue.get("constraints")
            if isinstance(constraints, dict):
                avail = constraints.get("available")
                if isinstance(avail, list):
                    unknown_available.extend(str(item) for item in avail)
        if not matched_any:
            candidates = sorted(set(unknown_available))[:60]
            suggestions = difflib.get_close_matches(path, candidates, n=5, cutoff=0.6)
            constraints_obj: dict[str, object] = {"available": candidates}
            if suggestions:
                constraints_obj["suggestions"] = suggestions
            raise ParameterError(
                "输出字段投影无效",
                [
                    {
                        "path": path,
                        "code": "unknown_projection_path",
                        "constraints": constraints_obj,
                    }
                ],
            )

    projected: dict[str, object] = {}
    for cid, raw_entry in target.items():
        if cid in failed_set:
            projected[cid] = raw_entry
        elif cid in valid_by_call:
            call_fields = valid_by_call[cid]
            assert isinstance(raw_entry, dict)
            spec = specs_by_key.get(cid) if specs_by_key is not None else None
            if spec is None:
                spec = _spec_for_saved_payload(raw_entry)
            projected[cid] = (
                _project_saved_payload(
                    cast(dict[str, "JsonValue"], raw_entry),
                    call_fields,
                    spec=spec,
                    batch_as_of=batch_as_of,
                )
                if call_fields
                else _preserve_read_actionable_metadata(
                    {},
                    raw_entry,
                    call_fields,
                    batch_as_of=batch_as_of,
                )
            )
        else:
            projected[cid] = raw_entry
    return projected


def _run_read_command(args: object) -> int:
    from fatebridge.application.columnar import decode_columnar, encode_columnar
    from fatebridge.utils.errors import ParameterError

    file_arg: str = getattr(args, "file")
    call_ids: list[str] = list(getattr(args, "call_ids", None) or [])
    fields: list[str] | None = getattr(args, "fields", None)
    pretty: bool = bool(getattr(args, "pretty", False))

    try:
        data = decode_columnar(load_json_input(file_arg))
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
    else:
        if call_ids:
            return emit_error(
                ParameterError(
                    "仅 batch 响应 JSON 支持按 call_id 筛选",
                    [{"path": "call_id", "code": "unsupported_call_id_filter"}],
                ).as_result(),
                1,
            )
        target = data

    if fields is not None:
        if not isinstance(target, dict):
            return emit_error(
                ParameterError(
                    "仅 JSON 对象支持 --fields 投影",
                    [{"path": "fields", "code": "non_object_projection_path"}],
                ).as_result(),
                1,
            )
        try:
            if is_batch and len(call_ids) != 1:
                target = _project_multi_call_fields(
                    target,
                    fields,
                    specs_by_key=specs_by_key,
                    failed_keys=failed_keys,
                    batch_as_of=batch_as_of,
                )
            elif is_batch and len(call_ids) == 1:
                single_cid = call_ids[0]
                if single_cid not in failed_keys:
                    target = _project_saved_payload(
                        cast(dict[str, "JsonValue"], target),
                        fields,
                        spec=specs_by_key.get(single_cid),
                        batch_as_of=batch_as_of,
                    )
            else:
                single_spec = _spec_for_saved_payload(target)
                target = _project_saved_payload(
                    cast(dict[str, "JsonValue"], target),
                    fields,
                    spec=single_spec,
                    batch_as_of=batch_as_of,
                )
        except ParameterError as exc:
            return emit_error(exc.as_result(), 1)

    _emit_json(encode_columnar(target), pretty=pretty)
    return 1 if all_selected_failed else 0


def _build_batch_out_receipt(
    payload: Mapping[str, object],
    *,
    output_file: str,
    output_bytes: int,
) -> dict[str, object]:
    from fatebridge.application.run_metadata import _inspect_runtime

    raw_results = payload.get("results")
    results = raw_results if isinstance(raw_results, list) else []
    calls: list[dict[str, object]] = []
    warnings_count = 0
    truncated_count = 0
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
            if isinstance(result_obj, dict):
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
    resolved_ok = (
        ok_count if isinstance(ok_count, int) else sum(1 for c in calls if c["ok"])
    )
    resolved_failed = (
        failed_count
        if isinstance(failed_count, int)
        else sum(1 for c in calls if not c["ok"])
    )
    receipt: dict[str, object] = {
        "status": payload.get("status"),
        "output_file": output_file,
        "output_bytes": output_bytes,
        "summary": {
            "total": len(calls),
            "ok": resolved_ok,
            "failed": resolved_failed,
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
    if command not in BUILTIN_CLI_COMMANDS:
        try:
            request_data = preload_request(argv)
        except ValueError as error:
            return emit_error(
                usage_error_payload(str(error), issues=getattr(error, "issues", None)),
                2,
            )
    relaxed = set(request_data) if request_data is not None else set()
    parser = build_parser(relaxed, command=command)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        # note (argparse): The parser has already emitted help or a JSON usage error.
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
            batch_specs = select_specs_for_batch(
                [call.tool for call in batch_request.calls]
            )
            return execute_batch(
                {spec.name: spec for spec in batch_specs},
                batch_request,
                hoist_shared=args.out is None,
            )

        auto_download_flag = getattr(args, "auto_download_ephemeris", None)
        with (
            auto_download_ephemeris(auto_download_flag)
            if auto_download_flag is not None
            else nullcontext()
        ):
            outcome = run_guarded_operation(
                "batch",
                _execute_cli_batch,
                allowed_fields=BatchRequest.model_fields.keys(),
                root_model=BatchRequest,
            )
        if outcome.failed:
            return emit_error(outcome.payload, 1)

        serialized = format_json_response(outcome.payload, compact=not args.pretty)
        if args.out is not None:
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
            _emit_json(receipt, pretty=args.pretty)
            return 0

        print(serialized)
        return 0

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
    with (
        auto_download_ephemeris(auto_download_flag)
        if auto_download_flag is not None
        else nullcontext()
    ):
        outcome = run_tool(
            spec,
            provided,
            include=args.include,
            fields=args.fields,
            as_of=getattr(args, "as_of", None),
        )
    if outcome.failed:
        return emit_error(outcome.payload, 1)
    print(format_json_response(outcome.payload, compact=not args.pretty))
    return 0


def main() -> None:
    raise SystemExit(run())


if __name__ == "__main__":
    main()
