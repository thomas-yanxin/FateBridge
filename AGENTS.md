# FateBridge 工作方式

FateBridge 是面向 Agent 的泛心理领域统一计算引擎，只产出干净、紧凑、确定性的结构化计算事实（符号与关系、权重与计数、星历坐标与相位、量表维度得分）。消费结果的大模型 Agent 依据实际返回事实，结合用户问题与上下文生成解释与建议。

- **纯计算、零越界**：引擎零 LLM 依赖，默认输出禁止散文 `summary`、编辑化吉凶判词（如 `auspiciousness`、`traditional_assessment`、`strategy`、`topic_reading`、`interpretations`）与启发式评分，古籍原文/口诀须门控在 `classical_texts` 等按需视图；未知事实与流派分歧如实分层呈现，不把未知当否定、不合并分歧为单一总分。
- **多传统平等中立**：跨 14 套传统与心理量表平等组织能力，发现层 `q` 仅做技术/传统同义词与结构化维度（`tradition`/`intent`/`input_mode`）召回，禁止对自然生活问题做硬编码话题排序，禁止体系间自我降权或跨体系拉踩。
- **四端同源与无损低预算**：REST、MCP、CLI 与 Python SDK 共享同一目录、执行与交付契约；严格控制默认发现与单工具响应预算，`brief` 零盲猜不隐藏参数或枚举，绝不静默截断或降级。

## 1. 调用 FateBridge

完整闭环、四端参数映射与错误恢复矩阵见[Agent 快速上手](docs/agent/quickstart.md)和[Agent 协议规范](docs/agent/protocol.md)。

