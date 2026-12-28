"""Verified profile acquisition and cache discovery, independent of cwd."""

import os
from pathlib import Path

import pytest

from fatebridge import fetch_ephe
from fatebridge.core import ephemeris_installation as install
from fatebridge.core import ephemeris_runtime
from fatebridge.core.ephemeris_paths import MAX_EPHEMERIS_PATH_BYTES
from fatebridge.core.fengshui.models import HousePeriod
from tests.support.ephemeris_context import manifest_for_payloads


@pytest.fixture
def profile(tmp_path, monkeypatch):
    monkeypatch.setenv("FATEBRIDGE_HOME", str(tmp_path / "fatebridge"))
    monkeypatch.delenv("SE_EPHE_PATH", raising=False)
    monkeypatch.delenv("FATEBRIDGE_JPL_FILE", raising=False)
    monkeypatch.setattr(ephemeris_runtime, "PROJECT_ROOT", tmp_path / "checkout")
    monkeypatch.setattr(
        ephemeris_runtime, "_configured_path", ephemeris_runtime._configured_path
    )
    payloads = {
        name: b"SW-test-profile-" + name.encode() for name in install.FENGSHUI_FILES
    }
    manifest = manifest_for_payloads(payloads)
    manifest.update(id="test-edition", source_commit="fixture-only")
    monkeypatch.setattr(install, "load_ephemeris_manifest", lambda: manifest)
    monkeypatch.setattr(
        fetch_ephe, "load_ephemeris_manifest", lambda path=None: manifest
    )
    calls = []
    monkeypatch.setattr(
        fetch_ephe,
        "_download",
        lambda url, timeout=60: calls.append(url) or payloads[url.rsplit("/", 1)[-1]],
    )
    return payloads, calls


def test_profile_covers_actual_supported_house_period_extrema() -> None:
    schema = HousePeriod.model_json_schema()["properties"]["event_year"]
    integer = next(row for row in schema["anyOf"] if row["type"] == "integer")
    minimum, maximum = integer["minimum"], integer["maximum"]
    assert 1864 + (minimum - 1864) // 20 * 20 == install.FENGSHUI_FIRST_BOUNDARY_YEAR
    assert (
        1864 + (maximum - 1864) // 20 * 20 + 20 == install.FENGSHUI_LAST_BOUNDARY_YEAR
    )
    assert set(install.FENGSHUI_FILES) == {
        "sepl_12.se1",
        "semo_12.se1",
        "sepl_18.se1",
        "semo_18.se1",
    }


def test_empty_installation_acquires_into_cache_and_discovers_all_four_files(
    profile, capsys: pytest.CaptureFixture[str]
) -> None:
    _, calls = profile
    assert install.verified_user_ephemeris_dir() is None
    assert ephemeris_runtime.default_ephe_dir() is None
    assert fetch_ephe.main(["--profile", "fengshui_calendar"]) == 0
    directory = install.user_ephemeris_dir()
    assert len(calls) == 4
    assert install.fengshui_file_status(directory)["all_files_verified"]
    assert install.verified_user_ephemeris_dir() == str(directory)
    assert ephemeris_runtime.default_ephe_dir() == str(directory)
    assert "auto-discovers" in capsys.readouterr().out
    # Read-only verification does not perform a second acquisition.
    assert fetch_ephe.main(["--profile", "fengshui_calendar", "--verify-only"]) == 0
    assert len(calls) == 4


@pytest.mark.parametrize("fault", ["partial", "bad_bytes", "wrong_edition"])
def test_partial_or_unverified_cache_is_never_selected(profile, fault: str) -> None:
    payloads, _ = profile
    directory = install.user_ephemeris_dir()
    directory.mkdir(parents=True)
    for name, data in payloads.items():
        (directory / name).write_bytes(data)
    first = directory / install.FENGSHUI_FILES[0]
    if fault == "partial":
        first.unlink()
    else:
        first.write_bytes(
            b"HTML-error" if fault == "bad_bytes" else b"SW-other-edition"
        )
    assert not install.fengshui_file_status(directory)["all_files_verified"]
    assert install.verified_user_ephemeris_dir() is None
    assert ephemeris_runtime.default_ephe_dir() is None


