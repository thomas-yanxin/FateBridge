# Changelog

版本唯一来源为 `src/fatebridge/__init__.py::__version__`。本页记录维护中的变更；具体计算范围与接口依赖见[算法覆盖矩阵](docs/reference/algorithm-coverage.md)。已发布代码的历史由 Git 标签保存。

## [Unreleased]

- **MCP 三工具面与渐进发现**：MCP 统一为 `discover_tools`、`run_calculation` 与 `run_batch` 三个工具（无 MCP 资源），与 REST `/api/tools`、CLI `fatebridge discover` 及 Python SDK `fatebridge.discover` 共用渐进发现策略——支持 `detail=brief|summary|full` 与 `tools`/`surface` 筛选，默认展开无损 `brief` 契约并可在指定 `tool`/`tools`/`family`/`q` 过滤时获取 `detail=full` 完整 JSON Schema（含结构化硬约束 `constraints` 与完整 `output_shape`/`evidence_views`）。
- **四端统一输出控制与批处理**：Python SDK（`discover`、`tools`、`run`、`batch`）、REST、MCP 与 CLI 共用 `application/execution.py` 统一执行管道，遵循**信息论无损三层模型**——默认核心层保留全部决策熵与唯一结构事实，各工具通过 `omit_views` 声明省略可选重型视图（记入 `run_metadata.omitted_views`）、通过 `include`（视图名、`"audit"`、点号路径或 `["*"]` 无损全量）与严格点号路径 `fields` 投影（无效路径返回 `unknown_projection_path` 并附 `constraints.available` 与 `suggestions`）按需展开、`run_batch` 多主体批处理（含 RFC 6901 合规 `shared` `$ref` 提升）以及 `as_of` 时钟冻结；移除旧版双模式输出切换、分段读取与结果持久化。
- **风水领域重构**：重构为 8 个结构化确定性工具（`fengshui_directions`、`fengshui_minggua`、`fengshui_bazhai`、`fengshui_jinsuo`、`fengshui_annual_stars`、`fengshui_monthly_stars`、`fengshui_xuankong_house_chart`、`fengshui_assess`），新增 WMM2025/IGRF-14 地磁参考、阳宅三要（门/主/灶）、金锁 24 山砂水、年/月/日/时四层紫白与十二节月界、中州玄空条件解读（正/副城门、零正、时令与主客）及四层叠加评估，不生成化煞处方或吉凶评分。
- **错误与契约强化**：统一三端错误包络，补全 `unknown_tool`、`unknown_projection_path`、`de441_archive_missing`、`ephemeris_source_inconsistent`、`fengshui_calculation_inconsistent`、`jyotish_calculation_inconsistent` 等诊断码，并新增 `FATEBRIDGE_STRICT_OUTPUT_VALIDATION`、`FATEBRIDGE_JPL_FILE`、`FATEBRIDGE_VSOP2013_MANIFEST`、`FATEBRIDGE_AA1996_MANIFEST` 等运行时控制。
- **文档体系重构**：按 Diátaxis 架构与单一信源原则重组根目录与 `docs/` 文档，同步删除过时咨询/交付文档与无效示例，补全可运行的 CLI/REST 示例与链接/计数自动校验。

## [0.1.1] - 2026-10-20

发布版本 `0.1.1`，提供共享领域计算的 REST、MCP 与 CLI 入口。

## [0.1.0] - 2026-10-19

首次正式发布，分发计算规则、知识数据、类型标记及 LICENSE／NOTICE。
