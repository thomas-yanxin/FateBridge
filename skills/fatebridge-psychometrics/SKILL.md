---
name: fatebridge-psychometrics
description: "MBTI 测不准、INFP 与 INFJ、荣格八维、大五人格、九型人格、恋爱依恋、双人量表对比。Standardized psychometric questionnaire administration, scoring, and dyadic comparison using FateBridge. Use when the user asks to take or score Jungian 16 types (jungian_type), Big Five personality (ipip_big_five), romantic competence and attachment style (romantic_competence), Enneagram (enneagram), or compare two people's psychometric scores (psychometrics_compare). Always fetch live items via action='list_items' instead of inventing questions, and keep empirical psychometrics separate from symbolic astrology or metaphysics."
display_name: 测准你的 MBTI 八维与恋爱依恋
display_name_en: Pin Down Your MBTI and Attachment Style
description_zh: "总在 INFP 和 INFJ 之间反复摇摆，或者想知道自己在亲密关系里是不是偏向焦虑或回避依恋？通过 4 套标准化自评量表分轮作答，每轮只要 8 到 12 题，直接算出你的荣格八维认知功能、恋爱依恋象限、大五人格与九型人格。它不给你硬贴死标签，只呈现连续分差与关系边界，还能和伴侣或朋友做双人作答对比。"
description_en: "Do you keep swinging between INFP and INFJ, or wonder if you lean anxious or avoidant in love? Take 4 standardized scales in quick rounds of 8 to 12 items to score your Jungian 8 cognitive functions, romantic attachment quadrant, Big Five traits, and Enneagram type. Instead of forcing one rigid label, it shows your continuous scores and close ties, and it lets you compare answers directly with a partner or friend."
examples_zh:
  - "每次测 MBTI 都在 INFP 和 INFJ 之间跳来跳去，发我 32 题分轮测一下荣格八维和连续分差"
  - "我在亲密关系里总是又想靠近又想逃，想做 30 题恋爱依恋量表看看自己的依恋象限和边界"
  - "我和对象沟通总不在一个频道，帮我们做双人 16 型或大五人格作答对比，看看差距出在哪"
examples_en:
  - "I always flip between INFP and INFJ on online quizzes. Run the 32-item Jungian scale in rounds to check my 8 cognitive functions and exact margins"
  - "I crave closeness and still pull away in relationships. Start the 30-item romantic competence scale to check my attachment quadrant and boundaries"
  - "My partner and I keep talking past each other. Run a two-person comparison on our Jungian 16-type or Big Five answers to spot the gap"
version: 1.1.0
author: "FateBridge"
agent_created: true
---

# 心理测量与自我评估

本技能提供 4 套标准化自评量表与 1 个双人对比工具，用于从可量化的心理学维度了解 MBTI 认知功能偏好、依恋安全感与亲密沟通模式，或与传统命理盘面做分层对照。

## 量表工具一览

| 工具 (`tool`) | 题量 | 评估维度 | 过滤参数（可选） |
| :--- | :--- | :--- | :--- |
| `jungian_type` | 32 题 | 四维连续极性分（I/E、S/N、T/F、J/P）、16 型、气质型与 Grant 八维认知功能栈 | `axis`（`ie`、`sn`、`tf`、`jp`） |
| `romantic_competence` | 30 题 | 依恋安全、亲密开放、沟通修复、共情协调、边界自主与二维依恋象限 | `dimension`（`attachment_security`、`intimacy_openness`、`communication_repair`、`empathy_attunement`、`boundary_autonomy`） |
| `ipip_big_five` | 50 题 | 开放性 (`intellect`)、尽责性 (`conscientiousness`)、外向性 (`extraversion`)、宜人性 (`agreeableness`)、情绪稳定性 (`emotional_stability`) | `domain` |
| `enneagram` | 45 题 | 九型原分均值、z 分数、侧翼 (`wing`)、三元组 (`tritype`) 与动态箭头 (`arrows`) | `type_key`（`type_1` 到 `type_9`） |
| `psychometrics_compare` | 双人作答 | 同一量表下两人逐维分差与结构配对事实 | `scale` 必填 |

