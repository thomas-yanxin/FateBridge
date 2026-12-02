"""Shared wire-size payload budget helpers for transport and e2e tests."""

from __future__ import annotations

import json

DEFAULT_PAYLOAD_BUDGET_BYTES = 10_240


def compact_json_bytes(payload: object) -> int:
    """Measure serialized compact UTF-8 wire payload size in bytes."""
    return len(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
