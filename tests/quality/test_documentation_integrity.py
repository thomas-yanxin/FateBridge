"""Verify live documentation examples and schema paths against active tool models."""

import json
from pathlib import Path

import pytest

from fatebridge.services.tool_catalog import CATALOG
from scripts import check_docs

EXAMPLE_TOOL_MAP = {
    "examples/demo-subject.json": "astrology_chart",
    "docs/examples/fengshui-home.json": "fengshui_assess",
    "docs/examples/fengshui-xuankong.json": "fengshui_xuankong_house_chart",
    "docs/examples/liuyao-conditional-demo.json": "liuyao",
}


def test_example_json_files_validate_against_live_request_models() -> None:
    """Every published JSON example maps to a live tool and validates cleanly."""
    root = check_docs.ROOT
    discovered = {
        path.relative_to(root).as_posix()
        for folder in (root / "examples", root / "docs" / "examples")
        for path in folder.rglob("*.json")
    }
    assert discovered == set(EXAMPLE_TOOL_MAP)
    specs = {spec.name: spec for spec in CATALOG}
    for rel_path, tool_name in sorted(EXAMPLE_TOOL_MAP.items()):
        payload = json.loads((root / rel_path).read_text(encoding="utf-8"))
        specs[tool_name].request_model.model_validate(payload)


def test_interpretation_schema_paths_valid_and_rejects_stale_qimen_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert check_docs.check_interpretation_schema_paths() == []
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)
    qimen_doc = tmp_path / "docs/interpretation/zhanbu/qimen-evidence.md"
    qimen_doc.parent.mkdir(parents=True, exist_ok=True)
    qimen_doc.write_text(
        "# 奇门盘面证据\n\n宫内读取 `evidence.door_palace_relation` 与 `qualification.door_palace_evidence`。\n",
        encoding="utf-8",
    )
    assert check_docs.main([]) == 1
    out = capsys.readouterr().out
    assert "evidence.door_palace_relation" in out
    assert "qualification.door_palace_evidence" in out
