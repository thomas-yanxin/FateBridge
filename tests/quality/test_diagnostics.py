"""Diagnostics (`doctor`) and Codex CLI resolution checks."""

import json
import os
import shlex
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from fatebridge import diagnostics as d
from fatebridge.diagnostics import (
    _probe_stdio,
    _StdioProbeError,
    _summarize_directory_status,
    diagnose,
    resolve_codex_cli,
)


def test_doctor_real_stdio_and_invalid_family() -> None:
    result = diagnose(mcp=True, family="bazi")
    assert result["ok"], result
    assert result["mcp"]["tool_count"] == result["mcp_tool_count"]
    assert result["mcp"]["scope"] == "initialize, tools/list, discover_tools"
    assert Path(result["codex"]["config"]["command"]).is_absolute()
    empty = diagnose(family="missing-family")
    assert not empty["ok"] and empty["issues"][0]["code"] == "unknown_family"


@pytest.mark.asyncio
async def test_doctor_keeps_the_child_startup_failure_and_stage() -> None:
    with pytest.raises(_StdioProbeError) as caught:
        await _probe_stdio({"FATEBRIDGE_MCP_FAMILIES": "missing-family"})
    details = caught.value.details
    assert details["stage"] == "initialize"
    assert details["error_type"]
    assert "Traceback" in details["server_stderr"]
    assert len(details["server_stderr"]) <= 8192


def test_doctor_returns_structured_stdio_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fail(env):
        raise _StdioProbeError("tools/list", OSError("probe failed"), "child stderr")

    monkeypatch.setattr("fatebridge.diagnostics._probe_stdio", fail)
    result = diagnose(mcp=True, family="bazi")
    assert not result["ok"]
    assert result["mcp"]["stage"] == "tools/list"
    assert result["mcp"]["error_type"] == "OSError"
    assert result["mcp"]["error"] == "probe failed"
    assert result["mcp"]["server_stderr"] == "child stderr"


def test_doctor_checks_active_dependency_markers_and_skips_unselected_extras(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "fatebridge.diagnostics.importlib.metadata.requires",
        lambda _: [
            "fastmcp>=3.4.2; python_version >= '3.10'",
            "absent-platform-package; sys_platform == 'imaginary'",
            "absent-dev-package; extra == 'dev'",
        ],
    )
    result = diagnose()
    assert result["ok"]
    assert set(result["dependencies"]) == {"fastmcp"}


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX executable bit")
def test_doctor_prefers_running_desktop_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desktop = tmp_path / "Desktop CLI" / "codex"
    desktop.parent.mkdir()
    desktop.write_text("#!/bin/sh\nexit 0\n")
    desktop.chmod(0o755)
    monkeypatch.setenv("CODEX_CLI_PATH", str(desktop))
    monkeypatch.setattr("fatebridge.diagnostics.shutil.which", lambda _: "/older/codex")
    result = diagnose()
    assert result["codex"]["cli"]["source"] == "desktop"
    assert shlex.split(result["codex"]["add_command"])[0] == str(desktop)
    assert result["codex"]["cli"]["path_cli"] == "/older/codex"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX executable bit")
def test_nonexecutable_desktop_cli_falls_back_to_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desktop = tmp_path / "codex"
    desktop.touch(mode=0o644)
    monkeypatch.setenv("CODEX_CLI_PATH", str(desktop))
    monkeypatch.setattr(
        "fatebridge.diagnostics.shutil.which", lambda _: "/terminal/codex"
    )
    assert resolve_codex_cli()["path"] == "/terminal/codex"


@pytest.fixture
def desktop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(d.platform, "system", lambda: "Darwin")
    monkeypatch.setenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "Codex Desktop")
    monkeypatch.delenv("CODEX_CLI_PATH", raising=False)
    monkeypatch.setattr(d.shutil, "which", lambda _: "/old/PATH/codex")
    binary = (
        tmp_path
        / "ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
    )
    binary.parent.mkdir(parents=True)
    binary.write_text("#!/bin/sh\nexit 0\n")
    binary.chmod(0o755)
    return binary


