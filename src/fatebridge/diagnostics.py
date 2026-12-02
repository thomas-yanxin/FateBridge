"""Read-only installation and real stdio diagnostics for agent onboarding."""

import asyncio
import importlib.metadata
import json
import os
import platform
import shlex
import sys
import tempfile
from pathlib import Path
from typing import Literal

from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from packaging.requirements import Requirement
from typing_extensions import NotRequired, TypedDict

from fatebridge import __version__
from fatebridge.application.discovery import select_mcp_specs
from fatebridge.application.tool_spec import ServiceResult
from fatebridge.core.ephemeris_installation import (
    FENGSHUI_PROFILE,
    HUMAN_DESIGN_PROFILE,
    EphemerisDirectoryStatus,
    fengshui_file_status,
    human_design_file_status,
    user_ephemeris_dir,
)
from fatebridge.core.ephemeris_paths import ephemeris_search_directories
from fatebridge.core.ephemeris_runtime import effective_ephemeris_search_path
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.runtime import (
    ensure_runtime_env_loaded,
    get_aa1996_manifest,
    get_auto_download_ephemeris,
    get_configured_fatebridge_home,
    get_de440_solar_dir,
    get_de441_dir,
    get_ephemeris_base_url,
    get_jpl_file,
    get_mcp_families,
    get_solar_spk_file,
    get_solar_term_model,
    get_vsop2013_manifest,
)

STDIO_CALL_TIMEOUT_SECONDS = 30
STDIO_PROBE_TIMEOUT_SECONDS = 40
STDIO_ERROR_MESSAGE_CHARS = 2048
STDIO_LOG_TAIL_BYTES = 8192


class DependencyStatus(TypedDict):
    ok: bool
    version: NotRequired[str]


class StdioProbeResult(TypedDict):
    ok: bool
    scope: str
    tool_count: int
    tools_wire_bytes: int
    summary_bytes: int


StdioStage = Literal["initialize", "tools/list", "discover_tools", "shutdown"]


class StdioFailureDetails(TypedDict):
    stage: StdioStage
    error_type: str
    error: str
    server_stderr: str


class _StdioProbeError(RuntimeError):
    def __init__(self, stage: StdioStage, cause: Exception, stderr: str) -> None:
        super().__init__(str(cause))
        self.details: StdioFailureDetails = {
            "stage": stage,
            "error_type": type(cause).__name__,
            "error": str(cause)[:STDIO_ERROR_MESSAGE_CHARS],
            "server_stderr": stderr,
        }


async def _probe_stdio(env: dict[str, str]) -> StdioProbeResult:
    # note (installed entry): Launch outside the checkout to exercise installed imports and data.
    with tempfile.TemporaryDirectory(prefix="fatebridge-doctor-") as directory:
        with tempfile.TemporaryFile(
            mode="w+", encoding="utf-8", errors="replace"
        ) as log:
            transport = StdioTransport(
                command=sys.executable,
                args=["-X", "utf8", "-m", "fatebridge.mcp_server"],
                env=env,
                cwd=directory,
                log_file=log,
                keep_alive=False,
            )
            stage: StdioStage = "initialize"
            try:
                async with Client(
                    transport, timeout=STDIO_CALL_TIMEOUT_SECONDS
                ) as client:
                    stage = "tools/list"
                    tools = await client.list_tools()
                    stage = "discover_tools"
                    summary = await client.call_tool("discover_tools", {})
                    catalog = summary.structured_content
                    assert isinstance(catalog, dict)
                    summary_text = json.dumps(catalog, ensure_ascii=False)
                    names = {tool.name for tool in tools}
                    if not catalog.get("by_intent"):
                        raise RuntimeError("MCP discover_tools returned no tools")
                    expected = {"discover_tools", "run_calculation", "run_batch"}
                    if names != expected:
                        raise RuntimeError("MCP catalog and tools/list disagree")
                    output: StdioProbeResult = {
                        "ok": True,
                        "scope": "initialize, tools/list, discover_tools",
                        "tool_count": len(tools),
                        "tools_wire_bytes": len(
                            json.dumps(
                                [
                                    t.model_dump(mode="json", by_alias=True)
                                    for t in tools
                                ],
                                ensure_ascii=False,
                            ).encode()
                        ),
                        "summary_bytes": len(summary_text.encode()),
                    }
                    stage = "shutdown"
                return output
            except Exception as exc:
                # note (diagnostics): Report the stage and a bounded tail of child stderr.
                log.seek(0, os.SEEK_END)
                log.seek(max(0, log.tell() - STDIO_LOG_TAIL_BYTES))
                raise _StdioProbeError(stage, exc, log.read()) from exc


