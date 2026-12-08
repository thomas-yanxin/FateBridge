---
name: fatebridge-city-and-space
description: "选城市、秋招去留、留学旅居、幸运地图、出租屋风水、工位床头朝向、指南针度数换算。City relocation, travel energy (Astrocartography or ACG), and residential or workspace Feng Shui analysis using FateBridge. Use when the user asks which city fits their career, study abroad, or relocation via ACG planetary lines, parans, and relocated charts, or asks about apartment layout, desk or bed orientation, Ming Gua, BaZhai, Xuan Kong flying stars, Jin Suo Yu Guan, and true vs magnetic compass bearings."
display_name: 选对幸运城市与租房工位风水
display_name_en: Astrocartography Cities and Rental Feng Shui
description_zh: "纠结毕业去上海、深圳还是出国留学，或者总觉得现在的出租屋越住越累？用城市幸运地图对比候选城市的行星线，看清不同城市在事业推进与生活松弛感上的真实差异。同时给租房党提供不用拆改的微调方案，结合个人命卦、流年飞星与手机指南针真北换算，直接帮你定好工位和床头朝向。"
description_en: "Are you torn between cities for a new job or grad school, or feeling drained in your current rental? Use Astrocartography planetary lines and relocated charts to compare how specific cities affect your career momentum and daily ease. For renters, this skill converts your phone compass from magnetic north to true north and pairs Ming Gua with annual flying stars to suggest simple desk and bed adjustments."
examples_zh:
  - "秋招拿到上海、深圳和杭州的 offer，帮我用幸运地图对比一下哪座城市最适合我做事业起跳"
  - "我一个人租在一居室，只知道自己生日和年份，怎么不花钱微调工位和床头朝向住得更舒服"
  - "刚看中一套朝南的租房，手机指南针量出阳台 165 度，帮我换算真北并看看今年飞星住着顺不顺"
examples_en:
  - "I have job offers in Shanghai, Shenzhen, and Hangzhou. Compare all three on my Astrocartography map for career growth"
  - "I rent a small studio and only know my birth date. Suggest zero-cost ways to position my desk and bed with Ming Gua and annual stars"
  - "I am touring an apartment and my phone compass reads 165 degrees at the balcony. Convert it to true north and check this year's flying stars"
version: 1.1.0
author: "FateBridge"
agent_created: true
---

# 城市选择（幸运地图）与居住空间

本技能覆盖两个现实场景，城市去留与留学旅居对比（幸运地图 ACG），以及租房、居家布局与工位朝向调整。

## 两个场景的工具路由

### 1. 城市幸运地图 (`astrocartography`)

计算 ACG 需要精确出生时间 `birth_hour` 与出生地点。如果不确定地名拼写或存在重名，先调用 `place_lookup`。

- 用户对比具体候选城市（例如伦敦、墨尔本、上海、深圳）时，传入 `target_places: ["伦敦", "墨尔本", "上海", "深圳"]`。
- 用户没有指定城市时，可按 `country` 或 `continent` 过滤，配合 `max_cities`（1 到 100）和 `orb_degrees`（默认 `2.0`）。
- 建议展开 `include=["body_line_proximities", "parans", "relocated_details"]`，需要看局部辐射方位时加 `local_space`。

### 2. 租房、居家与工位风水

租房场景下应以低成本、可调整的布局微调为主，不建议无谓拆改或购置高价摆件：

| 已有信息 | 推荐工具 | 说明 |
| :--- | :--- | :--- |
| 只有住户生日与性别 | `fengshui_minggua` 与 `fengshui_flying_stars(scope="annual")` | 计算个人命卦八方关系（生气、延年、天医、伏位等）以及当年九宫流年飞星方位。 |
| 有门窗或罗盘朝向度数 | 先调用 `fengshui_directions` | 手机指南针读数属于磁北，必须传 `bearing_degrees` 与 `north_reference="magnetic"`（可配 `geomagnetic_reference`），利用内置 WMM2025 换算地理真北。 |
| 单派阳宅分析 | `fengshui_school_analysis` | `school="bazhai"` 传 `house`、`occupants`、`placements`；`school="jinsuo"` 传外部环境 `features`。两派参数不可混传。 |
| 中州玄空飞星宅盘 | `fengshui_flying_stars(scope="house_chart")` | 计算建房元运下的山星、向星双星组合与正副城门。 |
| 多层居家合参 | `fengshui_assess` | 叠合八宅、金锁、玄空及流年流月飞星。`built_year`、`period_number` 和 `xuankong.period` 三者互斥，只能传其中一个。 |

## 批处理示例（个人命卦与流年飞星）

```json
{
  "as_of": "2026-12-08T17:00:00+08:00",
  "subjects": {
    "resident": {
      "gender": "female",
      "birth_date": "1998-05-12",
      "birth_time_unknown": true,
      "birth_place": "成都"
    }
  },
  "calls": [
    {
      "id": "minggua",
      "tool": "fengshui_minggua",
      "subject": "resident"
    },
    {
      "id": "annual_stars",
      "tool": "fengshui_flying_stars",
      "arguments": {
        "scope": "annual",
        "effective_year": 2026
      },
      "include": ["annual_stars_details"]
    }
  ]
}
```

## 输出消费与限制

完整参数约束与视图列表见 [spatial-tools-guide.md](./references/spatial-tools-guide.md)：

1. 解读 ACG 时区分四类轴线：MC 对应事业能见度与社会身份，IC 对应心理归属感与居住安稳度，ASC 对应个人外在状态与第一印象，DSC 对应伴侣关系与一对一合作。
2. 检查 `body_line_proximities` 的容许度角距，角距超过 2 到 3 度的弱影响不要夸大成强激活，并结合 `parans` 和 `relocated_details` 交叉判断。看到冥王星或土星线时，不要直接定性为不能去的城市，应说明该线对应的现实挑战与应对节奏。
3. 读取风水结果时检查 `status`、`coverage` 和 `conflicts`。缺少建成年份或精确测量度数时，明确说明当前结论仅覆盖个人命卦和流年方位。

## 面向用户的表达方式

出现自伤、被胁迫迁居或把人身安全押在风水判断上时停止解读，按 [情绪安全与转介指南](../fatebridge-core/references/emotional-safety-guide.md) 回应。

- 对比多个城市时，先列一张对比表（城市、主要行星线、体验侧重、需要注意的压力点），再用 2 到 3 句把四轴翻译成具体城市生活体感，例如 "上海更容易在工作能见度和人脉上推你一把，但土星靠近也意味节奏偏紧，需要自己守住下班后的休息边界；杭州则更偏居住松弛感"。
- 租房和工位场景先用一句话打消改造焦虑，例如 "租来的房子不用做大改动，也完全不用买高价摆件，我们只看一两个不伤押金的日常小调整"。随后只给具体可挪动的动作，例如工位或床头朝向微调、保持特定方位采光和动线通畅、减少杂物堆积。

## 参考文档

幸运地图线型消费与风水 5 工具参数约束见 [spatial-tools-guide.md](./references/spatial-tools-guide.md)，路径 @references/spatial-tools-guide.md。
