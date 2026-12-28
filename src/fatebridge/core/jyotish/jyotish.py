"""Unified Jyotish Vedic Chart orchestration (<10 ms in-process, zero subprocesses)."""

from __future__ import annotations

from fractions import Fraction
from typing import Any, Literal

from fatebridge.core.astro.astrology_tables import SIGNS
from fatebridge.core.astro.birth import AstroBirthInfo
from fatebridge.core.astro.physical_epoch import PhysicalEpoch
from fatebridge.core.astro.tt_epoch import TTInstant
from fatebridge.core.jyotish.ashtakavarga import for_charts as ashtakavarga_for_charts
from fatebridge.core.jyotish.dasha import nakshatra
from fatebridge.core.jyotish.ephemeris import positions, uncertainty_sample_offsets
from fatebridge.core.jyotish.panchanga import compute_panchanga
from fatebridge.core.jyotish.shadbala import calculate_shadbala_bundle
from fatebridge.core.jyotish.vargas import (
    GRAHAS,
    SHODASHAVARGA_DIVISIONS,
    bhava_chalit,
    divisional_chart,
    partition_longitudes,
    varga_sign,
)
from fatebridge.core.jyotish.yogas import (
    arudha_padas,
    chara_karakas,
    evaluate_yogas,
    upagrahas_and_special_lagnas,
)
from fatebridge.utils.timezones import validate_local_clock

RULESET = "parashari_jyotish_core_v30"


