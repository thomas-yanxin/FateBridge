"""Jyotish core calculations, PyJHora/Rao oracles, new dashas/yogas/pinda, and benchmarks."""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

import fatebridge
from fatebridge.application.description import describe_brief_spec
from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.core.astro import runtime
from fatebridge.core.astro.birth import build_astro_birth_info
from fatebridge.core.contracts.astro import VedicChartOutput, VimshottariDashaOutput
from fatebridge.core.jyotish.ashtakavarga import (
    calculate_aiyar,
    calculate_rao,
    reduce_pinda,
)
from fatebridge.core.jyotish.dasha import (
    YEAR_DAYS,
    ashtottari_dasha,
    chara_dasha,
    nakshatra,
    vimshottari,
    yogini_dasha,
)
from fatebridge.core.jyotish.jyotish import build_india
from fatebridge.core.jyotish.vargas import (
    GRAHAS,
    SHODASHAVARGA_DIVISIONS,
    dignity,
    divisional_chart,
    varga_longitude,
)
from fatebridge.core.jyotish.yogas import upagrahas_and_special_lagnas
from fatebridge.services.jyotish import (
    calculate_vedic_chart,
    calculate_vimshottari,
)
from fatebridge.services.tool_catalog import all_catalog
from tests.fixtures.surface_payloads import astro_payload

UTC = timezone.utc
BIRTH = datetime(2000, 4, 28, 9, 50, tzinfo=UTC)


