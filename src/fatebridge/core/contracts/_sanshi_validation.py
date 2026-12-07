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
    if isinstance(expected, Mapping) and (complete or isinstance(actual, Mapping)):
        if not isinstance(actual, Mapping):
            raise ValueError(missing_message or message)
        if complete and (expected.keys() - actual.keys()):
            raise ValueError(missing_message or message)
        if reject_extra_keys and (actual.keys() - expected.keys()):
            raise ValueError(extra_message or message)
        if reject_extra_at_suffix and any(
            path.endswith(suffix) for suffix in reject_extra_at_suffix
        ):
            if actual.keys() - expected.keys():
                raise ValueError(extra_message or message)
        keys = (
            expected.keys()
            if (complete and shape_only)
            else (actual.keys() & expected.keys())
        )
        for key in keys:
            if key in skip_keys:
                continue
            key_str = str(key)
            next_path = f"{path}.{key_str}"
            compare_trees(
                actual[key],
                expected[key],
                message=message,
                list_message=list_message,
                missing_message=missing_message,
                extra_message=extra_message,
                complete=complete,
                strict_types=strict_types,
                reject_extra_keys=reject_extra_keys,
                reject_extra_at_suffix=reject_extra_at_suffix,
                skip_keys=skip_keys,
                keyed_list_selector=keyed_list_selector,
                keyed_list_message=keyed_list_message,
                shape_only=shape_only,
                require_non_blank_strings=require_non_blank_strings,
                path=next_path,
            )
        return

    if isinstance(expected, list) and (complete or isinstance(actual, list)):
        if not isinstance(actual, list) or len(actual) != len(expected):
            raise ValueError(list_message or message)
        if keyed_list_selector is not None and expected:
            identity_keys = keyed_list_selector(path, list(expected))
            if (
                identity_keys is not None
                and actual
                and all(
                    isinstance(row, Mapping)
                    and all(isinstance(row.get(k), str) for k in identity_keys)
                    for row in actual + expected
                )
            ):
                observed = {tuple(row[k] for k in identity_keys): row for row in actual}
                canonical = {
                    tuple(row[k] for k in identity_keys): row for row in expected
                }
                if len(observed) != len(actual) or observed.keys() != canonical.keys():
                    raise ValueError(keyed_list_message or message)
                for identity, row in observed.items():
                    compare_trees(
                        row,
                        canonical[identity],
                        message=message,
                        list_message=list_message,
                        missing_message=missing_message,
                        extra_message=extra_message,
                        complete=complete,
                        strict_types=strict_types,
                        reject_extra_keys=reject_extra_keys,
                        reject_extra_at_suffix=reject_extra_at_suffix,
                        skip_keys=skip_keys,
                        keyed_list_selector=keyed_list_selector,
                        keyed_list_message=keyed_list_message,
                        shape_only=shape_only,
                        require_non_blank_strings=require_non_blank_strings,
                        path=path,
                    )
                return
        for a, e in zip(actual, expected, strict=True):
            compare_trees(
                a,
                e,
                message=message,
                list_message=list_message,
                missing_message=missing_message,
                extra_message=extra_message,
                complete=complete,
                strict_types=strict_types,
                reject_extra_keys=reject_extra_keys,
                reject_extra_at_suffix=reject_extra_at_suffix,
                skip_keys=skip_keys,
                keyed_list_selector=keyed_list_selector,
                keyed_list_message=keyed_list_message,
                shape_only=shape_only,
                require_non_blank_strings=require_non_blank_strings,
                path=path,
            )
        return

    if shape_only:
        if require_non_blank_strings:
            if expected is not None and actual is None:
                raise ValueError("完整金口诀不可将已知旺衰或取用依据置空")
            if isinstance(expected, str) and (
                not isinstance(actual, str) or not actual.strip()
            ):
                raise ValueError("完整金口诀不可将旺衰或取用说明置空")
        return

    if strict_types:
        if type(actual) is not type(expected) or actual != expected:
            raise ValueError(message)
    elif actual != expected:
        raise ValueError(message)
