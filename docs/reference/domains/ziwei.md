# 紫微斗数参考

[文档中心](../../README.md) · [API 参考](../api-reference.md) · [算法覆盖](../algorithm-coverage.md) · [按需调用合同](../../contracts/README.md)

紫微斗数公开入口为 `ziwei_birth_chart`、`ziwei_timing` 与 `ziwei_rules`，完整输入与字段视图见 [ziwei_birth_chart 合同](../../contracts/ziwei_birth_chart.json)、[ziwei_timing 合同](../../contracts/ziwei_timing.json) 与 [ziwei_rules 合同](../../contracts/ziwei_rules.json)。

## 工具速查

| 工具名（MCP / CLI） | REST 路由（`POST`） | 用途 | 调用合同 |
| --- | --- | --- | --- |
| `ziwei_birth_chart` | `/api/ziwei/birth-chart` | 本命十二宫、星曜、五行局、飞星四化与古典格局 | [ziwei_birth_chart.json](../../contracts/ziwei_birth_chart.json) |
| `ziwei_timing` | `/api/ziwei/timing` | 大限、童限、小限、流年、流月、流日、流时与批量运限 | [ziwei_timing.json](../../contracts/ziwei_timing.json) |
| `ziwei_rules` | `/api/ziwei/rules` | 紫微斗数流派、四化与星曜亮度规则查询 | [ziwei_rules.json](../../contracts/ziwei_rules.json) |

## 核心规则与口径

### 流派、三盘与四化

- `school` 支持 `default`（软件三合基线）、`zhongzhou`（中州派：年支定命主、阴男阳女天伤天使互换、单星截空、大耗/龙德/劫杀、岁破）、`quanshu`（全书卷二摘录）与 `feixing`（飞星/钦天四化矩阵与来因宫）。
- `astro_type` 支持 `heaven`（天盘，命宫起盘）、`earth`（地盘，身宫为命宫重排）与 `human`（人盘，福德宫为命宫重排）。
- `sihua_source` 支持 `rule_profile`、`iztro_2_5_8`、`quanshu_v2`、`naj_ming_v1`、`feixing_liang` 与 `qintian`。
- `brightness_source` 支持 `rule_profile`、`iztro_2_5_8`、`quanshu_v2_selected_table`、`ziwei_doushu_qs`、`ziwei_doushu_xd1`、`ziwei_doushu_zz` 与 `ziwei_doushu_xd2`。

### 时钟、分日与岁序

- `day_divide` 支持 `current`（晚子 23:00–23:59 算当日）与 `forward`（晚子算次日早子，农历日序、流日/流时天干及虚岁换岁同步翻日）。
- `year_divide` 支持 `normal`（正月初一换年，默认）与 `exact`（立春换年）。
- `horoscope_divide` 支持 `normal`（农历月建，默认）与 `exact`（节气月建）；`leap_month_policy` 统一覆盖本命与目标流月闰月规则（`split_at_day_15` / `all_current_month` / `all_next_month`）。
- `age_divide` 支持 `normal`（农历新年换岁）与 `birthday`（农历生日换岁）；`birth_utc_offset` / `analysis_utc_offset` 可在夏令时重复钟时下消歧。

## 输出与视图

- **本命盘（`ziwei_birth_chart`）**：返回 `ming_gong`、`shen_gong`、`laiyin_gong`、`zidou_branch`、`wuxing_ju`、`daxian_direction`、`sihua`、`chart_masters`、`calendar_cycles`、`void_systems`、`flying_sihua`（十二宫飞星四化、离心自化、向心自化、忌冲与禄转忌/忌转忌）及 36 项确定性古典 `named_patterns`。
- **运限盘（`ziwei_timing`）**：返回 `nominal_age`、`doujun_branch`（流年斗君）、1–6 岁激活态 `childhood_limit`（一命二财三疾厄，四岁夫妻五福德，六岁官禄）及 `scopes`（大限、小限、流年、流月、流日、流时）；并通过统一 `omit_views` 与 `include`/`fields` 提供 `decadal_list`、`yearly_list`、`monthly_list` 批量运限速览（传入时间窗时按跨度自动展开）。

## 调用示例

预检输入参数与可选视图：

```bash
uv run --extra dev fatebridge discover ziwei_birth_chart ziwei_timing ziwei_rules --detail brief
```

运行本命与运限计算（默认省略的视图可通过 `--include` 按需展开）：

```bash
uv run --extra dev fatebridge ziwei_birth_chart \
  --birth-year 1990 --birth-month 5 --birth-day 15 \
  --birth-hour 10 --birth-minute 30 --birth-timezone Asia/Shanghai --gender male
```
