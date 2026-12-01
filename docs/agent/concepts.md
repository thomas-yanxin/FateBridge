# 核心概念与结果阅读

[文档中心](../README.md) · [1 页速查](quickstart.md) · [消费协议](protocol.md) · [API 参考](../reference/api-reference.md)

FateBridge 把确定性计算与自然语言对话拆开处理。本文说明职责分工、三端同源调用载体、时间口径，以及如何按分级与覆盖状态正确读取结果。首次安装请先看[快速入门](../developer/getting-started.md)，完整接入与恢复规范见 [Agent 消费协议](protocol.md)和 [API 参考](../reference/api-reference.md)。

## 计算与对话的分工

| 组成 | 负责什么 | 使用方式 |
| --- | --- | --- |
| FateBridge 计算引擎 | 按输入执行排盘、历法和规则计算，返回结构化结果与运行回执 | 本地运行，通过 MCP、REST、CLI 或 Python SDK 调用 |
| 接入应用、Agent 客户端与模型 | 提供交互界面与对话，理解问题、调用工具并组织表达 | 由使用者或应用开发者选择和配置 |

计算服务本身无需 LLM API Key；对话能力取决于接入客户端所选模型。

## 工具与多端载体

用户提出的是自然语言问题，引擎接收的是结构化工具请求。REST、MCP、CLI 与 Python SDK 共享同一中央目录的规范工具名（`spec.name`）和业务输入字段（`spec.request_model`），仅传输载体与外层控制参数形态不同：

| 通道 | 工具寻址与业务输入载体 | 外层控制参数（`include` 与 `fields` 可组合；`as_of` 可共用） |
| --- | --- | --- |
| REST（HTTP） | `POST /api/...` 路径 + JSON 请求体 | URL 查询参数（如 `?include=view&fields=a&fields=b`，可单独使用或组合传入） |
| MCP（FastMCP） | `run_calculation(tool="<spec.name>", arguments={...})` | 同级工具参数（`include`、`fields`、`as_of`） |
| CLI（`fatebridge`） | 子命令 `<spec.name>` + `--flag` 或 `--request-file PATH` | 子命令选项（`--include`、`--fields`、`--as-of`） |

| 概念 | 含义 | 何时使用 |
| --- | --- | --- |
| 工具（Tool） | 单项确定性计算的输入输出契约 | 已知计算目标，核对 Schema 后直接调用 |
| 分类（`family`） | 中央目录的 14 个能力分类 | 缩小发现范围，或用 `FATEBRIDGE_MCP_FAMILIES` 裁剪 MCP 公开范围 |

MCP 公开 `discover_tools`、`run_calculation` 与 `run_batch` 三个入口（无 MCP 资源）；三端能力边界与路径映射见[三端能力边界](../reference/api-reference.md#22-三端能力边界)，全量能力见[算法覆盖矩阵](../reference/algorithm-coverage.md)。

## 输入与时间口径

同一份请求中，出生时间、分析时间与“现在”属于不同时钟，不能混用：

- `birth_*` 描述出生事实，接口统一采用公历，农历须先转换；未知出生小时不得用默认值或示例值补齐（支持三柱模式的工具显式传入 `birth_time_unknown=true`）。
- `analysis_*`（如 `analysis_year`..`analysis_second`、`analysis_datetime`）或特定查询时刻（如风水 `query_at`）指定本次分析目标，字段名以具体工具 Schema 为准。
- `as_of` 冻结未显式指定的当前时钟以便复现；它不能替代出生时刻，也不能覆盖工具要求显式给出的目标钟时。

出生时区取决于地点与历史日期；中式命理与西占本命盘对真太阳时的默认策略不同，需以实际工具合同和返回的 `time_adjustment` 为准。

## 一次结果包含什么与输出控制

| 内容 | 用途 | 阅读时注意 |
| --- | --- | --- |
| 结构化业务字段 | 本次实际计算值、规则命中与分层证据 | 根键随工具变化，以输出合同或 `discover` 为准 |
| `run_metadata` | 可操作告警（`warnings`、`engine_is_approximate`、`replay_overrides`、`clock_timezones`、隐式时钟 `as_of`）与省略导航（`omitted_views`/`omitted_fields`） | 默认仅在有可操作信号或省略项时输出（全空时省略）；传 `include=["audit"]`、`["*"]` 或 `["run_metadata"]` 可获取完整执行回执（`run_id`、`generated_at`、`engine`、`duration_ms` 等） |

四端默认采用三层交付模型：核心层仅返回确定性领域事实与可操作信号，领域重型次级块由 `omit_views` 折叠，学术溯源、工程依据与完整执行回执统一归入通用 `"audit"` 视图。可通过正交参数 `include`（按领域视图名、`"audit"`、点号路径或 `"*"` 增量展开）与 `fields`（按声明视图名、`*` 通配或点号对象路径严格白名单投影，无告警且未显式投影 `run_metadata` 时省略之）单独或组合控制交付范围；CLI 读取本地落盘的 `batch` / 单工具 JSON 时可用 `fatebridge read <FILE> [call_id ...] [--fields ...]` 自动解引用 `$ref` 并做无损列式紧凑输出。完整省略规则、数组投影限制与回执字段见[输出控制与结果读取](protocol.md#输出控制与结果读取)。

## 状态与覆盖分开阅读

请求返回成功不等于所有方法层或现场事实都已完整覆盖。以家居风水分层结果（`fengshui_assess` 等）为例，应将整体状态、已覆盖层、缺失输入与规则冲突分开核对：

| 需要确认什么 | 读取字段 | 阅读边界 |
| --- | --- | --- |
| 整体与各层完成度 | `status`（`complete` / `partial`） | `partial` 只限制未完成层，不影响已完成层的有效判断 |
| 已实际算出的图层 | `coverage.implemented_layers` | 仅列真实完成计算并写入 `layers` 的方法层 |
| 当前缺失或未请求项 | `coverage.missing_inputs`、`coverage.not_requested_layers`（及 `unavailable_layers`） | 未请求或因缺输入未算不等于否定判断 |
| 流派或规则分歧 | `conflicts` | 各方法结论并列保留，不平均或合并成单一总分 |
| 叠盘与空间布局评估 | `palace_overlay`、`layout_analysis` | 仅在请求对应计算时产出，输出结构事实而非化煞处方 |

未知的现场事实不得按否定事实处理，也不能把条件候选升级为已确认现状。风水八工具的完整结构说明见[家居风水参考](../reference/domains/fengshui.md)。

## 计算事实与解释

读取与转述结果时应保持分层清晰：引擎实际产出的计算事实、所选传统来源对这些事实的解释口径，以及结合用户现实情况的可核对建议。星历降级会在默认响应直接通过 `run_metadata.engine_is_approximate=true` 与 `run_metadata.ephemeris_model` 提示，需进一步核对详细模型（如 `chart_profile` 与完整回执）时可传 `include=["audit"]`（详见[星历数据](../developer/ephemeris.md)）。
