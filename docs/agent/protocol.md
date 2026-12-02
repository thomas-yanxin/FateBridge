# FateBridge Agent 消费协议与恢复矩阵

[文档中心](../README.md) · [1 页速查](quickstart.md) · [核心概念](concepts.md) · [MCP 部署](mcp-deployment.md) · [快速入门](../developer/getting-started.md) · [API 参考](../reference/api-reference.md) · [算法覆盖矩阵](../reference/algorithm-coverage.md)

应用与 Agent 宿主集成 FateBridge 遵循四步闭环：**1. 发现 → 2. 调用 → 3. 解读 → 4. 恢复**。REST（`fatebridge-api`，默认 `:8010`）、FastMCP（`fatebridge-mcp`）、CLI（`fatebridge <tool>`）与 Python SDK 共用同一中央目录与执行管道，完整能力清单见[算法覆盖矩阵](../reference/algorithm-coverage.md)。

| 环节 | 核心动作 | 跳转 |
| --- | --- | --- |
| 1. 发现 | 按 `intent`、`tradition`、`family`、`input_mode`、`q`、`tool` 与按需 `output_schema` 检索 | [1. 发现](#1-发现) |
| 2. 调用 | 选择通道，准备出生/问事上下文、正交控制项与 `batch` | [2. 调用](#2-调用) |
| 3. 解读 | 控制输出投影，核对覆盖度、流派分歧、时间口径与星历精度 | [3. 解读](#3-解读) |
| 4. 恢复 | 严格区分 `error_code` 与 `issues[].code` 并按回执复现 | [4. 恢复](#4-恢复) |

## 1. 发现

工具契约由中央目录动态生成。已知工具名与输入参数时直接调用（0 跳），同一结果的后续解读无需重算或重新发现；存在不确定项时按以下渐进层级检索：

### 渐进发现层级（`detail`）

| `detail` | 过滤条件要求 | 返回核心内容 | 适用场景 |
| --- | --- | --- | --- |
| `summary`（未指定 `tool`/`tools` 时默认） | 可不传 | 无过滤返回二维 `by_intent`（`intent` → `tradition` → 工具名）、`counts`/`families`/`traditions`/`input_modes` 计数与 `tradition_profiles`；带分面筛选返回工具精简摘要列表 | 全局索引浏览或分面筛选 |
| `brief`（指定 `tool`/`tools` 时默认） | **必须**传至少一个过滤参数（否则报 `filter_required_for_brief_detail`） | 无损字典编码：顶层附带带类型/枚举/默认值的 `shared_profiles` 速查表、`shared_input_models` 与 `shared_output_shapes`（`#s1`...）；每条返回完整 `input`（必填字段、`input_profiles`、全部工具自有及存在默认/枚举差异的可选参数并内联展开 `<=64` 项枚举与 `list[enum]`、递归展开嵌套模型的 `input_models`、`window` 条件上限徽章）、保留完整键名（零 `+N` 截断）与默认省略字段骨架（`fname*`）的 `output_shape`、`input_modes` 与含精确 `[paths: ...]` 的 `evidence_views` 导航 | 单工具或批量预检，零盲猜零重试拼装参数与视图 |
| `full` | **必须**传至少一个过滤参数（否则报 `filter_required_for_full_detail`） | 完整契约（含 `input_schema`、`output_fields`、`output_schema`、`input_modes` 等）；每条工具返回自包含的标准 JSON `input_schema`（零跨工具外部 `$ref`） | 需要完整字段说明或严格 JSON Output Schema |

### 检索分面与多词排序

所有分面均支持逗号分隔多值（四端一致）；传入无效枚举统一返回 `validation_error`（如 `unknown_family`、`unknown_intent`、`unknown_tradition`、`unknown_input_mode`）并在 `issues[].constraints.allowed` 给出合法候选：

| 分面 | 合法取值（全部枚举） | 说明 |
| --- | --- | --- |
| `intent`（6 类） | `natal`、`timing`、`compatibility`、`event_divination`、`spatial`、`reference` | 按咨询意图筛选；无参数发现时构成 `by_intent` 顶层键 |
| `tradition`（14 套） | `bazi`、`ziwei`、`western`、`vedic`、`guolao`、`sanshi`、`yijing`、`human_design`、`fengshui`、`sukuyo`、`mayan`、`numerology`、`psychometrics`、`reference` | 按计算传统筛选；与 `tradition_profiles` 键一致 |
| `input_mode`（8 种） | `birth_timed`（完整生辰含时辰）、`birth_date_only`（仅生日/缺生时）、`pair_birth`（双人合盘）、`event_clock`（起局/事件时刻，无需生辰）、`explicit_casting`（手摇/物数/骰面等显式起卦）、`spatial`（空间方位/宅盘）、`questionnaire`（量表作答）、`reference_lookup`（历法/典籍/地名查表） | 按用户实际能提供的输入形态精准匹配可用工具 |
| `family` | 14 个内部能力分类（如 `bazi`、`astro`、`fengshui`、`mayan`、`numerology`、`psychometrics` 等） | 对应中央目录与 `FATEBRIDGE_MCP_FAMILIES` 裁剪粒度 |
| `q` | 自由文本（支持空格、逗号、顿号、分号、`/`、`+` 分词） | 多词与技术同义检索：结合名称/中文标签/关键词/摘要/视图权重与技术/传统同义词（「八字」「紫微」「西占」「印占」「命盘」「合盘」「推运」等）召回并按全词覆盖度排序 |

```bash
# REST 能力发现
curl 'http://localhost:8010/api/tools'
curl 'http://localhost:8010/api/tools?input_mode=event_clock'
curl 'http://localhost:8010/api/tools?intent=timing&tradition=bazi,vedic'
curl 'http://localhost:8010/api/tools?q=%E5%A4%A7%E8%BF%90+%E5%88%86%E6%9C%9F'
curl 'http://localhost:8010/api/tools?tool=bazi_birth_chart'
curl 'http://localhost:8010/api/tools?tools=qimen,liuren_chart,jinkou'
curl 'http://localhost:8010/api/tools?tool=batch'
curl 'http://localhost:8010/api/tools?tool=bazi_birth_chart&detail=full'

# CLI 能力发现与环境自检（默认紧凑单行 JSON，加 --pretty 缩进输出；也可直接通过 python -m fatebridge 调用）
fatebridge --version
fatebridge list
fatebridge discover --input-mode birth_date_only
fatebridge discover --intent compatibility --tradition bazi
fatebridge discover --q "奇门 方位"
fatebridge discover qimen liuren_chart jinkou
fatebridge discover bazi_birth_chart
fatebridge discover batch
fatebridge batch --schema
fatebridge discover --tool bazi_birth_chart --detail full
fatebridge doctor
```

## 2. 调用

### 三端控制面（可组合参数）

REST、FastMCP、CLI 与 Python SDK 共用三项正交控制参数（**`include` 与 `fields` 可自由组合**）：

| 控制项 | REST（URL 查询参数） | MCP（`run_calculation` 参数） | CLI（子命令选项） | Python SDK | 行为 |
| --- | --- | --- | --- | --- | --- |
| `include` | `?include=view&include=a.b` 或 `?include=*` | `include=["view", "a.b"]` 或 `include=["*"]` | `--include view a.b` 或 `--include "*"` | `include=["view"]` | 在核心层基础上增量展开领域 `omit_views`、通用 `"audit"` 视图、点号路径或 `["*"]` 无损全量 |
| `fields` | `?fields=view&fields=b.c` | `fields=["view", "b.c"]` | `--fields view b.c` | `fields=["view", "b.c"]` | 严格校验并按声明视图名、`*` 通配或点号对象路径执行最终白名单投影；无告警且未显式投影 `run_metadata` 时省略之 |
| `as_of` | `?as_of=2026-06-01T12:00:00%2B08:00` | `as_of="2026-06-01T12:00:00+08:00"` | `--as-of 2026-06-01T12:00:00+08:00` | `as_of="..."` | 带时区 ISO 8601 时刻，冻结隐式当前时钟以便复现 |

### 出生与时空输入硬性约束

命理与占星工具共用基础出生字段（各请求族详情见 [API 参考 §3](../reference/api-reference.md#3-共享请求族)）：

- **公历与未知生时**：`birth_year` / `birth_month` / `birth_day` / `birth_hour` 统一采用公历（农历须先换算）；**禁止猜测未知出生时刻或填默认/示例时辰**。用户确认不知生时时，八字（`bazi_overview`、`bazi_birth_chart`、`bazi_timing`、`bazi_monthly_timing`）与 `liuren_yearly_timing` 支持显式传入 `birth_time_unknown=true`（且不得同时传 `birth_hour` / `birth_minute` / `birth_second`），`bazi_compatibility` 支持对任一方或双方传入 `person1_birth_time_unknown=true` / `person2_birth_time_unknown=true`（且不传对应 `birth_hour`），按三柱模式计算并在 `coverage` 声明缺项与晚子换日/交节边界敏感性（`known_pillars`、`boundary_sensitive_pillars` 与 `day_pillar_candidates`）；`jinkou` 与 `liuren_chart` 可直接传 `birth_date` 自动换算年命并附立春/春节边界提示。
- **精细钟时与性别**：`birth_minute` 默认 `0`；八字与时运另支持 `birth_second`（`0..59`）与 `birth_utc_offset`（消歧夏令时重复钟时）。`gender` 仅接受英文 `snake_case` 枚举（`male` / `female` / `unknown`），所有公开输入枚举与输出键名均严格使用英文 `snake_case`。
- **地点与离线解析**：`birth_place` / `birth_timezone` / `birth_longitude` / `birth_latitude` 由内置离线 SQLite 索引解析（参见[离线地名目录](../reference/place-catalog.md)）。起局、事件与返照类工具统一接收 `analysis_place` / `analysis_timezone` / `analysis_longitude` / `analysis_latitude`（批处理可在顶层 `context` 统一提供）。高精度星盘建议显式传经纬度与 IANA 时区。
- **真太阳时与时间窗口策略**：中式出生模型及 `guolao_chart` 默认 `use_true_solar_time=true`（`guolao_chart` 在开启时保持物理瞬时星位，并以 `clock_basis="apparent_solar_clock"` 计算命宫时支）；核心西占本命盘默认 `false`。实际策略见返回的 `time_adjustment` / `life_palace.clock_basis`。时间窗口与零静默截断约束：`bazi_monthly_timing` 支持 `<=36m`（与 `fengshui_monthly_stars` 对齐），窗口结果按十二节后首个有效当地分钟采样并附 `timeline_sampling` 与月内跨运/跨年 `intra_month_transitions`；`transit_chart` 范围扫描中省略 `transit_bodies` 时默认扫描 9 颗非月天体（`sun..pluto` 不含 `moon`），传入含 `'moon'` 的 `transit_bodies` 时一并扫描月亮相位与过宫，`window_start`/`window_end` 限制 `<=366d`（仅当 `transit_bodies` 全为外行星 `jupiter`/`saturn`/`uranus`/`neptune`/`pluto` 时放宽至 `5` 年），结果显式输出 `scanned_bodies`，未传 `max_hits` 时不做静默 100 条截断；`ziwei_timing` 通过 `omit_views` + `include`/`fields` 与时间窗口统一按需展开 `decadal_list` / `yearly_list` / `monthly_list`（无窗口时默认省略，有窗口时 `yearly_list` 自动展开，`<=60m` 解锁 `monthly_list`，`>60m` 解锁 `decadal_list`）。

### 4 通道调用示例

#### REST（HTTP）

业务参数放 JSON 请求体，控制参数放 URL 查询参数；若服务端启用 `FATEBRIDGE_API_KEYS`，请求头附带 `X-API-Key`：

```bash
curl -X POST 'http://localhost:8010/api/bazi/overview?fields=favorable_elements' \
  -H "Content-Type: application/json" \
  -H "X-API-Key: replace-me" \
  -d '{"gender":"male","birth_year":1990,"birth_month":5,"birth_day":15,
       "birth_hour":10,"birth_timezone":"Asia/Shanghai","birth_place":"北京","use_true_solar_time":true}'
```

Python `requests`：

```python
import requests

resp = requests.post(
    "http://localhost:8010/api/bazi/overview",
    headers={"X-API-Key": "replace-me"},
    params={"fields": ["favorable_elements"]},
    json={
        "gender": "male", "birth_year": 1990, "birth_month": 5, "birth_day": 15,
        "birth_hour": 10, "birth_timezone": "Asia/Shanghai", "birth_place": "北京",
        "use_true_solar_time": True,
    },
    timeout=30,
)
data = resp.json()
if not resp.ok or data.get("error_code"):
    raise RuntimeError(f"HTTP {resp.status_code}: {data.get('error_code', data)}")
print(data["favorable_elements"])
```

JavaScript `fetch`：

```js
const url = new URL("http://localhost:8010/api/bazi/overview");
url.searchParams.append("fields", "favorable_elements");
const res = await fetch(url, {
  method: "POST",
  headers: { "Content-Type": "application/json", "X-API-Key": "replace-me" },
  body: JSON.stringify({
    gender: "male", birth_year: 1990, birth_month: 5, birth_day: 15,
    birth_hour: 10, birth_timezone: "Asia/Shanghai", birth_place: "北京",
    use_true_solar_time: true,
  }),
});
const data = await res.json();
if (!res.ok || data.error_code) throw new Error(`HTTP ${res.status}: ${data.error_code ?? "request_failed"}`);
console.log(data.favorable_elements);
```

#### FastMCP（Agent Host）

MCP 仅暴露 `discover_tools`、`run_calculation` 与 `run_batch` 三个工具（无资源 URI），可通过 `FATEBRIDGE_MCP_FAMILIES` 裁剪公开 family，安装与配置见 [MCP 部署指南](mcp-deployment.md)。调用单工具使用 `run_calculation(tool=..., arguments={...}, include=[...], fields=[...], as_of=...)`，结果与错误均通过 `structuredContent` 返回，客户端必须检查 `isError`。

#### CLI（脚本 / 自动化）

```bash
fatebridge ziwei_birth_chart --birth-year 1990 --birth-month 6 --birth-day 15 --birth-hour 10 --gender male
fatebridge place_lookup --query 北京
fatebridge fengshui_assess --request-file docs/examples/fengshui-home.json
```

全部目录命令均支持 `--request-file PATH`（CLI 显式参数覆盖文件同名顶层字段）、`--include`、`--fields`、`--as-of` 与 `--pretty`（默认输出紧凑单行 JSON）。

#### Python SDK（进程内直接调用）

```python
import fatebridge

overview = fatebridge.discover(input_mode="event_clock")
info = fatebridge.discover(tools=["bazi_birth_chart", "firdaria"])
chart = fatebridge.run(
    "firdaria",
    {
        "birth_year": 1990, "birth_month": 5, "birth_day": 15,
        "birth_hour": 10, "birth_timezone": "Asia/Shanghai",
        "birth_longitude": 116.4, "birth_latitude": 39.9,
        "analysis_year": 2026, "analysis_month": 6, "analysis_day": 1,
    },
)
bundle = fatebridge.batch(
    [{"id": "c1", "tool": "bazi_birth_chart", "subject": "p1"}],
    subjects={"p1": {"birth_year": 1990, "birth_month": 5, "birth_day": 15, "birth_hour": 10, "gender": "male", "birth_place": "北京"}},
    as_of="2026-10-12T12:00:00+08:00",
)
```

Python SDK 与其他端共用 `application/execution.py` 管道；`run(...)` 与 `batch(...)` 统一直接返回结构化结果或同构错误包络字典（含 `error`、`error_code`、`status_code`、`retryable` 与可选 `issues`），`discover(...)` 遇到无效过滤条件或未知工具名时抛出 `ParameterError`（可通过 `.as_result()` 与 `.issues` 读取同构错误包络）。

### 批量执行（`batch` / `run_batch`）

多主体、多工具合参或需要共享上下文时，优先使用 `run_batch`（REST `POST /api/batch`、CLI `fatebridge batch --request-file ...`；可通过 `fatebridge batch --schema` 或 `fatebridge discover batch` 查看完整契约），单批支持 `1–64` 条调用：

| 顶层字段 | 作用与优先级 |
| --- | --- |
| `subjects` | 共享对象档案字典（`birth_*`、`gender` 等），供单主体 `calls[].subject` 或双/多主体 `calls[].subjects`（如 `"subjects": ["p1", "p2"]`）引用 |
| `context` | 共享分析/问事时钟与地点（`analysis_datetime`、`analysis_year`..`analysis_second`、`analysis_place`、`analysis_timezone`、`analysis_utc_offset`、`analysis_longitude`、`analysis_latitude`、`use_true_solar_time`）；自动透传至所有接收 `analysis_*` 的分析、事件与返照工具（除非 `call.arguments` 显式覆盖） |
| `defaults` | 跨调用默认参数，按目标工具字段自动过滤；若某键未匹配本批任何调用字段则报 `validation_error` |
| `calls` | 调用列表；每条业务参数须放入 `calls[].arguments`（不可放 `call` 顶层，否则报 `extra_forbidden`）。字段解析优先级：`defaults < context < subject(s) < call.arguments` |
| `as_of` / `stop_on_error` | 共享冻结时刻；`stop_on_error=true` 时遇首个失败即终止后续调用 |
| 响应包络与 `shared` | 响应返回 `{status, succeeded, failed, results[].{id, tool, ok, result\|error}, as_of?, shared?}`（`status` 为 `ok` / `partial_error` / `error`）；批内复用共享计算，多条结果中重复且不少于 128 字节的子树自动提升至顶层 `shared`，原位置换为 `{"$ref": "#/shared/<key>"}` |

CLI 批处理还支持大结果自包含落盘与无损列式精读：

```bash
fatebridge batch --request-file batch.json --out out/batch.json
fatebridge read out/batch.json bazi compat --fields four_pillars
```

- `--out <PATH>`：自动禁用 `#/shared/$ref` 提升，将 100% 自包含且无损的完整批量 JSON 写入 `<PATH>`（自动创建父目录，配合 `--pretty` 时同步缩进），仅向 stdout 输出紧凑索引清单（含 `status`、`output_file`、`output_bytes`、`summary.{total, ok, failed, warnings_count, truncated_count}` 与逐条 `calls[].{id, tool, ok, bytes, warnings?, truncated?, error_code?}`）；若顶层请求校验失败则仍仅返回错误退出码 `1` 而不写入输出文件。
- `fatebridge read <FILE> [call_id ...] [--fields FIELD ...] [--pretty]`：从本地文件或 `-`（标准输入）读取 `batch` 或单工具结果 JSON（支持直接回读之前导出的列式编码结果），自动递归解析 `{"$ref": "#/shared/..."}`；可选按 `call_id` 筛选（传单个 `call_id` 直接输出该调用的 `result` 或错误对象，不传或传多个返回 `{call_id: ...}` 映射，重复 `id` 自动消歧为 `#2`/`#3` 并可在全量与筛选间双向回读，未知 `call_id` 报 `validation_error` 并附 `constraints.available`）与 `--fields` 严格投影（支持已声明视图名、`audit` 与点号路径，规则同单工具 `--fields`，混合批次中的失败调用按原始错误对象原样保留），并对 `>=3` 行且 `>=3` 列的记录数组在严格净减字节时采用双射无损列式编码（`_cols` / `_rows` / 可选 `_omit_null: true`；对与编码键冲突的对象自动双射转义并无损还原）。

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

## 3. 解读

### 输出控制与结果读取

结果交付遵循**信息论无损三层模型**：核心层保留全部决策熵与唯一结构事实，通过字典/分层分离而非丢弃唯一事实来控制体积，并杜绝静默截断：

- **第 1 层 · 默认核心层**：未传 `include` 与 `fields` 时返回全部确定性决策事实、唯一结构与可操作信号（如实际生效的真太阳时校正、星历降级告警与 `run_metadata.ephemeris_model`、显式 `max_hits` 截断时的 `hits_truncated`、`aspect_events_total_count` 与 `aspect_events_truncated`/`aspects_truncated`、缺项覆盖状态与隐式时钟记录），默认隐藏高熵遥测与非必要溯源。
- **第 2 层 · 领域可选轨迹视图（`default_omit` / `omit_views`）**：对配置了 `default_omit` / `omit_views` 的工具（如 `bazi_timing` 将 `pillars_candidates` 与 `current_dayun_candidates` 等决策熵留在核心层，仅将零边际熵的原始探测轨迹折叠至 `birth_time_sensitivity` 视图），默认省略真实存在的可选重型轨迹块，将完整省略的视图名记入 `run_metadata.omitted_views`，未归组或局部省略的精确路径记入 `run_metadata.omitted_fields`。
- **第 3 层 · 通用审计视图（`include=["audit"]`）**：所有工具均提供通用 `"audit"` 视图（由 `run_metadata.omitted_views` 自动宣告）。默认交付自动裁剪学术书目/规则版本溯源、历法/星历工程依据、常态静默项以及高熵回执字段；传入 `include=["audit"]` 即在核心层基础上一次性恢复全部学术/工程溯源与完整执行回执（不影响领域 `omit_views` 折叠），传入 `include=["*"]` 则无损返回全量业务载荷、全部溯源与完整回执（此时不输出 `omitted_views` / `omitted_fields`）。
- **`include` 与 `fields` 可组合控制（严格无损）**：
  - `include` 支持领域 `omit_views` / `evidence_views` 视图名、通用 `"audit"`、点号路径（支持通配 `*`）或 `["*"]`。
  - `fields` 支持直接传入已声明视图名（如 `fields=["interactions"]`）、点号对象路径（支持 `*` 通配，如 `scopes.*.mutagen_natal_links`）、`"audit"`（按需展开 Tier-2 审计字段与完整 `run_metadata` 回执）或 `"run_metadata"`（仅展开完整执行回执）；路径从输出根开始，针对完整规范结果执行严格白名单投影（不支持数组数字索引，传入返回 `non_object_projection_path`）。
  - 同时传入 `include` 与 `fields` 时，先由 `include` 解锁目标视图或 `"audit"`（决定是否在投影结果内保留对应切片的完整审计字段与完整 `run_metadata` 回执），再由 `fields` 对展开结果做最终白名单裁剪，且 `hits_truncated`、`engine_is_approximate`/`ephemeris_model`、`replay_overrides` 等可操作信号在 `fields` 投影下依然强制保留。无效路径或视图名返回 `validation_error`（`unknown_projection_path`、`retryable=false`）并在 `constraints.available`（含根键与可用视图名）和 `suggestions` 给出候选；使用 `fields` 时不输出 `omitted_views` / `omitted_fields`，若不存在可操作告警且未显式投影 `run_metadata`（或未组合 `include=["audit"]`）则完全省略 `run_metadata`。
- **宽窗口按领域原生时间区间切分**：引擎不提供字节游标分页（无 byte-cursor pagination）；当 `transit_chart`、`ziwei_timing`、`bazi_monthly_timing` 等宽窗口查询触及窗口上限或返回 `hits_truncated` 时，按领域原生的 `window_start` / `window_end` 时间区间切分后分段调用。

```bash
fatebridge bazi_birth_chart --birth-year 1990 --birth-month 6 --birth-day 15 \
  --birth-hour 10 --gender male --include audit --fields four_pillars day_master
```

### 领域状态、覆盖度与家居风水读法

- **状态与覆盖分开读**：`status="partial"` 只表示对应层缺少输入，不影响已完成层（`coverage.implemented_layers`）的确定性结论；未请求（`coverage.not_requested_layers`）或缺失输入（`coverage.missing_inputs`）不等于否定判断。
- **分歧、截断与精度核对**：`conflicts` 中的多流派分歧应并列转述，不得平均或压成单一吉凶总分；`run_metadata.engine_is_approximate=true` 时同步查看 `run_metadata.ephemeris_model` 并须向用户提示星历降级；`run_metadata.warnings` 含 `"hits_truncated"` 或结果含 `aspect_events_truncated=true` / `aspects_truncated=true` 时说明命中已按上限截断；`time_adjustment` 仅在真实生效或出现回退/警告时留在默认核心层，未启用且无异常时的常态信息归入 `include=["audit"]`。
- **家居风水**：8 个 `fengshui_*` 工具共用统一分层响应，CLI 对嵌套请求优先使用 `--request-file`。`fengshui_assess` 在 `layers` 下分层返回八宅、金锁、年星、月星（含日/时紫白）与中州玄空宅盘，并按需产出九宫 `palace_overlay` 与 `layout_analysis`，详见[家居风水参考](../reference/domains/fengshui.md)。

## 4. 恢复

### 统一错误包络与恢复矩阵

模型校验与计算失败均返回统一 JSON 错误包络（`error`、`error_code`、`retryable`，可选 `issues`；MCP 与 CLI 另带 `status_code`）：

```json
{
  "error": "请求参数无效",
  "error_code": "validation_error",
  "retryable": false,
  "issues": [
    {
      "path": "birth_month",
      "code": "less_than_equal",
      "message": "Input should be less than or equal to 12",
      "constraints": {"le": 12}
    }
  ]
}
```

#### 顶层错误码（`error_code`，共 10 种共享码 + REST HTTP 路由 `not_found` / `method_not_allowed`）

| `error_code` | HTTP 状态 / CLI 退出 | `retryable` | 含义与处理方式 |
| --- | --- | --- | --- |
| `validation_error` | 400 / 422 / 404（发现路由） · CLI `1` / `2` | `false` | 字段缺失、格式/取值非法、未知参数、发现过滤缺失或无效 `include`/`fields` 路径；按 `issues[].code`、`path` 与 `constraints` 修正输入 |
| `unknown_tool` | 404（REST `/api/tools` 发现 / MCP / `batch` 单条错误） · CLI `2` | `false` | 工具名不存在、网关工具名拼错或未公开；读取 `issues[].constraints.suggestions` 或重新调用发现接口核对公开工具名（区别于未匹配 HTTP 路由的 `not_found`） |
| `authentication_required` | 401 · — | `false` | REST 启用了 `FATEBRIDGE_API_KEYS` 但请求头缺少或携带无效 `X-API-Key` |
| `dependency_missing` | 503 · CLI `1` | `false` | 缺少必需运行时依赖（如 `swisseph`），需检查部署环境 |
| `ephemeris_calculation_failed` | 503 · CLI `1` | `false` | 原生星历计算失败，检查星历环境与输入时间/坐标范围 |
| `ephemeris_source_inconsistent` | 503 · CLI `1` | `false` | 星历/时区/参考数据文件或配置在运行时不一致（如 `de441_archive_missing`），先核查数据文件与环境变量 |
| `numerology_source_inconsistent` | 503 · CLI `1` | `false` | 河洛/参评原典对照数据内部一致性失败，停止重试并交维护者排查 |
| `timeout` | 504 · CLI `1` | `true` | 计算或请求处理超时，可按原参数适度退避重试 |
| `internal_error` | 500 · CLI `1` | `true`（未捕获计算异常）/ `false` | 服务端内部未预期异常；可有限重试，持续出现需检查日志与输入边界 |
| `usage_error` | — · CLI `2` | `false` | 仅 CLI：`--request-file` 读取失败、缺少必需 CLI 子命令参数或未知命令行 flag |
| `not_found` | 404（仅 REST 未匹配路径） · — | `false` | 仅 REST：请求的 HTTP 路径未匹配任何已注册路由；请核对 `/openapi.json` 或 `/api/tools`（不同于 `/api/tools?tool=...` 的 `unknown_tool`） |
| `method_not_allowed` | 405（仅 REST 错误 HTTP 方法） · — | `false` | 仅 REST：当前路由不支持该 HTTP 方法（如对 `POST` 计算端点发起 `GET`） |

#### 常见诊断子码（`issues[].code`）

`issues[].code` 是附属在对应顶层 `error_code` 下的细分诊断码，**不是独立顶层 `error_code`**：

| 所属顶层 `error_code` | `issues[].code` | 典型触发原因与恢复动作 |
| --- | --- | --- |
| `validation_error` | `filter_required_for_full_detail` / `filter_required_for_brief_detail` | 调用 `detail="full"` 或 `detail="brief"` 时未传任何过滤参数；补传 `constraints.require_one_of` 列出的任一参数（如 `tool`/`tools`/`intent`/`tradition`/`input_mode`/`q`） |
| `validation_error` | `unknown_projection_path` | `fields` 或 `include` 指定了不存在的键名或视图名；从 `constraints.available` 与 `suggestions` 选用合法键 |
| `validation_error` | `non_object_projection_path` / `invalid_projection_path` | 投影路径试图索引非对象（如数组数字下标）或包含空段/首尾空白；改为投影父列表字段后在调用方处理 |
| `validation_error` | `extra_forbidden` | 传入了当前模型不允许的多余字段（常见于把工具专属参数放进 `batch.calls[]` 顶层而非 `arguments`）；按 `constraints.allowed_fields`、`suggestions` 与 `hint` 调整位置或删去 |
| `validation_error` | `unknown_family` / `unknown_intent` / `unknown_tradition` / `unknown_input_mode` | 发现过滤分面枚举非法；从 `constraints.allowed` 取合法值 |
| `validation_error` | `unresolved_timezone_offset` / `json_invalid` / Pydantic 约束码（`missing`、`less_than_equal` 等） | 历史时区偏移未定需补 `birth_utc_offset`；或按 `issues[].path` 与 `constraints` 修正类型/范围 |
| `unknown_tool` | `unknown_tool` | REST 发现路由（`/api/tools?tool=...`、`/api/tools?tools=...` 全部无效时）、MCP `run_calculation`/未知网关工具、CLI 未知命令、Python `fatebridge.run` 与 `batch` 单条调用统一返回顶层 `error_code="unknown_tool"` 并在 `issues[].constraints.suggestions` 给出近义建议；未匹配任何已注册路径的 HTTP 请求或错误 HTTP 方法由 REST 网关返回 `not_found`（404）与 `method_not_allowed`（405） |
| `ephemeris_source_inconsistent` | `de441_archive_missing` | 缺少所选 DE441 系数分片档案；检查并设置 `FATEBRIDGE_DE441_DIR` 指向匹配版本的系数归档目录 |
| `ephemeris_source_inconsistent` | `solar_swiss_files_required` / `required_swiss_backend_unavailable` / `model_changed` / `timezone_rules_unavailable` 等 | 星历文件缺失、跨样本模型不一致或时区规则不可读；核对星历目录与系统环境 |

**端差异说明**：MCP 失败返回原生 `isError=true`（FastMCP Python Client 读取 `structuredContent` 须传 `raise_on_error=False`）。CLI 成功退出码为 `0`，计算/校验错误为 `1`，用法错误（及未知 CLI 工具命令 / `discover` 未知工具 404）为 `2`；结构化输出与错误 JSON 写往 stdout，诊断日志写往 stderr。更多排错见[故障排除](../developer/troubleshooting.md)。

### 运行回执与复现

默认交付下的 `run_metadata` 严格采用**确定性可操作信号模式（action-only）**，不向默认上下文注入随机 UUID、墙钟时间戳或耗时抖动：

- **默认可操作字段**（仅非空或生效时输出，全部为空时完全省略 `run_metadata`）：`warnings`（告警列表，如 `current_time_frozen`、`hits_truncated`）、`engine_is_approximate`（仅 `true` 时输出）与 `ephemeris_model`（仅在星历近似/降级时同步输出）、`replay_overrides`（如随机起卦保留当次 `seed`）、`clock_timezones`（读取隐式当前时钟时使用的时区）、`as_of`（仅当本次调用实际读取了隐式当前时钟时输出）、`omitted_views`（被省略的完整领域视图名及通用 `"audit"`）与 `omitted_fields`（未归组或局部省略的精确路径）。
- **按需完整执行回执**：需要追踪单次执行身份、耗时、引擎版本或强制查看 `as_of` 时，传入 `include=["audit"]`、`include=["*"]` 或 `include=["run_metadata"]`（或 `fields` 显式投影 `run_metadata` 及其子字段），即可获取完整执行回执（`run_id`、`tool_name`、`generated_at`、`engine`、`as_of`、`duration_ms` 及所有生效的可操作字段）；请求失败时返回错误包络（`error`、`error_code`、适用时的 `issues` 及 `retryable`），不含 `failed` 或完整 `run_metadata`。`batch` 响应在不读取隐式时钟且未显式传入 `as_of` / 请求审计回执时，同样省略顶层 `as_of` 以保持完全确定性。
- **复现方法**：将 `run_metadata.replay_overrides` 合并回原始请求体，若响应含 `run_metadata.as_of`（或 `batch.as_of`）则显式传回 `as_of`（REST `?as_of=` / MCP `as_of` / CLI `--as-of` / `batch.as_of`），即可在相同运行环境中复现同一计算结果。服务不持久化历史运行记录。

## 相关文档

- [1 页速查（Quickstart）](quickstart.md)：100 余行可操作闭环速查表
- [核心概念与结果阅读](concepts.md)：计算与对话分工、时间口径与覆盖状态语义
- [MCP 部署指南](mcp-deployment.md)：stdio、Windows PowerShell 与 Streamable HTTP 部署模板
- [API 参考](../reference/api-reference.md)：全部 86 条 REST 路由、FastMCP 工具、Python SDK 与共享请求族
- [算法覆盖矩阵](../reference/algorithm-coverage.md)：14 个 family 与 86 项计算能力覆盖及精度边界
- [离线地名目录](../reference/place-catalog.md)：内置 SQLite 地名索引与解析口径
- [家居风水参考](../reference/domains/fengshui.md)：家居风水 8 工具速查、坐标系与可运行示例
- [故障排除](../developer/troubleshooting.md)：环境、星历、投影与报错排错
