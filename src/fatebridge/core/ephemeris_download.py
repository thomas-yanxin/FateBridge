"""Manage GitHub Release ephemeris archives, verification, and opt-in auto-download."""

from __future__ import annotations

import hashlib
import logging
import os
import ssl
import stat
import tempfile
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from threading import RLock
from typing import Literal

import certifi
from pydantic import TypeAdapter
from typing_extensions import TypedDict

from fatebridge.core.astro.ephemeris_integrity import (
    load_ephemeris_manifest,
    verify_ephemeris_bytes,
)
from fatebridge.core.ephemeris_installation import (
    default_de440_solar_dir,
    default_de441_dir,
    default_spk_dir,
    ephemeris_path_fits,
    user_ephemeris_dir,
    verified_user_ephemeris_dir,
)
from fatebridge.utils.errors import (
    USAGE_ERROR_CODE,
    EphemerisSourceError,
    ParameterError,
)
from fatebridge.utils.runtime import (
    get_auto_download_ephemeris,
    get_ephemeris_base_url,
)

LOGGER = logging.getLogger(__name__)

RELEASE_DATASETS: tuple[str, ...] = ("de440_solar", "de441", "solar_spk")
ALL_DATASETS: tuple[str, ...] = ("de440_solar", "de441", "solar_spk", "se1")
DEFAULT_AUTO_DATASETS: frozenset[str] = frozenset({"de440_solar", "se1"})
DEFAULT_SE1_FILES: tuple[str, ...] = ("sepl_18.se1", "semo_18.se1", "seas_18.se1")
DEFAULT_TIMEOUT_SECONDS = 120
STREAM_CHUNK_BYTES = 1024 * 1024

_BOOL_TRUE_TOKENS = frozenset({"1", "true", "yes", "on"})
_BOOL_FALSE_TOKENS = frozenset({"0", "false", "no", "off"})

_AUTO_DOWNLOAD_OVERRIDE: ContextVar[bool | str | None] = ContextVar(
    "fatebridge_auto_download_ephemeris",
    default=None,
)
_DATASET_LOCKS: dict[str, RLock] = {name: RLock() for name in ALL_DATASETS}


class FileAssetRecord(TypedDict):
    bytes: int
    sha256: str


class DatasetRecord(TypedDict):
    subdir: str
    description: str
    files: dict[str, FileAssetRecord]


class ReleaseManifest(TypedDict):
    schema_version: int
    id: str
    repository: str
    release_tag: str
    base_url: str
    datasets: dict[str, DatasetRecord]


_RELEASE_MANIFEST_ADAPTER = TypeAdapter(ReleaseManifest)


def _validate_manifest(manifest: ReleaseManifest) -> ReleaseManifest:
    if manifest["schema_version"] != 1:
        raise ValueError("Unsupported ephemeris release manifest schema")
    if not manifest["base_url"]:
        raise ValueError("Ephemeris release manifest requires a base_url")
    for dataset_name, dataset in manifest["datasets"].items():
        if not dataset["files"]:
            raise ValueError(f"{dataset_name}: release dataset has no files")
        for filename, record in dataset["files"].items():
            if not filename or "/" in filename or "\\" in filename:
                raise ValueError(f"{filename}: invalid asset filename")
            if record["bytes"] < 1:
                raise ValueError(f"{filename}: invalid asset byte count")
            if len(record["sha256"]) != 64:
                raise ValueError(f"{filename}: invalid SHA-256 digest")
    return manifest


@lru_cache(maxsize=1)
def _packaged_release_manifest() -> ReleaseManifest:
    source = files("fatebridge.data").joinpath(
        "astronomy/ephemeris-release-manifest-v1.json"
    )
    manifest = _RELEASE_MANIFEST_ADAPTER.validate_json(source.read_bytes())
    return _validate_manifest(manifest)


def load_release_manifest(path: Path | None = None) -> ReleaseManifest:
    """Load the packaged GitHub Release manifest or an explicit custom JSON manifest."""
    if path is not None:
        manifest = _RELEASE_MANIFEST_ADAPTER.validate_json(path.read_bytes())
        return _validate_manifest(manifest)
    return _packaged_release_manifest()


