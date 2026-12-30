# Changelog

版本号由 `src/fatebridge/__init__.py::__version__` 定义。每个已发布版本都有对应的 Git 标签。

## [Unreleased]

## [0.2.0] - 2026-12-30

### 变更（破坏性）

- Python SDK、CLI、MCP 与 REST 四端默认输出面向人与 Agent 阅读的紧凑 Markdown 排盘单（`format="markdown"`），显式传入 `format="json"`（CLI `--format json`、REST `?format=json`）返回原始规范 JSON。
- MCP 在 `markdown` 模式下仅返回 `content` 文本并置空 `structured_content`，消除双倍载荷。
- 跨体系批量排盘默认提升唯一的命主与时间口径公共头，并折叠跨调用重复的结构块。
- 移除仅在 `fatebridge read` 使用的列式 JSON 编解码层（`columnar.py`）。

## [0.1.5] - 2026-12-28

### 新增

- 工具目录从 62 项扩展到 64 项，覆盖 13 个 family。CLI、Python SDK、REST 与 MCP 均可调用以下两项新工具。
  - `chinese_zodiac`（`POST /api/bazi/zodiac`）同时返回立春和农历新年两种换年口径的生肖。两者不一致时，`boundary_conflict` 为 `true`。
  - `sky_calendar`（`POST /api/astrology/sky-calendar`）按时间列出行星换座、顺逆行转换、月相、日月食和行星相位。单次查询最多覆盖 366 天，含起止日期。
- `western_progression` 与 `western_timing` 支持日换月三限法 `tertiary_progression`。`relationship_chart` 新增组合三限模式 `relative_mode="composite_tertiary"`，要求双方都有确切生时。

### 升级注意事项

- `western_progression` 的 `technique="secondary_progression"` 现在按日换年计算次限盘。需要分析日盘及年、月小限时，请改用 `technique="given_year"`。
- `birth_time_rectification` 在经度可用时默认按真太阳时校正，与八字和紫微命盘一致。沿用民用时请显式传入 `use_true_solar_time=false`。
- `fatebridge read` 使用位置参数选择批次中的调用，`--fields` 仅选择输出字段。例如 `fatebridge read result.json chart --fields status` 读取调用 `chart` 的状态。选中的记录全部失败时，命令退出码为 1。
- Streamable HTTP MCP 改为无状态传输，适用于多进程服务。客户端通过 POST 调用工具，服务端不再返回 `Mcp-Session-Id`，独立 GET 事件流请求返回 HTTP 405。

### 修复

- 批量调用在覆盖地点或时区时保留带偏移量的实际时刻。修复夏令时重复钟点、跨日和跳日的处理，以及生时窗口在交节分钟遗漏候选结果的问题。
- 八字、紫微及跨体系工具保留未知生时和区间内的差异，避免用中点替代确定时刻。高纬度无法确定宫位时，跨体系结果会标明受影响的体系。
- 修正金口诀与大六壬的立春换年边界、天象日历的朔望时刻、心理量表并列得分与样本不足时的状态，以及 CLI 回读同名字段时的选择范围。
- 未指定 `FATEBRIDGE_HOME` 时，若路径长度允许，在已校验的用户星历目录后追加项目的 `ephe/` 目录。人类图严格星历模式在周期查询中缺少数据时返回明确错误。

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
