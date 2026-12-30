"""Shared structural and tree-comparison helpers for Sanshi output contracts."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from typing import Literal

from pydantic import BaseModel

from fatebridge.utils.data import (
    EARTHLY_BRANCHES,
    HEAVENLY_STEMS,
    sexagenary_index_for,
)

BRANCHES = EARTHLY_BRANCHES
Branch = Literal["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]


def as_mapping(value: object) -> dict[str, object]:
    """Convert a BaseModel (unset excluded) or Mapping into a shallow dict."""
    if isinstance(value, BaseModel):
        return value.model_dump(exclude_unset=True)
    if isinstance(value, Mapping):
        return dict(value)
    return {}


def get_nested(obj: object, *parts: str) -> object:
    """Safely traverse attribute/mapping keys, returning None if missing."""
    cur: object = obj
    for part in parts:
        cur = cur.get(part) if isinstance(cur, Mapping) else getattr(cur, part, None)
        if cur is None:
            break
    return cur


def get_dict(obj: object, key: str) -> Mapping[str, object]:
    """Return mapping field on obj or an empty dict."""
    val = get_nested(obj, key)
    return val if isinstance(val, Mapping) else {}


def get_str(obj: object, key: str) -> str | None:
    """Return string field on obj or None."""
    val = get_nested(obj, key)
    return val if isinstance(val, str) else None


def has_field(obj: object, name: str) -> bool:
    """Return True if field was explicitly set on BaseModel or present in Mapping."""
    if isinstance(obj, BaseModel):
        return name in obj.model_fields_set
    return isinstance(obj, Mapping) and name in obj


def assert_same_field(
    obj: object, field: str, expected: object, *, message: str
) -> None:
    """Assert dot-separated field on obj equals expected when present."""
    actual = get_nested(obj, *field.split("."))
    if actual is not None and actual != expected:
        raise ValueError(f"{message}：{field}")


def canonical_json(value: object) -> str:
    """Deterministic compact JSON serializer for structural equality checks."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def coerce_bool_or_false(value: object) -> bool | None:
    """Preserve None or exact bool; reject strings/ints into False."""
    return value if value is None or type(value) is bool else False


def require_branch(value: object, *, message: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or value not in EARTHLY_BRANCHES:
        raise ValueError(message)
    return value


def require_stem(value: object, *, message: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or value not in HEAVENLY_STEMS:
        raise ValueError(message)
    return value


def valid_ganzhi(value: str, *, message: str = "干支须属于六十甲子") -> None:
    try:
        sexagenary_index_for(value)
    except KeyError as exc:
        raise ValueError(message) from exc


def validate_twelve_rows(
    rows: Sequence[object],
    *,
    message: str,
    check_gods: bool = False,
) -> None:
    """Verify ordered 12 earth branches, 12 distinct sky branches, and optional gods."""
    earth_vals = [get_nested(r, "earth_branch") for r in rows]
    sky_vals = [get_nested(r, "sky_branch") for r in rows]
    if all(v is not None for v in earth_vals) and earth_vals != list(EARTHLY_BRANCHES):
        raise ValueError(message)
    if all(v is not None for v in sky_vals) and len(set(sky_vals)) != 12:
        raise ValueError(message)
    if check_gods:
        god_vals = [get_nested(r, "god") for r in rows]
        if all(v is not None for v in god_vals) and len(set(god_vals)) != 12:
            raise ValueError(message)


def assert_fields_equal(
    obj: object, expected: Mapping[str, object], *, message: str
) -> None:
    """Assert every dot-path key in `expected` matches `obj` when present (not None)."""
    for field_path, exp in expected.items():
        assert_same_field(obj, field_path, exp, message=message)


def assert_all_equal(
    obj: object,
    pairs: Sequence[tuple[str, object]],
    *,
    message: str,
) -> None:
    """Assert `(field_path, expected)` pairs when the field is explicitly set."""
    for field_path, exp in pairs:
        if has_field(obj, field_path.split(".", 1)[0]):
            actual = get_nested(obj, *field_path.split("."))
            if actual is not None and actual != exp:
                raise ValueError(f"{message}：{field_path}")


def assert_false_flags(obj: object, keys: Sequence[str], *, message: str) -> None:
    """Assert every explicitly-set field in `keys` is strictly `False`."""
    for key in keys:
        if has_field(obj, key) and get_nested(obj, key) is not False:
            raise ValueError(message)


def compare_trees(
    actual: object,
    expected: object,
    *,
    message: str,
    list_message: str | None = None,
    missing_message: str | None = None,
    extra_message: str | None = None,
    complete: bool = False,
    strict_types: bool = True,
    reject_extra_keys: bool = False,
    reject_extra_at_suffix: tuple[str, ...] = (),
    skip_keys: frozenset[str] = frozenset(),
    keyed_list_selector: (
        Callable[[str, list[object]], tuple[str, ...] | None] | None
    ) = None,
    keyed_list_message: str | None = None,
    shape_only: bool = False,
    require_non_blank_strings: bool = False,
    path: str = "",
) -> None:
    """Recursively compare projected or complete computation trees against canonical truth."""

    def _rec(a: object, e: object, p: str) -> None:
        if isinstance(e, Mapping) and (complete or isinstance(a, Mapping)):
            if not isinstance(a, Mapping):
                raise ValueError(missing_message or message)
            if complete and (e.keys() - a.keys()):
                raise ValueError(missing_message or message)
            if (
                reject_extra_keys or any(p.endswith(s) for s in reject_extra_at_suffix)
            ) and (a.keys() - e.keys()):
                raise ValueError(extra_message or message)
            keys = e.keys() if (complete and shape_only) else (a.keys() & e.keys())
            for key in keys:
                if key not in skip_keys:
                    _rec(a[key], e[key], f"{p}.{key}")
            return

        if isinstance(e, list) and (complete or isinstance(a, list)):
            if not isinstance(a, list) or len(a) != len(e):
                raise ValueError(list_message or message)
            if keyed_list_selector is not None and e:
                id_keys = keyed_list_selector(p, list(e))
                if (
                    id_keys is not None
                    and a
                    and all(
                        isinstance(r, Mapping)
                        and all(isinstance(r.get(k), str) for k in id_keys)
                        for r in a + e
                    )
                ):
                    obs = {tuple(r[k] for k in id_keys): r for r in a}
                    can = {tuple(r[k] for k in id_keys): r for r in e}
                    if len(obs) != len(a) or obs.keys() != can.keys():
                        raise ValueError(keyed_list_message or message)
                    for ident, row in obs.items():
                        _rec(row, can[ident], p)
                    return
            for ax, ex in zip(a, e, strict=True):
                _rec(ax, ex, p)
            return

        if shape_only:
            if require_non_blank_strings:
                if e is not None and a is None:
                    raise ValueError("完整金口诀不可将已知旺衰或取用依据置空")
                if isinstance(e, str) and (not isinstance(a, str) or not a.strip()):
                    raise ValueError("完整金口诀不可将旺衰或取用说明置空")
            return

        if (strict_types and type(a) is not type(e)) or a != e:
            raise ValueError(message)

    _rec(actual, expected, path)
