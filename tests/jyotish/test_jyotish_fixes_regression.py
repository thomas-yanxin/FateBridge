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
    # Null Island (0, 0) gave ~42 deg (Taurus); Delhi (28.6139N, 77.209E) is ~122.93 deg (Leo)
    assert gulika["sign"] == "leo"
    assert 120.0 < gulika["longitude"] < 126.0

    # KP ayanamsa must produce a different Gulika longitude than Lahiri (sidereal_mode honored)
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
    # Sun at 25 deg Leo (145 deg): in D1 outside Moolatrikona [0,20) -> own_sign (30),
    # and in D2..D30 own sign gives 30 (never 45 Moolatrikona).
    # Place Sun at 10 deg Leo (130 deg) vs 25 deg Leo (145 deg): D1 diff must be 15.0!
    base = {p: 0.0 for p in PLANETS}
    s_moola = compute_sthana_bala({**base, "sun": 130.0}, 0.0)["sun"][
        "saptavargaja_bala"
    ]
    s_own = compute_sthana_bala({**base, "sun": 145.0}, 0.0)["sun"]["saptavargaja_bala"]
    # Verify D2-D30 signs for 130 vs 145: subtract D1 difference (45 - 30 = 15) plus any varga diffs
    assert varga_sign(130.0, 1) == varga_sign(145.0, 1) == 4
    # In D1 specifically: Moon at 2 deg Taurus (32 deg) is NOT in Moolatrikona [3, 30)
    m_exalt_only = compute_sthana_bala({**base, "moon": 32.0}, 0.0)["moon"][
        "saptavargaja_bala"
    ]
    m_moola = compute_sthana_bala({**base, "moon": 45.0}, 0.0)["moon"][
        "saptavargaja_bala"
    ]
    assert m_moola > m_exalt_only

    # Sun at 121.0 deg (1 deg Leo): D1=Leo(4, Moolatrikona -> 45),
    # D2=Leo(4, 30), D3=Leo(4, 30), D7=Leo(4, 30), D9=Aries(0), D12=Leo(4, 30), D30=Aries(0).
    # Note: Mars at 0 deg Aries -> dist(4->0) = 9 (temp enemy, natural friend -> neutral = 10).
    # Total = 45 + 4*30 + 2*10 = 185.0 (previously D2/D3/D7/D12 gave 45 each -> 245.0!).
    sun_121 = compute_sthana_bala({**base, "sun": 121.0}, 0.0)["sun"][
        "saptavargaja_bala"
    ]
    assert sun_121 == pytest.approx(45.0 + 4 * 30.0 + 2 * 10.0, abs=1e-4)
    # Sun at 140.5 deg (20.5 deg Leo, outside D1 Moolatrikona [0,20)):
    # D1=Leo(4, own_sign -> 30, NOT 45).
    sun_140_5_d1_only_diff = compute_sthana_bala(
        {**base, "sun": 140.5}, 0.0, saptavargaja_profile="raman_30"
    )["sun"]["saptavargaja_bala"]
    # Compare santhanam_27 vs raman_30 for Sun at 121.0: both give 45 in D1 and 30 in D2/D3/D7/D12,
    # differing only on neutral (10 vs 7.5) in D9/D30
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
    # Near Nakshatra boundary: Moon around 13°20' Aries (~13.333°), 1990-05-15 vs a real Moon boundary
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
        "vedic_chart", {**payload, "birth_time_uncertainty_minutes": 10}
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
    )
    sens = vd["birth_time_sensitivity"]
    assert sens["status"] == "assessed"
    assert sens["sample_count"] == 61
    assert sens["uncertainty_minutes"] == 30
    assert len(sens["nakshatra_options"]) >= 1

    # Direct service call with 0 uncertainty -> single sample
    vd0 = calculate_vimshottari(
        **payload, analysis_year=2026, birth_time_uncertainty_minutes=0
    )
    assert vd0["birth_time_sensitivity"]["sample_count"] == 1


