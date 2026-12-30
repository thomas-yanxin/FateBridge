"""Unit tests for the deterministic Markdown rendering package across all 66 tools."""

from __future__ import annotations

import json

from fatebridge.application.batch import BatchRequest, execute_batch
from fatebridge.application.execution import run_tool
from fatebridge.application.rendering import (
    render_batch_output,
    render_discovery_output,
    render_error_output,
    render_tool_output,
)
from fatebridge.application.rendering.context import RenderContext
from fatebridge.application.rendering.primitives import render_epistemic_banner
from fatebridge.application.tool_catalog import all_catalog
from tests.fixtures.surface_payloads import MCP_CASES, REST_POST_CASES


def _dump(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _fixture_args(spec: object) -> dict[str, object]:
    name = getattr(spec, "name")
    rest_path = getattr(spec, "rest_path")
    factory = REST_POST_CASES.get(rest_path) if rest_path else None
    if factory is None:
        factory = MCP_CASES[name][1]
    req_model = getattr(spec, "request_model")
    return dict(req_model.model_validate(factory()).model_dump(exclude_unset=True))


def test_all_66_tools_render_markdown_and_preserve_synthetic_keys() -> None:
    specs = all_catalog()
    assert len(specs) == 66
    for spec in specs:
        outcome = run_tool(spec, _fixture_args(spec))
        assert not outcome.failed, f"{spec.name} failed: {outcome.payload}"
        md = render_tool_output(spec.name, outcome.payload)
        assert isinstance(md, str) and md.startswith("# "), spec.name
        assert not md.lstrip().startswith("{"), spec.name

        # Zero-silent-omission invariant: injecting an unknown key MUST appear in rendered output.
        probe_key = "_synthetic_probe_field"
        probe_val = "PROBE_VALUE_42"
        with_probe = {**outcome.payload, probe_key: probe_val}
        md_probe = render_tool_output(spec.name, with_probe)
        assert probe_val in md_probe, f"{spec.name} silently dropped unknown key"


def test_heavy_include_views_render_cleanly_and_compress() -> None:
    specs = {s.name: s for s in all_catalog()}
    # 1. vedic_chart with ashtakavarga (62 KB JSON -> compact 12-col matrix)
    vedic_out = run_tool(
        specs["vedic_chart"],
        _fixture_args(specs["vedic_chart"]),
        include=["ashtakavarga"],
    )
    assert not vedic_out.failed
    raw_len = len(_dump(vedic_out.payload))
    md_vedic = render_tool_output(
        "vedic_chart", vedic_out.payload, include=["ashtakavarga"]
    )
    assert "Ashtakavarga" in md_vedic
    assert "总合(SAV)" in md_vedic
    assert len(md_vedic) < raw_len * 0.25, f"{len(md_vedic)} vs {raw_len}"

    # 2. western_timing with primary_directions (200+ KB JSON -> summarized safely)
    wt_out = run_tool(
        specs["western_timing"],
        _fixture_args(specs["western_timing"]),
        include=["primary_directions"],
    )
    assert not wt_out.failed
    wt_raw_len = len(_dump(wt_out.payload))
    md_wt = render_tool_output(
        "western_timing", wt_out.payload, include=["primary_directions"]
    )
    assert "主限推运摘要" in md_wt
    assert len(md_wt) < wt_raw_len * 0.15, f"{len(md_wt)} vs {wt_raw_len}"


def test_epistemic_signals_always_surface_in_top_banner() -> None:
    payload: dict[str, object] = {
        "status": "partial",
        "unavailable_fields": ["four_pillars.hour"],
        "conflicts": [{"summary": "立春与春节生肖口径冲突"}],
        "run_metadata": {
            "engine_is_approximate": True,
            "ephemeris_model": "moshier",
            "warnings": ["current_time_frozen"],
            "replay_overrides": {"seed": 12345},
            "next_tools": ["birth_time_rectification"],
        },
    }
    ctx = RenderContext()
    banner = "\n".join(render_epistemic_banner(payload, ctx))
    for needle in (
        "部分结果",
        "four_pillars.hour",
        "立春与春节生肖口径冲突",
        "moshier",
        "current_time_frozen",
        "seed=12345",
        "birth_time_rectification",
    ):
        assert needle in banner, f"missing {needle} in banner: {banner}"


def test_cross_tradition_batch_hoists_header_and_compresses_heavily() -> None:
    catalog = {s.name: s for s in all_catalog()}
    birth = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "gender": "male",
        "birth_place": "北京",
        "birth_timezone": "Asia/Shanghai",
    }
    event = {
        "analysis_year": 2026,
        "analysis_month": 10,
        "analysis_day": 12,
        "analysis_hour": 12,
        "analysis_minute": 0,
        "analysis_place": "北京",
        "analysis_timezone": "Asia/Shanghai",
    }
    req = BatchRequest.model_validate(
        {
            "subjects": {"p1": birth},
            "context": event,
            "calls": [
                {"id": "bazi", "tool": "bazi_birth_chart", "subject": "p1"},
                {"id": "bazi_t", "tool": "bazi_timing", "subject": "p1"},
                {"id": "ziwei", "tool": "ziwei_birth_chart", "subject": "p1"},
                {"id": "astro", "tool": "astrology_chart", "subject": "p1"},
            ],
        }
    )
    batch_res = execute_batch(catalog, req)
    raw_len = len(_dump(batch_res))
    md = render_batch_output(
        batch_res,
        subjects={"p1": birth},
        context=event,
    )
    assert "## 命主与时间口径" in md
    assert md.count("真太阳时:") == 1
    assert "四柱同 [bazi]" in md
    assert "五行同 [bazi]" in md
    assert len(md) < raw_len * 0.25, f"{len(md)} vs {raw_len}"


