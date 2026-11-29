"""Opaque-box E2E acceptance test fixtures, surface runners, and validators."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import re
import subprocess
import sys
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from fastmcp import Client

CANONICAL_AS_OF = "2026-10-12T02:00:00Z"
REPO_ROOT = Path(__file__).resolve().parents[2]

CHINESE_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
SNAKE_CASE_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
CHART_CODE_KEY_RE = re.compile(r"^D([1-9]|[1-5][0-9]|60)$")
CAMEL_CASE_KEY_RE = re.compile(r"[a-z][A-Z]")
DOMAIN_CODE_KEY_RE = re.compile(
    r"^(?:D([1-9]|[1-5][0-9]|60)|[A-Z][0-9]{2}|AL|UL|A([2-9]|1[0-1]))$"
)
NUMERIC_MAP_KEY_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")
ENTITY_MAP_KEYS = frozenset(
    {
        "Sun",
        "Moon",
        "Mercury",
        "Venus",
        "Mars",
        "Jupiter",
        "Saturn",
        "Uranus",
        "Neptune",
        "Pluto",
        "North Node",
        "South Node",
        "True Node",
        "Chiron",
        "Lilith",
        "Ceres",
        "Pallas",
        "Juno",
        "Vesta",
        "Rahu",
        "Ketu",
        "Ascendant",
        "Midheaven",
        "Algol",
        "Regulus",
        "Spica",
    }
)

CHINESE_BIRTH_PROFILE: dict[str, Any] = {
    "name": "DemoAlpha",
    "gender": "male",
    "birth_year": 1990,
    "birth_month": 5,
    "birth_day": 15,
    "birth_hour": 10,
    "birth_minute": 30,
    "birth_timezone": "Asia/Shanghai",
    "birth_place": "Beijing",
    "birth_longitude": 116.4074,
}

WESTERN_BIRTH_PROFILE: dict[str, Any] = {
    **CHINESE_BIRTH_PROFILE,
    "birth_latitude": 39.9042,
}

ASTRO_NO_GENDER_PROFILE: dict[str, Any] = {
    k: v for k, v in WESTERN_BIRTH_PROFILE.items() if k != "gender"
}

BATCH_SUBJECT_ALPHA: dict[str, Any] = {
    "name": "DemoAlpha",
    "gender": "male",
    "birth_year": 1990,
    "birth_month": 5,
    "birth_day": 15,
    "birth_hour": 10,
    "birth_minute": 30,
    "timezone": "Asia/Shanghai",
    "birth_place": "Beijing",
    "birth_longitude": 116.4074,
    "birth_latitude": 39.9042,
}

BATCH_SUBJECT_BETA: dict[str, Any] = {
    "name": "DemoBeta",
    "gender": "female",
    "birth_year": 1992,
    "birth_month": 3,
    "birth_day": 2,
    "birth_hour": 8,
    "birth_minute": 30,
    "timezone": "Asia/Shanghai",
    "birth_place": "Beijing",
    "birth_longitude": 116.4074,
    "birth_latitude": 39.9042,
}

FEMALE_CHINESE_BIRTH_PROFILE: dict[str, Any] = {
    "name": "DemoBeta",
    "gender": "female",
    "birth_year": 1992,
    "birth_month": 3,
    "birth_day": 2,
    "birth_hour": 8,
    "birth_minute": 30,
    "birth_timezone": "Asia/Shanghai",
    "birth_place": "Beijing",
    "birth_longitude": 116.4074,
}

FEMALE_WESTERN_BIRTH_PROFILE: dict[str, Any] = {
    **FEMALE_CHINESE_BIRTH_PROFILE,
    "birth_latitude": 39.9042,
}

COMPATIBILITY_PAIR_BASE: dict[str, Any] = {
    "person1_name": "DemoAlpha",
    "person1_gender": "male",
    "person1_birth_year": 1990,
    "person1_birth_month": 5,
    "person1_birth_day": 15,
    "person1_birth_hour": 10,
    "person1_birth_minute": 30,
    "person1_birth_timezone": "Asia/Shanghai",
    "person1_birth_place": "Beijing",
    "person1_birth_longitude": 116.4074,
    "person2_name": "DemoBeta",
    "person2_gender": "female",
    "person2_birth_year": 1992,
    "person2_birth_month": 3,
    "person2_birth_day": 2,
    "person2_birth_hour": 8,
    "person2_birth_minute": 30,
    "person2_birth_timezone": "Asia/Shanghai",
    "person2_birth_place": "Beijing",
    "person2_birth_longitude": 116.4074,
    "relationship_type": "general",
}

RELATIONSHIP_PAIR_BASE: dict[str, Any] = {
    "inner_name": "DemoAlpha",
    "inner_birth_year": 1990,
    "inner_birth_month": 5,
    "inner_birth_day": 15,
    "inner_birth_hour": 10,
    "inner_birth_minute": 30,
    "inner_birth_timezone": "Asia/Shanghai",
    "inner_birth_place": "Beijing",
    "inner_birth_longitude": 116.4074,
    "inner_birth_latitude": 39.9042,
    "inner_use_true_solar_time": False,
    "outer_name": "DemoBeta",
    "outer_birth_year": 1992,
    "outer_birth_month": 3,
    "outer_birth_day": 2,
    "outer_birth_hour": 8,
    "outer_birth_minute": 30,
    "outer_birth_timezone": "Asia/Shanghai",
    "outer_birth_place": "Beijing",
    "outer_birth_longitude": 116.4074,
    "outer_birth_latitude": 39.9042,
    "outer_use_true_solar_time": False,
}

SEVEN_BENCHMARK_TOOLS: list[str] = [
    "bazi_birth_chart",
    "ziwei_birth_chart",
    "astrology_chart",
    "vedic_chart",
    "guolao_chart",
    "primary_directions",
    "liuren_yearly_timing",
]

NON_DETERMINISTIC_METADATA_KEYS = frozenset(
    {
        "run_id",
        "generated_at",
        "duration_ms",
        "elapsed_ms",
        "timestamp",
        "duration",
        "elapsed",
    }
)


@dataclass(frozen=True, slots=True)
class Outcome:
    """Normalized response envelope across SDK, REST, FastMCP, and CLI."""

    ok: bool
    status_code: int | None
    payload: dict[str, Any]
    exit_code: int | None = None
    raw_stdout: str | None = None
    raw_stderr: str | None = None


def _error_payload_from_exception(exc: Exception) -> tuple[int, dict[str, Any]]:
    as_result = getattr(exc, "as_result", None)
    if callable(as_result):
        result = as_result()
        if isinstance(result, dict):
            code = result.get("status_code")
            return (int(code) if isinstance(code, int) else 422), result
    status_code = getattr(exc, "status_code", 422)
    issues = getattr(exc, "issues", None)
    payload: dict[str, Any] = {
        "error": str(exc),
        "error_code": "validation_error",
        "status_code": int(status_code) if isinstance(status_code, int) else 422,
        "retryable": False,
    }
    if issues is not None:
        payload["issues"] = list(issues)
    return int(payload["status_code"]), payload


def sdk_discover(**kwargs: Any) -> Outcome:
    """Call `fatebridge.discover` and normalize success or ParameterError."""
    import fatebridge

    try:
        payload = fatebridge.discover(**kwargs)
        return Outcome(ok=True, status_code=200, payload=dict(payload))
    except ValueError as exc:
        status_code, err_payload = _error_payload_from_exception(exc)
        return Outcome(ok=False, status_code=status_code, payload=err_payload)


def sdk_run(
    tool: str,
    arguments: Mapping[str, Any] | None = None,
    *,
    include: Sequence[str] | None = None,
    fields: Sequence[str] | None = None,
    as_of: str | None = CANONICAL_AS_OF,
    **extra: Any,
) -> Outcome:
    """Call `fatebridge.run` without hidden `include` defaults."""
    import fatebridge

    call_kwargs: dict[str, Any] = dict(extra)
    if as_of is not None:
        call_kwargs["as_of"] = as_of
    if include is not None:
        call_kwargs["include"] = list(include)
    if fields is not None:
        call_kwargs["fields"] = list(fields)
    try:
        result = dict(fatebridge.run(tool, arguments, **call_kwargs))
    except ValueError as exc:
        status_code, err_payload = _error_payload_from_exception(exc)
        return Outcome(ok=False, status_code=status_code, payload=err_payload)
    is_err = "error" in result
    status_code = result.get("status_code") if is_err else 200
    return Outcome(
        ok=not is_err,
        status_code=int(status_code) if isinstance(status_code, int) else None,
        payload=result,
    )


def sdk_batch(
    calls: Sequence[Mapping[str, Any]],
    *,
    subjects: Mapping[str, Mapping[str, Any]] | None = None,
    context: Mapping[str, Any] | None = None,
    defaults: Mapping[str, Any] | None = None,
    as_of: str | None = CANONICAL_AS_OF,
    stop_on_error: bool = False,
) -> Outcome:
    """Call `fatebridge.batch` and normalize its dict outcome."""
    import fatebridge

    try:
        result = dict(
            fatebridge.batch(
                calls,
                subjects=subjects,
                context=context,
                defaults=defaults,
                as_of=as_of,
                stop_on_error=stop_on_error,
            )
        )
    except ValueError as exc:
        status_code, err_payload = _error_payload_from_exception(exc)
        return Outcome(ok=False, status_code=status_code, payload=err_payload)
    is_err = "error" in result
    status_code = result.get("status_code") if is_err else 200
    return Outcome(
        ok=not is_err,
        status_code=int(status_code) if isinstance(status_code, int) else None,
        payload=result,
    )


def _parse_json_response(response: Any) -> dict[str, Any]:
    try:
        parsed = response.json()
        return parsed if isinstance(parsed, dict) else {"data": parsed}
    except ValueError:
        return {"raw_text": getattr(response, "text", "")}


def rest_discover(rest_client: TestClient, **params: Any) -> Outcome:
    """Call `GET /api/tools` via FastAPI TestClient."""
    query_params: dict[str, Any] = {}
    for key, value in params.items():
        if value is None:
            continue
        if key == "tools" and isinstance(value, (list, tuple)):
            query_params[key] = ",".join(str(v) for v in value)
        elif isinstance(value, bool):
            query_params[key] = str(value).lower()
        else:
            query_params[key] = value
    response = rest_client.get("/api/tools", params=query_params)
    payload = _parse_json_response(response)
    return Outcome(
        ok=200 <= response.status_code < 300,
        status_code=response.status_code,
        payload=payload,
    )


def rest_run(
    rest_client: TestClient,
    rest_path: str,
    arguments: Mapping[str, Any] | None = None,
    *,
    include: Sequence[str] | None = None,
    fields: Sequence[str] | None = None,
    as_of: str | None = CANONICAL_AS_OF,
) -> Outcome:
    """Call `POST /api/<tool>` via FastAPI TestClient without hidden defaults."""
    query_items: list[tuple[str, str]] = []
    if as_of is not None:
        query_items.append(("as_of", as_of))
    if include is not None:
        for item in include:
            query_items.append(("include", item))
    if fields is not None:
        for item in fields:
            query_items.append(("fields", item))
    response = rest_client.post(
        rest_path,
        json={} if arguments is None else dict(arguments),
        params=query_items or None,
    )
    payload = _parse_json_response(response)
    return Outcome(
        ok=200 <= response.status_code < 300,
        status_code=response.status_code,
        payload=payload,
    )


def rest_batch(rest_client: TestClient, body: Mapping[str, Any]) -> Outcome:
    """Call `POST /api/batch` via FastAPI TestClient."""
    response = rest_client.post("/api/batch", json=dict(body))
    payload = _parse_json_response(response)
    return Outcome(
        ok=200 <= response.status_code < 300,
        status_code=response.status_code,
        payload=payload,
    )


async def mcp_call(
    mcp_client: Client,
    name: str,
    args: Mapping[str, Any] | None = None,
) -> Outcome:
    """Call a FastMCP tool with `raise_on_error=False` and no hidden defaults."""
    result = await mcp_client.call_tool(
        name, dict(args) if args else {}, raise_on_error=False
    )
    payload: dict[str, Any]
    if result.structured_content is not None:
        payload = dict(result.structured_content)
    elif result.content:
        first_text = getattr(result.content[0], "text", None)
        if isinstance(first_text, str):
            try:
                parsed = json.loads(first_text)
                payload = parsed if isinstance(parsed, dict) else {"error": first_text}
            except json.JSONDecodeError:
                payload = {"error": first_text}
        else:
            payload = {"error": str(result.content[0])}
    else:
        payload = {}
    is_error = bool(result.is_error)
    status_code = payload.get("status_code") if is_error else 200
    return Outcome(
        ok=not is_error,
        status_code=int(status_code) if isinstance(status_code, int) else None,
        payload=payload,
    )


async def mcp_discover(mcp_client: Client, **kwargs: Any) -> Outcome:
    """Call MCP `discover_tools`."""
    clean = {k: v for k, v in kwargs.items() if v is not None}
    return await mcp_call(mcp_client, "discover_tools", clean)


async def mcp_run(
    mcp_client: Client,
    tool: str,
    arguments: Mapping[str, Any] | None = None,
    *,
    include: Sequence[str] | None = None,
    fields: Sequence[str] | None = None,
    as_of: str | None = CANONICAL_AS_OF,
) -> Outcome:
    """Call MCP `run_calculation` without hidden `include` defaults."""
    args: dict[str, Any] = {
        "tool": tool,
        "arguments": {} if arguments is None else dict(arguments),
    }
    if as_of is not None:
        args["as_of"] = as_of
    if include is not None:
        args["include"] = list(include)
    if fields is not None:
        args["fields"] = list(fields)
    return await mcp_call(mcp_client, "run_calculation", args)


async def mcp_batch(mcp_client: Client, payload: Mapping[str, Any]) -> Outcome:
    """Call MCP `run_batch`."""
    return await mcp_call(mcp_client, "run_batch", dict(payload))


def _parse_cli_output(stdout: str, stderr: str) -> dict[str, Any]:
    stripped = stdout.strip()
    if stripped:
        try:
            parsed = json.loads(stripped)
            return parsed if isinstance(parsed, dict) else {"data": parsed}
        except json.JSONDecodeError:
            pass
    return {"raw_stdout": stdout, "raw_stderr": stderr}


def cli_run_cmd(
    args: Sequence[str],
    *,
    stdin_text: str | None = None,
    use_subprocess: bool = False,
    env: Mapping[str, str] | None = None,
    timeout: float = 60.0,
) -> Outcome:
    """Invoke FateBridge CLI via `fatebridge.cli.run` or subprocess."""
    if use_subprocess:
        merged_env = {
            **(dict(env) if env is not None else os.environ),
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
        }
        proc = subprocess.run(
            [sys.executable, "-m", "fatebridge", *args],
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=merged_env,
            timeout=timeout,
        )
        stdout, stderr, exit_code = proc.stdout, proc.stderr, proc.returncode
    else:
        from fatebridge.cli import run as cli_run

        stdout_buf, stderr_buf = io.StringIO(), io.StringIO()
        orig_stdin = sys.stdin
        sys.stdin = io.StringIO(stdin_text or "")
        try:
            with (
                contextlib.redirect_stdout(stdout_buf),
                contextlib.redirect_stderr(stderr_buf),
            ):
                exit_code = cli_run(list(args))
        finally:
            sys.stdin = orig_stdin
        stdout, stderr = stdout_buf.getvalue(), stderr_buf.getvalue()

    payload = _parse_cli_output(stdout, stderr)
    ok = exit_code == 0
    status_code = 200 if ok else payload.get("status_code")
    return Outcome(
        ok=ok,
        status_code=int(status_code) if isinstance(status_code, int) else None,
        payload=payload,
        exit_code=exit_code,
        raw_stdout=stdout,
        raw_stderr=stderr,
    )


def cli_discover(
    *,
    family: str | None = None,
    q: str | None = None,
    tool: str | None = None,
    tools: Sequence[str] | str | None = None,
    detail: str | None = "summary",
    include_output_schema: bool = False,
    use_subprocess: bool = False,
) -> Outcome:
    """Invoke `fatebridge discover ...`."""
    args: list[str] = ["discover"]
    if detail is not None:
        args.extend(["--detail", detail])
    if family is not None:
        args.extend(["--family", family])
    if q is not None:
        args.extend(["--q", q])
    if tool is not None:
        args.extend(["--tool", tool])
    if tools is not None:
        tools_csv = tools if isinstance(tools, str) else ",".join(str(t) for t in tools)
        args.extend(["--tools", tools_csv])
    if include_output_schema:
        args.append("--include-output-schema")
    return cli_run_cmd(args, use_subprocess=use_subprocess)


def cli_run_tool(
    tool: str,
    arguments: Mapping[str, Any] | None = None,
    *,
    include: Sequence[str] | None = None,
    fields: Sequence[str] | None = None,
    as_of: str | None = CANONICAL_AS_OF,
    use_subprocess: bool = False,
) -> Outcome:
    """Invoke `fatebridge <tool> --request-file -`."""
    args: list[str] = [tool, "--request-file", "-"]
    if as_of is not None:
        args.extend(["--as-of", as_of])
    if include is not None:
        args.extend(["--include", *include])
    if fields is not None:
        args.extend(["--fields", *fields])
    stdin_payload = json.dumps(
        {} if arguments is None else dict(arguments), ensure_ascii=False
    )
    return cli_run_cmd(args, stdin_text=stdin_payload, use_subprocess=use_subprocess)


def cli_batch(
    payload: Mapping[str, Any],
    *,
    use_subprocess: bool = False,
) -> Outcome:
    """Invoke `fatebridge batch --request-file -`."""
    stdin_payload = json.dumps(dict(payload), ensure_ascii=False)
    return cli_run_cmd(
        ["batch", "--request-file", "-"],
        stdin_text=stdin_payload,
        use_subprocess=use_subprocess,
    )


def compact_json_bytes(obj: Any) -> int:
    """Measure UTF-8 byte length of compact JSON serialization."""
    return len(
        json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )


def contains_chinese(text: str) -> bool:
    """Return True if `text` contains any CJK Unified Ideograph."""
    return bool(CHINESE_CHAR_RE.search(text))


def find_non_snake_case_keys(
    obj: Any,
    *,
    allow_chart_codes: bool = True,
    allow_domain_maps: bool = False,
    path: str = "$",
) -> list[tuple[str, str]]:
    """Recursively return `(path, key)` pairs violating English snake_case."""
    bad: list[tuple[str, str]] = []
    if isinstance(obj, Mapping):
        for raw_key, value in obj.items():
            key = str(raw_key)
            is_valid = (
                bool(SNAKE_CASE_KEY_RE.match(key))
                or (allow_chart_codes and bool(CHART_CODE_KEY_RE.match(key)))
                or (
                    allow_domain_maps
                    and (
                        bool(DOMAIN_CODE_KEY_RE.match(key))
                        or bool(NUMERIC_MAP_KEY_RE.match(key))
                        or key in ENTITY_MAP_KEYS
                    )
                )
            )
            if not is_valid:
                bad.append((path, key))
            bad.extend(
                find_non_snake_case_keys(
                    value,
                    allow_chart_codes=allow_chart_codes,
                    allow_domain_maps=allow_domain_maps,
                    path=f"{path}.{key}",
                )
            )
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            bad.extend(
                find_non_snake_case_keys(
                    item,
                    allow_chart_codes=allow_chart_codes,
                    allow_domain_maps=allow_domain_maps,
                    path=f"{path}[{idx}]",
                )
            )
    return bad


def find_chinese_keys(obj: Any, *, path: str = "$") -> list[tuple[str, str]]:
    """Recursively find any dictionary keys containing Chinese characters."""
    bad: list[tuple[str, str]] = []
    if isinstance(obj, Mapping):
        for raw_key, value in obj.items():
            key = str(raw_key)
            if contains_chinese(key):
                bad.append((path, key))
            bad.extend(find_chinese_keys(value, path=f"{path}.{key}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            bad.extend(find_chinese_keys(item, path=f"{path}[{idx}]"))
    return bad


def find_camel_case_keys(obj: Any, *, path: str = "$") -> list[tuple[str, str]]:
    """Recursively find any dictionary keys with camelCase transitions."""
    bad: list[tuple[str, str]] = []
    if isinstance(obj, Mapping):
        for raw_key, value in obj.items():
            key = str(raw_key)
            if CAMEL_CASE_KEY_RE.search(key):
                bad.append((path, key))
            bad.extend(find_camel_case_keys(value, path=f"{path}.{key}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            bad.extend(find_camel_case_keys(item, path=f"{path}[{idx}]"))
    return bad


def _collect_chinese_values(node: Any, *, path: str) -> list[tuple[str, Any]]:
    found: list[tuple[str, Any]] = []
    if isinstance(node, str):
        if contains_chinese(node):
            found.append((path, node))
    elif isinstance(node, Mapping):
        for raw_key, value in node.items():
            key = str(raw_key)
            child_path = f"{path}.{key}"
            if contains_chinese(key):
                found.append((child_path, key))
            found.extend(_collect_chinese_values(value, path=child_path))
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            found.extend(_collect_chinese_values(item, path=f"{path}[{idx}]"))
    return found


def find_chinese_schema_enums(
    schema: Any, *, path: str = "$", in_property_map: bool = False
) -> list[tuple[str, Any]]:
    """Recursively find Chinese characters inside schema `enum`, `const`, or `default`."""
    bad: list[tuple[str, Any]] = []
    if isinstance(schema, Mapping):
        for raw_key, value in schema.items():
            key = str(raw_key)
            child_path = f"{path}.{key}"
            if not in_property_map and key in {"enum", "default", "const"}:
                bad.extend(_collect_chinese_values(value, path=child_path))
            elif key in {"properties", "$defs", "definitions", "patternProperties"}:
                bad.extend(
                    find_chinese_schema_enums(
                        value, path=child_path, in_property_map=True
                    )
                )
            else:
                bad.extend(
                    find_chinese_schema_enums(
                        value, path=child_path, in_property_map=False
                    )
                )
    elif isinstance(schema, list):
        for idx, item in enumerate(schema):
            bad.extend(
                find_chinese_schema_enums(
                    item, path=f"{path}[{idx}]", in_property_map=False
                )
            )
    return bad


def normalize_for_parity(payload: Any) -> Any:
    """Strip non-deterministic timing/run-id metadata for cross-surface comparison."""
    cloned = copy.deepcopy(payload)

    def _clean(node: Any, in_metadata: bool = False) -> Any:
        if isinstance(node, dict):
            cleaned: dict[str, Any] = {}
            for key, value in node.items():
                if in_metadata and key in NON_DETERMINISTIC_METADATA_KEYS:
                    continue
                if key == "run_metadata" and isinstance(value, dict):
                    cleaned[key] = _clean(value, in_metadata=True)
                else:
                    cleaned[key] = _clean(value, in_metadata=in_metadata)
            return cleaned
        if isinstance(node, list):
            return [_clean(item, in_metadata=in_metadata) for item in node]
        return node

    return _clean(cloned)


def extract_discovery_entries(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return tool entry dicts from single-tool, flat-list, catalog, or family-grouped discovery payloads."""
    if isinstance(payload.get("tools"), list):
        entries: list[dict[str, Any]] = []
        for item in payload["tools"]:
            if isinstance(item, dict):
                entries.append(item)
            elif isinstance(item, str):
                entries.append({"tool": item})
        return entries
    if isinstance(payload.get("tool"), str):
        return [dict(payload)]
    catalog = payload.get("catalog")
    if isinstance(catalog, Mapping):
        entries = []
        for family_name, tools_map in catalog.items():
            if not isinstance(tools_map, Mapping):
                continue
            for tool_name, item_val in tools_map.items():
                if isinstance(item_val, Mapping):
                    entries.append(
                        {"family": family_name, "tool": str(tool_name), **item_val}
                    )
                else:
                    entries.append(
                        {
                            "family": family_name,
                            "tool": str(tool_name),
                            "summary": item_val,
                        }
                    )
        return entries
    families = payload.get("families")
    if isinstance(families, Mapping):
        entries = []
        for family_name, family_val in families.items():
            if isinstance(family_val, Mapping):
                family_tools = family_val.get("tools")
                if isinstance(family_tools, list):
                    for item in family_tools:
                        if isinstance(item, dict):
                            entries.append({"family": family_name, **item})
                        elif isinstance(item, str):
                            entries.append({"family": family_name, "tool": item})
            elif isinstance(family_val, list):
                for item in family_val:
                    if isinstance(item, dict):
                        entries.append({"family": family_name, **item})
                    elif isinstance(item, str):
                        entries.append({"family": family_name, "tool": item})
        return entries
    return []


