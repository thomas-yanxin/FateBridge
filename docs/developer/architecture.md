# FateBridge 架构说明

[文档中心](../README.md) · [开发指南](development-guide.md) · [核心概念](../agent/concepts.md)

FateBridge 的计算请求依次经过传输校验、共享执行层、领域服务与结果交付。本文说明代码分层、请求流向与核心依赖边界；接口与参数细节见 [API 参考](../reference/api-reference.md)，初次使用见[快速入门](getting-started.md)。

## 系统概览

```mermaid
flowchart TD
    Catalog["services/tool_catalog.py<br/>CATALOG / ToolSpec"] --> Registrar["transports/rest.py<br/>register_rest"]
    Catalog --> CLI["cli.py<br/>list / discover / batch / doctor + 目录命令"]
    Catalog --> SDK["__init__.py (Python SDK)<br/>discover / tools / run / batch"]
    Catalog --> MCP["mcp_server.py / FastMCP<br/>discover_tools + run_calculation + run_batch"]
    Registrar --> REST["api.py / FastAPI"]
    REST --> Execution["application/execution.py<br/>共享执行、输出校验、receipt"]
    MCP --> Execution
    CLI --> Execution
    SDK --> Execution
    REST --> Batch["application/batch.py<br/>无状态批处理 / $ref 提升 / context→analysis_*"]
    MCP --> Batch
    CLI --> Batch
    SDK --> Batch
    Batch --> Execution
    Batch --> BatchCache["core/batch_cache.py<br/>请求内共享缓存"]
    Execution --> Bind["application/bindings.py<br/>ToolSpec.bind 绑定已校验请求"]
    Bind --> Services["services/*<br/>领域编排与响应构造"]
    Services --> Analysis["analysis/*<br/>时运与复合分析"]
    Services --> Core["core/*<br/>领域计算与输出契约"]
    Services --> Utils["utils/*<br/>输入归一化、时区、错误"]
    Utils --> Places["utils/place_catalog.py<br/>SqlitePlaceIndex → data/places/places.sqlite"]
    Core --> Ephe["core/ephemeris_runtime.py<br/>Swiss Ephemeris 路径与共享锁"]
    Core --> Data["data/*<br/>知识及规则 JSON"]
    Analysis --> Core
    CLI --> Diag["diagnostics.py<br/>安装与 stdio MCP 只读自检"]
```

`services/catalog/` 按领域声明 `ToolSpec`，`services/tool_catalog.py` 将其有序装配为唯一的中央目录 `CATALOG`；请求模型位于 `core/requests/`，响应根模型懒注册表位于 `core/response_models.py`（模型基类与领域契约位于 `core/contracts/`）。

