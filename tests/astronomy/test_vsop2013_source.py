"""Source and input failures must precede any optional native execution."""

import json
import platform
from pathlib import Path

import pytest

from fatebridge.core import vsop2013_solar as solar
from fatebridge.fetch_vsop2013 import source_profile
from fatebridge.utils.errors import EphemerisSourceError


def test_missing_manifest_is_a_nonretryable_source_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FATEBRIDGE_HOME", str(tmp_path))
    monkeypatch.delenv(solar.MANIFEST_ENV, raising=False)
    with pytest.raises(EphemerisSourceError) as caught:
        solar.solar_longitudes_tt([2451545.0])
    result = caught.value.as_result()
    assert result["status_code"] == 503 and result["retryable"] is False
    assert result["issues"][0]["code"] == "solar_vsop2013_unavailable"


@pytest.mark.parametrize(
    "value",
    [True, "2451545", float("nan"), float("inf"), 10**1000],
    ids=["bool", "string", "nan", "inf", "huge_int"],
)
def test_invalid_epoch_precedes_native_loading(
    value, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        solar, "_selected", lambda: pytest.fail("invalid epoch reached C")
    )
    with pytest.raises(ValueError, match="finite numeric"):
        solar.solar_longitudes_tt([value])


@pytest.mark.parametrize(
    "args",
    [
        (True, 2451545.0, 2451555.0),
        (285.0, 0.0, float("nan")),
        (285.0, 2451555.0, 2451545.0),
        (285.0, 1.0, 1.0),
    ],
)
def test_invalid_bracket_precedes_native_loading(
    args, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        solar, "_selected", lambda: pytest.fail("invalid bracket reached C")
    )
    with pytest.raises(ValueError, match="finite target and increasing"):
        solar.longitude_crossing_tt(*args)


def _manifest():
    profile = source_profile()
    return dict(
        model_id=profile["model_id"],
        version=profile["version"],
        abi_version=1,
        system=platform.system(),
        machine=platform.machine(),
        binary="unread-library.so",
    )


@pytest.mark.parametrize(
    "fault",
    [
        {"abi_version": True},
        {"model_id": "moshier"},
        {"binary": "../outside.so"},
        {"binary": "/absolute.so"},
    ],
)
def test_wrong_model_or_path_cannot_load_a_library(
    fault, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = {**_manifest(), **fault}
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data))
    monkeypatch.setenv(solar.MANIFEST_ENV, str(path))
    monkeypatch.setattr(
        solar.ctypes, "CDLL", lambda *a, **k: pytest.fail("invalid source loaded")
    )
    with pytest.raises(EphemerisSourceError) as caught:
        solar._Source(path, solar._signature(path))
    assert caught.value.reason == "solar_vsop2013_invalid"


def test_duplicate_manifest_key_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    path.write_text('{"abi_version":1,"abi_version":1}')
    with pytest.raises(EphemerisSourceError) as caught:
        solar._Source(path, solar._signature(path))
    assert caught.value.reason == "solar_vsop2013_invalid"


def test_missing_binary_is_rejected_before_dlopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "manifest.json"
    data = _manifest()
    path.write_text(json.dumps(data))
    monkeypatch.setenv(solar.MANIFEST_ENV, str(path))
    monkeypatch.setattr(
        solar.ctypes, "CDLL", lambda *a, **k: pytest.fail("missing image loaded")
    )
    with pytest.raises(EphemerisSourceError) as caught:
        solar._Source(path, solar._signature(path))
    assert caught.value.reason == "solar_vsop2013_invalid"


@pytest.mark.parametrize(
    "reason",
    [
        "solar_vsop2013_unavailable",
        "solar_vsop2013_invalid",
        "solar_vsop2013_changed",
        "solar_vsop2013_range",
        "solar_vsop2013_calculation",
    ],
)
def test_new_consistency_errors_keep_the_shared_503_contract(reason: str) -> None:
    error = EphemerisSourceError(reason).as_result()
    assert error["error_code"] == "ephemeris_source_inconsistent"
    assert error["status_code"] == 503 and error["retryable"] is False


