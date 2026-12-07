---
name: fatebridge
description: Deterministic pan-metaphysics and psychometrics calculation engine (BaZi, Ziwei, Western/Vedic/Guolao astrology, Human Design, Mayan, Numerology, Qimen, Liuren, Liuyao, Meihua, Taiyi, FengShui, Zeji, Psychometrics) over MCP, REST, CLI, and Python SDK.
---

# FateBridge

FateBridge is a deterministic calculation engine. It outputs compact structured facts only—never prose summaries, subjective auspiciousness scores, or life advice.

## First-Principles Rules

1. **Never fabricate unknown birth time.** Never guess `12:00` or default hours when the user does not know their birth time. Pass `birth_time_unknown=true` (or narrow range `birth_time_window=["HH:MM", "HH:MM"]`) on supported tools, or call `birth_time_rectification` to compare discrete shichen candidates and life-event hits.
2. **Never mentally convert lunar dates.** Pass `birth_calendar="lunar"` (+ optional `birth_is_leap_month`) directly on `SubjectProfile` / supported birth requests, or call `lunar_to_solar` first (`is_leap_month` omitted/`null` surfaces leap-month ambiguity as `status="partial"` + `candidates[]`) and pipe `solar_date` into downstream calls via `$from` in `run_batch`.
3. **Never collapse `partial` or `conflicts`.** Tools report `status="complete"` when fully resolved and `status="partial"` when constrained (`unavailable_fields`, `coverage`, or tradition `conflicts`). Report exact known invariants vs. unknown ranges/candidates separately; never turn missing data into negative claims or merge cross-tradition facts into a single verdict score.
4. **Never pass `use_true_solar_time=true` without resolved coordinates/timezone.** Supply `birth_place` or both `birth_longitude` + `birth_latitude` (with timezone or explicit offset), or omit `use_true_solar_time`. `astrology_chart`, `transit_chart`, and `relationship_chart` (`compare`/`composite`/`influence`) support geocentric unknown-time/`birth_time_window` calculation with `birth_timezone` alone (`angles=null`, `houses=[]`); `timespace`/`marks`, `astrocartography`, `horary`, `election`, and `mundane_ingress` always require coordinates and never guess defaults.
5. **Only retry `retryable=true` errors.** On `isError=true` / `error_code`, fix inputs from `issues[].path`, `issues[].code`, and `issues[].constraints`.

## Tool Routing Decision Tree

1. **Discover first (`discover_tools`):**
   - Unknown tool name -> call `discover_tools()` (index by family/tradition/intent) or filter by `intent`, `tradition`, `input_mode`, or keyword `q`.
   - Unknown parameters -> call `discover_tools(tool="<name>")` (default `detail="brief"` contract) or `detail="full"` for complete JSON Schema + `example_input`. Inspect batch contract via `discover_tools(tool="batch")`.
2. **Lunar date input:**
   - Either specify `birth_calendar="lunar"` (+ optional leap-month flag via `birth_is_leap_month`) natively in `run_batch` profiles or `BirthDateShorthand` inputs, or call `lunar_to_solar` first and pipe resolved fields via `$from`.
3. **Birth time unknown or uncertain:**
   - Need natal/timing/compatibility facts without hour -> set `birth_time_unknown=true` (or narrow range via `birth_time_window`) on `bazi_birth_chart`, `bazi_timing`, `ziwei_birth_chart`, `ziwei_timing`, `ziwei_compatibility`, `relationship_chart`, `astrology_chart`, `transit_chart`, `vedic_chart`, `vimshottari_dasha`, `vedic_compatibility`, `sukuyo_compatibility`, `human_design`, `cross_tradition_timeline`, `liuren` (`yearly_timing`), or `suzhan`.
   - Need to compare candidate birth hours -> `birth_time_rectification` (`traditions`: `bazi`/`ziwei`/`western`/`vedic`/`human_design`, supports lunar dates and `birth_time_window`, optional `start_hour`/`end_hour`, optional `life_events`; full-day scans include 13 slots with `23:30` 晚子 and split intra-shichen 节 crossings for BaZi).
