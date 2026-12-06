# FateBridge 开发指南（精简版）

[工程规范](../../AGENTS.md)

## 新增或修改计算工具（Playbook A）

1. **核心计算（`core/` 或 `analysis/`）**：在 `src/fatebridge/core/<domain>/` 实现纯确定性计算逻辑。
2. **领域编排（`services/`）**：在 `src/fatebridge/services/<domain>.py` 编排结构化业务返回。
3. **请求与输出契约（`core/requests/` 与 `core/contracts/`）**：输出模型继承 `ProjectedOutput` / `PartialOutput`；学术/规则溯源字段用 `AUDIT_FACT` / `audit_field(...)` / `AuditOutput` 声明（自动归入 `include=["audit"]`，切勿写入 `omit_views`）。
4. **工具目录（`services/catalog/`）**：追加 `ToolSpec`，声明 `request_model_loader`、`output_model_loader`、`intent`、`tradition`、`input_modes` 与重型次级块 `omit_views`。
5. **三端夹具与测试**：在 `tests/fixtures/surface_payloads.py` 与 `src/fatebridge/data/agent_examples.json` 补充代表请求，编写领域及四端契约测试。

## 修改传输层、批处理与交付（Playbook B）

| 模块 | 职责 |
| --- | --- |
| `src/fatebridge/transports/rest.py` | FastAPI 路由注册、鉴权、查询参数（`include` / `fields` / `as_of`）与异常映射 |
| `src/fatebridge/mcp_server.py` | FastMCP 三工具入口（`discover_tools`、`run_calculation`、`run_batch`） |
| `src/fatebridge/cli.py` | CLI 子命令、`discover`、`batch --request-file`、`--include` / `--fields` / `--as-of` |
| `src/fatebridge/__init__.py` | Python SDK 入口（`discover`、`tools`、`run`、`batch`） |
| `src/fatebridge/application/execution.py` & `run_metadata.py` | 统一执行与单遍 `run_metadata` |
| `src/fatebridge/application/response_delivery.py` & `projection.py` | `omit_views`、`audit`、`include`/`fields` 组合投影 |
| `src/fatebridge/application/batch.py` & `subject_mapping.py` & `batch_models.py` | 无状态批处理、对象/上下文映射、`$from` 引用与 `$ref` 提升 |

## CI 门禁

```bash
uv run --extra dev python -m pytest -q tests/quality/test_architecture_boundaries.py tests/quality/test_delivery_architecture_invariants.py
uv run --extra dev python scripts/run_ci_checks.py --full
```
