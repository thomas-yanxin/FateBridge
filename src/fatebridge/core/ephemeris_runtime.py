"""Shared Swiss Ephemeris runtime helpers.

This module is the single import point for the optional swisseph dependency.
Centralising it lets FateBridge do two things consistently across every module
that touches the ephemeris (charts, almanac, predictive directions):

* Apply an operator-supplied data-file path in each calling thread via the
  SE_EPHE_PATH environment variable. Swiss Ephemeris silently falls back to
  its built-in Moshier analytical model when no .se1 data files are
  reachable; official files enable data-backed SWIEPH calculations. The
  underlying DE edition must be read from the active file headers.
* Translate a calc_ut return flag into the reported top-level model, and
  qualify required physical file contexts separately. A Swiss top-level flag
  can coexist with an analytical lunar dependency in the native library.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from threading import RLock, local
from typing import Any, Iterator

from fatebridge.core.astro_models import native_rotation_call
from fatebridge.core.batch_cache import get_active_batch_cache
from fatebridge.core.compressed_ephemeris import compressed_endpoint_call
from fatebridge.core.ephemeris_download import (
    ensure_swiss_ephemeris,
    is_auto_download_enabled,
)
from fatebridge.core.ephemeris_installation import (
    default_jpl_dir,
    ephemeris_path_fits,
    has_project_ephemeris_files,
    verified_user_ephemeris_dir,
)
from fatebridge.core.ephemeris_paths import (
    MAX_EPHEMERIS_PATH_BYTES,
    ephemeris_search_directories,
    ephemeris_search_path_fits,
)
from fatebridge.core.execution_context import (
    ephemeris_model_observation_scope,
    record_observed_ephemeris_model,
)
from fatebridge.core.jpl_ephemeris import (
    check_jpl_result,
    configured_jpl_file,
    prepare_jpl_call,
)
from fatebridge.utils.errors import EphemerisSourceError
from fatebridge.utils.runtime import (
    get_configured_fatebridge_home,
    get_home_env_key,
    get_jpl_file,
)

try:  # pragma: no cover - optional runtime dependency
    import swisseph as swe
except ImportError:  # pragma: no cover - exercised only in minimal installs
    swe = None  # type: ignore[assignment]

# Repo root that holds the optional ``ephe/`` data directory (gitignored .se1
# files, never redistributed, so they live outside the package). Module lives at
# ``<root>/src/fatebridge/core/ephemeris_runtime.py``, so the root is three
# parents up.
PROJECT_ROOT = Path(__file__).resolve().parents[3]
EPHEMERIS_LOCK = RLock()
_configured_path: str | None = None
_explicit_configured_path: bool = False
_auto_configured_snapshot: (
    tuple[tuple[str | None, str | None, str | None, str | None], str | None] | None
) = None
_EPHEMERIS_GENERATION: int = 0
THREAD_STATE = local()
# Some native builds share this path across threads. Keep both caches under
# the same lock; other builds still require each thread's own initialization.
_LAST_APPLIED_PATH: tuple[int, str | None] | None = None


def _record_observed_ephemeris_retflag(retflag: int) -> None:
    record_observed_ephemeris_model(ephemeris_model_from_retflag(retflag))


def ephemeris_generation() -> int:
    """Return the process-local ephemeris configuration/install generation."""
    return _EPHEMERIS_GENERATION


def bump_ephemeris_generation() -> int:
    """Increment the ephemeris generation when files or search paths change."""
    global _EPHEMERIS_GENERATION
    with EPHEMERIS_LOCK:
        _EPHEMERIS_GENERATION += 1
        return _EPHEMERIS_GENERATION


@lru_cache(maxsize=16)
def _cached_has_swiss_data_files(search_path: str | None, _generation: int) -> bool:
    if not search_path:
        return False
    for directory in ephemeris_search_directories(search_path):
        try:
            if directory.is_dir() and any(
                p.is_file() for p in directory.glob("sepl*.se1")
            ):
                return True
        except OSError:
            continue
    return False


def has_swiss_data_files() -> bool:
    """Check once per (search_path, generation) whether planetary .se1 files exist."""
    if swe is None:
        return False
    with EPHEMERIS_LOCK:
        _maybe_auto_download_swiss_ephemeris()
        return _cached_has_swiss_data_files(
            configured_ephemeris_path(), _EPHEMERIS_GENERATION
        )


@lru_cache(maxsize=32)
def _validated_ephemeris_path(path: str | None) -> str | None:
    if path and not ephemeris_search_path_fits(path):
        raise ValueError(
            "Swiss Ephemeris search path must contain no NUL and fit within "
            f"{MAX_EPHEMERIS_PATH_BYTES} encoded bytes; otherwise the library silently uses its default"
        )
    return path or None


def _default_jpl_ephe_dir() -> str | None:
    raw = get_jpl_file()
    if not raw or Path(raw).name != raw or raw in {".", ".."}:
        return None
    directory = default_jpl_dir()
    candidate = directory / raw
    if (
        ephemeris_path_fits(directory, filename=raw)
        and candidate.is_file()
        and not candidate.is_symlink()
    ):
        return str(directory)
    return None


def default_ephe_dir() -> str | None:
    """Prefer verified default FateBridge data directories, then repo ephe/.

    Precedence when SE_EPHE_PATH is unset:
    1. $FATEBRIDGE_HOME/jpl-de441 (or ~/.fatebridge/jpl-de441) when FATEBRIDGE_JPL_FILE is set and present.
    2. $FATEBRIDGE_HOME/ephe (or ~/.fatebridge/ephe) when verified .se1 files exist.
       When FATEBRIDGE_HOME is not explicitly set and <repo>/ephe also holds
       .se1 files, append <repo>/ephe so a minimal user cache does not shadow
       additional century blocks in the repo.
    3. <repo>/ephe when FATEBRIDGE_HOME is not explicitly set.
    """
    if (jpl_dir := _default_jpl_ephe_dir()) is not None:
        return jpl_dir
    user_dir = verified_user_ephemeris_dir()
    project_ephe = (
        PROJECT_ROOT / "ephe" if get_configured_fatebridge_home() is None else None
    )
    has_project = project_ephe is not None and has_project_ephemeris_files(project_ephe)
    if user_dir is not None:
        if (
            has_project
            and project_ephe is not None
            and Path(user_dir).resolve() != project_ephe.resolve()
        ):
            combined = f"{user_dir}{os.pathsep}{project_ephe}"
            if ephemeris_search_path_fits(combined):
                return combined
        return user_dir
    if has_project and project_ephe is not None:
        return str(project_ephe)
    return None


def _env_ephemeris_snapshot() -> tuple[str | None, str | None, str | None, str | None]:
    return (*get_home_env_key(), get_jpl_file())


def configured_ephemeris_path() -> str | None:
    """Return the selected path, including Swiss's nonempty environment override."""
    global _configured_path, _auto_configured_snapshot, _EPHEMERIS_GENERATION
    with EPHEMERIS_LOCK:
        if env_path := os.environ.get("SE_EPHE_PATH"):
            return _validated_ephemeris_path(env_path)
        if _explicit_configured_path:
            return _validated_ephemeris_path(_configured_path)
        env_snapshot = _env_ephemeris_snapshot()
        if _auto_configured_snapshot is not None:
            snap_env, snap_path = _auto_configured_snapshot
            if _configured_path != snap_path or snap_env == env_snapshot:
                return _validated_ephemeris_path(_configured_path)
        elif _configured_path is not None:
            return _validated_ephemeris_path(_configured_path)
        resolved = _validated_ephemeris_path(default_ephe_dir())
        if resolved != _configured_path:
            _EPHEMERIS_GENERATION += 1
        _configured_path = resolved
        _auto_configured_snapshot = (env_snapshot, resolved)
        return resolved


