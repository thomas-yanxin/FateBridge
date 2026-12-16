"""Shared Swiss Ephemeris availability and one-time failure diagnostics."""

from __future__ import annotations

import logging
from threading import Lock

from fatebridge.core.ephemeris_runtime import ephemeris_call as ephemeris_call
from fatebridge.core.ephemeris_runtime import (
    ephemeris_model_from_retflag as ephemeris_model_from_retflag,
)
from fatebridge.core.ephemeris_runtime import (
    native_ephemeris_errors as _native_ephemeris_errors,
)
from fatebridge.core.ephemeris_runtime import (
    preserve_ephemeris_path as preserve_ephemeris_path,
)
from fatebridge.core.ephemeris_runtime import (
    sidereal_ayanamsa_ex as sidereal_ayanamsa_ex,
)
from fatebridge.core.ephemeris_runtime import swe as swe

logger = logging.getLogger(__name__)


def native_ephemeris_errors() -> tuple[type[BaseException], ...]:
    return _native_ephemeris_errors(swe)


# Log the first swisseph runtime failure so operators notice a broken ephemeris
# install instead of silently degrading to the approximation engine. Further
# failures are suppressed to avoid flooding the logs.
_SWE_LOG_LOCK = Lock()
SWE_RUNTIME_FAILURE_LOGGED = False


def _log_swe_runtime_failure(call: str, error: BaseException) -> None:
    global SWE_RUNTIME_FAILURE_LOGGED
    with _SWE_LOG_LOCK:
        if SWE_RUNTIME_FAILURE_LOGGED:
            return
        SWE_RUNTIME_FAILURE_LOGGED = True
    logger.warning(
        f"Swiss Ephemeris {call} raised {type(error).__name__}; inspect calculation provenance "
        "or error for the outcome. Subsequent failures will be suppressed."
    )