def test_unique_actual_running_app_beats_incompatible_PATH_without_reading_arguments(
    desktop: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = []
    posix_desktop = desktop.as_posix()

    def ps(args, **kwargs):
        seen.append((args, kwargs))
        return SimpleNamespace(
            returncode=0,
            stdout=f"COMMAND\n{posix_desktop}\n{posix_desktop}\n/bin/shell\n",
        )

    monkeypatch.setattr(d.subprocess, "run", ps)
    result = resolve_codex_cli()
    assert result == {
        "path": posix_desktop,
        "source": "running_desktop",
        "path_cli": "/old/PATH/codex",
    }
    assert seen[0][0] == ["ps", "-axo", "comm"]
    assert seen[0][1]["timeout"] == 2


@pytest.mark.parametrize(
    "fault", ["ambiguous", "non_executable", "ps_error", "timeout"]
)
def test_uncertain_desktop_discovery_keeps_explicit_PATH_fallback(
    desktop: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fault: str
) -> None:
    text = desktop.as_posix()
    if fault == "ambiguous":
        other = tmp_path / "Other.app/Contents/MacOS/codex"
        other.parent.mkdir(parents=True)
        other.write_text("x")
        other.chmod(0o755)
        text += "\n" + other.as_posix()
    if fault == "non_executable":
        desktop.chmod(0o644)
        monkeypatch.setattr(d.os, "access", lambda *_args, **_kwargs: False)

    def ps(*args, **kwargs):
        if fault == "timeout":
            raise d.subprocess.TimeoutExpired("ps", 2)
        return SimpleNamespace(returncode=1 if fault == "ps_error" else 0, stdout=text)

    monkeypatch.setattr(d.subprocess, "run", ps)
    assert resolve_codex_cli()["path"] == "/old/PATH/codex"


@pytest.mark.parametrize("explicit", [True, False])
def test_explicit_cli_or_non_desktop_caller_does_not_inventory_processes(
    desktop: Path, monkeypatch: pytest.MonkeyPatch, explicit: bool
) -> None:
    def forbidden(*a, **k):
        raise AssertionError("Unnecessary process inventory")

    monkeypatch.setattr(d.subprocess, "run", forbidden)
    if explicit:
        monkeypatch.setenv("CODEX_CLI_PATH", str(desktop))
    else:
        monkeypatch.setenv("CODEX_INTERNAL_ORIGINATOR_OVERRIDE", "codex_cli_rs")
    assert resolve_codex_cli()["path"] == (
        str(desktop) if explicit else "/old/PATH/codex"
    )


def test_doctor_deduplicates_ephemeris_and_stays_compact() -> None:
    full = diagnose()
    assert "ephemeris" in full
    assert "fengshui_calendar" not in full
    assert "human_design" not in full
    ephemeris = full["ephemeris"]
    assert set(ephemeris["profiles"]) == {"fengshui_calendar", "human_design"}
    assert "active_search_path" in ephemeris
    assert "active_directories" in ephemeris
    assert "user_cache_dir" in ephemeris
    assert "--profile <profile>" in ephemeris["setup_command"]
    compact_bytes = len(
        json.dumps(full, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    assert compact_bytes <= 4096, f"doctor compact output too large: {compact_bytes} B"

    scoped_bazi = diagnose(family="bazi")
    assert "ephemeris" not in scoped_bazi

    scoped_fs = diagnose(family="fengshui")
    assert set(scoped_fs["ephemeris"]["profiles"]) == {"fengshui_calendar"}
    assert scoped_fs["ephemeris"]["setup_command"].endswith(
        "--profile fengshui_calendar"
    )


def test_doctor_stays_compact_across_multiple_missing_ephemeris_dirs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Clean-runner Linux CI has 3 active dirs + user cache dir, all missing."""
    search_path = os.pathsep.join(
        ["/nonexistent_ephe_1", "/nonexistent_ephe_2", "/nonexistent_ephe_3"]
    )
    cache_dir = Path("/nonexistent_cache/fatebridge/ephe")
    monkeypatch.setattr(d, "effective_ephemeris_search_path", lambda: search_path)
    monkeypatch.setattr(d, "user_ephemeris_dir", lambda: cache_dir)

    result = diagnose()
    ephemeris = result["ephemeris"]
    for profile in ephemeris["profiles"].values():
        assert profile["active_ready"] is False
        assert profile["user_cache_ready"] is False
        assert len(profile["directories"]) == 4
        for dir_summary in profile["directories"].values():
            assert dir_summary["all_files_verified"] is False
            assert dir_summary["verified"] == 0
            assert "unverified" not in dir_summary

    compact_bytes = len(
        json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    assert compact_bytes <= 4096, f"clean-CI doctor output too large: {compact_bytes} B"


def test_directory_status_keeps_unverified_details_for_partial_or_corrupt_files() -> (
    None
):
    partial = _summarize_directory_status(
        {
            "all_files_verified": False,
            "files": {
                "a.se1": {"verified": True},
                "b.se1": {"verified": False, "reason": "[Errno 2] No such file"},
            },
        }
    )
    assert partial["unverified"] == {"b.se1": "missing"}

    corrupt = _summarize_directory_status(
        {
            "all_files_verified": False,
            "files": {
                "a.se1": {"verified": False, "reason": "sha256_mismatch"},
                "b.se1": {"verified": False, "reason": "[Errno 2] No such file"},
            },
        }
    )
    assert corrupt["unverified"] == {"a.se1": "sha256_mismatch", "b.se1": "missing"}


def test_doctor_forwards_fatebridge_home_when_configured(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("FATEBRIDGE_HOME", raising=False)
    without_home = diagnose(family="fengshui")
    assert "FATEBRIDGE_HOME" not in without_home["codex"]["config"]["env"]

    custom_home = tmp_path / "fb-home"
    monkeypatch.setenv("FATEBRIDGE_HOME", str(custom_home))
    with_home = diagnose(family="fengshui")
    assert with_home["codex"]["config"]["env"]["FATEBRIDGE_HOME"] == str(custom_home)
    assert f"FATEBRIDGE_HOME={custom_home}" in with_home["codex"]["add_command"]
    assert with_home["ephemeris"]["user_cache_dir"] == str(custom_home / "ephe")
