"""Cross-transport parity tests for default Markdown output and format='json'."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastmcp import Client

import fatebridge
from fatebridge.application.tool_catalog import all_catalog
from fatebridge.cli import run as cli_run
from fatebridge.mcp_server import app as mcp_app
from tests.fixtures.surface_payloads import REST_POST_CASES

_AS_OF = "2026-10-12T02:00:00Z"


def _sample_payload(tool_name: str) -> dict[str, object]:
    specs = {s.name: s for s in all_catalog()}
    spec = specs[tool_name]
    factory = REST_POST_CASES[spec.rest_path]
    return dict(
        spec.request_model.model_validate(factory()).model_dump(exclude_unset=True)
    )


@pytest.mark.parametrize(
    "tool_name",
    [
        "bazi_birth_chart",
        "ziwei_birth_chart",
        "astrology_chart",
        "vedic_chart",
        "qimen",
        "liuyao",
    ],
)
def test_four_surfaces_return_byte_identical_markdown(
    tool_name: str,
    rest: object,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    specs = {s.name: s for s in all_catalog()}
    spec = specs[tool_name]
    payload = _sample_payload(tool_name)

    # 1. Python SDK (default format='markdown')
    sdk_md = fatebridge.run(tool_name, payload, as_of=_AS_OF)
    assert isinstance(sdk_md, str) and sdk_md.startswith("# ")

    # 2. REST (default format='markdown')
    resp = rest.post(spec.rest_path, json=payload, params={"as_of": _AS_OF})  # type: ignore[attr-defined]
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/markdown")
    rest_md = resp.text

    # 3. CLI (default format='markdown')
    req_file = tmp_path / f"{tool_name}.json"
    req_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    capsys.readouterr()
    code = cli_run([tool_name, "--request-file", str(req_file), "--as-of", _AS_OF])
    assert code == 0
    cli_md = capsys.readouterr().out.rstrip("\n")

    # 4. MCP (default format='markdown', no double structured_content)
    async def _call_mcp() -> tuple[str, object, bool]:
        async with Client(mcp_app) as client:
            res = await client.call_tool(
                "run_calculation",
                {"tool": tool_name, "arguments": payload, "as_of": _AS_OF},
                raise_on_error=False,
            )
            text = res.content[0].text if res.content else ""
            return text, res.structured_content, bool(res.is_error)

    mcp_md, mcp_struct, mcp_err = asyncio.run(_call_mcp())
    assert not mcp_err
    assert mcp_struct is None

    assert sdk_md == rest_md == cli_md == mcp_md


def test_cross_tradition_batch_markdown_parity_and_json_opt_in(
    rest: object,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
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
    calls = [
        {"id": "bazi", "tool": "bazi_birth_chart", "subject": "p1"},
        {"id": "bazi_t", "tool": "bazi_timing", "subject": "p1"},
        {"id": "ziwei", "tool": "ziwei_birth_chart", "subject": "p1"},
        {"id": "astro", "tool": "astrology_chart", "subject": "p1"},
    ]
    batch_body = {
        "subjects": {"p1": birth},
        "context": event,
        "calls": calls,
        "as_of": _AS_OF,
    }

    sdk_md = fatebridge.batch(
        calls, subjects={"p1": birth}, context=event, as_of=_AS_OF
    )
    assert isinstance(sdk_md, str)
    assert "## 命主与时间口径" in sdk_md
    assert sdk_md.count("真太阳时:") == 1
    assert "四柱同 [bazi]" in sdk_md

    resp_md = rest.post("/api/batch", json=batch_body)  # type: ignore[attr-defined]
    assert resp_md.status_code == 200
    assert resp_md.headers["content-type"].startswith("text/markdown")

    resp_json = rest.post("/api/batch", json=batch_body, params={"format": "json"})  # type: ignore[attr-defined]
    assert resp_json.status_code == 200
    assert resp_json.headers["content-type"].startswith("application/json")
    assert resp_json.json()["succeeded"] == 4

    # Cache isolation: repeating default markdown returns markdown, not cached json
    resp_md2 = rest.post("/api/batch", json=batch_body)  # type: ignore[attr-defined]
    assert resp_md2.headers["content-type"].startswith("text/markdown")
    assert resp_md2.text == resp_md.text

    req_file = tmp_path / "batch.json"
    req_file.write_text(json.dumps(batch_body, ensure_ascii=False), encoding="utf-8")
    capsys.readouterr()
    assert cli_run(["batch", "--request-file", str(req_file)]) == 0
    cli_md = capsys.readouterr().out.rstrip("\n")

    async def _call_batch_mcp() -> tuple[str, object]:
        async with Client(mcp_app) as client:
            res = await client.call_tool("run_batch", batch_body, raise_on_error=False)
            return res.content[0].text, res.structured_content

    mcp_md, mcp_struct = asyncio.run(_call_batch_mcp())
    assert mcp_struct is None
    assert sdk_md == resp_md.text == cli_md == mcp_md


def test_discover_and_unknown_birth_time_epistemic_banner(
    rest: object,
) -> None:
    disc_md = fatebridge.discover(family="bazi")
    assert isinstance(disc_md, str) and "bazi_birth_chart" in disc_md

    resp_disc = rest.get("/api/tools", params={"family": "bazi"})  # type: ignore[attr-defined]
    assert resp_disc.status_code == 200
    assert resp_disc.headers["content-type"].startswith("text/markdown")
    assert resp_disc.text == disc_md

    # Epistemic honesty: unknown birth time surfaces partial status + next tool in Markdown
    unknown_md = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_time_unknown": True,
            "gender": "male",
            "birth_place": "北京",
            "birth_timezone": "Asia/Shanghai",
        },
        as_of=_AS_OF,
    )
    assert isinstance(unknown_md, str)
    assert "部分结果" in unknown_md
    assert "birth_time_rectification" in unknown_md
