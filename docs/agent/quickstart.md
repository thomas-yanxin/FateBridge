# Agent 1 页速查（Quickstart）

[文档中心](../README.md) · [完整消费协议](protocol.md) · [核心概念](concepts.md) · [MCP 部署](mcp-deployment.md)

FateBridge 只返回干净、紧凑、确定性的结构化计算事实（符号、坐标、得分、分层状态与可操作告警；完整溯源与执行回执按需获取），不替代 Agent 解读。按 **1. 发现 → 2. 调用 → 3. 解读 → 4. 恢复** 执行。

## 1. 发现

按以下顺序逐级检索，避免把全量 Schema 塞进上下文：

1. **0 跳直调**：已知 `tool` 与必填字段时直接调用；同一结果的后续追问直接复用已有输出，不重算。
2. **1 跳筛选**：不确定工具时用 `intent` / `tradition` / `input_mode` / `tier` / 多词 `q` 过滤；无参数调用 `discover` 获取二维 `by_intent` 索引与 `tradition_profiles`。
3. **`detail="brief"` 预检**：带过滤条件批量查全部自有可选参数（无折叠）、`input_profiles`、`window` 上限、结构化 `output_shape` 与 `omit_views`/`evidence_views`。
4. **`detail="full"` 按需取契约**：仅在需要完整字段说明时调用（必须带过滤条件）；仅在需要 JSON Output Schema 时加 `include_output_schema=True`。

```bash
fatebridge discover --input-mode birth_date_only          # 仅生日可用工具
fatebridge discover qimen liuren_chart --detail brief     # 批量预检参数与视图
curl 'http://localhost:8010/api/tools?tool=bazi_birth_chart&detail=full&include_output_schema=true'
```
MCP 同理调用 `discover_tools(input_mode="birth_date_only")` 或 `discover_tools(tools=["qimen", "liuren_chart"], detail="brief")`。

## 2. 调用

**硬性约束**：
- **严禁猜测未知生时**：用户未提供或不确定出生时辰时，不得填默认值或示例值；支持三柱的工具（如 `bazi_overview`、`bazi_birth_chart`、`bazi_timing`、`liuren_yearly_timing`）显式传 `birth_time_unknown=true`（且不传 `birth_hour` / `birth_minute` / `birth_second`）。
- **公历与英文枚举**：所有日期时间为公历（农历需先换算）；所有键名与枚举用英文 `snake_case`（如 `male`/`female`/`unknown`）。
- **单调 vs `batch`**：单次独立查询调单工具；多工具合参、多主体合盘、或需要共享 `subjects` / `context` / `as_of`（最多 32 条）优先用 `batch`。

| 控制/能力 | MCP（3 入口） | REST（`:8010`） | CLI（`fatebridge`） | Python SDK |
| --- | --- | --- | --- | --- |
| 发现 | `discover_tools(...)` | `GET /api/tools?...` | `fatebridge discover ...` | `fatebridge.discover(...)` / `.tools(...)` |
| 单次调用 | `run_calculation(tool, arguments)` | `POST /api/<route>` + JSON body | `fatebridge <tool> --...` | `fatebridge.run(tool, arguments)` |
| 批量调用 | `run_batch(subjects, context, calls)` | `POST /api/batch` + JSON body | `fatebridge batch --request-file` | `fatebridge.batch(calls, subjects=...)` |
| `include`（互斥） | `include=["view", "audit"]` / `["*"]` | `?include=view` / `?include=audit` / `?include=*` | `--include view audit` / `"*"` | `include=["view"]` / `["audit"]` / `["*"]` |
| `fields`（互斥） | `fields=["a", "b.c"]` | `?fields=a&fields=b.c` | `--fields a b.c` | `fields=["a", "b.c"]` |
| `as_of`（复现） | `as_of="2026-10-12T12:00:00+08:00"` | `?as_of=...` | `--as-of ...` | `as_of="..."` |

