"""Discover installed ephemeris files and check their acquisition profiles."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from pathlib import Path

from typing_extensions import NotRequired, TypedDict

from fatebridge.core.astro.ephemeris_files import ephemeris_files_for_years
from fatebridge.core.astro.ephemeris_integrity import (
    load_ephemeris_manifest,
    verify_ephemeris_bytes,
)
from fatebridge.core.ephemeris_paths import (
    SWISS_PATH_BUFFER_BYTES,
    ephemeris_search_directories,
    ephemeris_search_path_fits,
)
from fatebridge.utils.runtime import get_fatebridge_home

FENGSHUI_PROFILE = "fengshui_calendar"
# note (coverage): Include full ephemeris intervals around event years 1800–2199.
FENGSHUI_FIRST_BOUNDARY_YEAR = 1784
FENGSHUI_LAST_BOUNDARY_YEAR = 2204
FENGSHUI_FILES = ephemeris_files_for_years(
    (FENGSHUI_FIRST_BOUNDARY_YEAR, FENGSHUI_LAST_BOUNDARY_YEAR)
)
HUMAN_DESIGN_PROFILE = "human_design"
# note (coverage): Allow 110 days for Design, one hour of uncertainty and 65 Julian years for cycle searches.
HUMAN_DESIGN_FIRST_YEAR = 1799
HUMAN_DESIGN_LAST_YEAR = 2465
HUMAN_DESIGN_FILES = tuple(
    name
    for planet_name in ephemeris_files_for_years(
        (HUMAN_DESIGN_FIRST_YEAR, HUMAN_DESIGN_LAST_YEAR)
    )
    for name in (
        (planet_name, planet_name.replace("sepl_", "seas_"))
        if planet_name.startswith("sepl_")
        else (planet_name,)
    )
)


def fatebridge_data_dir() -> Path:
    """Return the configured FATEBRIDGE_HOME or default ~/.fatebridge root."""
    return get_fatebridge_home()


def user_ephemeris_dir() -> Path:
    """Return the default Swiss Ephemeris directory under FateBridge home."""
    return fatebridge_data_dir() / "ephe"


def default_jpl_dir() -> Path:
    """Return the default strict JPL DE441 directory under FateBridge home."""
    return fatebridge_data_dir() / "jpl-de441"


def default_de440_solar_dir() -> Path:
    """Return the default DE440 solar record atlas directory under FateBridge home."""
    return fatebridge_data_dir() / "de440-solar"


def default_de441_dir() -> Path:
    """Return the default DE441 planetary chunk directory under FateBridge home."""
    return fatebridge_data_dir() / "de441"


def default_spk_dir() -> Path:
    """Return the default SPK kernel directory under FateBridge home."""
    return fatebridge_data_dir() / "spk"


def default_vsop2013_dir() -> Path:
    """Return the default VSOP2013 solar library directory under FateBridge home."""
    return fatebridge_data_dir() / "vsop2013"


def default_aa1996_dir() -> Path:
    """Return the default AA1996 solar library directory under FateBridge home."""
    return fatebridge_data_dir() / "aa1996"


class EphemerisFileStatus(TypedDict):
    verified: bool
    reason: NotRequired[str]


class EphemerisDirectoryStatus(TypedDict):
    directory: str
    edition: str
    source_commit: str
    files: dict[str, EphemerisFileStatus]
    all_files_verified: bool
    scope: str


class FengshuiEphemerisStatus(EphemerisDirectoryStatus):
    profile: str
    boundary_years_inclusive: list[int]


class HumanDesignEphemerisStatus(EphemerisDirectoryStatus):
    profile: str
    computation_years_inclusive: list[int]
    coverage: str


def _file_status(directory: Path, names: Sequence[str]) -> EphemerisDirectoryStatus:
    """File identity only: no claim about loaded model or TT acceptance."""
    manifest = load_ephemeris_manifest()
    files: dict[str, EphemerisFileStatus] = {}
    for name in names:
        try:
            verify_ephemeris_bytes(name, (directory / name).read_bytes(), manifest)
            files[name] = {"verified": True}
        except (OSError, ValueError) as exc:
            files[name] = {"verified": False, "reason": str(exc)}
    return {
        "directory": str(directory),
        "edition": manifest["id"],
        "source_commit": manifest["source_commit"],
        "files": files,
        "all_files_verified": all(file["verified"] for file in files.values()),
        "scope": "file_content_identity_not_loaded_model_or_astronomical_acceptance",
    }


def fengshui_file_status(directory: Path) -> FengshuiEphemerisStatus:
    return {
        "profile": FENGSHUI_PROFILE,
        "boundary_years_inclusive": [
            FENGSHUI_FIRST_BOUNDARY_YEAR,
            FENGSHUI_LAST_BOUNDARY_YEAR,
        ],
        **_file_status(directory, FENGSHUI_FILES),
    }


def human_design_file_status(directory: Path) -> HumanDesignEphemerisStatus:
    return {
        "profile": HUMAN_DESIGN_PROFILE,
        "computation_years_inclusive": [
            HUMAN_DESIGN_FIRST_YEAR,
            HUMAN_DESIGN_LAST_YEAR,
        ],
        "coverage": "natal_activations_and_optional_first_cycle_searches",
        **_file_status(directory, HUMAN_DESIGN_FILES),
    }


def _segment_tags(names: Sequence[str], prefix: str) -> set[str]:
    return {
        name.removeprefix(prefix).removesuffix(".se1")
        for name in names
        if name.startswith(prefix) and name.endswith(".se1")
    }


def verified_user_ephemeris_dir() -> str | None:
    directory = user_ephemeris_dir()
    if not ephemeris_path_fits(directory) or not directory.is_dir():
        return None
    candidates = sorted(p for p in directory.glob("*.se1") if p.is_file())
    if not candidates:
        return None
    manifest = load_ephemeris_manifest()
    names: list[str] = []
    for path in candidates:
        try:
            verify_ephemeris_bytes(path.name, path.read_bytes(), manifest)
        except (OSError, ValueError):
            return None
        names.append(path.name)
    planet_segments = _segment_tags(names, "sepl_")
    moon_segments = _segment_tags(names, "semo_")
    asteroid_segments = _segment_tags(names, "seas_")
    if (
        bool(planet_segments)
        and planet_segments == moon_segments
        and asteroid_segments.issubset(planet_segments)
    ):
        return str(directory)
    return None


def has_project_ephemeris_files(directory: Path) -> bool:
    """A discoverable checkout directory has a usable path and .se1 files."""
    return (
        ephemeris_path_fits(directory)
        and directory.is_dir()
        and any(candidate.is_file() for candidate in directory.glob("*.se1"))
    )


def ephemeris_path_fits(directory: Path, *, filename: str | None = None) -> bool:
    """Check whether Swiss can search this literal directory and open its file."""
    value = str(directory)
    return (
        ephemeris_search_path_fits(value)
        and ephemeris_search_directories(value) == (directory,)
        and (
            filename is None
            or len(os.fsencode(directory / filename)) < SWISS_PATH_BUFFER_BYTES
        )
    )


def resolve_macos_sdk_path() -> str:
    """Resolve active macOS SDK path dynamically via SDKROOT or xcrun."""
    if env_sdk := os.environ.get("SDKROOT", "").strip():
        return env_sdk
    try:
        completed = subprocess.run(
            ["xcrun", "--show-sdk-path"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        sdk_path = completed.stdout.strip()
        if sdk_path:
            return sdk_path
    except (OSError, subprocess.SubprocessError):
        pass
    return "/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk"
