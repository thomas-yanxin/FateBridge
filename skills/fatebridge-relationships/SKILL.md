---
name: fatebridge-relationships
description: "暧昧、冷战、已读不回、断联、合盘、正缘、闺蜜与上下级相处。Dyadic relationship, synastry, and compatibility analysis using FateBridge. Use when the user asks about romantic chemistry, crush dynamics, communication friction, attachment mismatch, or interpersonal compatibility across Western synastry, composite, and Marks charts, Sukuyo 27 mansions, BaZi, Zi Wei, Vedic Ashtakoota, Human Design, Mayan, Numerology, or psychometric comparison. Do not use for single-person natal reading (use fatebridge-self-profile) or general event divination (use fatebridge-divination)."
display_name: 拆穿暧昧与冷战的双人合盘
display_name_en: Synastry for Crushes and Mixed Signals
description_zh: "暧昧期忽冷忽热，或一有分歧就陷入冷战回避？结合宿曜二十七宿、西占比较盘与马盘、八字和紫微飞星，拆清你们的双向吸引力与情绪节奏差。只知道对方生日、不知道出生几点也能合盘，除了恋爱与断联复盘，也能看闺蜜或直属领导的相处模式。"
description_en: "Are you stuck in mixed signals or silent treatment loops? This skill compares charts across Western synastry, Marks charts, Sukuyo 27 mansions, BaZi, and Zi Wei to show where the attraction comes from and where your emotional pacing clashes. It works even when you only know their birthday, and it also reads friendships or manager dynamics."
examples_zh:
  - "刚认识一个很上头的暧昧对象，只知道他生日，帮我用宿曜和西占看看他是不是真的有感觉"
  - "每次我想认真聊感受，对象就沉默冷处理，帮我合盘拆一下我们俩到底卡在哪里"
  - "分手断联快两个月还是反复想他，帮我合盘复盘一下这段关系当初为什么让我这么累"
examples_en:
  - "I am crushing hard on someone and only know their birthday. Check our Sukuyo and synastry to see if the chemistry is mutual"
  - "Every time I try to talk about my feelings, my partner shuts down. Read our compatibility to explain this silent treatment loop"
  - "We went no contact two months ago and I still cannot let go. Read our charts to unpack why this relationship drained me so much"
version: 1.1.0
author: "FateBridge"
agent_created: true
---

# 亲密关系与双人合盘

本技能处理暧昧拉扯、恋爱磨合、分手断联复盘，以及闺蜜友情或职场搭档和上下级相处，用于看清双方的吸引力来源、情绪需求差与沟通循环。

## 按双方信息完整度选工具

现实提问里，用户常只知道自己的出生时间，对另一方只知道出生日期。注意在 `bazi_compatibility` 与 `cross_tradition_compatibility` 中按真实场景传 `relationship_type`（如 `marriage`、`friendship`、`business`、`family`）：

| 双方已有信息 | 推荐工具组合 | 使用条件与边界 |
| :--- | :--- | :--- |
| 双方仅有出生日期 | `sukuyo_compatibility`、`bazi_compatibility`（三柱合盘）、`mayan_calendar`、`numerology`、`relationship_chart`（仅看行星落座与主要相位） | 宿曜、玛雅和灵数不依赖生时，八字三柱和西占行星仍可反映基础吸引力与性格磨合点。 |
| 一方有生时，一方只有日期 | `sukuyo_compatibility`、`relationship_chart`（未知方设 `birth_time_unknown: true`）、`bazi_compatibility` | 禁止使用 `timespace` 时空盘。优先解读有生时一方视角的感受与宫位激活。 |
| 双方均有精确生时与出生地 | `cross_tradition_compatibility`，或批处理组合 `relationship_chart`（`compare`、`composite`、`marks`）、`ziwei_compatibility`、`bazi_compatibility` 与 `sukuyo_compatibility` | 可展开比较盘、组合盘、马盘主观体验、紫微双向飞星与八字喜用互补。 |
| 双方有心理测评作答 | `psychometrics_compare`（支持 `jungian_type`、`ipip_big_five`、`romantic_competence` 与 `enneagram`） | 拆解现实沟通、依恋安全感与认知偏好差异，与符号合盘分层对照。 |

