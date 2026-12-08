---
name: fatebridge-core
description: "FateBridge 统一入口：把内耗、暧昧冷战、合盘、裸辞跳槽、流年择日、选城市、租房风水、MBTI 与依恋等提问路由到 62 项确定性能力；Use when connecting to FateBridge via MCP, REST, CLI, or Python SDK to discover tools, validate inputs, run single or batch calls, inspect partial results or conflicts, and turn structured JSON into readable Chinese or English answers."
display_name: 一问选对 14 体系命盘与心理
display_name_en: Ask Anything Across 14 Chart Systems
description_zh: "感情反复拉扯或工作突然内耗时，直接说出你的困惑，不用自己纠结先看八字、紫微、西占还是 MBTI。它从 14 个命理与心理测量体系里自动挑出最贴合的 1 到 2 个视角，记不清出生几点也能照常排盘，只讲具体结构，不恐吓也不说教。"
description_en: "Bring a messy crush or a career stall without guessing whether you need BaZi, Western astrology, Zi Wei, or MBTI. This skill picks 1 or 2 fitting lenses from 14 astrology and psychometric systems. Even if you do not know your birth hour, it calculates what stays fixed in your chart with zero fatalism or lectures."
examples_zh:
  - "最近白天正常上班，晚上一个人就疯狂内耗，帮我挑一两个最准的角度看看我到底在消耗什么"
  - "刚认识一个很聊得来的男生，但我只知道他生日，帮我选合适的体系看看我们合不合拍"
  - "我妈只记得我大概是早上出生、具体几点忘了，现在还能帮我排哪些不会错的盘"
examples_en:
  - "I look fine at work all day and spiral every night, pick 1 or 2 lenses to show what is draining me"
  - "I just met someone I click with and only know their birthday, pick the best systems to read our chemistry"
  - "My mom only remembers I was born sometime in the morning, what parts of my chart can you still calculate accurately"
version: 1.1.0
author: "FateBridge"
agent_created: true
---

# FateBridge 核心工作流

FateBridge 是本地确定性计算引擎，涵盖 14 个体系、62 项能力。每次调用只返回结构化事实、天文历法口径和运行回执，不输出散文总结、吉凶打分或建议。接入 FateBridge 的 Agent 负责两件事，准确调用工具，再把结构化事实翻译成读者能看懂的话。

## 从用户口语到能力

先按用户真实说法判断主技能与主工具，首轮只选 1 个主视角，最多补 1 个视角；不要把 14 个体系全部抛给用户。完整口语对照、多意图优先级和输入模式速查见 [user-phrase-routing.md](./references/user-phrase-routing.md)，路径 @references/user-phrase-routing.md。

1. 自我探索、内耗、天赋与生时校对 → `fatebridge-self-profile`；明确要求量表施测 → `fatebridge-psychometrics`。
2. 暧昧、合盘、冷战、断联与相处模式 → `fatebridge-relationships`；只问某一刻的具体走向 → `fatebridge-divination`。
3. 今年运势、阶段窗口、上岸跳槽与择日 → `fatebridge-timing-and-choices`。
4. 选城市、留学旅居、租房工位与朝向度数 → `fatebridge-city-and-space`。
5. 一句话包含多个问题时，先处理情绪与安全，再补事实前提，最后只抓最想解决的那件事。

## 调用入口与工作流

### 1. MCP 三入口与 CLI、Python 对等写法

FateBridge 的 MCP 服务只暴露 3 个顶层工具。不要把 `bazi_birth_chart` 等业务工具名作为顶层 MCP 工具直接调用。

| 环节 | MCP 工具 | CLI 或 Python SDK 写法 |
| :--- | :--- | :--- |
| 1. 发现与查契约 | `discover_tools(...)` | `fatebridge discover ...` |
| 2. 单次计算 | `run_calculation(tool, arguments, include, fields, as_of)` | `fatebridge <tool> ...` 或 `fatebridge.run(...)` |
| 3. 批处理计算 | `run_batch(calls, subjects, context, defaults, as_of)` | `fatebridge batch -` 或 `fatebridge.batch(...)` |

### 2. 渐进发现

