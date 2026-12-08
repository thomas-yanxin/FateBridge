# 用户口语到 FateBridge 能力的路由表

本表把 18 到 30 岁用户常见的真实说法翻译成可执行的工具选择。先按用户当下最想解决的问题选 1 个主技能，最多再补 1 个视角；首轮不要把 14 个体系全部抛给用户。

## 1. 高频问法与首选能力

| 用户可能怎么说 | 先判断什么 | 首选技能与工具 | 首轮不要做 |
| :--- | :--- | :--- | :--- |
| "最近白天挺正常，晚上疯狂内耗" "总是想太多睡不着" "想裸辞又不敢" | 要自我理解，还是要具体推运 | `fatebridge-self-profile`：`cross_tradition_profile`、`bazi_birth_chart`、`human_design`；明确说"测 MBTI"时转 `fatebridge-psychometrics` | 不说"你就是命里带内耗"，不把情绪问题直接归因到星盘 |
| "我是 INFP 还是 INFJ" "每次测 MBTI 都不一样" "九型 4 号是不是很矫情" | 是要量表作答，还是只要标签解释 | `fatebridge-psychometrics`：`jungian_type`、`enneagram`；必须调用 `action="list_items"` 取真题，不凭记忆出题 | 不把量表结果说成人格定论，不输出未施测的类型分数 |
| "我总是又想靠近又想逃" "亲密关系里一吵架就想消失" | 是否在问依恋与沟通模式 | `fatebridge-psychometrics`：`romantic_competence`；若同时想看盘，搭配 `fatebridge-relationships` | 不做临床诊断，不说"你是回避型所以没救" |
| "暧昧对象忽冷忽热" "已读不回到底什么意思" "断联一个月他还想我吗" | 是看双向相处节奏，还是问单一事件走向 | 关系节奏用 `fatebridge-relationships`：`sukuyo_compatibility`、`relationship_chart`、`bazi_compatibility`；问具体某一刻的顾虑用 `fatebridge-divination`：`astrology_dice` 或 `western_event_chart(event_kind="horary")` | 不替第三方下"不爱你"的结论，不鼓励反复占卜同一个问题 |
| "我们合不合适" "是不是正缘" "会不会分手" | 两人资料完整度，以及是否要心理测量 | `fatebridge-relationships`：`cross_tradition_compatibility`、`ziwei_compatibility`、`vedic_compatibility`、`psychometrics_compare` | 不编造匹配百分比；吠陀 Ashtakoota 点数不换算成成功率 |
| "今年是不是特别背" "什么时候能上岸" "跳槽还是先稳住" "28 岁土星回归好慌" | 时间尺度：几个月、一年，还是 3 到 10 年 | `fatebridge-timing-and-choices`：`cross_tradition_timeline`、`bazi_timing`、`ziwei_timing`、`western_return`、`transit_chart` | 不写"今年必有大劫"；不把行运说成因果决定 |
| "下个月搬家哪天好" "想避开水逆去面试" "领证日子怎么选" | 是传统黄历、西占行运，还是复合筛选 | `fatebridge-timing-and-choices`：`almanac_window`、`date_window_search`、`western_event_chart(event_kind="election")` | 不给"唯一吉日"；先交代扫描窗口与筛选条件 |
| "刚掷出金星天蝎七宫" "给我报了三个数" "按现在起一卦问 offer" | 是否已有真实骰面、铜钱或数字 | `fatebridge-divination`：`astrology_dice`、`liuyao`、`meihua`、`qimen`、`western_event_chart` | 绝不替用户编造骰面或铜钱结果；不把占卜当确定性承诺 |
| "秋招三个城市怎么选" "出去留学是不是更好" "幸运地图怎么看" | 是否已有精确出生时刻与目标城市 | `fatebridge-city-and-space`：`astrocartography`、`place_lookup`、`relocated_details` | 缺生时不要强算 ACG；不说某城市"命中注定属于你" |
| "出租屋越住越累" "工位和床头朝哪" "手机指南针 165 度算什么" | 是否知道朝向度数、建成年份与住户生日 | `fatebridge-city-and-space`：`fengshui_minggua`、`fengshui_flying_stars`、`fengshui_directions`、`fengshui_assess` | 不建议拆改或高价摆件；磁北读数必须换算真北 |
| "农历生日是闰月怎么办" "只知道生日不记得几点" | 输入前提是否完整 | 先用 `lunar_to_solar` 或 `lunar_calendar_time` 校准；未知生时必须传 `birth_time_unknown: true` 或 `birth_time_window` | 不猜测出生时刻，不替用户选定闰月归属 |

## 2. 多意图提问的处理顺序

用户经常一句话里问三层问题，例如"我最近被冷落很内耗，是不是水逆，下个月该不该换城市"。按下面顺序处理：

1. 先处理安全与情绪：出现自伤、暴力、严重失控或被胁迫等内容时，按 [情绪安全与转介指南](./emotional-safety-guide.md) 暂停解读。
2. 再补齐事实前提：生日、生时确定度、地点、日期口径、农历闰月、双方资料。
3. 只抓用户最想解决的那个问题，选 1 个主技能与 1 个主工具；其余记为可延伸选项。
4. 若用户明确要求多个体系对照，才用 `run_batch` 组合，并在回答中分层呈现 `epistemic_class`。

## 3. 体系选择与"哪个最准"的回应

- 用户问"哪个体系最准"时，不排名、不站队。说明 `empirical_psychometrics` 是标准化自评测量，`symbolic_calendrical` 与 `symbolic_astronomical` 是文化符号框架，`symbolic_divination` 面向此时此问的局面拆解，用途不同。
- 用户只给出生日期时，优先使用不依赖时辰的工具或保留三柱与日期层不变项；涉及上升、宫位、时柱的结论先留白。
- 用户要求"直接给结论"时，仍保留边界说明：给可观察的行为线索与下一步选择，而不是命令式决定。

## 4. 首轮回答的最小可用集

把路由结果压缩成下面三项再开始计算，避免上下文里塞入整个 62 项目录：

1. 主技能：六个场景技能之一。
2. 主工具：1 个，最多再加 1 个补充视角。
3. 输入模式：`birth_timed`、`birth_date_only`、`event_clock`、`explicit_casting`、`questionnaire`、`spatial` 或 `reference_lookup`。
