---
name: fatebridge-timing-and-choices
description: "今年运势、水逆、上岸跳槽、桃花窗口、生日年运、土星回归、择日搬家领证。Life-stage timing, transits, luck cycles, returns, solar terms, and date selection using FateBridge. Use when the user asks about the current year, upcoming months, 3 to 10 year transitions, Saturn or Solar returns, picking a low-friction date for moving, interviews, contracts, or travel, or aligning timelines across BaZi, Zi Wei, Western, and Vedic astrology."
display_name: 流年桃花事业窗口与避水逆择日
display_name_en: Year Ahead Windows and Smart Date Picking
description_zh: "觉得最近事事卡壳，想知道什么时候适合往前冲、什么时候该先稳住？结合八字大运流年、紫微大限、生日太阳返照与 28 岁前后的土星回归，标出未来半年到 10 年的事业切换与感情窗口。还能叠合传统黄历与星象筛选日期，签合同、搬家或领证前自动避开冲属相和水星逆行。"
description_en: "Do you wonder when to push ahead and when to hold steady? Track career pivots and relationship windows over the next 6 months to 10 years through BaZi luck cycles, Zi Wei timelines, birthday Solar Returns, and your Saturn Return around age 28. You can also filter dates across the Chinese almanac and Western or Vedic transits to skip Mercury retrograde and zodiac clashes before you move or sign a contract."
examples_zh:
  - "下个月就要过 25 岁生日了，帮我用太阳返照和流年看看新一岁的事业重心和桃花窗口"
  - "我今年 28 岁正赶上土星回归，最近特别迷茫，未来一年适合跳槽换城市还是先稳住攒钱"
  - "下个月打算搬新家顺便签入职合同，帮我筛几天避开水星逆行又不冲我属相的好日子"
examples_en:
  - "My 25th birthday is next month. Read my Solar Return and annual cycles to show my main focus and dating windows for the year ahead"
  - "I am 28 and right in my Saturn Return. Check the next 12 months to see if I should switch jobs or stay put and save"
  - "I am moving apartments and signing a new job offer next month. Filter a few dates that avoid Mercury retrograde and my zodiac clash"
version: 1.1.0
author: "FateBridge"
agent_created: true
---

# 阶段运势、时间窗口与择日

本技能回答两类问题，当前到未来一段时间的阶段节奏如何，以及近期哪些日期适合签约、搬家、面试或出行。

## 按时间颗粒度选择工具

### 1. 阶段运势与推运

| 时间范围或诉求 | 推荐工具 | 参数与视图说明 |
| :--- | :--- | :--- |
| 未来 1 到 10 年跨体系节奏对齐 | `cross_tradition_timeline` | 必须同时传 `window_start` 与 `window_end`（跨度不超过 10 年），按需传 `traditions` |
| 八字大运、流年、流月与流日 | `bazi_timing` | 传 `scope="comprehensive"` 或具体层级，按需展开 `interactions`、`element_effects`、`dayun_boundary_ranges` |
| 紫微大限、小限、流年与流月 | `ziwei_timing` | 传 `scopes=["decadal", "yearly", "monthly"]`，按需展开 `mutagen_links`、`flowing_stars`、`yearly_list`、`monthly_list` |
| 生日年运（25 至 30 岁主题）、土星回归或月返周期 | `western_return` | `return_type="solar"`（生日年运太阳返照）、`"lunar"`（月返）或 `"planetary"`（28 至 30 岁土星回归等） |
| 桃花、跳槽或考学近几个月行运窗口 | `transit_chart`（配 `bazi_timing` 或 `ziwei_timing`） | 跨度不超过 366 天可看金火水木等全行星与流月；超过 366 天（最多 5 年）必须把 `transit_bodies` 限制在 `jupiter` 到 `pluto` |
| 古典年小限、法达或黄道释放 | `hellenistic_timing` | `technique` 可选 `profection`、`zodiacal_releasing`、`firdaria` 或 `decennials` |
| 太阳弧、次限、主限或综合西占 | `western_progression`、`primary_directions`、`western_timing`、`western_lifespan_technique` | `western_timing` 窗口超过 366 天时须从 `techniques` 中省略 `"transit"` |
| 印度大运分期 | `vimshottari_dasha` | 支持未知生时提示 `birth_time_sensitivity`，可选 `yogini`、`ashtottari` 或 `chara` 视图 |
| 24 节气与个人命局共振 | `solar_term_timeline` | 须提供完整出生时刻 |