@contextmanager
def auto_download_ephemeris(enabled: bool | str | None = True) -> Iterator[None]:
    """Temporarily override on-demand ephemeris download policy in the current context."""
    token = _AUTO_DOWNLOAD_OVERRIDE.set(enabled)
    try:
        yield
    finally:
        _AUTO_DOWNLOAD_OVERRIDE.reset(token)


def parse_auto_download_policy(
    raw: bool | str | None,
) -> tuple[bool, frozenset[str]]:
    """Parse FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS or CLI override into (default_true, datasets)."""
    if raw is None or raw is False:
        return False, frozenset()
    if raw is True:
        return True, DEFAULT_AUTO_DATASETS
    token = raw.strip().lower()
    if not token or token in _BOOL_FALSE_TOKENS:
        return False, frozenset()
    if token in _BOOL_TRUE_TOKENS:
        return True, DEFAULT_AUTO_DATASETS
    if token == "all":
        return False, frozenset(ALL_DATASETS)
    parts = [part.strip() for part in token.split(",") if part.strip()]
    if not parts:
        raise ValueError(f"Invalid auto-download ephemeris policy: {raw!r}")
    selected: set[str] = set()
    for part in parts:
        if part == "all":
            selected.update(ALL_DATASETS)
        elif part in ALL_DATASETS:
            selected.add(part)
        else:
            raise ValueError(
                f"Unsupported ephemeris dataset {part!r}; expected one of {', '.join(ALL_DATASETS)}, all, true, or false"
            )
    return False, frozenset(selected)


def auto_download_policy_token() -> tuple[bool | str | None, str | None]:
    """Return an O(1) snapshot of the active auto-download override and env value."""
    return _AUTO_DOWNLOAD_OVERRIDE.get(), get_auto_download_ephemeris()


def is_auto_download_enabled(dataset: str, *, explicit_mode: bool = False) -> bool:
    """Return True when on-demand download is enabled for the requested dataset."""
    if dataset not in ALL_DATASETS:
        raise ValueError(f"Unknown ephemeris dataset: {dataset!r}")
    override = _AUTO_DOWNLOAD_OVERRIDE.get()
    if override is None:
        raw: bool | str | None = get_auto_download_ephemeris()
        if raw is None:
            return False
    else:
        raw = override
    is_default_true, selected = parse_auto_download_policy(raw)
    if dataset in selected:
        return True
    return is_default_true and explicit_mode and dataset in {"de441", "solar_spk"}


def default_dataset_dir(dataset: str) -> Path:
    """Return the default installation directory under FATEBRIDGE_HOME for a dataset."""
    if dataset == "de440_solar":
        return default_de440_solar_dir()
    if dataset == "de441":
        return default_de441_dir()
    if dataset == "solar_spk":
        return default_spk_dir()
    if dataset == "se1":
        return user_ephemeris_dir()
    raise ValueError(f"Unknown ephemeris dataset: {dataset!r}")


