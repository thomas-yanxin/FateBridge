"""Diagnostics (`doctor`) and MCP stdio probe checks."""

import json
import os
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
)


def test_doctor_real_stdio_and_invalid_family() -> None:
    result = diagnose(mcp=True, family="bazi")
    assert result["ok"], result
    assert result["mcp"]["tool_count"] == result["mcp_tool_count"]
    assert result["mcp"]["scope"] == "initialize, tools/list, discover_tools"
    assert Path(result["mcp_server"]["command"]).is_absolute()
    assert result["mcp_server"]["args"] == ["-m", "fatebridge.mcp_server"]
    assert "codex" not in result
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
    assert "FATEBRIDGE_HOME" not in without_home["mcp_server"]["env"]

    custom_home = tmp_path / "fb-home"
    monkeypatch.setenv("FATEBRIDGE_HOME", str(custom_home))
    with_home = diagnose(family="fengshui")
    assert with_home["mcp_server"]["env"]["FATEBRIDGE_HOME"] == str(custom_home)
    assert with_home["ephemeris"]["user_cache_dir"] == str(custom_home / "ephe")
