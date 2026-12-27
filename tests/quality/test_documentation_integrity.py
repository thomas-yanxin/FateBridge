"""Verify live documentation examples and schema paths against active tool models."""

import json
import re

from fatebridge.services.tool_catalog import all_catalog
from scripts import check_docs

EXAMPLE_TOOL_MAP = {
    "docs/examples/demo-subject.json": "astrology_chart",
    "docs/examples/fengshui-home.json": "fengshui_assess",
    "docs/examples/fengshui-xuankong.json": "fengshui_flying_stars",
    "docs/examples/liuyao-conditional-demo.json": "liuyao",
}


def test_example_json_files_validate_against_live_request_models() -> None:
    """Every published JSON example maps to a live tool and validates cleanly."""
    root = check_docs.ROOT
    discovered = {
        path.relative_to(root).as_posix()
        for path in (root / "docs" / "examples").rglob("*.json")
    }
    assert discovered == set(EXAMPLE_TOOL_MAP)
    specs = {spec.name: spec for spec in all_catalog()}
    for rel_path, tool_name in sorted(EXAMPLE_TOOL_MAP.items()):
        payload = json.loads((root / rel_path).read_text(encoding="utf-8"))
        specs[tool_name].request_model.model_validate(payload)


def test_docs_contain_valid_runnable_batch_json_examples() -> None:
    """Published agent/API docs contain copy-pasteable batch JSON examples that execute cleanly."""
    from fatebridge.application.batch import BatchRequest, execute_batch

    root = check_docs.ROOT
    always_required = ["README.md", "README.en.md"]
    optional_docs = [
        "AGENTS.md",
    ]
    doc_paths = [
        root / rel
        for rel in always_required + [r for r in optional_docs if (root / r).is_file()]
    ]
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

    missing = [doc for doc in always_required if doc not in docs_with_batch_examples]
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


def test_documented_env_vars_exist_in_runtime_source() -> None:
    """Every env var name documented in SECURITY.md and .env.example must exist in src/fatebridge/."""
    root = check_docs.ROOT
    env_var_re = re.compile(
        r"\b(?:FATEBRIDGE_[A-Z0-9_]+|API_[A-Z0-9_]+|ALLOWED_ORIGINS)\b"
    )
    src_text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted((root / "src" / "fatebridge").rglob("*.py"))
    )
    unknown: dict[str, list[str]] = {}
    for rel_path in ("SECURITY.md", ".env.example"):
        doc_vars = sorted(
            set(env_var_re.findall((root / rel_path).read_text(encoding="utf-8")))
        )
        missing = [name for name in doc_vars if name not in src_text]
        if missing:
            unknown[rel_path] = missing
    assert not unknown, f"Documented env vars not found in src/fatebridge/: {unknown}"
