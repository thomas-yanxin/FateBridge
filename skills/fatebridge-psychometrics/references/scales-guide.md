# 心理测量工具参数与输出字段速查

## 1. 四个单人自评量表对照

| 工具 (`tool`) | `action="list_items"` 过滤键与合法枚举 | `action="score"` 关键返回字段 | 可选 `include` 视图 |
| :--- | :--- | :--- | :--- |
| `jungian_type` | `axis`: `ie`, `sn`, `tf`, `jp` | `ie_classification`, `type_code`, `has_tie`, `candidate_type_codes`, `temperament_code`, `dichotomies`, `cognitive_function_stack`, `response_diagnostics`, `norms_available` | `engineering_indices`, `item_breakdown` |
| `romantic_competence` | `dimension`: `attachment_security`, `intimacy_openness`, `communication_repair`, `empathy_attunement`, `boundary_autonomy` | `dimensions`, `attachment_model`, `composite`, `response_diagnostics`, `norms_available` | `engineering_indices`, `item_breakdown` |
| `ipip_big_five` | `domain`: `extraversion`, `agreeableness`, `conscientiousness`, `emotional_stability`, `intellect` | `domains`, `neuroticism_mirror`, `response_diagnostics`, `norms_available` | `item_breakdown` |
| `enneagram` | `type_key`: `type_1` 到 `type_9` | `primary_type`, `primary_type_candidates`, `has_primary_tie`, `top_margin`, `profile_differentiation`, `types`, `wing`, `tritype`, `arrows`, `triad_profiles`, `ranking` | `tie_candidates`, `item_breakdown` |

参数互斥规则：

- `action="list_items"` 禁止传 `responses` 或 `ratings`。
- `action="score"` 必须传 `responses` 或 `ratings` 之一，且禁止传 `axis`、`dimension`、`domain` 或 `type_key`。

## 2. 双人心理测量对比 (`psychometrics_compare`)

必填参数为 `scale`（`ipip_big_five`、`jungian_type`、`romantic_competence` 或 `enneagram`）、`person1_answers`（`dict[int, int(1..5)]`）和 `person2_answers`（`dict[int, int(1..5)]`）。

核心输出包含 `person1_summary`、`person2_summary`、`dimensions`（逐维分差）以及 `structural_pairing`（结构配对事实，例如主导功能互补还是同质、依恋象限组合模式）。

## 3. 在 `run_batch` 与 `cross_tradition_profile` 中嵌套作答

需要把心理测验与传统命盘放进同一批 `subjects` 时，按量表名将作答写入 `SubjectProfile.psychometrics`：

```json
{
  "as_of": "2026-12-08T17:00:00+08:00",
  "subjects": {
    "me": {
      "gender": "female",
      "birth_date": "1999-07-12",
      "birth_time_unknown": true,
      "birth_place": "广州",
      "psychometrics": {
        "jungian_type": {
          "ratings": [
            4, 2, 4, 2, 4, 2, 4, 2,
            4, 2, 4, 2, 4, 2, 4, 2,
            4, 2, 4, 2, 4, 2, 4, 2,
            4, 2, 4, 2, 4, 2, 4, 2
          ]
        }
      }
    }
  },
  "calls": [
    {
      "id": "jung",
      "tool": "jungian_type",
      "subject": "me"
    },
    {
      "id": "bazi",
      "tool": "bazi_birth_chart",
      "subject": "me"
    }
  ]
}
```
