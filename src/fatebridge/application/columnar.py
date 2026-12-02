"""Bijective lossless columnar JSON codec for repeated record arrays."""

from __future__ import annotations

import json

_LITERAL_ESCAPE_KEY = "_literal"
_RESERVED_COLUMNAR_KEYS = frozenset(
    {"_cols", "_rows", "_omit_null", _LITERAL_ESCAPE_KEY}
)


def _compact_json_bytes(value: object) -> int:
    return len(
        json.dumps(
            value,
            ensure_ascii=False,
            separators=(",", ":"),
            default=str,
        ).encode("utf-8")
    )


def _decode_columnar_table(
    node: dict[object, object],
) -> list[dict[str, object]] | None:
    keys = set(node.keys())
    if keys not in ({"_cols", "_rows"}, {"_cols", "_rows", "_omit_null"}):
        return None
    if "_omit_null" in keys and node["_omit_null"] is not True:
        return None
    raw_cols = node.get("_cols")
    raw_rows = node.get("_rows")
    if not isinstance(raw_cols, list) or not isinstance(raw_rows, list):
        return None
    if not raw_cols or not all(isinstance(col, str) for col in raw_cols):
        return None
    cols = [col for col in raw_cols if isinstance(col, str)]
    if len(set(cols)) != len(cols):
        return None
    col_count = len(cols)
    omit_null = node.get("_omit_null") is True
    decoded: list[dict[str, object]] = []
    for raw_row in raw_rows:
        if not isinstance(raw_row, list) or len(raw_row) != col_count:
            return None
        if omit_null:
            decoded.append(
                {
                    col: decode_columnar(val)
                    for col, val in zip(cols, raw_row, strict=True)
                    if val is not None
                }
            )
        else:
            decoded.append(
                {
                    col: decode_columnar(val)
                    for col, val in zip(cols, raw_row, strict=True)
                }
            )
    return decoded


def encode_columnar(obj: object) -> object:
    """Recursively encode eligible list[dict] arrays into a bijective columnar table when strictly smaller."""
    if isinstance(obj, dict):
        encoded_dict = {key: encode_columnar(val) for key, val in obj.items()}
        if _decode_columnar_table(encoded_dict) is not None or (
            set(encoded_dict.keys()) == {_LITERAL_ESCAPE_KEY}
            and isinstance(encoded_dict[_LITERAL_ESCAPE_KEY], dict)
        ):
            return {_LITERAL_ESCAPE_KEY: encoded_dict}
        return encoded_dict
    if not isinstance(obj, list):
        return obj

    transformed = [encode_columnar(item) for item in obj]
    if len(transformed) < 3 or not all(isinstance(item, dict) for item in transformed):
        return transformed

    rows = [item for item in transformed if isinstance(item, dict)]
    cols: list[str] = []
    seen_cols: set[str] = set()
    for row in rows:
        for key in row:
            if not isinstance(key, str):
                return transformed
            if key not in seen_cols:
                seen_cols.add(key)
                cols.append(key)

    if len(cols) < 3 or any(col in _RESERVED_COLUMNAR_KEYS for col in cols):
        return transformed

    first_keys = set(rows[0].keys())
    is_uniform = all(set(row.keys()) == first_keys for row in rows)
    if is_uniform:
        candidate: dict[str, object] = {
            "_cols": cols,
            "_rows": [[row[col] for col in cols] for row in rows],
        }
    else:
        has_explicit_none = any(val is None for row in rows for val in row.values())
        if has_explicit_none:
            return transformed
        candidate = {
            "_cols": cols,
            "_rows": [[row.get(col) for col in cols] for row in rows],
            "_omit_null": True,
        }

    if _compact_json_bytes(candidate) < _compact_json_bytes(transformed):
        return candidate
    return transformed


def decode_columnar(obj: object) -> object:
    """Recursively decode columnar tables back into exact list[dict] records."""
    if isinstance(obj, list):
        return [decode_columnar(item) for item in obj]
    if not isinstance(obj, dict):
        return obj
    if set(obj.keys()) == {_LITERAL_ESCAPE_KEY} and isinstance(
        obj[_LITERAL_ESCAPE_KEY], dict
    ):
        return {
            key: decode_columnar(val) for key, val in obj[_LITERAL_ESCAPE_KEY].items()
        }
    decoded_table = _decode_columnar_table(obj)
    if decoded_table is not None:
        return decoded_table
    return {key: decode_columnar(val) for key, val in obj.items()}