def effective_ephemeris_search_path() -> str | None:
    """Include the loaded library's compiled defaults when no path was selected.

    These defaults can include the current directory and optional auxiliary
    files even when physical bodies fall back to Moshier.
    """
    with EPHEMERIS_LOCK:
        return configured_ephemeris_path() or getattr(swe, "EPHE_PATH", None)


def configure_ephemeris_path(path: str | None = None) -> str | None:
    """Point Swiss Ephemeris at .se1 data files, if any can be located.

    Resolution order: nonempty SE_EPHE_PATH (the C library's override), then
    the explicit path argument, then a project-local ephe/ directory (see
    default_ephe_dir). Returns the path that was applied, or None
    when none was found (or swisseph is unavailable), in which case swisseph
    keeps using its built-in Moshier model.

    Some Swiss Ephemeris builds keep their C state in thread-local storage.
    Direct calls also initialise the path in their calling thread; configuring
    the importing thread alone is insufficient for a fresh REST worker.
    """
    global _configured_path, _explicit_configured_path, _auto_configured_snapshot, _LAST_APPLIED_PATH, _EPHEMERIS_GENERATION
    with EPHEMERIS_LOCK:
        _EPHEMERIS_GENERATION += 1
        if swe is None:
            return None
        env_se_ephe = os.environ.get("SE_EPHE_PATH")
        resolved = _validated_ephemeris_path(
            env_se_ephe or (path if path is not None else default_ephe_dir())
        )
        # Initialisation and reset also matter with no custom data directory.
        swe.set_ephe_path(resolved or "")
        signature = (id(swe), resolved)
        THREAD_STATE.signature = signature
        _LAST_APPLIED_PATH = signature
        _configured_path = resolved
        _explicit_configured_path = path is not None and not env_se_ephe
        _auto_configured_snapshot = (
            (_env_ephemeris_snapshot(), resolved)
            if (path is None and not env_se_ephe)
            else None
        )
        return resolved


