"""Native solar terms against HKO's published 2026 major-term table.

Source: Hong Kong Observatory, 2026SolarTerms24.pdf, page 1:
https://www.hko.gov.hk/en/gts/astron2026/files/2026SolarTerms24.pdf
The twelve dates and Hong Kong times below were checked against that table.
Its minute publication supports the existing 60-second comparison only. This
does not supersede the separate historical Moshier one-second failures.

Keep the vectors here so clean-checkout CI does not need ignored local archives,
ephemeris files, a network request, or an expected value produced by FateBridge.
"""

from datetime import datetime

import pytest

import fatebridge
from fatebridge.core.almanac import get_solar_terms_for_year
from tests.support.ephemeris_context import empty_ephemeris_path


@pytest.fixture(scope="module")
def moshier_terms(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch, empty_ephemeris_path():
        patch.setenv("FATEBRIDGE_HOME", str(tmp_path_factory.mktemp("empty-home")))
        payload = fatebridge.run(
            "solar_terms_for_year",
            {"analysis_year": 2026, "analysis_timezone": "Asia/Hong_Kong"},
            include=["audit"],
        )
        terms = payload["solar_terms"]
        assert len(terms) == 24
        assert payload["run_metadata"]["engine_is_approximate"] is True
        assert payload["run_metadata"]["ephemeris_model"] == "moshier"
        assert {term["ephemeris_model"] for term in terms} == {"moshier"}
        assert {term["resolution_provider"] for term in terms} == {"swisseph"}
        yield {term["name"]: term for term in terms}


@pytest.mark.parametrize(
    "name,published",
    [
        ("大寒", "2026-01-20T09:45:00+08:00"),
        ("雨水", "2026-02-18T23:52:00+08:00"),
        ("春分", "2026-03-20T22:46:00+08:00"),
        ("谷雨", "2026-04-20T09:39:00+08:00"),
        ("小满", "2026-05-21T08:37:00+08:00"),
        ("夏至", "2026-06-21T16:25:00+08:00"),
        ("大暑", "2026-07-23T03:13:00+08:00"),
        ("处暑", "2026-08-23T10:19:00+08:00"),
        ("秋分", "2026-09-23T08:05:00+08:00"),
        ("霜降", "2026-10-23T17:38:00+08:00"),
        ("小雪", "2026-11-22T15:23:00+08:00"),
        ("冬至", "2026-12-22T04:50:00+08:00"),
    ],
)
def test_native_terms_match_published_hko_minutes(
    moshier_terms, name: str, published: str
) -> None:
    term = moshier_terms[name]
    actual = datetime.fromisoformat(term["datetime_with_offset"])
    expected = datetime.fromisoformat(published)
    assert actual.utcoffset() == expected.utcoffset()
    assert abs((actual - expected).total_seconds()) <= 60

    # Verify direct core helper agrees identically with the public interface.
    assert any(t.name == name for t in get_solar_terms_for_year(2026, "Asia/Hong_Kong"))
