"""House-kernel failures and unavailable civil labels keep distinct contracts.

Inject at the actual ARMC kernel and civil-label owner. Physical source/clock
failures still propagate; an optional civil label may make hours unavailable.
"""

from __future__ import annotations

import pytest

import fatebridge.core.astro.runtime as astrology_core
from fatebridge.core.astro import classical
from fatebridge.core.astro.birth import build_astro_birth_info
from fatebridge.core.astro.chart import build_core_chart_payload
from fatebridge.core.astro.classical import _planetary_hours
from fatebridge.core.astro.julian_day import _civil_utc_julian_day

_requires_swe = pytest.mark.skipif(
    astrology_core.swe is None, reason="swisseph 不可用：运行时守卫测试需要 swe"
)

_NATAL = dict(
    name="守卫样例",
    birth_year=2000,
    birth_month=12,
    birth_day=10,
    birth_hour=9,
    birth_minute=55,
    birth_timezone="Asia/Shanghai",
    birth_longitude=120.4667,
    birth_latitude=32.5417,
)


@_requires_swe
def test_quadrant_house_swisseph_runtime_failure_fails_loud(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A runtime house-kernel failure for Placidus raises a clear ValueError.

    Not a raw swisseph error, and crucially NOT a silent degrade to
    equal-from-ascendant cusps mislabeled as Placidus.
    """
    monkeypatch.setattr(astrology_core, "SWE_RUNTIME_FAILURE_LOGGED", False)

    def _boom(*args, **kwargs):
        raise RuntimeError("swisseph houses_armc exploded")

    monkeypatch.setattr(astrology_core.swe, "houses_armc", _boom)
    info = build_astro_birth_info(**_NATAL)

    with pytest.raises(ValueError, match="placidus.*原生宫头.*RuntimeError") as caught:
        build_core_chart_payload(info, "chart", hsys="placidus")
    assert isinstance(caught.value.__cause__, RuntimeError)
    assert str(caught.value.__cause__) == "swisseph houses_armc exploded"


@_requires_swe
def test_planetary_hours_degrades_to_none_when_civil_conversion_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed UT1-to-civil conversion yields the documented unavailable value."""
    monkeypatch.setattr(astrology_core, "SWE_RUNTIME_FAILURE_LOGGED", False)
    info = build_astro_birth_info(**_NATAL)
    julian_day = _civil_utc_julian_day(info.utc_datetime)

    def _boom(*args, **kwargs):
        raise RuntimeError("civil conversion exploded")

    monkeypatch.setattr(classical, "utc_calendar_from_tt", _boom)

    result = _planetary_hours(
        julian_day, info.longitude, info.latitude, "Asia/Shanghai"
    )
    assert result is None


def test_utc_clock_and_inversion_invalidate_on_in_place_leap_table_mutation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In-place mutation of a leap_table dict or its entries list must not serve stale offsets."""
    from datetime import datetime, timezone

    from fatebridge.core.astro import utc_policy
    from fatebridge.core.astro.time_scales import utc_clock, utc_point_from_tt
    from fatebridge.utils.civil_time import utc_calendar

    dt = utc_calendar(datetime(2030, 1, 1, 0, 0, tzinfo=timezone.utc))
    tbl = {
        "bulletin": "T",
        "expires_at": "2040-01-01T00:00:00+00:00",
        "entries": [{"effective_date": "1972-01-01", "tai_minus_utc_seconds": 50}],
    }
    monkeypatch.setattr(utc_policy, "leap_table", lambda: tbl)
    c1 = utc_clock(dt)
    assert c1.tt is not None
    p1 = utc_point_from_tt(c1.tt)
    tbl["expires_at"] = "2020-01-01T00:00:00+00:00"
    tbl["entries"].append({"effective_date": "2025-01-01", "tai_minus_utc_seconds": 88})
    c2 = utc_clock(dt)
    assert c2.tt is not None
    assert c1.jd_tt != c2.jd_tt
    assert c2.future_leap_seconds_assumed_unchanged is True
    p2 = utc_point_from_tt(c1.tt)
    assert p1.day != p2.day
