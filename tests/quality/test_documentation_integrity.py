"""Verify live documentation examples and schema paths against active tool models."""

import json
from pathlib import Path

import pytest

from fatebridge.services.tool_catalog import all_catalog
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
    specs = {spec.name: spec for spec in all_catalog()}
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


def test_docs_contain_valid_runnable_batch_json_examples() -> None:
    """Published agent/API docs contain copy-pasteable batch JSON examples that execute cleanly."""
    import re

    from fatebridge.application.batch import BatchRequest, execute_batch

    root = check_docs.ROOT
    required_docs = [
        "README.md",
        "README.en.md",
        "AGENTS.md",
        "docs/agent-guide.md",
        "docs/api-reference.md",
        "docs/examples/README.md",
    ]
    doc_paths = [root / rel for rel in required_docs]
    json_block_re = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)

    docs_with_batch_examples: dict[str, list[dict[str, object]]] = {}
    for path in doc_paths:
        text = path.read_text(encoding="utf-8")
        batch_blocks: list[dict[str, object]] = []
        for match in json_block_re.finditer(text):
            raw = match.group(1).strip()
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict) and isinstance(parsed.get("calls"), list):
                batch_blocks.append(parsed)
        if batch_blocks:
            docs_with_batch_examples[path.relative_to(root).as_posix()] = batch_blocks

    missing = [doc for doc in required_docs if doc not in docs_with_batch_examples]
    assert (
        not missing
    ), f"Missing copy-pasteable ```json batch example block in: {missing}"

    specs = {spec.name: spec for spec in all_catalog()}
    for rel_path, blocks in docs_with_batch_examples.items():
        has_arguments_example = False
        for idx, batch_payload in enumerate(blocks):
            req = BatchRequest.model_validate(batch_payload)
            raw_calls = batch_payload.get("calls")
            if isinstance(raw_calls, list) and any(
                isinstance(call, dict)
                and isinstance(call.get("arguments"), dict)
                and bool(call["arguments"])
                for call in raw_calls
            ):
                has_arguments_example = True
            result = execute_batch(specs, req)
            assert (
                result.get("status") == "ok"
            ), f"{rel_path} batch example #{idx} status != 'ok': {result}"
        assert has_arguments_example, (
            f"{rel_path} canonical batch JSON example must include a non-empty "
            '`"arguments"` dict on at least one call'
        )