@contextmanager
def lock_ephemeris_configuration() -> Iterator[None]:
    """Pin managed configuration without touching the caller's native state."""
    with EPHEMERIS_LOCK:
        yield


@contextmanager
def preserve_ephemeris_path(*, initialize_path: bool = True) -> Iterator[None]:
    """Isolate temporary native configuration changes from other calculations.

    Hold the same lock used by direct calls while native workers or catalogue
    readers change the Swiss Ephemeris path, and restore the selected path on
    both success and failure.
    """
    global _LAST_APPLIED_PATH
    with EPHEMERIS_LOCK:
        depth = getattr(THREAD_STATE, "preserve_depth", 0)
        THREAD_STATE.preserve_depth = depth + 1
        if initialize_path and swe is not None:
            _ensure_thread_ephemeris_path()
        try:
            yield
        finally:
            THREAD_STATE.preserve_depth = depth
            if swe is not None and (depth == 0 or not initialize_path):
                selected = configured_ephemeris_path()
                swe.set_ephe_path(selected or "")
                signature = (id(swe), selected)
                THREAD_STATE.signature = signature
                _LAST_APPLIED_PATH = signature


def _maybe_auto_download_swiss_ephemeris() -> str | None:
    global _configured_path, _auto_configured_snapshot, _LAST_APPLIED_PATH, _EPHEMERIS_GENERATION
    if (
        _configured_path is not None
        or _explicit_configured_path
        or swe is None
        or os.environ.get("SE_EPHE_PATH")
    ):
        return _configured_path
    if not is_auto_download_enabled("se1"):
        return None
    existing = default_ephe_dir()
    if existing is not None:
        resolved = _validated_ephemeris_path(existing)
    else:
        downloaded = ensure_swiss_ephemeris(auto_download=True)
        resolved = _validated_ephemeris_path(downloaded) if downloaded else None
    if resolved is not None:
        swe.set_ephe_path(resolved)
        signature = (id(swe), resolved)
        THREAD_STATE.signature = signature
        _LAST_APPLIED_PATH = signature
        _configured_path = resolved
        _auto_configured_snapshot = (_env_ephemeris_snapshot(), resolved)
        _EPHEMERIS_GENERATION += 1
    return resolved


def _ensure_thread_ephemeris_path() -> str | None:
    global _LAST_APPLIED_PATH, _EPHEMERIS_GENERATION
    _maybe_auto_download_swiss_ephemeris()
    selected = configured_ephemeris_path()
    signature = (id(swe), selected)
    if (
        getattr(THREAD_STATE, "signature", None) != signature
        or _LAST_APPLIED_PATH != signature
    ):
        swe.set_ephe_path(selected or "")
        THREAD_STATE.signature = signature
        if _LAST_APPLIED_PATH != signature:
            _EPHEMERIS_GENERATION += 1
        _LAST_APPLIED_PATH = signature
    return selected


def solcross_tt(
    target_longitude: float, jd_start_tt: float, flags: int
) -> tuple[float, int]:
    """Thread-safe swe.solcross(TT) returning (jd_tt, returned_sun_flags)."""
    with EPHEMERIS_LOCK:
        if swe is None:
            raise ModuleNotFoundError("swisseph is unavailable")
        _ensure_thread_ephemeris_path()
        jd_tt = float(swe.solcross(float(target_longitude), float(jd_start_tt), flags))
        _, retflags = swe.calc(jd_tt, swe.SUN, flags)
        _record_observed_ephemeris_retflag(int(retflags))
        return jd_tt, int(retflags)


def sidereal_ayanamsa_ex(sid_mode: int, jd_tt: float, flags: int) -> tuple[int, float]:
    """Atomically set sidereal mode and read ayanamsa under EPHEMERIS_LOCK."""
    with EPHEMERIS_LOCK:
        if swe is None:
            raise ModuleNotFoundError("swisseph is unavailable")
        _ensure_thread_ephemeris_path()
        swe.set_sid_mode(sid_mode, 0.0, 0.0)
        ayan_flag, ayanamsa_deg = swe.get_ayanamsa_ex(jd_tt, flags)
        return int(ayan_flag), float(ayanamsa_deg)


