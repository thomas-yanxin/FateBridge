"""Model-specific tests restore the real native path and derived caches."""

import os
from contextlib import nullcontext

import pytest

from fatebridge.core import de440_solar
from fatebridge.core import ephemeris_runtime as runtime
from fatebridge.core.almanac import get_solar_terms_for_year
from fatebridge.core.qimen.calendar import build_zhirun_schedule as cached
from fatebridge.utils.errors import EphemerisSourceError
from tests.support.ephemeris_context import empty_ephemeris_path


@pytest.mark.parametrize("caller_policy", [None, "analytic"])
@pytest.mark.parametrize("fail", [False, True])
def test_moshier_model_and_caller_state_are_isolated(
    monkeypatch: pytest.MonkeyPatch, caller_policy: str | None, fail: bool
) -> None:
    swe = pytest.importorskip("swisseph")
    if caller_policy is None:
        monkeypatch.delenv("FATEBRIDGE_SOLAR_TERM_MODEL", raising=False)
    else:
        monkeypatch.setenv("FATEBRIDGE_SOLAR_TERM_MODEL", caller_policy)
    previous_path = runtime.configured_ephemeris_path()
    previous_configured = runtime._configured_path
    previous_env = os.environ.get("SE_EPHE_PATH")
    # Synthetic ordinal operands populate only the cache. They are not solar
    # term dates, a real chart, or an expected ju/astronomical reference.
    cache_operands = ((1, "甲子"), 196, 365)
    cached(*cache_operands)
    assert cached.cache_info().currsize > 0
    with (
        pytest.raises(RuntimeError, match="fixture failure") if fail else nullcontext()
    ):
        with empty_ephemeris_path():
            assert cached.cache_info().currsize == 0
            _, flags = runtime.ephemeris_call(
                "calc_ut", 2451545.0, swe.SUN, swe.FLG_SWIEPH
            )
            assert runtime.ephemeris_model_from_retflag(flags) == "moshier"
            get_solar_terms_for_year(2026)
            cached(*cache_operands)
            if fail:
                raise RuntimeError("fixture failure")
            else:
                pass
    assert runtime.configured_ephemeris_path() == previous_path
    assert runtime._configured_path == previous_configured
    assert os.environ.get("SE_EPHE_PATH") == previous_env
    assert os.environ.get("FATEBRIDGE_SOLAR_TERM_MODEL") == caller_policy
    assert get_solar_terms_for_year.cache_info().currsize == 0
    assert cached.cache_info().currsize == 0


def test_empty_path_uses_moshier_and_de440_without_de441_chunks(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    swe = pytest.importorskip("swisseph")
    previous_model = os.environ.get("FATEBRIDGE_SOLAR_TERM_MODEL")
    monkeypatch.delenv("FATEBRIDGE_JPL_FILE", raising=False)
    monkeypatch.delenv("FATEBRIDGE_DE440_SOLAR_DIR", raising=False)
    monkeypatch.delenv("FATEBRIDGE_DE441_DIR", raising=False)
    monkeypatch.delenv("FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS", raising=False)
    with empty_ephemeris_path():
        _, flags = runtime.ephemeris_call(
            "calc", 2451545.0, swe.SUN, swe.FLG_SWIEPH | swe.FLG_SPEED
        )
        terms = get_solar_terms_for_year(2026, "UTC")
        assert runtime.ephemeris_model_from_retflag(flags) == "moshier"
        assert {term.resolution_provider for term in terms} == {"swisseph"}
        assert {term.ephemeris_model for term in terms} == {"moshier"}

        with monkeypatch.context() as inner:
            inner.setenv("FATEBRIDGE_SOLAR_TERM_MODEL", "auto")
            auto_terms = get_solar_terms_for_year(2026, "UTC")
            if de440_solar.atlas_available():
                assert {term.resolution_provider for term in auto_terms} == {
                    "jpl_de440"
                }
                assert {term.ephemeris_model for term in auto_terms} == {
                    de440_solar.MODEL_ID
                }
            else:
                assert {term.resolution_provider for term in auto_terms} == {"swisseph"}
                assert {term.ephemeris_model for term in auto_terms} == {"moshier"}

            inner.setenv("FATEBRIDGE_SOLAR_TERM_MODEL", "de440")
            inner.setenv("FATEBRIDGE_DE440_SOLAR_DIR", str(tmp_path))
            with pytest.raises(EphemerisSourceError) as de440_err:
                get_solar_terms_for_year(2026, "UTC")
            assert de440_err.value.reason == "solar_de440_missing"

            inner.setenv("FATEBRIDGE_SOLAR_TERM_MODEL", "native")
            inner.setenv("FATEBRIDGE_DE441_DIR", str(tmp_path))
            with pytest.raises(EphemerisSourceError, match="DE441"):
                get_solar_terms_for_year(2026, "UTC")

    assert os.environ.get("FATEBRIDGE_SOLAR_TERM_MODEL") == previous_model
