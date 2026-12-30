"""Reproducible performance and payload benchmark for public FateBridge surfaces."""

from __future__ import annotations

import argparse
import json
import math
import os
import resource
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from run_ci_checks import isolated_ci_env  # noqa: E402

AS_OF = "2026-10-12T02:00:00Z"

BAZI_SUBJECT: dict[str, object] = {
    "gender": "male",
    "birth_year": 1990,
    "birth_month": 5,
    "birth_day": 15,
    "birth_hour": 10,
    "birth_minute": 30,
    "birth_timezone": "Asia/Shanghai",
    "birth_place": "北京",
}

ASTRO_ARGS: dict[str, object] = {
    "birth_year": 1990,
    "birth_month": 5,
    "birth_day": 15,
    "birth_hour": 10,
    "birth_minute": 30,
    "birth_timezone": "Asia/Shanghai",
    "birth_longitude": 116.4074,
    "birth_latitude": 39.9042,
}


@dataclass(frozen=True)
class BenchmarkRow:
    scenario: str
    iterations: int
    failures: int
    p50_ms: float
    p95_ms: float
    wire_bytes: int
    peak_rss_kib: int


def _compact_wire_bytes(payload: object) -> int:
    if isinstance(payload, str):
        return len(payload.encode("utf-8"))
    return len(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )


