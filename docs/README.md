# FateBridge 文档中心

FateBridge 提供确定性的术数、占星与心理测量结构化计算；接入应用或 AI Agent 负责对话交互、传统解释组织与界面呈现。本中心按 **Diátaxis 四象限** 与 **双闭环（Agent 消费闭环 × 开发者维护闭环）** 组织全部维护文档，并通过**单一信源（SSOT）**避免跨文档重复与漂移。

文档对应当前开发分支（`0.1.1` 开发期）；已发布版本请查阅对应 [Git 标签](https://github.com/thomas-yanxin/FateBridge/tags)，未发布变更见 [CHANGELOG](../CHANGELOG.md#unreleased)。

## 双闭环快速入口

| 闭环 / 角色 | 典型路径 | 核心文档 |
| --- | --- | --- |
| **首次体验**（60 秒本地试跑） | 安装校验 → 命令行首算 → 读懂回执 | [环境安装与首次运行](developer/getting-started.md) → [可运行请求示例](examples/README.md) → [核心概念与结果阅读](agent/concepts.md) |
| **Agent 消费闭环**（发现 → 调用 → 解读 → 恢复） | 1 页速查 → 协议规范 → 接口边界 → 离线合同 | [Agent 快速上手](agent/quickstart.md) → [Agent 协议规范](agent/protocol.md) → [MCP 部署指南](agent/mcp-deployment.md) → [API 参考](reference/api-reference.md) → [按需调用合同](contracts/README.md) |
| **开发者维护闭环**（安装 → 复现 → 修改 → 验证 → 贡献） | 协作规范 → 开发流程 → 分层边界 → 环境/排查 | [贡献指南](../CONTRIBUTING.md) → [开发指南](developer/development-guide.md) → [架构说明](developer/architecture.md) → [运行配置](developer/configuration.md) · [星历数据](developer/ephemeris.md) · [故障排除](developer/troubleshooting.md) |

## Diátaxis × 角色导航

### 1. Tutorials（入门教程）

面向首次上手与 Agent 首次接入的最短路径，不要求预先理解全部协议细节。

| 文档 | 适用角色 | 内容说明 |
| --- | --- | --- |
| [Agent 快速上手](agent/quickstart.md) | Agent 消费 | 1 页速查卡：完成[发现](agent/quickstart.md#1-发现) → [调用](agent/quickstart.md#2-调用) → [解读](agent/quickstart.md#3-解读) → [恢复](agent/quickstart.md#4-恢复)最小闭环 |
| [环境安装与首次运行](developer/getting-started.md) | 开发者 / 首次体验 | [安装](developer/getting-started.md#安装)、`doctor` 自检、[启动 REST](developer/getting-started.md#启动-rest-并检查状态)与[验证 MCP 入口](developer/getting-started.md#验证-mcp-入口) |
| [可运行请求示例](examples/README.md) | 全部角色 | 可直接通过 `--request-file`、`POST /api/batch` 或 `run_batch` 运行的最小虚构 JSON 示例 |

### 2. How-to Guides（操作指南）

面向特定接入、部署、配置与排错任务的操作手册。

| 文档 | 适用角色 | 内容说明 |
| --- | --- | --- |
| [Agent 协议规范](agent/protocol.md) | Agent 消费 | 发现过滤、四端调用、`batch` 编排、[输出控制与结果读取](agent/protocol.md#输出控制与结果读取)、[统一错误包络与恢复矩阵](agent/protocol.md#统一错误包络与恢复矩阵)与[运行回执与复现](agent/protocol.md#运行回执与复现) |
| [MCP 部署指南](agent/mcp-deployment.md) | Agent / 运维 | [注册本地 stdio](agent/mcp-deployment.md#注册本地-stdio)、[Windows PowerShell](agent/mcp-deployment.md#windows-powershell)、[工具筛选与运行环境](agent/mcp-deployment.md#工具筛选与运行环境)与 [HTTP 与远程部署](agent/mcp-deployment.md#http-与远程部署) |
| [开发指南](developer/development-guide.md) | 开发者维护 | [安装与环境准备](developer/development-guide.md#1-安装与环境准备)、[复现与定位问题](developer/development-guide.md#2-复现与定位问题)、[修改代码与契约](developer/development-guide.md#3-修改代码与契约)、[验证与质量门禁](developer/development-guide.md#4-验证与质量门禁)、[文档维护与贡献发布](developer/development-guide.md#5-文档维护与贡献发布) |
| [运行配置](developer/configuration.md) | 开发者 / 运维 | 全部环境变量分组表、`.env` 加载顺序与 REST API Key 鉴权边界（参见[安全策略](../SECURITY.md)） |
| [星历数据安装与运行模型](developer/ephemeris.md) | 开发者 / 运维 | Swiss `.se1`、JPL DE441、DE440/VSOP2013/AA1996/SPK 配置与精度核对 |
| [故障排除](developer/troubleshooting.md) | 全部角色 | 按现象定位安装导入、MCP/REST 连通、错误码归因、字段投影与星历回退问题 |

### 3. Reference（技术参考）

与源码、中央 `ToolSpec` 目录和自动生成契约保持 1:1 同步的权威规格说明。

| 文档 | 适用角色 | 内容说明 |
| --- | --- | --- |
| [API 参考](reference/api-reference.md) | Agent / 开发者 | 82 个 REST 路由、MCP 三工具面（`discover_tools` / `run_calculation` / `run_batch`）、[公共约定](reference/api-reference.md#2-公共约定)、[三端能力边界](reference/api-reference.md#22-三端能力边界)与[共享请求族](reference/api-reference.md#3-共享请求族) |
| [算法与能力覆盖矩阵](reference/algorithm-coverage.md) | Agent / 开发者 | 12 个 family / 82 项计算能力清单、实现状态与依赖矩阵 |
| [离线城市与行政区坐标](reference/place-catalog.md) | Agent / 开发者 | 内置 `places.sqlite` 离线地名索引覆盖范围与时区解析说明 |
| [按需 MCP 调用合同](contracts/README.md) | Agent 消费 | 由 `scripts/build_codex_call_contracts.py` 生成的离线工具输入 Schema 与 `evidence_views` 索引 |
| [家居风水参考](reference/domains/fengshui.md) | 领域参考 | 8 个风水工具速查表、统一响应层、`WMM2025/IGRF-14` 地磁与四层紫白/玄空规则 |
| [紫微斗数参考](reference/domains/ziwei.md) | 领域参考 | 命盘、运限与规则库参数及返回结构 |
| [人类图参考](reference/domains/human-design.md) | 领域参考 | 太阳 88° 双时刻、门线、通道、类型与权威参考 |
| [宿曜参考](reference/domains/sukuyo.md) | 领域参考 | 二十七宿宿占与三九之秘法相性参考 |
| [占星骰参考](reference/domains/astrodice.md) | 领域参考 | `interpret_astrology_dice` 行星/星座/宫位参数规范 |
| [脚本索引](../scripts/README.md) · [测试索引](../tests/README.md) | 开发者维护 | 仓库维护、校验脚本与按领域分组的测试目录索引 |

### 4. Explanation（原理与架构）

解释系统分层设计、结果阅读语义、三端同源载体与模块边界。

| 文档 | 适用角色 | 内容说明 |
| --- | --- | --- |
| [核心概念与结果阅读](agent/concepts.md) | Agent / 开发者 | 计算与对话职责分工、三端同源载体差异、时间口径与分层状态覆盖语义 |
| [架构说明](developer/architecture.md) | 开发者维护 | 中央目录、[分层职责](developer/architecture.md#分层职责)、[典型请求流](developer/architecture.md#典型请求流)与[内聚与依赖边界](developer/architecture.md#内聚与依赖边界) |

## 单一信源（SSOT）归属表

同一规则只在一个主文档或源码模块中维护，其余文档以链接引用：

| 主题 | 权威信源（SSOT） | 引用而非重复的文档 |
| --- | --- | --- |
| 工具计数、路由列表与三端边界 | `tool_catalog` + [API 参考](reference/api-reference.md) + [算法覆盖矩阵](reference/algorithm-coverage.md) | `README.md`、`README.en.md`、`docs/README.md`、[架构说明](developer/architecture.md) |
| Agent 发现/调用/投影/错误恢复矩阵 | [Agent 协议规范](agent/protocol.md) | [Agent 快速上手](agent/quickstart.md)、[核心概念](agent/concepts.md)、[故障排除](developer/troubleshooting.md)、[API 参考](reference/api-reference.md) |
| 离线工具 Schema 快照 | [按需调用合同](contracts/README.md)（脚本生成，禁手改） | [AGENTS.md](../AGENTS.md)、[开发指南](developer/development-guide.md) |
| 环境变量、`.env` 加载与 REST 鉴权 | [运行配置](developer/configuration.md) | [环境安装](developer/getting-started.md)、[MCP 部署](agent/mcp-deployment.md)、[故障排除](developer/troubleshooting.md) |
| 星历安装、模型优先级与系数核验 | [星历数据](developer/ephemeris.md) | `README.md`、`scripts/README.md`、`tests/README.md`、[故障排除](developer/troubleshooting.md) |
| 开发流、测试命令与文档验证门禁 | [开发指南](developer/development-guide.md) + [AGENTS.md](../AGENTS.md) | `README.md`、[贡献指南](../CONTRIBUTING.md)、[脚本索引](../scripts/README.md)、[测试索引](../tests/README.md) |
