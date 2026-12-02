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

from fatebridge.cli_arguments import build_parser, emit_error
from fatebridge.cli_inputs import preload_request
from fatebridge.core.ephemeris_download import auto_download_ephemeris
from fatebridge.fetch_data import run_fetch_data
from fatebridge.services.tool_catalog import (
    all_catalog,
    get_spec,
    get_specs,
    known_tool_names,
)
from fatebridge.utils.runtime import load_runtime_env

if TYPE_CHECKING:
    from pydantic import JsonValue

    from fatebridge.application.tool_spec import ServiceResult, ToolSpec

__all__ = ["build_parser", "main", "run"]


def _emit_json(payload: object, *, pretty: bool = False) -> None:
    """Serialize CLI JSON compactly by default, or indented with --pretty."""
    if pretty:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        print(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)
        )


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
            spec.cli_request_file
            or isinstance(value, dict)
            or any(isinstance(item, dict) for item in value)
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


def _load_json_input(path_arg: str, *, label: str = "输入文件") -> object:
    try:
        raw_text = (
            sys.stdin.read()
            if path_arg == "-"
            else Path(path_arg).expanduser().read_text(encoding="utf-8")
        )
        return json.loads(raw_text)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} 必须为可读的合法 JSON 文件或标准输入") from exc


def _load_batch_payload(request_file: str) -> dict[str, object]:
    data = _load_json_input(request_file, label="request-file")
    if not isinstance(data, dict):
        raise ValueError("request-file 顶层必须是 JSON 对象")
    return data


def _has_truncated_flag(node: object) -> bool:
    if isinstance(node, dict):
        events = node.get("aspect_events")
        total_count = node.get("aspect_events_total_count")
        if (
            isinstance(events, list)
            and isinstance(total_count, int)
            and len(events) < total_count
        ):
            return True
        for key, value in node.items():
            if (
                key in {"aspect_events_truncated", "aspects_truncated", "truncated"}
                and value is True
            ):
                return True
            if _has_truncated_flag(value):
                return True
    elif isinstance(node, list):
        return any(_has_truncated_flag(item) for item in node)
    return False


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


def _project_multi_call_fields(
    target: dict[str, object],
    fields: list[str],
) -> dict[str, object]:
    from fatebridge.application.projection import project_fields, projection_issues
    from fatebridge.utils.errors import ParameterError

    if not fields:
        return target
    if any((head := f.split(".", 1)[0]) == "*" or head in target for f in fields):
        return project_fields(cast(dict[str, "JsonValue"], target), fields)

    dict_entries = {cid: val for cid, val in target.items() if isinstance(val, dict)}
    if not dict_entries:
        raise ParameterError(
            "仅 JSON 对象支持 --fields 投影",
            [{"path": "fields", "code": "non_object_projection_path"}],
        )

    valid_by_call: dict[str, list[str]] = {cid: [] for cid in dict_entries}
    for path in dict.fromkeys(fields):
        matched_any = False
        unknown_available: list[str] = []
        for cid, entry in dict_entries.items():
            issues = projection_issues(cast(dict[str, "JsonValue"], entry), [path])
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
        if cid in valid_by_call:
            call_fields = valid_by_call[cid]
            projected[cid] = (
                project_fields(cast(dict[str, "JsonValue"], raw_entry), call_fields)
                if call_fields
                else {}
            )
        else:
            projected[cid] = raw_entry
    return projected


def _run_read_command(args: object) -> int:
    from fatebridge.application.columnar import encode_columnar
    from fatebridge.application.projection import project_fields
    from fatebridge.utils.errors import ParameterError

    file_arg: str = getattr(args, "file")
    call_ids: list[str] = list(getattr(args, "call_ids", None) or [])
    fields: list[str] | None = getattr(args, "fields", None)
    pretty: bool = bool(getattr(args, "pretty", False))

    try:
        data = _load_json_input(file_arg)
    except ValueError as error:
        return emit_error(
            {
                "error": str(error),
                "error_code": "usage_error",
                "status_code": 400,
                "retryable": False,
            },
            2,
        )

    target: object
    if _is_batch_response(data):
        assert isinstance(data, dict)
        raw_shared = data.get("shared")
        shared_map = raw_shared if isinstance(raw_shared, dict) else {}
        raw_results = data.get("results")
        resolved_results = _resolve_shared_refs(
            raw_results if isinstance(raw_results, list) else [],
            shared_map,
        )
        assert isinstance(resolved_results, list)

        if call_ids:
            by_id: dict[str, object] = {}
            available: list[str] = []
            for entry in resolved_results:
                if not isinstance(entry, dict):
                    continue
                entry_id = entry.get("id")
                if isinstance(entry_id, str):
                    if entry_id not in by_id:
                        available.append(entry_id)
                    by_id[entry_id] = (
                        entry.get("result") if entry.get("ok") else entry.get("error")
                    )
            issues: list[dict[str, object]] = []
            for cid in dict.fromkeys(call_ids):
                if cid not in by_id:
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
            if len(call_ids) == 1:
                target = by_id[call_ids[0]]
            else:
                target = {cid: by_id[cid] for cid in dict.fromkeys(call_ids)}
        else:
            all_map: dict[str, object] = {}
            for idx, entry in enumerate(resolved_results):
                if not isinstance(entry, dict):
                    continue
                raw_id = entry.get("id")
                key = (
                    raw_id
                    if isinstance(raw_id, str) and raw_id and raw_id not in all_map
                    else f"{entry.get('tool', 'call')}#{idx}"
                )
                while key in all_map:
                    key = f"{key}#{idx}"
                all_map[key] = (
                    entry.get("result") if entry.get("ok") else entry.get("error")
                )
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
            if _is_batch_response(data) and len(call_ids) != 1:
                target = _project_multi_call_fields(target, fields)
            else:
                target = project_fields(cast(dict[str, "JsonValue"], target), fields)
        except ParameterError as exc:
            return emit_error(exc.as_result(), 1)

    _emit_json(encode_columnar(target), pretty=pretty)
    return 0