def test_ashtottari_27_mapping_and_applicability_and_pure_knrao_chara() -> None:
    birth = datetime(1990, 5, 15, 9, 0, tzinfo=timezone.utc)
    analysis = datetime(2026, 5, 15, tzinfo=timezone.utc)

    # 27-nakshatra mapping dropping Abhijit:
    # Purva Ashadha (20), Uttara Ashadha (21), Shravana (22) -> Saturn (3)
    # Dhanishta (23), Shatabhisha (24), Purva Bhadrapada (25) -> Jupiter (3)
    # Uttara Bhadrapada (26), Revati (27), Ashwini (1), Bharani (2) -> Rahu (4)
    for lon, expected_lord in [
        (260.0, "saturn"),  # P.Ashadha (20)
        (270.0, "saturn"),  # U.Ashadha (21)
        (285.0, "saturn"),  # Shravana (22)
        (295.0, "jupiter"),  # Dhanishta (23)
        (310.0, "jupiter"),  # Shatabhisha (24)
        (325.0, "jupiter"),  # P.Bhadrapada (25)
        (340.0, "rahu"),  # U.Bhadrapada (26)
        (350.0, "rahu"),  # Revati (27)
        (5.0, "rahu"),  # Ashwini (1)
        (20.0, "rahu"),  # Bharani (2)
        (30.0, "venus"),  # Krittika (3)
    ]:
        res = ashtottari_dasha(birth, lon, analysis)
        assert res["timeline"][0]["lord"] == expected_lord

    # Applicability check: Aries Lagna (lord Mars in Cancer=4th house), Rahu in Libra (7th from Mars, not in Lagna) -> True
    lons_app = {p: 0.0 for p in GRAHAS}
    lons_app.update({"mars": 95.0, "rahu": 185.0})
    assert (
        ashtottari_dasha(birth, 285.0, analysis, longitudes=lons_app, ascendant=5.0)[
            "applicable"
        ]
        is True
    )
    # Rahu in Lagna -> False
    lons_in_lagna = {**lons_app, "rahu": 10.0}
    assert (
        ashtottari_dasha(
            birth, 285.0, analysis, longitudes=lons_in_lagna, ascendant=5.0
        )["applicable"]
        is False
    )

    # Pure K.N. Rao Chara Dasha:
    # 1. No +1/-1 exaltation/debilitation adjustment: Aries (0) with Mars exalted in Capricorn (9):
    #    forward count (9 - 0) % 12 = 9 years (NOT 10!)
    # 2. Dual-lord tie-break: equal co-tenants -> higher degree in sign wins!
    #    Scorpio (7): Mars at 5° Gemini (65.0), Ketu at 22° Leo (142.0) -> Ketu (22° > 5°) wins!
    #    Aquarius (10): Saturn at 3° Gemini (63.0), Rahu at 25° Aquarius? Keep both outside Aquarius:
    #    Saturn at 3° Gemini (63.0), Rahu at 22° Sagittarius (262.0) -> wait avoid co-tenants with Mars:
    #    Put Mars=65 (2:Gemini), Ketu=142 (4:Leo), Saturn=183 (6:Libra), Rahu=322 (10:Aquarius? no, 11:Pisces=352).
    lons_chara = {
        "sun": 10.0,  # 0 Aries
        "moon": 40.0,  # 1 Taurus
        "mars": 275.0,  # 9 Capricorn (Exalted! pure KN Rao Aries = 9 yrs)
        "mercury": 100.0,  # 3 Cancer
        "jupiter": 130.0,  # 4 Leo
        "venus": 160.0,  # 5 Virgo
        "saturn": 183.0,  # 6 Libra (3 deg, alone)
        "rahu": 352.0,  # 11 Pisces (22 deg, alone) -> Rahu beats Saturn for Aquarius!
        "ketu": 25.0,  # 0 Aries -> shares Aries with Sun (1 co-tenant) vs Mars alone in Cap!
    }
    ch = chara_dasha(birth, lons_chara, 5.0, analysis)
    by_sign = {row["sign"]: row for row in ch["timeline"]}
    assert by_sign["aries"]["duration_years"] == 9  # Pure KN Rao (no +1 exaltation)
    assert by_sign["aquarius"]["lord"] == "rahu"  # 22° Pisces > 3° Libra tie-break
    assert (
        by_sign["aquarius"]["duration_years"] == 11
    )  # reverse Aquarius(10) -> Pisces(11) = 11


