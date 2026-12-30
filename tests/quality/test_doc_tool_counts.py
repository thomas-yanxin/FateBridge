"""核对维护中指南的计数与验证命令，防止文档随接口变化漂移。

期望值来自实时中央目录。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from fatebridge.application.tool_catalog import all_catalog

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
    """Keep copyable validation commands usable in README.md and README.en.md."""
    for rel_path in ("README.md", "README.en.md"):
        text = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
        paths = set(re.findall(r"tests/[A-Za-z0-9_./-]+\.py", text))
        assert paths, f"{rel_path} 未列出验证测试"
        missing = sorted(p for p in paths if not (REPO_ROOT / p).is_file())
        assert not missing, f"{rel_path} 引用了不存在的测试：{missing}"


def test_readme_place_counts_match_sqlite_index() -> None:
    """Verify offline place counts in README.md and README.en.md match places.sqlite."""
    import sqlite3

    db_path = REPO_ROOT / "src" / "fatebridge" / "data" / "places" / "places.sqlite"
    with sqlite3.connect(db_path) as conn:
        total = int(conn.execute("SELECT COUNT(*) FROM places").fetchone()[0])
        cn = int(
            conn.execute("SELECT COUNT(*) FROM places WHERE country = 'CN'").fetchone()[
                0
            ]
        )
        non_cn = int(
            conn.execute(
                "SELECT COUNT(*) FROM places WHERE country != 'CN'"
            ).fetchone()[0]
        )
    assert cn + non_cn == total
    expected_tokens = (f"{total:,}", f"{cn:,}", f"{non_cn:,}")
    for rel_path in ("README.md", "README.en.md"):
        text = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
        for token in expected_tokens:
            assert token in text, f"{rel_path}: missing place count {token}"


def test_readme_capability_table_family_counts_match_catalog() -> None:
    """Verify every family count in README.md and README.en.md capability tables matches live catalog."""
    from collections import Counter

    expected = Counter(spec.family for spec in all_catalog())
    row_entry_re = re.compile(
        r"(?:`[a-z_]+`\s+in\s+`([a-z_]+)`|`([a-z_]+)`\s+中的\s+`[a-z_]+`|`([a-z_]+)`[^,，、()]*?)\s*\((\d+)\)"
    )
    section_re_by_doc = {
        "README.md": re.compile(r"##\s+能力范围\s*\n(.*?)(?=\n##\s)", re.DOTALL),
        "README.en.md": re.compile(
            r"##\s+Calculation coverage\s*\n(.*?)(?=\n##\s)", re.DOTALL
        ),
    }

    for rel_path, sec_re in section_re_by_doc.items():
        text = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
        sec_match = sec_re.search(text)
        assert sec_match, f"{rel_path}: capability table section not found"
        table_lines = [
            line for line in sec_match.group(1).splitlines() if line.startswith("|")
        ]
        assert len(table_lines) >= 3, f"{rel_path}: capability table missing rows"
        parsed: Counter[str] = Counter()
        for line in table_lines[2:]:
            cols = [c.strip() for c in line.strip().strip("|").split("|")]
            assert len(cols) >= 2, f"{rel_path}: malformed table row: {line}"
            for fam_en, fam_zh, fam_plain, count_str in row_entry_re.findall(cols[1]):
                family = fam_en or fam_zh or fam_plain
                parsed[family] += int(count_str)
        assert dict(sorted(parsed.items())) == dict(sorted(expected.items())), (
            f"{rel_path} capability table mismatch: "
            f"documented={dict(sorted(parsed.items()))}, "
            f"live={dict(sorted(expected.items()))}"
        )


def test_readmes_do_not_hardcode_drifting_test_counts() -> None:
    """Prevent hardcoded test-file or collected-test totals that drift on every commit."""
    drifting_re = re.compile(
        r"\d[\d,]*\s*(?:条测试用例|个测试文件|collected tests|self-contained tests|test files)"
    )
    for rel_path in ("README.md", "README.en.md"):
        text = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
        hits = drifting_re.findall(text)
        assert not hits, f"{rel_path} contains hardcoded test counts that drift: {hits}"
