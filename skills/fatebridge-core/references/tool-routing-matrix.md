# FateBridge 全量 62 工具路由矩阵

本文档按 `intent` 与 `input_modes` 列出全部 62 项实时能力，便于在调用 `discover_tools(tool="<name>")` 前定位工具名与 `include` 按需视图。

## 1. 自我画像与本命盘 (`natal`)

| 工具 (`tool`) | 体系 (`tradition`) | 输入要求 (`input_modes`) | 批处理绑定 | 适用场景 | 核心 `include` 视图 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `cross_tradition_profile` | `reference` | `birth_timed`, `birth_date_only`, `questionnaire` | `subject` | 跨体系画像，支持八字、紫微、西占、印占、人类图、心理量表与生命事件 | `audit` |
| `bazi_birth_chart` | `bazi` | `birth_timed`, `birth_date_only` | `subject` | 八字命盘：四柱、十神、格局、调候、喜用神、神煞与大运概略 | `calendar_basis`, `analysis_calendar`, `patterns`, `strength_model`, `shensha`, `three_origins`, `timing_overview`, `structure_details` |
| `ziwei_birth_chart` | `ziwei` | `birth_timed`, `birth_date_only` | `subject` | 紫微斗数本命盘，支持三合、中州、全书与飞星流派及天地人三盘 | `palaces`, `flying_sihua`, `void_systems`, `calendar_basis` |
| `astrology_chart` | `western` | `birth_timed`, `birth_date_only` | `subject` | 西方占星本命盘，支持未知生时范围评估 | `houses`, `dignity`, `classical_details`, `aspect_evidence`, `minor_aspects`, `fixed_stars`, `planetary_hours`, `apparent_model_positions` |
| `western_specialized_chart` | `western` | `birth_timed` | `subject` | 西占专题盘：`hellenistic`、`hamburg_midpoint`、`harmonic`、`thirteen_sector` | `houses_and_aspects`, `classical_summary`, `classical_details`, `hamburg_planets`, `midpoints`, `midpoint_axes`, `dials`, `birth_time_sensitivity` |
| `human_design` | `human_design` | `birth_timed`, `birth_date_only`, `pair_birth` | `subject` 或 `subjects(1-2)` | 人类图：类型、内在权威、人生角色、通道、中心与双人合盘 | `activations`, `depth_evidence`, `bodygraph_details`, `design_and_time`, `birth_time_sensitivity`, `cycle_context`, `transit_activations`, `composite_bodygraph` |
| `mayan_calendar` | `mayan` | `birth_date_only`, `pair_birth` | `subject` 或 `subjects(1-2)` | 玛雅历（Dreamspell 13 月亮历与古典长历法）：Kin、图腾、调性、波符与合盘 | `destiny_cycle` |
| `numerology` | `numerology` | `birth_date_only`, `pair_birth` | `subject` 或 `subjects(1-2)` | 生命灵数与生命密码：主命数、天赋数、九宫连线、五层倒三角、流年与合盘 | `letter_breakdown`, `lifespan_cycles` |
| `vedic_chart` | `vedic` | `birth_timed`, `birth_date_only` | `subject` | 印度吠陀整宫与十六分盘（D9、D10、Nakshatra 月宿、Yoga 与 Ashtakavarga） | `d9`, `d10`, `divisions`, `houses`, `strengths`, `ashtakavarga`, `nakshatras`, `bhava_chalit`, `profile` |
| `guolao_chart` | `guolao` | `birth_timed` | `subject` | 七政四余果老研究盘：赤经 28 宿、宫度主、十干化曜与洞微大限 | `dongwei`, `reference_chart`, `palaces_and_mansions`, `body_coordinates`, `timing_details`, `derivation_basis` |
| `canping` | `yijing` | `birth_timed` | `subject` | 邵子参评数，须明确性别 | `periods`, `annual_series`, `timing_policy`, `classical_texts` |
| `heluo` | `yijing` | `birth_timed` | `subject` | 河洛理数，须明确性别，包含先后天卦、元堂、大限与流年卦序 | `periods`, `annual_timeline`, `najia`, `body_relations`, `calendar_basis`, `classical_texts` |
| `birth_time_rectification` | `reference` | `birth_date_only` | `subject` | 未知或模糊生时的跨流派生时校对，按 12 时辰差分与大事应期命中 | `candidates`, `event_hits` |

## 2. 亲密关系与双人合盘 (`compatibility`)

