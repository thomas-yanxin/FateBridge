"""Verify live documentation examples and schema paths against active tool models."""

import json
import re
from urllib.parse import unquote, urlsplit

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
        "docs/agent/quickstart.md",
        "docs/agent/protocol.md",
        "docs/reference/api-reference.md",
        "docs/examples/README.md",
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


def test_docs_readme_indexes_all_maintained_docs() -> None:
    """Every maintained Markdown doc under docs/ (except contract snapshots) is linked in docs/README.md."""
    docs_root = check_docs.ROOT / "docs"
    readme_path = docs_root / "README.md"
    if not readme_path.is_file():
        return
    contracts_dir = (docs_root / "contracts").resolve()
    contracts_readme = (contracts_dir / "README.md").resolve()

    maintained = {
        path.resolve()
        for path in docs_root.rglob("*.md")
        if path.resolve() != readme_path.resolve()
        and not (
            contracts_dir in path.resolve().parents
            and path.resolve() != contracts_readme
        )
    }

    doc = check_docs.inspect_markdown(readme_path.read_text(encoding="utf-8"))
    linked_targets = {
        (readme_path.parent / unquote(url.path)).resolve()
        for _, target in doc.links
        for url in (urlsplit(target),)
        if not url.scheme and not url.netloc and url.path
    }
    orphans = sorted(
        path.relative_to(check_docs.ROOT).as_posix()
        for path in maintained - linked_targets
    )
    assert not orphans, f"docs/README.md is missing links to maintained docs: {orphans}"


def test_skill_md_tool_names_match_live_catalog() -> None:
    """Every tool name in skills/fatebridge/SKILL.md decision tree resolves in the live catalog."""
    skill_path = (check_docs.ROOT / "skills" / "fatebridge" / "SKILL.md").resolve()
    assert skill_path.is_file()
    assert skill_path in {path.resolve() for path in check_docs.markdown_paths()}

    text = skill_path.read_text(encoding="utf-8")
    tree_section = text.split("## Tool Routing Decision Tree", 1)[1].split("\n## ", 1)[
        0
    ]
    items_section = tree_section.split("\n2. ", 1)[1]
    stripped = re.sub(r"\([^)]*\)", "", items_section)
    tool_names = {
        token
        for token in re.findall(r"`([a-z][a-z0-9_]+)`", stripped)
        if token != "run_batch"
    }
    assert len(tool_names) >= 30, sorted(tool_names)
    live_catalog = {spec.name for spec in all_catalog()}
    missing = sorted(tool_names - live_catalog)
    assert (
        not missing
    ), f"skills/fatebridge/SKILL.md references unknown tools: {missing}"
