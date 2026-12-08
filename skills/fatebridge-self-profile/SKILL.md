---
name: fatebridge-self-profile
description: "自我探索与生时校对：内耗、失眠、裸辞、天赋、工作节奏、不记得几点出生。Self-exploration, natal chart analysis, and birth-time rectification using FateBridge. Use when the user asks about personality, inner tension, emotional patterns, career or creative strengths, cross-tradition natal profiles (BaZi, Zi Wei, Western, Vedic, Human Design, Mayan, Numerology, Guolao), or narrowing down an unknown birth hour with life events. Do not use for dyadic relationship synastry (use fatebridge-relationships) or validated psychological questionnaires (use fatebridge-psychometrics)."
display_name: 看清你的本命天赋与内耗根源
display_name_en: Natal Strengths and Why You Burn Out
description_zh: "为什么你白天情绪稳定、做事靠谱，深夜却总在反复内耗？结合八字、紫微、西方占星、人类图、玛雅历和生命灵数，拆解你的性格反差与真正顺手的工作节奏。忘记出生时辰也能先排不依赖时辰的维度，还能用 2 到 5 件过往大事反推校对生时。"
description_en: "Why do you look composed all day and spiral at midnight? This skill reads your chart across BaZi, Zi Wei, Western astrology, Human Design, Mayan calendar, and Numerology to show your inner contradictions and best work rhythm. If you do not know your birth hour, it starts with fixed layers and can narrow down your birth time using 2 to 5 past life events."
examples_zh:
  - "我 26 岁在大厂干得特别消耗想裸辞，从八字和人类图看我到底适合什么工作节奏"
  - "为什么我在朋友眼里很独立清醒，一遇到亲密关系或职场评价就疯狂精神内耗"
  - "我不记得自己具体几点出生，先帮我看性格和天赋，再用我毕业和换工作的时间反推一下生时"
examples_en:
  - "I am 26, burned out at my corporate job, and thinking of quitting. Read my BaZi and Human Design to see what work rhythm actually fits me"
  - "Why do I come across as calm and independent to friends while overthinking every text and performance review inside"
  - "I do not know my exact birth hour. Show my core strengths first, then help narrow down my birth time using my graduation and career change dates"
version: 1.1.0
author: "FateBridge"
agent_created: true
---

# 本命盘与自我探索

本技能用于回应性格困惑、精神内耗、裸辞换赛道、考学或副业探索以及天赋偏好等问题，转化为准确的本命排盘与清晰的自我理解。

## 按已有信息选择工具

1. 用户未指定体系时，优先用 1 到 2 个最贴合的体系切入（有生时可选八字、紫微、西占或人类图；未知生时可选三柱八字搭配玛雅历、生命灵数），或直接调用 `cross_tradition_profile`（支持 `bazi`、`ziwei`、`western`、`vedic`、`human_design` 与 `psychometrics`）。需要多个体系一起看时用 `run_batch` 共享 `subjects`。
2. 用户知道精确出生时辰与出生地点时，按关心侧重选择对应工具：
   - 看五行底色、十神结构、格局与喜用神，使用 `bazi_birth_chart`。
   - 看十二宫主题与四化流动，使用 `ziwei_birth_chart`。
   - 看心理动力、行星相位与宫位领域，使用 `astrology_chart`（进阶专题盘使用 `western_specialized_chart`）。
   - 看能量类型、内在权威与人生角色，使用 `human_design`。
   - 看印度吠陀分盘与月宿使用 `vedic_chart`，看七政四余使用 `guolao_chart`，看邵子参评或河洛理数使用 `canping` 或 `heluo`（须明确性别）。
3. 用户只知道出生日期（未知生时）时，优先组合不依赖出生时辰或保留不变项的工具：
   - 传 `birth_time_unknown: true` 运行 `bazi_birth_chart`（三柱）与 `human_design`（全天不变闸门与通道），同时搭配 `mayan_calendar` 与 `numerology`。
   - 用户想缩小大概出生时间范围时，引导其提供 2 到 5 个过去重要人生节点，调用 `birth_time_rectification`（可传 `start_hour` 与 `end_hour` 缩小检索区间）。

