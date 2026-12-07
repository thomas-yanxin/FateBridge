# FateBridge

<p align="center">
  <img src="assets/fatebridge-banner.png" alt="FateBridge banner with a silver Möbius loop and star trails" width="100%">
</p>

<p align="center">
  <strong>Inspectable Chinese metaphysics, astrology, and psychometrics calculations for AI applications</strong>
</p>

<p align="center">
  <a href="README.md">简体中文</a> · English
</p>

<p align="center">
  <a href="https://pypi.org/project/fatebridge/"><img src="https://img.shields.io/pypi/v/fatebridge.svg" alt="PyPI"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue.svg" alt="Python"></a>
  <a href="https://github.com/thomas-yanxin/FateBridge/actions/workflows/ci.yml"><img src="https://github.com/thomas-yanxin/FateBridge/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue.svg" alt="License"></a>
  <a href="https://www.modelscope.cn/mcp/servers/thomas/FateBridge"><img src="https://img.shields.io/badge/ModelScope-MCP%20Server-624AFF.svg" alt="ModelScope MCP Server"></a>
</p>

FateBridge provides local Chinese metaphysics, astrology, and psychometrics calculations for AI applications through **MCP, REST API, CLI, and Python SDK**. Results include structured facts, time conventions, and execution receipts. No LLM API key is required.

The current source exposes **60 business REST routes** (plus `POST /api/batch` and mounted Streamable HTTP MCP at `/mcp`). Three MCP tools (`discover_tools`, `run_calculation`, and `run_batch`) provide access to **60 capabilities** across **13 families**. The central catalog contains 60 entries, with 60 available through the CLI. Query live schemas via `fatebridge discover`, `GET /api/tools`, or MCP `discover_tools`; see [skills/fatebridge/SKILL.md](skills/fatebridge/SKILL.md) for agent consumption guidance.

## 60-second quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) first (Python 3.10+ required; source defaults to 3.12 and CI tests 3.10–3.13).

- **Released package**: `uv tool install --python 3.12 fatebridge && fatebridge doctor`
- **Current source**: `git clone https://github.com/thomas-yanxin/FateBridge.git && cd FateBridge && uv sync --extra dev && uv run --extra dev fatebridge doctor` (pending changes appear in [Changelog](CHANGELOG.md#unreleased))

```bash
fatebridge bazi_birth_chart \
  --birth-year 1990 --birth-month 5 --birth-day 15 \
  --birth-hour 10 --birth-minute 30 --gender male \
  --birth-place 北京 --birth-timezone Asia/Shanghai \
  --fields day_master.stem day_master.element day_master.polarity
```

Discover tools or batch up to 64 calculations against a shared context (see [Agent protocol](docs/agent/protocol.md)):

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

## Development, validation, and licensing

See [development-guide.md](docs/developer/development-guide.md), [AGENTS.md](AGENTS.md), and [pyproject.toml](pyproject.toml).

```bash
uv run --extra dev python scripts/check_docs.py
uv run --extra dev python -m pytest -q tests/quality/test_documentation_integrity.py tests/quality/test_doc_tool_counts.py
uv run --extra dev python scripts/run_ci_checks.py --full
```

Report security vulnerabilities privately under [SECURITY.md](SECURITY.md). Project code is licensed under [Apache-2.0](LICENSE); third-party notices appear in [NOTICE](NOTICE).
