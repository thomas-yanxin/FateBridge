"""Verify GitHub Release ephemeris manifest, explicit fetch-data CLI, and opt-in auto-download."""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from fatebridge import cli as cli_module
from fatebridge import fetch_data
from fatebridge.core import almanac, de440_solar
from fatebridge.core import ephemeris_download as dl
from fatebridge.core import ephemeris_runtime, solar_model_policy
from fatebridge.core.astro import de441_source
from fatebridge.core.solar_term_runtime import solar_term_cache_context
from fatebridge.utils.errors import EphemerisSourceError
from scripts import check_pypi_release


class _FakeHttpResponse:
    def __init__(
        self, payload: bytes, *, status: int = 200, content_length: int | None = None
    ) -> None:
        self._stream = io.BytesIO(payload)
        self.status = status
        self.headers = {
            "Content-Length": str(
                len(payload) if content_length is None else content_length
            )
        }

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None


def _stub_release_manifest(
    monkeypatch: pytest.MonkeyPatch,
    files_by_dataset: dict[str, dict[str, bytes]],
) -> tuple[dl.ReleaseManifest, list[str]]:
    datasets: dict[str, dl.DatasetRecord] = {}
    url_payloads: dict[str, bytes] = {}
    base_url = "https://example.invalid/releases/download/ephemeris-data-v1"
    for dataset, mapping in files_by_dataset.items():
        records: dict[str, dl.FileAssetRecord] = {}
        for filename, payload in mapping.items():
            records[filename] = {
                "bytes": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
            url_payloads[f"{base_url}/{filename}"] = payload
        datasets[dataset] = {
            "subdir": dataset,
            "description": f"test {dataset}",
            "files": records,
        }
    manifest: dl.ReleaseManifest = {
        "schema_version": 1,
        "id": "test_manifest",
        "repository": "thomas-yanxin/FateBridge",
        "release_tag": "ephemeris-data-v1",
        "base_url": base_url,
        "datasets": datasets,
    }
    requested: list[str] = []

    def fake_urlopen(request, timeout=120, context=None):  # noqa: ANN001
        url = request.full_url if hasattr(request, "full_url") else str(request)
        requested.append(url)
        if url not in url_payloads:
            raise OSError(f"unexpected URL {url}")
        return _FakeHttpResponse(url_payloads[url])

    monkeypatch.setattr(dl, "load_release_manifest", lambda path=None: manifest)
    monkeypatch.setattr(dl.urllib.request, "urlopen", fake_urlopen)
    return manifest, requested


def test_packaged_release_manifest_validates_and_declares_expected_datasets() -> None:
    manifest = dl.load_release_manifest()
    assert manifest["release_tag"] == "ephemeris-data-v1"
    assert manifest["base_url"].endswith("/ephemeris-data-v1")
    assert set(manifest["datasets"]) == {"de440_solar", "de441", "solar_spk"}
    assert (
        "de440-solar-record-atlas-v1.bin.gz"
        in manifest["datasets"]["de440_solar"]["files"]
    )
    assert len(manifest["datasets"]["de441"]["files"]) == 14
    assert "solar-de440.bsp" in manifest["datasets"]["solar_spk"]["files"]


def test_parse_auto_download_policy_and_explicit_mode_scoping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert dl.parse_auto_download_policy(None) == (False, frozenset())
    assert dl.parse_auto_download_policy(False) == (False, frozenset())
    assert dl.parse_auto_download_policy("0") == (False, frozenset())
    assert dl.parse_auto_download_policy(True) == (True, dl.DEFAULT_AUTO_DATASETS)
    assert dl.parse_auto_download_policy("1") == (True, dl.DEFAULT_AUTO_DATASETS)
    assert dl.parse_auto_download_policy("all") == (False, frozenset(dl.ALL_DATASETS))
    assert dl.parse_auto_download_policy("de440_solar,de441") == (
        False,
        frozenset({"de440_solar", "de441"}),
    )
    with pytest.raises(ValueError, match="Unsupported ephemeris dataset"):
        dl.parse_auto_download_policy("unknown_dataset")

    monkeypatch.setenv("FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS", "1")
    assert dl.is_auto_download_enabled("de440_solar") is True
    assert dl.is_auto_download_enabled("se1") is True
    assert dl.is_auto_download_enabled("de441", explicit_mode=False) is False
    assert dl.is_auto_download_enabled("de441", explicit_mode=True) is True
    assert dl.is_auto_download_enabled("solar_spk", explicit_mode=True) is True

    with dl.auto_download_ephemeris("de441"):
        assert dl.is_auto_download_enabled("de441", explicit_mode=False) is True
        assert dl.is_auto_download_enabled("de440_solar") is False

    with dl.auto_download_ephemeris(False):
        assert dl.is_auto_download_enabled("de440_solar") is False


def test_fetch_dataset_downloads_verifies_skips_and_cleans_up_on_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"sample-de440-atlas-bytes"
    manifest, requested = _stub_release_manifest(
        monkeypatch, {"de440_solar": {"atlas.bin.gz": payload}}
    )
    dest = tmp_path / "de440-solar"

    paths = dl.fetch_dataset("de440_solar", dest=dest, manifest=manifest)
    assert paths == [dest / "atlas.bin.gz"]
    assert paths[0].read_bytes() == payload
    assert len(requested) == 1

    # Second run verifies offline without hitting HTTP.
    dl.fetch_dataset("de440_solar", dest=dest, manifest=manifest)
    assert len(requested) == 1

    # Verify-only passes offline.
    dl.fetch_dataset("de440_solar", dest=dest, verify_only=True, manifest=manifest)

    # Force re-downloads via HTTP.
    dl.fetch_dataset("de440_solar", dest=dest, force=True, manifest=manifest)
    assert len(requested) == 2

    # Corrupt response from server with mismatched Content-Length fails and leaves no partial file.
    bad_dest = tmp_path / "bad-dest"
    monkeypatch.setattr(
        dl.urllib.request,
        "urlopen",
        lambda req, timeout=120, context=None: _FakeHttpResponse(b"corrupted" * 3),
    )
    with pytest.raises(ValueError, match="Content-Length"):
        dl.fetch_dataset("de440_solar", dest=bad_dest, manifest=manifest)
    assert not (bad_dest / "atlas.bin.gz").exists()

    # Matching Content-Length but corrupt bytes must fail SHA-256 and leave no partial file.
    monkeypatch.setattr(
        dl.urllib.request,
        "urlopen",
        lambda req, timeout=120, context=None: _FakeHttpResponse(b"X" * len(payload)),
    )
    with pytest.raises(ValueError, match="SHA-256"):
        dl.fetch_dataset("de440_solar", dest=bad_dest, manifest=manifest)
    assert not (bad_dest / "atlas.bin.gz").exists()


def test_cli_fetch_data_and_module_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FATEBRIDGE_HOME", str(tmp_path))
    monkeypatch.delenv("FATEBRIDGE_EPHEMERIS_BASE_URL", raising=False)
    _stub_release_manifest(
        monkeypatch,
        {
            "de440_solar": {"de440-solar-record-atlas-v1.bin.gz": b"atlas-ok"},
            "de441": {"de441-part-00.bin.gz": b"de441-ok"},
            "solar_spk": {"solar-de440.bsp": b"spk-ok"},
        },
    )

    code = cli_module.run(["fetch-data", "de440_solar", "--pretty"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["release_tag"] == "ephemeris-data-v1"
    assert payload["datasets"]["de440_solar"]["file_count"] == 1
    assert (tmp_path / "de440-solar" / "de440-solar-record-atlas-v1.bin.gz").is_file()

    # Verify standalone module entry (--verify-only).
    mod_code = fetch_data.main(["de440_solar", "--verify-only"])
    assert mod_code == 0
    mod_out = json.loads(capsys.readouterr().out)
    assert mod_out["verify_only"] is True
    assert mod_out["datasets"]["de440_solar"]["total_bytes"] == len(b"atlas-ok")


def test_auto_download_de440_solar_via_env_and_cli_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FATEBRIDGE_HOME", str(tmp_path))
    monkeypatch.delenv("FATEBRIDGE_DE440_SOLAR_DIR", raising=False)
    monkeypatch.delenv("FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS", raising=False)
    monkeypatch.setenv("SE_EPHE_PATH", str(tmp_path / "empty-se"))
    de440_solar.cache_clear()
    almanac.get_solar_terms_for_year.cache_clear()

    atlas_bytes = b"not-a-real-atlas"
    _stub_release_manifest(
        monkeypatch,
        {"de440_solar": {"de440-solar-record-atlas-v1.bin.gz": atlas_bytes}},
    )

    # Disabled by default -> returns None without downloading.
    assert de440_solar.resolved_atlas_path(allow_auto_download=True) is None
    assert not (tmp_path / "de440-solar").exists()

    # Enabled via env -> downloads into $FATEBRIDGE_HOME/de440-solar/.
    monkeypatch.setenv("FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS", "1")
    resolved = de440_solar.resolved_atlas_path(allow_auto_download=True)
    assert resolved == tmp_path / "de440-solar" / "de440-solar-record-atlas-v1.bin.gz"
    assert resolved.read_bytes() == atlas_bytes

    # Failed download raises EphemerisSourceError("ephemeris_download_failed").
    monkeypatch.setenv("FATEBRIDGE_HOME", str(tmp_path / "home2"))
    monkeypatch.setattr(
        dl.urllib.request,
        "urlopen",
        lambda req, timeout=120, context=None: (_ for _ in ()).throw(
            OSError("offline")
        ),
    )
    with pytest.raises(EphemerisSourceError) as err:
        de440_solar.resolved_atlas_path(allow_auto_download=True)
    assert err.value.reason == "ephemeris_download_failed"

    # CLI --auto-download-ephemeris flag activates ContextVar during tool run.
    observed_flags: list[bool] = []
    monkeypatch.delenv("FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS", raising=False)
    monkeypatch.setattr(
        "fatebridge.application.execution.run_tool",
        lambda spec, provided, **kwargs: (
            observed_flags.append(dl.is_auto_download_enabled("de440_solar"))
            or SimpleNamespace(failed=False, payload={"ok": True})
        ),
    )
    rc = cli_module.run(
        [
            "bazi_birth_chart",
            "--birth-year",
            "1990",
            "--birth-month",
            "5",
            "--birth-day",
            "15",
            "--birth-hour",
            "10",
            "--birth-timezone",
            "Asia/Shanghai",
            "--gender",
            "male",
            "--auto-download-ephemeris",
            "de440_solar",
        ]
    )
    assert rc == 0
    assert observed_flags == [True]
    capsys.readouterr()


def test_auto_download_de441_and_se1_into_fatebridge_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FATEBRIDGE_HOME", str(tmp_path))
    monkeypatch.delenv("FATEBRIDGE_DE441_DIR", raising=False)
    monkeypatch.delenv("SE_EPHE_PATH", raising=False)

    # DE441: build fake manifest matching all 14 chunks.
    de441_meta = json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "src/fatebridge/data/astronomy/de441-planetary-0001-9999-v4.json"
        ).read_text(encoding="utf-8")
    )
    de441_payloads = {
        chunk["file"]: f"chunk-{i}".encode()
        for i, chunk in enumerate(de441_meta["chunks"])
    }
    _stub_release_manifest(monkeypatch, {"de441": de441_payloads})

    # Boolean "1" without explicit FATEBRIDGE_DE441_DIR does NOT auto-pull 628 MB DE441.
    monkeypatch.setenv("FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS", "1")
    assert de441_source.resolved_archive_dir(allow_auto_download=True) is None

    # Explicit "de441" downloads all chunks into $FATEBRIDGE_HOME/de441/.
    monkeypatch.setenv("FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS", "de441")
    de441_dir = de441_source.resolved_archive_dir(allow_auto_download=True)
    assert de441_dir == tmp_path / "de441"
    assert all((de441_dir / name).is_file() for name in de441_payloads)

    # SE1: stub Swiss manifest and verify ensure_swiss_ephemeris().
    se1_payload = b"SW-test-se1"
    se1_manifest = {
        "schema_version": 1,
        "base_url": "https://example.invalid/swisseph",
        "files": {name: {"bytes": len(se1_payload)} for name in dl.DEFAULT_SE1_FILES},
    }
    monkeypatch.setattr(dl, "load_ephemeris_manifest", lambda path=None: se1_manifest)
    monkeypatch.setattr(
        "fatebridge.core.ephemeris_installation.load_ephemeris_manifest",
        lambda path=None: se1_manifest,
    )
    monkeypatch.setattr(
        dl.urllib.request,
        "urlopen",
        lambda req, timeout=120, context=None: _FakeHttpResponse(se1_payload),
    )
    monkeypatch.setenv("FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS", "se1")
    ephe_dir = dl.ensure_swiss_ephemeris()
    assert ephe_dir == str(tmp_path / "ephe")
    assert all(
        (tmp_path / "ephe" / name).read_bytes() == se1_payload
        for name in dl.DEFAULT_SE1_FILES
    )


def test_check_pypi_release_skips_non_package_data_release_tag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out_file = tmp_path / "github_output.txt"
    monkeypatch.setenv("RELEASE_TAG", "ephemeris-data-v1")
    monkeypatch.setenv("GITHUB_OUTPUT", str(out_file))
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.chdir(Path(__file__).resolve().parents[2])

    assert check_pypi_release.main() == 0
    assert "skip build and publish" in capsys.readouterr().out
    assert "should_publish=false" in out_file.read_text(encoding="utf-8")


def test_disabled_auto_download_keeps_ephemeris_and_solar_cache_key_o1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Zero-byte hot paths must not repeat filesystem discovery when auto-download is off."""
    monkeypatch.setenv("FATEBRIDGE_HOME", str(tmp_path))
    monkeypatch.delenv("SE_EPHE_PATH", raising=False)
    monkeypatch.delenv("FATEBRIDGE_DE440_SOLAR_DIR", raising=False)
    monkeypatch.delenv("FATEBRIDGE_DE441_DIR", raising=False)
    monkeypatch.delenv("FATEBRIDGE_SOLAR_TERM_MODEL", raising=False)
    monkeypatch.delenv("FATEBRIDGE_JPL_FILE", raising=False)
    monkeypatch.delenv("FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS", raising=False)

    original_configured = ephemeris_runtime._configured_path
    ephemeris_runtime.configure_ephemeris_path("")
    try:
        # 1. With auto-download disabled, repeated Swiss calls must never probe disk.
        def fail_probe(*_args: object, **_kwargs: object) -> object:
            raise AssertionError(
                "Filesystem probe must not run when auto-download is off"
            )

        monkeypatch.setattr(ephemeris_runtime, "default_ephe_dir", fail_probe)
        monkeypatch.setattr(ephemeris_runtime, "ensure_swiss_ephemeris", fail_probe)
        for _ in range(10):
            assert ephemeris_runtime.has_swiss_data_files() is False
            if ephemeris_runtime.swe is not None:
                ephemeris_runtime.ephemeris_call(
                    "calc",
                    2461075.0,
                    ephemeris_runtime.swe.SUN,
                    ephemeris_runtime.swe.FLG_SWIEPH,
                )

        # 2. Repeated solar_term_cache_context calls probe DE440/DE441 once per generation/env.
        de440_probes = 0
        de441_probes = 0
        real_atlas_available = de440_solar.atlas_available
        real_de441_resolve = de441_source.resolved_archive_dir

        def counting_atlas_available(**kwargs: bool) -> bool:
            nonlocal de440_probes
            de440_probes += 1
            return real_atlas_available(**kwargs)

        def counting_de441_resolve(**kwargs: bool) -> Path | None:
            nonlocal de441_probes
            de441_probes += 1
            return real_de441_resolve(**kwargs)

        monkeypatch.setattr(de440_solar, "atlas_available", counting_atlas_available)
        monkeypatch.setattr(
            de441_source, "resolved_archive_dir", counting_de441_resolve
        )
        ephemeris_runtime.bump_ephemeris_generation()

        first = solar_term_cache_context(almanac.swe, year=2026)
        for _ in range(20):
            assert solar_term_cache_context(almanac.swe, year=2026) == first
        assert de440_probes == 1
        assert de441_probes == 1

        # Bumping ephemeris generation invalidates both cached probes.
        ephemeris_runtime.bump_ephemeris_generation()
        solar_model_policy.solar_model_cache_key(year=2026)
        assert de440_probes == 2
        assert de441_probes == 2

        # Clearing DE440 caches invalidates the DE440 probe.
        de440_solar.cache_clear()
        solar_model_policy.solar_model_cache_key(year=2026)
        assert de440_probes == 3
        assert de441_probes == 2

        # Switching auto-download policy invalidates both cached probes.
        with dl.auto_download_ephemeris(False):
            solar_model_policy.solar_model_cache_key(year=2026)
        assert de440_probes == 4
        assert de441_probes == 3
    finally:
        ephemeris_runtime.configure_ephemeris_path(
            original_configured if original_configured is not None else ""
        )


def test_ensure_dataset_stat_cached_sha256_detects_tamper_symlink_and_manifest_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dl._verify_file_signature_cached.cache_clear()
    payload = b"valid-atlas-payload"
    dest = tmp_path / "de440-solar"
    dest.mkdir()
    target = dest / "de440-solar-record-atlas-v1.bin.gz"
    target.write_bytes(payload)

    _stub_release_manifest(
        monkeypatch,
        {"de440_solar": {"de440-solar-record-atlas-v1.bin.gz": payload}},
    )
    verify_calls = 0
    real_verify_file = dl.verify_file

    def counting_verify_file(path: Path, record: dl.FileAssetRecord) -> bool:
        nonlocal verify_calls
        verify_calls += 1
        return real_verify_file(path, record)

    monkeypatch.setattr(dl, "verify_file", counting_verify_file)
    assert dl.ensure_dataset("de440_solar", dest=dest, auto_download=False) == dest
    assert dl.ensure_dataset("de440_solar", dest=dest, auto_download=False) == dest
    assert verify_calls == 1

    # Same byte count but tampered bytes must fail SHA-256 verification.
    tampered = b"X" * len(payload)
    target.write_bytes(tampered)
    os.utime(
        target, ns=(target.stat().st_atime_ns + 1000, target.stat().st_mtime_ns + 1000)
    )
    assert dl.ensure_dataset("de440_solar", dest=dest, auto_download=False) is None
    assert verify_calls == 2

    # Restoring valid bytes passes; monkeypatching manifest invalidates cache dynamically.
    target.write_bytes(payload)
    os.utime(
        target, ns=(target.stat().st_atime_ns + 2000, target.stat().st_mtime_ns + 2000)
    )
    assert dl.ensure_dataset("de440_solar", dest=dest, auto_download=False) == dest
    _stub_release_manifest(
        monkeypatch,
        {"de440_solar": {"de440-solar-record-atlas-v1.bin.gz": b"Z" * len(payload)}},
    )
    assert dl.ensure_dataset("de440_solar", dest=dest, auto_download=False) is None

    # Symlink at target path must be rejected even if it points to valid bytes.
    real_file = tmp_path / "real-atlas.bin.gz"
    real_file.write_bytes(payload)
    target.unlink()
    try:
        target.symlink_to(real_file)
    except (OSError, NotImplementedError):
        return
    _stub_release_manifest(
        monkeypatch,
        {"de440_solar": {"de440-solar-record-atlas-v1.bin.gz": payload}},
    )
    assert (
        dl.verify_file(
            target,
            {"bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()},
        )
        is False
    )
    assert dl.ensure_dataset("de440_solar", dest=dest, auto_download=False) is None