def _summarize_directory_status(status: EphemerisDirectoryStatus) -> dict[str, object]:
    files = status["files"]
    verified_count = sum(1 for item in files.values() if item["verified"])
    summary: dict[str, object] = {
        "all_files_verified": status["all_files_verified"],
        "verified": verified_count,
        "total": len(files),
    }
    unverified: dict[str, str] = {}
    for name, item in files.items():
        if not item["verified"]:
            reason = item.get("reason", "unverified")
            unverified[name] = (
                "missing"
                if reason.startswith("[Errno 2]")
                or "No such file or directory" in reason
                else reason
            )
    if unverified and not (
        len(unverified) == len(files)
        and all(reason == "missing" for reason in unverified.values())
    ):
        summary["unverified"] = unverified
    return summary


def _build_ephemeris_diagnostics(
    *,
    has_fengshui: bool,
    has_human_design: bool,
) -> dict[str, object]:
    active = effective_ephemeris_search_path()
    active_paths = list(ephemeris_search_directories(active))
    active_dirs = [str(item) for item in active_paths]
    cache_path = user_ephemeris_dir()
    cache_dir = str(cache_path)

    unique_paths: list[tuple[str, Path]] = []
    seen_dirs: set[str] = set()
    for path in (*active_paths, cache_path):
        key = str(path)
        if key not in seen_dirs:
            seen_dirs.add(key)
            unique_paths.append((key, path))

    edition = ""
    source_commit = ""
    profiles: dict[str, object] = {}

    if has_fengshui:
        fs_statuses = {key: fengshui_file_status(path) for key, path in unique_paths}
        fs_sample = next(iter(fs_statuses.values()))
        edition = fs_sample["edition"]
        source_commit = fs_sample["source_commit"]
        profiles[FENGSHUI_PROFILE] = {
            "years_inclusive": fs_sample["boundary_years_inclusive"],
            "active_ready": any(
                fs_statuses[directory]["all_files_verified"]
                for directory in active_dirs
            ),
            "user_cache_ready": fs_statuses[cache_dir]["all_files_verified"],
            "directories": {
                key: _summarize_directory_status(status)
                for key, status in fs_statuses.items()
            },
        }

    if has_human_design:
        hd_statuses = {
            key: human_design_file_status(path) for key, path in unique_paths
        }
        hd_sample = next(iter(hd_statuses.values()))
        edition = edition or hd_sample["edition"]
        source_commit = source_commit or hd_sample["source_commit"]
        profiles[HUMAN_DESIGN_PROFILE] = {
            "years_inclusive": hd_sample["computation_years_inclusive"],
            "coverage": hd_sample["coverage"],
            "active_ready": any(
                hd_statuses[directory]["all_files_verified"]
                for directory in active_dirs
            ),
            "user_cache_ready": hd_statuses[cache_dir]["all_files_verified"],
            "directories": {
                key: _summarize_directory_status(status)
                for key, status in hd_statuses.items()
            },
        }

    base_cmd = shlex.join([sys.executable, "-m", "fatebridge.fetch_ephe", "--profile"])
    setup_command = (
        f"{base_cmd} {shlex.quote(next(iter(profiles)))}"
        if len(profiles) == 1
        else f"{base_cmd} <profile>"
    )
    return {
        "active_search_path": active,
        "active_directories": active_dirs,
        "user_cache_dir": cache_dir,
        "edition": edition,
        "source_commit": source_commit,
        "setup_command": setup_command,
        "astronomical_acceptance": (
            "not_run_by_doctor; file identity does not certify one-second TT accuracy, "
            "positions, Design roots or cycle contacts"
        ),
        "scope": (
            "read_only_data_readiness; doctor ok describes package/dependencies/protocol, "
            "not full astronomical acceptance"
        ),
        "profiles": profiles,
    }


_FORWARDED_RUNTIME_ENV_KEYS: tuple[str, ...] = (
    "SE_EPHE_PATH",
    "FATEBRIDGE_HOME",
    "FATEBRIDGE_JPL_FILE",
    "FATEBRIDGE_DE440_SOLAR_DIR",
    "FATEBRIDGE_DE441_DIR",
    "FATEBRIDGE_SOLAR_SPK_FILE",
    "FATEBRIDGE_AA1996_MANIFEST",
    "FATEBRIDGE_VSOP2013_MANIFEST",
    "FATEBRIDGE_SOLAR_TERM_MODEL",
    "FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS",
    "FATEBRIDGE_EPHEMERIS_BASE_URL",
    "FATEBRIDGE_DISABLE_DOTENV",
    "FATEBRIDGE_STRICT_OUTPUT_VALIDATION",
    "FATEBRIDGE_HEAVY_CALC_MAX_CONCURRENCY",
)