| 工具 (`tool`) | 体系 (`tradition`) | 输入要求 (`input_modes`) | 批处理绑定 | 适用场景 | 核心 `include` 视图 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `cross_tradition_compatibility` | `reference` | `pair_birth`, `birth_date_only`, `questionnaire` | `subjects(2)` | 跨流派双人关系桥接，组合八字、紫微、西占、印占、宿曜与心理对比 | `audit` |
| `relationship_chart` | `western` | `pair_birth`, `birth_date_only` | `subjects(2)` | 西占合盘：`compare`、`composite`、`influence`、`timespace`、`marks` | `party_charts`, `influence_charts`, `directional_synastry_groups`, `midpoints`, `antiscia`, `composite_aspects`, `chart_details`, `marks_details` |
| `sukuyo_compatibility` | `sukuyo` | `pair_birth`, `birth_date_only` | `subjects(2)` | 宿曜二十七宿双向关系，按农历月日计算，不依赖出生时辰 | `calendar`, `palace_reference` |
| `bazi_compatibility` | `bazi` | `pair_birth`, `birth_date_only` | `subjects(2)` | 双人八字合盘，支持未知生时三柱合盘、双向十神、喜用互补与跨盘冲合 | `calendar_basis`, `natal_details`, `directional_punishments`, `directional_ten_gods` |
| `ziwei_compatibility` | `ziwei` | `pair_birth`, `birth_date_only` | `subjects(2)` | 紫微双人合盘：命宫与夫妻宫双向飞星四化互入及宫位重叠 | `branch_palace_overlay` |
| `vedic_compatibility` | `vedic` | `pair_birth`, `birth_date_only` | `subjects(2)` | 印度占星八合（Ashtakoota 0 至 36 分）、古典煞星与化解，支持未知生时 | `audit` |
| `psychometrics_compare` | `psychometrics` | `questionnaire` | `subjects(2)` | 心理测量双人维度对比，覆盖大五、荣格 16 型、恋爱能力与九型 | `audit` |

`human_design`、`mayan_calendar` 和 `numerology` 也支持双人合盘模式（`subjects(1-2)`）。

## 3. 阶段运势、推运与时间窗口 (`timing`)

| 工具 (`tool`) | 体系 (`tradition`) | 输入要求 (`input_modes`) | 批处理绑定 | 适用场景 | 核心 `include` 视图 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `cross_tradition_timeline` | `reference` | `birth_timed`, `birth_date_only` | `subject` | 跨流派时间轴对齐，最大 10 年窗，需同时传 `window_start` 与 `window_end` | `audit` |
| `bazi_timing` | `bazi` | `birth_timed`, `birth_date_only` | `subject` | 八字时运：`comprehensive`、`luck_cycles`、`yearly`、`monthly`、`daily`、`hourly` | `interactions`, `element_effects`, `layer_details`, `birth_time_sensitivity`, `dayun_boundary_ranges`, `calendar_basis`, `analysis_calendar` |
| `ziwei_timing` | `ziwei` | `birth_timed`, `birth_date_only` | `subject` | 紫微运限：大限、童限、小限、流年、流月、流日、流时与流年斗君 | `palace_map`, `flowing_stars`, `mutagen_links`, `scope_details`, `calendar_basis`, `yearly_list`, `monthly_list`, `decadal_list` |
| `western_timing` | `western` | `birth_timed` | `subject` | 西占时运聚合：返照、行运、太阳弧、次限、小限、法达与主限 | `natal_reference`, `solar_return_detail`, `lunar_return`, `given_year`, `secondary_progression`, `solar_arc`, `primary_directions`, `zodiacal_releasing`, `decennials`, `firdaria_timeline`, `transit_reference` |
| `transit_chart` | `western` | `birth_timed`, `birth_date_only` | `subject` | 西占行运盘，超过 366 天至 5 年仅限外行星 `jupiter` 到 `pluto` | `transit_reference`, `natal_reference` |
| `western_return` | `western` | `birth_timed` | `subject` | 西占返照：`return_type='solar'`、`'lunar'` 或 `'planetary'` | `natal_reference` |
| `western_progression` | `western` | `birth_timed` | `subject` | 西占推进法：`solar_arc`（太阳弧）或 `secondary_progression`（次限） | `natal_reference` |
| `hellenistic_timing` | `western` | `birth_timed` | `subject` | 古典希腊分期：`profection`、`zodiacal_releasing`、`firdaria`、`decennials` | `timeline`, `sublevels`, `level_1_timeline`, `level_2_timeline`, `level_3_timeline`, `level_4_timeline`, `peak_signs`, `natal_reference` |
| `primary_directions` | `western` | `birth_timed` | `subject` | 西占主限推进：`mode='table'`（事件表）或 `mode='chart'`（推进盘） | `timeline`, `windows`, `bounds_overlay`, `coordinates`, `significators`, `natal_reference` |
| `western_lifespan_technique` | `western` | `birth_timed` | `subject` | 西占全生命周期推运，支持行星年龄、三分主星、Huber 年龄点等 12 类技法 | `natal_reference`, `phase_ingresses`, `subperiods`, `activations`, `positions`, `points`, `aspects`, `parallels` |
| `vimshottari_dasha` | `vedic` | `birth_timed`, `birth_date_only` | `subject` | 印占 Vimshottari 大运分期，含 Yogini、Ashtottari 与 Chara 视图 | `timeline`, `subdivisions`, `birth_time_sensitivity`, `yogini`, `ashtottari`, `chara` |
| `solar_term_timeline` | `bazi` | `birth_timed` | `subject` | 结合个人命盘的 24 节气交节时间轴分析 | `calendar_basis`, `solar_terms`, `timeline_details`, `analysis_clock` |
| `almanac_window` | `reference` | `reference_lookup` | `none` | 传统黄历与择日区间扫描，包含建除、28 宿、冲煞与日飞星 | `flying_star_grid`, `pillar_details`, `jie_transition_details` |
| `date_window_search` | `reference` | `reference_lookup` | `none` | 跨流派日期反查，组合黄历干支、西占行星相位逆行月相与印占 Panchanga | `audit` |

