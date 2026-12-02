"""Explicit Sun selection, with an optional DE441 archive fallback."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from fatebridge.core import de440_solar
from fatebridge.core.aa1996_solar import MODEL_ID as AA1996_MODEL_ID
from fatebridge.core.aa1996_solar import cache_key as aa1996_cache_key
from fatebridge.core.analytic_solar import MODEL_ID
from fatebridge.core.astro import de441_source
from fatebridge.core.de440_solar import EXTENDED_MODEL_ID
from fatebridge.core.de440_solar import MODEL_ID as DE440_MODEL_ID
from fatebridge.core.de440_solar import cache_key as de440_cache_key
from fatebridge.core.de441_solar import CACHE_IDENTITY
from fatebridge.core.de441_solar import MODEL_ID as DE441_MODEL_ID
from fatebridge.core.ephemeris_download import auto_download_policy_token
from fatebridge.core.ephemeris_runtime import ephemeris_generation, has_swiss_data_files
from fatebridge.core.jpl_ephemeris import configured_jpl_file
from fatebridge.core.spk_solar import MODEL_ID as SPK_MODEL_ID
from fatebridge.core.spk_solar import cache_key as spk_cache_key
from fatebridge.core.vsop2013_solar import MODEL_ID as VSOP2013_MODEL_ID
from fatebridge.core.vsop2013_solar import cache_key as vsop2013_cache_key
from fatebridge.utils.runtime import (
    get_de440_solar_dir,
    get_de441_dir,
    get_home_env_key,
    get_solar_term_model,
)

ENVIRONMENT_NAME = "FATEBRIDGE_SOLAR_TERM_MODEL"
MODES = frozenset(
    {"auto", "native", "swiss", "analytic", "spk", "de440", "aa1996", "vsop2013"}
)
VALIDATED_SOFTWARE_YEARS = (1800, 2200)
DE440_SOFTWARE_YEARS = (1700, 2300)
VSOP2013_SOFTWARE_YEARS = (1700, 2300)
FENGSHUI_APPROXIMATE_EPHEMERIS_MODEL = "fengshui_approximate_solar"
DOWNGRADED_EPHEMERIS_MODELS: frozenset[str] = frozenset(
    {
        "moshier",
        "mixed",
        MODEL_ID,
        # note (ephemeris): Bounded DE441 source coverage keeps the downgraded status.
        DE441_MODEL_ID,
        FENGSHUI_APPROXIMATE_EPHEMERIS_MODEL,
    }
)


def is_downgraded_ephemeris_model(model: str) -> bool:
    """Return True when the reported ephemeris model is approximate or bounded."""
    return model.strip().lower() in DOWNGRADED_EPHEMERIS_MODELS


def solar_model_policy() -> str:
    mode = get_solar_term_model()
    if mode not in MODES:
        raise ValueError(
            f"{ENVIRONMENT_NAME} must be auto, native, swiss, analytic, spk, de440, aa1996, or vsop2013"
        )
    return mode


def _home_env_key() -> tuple[str | None, str | None, str | None]:
    return get_home_env_key()


@lru_cache(maxsize=16)
def _cached_de440_auto_available(
    _ephe_gen: int,
    _de440_gen: int,
    _home_env: tuple[str | None, str | None, str | None],
    explicit_dir: str | None,
    _auto_download_token: tuple[bool | str | None, str | None],
) -> bool:
    return (
        de440_solar.atlas_available(allow_auto_download=True)
        or explicit_dir is not None
    )


def _de440_auto_available() -> bool:
    return _cached_de440_auto_available(
        ephemeris_generation(),
        de440_solar.cache_generation(),
        _home_env_key(),
        get_de440_solar_dir(),
        auto_download_policy_token(),
    )


def de440_selected(year: int) -> bool:
    mode = solar_model_policy()
    inside = DE440_SOFTWARE_YEARS[0] <= year <= DE440_SOFTWARE_YEARS[1]
    if mode == "de440" and not inside:
        raise ValueError("Explicit DE440 solar mode currently covers1700..2300")
    if not inside:
        return False
    if mode == "de440":
        return True
    if mode == "auto" and configured_jpl_file() is None:
        return _de440_auto_available()
    return False


def de440_profile_for_year(year: int | None = None) -> str:
    """Select a year-grid profile without resolving any coefficient bytes."""
    if (
        year is None
        or VALIDATED_SOFTWARE_YEARS[0] <= year <= VALIDATED_SOFTWARE_YEARS[1]
    ):
        return DE440_MODEL_ID
    if DE440_SOFTWARE_YEARS[0] <= year <= DE440_SOFTWARE_YEARS[1]:
        return EXTENDED_MODEL_ID
    raise ValueError("DE440 year-grid selection covers1700..2300")


def solar_context_input_years(year: int) -> tuple[int, int]:
    """Neighbor reuse follows the qualification of the selected input profile.

    This is a per-context scope, not the union of all public model ranges.
    Existing input profiles retain their established neighboring-year behavior.
    """
    mode = solar_model_policy()
    if mode == "vsop2013":
        return VSOP2013_SOFTWARE_YEARS
    if mode == "native":
        return (1, 9999)
    if not VALIDATED_SOFTWARE_YEARS[0] <= year <= VALIDATED_SOFTWARE_YEARS[
        1
    ] and de440_selected(year):
        return DE440_SOFTWARE_YEARS
    if mode == "auto" and not (
        VALIDATED_SOFTWARE_YEARS[0] <= year <= VALIDATED_SOFTWARE_YEARS[1]
    ):
        return (1, 9999)
    return VALIDATED_SOFTWARE_YEARS


@lru_cache(maxsize=16)
def _cached_de441_fallback_cache_token(
    _ephe_gen: int,
    _home_env: tuple[str | None, str | None, str | None],
    explicit_dir: str | None,
    _auto_download_token: tuple[bool | str | None, str | None],
) -> tuple[Any, ...]:
    resolved = de441_source.resolved_archive_dir(allow_auto_download=True)
    if resolved is not None and de441_source.coefficient_files_available():
        return (*CACHE_IDENTITY, str(resolved))
    if explicit_dir is not None:
        return (*CACHE_IDENTITY, "explicit_missing", str(resolved))
    return ("moshier_or_analytic", MODEL_ID)


def _de441_fallback_cache_token() -> tuple[Any, ...]:
    return _cached_de441_fallback_cache_token(
        ephemeris_generation(),
        _home_env_key(),
        get_de441_dir(),
        auto_download_policy_token(),
    )


def solar_year_cache_bucket(year: int) -> int:
    """Coarse year-range bucket within which solar_model_cache_key is invariant."""
    if VALIDATED_SOFTWARE_YEARS[0] <= year <= VALIDATED_SOFTWARE_YEARS[1]:
        return 0
    if DE440_SOFTWARE_YEARS[0] <= year <= DE440_SOFTWARE_YEARS[1]:
        return 1
    return 2


def solar_model_cache_key(*, year: int | None = None) -> tuple[Any, ...]:
    # Keys bind immutable packaged source identities or configured native data.
    # The selected calculation verifies the bytes it uses.
    mode = solar_model_policy()
    if (
        mode == "analytic"
        and year is not None
        and not VALIDATED_SOFTWARE_YEARS[0] <= year <= VALIDATED_SOFTWARE_YEARS[1]
    ):
        raise ValueError("Explicit analytic solar mode currently covers1800..2200")
    if mode in {"native", "swiss"}:
        if (
            mode == "swiss"
            and year is not None
            and not VALIDATED_SOFTWARE_YEARS[0] <= year <= VALIDATED_SOFTWARE_YEARS[1]
        ):
            raise ValueError("Explicit Swiss solar mode currently covers1800..2200")
        if mode == "swiss":
            return mode, "native_swiss_runtime"
        if configured_jpl_file() is not None:
            return mode, "native_strict_jpl"
        return mode, "native_swiss_runtime", *_de441_fallback_cache_token()
    if mode == "auto" and configured_jpl_file() is not None:
        return mode, "native_strict_jpl"
    if (
        mode == "auto"
        and has_swiss_data_files()
        and (
            year is None
            or VALIDATED_SOFTWARE_YEARS[0] <= year <= VALIDATED_SOFTWARE_YEARS[1]
        )
    ):
        return mode, "native_swiss_runtime"
    if year is not None and mode in {"auto", "de440"} and not de440_selected(year):
        # Use the native source policy outside the packaged year grid.
        # Explicit de440 has already rejected an out-of-range year above.
        return mode, "native_outside_packaged_years", *_de441_fallback_cache_token()
    if mode == "vsop2013":
        if (
            year is not None
            and not VSOP2013_SOFTWARE_YEARS[0] <= year <= VSOP2013_SOFTWARE_YEARS[1]
        ):
            raise ValueError("Explicit VSOP2013 solar mode currently covers1700..2300")
        return mode, VSOP2013_MODEL_ID, vsop2013_cache_key()
    if mode == "aa1996":
        if (
            year is not None
            and not VALIDATED_SOFTWARE_YEARS[0] <= year <= VALIDATED_SOFTWARE_YEARS[1]
        ):
            raise ValueError("Explicit AA1996 solar mode currently covers1800..2200")
        return mode, AA1996_MODEL_ID, aa1996_cache_key()
    if mode == "spk":
        return mode, SPK_MODEL_ID, spk_cache_key()
    if mode == "de440":
        selected = de440_profile_for_year(year)
        return (
            mode,
            selected,
            (
                de440_cache_key()
                if year is None or selected == de440_profile_for_year()
                else de440_cache_key(selected)
            ),
        )
    if mode == "auto":
        if _de440_auto_available():
            selected = de440_profile_for_year(year)
            return (
                mode,
                selected,
                (
                    de440_cache_key()
                    if year is None or selected == de440_profile_for_year()
                    else de440_cache_key(selected)
                ),
            )
        return mode, "native_de440_unavailable", *_de441_fallback_cache_token()
    return mode, MODEL_ID


def solar_model_environment_receipt(
    *, resolve_source: bool = True, observed_de440_models: list[str] | None = None
) -> dict[str, Any]:
    """Minimal solar model mode summary without prose walls."""
    mode = solar_model_policy()
    receipt: dict[str, Any] = {"mode": mode}
    if observed_de440_models:
        receipt["observed_model_ids"] = sorted(set(observed_de440_models))
    return receipt
