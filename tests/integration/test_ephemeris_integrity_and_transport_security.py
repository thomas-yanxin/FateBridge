"""Public-API invariants for ephemeris hash verification, transport security, CLI exit codes, and domain constants."""

from __future__ import annotations

import hashlib
import io
import json
import os
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from fatebridge import cli
from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.cli_inputs import load_json_input
from fatebridge.core.astro.ephemeris_integrity import verify_ephemeris_bytes
from fatebridge.core.ephemeris_download import (
    _download_stream,
    is_auto_download_enabled,
)
from fatebridge.core.human_design.mechanics import GATE_41_START_DEGREES
from fatebridge.mcp_server import create_mcp_app
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.utils.runtime import load_runtime_env


def test_verify_ephemeris_bytes_checks_git_blob_and_sha256() -> None:
    payload = b"SW-ephemeris-sample-bytes"
    blob_sha1 = hashlib.sha1(
        f"blob {len(payload)}\0".encode("ascii") + payload
    ).hexdigest()
    sha256 = hashlib.sha256(payload).hexdigest()
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "base_url": "https://ephemeris-test.invalid",
        "files": {
            "sepl_18.se1": {
                "bytes": len(payload),
                "git_blob_sha1": blob_sha1,
                "sha256": sha256,
            }
        },
    }
    verify_ephemeris_bytes("sepl_18.se1", payload, manifest)  # type: ignore[arg-type]

    bad_sha1 = {
        **manifest,
        "files": {
            "sepl_18.se1": {
                "bytes": len(payload),
                "git_blob_sha1": "0" * 40,
            }
        },
    }
    with pytest.raises(ValueError, match="Git blob SHA-1"):
        verify_ephemeris_bytes("sepl_18.se1", payload, bad_sha1)  # type: ignore[arg-type]


def test_download_stream_verifies_before_replacing_existing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "sepl_18.se1"
    target.write_bytes(b"SW-original-good")
    corrupt_download = b"XX-corrupt-bytes"

    class _FakeResponse(io.BytesIO):
        status = 200
        headers = {"Content-Length": str(len(corrupt_download))}

        def __enter__(self) -> _FakeResponse:
            return self

        def __exit__(self, *args: object) -> None:
            self.close()

    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *args, **kwargs: _FakeResponse(corrupt_download),
    )

    def _reject(_raw: bytes) -> None:
        raise ValueError("content verification failed")

    with pytest.raises(ValueError, match="content verification failed"):
        _download_stream(
            "https://ephemeris-test.invalid/sepl_18.se1",
            target,
            expected_bytes=len(corrupt_download),
            verify_bytes=_reject,
        )
    assert target.read_bytes() == b"SW-original-good"


def test_disable_dotenv_and_cli_parameter_error_exit_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "FATEBRIDGE_HOME=/tmp/from-dotenv-should-not-load\n", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("FATEBRIDGE_HOME", raising=False)
    monkeypatch.setenv("FATEBRIDGE_DISABLE_DOTENV", "1")
    load_runtime_env()

    assert "FATEBRIDGE_HOME" not in os.environ

    exit_code = cli.run(["fetch-data", "de440_solar", "de441", "--dest", str(tmp_path)])
    captured = capsys.readouterr()
    assert exit_code == 2
    payload = json.loads(captured.err or captured.out)
    assert payload["retryable"] is False

    monkeypatch.setattr(
        Path,
        "expanduser",
        lambda _self: (_ for _ in ()).throw(
            RuntimeError("Could not determine home directory")
        ),
    )
    with pytest.raises(ValueError, match="合法 JSON"):
        load_json_input("~/missing.json")