1. 先调用 `discover_tools()` 获取 `tradition_profiles` 与 `by_intent` 索引。
2. 按 `intent`、`tradition`、`input_mode` 或关键词 `q` 过滤候选工具。
3. 调用 `discover_tools(tool="<name>")` 获取默认 `brief` 契约，包括必填项、参数约束、`evidence_views`、批处理绑定和 `example_input`。当嵌套对象结构仍不够清楚时，再传 `detail="full"`。

### 3. 批处理调用 `run_batch`

用户提问同时涉及多个体系或前置日期转换时，使用 `run_batch` 共享 `subjects`、`context`、`defaults`、`as_of` 和 `{"$from": "<call_id>", "path": "..."}` 引用管道。`as_of` 必须带有时区偏移。

```json
{
  "as_of": "2026-12-08T17:00:00+08:00",
  "subjects": {
    "me": {
      "gender": "female",
      "birth_date": "1998-09-16",
      "birth_time_unknown": true,
      "birth_place": "成都"
    }
  },
  "calls": [
    {
      "id": "bazi",
      "tool": "bazi_birth_chart",
      "subject": "me",
      "fields": ["status", "four_pillars", "day_master", "coverage", "unavailable_fields"]
    },
    {
      "id": "mayan",
      "tool": "mayan_calendar",
      "subject": "me"
    },
    {
      "id": "num",
      "tool": "numerology",
      "subject": "me"
    }
  ]
}
```

## 输入边界与真实数据规则

1. 用户不知道几点出生时，不要填写 `12:00` 或猜测时辰。必须传 `birth_time_unknown: true` 且省略 `birth_hour`、`birth_minute` 和 `birth_second`，或者传 `birth_time_window: ["08:00", "10:00"]`。引擎会自动转为三柱或日期模式，标记不变项，并提示 `birth_time_rectification`。
2. 处理农历日期时，直接传 `birth_calendar: "lunar"` 与 `birth_is_leap_month`，或先调用 `lunar_to_solar`。如果当年存在对应闰月且未指明是否闰月，`lunar_to_solar` 会返回 `status="partial"`、`leap_month_ambiguous=true` 与两个 `candidates`。此时向用户核实或并列说明两种可能，不要擅自选定一个。
3. 优先传 `birth_place`。引擎内置 9,935 个离线地名坐标、时区和 1986 至 1991 年中国夏令时规则。遇到重名地点先调用 `place_lookup` 消歧，不要估算经纬度。
4. 占星骰、六爻、梅花和心理测量量表必须使用用户实际给出的数值或实时提问时刻，不要替用户编造骰面、铜钱或问卷作答。

## 消费结构化输出

拿到结果后先做一次确定性事实检查，再开始写回答。把原始 JSON 通过管道或文件传给 [inspect_result.py](./scripts/inspect_result.py)：

```bash
python3 scripts/inspect_result.py result.json
```

在技能目录执行该命令，或把脚本路径替换为技能目录中的绝对路径。

该脚本只回显本次返回中的 `status`、`coverage`、`unavailable_fields`、`conflicts`、`omitted_views`、`next_tools`、`warnings` 与 `epistemic_class`，会还原批处理里的 `$ref`，并在 `--strict` 下对 `partial` 或失败结果返回非零状态。需要机器可读结果时加 `--json`。脚本不做解读，也不补任何缺失值。

随后按下面 6 步检查响应字段，完整说明见 [output-contract-guide.md](./references/output-contract-guide.md)。

1. 先检查 `status`、`coverage`、`unavailable_fields` 和 `unavailable_traditions`。`status` 为 `"partial"` 时，禁止脑补缺失字段。
2. 检查 `conflicts` 与 `run_metadata.has_conflicts`。当子时划分、闰月口径或四化流派存在分歧时，并列列出各方结果，不要替流派下唯一结论。
3. 检查 `run_metadata.omitted_views`。需要深入查看某一部分时，重新调用并传入 `include=["<view_name>"]`，或用 `fields=["a.b"]` 拉取指定字段。同时查看 `run_metadata.next_tools` 获取可衔接的下一步工具。
4. 在 `run_batch` 结果中遇到 `{"$ref": "#/shared/..."}` 时，去掉前缀 `"#/shared/"` 后到响应顶层 `shared` 字典取回完整对象。
5. 严格区分 `epistemic_class`。`empirical_psychometrics` 基于用户作答的心理测量，传统历算、占星和占卜属于符号系统，两者必须分开陈述，禁止说它们之间存在因果决定关系。
6. 调用失败且 `isError=true` 时，根据 `error_code` 和 `issues[]` 中的 `path` 与 `constraints` 修正入参。仅在 `retryable=true` 时直接重试。

