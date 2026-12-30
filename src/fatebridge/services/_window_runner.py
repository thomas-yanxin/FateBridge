"""Shared birth-time-window and unknown-time candidate evaluation helpers.

Consolidates duplicated candidate looping, invariant field folding, and partial-status
envelope assembly across domain services (`bazi`, `bazi_timing`, `ziwei`, `astrology`,
`jyotish`, `human_design`, `western_lifespan`, `western_timing`, `western_events`).
Zero imports from `application/`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import TypeVar

T = TypeVar("T")


def fold_invariant_values(values: Sequence[T]) -> tuple[bool, T | None]:
    """Return `(True, value)` when all values match, else `(False, None)`."""
    if not values:
        return False, None
    first = values[0]
    if all(item == first for item in values[1:]):
        return True, first
    return False, None


def unique_preserving_order(values: Sequence[T]) -> list[T]:
    """Deduplicate values while retaining first-seen order (supports unhashables)."""
    seen: list[T] = []
    for value in values:
        if value not in seen:
            seen.append(value)
    return seen


def evaluate_candidates(
    candidates: Sequence[T],
    evaluate_one: Callable[[T], dict[str, object]],
    *,
    attach_clock: Callable[[T], Mapping[str, object]] | None = None,
) -> list[dict[str, object]]:
    """Run `evaluate_one` across candidate clocks and optionally merge clock metadata."""
    rows: list[dict[str, object]] = []
    for candidate in candidates:
        row = evaluate_one(candidate)
        if attach_clock is not None:
            merged = dict(attach_clock(candidate))
            merged.update(row)
            rows.append(merged)
        else:
            rows.append(row)
    return rows
