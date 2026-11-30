# FateBridge 工作方式

FateBridge 是面向 Agent 的泛心理领域统一计算引擎，目标是在各细分工具上提供快速、准确的结构化计算。按方法用权威参照和边界用例核验精度，按实际调用路径实测性能。

引擎只产出干净、紧凑、确定性的结构化计算事实，包括符号与关系、权重与计数、星历坐标与相位、量表维度得分。消费结果的大模型 Agent 依据实际返回的事实，结合用户问题与上下文生成行业映射、现代心理类比和个性化建议。

开发、安装、排错、审查和验收走工程流程。排盘、概念解释和结果解读走咨询流程，包括针对个人的假设或练习。仅审查代码、资料或评估标准时，即使材料含有出生资料，也不展开个案咨询。

## 工程与契约

- 变更前检查实际代码、共享契约、相关测试和 Git 状态，保留无关改动。1.0 发布前不保留向后兼容。直接删除过时接口、字段和实现，同步更新调用方、测试和文档，不为旧行为编写迁移脚本、兼容别名或回退分支。
- 每条计算规则由一个领域组件负责。REST、MCP 和 CLI 共用领域服务与契约。变更后分别验证算法结果和三端一致性，验收时区分本地协议、真实模型行为与部署结果。测试入口见[开发指南](docs/development-guide.md)。
- 书目元数据按来源维护一份，规则引用来源与版本，结果保留核验所需的规则轨迹、精度与缺项。
- 包管理统一使用 uv。用 `uv sync --extra dev` 准备源码环境，用 `uv run --extra dev` 运行命令。用 `uv add` / `uv remove` 变更依赖，用 `uv build` 构建。
- 用 `uv run --extra dev python scripts/build_codex_call_contracts.py` 生成按需调用合同，加 `--check` 检查漂移。不得手改生成文件，完整 Schema 留在合同中。

## 代码审查

- 同一规则的状态、计算和测试围绕同一职责组织。只有出现实际复用或需要隔离复杂边界时才拆分函数或组件。跨领域复用真正共同的计算原语，不依赖另一个领域的内部实现。直接修正职责或依赖方向，不用临时分支、函数内导入或预留框架绕过设计问题。
- 外部输入在所属边界校验一次，随后传递有具体类型的领域值。参数、字段和返回值标明类型，名称写清业务含义与计量单位。未知输入可用 `object` 在入口收窄，避免 `Any`、强制转换以及重复检查已由契约保证的字段。
- 仅在需要恢复、清理或转换边界错误时捕获具体异常。计算失败应可见，不用示例值或伪造的成功结果兜底。为极低概率的竞态或安全边缘情况增加复杂度前，先说明具体失败方式、发生可能性和维护成本，取得用户认可。
- 测试通过公开输入与输出锁定已知回归、可推导的不变量或易漏的契约，不把内部数据布局固定成测试要求。

## 咨询与方法选择

按用户实际问题、指定方法、已确认资料和当前连接的工具 Schema 选择能力；FateBridge 覆盖 12 套传统（`tradition`）、6 类意图（`intent`）与 8 种输入形态（`input_mode`），只计算确定性结构化事实而不做解读。应根据用户实际提供的输入形态（如缺生时的 `birth_date_only`、无需生辰的 `event_clock`/`explicit_casting`/`spatial`/`questionnaire`/`reference_lookup`）与问题领域路由，**不因习惯默认落入八字、紫微或西占**；工具目录与 `intent` / `tradition` / `family` / `input_mode` / `tier` 用于发现能力，不预设固定主题的调用组合。

概念问题不收个人资料，已有结果解释优先复用原 run。个人咨询先识别对象、主题、任务和实际时间范围；“算一下”“哪一年”本身不是起卦请求。单主题多体系不自动扩成人生报告。计算交给引擎，传统来源、分歧与现实建议分别说明。

需要核对具体方法的读取细节或来源时，按需查[结果解读参考](docs/interpretation/README.md)，不把整套参考设为每轮必读流程。

## 调用与交付

