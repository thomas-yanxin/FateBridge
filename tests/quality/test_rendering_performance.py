"""Performance, cold-start, memory, and compression invariants for Markdown rendering."""

from __future__ import annotations

import json
import statistics
import subprocess
import sys
import time
import tracemalloc

from fatebridge.application.batch import BatchRequest, execute_batch
from fatebridge.application.execution import run_tool
from fatebridge.application.rendering import render_batch_output, render_tool_output
from fatebridge.application.tool_catalog import all_catalog
from tests.fixtures.surface_payloads import REST_POST_CASES


def _dump(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def test_import_fatebridge_cold_start_stays_fast() -> None:
    samples: list[float] = []
    for _ in range(5):
        out = subprocess.check_output(
            [
                sys.executable,
                "-c",
                "import time; t0=time.perf_counter(); import fatebridge; print((time.perf_counter()-t0)*1000)",
            ],
            text=True,
        )
        samples.append(float(out.strip()))
    median_ms = statistics.median(samples)
    assert median_ms < 25.0, f"import fatebridge median={median_ms:.2f}ms ({samples})"


def test_rendering_latency_and_memory_stay_bounded() -> None:
    catalog = {s.name: s for s in all_catalog()}
    bazi_args = (
        catalog["bazi_birth_chart"]
        .request_model.model_validate(
            REST_POST_CASES[catalog["bazi_birth_chart"].rest_path]()
        )
        .model_dump(exclude_unset=True)
    )
    bazi_payload = run_tool(catalog["bazi_birth_chart"], bazi_args).payload

    # Warm lazy family import once before timing
    render_tool_output("bazi_birth_chart", bazi_payload)
    single_times: list[float] = []
    for _ in range(10):
        t0 = time.perf_counter()
        render_tool_output("bazi_birth_chart", bazi_payload)
        single_times.append((time.perf_counter() - t0) * 1000)
    assert statistics.median(single_times) < 10.0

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

    render_batch_output(batch_res, subjects={"p1": birth}, context=event)
    batch_times: list[float] = []
    for _ in range(10):
        t0 = time.perf_counter()
        md = render_batch_output(batch_res, subjects={"p1": birth}, context=event)
        batch_times.append((time.perf_counter() - t0) * 1000)
    assert statistics.median(batch_times) < 20.0

    tracemalloc.start()
    render_batch_output(batch_res, subjects={"p1": birth}, context=event)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak < 2 * 1024 * 1024, f"peak={peak} bytes"

    # Compression ratio assertions
    raw_batch_len = len(_dump(batch_res))
    assert len(md) <= raw_batch_len * 0.25, f"{len(md)} vs {raw_batch_len}"

    core_ratios: list[float] = []
    for tool_name in (
        "bazi_birth_chart",
        "ziwei_birth_chart",
        "astrology_chart",
        "qimen",
        "vedic_chart",
    ):
        spec = catalog[tool_name]
        args = spec.request_model.model_validate(
            REST_POST_CASES[spec.rest_path]()
        ).model_dump(exclude_unset=True)
        payload = run_tool(spec, args).payload
        core_md = render_tool_output(tool_name, payload)
        core_raw = len(_dump(payload))
        core_ratios.append(1.0 - len(core_md) / core_raw)
    assert statistics.mean(core_ratios) >= 0.65, f"core_ratios={core_ratios}"