def rest_path_for(tool_name: str, full_specs: Mapping[str, Mapping[str, Any]]) -> str:
    """Return discovered REST path for `tool_name`."""
    spec = full_specs[tool_name]
    surfaces = spec.get("surfaces")
    assert isinstance(surfaces, Mapping), f"{tool_name} missing surfaces mapping"
    rest_path = surfaces.get("rest")
    assert isinstance(rest_path, str) and rest_path.startswith(
        "/"
    ), f"{tool_name} invalid rest surface: {rest_path!r}"
    return rest_path


def valid_example_input(tool_name: str, full_spec: Mapping[str, Any]) -> dict[str, Any]:
    """Return valid example input from discovery, supplying explicit fallback for empty `fengshui_directions`."""
    example = full_spec.get("example_input")
    if isinstance(example, Mapping) and len(example) > 0:
        return copy.deepcopy(dict(example))
    if tool_name == "fengshui_directions":
        return {"bearing_degrees": 180, "north_reference": "magnetic"}
    return {}


def _has_time_component(value: str) -> bool:
    stripped = value.strip()
    return "T" in stripped or " " in stripped or len(stripped) > 10


def _parse_iso_datetime(value: str, *, is_end: bool) -> datetime:
    stripped = value.strip()
    if _has_time_component(stripped):
        normalized = f"{stripped[:-1]}+00:00" if stripped.endswith("Z") else stripped
        return datetime.fromisoformat(normalized)
    parsed_date = date.fromisoformat(stripped)
    return datetime.combine(parsed_date, time.max if is_end else time.min)