**正交控制（三层交付）**：默认返回确定性核心层与可操作信号（无告警且无省略时不输出 `run_metadata`）；`include` 展开领域 `omit_views`、通用 `"audit"` 视图（学术/工程溯源 + 完整执行回执）、点号路径或 `["*"]` 无损全量；`fields` 做严格路径替换投影（无告警且未显式投影 `run_metadata` 时省略之）；**`include` 与 `fields` 互斥**；`as_of` 冻结隐式当前时钟以便复现。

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
    }
  },
  "context": {"analysis_year": 2026, "analysis_month": 10, "analysis_day": 12, "analysis_hour": 12, "analysis_timezone": "Asia/Shanghai", "analysis_place": "北京"},
  "calls": [
    {"id": "bazi", "tool": "bazi_overview", "subject": "p1", "fields": ["four_pillars", "day_master"]},
    {"id": "dasha", "tool": "vimshottari_dasha", "subject": "p1", "arguments": {"window_start": "2026-01-01", "window_end": "2027-12-31"}, "fields": ["current_major", "current_sub"]},
    {"id": "qimen", "tool": "qimen", "include": ["hidden_stems"]},
    {"id": "minggua", "tool": "fengshui_minggua", "subject": "p1"}
  ]
}
```

## 3. 解读

读取响应时必查以下关键字段，严禁把未算项当否定事实：

| 必读字段 | 位置 | 语义与处理 |
| --- | --- | --- |
| `status` | 顶层 / `batch` | 单工具（风水等）为 `complete`/`partial`；`batch` 为 `ok`/`partial_error`/`error` |
| `coverage` | 分层结果 | 检查 `implemented_layers`、`missing_inputs`、`not_requested_layers`；缺项不等于否定 |
| `conflicts` | 分层结果 | 多流派分歧并列保留，转述时分别说明，不平均或合并为总分 |
| `omitted_views` / `omitted_fields` | `run_metadata` | 被默认省略的领域视图名、通用 `"audit"` 视图或局部路径；按需用 `include` 展开 |
| `engine_is_approximate` | `run_metadata` | 仅 `true` 时出现；提示星历为降级/近似模型，不可当作高精度结果 |
| `time_adjustment` | `person_info` 等 | 仅真实校正或回退/警告时留在核心层，核对实际时区与真太阳时口径（未启用常态细节见 `include=["audit"]`） |
| `shared` + `$ref` | `batch` 顶层 | 批内重复子树（>=128B）被提升至 `shared`，通过 `{"$ref": "#/shared/<key>"}` 解引用 |

## 4. 恢复

遇到 `isError=true`、HTTP 4xx/5xx、CLI 非零退出码或 `batch.results[].ok=false` 时，先看 `error_code`，再看 `issues[].code` 与 `constraints`；**仅 `retryable=true` 才重试**。

| `error_code` | 典型 `issues[].code` / `constraints` | `retryable` | 动作 |
| --- | --- | --- | --- |
| `validation_error` | `extra_forbidden`（`allowed_fields`/`suggestions`）、`filter_required_for_full_detail`、`unknown_projection_path`（`available`）、`non_object_projection_path`、`conflicting_delivery_controls` | `false` | 按 `issues[].path` 与 `constraints` 修正字段、过滤条件或路径后重发；`arguments` 内字段勿放顶层 |
| `unknown_tool` | `unknown_tool`（`suggestions`） | `false` | 改用 `suggestions` 或通过 `discover` 重查公开工具名 |
| `authentication_required` | — | `false` | REST 补齐有效 `X-API-Key` 请求头 |
| `ephemeris_source_inconsistent` | `de441_archive_missing`、`model_changed` | `false` | 停止调用；检查 `FATEBRIDGE_DE441_DIR` / 星历数据文件一致性 |
| `dependency_missing` / `ephemeris_calculation_failed` / `numerology_source_inconsistent` | — | `false` | 停止调用；向用户/维护者报告环境依赖或原典数据故障 |
| `usage_error` | — | `false` | 仅 CLI：检查 `--request-file` 路径、JSON 语法与命令行参数 |
| `timeout` / `internal_error`（500） | — | `true` | `timeout` 或未捕获异常可适度退避重试原请求；持续失败则报错停止 |

**复现**：当调用产生随机种子或读取了隐式当前时钟时，默认 `run_metadata` 会直接返回 `replay_overrides` 与 `as_of`——将其合并回请求并显式传入 `as_of` 即可复现；需完整执行回执（`run_id`、`generated_at`、`engine`、`duration_ms`）时传 `include=["audit"]`（或 `["run_metadata"]`）。完整错误码表与恢复矩阵见[消费协议与恢复矩阵](protocol.md#统一错误包络与恢复矩阵)。