- 使用当前聊天已确认资料。独立咨询不查仓库、历史或记忆；明确要求沿用历史资料时再核对。
- 计算前检查[硬边界](docs/interpretation/shared/safety-boundaries.md)：不提供生死寿命、灾祸断言、临床诊断治疗或医疗择时。未知出生时刻不能猜，也不套默认值或示例；明确不知出生时辰时，对支持三柱模式的工具（`bazi_overview`、`bazi_birth_chart`、`bazi_timing`、`liuren_yearly_timing`）显式传入 `birth_time_unknown=true`（不传 `birth_hour`），其余无法缺省时辰的排盘不强行补齐；必要缺项简短追问，明确不知道后停止追问同项，交付已有可答部分。
- MCP 已连接且定义清楚时直接调用。只在工具或参数不清楚时按名称取得定义（`discover_tools(tool=...)` 或批量 `discover_tools(tools=[...], detail="brief")`，仅在需要完整输出 Schema 时传 `detail="full"` 与 `include_output_schema=True`）；`discover` 默认返回二维 `by_intent`（`intent` → `tradition` → 工具名）、`counts`/`families`/`traditions`/`input_modes` 计数与 `tradition_profiles`（各传统纯计算能力与实际支持的 `input_modes` 摘要），支持 `intent`/`tradition`/`family`/`input_mode`（`birth_timed`、`birth_date_only`、`pair_birth`、`event_clock`、`explicit_casting`、`spatial`、`questionnaire`、`reference_lookup`）/`tier`（`primary` 主入口 / `specialized` 专题细分）/`q`（支持多词分词与按权重、全词命中及 `primary` 优先排序）筛选；带过滤的 `detail="brief"` 返回全部工具自有可选参数（无 `(+N)` 折叠）、`input_profiles`、`window` 窗口上限、完整 `omit_views`/`evidence_views` 导航与结构化 `output_shape`；多工具 `detail="full"` 将重复入参属性提升至顶层 `shared_input_properties`（`$ref`）。本地无连接时可用 CLI（`fatebridge discover --intent ... --input-mode ... --tier primary` 或 `fatebridge discover <tool...> --detail brief`，默认输出紧凑单行 JSON，加 `--pretty` 缩进输出）。多工具或多主体共享出生/问事上下文资料时优先用 `run_batch`（REST `POST /api/batch`，CLI `fatebridge batch --request-file ...`）通过 `subjects` 与 `context`（问事时刻与地点自动透传至 `return_*`，除非 `call.arguments` 显式覆盖）一次串联执行，重复子树自动提升至顶层 `shared`（`{"$ref": "#/shared/<key>"}`）。工具发现不是每轮必经步骤。
- `batch` 最小可运行 JSON 示例（所有字段键名与过滤枚举均为英文 `snake_case`，每条调用的业务参数须放入 `arguments`，时运/行运工具支持 `window_start`/`window_end` 区间扫描）：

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
  "context": {"year": 2026, "month": 10, "day": 12, "hour": 12, "timezone": "Asia/Shanghai", "place": "北京"},
  "calls": [
    {"id": "bazi", "tool": "bazi_overview", "subject": "p1", "fields": ["four_pillars", "day_master"]},
    {"id": "dasha", "tool": "vimshottari_dasha", "subject": "p1", "arguments": {"window_start": "2026-01-01", "window_end": "2027-12-31"}, "fields": ["vimshottari.current_major", "vimshottari.current_sub"]},
    {"id": "qimen", "tool": "qimen", "arguments": {"analysis_year": 2026, "analysis_month": 10, "analysis_day": 12, "analysis_hour": 12, "analysis_place": "北京"}, "include": ["hidden_stems"]},
    {"id": "minggua", "tool": "fengshui_minggua", "subject": "p1"}
  ]
}
```
- 离线核对常用合同见[按需合同索引](docs/contracts/README.md)，只读所选工具文件。以当前连接的实际 Schema 和公开范围为准，不因文件存在而调用隐藏工具。
- 默认交付返回核心层（`run_calculation`、`run_batch`、REST、CLI 与 Python API 一致），省略 `default_omit` / `omit_views` 声明的可选重型次级块，并将被省略的视图名记录在 `run_metadata.omitted_views`（未归组或局部省略路径记入 `run_metadata.omitted_fields`）。按需展开特定块时传 `include`（已发布的视图名或规范点号路径），需无损全量输出时传 `include=["*"]`；需要用严格点号路径投影替换返回载荷时传 `fields`。`include` 与 `fields` 互斥，各端严格校验路径与视图名，无效时报错并附 `constraints.available` 与 `suggestions`。
- 核对 `isError`、实际时区与时间粒度；按错误字段修正，仅 `retryable=true` 才重试。更正事实重建受影响输入；解释未变结果无需重算，需要固定默认时钟或复现时传入 `as_of`。
- 风水工具的输入口径与图层结构见[家居风水参考](docs/fengshui.md)与[现场资料与口径](docs/interpretation/fengshui/consultation.md)。