def regular_file_signature(path: Path) -> tuple[int, ...] | None:
    """Return stat signature for a regular non-symlink file, or None."""
    try:
        info = path.lstat()
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode):
        return None
    return (
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def release_file_record(
    dataset: str,
    filename: str,
    *,
    invalid_reason: str,
) -> FileAssetRecord:
    """Look up one file record from the active release manifest dynamically."""
    try:
        catalog = load_release_manifest()
        record = catalog["datasets"][dataset]["files"].get(filename)
    except (OSError, ValueError, KeyError) as error:
        raise EphemerisSourceError(invalid_reason) from error
    if record is None:
        raise EphemerisSourceError(invalid_reason)
    return record


def verify_file(path: Path, record: FileAssetRecord) -> bool:
    """Verify exact byte count and SHA-256 digest of a local regular file."""
    if path.is_symlink():
        return False
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return False
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size != record["bytes"]:
            return False
        digest = hashlib.sha256()
        total = 0
        with os.fdopen(fd, "rb", closefd=False) as handle:
            for block in iter(lambda: handle.read(STREAM_CHUNK_BYTES), b""):
                total += len(block)
                if total > record["bytes"]:
                    return False
                digest.update(block)
        return total == record["bytes"] and digest.hexdigest() == record["sha256"]
    except OSError:
        return False
    finally:
        os.close(fd)


class _SignatureVerificationFailed(Exception):
    pass


@lru_cache(maxsize=64)
def _verify_file_signature_cached(
    path_str: str,
    signature: tuple[int, ...],
    expected_bytes: int,
    expected_sha256: str,
) -> Literal[True]:
    path = Path(path_str)
    if regular_file_signature(path) != signature or not verify_file(
        path, {"bytes": expected_bytes, "sha256": expected_sha256}
    ):
        raise _SignatureVerificationFailed
    return True


def verify_cached_file(path: Path, record: FileAssetRecord) -> bool:
    """Verify a regular non-symlink file using a stat-signature-keyed SHA-256 cache."""
    sig = regular_file_signature(path)
    if sig is None or sig[2] != record["bytes"]:
        return False
    try:
        return _verify_file_signature_cached(
            str(path), sig, record["bytes"], record["sha256"]
        )
    except _SignatureVerificationFailed:
        return False


def _files_verified(directory: Path, files_map: dict[str, FileAssetRecord]) -> bool:
    """Verify every file in a dataset directory against manifest byte count and SHA-256."""
    if directory.is_symlink() or not directory.is_dir():
        return False
    return all(
        verify_cached_file(directory / filename, record)
        for filename, record in files_map.items()
    )


def build_tls_context(ca_file: Path | None = None) -> ssl.SSLContext:
    """Create a strict TLS context trusting optional custom CA bundle or certifi."""
    return ssl.create_default_context(
        cafile=str(ca_file) if ca_file is not None else certifi.where()
    )


def _download_stream(
    url: str,
    target: Path,
    *,
    expected_bytes: int,
    expected_sha256: str | None = None,
    verify_bytes: Callable[[bytes], None] | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    ca_file: Path | None = None,
) -> int:
    """Download one URL via streaming temp file, verify size/checksum, and replace atomically."""
    if target.is_symlink():
        raise ValueError(
            f"{target.name}: refusing to replace a symlink; choose a regular data directory"
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    context = build_tls_context(ca_file)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "FateBridge-data/1.0",
            "Accept-Encoding": "identity",
        },
    )
    descriptor, staging_name = tempfile.mkstemp(
        prefix=f".{target.name}.", dir=target.parent
    )
    pending = Path(staging_name)
    received = 0
    digest = hashlib.sha256()
    try:
        with os.fdopen(descriptor, "wb") as output:
            with urllib.request.urlopen(
                request, timeout=timeout, context=context
            ) as response:
                if getattr(response, "status", 200) != 200:
                    raise ValueError(
                        f"{target.name}: unexpected HTTP status {getattr(response, 'status', 'unknown')}"
                    )
                content_length = response.headers.get("Content-Length")
                if content_length is not None and int(content_length) != expected_bytes:
                    raise ValueError(
                        f"{target.name}: server Content-Length {content_length} != expected {expected_bytes}"
                    )
                for block in iter(lambda: response.read(STREAM_CHUNK_BYTES), b""):
                    received += len(block)
                    if received > expected_bytes:
                        raise ValueError(
                            f"{target.name}: download exceeded expected {expected_bytes} bytes"
                        )
                    digest.update(block)
                    output.write(block)
                output.flush()
                os.fsync(output.fileno())
        if received != expected_bytes:
            raise ValueError(
                f"{target.name}: downloaded {received} bytes, expected {expected_bytes}"
            )
        if expected_sha256 is not None and digest.hexdigest() != expected_sha256:
            raise ValueError(f"{target.name}: SHA-256 verification failed")
        if verify_bytes is not None:
            verify_bytes(pending.read_bytes())
        pending.replace(target)
        return received
    finally:
        pending.unlink(missing_ok=True)


