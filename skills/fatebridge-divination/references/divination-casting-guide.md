# 具体事件占卜与起卦工具速查

## 1. 六爻 (`liuyao`) 参数与按需视图

- 必填基准时间参数为 `analysis_year`、`analysis_month`、`analysis_day` 和 `analysis_hour`，即使输入铜钱或已有卦码也要传入以确定月建和日辰。
- `method` 支持 `auto`、`coin` 或 `time`。使用铜钱或显式卦象时，可传 `coins`（6 个 6 到 9 整数，6 为老阴，7 为少阳，8 为少阴，9 为老阳）、`seed`、`gua_code` 加 `changed_code`，或 6 条 `lines`。
- 聚焦用神需注意互斥约束。`focus_kind` 取 `month` 或 `day` 时，禁止传 `focus_line`；取 `visible`、`changed` 或 `hidden` 时，必须传 `focus_line`（1 到 6）或 `focus_kinship`（`parent`、`sibling`、`offspring`、`wealth`、`official_ghost`）之一。
- 传 `timing_days`（0 到 60）扫描近期应期，配合 `include=["line_diagnostics", "timing_candidates", "classical_and_calendar"]`。

## 2. 梅花易数 (`meihua`) 与四卦组合 (`four_gua_combination`)

- `meihua` 支持 `mode="time"`（公历时刻起卦）和 `mode="explicit"`（必须传 `casting`，如 `ObjectCount`、`SoundGroups`、`TextStrokes`、`SingleCharacter` 或 `ExistingCast`；具体嵌套字段调用前先查 `discover_tools(tool="meihua", detail="full")`）。
- 默认返回 `base_hexagram`、`mutual_hexagram`、`changed_hexagram`、`body_trigram`、`use_trigram`、`body_use_relation` 与 `stage_relations`。查看卦爻辞与古籍细则传 `include=["classical", "line_oracles"]`。
- `four_gua_combination` 仅在用户明确提供 `taiyin`、`taiyang`、`shaoyang` 和 `shaoyin`（八经卦拼音 `qian`、`dui`、`li`、`zhen`、`xun`、`kan`、`gen`、`kun`）时调用，不得随机填充。

## 3. 占星骰 (`astrology_dice`)

- 必填三要素为 `planet`、`sign` 和 `house`（1 到 12）。
- 可选传 `question`、`planet_set`（`modern` 或 `classical`）和 `house_system`。如需叠加真实天象背景，必须同时给全 `analysis_year`、`analysis_month`、`analysis_day`、`analysis_hour`、时区和坐标。
- 展开视图使用 `include=["dice_diagram", "astronomical_context"]`。

## 4. 三式与西占卜卦盘

| 工具 (`tool`) | 核心默认输出 | 常用展开视图 (`include`) | 使用注意 |
| :--- | :--- | :--- | :--- |
| `qimen` | `palaces`, `zhifu`, `zhishi`, `dun_type`, `ju_text`, `patterns` | `palace_details`, `assessment`, `hidden_stems` | 流派异文列在 `source_disagreements` 中 |
| `liuren` | `four_lessons`, `three_transmissions`, `month_general`, `patterns` | `board`, `relations`, `calendar_basis` | `mode="yearly_timing"` 支持结合生年算行年课 |
| `jinkou` | `overview`, `rows`, `motions`, `patterns`, `use_evidence` | `interactions`, `patterns`, `natal_courses` | 可传地分地支拼音 `di_fen` |
| `taiyi` | `core_board`, `taiyi_palace`, `wenchang_palace`, `pattern_summary` | `gates_and_patterns`, `cycles`, `solar_anchors` | `calculation_mode` 支持 `year`、`month`、`day`、`hour`、`minute` 与 `fate` |
| `sanshi_combined_chart` | 并列返回 `qimen`、`liuren`、`taiyi` 与 `synthesis` | `qimen_board`, `liuren_board`, `taiyi_gates`, `synthesis_details` | 引擎不作联合吉凶投票，解读时也不要编造胜率 |
| `western_event_chart` | `significators`, `perfection`, `radicality`, `unresolved_factors` | `significators_details`, `perfection_and_lunar`, `radicality_details`, `planets` | `event_kind="horary"` 必须提供 `analysis_place` 或经纬度，并可传 `category` |
| `suzhan` | `sukuyo`（当日 27 宿、七曜与事项条文） | `diagram`, `astronomy`, `activity_and_doctrines` | 可传 `activity`（如 `social`、`marriage`、`travel`、`commerce`、`study`） |