## 入参规范与批处理示例

1. 未知生时一方必须在 `subjects` 中明确设 `birth_time_unknown: true` 并省略时分秒，或在独立调用中传 `inner_birth_time_unknown` 与 `person2_birth_time_unknown`。
2. `sukuyo_compatibility` 按农历月日定二十七宿。若生日落在当年闰月且未传 `leap_month_policy`，需读取 `candidate_relation_analysis` 并列说明可能候选。

下面是一方有精确生时、另一方未知生时的批处理示例：

```json
{
  "as_of": "2026-12-08T17:00:00+08:00",
  "subjects": {
    "me": {
      "gender": "female",
      "birth_date": "1998-06-18",
      "birth_hour": 9,
      "birth_minute": 30,
      "birth_place": "上海"
    },
    "partner": {
      "gender": "male",
      "birth_date": "1996-11-05",
      "birth_time_unknown": true,
      "birth_place": "北京"
    }
  },
  "calls": [
    {
      "id": "sukuyo",
      "tool": "sukuyo_compatibility",
      "subjects": ["me", "partner"]
    },
    {
      "id": "synastry",
      "tool": "relationship_chart",
      "subjects": ["me", "partner"],
      "arguments": {"relative_mode": "compare"},
      "include": ["directional_synastry_groups"]
    },
    {
      "id": "bazi_c",
      "tool": "bazi_compatibility",
      "subjects": ["me", "partner"],
      "arguments": {"relationship_type": "marriage"}
    }
  ]
}
```

## 输出消费与双向视角规则

完整字段对照见 [compatibility-matrix.md](./references/compatibility-matrix.md)，消费结果时重点看三件事：

1. 读出双向互动，不要把关系写成单向叙述：
   - `sukuyo_compatibility` 区分 `person1_to_person2` 与 `person2_to_person1`，不同位置的主观心理体感不同。
   - `relationship_chart` 区分 `in_to_out_aspects` 与 `out_to_in_aspects`（可展开 `directional_synastry_groups`）；`relative_mode="marks"` 对应 `marks_charts`。
   - `ziwei_compatibility` 区分 `person1_to_person2_flying_sihua` 与 `person2_to_person1_flying_sihua`。
   - `bazi_compatibility` 展开 `include=["directional_ten_gods"]` 查看彼此在对方命局中的角色映射。
2. 西占合盘含未知生时时，必须检查 `time_sensitive_aspects` 与 `coverage`。不得把受时刻影响的宫位落点或精确月亮相位写成确定事实。
3. 不要编造合盘打分。`ziwei_compatibility` 与 `cross_tradition_compatibility` 不输出主观总分；`vedic_compatibility` 输出的 Ashtakoota 点数（0 至 36 分）必须结合 `kootas` 分项与 `parihara_cancellations` 解释，不换算成配对成功率。

## 面向用户的关系解读框架

出现自伤、跟踪、家暴、被胁迫或用合盘决定人身安全时停止解读，按 [情绪安全与转介指南](../fatebridge-core/references/emotional-safety-guide.md) 回应。

只知道对方出生日期时，先用轻松话术稳住预期，例如 "只有他的出生日期完全够用，我们可以先用宿曜、八字三柱和行星落座看清你们的相处节奏，不猜他不知道的时辰"。解读过程禁止替用户下 "他不爱你" 或 "一定要分或合" 的结论。

1. 关系互动氛围。点出两人最直接的吸引点与相处第一感受，例如轻松同频、镜像互补或张力较强。
2. 双向视角拆解。用表格或对照短段分别写清你在这段关系里的需求和反应，以及对方在关系里的感知和常见回避方式，例如 "你越在意越想当场说清，他有压力时习惯先沉默退一步"。
3. 摩擦循环与沟通切入点。把矛盾写成需求错位，给出不卑不亢、可核对的观察点，而不是劝一方单方面隐忍。
4. 边界说明与延伸入口。说明合盘只呈现互动倾向而不决定关系结果，附上可选的下一步，例如施测 `romantic_competence` 或查看两人近半年行运交集。

## 参考文档

全量 9 大关系工具参数与视图速查见 [compatibility-matrix.md](./references/compatibility-matrix.md)，路径 @references/compatibility-matrix.md。