def assert_overlap_window(
    periods: Sequence[Mapping[str, Any]],
    window_start: str,
    window_end: str,
    *,
    label: str = "timeline",
) -> None:
    """Verify every period with `start`/`end` is non-inverted and overlaps `[window_start, window_end]`."""
    for idx, period in enumerate(periods):
        assert isinstance(
            period, Mapping
        ), f"{label}[{idx}] must be a mapping, got {type(period).__name__}"
        start_val = period.get("start") or period.get("start_date")
        end_val = period.get("end") or period.get("end_date")
        assert isinstance(start_val, str) and isinstance(
            end_val, str
        ), f"{label}[{idx}] missing string start/end keys: {sorted(period.keys())}"
        use_dt = any(
            _has_time_component(v)
            for v in (start_val, end_val, window_start, window_end)
        )
        try:
            if use_dt:
                bounds = [
                    _parse_iso_datetime(start_val, is_end=False),
                    _parse_iso_datetime(end_val, is_end=True),
                    _parse_iso_datetime(window_start, is_end=False),
                    _parse_iso_datetime(window_end, is_end=True),
                ]
                if any(b.tzinfo is not None for b in bounds):
                    bounds = [
                        b if b.tzinfo is not None else b.replace(tzinfo=timezone.utc)
                        for b in bounds
                    ]
                p_start, p_end, w_start, w_end = bounds
            else:
                p_start = date.fromisoformat(start_val.strip())
                p_end = date.fromisoformat(end_val.strip())
                w_start = date.fromisoformat(window_start.strip())
                w_end = date.fromisoformat(window_end.strip())
        except ValueError as exc:
            raise AssertionError(
                f"{label}[{idx}] invalid ISO timestamp/date in [{start_val!r}, {end_val!r}] "
                f"vs [{window_start!r}, {window_end!r}]: {exc}"
            ) from exc
        assert (
            p_start <= p_end
        ), f"{label}[{idx}] has inverted interval [{start_val}, {end_val}]"
        assert p_end >= w_start and p_start <= w_end, (
            f"{label}[{idx}] interval [{start_val}, {end_val}] does not overlap "
            f"[{window_start}, {window_end}]"
        )


