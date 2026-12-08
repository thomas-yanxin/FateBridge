# 本命工具输出消费与转译对照

## 1. 八字命盘 (`bazi_birth_chart`)

默认返回核心字段包含：

- `four_pillars` 记录四柱干支，未知生时时 `hour` 为 `null`。
- `day_master` 包含日主天干、五行、阴阳、月令状态与根气（`stem`、`element`、`polarity`、`month_phase`、`in_season`、`vigorous_roots`）。
- `ten_gods` 与 `element_distribution` 反映十神结构与五行比重。
- `structure_profile` 给出格局认定（`dominant_structure`、`formation_status`、成败破救）。
- `person_info.time_adjustment` 记录真太阳时与历史夏令时修正，方便向用户解释定盘时间依据。

按需视图建议传入 `include`：

- `strength_model` 展开身强弱判定、`favorable_elements`（喜用神）、`avoid_elements`（忌神）、调候与通关元素。
- `patterns` 展开三合、半合、六冲、六害与暗合互动。
- `structure_details`、`shensha`、`three_origins` 和 `timing_overview` 按问题需要展开。

转译时把用神和忌神解释为让人恢复平衡或容易耗神的环境与行动习惯，把冲合解释为内在两种需求之间的动态拉扯。

## 2. 紫微斗数 (`ziwei_birth_chart`)

默认输出包括 `ming_gong`（命宫）、`shen_gong`（身宫）、`wuxing_ju`（五行局）、`laiyin_gong`（来因宫）、`sihua`（生年四化）与 `named_patterns`。

按需展开 `palaces` 查看完整 12 宫主星、辅煞星与空宫借星；展开 `flying_sihua` 查看 12 宫飞星四化互入；按需加 `void_systems` 与 `calendar_basis`。解读重点放在命宫、身宫、福德宫（情绪消化方式）、官禄宫、财帛宫和夫妻宫，生年四化分别对应天生顺手资源（禄）、掌控推进力（权）、理性声誉（科）与容易拧巴在意的领域（忌）。

## 3. 西方占星 (`astrology_chart` 与 `western_specialized_chart`)

默认返回太阳、月亮、上升及个人行星落座与核心相位。未知生时情况下 `angles` 为 `null`，且 `unavailable_fields` 包含 `ascendant`。

按需展开 `houses`（宫位与宫主星）、`dignity`（庙旺落陷与互容）、`aspect_evidence`、`minor_aspects`、`fixed_stars` 与 `classical_details`。转译时把太阳讲成自我认同与想活出的样子，把月亮讲成情绪安全感与亲密需要，把上升讲成进入陌生环境的应对方式，把硬相位讲成需要花精力整合的张力与动力。

## 4. 人类图 (`human_design`)

默认输出包含类型与内在权威、`profile`（人生角色）、`bodygraph`（定义类型与通道中心）与 `incarnation_cross`（轮回交叉）。未知生时条件下返回 `invariant_gates`、`invariant_channels`、`invariant_centers` 以及 `type_candidates`、`authority_candidates` 和 `profile_candidates`。

可按需展开 `bodygraph_details`、`activations`、`depth_evidence`、`birth_time_sensitivity` 与 `cycle_context`。重点落地到策略与内在权威如何减少决策内耗，以及空白中心容易吸收周围人情绪的地方。

## 5. 玛雅历 (`mayan_calendar`) 与生命灵数 (`numerology`)

两者均只需公历或农历出生日期，不依赖出生时辰，适合未知生时场景。

- `mayan_calendar` 在 `natal` 中返回 `Kin` 编号、太阳图腾、银河调性（1 到 13）、主波符、五维力量神谕与城堡。查看 52 年流年流日周期传 `include=["destiny_cycle"]`。
- `numerology` 返回 `life_path`（主命数）、`talent_digits`（天赋数）、`natal_grid`（九宫格与连线）、`life_code_triangle`（五层倒三角生命密码）、`birthday_number` 与 `attitude_number`。分析姓名数字传 `full_name` 并展开 `include=["letter_breakdown"]`，查看生命周期传 `include=["lifespan_cycles"]`。

## 6. 印度占星 (`vedic_chart`) 与七政四余 (`guolao_chart`)

- `vedic_chart` 使用整宫制与恒星黄道（默认 Lahiri 岁差），重点看月亮星座、`nakshatras`（27 月宿）、`d9`（婚姻与深层分盘）与 `d10`（事业分盘）。未知生时时聚焦月宿不变项。
- `guolao_chart` 重点读取 `life_palace`、`body_palace`、赤经 28 宿（`palaces_and_mansions`）、`hua_yao`（十干化曜）与 `dongwei`（洞微大限）。

## 7. 生时校正 (`birth_time_rectification`)

适用于用户仅知道出生日期或大概时段的情况。引导用户提供 2 到 5 条可核验的人生大事（`life_events`，格式如 `[{"date": "2018-06-15", "label": "毕业或更换城市"}]`），并展开 `include=["candidates", "event_hits"]`。

解读时向用户并列展示 `invariant_markers`（全天不变的底色）、`discriminating_axes`（不同时辰真正产生变化的关键轴，如上升星座、命宫与时柱）以及各时辰槽位在事件上的客观命中结果。由用户本人结合过往体感确认，不要替用户强行选定单一时辰。
