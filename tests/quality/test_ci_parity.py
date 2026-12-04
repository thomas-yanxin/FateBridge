"""Lock in local-to-CI parity so formatting, typing, docs and ephemeris never drift."""

from __future__ import annotations

from pathlib import Path

import yaml

from scripts.run_ci_checks import ISOLATED_ENV_KEYS, isolated_ci_env

ROOT = Path(__file__).resolve().parents[2]


def _toml_section_keys(path: Path, header: str) -> set[str]:
    keys: set[str] = set()
    in_section = False
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            in_section = line == f"[{header}]"
            continue
        if in_section and "=" in line:
            keys.add(line.split("=", 1)[0].strip())
    return keys


def test_pyproject_and_pre_commit_share_identical_formatter_scope() -> None:
    pyproject = ROOT / "pyproject.toml"
    black_keys = _toml_section_keys(pyproject, "tool.black")
    isort_keys = _toml_section_keys(pyproject, "tool.isort")
    assert "line-length" in black_keys
    assert "profile" in isort_keys
    assert "extend-exclude" not in black_keys
    assert "extend_skip_glob" not in isort_keys


def test_pre_commit_manual_stage_is_single_source_of_truth_for_ci_quality() -> None:
    pre_commit = yaml.safe_load(
        (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    )
    hooks = {hook["id"]: hook for repo in pre_commit["repos"] for hook in repo["hooks"]}
    assert "black" in hooks
    assert "isort" in hooks
    assert "mypy src/fatebridge/ scripts/" in hooks["mypy"]["entry"]
    assert "scripts/check_docs.py" in hooks["check-docs"]["entry"]
    assert "codex-call-contracts" not in hooks

    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    )
    quality_steps = workflow["jobs"]["quality"]["steps"]
    quality_runs = "\n".join(
        step["run"] for step in quality_steps if isinstance(step.get("run"), str)
    )
    assert "pre-commit run --hook-stage manual --all-files" in quality_runs


def test_run_ci_checks_isolates_local_ephemeris_and_runtime_overrides() -> None:
    polluted = {key: "/local/override" for key in ISOLATED_ENV_KEYS}
    polluted["FATEBRIDGE_HOME"] = "/Users/dev/.fatebridge"
    polluted["PATH"] = "/usr/bin"
    cleaned = isolated_ci_env(polluted, "/tmp/empty-ci-home")
    assert cleaned["FATEBRIDGE_HOME"] == "/tmp/empty-ci-home"
    assert cleaned["FATEBRIDGE_DISABLE_DOTENV"] == "1"
    assert cleaned["PYTHONUTF8"] == "1"
    assert cleaned["PATH"] == "/usr/bin"
    assert "FATEBRIDGE_AA1996_MANIFEST" in ISOLATED_ENV_KEYS
    assert "FATEBRIDGE_VSOP2013_MANIFEST" in ISOLATED_ENV_KEYS
    for key in ISOLATED_ENV_KEYS:
        assert key not in cleaned


def test_ci_and_publish_share_isolated_wheel_verification_gate() -> None:
    ci = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    publish = yaml.safe_load(
        (ROOT / ".github/workflows/publish.yml").read_text(encoding="utf-8")
    )

    assert "wheel" in ci["jobs"]
    assert "wheel" in ci["jobs"]["ci"]["needs"]
    for workflow in (ci, publish):
        job_name = "wheel" if workflow is ci else "build"
        steps_text = "\n".join(
            step["run"]
            for step in workflow["jobs"][job_name]["steps"]
            if isinstance(step.get("run"), str)
        )
        assert "verify_wheel.py --check-contents" in steps_text
        assert "verify_wheel.py --installed-smoke --forbid-path" in steps_text
