"""Shared runtime type-annotation inspection helpers for contracts and schemas."""

from __future__ import annotations

from types import UnionType
from typing import Annotated, get_args, get_origin

from pydantic import BaseModel

UNION_ORIGINS = (UnionType, get_origin(Annotated[int, "u"] | None))


def unwrap_annotated(annotation: object) -> object:
    """Strip outer Annotated[...] wrappers while preserving the underlying type."""
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    return annotation


def unwrap_optional(annotation: object) -> object:
    """Return the first non-null union member (unwrapping Annotated) for inspection."""
    unwrapped = unwrap_annotated(annotation)
    if get_origin(unwrapped) in UNION_ORIGINS:
        non_none = [a for a in get_args(unwrapped) if a is not type(None)]
        if non_none:
            return unwrap_annotated(non_none[0])
    return unwrapped


def non_none_branches(annotation: object) -> list[object]:
    """Flatten union branches while removing NoneType and outer Annotated wrappers."""
    unwrapped = unwrap_annotated(annotation)
    if get_origin(unwrapped) in UNION_ORIGINS:
        branches: list[object] = []
        for member in get_args(unwrapped):
            if member is type(None):
                continue
            branches.extend(non_none_branches(member))
        return branches
    return [unwrapped]


def is_model_field(annotation: object) -> bool:
    """True if the (unwrapped) annotation is a nested pydantic BaseModel subclass."""
    base = unwrap_optional(annotation)
    return isinstance(base, type) and issubclass(base, BaseModel)