## 4. 具体事件占卜与起卦 (`event_divination`)

| 工具 (`tool`) | 体系 (`tradition`) | 输入要求 (`input_modes`) | 批处理绑定 | 适用场景 | 核心 `include` 视图 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `liuyao` | `yijing` | `event_clock`, `explicit_casting` | `none` | 六爻纳甲，支持铜钱、显式卦码或时间起卦，可指定用神与日级应期候选 | `line_diagnostics`, `timing_candidates`, `classical_and_calendar` |
| `meihua` | `yijing` | `event_clock`, `explicit_casting` | `none` | 梅花易数，支持时刻起卦或物数、声音、笔画、已有卦码起卦 | `classical`, `line_oracles`, `calendar_basis` |
| `astrology_dice` | `western` | `explicit_casting` | `none` | 占星骰解读，输入已掷出的 `planet`、`sign` 与 `house` | `astronomical_context`, `dice_diagram` |
| `western_event_chart` | `western` | `event_clock` | `none` | 西占事件与世俗盘：`horary`、`election`、`mundane_ingress` | `planets`, `significators_details`, `perfection_and_lunar`, `radicality_details`, `chart_almuten`, `lunar_motion`, `marriage_significators`, `clock_and_basis`, `backend_convention` |
| `qimen` | `sanshi` | `event_clock`, `spatial` | `none` | 奇门遁甲排盘，计算九宫、八门、九星、八神、三奇六仪与格局 | `hidden_stems`, `assessment`, `palace_details`, `calendar_basis` |
| `liuren` | `sanshi` | `event_clock`, `birth_timed`, `birth_date_only` | `subject` | 大六壬：`mode='chart'`（四课三传天将）或 `mode='yearly_timing'`（行年课） | `board`, `relations`, `calendar_basis` |
| `jinkou` | `sanshi` | `event_clock` | `subject` | 金口诀：四位、五动三动与六十四课钤 | `interactions`, `patterns`, `natal_courses`, `calendar_basis` |
| `taiyi` | `sanshi` | `event_clock` | `none` | 太乙神数：年、月、日、时四计 | `gates_and_patterns`, `cycles`, `solar_anchors`, `calendar_basis` |
| `sanshi_combined_chart` | `sanshi` | `event_clock` | `none` | 三式合参，并列排太乙、六壬与奇门，不作联合吉凶投票 | `qimen_board`, `liuren_board`, `taiyi_gates`, `taiyi_palace_marks`, `synthesis_details` |
| `suzhan` | `sukuyo` | `birth_date_only`, `event_clock` | `subject(date_clock)` | 宿占，按日期定 27 宿、七曜与 T1299 事项条文 | `diagram`, `astronomy`, `activity_and_doctrines`, `calendar_basis` |
| `four_gua_combination` | `yijing` | `explicit_casting` | `none` | 统摄四卦组合，按明确给定的太阴、太阳、少阳与少阴组合 | `audit` |

## 5. 城市发展与居住空间 (`spatial`)

