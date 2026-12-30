"""Parity and laziness checks for the precomputed brief discovery catalog."""

from __future__ import annotations

import subprocess
import sys
from dataclasses import replace

from fatebridge.application.description import (
    _compute_brief_spec_live,
    _precomputed_brief_catalog,
    describe_brief_spec,
)
from fatebridge.application.tool_catalog import all_catalog


def test_brief_catalog_matches_live_computation() -> None:
    specs = all_catalog()
    precomputed = _precomputed_brief_catalog()
    assert set(precomputed.keys()) == {spec.name for spec in specs}
    for spec in specs:
        live = _compute_brief_spec_live(spec)
        assert precomputed[spec.name] == live, f"brief_catalog drift for {spec.name}"
        assert describe_brief_spec(spec) == live


def test_modified_spec_bypasses_precomputed_brief_catalog() -> None:
    base = next(spec for spec in all_catalog() if spec.name == "bazi_birth_chart")
    overridden = replace(base, summary="custom override")
    result = describe_brief_spec(overridden)
    assert result["summary"] == "custom override"
    assert describe_brief_spec(base)["summary"] == base.summary


def test_discover_timing_brief_stays_lazy() -> None:
    code = (
        "import sys, fatebridge; "
        "res = fatebridge.discover(intent='timing', detail='brief', format='json'); "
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