def test_existing_checkout_is_preserved_and_completed_with_explicit_dest(
    profile, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    payloads, calls = profile
    monkeypatch.delenv("FATEBRIDGE_HOME", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "empty-home")
    project = tmp_path / "checkout/ephe"
    project.mkdir(parents=True)
    (project / "sepl_18.se1").write_bytes(payloads["sepl_18.se1"])
    assert (
        fetch_ephe.main(["--profile", "fengshui_calendar", "--dest", str(project)]) == 0
    )
    assert len(calls) == 3
    assert ephemeris_runtime.default_ephe_dir() == str(project)
    assert install.fengshui_file_status(project)["all_files_verified"]
    assert not install.user_ephemeris_dir().exists()


def test_unusable_checkout_path_does_not_hide_verified_cache(
    profile, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payloads, calls = profile
    checkout = tmp_path / "checkout;literal"
    project = checkout / "ephe"
    project.mkdir(parents=True)
    (project / "sepl_18.se1").write_bytes(payloads["sepl_18.se1"])
    monkeypatch.setattr(ephemeris_runtime, "PROJECT_ROOT", checkout)
    cached = install.user_ephemeris_dir()
    cached.mkdir(parents=True)
    for name, data in payloads.items():
        (cached / name).write_bytes(data)

    assert ephemeris_runtime.default_ephe_dir() == str(cached)
    assert fetch_ephe.main(["--profile", "fengshui_calendar", "--verify-only"]) == 0
    assert not calls


def test_explicit_destination_and_explicit_runtime_path_remain_authoritative(
    profile,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    directory = tmp_path / "explicit"
    assert (
        fetch_ephe.main(["--profile", "fengshui_calendar", "--dest", str(directory)])
        == 0
    )
    assert ephemeris_runtime.default_ephe_dir() is None
    assert "Set SE_EPHE_PATH" in capsys.readouterr().out
    monkeypatch.setenv("SE_EPHE_PATH", str(directory))
    assert ephemeris_runtime.configure_ephemeris_path() == str(directory)


def test_verified_user_dir_beats_project_and_env_overrides_all(
    profile, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    payloads, _ = profile
    directory = install.user_ephemeris_dir()
    directory.mkdir(parents=True)
    for name, data in payloads.items():
        (directory / name).write_bytes(data)
    project = tmp_path / "checkout/ephe"
    project.mkdir(parents=True)
    (project / "custom.se1").write_bytes(b"SW-user-managed-edition")
    assert ephemeris_runtime.default_ephe_dir() == str(directory)
    monkeypatch.setenv("SE_EPHE_PATH", "/explicit/operator/path")
    assert ephemeris_runtime.configure_ephemeris_path() == "/explicit/operator/path"


def test_profile_selection_rejects_conflicting_modes_and_bad_download(
    profile, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        fetch_ephe.main(["--profile", "fengshui_calendar", "--years", "2026"])
    monkeypatch.setattr(
        fetch_ephe, "_download", lambda *a, **k: b"<html>not data</html>"
    )
    assert fetch_ephe.main(["--profile", "fengshui_calendar"]) == 1
    assert install.verified_user_ephemeris_dir() is None
    assert "not Swiss" in capsys.readouterr().err


def test_default_fatebridge_home_location_and_relative_rejection(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("FATEBRIDGE_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert install.user_ephemeris_dir() == tmp_path / ".fatebridge/ephe"

    monkeypatch.setenv("FATEBRIDGE_HOME", "~/custom-home")
    assert install.user_ephemeris_dir() == tmp_path / "custom-home/ephe"

    monkeypatch.setenv("FATEBRIDGE_HOME", "relative-and-not-usable")
    with pytest.raises(ValueError, match="absolute path"):
        install.user_ephemeris_dir()


def test_unsupported_cache_path_cannot_claim_ready_or_download(
    profile,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    directory = tmp_path / ("长" * 100)
    monkeypatch.setattr(install, "user_ephemeris_dir", lambda: directory)
    monkeypatch.setattr(fetch_ephe, "user_ephemeris_dir", lambda: directory)
    assert install.verified_user_ephemeris_dir() is None
    assert fetch_ephe.main(["--profile", "fengshui_calendar"]) == 1
    assert "shorter --dest" in capsys.readouterr().err
    assert profile[1] == []


def test_partial_explicit_cache_does_not_claim_automatic_discovery(
    profile, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        fetch_ephe.main(
            ["--files", "sepl_18.se1", "--dest", str(install.user_ephemeris_dir())]
        )
        == 0
    )
    assert "Set SE_EPHE_PATH" in capsys.readouterr().out


def test_doctor_reports_identity_and_setup_without_acquisition(profile) -> None:
    from fatebridge.diagnostics import diagnose

    before_doc = diagnose(family="fengshui")
    assert "fengshui_calendar" not in before_doc
    before = before_doc["ephemeris"]
    assert not before["profiles"]["fengshui_calendar"]["user_cache_ready"]
    assert before["setup_command"].endswith("--profile fengshui_calendar")
    assert profile[1] == [] and not install.user_ephemeris_dir().exists()
    assert fetch_ephe.main(["--profile", "fengshui_calendar"]) == 0
    after = diagnose(family="fengshui")["ephemeris"]
    assert after["profiles"]["fengshui_calendar"]["user_cache_ready"]
    assert after["astronomical_acceptance"].startswith("not_run_by_doctor")
    assert len(profile[1]) == 4


def test_explicit_project_dest_behind_user_dir_precedence_requires_explicit_path(
    profile,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    payloads, _ = profile
    monkeypatch.delenv("FATEBRIDGE_HOME", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    user_dir = install.user_ephemeris_dir()
    user_dir.mkdir(parents=True)
    for name, data in payloads.items():
        (user_dir / name).write_bytes(data)
    project = tmp_path / "checkout/ephe"
    monkeypatch.setattr(
        fetch_ephe, "__file__", str(project.parent / "src/fatebridge/fetch_ephe.py")
    )
    assert (
        fetch_ephe.main(
            [
                "--profile",
                "fengshui_calendar",
                "--dest",
                str(project),
            ]
        )
        == 0
    )
    assert install.verified_user_ephemeris_dir() == str(user_dir)
    combined = f"{user_dir}{os.pathsep}{project}"
    expected = (
        combined
        if len(os.fsencode(combined)) <= MAX_EPHEMERIS_PATH_BYTES
        else str(user_dir)
    )
    assert ephemeris_runtime.default_ephe_dir() == expected
    assert "Set SE_EPHE_PATH" in capsys.readouterr().out


@pytest.mark.parametrize("same", [True, False])
def test_existing_environment_path_is_not_misreported_as_auto_discovery(
    profile,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    same: bool,
) -> None:
    destination = install.user_ephemeris_dir()
    monkeypatch.setenv(
        "SE_EPHE_PATH", str(destination if same else tmp_path / "operator-selected")
    )
    assert fetch_ephe.main(["--profile", "fengshui_calendar"]) == 0
    output = capsys.readouterr().out
    assert "auto-discovers" not in output
    assert ("already includes" if same else "selects another") in output


def test_semicolon_search_path_agrees_in_setup_and_domain_diagnostics(
    profile,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from fatebridge.diagnostics import diagnose

    monkeypatch.chdir(tmp_path)
    Path("first").mkdir()
    monkeypatch.setenv("SE_EPHE_PATH", "first;second")
    assert fetch_ephe.main(["--profile", "fengshui_calendar", "--dest", "second"]) == 0
    assert "already includes" in capsys.readouterr().out
    output = diagnose()
    ephemeris = output["ephemeris"]
    assert ephemeris["active_directories"] == ["first", "second"]
    for key in ("fengshui_calendar", "human_design"):
        assert key not in output
        assert set(ephemeris["profiles"][key]["directories"]) >= {"first", "second"}
    fs_profile = ephemeris["profiles"]["fengshui_calendar"]
    assert fs_profile["directories"]["second"]["all_files_verified"]
    assert fs_profile["active_ready"]
