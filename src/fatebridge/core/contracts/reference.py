"""Reference and place-lookup output contracts."""

from __future__ import annotations

from typing import Annotated

from pydantic import JsonValue

from fatebridge.core.contracts.base import FULL_FACT, ProjectedOutput
from fatebridge.core.receipt_models import Object, RunMetadata


class PlaceLookupOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    query: Annotated[str | None, FULL_FACT] = None
    status: Annotated[str | None, FULL_FACT] = None
    resolved: Object | None = None
    candidates: list[JsonValue] | None = None
    candidates_total_count: int | None = None
    candidates_truncated: bool | None = None
