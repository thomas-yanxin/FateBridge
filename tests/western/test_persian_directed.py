"""Persian direction chronology, dates and public calculation scope."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal, localcontext

from fatebridge.core.astro.astrology_lifespan import build_persian_directed_payload
from fatebridge.services.western_lifespan import calculate_persian_directed

# Natal inputs captured from 星阙's chart_1998_predictive.json. Keep the original
# object order for exact ties and the original floats for near ties.
_CAPTURE_BIRTH = dt.datetime(1998, 2, 20, 20, 48)
_CAPTURE_LONGITUDES: dict[str, float] = {
    "ceres": 0.3154204091126323,
    "saturn_mars": 3.872421656806182,
    "descendant": 11.828761129407894,
    "saturn": 17.20238090584932,
    "vesta": 33.776176114035465,
    "midheaven": 102.62473000876905,
    "syzygy": 142.4870480887366,
    "north_node": 161.05001753954215,
    "purple_clouds": 164.80172577759032,
    "juno": 184.512170721687,
    "dark_moon": 187.5089502028239,
    "ascendant": 191.82876112940787,
    "intp_apog": 193.16345447065265,
    "pholus": 201.03966872752036,
    "chiron": 228.69194016197002,
    "pluto": 247.9619190988538,
    "moon": 251.8884206564945,
    "fortune": 271.616088054603,
    "imum_coeli": 282.62473000876906,
    "moon_sun": 291.7820841190921,
    "venus": 292.35097273282724,
    "neptune": 300.8068886252994,
    "uranus": 310.00837602893785,
    "jupiter_venus": 313.1000326970054,
    "pallas": 327.5989661175372,
    "mercury": 330.183730801573,
    "sun": 331.6757475816897,
    "jupiter": 333.8490926611836,
    "south_node": 341.0500175395422,
    "mars": 350.5424624077631,
    "intp_perg": 350.86214295603276,
}
_CAPTURE_CUSPS: list[float] = [
    11.828761129407894,
    44.28464762521202,
    74.11830321448798,
    102.62473000876905,
    130.3234439772292,
    160.3110054978165,
    191.82876112940787,
    224.28464762521202,
    254.11830321448798,
    282.62473000876906,
    310.3234439772292,
    340.3110054978165,
]


def test_independent_decimal_chronology_and_dates() -> None:
    payload = build_persian_directed_payload(
        _CAPTURE_LONGITUDES.copy(),
        _CAPTURE_CUSPS.copy(),
        birth_datetime=_CAPTURE_BIRTH,
        max_hits=120,
    )
    assert payload["max_age_years"] == 90.0
    with localcontext() as context:
        context.prec = 100
        circle = Decimal(360)
        source = {
            name: Decimal.from_float(lon) for name, lon in _CAPTURE_LONGITUDES.items()
        }
        targets = list(source.items()) + [
            (f"house_{index}", Decimal.from_float(cusp))
            for index, cusp in enumerate(_CAPTURE_CUSPS, start=1)
        ]
        candidates: list[tuple[Decimal, str, int, str]] = []
        for mover in ("sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn"):
            for target, longitude in targets:
                if mover == target:
                    continue
                for aspect in (0, 60, 90, 120, 180):
                    for direction in ((1,) if aspect in (0, 180) else (1, -1)):
                        arc = (longitude + direction * aspect - source[mover]) % circle
                        if arc < 0:
                            arc += circle
                        if 0 < arc <= 90:
                            candidates.append((arc, mover, aspect, target))
        candidates.sort(key=lambda row: row[0])
        tropical_year_days = Decimal("365.2421904")
        independent = [
            (
                round(float(arc) * 100) / 100,
                mover,
                aspect,
                target,
                (_CAPTURE_BIRTH + dt.timedelta(days=float(arc * tropical_year_days)))
                .date()
                .isoformat(),
            )
            for arc, mover, aspect, target in candidates[:120]
        ]
    actual = [
        (hit["age"], hit["promissor"], hit["aspect"], hit["significator"], hit["date"])
        for hit in payload["aspects"]
    ]
    assert payload["aspect_count"] == len(actual) == 120
    assert actual == independent
    # Published date anchors include a wrapped contact and the last kept hit.
    assert actual[:2] == [
        (0.32, "mars", 0, "intp_perg", "1998-06-17"),
        (1.21, "moon", 60, "jupiter_venus", "1999-05-09"),
    ]
    assert (7.96, "venus", 60, "ceres", "2006-02-07") in actual
    assert actual[-1] == (20.81, "venus", 120, "intp_apog", "2018-12-14")
    # The MC and fourth cusp contacts are earlier than the IC and tenth cusp
    # contacts, even though all four display the same age.
    assert actual[32:36] == [
        (8.78, "jupiter", 120, "midheaven", "2006-12-01"),
        (8.78, "jupiter", 120, "house_4", "2006-12-01"),
        (8.78, "jupiter", 60, "imum_coeli", "2006-12-01"),
        (8.78, "jupiter", 60, "house_10", "2006-12-01"),
    ]


def test_age_limit_includes_exact_boundary() -> None:
    payload = build_persian_directed_payload(
        {"sun": 0.0}, [89.0, 90.0, 90.004], max_age_years=90.0
    )
    assert [
        (hit["age"], hit["significator"])
        for hit in payload["aspects"]
        if hit["aspect"] == 0
    ] == [(89.0, "house_1"), (90.0, "house_2")]


# This separate cast uses explicit coordinates to test the public service wiring.
_BIRTH_1998 = dict(
    birth_year=1998,
    birth_month=2,
    birth_day=20,
    birth_hour=20,
    birth_minute=48,
    birth_timezone="Asia/Shanghai",
    birth_longitude=120.0,
    birth_latitude=30.0,
    use_true_solar_time=False,  # match 星阙's raw-time /chart
)


def test_end_to_end_runs_and_is_bounded() -> None:
    result = calculate_persian_directed(max_age_years=90.0, **_BIRTH_1998)
    assert result.get("error") is None, result
    hits = result["aspects"]
    assert hits, "expected at least one 波斯向运 hit"
    assert all(0 < h["age"] <= 90.0 for h in hits)
    assert all(
        h["promissor"]
        in {"sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn"}
        for h in hits
    )
    # FateBridge scope: 10 planets + Asc/MC + 12 cusps appear as targets.
    for h in hits:
        sig = h["significator"]
        assert sig.startswith("house_") or sig in {
            "sun",
            "moon",
            "mercury",
            "venus",
            "mars",
            "jupiter",
            "saturn",
            "uranus",
            "neptune",
            "pluto",
            "ascendant",
            "midheaven",
        }


def test_hits_are_sorted_by_age() -> None:
    result = calculate_persian_directed(**_BIRTH_1998)
    ages = [h["age"] for h in result["aspects"]]
    assert ages == sorted(ages)


def test_persian_hit_limit_keeps_the_first_actual_age_with_equal_display_labels() -> (
    None
):
    result = build_persian_directed_payload(
        {"sun": 0, "uranus": 1.004, "neptune": 1.001},
        [],
        max_age_years=2,
        max_hits=1,
    )
    assert result["aspect_count"] == 1
    assert result["aspects"][0]["age"] == 1
    assert result["aspects"][0]["significator"] == "neptune"


def test_persian_default_max_hits_none_returns_all_hits() -> None:
    from fatebridge.core.requests.western_lifespan import (
        WesternLifespanTechniqueRequest,
    )

    req = WesternLifespanTechniqueRequest(
        technique="persian_directions",
        name="PersianFull",
        **{k: v for k, v in _BIRTH_1998.items() if k != "use_true_solar_time"},
    )
    assert req.max_hits is None
    full_payload = build_persian_directed_payload(
        _CAPTURE_LONGITUDES.copy(),
        _CAPTURE_CUSPS.copy(),
        birth_datetime=_CAPTURE_BIRTH,
    )
    assert full_payload["aspect_count"] == full_payload["aspects_total_count"] == 570
    assert len(full_payload["aspects"]) == 570
    service_res = calculate_persian_directed(**_BIRTH_1998)
    assert service_res["aspect_count"] == service_res["aspects_total_count"]
    assert service_res["aspect_count"] > 120
