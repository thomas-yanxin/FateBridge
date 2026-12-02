# FateBridge API 参考

[文档中心](../README.md) · [接入协议](../agent/protocol.md) · [算法覆盖矩阵](algorithm-coverage.md) · [可运行示例](../examples/README.md)

本文列出 FateBridge 的 REST 路由、FastMCP 工具面、Python SDK 入口、共享请求族与响应约定。安装步骤见[快速入门](../developer/getting-started.md)，端到端调用代码、错误恢复全表与 Agent 闭环见[接入协议](../agent/protocol.md)。

OpenAPI 发布 86 个业务 REST 路由，另有 `/api/tools`（机读能力发现）、`/api/batch`（多主体多工具无状态批处理）、`/health`、`/ready`、`/metrics` 五个共享端点。目录共有 86 条记录，CLI 可执行 86 条目录命令，MCP 通过三个入口（`discover_tools`、`run_calculation`、`run_batch`）提供 86 项业务能力。字段约束以当前服务的 `/openapi.json`、MCP `discover_tools(tool=...)` 或 CLI `fatebridge discover <tool>` 为准。

## 阅读导航

| 要查什么 | 章节 |
| --- | --- |
| 接口命名、鉴权、发现、输出控制与 Python SDK | [公共约定](#2-公共约定) |
| 输入字段与默认值 | [共享请求族](#3-共享请求族) |
| REST 路由与风水入口 | [REST 端点家族](#4-rest-端点家族) |
| 可复制 HTTP 调用 | [REST 调用示例](#5-rest-调用示例) |
| MCP 公开工具列表与差异 | [FastMCP 工具面](#6-fastmcp-工具面) |
| 常见响应字段与调试 | [常见响应字段](#7-常见响应字段) · [调试建议](#8-调试建议) |

## 1. 基础信息

- **REST**：默认地址 `http://localhost:8010`（Swagger UI `/docs`、ReDoc `/redoc`、OpenAPI `/openapi.json`、能力发现 `/api/tools`）。业务参数放入 JSON 请求体，控制项（`include`、`fields`、`as_of`）放入 URL 查询参数（多个 `include` 或 `fields` 重复传参）。
- **FastMCP**：通过 `python -m fatebridge.mcp_server` 启动（默认 stdio，HTTP 部署见 [MCP 部署指南](../agent/mcp-deployment.md)）；返回原生 `structuredContent` JSON 对象，失败时设置 `isError=true`。

## 2. 公共约定

### 2.1 鉴权与错误格式

`FATEBRIDGE_API_KEYS` 为空时 REST 不鉴权；非空时需发送 `X-API-Key: <secret>`（请求头名可通过 `FATEBRIDGE_API_KEY_HEADER_NAME` 修改）。`/health`、`/ready`、`/metrics`、`/docs`、`/redoc`、`/openapi.json` 及 `OPTIONS` 免检，其余接口均受保护；MCP 与 CLI 不使用 REST API Key。

模型校验与业务错误共享统一错误包络（`error`、`error_code`、`retryable`、`issues`）。全部 10 项共享顶层 `error_code`（`validation_error`、`unknown_tool`、`authentication_required`、`dependency_missing`、`ephemeris_calculation_failed`、`ephemeris_source_inconsistent`、`numerology_source_inconsistent`、`timeout`、`internal_error`、`usage_error`）、REST 网关专用的 HTTP 路由 `not_found`（404，区分于 `/api/tools` 发现路由的 `unknown_tool`）与 `method_not_allowed`（405）、`issues[].code` 子码及恢复策略详见[接入协议 § 统一错误包络与恢复矩阵](../agent/protocol.md#统一错误包络与恢复矩阵)。

### 2.2 三端能力边界

目录共有 86 条记录。REST 和 MCP 默认公开全量，CLI 可执行 86 条目录命令（另有 `list`、`discover`、`batch`、`read` 与 `doctor`），Python SDK（`fatebridge.discover`、`fatebridge.tools`、`fatebridge.run`、`fatebridge.batch`）与三端共用同一执行与交付管道。三端共用规范工具名（`spec.name`）和业务输入合同，部分主要命名映射如下：

| 能力 | REST | MCP / CLI | 差异说明 |
| --- | --- | --- | --- |
| 独立八字命盘 | `/api/bazi/birth-chart` | `bazi_birth_chart` | 业务字段直接位于响应根（`four_pillars`、`day_master` 等） |
| 综合命理分析 | `/api/bazi/overview` | `bazi_overview` | 提供出生盘、喜用与格局事实 |
| 关系盘 | `/api/astrology/relationship-chart` | `relationship_chart` | 三端统一使用 `inner_birth_*` / `outer_birth_*` |
| 家居风水 | `/api/fengshui/*` | `fengshui_*` | 八个工具同名；全部 86 个 CLI 命令均支持 `--request-file` 传入 JSON |

### 2.3 输出控制与字段投影

三端统一支持可组合的无损三层交付控制（核心层保留全部决策熵与唯一结构事实，零静默截断；原始探测轨迹与完整溯源归入按需视图）：`include`（在默认确定性核心层基础上增量追加指定点号路径、领域 `omit_views` / `evidence_views` 名称、通用 `"audit"` 视图或 `["*"]` 无损全量）、`fields`（支持直接传入声明视图名、`*` 通配与严格点号路径执行最终白名单投影；保留可操作告警信号，无告警且未显式投影 `run_metadata` 时省略之）与 `as_of`（带时区 ISO 8601 冻结时钟）。**`include` 与 `fields` 可组合使用**（先由 `include` 解锁视图/`audit`，再由 `fields` 对展开结果做最终投影）；无效 `include` / `fields` 路径或视图名返回 `validation_error`（`unknown_projection_path` 等）并在 `issues[].constraints.available`（含根键与可用视图名）与 `suggestions` 给出可用字段；宽窗口查询不设字节游标分页，需沿领域原生的 `window_start`/`window_end` 时间区间分段切分；`ToolSpec.required_output_fields` 声明完整结果必需业务根，启用 `FATEBRIDGE_STRICT_OUTPUT_VALIDATION=1` 后触发完整嵌套模型核验。详细用法与代码示例见[接入协议 § 输出控制与结果读取](../agent/protocol.md#输出控制与结果读取)。

### 2.4 精度与依赖

核心占星盘优先使用本地 `swisseph`，缺失时回退内置近似轨道；西占推运、事件与生命周期工具依赖 `swisseph` 后端，缺失时返回 `dependency_missing`。`swisseph` 可导入不等于已加载 `.se1` 数据文件：发生降级时默认响应直接返回 `run_metadata.engine_is_approximate=true` 与 `run_metadata.ephemeris_model`，需要核对完整模型明细（如 `chart_profile` 与完整回执）时可传 `include=["audit"]`，配置方式见[星历数据安装](../developer/ephemeris.md)。

### 2.5 渐进发现与按需 Schema

REST 使用 `GET /api/tools`，CLI 使用 `list` / `discover [tool ...]`（支持 `--intent`、`--tradition`、`--family`、`--input-mode`、`--q`、`--tools`、`--detail brief|summary|full`、`--pretty`，也可直接通过 `python -m fatebridge` 调用；CLI 默认输出紧凑单行 JSON），MCP 使用 `discover_tools`，Python SDK 使用 `fatebridge.discover(...)` / `fatebridge.tools(...)`（四端分面参数对齐）。

| `/api/tools` 查询参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `detail` | string | `null`（按 `tool`/`tools` 自动选 `brief`，其余选 `summary`） | 契约粒度：`brief`、`summary`、`full` |
| `intent` | string | `null` | 逗号分隔计算意图：`natal`、`timing`、`compatibility`、`event_divination`、`spatial`、`reference` |
| `tradition` | string | `null` | 逗号分隔传统：`bazi`、`ziwei`、`western`、`vedic`、`guolao`、`sanshi`、`yijing`、`human_design`、`fengshui`、`sukuyo`、`mayan`、`numerology`、`psychometrics`、`reference` |
| `family` | string | `null` | 逗号分隔目录族名（14 个 family 之一） |
| `input_mode` | string | `null` | 逗号分隔输入形态：`birth_timed`、`birth_date_only`、`pair_birth`、`event_clock`、`explicit_casting`、`spatial`、`questionnaire`、`reference_lookup` |
| `q` | string | `null` | 多词与语义排序检索（空格/标点分词，含主题词扩展与权重排序） |
| `tool` | string | `null` | 单个规范工具名（含 `"batch"`）；省略 `detail` 时默认返回 `brief`（统一位于 `tools[0]`） |
| `tools` | string | `null` | 逗号分隔工具名列表；省略 `detail` 时默认返回 `brief`（混入部分无效名称时有效结果照常返回并在 `unknown_tools` 列出无效项，全部无效返回 404） |

- `detail=brief`（指定 `tool` 或 `tools` 时的默认粒度）：必须配合 `tool`、`tools`、`intent`、`tradition`、`family`、`input_mode` 或 `q` 过滤，`tool` 与 `tools` 统一返回 `{"matched_count", "detail", "tools": [...], "unknown_tools"?}` 列表包络；顶层返回无损字典去重的 `shared_profiles`（含类型/枚举/默认值）、`shared_input_models` 与 `shared_output_shapes`（`#s1`...），每条返回紧凑但完整的 `input`（必填、`input_profiles`、全部工具自有及存在差异的可选参数并内联展开 `<=64` 项枚举与 `list[enum]`、递归展开嵌套入参模型的 `input_models` 及 `window` 条件上限徽章）、保留完整键名（零 `+N` 截断）与默认省略字段骨架（`fname*`）的 `output_shape`、`input_modes` 与含精确 `[paths: ...]` 的 `evidence_views` 导航（零信息丢失），适合单工具与多工具批量预检（例如 `fatebridge discover qimen liuren_chart jinkou`）。
- `detail=summary`（未指定 `tool`/`tools` 时的默认粒度）：未传过滤参数时返回二维 `by_intent`（`natal`/`timing`/`compatibility`/`event_divination`/`spatial`/`reference` → `tradition` → 工具名）、`counts`、`families`、`traditions`、`input_modes` 计数与 `tradition_profiles`（各传统纯计算能力摘要及其支持的 `input_modes`）；带筛选条件时返回精简工具摘要列表。
- `detail=full`：返回完整契约（含 `input_schema`、`output_fields`、`output_schema` 与 `input_modes`），必须配合 `tool`、`tools`、`intent`、`tradition`、`family`、`input_mode` 或 `q` 过滤（否则返回 `filter_required_for_full_detail`）；多工具 `detail=full` 同样为每个工具输出可直接交给标准 JSON Schema 校验器的自包含 `input_schema`。
- 所有 `extra_forbidden` 校验错误（包括 `BatchRequest`、`BatchCall`、`SubjectProfile`、`AnalysisContext` 与单工具参数）统一返回 `issues[].constraints.allowed_fields` 与近义 `suggestions`。

### 2.6 确定性与复现元数据

三端支持 `as_of`（ISO 8601 带时区时刻）。默认交付下 `run_metadata` 采用确定性可操作信号模式，仅在非空或生效时输出：`warnings`（如 `current_time_frozen`、`hits_truncated`）、`engine_is_approximate`（仅 `true` 时输出）与 `ephemeris_model`（星历近似/降级时输出）、`replay_overrides`、`clock_timezones`、`as_of`（仅当读取了隐式当前时钟时输出）、`omitted_views`（实际省略的领域 `OmitView` 视图名与通用 `"audit"`）与 `omitted_fields`（未归组或局部省略的精确路径），全部为空时完全省略 `run_metadata`；传入 `include=["audit"]`、`["*"]` 或 `["run_metadata"]`（或失败响应）时返回完整执行回执（`run_id`、`tool_name`、`generated_at`、`engine`、`as_of`、`duration_ms` 等）。将 `replay_overrides` 与 `as_of` 传回同一工具可在相同环境中复现同一计算结果。

### 2.7 Python SDK 入口

`src/fatebridge/__init__.py` 延迟导出四个与 REST / MCP / CLI 共用同一执行管道的函数（`import fatebridge` 本身不预加载中央目录）：

| 函数 | 签名摘要 | 用途说明 |
| --- | --- | --- |
| `fatebridge.discover` | `discover(family=None, intent=None, tradition=None, input_mode=None, q=None, tool=None, tools=None, detail=None)` | 发现工具、计数、入参 Schema 与输出契约 |
| `fatebridge.tools` | `tools(family=None, *, intent=None, tradition=None, input_mode=None)` | 返回按条件筛选的工具摘要记录列表 |
| `fatebridge.run` | `run(tool, arguments=None, *, include=None, fields=None, as_of=None, **kwargs)` | 校验输入、执行确定性单工具计算并按 `include` / `fields` 投影 |
| `fatebridge.batch` | `batch(calls, *, subjects=None, context=None, defaults=None, as_of=None, stop_on_error=False)` | 校验并执行多主体、多工具无状态批处理计算 |

## 3. 共享请求族

### 3.1 `FateBridgeRequest` 家族（`/api/bazi/*`、`/api/timing/*`）

| 字段 | 类型 | 必需 | 说明 |
| --- | --- | --- | --- |
| `name` / `gender` | string | 否 | `name` 默认空，`gender` 默认 `"unknown"`（严格枚举 `male`/`female`/`unknown`）；`bazi_luck_cycles` 等须传 `male` 或 `female` |
| `birth_year` / `birth_month` / `birth_day` / `birth_hour` | int | 是（`birth_hour` 在 `birth_time_unknown=true` 时可省略） | 出生年月日时（公历） |
| `birth_time_unknown` | bool | 否 | 默认 `false`；`bazi_overview`、`bazi_birth_chart`、`bazi_timing`、`bazi_monthly_timing` 与 `liuren_yearly_timing` 支持显式置 `true`，按三柱模式计算（`four_pillars.hour=null` 并附 `coverage`，含晚子换日与交节边界 `boundary_sensitive_pillars` / `day_pillar_candidates`） |
| `birth_minute` | int | 否 | 默认 `0` |
| `birth_second` | int / null | 否 | 八字与时运入口支持已确认整秒 `0..59`（需同时显式给出分钟） |
| `birth_utc_offset` | string / null | 否 | 已确认民用偏移 `±HH:MM[:SS]`，用于消歧重复钟时 |
| `birth_place` / `birth_timezone` | string | 否 | 内置[离线 SQLite 地名索引](place-catalog.md)解析或 IANA 时区；出生盘工具统一使用 `birth_place` / `birth_timezone` / `birth_longitude` / `birth_latitude`，起局、事件、历法与返照类工具统一使用 `analysis_place` / `analysis_timezone` / `analysis_longitude` / `analysis_latitude` |
| `birth_longitude` | float | 否 | `-180..180` |
| `use_true_solar_time` | bool | 否 | 中式出生家族默认 `true`（无经度回退钟表时间；显式 `true` 无经度报错） |

`jinkou` 与 `liuren_chart` 支持直接传入 `birth_date`（`YYYY-MM-DD`）与 `birth_year_boundary`（`lunar_new_year` | `lichun`），自动推算并校准年命与立春/春节边界差异。

### 3.2 核心占星与印度/果老请求家族

`/api/astrology/chart` 使用 `AstroNatalChartRequest`，`/api/astrology/thirteen-sector-chart` 使用 `AstroSpecialtyRequest`，`/api/astrology/hellenistic-chart` 使用 `AstroChartRequest`，`/api/astrology/hamburg-midpoint-chart` 使用 `AstroGermanyRequest`；`/api/astrology/guolao-chart` 使用独立的 `GuolaoChartRequest`（默认开启 `use_true_solar_time=true`），`/api/astrology/vedic-chart` 与 `/api/astrology/vimshottari-dasha` 使用 `VedicChartRequest` / `VimshottariDashaRequest`（Lahiri 恒星黄道）。以上入口均要求 `birth_year/month/day/hour` 必填，`birth_minute` 默认 `0`，`birth_longitude` / `birth_latitude` 条件必需，西方本命盘家族默认 `use_true_solar_time=false`。

### 3.3 `WesternTimingRequest` 家族（`/api/astrology/timing*`）

`birth_longitude` 与 `birth_latitude` 必填，并支持 `analysis_year/month/day/hour/minute`（日期全缺省时按调用时钟补全；显式给出任一日期字段且省略 `analysis_hour` / `analysis_minute` 时默认按 `00:00` 处理）、`window_start`/`window_end`（ISO 日期或时间戳区间过滤，应用于 `transit_chart` 行运过宫/精准相位范围扫描、`zodiacal_releasing`、`vimshottari_dasha` 及各时运工具；其中 `transit_chart` 范围扫描省略 `transit_bodies` 时默认扫描 9 颗非月天体、传入含 `'moon'` 的 `transit_bodies` 可含月亮、仅外行星可放宽至 5 年并显式返回 `scanned_bodies`）、`analysis_place/analysis_longitude/analysis_latitude/analysis_timezone`、`house_system`、`zodiac_type`，聚合入口及对应单项工具按各自契约提供 `pd_method/pd_time_key/pd_type/pd_aspects`、`firdaria_night_order`（`nodes_at_end` / `nodes_after_mars`）、`firdaria_year_basis`（`fixed_365_2425` / `calendar_anniversary`）。

### 3.4 占卜、历法与三式复合请求约定

`lunar_calendar_time`、`liuyao`、`suzhan`、`astrology_dice` 与 `sanshi_combined_chart` 等事件/历法工具统一使用 `analysis_year`/`analysis_month`/`analysis_day`/`analysis_hour`/`analysis_minute`/`analysis_second` 与 `analysis_place`/`analysis_timezone`/`analysis_longitude`/`analysis_latitude`；`solar_terms_for_year` 仅支持 `analysis_year`、`analysis_place`/`analysis_timezone`/`analysis_latitude`/`analysis_longitude` 与 `jieqis`（不接受月/日/时/分/秒参数）；`canping` 与 `heluo` 统一使用出生盘字段 `birth_year`..`birth_minute`、`birth_place`/`birth_timezone`/`birth_latitude`/`birth_longitude` 与 `gender`。`suzhan` 在省略 `analysis_hour` 时仅做日期历法候选计算；已知钟时则需完整经纬度（或可解析 `analysis_place`）。`suzhan` 与 `astrology_dice` 同样支持严格 `snake_case` 的 `house_system` 与 `zodiac_type`（`tropical` / `sidereal`）。

### 3.5 双人关系请求

`/api/bazi/compatibility` 使用 `person1_*` / `person2_*`（支持 `person1_zi_hour_policy` / `person2_zi_hour_policy` 及单方或双方 `person1_birth_time_unknown` / `person2_birth_time_unknown` 未知时辰三柱合盘）与 `relationship_type`（`general`/`marriage`/`friendship`/`business`/`family`）；`/api/sukuyo/compatibility` 使用 `person1_birth_year/month/day/hour/minute/timezone`、`person2_birth_year/month/day/hour/minute/timezone` 与 `distance_rule`；`/api/astrology/relationship-chart` 三端统一使用 `inner_birth_*` / `outer_birth_*`。

## 4. REST 端点家族

### 4.1 基础命理与配合

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/bazi/birth-chart` | 独立八字命盘（扁平根响应：`four_pillars`、`day_master` 等） |
| `POST` | `/api/bazi/overview` | 综合命理分析 |
| `POST` | `/api/bazi/source-comparison` | 明确四柱与已登记原典编释对照 |
| `POST` | `/api/bazi/compatibility` | 双人八字配合分析 |
| `POST` | `/api/sukuyo/compatibility` | 宿曜双人相性分析（三九之秘法） |

### 4.2 时运分析

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/bazi/timing` | 综合时运（含岁运关系、根位与有限投影） |
| `POST` | `/api/bazi/timing/luck-cycles` | 大运分析 |
| `POST` | `/api/bazi/timing/yearly` | 流年分析 |
| `POST` | `/api/bazi/timing/monthly` | 流月分析 |
| `POST` | `/api/bazi/timing/daily` | 流日分析 |
| `POST` | `/api/bazi/timing/hourly` | 流时分析 |
| `POST` | `/api/calendar/solar-term-timeline` | 全年节气节点时间轴 |

### 4.3 历法与知识检索

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/calendar/solar-terms` | 全年节气时刻表（响应位于 `solar_terms`） |
| `POST` | `/api/calendar/lunar-time` | 农历与干支换算（`use_true_solar_time=true` 真太阳时 / `false` 直接地方时） |
| `POST` | `/api/divination/gua` | 批量查询八卦/六十四卦结构与《周易》经文（`queries` / `lookup_mode`） |
| `POST` | `/api/places/lookup` | [离线地名表](place-catalog.md)解析与经纬度/时区候选 |

### 4.4 占卜与本地技法

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/divination/meihua/time-cast` | 梅花时间取数、体用互变与经文参照 |
| `POST` | `/api/divination/meihua/cast` | 梅花显式物数/声音/字占与单动爻起卦 |
| `POST` | `/api/divination/four-gua-combination` | 统摄四卦组合 |
| `POST` | `/api/divination/liuyao` | 六爻纳甲与《增删卜易》结构证据 |
| `POST` | `/api/divination/canping` | 邵子参评数 / 金锁银匙 |
| `POST` | `/api/divination/heluo` | 河洛理数 |
| `POST` | `/api/divination/suzhan` | 二十七宿占 |
| `POST` | `/api/divination/astrology-dice` | [占星骰](domains/astrodice.md)：`planet`/`sign`/`house` 必填（`house=0..11`） |

### 4.5 中国术数独立盘

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/ziwei/birth-chart` | 紫微斗数命盘 |
| `POST` | `/api/ziwei/timing` | 紫微斗数运限（大限/小限/流年/流月/流日/流时与四化；`decadal_list`/`yearly_list`/`monthly_list` 由 `omit_views` + `include`/`fields` 与时间窗口按需展开） |
| `POST` | `/api/ziwei/rules` | 紫微规则库（详见[紫微参考](domains/ziwei.md)） |
| `POST` | `/api/liuren/chart` | 六壬起课 |
| `POST` | `/api/liuren/timing/yearly` | 六壬虚岁行年与分析课 |
| `POST` | `/api/qimen` | 奇门遁甲（支持置闰/拆补 `qimen_options`） |
| `POST` | `/api/taiyi` | 太乙神数（年/月/日/时计及历史年计 `year_profile`） |
| `POST` | `/api/jinkou` | 金口诀（四位、课钤与用位证据；`overview.month_general` 为中气月将，`overview.yuejiang` 为加时将神） |
| `POST` | `/api/divination/sanshi` | 三式合一（family `metaphysics`） |

### 4.6 核心占星盘

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/astrology/chart` | 标准占星本命盘（纯本命盘，支持 `apparent_model=native\|opaque_solar`） |
| `POST` | `/api/astrology/thirteen-sector-chart` | 上升起点 13 等分扇区盘 |
| `POST` | `/api/astrology/hellenistic-chart` | 希腊风格盘 |
| `POST` | `/api/astrology/guolao-chart` | 果老 / 七政四余盘 |
| `POST` | `/api/astrology/vedic-chart` | 印占 Lahiri 本命、分盘与八分法 |
| `POST` | `/api/astrology/vimshottari-dasha` | 印占 Moon-nakshatra 达沙（可选 `dasha_depth=2..6`） |
| `POST` | `/api/astrology/hamburg-midpoint-chart` | 德国汉堡中点 / 太阳弧派生盘 |
| `POST` | `/api/astrology/relationship-chart` | 关系盘（`compare`/`composite`/`influence`/`timespace`/`marks`） |
| `POST` | `/api/astrology/astrocartography` | 幸运地图（MC/IC/ASC/DSC 行星线、Parans、Local Space 与移居重置星盘） |
| `POST` | `/api/human-design/chart` | [人类图](domains/human-design.md)双时刻、门线与身体图 |

### 4.7 西占推运

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/astrology/timing` | 推运总览 bundle |
| `POST` | `/api/astrology/timing/solar-return` | 太阳返照 |
| `POST` | `/api/astrology/timing/lunar-return` | 月亮返照 |
| `POST` | `/api/astrology/timing/transit-chart` | 行运盘 |
| `POST` | `/api/astrology/timing/solar-arc` | 太阳弧 |
| `POST` | `/api/astrology/timing/chart-for-year` | 指定年盘 |
| `POST` | `/api/astrology/timing/profection` | 年小限 |
| `POST` | `/api/astrology/timing/primary-directions` | 主限 |
| `POST` | `/api/astrology/timing/primary-directions-chart` | 主限图盘 |
| `POST` | `/api/astrology/timing/zodiacal-releasing` | 黄道释放 |
| `POST` | `/api/astrology/timing/firdaria` | 法达星限 |
| `POST` | `/api/astrology/timing/decennials` | 十年星限 |

### 4.8 事件占星（事件盘）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/astrology/events/mundane-ingress-chart` | 世俗入宫盘（`ingress_term` 仅限英文 `vernal_equinox` / `summer_solstice` / `autumnal_equinox` / `winter_solstice`） |
| `POST` | `/api/astrology/events/planetary-returns` | 多重回归 |
| `POST` | `/api/astrology/events/horary-chart` | 卜卦盘（支持 `orb_profile` 与 `radicality_context`） |
| `POST` | `/api/astrology/events/election-chart` | 择日盘 |

其中 `horary_chart` 与 `election_chart` 支持事件钟时扩展字段 `analysis_calendar`（`proleptic_gregorian` / `julian`）、`analysis_clock_basis`（`civil` / `local_mean_solar` / `local_apparent_solar`）、`analysis_hour_origin`（`midnight` / `noon`）、整秒 `analysis_second` 及 `ut1_source`（`swiss_delta_t` / `iers_c04`）；`mundane_ingress_chart` 仅使用公历年份与 `ingress_term`/`house_system`/`zodiac_type`/`ut1_source`，`planetary_returns` 使用回归分析日期与时间窗而不接受 `analysis_calendar`。

### 4.9 全生命周期技法

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/astrology/harmonic-chart` | 调波盘 |
| `POST` | `/api/astrology/timing/planetary-ages` | 行星年龄 |
| `POST` | `/api/astrology/timing/triplicity-ruler-periods` | 三分主星推运（`division=thirds/halves`） |
| `POST` | `/api/astrology/timing/lunar-phase-progressions` | 月相推运 |
| `POST` | `/api/astrology/timing/bounds-directions` | 界推运（`time_key=ptolemy/naibod`） |
| `POST` | `/api/astrology/timing/balbillus-periods` | Balbillus 129 年系统（`mode=nearest/forward`） |
| `POST` | `/api/astrology/timing/numeric-aspect-periods` | 数字相位推运（`release_mode=soul/body`） |
| `POST` | `/api/astrology/timing/planetary-periods-129-years` | 129 年系统 |
| `POST` | `/api/astrology/timing/planetary-arc-directions` | 行星弧方向 |
| `POST` | `/api/astrology/timing/persian-directions` | 波斯向运 |
| `POST` | `/api/astrology/timing/age-point` | 年龄推进点 |
| `POST` | `/api/astrology/timing/sidereal-progressions` | 恒星推运 |
| `POST` | `/api/astrology/timing/declination-progressions` | 赤纬推运 |

### 4.10 健康检查与能力发现

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/health` | 存活检查，返回 `{"status":"healthy"}` |
| `GET` | `/ready` | 服务就绪与可选西占运行时检查（`checks`） |
| `GET` | `/metrics` | Prometheus 文本指标 |
| `GET` | `/api/tools` | 机读能力发现清单（默认返回二维 `by_intent`、`input_modes` 与 `tradition_profiles`；支持 `detail`/`intent`/`tradition`/`family`/`input_mode`/`q`/`tool`/`tools`） |
| `POST` | `/api/batch` | 多主体多工具无状态批处理（支持 1–64 条调用、`subjects`、`context`、`defaults`、`arguments` 与 `as_of`；`context` 的 `analysis_*` 地点与时刻自动透传至分析、事件与返照工具，批内共享缓存并将重复子树提升至顶层 `shared` `$ref`） |

### 4.11 家居风水（family `fengshui`）

| REST POST | MCP / CLI | 说明 |
| --- | --- | --- |
| `/api/fengshui/directions` | `fengshui_directions` | 后天八卦与八方／24 山角区索引及地磁换算候选 |
| `/api/fengshui/minggua` | `fengshui_minggua` | 个人命卦与八方关系 |
| `/api/fengshui/bazhai` | `fengshui_bazhai` | 坐山宅盘、逐人命盘、位置/朝向校验与阳宅三要 |
| `/api/fengshui/jinsuo` | `fengshui_jinsuo` | 金锁玉关八宫与 24 山砂水偏好 |
| `/api/fengshui/annual-stars` | `fengshui_annual_stars` | 立春换年九宫年星、元运与岁煞 |
| `/api/fengshui/monthly-stars` | `fengshui_monthly_stars` | 十二节换月紫白及日/时紫白 |
| `/api/fengshui/xuankong-house-chart` | `fengshui_xuankong_house_chart` | 中州派玄空运山向宅盘、替星、城门与条件解读 |
| `/api/fengshui/assess` | `fengshui_assess` | 多层合参（四层叠盘与跨层布局分析） |

三端可复制请求与状态字段语义见[家居风水参考](domains/fengshui.md)。

### 4.12 心理测量量表（family `psychometrics`）

| REST POST | MCP / CLI | 说明 |
| --- | --- | --- |
| `/api/psychometrics/ipip-big-five` | `ipip_big_five` | Goldberg (1992) IPIP 50 题大五人格因子标记量表：支持 `action=list_items` 与 `action=score` |
| `/api/psychometrics/jungian-type` | `jungian_type` | 荣格心理类型 32 题双极量表（I/E 及四维 16 型、Grant 八维认知功能栈） |
| `/api/psychometrics/romantic-competence` | `romantic_competence` | 恋爱能力 30 题五维评估量表（含依恋安全与二维依恋象限） |
| `/api/psychometrics/enneagram` | `enneagram` | 九型人格 45 题自编量表（九型得分、侧翼、Tritype 与动态箭头） |

### 4.13 玛雅历法（family `mayan`）

| REST POST | MCP / CLI | 说明 |
| --- | --- | --- |
| `/api/mayan/calendar` | `mayan_calendar` | Dreamspell 13 月亮历星系印记 + 古典玛雅长历法/卓尔金/哈布历（GMT 584283）、流年太阳回归与双人合盘 |

### 4.14 生命灵数（family `numerology`）

| REST POST | MCP / CLI | 说明 |
| --- | --- | --- |
| `/api/numerology/profile` | `numerology` | 西方生命灵数（毕达哥拉斯/迦勒底）：主命数、九宫格、五层倒三角密码、姓名数字、流年流月流日与双人合盘 |

## 5. REST 调用示例

```bash
# 核心占星盘
curl -X POST http://localhost:8010/api/astrology/chart \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Chart Demo",
    "birth_year": 1990, "birth_month": 4, "birth_day": 6,
    "birth_hour": 9, "birth_minute": 33,
    "birth_timezone": "Asia/Shanghai",
    "birth_longitude": 121.4667, "birth_latitude": 31.2167, "birth_place": "上海"
  }'

# 太阳返照
curl -X POST http://localhost:8010/api/astrology/timing/solar-return \
  -H "Content-Type: application/json" \
  -d '{
    "name": "SR Demo",
    "birth_year": 1990, "birth_month": 4, "birth_day": 6,
    "birth_hour": 9, "birth_minute": 33,
    "birth_timezone": "Asia/Shanghai",
    "birth_longitude": 121.4667, "birth_latitude": 31.2167, "birth_place": "上海",
    "analysis_year": 2028, "analysis_month": 4, "analysis_day": 6,
    "analysis_hour": 12, "analysis_minute": 0
  }'
```

`POST /api/batch`（对应 MCP `run_batch` 与 CLI `fatebridge batch --request-file ...`，支持 1–64 条调用及 `--out` 自包含落盘 / `--schema` / `--example`，配合 `fatebridge read` 做 `$ref` 解析与无损列式精读）可复用 `BatchRequest` JSON 一次串联单/双主体多个计算（业务选项放入 `calls[].arguments`，`context` 中的 `analysis_*` 地点与时刻自动透传至分析、事件与返照工具，重复结果子树提升至顶层 `shared` `$ref`）：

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

## 6. FastMCP 工具面

### 6.1 启动

```bash
uv run --extra dev python -m fatebridge.mcp_server
```

### 6.2 MCP 工具分组

全部 86 项业务能力由 `discover_tools`、`run_calculation` 与 `run_batch` 三个协议工具暴露（不暴露 MCP 资源），按 `family` 分组如下：

#### 基础命理（family `bazi`）

- `bazi_overview`
- `bazi_birth_chart`
- `bazi_source_comparison`

#### 双人配合（family `compatibility`）

- `bazi_compatibility`
- `sukuyo_compatibility`

#### 时运与历法（family `timing`）

- `bazi_timing`
- `bazi_luck_cycles`
- `bazi_yearly_timing`
- `bazi_monthly_timing`
- `bazi_daily_timing`
- `bazi_hourly_timing`
- `solar_term_timeline`
- `solar_terms_for_year`
- `lunar_calendar_time`

#### 占卜与本地技法（family `divination`）

- `gua_lookup`
- `meihua_time_cast`
- `meihua_cast`
- `four_gua_combination`
- `liuyao`
- `canping`
- `heluo`
- `suzhan`
- `astrology_dice`

`heluo` 与 `canping` 的完整按需输入契约与视图字段可通过 `discover_tools`（或 `fatebridge discover <tool>`）查询。

#### 中国术数独立盘（family `metaphysics`）

- `ziwei_birth_chart`
- `ziwei_timing`
- `ziwei_rules`
- `liuren_chart`
- `liuren_yearly_timing`
- `qimen`
- `taiyi`
- `jinkou`
- `sanshi_combined_chart`

#### 知识库（family `knowledge`）

- `place_lookup`

#### 核心占星盘（family `astro`）

- `astrology_chart`
- `thirteen_sector_chart`
- `hellenistic_chart`
- `guolao_chart`
- `vedic_chart`
- `vimshottari_dasha`
- `hamburg_midpoint_chart`
- `human_design`
- `relationship_chart`
- `astrocartography`

#### 西占推运（family `western_timing`）

- `western_timing`
- `solar_return`
- `lunar_return`
- `transit_chart`
- `solar_arc`
- `chart_for_year`
- `profection`
- `primary_directions`
- `primary_directions_chart`
- `zodiacal_releasing`
- `firdaria`
- `decennials`

#### 事件占星（family `western_event`）

- `mundane_ingress_chart`
- `planetary_returns`
- `horary_chart`
- `election_chart`

#### 全生命周期技法（family `western_lifespan`）

- `harmonic_chart`
- `planetary_ages`
- `triplicity_ruler_periods`
- `lunar_phase_progressions`
- `bounds_directions`
- `balbillus_periods`
- `numeric_aspect_periods`
- `planetary_periods_129_years`
- `planetary_arc_directions`
- `persian_directions`
- `age_point`
- `sidereal_progressions`
- `declination_progressions`

#### 家居风水（family `fengshui`）

- `fengshui_directions`
- `fengshui_minggua`
- `fengshui_bazhai`
- `fengshui_jinsuo`
- `fengshui_annual_stars`
- `fengshui_monthly_stars`
- `fengshui_xuankong_house_chart`
- `fengshui_assess`

#### 玛雅历法（family `mayan`）

- `mayan_calendar`

#### 生命灵数（family `numerology`）

- `numerology`

#### 心理测量量表（family `psychometrics`）

- `ipip_big_five`
- `jungian_type`
- `romantic_competence`
- `enneagram`

### 6.3 MCP 与 REST 的差异

| 维度 | REST | FastMCP |
| --- | --- | --- |
| 传输协议 | HTTP JSON | MCP tool call |
| 返回格式 | JSON object | `structuredContent` JSON object |
| 错误表现 | HTTP status + 顶层错误 JSON | 模型/业务错误为 `isError=true` + 统一错误包络 |
| 使用场景 | Web / script / 后端集成 | Agent host / 工具调用 |

## 7. 常见响应字段

- **命理类**：`person_info`、`four_pillars`、`day_master`、`element_distribution`、`favorable_elements`、`structure_profile`、`ten_gods`、`patterns`、`calendar_context`。
- **占星类**：`chart_profile`、`angles`、`houses`、`planets`、`aspects`、`aspect_evidence`、`classical`。
- **推运类**：`summary`、`analysis_context`；单项推运工具扁平返回顶层字段（如 `return_datetime`、`aspects`、`aspect_events`、`periods`、`current_major`/`current_sub`），综合总览 `western_timing` 按 `returns`、`transits`、`directions`、`time_lords` 分组返回。

## 8. 调试建议

投影报错（`unknown_projection_path`）、星历精度降级或 `dependency_missing` 的完整排查步骤见[故障排除](../developer/troubleshooting.md)，或通过 `discover_tools(tool=..., detail="full")` 查看完整输出结构。
