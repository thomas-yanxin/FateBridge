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


def partition_invariant_fields(
    samples: Sequence[Mapping[str, object]],
    keys: Sequence[str],
) -> tuple[dict[str, object], dict[str, list[object]]]:
    """Split `keys` across candidate dicts into invariant values and varying unique lists."""
    invariant: dict[str, object] = {}
    varying: dict[str, list[object]] = {}
    for key in keys:
        vals = [sample.get(key) for sample in samples]
        is_same, common = fold_invariant_values(vals)
        if is_same:
            invariant[key] = common
        else:
            varying[key] = unique_preserving_order(vals)
    return invariant, varying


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


def build_window_summary(
    *,
    mode: str,
    window: Sequence[str] | None,
    candidate_count: int,
    invariant_fields: Sequence[str] = (),
    varying_fields: Sequence[str] = (),
    extra: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Build a uniform birth-time-window coverage/uncertainty summary dict."""
    summary: dict[str, object] = {
        "mode": mode,
        "candidate_count": candidate_count,
    }
    if window is not None:
        summary["birth_time_window"] = list(window)
    if invariant_fields:
        summary["invariant_fields"] = list(invariant_fields)
    if varying_fields:
        summary["varying_fields"] = list(varying_fields)
    if extra:
        summary.update(extra)
    return summary