目录共有 86 条记录。OpenAPI 发布 86 个业务 REST 路由，FastAPI 另提供 `/api/tools`、`/api/batch`、`/health`、`/ready` 与 `/metrics`。MCP 通过三个入口提供 86 项业务能力。CLI 可执行 86 条目录命令，并提供 `list`、`discover`、`batch` 与 `doctor`。Python SDK 通过 `src/fatebridge/__init__.py` 懒加载导出 `discover`、`tools`、`run` 与 `batch` 四个同步入口。各端入口映射见[三端能力边界](../reference/api-reference.md#22-三端能力边界)。

## 分层职责

| 层 | 主要路径 | 职责 |
| --- | --- | --- |
| 工具声明 | `services/catalog/`、`services/tool_catalog.py`、`application/domain_plugin.py`、`application/tool_spec.py` | 领域插件装配与协议无关的工具描述 |
| 应用编排 | `application/bindings.py`、`application/execution.py`、`application/projection.py`、`application/response_delivery.py`、`application/compute_limits.py` | 请求绑定、统一执行、进程内限流、输出校验、分级视图与严格字段投影 |
| 无状态批处理 | `application/batch.py`、`core/batch_cache.py` | 多主体 `subjects` / 共享 `context`（`analysis_*` 自动透传至分析、事件与返照工具）调度、单次请求内共享计算缓存与重复子树 `$ref` 提升（`shared`） |
| 能力发现 | `application/description.py`、`application/discovery.py`、`application/examples.py` | 四端共用的二维 `by_intent` 摘要、多词加权筛选、`detail=brief/summary/full` 与按需 Schema 展开 |
| 协议传输与 SDK | `transports/rest.py`、`transports/http_runtime.py`、`api.py`、`mcp_server.py`、`cli.py`、`cli_arguments.py`、`cli_inputs.py`、`__init__.py` | REST 路由注册、FastMCP 三工具协议、CLI 参数解析与 Python SDK（`discover` / `tools` / `run` / `batch`） |
| 安装诊断 | `diagnostics.py` | 只读依赖版本检查、星历目录探测、Codex 路径校验与真实 stdio `Client` 探活 |
| 请求与响应模型 | `core/requests/`、`core/response_models.py`、`core/contracts/`、`core/public_output.py`、`core/receipt_models.py` | Pydantic 输入校验、`output_model_for` 懒加载输出契约、`ProjectedOutput` / `PartialOutput` / `AuditOutput`（`AUDIT_FACT` / `audit_field`）、Tier-2 审计分类（`schema_audit_paths` / `is_audit_entry`）与执行回执模型 |
| 服务与分析 | `services/*.py`、`analysis/*.py` | 领域编排、时运复合分析与 `run_metadata` / `replay` 构造 |
| 核心计算与数据 | `core/*.py`、`core/{bazi,ziwei,fengshui,guolao,jyotish,human_design,qimen,liuyao,meihua,heluo,numerology,life_numerology,mayan,sukuyo,psychometrics}/`、`core/{astro,predictive,metaphysics}/`、`data/*` | 各体系独立领域计算、知识条目、规则表与随包数据 |
| 公共基础与离线地名索引 | `utils/*`、`utils/place_catalog.py`（`SqlitePlaceIndex` → `data/places/places.sqlite`）、`core/ephemeris_runtime.py`、`core/execution_context.py`、`core/reproducibility.py` | 出生时间/时区、离线 SQLite 地名索引、星历共享锁、调用时钟、可复现策略与统一错误 |
| 测试与工具 | `tests/`、`scripts/` | 领域回归、四端契约检查与文档/合同生成校验 |

## 典型请求流

### 执行与输出管线

```mermaid
sequenceDiagram
    participant C as Client
    participant R as REST / MCP / CLI / SDK
    participant E as application/execution.py
    participant D as application/response_delivery.py
    participant B as ToolSpec.bind
    participant S as services/bazi.py
    C->>R: 调用 bazi_birth_chart
    R->>R: 鉴权与请求模型校验
    R->>E: 执行 execute_with_receipt
    E->>E: 固定默认时钟与调用上下文
    E->>B: 绑定已校验的请求
    B-->>E: service 与参数
    E->>S: calculate_bazi_birth
    S->>S: 归一化出生时间与领域计算
    S-->>E: 结构化业务结果
    E->>E: 输出校验与 run_metadata
    E-->>R: 完整结果
    R->>D: default_omit 与 audit 裁剪 / include 展开 / fields 投影
    D-->>R: 交付响应
    R-->>C: JSON / dict 响应
```

所有传输层与 Python SDK 均通过 `application/execution.py` 调用领域服务，重计算由 `application/compute_limits.py` 按 `FATEBRIDGE_HEAVY_CALC_MAX_CONCURRENCY` 进行进程内信号量限流。请求成功返回后，共享交付管线（`application/response_delivery.py` 与 `application/projection.py`）依次执行：业务输出合同校验 → 附加完整 `run_metadata` → 若传入 `fields` 则按点号路径严格投影（无效路径报错并附可用字段，且仅在存在可操作告警或显式投影 `run_metadata` 时保留之）；若传入 `include=["*"]` 则无损返回完整载荷与完整回执；否则先按 `ToolSpec.default_omit` / `omit_views` 省略领域重型次级块，再在未请求 `"audit"` 时按 `core/public_output.py` 的声明式契约路径（`schema_audit_paths` 读取 `core/contracts/base.py` 中的 `AUDIT_FACT` / `audit_field` / `AuditOutput`）与运行时规则（`is_audit_entry`）裁剪 Tier-2 学术/工程溯源并精简 `run_metadata` 为确定性可操作信号模式，将实际省略的领域视图名与通用 `"audit"` 记入 `run_metadata.omitted_views`（未归组或局部省略路径记入 `omitted_fields`；`run_metadata` 全空时整体省略）。

### 无状态批处理与合同缓存

- **无状态批处理（`application/batch.py`）**：单次 `batch` / `run_batch` / `POST /api/batch` 请求在 `core/batch_cache.py` 提供的请求级 `batch_cache_scope` 中运行，复用同主体的历法与星历中间计算；`context` 中的 `analysis_*` 问事时刻与地点自动透传至分析、事件与返照类工具（除非 `call.arguments` 显式覆盖）；输出阶段将跨调用重复出现的相同子树提升至顶层 `shared`，原位置替换为 `{"$ref": "#/shared/<key>"}`。
- **合同缓存（`core/schema_cache.py`）**：按模型类与必需根声明缓存公开 JSON Schema（每类最多 256 条），动态重建模型后可通过 `clear_contract_caches()` 清理缓存。服务本身不持久化历史运行数据。

## 关键实现约束

- **时间与地点归一化**：出生输入构造集中在 `utils/birth_input.py`，真太阳时在 `core/solar_time.py`，时区在 `utils/timezones.py`，离线地名解析在 `utils/places.py` 与 `utils/place_catalog.py`（`SqlitePlaceIndex` 读取随包预编译的 `data/places/places.sqlite`，详见[离线城市目录](../reference/place-catalog.md)）。中式模型默认开启真太阳时，核心星盘默认关闭，适配层须保留该语义。
- **星历共享状态**：Swiss Ephemeris 存在共享 C 目录状态，所有目录切换与调用通过 `core/ephemeris_runtime.py` 与 `core/ephemeris_paths.py` 的可重入锁协调。核心占星盘缺省数据时可走内置近似路径，西占推运缺运行时则直接报 `dependency_missing`。
- **三层输出分级与执行回执**：`core/contracts/base.py` 提供 `AUDIT_FACT`、`audit_field(...)` 与 `AuditOutput`，配合 `core/public_output.py` 的 `schema_audit_paths`（静态提取声明式审计路径）与 `is_audit_entry`（精确工程/书目键与常态静默规则），使学术/工程溯源字段在契约层一次声明即可由所有四端自动归入通用 `"audit"` 视图。`core/receipt_models.py` 定义的 `run_metadata`（由 `application/run_metadata.py` 与 `application/replay_metadata.py` 构造）在默认交付时仅保留确定性可操作信号（`warnings`、`engine_is_approximate=true`、`replay_overrides`、`clock_timezones`、隐式时钟被读取时的 `as_of` 及 `omitted_views`/`omitted_fields`，全空时完全省略）；传入 `include=["audit"]` / `["*"]` / `["run_metadata"]`（或失败响应）时交付完整回执（`run_id`、`tool_name`、`generated_at`、`engine`、`as_of`、`duration_ms` 等）。重放需保留原始输入与环境配置，服务不持久化历史运行数据库。

## 内聚与依赖边界

传输适配层（`api.py`、`mcp_server.py`、`cli.py`、`transports/`）与包入口 `__init__.py` 调用 `application/`；`application/` 调用 `services/`；`services/` 调用 `core/`、`analysis/` 与 `utils/`。`core/`、`analysis/` 与 `utils/` 禁止反向导入 `application/` 或传输层。`tests/quality/test_architecture_boundaries.py` 静态校验模块导入方向与无环依赖。

| 关注点 | 模块与维护规则 |
| --- | --- |
| 出生公共计算 | `services/birth_context.py` 与 `services/birth_payload.py` 复用出生归一化与公共命盘构造 |
| 八字与时运 | `core/bazi/{calendar,compatibility,relations,shensha,sources,strength,timing}.py` 实现历法、时运与命盘计算；`services/{bazi,timing,timing_clock,calendar_tools}.py` 编排服务与 `core/execution_context.py` 执行时钟 |
| 星盘与子技法 | `core/astro/`、`core/predictive/`、`core/{jyotish,guolao,human_design}/` 按领域目录组织；`services/{astrology,jyotish,guolao,human_design}.py` 分别提供对应独立入口，共享星座与尊贵表位于 `core/astro/astrology_tables.py` |
| 术数与占卜 | `core/{ziwei,qimen,liuyao,meihua,heluo,numerology,sukuyo,metaphysics}/` 保持各自独立计算与规则表；`services/{ziwei,sanshi,divination}.py` 编排交付 |
| 家居风水 | `core/fengshui/` 按八宅、砂水、年/月/日/时紫白、玄空与布局分层实现，`services/fengshui.py` 编排多层合并与 `cli_request_file` 支持，详见[家居风水参考](../reference/domains/fengshui.md) |

## 运行配置与边界

REST 默认监听 `0.0.0.0:8010`，支持可选 API Key 鉴权与 CORS（见[运行配置](configuration.md)与[安全策略](../../SECURITY.md)）；FastMCP 默认使用 stdio。FateBridge 不包含内置 Web 前端、持久化运行数据库、用户账户体系或多服务队列。

## 扩展与验证

新增工具通常按 `core` / `analysis` → `services` → `core/requests` / `core/contracts` & `core/response_models.py` → `services/catalog`（追加 `ToolSpec`）顺序实现，并在 `tests/fixtures/surface_payloads.py` 补充代表请求后运行三端契约与领域回归测试。完整开发闭环、验证命令与文档生成规则见[开发指南](development-guide.md)。
