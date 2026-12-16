"""Geomagnetic (WMM2025 & IGRF-14) and directional/KongWang oracle tests."""

from __future__ import annotations

import math
import time

import pytest
from pydantic import ValidationError

from fatebridge.core.fengshui.directions import (
    MOUNTAINS_24,
    bearing_context,
    classify_facing_band,
    classify_fenjin_120,
    sitting_from_facing,
    sitting_support,
)
from fatebridge.core.fengshui.geomagnetic import (
    _select_model,
    _wmm_bundle,
    geomagnetic_reference,
)
from fatebridge.core.fengshui.models import DirectionsRequest, GeomagneticReference
from fatebridge.core.geomagnetic_field import wmm2025_field
from fatebridge.services.fengshui import calculate_directions
from tests.support.transports import AS_OF, rest_client


@pytest.mark.parametrize(
    "lat,lon,h,year,exp_d,exp_i,exp_h",
    [
        (40.5, -105.5, -1.0, 2027.0, 7.815, 66.354, 20594.3),
        (-72.0, 127.0, 10.0, 2025.0, -147.651, -83.093, 7674.5),
    ],
)
def test_wmm2025_noaa_official_checkpoints(
    lat: float,
    lon: float,
    h: float,
    year: float,
    exp_d: float,
    exp_i: float,
    exp_h: float,
) -> None:
    res = geomagnetic_reference(
        GeomagneticReference(
            model_id="wmm2025_v1",
            latitude=lat,
            longitude=lon,
            height_km_wgs84=h,
            decimal_year=year,
            evidence="NOAA WMM2025_TEST_VALUES.txt",
        )
    )
    field = res["field"]
    assert res["selected_model_id"] == "wmm2025_v1"
    assert abs(field["declination_degrees_east"] - exp_d) < 0.005
    assert abs(field["inclination_degrees_down"] - exp_i) < 0.005
    assert abs(field["horizontal_intensity_nt"] - exp_h) < 1.0


def test_wmm2025_strict_exclusive_2030_upper_bound() -> None:
    _, coeffs = _wmm_bundle()
    field = wmm2025_field(25.0, 17.0, 464.0, 2030.0, coeffs)
    assert abs(field.d - 2.779) < 0.005
    assert abs(field.i - 33.538) < 0.005
    assert abs(field.h - 26424.0) < 1.0

    with pytest.raises(ValidationError):
        GeomagneticReference(
            model_id="wmm2025_v1",
            latitude=25.0,
            longitude=17.0,
            height_km_wgs84=464.0,
            decimal_year=2030.0,
            evidence="Out of WMM2025 half-open range",
        )
    with pytest.raises(ValueError):
        _select_model("wmm2025_v1", 2030.0)


def test_igrf14_historical_and_auto_dispatch() -> None:
    # §6 #8(b): Shanghai 2008.5 -> D ≈ -5.3°
    sh = geomagnetic_reference(
        GeomagneticReference(
            latitude=31.2304,
            longitude=121.4737,
            height_km_wgs84=0.01,
            decimal_year=2008.5,
            evidence="Shanghai Period 8 house oracle",
        ),
        bearing_degrees=180.0,
        north_reference="magnetic",
    )
    assert sh["selected_model_id"] == "igrf14_v1"
    assert -5.6 < sh["field"]["declination_degrees_east"] < -5.0
    assert sh["conversion"]["status"] == "model_candidate"
    assert sh["conversion"]["candidate"]["north_reference"] == "true"

    # Boundary epochs 1900.0 and 2030.0 work cleanly via IGRF-14
    for yr in (1900.0, 1984.5, 2030.0):
        res = geomagnetic_reference(
            GeomagneticReference(
                model_id="igrf14_v1",
                latitude=39.9042,
                longitude=116.4074,
                height_km_wgs84=0.05,
                decimal_year=yr,
                evidence="IGRF-14 epoch boundary",
            )
        )
        assert res["selected_model_id"] == "igrf14_v1"
        assert math.isfinite(res["field"]["declination_degrees_east"])

    # Explicit wmm2025_v1 rejects pre-2025 epochs
    with pytest.raises(ValidationError):
        GeomagneticReference(
            model_id="wmm2025_v1",
            latitude=31.23,
            longitude=121.47,
            height_km_wgs84=0.01,
            decimal_year=2008.5,
            evidence="Out of WMM2025 range",
        )


@pytest.mark.parametrize(
    "requested_model,year,height,selected_model,reason",
    [
        ("auto", 2027.5, 0.0, "wmm2025_v1", None),
        ("wmm2025_v1", 2027.5, 100.0, "wmm2025_v1", "outside_wgs84_ellipsoid_surface"),
        ("auto", 2027.5, -1.0, "wmm2025_v1", "outside_wgs84_ellipsoid_surface"),
        ("igrf14_v1", 2027.5, 0.0, "igrf14_v1", "model_uncertainty_not_provided"),
        ("auto", 2008.5, 0.01, "igrf14_v1", "model_uncertainty_not_provided"),
    ],
)
def test_geomagnetic_uncertainty_applicability(
    monkeypatch: pytest.MonkeyPatch,
    requested_model: str,
    year: float,
    height: float,
    selected_model: str,
    reason: str | None,
) -> None:
    response = rest_client(monkeypatch).post(
        "/api/fengshui/directions",
        params={"as_of": AS_OF},
        json={
            "geomagnetic_reference": {
                "model_id": requested_model,
                "decimal_year": year,
                "height_km_wgs84": height,
                "latitude": 0.0,
                "longitude": 120.0,
            },
            "bearing_degrees": 180.0,
            "north_reference": "magnetic",
        },
    )
    assert response.status_code == 200
    result = response.json()["layers"]["directions"]["geomagnetic_reference"]
    assert result["selected_model_id"] == selected_model
    assert result["calculation_status"] == "complete"
    assert result["conversion"]["status"] == "model_candidate"
    assert result["conversion"]["candidate"]["north_reference"] == "true"
    assert result["conversion"]["candidate"]["bearing_degrees"] == pytest.approx(
        180.0 + result["field"]["declination_degrees_east"], abs=1e-12, rel=0.0
    )
    if reason is None:
        sigma = math.hypot(0.26, 5417.0 / 39702.0)
        assert result["uncertainty"] == {
            "status": "available",
            "unavailable_reason": None,
            "model_basis": "wmm2025_global_surface_error_formula",
            "interpretation": "one_sigma_at_wgs84_ellipsoid_surface_not_hard_bound",
            "declination_degrees": pytest.approx(sigma, abs=1e-7, rel=0.0),
        }
    else:
        assert result["uncertainty"] == {
            "status": "unavailable",
            "unavailable_reason": reason,
            "model_basis": None,
            "interpretation": None,
            "declination_degrees": None,
        }


