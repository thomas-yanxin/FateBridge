"""Validate workspace Agent skills under skills/ against live FateBridge contracts."""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from fatebridge.application.batch import BatchRequest, execute_batch
from fatebridge.core.public_output import AUDIT_VIEW_NAME
from fatebridge.services.tool_catalog import all_catalog
from scripts import check_docs

ROOT = check_docs.ROOT
SKILLS_DIR = ROOT / "skills"
EXPECTED_SKILLS = {
    "fatebridge-core",
    "fatebridge-self-profile",
    "fatebridge-relationships",
    "fatebridge-timing-and-choices",
    "fatebridge-divination",
    "fatebridge-city-and-space",
    "fatebridge-psychometrics",
}
ROUTING_MATRIX = (
    SKILLS_DIR / "fatebridge-core" / "references" / "tool-routing-matrix.md"
)


def _skill_markdown_files() -> list[Path]:
    return sorted(SKILLS_DIR.rglob("*.md"))


def _split_frontmatter(text: str) -> tuple[str, dict[str, object], str]:
    match = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n(.*)$", text, re.DOTALL)
    assert (
        match is not None
    ), "SKILL.md must begin with YAML frontmatter delimited by ---"
    raw_frontmatter = match.group(1)
    loaded = yaml.safe_load(raw_frontmatter)
    assert isinstance(loaded, dict), "YAML frontmatter must decode to a mapping"
    return raw_frontmatter, loaded, match.group(2)


def test_expected_skill_directories_and_frontmatter() -> None:
    """All seven expected skills exist with valid lowercase names and non-empty descriptions."""
    actual_dirs = {
        path.name
        for path in SKILLS_DIR.iterdir()
        if path.is_dir() and not path.name.startswith(".")
    }
    assert actual_dirs == EXPECTED_SKILLS

    for skill_name in sorted(EXPECTED_SKILLS):
        skill_dir = SKILLS_DIR / skill_name
        skill_md = skill_dir / "SKILL.md"
        assert skill_md.is_file(), f"Missing {skill_md}"
        raw_frontmatter, frontmatter, body = _split_frontmatter(
            skill_md.read_text(encoding="utf-8")
        )
        assert (
            "<" not in raw_frontmatter and ">" not in raw_frontmatter
        ), f"{skill_md} frontmatter must not contain angle brackets (< or >)"
        assert frontmatter.get("name") == skill_name
        assert frontmatter.get("agent_created") is True
        assert re.fullmatch(r"[a-z0-9-]+", str(frontmatter["name"]))
        for required_str in (
            "display_name",
            "display_name_en",
            "description",
            "description_zh",
            "description_en",
            "version",
            "author",
        ):
            value = str(frontmatter.get(required_str) or "").strip()
            assert value, f"{skill_md} frontmatter {required_str} must be non-empty"
            if required_str == "description":
                assert (
                    "<" not in value and ">" not in value
                ), f"{skill_md} description cannot contain angle brackets"
        assert re.fullmatch(
            r"\d+\.\d+\.\d+", str(frontmatter["version"]).strip()
        ), f"{skill_md} version must follow SemVer (e.g. 1.0.0)"
        for examples_key in ("examples_zh", "examples_en"):
            examples = frontmatter.get(examples_key)
            assert (
                isinstance(examples, list) and examples
            ), f"{skill_md} frontmatter {examples_key} must be a non-empty list"
            assert all(
                isinstance(item, str) and item.strip() for item in examples
            ), f"{skill_md} frontmatter {examples_key} items must be non-empty strings"
        refs_dir = skill_dir / "references"
        if refs_dir.is_dir():
            for ref_file in sorted(refs_dir.glob("*.md")):
                ref_token = f"@references/{ref_file.name}"
                assert (
                    ref_token in body
                ), f"{skill_md} must cite {ref_token} per WorkBuddy spec"


def test_skill_markdown_links_anchors_fences_and_json() -> None:
    """Every Markdown file under skills/ passes link, anchor, fence, and JSON checks."""
    md_files = _skill_markdown_files()
    assert md_files
    documents = {
        path.resolve(): check_docs.inspect_markdown(path.read_text(encoding="utf-8"))
        for path in md_files
    }
    errors: list[str] = []
    for path, document in documents.items():
        label = path.relative_to(ROOT).as_posix()
        errors.extend(f"{label}:{err}" for err in document.errors)
        for line_no, target in document.links:
            if target.startswith(("http://", "https://")):
                continue
            target_path, _, fragment = target.partition("#")
            dest = (path.parent / target_path).resolve() if target_path else path
            if not dest.exists():
                errors.append(f"{label}:{line_no}: missing local target: {target}")
            elif fragment and dest.suffix == ".md":
                linked = documents.get(dest)
                if linked is None:
                    linked = check_docs.inspect_markdown(
                        dest.read_text(encoding="utf-8")
                    )
                if fragment not in linked.anchors:
                    errors.append(
                        f"{label}:{line_no}: missing heading anchor: {target}"
                    )
    assert not errors, "\n".join(errors)


def test_skill_routing_matrix_covers_all_live_catalog_tools() -> None:
    """The core routing matrix documents every tool in all_catalog()."""
    matrix_text = ROUTING_MATRIX.read_text(encoding="utf-8")
    live_names = {spec.name for spec in all_catalog()}
    missing = sorted(name for name in live_names if f"`{name}`" not in matrix_text)
    assert not missing, f"Missing live tools in tool-routing-matrix.md: {missing}"


def test_skill_batch_examples_and_tool_view_references_are_live() -> None:
    """Embedded batch examples execute cleanly and cited tool/include names exist."""
    specs = {spec.name: spec for spec in all_catalog()}
    json_block_re = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)
    explicit_tool_re = re.compile(
        r"""(?:(?:"tool"\s*:\s*"([a-z0-9_]+)")|(?:tool\s*=\s*["']([a-z0-9_]+)["']))"""
    )

    for path in _skill_markdown_files():
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8")

        for match in explicit_tool_re.finditer(text):
            tool_name = match.group(1) or match.group(2)
            assert tool_name in specs, f"{rel} cites unknown tool {tool_name!r}"

        for idx, block in enumerate(json_block_re.finditer(text)):
            parsed = json.loads(block.group(1))
            if not isinstance(parsed, dict):
                continue
            if "calls" in parsed:
                req = BatchRequest.model_validate(parsed)
                for call in req.calls:
                    assert (
                        call.tool in specs
                    ), f"{rel} batch #{idx} unknown tool: {call.tool}"
                    valid_views = set(specs[call.tool].omit_views) | {
                        AUDIT_VIEW_NAME,
                        "*",
                    }
                    for view in call.include or []:
                        assert (
                            view in valid_views
                        ), f"{rel} batch #{idx} invalid view {view!r} for {call.tool}"
                result = execute_batch(specs, req)
                assert (
                    result.get("status") == "ok"
                ), f"{rel} batch #{idx} failed: {result}"
                assert (
                    result.get("failed") == 0
                ), f"{rel} batch #{idx} failed calls: {result}"
            elif "tool" in parsed and isinstance(parsed["tool"], str):
                tool_name = parsed["tool"]
                assert (
                    tool_name in specs
                ), f"{rel} example #{idx} unknown tool: {tool_name}"
                valid_views = set(specs[tool_name].omit_views) | {AUDIT_VIEW_NAME, "*"}
                raw_include = parsed.get("include")
                if isinstance(raw_include, list):
                    for view in raw_include:
                        assert (
                            view in valid_views
                        ), f"{rel} example #{idx} invalid view {view!r} for {tool_name}"
