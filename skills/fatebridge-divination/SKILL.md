---
name: fatebridge-divination
description: "即时起卦、占星骰、六爻铜钱、报数问事、offer 与考试结果、突然冷淡。Event-specific divination and instant casting interpretation using FateBridge. Use when the user asks about a specific question or immediate decision, such as job offers, exam results, lost items, sudden relationship shifts, or short-term choices, via Liu Yao, Mei Hua Yi Shu, Astrology Dice, Qi Men Dun Jia, Da Liu Ren, Jin Kou Jue, Tai Yi, Horary astrology, or Sukuyo daily omen (suzhan). Do not use for full natal charts (use fatebridge-self-profile) or general annual timelines (use fatebridge-timing-and-choices)."
display_name: 悬心事即时起卦与占星骰
display_name_en: Astrology Dice and Instant Casting for Decisions
description_zh: "等终面 offer 刷爆邮箱，还是对象突然冷淡拿不准怎么回？用占星骰、六爻、梅花易数、奇门遁甲、大六壬或西占卜卦，拆清眼前这件事的卡点与后续走向。你报自己掷出的骰面或数字就按实排盘，手边没工具就按当下时刻起卦，绝不替你编造点数，也不故弄玄虚。"
description_en: "Are you refreshing your inbox after a final interview or staring at a sudden cold reply? Use Astrology Dice, Liu Yao, Mei Hua, Qi Men, Da Liu Ren, or Horary astrology to map what is blocking the situation and what shifts next. Bring your own rolled dice or numbers, or cast by the current time with zero invented rolls and zero cryptic riddles."
examples_zh:
  - "刚掷出占星骰是金星、天蝎座、第 7 宫，我想问他最近突然冷下来到底在顾虑什么"
  - "按现在的时间起一卦六爻，我想问昨天那场心仪公司的终面能不能顺利拿到 offer"
  - "手里两个城市的工作机会反复摇摆，用梅花易数帮我起卦看看各自卡在什么现实条件上"
examples_en:
  - "I just rolled Venus, Scorpio, and the 7th house on my astrology dice. Read why they suddenly pulled back this week"
  - "Cast a Liu Yao chart for right now to check if yesterday's final interview turns into an offer"
  - "I am torn between job offers in two cities. Cast a Mei Hua reading to show the hidden friction on each side"
version: 1.1.0
author: "FateBridge"
agent_created: true
---

# 具体事件即时起卦与占星骰

本技能处理具体某件事的走向和当下决策困惑，例如 offer 取舍、对方突然冷淡、考试面试或失物查询。

## 真实起卦规则

1. 不要替用户编造摇卦结果或骰子点数：
   - 用户已经报出占星骰面、铜钱摇卦结果、数字或已有卦码时，必须按显式输入传参。
   - 用户没有现成点数，要求现场起一卦时，明确告知将采用当前提问时刻 `event_clock` 排盘，或请用户先报数、自掷后再输入。
2. 显式起卦与时刻起卦路由对照：

| 场景 | 首选工具 | 显式起卦参数 | 时刻起卦参数 |
| :--- | :--- | :--- | :--- |
| 用户已掷出占星骰（行星、星座、宫位） | `astrology_dice` | `planet`, `sign`, `house`（1 到 12）, `question` | 可选传完整 `analysis_*` 时间与地点作天象背景 |
| 六爻问具体进展与应期 | `liuyao` | `coins`（6 个 6 到 9 的整数）、`gua_code` 与 `changed_code` 或 `lines` | `method="time"` 与 `analysis_year`、`analysis_month`、`analysis_day`、`analysis_hour`（配 `focus_kinship`） |
| 梅花易数按数、文字或时刻起卦 | `meihua` | `mode="explicit"` 与 `casting` | `mode="time"` 与 `analysis_*` |
| 奇门遁甲看局势与方位 | `qimen` | 不适用 | 传 `analysis_year`、`analysis_month`、`analysis_day`、`analysis_hour`（支持 `analysis_place`） |
| 大六壬、金口诀、太乙或三式合参 | `liuren`、`jinkou`、`taiyi`、`sanshi_combined_chart` | 不适用 | 传 `analysis_year`、`analysis_month`、`analysis_day`、`analysis_hour` |
| 西方古典卜卦盘 | `western_event_chart` | 不适用 | `event_kind="horary"`、`category`、`analysis_*` 与 `analysis_place` |
| 每日宿占或古籍卦象查表 | `suzhan`、`gua_lookup` | `gua_lookup(queries=[...])` | `suzhan` 传 `analysis_year`、`analysis_month`、`analysis_day` |