def build_india(
    birth: AstroBirthInfo,
    *,
    ayanamsa: str = "lahiri",
    node_mode: str = "mean",
    ashtakavarga_profile: Literal["rao", "aiyar"] = "rao",
    birth_time_uncertainty_minutes: float | None = None,
    ephemeris_policy: str = "auto",
    saptavargaja_profile: str = "santhanam_27",
    drekkana_profile: str = "santhanam_27_6",
    cheshta_model: str = "simon1994_j2000",
    _sample_observer: Any = None,
    _dasha_grid: Any = None,
) -> dict[str, Any]:
    """Compute a complete fast (<10 ms) deterministic Parashari + Jaimini Vedic chart."""
    validate_local_clock(
        birth.local_datetime, clock_label="出生钟时", allow_ambiguous=True
    )
    if (
        birth_time_uncertainty_minutes is not None
        and not 0 <= birth_time_uncertainty_minutes <= 120
    ):
        raise ValueError("出生时间不确定范围须在 0–120 分钟内。")

    raw = positions(
        birth,
        node_mode=node_mode,
        ephemeris_policy=ephemeris_policy,
        cheshta_model=cheshta_model,
        ayanamsa=ayanamsa,
    )
    nominal_longitudes = partition_longitudes(raw)
    nominal_nakshatras: dict[str, dict[str, Any]] = {
        p: dict(nakshatra(lon))
        for p, lon in {**nominal_longitudes, "ascendant": raw["ascendant"]}.items()
    }
    charts = {
        f"d{d}": divisional_chart(raw, d, partition_longitudes_map=nominal_longitudes)
        for d in SHODASHAVARGA_DIVISIONS
    }
    ashtakavarga = ashtakavarga_for_charts(charts, profile=ashtakavarga_profile)
    chalit = bhava_chalit(raw["longitudes"], raw["ascendant"], raw["midheaven"])
    shadbala_bundle = calculate_shadbala_bundle(
        raw,
        birth.longitude,
        birth.latitude,
        saptavargaja_profile=saptavargaja_profile,
        drekkana_profile=drekkana_profile,
        cheshta_model=cheshta_model,
        local_tz=birth.local_datetime.tzinfo,
        ephemeris_policy=ephemeris_policy,
    )
    solar_ctx = shadbala_bundle["solar_context"]
    panchanga = compute_panchanga(
        nominal_longitudes["sun"],
        nominal_longitudes["moon"],
        dict(nominal_nakshatras["moon"]),
        local_datetime=birth.local_datetime,
        solar_context=solar_ctx,
        sun_speed=raw["speeds"]["sun"],
        moon_speed=raw["speeds"]["moon"],
        jd_ut1=raw["julian_day_ut1"],
        jd_tt=raw["julian_day_tt"],
        ayanamsa=ayanamsa,
        ephemeris_policy=ephemeris_policy,
    )
    yogas = evaluate_yogas(raw["longitudes"], raw["ascendant"])
    karakas = chara_karakas(raw["longitudes"])
    arudhas = arudha_padas(raw["longitudes"], raw["ascendant"])
    upagrahas = upagrahas_and_special_lagnas(
        sun_longitude=raw["longitudes"]["sun"],
        ascendant=raw["ascendant"],
        jd_ut1=raw["julian_day_ut1"],
        birth_latitude=birth.latitude,
        birth_longitude=birth.longitude,
        ayanamsa=ayanamsa,
        solar_context=solar_ctx,
        ephemeris_policy=ephemeris_policy,
    )

    angle_def = raw.get("angle_definition")
    asc_status = raw["ascendant_status"]
    asc_resolved = raw["ascendant_resolved"]
    if angle_def is not None:
        charts["d1"]["ascendant_status"] = asc_status
        charts["d1"]["ascendant_resolved"] = asc_resolved
        charts["d1"]["angle_definition"] = angle_def
        charts["d1"]["ascendant"]["status"] = asc_status
        charts["d1"]["ascendant"]["ascendant_resolved"] = asc_resolved
        nominal_nakshatras["ascendant"]["status"] = asc_status
        nominal_nakshatras["ascendant"]["ascendant_resolved"] = asc_resolved
        chalit["ascendant_status"] = asc_status
        chalit["ascendant_resolved"] = asc_resolved
        chalit["angle_definition"] = angle_def
        ashtakavarga["ascendant_status"] = asc_status
        ashtakavarga["ascendant_resolved"] = asc_resolved
        ashtakavarga["angle_definition"] = angle_def
        if not asc_resolved:
            ashtakavarga["status"] = "qualified"
            if isinstance(shadbala_bundle.get("strengths"), dict):
                dig = shadbala_bundle["strengths"].get("dig_bala")
                if isinstance(dig, dict):
                    dig["status"] = "qualified"
                    dig["ascendant_resolved"] = False
                    dig["ascendant_status"] = asc_status
        yogas["ascendant_status"] = asc_status
        yogas["ascendant_resolved"] = asc_resolved
        yogas["angle_definition"] = angle_def

    sensitivity: dict[str, Any] = {
        "status": "not_assessed",
        "uncertainty_minutes": birth_time_uncertainty_minutes,
    }
    if birth_time_uncertainty_minutes is not None:
        offsets = uncertainty_sample_offsets(birth_time_uncertainty_minutes)
        alts: dict[str, dict[str, list[dict[str, Any]]]] = {
            f"d{d}": {p: [] for p in GRAHAS} for d in SHODASHAVARGA_DIVISIONS
        }
        seen_signs: dict[str, dict[str, set[tuple[str, int]]]] = {
            f"d{d}": {p: set() for p in GRAHAS} for d in SHODASHAVARGA_DIVISIONS
        }
        nak_counts: dict[str, dict[tuple[int, int], dict[str, Any]]] = {
            p: {} for p in GRAHAS
        }
        base_tt = birth.time_scales.tt
        if base_tt is None:
            raise ValueError("印占不以缺失的 TT 时间尺度计算星位。")
        for off in offsets:
            if off == 0.0:
                s_raw, s_lons = raw, nominal_longitudes
            else:
                s_moment = PhysicalEpoch.from_tt(
                    TTInstant(base_tt.days + Fraction(off) / 86400)
                )
                s_raw = positions(
                    birth,
                    moment=s_moment,
                    node_mode=node_mode,
                    ephemeris_policy=ephemeris_policy,
                    cheshta_model="unadjudicated",
                    ayanamsa=ayanamsa,
                )
                s_lons = partition_longitudes(s_raw)
            s_asc = s_raw["ascendant"]
            for d in SHODASHAVARGA_DIVISIONS:
                div_key = f"d{d}"
                asc_sign = varga_sign(s_asc, d)
                div_alts = alts[div_key]
                div_seen = seen_signs[div_key]
                for pid in GRAHAS:
                    psign = varga_sign(s_lons[pid], d)
                    sign_name = SIGNS[psign]
                    house = (psign - asc_sign) % 12 + 1
                    state_key = (sign_name, house)
                    if state_key not in div_seen[pid]:
                        div_seen[pid].add(state_key)
                        div_alts[pid].append({"sign": sign_name, "house": house})
            for p in GRAHAS:
                nk = nakshatra(s_lons[p])
                key = (nk["index"], nk["pada"])
                if key not in nak_counts[p]:
                    nak_counts[p][key] = {**nk, "sample_count": 0}
                nak_counts[p][key]["sample_count"] += 1
        sensitivity = {
            "status": "assessed",
            "uncertainty_minutes": birth_time_uncertainty_minutes,
            "sample_count": len(offsets),
            "alternatives": alts,
            "nakshatra_alternatives": {
                p: list(v.values()) for p, v in nak_counts.items()
            },
        }

    if not asc_resolved:
        nominal_nakshatras["ascendant"] = {
            "index": None,
            "name": None,
            "lord": None,
            "pada": None,
            "fraction_elapsed": None,
            "status": asc_status,
            "ascendant_resolved": False,
        }
        d1_asc = charts["d1"].get("ascendant")
        if isinstance(d1_asc, dict):
            d1_asc["longitude"] = None
            d1_asc["sign"] = None
            d1_asc["sign_zh"] = None
            d1_asc["degree_in_sign"] = None
        charts["d1"]["houses"] = None
        for pt in charts["d1"].get("planets") or ():
            if isinstance(pt, dict):
                pt["house"] = None
        chalit["status"] = "qualified"
        chalit["cusps"] = []
        chalit["bhavas"] = []
        chalit["placements"] = {}
        chalit["shifted_planets"] = []
        for d in SHODASHAVARGA_DIVISIONS:
            div_key = f"d{d}"
            if div_key == "d1" or div_key not in charts:
                continue
            vc = charts[div_key]
            if isinstance(vc, dict):
                vc["ascendant_status"] = asc_status
                vc["ascendant_resolved"] = asc_resolved
                if isinstance(vc.get("ascendant"), dict):
                    vc["ascendant"]["longitude"] = None
                    vc["ascendant"]["sign"] = None
                    vc["ascendant"]["sign_zh"] = None
                    vc["ascendant"]["degree_in_sign"] = None
                vc["houses"] = None
                for pt in vc.get("planets") or ():
                    if isinstance(pt, dict):
                        pt["house"] = None

    return {
        "status": "complete" if asc_resolved else "partial",
        **(
            {
                "unavailable_fields": [
                    "rising_nakshatra",
                    "ascendant",
                    "houses",
                    "bhava_chalit",
                    "arudha_padas",
                    "strengths.dig_bala",
                ]
            }
            if not asc_resolved
            else {}
        ),
        "ruleset_id": RULESET,
        "ayanamsa": ayanamsa,
        "ayanamsa_degrees": raw["ayanamsa_degrees"],
        "moon_nakshatra": nominal_nakshatras["moon"]["name"],
        "rising_nakshatra": (
            nominal_nakshatras["ascendant"]["name"] if asc_resolved else None
        ),
        **(
            {
                "rising_nakshatra_status": asc_status,
                "ascendant_status": asc_status,
                "angle_definition": angle_def,
            }
            if angle_def is not None
            else {}
        ),
        "panchanga": panchanga,
        "profile": {
            "engine": "swisseph_api",
            "zodiac": "sidereal",
            "ayanamsa": ayanamsa,
            "ayanamsa_id": raw["ayanamsa_id"],
            "house_system": "whole_sign",
            "node_mode": node_mode,
            "ascendant_status": asc_status,
            "ascendant_resolved": asc_resolved,
            **({"angle_definition": angle_def} if angle_def is not None else {}),
            "swisseph_version": raw["swisseph_version"],
            "ephemeris_model": raw["ephemeris_model"],
            "ephemeris_models": raw["ephemeris_models"],
            "ephemeris_by_body": raw["ephemeris_by_body"],
            "physical_ephemeris_source": raw["physical_ephemeris_source"],
            "julian_day_ut1": raw["julian_day_ut1"],
            "julian_day_tt": raw["julian_day_tt"],
            "julian_day_utc": raw["julian_day_utc"],
            "time_scale_context": raw["time_scale_context"],
            "saptavargaja_profile": saptavargaja_profile,
            "drekkana_profile": drekkana_profile,
            "cheshta_model": cheshta_model,
        },
        "nakshatras": nominal_nakshatras,
        "charts": charts,
        "bhava_chalit": chalit,
        "strengths": shadbala_bundle["strengths"],
        "ashtakavarga": ashtakavarga,
        "yogas": yogas,
        "chara_karakas": karakas,
        "arudha_padas": arudhas if asc_resolved else None,
        "upagrahas": upagrahas,
        "birth_time_sensitivity": sensitivity,
    }