def _calc_for_rotation(tt: float, body: int, flags: int) -> Any:
    return ephemeris_call("calc", tt, body, flags)


def _native_invoke_ephemeris(
    native: Any, operation: str, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> Any:
    return native_rotation_call(
        native, operation, args, kwargs, calculate=_calc_for_rotation
    )


def ephemeris_call(operation: str, *args: Any, **kwargs: Any) -> Any:
    """Run a direct Swiss Ephemeris call outside third-party path changes."""
    with EPHEMERIS_LOCK:
        if swe is None:
            raise ModuleNotFoundError("swisseph is unavailable")
        active_cache = get_active_batch_cache()
        if active_cache is not None:
            cache_key = ("_ephe_runtime_state", _EPHEMERIS_GENERATION, id(swe))
            cached_state = active_cache.get(cache_key)
            if isinstance(cached_state, tuple) and len(cached_state) == 2:
                selected, jpl = cached_state
                signature = (id(swe), selected)
                if (
                    getattr(THREAD_STATE, "signature", None) != signature
                    or _LAST_APPLIED_PATH != signature
                ):
                    selected = _ensure_thread_ephemeris_path()
                    jpl = configured_jpl_file()
                    active_cache[
                        ("_ephe_runtime_state", _EPHEMERIS_GENERATION, id(swe))
                    ] = (
                        selected,
                        jpl,
                    )
            else:
                selected = _ensure_thread_ephemeris_path()
                jpl = configured_jpl_file()
                active_cache[
                    ("_ephe_runtime_state", _EPHEMERIS_GENERATION, id(swe))
                ] = (
                    selected,
                    jpl,
                )
        else:
            selected = _ensure_thread_ephemeris_path()
            jpl = configured_jpl_file()
        invoke = _native_invoke_ephemeris
        if jpl is None:
            result = compressed_endpoint_call(
                swe,
                operation,
                args,
                kwargs,
                invoke,
                configured_path=lambda: selected,
            )
            if (
                operation in {"calc", "calc_ut"}
                and isinstance(result, tuple)
                and len(result) == 2
                and isinstance(result[1], int)
            ):
                _record_observed_ephemeris_retflag(result[1])
            return result
        try:
            args, kwargs, strict_result = prepare_jpl_call(
                swe, jpl, operation, args, kwargs
            )
            result = invoke(swe, operation, args, kwargs)
        except EphemerisSourceError:
            raise
        except Exception as error:
            raise EphemerisSourceError("jpl_native_failed") from error
        if strict_result:
            check_jpl_result(swe, result, operation)
        if (
            operation in {"calc", "calc_ut"}
            and isinstance(result, tuple)
            and len(result) == 2
            and isinstance(result[1], int)
        ):
            _record_observed_ephemeris_retflag(result[1])
        return result


def ephemeris_model_from_retflag(retflag: int) -> str:
    """Map a swisseph.calc_ut return flag to the model that produced it.

    swisseph echoes its top-level ephemeris in the returned flag, which
    may differ from the one requested (e.g. FLG_SWIEPH requested but the data
    files are missing, so it quietly downgraded to Moshier). This alone does
    not identify every internal dependency: inspected sweplan() can use a
    Moshier Moon with a SWIEPH planet/Earth context. Managed physical calls
    separately qualify the required observed file windows. Possible values:

    * "swieph"  – Swiss Ephemeris compressed data files
    * "moshier" – built-in Moshier analytical model (no data files needed)
    * "jpl"     – JPL ephemeris data files
    * "error"   – swisseph reported a soft failure (retflag < 0)
    * "unknown" – flag set none of the recognised ephemeris bits
    * "unavailable" – swisseph itself is not installed
    """
    if swe is None:
        return "unavailable"
    if retflag < 0:
        return "error"
    if retflag & swe.FLG_MOSEPH:
        return "moshier"
    if retflag & swe.FLG_JPLEPH:
        return "jpl"
    if retflag & swe.FLG_SWIEPH:
        return "swieph"
    return "unknown"


def native_ephemeris_errors(
    swe_module: object = None,
) -> tuple[type[BaseException], ...]:
    """Return expected native/numerical failure classes without masking logic bugs."""
    target = swe if swe_module is None else swe_module
    swe_error = getattr(target, "Error", None)
    if isinstance(swe_error, type) and issubclass(swe_error, BaseException):
        return (swe_error, RuntimeError, OSError, OverflowError, ValueError)
    return (RuntimeError, OSError, OverflowError, ValueError)
