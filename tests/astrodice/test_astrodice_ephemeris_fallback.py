"""A single failed body must not replace the native sky of all other bodies."""

from itertools import product

import pytest

from fatebridge.core.astro import ephemeris, runtime
from fatebridge.core.astro.geometry import combine_longitudes
from fatebridge.core.astro.orbits import (
    MEAN_NODE_MODEL,
    ORBITAL_MODEL,
    ApproximateEphemeris,
)
from fatebridge.core.astro.otherbu import build_otherbu_result
from fatebridge.core.astro.reference import PLANET_SEQUENCE
from fatebridge.utils.astro_vocab import canonical_body_id

FACES = {"planet": "jupiter", "sign": "aries", "house": 0}
SKY = {
    "date": "2024-03-20",
    "time": "06:30",
    "timezone": "UTC",
    "latitude": 51.5,
    "longitude": 0,
}
APPROXIMATE = ORBITAL_MODEL


@pytest.mark.skipif(
    runtime.swe is None, reason="Independent Moshier reference required"
)
@pytest.mark.parametrize(
    "year,month", list(product((1900, 1950, 2000, 2026, 2050, 2099), (1, 7)))
)
def test_pluto_fallback_is_geocentric_against_independent_moshier(year, month) -> None:
    """Same twelve dates, stricter 60-arcsecond apparent-position control."""

    with runtime.preserve_ephemeris_path():
        jd = runtime.swe.julday(year, month, 1, 12)
        tt = jd + runtime.ephemeris_call("deltat_ex", jd, runtime.swe.FLG_MOSEPH)
        reference, flags = runtime.ephemeris_call(
            "calc",
            tt,
            runtime.swe.PLUTO,
            runtime.swe.FLG_MOSEPH,
        )
    assert flags & runtime.swe.FLG_MOSEPH
    actual = ApproximateEphemeris(jd, tt).state("pluto")
    longitude_error = (actual["longitude"] - reference[0] + 180) % 360 - 180
    assert abs(longitude_error) <= 60 / 3600
    assert abs(actual["latitude"] - reference[1]) <= 60 / 3600


@pytest.mark.parametrize(
    "failed_planet,zodiac_type",
    list(product(PLANET_SEQUENCE, ["tropical", "sidereal"])),
)
def test_single_failure_preserves_every_other_native_longitude(
    monkeypatch: pytest.MonkeyPatch, failed_planet, zodiac_type
) -> None:
    complete = build_otherbu_result(
        **FACES, **SKY, zodiac_type=zodiac_type, house_system="whole_sign"
    )
    original = ephemeris._swisseph_planet_state
    called = []

    def selective(planet, *args, **kwargs):
        called.append(planet)
        return None if planet == failed_planet else original(planet, *args, **kwargs)

    monkeypatch.setattr(ephemeris, "_swisseph_planet_state", selective)
    partial = build_otherbu_result(
        **FACES, **SKY, zodiac_type=zodiac_type, house_system="whole_sign"
    )
    assert called == list(PLANET_SEQUENCE)
    expected = {p["id"]: p for p in complete["chart"]["chart"]["objects"]}
    actual = {p["id"]: p for p in partial["chart"]["chart"]["objects"]}
    failed_id = canonical_body_id(failed_planet)
    for name in PLANET_SEQUENCE:
        body_id = canonical_body_id(name)
        if name != failed_planet:
            assert actual[body_id] == expected[body_id]
        else:
            pass
    if failed_id not in {"sun", "moon"}:
        assert actual["fortune"] == expected["fortune"]
    else:
        pass
    if failed_id != "north_node":
        assert actual["south_node"] == expected["south_node"]
    else:
        pass
    profile = partial["chart"]["params"]["chart_profile"]
    assert profile["engine_precision"] == "mixed_precision_runtime_model"
    assert profile["engine_backend"] == "swisseph_api_with_analytic_fallback"
    # A failed analytical node changes computation quality, but does not mix
    # the physical planets' vector ephemerides. Keep both claims testable.
    expected_model = (
        complete["chart"]["params"]["chart_profile"]["ephemeris_model"]
        if failed_id == "north_node"
        else "mixed"
    )
    assert profile["ephemeris_model"] == expected_model
    assert profile["orbital_fallback"]["approximate_planets"] == [failed_id]
    models = profile["planetary_models"]
    assert models[failed_id] == (
        MEAN_NODE_MODEL if failed_id == "north_node" else APPROXIMATE
    )
    assert all(models[name] != APPROXIMATE for name in models if name != failed_id)
    assert profile["orbital_fallback"]["note_zh"]
    if zodiac_type == "sidereal":
        methods = profile["sidereal_planetary_methods"]
        assert methods[failed_id] == "ayanamsha_offset_approximation"
        assert all(
            methods[name] == "swisseph_calc_sidereal_lahiri"
            for name in methods
            if name != failed_id
        )
        assert profile["sidereal_position_method"] == (
            "mixed_native_lahiri_and_ayanamsha_offset_approximation"
        )
    else:
        pass
    for key in [
        "symbolic_details",
        "dice_chart",
    ]:
        assert partial[key] == complete[key]
    assert "rulesets" not in partial