def diagnose(
    *,
    mcp: bool = False,
    family: str | None = None,
) -> ServiceResult:
    ensure_runtime_env_loaded()
    family = family if family is not None else (get_mcp_families() or "")
    try:
        selected = select_mcp_specs(
            all_catalog(),
            family=family or None,
        )
    except ParameterError as exc:
        return {"ok": False, **exc.as_result()}
    env: dict[str, str] = {"FATEBRIDGE_MCP_FAMILIES": family}
    for key in _FORWARDED_RUNTIME_ENV_KEYS:
        if value := os.getenv(key, "").strip():
            env[key] = value
    if home_dir := get_configured_fatebridge_home():
        env["FATEBRIDGE_HOME"] = home_dir
    if se_ephe := os.getenv("SE_EPHE_PATH", "").strip():
        env["SE_EPHE_PATH"] = se_ephe
    if jpl_file := get_jpl_file():
        env["FATEBRIDGE_JPL_FILE"] = jpl_file
    if de440_dir := get_de440_solar_dir():
        env["FATEBRIDGE_DE440_SOLAR_DIR"] = de440_dir
    if archive_dir := get_de441_dir():
        env["FATEBRIDGE_DE441_DIR"] = archive_dir
    if spk_file := get_solar_spk_file():
        env["FATEBRIDGE_SOLAR_SPK_FILE"] = spk_file
    if vsop_manifest := get_vsop2013_manifest():
        env["FATEBRIDGE_VSOP2013_MANIFEST"] = vsop_manifest
    if aa_manifest := get_aa1996_manifest():
        env["FATEBRIDGE_AA1996_MANIFEST"] = aa_manifest
    if solar_model := os.getenv("FATEBRIDGE_SOLAR_TERM_MODEL", "").strip():
        env["FATEBRIDGE_SOLAR_TERM_MODEL"] = get_solar_term_model(solar_model)
    if base_url := get_ephemeris_base_url():
        env["FATEBRIDGE_EPHEMERIS_BASE_URL"] = base_url
    if auto_dl := get_auto_download_ephemeris():
        env["FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS"] = auto_dl
    if solar_model := os.getenv("FATEBRIDGE_SOLAR_TERM_MODEL", "").strip():
        env["FATEBRIDGE_SOLAR_TERM_MODEL"] = solar_model
    if spk_file := get_solar_spk_file():
        env["FATEBRIDGE_SOLAR_SPK_FILE"] = spk_file
    if jpl_file := get_jpl_file():
        env["FATEBRIDGE_JPL_FILE"] = jpl_file
    if ephem_base_url := get_ephemeris_base_url():
        env["FATEBRIDGE_EPHEMERIS_BASE_URL"] = ephem_base_url
    if vsop_manifest := get_vsop2013_manifest():
        env["FATEBRIDGE_VSOP2013_MANIFEST"] = vsop_manifest
    if aa_manifest := get_aa1996_manifest():
        env["FATEBRIDGE_AA1996_MANIFEST"] = aa_manifest
    if os.getenv("FATEBRIDGE_DISABLE_DOTENV", "").strip():
        env["FATEBRIDGE_DISABLE_DOTENV"] = os.environ["FATEBRIDGE_DISABLE_DOTENV"]
    pkg_name = (
        importlib.metadata.packages_distributions().get("fatebridge") or ["fatebridge"]
    )[0]
    dependencies: dict[str, DependencyStatus] = {}
    for dependency in importlib.metadata.requires(pkg_name) or []:
        requirement = Requirement(dependency)
        # note (markers): Include active platform dependencies and exclude unselected extras.
        if requirement.marker and not requirement.marker.evaluate({"extra": ""}):
            continue
        try:
            version = importlib.metadata.version(requirement.name)
            dependencies[requirement.name] = {
                "version": version,
                "ok": version in requirement.specifier,
            }
        except importlib.metadata.PackageNotFoundError:
            dependencies[requirement.name] = {"ok": False}
    output: ServiceResult = {
        "ok": all(status["ok"] for status in dependencies.values()),
        "version": __version__,
        "python": platform.python_version(),
        "executable": sys.executable,
        "package_path": str(Path(__file__).parent),
        "dependencies": dependencies,
        "mcp_tool_count": 3 if selected else 0,
        "mcp_capability_count": len(selected),
        "mcp_server": {
            "command": sys.executable,
            "args": ["-m", "fatebridge.mcp_server"],
            "env": env,
        },
        "checks_scope": "installed package and dependency versions",
    }
    if not selected:
        output["ok"] = False
        output["error"] = "未找到所选分类的公开工具，请调整 --family"
    elif mcp and output["ok"]:
        try:
            output["mcp"] = asyncio.run(
                asyncio.wait_for(_probe_stdio(env), timeout=STDIO_PROBE_TIMEOUT_SECONDS)
            )
        except (
            _StdioProbeError,
            TimeoutError,
            asyncio.TimeoutError,
            OSError,
            RuntimeError,
        ) as exc:
            output["ok"] = False
            output["mcp"] = {
                "ok": False,
                "error_type": type(exc).__name__,
                "hint": "检查解释器、依赖和 MCP 分类；用同一绝对路径启动进程复核日志。",
            }
            if isinstance(exc, _StdioProbeError):
                output["mcp"].update(exc.details)
    has_fengshui = any(spec.family == "fengshui" for spec in selected)
    has_human_design = any(spec.name == "human_design" for spec in selected)
    if has_fengshui or has_human_design:
        output["ephemeris"] = _build_ephemeris_diagnostics(
            has_fengshui=has_fengshui,
            has_human_design=has_human_design,
        )
    return output