| 工具 (`tool`) | 体系 (`tradition`) | 输入要求 (`input_modes`) | 批处理绑定 | 适用场景 | 核心 `include` 视图 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `astrocartography` | `western` | `birth_timed`, `spatial` | `subject` | 幸运地图：行星线、Parans 纬度交点、Local Space 方位及目标城市重置盘 | `line_samples`, `parans`, `local_space`, `body_line_proximities`, `relocated_details`, `zodiacal_comparison` |
| `fengshui_minggua` | `fengshui` | `birth_date_only`, `spatial` | `subject` | 个人命卦及东四、西四八方关系，不依赖出生时辰 | `time_context` |
| `fengshui_directions` | `fengshui` | `spatial`, `reference_lookup` | `none` | 后天八卦方位、空亡兼向细分与 WMM2025/IGRF-14 磁偏角换算 | `audit` |
| `fengshui_school_analysis` | `fengshui` | `spatial` | `subject` 或 `subjects(1+)` | 阳宅单派分析：`school='bazhai'`（八宅）或 `school='jinsuo'`（金锁玉关） | `house_details`, `occupant_sectors`, `twenty_four_mountains` |
| `fengshui_flying_stars` | `fengshui` | `spatial`, `event_clock` | `none` | 九宫飞星与玄空：`annual`、`monthly` 或 `house_chart` | `annual_stars_details`, `monthly_stars_details`, `daily_hourly_palaces`, `natal_candidates`, `natal_patterns`, `natal_interpretation` |
| `fengshui_assess` | `fengshui` | `spatial` | `subject` 或 `subjects(1+)` | 家居风水多层合参，叠合八宅、金锁、玄空及流年流月飞星 | `layout_details`, `bazhai_details`, `jinsuo_details`, `annual_stars_details`, `monthly_stars_details`, `natal_candidates`, `natal_patterns`, `natal_interpretation` |

## 6. 科学心理测量量表 (`psychometrics`)

| 工具 (`tool`) | 体系 (`tradition`) | 输入要求 (`input_modes`) | 批处理绑定 | 适用场景 | 核心 `include` 视图 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `jungian_type` | `psychometrics` | `questionnaire` | `subject(psychometrics:jungian_type)` | 荣格心理类型 32 题双极量表，含四维连续分、16 型与 Grant 八维认知功能栈 | `engineering_indices`, `item_breakdown` |
| `ipip_big_five` | `psychometrics` | `questionnaire` | `subject(psychometrics:ipip_big_five)` | IPIP 50 题大五人格量表，覆盖开放性、尽责性、外向性、宜人性与情绪稳定性 | `item_breakdown` |
| `romantic_competence` | `psychometrics` | `questionnaire` | `subject(psychometrics:romantic_competence)` | 恋爱能力 30 题五维量表，含依恋安全、亲密开放、沟通修复、共情协调、边界自主与依恋象限 | `engineering_indices`, `item_breakdown` |
| `enneagram` | `psychometrics` | `questionnaire` | `subject(psychometrics:enneagram)` | 九型人格 45 题量表，含九型原始均值、侧翼、三元组与动态箭头 | `tie_candidates`, `item_breakdown` |

双人量表对比工具 `psychometrics_compare` 列在第 2 节 `compatibility` 中。

## 7. 基础查表与历法工具 (`reference`)

| 工具 (`tool`) | 体系 (`tradition`) | 输入要求 (`input_modes`) | 批处理绑定 | 适用场景 | 核心 `include` 视图 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `place_lookup` | `reference` | `reference_lookup` | `none` | 查询内置 9,935 个地名经纬度、时区与行政层级，消除同名地名歧义 | `audit` |
| `lunar_to_solar` | `reference` | `reference_lookup` | `none` | 农历转公历（1899 至 2100 年），未指明闰月且存在闰月时返回双候选 | `audit` |
| `lunar_calendar_time` | `reference` | `reference_lookup`, `event_clock` | `none` | 公历时刻转农历、节气与干支上下文 | `calendar_basis`, `meihua` |
| `solar_terms_for_year` | `reference` | `reference_lookup`, `event_clock` | `none` | 查询指定年份精确 24 节气时刻表 | `audit` |
| `bazi_source_comparison` | `bazi` | `reference_lookup` | `none` | 按字面四柱核对《三命通会》等原典编释差异，不反推生日 | `audit` |
| `ziwei_rules` | `ziwei` | `reference_lookup` | `none` | 紫微规则查表，按年干与流派查四化与古典格局目录 | `named_patterns` |
| `gua_lookup` | `yijing` | `reference_lookup` | `none` | 卦象查询，按八卦或六十四卦名、卦码批量查结构与《周易》经文 | `audit` |