def _ru_maxrss_kib(who: int) -> int:
    raw = resource.getrusage(who).ru_maxrss
    if sys.platform == "darwin":
        return int(raw // 1024)
    return int(raw)


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * pct
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[low]
    weight = rank - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def _is_failed_payload(payload: object) -> bool:
    if isinstance(payload, str):
        stripped = payload.strip()
        return not stripped or stripped.startswith("### 错误 [")
    if not isinstance(payload, dict):
        return True
    if payload.get("isError") is True:
        return True
    if payload.get("error_code") is not None:
        return True
    failed = payload.get("failed")
    if isinstance(failed, int) and failed > 0:
        return True
    return False


def _distinct_bazi_subjects(count: int) -> dict[str, dict[str, object]]:
    subjects: dict[str, dict[str, object]] = {}
    for idx in range(count):
        subjects[f"p{idx}"] = {
            "gender": "male" if idx % 2 == 0 else "female",
            "birth_year": 1980 + (idx % 40),
            "birth_month": 1 + (idx % 12),
            "birth_day": 1 + (idx % 28),
            "birth_hour": idx % 24,
            "birth_minute": (idx * 7) % 60,
            "birth_timezone": "Asia/Shanghai",
            "birth_place": "北京",
        }
    return subjects


def _measure_in_process(
    scenario: str,
    iterations: int,
    fn: Callable[[], object],
) -> BenchmarkRow:
    latencies_ms: list[float] = []
    failures = 0
    wire_bytes = 0
    for _ in range(iterations):
        start = time.perf_counter()
        try:
            payload = fn()
        except Exception:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            latencies_ms.append(elapsed_ms)
            failures += 1
            continue
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        latencies_ms.append(elapsed_ms)
        if _is_failed_payload(payload):
            failures += 1
        wire_bytes = _compact_wire_bytes(payload)
    return BenchmarkRow(
        scenario=scenario,
        iterations=iterations,
        failures=failures,
        p50_ms=round(_percentile(latencies_ms, 0.50), 2),
        p95_ms=round(_percentile(latencies_ms, 0.95), 2),
        wire_bytes=wire_bytes,
        peak_rss_kib=_ru_maxrss_kib(resource.RUSAGE_SELF),
    )


def _measure_cold_subprocess(
    scenario: str,
    iterations: int,
    command: list[str],
    env: dict[str, str],
    *,
    output_format: str = "markdown",
) -> BenchmarkRow:
    latencies_ms: list[float] = []
    failures = 0
    wire_bytes = 0
    for _ in range(iterations):
        start = time.perf_counter()
        proc = subprocess.run(
            command,
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        latencies_ms.append(elapsed_ms)
        if proc.returncode != 0:
            failures += 1
            continue
        if output_format == "json":
            try:
                payload: object = json.loads(proc.stdout)
            except json.JSONDecodeError:
                failures += 1
                continue
        else:
            payload = proc.stdout
        if _is_failed_payload(payload):
            failures += 1
        wire_bytes = len(proc.stdout.encode("utf-8"))
    return BenchmarkRow(
        scenario=scenario,
        iterations=iterations,
        failures=failures,
        p50_ms=round(_percentile(latencies_ms, 0.50), 2),
        p95_ms=round(_percentile(latencies_ms, 0.95), 2),
        wire_bytes=wire_bytes,
        peak_rss_kib=_ru_maxrss_kib(resource.RUSAGE_CHILDREN),
    )


def _make_batch_runner(
    calls: list[dict[str, object]],
    subjects: dict[str, dict[str, object]],
    as_of: str,
    output_format: str,
) -> Callable[[], object]:
    import fatebridge

    def _run() -> object:
        if output_format == "json":
            return fatebridge.batch(
                calls, subjects=subjects, as_of=as_of, format="json"
            )
        return fatebridge.batch(
            calls, subjects=subjects, as_of=as_of, format="markdown"
        )

    return _run


def run_benchmarks(
    iterations: int, *, output_format: str = "markdown"
) -> list[BenchmarkRow]:
    with TemporaryDirectory(prefix="fatebridge-bench-") as empty_home:
        bench_env = isolated_ci_env(os.environ, empty_home)
        os.environ.clear()
        os.environ.update(bench_env)

        import fatebridge

        if output_format == "json":
            fatebridge.discover(format="json")
        else:
            fatebridge.discover(format="markdown")

        rows: list[BenchmarkRow] = []

        if output_format == "json":
            cold_sdk_code = (
                "import json, fatebridge; "
                f"out = fatebridge.run('bazi_birth_chart', {json.dumps(BAZI_SUBJECT)}, as_of={AS_OF!r}, format='json'); "
                "print(json.dumps(out, ensure_ascii=False, separators=(',', ':')))"
            )
        else:
            cold_sdk_code = (
                "import fatebridge; "
                f"print(fatebridge.run('bazi_birth_chart', {json.dumps(BAZI_SUBJECT)}, as_of={AS_OF!r}, format='markdown'))"
            )
        rows.append(
            _measure_cold_subprocess(
                "sdk_cold_bazi_birth_chart",
                iterations,
                [sys.executable, "-c", cold_sdk_code],
                bench_env,
                output_format=output_format,
            )
        )
        rows.append(
            _measure_cold_subprocess(
                "cli_cold_bazi_birth_chart",
                iterations,
                [
                    sys.executable,
                    "-m",
                    "fatebridge.cli",
                    "bazi_birth_chart",
                    "--gender",
                    "male",
                    "--birth-year",
                    "1990",
                    "--birth-month",
                    "5",
                    "--birth-day",
                    "15",
                    "--birth-hour",
                    "10",
                    "--birth-minute",
                    "30",
                    "--birth-timezone",
                    "Asia/Shanghai",
                    "--birth-place",
                    "北京",
                    "--as-of",
                    AS_OF,
                    "--format",
                    output_format,
                ],
                bench_env,
                output_format=output_format,
            )
        )

        def _sdk_run(
            tool: str, args: dict[str, object], *, include: list[str] | None = None
        ) -> object:
            if output_format == "json":
                return fatebridge.run(
                    tool, args, include=include, as_of=AS_OF, format="json"
                )
            return fatebridge.run(
                tool, args, include=include, as_of=AS_OF, format="markdown"
            )

        rows.append(
            _measure_in_process(
                "sdk_warm_bazi_birth_chart",
                iterations,
                lambda: _sdk_run("bazi_birth_chart", BAZI_SUBJECT),
            )
        )
        rows.append(
            _measure_in_process(
                "sdk_warm_astrology_chart",
                iterations,
                lambda: _sdk_run("astrology_chart", ASTRO_ARGS),
            )
        )
        rows.append(
            _measure_in_process(
                "discover_overview",
                iterations,
                lambda: (
                    fatebridge.discover(format="json")
                    if output_format == "json"
                    else fatebridge.discover(format="markdown")
                ),
            )
        )
        rows.append(
            _measure_in_process(
                "discover_timing_brief",
                iterations,
                lambda: (
                    fatebridge.discover(intent="timing", detail="brief", format="json")
                    if output_format == "json"
                    else fatebridge.discover(
                        intent="timing", detail="brief", format="markdown"
                    )
                ),
            )
        )
        rows.append(
            _measure_in_process(
                "discover_western_brief",
                iterations,
                lambda: (
                    fatebridge.discover(
                        tradition="western", detail="brief", format="json"
                    )
                    if output_format == "json"
                    else fatebridge.discover(
                        tradition="western", detail="brief", format="markdown"
                    )
                ),
            )
        )
        rows.append(
            _measure_in_process(
                "long_window_bazi_monthly_36m",
                iterations,
                lambda: _sdk_run(
                    "bazi_timing",
                    {
                        **BAZI_SUBJECT,
                        "scope": "monthly",
                        "window_start": "2026-01-01",
                        "window_end": "2028-12-31",
                    },
                ),
            )
        )
        rows.append(
            _measure_in_process(
                "long_window_transit_366d",
                iterations,
                lambda: _sdk_run(
                    "transit_chart",
                    {
                        **ASTRO_ARGS,
                        "window_start": "2026-01-01",
                        "window_end": "2027-01-01",
                    },
                ),
            )
        )

        single_call: list[dict[str, object]] = [
            {"id": "c0", "tool": "bazi_birth_chart", "subject": "p0"}
        ]
        rows.append(
            _measure_in_process(
                "batch_1_call",
                iterations,
                _make_batch_runner(
                    single_call, {"p0": BAZI_SUBJECT}, AS_OF, output_format
                ),
            )
        )

        for count in (16, 64):
            repeated_calls: list[dict[str, object]] = [
                {"id": f"c{idx}", "tool": "bazi_birth_chart", "subject": "p0"}
                for idx in range(count)
            ]
            rows.append(
                _measure_in_process(
                    f"batch_{count}_repeated",
                    iterations,
                    _make_batch_runner(
                        repeated_calls, {"p0": BAZI_SUBJECT}, AS_OF, output_format
                    ),
                )
            )
            distinct_subjects = _distinct_bazi_subjects(count)
            distinct_calls: list[dict[str, object]] = [
                {"id": f"c{idx}", "tool": "bazi_birth_chart", "subject": f"p{idx}"}
                for idx in range(count)
            ]
            rows.append(
                _measure_in_process(
                    f"batch_{count}_distinct",
                    iterations,
                    _make_batch_runner(
                        distinct_calls, distinct_subjects, AS_OF, output_format
                    ),
                )
            )

        rows.append(
            _measure_in_process(
                "audit_full_bazi_birth_chart",
                iterations,
                lambda: _sdk_run("bazi_birth_chart", BAZI_SUBJECT, include=["*"]),
            )
        )
        return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--iterations",
        type=int,
        default=3,
        help="Number of measured iterations per scenario (default: 3).",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format to benchmark (default: markdown).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit benchmark rows as JSON.",
    )
    args = parser.parse_args(argv)
    if args.iterations < 1:
        raise SystemExit("--iterations must be >= 1")

    rows = run_benchmarks(args.iterations, output_format=args.format)
    if args.json:
        print(
            json.dumps(
                [row.__dict__ for row in rows],
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        header = f"{'scenario':32} {'iter':>4} {'fail':>4} {'p50_ms':>9} {'p95_ms':>9} {'wire_B':>9} {'rss_KiB':>9}"
        print(header)
        print("-" * len(header))
        for row in rows:
            print(
                f"{row.scenario:32} {row.iterations:4d} {row.failures:4d} "
                f"{row.p50_ms:9.2f} {row.p95_ms:9.2f} {row.wire_bytes:9d} {row.peak_rss_kib:9d}"
            )
    return 1 if any(row.failures > 0 for row in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
