---
name: fatebridge-city-and-space
description: >-
  City relocation, travel energy (Astrocartography or ACG), and residential or workspace
  Feng Shui analysis using FateBridge. Use when the user asks which city fits their
  career, study abroad, or relocation via ACG planetary lines, parans, and relocated
  charts, or asks about apartment layout, desk or bed orientation, Ming Gua, BaZhai,
  Xuan Kong flying stars, Jin Suo Yu Guan, and true vs magnetic compass bearings.
display_name: 城市幸运地图与居住空间
display_name_en: City Astrocartography and Space
description_zh: 对比留学、跳槽或旅居城市的幸运地图行星线体验，并提供租房命卦、流年飞星与真磁北朝向微调参考。
description_en: Compare career and relocation cities with Astrocartography planetary lines and analyze rental apartments or desk orientations with Ming Gua and flying stars.
examples_zh:
  - "我在纠结毕业后去上海、深圳还是留在杭州，帮我用幸运地图对比一下"
  - "我是租的房子，只知道自己生日和年份，怎么调整工位和床头方位更舒服"
  - "我用手机指南针量出阳台朝向 165 度，帮我换算真北并看今年飞星"
examples_en:
  - "Compare Shanghai, Shenzhen, and Hangzhou on my Astrocartography chart for career growth"
  - "Give low-effort desk and bed orientation suggestions for a rental apartment using Ming Gua and annual stars"
  - "Convert a 165-degree magnetic phone compass reading to true north and check annual flying stars"
version: 1.0.0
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

- 对比多个城市时，先列一张对比表（城市、主要行星线、体验侧重、需要注意的压力点），再用 2 到 3 句把四轴翻译成具体城市生活体感，例如 "上海更容易在工作能见度和人脉上推你一把，但土星靠近也意味节奏偏紧，需要自己守住下班后的休息边界；杭州则更偏居住松弛感"。
- 租房和工位场景先用一句话打消改造焦虑，例如 "租来的房子不用做大改动，也完全不用买高价摆件，我们只看一两个不伤押金的日常小调整"。随后只给具体可挪动的动作，例如工位或床头朝向微调、保持特定方位采光和动线通畅、减少杂物堆积。

## 参考文档

幸运地图线型消费与风水 5 工具参数约束见 [spatial-tools-guide.md](./references/spatial-tools-guide.md)，路径 @references/spatial-tools-guide.md。
