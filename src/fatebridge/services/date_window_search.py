"""Cross-tradition deterministic date & window search service."""

from __future__ import annotations

from collections.abc import Mapping

from fatebridge.core.date_window_search import (
    DEFAULT_SEARCH_MAX_RESULTS,
    DateWindowSearchResult,
    SearchGranularity,
    search_date_window,
)


def calculate_date_window_search(
    *,
    start_date: str,
    end_date: str,
    timezone: str = "Asia/Shanghai",
    granularity: SearchGranularity = "day",
    reference_clock: str = "12:00:00",
    almanac: Mapping[str, object] | None = None,
    western: Mapping[str, object] | None = None,
    vedic: Mapping[str, object] | None = None,
    ayanamsa: str = "lahiri",
    max_results: int = DEFAULT_SEARCH_MAX_RESULTS,
) -> DateWindowSearchResult:
    """Service entry point for cross-tradition calendar/astronomical reverse search."""
    return search_date_window(
        start_date=start_date,
        end_date=end_date,
        timezone=timezone,
        granularity=granularity,
        reference_clock=reference_clock,
        almanac=almanac,
        western=western,
        vedic=vedic,
        ayanamsa=ayanamsa,
        max_results=max_results,
    )
