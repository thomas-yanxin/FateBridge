# 所有主题共享的时间选择

时间贯穿事业、财务、关系、学习、家庭和人际；按本轮问题选择实际时间层。先按[咨询核心](consultation-core.md#任务路由与多视角)选本轮所需层，再调用，不默认全栈；调用前先遵守[硬边界](safety-boundaries.md)。

## 按时间任务选择

| 用户时间任务 | 八字候选 | 紫微候选 | 西占候选 | 其他独立时间体系候选 | 交付重点 |
| --- | --- | --- | --- | --- | --- |
| 长期特点 | 综合或主题专项 | 本命相关宫位 | 本命相关配置 | `guolao_chart`（七政四余本命与命度）、`human_design`（双时刻门线/通道/权威）、`heluo` / `canping`（命数定局） | 静态结构不外推事件日期 |
| 数年／人生阶段 | 大运与相邻阶段 | 大限 | 法达主运／分运；按需黄道释放、十年星限等 | `vimshottari_dasha`（Moon-nakshatra 大运/次运）、`guolao_chart`（洞微大限）、`heluo` / `canping`（大运分期） | 当前阶段、实际边界与主题联系 |
| 某年 | 大运背景＋流年／专项已有时机 | 大限＋流年 | 法达背景、年小限；按问题返照／推运 | `vimshottari_dasha`（目标年区间）、`liuren_yearly_timing`（虚岁行年）、`taiyi`（年计）、`fengshui_annual_stars`（立春年星）、`heluo` / `canping`（流年） | 说明哪些未变，哪些属于目标年 |
| 月份／短期 | 年背景＋流月 | 流年＋流月 | 相关阶段背景＋行运；按需月返实际字段 | `taiyi`（月计/日计）、`fengshui_monthly_stars`（十二节月紫白）、`qimen` / `suzhan`（短期时点局象与日宿） | 实际覆盖月份与起止，不由一个时点代表整段 |
| 某日／时点 | 流日／流时 | 流日／流时 | 对应时点行运等 | `taiyi`（日计/时计）、`fengshui_monthly_stars`（日/时紫白）、`qimen` / `suzhan`（指定时点盘局与日宿） | 只有实际计算的粒度才细化 |
| 切换与转折 | 返回的交运年龄／精度与相邻阶段 | 运限实际边界 | 法达主／分运、年小限、返照等边界 | `vimshottari_dasha`（Dasha 边界与 `window_start`/`window_end`）、`guolao_chart`（洞微限度切换）、`human_design`（`cycle_context`）、`liuren_yearly_timing`（交年换运） | 周期切换与相邻阶段边界 |
| 活动候选时刻 | 个人时运可独立作背景 | 同左 | 给定候选的择时评估 | `qimen`（空间方位与局象）、`suzhan`（日宿宜忌候选）、`evaluate_election_time`（候选时刻择时评估） | 逐候选核对；非连续区间最佳日期搜索 |

这是候选方法地图，各列不要求全调用，也不把大运、大限、法达与 Dasha 当成同一种机制；按用户可用输入与问题维度从全部传统中选择，不习惯性默认落入八字、紫微或西占。法达、Dasha 与大运是普通阶段问题的正常候选，无需“专家模式”才可用。用户明确选择特定传统就按其范围执行。聚合已有层直接复用；窄查询可用单层工具，不为一个单层阶段问题运行整套聚合。

## 计算路径

- 中式全景用 `bazi_timing`，窄层分别为 `bazi_luck_cycles`、`bazi_yearly_timing`、`bazi_monthly_timing`、`bazi_daily_timing`、`bazi_hourly_timing`。专项已有 `timing_context` 的大运流年在同一目标范围与精度内复用；日期级零点不能替代交节当日指定小时，见下方边界补证。独立大运默认按目标真实瞬间选运；`analysis_age`只是用户明确给出的年龄参考，不必由助手推算或自套虚岁。

问“当前”时，五个八字时间入口的分析日期分量全部省略，必要时以带时区 `as_of` 冻结已确认瞬间；不要只补上当前年月而触发旧部分日期的日 1／日 15 规则。读取 `analysis_context` 核对完整当地／UTC 瞬间、偏移、fold 及补齐来源。显式日期的不存在／重复钟时不能猜第一遍；可保持出生时区、用 `as_of` 表达已确认 UTC 瞬间。时柱整点标签不能替代交气或交运的完整比较时刻。
- 紫微用 `ziwei_timing` 的实际 scopes 和动态四化；普通首轮取 `analysis_context`、`birth_context`、`ziwei_horoscope.interpretation_scope/nominal_age/calendar_rules/scopes`。`analysis_context` 须回显目标，出生 context 与目标分开。`scopes` 为按英文层名（`decadal`/`minor_limit`/`yearly`/`monthly`/`daily`/`hourly`）组织的字典，可整体取回或按层投影 `ziwei_horoscope.scopes.<scope>` 再解释；运限命宫所临本命宫、完整运限其他功能宫、本命宫不能互换，四化优先读实际 `mutagen_natal_links`。已有连接无需再排本命，细则见[紫微专题取证](ziwei-topic-evidence.md)。
- 西占多层确有价值时用 `western_timing`；阶段窄问可直接 `firdaria`，年度可选 `profection`，按问题选 `solar_return`、`lunar_return`、`transit_chart`，另有 `zodiacal_releasing`、`decennials`、`solar_arc`、`primary_directions`、`primary_directions_chart`、`chart_for_year` 及相关生命周期技法。保留法达实际主／分运、时间线、夜盘顺序和年长口径；不自行换版本找更好的答案。
- 给定活动时刻用 `evaluate_election_time`。先有活动、地点和现实可用候选，不索取无关出生资料；不使用医疗／手术主题，不由个人流日替代活动择时。

## 印占阶段

印占阶段是正常候选之一，详见[印占取证](vedic-evidence.md)。`vimshottari_dasha` 支持 Moon-nakshatra 大运／次运、出生剩余运与目标所在规则周期。首次按 `stage` 卡保留目标、年长与真实起止、本命运星上下文；不把一个锚点当全年扫描。它与八字大运、法达各有机制，不合并成总分。

## 西占首次字段按任务选择

`western_timing` 公开的 `evidence_views` 是权威任务字段卡，CLI `discover` 与 REST 工具详情同样发布。首次计算前选卡，把其中 `fields` 放入请求；`stage/annual/short_term` 是描述内卡名，不是请求参数。多任务时合并相关卡去重，完整导出规则优先。

| 本轮任务 | 任务卡 | 先取得再解释的证据 |
| --- | --- | --- |
| 当前／相邻人生阶段 | `stage` | 法达 `current_major/current_sub` 的真实起止、sect 和计算口径；不能只取分运名或主限弧度就讲阶段 |
| 目标年度 | `annual` | 法达背景、年小限、指定年实际起止及太阳返照已有点位／地点；按各自周期解释，不声称已取得完整返照宫星相位 |
| 事业阶段／年度／短期补证 | 合并相关时间卡与 `career` | 先保留实际主／分运、年度依据和行运命中，再按本命职业配置挑与问题相关的项；不是每条命中都属于事业 |
| 当前或明确短期时点 | `short_term` | 行运 `analysis_datetime/orb_limit/hits/exact_hits` 与月返已有字段；按主题选择真实命中，不机械采用列表最紧一条 |

普通默认视图保留常用主层，已知任务仍优先对应卡；技术方法、backend 和精度字段用于所需复核，不用它们替代咨询证据。年度卡不代表全年每月／每日已算；短期单时点也不代表整月。阶段追问若仅需法达，依然可用窄查；更多单技法与生命周期的任务、输入、真实读取和复用见[西占单技法与生命周期按问题选择](../xingpan/western-timing-techniques.md)。

## 专项时间信号为空时

专项没有命中年度时机规则，只限制该专项的这一层，不表示整个年份没有可解释依据。用户确实要求变化或比较、未限定单一方法且资料足够时，主动评估能补足问题的独立时间层：例如紫微目标运限，或法达实际分期结合相关本命配置。选择一项有新增解释价值的补证，不把八字专项已经返回的大运／流年重跑一遍，也不为了凑差异扫描所有工具。保留原主题与原有相关视角。

补证仍没有可比依据，或用户限定的方法不支持时，如实说明具体限制并给现实安排。不能把空列表说成没有机会，也不能只凭流年柱改变编出快慢或月份。解释已有结果或用户要求不重算时，直接使用已保留内容。

## 单项与聚合的字段根

首轮字段必须按本次工具的公开输出构造，不能复制聚合前缀。已核对：单项 `firdaria` 读 `firdaria.current_major/current_sub`，聚合则读 `time_lords.firdaria.current_major/current_sub`；同样的业务内容不保证同一根路径。法达窄查可取 `analysis_context`、`firdaria.current_major`、`firdaria.current_sub`，保留真实主／分运起止。其他单技法先核对它自己的合同，不照搬 returns/transits/time_lords 前缀。

## 时间范围与复用

- **确认时钟与锚点**：使用已确认日期、时区和目标钟时。西占明确时点传 `analysis_hour/minute` 并核对返回时刻；零点／零分有效，`as_of` 不替代目标钟时。未指定的内部取数锚点仅作定位，不称用户指定或全年全段已审；边界可能影响所问范围时按实际边界分段。
- **生时不确定性（`birth_time_uncertainty_minutes`）**：八字只在用户确认出生参考的正负分钟范围后传入，不从省略分秒推定误差区间。读取 `birth_time_sensitivity` 的全部四柱候选、`event_analysis` 未决顺序与未覆盖层。`sample_count` 只计原分钟网格；为 0 而有 `event_probe_count` 的候选仍有实际派生探针依据，不能忽略，也不把任一计数说成概率。派生微秒与求根括区间不认证出生记录或物理精度；`dayun_boundary_ranges` 是已核对点的包络，未认证连续极值，不可把已核对点稳定说成整段稳定。
- **名义月进位与大运事件（`dayun_event_analysis`）**：名义月进位两侧可能同时读到已起运与尚未起运，按实际 `current_dayun_candidates` 解释。30 个名义日与公历月份长度不同，不能假定边界始终单调或仅用分钟点一致状态覆盖事件探针；大运事件、原本命事件和合并探针数量分别列出，不相加当作独立观测数。
- **跳时、回拨与闰日边界**：未来交运民用钟时若遇跳时，不存在钟时顺延政策会在跳时结束处产生边界跳变。`dayun_future_civil_gap_end` 是当前分析日附近已加载时区规则的计算逆像，不保证未来时区法律或全部连续状态。读取 `future_clock_scan` 与 `unresolved_cells`，保留全部候选及其 `period`；`before_dayun` 解释为尚未起运，`beyond_calculation` 解释为超出已配置期数，不能解读为寿命或死亡。`dayun_analysis_moment` 核对实际分析时刻边界逆像，`dayun_decade_leap_clip` 核对十年加年时 2 月 29 日裁成 2 月 28 日的回跳，`dayun_future_civil_fold_end` 核对采用较早重复钟时时回拨结束处的边界跳变；当前分析日之外的未来钟时事件仍未完整覆盖。

### 日期级锚点与交界补证

`bazi_career` 等只有 `analysis_year/month/day` 的专项，在完整年月日输入下按日期零点计算；核对实际 `timing_context` 的分析日期及口径，不能把同日12时问题写成已算12时。用户只问全年时内部锚点仅用于定位，不能称全年逐段已审。交节当日、交运附近或用户明确要求小时且会影响所问结论时，保留已有专项结构，调用接受 `analysis_hour/minute` 的 `bazi_timing` 或所需窄层补证，沿用已确认目标时刻；这不属于重复相同时间层。出生时刻不能当目标钟时，不能用 `as_of` 绕过不支持小时的接口。

八字节气年与紫微农历年可在同一公历日不同；先核对真实锚点、时区和各自 `calendar_rules`，不为追求一致强改其中一套。专项零点与聚合中午得不同年柱，须按时间解释，不能直接报为体系冲突。未知目标钟时只限制边界判断，不阻塞不受影响的岗位结构解释；用户已说不知道则不反复追问。

保留公历范围、节气年／月、生日年、太阳返照与月返周期、法达等各自起止。不能直接以“今年／本月”抹平不同周期。比较同主题、同粒度和同口径；交运年龄若只返回年龄精度，不自行推成精确交运日期。

未来三年要逐年有实际依据；全年每月要读取真正覆盖全年时间线，不能由当前月补全。寻找窗口先确定用户实际范围与粒度，按该范围已有时间线／有限目标比较；单时点工具不承诺连续扫描或全局最优。

用户改目标年且需阶段／月份对照时直接取新目标相应聚合；窄追问仅补新层。比较 `element_changes` 时分别核对本命基准和两次 `new` 值，不把“相对本命增强”写成“比去年增强”。

## 当前西占字段边界

`returns.solar_return/lunar_return` 当前只有返照时刻、日月、上升和天顶，不是完整十二宫／全部行星相位。`transits.current_transit.hits` 按容许度筛选且最多24条；未返回某主题命中不证明不存在。行运点的 `house` 属于行运自身盘，不直接当成行运落入本命宫。完整宫主星链、返照主题和本命叠宫须有经过核验的数据路径，不能让助手手算或从字段名称补齐。主题证据读取见[西占主题参考](western-topic-evidence.md)。

无损完整 JSON、全部时间线或深度取证请使用 `include=["*"]`（省略 `fields`）；普通摘要沿用默认核心层，或按严密校验的 `fields` / `include` 选择视图。遵守用户“不重算”。