1. **发现（Discover）**：覆盖 14 套传统（`tradition`）、6 类意图（`intent`）与 8 种输入形态（`input_mode`）。MCP 已连接且定义清楚时直接调用；仅在参数不明时用 `discover_tools`（按名称/过滤条件检索，`q` 支持体系与技术同义词如「八字」「紫微」「西占」「印占」「命盘」「合盘」「推运」按技术/传统别名召回；指定 `tool` 或 `tools` 统一返回 `{"matched_count", "detail", "tools": [...], "unknown_tools"?}` 列表包络，混入部分无效名称时不拖垮有效工具而在 `unknown_tools` 报告，省略 `detail` 时默认返回无损 `brief`：含带类型/枚举/默认值的 `shared_profiles`、差异字段显式外露、`<=64` 项内联枚举与 `list[enum]`、递归展开的 `input_models`/`shared_input_models`、`window` 条件徽章、保留完整键名无截断的 `output_shape` 及 `shared_output_shapes` 与含精确路径的 `evidence_views`；需要完整 JSON Schema 时传 `detail="full"`；查批处理契约传 `tool="batch"`），本地无连接可用 `fatebridge discover`（加 `--pretty` 缩进；查批处理契约用 `fatebridge discover batch` 或 `fatebridge batch --schema`；查版本用 `fatebridge --version` / `-V`）。以实时四端发现接口为唯一信源。
2. **调用（Call）**：未知出生时刻不能猜或填默认/示例；支持三柱模式的工具（`bazi_overview`、`bazi_birth_chart`、`bazi_timing`、`bazi_monthly_timing`、`liuren_yearly_timing`）在明确不知时辰时显式传 `birth_time_unknown=true`（不传 `birth_hour`、`birth_minute`、`birth_second`），`bazi_compatibility` 支持单方或双方传 `person1_birth_time_unknown=true` / `person2_birth_time_unknown=true`（不传对应 `birth_hour`、`birth_minute`、`birth_second`），无法缺省时辰的排盘不强行补齐；注意默认 `day_rollover_at_23` 口径下未知时辰同一公历日存在 23:00 换日边界，`coverage` 会将其纳入 `boundary_sensitive_pillars` 并给出 `day_pillar_candidates` 与提示（不再误归 `known_pillars`）。多工具/多主体共享资料优先用 `run_batch`（REST `POST /api/batch`、CLI `fatebridge batch --request-file`，单批最多 `64` 条），支持单主体 `"subject": "p1"`、双主体/多主体 `"subjects": ["p1", "p2"]`、`context`（`analysis_*` 地点与时刻自动透传至分析、事件与返照类工具）、`window_start`/`window_end`（如 `bazi_monthly_timing` `<=36m`，附 `timeline_sampling` 取样口径与月内 `intra_month_transitions` 跨运/跨年提示；`transit_chart` 默认 `<=366d`、`outer-only` `transit_bodies` 可达 5 年，范围扫描默认扫描 9 颗非月天体、需含月亮时传 `transit_bodies` 包含 `'moon'` 并显式声明 `scanned_bodies`，不传 `max_hits` 时不做静默 100 条截断；`ziwei_timing` 通过 `omit_views` + `include`/`fields` 与时间窗口按需展开 `decadal_list`/`yearly_list`/`monthly_list`）及结果 `shared` `$ref` 无损提升；CLI 大批次可用 `fatebridge batch --out <PATH>`（直接落盘 100% 自包含、无 `#/shared/$ref` 的完整 JSON 并向 stdout 输出紧凑索引清单）及 `fatebridge read <FILE> [call_id ...] [--fields ...]`（自动解引用 `$ref`、按调用或字段投影并用双射无损列式编码紧凑输出）；复现固定时钟传 `as_of`。风水口径与图层结构见[家居风水参考](docs/reference/domains/fengshui.md)。
3. **解读（Interpret）**：交付遵循**信息论无损三层模型**——默认核心层保留全部决策熵与唯一结构事实（无告警且无省略时不输出 `run_metadata`；星历降级时保留 `engine_is_approximate=true` 并同步返回 `run_metadata.ephemeris_model`；显式 `max_hits` 截断时附带 `hits_truncated` 告警、`aspect_events_total_count` 与 `aspect_events_truncated`/`aspects_truncated=true`，零静默截断；`guolao_chart` 在 `use_true_solar_time=true` 时保持物理瞬时星位并以 `apparent_solar_clock` 安命宫；`bazi_timing` 保留 `pillars_candidates` / `current_dayun_candidates` 在核心层，仅将零边际熵的原始探测轨迹折叠至 `birth_time_sensitivity` 视图）；可选重型轨迹块由各工具 `omit_views` 省略；学术溯源、工程依据与完整执行回执归入通用 `audit` 视图。被省略的视图名记入 `run_metadata.omitted_views`（未归组或局部省略路径记入 `omitted_fields`）。`include` 与 `fields` **可自由组合且严格无损**：`include` 增量展开领域视图名、`"audit"`、点号路径或 `["*"]` 无损全量；`fields` 支持直接传入声明视图名、`*` 通配与点号路径，也可与 `include` 联用作为最终白名单投影（保留 `hits_truncated`/`ephemeris_model`/`replay_overrides` 等可操作信号，无告警且未显式投影 `run_metadata` 时省略之；各端严格校验并附 `constraints.available` 与 `suggestions`）。`batch` 响应包络为 `{status, succeeded, failed, results[].{id, tool, ok, result|error}, shared?}`。
4. **恢复（Recover）**：核对 `isError`、实际时区与时间粒度；按 `error_code`、`issues[].code` 与 `constraints` 修正输入，仅 `retryable=true` 时重试。更正事实后重建受影响输入；解释未变结果无需重算。

最小可运行 `batch` JSON 示例（键名与枚举均为英文 `snake_case`，支持单主体 `"subject"` 与双主体 `"subjects"`，工具业务参数放入 `arguments`）：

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

## 2. 开发与维护 FateBridge

开发、安装、排错、审查和验收遵循工程流程，详细步骤与命令索引见[开发指南](docs/developer/development-guide.md)。

### 工程与契约