## 交互式分轮问答流程

1. 先调用目标工具 `action="list_items"` 拉取官方题项原文与题号，禁止凭记忆编造题目。调用 `list_items` 时不要同时传 `responses` 或 `ratings`。
2. 每次向用户发送 8 到 12 题（例如 `jungian_type` 分 3 轮完成），避免一次输出 30 到 50 题影响作答耐心。写明 1 到 5 分含义（1 为非常不符合，2 为较不符合，3 为一般或中立，4 为较符合，5 为非常符合），并允许用户直接回复数字序列或用 `null` 跳过不确定题目。用户只想看某一维度时，通过 `axis`、`dimension` 或 `domain` 过滤题项。
3. 收集齐用户真实作答后，调用 `action="score"`，传入 `responses` 字典（例如 `{"1": 4, "2": 2}`）或等长 `ratings` 列表。调用 `score` 时禁止传 `axis`、`dimension`、`domain` 或 `type_key`。用户跳过的题目保留 `null`，不要擅自补填为 `3`。

## 输出消费重点

完整参数与返回字段见 [scales-guide.md](./references/scales-guide.md)，解读时关注以下四点：

1. 看连续分差与平局标记，不强贴唯一标签：
   - `jungian_type` 检查 `has_tie`、`candidate_type_codes` 与 `dichotomies` 中的连续分值。若某一维度接近中轴，直接告诉用户处于两极之间的平衡区间；结合 `cognitive_function_stack` 解释信息获取与决策顺序。
   - `enneagram` 检查 `has_primary_tie`、`primary_type_candidates`、`top_margin` 和 `profile_differentiation`。主型差距较小时，展开 `include=["tie_candidates"]` 并列说明候选型。
2. 检查 `response_diagnostics`（缺题数与作答极端倾向）和 `norms_available`（区分原始或自模计分与常模参照），不将结果夸大成临床诊断。
3. 消费 `romantic_competence` 时重点读 `attachment_model`（二维依恋象限）与 5 个维度的强弱分布，看亲密开放度与边界自主之间是否存在张力。
4. 严守认识论边界。在 `cross_tradition_profile` 与 `cross_tradition_compatibility` 等跨体系场景中，`empirical_psychometrics` 反映当下自评行为偏好且可随经历改变，传统历算与占星属于符号体系，不得表述成星盘决定 MBTI 类型。

## 面向用户的表达框架

出现自伤、严重失控、被胁迫作答或把量表结果当成临床诊断时停止施测，按 [情绪安全与转介指南](../fatebridge-core/references/emotional-safety-guide.md) 回应。

开始分轮问答前，用轻松明确的开场降低用户压力，例如 "这套问卷一共 32 题，我分 3 轮发给你，每轮大约一分钟。按 1 到 5 打分，直接回我一串数字就行，不确定也可以填跳过"。

1. 连续维度画像。用 1 到 2 句点出最鲜明的高分维度和中间平衡特征。
2. 维度与认知、依恋拆解。用简洁表格或 3 到 4 个小节展示分数与日常行为对应，例如把八维主导功能写成日常怎么做决定、用什么方式恢复精力，把依恋象限写成遇到关系冲突时的真实防御反应。
3. 练习方向。针对得分较低且引起消耗的维度（如沟通修复或边界自主），给出 1 到 2 个具体可试的小动作。
4. 边界说明。说明这是基于当下自评作答的测量快照，不是永久固定标签，也独立于占星八字等符号体系；附上后续可选项，例如与伴侣一起做 `psychometrics_compare`。

## 参考文档

五大心理测量工具参数与输出字段速查见 [scales-guide.md](./references/scales-guide.md)，路径 @references/scales-guide.md。
