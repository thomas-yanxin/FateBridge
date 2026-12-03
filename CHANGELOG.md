# Changelog

版本唯一来源为 `src/fatebridge/__init__.py::__version__`。本页记录维护中的变更；具体计算范围与接口依赖见[算法覆盖矩阵](docs/reference/algorithm-coverage.md)。已发布代码的历史由 Git 标签保存。

## [Unreleased]

## [0.1.3] - 2026-12-03

- **统一执行语义、交付投影与批处理强化**：统一四端单次调用与批处理错误边界、`include`/`fields` 无损联合投影、失败调用保留 `replay_overrides.seed`、CLI `--request-file` 一致性及批处理时钟与地点覆盖隔离。
- **发现与契约纯化**：强化多传统平等中立发现与无损 `brief` 展开、单一信源批处理契约及幽灵字段清理，进一步收敛输出为纯确定性结构化计算事实。
- **多领域精度与边界修复**：修复八字未知生时 23:00 换日边界与强弱工程权重分离、紫微 DST 与 2100 年历法边界、印占 Panchanga / 极地宫位 / 部分 Shadbala 与闰秒 `:60`、果老地点单一信源、卜卦三值判定、称骨/六壬/心理量表边界以及严格 ISO UTC 偏移解析（含 Python 3.10 基本格式偏移兼容）。
- **星历完整性与跨平台兼容**：强化 DE440/DE441/SPK 零 TOCTOU SHA-256 校验与符号链接拒绝，修复 Windows 二进制打开标志（`O_BINARY`）与测试跨平台兼容性。

## [0.1.2] - 2026-12-01

- **MCP 三工具面与渐进发现**：MCP 统一为 `discover_tools`、`run_calculation` 与 `run_batch` 三个工具（无 MCP 资源），与 REST `/api/tools`、CLI `fatebridge discover` 及 Python SDK `fatebridge.discover` 共用渐进发现策略——支持 `detail=brief|summary|full` 与 `tools`/`surface` 筛选，默认展开无损 `brief` 契约并可在指定 `tool`/`tools`/`family`/`q` 过滤时获取 `detail=full` 完整 JSON Schema（含结构化硬约束 `constraints` 与完整 `output_shape`/`evidence_views`）。
- **四端统一输出控制与批处理**：Python SDK（`discover`、`tools`、`run`、`batch`）、REST、MCP 与 CLI 共用 `application/execution.py` 统一执行管道，遵循**信息论无损三层模型**——默认核心层保留全部决策熵与唯一结构事实，各工具通过 `omit_views` 声明省略可选重型视图（记入 `run_metadata.omitted_views`）、通过 `include`（视图名、`"audit"`、点号路径或 `["*"]` 无损全量）与严格点号路径 `fields` 投影（无效路径返回 `unknown_projection_path` 并附 `constraints.available` 与 `suggestions`）按需展开、`run_batch` 多主体批处理（单批上限 `64` 条，支持 `batch --out`、`fatebridge read` 与 RFC 6901 合规 `shared` `$ref` 提升）以及 `as_of` 时钟冻结；移除旧版双模式输出切换、分段读取、结果持久化与向后兼容垫片。
- **泛心理与传统领域扩展与精度修正**：新增玛雅历（Dreamspell 13-Moon / 经典 GMT 584283）、西方生命灵数、星图地理（Astrocartography）以及荣格类型、亲密关系胜任力与九型人格等心理量表工具；重构风水领域为 8 个结构化确定性工具（含 WMM2025/IGRF-14 地磁参考、阳宅三要、金锁 24 山砂水、年/月/日/时四层紫白与中州玄空条件解读）；修复八字、紫微、宿曜、果老、印占、人类图、西洋占星与推运、三式（奇门/六壬/太乙/金口）及易经卜筮等多领域边界与计算问题。
- **高精星历分发与性能优化**：将可选高精度 DE440/DE441 星历数据移出源码包并托管至 GitHub Releases 按需获取，恢复缺失可选星历时的 O(1) 热路径缓存，并在行星返照扫描中引入 Lipschitz 自适应步长跳过。
- **错误、契约与文档体系强化**：统一三端错误包络与诊断码，新增 `FATEBRIDGE_STRICT_OUTPUT_VALIDATION` 等运行时控制；按 Diátaxis 架构与单一信源原则重组文档体系并接入本地与 CI 同构全量质量门禁。

## [0.1.1] - 2026-10-20

发布版本 `0.1.1`，提供共享领域计算的 REST、MCP 与 CLI 入口。

## [0.1.0] - 2026-10-19

首次正式发布，分发计算规则、知识数据、类型标记及 LICENSE／NOTICE。
