"""Tool-level Markdown dispatch and error formatting (acyclic leaf under rendering/__init__)."""

from __future__ import annotations

from collections.abc import Mapping
from importlib import import_module

from fatebridge.application.rendering.context import RenderContext
from fatebridge.application.rendering.generic import render_generic_tool
from fatebridge.application.rendering.primitives import render_table_section

_TOOL_FAMILY_MODULE: dict[str, str] = {
    "bazi_birth_chart": "fatebridge.application.rendering.families.bazi",
    "bazi_timing": "fatebridge.application.rendering.families.bazi",
    "bazi_compatibility": "fatebridge.application.rendering.families.bazi",
    "ziwei_birth_chart": "fatebridge.application.rendering.families.ziwei",
    "ziwei_timing": "fatebridge.application.rendering.families.ziwei",
    "ziwei_compatibility": "fatebridge.application.rendering.families.ziwei",
    "astrology_chart": "fatebridge.application.rendering.families.astro",
    "relationship_chart": "fatebridge.application.rendering.families.astro",
    "guolao_chart": "fatebridge.application.rendering.families.astro",
    "western_specialized_chart": "fatebridge.application.rendering.families.astro",
    "transit_chart": "fatebridge.application.rendering.families.astro",
    "western_timing": "fatebridge.application.rendering.families.astro",
    "western_return": "fatebridge.application.rendering.families.astro",
    "primary_directions": "fatebridge.application.rendering.families.astro",
    "astrocartography": "fatebridge.application.rendering.families.astro",
    "western_event_chart": "fatebridge.application.rendering.families.astro",
    "vedic_chart": "fatebridge.application.rendering.families.vedic",
    "qimen": "fatebridge.application.rendering.families.metaphysics",
    "liuren": "fatebridge.application.rendering.families.metaphysics",
    "sanshi_combined_chart": "fatebridge.application.rendering.families.metaphysics",
    "liuyao": "fatebridge.application.rendering.families.divination",
    "human_design": "fatebridge.application.rendering.families.other",
    "cross_tradition_timeline": "fatebridge.application.rendering.families.other",
    "sky_calendar": "fatebridge.application.rendering.families.other",
    "solar_term_timeline": "fatebridge.application.rendering.families.other",
}


def render_tool_lines(
    tool_name: str,
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    """Dispatch to a lazy-loaded family renderer or fall back to the universal renderer."""
    mod_name = _TOOL_FAMILY_MODULE.get(tool_name)
    if mod_name is not None:
        mod = import_module(mod_name)
        render_fn = getattr(mod, "render", None)
        if callable(render_fn):
            result: list[str] | None = render_fn(
                tool_name,
                payload,
                ctx,
                title=title,
                heading_level=heading_level,
            )
            if result is not None:
                return result
    return render_generic_tool(
        tool_name,
        payload,
        ctx,
        title=title,
        heading_level=heading_level,
    )


def render_error_output(payload: Mapping[str, object]) -> str:
    """Render a structured error envelope into crisp Markdown."""
    code = payload.get("error_code") or "error"
    msg = payload.get("error") or "请求失败"
    lines = [f"### 错误 [{code}]", f"- {msg}"]
    if payload.get("retryable") is True:
        lines.append("- 可重试: 是")
    issues = payload.get("issues")
    if isinstance(issues, list) and issues:
        rows: list[list[str]] = []
        for iss in issues:
            if not isinstance(iss, Mapping):
                rows.append(["-", "-", str(iss)])
                continue
            path = str(iss.get("path") or "-")
            icode = str(iss.get("code") or "-")
            imsg = str(iss.get("message") or "-")
            cons = iss.get("constraints")
            if isinstance(cons, Mapping) and cons.get("suggestions"):
                sugg = cons["suggestions"]
                if isinstance(sugg, list):
                    imsg += f" (建议: {', '.join(str(x) for x in sugg)})"
            rows.append([path, icode, imsg])
        lines.extend(
            render_table_section(["字段", "代码", "说明"], rows, leading_blank=False)
        )
    return "\n".join(lines).strip()