def assert_validation_error(
    outcome: Outcome,
    *,
    expected_status: int | None = 422,
    path_substring: str | None = None,
    forbid_extra_forbidden: bool = False,
) -> None:
    """Assert `outcome` represents a structured error envelope."""
    assert not outcome.ok, f"Expected error outcome, got success: {outcome.payload}"
    if expected_status is not None:
        assert (
            outcome.status_code == expected_status
        ), f"Expected status_code={expected_status}, got {outcome.status_code}: {outcome.payload}"
    assert "error" in outcome.payload, f"Missing 'error' key: {outcome.payload}"
    if path_substring is not None or forbid_extra_forbidden:
        issues = outcome.payload.get("issues")
        assert (
            isinstance(issues, list) and issues
        ), f"Expected non-empty issues list, got {outcome.payload}"
        if forbid_extra_forbidden:
            assert not any(
                isinstance(item, Mapping) and item.get("code") == "extra_forbidden"
                for item in issues
            ), f"Validation rejected via extra_forbidden instead of field rule: {issues}"
        if path_substring is not None:
            joined = " ".join(
                f"{item.get('path', '')} {item.get('code', '')} {item.get('message', '')}"
                for item in issues
                if isinstance(item, Mapping)
            )
            assert (
                path_substring in joined
            ), f"Expected '{path_substring}' in validation issues, got {issues}"