@pytest.mark.parametrize(
    "longitude,division,sign", [(71, 9, 9), (229, 9, 8), (70, 10, 5), (229, 10, 9)]
)
def test_pvr_textbook_examples_16_and_17(
    longitude: int, division: int, sign: int
) -> None:
    assert int(varga_longitude(longitude, division) // 30) == sign


def test_pvr_example_50_birth_balance_and_complete_first_major() -> None:
    result = vimshottari(BIRTH, 302 + 23 / 60, BIRTH, year_basis="savana_360")
    assert result["seed"]["name"] == "Dhanishta"
    assert result["seed"]["pada"] == 3
    assert result["seed"]["lord"] == "mars"
    assert result["birth_balance"]["remaining_years"] == pytest.approx(2.24875)
    end = datetime.fromisoformat(result["birth_balance"]["major_end"])
    assert end - BIRTH == timedelta(days=809, hours=13, minutes=12)
    assert result["current_sub"]["lord"] == "ketu"
    first = result["timeline"][0]
    assert first["antardashas"][0]["lord"] == "mars"
    assert datetime.fromisoformat(first["antardashas"][0]["start"]) < BIRTH


@pytest.mark.parametrize("basis", YEAR_DAYS)
def test_all_major_and_subperiod_boundaries_are_contiguous_and_half_open(
    basis: str,
) -> None:
    result = vimshottari(BIRTH, 302 + 23 / 60, BIRTH, year_basis=basis)
    periods = result["timeline"]
    for i, major in enumerate(periods):
        start, end = map(datetime.fromisoformat, [major["start"], major["end"]])
        if i:
            assert periods[i - 1]["end"] == major["start"]
        assert major["antardashas"][0]["start"] == major["start"]
        assert major["antardashas"][-1]["end"] == major["end"]
        for j, sub in enumerate(major["antardashas"]):
            if j:
                assert major["antardashas"][j - 1]["end"] == sub["start"]
            boundary = datetime.fromisoformat(sub["start"])
            if boundary >= BIRTH:
                at = vimshottari(BIRTH, 302 + 23 / 60, boundary, year_basis=basis)
                assert at["current_major"]["lord"] == major["lord"]
                assert at["current_sub"]["lord"] == sub["lord"]
                before = vimshottari(
                    BIRTH,
                    302 + 23 / 60,
                    boundary - timedelta(microseconds=1),
                    year_basis=basis,
                )
                assert (
                    before["current_major"]["lord"],
                    before["current_sub"]["lord"],
                ) != (
                    major["lord"],
                    sub["lord"],
                )
        assert (end - start).total_seconds() == pytest.approx(
            major["duration_years"] * YEAR_DAYS[basis] * 86400
        )


def test_nakshatra_and_varga_wrap_and_exact_boundaries() -> None:
    assert nakshatra(0)["lord"] == "ketu"
    assert nakshatra(360) == nakshatra(0)
    assert nakshatra(40)["index"] == 4
    assert nakshatra(10)["pada"] == 4
    assert nakshatra(120)["index"] == 10
    for d in [1, 9, 10]:
        assert varga_longitude(360, d) == varga_longitude(0, d)
        assert 0 <= varga_longitude(359.9999999, d) < 360
    assert varga_longitude(3, 10) == 30
    assert varga_longitude(30, 10) == 270
    assert 0 <= varga_longitude(10, 60) < 360
    with pytest.raises(ValueError):
        varga_longitude(10, 99)


def test_graha_drishti_and_node_doctrine() -> None:
    raw = {"ascendant": 0.0, "longitudes": {p: 0.0 for p in GRAHAS}}
    chart = divisional_chart(raw, 1)
    assert [h["lord"] for h in chart["houses"]] == [
        "mars",
        "venus",
        "mercury",
        "moon",
        "sun",
        "mercury",
        "venus",
        "mars",
        "jupiter",
        "saturn",
        "saturn",
        "jupiter",
    ]
    for planet, houses in {
        "mars": [4, 7, 8],
        "jupiter": [5, 7, 9],
        "saturn": [3, 7, 10],
        "sun": [7],
    }.items():
        assert [
            a["target_house"]
            for a in chart["graha_aspects"]
            if a["from_planet"] == planet
        ] == houses
    assert not any(a["from_planet"] in {"rahu", "ketu"} for a in chart["graha_aspects"])
    assert dignity("rahu", 10)["state"] == "not_assigned"
    assert dignity("mercury", 5) == {"state": "exalted", "own_sign": True}
    assert dignity("sun", 6)["state"] == "debilitated"


def test_pyjhora_bphs_delhi_oracle_and_new_vedic_features() -> None:
    """§6 Oracle #1: 1990-05-15T14:30:00+05:30, New Delhi (lat=28.6139, lon=77.2090)."""
    t0 = time.perf_counter()
    res = calculate_vedic_chart(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_minute=30,
        birth_timezone="+05:30",
        birth_longitude=77.2090,
        birth_latitude=28.6139,
        ayanamsa="lahiri",
        node_mode="mean",
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert (
        elapsed_ms < 50.0
    )  # comfortably <20 ms after warmup; strict budget <50ms in test process

    assert "vedic_chart" not in res
    assert "ayanamsha" not in res
    assert 23.72 < res["ayanamsa_degrees"] < 23.73
    d1 = res["charts"]["d1"]
    assert 151.8 < d1["ascendant"]["longitude"] < 152.1
    assert d1["ascendant"]["id"] == "ascendant"
    assert d1["ascendant"]["sign"] == "virgo"
    moon = next(p for p in d1["planets"] if p["id"] == "moon")
    assert 271.8 < moon["longitude"] < 272.0
    assert isinstance(moon["retrograde"], bool)
    assert isinstance(moon["longitude_speed"], float)
    assert "orb" in moon["physical_state"]["combustion"]
    assert "orb_deg" not in moon["physical_state"]["combustion"]
    assert res["moon_nakshatra"] == "Uttara Ashadha"
    assert res["nakshatras"]["moon"]["pada"] == 2
    assert res["nakshatras"]["moon"]["lord"] == "sun"

    panch = res["panchanga"]
    assert panch["tithi"]["paksha"] == "krishna"
    assert panch["tithi"]["name"] == "Shashthi"
    assert panch["tithi"]["lord"] == "venus"
    assert 241.0 < panch["tithi"]["elongation_degrees"] < 241.7
    assert panch["vara"]["name"] == "Mangalavara"
    assert panch["vara"]["weekday"] == "tuesday"
    assert panch["vara"]["lord"] == "mars"
    assert panch["yoga"]["name"] == "Shubha"
    assert panch["karana"]["name"] == "Gara"

    # Complete Shadbala, Ishta/Kashta, Bhava Bala, Bhava Chalit, Yogas, Arudhas, Karakas, Upagrahas
    shad = res["strengths"]["shadbala_assessment"]
    assert shad["status"] == "complete"
    assert all(
        isinstance(shad["total_virupa"][p], float)
        for p in ("sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn")
    )
    assert len(res["strengths"]["bhava_bala"]) == 12
    assert len(res["bhava_chalit"]["bhavas"]) == 12
    assert len(res["chara_karakas"]) == 7
    assert [k["karaka"] for k in res["chara_karakas"]] == [
        "ak",
        "amk",
        "bk",
        "mk",
        "pk",
        "gk",
        "dk",
    ]
    assert "al" in res["arudha_padas"] and "ul" in res["arudha_padas"]
    assert set(res["ashtakavarga"]["charts"]) == {
        f"d{d}" for d in SHODASHAVARGA_DIVISIONS
    }
    assert res["upagrahas"]["gulika"] is not None
    assert "yogas" in res["yogas"]

    # Default delivery size check (<=10 KiB) & lossless include=["*"]
    vedic_spec = next(s for s in all_catalog() if s.name == "vedic_chart")
    vedic_raw = execute_with_receipt(
        vedic_spec,
        vedic_spec.request_model.model_validate(
            {
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 14,
                "birth_minute": 30,
                "birth_timezone": "+05:30",
                "birth_longitude": 77.2090,
                "birth_latitude": 28.6139,
                "ayanamsa": "lahiri",
                "node_mode": "mean",
            }
        ),
    )
    vedic_default = deliver_response(deepcopy(vedic_raw), spec=vedic_spec)
    assert len(json.dumps(vedic_default, ensure_ascii=False).encode("utf-8")) <= 10240
    assert "ashtakavarga" in vedic_default["run_metadata"]["omitted_views"]
    vedic_full = deliver_response(deepcopy(vedic_raw), spec=vedic_spec, include=["*"])
    assert {k: v for k, v in vedic_full.items() if k != "run_metadata"} == {
        k: v for k, v in vedic_raw.items() if k != "run_metadata"
    }
    vedic_strength = deliver_response(
        deepcopy(vedic_raw), spec=vedic_spec, include=["strengths"]
    )
    assert vedic_strength["strengths"] == vedic_raw["strengths"]


def test_five_ayanamsas_and_all_dasha_systems() -> None:
    shifts = {}
    for ay in ("lahiri", "true_citra", "raman", "kp", "true_pushya"):
        r = calculate_vedic_chart(
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            birth_hour=14,
            birth_minute=30,
            birth_timezone="+05:30",
            birth_longitude=77.209,
            birth_latitude=28.6139,
            ayanamsa=ay,
        )
        shifts[ay] = r["ayanamsa_degrees"]
    assert len(set(round(v, 4) for v in shifts.values())) == 5

    t0 = time.perf_counter()
    dasha_res = calculate_vimshottari(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_minute=30,
        birth_timezone="+05:30",
        birth_longitude=77.209,
        birth_latitude=28.6139,
        analysis_year=2026,
        analysis_month=5,
        analysis_day=15,
        year_basis="julian_365_25",
        dasha_depth=4,
    )
    assert (time.perf_counter() - t0) * 1000.0 < 50.0
    assert "vimshottari" not in dasha_res
    assert dasha_res["birth_balance"]["lord"] == "sun"
    assert dasha_res["birth_balance"]["remaining_years"] == pytest.approx(
        3.647824, abs=0.01
    )
    assert "yogini" in dasha_res and len(dasha_res["yogini"]["timeline"]) == 8
    assert all(
        "duration_years" in r and "years" not in r
        for r in dasha_res["yogini"]["timeline"]
    )
    assert "ashtottari" in dasha_res and len(dasha_res["ashtottari"]["timeline"]) == 8
    assert all(
        "duration_years" in r and "years" not in r
        for r in dasha_res["ashtottari"]["timeline"]
    )
    assert "chara" in dasha_res and len(dasha_res["chara"]["timeline"]) == 12
    assert all(
        "duration_years" in r and "years" not in r
        for r in dasha_res["chara"]["timeline"]
    )
    dasha_spec = next(s for s in all_catalog() if s.name == "vimshottari_dasha")
    dasha_raw = execute_with_receipt(
        dasha_spec,
        dasha_spec.request_model.model_validate(
            {
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 14,
                "birth_minute": 30,
                "birth_timezone": "+05:30",
                "birth_longitude": 77.209,
                "birth_latitude": 28.6139,
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
                "year_basis": "julian_365_25",
                "dasha_depth": 4,
            }
        ),
    )
    dasha_default = deliver_response(deepcopy(dasha_raw), spec=dasha_spec)
    assert len(json.dumps(dasha_default, ensure_ascii=False).encode("utf-8")) <= 10240
    assert "timeline" in dasha_default["run_metadata"]["omitted_views"]
    assert {"yogini", "ashtottari", "chara"} <= set(
        dasha_default["run_metadata"]["omitted_views"]
    )
    assert "Yogini" not in dasha_default["summary"]
    assert "Ashtottari" not in dasha_default["summary"]
    assert "Chara" not in dasha_default["summary"]
    dasha_full = deliver_response(deepcopy(dasha_raw), spec=dasha_spec, include=["*"])
    assert {k: v for k, v in dasha_full.items() if k != "run_metadata"} == {
        k: v for k, v in dasha_raw.items() if k != "run_metadata"
    }
    assert "Yogini" in dasha_full["summary"]
    assert "Ashtottari" in dasha_full["summary"]
    assert "Chara" in dasha_full["summary"]
    dasha_yogini = deliver_response(
        deepcopy(dasha_raw), spec=dasha_spec, include=["yogini"]
    )
    assert dasha_yogini["yogini"] == dasha_raw["yogini"]
    assert "Yogini" in dasha_yogini["summary"]
    assert "Ashtottari" not in dasha_yogini["summary"]
    assert "Chara" not in dasha_yogini["summary"]
    dasha_timeline = deliver_response(
        deepcopy(dasha_raw), spec=dasha_spec, include=["timeline"]
    )
    assert dasha_timeline["timeline"] == dasha_raw["timeline"]


def test_pinda_equal_count_none_cascade_fixed_and_aiyar_profile() -> None:
    signs = {
        "sun": 0,
        "moon": 1,
        "mars": 2,
        "mercury": 3,
        "jupiter": 4,
        "venus": 5,
        "saturn": 6,
        "ascendant": 0,
    }
    rao = calculate_rao(signs)
    aiyar = calculate_aiyar(signs)
    assert rao["samudaya_total"] == 337
    assert aiyar["samudaya_total"] == 337
    # Craft equal nonzero pair where sign 0 (Aries) occupied and sign 7 (Scorpio) empty: both values = 4 -> clears empty to 0 (no None)
    occ = {
        p: 0 for p in ("sun", "moon", "mars", "mercury", "jupiter", "venus", "saturn")
    }
    row = [4, 0, 0, 0, 0, 0, 0, 4, 0, 0, 0, 0]
    pinda = reduce_pinda(row, occ)
    assert pinda["sodhita"][7] == 0
    assert isinstance(pinda["rasi_pinda"], int)
    assert isinstance(pinda["sodhya_pinda"], int)


def test_birth_place_resolves_beijing_not_new_delhi_and_empty_place_falls_back() -> (
    None
):
    """Regression: birth_place='北京' must resolve Beijing coords/tz, never silent New Delhi."""
    base = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_place": "北京",
    }
    vedic_bj = fatebridge.run("vedic_chart", base)
    assert "error" not in vedic_bj
    assert vedic_bj["person_info"]["birth_timezone"] == "Asia/Shanghai"
    assert 116.0 < vedic_bj["person_info"]["birth_longitude"] < 117.0
    assert 39.5 < vedic_bj["person_info"]["birth_latitude"] < 40.5
    assert vedic_bj["person_info"]["birth_longitude"] != pytest.approx(77.2090)

    dasha_bj = fatebridge.run(
        "vimshottari_dasha",
        {**base, "analysis_year": 2026, "analysis_month": 5, "analysis_day": 15},
    )
    assert "error" not in dasha_bj
    assert dasha_bj["person_info"]["birth_timezone"] == "Asia/Shanghai"
    assert 116.0 < dasha_bj["person_info"]["birth_longitude"] < 117.0
    assert 39.5 < dasha_bj["person_info"]["birth_latitude"] < 40.5

    # Direct service call with birth_place="北京" also resolves Beijing
    direct_bj = calculate_vedic_chart(**base)
    assert 116.0 < direct_bj["person_info"]["birth_longitude"] < 117.0
    assert 39.5 < direct_bj["person_info"]["birth_latitude"] < 40.5

    # Omitting birth_place and coordinates falls back to New Delhi when timezone is supplied
    delhi_fallback = fatebridge.run(
        "vedic_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 14,
            "birth_minute": 30,
            "birth_timezone": "+05:30",
        },
    )
    assert delhi_fallback["person_info"]["birth_longitude"] == pytest.approx(77.2090)
    assert delhi_fallback["person_info"]["birth_latitude"] == pytest.approx(28.6139)


