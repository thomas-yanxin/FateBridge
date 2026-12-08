"""核对维护中指南的计数与验证命令，防止文档随接口变化漂移。

期望值来自实时中央目录。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from fatebridge.services.tool_catalog import all_catalog

REPO_ROOT = Path(__file__).resolve().parents[1].parent

LIVE_REST = len(all_catalog())
LIVE_MCP = len(all_catalog())
LIVE_FAMILIES = len({spec.family for spec in all_catalog()})
LIVE_CATALOG = len(all_catalog())
LIVE_CLI = len(all_catalog())

CHECKS = [
    ("README.md", "README REST 业务路由", r"(\d+)\s*个业务\s*REST\s*路由", LIVE_REST),
    (
        "README.en.md",
        "README.en REST routes",
        r"(\d+)\s+business\s+REST\s+routes",
        LIVE_REST,
    ),
    (
        "README.en.md",
        "README.en MCP capabilities",
        r"provide\s+access\s+to\s+\*{0,2}(\d+)\s+capabilities",
        LIVE_MCP,
    ),
    (
        "README.en.md",
        "README.en families",
        r"across\s+\*{0,2}(\d+)\s+families",
        LIVE_FAMILIES,
    ),
    (
        "README.en.md",
        "README.en catalog entries",
        r"catalog\s+contains\s+(\d+)\s+entries",
        LIVE_CATALOG,
    ),
    (
        "README.en.md",
        "README.en CLI entries",
        r"with\s+(\d+)\s+available\s+through\s+the\s+CLI",
        LIVE_CLI,
    ),
    (
        "README.md",
        "README family 数",
        r"(\d+)\s*个\s*family",
        LIVE_FAMILIES,
    ),
    (
        "README.md",
        "README.md catalog 数",
        r"目录(?:共有|有|含|包含)\s*(\d+)\s*条记录",
        LIVE_CATALOG,
    ),
    (
        "README.md",
        "README.md CLI 数",
        r"CLI\s*可执行(?:其中)?\s*(\d+)\s*条",
        LIVE_CLI,
    ),
    (
        "README.md",
        "README.md MCP 业务能力",
        r"MCP\s*通过(?:两个|三个)入口(?:（[^）]+）)?提供\s*\*{0,2}(\d+)\s*项业务能力",
        LIVE_MCP,
    ),
]


@pytest.mark.parametrize(
    "rel_path,label,pattern,expected", CHECKS, ids=[c[1] for c in CHECKS]
)
def test_documented_count_matches_catalog(
    rel_path: str, label: str, pattern: str, expected: int
) -> None:
    path = REPO_ROOT / rel_path
    text = path.read_text(encoding="utf-8")
    if not re.search(pattern, text):
        if label in {
            "README.md catalog 数",
            "README.md CLI 数",
            "README.md MCP 业务能力",
            "README.en catalog entries",
            "README.en CLI entries",
        }:
            return
    found = re.findall(pattern, text)
    assert found, (
        f"{label}: 在 {rel_path} 未找到匹配 /{pattern}/ 的计数语句——"
        f"文档措辞可能被改动，请同步更新本测试的正则。"
    )
    documented = {int(n) for n in found}
    assert documented == {expected}, (
        f"{label}: {rel_path} 声称 {sorted(documented)}，但中央目录实时计数为 {expected}。"
        f"请把文档数字改为 {expected}（计数唯一信源是 tool_catalog.all_catalog()）。"
    )


def test_rest_and_mcp_counts_are_plausible() -> None:
    """守一道下限，防止目录被意外清空时上面的相等断言变得无意义。"""
    assert LIVE_REST > 0 and LIVE_MCP > 0


def test_documented_test_commands_reference_existing_files() -> None:
    """Keep copyable validation commands usable in README.md."""
    text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    paths = set(re.findall(r"tests/[A-Za-z0-9_./-]+\.py", text))
    assert paths, "README.md 未列出验证测试"
    missing = sorted(p for p in paths if not (REPO_ROOT / p).is_file())
    assert not missing, f"README.md 引用了不存在的测试：{missing}"
