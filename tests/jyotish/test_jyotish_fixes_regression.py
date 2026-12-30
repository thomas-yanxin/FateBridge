"""Regression tests for Jyotish calculations (Gulika, Shadbala, Dasha, Panchanga, Yogas, Vargas)."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

import fatebridge
from fatebridge.core.astro import runtime
from fatebridge.core.astro.birth import build_astro_birth_info
from fatebridge.core.jyotish.dasha import ashtottari_dasha, chara_dasha, nakshatra
from fatebridge.core.jyotish.ephemeris import positions
from fatebridge.core.jyotish.panchanga import compute_panchanga, fast_solar_context
from fatebridge.core.jyotish.shadbala import (
    PLANETS,
    compute_kala_and_cheshta,
    compute_sthana_bala,
)
from fatebridge.core.jyotish.vargas import GRAHAS, _d1_physical_state, varga_sign
from fatebridge.core.jyotish.yogas import evaluate_yogas, upagrahas_and_special_lagnas
from fatebridge.services.jyotish import calculate_vedic_chart, calculate_vimshottari


def test_gulika_uses_birth_coordinates_and_sidereal_mode() -> None:
    delhi = calculate_vedic_chart(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_minute=30,
        birth_timezone="+05:30",
        birth_longitude=77.2090,
        birth_latitude=28.6139,
    )
    gulika = delhi["upagrahas"]["gulika"]
    assert gulika["sign"] == "leo"
    assert 120.0 < gulika["longitude"] < 126.0

    delhi_kp = calculate_vedic_chart(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_minute=30,
        birth_timezone="+05:30",
        birth_longitude=77.2090,
        birth_latitude=28.6139,
        ayanamsa="kp",
    )
    assert delhi_kp["upagrahas"]["gulika"]["longitude"] != pytest.approx(
        gulika["longitude"], abs=1e-3
    )


def test_shadbala_moon_paksha_continuous_and_no_double_doubling() -> None:
    birth = build_astro_birth_info(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_minute=30,
        birth_timezone="+05:30",
        birth_longitude=77.2090,
        birth_latitude=28.6139,
    )
    raw = positions(birth)
    solar_ctx = {"day_lord": "sun", "hora_lord": "sun", "tribhaga_lord": "sun"}

    def _run_elong(elong: float) -> tuple[float, float, float, float]:
        mod_raw = {
            **raw,
            "longitudes": {
                **raw["longitudes"],
                "sun": 15.0,
                "moon": (15.0 + elong) % 360.0,
            },
        }
        sthana = compute_sthana_bala(mod_raw["longitudes"], mod_raw["ascendant"])
        kala, cheshta, _ = compute_kala_and_cheshta(
            mod_raw, solar_ctx, sthana, dict.fromkeys(PLANETS, 30.0), birth.longitude
        )
        return (
            kala["components"]["paksha_bala"]["moon"],
            cheshta["summary"]["moon"],
            kala["components"]["ayana_bala"]["sun"],
            cheshta["summary"]["sun"],
        )

    m_p_wax, m_c_wax, s_a, s_c = _run_elong(179.99)
    m_p_full, m_c_full, _, _ = _run_elong(180.0)
    m_p_wan, m_c_wan, _, _ = _run_elong(180.01)
    assert m_p_wax == pytest.approx(59.9967, abs=1e-3)
    assert m_p_full == pytest.approx(60.0, abs=1e-4)
    assert m_p_wan == pytest.approx(59.9967, abs=1e-3)
    assert m_c_full == pytest.approx(60.0, abs=1e-4)
    assert m_p_full + m_c_full == pytest.approx(120.0, abs=1e-4)

    m_p_new1, _, _, _ = _run_elong(0.01)
    m_p_new2, _, _, _ = _run_elong(359.99)
    assert m_p_new1 == pytest.approx(m_p_new2, abs=1e-4)
    assert m_p_new1 < 0.01

    assert 0.0 <= s_a <= 60.0
    assert 0.0 <= s_c <= 60.0
    assert s_a == pytest.approx(s_c, abs=1e-4)
    assert s_a + s_c <= 120.0


def test_sthana_bala_d1_moolatrikona_bounds_and_varga_own_sign() -> None:
    base = {p: 0.0 for p in PLANETS}
    assert varga_sign(130.0, 1) == varga_sign(145.0, 1) == 4
    m_exalt_only = compute_sthana_bala({**base, "moon": 32.0}, 0.0)["moon"][
        "saptavargaja_bala"
    ]
    m_moola = compute_sthana_bala({**base, "moon": 45.0}, 0.0)["moon"][
        "saptavargaja_bala"
    ]
    assert m_moola > m_exalt_only

    sun_121 = compute_sthana_bala({**base, "sun": 121.0}, 0.0)["sun"][
        "saptavargaja_bala"
    ]
    assert sun_121 == pytest.approx(45.0 + 4 * 30.0 + 2 * 10.0, abs=1e-4)
    sun_140_5_d1_only_diff = compute_sthana_bala(
        {**base, "sun": 140.5}, 0.0, saptavargaja_profile="raman_30"
    )["sun"]["saptavargaja_bala"]
    sun_121_raman = compute_sthana_bala(
        {**base, "sun": 121.0}, 0.0, saptavargaja_profile="raman_30"
    )["sun"]["saptavargaja_bala"]
    assert sun_121_raman == pytest.approx(45.0 + 4 * 30.0 + 2 * 7.5, abs=1e-4)
    assert sun_140_5_d1_only_diff < sun_121_raman


def test_mercury_virgo_degree_zones() -> None:
    assert _d1_physical_state("mercury", 160.0, 0.0, 1.0)["degree_zone"] == "exalted"
    assert (
        _d1_physical_state("mercury", 167.0, 0.0, 1.0)["degree_zone"] == "moolatrikona"
    )
    assert _d1_physical_state("mercury", 175.0, 0.0, 1.0)["degree_zone"] == "own_sign"


def test_vedic_and_vimshottari_birth_time_uncertainty_wired() -> None:
    payload = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 14,
        "birth_minute": 30,
        "birth_timezone": "+05:30",
        "birth_longitude": 77.2090,
        "birth_latitude": 28.6139,
    }
    vc = fatebridge.run(
        "vedic_chart", {**payload, "birth_time_uncertainty_minutes": 10}, format="json"
    )
    assert vc["birth_time_sensitivity"]["status"] == "assessed"
    assert vc["birth_time_sensitivity"]["sample_count"] == 21

    vd = fatebridge.run(
        "vimshottari_dasha",
        {
            **payload,
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
            "birth_time_uncertainty_minutes": 30,
        },
        include=["birth_time_sensitivity"],
        format="json",
    )
    sens = vd["birth_time_sensitivity"]
    assert sens["status"] == "assessed"
    assert sens["sample_count"] == 61
    assert sens["uncertainty_minutes"] == 30
    assert len(sens["nakshatra_options"]) >= 1

    vd0 = calculate_vimshottari(
        **payload, analysis_year=2026, birth_time_uncertainty_minutes=0
    )
    assert vd0["birth_time_sensitivity"]["sample_count"] == 1


def test_ashtottari_27_mapping_and_applicability_and_pure_knrao_chara() -> None:
    birth = datetime(1990, 5, 15, 9, 0, tzinfo=timezone.utc)
    analysis = datetime(2026, 5, 15, tzinfo=timezone.utc)

    for lon, expected_lord in [
        (260.0, "saturn"),
        (270.0, "saturn"),
        (285.0, "saturn"),
        (295.0, "jupiter"),
        (310.0, "jupiter"),
        (325.0, "jupiter"),
        (340.0, "rahu"),
        (350.0, "rahu"),
        (5.0, "rahu"),
        (20.0, "rahu"),
        (30.0, "venus"),
    ]:
        res = ashtottari_dasha(birth, lon, analysis)
        assert res["timeline"][0]["lord"] == expected_lord

    lons_app = {p: 0.0 for p in GRAHAS}
    lons_app.update({"mars": 95.0, "rahu": 185.0})
    assert (
        ashtottari_dasha(birth, 285.0, analysis, longitudes=lons_app, ascendant=5.0)[
            "applicable"
        ]
        is True
    )
    lons_in_lagna = {**lons_app, "rahu": 10.0}
    assert (
        ashtottari_dasha(
            birth, 285.0, analysis, longitudes=lons_in_lagna, ascendant=5.0
        )["applicable"]
        is False
    )

    lons_chara = {
        "sun": 10.0,
        "moon": 40.0,
        "mars": 275.0,
        "mercury": 100.0,
        "jupiter": 130.0,
        "venus": 160.0,
        "saturn": 183.0,
        "rahu": 352.0,
        "ketu": 25.0,
    }
    ch = chara_dasha(birth, lons_chara, 5.0, analysis)
    by_sign = {row["sign"]: row for row in ch["timeline"]}
    assert by_sign["aries"]["duration_years"] == 9
    assert by_sign["aquarius"]["lord"] == "rahu"
    assert by_sign["aquarius"]["duration_years"] == 11


def test_panchanga_night_birth_sunset_and_before_sunrise() -> None:
    evening = calculate_vedic_chart(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=22,
        birth_minute=0,
        birth_timezone="+05:30",
        birth_longitude=77.2090,
        birth_latitude=28.6139,
    )
    vara_eve = evening["panchanga"]["vara"]
    assert vara_eve["before_local_sunrise"] is False
    assert vara_eve["sunset_utc"].startswith("1990-05-15")
    assert vara_eve["sunrise_utc"] < vara_eve["sunset_utc"]

    pre_dawn = calculate_vedic_chart(
        birth_year=1990,
        birth_month=5,
        birth_day=16,
        birth_hour=2,
        birth_minute=0,
        birth_timezone="+05:30",
        birth_longitude=77.2090,
        birth_latitude=28.6139,
    )
    vara_dawn = pre_dawn["panchanga"]["vara"]
    assert vara_dawn["before_local_sunrise"] is True
    assert vara_dawn["sunset_utc"].startswith("1990-05-15")
    assert vara_dawn["sunrise_utc"] < vara_dawn["sunset_utc"]


def test_kemadruma_kendra_from_moon_sunrise_sun_lagnas_and_war_wrap() -> None:
    lons_km = {
        "sun": 0.0,
        "moon": 35.0,
        "mars": 155.0,
        "mercury": 155.0,
        "jupiter": 125.0,
        "venus": 155.0,
        "saturn": 155.0,
        "rahu": 0.0,
        "ketu": 180.0,
    }
    y = evaluate_yogas(lons_km, 5.0)
    kem = next(row for row in y["yogas"] if row["name"] == "Kemadruma")
    assert kem["cancelled"] is True

    birth = build_astro_birth_info(
        birth_year=1990,
        birth_month=5,
        birth_day=16,
        birth_hour=4,
        birth_minute=30,
        birth_timezone="+05:30",
        birth_longitude=77.2090,
        birth_latitude=28.6139,
    )
    raw = positions(birth)
    solar_ctx = fast_solar_context(
        raw["julian_day_ut1"], birth.longitude, birth.latitude
    )
    up = upagrahas_and_special_lagnas(
        sun_longitude=raw["longitudes"]["sun"],
        ascendant=raw["ascendant"],
        jd_ut1=raw["julian_day_ut1"],
        birth_latitude=birth.latitude,
        birth_longitude=birth.longitude,
        solar_context=solar_ctx,
    )
    hrs = (raw["julian_day_ut1"] - solar_ctx["opening_sunrise_jd_ut1"]) * 24.0
    naive_bl = (raw["longitudes"]["sun"] + hrs * 15.0) % 360.0
    assert (
        abs(((up["bhava_lagna"]["longitude"] - naive_bl + 180.0) % 360.0) - 180.0) > 0.5
    )

    war_lons = {**raw["longitudes"], "mars": 359.8, "jupiter": 0.2}
    war_raw = {**raw, "longitudes": war_lons}
    st = compute_sthana_bala(war_lons, raw["ascendant"])
    kala, _, _ = compute_kala_and_cheshta(
        war_raw, solar_ctx, st, dict.fromkeys(PLANETS, 30.0), birth.longitude
    )
    war = [
        w for w in kala["war_pairs"] if {w["winner"], w["loser"]} == {"mars", "jupiter"}
    ]
    assert len(war) == 1
    assert war[0]["winner"] == "mars"
    assert war[0]["loser"] == "jupiter"


def test_panchanga_high_latitude_sunrise_sunset_multiday_guard_and_provenance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    import swisseph as swe

    from fatebridge.core.contracts.jyotish import (
        JyotishIndia,
        VedicChartOutput,
        Vimshottari,
    )

    jd_dec21 = swe.julday(2026, 12, 21, 12.0)
    ctx_66 = fast_solar_context(jd_dec21, 18.96, 66.5)
    assert ctx_66["status"] == "bracketed"
    assert ctx_66["is_day"] is not None
    assert ctx_66["sunrise_jd_ut1"] <= jd_dec21 < ctx_66["next_sunrise_jd_ut1"]
    assert ctx_66["sunset_jd_ut1"] <= jd_dec21 < ctx_66["next_sunset_jd_ut1"]

    orig_call = runtime.ephemeris_call

    def _multiday_rise(op, *args, **kwargs):
        if op == "rise_trans":
            start_jd, _body, rsmi = args[0], args[1], args[2]
            if rsmi & swe.CALC_RISE:
                return (0, (jd_dec21 - 1.1 if start_jd < jd_dec21 else jd_dec21 + 2.0,))
            return (-2, (0.0,))
        return orig_call(op, *args, **kwargs)

    monkeypatch.setattr(runtime, "ephemeris_call", _multiday_rise)
    guarded = fast_solar_context(jd_dec21, 18.96, 66.5)
    assert guarded["status"] == "solar_day_not_bracketed"
    assert guarded["day_lord"] is None
    assert guarded["hora_lord"] is None
    assert "opening_sunrise_jd_ut1" not in guarded
    monkeypatch.undo()

    up_polar = upagrahas_and_special_lagnas(
        sun_longitude=240.0,
        ascendant=110.0,
        jd_ut1=jd_dec21,
        solar_context={"status": "solar_day_not_bracketed"},
    )
    for k in ("hora_lagna", "ghatika_lagna", "bhava_lagna"):
        assert up_polar[k] is None
    assert up_polar["special_lagnas_status"] == "unavailable"
    assert up_polar["special_lagnas_unavailable_reason"] == "solar_day_not_bracketed"
    assert up_polar["missing_special_lagnas"] == [
        "hora_lagna",
        "ghatika_lagna",
        "bhava_lagna",
    ]

    birth = build_astro_birth_info(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_minute=30,
        birth_timezone="+05:30",
        birth_longitude=77.2090,
        birth_latitude=28.6139,
    )
    raw = positions(birth)
    p_root = compute_panchanga(
        raw["longitudes"]["sun"],
        raw["longitudes"]["moon"],
        nakshatra(raw["longitudes"]["moon"]),
        local_datetime=birth.local_datetime,
        sun_speed=raw["speeds"]["sun"],
        moon_speed=raw["speeds"]["moon"],
        jd_ut1=raw["julian_day_ut1"],
        jd_tt=raw["julian_day_tt"],
    )
    for limb in ("tithi", "nakshatra", "yoga", "karana"):
        assert p_root[limb]["end_method"] == "ephemeris_root"
        assert p_root[limb]["end_source"] == "swisseph_sidereal_root"

    monkeypatch.setattr(runtime, "swe", None)
    p_lin = compute_panchanga(
        raw["longitudes"]["sun"],
        raw["longitudes"]["moon"],
        nakshatra(raw["longitudes"]["moon"]),
        local_datetime=birth.local_datetime,
        sun_speed=raw["speeds"]["sun"],
        moon_speed=raw["speeds"]["moon"],
        jd_ut1=raw["julian_day_ut1"],
        jd_tt=None,
    )
    for limb in ("tithi", "nakshatra", "yoga", "karana"):
        assert p_lin[limb]["end_method"] == "linear_rate_estimate"
        assert p_lin[limb]["end_source"] == "instantaneous_speed_linear_fallback"

    p_unavail = compute_panchanga(
        raw["longitudes"]["sun"],
        raw["longitudes"]["moon"],
        nakshatra(raw["longitudes"]["moon"]),
        jd_ut1=None,
        jd_tt=None,
    )
    for limb in ("tithi", "nakshatra", "yoga", "karana"):
        assert p_unavail[limb]["end_utc"] is None
        assert p_unavail[limb]["end_method"] == "unavailable"
        assert p_unavail[limb]["end_source"] == "missing_epoch_or_nonpositive_rate"
    monkeypatch.undo()

    schema = VedicChartOutput.model_json_schema()
    assert "Panchanga" in schema["$defs"]
    for ghost in ("reading_basis", "topic_evidence", "interpretation_scope"):
        assert ghost not in JyotishIndia.model_fields
    for ghost in (
        "boundary_convention",
        "elapsed_time_convention",
        "time_quantization",
        "natal_ruler_context",
        "interpretation_scope",
    ):
        assert ghost not in Vimshottari.model_fields


def test_jyotish_polar_angles_and_ecliptic_horizon_qualification() -> None:
    from fatebridge.core.astro.earth_attitude import earth_attitude
    from fatebridge.core.contracts.jyotish import VedicChartOutput

    pole_chart = calculate_vedic_chart(
        birth_year=2026,
        birth_month=3,
        birth_day=21,
        birth_hour=12,
        birth_minute=0,
        birth_timezone="UTC",
        birth_longitude=0.0,
        birth_latitude=90.0,
    )
    VedicChartOutput.model_validate(pole_chart)
    assert pole_chart["ascendant_status"] == "geographic_pole_meridian_convention"
    assert (
        pole_chart["angle_definition"]["status"]
        == "geographic_pole_meridian_convention"
    )
    assert pole_chart["profile"]["ascendant_resolved"] is False
    assert pole_chart["rising_nakshatra"] is None
    assert (
        pole_chart["rising_nakshatra_status"] == "geographic_pole_meridian_convention"
    )
    assert (
        pole_chart["charts"]["d1"]["ascendant_status"]
        == "geographic_pole_meridian_convention"
    )
    assert pole_chart["charts"]["d1"]["ascendant_resolved"] is False
    assert (
        pole_chart["bhava_chalit"]["ascendant_status"]
        == "geographic_pole_meridian_convention"
    )
    assert pole_chart["ashtakavarga"]["status"] == "qualified"
    assert (
        pole_chart["ashtakavarga"]["ascendant_status"]
        == "geographic_pole_meridian_convention"
    )
    assert (
        pole_chart["yogas"]["ascendant_status"] == "geographic_pole_meridian_convention"
    )
    assert pole_chart["strengths"]["shadbala_assessment"]["status"] == "partial"
    assert (
        pole_chart["strengths"]["shadbala_assessment"]["ascendant_status"]
        == "geographic_pole_meridian_convention"
    )
    assert pole_chart["strengths"]["shadbala_assessment"]["ascendant_resolved"] is False
    assert (
        pole_chart["strengths"]["sthana_bala"]["ascendant_status"]
        == "geographic_pole_meridian_convention"
    )
    assert (
        pole_chart["strengths"]["dig_bala"]["ascendant_status"]
        == "geographic_pole_meridian_convention"
    )

    probe = build_astro_birth_info(
        birth_year=2026,
        birth_month=6,
        birth_day=21,
        birth_hour=12,
        birth_minute=0,
        birth_timezone="UTC",
        birth_longitude=0.0,
        birth_latitude=0.0,
    )
    att = earth_attitude(
        runtime.swe,
        probe.time_scales.ut1,
        julian_day_tt=probe.time_scales.tt,
    )
    lat_crit = 90.0 - att.reduction.house_obliquity
    lon_crit = (270.0 - att.equator.greenwich_sidereal_degrees + 180.0) % 360.0 - 180.0
    crit_chart = calculate_vedic_chart(
        birth_year=2026,
        birth_month=6,
        birth_day=21,
        birth_hour=12,
        birth_minute=0,
        birth_timezone="UTC",
        birth_longitude=lon_crit,
        birth_latitude=lat_crit,
    )
    assert crit_chart["ascendant_status"] in {
        "ecliptic_horizon_ill_conditioned",
        "ecliptic_horizon_numerically_unresolved",
    }
    assert (
        crit_chart["charts"]["d1"]["ascendant_status"] == crit_chart["ascendant_status"]
    )
    assert (
        crit_chart["bhava_chalit"]["ascendant_status"] == crit_chart["ascendant_status"]
    )


def test_jyotish_leap_second_60_and_location_provenance_ssot() -> None:
    from fractions import Fraction

    from pydantic import ValidationError

    from fatebridge.core.astro.physical_epoch import PhysicalEpoch
    from fatebridge.core.astro.tt_epoch import TTInstant
    from fatebridge.core.jyotish.ephemeris import moon_longitude
    from fatebridge.core.requests.jyotish import (
        VedicChartRequest,
        VimshottariDashaRequest,
    )

    leap_payload = {
        "birth_year": 2016,
        "birth_month": 12,
        "birth_day": 31,
        "birth_hour": 23,
        "birth_minute": 59,
        "birth_second": 60,
        "birth_timezone": "UTC",
        "birth_longitude": 77.2090,
        "birth_latitude": 28.6139,
    }
    VedicChartRequest.model_validate(leap_payload)
    VimshottariDashaRequest.model_validate(leap_payload)

    non_leap = {**leap_payload, "birth_year": 2020, "birth_month": 5, "birth_day": 15}
    with pytest.raises(ValidationError):
        VedicChartRequest.model_validate(non_leap)
    err = fatebridge.run("vedic_chart", non_leap, format="json")
    assert err["status_code"] == 422
    assert err["error_code"] == "validation_error"
    assert err["issues"][0]["path"] == "birth_second"

    vc = fatebridge.run(
        "vedic_chart",
        {**leap_payload, "birth_time_uncertainty_minutes": 1},
        format="json",
    )
    assert "error" not in vc
    assert ":60" in vc["person_info"]["birth_datetime"]
    assert ":60" in vc["person_info"]["utc_datetime"]
    assert vc["birth_time_sensitivity"]["status"] == "assessed"

    vd = fatebridge.run(
        "vimshottari_dasha",
        {
            **leap_payload,
            "analysis_year": 2026,
            "analysis_month": 1,
            "analysis_day": 1,
            "birth_time_uncertainty_minutes": 1,
        },
        include=["birth_time_sensitivity"],
        format="json",
    )
    assert "error" not in vd
    assert ":60" in vd["person_info"]["birth_datetime"]
    assert vd["birth_time_sensitivity"]["status"] == "assessed"
    assert vd["birth_time_sensitivity"]["sample_count"] == 5

    birth_leap = build_astro_birth_info(**leap_payload)
    birth_prev_min = build_astro_birth_info(**{**leap_payload, "birth_second": 0})
    stepped = PhysicalEpoch.from_tt(
        TTInstant(birth_leap.time_scales.tt.days - Fraction(60, 86400))
    )
    assert moon_longitude(birth_leap, moment=stepped)[
        "moon_longitude"
    ] == pytest.approx(moon_longitude(birth_prev_min)["moon_longitude"], abs=1e-9)

    base_tz = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 14,
        "birth_minute": 30,
        "birth_timezone": "+05:30",
    }
    vc_missing = fatebridge.run("vedic_chart", base_tz, format="json")
    assert vc_missing["error_code"] == "validation_error"
    assert vc_missing["issues"][0]["code"] == "missing_coordinates"
    vc_explicit = fatebridge.run(
        "vedic_chart",
        {**base_tz, "birth_longitude": 77.2090, "birth_latitude": 28.6139},
        format="json",
    )
    assert vc_explicit["person_info"]["location_source"] == "explicit_coordinates"
    vc_place = fatebridge.run(
        "vedic_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 14,
            "birth_minute": 30,
            "birth_place": "北京",
        },
        format="json",
    )
    assert vc_place["person_info"]["location_source"] == "birth_place"

    vd_omitted = fatebridge.run(
        "vimshottari_dasha",
        {**base_tz, "analysis_year": 2026},
        include=["coverage", "chara", "ashtottari"],
        format="json",
    )
    assert "error" not in vd_omitted
    assert vd_omitted["status"] == "partial"
    assert vd_omitted["person_info"]["location_source"] == "omitted"
    assert vd_omitted["person_info"]["birth_longitude"] is None
    assert vd_omitted["person_info"]["birth_latitude"] is None
    assert vd_omitted["chara"] is None
    assert vd_omitted["ashtottari"]["applicable"] is None
    assert vd_omitted["coverage"]["mode"] == "missing_coordinates"
    assert vd_omitted["timeline"]


def test_wave5_jyotish_shadbala_panchanga_and_dasha_clipping() -> None:
    from fatebridge.core.jyotish.shadbala import _aspect_virupa, compute_bhava_bala
    from fatebridge.utils.errors import ParameterError

    assert _aspect_virupa("saturn", 60.0) == pytest.approx(60.0, abs=1e-9)
    assert _aspect_virupa("saturn", 75.0) == pytest.approx(52.5, abs=1e-9)
    assert abs(_aspect_virupa("saturn", 89.99) - _aspect_virupa("saturn", 90.0)) < 0.05

    lons = {
        "sun": 180.0,
        "moon": 180.0,
        "mars": 0.0,
        "mercury": 0.0,
        "jupiter": 180.0,
        "venus": 180.0,
        "saturn": 180.0,
        "rahu": 180.0,
        "ketu": 0.0,
    }
    totals = {p: 300.0 for p in lons}
    mal_rows = compute_bhava_bala(lons, 180.0, 90.0, totals)
    assert mal_rows[0]["bhava_drishti_bala"] == pytest.approx(-30.0, abs=1e-4)

    sag_early = compute_bhava_bala(lons, 245.0, 155.0, totals)[0]["bhava_digbala"]
    sag_late = compute_bhava_bala(lons, 265.0, 175.0, totals)[0]["bhava_digbala"]
    cap_early = compute_bhava_bala(lons, 0.0, 275.0, totals)[9]["bhava_digbala"]
    cap_late = compute_bhava_bala(lons, 0.0, 295.0, totals)[9]["bhava_digbala"]
    assert sag_early == 60.0 and sag_late == 30.0
    assert cap_early == 60.0 and cap_late == 0.0

    samoa = calculate_vedic_chart(
        birth_year=2011,
        birth_month=12,
        birth_day=31,
        birth_hour=10,
        birth_minute=0,
        birth_timezone="Pacific/Apia",
        birth_longitude=-171.7514,
        birth_latitude=-13.8333,
    )
    assert samoa["panchanga"]["vara"]["name"] == "Shanivara"

    unk_vc = fatebridge.run(
        "vedic_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_time_unknown": True,
            "birth_timezone": "+05:30",
            "birth_longitude": 77.2090,
            "birth_latitude": 28.6139,
        },
        format="json",
    )
    assert "error" not in unk_vc
    assert unk_vc["sampling_policy"] == "civil_day_2h_grid_plus_235959"
    assert unk_vc["coverage"]["sample_count"] == 13

    clipped = fatebridge.run(
        "vimshottari_dasha",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_time_unknown": True,
            "birth_timezone": "+05:30",
            "birth_longitude": 77.2090,
            "birth_latitude": 28.6139,
            "analysis_year": 1990,
            "analysis_month": 5,
            "analysis_day": 15,
            "analysis_hour": 10,
            "analysis_minute": 0,
            "analysis_timezone": "+05:30",
        },
        include=["birth_time_sensitivity"],
        format="json",
    )
    assert "error" not in clipped
    assert clipped["birth_time_sensitivity"]["sample_count"] == 6

    with pytest.raises((ParameterError, ValueError)):
        calculate_vimshottari(
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            birth_time_unknown=True,
            birth_timezone="+05:30",
            birth_longitude=77.2090,
            birth_latitude=28.6139,
            analysis_year=1990,
            analysis_month=5,
            analysis_day=14,
            analysis_hour=23,
            analysis_minute=0,
            analysis_timezone="+05:30",
        )