def _build_batch_out_receipt(
    payload: Mapping[str, object],
    *,
    output_file: str,
    output_bytes: int,
) -> dict[str, object]:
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
                if isinstance(metadata, dict) and isinstance(
                    metadata.get("warnings"), list
                ):
                    warnings = [w for w in metadata["warnings"] if w is not None]
            if warnings:
                call_entry["warnings"] = warnings
                warnings_count += len(warnings)
            if _has_truncated_flag(result_obj) or ("hits_truncated" in warnings):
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
    return {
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


_BUILTIN_CLI_COMMANDS = frozenset(
    {
        "__root__",
        "__version__",
        "list",
        "discover",
        "doctor",
        "batch",
        "read",
        "fetch-data",
    }
)


def run(argv: list[str] | None = None) -> int:
    """Load runtime configuration and dispatch the requested CLI command."""
    load_runtime_env()
    command = _cli_command_token(argv)
    if command not in _BUILTIN_CLI_COMMANDS and get_spec(command) is None:
        from fatebridge.utils.errors import unknown_tool_error

        return emit_error(
            unknown_tool_error(command, known_tool_names()).as_result(), 2
        )
    request_data: dict[str, object] | None = None
    if command not in {"__version__", "batch", "read", "fetch-data"}:
        try:
            request_data = preload_request(argv)
        except ValueError as error:
            return emit_error(
                {
                    "error": str(error),
                    "error_code": "usage_error",
                    "status_code": 400,
                    "retryable": False,
                },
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
        try:
            report = run_fetch_data(args)
        except (OSError, ValueError) as error:
            return emit_error(
                {
                    "error": str(error),
                    "error_code": "ephemeris_download_failed",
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
        from fatebridge.utils.formatting import format_json_response

        if args.schema:
            _emit_json(describe_batch_interface(), pretty=args.pretty)
            return 0
        if args.example:
            _emit_json(describe_batch_interface()["example_input"], pretty=args.pretty)
            return 0
        if not args.request_file:
            return emit_error(
                {
                    "error": "batch 需要提供 --request-file PATH|-、--schema 或 --example",
                    "error_code": "usage_error",
                    "status_code": 400,
                    "retryable": False,
                },
                2,
            )

        try:
            batch_data = _load_batch_payload(args.request_file)
        except ValueError as error:
            return emit_error(
                {
                    "error": str(error),
                    "error_code": "usage_error",
                    "status_code": 400,
                    "retryable": False,
                },
                2,
            )

        def _execute_cli_batch() -> ServiceResult:
            batch_request = BatchRequest.model_validate(batch_data)
            known = set(known_tool_names())
            requested_names = [call.tool for call in batch_request.calls]
            batch_specs = (
                get_specs(requested_names)
                if all(name in known for name in requested_names)
                else all_catalog()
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
            out_path = Path(args.out).expanduser()
            serialized_bytes = (serialized + "\n").encode("utf-8")
            try:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(serialized_bytes)
            except OSError as exc:
                return emit_error(
                    {
                        "error": f"无法写入批量输出文件 {out_path}: {exc}",
                        "error_code": "usage_error",
                        "status_code": 400,
                        "retryable": False,
                    },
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
        from fatebridge.utils.errors import ParameterError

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
            "surface": args.surface,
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
                known = set(known_tool_names())
                if (
                    requested_exact
                    and args.family is None
                    and args.intent is None
                    and args.tradition is None
                    and args.input_mode is None
                    and args.q is None
                    and all(
                        name in known or name == "batch" for name in requested_exact
                    )
                ):
                    source_specs = get_specs(requested_exact)
                else:
                    source_specs = all_catalog()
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
    from fatebridge.utils.formatting import format_json_response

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
