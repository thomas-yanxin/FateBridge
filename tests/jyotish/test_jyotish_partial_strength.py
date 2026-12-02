"""Complete 6-fold Parashari Shadbala, Ishta/Kashta Phala, Raman Planetary War, and Bhava Bala."""

from __future__ import annotations

import math

import pytest

from fatebridge.core.astro.birth import build_astro_birth_info
from fatebridge.core.contracts.jyotish import VedicChartOutput
from fatebridge.core.jyotish.ephemeris import positions
from fatebridge.core.jyotish.shadbala import (
    BIMBA,
    PLANETS,
    REQUIRED_SHADBALA_RUPA,
    calculate_shadbala_bundle,
    compute_kala_and_cheshta,
    compute_sthana_bala,
)
from fatebridge.services.jyotish import calculate_vedic_chart
from tests.fixtures.surface_payloads import astro_payload


def test_complete_shadbala_profiles_and_ishta_kashta_and_bhava_bala() -> None:
    birth = build_astro_birth_info(**astro_payload())
    raw = positions(
        birth, ayanamsa="lahiri", node_mode="mean", cheshta_model="simon1994_j2000"
    )

    santh = calculate_shadbala_bundle(
        raw,
        birth.longitude,
        birth.latitude,
        saptavargaja_profile="santhanam_27",
        drekkana_profile="santhanam_27_6",
    )
    raman = calculate_shadbala_bundle(
        raw,
        birth.longitude,
        birth.latitude,
        saptavargaja_profile="raman_30",
        drekkana_profile="raman_36",
    )

    shad = santh["strengths"]["shadbala_assessment"]
    assert shad["status"] == "complete"
    assert len(shad["computed"]) == 6
    for p in PLANETS:
        assert math.isfinite(shad["total_virupa"][p])
        assert shad["total_rupa"][p] == pytest.approx(
            shad["total_virupa"][p] / 60.0, abs=1e-3
        )
        assert isinstance(shad["is_strong"][p], bool)
        assert shad["required_rupa"][p] == REQUIRED_SHADBALA_RUPA[p]
        ik = shad["ishta_kashta"][p]
        assert 0.0 <= ik["ishta_phala"] <= 60.0
        assert 0.0 <= ik["kashta_phala"] <= 60.0

    # Different profiles must yield distinct Saptavargaja / Drekkana values
    assert (
        santh["strengths"]["sthana_bala"]["summary"]["sun"]["total_virupa"]
        != raman["strengths"]["sthana_bala"]["summary"]["sun"]["total_virupa"]
        or santh["strengths"]["sthana_bala"]["summary"]["venus"]["total_virupa"]
        != raman["strengths"]["sthana_bala"]["summary"]["venus"]["total_virupa"]
    )

    # 12 houses Bhava Bala
    bhava = santh["strengths"]["bhava_bala"]
    assert len(bhava) == 12
    assert [row["house"] for row in bhava] == list(range(1, 13))
    for row in bhava:
        assert math.isfinite(row["total_virupa"])
        assert row["total_rupa"] == pytest.approx(row["total_virupa"] / 60.0, abs=1e-3)


def test_raman_76_77_planetary_war_exact_formula() -> None:
    birth = build_astro_birth_info(**astro_payload())
    raw = positions(birth)
    # Place Mars at 40.2° and Jupiter at 40.7° (0.5° separation -> lower longitude Mars wins)
    raw["longitudes"]["mars"] = 40.2
    raw["longitudes"]["jupiter"] = 40.7
    sthana = compute_sthana_bala(raw["longitudes"], raw["ascendant"])
    dig = {p: 30.0 for p in PLANETS}
    kala, _, _ = compute_kala_and_cheshta(
        raw,
        {"day_lord": "sun", "hora_lord": "sun", "tribhaga_lord": "sun"},
        sthana,
        dig,
        birth.longitude,
    )
    war = kala["war_pairs"]
    assert len(war) == 1
    assert war[0]["winner"] == "mars"
    assert war[0]["loser"] == "jupiter"
    assert war[0]["separation_deg"] == pytest.approx(0.5, abs=1e-4)
    assert kala["components"]["yuddha_bala"]["mars"] == pytest.approx(
        -kala["components"]["yuddha_bala"]["jupiter"], abs=1e-4
    )
    assert kala["components"]["yuddha_bala"]["mars"] > 0.0
    assert BIMBA["jupiter"] == 190.4


def test_partial_shadbala_when_solar_day_unbracketed_does_not_fabricate() -> None:
    birth = build_astro_birth_info(**astro_payload())
    raw = positions(birth)
    sthana = compute_sthana_bala(raw["longitudes"], raw["ascendant"])
    dig = {p: 30.0 for p in PLANETS}
    kala, cheshta, _ = compute_kala_and_cheshta(raw, {}, sthana, dig, birth.longitude)
    assert kala["status"] == "partial"
    assert kala["missing_components"] == ["tribhaga_bala", "dina_bala", "hora_bala"]
    assert cheshta["status"] == "complete"
    for comp_name in ("tribhaga_bala", "dina_bala", "hora_bala"):
        assert all(v is None for v in kala["components"][comp_name].values())
    assert all(v is None for v in kala["summary"].values())

    polar_chart = calculate_vedic_chart(
        **{
            **astro_payload(),
            "birth_month": 12,
            "birth_day": 21,
            "birth_latitude": 75.0,
        }
    )
    VedicChartOutput.model_validate(polar_chart)
    strengths = polar_chart["strengths"]
    assert strengths["kala_bala"]["status"] == "partial"
    assert strengths["kala_bala"]["missing_components"] == [
        "tribhaga_bala",
        "dina_bala",
        "hora_bala",
    ]
    assert strengths["kala_bala"]["components"]["tribhaga_bala"]["jupiter"] is None
    shad = strengths["shadbala_assessment"]
    assert shad["status"] == "partial"
    assert shad["partial"] == ["kala_bala"]
    assert shad["missing"] == ["tribhaga_bala", "dina_bala", "hora_bala"]
    assert all(shad["total_virupa"][p] is None for p in PLANETS)
    assert all(shad["total_rupa"][p] is None for p in PLANETS)
    assert all(shad["is_strong"][p] is None for p in PLANETS)
    assert all(math.isfinite(shad["ishta_kashta"][p]["ishta_phala"]) for p in PLANETS)
    for row in strengths["bhava_bala"]:
        assert row["status"] == "partial"
        assert row["bhavadhipati_bala"] is None
        assert row["total_virupa"] is None
        assert row["total_rupa"] is None
        assert math.isfinite(row["bhava_digbala"])
