# FateBridge 开发指南

[文档中心](../README.md) · [贡献流程](../../CONTRIBUTING.md) · [架构说明](architecture.md) · [工程规范](../../AGENTS.md)

FateBridge 使用 Python `src` 布局，通过共享执行层和中央目录统一提供 REST、MCP、CLI 与 Python SDK 能力。开发与维护按 **1. 安装与环境准备 → 2. 复现与定位问题 → 3. 修改代码与契约 → 4. 验证与质量门禁 → 5. 文档维护与贡献发布** 的五步闭环推进。

## 1. 安装与环境准备

统一使用 [uv](https://docs.astral.sh/uv/) 管理依赖与虚拟环境，源码默认使用 `.python-version` 指定的 Python 3.12（CI 覆盖 3.10–3.13）：

```bash
git clone https://github.com/thomas-yanxin/FateBridge.git
cd FateBridge
uv sync --extra dev
uv run --extra dev fatebridge doctor
```

按需准备本地配置与 Git 提交前检查钩子：

```bash
cp -n .env.example .env
uv run --extra dev pre-commit install
```

变更依赖时使用 `uv add` / `uv remove`（开发依赖加 `--optional dev`）更新 `pyproject.toml`。需要外部星历数值参考时，按[星历安装说明](ephemeris.md)准备数据，或运行 `uv run --extra dev python -m scripts.astronomy.prepare_reference_kernel`。

本地启动 REST 或验证 MCP stdio 进程：

```bash
# 启动 REST API（仅本机监听）
API_HOST=127.0.0.1 uv run --extra dev fatebridge-api

# 启动 FastMCP stdio 进程或执行 stdio 探活
uv run --extra dev fatebridge-mcp
uv run --extra dev fatebridge doctor --mcp --family bazi
```

环境变量说明与 `.env` 加载优先级见[运行配置](configuration.md)，完整分层结构见[架构说明](architecture.md#分层职责)。

## 2. 复现与定位问题

遇到计算偏差、契约校验失败或运行时异常时，按以下 4 步构建可独立复现的最小用例：

1. **运行只读环境自检**：用 `uv run --extra dev fatebridge doctor --mcp` 确认解释器路径、包版本、`swisseph` 状态、星历目录与环境变量（如 `SE_EPHE_PATH`、`FATEBRIDGE_SOLAR_TERM_MODEL`、`FATEBRIDGE_MCP_FAMILIES`）。
2. **锁定调用时钟与随机种子**：若调用读取了隐式当前时钟或产生随机种子，默认响应的 `run_metadata` 会直接包含 `as_of` 与 `replay_overrides`（如随机器占的 `seed`）；需查看完整执行回执（`run_id`、`engine`、`generated_at`、`duration_ms`）与学术/星历依据时附加 `include=["audit"]`（CLI `--include audit`）。复现时显式传入相同的 `as_of` 与 `seed`（REST 查询参数 `?as_of=...`、CLI `--as-of ...`、MCP/SDK `as_of=...`），排除当前系统时钟差异。
3. **开启严格嵌套输出校验**：设置 `FATEBRIDGE_STRICT_OUTPUT_VALIDATION=1` 运行复现请求，使执行层对完整嵌套 `PartialOutput` / `ProjectedOutput` 契约与领域不变量执行全量核验，提前暴露隐藏的嵌套字段漂移：

```bash
FATEBRIDGE_STRICT_OUTPUT_VALIDATION=1 uv run --extra dev fatebridge bazi_birth_chart \
  --birth-year 1990 --birth-month 5 --birth-day 15 \
  --birth-hour 10 --birth-minute 30 --gender male \
  --birth-place 北京 --birth-timezone Asia/Shanghai
```

4. **隔离外部星历环境并固化最小测试**：涉及占星或节气边界时，在测试中使用 `tests/support/ephemeris_context.py`（如 `empty_ephemeris_path()`）屏蔽开发者本机 `~/.fatebridge/` 或环境变量污染，再用纯虚构输入固化最小 pytest 回归用例（切勿用当前生产输出直接生成期望值）。常见报错排查见[故障排除](troubleshooting.md)。

## 3. 修改代码与契约

### 设计与测试约束

编码与审查须遵循 [AGENTS.md 工程与代码审查原则](../../AGENTS.md)：

- **依赖方向与边界**：领域计算保持在 `core/` 与 `analysis/`，禁止反向导入 `application/` 或传输层；`tests/quality/test_architecture_boundaries.py` 静态校验模块导入方向与无环约束。
- **复用公共原语**：出生输入复用 `utils.birth_input.create_person_info`、`utils.solar_time.normalize_birth_time` 与 `utils.places.resolve_birth_place_context`；默认执行时钟读取 `core.execution_context.current_datetime`；Swiss Ephemeris 共享目录状态经 `core.ephemeris_runtime` 协调；书目元数据按来源维护一份。
- **不保留 1.0 前向后兼容**：直接删除过时接口、字段与旧实现，同步更新调用方、测试和文档，不为旧行为编写迁移脚本、兼容别名或回退分支。
- **输入边界与显式错误**：外部输入在所属边界校验一次后传递具名类型，避免 `Any` 与静默吞错；计算失败返回明确错误或抛出受控领域异常，不用示例值或伪造结果兜底。
- **测试原则**：测试从已安装的 `src` 包导入，依赖 `tests/support/` 中的共享夹具与独立权威参照，通过公开输入与输出锁定已知回归与可推导不变量，不将内部数据布局固定为测试要求。

### Playbook A：新增或修改计算工具

新增或调整业务工具时，按以下 8 步依次推进：

1. **核心计算（`core/` 或 `analysis/`）**：在 `src/fatebridge/core/<domain>/` 或 `src/fatebridge/analysis/` 实现纯确定性计算逻辑与规则追溯。
2. **领域编排（`services/`）**：在 `src/fatebridge/services/<domain>.py` 编排结构化业务返回、规则来源与方法说明。
3. **请求与输出契约（`core/requests/`、`core/contracts/` 与 `core/response_models.py`）**：在 `src/fatebridge/core/requests/` 定义或更新 Pydantic 请求模型；在 `src/fatebridge/core/contracts/` 声明输出模型（业务根继承 `core/contracts/base.py` 中的 `ProjectedOutput`，可投影嵌套对象继承 `PartialOutput`），并在 `src/fatebridge/core/response_models.py` 的 `_OUTPUT_MODEL_REFS` 注册映射。对于学术书目、规则版本、历法/星历工程依据等 Tier-2 审计字段或纯溯源子模型，在契约中直接使用 `AUDIT_FACT`、`audit_field(...)` 或继承 `AuditOutput` 声明一次即可——`core/public_output.py` 的 `schema_audit_paths` 与 `is_audit_entry` 会自动将其归入通用 `include=["audit"]` 视图并从默认核心层与 `output_shape` 中隐藏，**切勿在各目录 `omit_views` 中手写拷贝审计路径**。
4. **工具目录声明（`services/catalog/`）**：在 `src/fatebridge/services/catalog/` 追加或更新 `ToolSpec`（新领域须接入 `services/tool_catalog.py`），声明 `intent`、`tradition`、`input_modes`、`tier` 以及仅针对重型领域次级块的 `default_omit` / `omit_views`（不得新建名为 `"audit"` 的视图，也不得将已由契约声明的审计字段重复列入 `omit_views`；通用 `"audit"` 视图由 `application/examples.py` 自动挂接）。所有 CLI 工具均支持 `--request-file`；复杂嵌套输入可设 `cli_request_file=True`，在 `discover` 示例中优先提示文件传参。
5. **三端代表请求夹具（`tests/fixtures/surface_payloads.py`）**：为新增或变更字段的工具补充可独立执行的代表请求载荷，保证四端契约测试覆盖。
6. **领域回归与三端契约测试**：编写对应领域测试及 `tests/e2e/test_delivery_and_contracts.py`、`tests/integration/test_output_projection_contracts.py` 等端到端校验。
7. **参考文档同步**：同步更新 [API 参考](../reference/api-reference.md) 与 [算法覆盖矩阵](../reference/algorithm-coverage.md)（路由表、工具分组、family 与总计数），必要时更新对应领域参考文档。
8. **按需调用合同重建**：运行 `uv run --extra dev python scripts/build_codex_call_contracts.py` 生成更新 `docs/contracts/`，并用 `--check` 验证无漂移（严禁手改生成文件）。

### Playbook B：修改传输层、交付管道、发现与批处理

调整协议适配或公共编排行为时，直接修改对应共享组件并同步核验四端一致性：

| 模块 | 职责与改动注意 |
| --- | --- |
| `src/fatebridge/transports/rest.py` | FastAPI 路由自动注册、鉴权依赖、查询参数（`include` / `fields` / `as_of`）与异常映射 |
| `src/fatebridge/mcp_server.py` | FastMCP 三工具入口（`discover_tools`、`run_calculation`、`run_batch`）与参数 Schema 校验 |
| `src/fatebridge/cli.py` | CLI 子命令、`discover`、`batch --request-file`、`--include` / `--fields` / `--as-of` / `--pretty` 绑定 |
| `src/fatebridge/__init__.py` | Python SDK 懒加载公开入口（`discover`、`tools`、`run`、`batch`） |
| `src/fatebridge/application/execution.py` | 统一执行入口 `run_tool` / `execute_with_receipt`、`FATEBRIDGE_STRICT_OUTPUT_VALIDATION` 校验与 `run_metadata` |
| `src/fatebridge/core/contracts/base.py` & `core/public_output.py` | `AUDIT_FACT` / `audit_field` / `AuditOutput` 声明、`schema_audit_paths` 与 `is_audit_entry` Tier-2 审计分类 |
| `src/fatebridge/application/response_delivery.py` & `projection.py` | `default_omit` / `omit_views` 领域裁剪、通用 `audit` 视图裁剪、`run_metadata` 双模式精简、`include` 增量展开与严格点号路径 `fields` 投影 |
| `src/fatebridge/application/batch.py` | 无状态多主体批处理、`context` 透传 `analysis_*`、请求内缓存与 `$ref` 提升 |
| `src/fatebridge/application/discovery.py` | 二维 `by_intent` 索引、`input_mode` / `tier` / 多词 `q` 筛选、`detail` 级别与 `shared_input_properties` |

## 4. 验证与质量门禁

脚本按领域维护，通用构建与检验入口在 `scripts/` 顶层，见[脚本索引](../../scripts/README.md)；测试按领域和公共边界分组，见[测试索引](../../tests/README.md)。按改动范围选择起始验证命令：

| 改动范围 | 起始验证命令 |
| --- | --- |
| 单个领域算法或边界条件（如八字） | `uv run --extra dev python -m pytest -q tests/bazi/test_bazi_tools.py` |
| 请求模型、输出模型、默认值或三端交付 | `uv run --extra dev python -m pytest -q tests/e2e/test_delivery_and_contracts.py tests/integration/test_output_projection_contracts.py` |
| 传输层（REST / MCP / CLI）或批处理 / 时钟 | `uv run --extra dev python -m pytest -q tests/integration/test_cli.py tests/integration/test_batch_execution.py tests/e2e/test_batch_and_clock.py` |
| 能力发现、错误包络或运行时配置 | `uv run --extra dev python -m pytest -q tests/integration/test_capability_discovery.py tests/integration/test_runtime_and_errors.py tests/e2e/test_discovery_and_runtime.py` |
| 模块拆分、导入边界或输出卫生 | `uv run --extra dev python -m pytest -q tests/quality/test_architecture_boundaries.py tests/quality/test_output_hygiene.py tests/quality/test_delivery_architecture_invariants.py` |
| 文档、示例或按需调用合同 | `uv run --extra dev python -m pytest -q tests/quality/test_documentation_integrity.py tests/quality/test_doc_tool_counts.py tests/quality/test_codex_call_contracts.py` |

提交 PR 或推送前，用单一与 CI 同构的门禁入口完成全量校验（自动隔离本机 `ephe/` / `~/.fatebridge/`，串行运行手动阶段 `pre-commit`（含 `black`/`isort`/`mypy src/fatebridge/ scripts/`/`check_docs.py`/调用合同核验）与无外置星历自包含测试集）：

```bash
uv run --extra dev python scripts/run_ci_checks.py --full
```

如需在本地额外复现 CI 的 Python 3.10 最低依赖矩阵或仅运行单项工具：

```bash
uv run --python 3.10 --resolution lowest-direct --extra dev python scripts/run_ci_checks.py
uv run --extra dev pre-commit run --hook-stage manual --all-files --show-diff-on-failure
```

若本机已按[星历安装说明](ephemeris.md)准备好外部高精度星历（`.se1` / DE441 等），可额外运行带 `local_data` 标记的独立参考对照测试：

```bash
uv run --extra dev python -m pytest -q -m local_data tests/
```

## 5. 文档维护与贡献发布

### 文档写作与单一信源

- **Diátaxis 四象限与双闭环分工**：[文档中心](../README.md)按使用角色与文档类型组织——Agent 消费闭环（[Agent 速查卡](../agent/quickstart.md)、[消费协议](../agent/protocol.md)、[MCP 部署](../agent/mcp-deployment.md)、[核心概念](../agent/concepts.md)）、开发者维护闭环（[快速入门](getting-started.md)、[架构说明](architecture.md)、本开发指南、[运行配置](configuration.md)、[星历说明](ephemeris.md)、[故障排除](troubleshooting.md)）以及事实参考（[API 参考](../reference/api-reference.md)、[算法覆盖矩阵](../reference/algorithm-coverage.md)、[离线城市目录](../reference/place-catalog.md)、各领域专题与 `docs/contracts/`）。
- **单一信源（SSOT）**：同一协议约定、参数表、环境变量或错误恢复矩阵只在一个主文档中维护，其余文档通过 Markdown 链接引用，避免重复拷贝产生漂移；`docs/contracts/` 由脚本自动生成，严禁手改。
- **可运行示例与格式**：散文段落保持单行不折行；并列字段用表格，顺序操作用列表；示例 JSON（`examples/`、`docs/examples/`）与文档中的 `json` batch 代码块须能通过对应 Pydantic 模型校验与 `execute_batch` 执行，文档中的 CLI/REST 示例须与当前公开参数及 `fields` 路径一致。删除文件或修改标题前须全局搜索引用，确保零断链。

### 文档验证命令

修改文档、示例或工具契约后运行以下检查，确保零断链、计数准确、示例可执行且生成合同无漂移：

```bash
uv run --extra dev python scripts/check_docs.py
uv run --extra dev python -m pytest -q \
  tests/quality/test_documentation_integrity.py \
  tests/quality/test_doc_tool_counts.py \
  tests/quality/test_codex_call_contracts.py
uv run --extra dev python scripts/build_codex_call_contracts.py --check
git diff --check
```

`scripts/check_docs.py` 校验根目录文档、`docs/` 以及脚本与测试索引中的本地链接、标题锚点、代码围栏、JSON 代码块和示例 JSON 文件。`test_doc_tool_counts.py` 核对核心文档与实时中央目录的工具、路由、family 数量及全部公开路由覆盖。当工具参数或 `evidence_views` 变化时，先运行 `uv run --extra dev python scripts/build_codex_call_contracts.py` 更新 `docs/contracts/`，再以 `--check` 复核。

### 清理本地临时产物

```bash
uv run --extra dev python scripts/clean_repository.py
uv run --extra dev python scripts/clean_repository.py --apply
```

默认仅预览可再生成的构建缓存与临时产物，`--apply` 执行清理，不会删除虚拟环境、星历数据或 Git 跟踪文件。

### 构建与发布

版本唯一来源为 `src/fatebridge/__init__.py::__version__`。从干净工作区构建分发包前确认规则数据、随包星历、SQLite 地名索引、许可证与 `py.typed` 均已包含在 wheel 中：

```bash
uv build
uvx --from twine twine check dist/*
```

CI 在 push 与 PR 中运行多平台（Linux Python 3.10–3.13 与 Windows Python 3.12）自包含测试、静态检查（Black / isort / Mypy / 生成合同）及文档完整性检查；版本递增并推送到主分支且 CI 通过后，由发布工作流通过 PyPI Trusted Publishing 上传并创建 `v<version>` GitHub Release。若仅 GitHub Release 同步失败，可使用 `scripts/sync_github_release.py` 补建对应版本的发布页。完整 PR 提交、Issue 模板与 Fork 同步规范见[贡献指南](../../CONTRIBUTING.md)。
