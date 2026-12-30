"""Parity and laziness checks for the precomputed brief discovery catalog."""

from __future__ import annotations

import subprocess
import sys

from fatebridge.application.description import (
    _compute_brief_spec_live,
    _precomputed_brief_catalog,
    describe_brief_spec,
)
from fatebridge.services.tool_catalog import all_catalog


def test_brief_catalog_matches_live_computation() -> None:
    specs = all_catalog()
    precomputed = _precomputed_brief_catalog()
    assert set(precomputed.keys()) == {spec.name for spec in specs}
    for spec in specs:
        live = _compute_brief_spec_live(spec)
        assert precomputed[spec.name] == live, f"brief_catalog drift for {spec.name}"
        assert describe_brief_spec(spec) == live


def test_discover_timing_brief_stays_lazy() -> None:
    code = (
        "import sys, fatebridge; "
        "res = fatebridge.discover(intent='timing', detail='brief'); "
        "assert len(res['tools']) > 0; "
        "heavy = [m for m in ('numpy', 'erfa', 'astronomy', "
        "'fatebridge.services.bazi', 'fatebridge.services.western_timing', "
        "'fatebridge.core.contracts.bazi') if m in sys.modules]; "
        "assert not heavy, f'eagerly imported: {heavy}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
