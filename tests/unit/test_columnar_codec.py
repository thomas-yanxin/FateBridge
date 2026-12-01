"""Unit tests for the bijective lossless columnar JSON codec."""

from __future__ import annotations

import json

from fatebridge.application.columnar import decode_columnar, encode_columnar


def _compact_len(obj: object) -> int:
    return len(
        json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )


def test_uniform_table_roundtrip_with_explicit_none() -> None:
    payload = {
        "rows": [
            {"planet": "sun", "longitude": 120.5, "retrograde": False, "note": None},
            {"planet": "moon", "longitude": 45.2, "retrograde": False, "note": "fast"},
            {"planet": "mercury", "longitude": 132.1, "retrograde": True, "note": None},
            {
                "planet": "venus",
                "longitude": 98.4,
                "retrograde": False,
                "note": "dignified",
            },
            {"planet": "mars", "longitude": 210.0, "retrograde": False, "note": None},
        ]
    }
    encoded = encode_columnar(payload)
    assert isinstance(encoded, dict)
    table = encoded["rows"]
    assert isinstance(table, dict)
    assert "_cols" in table and "_rows" in table
    assert "_omit_null" not in table
    assert _compact_len(encoded) < _compact_len(payload)
    assert decode_columnar(encoded) == payload


def test_optional_keys_without_explicit_none_uses_omit_null() -> None:
    payload = {
        "aspect_events": [
            {
                "transiting_body": "jupiter",
                "natal_body": "sun",
                "aspect": "trine",
                "exact_at": "2026-06-01T12:00:00Z",
                "applying": True,
            },
            {
                "transiting_body": "saturn",
                "natal_body": "moon",
                "aspect": "square",
                "exact_at": "2026-06-15T08:30:00Z",
            },
            {
                "transiting_body": "uranus",
                "natal_body": "venus",
                "aspect": "sextile",
                "exact_at": "2026-07-02T04:15:00Z",
                "applying": False,
            },
            {
                "transiting_body": "neptune",
                "natal_body": "mars",
                "aspect": "opposition",
                "exact_at": "2026-07-20T18:45:00Z",
            },
        ]
    }
    encoded = encode_columnar(payload)
    assert isinstance(encoded, dict)
    table = encoded["aspect_events"]
    assert isinstance(table, dict)
    assert table.get("_omit_null") is True
    assert _compact_len(encoded) < _compact_len(payload)
    assert decode_columnar(encoded) == payload


def test_optional_keys_with_explicit_none_collision_falls_back_losslessly() -> None:
    # Optional key in row 1 ("note") combined with explicit None in row 0 ("extra")
    # must NOT use _omit_null because decoding would drop the explicit None.
    payload = {
        "records": [
            {
                "transiting_body": "sun",
                "natal_body": "moon",
                "extra": None,
                "note": "a",
            },
            {"transiting_body": "mars", "natal_body": "venus", "extra": "ok"},
            {
                "transiting_body": "jupiter",
                "natal_body": "saturn",
                "extra": "ok",
                "note": "b",
            },
            {
                "transiting_body": "uranus",
                "natal_body": "pluto",
                "extra": "ok",
                "note": "c",
            },
        ]
    }
    encoded = encode_columnar(payload)
    assert isinstance(encoded, dict)
    assert isinstance(encoded["records"], list)
    assert encoded == payload
    assert decode_columnar(encoded) == payload


def test_thresholds_and_net_byte_reduction_guard() -> None:
    # Fewer than 3 rows -> unchanged
    two_rows = [
        {"transiting_body": "sun", "natal_body": "moon", "aspect": "conjunction"},
        {"transiting_body": "mars", "natal_body": "venus", "aspect": "square"},
    ]
    assert encode_columnar(two_rows) == two_rows

    # Fewer than 3 columns -> unchanged
    two_cols = [
        {"transiting_body": "sun", "natal_body": "moon"},
        {"transiting_body": "mars", "natal_body": "venus"},
        {"transiting_body": "jupiter", "natal_body": "saturn"},
    ]
    assert encode_columnar(two_cols) == two_cols

    # >= 3 rows and >= 3 cols, but tiny keys + _omit_null overhead costs more bytes -> unchanged
    not_smaller = [
        {"a": 1, "b": 2, "c": 3},
        {"a": 4, "b": 5},
        {"a": 7, "b": 8, "c": 9},
    ]
    assert encode_columnar(not_smaller) == not_smaller
    assert decode_columnar(encode_columnar(not_smaller)) == not_smaller


def test_nested_lists_of_dicts_roundtrip() -> None:
    payload = {
        "years": [
            {
                "year_number": 2026 + idx,
                "stem_branch": f"sb{idx}",
                "summary_note": "ok",
                "months": [
                    {
                        "month_index": m,
                        "pillar_stem": "甲",
                        "pillar_branch": "寅",
                        "ten_god": "比肩",
                    }
                    for m in range(1, 7)
                ],
            }
            for idx in range(4)
        ]
    }
    encoded = encode_columnar(payload)
    assert isinstance(encoded, dict)
    outer = encoded["years"]
    assert isinstance(outer, dict) and "_cols" in outer
    months_col_idx = outer["_cols"].index("months")  # type: ignore[union-attr]
    first_inner = outer["_rows"][0][months_col_idx]  # type: ignore[index]
    assert isinstance(first_inner, dict) and "_cols" in first_inner
    assert _compact_len(encoded) < _compact_len(payload)
    assert decode_columnar(encoded) == payload


def test_reserved_keys_prevent_columnar_collision() -> None:
    with_reserved_row_key = [
        {"_cols": "x", "alpha_key": 1, "beta_key": 2, "gamma_key": 3},
        {"_cols": "y", "alpha_key": 4, "beta_key": 5, "gamma_key": 6},
        {"_cols": "z", "alpha_key": 7, "beta_key": 8, "gamma_key": 9},
        {"_cols": "w", "alpha_key": 10, "beta_key": 11, "gamma_key": 12},
    ]
    encoded = encode_columnar(with_reserved_row_key)
    assert isinstance(encoded, list)
    assert decode_columnar(encoded) == with_reserved_row_key

    non_columnar_dict = {"_cols": ["a", "b"], "other": 123}
    assert encode_columnar(non_columnar_dict) == non_columnar_dict
    assert decode_columnar(encode_columnar(non_columnar_dict)) == non_columnar_dict


def test_realistic_fatebridge_transit_and_monthly_payload_roundtrip() -> None:
    payload = {
        "scanned_bodies": ["sun", "mercury", "venus", "mars", "jupiter", "saturn"],
        "aspect_events": [
            {
                "transit_body": "jupiter",
                "natal_body": "sun",
                "aspect": "trine",
                "orb_deg": 0.12,
                "exact_at": f"2026-0{(i % 9) + 1}-15T10:00:00Z",
                "phase": "applying" if i % 2 == 0 else "separating",
            }
            for i in range(15)
        ],
        "months": [
            {
                "year": 2026,
                "month": m,
                "ganzhi": "丙午",
                "ten_god_stem": "食神",
                "ten_god_branch": "伤官",
                "nayin": "天河水",
            }
            for m in range(1, 13)
        ],
    }
    encoded = encode_columnar(payload)
    assert _compact_len(encoded) < _compact_len(payload)
    assert decode_columnar(encoded) == payload