def _fetch_se1_dataset(
    destination: Path,
    *,
    base_url: str | None = None,
    force: bool = False,
    verify_only: bool = False,
    ca_file: Path | None = None,
) -> list[Path]:
    catalog = load_ephemeris_manifest()
    if not ephemeris_path_fits(destination):
        raise ValueError(
            "Swiss Ephemeris destination exceeds native path limits or contains delimiters"
        )
    resolved_base = (base_url or catalog["base_url"]).rstrip("/")
    paths: list[Path] = []
    for name in DEFAULT_SE1_FILES:
        target = destination / name
        expected_bytes = catalog["files"][name]["bytes"]
        if verify_only:
            verify_ephemeris_bytes(name, target.read_bytes(), catalog)
            paths.append(target)
            continue
        if not force and target.is_file() and not target.is_symlink():
            try:
                verify_ephemeris_bytes(name, target.read_bytes(), catalog)
                paths.append(target)
                continue
            except (OSError, ValueError):
                pass

        def _verify_downloaded(raw: bytes, file_name: str = name) -> None:
            verify_ephemeris_bytes(file_name, raw, catalog)

        _download_stream(
            f"{resolved_base}/{name}",
            target,
            expected_bytes=expected_bytes,
            verify_bytes=_verify_downloaded,
            ca_file=ca_file,
        )
        paths.append(target)
    return paths


def fetch_dataset(
    dataset: str,
    *,
    dest: Path | None = None,
    base_url: str | None = None,
    force: bool = False,
    verify_only: bool = False,
    ca_file: Path | None = None,
    manifest: ReleaseManifest | None = None,
) -> list[Path]:
    """Download or verify every file belonging to one ephemeris dataset."""
    if dataset not in ALL_DATASETS:
        raise ValueError(f"Unknown ephemeris dataset: {dataset!r}")
    destination = (
        dest.expanduser() if dest is not None else default_dataset_dir(dataset)
    )
    lock = _DATASET_LOCKS[dataset]
    with lock:
        if dataset == "se1":
            return _fetch_se1_dataset(
                destination,
                base_url=base_url,
                force=force,
                verify_only=verify_only,
                ca_file=ca_file,
            )
        catalog = manifest if manifest is not None else load_release_manifest()
        entry = catalog["datasets"][dataset]
        resolved_base = (
            base_url or get_ephemeris_base_url() or catalog["base_url"]
        ).rstrip("/")
        paths: list[Path] = []
        for filename, record in entry["files"].items():
            target = destination / filename
            if verify_only:
                if not verify_file(target, record):
                    raise ValueError(
                        f"{target}: missing or failed SHA-256 verification"
                    )
                paths.append(target)
                continue
            if not force and verify_file(target, record):
                paths.append(target)
                continue
            _download_stream(
                f"{resolved_base}/{filename}",
                target,
                expected_bytes=record["bytes"],
                expected_sha256=record["sha256"],
                ca_file=ca_file,
            )
            paths.append(target)
        return paths


def ensure_dataset(
    dataset: str,
    *,
    dest: Path | None = None,
    auto_download: bool | None = None,
    explicit_mode: bool = False,
) -> Path | None:
    """Return a ready dataset directory, downloading on demand only when enabled."""
    if dataset == "se1":
        raise ValueError("Use ensure_swiss_ephemeris() for Swiss .se1 datasets")
    if dataset not in RELEASE_DATASETS:
        raise ValueError(f"Unknown release ephemeris dataset: {dataset!r}")
    destination = (
        dest.expanduser() if dest is not None else default_dataset_dir(dataset)
    )
    catalog = load_release_manifest()
    files_map = catalog["datasets"][dataset]["files"]
    if _files_verified(destination, files_map):
        return destination
    should_download = (
        auto_download
        if auto_download is not None
        else is_auto_download_enabled(dataset, explicit_mode=explicit_mode)
    )
    if not should_download:
        return None
    LOGGER.info("Downloading ephemeris dataset %s into %s", dataset, destination)
    try:
        fetch_dataset(dataset, dest=destination, manifest=catalog)
    except (OSError, ValueError) as error:
        raise EphemerisSourceError("ephemeris_download_failed") from error
    return destination