@pytest.mark.parametrize("year,month,day,hour", [(2024, 3, 10, 2), (2024, 11, 3, 1)])
def test_dst_nonexistent_and_ambiguous_birth_clocks_rejected(
    year: int, month: int, day: int, hour: int
) -> None:
    result = calculate_vimshottari(
        **{
            **astro_payload(),
            "birth_year": year,
            "birth_month": month,
            "birth_day": day,
            "birth_hour": hour,
            "birth_timezone": "America/New_York",
        },
        analysis_year=2026,
    )
    assert result["error_code"] == "validation_error"


@pytest.mark.native_engine_fault
def test_missing_ephemeris_fails_honestly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runtime, "swe", None)
    result = calculate_vimshottari(**astro_payload(), analysis_year=2026)
    assert "error" in result and "timeline" not in result


def test_parallel_native_positions_are_isolated() -> None:
    birth = build_astro_birth_info(**astro_payload())
    expected = build_india(birth)

    def calculate(i: int):
        if i % 2:
            with runtime.preserve_ephemeris_path():
                runtime.swe.set_sid_mode(runtime.swe.SIDM_FAGAN_BRADLEY)
        return build_india(birth)["charts"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(
            charts == expected["charts"] for charts in pool.map(calculate, range(12))
        )


def test_vedic_chart_truthful_summary_views_contract_and_polar_gulika() -> None:
    vedic_spec = next(s for s in all_catalog() if s.name == "vedic_chart")
    brief = describe_brief_spec(vedic_spec)
    assert brief["output_shape"]["summary"] == "str"
    assert "d9" in brief["evidence_views"]
    assert "d10" in brief["evidence_views"]

    payload = astro_payload()
    default_out = fatebridge.run("vedic_chart", payload)
    assert list(default_out["charts"].keys()) == ["d1"]
    assert re.search(r"\bd1\b", default_out["summary"], re.ASCII)
    assert not re.search(r"\bd9\b", default_out["summary"], re.ASCII)
    assert not re.search(r"\bd10\b", default_out["summary"], re.ASCII)
    VedicChartOutput.model_validate(default_out)

    d10_out = fatebridge.run("vedic_chart", payload, include=["d10"])
    d10_bytes = len(
        json.dumps(d10_out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    assert d10_bytes <= 20480
    assert set(d10_out["charts"].keys()) == {"d1", "d10"}
    assert re.search(r"\bd1\b", d10_out["summary"], re.ASCII)
    assert re.search(r"\bd10\b", d10_out["summary"], re.ASCII)
    assert not re.search(r"\bd9\b", d10_out["summary"], re.ASCII)

    d9_d10_out = fatebridge.run("vedic_chart", payload, include=["d9", "d10"])
    assert set(d9_d10_out["charts"].keys()) == {"d1", "d9", "d10"}
    assert all(
        re.search(rf"\b{code}\b", d9_d10_out["summary"], re.ASCII)
        for code in ("d1", "d9", "d10")
    )

    d30_out = fatebridge.run(
        "vedic_chart",
        payload,
        include=["charts.d30"],
    )
    assert set(d30_out["charts"].keys()) == {"d1", "d30"}
    assert re.search(r"\bd1\b", d30_out["summary"], re.ASCII)
    assert re.search(r"\bd30\b", d30_out["summary"], re.ASCII)
    assert not re.search(r"\bd9\b", d30_out["summary"], re.ASCII)

    summary_only = fatebridge.run("vedic_chart", payload, fields=["summary"])
    assert summary_only["summary"] == "印占本命。"
    d10_proj = fatebridge.run("vedic_chart", payload, fields=["summary", "charts.d10"])
    assert re.search(r"\bd10\b", d10_proj["summary"], re.ASCII)
    assert not re.search(r"\bd1\b", d10_proj["summary"], re.ASCII)
    assert not re.search(r"\bd9\b", d10_proj["summary"], re.ASCII)

    polar = upagrahas_and_special_lagnas(
        sun_longitude=25.0, ascendant=110.0, jd_ut1=2448027.0, solar_context={}
    )
    assert polar["gulika"] == {}
    polar_chart = calculate_vedic_chart(
        **{**payload, "birth_month": 12, "birth_day": 21, "birth_latitude": 75.0}
    )
    assert polar_chart["upagrahas"]["gulika"] == {}


def test_vimshottari_window_pratyantardasha_and_truthful_summary() -> None:
    dasha_spec = next(s for s in all_catalog() if s.name == "vimshottari_dasha")
    brief = describe_brief_spec(dasha_spec)
    assert brief["output_shape"]["summary"] == "str"
    assert "birth_time_sensitivity" in brief["evidence_views"]
    assert "_more_views" not in brief["evidence_views"]

    payload = astro_payload()
    as_of = "2026-10-22T12:00:00+08:00"
    default_out = fatebridge.run("vimshottari_dasha", payload, as_of=as_of)
    default_bytes = len(
        json.dumps(default_out, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
    )
    assert default_bytes <= 10240
    assert "次运已省略" in default_out["summary"]
    VimshottariDashaOutput.model_validate(default_out)

    # Unwindowed depth=3 only attaches pratyantardashas to the active AD
    raw_d3 = vimshottari(
        BIRTH, 302 + 23 / 60, datetime(2026, 10, 12, tzinfo=UTC), dasha_depth=3
    )
    ads_with_pd = [
        ad
        for md in raw_d3["timeline"]
        for ad in md["antardashas"]
        if "pratyantardashas" in ad
    ]
    assert len(ads_with_pd) == 1
    assert ads_with_pd[0]["lord"] == raw_d3["current_sub"]["lord"]
    assert len(ads_with_pd[0]["pratyantardashas"]) == 9
    assert ads_with_pd[0]["pratyantardashas"] == [
        {
            "lord": row["lord"],
            "major_lord": row["major_lord"],
            "antardasha_lord": ads_with_pd[0]["lord"],
            "start": row["start"],
            "end": row["end"],
            "duration_years": row["duration_years"],
        }
        for row in raw_d3["subdivisions"]["siblings_by_level"][1]["periods"]
    ]

    # Windowed depth=3 without include directly delivers AD + PD within budget
    w_start, w_end = "2025-01-01", "2028-12-31"
    win_out = fatebridge.run(
        "vimshottari_dasha",
        {
            **payload,
            "dasha_depth": 3,
            "window_start": w_start,
            "window_end": w_end,
        },
        as_of=as_of,
    )
    win_bytes = len(
        json.dumps(win_out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    assert win_bytes <= 16384
    assert "timeline.*.antardashas" not in win_out.get("run_metadata", {}).get(
        "omitted_fields", []
    )
    assert f"窗口 {w_start}..{w_end}" in win_out["summary"]
    assert "子子运" in win_out["summary"]
    VimshottariDashaOutput.model_validate(win_out)
    mds = win_out["timeline"]
    assert mds and all(
        md["end"][:10] >= w_start and md["start"][:10] <= w_end for md in mds
    )
    pds = [
        pd for md in mds for ad in md["antardashas"] for pd in ad["pratyantardashas"]
    ]
    assert pds and all(
        pd["end"][:10] >= w_start and pd["start"][:10] <= w_end for pd in pds
    )

    # Single-day window returns 1 MD, 1 AD, 1 PD
    day = "2026-10-12"
    day_out = fatebridge.run(
        "vimshottari_dasha",
        {**payload, "dasha_depth": 3, "window_start": day, "window_end": day},
        as_of=as_of,
    )
    assert len(day_out["timeline"]) == 1
    assert len(day_out["timeline"][0]["antardashas"]) == 1
    assert len(day_out["timeline"][0]["antardashas"][0]["pratyantardashas"]) == 1

    # Cycle k >= 1 (>120 years post-birth) windowing yields overlapping periods
    cycle1_out = fatebridge.run(
        "vimshottari_dasha",
        {
            **payload,
            "dasha_depth": 3,
            "window_start": "2150-01-01",
            "window_end": "2155-01-01",
        },
        as_of=as_of,
    )
    assert cycle1_out["timeline_scope"]["cycle_index"] == 1
    c1_mds = cycle1_out["timeline"]
    assert c1_mds and all(
        md["end"][:10] >= "2150-01-01" and md["start"][:10] <= "2155-01-01"
        for md in c1_mds
    )
    c1_pds = [
        pd for md in c1_mds for ad in md["antardashas"] for pd in ad["pratyantardashas"]
    ]
    assert c1_pds and all(
        pd["end"][:10] >= "2150-01-01" and pd["start"][:10] <= "2155-01-01"
        for pd in c1_pds
    )

    # Pre-birth window yields empty timeline cleanly without IndexError
    pre_out = fatebridge.run(
        "vimshottari_dasha",
        {**payload, "window_start": "1900-01-01", "window_end": "1905-01-01"},
        as_of=as_of,
    )
    assert pre_out["timeline"] == []
    assert "end" in pre_out["timeline_scope"]

    # Boundary exact-date overlap retention
    first_end = default_out["timeline"][0]["end"][:10]
    second_start = default_out["timeline"][1]["start"][:10]
    boundary_out = fatebridge.run(
        "vimshottari_dasha",
        {**payload, "window_start": first_end, "window_end": second_start},
        as_of=as_of,
    )
    assert len(boundary_out["timeline"]) >= 1

    # Defensive fields projection never crashes
    proj_tl = fatebridge.run(
        "vimshottari_dasha",
        {**payload, "dasha_depth": 3, "window_start": w_start, "window_end": w_end},
        as_of=as_of,
        fields=["timeline", "summary"],
    )
    assert "子子运" in proj_tl["summary"]
    proj_sum = fatebridge.run(
        "vimshottari_dasha", payload, as_of=as_of, fields=["summary"]
    )
    assert proj_sum["summary"] == "印占 Vimshottari 分期。"

    # Secondary dasha systems also support window filtering
    analysis_dt = datetime(2026, 10, 12, tzinfo=UTC)
    yg = yogini_dasha(
        BIRTH, 302 + 23 / 60, analysis_dt, window_start=w_start, window_end=w_end
    )
    assert all(
        r["end"][:10] >= w_start and r["start"][:10] <= w_end for r in yg["timeline"]
    )
    ash = ashtottari_dasha(
        BIRTH, 302 + 23 / 60, analysis_dt, window_start=w_start, window_end=w_end
    )
    assert all(
        r["end"][:10] >= w_start and r["start"][:10] <= w_end for r in ash["timeline"]
    )
    ch = chara_dasha(
        BIRTH,
        {p: float(i * 25) for i, p in enumerate(GRAHAS)},
        15.0,
        analysis_dt,
        window_start=w_start,
        window_end=w_end,
    )
    assert all(
        r["end"][:10] >= w_start and r["start"][:10] <= w_end for r in ch["timeline"]
    )
