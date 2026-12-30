"""Deterministic Markdown rendering for FateBridge canonical outputs (lazy-loaded)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from fatebridge.application.rendering.context import RenderContext
from fatebridge.application.rendering.dispatch import (
    render_error_output,
    render_tool_lines,
)

__all__ = [
    "render_tool_lines",
    "render_tool_output",
    "render_batch_output",
    "render_discovery_output",
    "render_error_output",
]


def render_tool_output(
    tool_name: str,
    payload: Mapping[str, object],
    *,
    title: str | None = None,
    include: Sequence[str] | None = None,
    fields: Sequence[str] | None = None,
) -> str:
    """Render a single-tool canonical payload dict into structured Markdown."""
    if "error" in payload and "error_code" in payload:
        return render_error_output(payload)
    show_raw = bool(include and ("audit" in include or "*" in include))
    ctx = RenderContext(show_raw_precision=show_raw)
    lines = render_tool_lines(tool_name, payload, ctx, title=title, heading_level=1)
    return "\n".join(lines).strip()


def render_batch_output(
    batch_payload: Mapping[str, object],
    *,
    subjects: Mapping[str, object] | None = None,
    context: Mapping[str, object] | None = None,
) -> str:
    """Render a batch payload dict into a deduplicated cross-tradition Markdown dossier."""
    from fatebridge.application.rendering.batch import render_batch_output as _impl

    return _impl(batch_payload, subjects=subjects, context=context)


def render_discovery_output(payload: Mapping[str, object]) -> str:
    """Render a capability discovery manifest into concise Markdown."""
    from fatebridge.application.rendering.discovery import (
        render_discovery_output as _impl,
    )

    return _impl(payload)
