"""Wave 2 first-principles regression tests: zero silent defaults, epistemic status/coverage, and symmetric birth_time_unknown."""

from __future__ import annotations

import pytest

import fatebridge
from fatebridge.core.astro.local_chart import build_local_astro_birth_info
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.places import resolve_coordinates


def test_wave2_zero_silent_defaults_and_tst_explicitness() -> None:
    # 1. mundane_ingress uses Europe/London for London (no +08:00 overwrite) and rejects omitted timezone
    ingress_ok = fatebridge.run(
        "western_event_chart",
        {
            "event_kind": "mundane_ingress",
            "ingress_term": "vernal_equinox",
            "analysis_year": 2026,
            "analysis_place": "London",
        },
    )
    assert "error_code" not in ingress_ok, ingress_ok
    assert ingress_ok["analysis_context"]["location"]["timezone"] == "Europe/London"

    ingress_no_tz = fatebridge.run(
        "western_event_chart",
        {
            "event_kind": "mundane_ingress",
            "ingress_term": "vernal_equinox",
            "analysis_year": 2026,
            "analysis_longitude": -0.1276,
            "analysis_latitude": 51.5072,
        },
    )
    assert "error_code" in ingress_no_tz, ingress_no_tz
    assert any(issue["code"] == "missing_timezone" for issue in ingress_no_tz["issues"])

    # 2. timezone_required_with_longitude across qimen, meihua, lunar_calendar_time, numerology, sanshi
    for tool_name, payload in [
        (
            "qimen",
            {
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
                "analysis_hour": 10,
                "analysis_longitude": 116.4,
                "use_true_solar_time": False,
            },
        ),
        (
            "meihua",
            {
                "mode": "time",
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
                "analysis_hour": 10,
                "analysis_longitude": 116.4,
                "use_true_solar_time": False,
            },
        ),
        (
            "lunar_calendar_time",
            {
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
                "analysis_hour": 10,
                "analysis_longitude": 116.4,
                "use_true_solar_time": False,
            },
        ),
        (
            "canping",
            {
                "birth_date": "1992-05-15",
                "birth_hour": 8,
                "gender": "male",
                "birth_longitude": 116.4,
                "use_true_solar_time": False,
            },
        ),
        (
            "sanshi_combined_chart",
            {
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
                "analysis_hour": 10,
                "analysis_longitude": 116.4,
                "use_true_solar_time": False,
            },
        ),
    ]:
        res = fatebridge.run(tool_name, payload)
        assert "error_code" in res, (tool_name, res)
        assert any(
            issue["code"] == "timezone_required_with_longitude"
            for issue in res["issues"]
        ), (tool_name, res)

    # 3. Explicit use_true_solar_time=True without longitude rejects across lunar_calendar_time, rectification, sanshi
    lct_tst = fatebridge.run(
        "lunar_calendar_time",
        {
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
            "analysis_hour": 10,
            "analysis_timezone": "Asia/Shanghai",
            "use_true_solar_time": True,
        },
    )
    assert "error_code" in lct_tst, lct_tst
    assert any(
        issue["code"] == "longitude_required_for_true_solar_time"
        for issue in lct_tst["issues"]
    )

    rect_tst = fatebridge.run(
        "birth_time_rectification",
        {
            "traditions": ["bazi"],
            "birth_date": "1992-05-15",
            "birth_timezone": "Asia/Shanghai",
            "use_true_solar_time": True,
            "gender": "male",
        },
    )
    assert "error_code" in rect_tst, rect_tst
    assert any(
        issue["code"] == "longitude_required_for_true_solar_time"
        for issue in rect_tst["issues"]
    )

    sanshi_tst = fatebridge.run(
        "sanshi_combined_chart",
        {
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
            "analysis_hour": 10,
            "analysis_timezone": "Asia/Shanghai",
            "use_true_solar_time": True,
        },
    )
    assert "error_code" in sanshi_tst, sanshi_tst
    assert any(issue["code"] == "missing_coordinates" for issue in sanshi_tst["issues"])

    # 4. resolve_coordinates no longer falls back to Shanghai; build_local_astro_birth_info rejects missing coords
    assert resolve_coordinates(lat=None, lon=None) == (None, None)
    with pytest.raises(ParameterError):
        build_local_astro_birth_info(
            date_text="2026-05-15",
            time_text="10:00",
            timezone_name="Asia/Shanghai",
            lat=None,
            lon=None,
        )


