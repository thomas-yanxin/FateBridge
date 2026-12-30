"""Rao 2000 & Aiyar 1905 Ashtakavarga, Trikona & Ekadhipatya Sodhana, and Pinda (fixed equal-count rule)."""

from __future__ import annotations

from typing import Any, Literal, Mapping, Sequence, cast

from fatebridge.core.astro.astrology_tables import SIGNS
from fatebridge.utils.astro_vocab import canonical_sign_id, canonical_varga_key
from fatebridge.utils.data import load_package_json

REFERENCES = (
    "sun",
    "moon",
    "mars",
    "mercury",
    "jupiter",
    "venus",
    "saturn",
    "ascendant",
)
PLANETS = REFERENCES[:7]
TRINES = ((0, 4, 8), (1, 5, 9), (2, 6, 10), (3, 7, 11))
PAIRS = ((0, 7), (1, 6), (2, 5), (8, 11), (9, 10))
RASI_WEIGHTS = (7, 10, 8, 4, 10, 6, 7, 8, 9, 5, 11, 12)
GRAHA_WEIGHTS = (5, 5, 8, 5, 10, 7, 5)
BAV_TOTALS = dict(zip(REFERENCES, (48, 49, 39, 54, 56, 52, 39, 49)))

_ASHTAKAVARGA_DATA: dict[str, Any] = cast(
    dict[str, Any],
    load_package_json("reference", "jyotish_ashtakavarga.json"),
)
RAO_HOUSE_ROWS: tuple[tuple[str, ...], ...] = tuple(
    tuple(row) for row in _ASHTAKAVARGA_DATA["rao_house_rows"]
)

AIYAR_POSITIVE_HOUSES: dict[str, dict[str, tuple[int, ...]]] = {
    k: {pk: tuple(pv) for pk, pv in v.items()}
    for k, v in _ASHTAKAVARGA_DATA["aiyar_positive_houses"].items()
}


def calculate_rao(signs: Mapping[str, int]) -> dict[str, Any]:
    """Compute unreduced Rao 2000 Prastara, Bhinna (BAV), and Samudaya (SAV) Ashtakavarga."""
    if set(signs) != set(REFERENCES) or any(
        type(v) is not int or not 0 <= v < 12 for v in signs.values()
    ):
        raise ValueError(
            "Ashtakavarga requires 7 physical grahas + Ascendant signs 0..11"
        )
    pav: dict[str, dict[str, list[int]]] = {}
    bav: dict[str, list[int]] = {}
    for target, table in zip(REFERENCES, RAO_HOUSE_ROWS):
        contributions = {}
        for col, donor in enumerate(REFERENCES):
            vals = [0] * 12
            for offset, row in enumerate(table):
                vals[(signs[donor] + offset) % 12] = int(row[col])
            contributions[donor] = vals
        pav[target] = contributions
        bav[target] = [sum(row[s] for row in contributions.values()) for s in range(12)]
    sav = [sum(bav[t][s] for t in PLANETS) for s in range(12)]
    return {
        "profile": "rao",
        "input_sign_indices": dict(signs),
        "prastara": pav,
        "bhinna": bav,
        "samudaya": sav,
        "bhinna_totals": {t: sum(v) for t, v in bav.items()},
        "samudaya_total": sum(sav),
    }


def calculate_aiyar(signs: Mapping[str, int]) -> dict[str, Any]:
    """Compute unreduced Aiyar 1905 Brihat Jataka IX.1-7 Ashtakavarga."""
    if set(signs) != set(REFERENCES) or any(
        type(v) is not int or not 0 <= v < 12 for v in signs.values()
    ):
        raise ValueError(
            "Ashtakavarga requires 7 physical grahas + Ascendant signs 0..11"
        )
    pav = {
        p: {
            d: [
                int((sign - signs[d]) % 12 + 1 in AIYAR_POSITIVE_HOUSES[p][d])
                for sign in range(12)
            ]
            for d in REFERENCES
        }
        for p in PLANETS
    }
    bav = {
        p: [sum(pav[p][d][s] for d in REFERENCES) for s in range(12)] for p in PLANETS
    }
    sav = [sum(bav[p][s] for p in PLANETS) for s in range(12)]
    return {
        "profile": "aiyar",
        "input_sign_indices": dict(signs),
        "prastara": pav,
        "bhinna": bav,
        "samudaya": sav,
        "bhinna_totals": {p: sum(bav[p]) for p in PLANETS},
        "samudaya_total": sum(sav),
    }


def reduce_pinda(values: Sequence[int], signs: Mapping[str, int]) -> dict[str, Any]:
    """Apply Trikona Sodhana -> Ekadhipatya Sodhana -> Rasi/Graha/Sodhya Pinda cleanly."""
    raw = list(values)
    trinal = list(raw)
    for group in TRINES:
        sub = min(raw[i] for i in group)
        for s in group:
            trinal[s] = raw[s] - sub

    occupied = {signs[p] for p in PLANETS}
    sodhita = list(trinal)
    for a, b in PAIRS:
        va, vb = trinal[a], trinal[b]
        fa, fb = a in occupied, b in occupied
        if 0 in (va, vb) or (fa and fb):
            continue
        if not fa and not fb:
            sodhita[a] = sodhita[b] = 0 if va == vb else min(va, vb)
        else:
            empty, full = (b, a) if fa else (a, b)
            sodhita[empty] = 0 if trinal[empty] <= trinal[full] else trinal[full]

    rasi_pinda = sum(v * w for v, w in zip(sodhita, RASI_WEIGHTS))
    graha_pinda = sum(sodhita[signs[p]] * w for p, w in zip(PLANETS, GRAHA_WEIGHTS))
    return {
        "trikona": trinal,
        "sodhita": sodhita,
        "rasi_pinda": rasi_pinda,
        "graha_pinda": graha_pinda,
        "sodhya_pinda": rasi_pinda + graha_pinda,
    }


def chart_inputs(chart: dict[str, Any]) -> dict[str, int]:
    points = {"ascendant": chart["ascendant"]}
    for pt in chart["planets"]:
        if pt["id"] in REFERENCES:
            points[pt["id"]] = pt
    return {
        name: SIGNS.index(canonical_sign_id(points[name]["sign"]))
        for name in REFERENCES
    }


def for_charts(
    charts: dict[str, Any], *, profile: Literal["rao", "aiyar"] = "rao"
) -> dict[str, Any]:
    """Build complete Ashtakavarga (BAV/SAV/PAV + Pinda reductions) for requested charts."""
    if profile not in ("rao", "aiyar"):
        raise ValueError("ashtakavarga profile 必须为 rao 或 aiyar。")
    calc_fn = calculate_rao if profile == "rao" else calculate_aiyar
    results = {}
    for name, chart in charts.items():
        signs = chart_inputs(chart)
        table = calc_fn(signs)
        occ = {p: signs[p] for p in PLANETS}
        pinda = {p: reduce_pinda(table["bhinna"][p], occ) for p in PLANETS}
        results[canonical_varga_key(name)] = {
            **table,
            "pinda": pinda,
        }
    return {
        "status": "complete",
        "profile": profile,
        "sign_order": list(SIGNS),
        "charts": results,
    }
