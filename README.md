# FateBridge

<p align="center">
  <img src="assets/fatebridge-banner.png" alt="FateBridge：银色莫比乌斯环与星轨横幅" width="100%">
</p>

<p align="center">
  <strong>为 AI 应用提供可核对的术数与占星计算</strong>
</p>

<p align="center">
  简体中文 · <a href="README.en.md">English</a>
</p>

<p align="center">
  <a href="https://pypi.org/project/fatebridge/"><img src="https://img.shields.io/pypi/v/fatebridge.svg" alt="PyPI"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue.svg" alt="Python"></a>
  <a href="https://github.com/thomas-yanxin/FateBridge/actions/workflows/ci.yml"><img src="https://github.com/thomas-yanxin/FateBridge/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue.svg" alt="License"></a>
  <a href="https://www.modelscope.cn/mcp/servers/thomas/FateBridge"><img src="https://img.shields.io/badge/ModelScope-MCP%20Server-624AFF.svg" alt="ModelScope MCP Server"></a>
</p>

FateBridge 为 AI 应用提供本地术数、占星与心理测量计算，通过 **MCP、REST API、CLI 与 Python SDK** 返回结构化事实、时间口径与运行回执。对话模型和界面由接入应用提供，计算服务无需 LLM API Key。

当前源码提供 **60 个业务 REST 路由**（另提供 `/api/batch` 批处理入口，并在 `/mcp` 挂载 Streamable HTTP MCP 入口）。MCP 通过三个入口（`discover_tools`、`run_calculation`、`run_batch`）提供 **60 项业务能力**，覆盖 **13 个 family**。目录共有 60 条记录，CLI 可执行 60 条。实时接口与参数请直接通过 `fatebridge discover`、`GET /api/tools` 或 MCP `discover_tools` 查询；Agent 消费技能见 [skills/fatebridge/SKILL.md](skills/fatebridge/SKILL.md)。

## 60 秒快速开始

需要 [uv](https://docs.astral.sh/uv/getting-started/installation/) 和 Python 3.10+（源码默认 3.12，CI 测试 3.10–3.13）。

- **已发布版本**：`uv tool install --python 3.12 fatebridge && fatebridge doctor`
- **当前源码**：`git clone https://github.com/thomas-yanxin/FateBridge.git && cd FateBridge && uv sync --extra dev && uv run --extra dev fatebridge doctor`（未发布变化见 [CHANGELOG](CHANGELOG.md#unreleased)）

```bash
fatebridge bazi_birth_chart \
  --birth-year 1990 --birth-month 5 --birth-day 15 \
  --birth-hour 10 --birth-minute 30 --gender male \
  --birth-place 北京 --birth-timezone Asia/Shanghai \
  --fields day_master.stem day_master.element day_master.polarity
```

发现工具或运行批处理（单批最多 64 条，对应 MCP `run_batch` 与 REST `POST /api/batch`，详见 [Agent 协议](docs/agent/protocol.md)）：

```bash
fatebridge discover --input-mode event_clock
fatebridge discover bazi_birth_chart vedic_chart --detail brief
```

```json
{
  "subjects": {
    "p1": {
      "gender": "male",
      "birth_year": 1990,
      "birth_month": 5,
      "birth_day": 15,
      "birth_hour": 10,
      "birth_minute": 30,
      "birth_timezone": "Asia/Shanghai",
      "birth_place": "北京"
    },
    "p2": {
      "gender": "female",
      "birth_year": 1992,
      "birth_month": 3,
      "birth_day": 2,
      "birth_hour": 8,
      "birth_minute": 30,
      "birth_timezone": "Asia/Shanghai",
      "birth_place": "北京"
    }
  },
  "context": {"analysis_year": 2026, "analysis_month": 10, "analysis_day": 12, "analysis_hour": 12, "analysis_timezone": "Asia/Shanghai", "analysis_place": "北京"},
  "calls": [
    {"id": "bazi", "tool": "bazi_birth_chart", "subject": "p1", "fields": ["four_pillars", "day_master"]},
    {"id": "compat", "tool": "bazi_compatibility", "subjects": ["p1", "p2"], "arguments": {"relationship_type": "marriage"}, "fields": ["natal_contexts", "cross_chart_relations"]},
    {"id": "qimen", "tool": "qimen", "include": ["hidden_stems"]},
    {"id": "minggua", "tool": "fengshui_minggua", "subject": "p1"}
  ]
}
```

## 开发、验证与许可

开发指南见 [docs/developer/development-guide.md](docs/developer/development-guide.md)，项目规范见 [AGENTS.md](AGENTS.md) 与 [pyproject.toml](pyproject.toml)。

```bash
uv run --extra dev python scripts/check_docs.py
uv run --extra dev python -m pytest -q tests/quality/test_documentation_integrity.py tests/quality/test_doc_tool_counts.py
uv run --extra dev python scripts/run_ci_checks.py --full
```

安全漏洞请按 [SECURITY.md](SECURITY.md) 私下报告。项目代码采用 [Apache-2.0](LICENSE)，第三方组件与资料见 [NOTICE](NOTICE)。