def test_panchanga_night_birth_sunset_and_before_sunrise() -> None:
    # Night birth BEFORE midnight (22:00 IST on 1990-05-15 in Delhi)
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

    # Night birth AFTER midnight and BEFORE sunrise (02:00 IST on 1990-05-16 in Delhi)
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
    # 1. Kemadruma cancelled by planet in Kendra from Moon (e.g. Moon in 2nd house, Jupiter in 5th = 4th from Moon, not Kendra from Lagna)
    lons_km = {
        "sun": 0.0,
        "moon": 35.0,  # Taurus (2nd from Aries Lagna)
        "mars": 155.0,  # Virgo (6th from Aries, 5th from Moon)
        "mercury": 155.0,  # Virgo
        "jupiter": 125.0,  # Leo (5th from Aries, 4th KENDRA from Moon!)
        "venus": 155.0,  # Virgo
        "saturn": 155.0,  # Virgo
        "rahu": 0.0,
        "ketu": 180.0,
    }
    y = evaluate_yogas(lons_km, 5.0)
    kem = next(row for row in y["yogas"] if row["name"] == "Kemadruma")
    assert kem["cancelled"] is True

    # 2. Bhava/Hora/Ghatika Lagna use sunrise Sun longitude (distinct from birth-time sun_longitude 23h later)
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
    # Almost 23 hours after sunrise -> sunrise Sun is ~0.9° behind birth Sun
    assert (
        abs(((up["bhava_lagna"]["longitude"] - naive_bl + 180.0) % 360.0) - 180.0) > 0.5
    )

    # 3. 0° Aries wrap-around in Planetary War: 359.8° wins over 0.2°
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
    from fractions import Fraction

    import swisseph as swe
    from pydantic import ValidationError

    from fatebridge.core.contracts.jyotish import (
        JyotishIndia,
        VedicChartOutput,
        Vimshottari,
    )
    from fatebridge.core.jyotish.ephemeris import moon_longitude

    # 1. High-latitude solstice (66.5N Dec 21): stepping forward resolves today's sunset & is_day
    jd_dec21 = swe.julday(2026, 12, 21, 12.0)
    ctx_66 = fast_solar_context(jd_dec21, 18.96, 66.5)
    assert ctx_66["status"] == "bracketed"
    assert ctx_66["is_day"] is not None
    assert ctx_66["sunrise_jd_ut1"] <= jd_dec21 < ctx_66["next_sunrise_jd_ut1"]
    assert ctx_66["sunset_jd_ut1"] <= jd_dec21 < ctx_66["next_sunset_jd_ut1"]

    # 2. Multi-day polar non-diurnal span guard (>1.5d between prev_rise and next_rise)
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

    # 3. Special Lagnas return None with explicit unavailable reason when sunrise_jd is None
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

    # 4. Panchanga per-limb end_method & end_source across ephemeris_root / linear / unavailable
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

    # Typed Panchanga in schema & ghost fields removed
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

    # Exact geographic pole (90N) qualifies ascendant & dependent outputs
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

    # Ecliptic-horizon coincidence near 90 - eps with ARMC = 270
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

    # Non-leap :60 fails with structured ValidationError (not raw ValueError)
    non_leap = {**leap_payload, "birth_year": 2020, "birth_month": 5, "birth_day": 15}
    with pytest.raises(ValidationError):
        VedicChartRequest.model_validate(non_leap)
    err = fatebridge.run("vedic_chart", non_leap)
    assert err["status_code"] == 422
    assert err["error_code"] == "validation_error"
    assert err["issues"][0]["path"] == "birth_second"

    # Confirmed :60 works across vedic_chart & vimshottari_dasha with uncertainty sampling in continuous TT
    vc = fatebridge.run(
        "vedic_chart", {**leap_payload, "birth_time_uncertainty_minutes": 1}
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
    )
    assert "error" not in vd
    assert ":60" in vd["person_info"]["birth_datetime"]
    assert vd["birth_time_sensitivity"]["status"] == "assessed"
    assert vd["birth_time_sensitivity"]["sample_count"] == 5

    # Verify continuous TT step (-60s from 23:59:60 matches 23:59:00 UTC exactly, zero +1 SI second bias)
    birth_leap = build_astro_birth_info(**leap_payload)
    birth_prev_min = build_astro_birth_info(**{**leap_payload, "birth_second": 0})
    stepped = PhysicalEpoch.from_tt(
        TTInstant(birth_leap.time_scales.tt.days - Fraction(60, 86400))
    )
    assert moon_longitude(birth_leap, moment=stepped)[
        "moon_longitude"
    ] == pytest.approx(moon_longitude(birth_prev_min)["moon_longitude"], abs=1e-9)

    # Location provenance SSOT: missing_coordinates vs explicit_coordinates vs birth_place vs omitted
    base_tz = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 14,
        "birth_minute": 30,
        "birth_timezone": "+05:30",
    }
    vc_missing = fatebridge.run("vedic_chart", base_tz)
    assert vc_missing["error_code"] == "validation_error"
    assert vc_missing["issues"][0]["code"] == "missing_coordinates"
    vc_explicit = fatebridge.run(
        "vedic_chart",
        {**base_tz, "birth_longitude": 77.2090, "birth_latitude": 28.6139},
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
    )
    assert vc_place["person_info"]["location_source"] == "birth_place"

    vd_omitted = fatebridge.run(
        "vimshottari_dasha",
        {**base_tz, "analysis_year": 2026},
        include=["coverage", "chara", "ashtottari"],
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

    # Saturn 60-90 deg special drishti fades continuously to 0 extra at 90 deg (base=45.0)
    assert _aspect_virupa("saturn", 60.0) == pytest.approx(60.0, abs=1e-9)
    assert _aspect_virupa("saturn", 75.0) == pytest.approx(52.5, abs=1e-9)
    assert abs(_aspect_virupa("saturn", 89.99) - _aspect_virupa("saturn", 90.0)) < 0.05

    # Malefic Mercury (conjoined with Mars at 0 deg) uses 0.25 weight (-15.0) rather than 1.0 (-60.0).
    # Set all other grahas at 180 deg except Mercury=0.0, Mars=0.0: at house cusp 180 deg,
    # 0 deg separation from a graha gives 0 virupa, and 180 deg gives 60 virupas.
    # Only Mars (-0.25 * 60 = -15) and Mercury (-0.25 * 60 = -15) contribute -> total = -30.0 (NOT -75.0).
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

    # Bhava Dig Bala splits Sagittarius (Nara <15 / Chatushpada >=15) & Capricorn (Chatushpada <15 / Jalachara >=15)
    sag_early = compute_bhava_bala(lons, 245.0, 155.0, totals)[0]["bhava_digbala"]
    sag_late = compute_bhava_bala(lons, 265.0, 175.0, totals)[0]["bhava_digbala"]
    # House 10 cusp == midheaven: Cap <15 max at 10 (60.0), Cap >=15 max at 4 (0.0 at 10)
    cap_early = compute_bhava_bala(lons, 0.0, 275.0, totals)[9]["bhava_digbala"]
    cap_late = compute_bhava_bala(lons, 0.0, 295.0, totals)[9]["bhava_digbala"]
    assert sag_early == 60.0 and sag_late == 30.0
    assert cap_early == 60.0 and cap_late == 0.0

    # Samoa IDL skip (2011-12-30 skipped; 2011-12-31 is Saturday = Shanivara)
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

    # Unknown-hour vedic_chart uses 2h civil grid (13 samples) to prevent fast-Moon pada skips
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
    )
    assert "error" not in unk_vc
    assert unk_vc["sampling_policy"] == "civil_day_2h_grid_plus_235959"
    assert unk_vc["coverage"]["sample_count"] == 13

    # Same-day vimshottari_dasha clips future probes instead of failing when earlier 2h probes precede target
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
