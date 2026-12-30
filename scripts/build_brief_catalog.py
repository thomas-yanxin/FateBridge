"""Generate the precomputed brief discovery catalog for built-in ToolSpecs."""

from __future__ import annotations

import json
from pathlib import Path

from fatebridge.application.description import _compute_brief_spec_live
from fatebridge.application.tool_catalog import all_catalog

OUTPUT_PATH = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "fatebridge"
    / "data"
    / "reference"
    / "brief_catalog.json"
)


def build_brief_catalog() -> dict[str, object]:
    return {
        spec.name: _compute_brief_spec_live(spec)
        for spec in sorted(all_catalog(), key=lambda s: s.name)
    }


def main() -> int:
    catalog = build_brief_catalog()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(catalog, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(catalog)} entries to {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
