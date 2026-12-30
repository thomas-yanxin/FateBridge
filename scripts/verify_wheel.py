"""Verify wheel package contents and run an installed outside-checkout smoke test."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

EXCLUDED_STATIC_RELATIVE_PATHS = frozenset(
    {
        "fatebridge/data/places/world.json",
        "fatebridge/data/places/china.json",
        "fatebridge/data/places/countries.json",
    }
)


def _expected_package_files(repo_root: Path) -> set[str]:
    src_dir = repo_root / "src"
    pkg_dir = src_dir / "fatebridge"
    expected: set[str] = set()
    for path in pkg_dir.rglob("*"):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts:
            continue
        if path.is_relative_to(pkg_dir / "validation"):
            continue
        if path.name == "de440-solar-record-atlas-v1.bin.gz":
            continue
        if path.match("data/astronomy/de441-planetary-*-part-*.bin.gz"):
            continue
        rel = path.relative_to(src_dir).as_posix()
        if rel in EXCLUDED_STATIC_RELATIVE_PATHS:
            continue
        expected.add(rel)
    return expected


def check_wheel_contents(wheel_path: Path, repo_root: Path) -> None:
    expected = _expected_package_files(repo_root)
    with ZipFile(wheel_path) as archive:
        actual = {
            item.filename
            for item in archive.infolist()
            if item.filename.startswith("fatebridge/") and not item.is_dir()
        }
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        raise SystemExit(
            f"Wheel contents mismatch for {wheel_path}: missing={missing}, extra={extra}"
        )
    if "fatebridge/py.typed" not in actual:
        raise SystemExit(f"py.typed missing from {wheel_path}")
    print(f"OK: {len(actual)} files match the package source tree")


def run_installed_smoke(forbid_path: Path | None) -> None:
    import fatebridge

    loaded_file = Path(fatebridge.__file__).resolve()
    if forbid_path is not None:
        forbidden_root = forbid_path.resolve()
        if loaded_file.is_relative_to(forbidden_root):
            raise SystemExit(
                f"Expected installed wheel outside checkout, got {loaded_file}"
            )

    from fastapi.testclient import TestClient

    from fatebridge import __version__
    from fatebridge.api import app
    from fatebridge.application.tool_catalog import all_catalog
    from fatebridge.core.astro.iers_ut1 import c04_table
    from fatebridge.core.astro.orbits import ApproximateEphemeris

    c04_table()
    pluto = ApproximateEphemeris(2451545.0, 2451545.0).state("pluto")
    if not (0.0 <= pluto["longitude"] < 360.0):
        raise SystemExit(f"Unexpected approximate ephemeris output: {pluto}")

    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200, health.text
        assert health.json() == {"status": "healthy"}

        openapi = client.get("/openapi.json")
        assert openapi.status_code == 200, openapi.text
        assert openapi.json()["info"]["version"] == __version__

        md_response = client.post(
            "/api/bazi/birth-chart",
            params={
                "fields": ["day_master", "run_metadata"],
                "include": ["audit"],
            },
            json={
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 10,
                "birth_minute": 30,
                "gender": "male",
                "birth_place": "北京",
                "birth_timezone": "Asia/Shanghai",
            },
        )
        assert md_response.status_code == 200, md_response.text
        assert md_response.headers["content-type"].startswith("text/markdown")
        assert "日主" in md_response.text

        response = client.post(
            "/api/bazi/birth-chart",
            params={
                "fields": ["day_master", "run_metadata"],
                "include": ["audit"],
                "format": "json",
            },
            json={
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 10,
                "birth_minute": 30,
                "gender": "male",
                "birth_place": "北京",
                "birth_timezone": "Asia/Shanghai",
            },
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["run_metadata"]["tool_name"] == "bazi_birth_chart"
        assert payload["day_master"]

    exe_dir = str(Path(sys.executable).resolve().parent)
    cli_bin = shutil.which("fatebridge", path=exe_dir)
    doctor_cmd = (
        [cli_bin, "doctor", "--mcp", "--family", "bazi"]
        if cli_bin
        else [
            sys.executable,
            "-m",
            "fatebridge.cli",
            "doctor",
            "--mcp",
            "--family",
            "bazi",
        ]
    )
    doctor_env = dict(os.environ)
    doctor_env.pop("PYTHONPATH", None)
    subprocess.run(doctor_cmd, check=True, env=doctor_env)
    print(f"Installed wheel OK: {__version__}, {len(all_catalog())} catalog records")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check-contents",
        type=Path,
        metavar="WHEEL",
        help="Verify built wheel contents against the source tree.",
    )
    mode.add_argument(
        "--installed-smoke",
        action="store_true",
        help="Run runtime, REST, and MCP doctor checks against the installed wheel.",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root directory for --check-contents.",
    )
    parser.add_argument(
        "--forbid-path",
        type=Path,
        default=None,
        help="Checkout directory that fatebridge.__file__ must not resolve inside.",
    )
    args = parser.parse_args(argv)
    if args.check_contents is not None:
        check_wheel_contents(args.check_contents, args.repo_root)
    else:
        run_installed_smoke(args.forbid_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