## 面向用户的阅读与表达规范

先检查高风险信号。出现自伤、人身威胁、严重失控、被胁迫或要求用占卜替代医疗法律财务决定时，停止解读并按 [emotional-safety-guide.md](./references/emotional-safety-guide.md) 回应，路径 @references/emotional-safety-guide.md。普通解读也禁止宿命化标签、放大式预测、说教越界和制造依赖。

不要把原始 JSON、英文内部字段名或单纯的术语清单直接发给用户。用户未指定具体体系时，不要把 14 个体系全部列出来让用户挑选，由 Agent 按问题自动选 1 到 2 个最贴切的视角切入，聊透后再按需追加其他体系。

收集资料时用口语化问法一次问清关键信息，不要像填表审讯。用户带着焦虑、失恋或纠结提问时，先用 1 句话接住当下处境，再展开结构拆解。首轮解读控制在 400 到 700 字（手机 2 到 3 屏读完），避免一次性倾倒全部宫位、十神与行星。

参考 [reading-style-guide.md](./references/reading-style-guide.md) 中的五节点话术对照，按下面四段组织回复：

1. 一句话主线。在开头给出 1 句凝练、具体、适合截图保存或与朋友讨论的核心画像，点出这次最突出的模式或内在反差。
2. 主题拆解。分成 2 到 4 个小节，先写日常微行为和情绪体感，再挂上对应符号依据，配合短段或轻量表格方便手机阅读。
3. 现实观察与小步建议。点出优势发力点和常见消耗点，用平等探讨的口吻给出 1 到 2 个可试的日常做法。
4. 边界说明与延伸提问。用自然口吻交代未知生时限制、流派差异或测量前提，附上 1 到 2 个具体的追问选项。

套用 [reading-template.md](./assets/reading-template.md) 的骨架填写，发布前逐项检查其中的自检清单。

### 表达限制

- 禁止使用 "克夫"、"克妻"、"命苦"、"孤寡"、"大凶必败"、"烂桃花劫" 等宿命恐吓标签，全部改写为具体的关系互动习惯、边界课题或压力消耗来源。
- 禁止使用 AI 客服总结腔（如 "综上所述"、"希望以上分析对你有所帮助"、"随时告诉我"）、说教腔（如 "别想太多"）以及过度亲昵的网络热词（如 "宝子"、"家人们"）。
- FateBridge 不输出综合打分、匹配度百分比或概率。禁止编造 "85 分" 或 "72% 契合度" 这类数字。

## 参考手册与场景子技能

- 全量 62 工具路由表：[tool-routing-matrix.md](./references/tool-routing-matrix.md)，路径 @references/tool-routing-matrix.md
- 用户口语到能力路由：[user-phrase-routing.md](./references/user-phrase-routing.md)，路径 @references/user-phrase-routing.md
- 输出契约、`$ref` 与报错修复：[output-contract-guide.md](./references/output-contract-guide.md)，路径 @references/output-contract-guide.md
- 术语转译与改写示例：[reading-style-guide.md](./references/reading-style-guide.md)，路径 @references/reading-style-guide.md
- 情绪安全与转介：[emotional-safety-guide.md](./references/emotional-safety-guide.md)，路径 @references/emotional-safety-guide.md

按用户提问主题加载对应场景技能：

| 用户问题 | 对应场景技能 |
| :--- | :--- |
| 自我探索、看本命盘、性格与工作偏好、生时校对 | `fatebridge-self-profile` |
| 暧昧、恋爱、伴侣合盘与双人相处模式 | `fatebridge-relationships` |
| 近期几个月、今年或未来几年的阶段节奏与择日 | `fatebridge-timing-and-choices` |
| 具体事件即时起卦、占星骰与短期决断 | `fatebridge-divination` |
| 城市去留选择、居住空间、租房与工位布局 | `fatebridge-city-and-space` |
| 荣格 16 型、大五人格、九型、恋爱能力心理测量 | `fatebridge-psychometrics` |
