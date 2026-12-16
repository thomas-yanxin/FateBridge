# Changelog

版本唯一来源为 `src/fatebridge/__init__.py::__version__`。本页记录维护中的变更；已发布代码的历史由 Git 标签保存。

## [Unreleased]

- `western_progression` 的 `secondary_progression` 返回日换年次限盘。查询分析日盘及年、月小限时使用 `given_year`。

## [0.1.4] - 2026-12-08

- **输入契约统一与目录收敛（59 项能力）**：将 81 项目录工具进一步高内聚收敛为 59 项，覆盖 13 个 family 与 14 个体系：`bazi_timing`（`scope` 统一 6 粒度）、`meihua`、`liuren`、`fengshui_flying_stars`、`fengshui_school_analysis`、`western_return`、`hellenistic_timing`、`primary_directions`、`western_progression`、`western_event_chart`、`western_specialized_chart` 与 `western_lifespan_technique`；统一跨工具分析时刻 `analysis_datetime` 与 `year_boundary_policy`，并将批处理主体/地点映射抽离至 `application/subject_mapping.py`（支持 `{"$from": "<call_id>", "path": "..."}` 跨调用管道）。
- **逆向历法、原生农历与传统择吉**：新增 `lunar_to_solar` 与 `almanac_window`；在 `SubjectProfile` 与 `BirthDateShorthandMixin` 原生支持 `birth_calendar="lunar"` 与可选 `birth_is_leap_month`（闰月歧义明确报错拒绝猜填）。
- **全流派未知生时与 `birth_time_window` 区间评估**：将 `birth_time_unknown=True` 覆盖至 `bazi_birth_chart`、`bazi_timing`（含时柱推运）、`ziwei_birth_chart`、`ziwei_compatibility`、`relationship_chart`、`astrology_chart`、`vedic_chart`、`human_design` 与 `cross_tradition_timeline`，并统一本命与八字/紫微/西占/印占/人类图原生生时区间 `birth_time_window=["HH:MM", "HH:MM"]` 与生时校对 `birth_time_rectification`。
- **合盘对称补齐与跨流派时间轴**：新增印占八合 `vedic_compatibility`（Ashtakoota 0–36 分、Nadi/Bhakoot/Manglik 煞星与 Parihara 化解，支持未知生时）、紫微双人叠宫飞星 `ziwei_compatibility`、心理量表双人维度对比 `psychometrics_compare`，以及纯事实 UTC 跨流派时间轴对齐工具 `cross_tradition_timeline`。
- **MCP Streamable HTTP**：新增带 `ApiKeyAuthenticator` 鉴权对称的 MCP Streamable HTTP（`fatebridge-mcp --transport streamable-http` 及 REST `/mcp` 挂载）。
- **契约对称、鲁棒性与零损性能提升**：修复批处理子目录裁剪时 `SubjectProfile` 农历静默透传、未知生时跨午夜 DST 跳变崩溃与重复钟时 fold-1 丢弃、可选小时工具误报 `missing_birth_hour` 及 `suzhan`/`human_design` 批处理路由偏差；为 `BirthClockBase` 补齐 `birth_time` 简写，为合盘与 `canping`/`heluo`/`fengshui_minggua` 补齐原生 `birth_calendar="lunar"`；增强 `$from` 省略视图/局部上游提示与 `defaults` 校验；开启单工具 `output_shape` 内部公共子模式提取与 `almanac_window` 三组可按需展开的 `omit_views`；将 `@batch_cached` 扩展至 `build_natal_subject` 与 `build_ziwei_chart`，并以零精度损失的 Brent 求根与预计算宫位网格加速 `transit_chart` 区间扫描。
- **跨流派择日反查与黄历十年扫描（60 项能力）**：新增第 60 项公开工具 `date_window_search`（支持 `day`/`shichen`/`hour` 三档粒度与三阶段短路求值，联合过滤传统黄历干支/建除/二十八宿/农历、热带行星宫位/逆行/月相/相位/真 TT 空亡与印占 Panchanga/恒星宫位），并扩展 `almanac_window` 支持日柱/日干/日支/节气月支/二十八宿/农历月日反查与最长 3,660 天区间扫描。
- **印占坐标缺省零猜填与全系列 `birth_time_window` 扩展**：移除 `vedic_chart`、`vimshottari_dasha` 与 `vedic_compatibility` 的静默新德里默认经纬度兜底，无坐标时明确按地心历元分层标示 `location_source="omitted"` 与 `status="partial"`；将 `birth_time_window`（含 `person1_`/`person2_` 及 `inner_`/`outer_` 配对形式）完整覆盖至 5 项合盘工具与 6 项推运/对齐/定盘工具。
- **三式输出契约共享验证收敛**：新增零 `Any` 的 `core/contracts/_sanshi_validation.py` 收敛 `jinkou`、`liuren` 与 `sanshi` 契约中的重复递归树比对、十二宫行检验及布尔/干支前置规范化逻辑，删除无操作验证器并补充篡改拒绝单测。
- **跨流派画像/合盘桥接与契约瘦身（62 项能力）**：新增 `cross_tradition_profile` 与 `cross_tradition_compatibility`（将目录扩展至 62 项能力），拆分统一主体与地点时钟模型（`application/subject_models.py`、`application/location_clock.py`），补充类型化认识论边界（`epistemic_class`、`coverage`、`conflicts`）并彻底清理历史兼容层、死代码与装饰性字段；强化 Swiss Ephemeris 并发锁、Python 3.10 UTC `Z` 后缀解析兼容、Agent 渐进发现与中英双语 README。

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