@pytest.fixture(scope="session")
def as_of() -> str:
    """Canonical frozen UTC clock shared across E2E acceptance tests."""
    return CANONICAL_AS_OF


@pytest.fixture(scope="session")
def full_catalog_specs() -> dict[str, dict[str, Any]]:
    """Opaque-box discovery map of all catalog tools via `fatebridge.discover`."""
    summary_outcome = sdk_discover(detail="summary")
    assert summary_outcome.ok, f"Summary discover failed: {summary_outcome.payload}"
    entries = extract_discovery_entries(summary_outcome.payload)
    specs: dict[str, dict[str, Any]] = {}
    for entry in entries:
        tool_name = entry.get("tool")
        if not isinstance(tool_name, str):
            continue
        detail_outcome = sdk_discover(
            tool=tool_name, detail="full", include_output_schema=True
        )
        assert (
            detail_outcome.ok
        ), f"Full discover failed for {tool_name}: {detail_outcome.payload}"
        specs[tool_name] = detail_outcome.payload
    assert (
        len(specs) == 91
    ), f"Expected 91 tools in full_catalog_specs, got {len(specs)}"
    return specs


@pytest.fixture
def rest_client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Isolated FastAPI TestClient with clean runtime metrics and auth state."""
    import fatebridge.api as api

    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    return TestClient(api.app)


@pytest_asyncio.fixture
async def mcp_client() -> AsyncIterator[Client]:
    """In-process FastMCP client over the public MCP server."""
    from fatebridge.mcp_server import app as mcp_app

    async with Client(mcp_app) as client:
        yield client