def test_vsop2013_aa1996_and_de441_default_paths_and_overrides(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from fatebridge import fetch_aa1996, fetch_vsop2013
    from fatebridge.core import aa1996_solar
    from fatebridge.core.astro import de441_source

    monkeypatch.delenv("FATEBRIDGE_HOME", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert fetch_vsop2013.default_output() == tmp_path / ".fatebridge/vsop2013"
    assert fetch_aa1996.default_output() == tmp_path / ".fatebridge/aa1996"

    custom_home = tmp_path / "fb-home"
    monkeypatch.setenv("FATEBRIDGE_HOME", str(custom_home))
    assert fetch_vsop2013.default_output() == custom_home / "vsop2013"
    assert fetch_aa1996.default_output() == custom_home / "aa1996"

    built_outputs: list[tuple[str, Path | None]] = []
    monkeypatch.setattr(
        fetch_vsop2013,
        "build",
        lambda output=None, **kwargs: built_outputs.append(("vsop2013", output))
        or {"ok": "vsop"},
    )
    monkeypatch.setattr(
        fetch_aa1996,
        "build",
        lambda output=None, **kwargs: built_outputs.append(("aa1996", output))
        or {"ok": "aa"},
    )
    fetch_vsop2013.main([])
    fetch_aa1996.main([])
    assert built_outputs == [("vsop2013", None), ("aa1996", None)]

    # Unset manifest env vars resolve to $FATEBRIDGE_HOME/<model>/manifest.json,
    # and explicit env vars override that default.
    monkeypatch.delenv(solar.MANIFEST_ENV, raising=False)
    monkeypatch.delenv(aa1996_solar.MANIFEST_ENV, raising=False)
    default_vsop_manifest = custom_home / "vsop2013/manifest.json"
    default_vsop_manifest.parent.mkdir(parents=True)
    default_vsop_manifest.write_text(json.dumps(_manifest()))
    monkeypatch.setattr(
        solar.ctypes, "CDLL", lambda *a, **k: pytest.fail("manifest checked")
    )
    with pytest.raises(EphemerisSourceError) as vsop_err:
        solar._selected()
    assert vsop_err.value.reason == "solar_vsop2013_invalid"

    default_aa_manifest = custom_home / "aa1996/manifest.json"
    default_aa_manifest.parent.mkdir(parents=True)
    default_aa_manifest.write_text('{"abi_version": 1}')
    monkeypatch.setattr(
        aa1996_solar.ctypes, "CDLL", lambda *a, **k: pytest.fail("manifest checked")
    )
    with pytest.raises(EphemerisSourceError) as aa_err:
        aa1996_solar._selected()
    assert aa_err.value.reason == "solar_aa1996_invalid"

    explicit_vsop = tmp_path / "explicit-vsop/manifest.json"
    monkeypatch.setenv(solar.MANIFEST_ENV, str(explicit_vsop))
    with pytest.raises(EphemerisSourceError) as missing_override:
        solar._selected()
    assert missing_override.value.reason == "solar_vsop2013_unavailable"

    # DE441 auto-discovers complete chunks in $FATEBRIDGE_HOME/de441, ignores an
    # absent default dir, and rejects an explicitly configured missing dir.
    monkeypatch.delenv("FATEBRIDGE_DE441_DIR", raising=False)
    assert de441_source.resolved_archive_dir() is None
    assert not de441_source.de441_dir_explicitly_configured()

    de441_dir = custom_home / "de441"
    de441_dir.mkdir(parents=True)
    for chunk in de441_source._parameters()["chunks"]:
        (de441_dir / chunk["file"]).write_bytes(b"stub")
    assert de441_source.resolved_archive_dir() == de441_dir
    assert de441_source.coefficient_files_available() is True

    empty_explicit = tmp_path / "empty-de441"
    empty_explicit.mkdir()
    monkeypatch.setenv("FATEBRIDGE_DE441_DIR", str(empty_explicit))
    assert de441_source.resolved_archive_dir() == empty_explicit
    assert de441_source.de441_dir_explicitly_configured() is True
    assert de441_source.coefficient_files_available() is False
