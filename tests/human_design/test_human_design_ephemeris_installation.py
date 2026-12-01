"""Installed Human Design data readiness, distinct from accuracy acceptance."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from fatebridge import fetch_ephe
from fatebridge.core import ephemeris_installation as install
from fatebridge.core import ephemeris_runtime
from fatebridge.core.human_design.cycles import HORIZON_DAYS
from fatebridge.core.requests.human_design import HumanDesignRequest
from tests.support.ephemeris_context import manifest_for_payloads


@pytest.fixture(autouse=True)
def preserve_operator_ephemeris_configuration():
    # The empty operator path is an intentional case, not the configuration
    # of later tests. Autouse teardown follows monkeypatch's environment
    # restoration; restore the managed path before restoring native C state.
    previous = ephemeris_runtime._configured_path
    with ephemeris_runtime.preserve_ephemeris_path():
        try:
            yield
        finally:
            ephemeris_runtime._configured_path = previous


@pytest.fixture
def profile(tmp_path, monkeypatch):
    monkeypatch.setenv("FATEBRIDGE_HOME", str(tmp_path / "fatebridge"))
    monkeypatch.delenv("SE_EPHE_PATH", raising=False)
    monkeypatch.delenv("FATEBRIDGE_JPL_FILE", raising=False)
    monkeypatch.setattr(ephemeris_runtime, "PROJECT_ROOT", tmp_path / "checkout")
    payloads = {
        name: b"SW-test-human-design-" + name.encode()
        for name in install.HUMAN_DESIGN_FILES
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


def test_profile_covers_public_birth_extrema_design_and_optional_cycle_horizon() -> (
    None
):
    schema = HumanDesignRequest.model_json_schema()["properties"]
    # Account conservatively for any legal civil UTC offset, the uncertainty
    # interval, and the actual existing Design search bracket/horizon.
    uncertainty_schema = schema["birth_time_uncertainty_minutes"]
    max_uncertainty = max(
        branch["maximum"]
        for branch in uncertainty_schema.get("anyOf", [uncertainty_schema])
        if "maximum" in branch
    )
    margin = timedelta(days=1, minutes=max_uncertainty)
    first = (
        datetime(schema["birth_year"]["minimum"], 1, 1) - margin - timedelta(days=110)
    )
    last = (
        datetime(schema["birth_year"]["maximum"], 12, 31, 23, 59, 59)
        + margin
        + timedelta(days=HORIZON_DAYS)
    )
    assert install.HUMAN_DESIGN_FIRST_YEAR <= first.year
    assert last.year <= install.HUMAN_DESIGN_LAST_YEAR
    assert set(install.HUMAN_DESIGN_FILES) == {
        "sepl_12.se1",
        "semo_12.se1",
        "seas_12.se1",
        "sepl_18.se1",
        "semo_18.se1",
        "seas_18.se1",
        "sepl_24.se1",
        "semo_24.se1",
        "seas_24.se1",
    }
    assert len(install.HUMAN_DESIGN_FILES) == 9


def test_profile_acquires_all_nine_files_and_cache_is_discovered(
    profile, capsys: pytest.CaptureFixture[str]
) -> None:
    _, calls = profile
    directory = install.user_ephemeris_dir()
    assert not directory.exists()
    assert fetch_ephe.main(["--profile", "human_design"]) == 0
    assert len(calls) == 9
    status = install.human_design_file_status(directory)
    assert status["all_files_verified"]
    assert status["computation_years_inclusive"] == [1799, 2465]
    assert (
        status["scope"]
        == "file_content_identity_not_loaded_model_or_astronomical_acceptance"
    )
    assert ephemeris_runtime.default_ephe_dir() == str(directory)
    assert "auto-discovers" in capsys.readouterr().out
    assert fetch_ephe.main(["--profile", "human_design", "--verify-only"]) == 0
    assert len(calls) == 9


@pytest.mark.parametrize("missing", install.HUMAN_DESIGN_FILES)
def test_each_missing_file_keeps_full_human_design_profile_incomplete(
    profile, missing
) -> None:
    payloads, _ = profile
    directory = install.user_ephemeris_dir()
    directory.mkdir(parents=True)
    for name, data in payloads.items():
        if name != missing:
            (directory / name).write_bytes(data)
        else:
            pass
    status = install.human_design_file_status(directory)
    assert not status["all_files_verified"]
    assert not status["files"][missing]["verified"]
    assert sum(row["verified"] for row in status["files"].values()) == 8
    # Paired planet+moon segments remain auto-discoverable when only an
    # optional asteroid file is absent. Discovery must never be interpreted as a
    # complete Human Design data/accuracy certificate.
    assert (install.verified_user_ephemeris_dir() is not None) == missing.startswith(
        "seas_"
    )


def test_existing_partial_directory_is_completed_in_place(
    profile, tmp_path: Path
) -> None:
    payloads, calls = profile
    directory = install.user_ephemeris_dir()
    directory.mkdir(parents=True)
    for name in ("sepl_18.se1", "semo_18.se1"):
        (directory / name).write_bytes(payloads[name])
    assert fetch_ephe.main(["--profile", "human_design"]) == 0
    assert len(calls) == 7
    assert install.human_design_file_status(directory)["all_files_verified"]
    assert ephemeris_runtime.default_ephe_dir() == str(directory)

    explicit = tmp_path / "explicit-partial"
    explicit.mkdir()
    (explicit / "sepl_18.se1").write_bytes(payloads["sepl_18.se1"])
    assert fetch_ephe.main(["--profile", "human_design", "--dest", str(explicit)]) == 0
    assert len(calls) == 15
    assert install.human_design_file_status(explicit)["all_files_verified"]


def test_other_profile_does_not_claim_human_design_ready(profile) -> None:
    assert fetch_ephe.main(["--profile", "fengshui_calendar"]) == 0
    directory = install.user_ephemeris_dir()
    assert install.fengshui_file_status(directory)["all_files_verified"]
    assert not install.human_design_file_status(directory)["all_files_verified"]
    assert len(profile[1]) == 4
    assert fetch_ephe.main(["--profile", "human_design"]) == 0
    assert len(profile[1]) == 9


def test_explicit_environment_and_project_precedence_are_preserved(
    profile,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert fetch_ephe.main(["--profile", "human_design"]) == 0
    capsys.readouterr()
    explicit = tmp_path / "empty-operator-path"
    explicit.mkdir()
    monkeypatch.setenv("SE_EPHE_PATH", str(explicit))
    assert fetch_ephe.main(["--profile", "human_design", "--verify-only"]) == 0
    assert "selects another directory" in capsys.readouterr().out
    assert ephemeris_runtime.configure_ephemeris_path() == str(explicit)


def test_doctor_is_read_only_reports_profile_and_does_not_certify_accuracy(
    profile, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fatebridge.core.astro import runtime
    from fatebridge.diagnostics import diagnose

    def forbidden(*args, **kwargs):
        raise AssertionError("Readiness inspection must not acquire or calculate")

    monkeypatch.setattr(runtime, "ephemeris_call", forbidden)
    before_doc = diagnose()
    assert "human_design" not in before_doc
    before = before_doc["ephemeris"]
    assert not before["profiles"]["human_design"]["user_cache_ready"]
    assert "--profile" in before["setup_command"]
    assert profile[1] == [] and not install.user_ephemeris_dir().exists()
    assert fetch_ephe.main(["--profile", "human_design"]) == 0
    after = diagnose()["ephemeris"]
    assert after["profiles"]["human_design"]["user_cache_ready"]
    assert after["astronomical_acceptance"].startswith("not_run_by_doctor")
    assert len(profile[1]) == 9


def test_bad_download_and_offline_verification_leave_failure_visible(
    profile, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        fetch_ephe, "_download", lambda *args, **kwargs: b"<html>error</html>"
    )
    assert fetch_ephe.main(["--profile", "human_design"]) == 1
    assert "not Swiss" in capsys.readouterr().err
    assert not install.human_design_file_status(install.user_ephemeris_dir())[
        "all_files_verified"
    ]
    assert fetch_ephe.main(["--profile", "human_design", "--verify-only"]) == 1
    assert not install.user_ephemeris_dir().exists()


def test_profile_modes_remain_mutually_exclusive(profile) -> None:
    for option, values in [
        ("--years", ["2000"]),
        ("--year-range", ["1800", "2399"]),
        ("--files", ["sepl_18.se1"]),
    ]:
        with pytest.raises(SystemExit):
            fetch_ephe.main(["--profile", "human_design", option, *values])
    assert profile[1] == []