## 入参收集与真实性规则

如果用户尚未给出资料，一次询问以下 4 项基本事实，公历或农历生日（注明是否闰月）、是否知道出生时间或大概时段、出生城市以及性别（八字、紫微、参评与河洛必需）。

未知生时禁止默认填写 `12:00`。必须传 `birth_time_unknown: true` 且省略 `birth_hour`、`birth_minute` 和 `birth_second`，或者传 `birth_time_window: ["HH:MM", "HH:MM"]`。

下面是可以共享主档运行的批处理示例：

```json
{
  "as_of": "2026-12-08T17:00:00+08:00",
  "subjects": {
    "client": {
      "gender": "female",
      "birth_date": "1999-04-22",
      "birth_hour": 14,
      "birth_minute": 20,
      "birth_place": "杭州"
    }
  },
  "calls": [
    {
      "id": "bazi",
      "tool": "bazi_birth_chart",
      "subject": "client",
      "include": ["strength_model", "patterns"]
    },
    {
      "id": "ziwei",
      "tool": "ziwei_birth_chart",
      "subject": "client",
      "include": ["palaces", "flying_sihua"]
    },
    {
      "id": "west",
      "tool": "astrology_chart",
      "subject": "client",
      "include": ["houses", "aspect_evidence"]
    }
  ]
}
```

## 消费输出与按需展开视图

1. 先检查 `status` 与 `unavailable_fields`。为 `"partial"` 时，诚实告知哪些宫位、柱位或上升点无法确定，不把缺失信息写成确定特征。
2. 按需拉取明细视图，字段对照见 [tradition-consumption.md](./references/tradition-consumption.md)：
   - 八字深挖格局、身强弱与喜用神时，传 `include=["strength_model", "patterns", "structure_details"]`；查神煞传 `shensha`。
   - 紫微查看十二宫与飞星四化时，传 `include=["palaces", "flying_sihua"]`。
   - 西占查看宫位、庙旺落陷与相位细节时，传 `include=["houses", "dignity", "aspect_evidence"]`。
   - 人类图查看体图细节与深度激活时，传 `include=["bodygraph_details", "depth_evidence"]`。
   - 生时校对查看时辰槽位差分与事件命中时，传 `include=["candidates", "event_hits"]`。
3. 跨体系解读时，先读取 `cross_tradition_profile` 中的 `structural_index` 找出共同主题，再用各体系细节做补充。存在 `conflicts` 时，如实列出流派口径差异。

## 面向用户的解读框架

出现自伤、严重失控或被胁迫等信号时停止解读，按 [情绪安全与转介指南](../fatebridge-core/references/emotional-safety-guide.md) 回应。

收集生辰时先打消用户对时间精确度的顾虑，例如可以问 "你把公历或农历生日、出生城市和性别发我就行；如果记得大概几点出生更好，实在不记得也没关系，只用日期一样能先看确定不变的部分"。

把符号数据转化为内在动机、情绪反应与日常习惯上的具体观察，避免 "你很有潜力和才华" 这类空泛夸赞：

1. 核心画像。用 1 到 2 句点出两股内在需求之间的反差，例如 "表面上做事讲分寸很克制，心里其实对精神契合和自我表达要求很高"。
2. 三个日常维度拆解。分别说明容易投入心流的具体场景、容易反复内耗的触发条件，以及适合独立推进还是协作共创的工作节奏。
3. 范围说明与下一步。交代未知生时或单体系视角边界，给出 1 到 2 个可继续追问的方向，例如 "想接着看看今年到明年的阶段节奏，还是结合你想去的城市来对照"。

## 参考文档

各本命工具核心字段与 `include` 视图明细见 [tradition-consumption.md](./references/tradition-consumption.md)，路径 @references/tradition-consumption.md。
