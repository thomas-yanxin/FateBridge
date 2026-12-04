"""核对维护中指南的计数、能力清单与验证命令，防止文档随接口变化漂移。

期望值来自实时中央目录和 CLI 支持策略。
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest

from fatebridge.api import app
from fatebridge.services.tool_catalog import all_catalog

REPO_ROOT = Path(__file__).resolve().parents[1].parent

LIVE_REST = len(all_catalog())
LIVE_MCP = len(all_catalog())
LIVE_FAMILIES = len({spec.family for spec in all_catalog()})
LIVE_CATALOG = len(all_catalog())
LIVE_CLI = len(all_catalog())

# (相对路径, 人类可读标签, 抽取数字的正则, 期望的实时计数)
# 正则用 (\d+) 捕获文档当前声称的数字；期望值取自实时目录。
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
        "docs/reference/api-reference.md",
        "api-reference.md REST 业务路由",
        r"(\d+)\s*个业务\s*REST\s*路由",
        LIVE_REST,
    ),
    (
        "docs/developer/architecture.md",
        "architecture REST 业务路由",
        r"(\d+)\s*个业务\s*REST\s*路由",
        LIVE_REST,
    ),
    (
        "README.md",
        "README family 数",
        r"(\d+)\s*个\s*family",
        LIVE_FAMILIES,
    ),
    (
        "docs/reference/algorithm-coverage.md",
        "algorithm-coverage family 数",
        r"(\d+)\s*个\s*family",
        LIVE_FAMILIES,
    ),
]

for _path in (
    "README.md",
    "docs/reference/api-reference.md",
    "docs/developer/architecture.md",
    "docs/reference/algorithm-coverage.md",
):
    CHECKS.extend(
        [
            (
                _path,
                f"{_path} catalog 数",
                r"目录(?:共有|有|含|包含)\s*(\d+)\s*条记录",
                LIVE_CATALOG,
            ),
            (
                _path,
                f"{_path} CLI 数",
                r"CLI\s*可执行(?:其中)?\s*(\d+)\s*条",
                LIVE_CLI,
            ),
            (
                _path,
                f"{_path} MCP 业务能力",
                r"MCP\s*通过(?:两个|三个)入口(?:（[^）]+）)?提供\s*\*{0,2}(\d+)\s*项业务能力",
                LIVE_MCP,
            ),
        ]
    )

CHECKS.extend(
    [
        (
            "docs/reference/algorithm-coverage.md",
            "docs/reference/algorithm-coverage.md REST 数",
            r"REST\s*(?:公开|暴露)\s*\*{0,2}(\d+)\s*个工具",
            LIVE_REST,
        ),
        (
            "docs/README.md",
            "docs/README.md REST 路由数",
            r"(\d+)\s*个\s*REST\s*路由",
            LIVE_REST,
        ),
        (
            "docs/README.md",
            "docs/README.md family 数",
            r"(\d+)\s*个\s*family\s*/\s*\d+\s*项计算能力清单",
            LIVE_FAMILIES,
        ),
        (
            "docs/README.md",
            "docs/README.md 能力清单数",
            r"\d+\s*个\s*family\s*/\s*(\d+)\s*项计算能力清单",
            LIVE_CATALOG,
        ),
        (
            "docs/developer/configuration.md",
            "docs/developer/configuration.md 全量能力数",
            r"全量\s*(\d+)\s*项能力",
            LIVE_CATALOG,
        ),
    ]
)


@pytest.mark.parametrize(
    "rel_path,label,pattern,expected", CHECKS, ids=[c[1] for c in CHECKS]
)
def test_documented_count_matches_catalog(
    rel_path: str, label: str, pattern: str, expected: int
) -> None:
    path = REPO_ROOT / rel_path
    if rel_path not in {"README.md", "README.en.md"} and not path.is_file():
        pytest.skip(f"Optional doc removed: {rel_path}")
    text = path.read_text(encoding="utf-8")
    if rel_path in {"README.md", "README.en.md"} and not re.search(pattern, text):
        # Allow trimmed README links/counts when detailed docs are pruned, unless the claim is present.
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


def test_algorithm_matrix_covers_each_published_tool_once() -> None:
    """Catch missing/repeated tool rows even when prose totals were updated."""
    path = REPO_ROOT / "docs/reference/algorithm-coverage.md"
    if not path.is_file():
        pytest.skip("Optional doc removed: docs/reference/algorithm-coverage.md")
    text = path.read_text(encoding="utf-8")
    matrix = text.split("## 2. 逐 family 工具清单", 1)[1].split(
        "## 3. 精度与依赖说明", 1
    )[0]
    documented = Counter(
        re.findall(r"^\| `([a-z][a-z0-9_]+)` \|", matrix, re.MULTILINE)
    )
    expected = Counter(spec.name for spec in all_catalog())
    assert documented == expected, (
        f"算法矩阵缺失 {dict(expected - documented)}；"
        f"额外或重复 {dict(documented - expected)}"
    )


def test_algorithm_family_counts_match_published_tools() -> None:
    path = REPO_ROOT / "docs/reference/algorithm-coverage.md"
    if not path.is_file():
        pytest.skip("Optional doc removed: docs/reference/algorithm-coverage.md")
    text = path.read_text(encoding="utf-8")
    documented = Counter(
        {
            name: int(count)
            for name, count in re.findall(
                r"^\| `([a-z][a-z0-9_]+)` \| (\d+) \|", text, re.MULTILINE
            )
        }
    )
    assert documented == Counter(spec.family for spec in all_catalog())


def test_api_mcp_group_list_covers_each_published_tool_once() -> None:
    path = REPO_ROOT / "docs/reference/api-reference.md"
    if not path.is_file():
        pytest.skip("Optional doc removed: docs/reference/api-reference.md")
    text = path.read_text(encoding="utf-8")
    groups = text.split("### 6.2 MCP 工具分组", 1)[1].split(
        "### 6.3 MCP 与 REST 的差异", 1
    )[0]
    names = [
        name
        for line in groups.splitlines()
        if line.startswith("- ")
        for name in re.findall(r"`([a-z][a-z0-9_]+)`", line)
    ]
    assert Counter(names) == Counter(spec.name for spec in all_catalog())


@pytest.mark.parametrize(
    "rel_path", ["README.md", "docs/developer/development-guide.md"]
)
def test_documented_test_commands_reference_existing_files(rel_path: str) -> None:
    """Keep copyable validation commands usable after test-module removals."""
    path = REPO_ROOT / rel_path
    if rel_path != "README.md" and not path.is_file():
        pytest.skip(f"Optional doc removed: {rel_path}")
    text = path.read_text(encoding="utf-8")
    paths = set(re.findall(r"tests/[A-Za-z0-9_./-]+\.py", text))
    assert paths, f"{rel_path} 未列出验证测试"
    missing = sorted(path for path in paths if not (REPO_ROOT / path).is_file())
    assert not missing, f"{rel_path} 引用了不存在的测试：{missing}"


def test_api_md_documents_every_live_rest_route() -> None:
    """API 参考必须列出每一个已发布的业务与发现路由。"""
    api_path = REPO_ROOT / "docs/reference/api-reference.md"
    if not api_path.is_file():
        pytest.skip("Optional doc removed: docs/reference/api-reference.md")
    live_routes = {
        r.path
        for r in app.routes
        if getattr(r, "include_in_schema", False)
        and getattr(r, "path", "").startswith("/api")
    }
    api_md = api_path.read_text(encoding="utf-8")
    documented = set(re.findall(r"/api/[A-Za-z0-9_/{}-]+", api_md))
    missing = sorted(p for p in live_routes if p not in documented)
    assert not missing, (
        "docs/reference/api-reference.md 漏列以下真实 REST 路由，请补到对应 §4 端点表：\n  "
        + "\n  ".join(missing)
    )


def test_maintained_docs_reflect_three_mcp_tools_and_cli_dotenv() -> None:
    """Ensure docs/README.md, configuration, getting-started, troubleshooting & CHANGELOG stay in sync."""
    readme_path = REPO_ROOT / "docs/README.md"
    if readme_path.is_file():
        readme_text = readme_path.read_text(encoding="utf-8")
        assert "MCP 三工具面" in readme_text
        for name in ("discover_tools", "run_calculation", "run_batch"):
            assert name in readme_text, f"docs/README.md missing {name}"

    config_path = REPO_ROOT / "docs/developer/configuration.md"
    if config_path.is_file():
        config_text = config_path.read_text(encoding="utf-8")
        assert "REST、MCP 与 CLI 启动时会读取源码仓库根目录的 `.env`" in config_text

    gs_path = REPO_ROOT / "docs/developer/getting-started.md"
    if gs_path.is_file():
        getting_started = gs_path.read_text(encoding="utf-8")
        assert "CLI 不自动读取 .env" not in getting_started

    ts_path = REPO_ROOT / "docs/developer/troubleshooting.md"
    if ts_path.is_file():
        troubleshooting = ts_path.read_text(encoding="utf-8")
        assert "CLI 未读取 .env" not in troubleshooting
        for name in ("discover_tools", "run_calculation", "run_batch"):
            assert (
                name in troubleshooting
            ), f"docs/developer/troubleshooting.md missing {name}"


def test_protocol_error_codes_and_issue_subcodes_separated() -> None:
    """Ensure protocol.md documents all 10 error_code values and troubleshooting keeps subcodes distinct."""
    protocol_path = REPO_ROOT / "docs/agent/protocol.md"
    if protocol_path.is_file():
        protocol_text = protocol_path.read_text(encoding="utf-8")
        expected_error_codes = (
            "validation_error",
            "unknown_tool",
            "authentication_required",
            "dependency_missing",
            "ephemeris_calculation_failed",
            "ephemeris_source_inconsistent",
            "numerology_source_inconsistent",
            "timeout",
            "internal_error",
            "usage_error",
        )
        missing_codes = [
            code
            for code in expected_error_codes
            if not re.search(rf"\b{re.escape(code)}\b", protocol_text)
        ]
        assert (
            not missing_codes
        ), f"docs/agent/protocol.md missing top-level error_code values: {missing_codes}"

    ts_path = REPO_ROOT / "docs/developer/troubleshooting.md"
    if ts_path.is_file():
        troubleshooting_text = ts_path.read_text(encoding="utf-8")
        standalone_subcode_rows = re.findall(
            r"^\| `(de441_archive_missing|filter_required_for_full_detail)` \|",
            troubleshooting_text,
            re.MULTILINE,
        )
        assert not standalone_subcode_rows, (
            "docs/developer/troubleshooting.md must not list issues[].code subcodes as "
            f"standalone top-level error_code rows: {standalone_subcode_rows}"
        )


def test_configuration_doc_covers_all_runtime_env_vars() -> None:
    """When configuration.md exists, it must document every runtime env var read in src/fatebridge/."""
    config_path = REPO_ROOT / "docs/developer/configuration.md"
    if not config_path.is_file():
        pytest.skip("Optional doc removed: docs/developer/configuration.md")
    env_re = re.compile(r"\b(FATEBRIDGE_[A-Z0-9_]+|SE_EPHE_PATH|ALLOWED_ORIGINS)\b")
    src_envs: set[str] = set()
    for py_path in sorted((REPO_ROOT / "src/fatebridge").rglob("*.py")):
        src_envs.update(env_re.findall(py_path.read_text(encoding="utf-8")))
    doc_envs = set(env_re.findall(config_path.read_text(encoding="utf-8")))
    missing = sorted(src_envs - doc_envs)
    assert (
        not missing
    ), f"docs/developer/configuration.md missing runtime env vars: {missing}"