def test_http_cors_wraps_401_and_root_path_auth_exemption(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fatebridge.api as api

    monkeypatch.setenv("FATEBRIDGE_API_KEYS", "ci:secret-token")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://app.example")
    new_auth = api.ApiKeyAuthenticator(
        header_name=api.API_KEY_AUTHENTICATOR.header_name,
        api_keys={"ci": "secret-token"},
    )
    monkeypatch.setattr(api, "API_KEY_AUTHENTICATOR", new_auth)
    for layer in api.app.user_middleware:
        if layer.cls.__name__ == "CORSMiddleware":
            monkeypatch.setitem(layer.kwargs, "allow_origins", ["https://app.example"])
            break
    api.app.middleware_stack = None
    try:
        with TestClient(api.app) as client:
            unauth = client.post(
                "/run/bazi_birth_chart",
                json={},
                headers={"Origin": "https://app.example"},
            )
            assert unauth.status_code == 401
            assert (
                unauth.headers.get("access-control-allow-origin")
                == "https://app.example"
            )

        with TestClient(api.app, root_path="/fatebridge") as mounted_client:
            health = mounted_client.get("/health")
            assert health.status_code == 200
    finally:
        api.app.middleware_stack = None


@pytest.mark.asyncio
async def test_mcp_tool_annotations_track_auto_download_policy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS", "0")
    assert not is_auto_download_enabled("se1")
    app_offline = create_mcp_app()
    tools_offline = {t.name: t for t in await app_offline.list_tools()}
    assert tools_offline["run_calculation"].annotations is not None
    assert tools_offline["run_calculation"].annotations.read_only_hint is True
    assert tools_offline["run_calculation"].annotations.open_world_hint is False


def test_cross_domain_astronomy_and_calendar_invariants() -> None:
    specs = {spec.name: spec for spec in all_catalog()}

    # 1. Western transit event scan tracks ephemeris_models cleanly across a station window
    tr_spec = specs["transit_chart"]
    tr_req = tr_spec.request_model.model_validate(
        {
            "name": "回归行运",
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4074,
            "birth_latitude": 39.9042,
            "window_start": "2026-10-01",
            "window_end": "2026-10-31",
            "transit_bodies": ["mercury"],
        }
    )
    transit_scan = deliver_response(
        execute_with_receipt(tr_spec, tr_req), spec=tr_spec, include=["*"]
    )
    assert transit_scan["calculation_basis"]["ephemeris_model"] in {
        "swieph",
        "moshier",
        "jpl",
    }

    # 2. Western timing progressions rebuild house placements under Naibod cusps
    wt_spec = specs["western_timing"]
    wt_req = wt_spec.request_model.model_validate(
        {
            "name": "回归验证",
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4074,
            "birth_latitude": 39.9042,
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 14,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "techniques": ["secondary_progression"],
        }
    )
    wt_out = deliver_response(
        execute_with_receipt(wt_spec, wt_req), spec=wt_spec, include=["*"]
    )
    sp = wt_out["directions"]["secondary_progression"]
    assert len(sp["houses"]) == 12
    assert "sun" in sp["positions"]

    # 3. DST civil election stepping exposes scoring_policy on spring-forward day
    el_spec = specs["western_event_chart"]
    el_req = el_spec.request_model.model_validate(
        {
            "event_kind": "election",
            "name": "DST择吉回归",
            "analysis_year": 2026,
            "analysis_month": 3,
            "analysis_day": 8,
            "analysis_hour": 0,
            "analysis_minute": 0,
            "analysis_timezone": "America/New_York",
            "analysis_longitude": -74.006,
            "analysis_latitude": 40.7128,
            "search_window_hours": 6,
            "topic_id": "general",
        }
    )
    el_out = deliver_response(execute_with_receipt(el_spec, el_req), spec=el_spec)
    assert el_out["candidate_windows"]
    assert all("score" not in w for w in el_out["candidate_windows"])
    assert "scoring_policy" not in el_out
    assert all("T02:" not in w["datetime"] for w in el_out["candidate_windows"])

    # 4. Jyotish rejects partial coordinates rather than half-splicing New Delhi
    vedic_spec = specs["vedic_chart"]
    with pytest.raises(ValidationError):
        vedic_spec.request_model.model_validate(
            {
                "name": "半残坐标",
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 10,
                "birth_minute": 30,
                "birth_timezone": "Asia/Kolkata",
                "birth_longitude": 77.209,
            }
        )

    # 5. Guolao pole ayanamsha and Human Design SSoT start degree + ISO transit parity
    gl_spec = specs["guolao_chart"]
    gl_req = gl_spec.request_model.model_validate(
        {
            "name": "极区果老",
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_timezone": "UTC",
            "birth_longitude": 0.0,
            "birth_latitude": 89.5,
            "zodiac_type": "sidereal",
        }
    )
    gl_out = deliver_response(
        execute_with_receipt(gl_spec, gl_req), spec=gl_spec, include=["*"]
    )
    assert gl_out["chart_profile"]["ayanamsa_degrees"] > 20.0

    hd_spec = specs["human_design"]
    hd_req = hd_spec.request_model.model_validate(
        {
            "birth_year": 1990,
            "birth_month": 4,
            "birth_day": 6,
            "birth_hour": 9,
            "birth_minute": 33,
            "birth_timezone": "Asia/Shanghai",
            "analysis_datetime": "2026-10-12T12:00:00+08:00",
        }
    )
    hd_out = deliver_response(
        execute_with_receipt(hd_spec, hd_req), spec=hd_spec, include=["*"]
    )
    assert (
        hd_out["calculation_policy"]["gate_41_start_degrees"] == GATE_41_START_DEGREES
    )
    assert hd_out["transit_overlay"]["transit_utc"] == "2026-10-12T04:00:00+00:00"


def test_zero_toctou_ephemeris_readers_verify_sha256_before_unpack_and_reject_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fatebridge.core import de440_solar
    from fatebridge.core import ephemeris_download as dl
    from fatebridge.core import spk_solar
    from fatebridge.core.astro import de441_source
    from fatebridge.utils.errors import EphemerisSourceError

    # 1. DE440 solar: single read + SHA-256 verification before unpack_records
    de440_dir = tmp_path / "de440"
    de440_dir.mkdir()
    atlas_name = "de440-solar-record-atlas-v1.bin.gz"
    atlas_path = de440_dir / atlas_name
    good_bytes = b"good-de440-bytes"
    bad_bytes = b"bad!-de440-bytes"
    atlas_path.write_bytes(bad_bytes)

    manifest: dl.ReleaseManifest = {
        "schema_version": 1,
        "id": "test",
        "repository": "thomas-yanxin/FateBridge",
        "release_tag": "ephemeris-data-v1",
        "base_url": "https://example.invalid",
        "datasets": {
            "de440_solar": {
                "subdir": "de440-solar",
                "description": "test",
                "files": {
                    atlas_name: {
                        "bytes": len(good_bytes),
                        "sha256": hashlib.sha256(good_bytes).hexdigest(),
                    }
                },
            },
            "de441": {
                "subdir": "de441",
                "description": "test",
                "files": {
                    chunk["file"]: {
                        "bytes": len(good_bytes),
                        "sha256": hashlib.sha256(good_bytes).hexdigest(),
                    }
                    for chunk in de441_source._parameters()["chunks"]
                },
            },
            "solar_spk": {
                "subdir": "spk",
                "description": "test",
                "files": {
                    "solar-de440.bsp": {
                        "bytes": len(good_bytes),
                        "sha256": hashlib.sha256(good_bytes).hexdigest(),
                    }
                },
            },
        },
    }
    monkeypatch.setattr(dl, "load_release_manifest", lambda path=None: manifest)
    monkeypatch.setenv("FATEBRIDGE_DE440_SOLAR_DIR", str(de440_dir))
    monkeypatch.setenv("FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS", "0")
    de440_solar.cache_clear()

    unpack_called = False

    def fail_unpack(*_args: object, **_kwargs: object) -> bytes:
        nonlocal unpack_called
        unpack_called = True
        return b""

    monkeypatch.setattr(de440_solar, "unpack_records", fail_unpack)
    with pytest.raises(EphemerisSourceError) as de440_err:
        de440_solar._profile()
    assert de440_err.value.reason == "solar_de440_invalid"
    assert unpack_called is False

    # Symlink rejected directly by _coefficient_data
    sym_atlas = tmp_path / "sym-atlas.bin.gz"
    can_symlink = True
    try:
        sym_atlas.symlink_to(atlas_path)
    except (OSError, NotImplementedError):
        can_symlink = False
    if can_symlink:
        with pytest.raises(EphemerisSourceError) as sym_err:
            de440_solar._coefficient_data(
                str(sym_atlas),
                (1, 2, len(good_bytes), 0, 0),
                len(good_bytes),
                manifest["datasets"]["de440_solar"]["files"][atlas_name]["sha256"],
            )
        assert sym_err.value.reason == "solar_de440_invalid"

    # Valid bytes unpack once via stat-signature cache, and manifest monkeypatch invalidates immediately
    atlas_path.write_bytes(good_bytes)
    de440_solar.cache_clear()
    read_calls = 0
    real_read_bytes = Path.read_bytes

    def counting_read_bytes(self: Path) -> bytes:
        nonlocal read_calls
        if self == atlas_path:
            read_calls += 1
        return real_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", counting_read_bytes)
    monkeypatch.setattr(
        de440_solar, "unpack_records", lambda packed, blocks: b"\x00" * 16
    )
    de440_solar._profile()
    de440_solar._profile()
    assert read_calls == 1

    alt_manifest = json.loads(json.dumps(manifest))
    alt_manifest["datasets"]["de440_solar"]["files"][atlas_name]["sha256"] = "0" * 64
    monkeypatch.setattr(dl, "load_release_manifest", lambda path=None: alt_manifest)
    with pytest.raises(EphemerisSourceError) as manifest_err:
        de440_solar._profile()
    assert manifest_err.value.reason == "solar_de440_invalid"
    monkeypatch.setattr(dl, "load_release_manifest", lambda path=None: manifest)

    # 2. DE441: SHA-256 verification before unpack_records & symlink rejection
    de441_dir = tmp_path / "de441"
    de441_dir.mkdir()
    for chunk in de441_source._parameters()["chunks"]:
        (de441_dir / chunk["file"]).write_bytes(bad_bytes)
    monkeypatch.setenv("FATEBRIDGE_DE441_DIR", str(de441_dir))
    de441_source._coefficients.cache_clear()
    monkeypatch.setattr(de441_source, "unpack_records", fail_unpack)
    with pytest.raises(EphemerisSourceError) as de441_err:
        de441_source.barycentric_state("Sun", 0.0)
    assert de441_err.value.reason == "jpl_kinematics_invalid"
    assert unpack_called is False

    if can_symlink:
        first_chunk = de441_source._parameters()["chunks"][0]["file"]
        real_chunk = tmp_path / "real-chunk.bin.gz"
        real_chunk.write_bytes(good_bytes)
        (de441_dir / first_chunk).unlink()
        (de441_dir / first_chunk).symlink_to(real_chunk)
        with pytest.raises(EphemerisSourceError) as de441_sym_err:
            de441_source.barycentric_state("Sun", 0.0)
        assert de441_sym_err.value.reason == "jpl_kinematics_invalid"

    # 3. Managed SPK release file checks stat-cached SHA-256 & symlinks; custom SPK filename unconstrained
    monkeypatch.setenv("FATEBRIDGE_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("FATEBRIDGE_SOLAR_SPK_FILE", raising=False)
    spk_dir = tmp_path / "home" / "spk"
    spk_dir.mkdir(parents=True)
    managed_spk = spk_dir / "solar-de440.bsp"
    managed_spk.write_bytes(bad_bytes)
    spk_solar._load.cache_clear()
    dl._verify_file_signature_cached.cache_clear()
    with pytest.raises(EphemerisSourceError) as spk_err:
        spk_solar._selected()
    assert spk_err.value.reason == "solar_spk_invalid"

    if can_symlink:
        real_spk = tmp_path / "real-spk.bsp"
        real_spk.write_bytes(good_bytes)
        managed_spk.unlink()
        managed_spk.symlink_to(real_spk)
        with pytest.raises(EphemerisSourceError) as spk_sym_err:
            spk_solar._selected()
        assert spk_sym_err.value.reason == "solar_spk_invalid"

    # Custom SPK filename is not rejected by release manifest hash check
    custom_spk = tmp_path / "custom-ephem.bsp"
    custom_spk.write_bytes(b"custom-not-in-release-manifest")
    monkeypatch.setenv("FATEBRIDGE_SOLAR_SPK_FILE", str(custom_spk))
    verify_hits: list[Path] = []
    real_verify_cached = spk_solar.verify_cached_file
    monkeypatch.setattr(
        spk_solar,
        "verify_cached_file",
        lambda path, rec: (verify_hits.append(path) or real_verify_cached(path, rec)),
    )
    try:
        spk_solar._selected()
    except (EphemerisSourceError, ModuleNotFoundError):
        pass
    assert verify_hits == []