@pytest.mark.parametrize("zodiac_type", ["tropical", "sidereal"])
def test_fallback_sidereal_coordinates_have_the_declared_offset_method(
    monkeypatch: pytest.MonkeyPatch, zodiac_type: str
) -> None:
    original = ephemeris._swisseph_planet_state
    monkeypatch.setattr(
        ephemeris,
        "_swisseph_planet_state",
        lambda name, *a, **kw: None if name == "pluto" else original(name, *a, **kw),
    )
    tropical = build_otherbu_result(
        **FACES, **SKY, zodiac_type="tropical", house_system="whole_sign"
    )
    current = build_otherbu_result(
        **FACES, **SKY, zodiac_type=zodiac_type, house_system="whole_sign"
    )
    assert current["chart"]["params"]["chart_profile"]["orbital_fallback"][
        "approximate_planets"
    ] == ["pluto"]
    a = next(p for p in tropical["chart"]["chart"]["objects"] if p["id"] == "pluto")
    b = next(p for p in current["chart"]["chart"]["objects"] if p["id"] == "pluto")
    offset = (
        current["chart"]["params"]["chart_profile"].get(
            "ayanamsa", current["chart"]["params"]["chart_profile"].get("ayanamsha", 0)
        )
        if zodiac_type == "sidereal"
        else 0
    )
    assert b["longitude"] == combine_longitudes(a["longitude"], -offset)


def test_all_failures_return_explicit_per_body_approximation_without_claiming_native(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ephemeris, "_swisseph_planet_state", lambda *a, **kw: None)
    result = build_otherbu_result(**FACES, **SKY, house_system="whole_sign")
    profile = result["chart"]["params"]["chart_profile"]
    assert profile["engine_precision"] == "approximate_orbital_model"
    assert profile["engine_backend"] == "fatebridge_analytic_ephemerides"
    assert profile["ephemeris_model"] == APPROXIMATE
    assert set(profile["planetary_models"].values()) == {APPROXIMATE, MEAN_NODE_MODEL}
    assert profile["orbital_fallback"]["approximate_planets"] == [
        canonical_body_id(p) for p in PLANET_SEQUENCE
    ]
    assert len(result["chart"]["chart"]["objects"]) == 13


def test_no_runtime_uses_the_same_declared_approximation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runtime, "swe", None)
    result = build_otherbu_result(**FACES, **SKY, house_system="whole_sign")
    profile = result["chart"]["params"]["chart_profile"]
    assert set(profile["planetary_models"].values()) == {APPROXIMATE, MEAN_NODE_MODEL}
    assert profile["orbital_fallback"]["time_argument"] == "TT"
    assert profile["orbital_fallback"]["tt_source"] == "chart_tt"


def test_fully_native_sky_has_no_orbital_fallback_claim() -> None:
    result = build_otherbu_result(**FACES, **SKY, house_system="whole_sign")
    assert "orbital_fallback" not in result["chart"]["params"]["chart_profile"]
