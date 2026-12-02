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

## 支持的能力

| 领域 | 当前计算范围 | 参考与详情 |
| --- | --- | --- |
| 八字与关系 | 四柱、格局喜用、神煞、双人干支与十神关系、大运至流时 | [算法覆盖](docs/reference/algorithm-coverage.md) |
| 中国术数与易占 | 紫微、奇门、大六壬（720课）、金口诀、太乙、梅花、六爻、河洛与参评 | [紫微斗数](docs/reference/domains/ziwei.md) · [算法覆盖](docs/reference/algorithm-coverage.md) |
| 占星 | 西占本命/关系/推运（主限/黄道释放/多重回归）/幸运地图（ACG）/卜卦；印占、果老、宿曜与七曜 | [宿曜](docs/reference/domains/sukuyo.md) · [占星骰](docs/reference/domains/astrodice.md) · [算法覆盖](docs/reference/algorithm-coverage.md) |
| 人类图 | 太阳 88° 双时刻、门线、通道、类型与权威 | [人类图参考](docs/reference/domains/human-design.md) |
| 玛雅历法与生命灵数 | Dreamspell 13 月亮历与古典玛雅历（GMT 584283）、毕达哥拉斯/迦勒底生命灵数与五层倒三角密码 | [算法覆盖](docs/reference/algorithm-coverage.md) |
| 风水空间 | WMM2025/IGRF-14 地磁、八宅与阳宅三要、金锁砂水、年/月/日/时紫白、中州玄空宅盘与四层布局 | [家居风水](docs/reference/domains/fengshui.md) |
| 心理测量 | IPIP 50 题大五人格、荣格 32 题心理类型（I/E 及 16 型）、恋爱能力 30 题五维与九型人格 45 题量表 | [覆盖矩阵](docs/reference/algorithm-coverage.md#212-psychometrics--心理测量量表implemented) |

当前源码提供 **86 个业务 REST 路由**（另提供 `/api/batch` 批处理入口）。MCP 通过三个入口（`discover_tools`、`run_calculation`、`run_batch`）提供 **86 项业务能力**，覆盖 **14 个 family**。目录共有 86 条记录，CLI 可执行 86 条。三端共用规范工具名（`spec.name`）、请求字段与领域计算，见[接口边界](docs/reference/api-reference.md#22-三端能力边界)和[算法覆盖矩阵](docs/reference/algorithm-coverage.md)。

## 60 秒快速开始

需要 [uv](https://docs.astral.sh/uv/getting-started/installation/) 和 Python 3.10+（源码默认 3.12，CI 测试 3.10–3.13）。完整安装步骤与环境自检见[环境安装与首次运行](docs/developer/getting-started.md)。

- **已发布版本**：`uv tool install --python 3.12 fatebridge && fatebridge doctor`（提供 `fatebridge`、`fatebridge-api`、`fatebridge-mcp`；找不到命令时运行 `uv tool update-shell` 并重开终端）。
- **当前源码**：`git clone https://github.com/thomas-yanxin/FateBridge.git && cd FateBridge && uv sync --extra dev && uv run --extra dev fatebridge doctor`（未发布变化见 [CHANGELOG](CHANGELOG.md#unreleased)，已发布版本查[对应标签](https://github.com/thomas-yanxin/FateBridge/tags)）。

下列虚构示例在终端直接运行，无需启动服务（源码用户加 `uv run --extra dev`，[Windows 写法](docs/agent/mcp-deployment.md#windows-powershell)见部署指南）：

```bash
fatebridge bazi_birth_chart \
  --birth-year 1990 --birth-month 5 --birth-day 15 \
  --birth-hour 10 --birth-minute 30 --gender male \
  --birth-place 北京 --birth-timezone Asia/Shanghai \
  --fields day_master.stem day_master.element day_master.polarity
```

发现工具、增量展开视图或一次串联单/双主体多工具批处理（单批最多 64 条；`fatebridge batch --request-file batch.json`，支持 `--out results.json` 自包含落盘与 `fatebridge read results.json` 无损列式精读，以及 `fatebridge batch --schema` / `fatebridge discover batch`，对应 MCP `run_batch` 与 REST `POST /api/batch`）：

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
> **Agent 与应用接入闭环**：首次消费先看 1 页速查[Agent 快速上手](docs/agent/quickstart.md)，完整**发现 → 调用 → 解读 → 恢复**协议、输出控制（`include` / `fields`）与错误矩阵见[Agent 协议规范](docs/agent/protocol.md)。

## 接入 AI 助手或应用

| 目标 | 运行与连接 | 指南 |
| --- | --- | --- |
| 本机 Codex、Claude Desktop、Cursor | 客户端启动 MCP stdio 子进程 | [MCP 部署](docs/agent/mcp-deployment.md#注册本地-stdio) |
| 支持 URL 的 MCP 客户端 | 独立 Streamable HTTP 服务 | [HTTP 与远程部署](docs/agent/mcp-deployment.md#http-与远程部署) |
| Web、移动端或后端服务 | 独立 REST 服务（`FATEBRIDGE_API_HOST=127.0.0.1 fatebridge-api`，端口 `8010`） | [启动 REST](docs/developer/getting-started.md#启动-rest-并检查状态) · [API 参考](docs/reference/api-reference.md) |
| 批处理与终端脚本 | CLI 单次或批量执行 | [Agent 协议](docs/agent/protocol.md) · [请求示例](docs/examples/README.md) |

- **MCP 验证**：运行 `fatebridge doctor --mcp` 获取 `executable` 绝对路径注册客户端，升级后需重连 MCP；网络与 REST 鉴权边界见[运行配置](docs/developer/configuration.md)与[安全策略](SECURITY.md)（REST 密钥不保护 MCP）。
- **结果核对**：不猜测未知生时；默认返回确定性核心层并在 `run_metadata.omitted_views` / `omitted_fields` 记入省略的领域视图与通用 `"audit"` 视图（按需传 `include=["audit"]` 获取完整溯源与执行回执），控制规则见[输出控制与结果读取](docs/agent/protocol.md#输出控制与结果读取)；外置星历核对见[星历数据](docs/developer/ephemeris.md)；分层状态语义见[核心概念](docs/agent/concepts.md)。

## 开发与贡献

源码采用 Python `src` 布局，FastAPI、FastMCP、CLI 与 Python SDK 通过中央 `ToolSpec` 目录共享执行层与领域服务（见[架构说明](docs/developer/architecture.md)与 [pyproject.toml](pyproject.toml)）。

- **维护闭环**：先按[贡献指南](CONTRIBUTING.md)建立分支并准备环境，再按[开发指南](docs/developer/development-guide.md)的**安装 → 复现 → 修改 → 验证 → 贡献**流程开展开发与发版。
- **文档规范与起始验证**：写作分工与单一信源规则见[文档写作与单一信源](docs/developer/development-guide.md#文档写作与单一信源)，完整校验见[文档验证命令](docs/developer/development-guide.md#文档验证命令)。纯文档改动的起始检查：

```bash
uv run --extra dev python scripts/check_docs.py
uv run --extra dev python -m pytest -q tests/quality/test_documentation_integrity.py tests/quality/test_doc_tool_counts.py
```

- **问题反馈**：请附版本、虚构最小复现与实际报错；安全漏洞请按 [SECURITY.md](SECURITY.md) 私下报告。

## 文档与许可

[文档中心](docs/README.md)按 Diátaxis 四象限与双闭环索引全部维护文档；现象排查见[故障排除](docs/developer/troubleshooting.md)。平台入口：[ModelScope MCP Server](https://www.modelscope.cn/mcp/servers/thomas/FateBridge)。

项目代码采用 [Apache-2.0](LICENSE)。第三方组件与资料见 [NOTICE](NOTICE)；依赖、下载的星历与原典资料按各自声明核对许可。
