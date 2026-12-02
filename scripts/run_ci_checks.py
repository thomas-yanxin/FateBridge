"""Run CI-isomorphic self-contained checks with isolated ephemeris state.

Default mode runs the self-contained pytest suite (``-m "not local_data"``)
with ``FATEBRIDGE_HOME`` pointed at an empty temporary directory and external
ephemeris/runtime overrides cleared so local runs match GitHub Actions CI
even when ``ephe/`` or ``~/.fatebridge/`` contains external ``.se1`` files.

Pass ``--full`` before pushing to run the complete CI parity gate in one
command (manual-stage ``pre-commit`` covering formatting, import order, mypy
on ``src/fatebridge/`` + ``scripts/``, and ``check_docs.py``, followed by the
isolated self-contained pytest suite).
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]

ISOLATED_ENV_KEYS: tuple[str, ...] = (
    "SE_EPHE_PATH",
    "FATEBRIDGE_JPL_FILE",
    "FATEBRIDGE_DE440_SOLAR_DIR",
    "FATEBRIDGE_DE441_DIR",
    "FATEBRIDGE_SOLAR_SPK_FILE",
    "FATEBRIDGE_AA1996_DIR",
    "FATEBRIDGE_VSOP2013_DIR",
    "FATEBRIDGE_AA1996_MANIFEST",
    "FATEBRIDGE_VSOP2013_MANIFEST",
    "FATEBRIDGE_SOLAR_TERM_MODEL",
    "FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS",
    "FATEBRIDGE_EPHEMERIS_BASE_URL",
    "FATEBRIDGE_MCP_FAMILIES",
    "FATEBRIDGE_API_KEYS",
    "FATEBRIDGE_STRICT_OUTPUT_VALIDATION",
    "FATEBRIDGE_HEAVY_CALC_MAX_CONCURRENCY",
)


def isolated_ci_env(
    base_env: Mapping[str, str],
    empty_home: str,
) -> dict[str, str]:
    """Return a CI-isomorphic environment isolated from local ephemeris data."""
    env = dict(base_env)
    for key in list(env):
        if key == "SE_EPHE_PATH" or key.startswith("FATEBRIDGE_"):
            env.pop(key, None)
    for key in ISOLATED_ENV_KEYS:
        env.pop(key, None)
    env["FATEBRIDGE_HOME"] = empty_home
    env["FATEBRIDGE_DISABLE_DOTENV"] = "1"
    env.setdefault("PYTHONUTF8", "1")
    return env


def _parse_flags(argv: list[str]) -> tuple[bool, bool, list[str]]:
    full_gate = False
    with_local_ephe = False
    pytest_args: list[str] = []
    for arg in argv:
        if arg == "--full":
            full_gate = True
        elif arg == "--with-local-ephe":
            with_local_ephe = True
        else:
            pytest_args.append(arg)
    return full_gate, with_local_ephe, pytest_args


def _run_quality_gate() -> int:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pre_commit",
            "run",
            "--hook-stage",
            "manual",
            "--all-files",
            "--show-diff-on-failure",
        ],
        cwd=ROOT,
    ).returncode


def main(argv: list[str] | None = None) -> int:
    full_gate, with_local_ephe, pytest_args = _parse_flags(
        list(sys.argv[1:] if argv is None else argv)
    )
    if full_gate:
        quality_rc = _run_quality_gate()
        if quality_rc != 0:
            return quality_rc

    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-m",
        "not local_data",
        str(ROOT / "tests"),
        *pytest_args,
    ]
    if with_local_ephe:
        return subprocess.run(cmd, cwd=ROOT).returncode

    with TemporaryDirectory(prefix="fatebridge-ci-home-") as empty_home:
        return subprocess.run(
            cmd,
            cwd=ROOT,
            env=isolated_ci_env(os.environ, empty_home),
        ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
