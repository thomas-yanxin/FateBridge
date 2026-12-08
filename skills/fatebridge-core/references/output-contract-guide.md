# FateBridge 输出契约、`$ref` 与报错修复指南

## 1. 状态与覆盖度

| 字段 | 含义与常见值 | 消费规则 |
| :--- | :--- | :--- |
| `status` | `"complete"` 或 `"partial"` | 为 `"partial"` 时说明存在缺失前提，例如未知生时、闰月未指明或个别跨体系子工具不可用。不得把局部结果写成完整定论。 |
| `coverage` | 字典，记录本次计算范围，如 `mode: "three_pillars_hour_unknown"`、`inner_birth_time_unknown: true` | 向用户说明本次排盘的计算前提，例如仅基于年月日三柱。 |
| `unavailable_fields` | 字符串列表，列出未能确定的字段 | 禁止脑补列表中的字段。西占未知生时出现 `ascendant`，或八字出现 `hour_pillar` 时，明确告知无法确定上升星座或时柱。 |
| `unavailable_traditions` | 跨体系工具中未能计算的体系及原因 | 仅知日期时 `guolao` 无法计算，可提示用户补充出生时辰后再查。 |
| `conflicts` | 当显式口径或流派存在分歧时返回明细 | 常见于八字流派对照、真太阳时与钟表时跨日柱、闰月多候选。并列呈现各方结论，不要擅自取舍。 |

## 2. 认识论边界 (`epistemic_class`)

`run_metadata.epistemic_class` 有 6 种取值，决定解读时的归属说明：

| `epistemic_class` | 性质说明 | 对话呈现原则 |
| :--- | :--- | :--- |
| `empirical_psychometrics` | 基于标准化心理测验自评作答的计分结果 | 反映当下自评行为倾向与认知偏好，强调连续维度分数。结合 `norms_available` 注明是否具备常模。 |
| `symbolic_calendrical` | 传统东亚历算与符号模型，含八字、紫微、河洛、风水、玛雅、灵数 | 视为传统文化符号框架下的结构化隐喻，不用实证因果语气下结论。 |
| `symbolic_astronomical` | 基于天文星历几何位置的传统占星与宿曜模型，含西占、印占、果老、人类图、宿曜 | 说明行星位置、相位与宫位的符号映射，同时注明黄道制或分宫制口径。 |
| `symbolic_divination` | 面向具体事件的随机或时刻起卦符号模型，含六爻、梅花、占星骰、三式 | 聚焦此时此问下的局面拆解与条件推演，不写成不可改变的预言。 |
| `cross_tradition_composite` | 跨流派聚合或对齐索引，含 `cross_tradition_*` 与 `birth_time_rectification` | 先归纳多体系共同指向的主题，再逐一说明差异与各自前提。心理测量结果必须单独成段。 |
| `reference_lookup` | 客观历表、节气、经纬度、古籍条文与规则目录查询 | 直接呈现实查数据与原典条目，不做主观发挥。 |

## 3. `run_metadata` 与按需视图

默认返回按 Token 预算折叠部分深层明细，并在 `run_metadata` 中记录：

- `run_metadata.omitted_views` 列出被折叠的视图名、用途说明与字段路径。需要展开某板块时，重新调用并传入 `include=["<view_name>"]`，或传入 `fields=["a.b"]` 拉取单条路径。
- `run_metadata.next_tools` 列出可衔接的下一步工具，例如未知生时提示 `["birth_time_rectification"]`，本命盘提示 `["bazi_timing", "bazi_compatibility"]`。
- `run_metadata.warnings`、`clock_timezones`、`has_conflicts` 和 `result_status` 用于复核时区、真太阳时转换和口径提示。

需要核对星历版本（如 DE440 或 Swiss Ephemeris）、计算耗时或规则版本时，传入 `include=["audit"]`。

## 4. 批处理响应中的 `$ref` 还原

调用 `run_batch` 时，默认开启 `hoist_shared=true`。多个结果共用的对象（如 `coverage`、`person_info`、`calendar_context`）会被提取到响应顶层的 `"shared"` 字典，并在子结果中替换为：

```json
{"$ref": "#/shared/b1"}
```

读取 `results[]` 时，遇到仅含 `"$ref"` 的字典，去掉前缀 `"#/shared/"` 后到响应顶层 `shared[key]` 取回完整对象再解析，不要把它误判为空值或缺失数据。

## 5. 常见报错修复

返回 `isError=true` 或 HTTP 4xx 时，查看 `error_code` 以及 `issues[]` 中的 `path`、`code` 和 `constraints`：

| `error_code` | 常见触发原因 | 修复方式 |
| :--- | :--- | :--- |
| `unknown_tool` | 直接把 `bazi_birth_chart` 等业务名当顶层 MCP 工具调用，或工具名拼错 | 改用 `run_calculation(tool="...", arguments={...})`，不确定名字先查 `discover_tools(q="...")` |
| `validation_error` | `birth_time_unknown=true` 时仍传了 `birth_hour` 或 `birth_minute`；`birth_date` 与 `birth_year` 冲突；`as_of` 缺少时区偏移；窗口跨度超上限；互斥参数同传 | 对照 `issues[].constraints` 移除冲突字段，或调 `discover_tools(tool="<name>")` 复核入参 |
| `usage_error` | `discover` 传 `detail="brief"` 却未带任何过滤条件 | 补充 `tool`、`family`、`intent`、`tradition` 或 `q` 之一 |
| `ephemeris_calculation_failed` 或 `ephemeris_download_failed` | 缺失本地星历或临时网络问题 | 先看 `retryable`，仅在 `retryable=true` 时重试，否则运行 `fatebridge doctor` 排查环境 |