def ensure_swiss_ephemeris(*, auto_download: bool | None = None) -> str | None:
    """Download default .se1 segments into user_ephemeris_dir() when policy allows."""
    if (existing := verified_user_ephemeris_dir()) is not None:
        return existing
    should_download = (
        auto_download if auto_download is not None else is_auto_download_enabled("se1")
    )
    if not should_download:
        return None
    destination = user_ephemeris_dir()
    LOGGER.info("Downloading default Swiss Ephemeris .se1 files into %s", destination)
    try:
        fetch_dataset("se1", dest=destination)
    except (OSError, ValueError) as error:
        raise EphemerisSourceError("ephemeris_download_failed") from error
    return verified_user_ephemeris_dir()


def resolve_datasets(tokens: Sequence[str] | None) -> list[str]:
    """Expand CLI dataset selectors (including 'all') while preserving order."""
    if not tokens:
        return ["de440_solar"]
    ordered: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        expanded = RELEASE_DATASETS if token == "all" else (token,)
        for name in expanded:
            if name not in ALL_DATASETS:
                raise ParameterError(
                    f"Unknown dataset {name!r}; choose from {', '.join(ALL_DATASETS)}, all",
                    [
                        {
                            "path": "datasets",
                            "code": "unknown_dataset",
                            "constraints": {"allowed": [*ALL_DATASETS, "all"]},
                        }
                    ],
                    status_code=400,
                )
            if name not in seen:
                seen.add(name)
                ordered.append(name)
    return ordered


def dataset_summary(dataset: str, paths: Sequence[Path]) -> dict[str, object]:
    """Build a compact JSON-serializable summary for one fetched/verified dataset."""
    total_bytes = sum(path.stat().st_size for path in paths)
    directory = str(paths[0].parent) if paths else str(default_dataset_dir(dataset))
    return {
        "directory": directory,
        "file_count": len(paths),
        "total_bytes": total_bytes,
        "files": [path.name for path in paths],
    }


def fetch_datasets_report(
    datasets: Sequence[str] | None = None,
    *,
    dest: Path | None = None,
    base_url: str | None = None,
    force: bool = False,
    verify_only: bool = False,
    ca_file: Path | None = None,
    manifest: Path | None = None,
) -> dict[str, object]:
    """Fetch or verify one or more datasets and return a structured report."""
    selected = resolve_datasets(datasets)
    if dest is not None and len(selected) > 1:
        raise ParameterError(
            "--dest only supports fetching a single dataset at a time",
            [
                {
                    "path": "dest",
                    "code": "multiple_datasets_with_dest",
                    "detail": "--dest only supports fetching a single dataset at a time",
                }
            ],
            status_code=400,
            error_code=USAGE_ERROR_CODE,
        )
    loaded_manifest = load_release_manifest(manifest)
    results: dict[str, dict[str, object]] = {}
    for name in selected:
        paths = fetch_dataset(
            name,
            dest=dest,
            base_url=base_url,
            force=force,
            verify_only=verify_only,
            ca_file=ca_file,
            manifest=None if name == "se1" else loaded_manifest,
        )
        results[name] = dataset_summary(name, paths)
    return {
        "ok": True,
        "release_tag": loaded_manifest["release_tag"],
        "verify_only": verify_only,
        "datasets": results,
    }


__all__ = [
    "ALL_DATASETS",
    "DEFAULT_AUTO_DATASETS",
    "DEFAULT_SE1_FILES",
    "DatasetRecord",
    "FileAssetRecord",
    "RELEASE_DATASETS",
    "ReleaseManifest",
    "auto_download_ephemeris",
    "auto_download_policy_token",
    "build_tls_context",
    "dataset_summary",
    "default_dataset_dir",
    "ensure_dataset",
    "ensure_swiss_ephemeris",
    "fetch_dataset",
    "fetch_datasets_report",
    "is_auto_download_enabled",
    "load_release_manifest",
    "parse_auto_download_policy",
    "regular_file_signature",
    "release_file_record",
    "resolve_datasets",
    "verify_cached_file",
    "verify_file",
]
