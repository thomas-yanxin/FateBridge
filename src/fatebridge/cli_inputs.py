"""Load CLI JSON request files before argparse dispatch."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


class CliInputError(ValueError):
    """Structured CLI input error distinguishing I/O and JSON syntax failures."""

    def __init__(self, message: str, *, code: str, path: str) -> None:
        super().__init__(message)
        self.issues: list[dict[str, object]] = [
            {"path": path, "code": code, "message": message}
        ]


def _reject_duplicate_json_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj: dict[str, object] = {}
    for key, val in pairs:
        if key in obj:
            raise CliInputError(
                f"JSON 对象包含重复键 {key!r}",
                code="duplicate_json_key",
                path=str(key),
            )
        obj[key] = val
    return obj


def load_json_input(path_arg: str, *, label: str = "输入文件") -> object:
    """Read and parse JSON from a file path or '-' (stdin)."""
    try:
        raw_text = (
            sys.stdin.read()
            if path_arg == "-"
            else Path(path_arg).expanduser().read_text(encoding="utf-8")
        )
    except (OSError, RuntimeError, UnicodeDecodeError) as exc:
        raise CliInputError(
            f"{label} 必须为可读的合法 JSON 文件或标准输入（{exc}）",
            code="input_file_unreadable",
            path=label,
        ) from exc
    try:
        return json.loads(raw_text, object_pairs_hook=_reject_duplicate_json_keys)
    except CliInputError:
        raise
    except (OSError, RuntimeError, json.JSONDecodeError) as exc:
        raise CliInputError(
            f"{label} 必须为可读的合法 JSON 文件或标准输入（{exc}）",
            code="json_invalid",
            path=label,
        ) from exc


def load_json_object(
    path_arg: str, *, label: str = "request-file"
) -> dict[str, object]:
    """Read a JSON object from a file path or '-' (stdin)."""
    data = load_json_input(path_arg, label=label)
    if not isinstance(data, dict):
        raise CliInputError(
            f"{label} 顶层必须是 JSON 对象", code="dict_type", path=label
        )
    return data


def preload_request(argv: list[str] | None) -> dict[str, object] | None:
    """Load a complete JSON request for subsequent model validation."""
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--request-file", default=None)
    try:
        args, _ = pre.parse_known_args(argv)
    except SystemExit:
        return None
    if not args.request_file:
        return None
    return load_json_object(args.request_file, label="request-file")
