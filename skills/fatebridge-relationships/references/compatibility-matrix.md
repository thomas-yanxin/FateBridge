# 关系与合盘工具速查矩阵

## 1. 9 大关系合盘工具对比

| 工具 (`tool`) | 未知生时支持 | 默认与核心输出字段 | 可按需展开视图 (`include`) | 解读切入点 |
| :--- | :--- | :--- | :--- | :--- |
| `cross_tradition_compatibility` | 支持，不可用体系标在 `unavailable_traditions` | `relationship_index`, `traditions`, `coverage` | `audit` | 看清多体系共同指向的互动议题与差异 |
| `relationship_chart` | 支持，设 `inner/outer_birth_time_unknown`，`timespace` 仍需坐标 | `relationship_profile`, `synastry_aspects`, `time_sensitive_aspects`, `marks_charts` | `party_charts`, `influence_charts`, `directional_synastry_groups`, `midpoints`, `antiscia`, `composite_aspects`, `chart_details`, `marks_details` | 比较盘看互动摩擦，组合盘看关系整体气质，马盘看双方主观心理体验 |
| `sukuyo_compatibility` | 不依赖出生时辰，农历闰月返回候选 | `person1_to_person2`, `person2_to_person1`, `candidate_relation_analysis`, `su27_basis` | `calendar`, `palace_reference` | 二十七宿三九法双向角色动力，区分命、荣亲、友衰、安坏、危成与业胎 |
| `bazi_compatibility` | 支持三柱合盘 | `element_complementarity`, `day_pillar_synergy`, `cross_chart_relations`, `cross_shensha` | `calendar_basis`, `natal_details`, `directional_punishments`, `directional_ten_gods` | 双方喜用补益、日柱干支关系与双向十神映射 |
| `ziwei_compatibility` | 支持，未知方只保留日期不变项并列候选 | `person1_to_person2_flying_sihua`, `person2_to_person1_flying_sihua`, `palace_overlay` | `branch_palace_overlay` | 命宫与夫妻宫互飞四化，看双方投入热情或产生执念的位置 |
| `vedic_compatibility` | 支持，未知生时标出月亮边界 | `kootas`, `koota_points_total`, `doshas`, `parihara_cancellations` | `audit` | 八合分项维度分解与古典煞星化解条件 |
| `human_design` | 支持，双人模式传 `partner` | `composite`, `definition_bridging` | `composite_bodygraph`, `bodygraph_details` | 通道补全机制与中心吸收带来的空间感变化 |
| `mayan_calendar` 与 `numerology` | 不依赖出生时辰，传 `person2_*` | 双方合盘 `compatibility` | `destiny_cycle`（玛雅） | 查看双方星系印记或生命灵数密码互补项 |
| `psychometrics_compare` | 不需要生辰，需双方量表作答 | `person1_summary`, `person2_summary`, `dimensions`, `structural_pairing` | `audit` | 对比双方依恋象限、MBTI 维差、大五人格或九型差异 |

## 2. `relationship_chart` 五种 `relative_mode`

| `relative_mode` | 适用问题 | 使用约束 |
| :--- | :--- | :--- |
| `compare`（默认） | 两人日常互动中谁吸引谁、哪里容易起摩擦 | 未知生时可用，配合 `directional_synastry_groups` 读双向视角 |
| `composite` | 这段关系作为整体呈现出的长期相处气质 | 任一方未知生时盘面会降级且无宫位与上升（`angles=null`） |
| `marks` | 双方各自心里对这段关系的真实主观感受 | 依赖双方精确出生时刻，未知生时不解读马盘宫位 |
| `influence` | 对方个人特质对我当下生活领域的触发方向 | 可配合 `influence_charts` 展开细看 |
| `timespace` | 真实时空交汇点的关系盘 | 要求双方均有经纬度坐标（`birth_place` 或经纬度），不可省略 |

## 3. 关系术语日常表达改写

- 中、近距离安坏或危成：不要写成注定互相折磨或讨债还债，改写为情感吸引与张力都很高，越亲近越需要保持独立空间并控制控制欲。
- 太阳或金星刑冲土星、紫微飞星化忌入夫妻宫：不要写成爱而不得或克配偶，改写为表达喜欢时偏克制或容易担心得不到回应，在乎方式较沉重，更需要明确的正向确认。
- 八字日柱相冲：不要写成必分离，改写为生活作息、花钱节奏或情绪表达直来直去、容易正面碰撞，需要提前约定各自的独处与减压空间。