def test_discovery_and_error_markdown_renderers() -> None:
    from fatebridge.application.discovery import discover_specs

    catalog = discover_specs(all_catalog(), detail="summary")
    md = render_discovery_output(catalog)
    assert "# FateBridge 工具目录" in md
    assert "bazi_birth_chart" in md
    assert len(md) < len(_dump(catalog))

    brief = discover_specs(all_catalog(), family="bazi", detail="brief")
    md_brief = render_discovery_output(brief)
    assert "bazi_birth_chart" in md_brief
    assert len(md_brief) < len(_dump(brief))

    err_md = render_error_output(
        {
            "error": "请求参数无效",
            "error_code": "validation_error",
            "issues": [
                {
                    "path": "birth_hour",
                    "code": "missing",
                    "message": "Field required",
                    "constraints": {"suggestions": ["birth_time_unknown"]},
                }
            ],
        }
    )
    assert "validation_error" in err_md
    assert "birth_hour" in err_md
    assert "birth_time_unknown" in err_md


def test_fields_projection_renders_partial_dict_without_error() -> None:
    specs = {s.name: s for s in all_catalog()}
    out = run_tool(
        specs["bazi_birth_chart"],
        _fixture_args(specs["bazi_birth_chart"]),
        fields=["four_pillars", "day_master"],
    )
    assert not out.failed
    md = render_tool_output(
        "bazi_birth_chart",
        out.payload,
        fields=["four_pillars", "day_master"],
    )
    assert "日主:" in md
    assert "庚" in md
    assert "五行分布" not in md


def test_bilingual_dedupe_tables_discovery_and_disagreements() -> None:
    from fatebridge.application.discovery import discover_specs

    specs = {s.name: s for s in all_catalog()}

    # mayan_calendar drops *_en duplicates when *_zh exists
    mayan_out = run_tool(
        specs["mayan_calendar"], _fixture_args(specs["mayan_calendar"])
    )
    md_mayan = render_tool_output("mayan_calendar", mayan_out.payload)
    assert "红地球" in md_mayan
    assert "name_en:" not in md_mayan
    assert "seal_name_en" not in md_mayan

    # enneagram.types renders as a compact Markdown table instead of repeated ### headings
    enn_out = run_tool(specs["enneagram"], _fixture_args(specs["enneagram"]))
    md_enn = render_tool_output("enneagram", enn_out.payload)
    assert "### type_1" not in md_enn
    assert "| 项 |" in md_enn

    # vedic_chart.strengths pivots Shadbala metrics into a single matrix preserving False
    ved_out = run_tool(specs["vedic_chart"], _fixture_args(specs["vedic_chart"]))
    md_ved = render_tool_output("vedic_chart", ved_out.payload)
    assert "total_virupa" in md_ved and "is_strong" in md_ved
    assert "#### total_virupa" not in md_ved
    assert "| 否 |" in md_ved

    # discover(detail="brief") includes input_modes and discover(detail="full") cleans list types
    brief = discover_specs(all_catalog(), family="bazi", detail="brief")
    md_brief = render_discovery_output(brief)
    assert "input_modes:" in md_brief
    assert "birth_timed" in md_brief

    full = discover_specs(all_catalog(), tool="bazi_birth_chart", detail="full")
    md_full = render_discovery_output(full)
    assert "['string', 'null']" not in md_full
    assert "string?" in md_full

    # qimen never silently drops non-empty source_disagreements
    qm_out = run_tool(specs["qimen"], _fixture_args(specs["qimen"]))
    qm_payload = {
        **qm_out.payload,
        "source_disagreements": [{"topic": "拆补与置闰分歧"}],
    }
    md_qm = render_tool_output("qimen", qm_payload)
    assert "拆补与置闰分歧" in md_qm