def test_geomagnetic_pole_and_blackout_guard_and_speed() -> None:
    pole = geomagnetic_reference(
        GeomagneticReference(
            latitude=90.0,
            longitude=0.0,
            height_km_wgs84=0.0,
            decimal_year=2026.0,
            evidence="North geographic pole",
        ),
        bearing_degrees=180.0,
        north_reference="magnetic",
    )
    assert pole["heading_context"]["geographic_pole"] is True
    assert pole["conversion"]["status"] == "unavailable"
    assert pole["conversion"]["unavailable_reason"] == "geographic_pole"

    ref = GeomagneticReference(
        latitude=40.5,
        longitude=-105.5,
        height_km_wgs84=-1.0,
        decimal_year=2027.0,
        evidence="speed check",
    )
    geomagnetic_reference(ref)
    t0 = time.process_time()
    for _ in range(100):
        geomagnetic_reference(ref)
    per_call_ms = (time.process_time() - t0) * 1000 / 100
    assert per_call_ms < 1.0


@pytest.mark.parametrize(
    "degrees,expected_subband,expected_kongwang,expected_adj",
    [
        (180.0, "zhengxiang", None, None),
        (181.5, "zhengxiang", None, None),
        (182.0, "jianxiang_lower", None, "丁"),
        (264.0, "jianxiang_replacement", None, "庚"),
        (22.5, "jianxiang_replacement", "da_kongwang", "癸"),
        (67.5, "jianxiang_replacement", "da_kongwang", "寅"),
        (37.5, "jianxiang_replacement", "yinyang_chacuo", "丑"),
        (82.5, "jianxiang_replacement", "yinyang_chacuo", "甲"),
        (172.5, "jianxiang_replacement", "yinyang_chacuo", "丙"),
        (262.5, "jianxiang_replacement", "yinyang_chacuo", "庚"),
        (7.5, "jianxiang_lower", "xiao_kongwang", "子"),
        (185.0, "jianxiang_lower", None, "丁"),
        (64.5, "jianxiang_replacement", None, "甲"),
    ],
)
def test_kongwang_and_subband_classifier(
    degrees: float,
    expected_subband: str,
    expected_kongwang: str | None,
    expected_adj: str | None,
) -> None:
    band = classify_facing_band(degrees)
    assert band["facing_subband"] == expected_subband
    assert band["kongwang"] == expected_kongwang
    assert band["adjacent_mountain"] == expected_adj


def test_directions_service_and_interval_support() -> None:
    assert len(MOUNTAINS_24) == 24
    ctx = bearing_context(360.0, "magnetic")
    assert ctx["direction"] == "north" and ctx["mountain"] == "子"
    assert ctx["fenjin_120"]["ganzhi"] == "戊子"
    assert ctx["fenjin_120"]["classification"] == "guijia"
    assert ctx["fenjin_120"]["usable"] is False

    sit = sitting_from_facing(0.0, "magnetic")
    assert sit["direction"] == "south" and sit["mountain"] == "午"
    sit_182 = sitting_from_facing(182.0, "magnetic")
    assert sit_182["bearing_degrees"] == 2.0
    assert sit_182["direction"] == "north"
    assert sit_182["mountain"] == "子"
    assert sit_182["adjacent_mountain"] == "癸"

    sup = sitting_support(22.5, 1.0, "magnetic")
    assert {row["sitting_trigram"] for row in sup} == {"离", "坤"}

    res = calculate_directions(
        DirectionsRequest(bearing_degrees=22.5, north_reference="magnetic")
    )
    assert res["status"] == "complete"
    assert res["layers"]["directions"]["bearing"]["kongwang"] == "da_kongwang"
    assert res["layers"]["directions"]["bearing"]["fenjin_120"]["ganzhi"] == "乙丑"


def test_fenjin_120_all_120_divisions() -> None:
    slots = [classify_fenjin_120(i * 3.0 + 1.5) for i in range(120)]
    assert sum(1 for s in slots if s["usable"]) == 48
    assert sum(1 for s in slots if s["classification"] == "guijia") == 24
    assert sum(1 for s in slots if s["classification"] == "guxu") == 48
    assert all(s["stem"] in {"丙", "丁", "庚", "辛"} for s in slots if s["usable"])
    # 182° (午 +2°) -> 庚午 (xiang, usable=True); 177° (午 -3°) -> 丙午 (wang, usable=True)
    assert classify_fenjin_120(182.0)["ganzhi"] == "庚午"
    assert classify_fenjin_120(182.0)["usable"] is True
    assert classify_fenjin_120(177.0)["ganzhi"] == "丙午"
    assert classify_fenjin_120(177.0)["usable"] is True