## 典型问事调用示例

用户给出占星骰 "金星、天蝎座、第 7 宫" 时，调用 `run_calculation`：

```json
{
  "tool": "astrology_dice",
  "arguments": {
    "planet": "venus",
    "sign": "scorpio",
    "house": 7,
    "question": "这段暧昧关系的真实氛围与互动重心"
  },
  "include": ["dice_diagram"]
}
```

用户用 `liuyao` 问工作或感情应期时，按主题传 `focus_kinship`（感情常见取 `wealth` 或 `official_ghost`，工作或 offer 常取 `official_ghost` 或 `parent`），配合 `timing_days=30` 扫描日级候选，并按需展开 `include=["line_diagnostics", "timing_candidates"]`。

## 输出消费重点

各工具参数与视图细节见 [divination-casting-guide.md](./references/divination-casting-guide.md)，消费时按下面四点读取：

1. 占星骰（`astrology_dice`）主要读取 `symbolic_details`，说明行星本质、落座状态、宫位领域与喜乐关系，不补充未传的天象。
2. 六爻（`liuyao`）读取 `current_hexagram`、`changed_hexagram`、`moving_lines`、`pattern_flags` 和 `liuyao_evidence`；展开 `line_diagnostics` 查看旬空、月破、伏神与用神旺衰，展开 `timing_candidates` 查看时间线索。
3. 梅花（`meihua`）核心读取 `body_trigram`（己方与现状）、`use_trigram`（对方与外事）、`body_use_relation`（体用生克比和）以及 `stage_relations`（初互变三段走势）。
4. 奇门、六壬与西占卜卦：
   - `qimen` 展开 `include=["palace_details", "assessment"]`，看日干、时干落宫与值符值使。
   - `liuren` 展开 `include=["board", "relations"]`，看 `four_lessons`（四课）与 `three_transmissions`（三传）。
   - `western_event_chart(event_kind="horary")` 展开 `include=["significators_details", "perfection_and_lunar", "radicality_details"]`，检查月亮空亡或是否成相（`perfection`）。

## 面向用户的解读结构

出现自伤、人身威胁、被胁迫或要求反复占卜同一问题到无法停止时停止解读，按 [情绪安全与转介指南](../fatebridge-core/references/emotional-safety-guide.md) 回应。

起卦前如果用户还没有骰面或数字，用自然问法确认，例如 "你可以直接心里默念这件事报给我三个数字，或者告诉我现在帮你按此刻时间起一卦"。面对旬空、月破或阻力卦象时直说卡在什么现实条件上，不装神秘也不下死结论。

1. 起卦依据与核心卦面。用 1 句交代本次使用的骰面或起卦时刻与本变卦名。
2. 现状与双方状态拆解。分三小段写清己方手里握有的条件、对方或环境的顾虑与阻碍，以及后续可能变化的时间或条件节点。
3. 现实动作建议与边界。给出 1 到 2 个当下就能核对或调整的具体行动，例如 "先把薪资或权责预期问清楚再做决定"，并说明占卜反映的是此刻的条件与动势，会随现实选择而变化。

## 参考文档

各占卜工具起卦规范与按需视图速查见 [divination-casting-guide.md](./references/divination-casting-guide.md)，路径 @references/divination-casting-guide.md。
