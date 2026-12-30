"""RenderContext: consumed-key tracking, precision formatting, and batch state."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

_ISO_FRAC_RE = re.compile(r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})\.\d+(.*)")


@dataclass
class RenderContext:
    """Shared read-only state for rendering a single tool or cross-tradition batch."""

    in_batch: bool = False
    call_id: str | None = None
    hoisted_subject_keys: frozenset[str] = frozenset()
    prior_refs: dict[str, str] = field(default_factory=dict)
    hoisted_time_signature: tuple[object, ...] | None = None
    max_table_rows: int = 80
    show_raw_precision: bool = False
    _consumed: dict[int, set[str]] = field(default_factory=dict, repr=False)

    def mark_consumed(self, obj: Mapping[str, object], *keys: str) -> None:
        bucket = self._consumed.setdefault(id(obj), set())
        bucket.update(keys)

    def take(self, obj: Mapping[str, object], key: str) -> object:
        self.mark_consumed(obj, key)
        return obj.get(key)

    def unconsumed_items(
        self,
        obj: Mapping[str, object],
        *,
        exclude: frozenset[str] = frozenset(),
    ) -> dict[str, object]:
        done = self._consumed.get(id(obj), set())
        return {
            k: v
            for k, v in obj.items()
            if k not in done and k not in exclude and k != "run_metadata"
        }

    def fmt_float(self, value: float, ndigits: int = 2) -> str:
        if self.show_raw_precision:
            return repr(value)
        rounded = f"{value:.{ndigits}f}"
        if "." in rounded:
            rounded = rounded.rstrip("0").rstrip(".")
        return "0" if rounded == "-0" else rounded

    def fmt_deg(self, degrees: float) -> str:
        norm = degrees % 30.0
        if self.show_raw_precision:
            return f"{norm:.4f}°"
        deg = int(norm)
        mins = int(round((norm - deg) * 60.0))
        if mins == 60:
            deg += 1
            mins = 0
        return f"{deg}°{mins:02d}'"

    def child(
        self,
        *,
        hoisted_subject_keys: frozenset[str] = frozenset(),
        prior_refs: dict[str, str] | None = None,
    ) -> RenderContext:
        return RenderContext(
            in_batch=True,
            hoisted_subject_keys=hoisted_subject_keys,
            prior_refs=prior_refs if prior_refs is not None else {},
            max_table_rows=self.max_table_rows,
            show_raw_precision=self.show_raw_precision,
        )

    def fmt_timestamp(self, value: str) -> str:
        if self.show_raw_precision:
            return value
        match = _ISO_FRAC_RE.fullmatch(value)
        if match:
            return f"{match.group(1)}{match.group(2)}"
        return value
