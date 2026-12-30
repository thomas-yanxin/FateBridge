"""Mixed-tradition 4-thread Swiss Ephemeris concurrency parity tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import fatebridge


def _strip_volatile(payload: dict[str, object]) -> dict[str, object]:
    cleaned = dict(payload)
    cleaned.pop("run_metadata", None)
    return cleaned


def test_mixed_tradition_four_thread_swisseph_parity() -> None:
    jobs: list[tuple[str, dict[str, object]]] = [
        (
            "vedic_raman",
            {
                "tool": "vedic_chart",
                "args": {
                    "birth_date": "1992-05-15",
                    "birth_hour": 8,
                    "birth_place": "北京",
                    "ayanamsa": "raman",
                },
            },
        ),
        (
            "vedic_kp",
            {
                "tool": "vedic_chart",
                "args": {
                    "birth_date": "1992-05-15",
                    "birth_hour": 8,
                    "birth_place": "北京",
                    "ayanamsa": "kp",
                },
            },
        ),
        (
            "horary_sidereal",
            {
                "tool": "western_event_chart",
                "args": {
                    "event_kind": "horary",
                    "quesited_house": 7,
                    "analysis_year": 2026,
                    "analysis_month": 5,
                    "analysis_day": 15,
                    "analysis_hour": 10,
                    "analysis_place": "London",
                    "zodiac_type": "sidereal",
                },
            },
        ),
        (
            "primary_dir",
            {
                "tool": "primary_directions",
                "args": {
                    "birth_date": "1992-05-15",
                    "birth_hour": 8,
                    "birth_place": "北京",
                    "analysis_year": 2026,
                    "analysis_month": 5,
                    "analysis_day": 15,
                },
            },
        ),
    ]

    baselines = {
        label: _strip_volatile(
            fatebridge.run(
                str(spec["tool"]),
                dict(spec["args"]),  # type: ignore[arg-type]
                as_of="2026-06-15T10:00:00Z",
                format="json",
            )
        )
        for label, spec in jobs
    }
    for label, out in baselines.items():
        assert "error_code" not in out, (label, out)

    def _run_one(item: tuple[str, dict[str, object]]) -> tuple[str, dict[str, object]]:
        label, spec = item
        return label, _strip_volatile(
            fatebridge.run(
                str(spec["tool"]),
                dict(spec["args"]),  # type: ignore[arg-type]
                as_of="2026-06-15T10:00:00Z",
                format="json",
            )
        )

    repeated = jobs * 3
    with ThreadPoolExecutor(max_workers=4) as pool:
        concurrent_results = list(pool.map(_run_one, repeated))

    for label, out in concurrent_results:
        assert out == baselines[label], f"Concurrency mismatch for {label}"