4. **Date selection / Almanac window / Reverse search:**
   - `almanac_window` (`start_date`, `end_date` up to 366 days, or up to 3,660 days when filtering by `day_pillar_in` or `lunar_month`+`lunar_day`; supports `jianchu_in`, `exclude_jianchu`, `huangdao_only`, `exclude_clash_branches`, `only_solar_term_days`, `day_pillar_in`, `day_stem_in`, `day_branch_in`, `month_branch_in`, `mansion_28_in`, `lunar_month`, `lunar_day`, `subject_year_branch`/`subject_day_branch`).
   - `date_window_search` (cross-tradition `day`/`shichen`/`hour` reverse lookup combining `almanac`, `western` signs/retrograde/moon phases/aspects/lunar void-of-course, and `vedic` Panchanga/sidereal signs).
5. **Timing & multi-tradition alignment:**
   - Cross-tradition chronological timeline (<= 10 years) -> `cross_tradition_timeline`.
   - Single-tradition timing -> `bazi_timing` (`scope`: `comprehensive`/`luck_cycles`/`yearly`/`monthly`/`daily`/`hourly`), `ziwei_timing`, `western_timing`, `western_lifespan_technique`, `hellenistic_timing` (`profection`/`zodiacal_releasing`/`firdaria`/`decennials`), `western_return` (`solar`/`lunar`/`planetary`), `western_progression` (`solar_arc`/`secondary_progression`), `primary_directions` (`table`/`chart`), `transit_chart`, `vimshottari_dasha`.
6. **Compatibility / Pair analysis:**
   - `bazi_compatibility` (BaZi), `relationship_chart` (Western synastry/composite), `sukuyo_compatibility` (27 Mansions), `vedic_compatibility` (8-Koota Ashtakoota + unknown-time Moon invariance), `ziwei_compatibility` (bidirectional flying Sihua + palace overlay), `psychometrics_compare` (paired scale deltas) — (supports `person1_birth_date`/`person2_birth_date`, or `inner_birth_date`/`outer_birth_date` on `relationship_chart`, or shared `subjects` in `run_batch`).
7. **Divination / Spatial / Psychometrics:**
   - `qimen`, `liuren` (`mode`: `chart`/`yearly_timing`), `jinkou`, `liuyao`, `meihua` (`mode`: `time`/`explicit`), `taiyi`, `western_event_chart` (`event_kind`: `horary`/`election`/`mundane_ingress`), `western_specialized_chart` (`chart_kind`: `thirteen_sector`/`hellenistic`/`hamburg_midpoint`/`harmonic`), `fengshui_assess`, `fengshui_flying_stars` (`scope`: `annual`/`monthly`/`house_chart`), `fengshui_school_analysis` (`school`: `bazhai`/`jinsuo`), `gua_lookup`, `mayan_calendar`, `numerology`, `ipip_big_five`, `jungian_type`, `enneagram`, `romantic_competence`.

## Token Discipline & Transport

- **Prefer `run_batch` for >= 2 calls or multi-subject analysis:** share `subjects`, `context` (auto-mapped to `analysis_*`), `defaults`, and `as_of`, and pipe prior results via `{"$from": "<call_id>", "path": "<dot.path>"}`. Repeated blocks >= 128 B are hoisted into `shared` (`{"$ref": "#/shared/<key>"}`).
- **Project aggressively:** pass `fields=["path.a", "path.b"]` when only specific facts are needed; pass `include=["<view_name>"]` only for views listed in `run_metadata.omitted_views`; pass `include=["audit"]` only when rule/ephemeris provenance is required.
- **Transports & auth:** MCP supports `stdio` (default `fatebridge-mcp`) and Streamable HTTP (`fatebridge-mcp --transport streamable-http` or `/mcp` on the REST server `fatebridge-api`). When `FATEBRIDGE_API_KEYS` is configured, send the API key in `X-API-Key` (or `FATEBRIDGE_API_KEY_HEADER_NAME`).
