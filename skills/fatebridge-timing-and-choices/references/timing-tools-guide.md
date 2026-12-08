# 阶段运势与择日工具速查指南

## 1. 各时间尺度推运工具一览

| 工具 (`tool`) | 精确生时要求 | 核心输入控制 | 关键返回字段与视图 (`include`) |
| :--- | :--- | :--- | :--- |
| `cross_tradition_timeline` | 支持未知生时，自动降级 | `window_start`, `window_end`（不超过 10 年）, `traditions` | `events`（按 UTC 排序事件流）, `coverage`, `unavailable_traditions` |
| `bazi_timing` | 支持未知生时（三柱） | `scope`: `comprehensive`, `luck_cycles`, `yearly`, `monthly`, `daily`, `hourly`; `year_boundary_policy` (`lichun`\|`gregorian`) | `dayun`, `liunian`, `liuyue`, `liuri`, `element_effects`; 视图: `interactions`, `element_effects`, `layer_details`, `birth_time_sensitivity`, `dayun_boundary_ranges` |
| `ziwei_timing` | 支持未知生时，并列候选 | `scopes`: `["decadal","minor_limit","yearly","monthly","daily","hourly"]`; `horoscope_divide`, `age_divide` | `stacked_sihua`, `doujun_branch`, `scopes`; 视图: `palace_map`, `flowing_stars`, `mutagen_links`, `yearly_list`, `monthly_list`, `decadal_list` |
| `transit_chart` | 支持未知生时，无宫位强调 | `transit_bodies`, `orb_limit`, `window_start`, `window_end`（超 366 天限外行星） | `house_emphasis`, `aspects`, `exact_aspects`, `ingresses`, `aspect_events`; 视图: `transit_reference`, `natal_reference` |
| `western_return` | 必须精确生时 | `return_type`: `solar`, `lunar`, `planetary` | `return_datetime`, `ascendant_natal_house`, `lord_of_year`, `muntha`, `returns_in_window`; 视图: `natal_reference` |
| `hellenistic_timing` | 必须精确生时 | `technique`: `profection`, `zodiacal_releasing`, `firdaria`, `decennials`; `lots` (`spirit`\|`fortune`\|`eros`) | `activated_house`, `lord`, `current_major`, `current_sub`; 视图: `timeline`, `sublevels`, `level_1_timeline` 至 `level_4_timeline`, `peak_signs` |
| `western_progression` | 必须精确生时 | `technique`: `solar_arc`, `secondary_progression` | `arc_degrees`, `aspects`, `aspect_events`, `annual_profection`; 视图: `natal_reference` |
| `primary_directions` | 必须精确生时 | `mode`: `table`, `chart`; `pd_method`, `pd_time_key` | `current_window`, `exact_window`, `directed_houses`; 视图: `timeline`, `windows`, `significators` |
| `western_timing` | 必须精确生时 | `techniques`: 组合列表（超 366 天不含 `transit`） | `returns`, `time_lords`, `transits`; 视图: `solar_return_detail`, `secondary_progression`, `solar_arc`, `zodiacal_releasing`, `firdaria_timeline` |
| `western_lifespan_technique` | 必须精确生时 | `technique`: 12 种生命周期技法，例如 `age_point` 固定 Koch 且不超过 72 年 | `active_planet`, `bands`, `stages`, `parallels`; 视图: `phase_ingresses`, `subperiods`, `activations`, `parallels` |
| `vimshottari_dasha` | 支持未知生时 | `dasha_depth` (2 到 6), `ayanamsa`, `year_basis` | `birth_balance`, `current_major`, `current_sub`, `timeline`; 视图: `timeline`, `subdivisions`, `birth_time_sensitivity`, `yogini`, `ashtottari`, `chara` |
| `solar_term_timeline` | 必须精确生时 | `analysis_year` | `jieqi_timeline`; 视图: `solar_terms`, `timeline_details`, `analysis_clock` |

## 2. 择日与反查工具参数速查

### `almanac_window`

- `start_date` 与 `end_date` 指定扫描区间，默认 `max_days=60`，最大 366 天。
- `subject_year_branch`、`subject_day_branch` 与 `exclude_clash_branches` 使用地支小写拼音（`zi`, `chou`, `yin`, `mao`, `chen`, `si`, `wu`, `wei`, `shen`, `you`, `xu`, `hai`）。
- `jianchu_in` 与 `exclude_jianchu` 过滤十二建除（`jian`, `chu`, `man`, `ping`, `ding`, `zhi`, `po`, `wei`, `cheng`, `shou`, `kai`, `bi`）。
- 可选 `huangdao_only: true` 或 `only_solar_term_days: true`，按需展开 `flying_star_grid`、`pillar_details` 和 `jie_transition_details`。

### `date_window_search`

适合同时结合中西方条件的日期筛选，例如黄历不冲属相且避开水星逆行和月亮空亡。关键参数为 `start_date`、`end_date`、`granularity`（`day`、`shichen` 或 `hour`）、`almanac`、`western`、`vedic` 和 `max_results`。

### `western_event_chart`（`event_kind="election"`）

用于查找小时级吉时窗口，例如签合同、搬家或发布上线。必传 `event_kind="election"`、`analysis_year`、`analysis_month`、`analysis_day`、`analysis_hour` 和 `analysis_place`，搭配 `topic_id`（`marriage`、`business`、`move_in`、`buy_property`、`contract`、`travel`、`job_hunt` 或 `general`）与 `search_window_hours`（0 到 168）。

## 3. 解读运势波动的表达要点

- 遇到冲太岁、刑冲合害、土星硬相位或化忌叠冲时，不要写成诸事不宜或注定受阻。改写为变动频率和决策压力较高的窗口，提醒用户做决定前多核对一次事实并为日程留出余量。
- 遇到变化信号较少的平稳阶段时，不要写成毫无起色。改写为适合整理秩序、恢复精力和巩固基础技能的积累期。