def test_wave2_epistemic_partial_status_and_coverage() -> None:
    # bazi_birth_chart unknown hour -> status="partial" + unavailable_fields
    bz = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "1992-05-15",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "gender": "male",
        },
    )
    assert bz["status"] == "partial"
    assert "hour_pillar" in bz["unavailable_fields"]

    # bazi_timing comprehensive & monthly unknown hour -> status="partial" + unavailable_fields
    for scope in ("comprehensive", "monthly", "daily"):
        bt = fatebridge.run(
            "bazi_timing",
            {
                "scope": scope,
                "birth_date": "1992-05-15",
                "birth_time_unknown": True,
                "birth_place": "北京",
                "gender": "male",
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
            },
        )
        assert bt["status"] == "partial", (scope, bt)
        assert bt["unavailable_fields"], (scope, bt)

    # bazi_timing gender="unknown" -> status="partial"
    bt_unk_gender = fatebridge.run(
        "bazi_timing",
        {
            "scope": "comprehensive",
            "birth_date": "1992-05-15",
            "birth_hour": 8,
            "birth_place": "北京",
            "gender": "unknown",
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
        },
    )
    assert bt_unk_gender["status"] == "partial"
    assert "dayun" in bt_unk_gender["unavailable_fields"]

    # ziwei_birth_chart & ziwei_timing gender="unknown" -> status="partial"
    zw_natal = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_date": "1992-05-15",
            "birth_hour": 8,
            "birth_place": "北京",
            "gender": "unknown",
        },
    )
    assert zw_natal["status"] == "partial"
    assert zw_natal["coverage"]["mode"] == "gender_unknown"
    assert "daxian_direction" in zw_natal["unavailable_fields"]

    zw_timing = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1992-05-15",
            "birth_hour": 8,
            "birth_place": "北京",
            "gender": "unknown",
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
        },
    )
    assert zw_timing["status"] == "partial"
    assert "scopes.decadal" in zw_timing["unavailable_fields"]

    # liuren yearly_timing birth_time_unknown -> status="partial" + unavailable_fields
    lr = fatebridge.run(
        "liuren",
        {
            "mode": "yearly_timing",
            "birth_date": "1992-05-15",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
            "analysis_hour": 10,
            "analysis_place": "北京",
        },
    )
    assert lr["status"] == "partial"
    assert "birth_hour" in lr["unavailable_fields"]

    # suzhan without coordinates -> status="partial" + unavailable_fields + coverage
    sz = fatebridge.run(
        "suzhan",
        {
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
            "analysis_timezone": "Asia/Shanghai",
        },
    )
    assert sz["status"] == "partial"
    assert "chart" in sz["unavailable_fields"]
    assert sz["coverage"]["coordinates_applied"] is False

    # astrology_chart, vedic_chart, human_design unknown hour without window still emit coverage
    for tool_name, extra in [
        ("astrology_chart", {}),
        ("vedic_chart", {}),
        ("human_design", {}),
    ]:
        out = fatebridge.run(
            tool_name,
            {
                "birth_date": "1992-05-15",
                "birth_time_unknown": True,
                "birth_place": "北京",
                **extra,
            },
        )
        assert out["status"] == "partial"
        assert out["coverage"]["mode"] == "birth_time_unknown"


def test_wave2_symmetric_birth_time_unknown_on_four_newly_enabled_tools() -> None:
    zt = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1992-05-15",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "gender": "male",
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
        },
    )
    assert "error_code" not in zt, zt
    assert zt["status"] == "partial"
    assert zt["coverage"]["mode"] == "birth_time_unknown"
    assert "birth_time_window" not in zt
    assert len(zt["candidates"]) >= 12

    vd = fatebridge.run(
        "vimshottari_dasha",
        {
            "birth_date": "1992-05-15",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
        },
    )
    assert "error_code" not in vd, vd
    assert vd["status"] == "partial"
    assert vd["coverage"]["mode"] == "birth_time_unknown"
    assert "birth_time_window" not in vd

    tr = fatebridge.run(
        "transit_chart",
        {
            "birth_date": "1992-05-15",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
        },
    )
    assert "error_code" not in tr, tr
    assert tr["status"] == "partial"
    assert tr["coverage"]["mode"] == "birth_time_unknown"
    assert "birth_time_window" not in tr
    assert "natal_angles" in tr["unavailable_fields"]

    # Host-date invariant (Los Angeles 1992-05-15 in PDT UTC-7 -> HKO UTC+8 crosses midnight!)
    sk_cross = fatebridge.run(
        "sukuyo_compatibility",
        {
            "person1_birth_date": "1992-05-15",
            "person1_birth_time_unknown": True,
            "person1_birth_timezone": "America/Los_Angeles",
            "person2_birth_date": "1993-08-20",
            "person2_birth_hour": 14,
            "person2_birth_timezone": "Asia/Shanghai",
        },
    )
    assert "error_code" not in sk_cross, sk_cross
    assert sk_cross["status"] == "partial"
    assert sk_cross["coverage"]["mode"] == "birth_time_unknown"
    assert sk_cross["coverage"]["persons"]["person1"]["host_date_invariant"] is False
    assert "person1.natal_su27" in sk_cross["unavailable_fields"]
    assert "birth_time_window" not in sk_cross

    # Host-date invariant complete case (both Asia/Shanghai)
    sk_inv = fatebridge.run(
        "sukuyo_compatibility",
        {
            "person1_birth_date": "1992-05-15",
            "person1_birth_time_unknown": True,
            "person1_birth_timezone": "Asia/Shanghai",
            "person2_birth_date": "1993-08-20",
            "person2_birth_hour": 14,
            "person2_birth_timezone": "Asia/Shanghai",
        },
    )
    assert "error_code" not in sk_inv, sk_inv
    assert sk_inv["status"] == "complete"
    assert sk_inv["coverage"]["mode"] == "birth_time_unknown"
    assert sk_inv["coverage"]["persons"]["person1"]["host_date_invariant"] is True