- 变更前检查实际代码、共享契约、相关测试和 Git 状态，保留无关改动。1.0 发布前不保留向后兼容：直接删除过时接口、字段和实现，同步更新调用方、测试和文档，不为旧行为编写迁移脚本、兼容别名或回退分支。
- **单一执行语义与单一事实归属（SSOT）**：每条计算规则由一个领域组件负责；四端单次调用与批处理子调用统一经 `CallControls` 与 `run_tool` 单一执行和错误边界。跨切面事实（`ToolSpec.output_model_loader`、单遍 `run_metadata`、`AUDIT_FACT`/`AuditOutput`、星历降级策略、请求 profile/枚举、宫位制表）只在一处声明并自动派生，禁止影子表、平行执行循环或事后抓取器；彻底清理死开关、单值 `Literal` 零选择参数、回显/旧别名字段与厂商特定环境变量（如 `CODEX_*`）。变更后分别验证算法结果和四端一致性，验收时区分本地协议、真实模型行为与部署结果。
- **契约命名与分层边界**：所有公开输入/输出静态键名与枚举严格采用英文 `snake_case`、零 CJK 键名、扁平单一职责包络与统一实体表示；`core/`、`analysis/`、`utils/` 严禁反向导入 `application/`、`services/` 或传输层，`application/` 零领域硬编码。
- **严格边界、批处理隔离与安全完整**：民用时钟严格支持历史 UTC 偏移、秒级精度与闰秒 `60`，显式拒绝 DST 折叠歧义与春季跳空；批处理须保持调用顺序无关、地点覆盖原子重算经纬度/时区、未知生时不串味 `defaults`、同批重复调用保留独立 `run_id` 且缓存区分省略与显式参数；外置星历下载须先校验哈希（git blob / sha256）再原子替换，降级信号穿透 `fields` 投影；未设种子的失败调用亦保留 `replay_overrides.seed`；消除领域魔法常量，守住传输安全（CORS 包裹 401、CLI 退出码统一、支持禁用 `.env`）。
- 书目元数据按来源维护一份，领域服务与输出契约完整保留核验所需的规则轨迹、精度与缺项（学术/工程溯源字段在契约中通过 `AUDIT_FACT` / `audit_field` / `AuditOutput` 声明）；默认交付仅暴露干净确定性的核心层，调用方传入 `include=["audit"]`（或 `["*"]`）即可无损获取完整溯源与执行回执。
- 包管理统一使用 `uv`：`uv sync --extra dev` 准备源码环境，`uv run --extra dev` 运行命令，`uv add` / `uv remove` 变更依赖，`uv build` 构建。

### 代码审查

- 同一规则的状态、计算和测试围绕同一职责组织；仅在出现实际复用或需要隔离复杂边界时拆分函数或组件。跨领域复用真正共同的计算原语，不依赖另一个领域的内部实现；直接修正职责或依赖方向，不用临时分支、函数内导入或预留框架绕过设计问题。
- 外部输入在所属边界校验一次，随后传递有具体类型的领域值；参数、字段和返回值标明类型，名称写清业务含义与计量单位。未知输入可用 `object` 在入口收窄，避免 `Any`、强制转换以及重复检查已由契约保证的字段。
- 仅在需要恢复、清理或转换边界错误时捕获具体异常；计算失败应可见，不用示例值或伪造的成功结果兜底。为极低概率的竞态或安全边缘情况增加复杂度前，先说明具体失败方式、发生可能性和维护成本并取得用户认可。
- **不损精度的性能优化**：满足 CI 延迟预算须通过算法、缓存与数据结构优化（如保界割线法、批量节气查表、双指针扫描、惰性格式化、自适应步长），严禁以牺牲计算精度换取速度。
- **测试语义与命名**：永久测试通过公开输入与输出锁定已知回归、领域不变量与契约边界，按领域语义与不变量命名组织（不保留临时过程性命名如 `audit` 专项套件），不把内部数据布局固定成测试要求。

### 验证门禁

- 代码、契约与发布前检查入口统一维护在[开发指南 · 验证与质量门禁](docs/developer/development-guide.md#4-验证与质量门禁)——提交/推送前直接运行单一 CI 同构门禁 `uv run --extra dev python scripts/run_ci_checks.py --full`（自动隔离本机 `ephe/`，串行执行手动阶段 `pre-commit`、`mypy`、`check_docs.py` 与自包含测试集）。
- 文档或示例变更后须运行[开发指南 · 文档验证命令](docs/developer/development-guide.md#文档验证命令)（`scripts/check_docs.py`、文档完整性与计数测试与 `git diff --check`）。