### 2. 择日与复合条件反查

| 诉求 | 推荐工具 | 用法 |
| :--- | :--- | :--- |
| 传统黄历择日（搬家、领证、签约） | `almanac_window` | 传 `start_date` 与 `end_date`，可用 `subject_year_branch`、`exclude_clash_branches` 避开相冲，用 `jianchu_in` 或 `huangdao_only=true` 过滤 |
| 跨东西方复合条件找日子（如避开水逆且黄历相宜） | `date_window_search` | 组合 `almanac`、`western` 与 `vedic` 条件扫描窗口，`max_results` 不超过 200 |
| 西方古典择日盘 | `western_event_chart` | 传 `event_kind="election"`、`topic_id`（`marriage`、`move_in`、`contract`、`job_hunt` 等）与 `search_window_hours`（0 到 168） |

## 时钟锚定与窗口约束

1. 涉及 "今年"、"下个月" 或 "最近" 时，务必在工具或 `run_batch` 中传入带时区的 `as_of`（例如 `"2026-12-08T17:00:00+08:00"`）或明确传 `analysis_year`、`analysis_month`、`analysis_day` 与 `analysis_datetime`。
2. 严格遵守窗口上限：
   - `cross_tradition_timeline` 必须同时提供 `window_start` 与 `window_end`，最大跨度 10 年。
   - `bazi_timing` 中 `scope="comprehensive"` 禁止传 `window_start` 与 `window_end`；`max_age_years` 仅用于 `scope="luck_cycles"`。
   - `transit_chart` 窗口超过 366 天时，仅限外行星 `jupiter` 至 `pluto`，上限 5 年。
3. `bazi_timing`、`ziwei_timing`、`transit_chart`、`vimshottari_dasha` 和 `cross_tradition_timeline` 均支持 `birth_time_unknown: true`，并返回 `birth_time_sensitivity` 或 `unavailable_traditions`。`western_return`、`hellenistic_timing`、`western_progression` 和 `primary_directions` 则必须提供精确生时。

## 输出消费重点

1. 在 `cross_tradition_timeline` 中注意各体系换运与交节的先后次序与重叠期，例如 `dayun_boundary_ranges`。
2. 查看 `birth_time_sensitivity`。若结论高度依赖出生分钟数，向用户明确说明出生误差可能触发的宫位或流月切换。
3. 读取 `almanac_window` 与 `date_window_search` 时，先检查 `scanned_days_count`、`total_matched_count` 和 `truncated`。命中数量较多时，收敛为 3 到 5 个推荐候选窗口。

## 面向用户的表达结构

出现自伤、严重焦虑或把重大决定完全押在流年与择日上时停止解读，按 [情绪安全与转介指南](../fatebridge-core/references/emotional-safety-guide.md) 回应。

面对 "我最近是不是特别背" 或 "到底什么时候才能顺起来" 这类焦虑提问时，先接住压力再给节奏感，例如 "这一段确实容易让人觉得事情堆在一起推进不动，我们按时间节点拆开看，哪些时段适合清理收尾、哪些窗口更适合往前推"。

1. 当前阶段重心。用 1 句话总结未来几个月至本年度的核心议题，不使用恐吓词。
2. 关键时间节点表。列出 2 到 4 个时间区间、对应体系信号和现实中可能遇到的推进或停顿状况。
3. 行动与留白对比。分别说明适合推进的事（如技能沉淀、复盘整理或谈判签约）以及建议暂缓或留出缓冲期的事。
4. 择日清单。给出 3 到 5 个候选日期，逐条写明入选理由与扫描筛选范围。

## 参考文档

各推运与择日工具参数约束与视图速查见 [timing-tools-guide.md](./references/timing-tools-guide.md)，路径 @references/timing-tools-guide.md。
