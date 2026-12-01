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

FateBridge provides local Chinese metaphysics, astrology, and psychometrics calculations for AI applications through **MCP, REST API, CLI, and Python SDK**. Results include structured facts, time conventions, and execution receipts. Your application supplies the model conversation and interface; no LLM API key is required by the calculation service.

## Capabilities

| Domain | Implemented scope | Details and limits |
| --- | --- | --- |
| BaZi and relationships | Four pillars, structure and favorable elements, symbolic stars, cross-chart contacts, luck periods through hourly timing | [Coverage](docs/reference/algorithm-coverage.md) |
| Chinese systems and divination | Zi Wei, Qi Men, Liu Ren (720 boards), Jin Kou, Tai Yi, Mei Hua, Liu Yao, He Luo, and Canping | [Zi Wei](docs/reference/domains/ziwei.md) · [Coverage](docs/reference/algorithm-coverage.md) |
| Astrology | Western natal, relationship, timing (PD/ZR/returns), astrocartography (ACG), and horary; Jyotish, Guolao, Sukuyo, and other schools | [Sukuyo](docs/reference/domains/sukuyo.md) · [Astrodice](docs/reference/domains/astrodice.md) · [Coverage](docs/reference/algorithm-coverage.md) |
| Human Design | Dual moments separated by 88° solar longitude, gates and lines, channels, type, and authority | [Human Design reference](docs/reference/domains/human-design.md) |
| Mayan & Numerology | Dreamspell 13-Moon & Classic Maya calendar (GMT 584283), Pythagorean/Chaldean numerology & Life Code triangle | [Coverage](docs/reference/algorithm-coverage.md) |
| Feng Shui | WMM2025/IGRF-14 geomagnetic, Eight Mansions & Yangzhai Sanyao, Jinsuo sand/water, annual/monthly/daily/hourly Zi Bai, Zhongzhou Xuan Kong charts & 4-layer layout | [Home assessment](docs/reference/domains/fengshui.md) |
| Psychometrics | IPIP 50-item Big Five, Jungian 32-item type (I/E & 16 types), Romantic Competence 30-item, and Enneagram 45-item scales | [Coverage](docs/reference/algorithm-coverage.md#212-psychometrics--心理测量量表implemented) |

The current source exposes **86 business REST routes** (plus `POST /api/batch` for multi-subject/multi-tool batching). Three MCP tools (`discover_tools`, `run_calculation`, and `run_batch`) provide access to **86 capabilities** across **14 families**. The central catalog contains 86 entries, with 86 available through the CLI. All three interfaces share canonical tool names (`spec.name`), request fields, and domain calculations; see [interface boundaries](docs/reference/api-reference.md#22-三端能力边界) and the [algorithm coverage matrix](docs/reference/algorithm-coverage.md).

## 60-second quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) first (Python 3.10+ required; source defaults to 3.12 and CI tests 3.10–3.13). See [getting started](docs/developer/getting-started.md) for full installation and health checks.

- **Released package**: `uv tool install --python 3.12 fatebridge && fatebridge doctor` (provides `fatebridge`, `fatebridge-api`, and `fatebridge-mcp`; run `uv tool update-shell` and reopen your terminal if commands are not on PATH).
- **Current source**: `git clone https://github.com/thomas-yanxin/FateBridge.git && cd FateBridge && uv sync --extra dev && uv run --extra dev fatebridge doctor` (pending changes appear in [Changelog](CHANGELOG.md#unreleased); for released packages see the matching [Git tag](https://github.com/thomas-yanxin/FateBridge/tags)).

Run the fictional CLI example below without starting a server (prefix `uv run --extra dev` for source checkouts; see the [Windows example](docs/agent/mcp-deployment.md#windows-powershell) for PowerShell):

```bash
fatebridge bazi_birth_chart \
  --birth-year 1990 --birth-month 5 --birth-day 15 \
  --birth-hour 10 --birth-minute 30 --gender male \
  --birth-place 北京 --birth-timezone Asia/Shanghai \
  --fields day_master.stem day_master.element day_master.polarity
```

Discover tools, expand views on demand, or batch up to 64 single- and dual-subject calculations against a shared context (`fatebridge batch --request-file batch.json`, with `--out results.json` self-contained manifest mode, `fatebridge read results.json` lossless columnar reader, and `fatebridge batch --schema` / `fatebridge discover batch`; equivalent to MCP `run_batch` and REST `POST /api/batch`):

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
    {"id": "bazi", "tool": "bazi_overview", "subject": "p1", "fields": ["four_pillars", "day_master"]},
    {"id": "compat", "tool": "bazi_compatibility", "subjects": ["p1", "p2"], "arguments": {"relationship_type": "marriage"}, "fields": ["natal_contexts", "cross_chart_relations"]},
    {"id": "qimen", "tool": "qimen", "include": ["hidden_stems"]},
    {"id": "minggua", "tool": "fengshui_minggua", "subject": "p1"}
  ]
}
```

> [!TIP]
> **Agent & integration loop**: Start with the 1-page [Agent quickstart](docs/agent/quickstart.md) and see the [Agent protocol](docs/agent/protocol.md) for the full **Discover → Call → Interpret → Recover** loop, output controls (`include` / `fields`), and unified error matrix.

## Connect an assistant or application

| Goal | Connection | Guide |
| --- | --- | --- |
| Local Codex, Claude Desktop, or Cursor | Client-managed MCP stdio process | [MCP setup](docs/agent/mcp-deployment.md#注册本地-stdio) |
| MCP client accepting a URL | Independent Streamable HTTP service | [HTTP and remote deployment](docs/agent/mcp-deployment.md#http-与远程部署) |
| Web, mobile, or backend application | Independent REST service (`API_HOST=127.0.0.1 fatebridge-api`, port `8010`) | [Start REST](docs/developer/getting-started.md#启动-rest-并检查状态) · [API reference](docs/reference/api-reference.md) |
| Scripts and batch jobs | One-shot CLI or batch execution | [Agent protocol](docs/agent/protocol.md) · [Examples](docs/examples/README.md) |

- **MCP verification**: Run `fatebridge doctor --mcp` and register the absolute `executable` path; reload the MCP connection after upgrading. Review [configuration](docs/developer/configuration.md) and [security](SECURITY.md) before exposing REST beyond localhost (REST API keys do not protect MCP).
- **Result verification**: Never fill an unknown birth hour with defaults or examples; all four surfaces return the deterministic core layer by default and record omitted domain views and the universal `"audit"` view (scholarly/engineering provenance + full execution receipt via `include=["audit"]`) in `run_metadata.omitted_views` / `omitted_fields` (see [output controls and result reading](docs/agent/protocol.md#输出控制与结果读取)). Check external ephemerides in [ephemeris setup](docs/developer/ephemeris.md) and layered status semantics in [core concepts](docs/agent/concepts.md).

## Development and contributions

The package uses a Python `src` layout. FastAPI, FastMCP, CLI, and the Python SDK call shared execution and domain services through a central `ToolSpec` catalog (see [architecture](docs/developer/architecture.md) and [pyproject.toml](pyproject.toml)).

- **Maintenance loop**: Follow [CONTRIBUTING](CONTRIBUTING.md) for branch/PR workflow and the [development guide](docs/developer/development-guide.md) for the **Install → Reproduce → Modify → Verify → Contribute** loop.
- **Documentation & validation**: See [documentation writing & SSOT rules (Chinese)](docs/developer/development-guide.md#文档写作与单一信源) and [documentation validation commands (Chinese)](docs/developer/development-guide.md#文档验证命令). Start documentation-only validation with:

```bash
uv run --extra dev python scripts/check_docs.py
uv run --extra dev python -m pytest -q tests/quality/test_documentation_integrity.py tests/quality/test_doc_tool_counts.py
```

- **Reporting issues**: Include version, a minimal fictional reproduction, and the actual error. Report security vulnerabilities privately under [SECURITY.md](SECURITY.md).

## Documentation and licensing

The [documentation hub](docs/README.md) organizes all maintained guides by Diátaxis quadrant and dual closed-loops; [troubleshooting](docs/developer/troubleshooting.md) starts from symptoms. Platform listings: [ModelScope MCP Server](https://www.modelscope.cn/mcp/servers/thomas/FateBridge).

Project code is licensed under [Apache-2.0](LICENSE). Third-party components and materials appear in [NOTICE](NOTICE). Check the separate licenses of dependencies, downloaded ephemerides, and source materials before redistribution or commercial integration.
