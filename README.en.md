# FateBridge

<p align="center">
  <img src="assets/fatebridge-banner.png" alt="FateBridge banner with a silver Mobius loop and star trails" width="100%">
</p>

<p align="center">
  <strong>Deterministic Chinese metaphysics, astrology, and psychometrics engine for AI applications</strong>
</p>

<p align="center">
  <a href="README.md">简体中文</a> · English
</p>

<p align="center">
  <a href="https://pypi.org/project/fatebridge/"><img src="https://img.shields.io/pypi/v/fatebridge.svg" alt="PyPI"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue.svg" alt="Python"></a>
  <a href="https://github.com/thomas-yanxin/FateBridge/actions/workflows/ci.yml"><img src="https://github.com/thomas-yanxin/FateBridge/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue.svg" alt="License"></a>
  <a href="https://www.modelscope.cn/mcp/servers/thomas/FateBridge"><img src="https://img.shields.io/badge/ModelScope-MCP%20Server-624AFF.svg" alt="ModelScope MCP Server"></a>
</p>

FateBridge runs local, deterministic calculations for Chinese metaphysics, astrology, and psychometrics. You can call it through MCP, a REST API, a CLI, or a Python SDK. All four surfaces default to structured Markdown charts for humans and agents, and accept `format="json"` (CLI `--format json`, REST `?format=json`) for raw canonical JSON, time conventions, and execution receipts.

FateBridge **0.2.0** exposes 66 business REST routes, `POST /api/batch`, and Streamable HTTP MCP at `/mcp`. Three MCP tools (`discover_tools`, `run_calculation`, and `run_batch`) provide access to 66 capabilities across 14 families. The catalog contains 66 entries, and the CLI runs all 66. Query live schemas with `fatebridge discover`, `GET /api/tools`, or MCP `discover_tools`.

The calculation rules match over 1,200 metaphysics and psychology texts and run in production for tens of millions of users.

## Quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.10 or newer. To use the CLI, MCP server, or REST API, install the package first. Then check the installed version and MCP connection.

```bash
uv tool install --python 3.12 "fatebridge==0.2.0"
fatebridge --version
fatebridge doctor --mcp
```

To import the SDK in a Python project, run `uv pip install "fatebridge==0.2.0"` in the project's virtual environment. For development, install from source and use `uv run fatebridge` to run the checkout.

```bash
git clone https://github.com/thomas-yanxin/FateBridge.git
cd FateBridge
uv sync --extra dev
uv run --extra dev fatebridge doctor
```

Without external ephemeris files, calculations that fall back to the Moshier model set `run_metadata.ephemeris_model="moshier"` and `engine_is_approximate=true`. Run `fatebridge doctor` to check ephemeris search paths and local data.

### Check daylight saving time and true solar time

Run the following `bazi_birth_chart` command to check how historical daylight saving time and Urumqi's longitude affect the hour pillar:

```bash
fatebridge bazi_birth_chart \
	--birth-year 1986 --birth-month 5 --birth-day 4 \
	--birth-hour 23 --birth-minute 30 --gender male \
	--birth-place 乌鲁木齐 --birth-timezone Asia/Shanghai \
	--fields status four_pillars time_algorithm person_info.time_adjustment \
	--format json
```

The output excerpt below includes the four pillars and clock corrections:

```json
{
	"status": "complete",
	"time_algorithm": "true_solar_time",
	"four_pillars": {
		"year": {"stem": "丙", "branch": "寅"},
		"month": {"stem": "壬", "branch": "辰"},
		"day": {"stem": "戊", "branch": "申"},
		"hour": {"stem": "壬", "branch": "戌"}
	},
	"person_info": {
		"time_adjustment": {
			"applied": true,
			"timezone": "Asia/Shanghai",
			"resolved_place": "乌鲁木齐",
			"longitude": 87.613977,
			"longitude_correction_minutes": -129.54,
			"equation_of_time_minutes": 3.24,
			"daylight_saving_minutes": 60.0,
			"total_correction_minutes": -186.3
		}
	}
}
```

FateBridge detects 1986 China daylight saving time and subtracts `60.0` minutes. It resolves Urumqi's coordinates offline for a `-129.54` minute longitude offset and adds `3.24` minutes for the equation of time. The `-186.3` minute shift moves the 23:30 civil clock time back to the `壬戌` hour instead of into the next day's Zi hour.

### MCP, REST, and Python SDK

After installation, choose an interface:

- To start the standalone stdio MCP server, run `fatebridge-mcp`.
- To start the REST API and mount Streamable HTTP MCP at `/mcp`, run `fatebridge-api`.
- To call the Python SDK, import `fatebridge` and call `fatebridge.run`:

```python
import fatebridge

result = fatebridge.run(
	"bazi_birth_chart",
	{
		"birth_year": 1990,
		"birth_month": 5,
		"birth_day": 15,
		"birth_hour": 10,
		"birth_minute": 30,
		"gender": "male",
		"birth_place": "北京",
		"birth_timezone": "Asia/Shanghai",
	},
	fields=["day_master.stem", "day_master.element", "day_master.polarity"],
	format="json",
)
```

Both the mounted `/mcp` endpoint and `fatebridge-mcp --transport streamable-http` are stateless, so any worker can handle each request. Clients that require a handshake still send `initialize`, and the server omits `Mcp-Session-Id` in the response. Standalone GET event streams return HTTP 405. Send tool requests over POST.

### Tool discovery and batch execution

Run `fatebridge discover` to inspect available tools:

```bash
fatebridge discover --input-mode event_clock
fatebridge discover bazi_birth_chart vedic_chart --detail brief
```

A single batch request runs up to 64 calculations against a shared context. Pass the following JSON payload to `fatebridge batch --request-file -`, MCP `run_batch`, or `POST /api/batch`:

```json
{
	"subjects": {
		"p1": {
			"gender": "male",
			"birth_year": 1990,
			"birth_month": 5,
			"birth_day": 15,
			"birth_hour": 10,
			"birth_minute": 30,
			"birth_timezone": "Asia/Shanghai",
			"birth_place": "北京"
		},
		"p2": {
			"gender": "female",
			"birth_year": 1992,
			"birth_month": 3,
			"birth_day": 2,
			"birth_hour": 8,
			"birth_minute": 30,
			"birth_timezone": "Asia/Shanghai",
			"birth_place": "北京"
		}
	},
	"context": {
		"analysis_year": 2026,
		"analysis_month": 10,
		"analysis_day": 12,
		"analysis_hour": 12,
		"analysis_timezone": "Asia/Shanghai",
		"analysis_place": "北京"
	},
	"calls": [
		{"id": "bazi", "tool": "bazi_birth_chart", "subject": "p1", "fields": ["four_pillars", "day_master"]},
		{"id": "compat", "tool": "bazi_compatibility", "subjects": ["p1", "p2"], "arguments": {"relationship_type": "marriage"}, "fields": ["natal_contexts", "cross_chart_relations"]},
		{"id": "qimen", "tool": "qimen", "include": ["hidden_stems"]},
		{"id": "minggua", "tool": "fengshui_minggua", "subject": "p1"}
	]
}
```

## Uncertainty and school divergences

FateBridge avoids hidden defaults through three explicit rules:

- FateBridge never guesses unknown birth times or missing coordinates. If you omit `birth_hour` without `--birth-time-unknown`, the call fails with `validation_error`. If you pass `--birth-time-unknown`, the call returns `status="partial"`, lists `unavailable_fields`, and points you to `birth_time_rectification`.
- Competing school conventions remain explicit request parameters. Tools expose `zi_hour_policy`, `natal_leap_month_policy`, `day_divide`, `sihua_source`, `brightness_source`, and `bazi_source_comparison`. When sources disagree, the output returns `conflicts`.
- Deterministic computation stays separate from interpretation. Outputs tag their domain with `epistemic_class`. This distinguishes symbolic calendars such as `symbolic_calendrical` from psychometric scales.

<details>
<summary>Show a live partial-status output for an unknown birth time</summary>

```bash
fatebridge bazi_birth_chart \
	--birth-year 1990 --birth-month 5 --birth-day 15 \
	--birth-time-unknown --gender male \
	--birth-place 北京 --birth-timezone Asia/Shanghai \
	--fields status four_pillars \
	--format json
```

```json
{
	"status": "partial",
	"four_pillars": {
		"year": {"stem": "庚", "branch": "午"},
		"month": {"stem": "辛", "branch": "巳"},
		"day": null,
		"hour": null
	},
	"run_metadata": {
		"clock_timezones": ["Asia/Shanghai"],
		"unavailable_fields": [
			"hour_pillar",
			"day_master.strength",
			"favorable_elements",
			"dominant_structure",
			"day_pillar",
			"element_distribution"
		],
		"next_tools": ["birth_time_rectification"]
	}
}
```

</details>

### Checking face and palm readings

`face_reading` and `palm_reading` take structured observations. Use the subject’s own left and right after correcting mirrored photos. Submit one hand per call for shape, regions and lines. A batch can contain both calls. One call can record patterns for all ten fingers. The tools accept observations marked `image_observed` and do not process images. Check `candidate_only`, `unavailable_fields` and `conflicts` before interpreting results.

Measure five horizontal spans in one unit at eye level. Start at the subject’s left facial edge and continue through the left outer, left inner, right inner and right outer eye corners to the right facial edge. With `five_eyes={"left_temple":16,"left_eye":19,"intercanthal":25,"right_eye":22,"right_temple":18}`, the inner corners are 25% of the total width apart. Equal fifths serve only as a geometric reference.

Nominal age defaults to the difference in Gregorian years plus one. Supply both full Gregorian dates and set `nominal_age_basis="lunar_new_year"` to count years at Lunar New Year. For facial sites, `age_system="completed_age"` uses completed birthdays. The default twelfth palace remains the parents palace. Set `twelfth_palace_school="appearance_palace"` for the appearance palace in 十二宫诀.

Use `mount_observations=[{"mount_id":"sun","prominence":"prominent"}]` to record the Mount of the Sun below the ring finger. See `reference_tables.western_mounts` for eight mounts and the Plain of Mars from Cheiro’s Plate XII. The trigram layout uses separate observations in `trigram_observations`.

Both fixed palm timing tables and their age windows are project conventions. For `timing_school="benham_saturn_crossings"`, measure along the fate line from the wrist crease to the base of the middle finger. Record the fractions at the head and heart lines only when both are normally placed. For example, `saturn_crossings={"head_ratio":0.4,"heart_ratio":0.55,"normally_placed":true}` maps the crossings to ages 30 and 45. FateBridge uses linear interpolation between anchors. Fully merged head and heart lines disable separate timing and reverse lookup for those lines. They also preclude distinct Benham crossings. See `line_timing.withheld_events` for reasons and original event indices.

Use `include=["classical_citations","reference_tables","audit"]` to inspect rules, sources and editions. For tables alone, pass `include_reference_tables=true`. Evidence labels distinguish `quotation`, `paraphrase` and `project_convention`. The tools support the study of traditional systems. Individual predictions have no validated accuracy here.

## Edge cases handled by default

This table compares common charting libraries with FateBridge on production edge cases:

| Edge case | Typical library behavior | FateBridge behavior |
|---|---|---|
| 1986 to 1991 China DST | Ignores historical DST and shifts charts by one hour | Detects historical DST intervals and reports `daylight_saving_minutes` |
| True solar time and places | Uses civil zone time or calls external geocoding APIs | Resolves 9,935 places offline with longitude and equation-of-time offsets, and never guesses omitted places |
| Zi hour, leap months, and schools | Hardcodes one school or drops disagreements | Exposes `zi_hour_policy`, `day_divide`, `natal_leap_month_policy`, `sihua_source`, `brightness_source`, and `bazi_source_comparison` |
| High-latitude house cusps | Fails silently or distorts Placidus houses | Applies explicit `high_latitude_fallback` rules |
| Unknown time or time windows | Throws an error or defaults silently to noon | Supports `birth_time_unknown` and `birth_time_window`, and returns `status="partial"` with `unavailable_fields` |
| Feng Shui magnetic declination | Treats geographic north as compass north | Calculates declination for each site and year with bundled NOAA WMM2025 |

### Places and birth clocks

When a tool needs a place to supply a missing coordinate or time zone, `ambiguous_place` lists candidates and `conflicting_place_and_coordinates` flags a coordinate mismatch. A single call checks the location inputs it needs. A shared batch profile fills longitude, latitude, and time zone. With all three explicit, the place serves only as a label.

A civil birth record in Xinjiang may use either of two clocks. When the offline catalog identifies Xinjiang and no time zone or UTC offset is supplied, FateBridge assumes Beijing time and adds `xinjiang_clock_assumed_beijing_time` to `run_metadata.warnings`. Pair requests prefix the code with the corresponding person's field prefix. Check the original record and set `birth_timezone` to `Asia/Shanghai` or `Asia/Urumqi` accordingly.

### Combining time windows

`bazi_timing` returns complete periods intersecting the query. Years, days, and hours include both endpoints. Months exclude the end. For adjacent queries with the same subject and rules, convert each row’s `start` and `end` to UTC, deduplicate by that pair, then clip to the reporting interval. Use the timeline bounds for membership. Rounded solar term labels may differ by one microsecond.

`transit_chart` reports event times in UTC and may include fractional seconds. When merging windows, preserve their precision and sort by instant.

## Calculation coverage

All 66 tools belong to 14 families. Run `fatebridge list` or `fatebridge discover` to inspect live schemas. You can combine up to 64 calls across traditions in one `run_batch` or `POST /api/batch` request:

| Domain | Families and tool counts | Covered capabilities |
|---|---|---|
| Chinese metaphysics | `bazi` (3), `metaphysics` (8), `divination` (8), `fengshui` (5), `xiangxue` (2), and `guolao_chart` in `astro` (1) | BaZi natal charts, source comparison, and Chinese zodiac. Ziwei Doushu natal, timing, and rule tables. Da Liuren, Qimen Dunjia, Taiyi, Jinkoujue, and Sanshi. Liuyao, Meihua, Yijing hexagrams, Canping, Heluo, Suzhan, and astrology dice. Feng Shui Minggua, directions, Flying Stars, and site assessment. Physiognomy (`face_reading`: 100-year sites, vertical thirds, horizontal fifths, five-element shapes, twelve palaces, seasonal complexion) and palmistry (`palm_reading`: hand shapes, trigrams/mounts, creases, timing anchors, fingerprints). Guolao Seven Governors |
| Western and Vedic astrology | Western and Vedic tools in `astro` (6), `western_timing` (7), and `western_event` (2) | Western natal, specialized, relationship, and astrocartography charts. Transits, solar and lunar returns, progressions, Hellenistic timing, primary directions, and lifespan techniques. Horary, electional, ingress charts, and sky calendar. Vedic natal charts and Vimshottari Dasha |
| Cross-cultural and calendrical | `human_design` in `astro` (1), `mayan` (1), `numerology` (1), `timing` (10), and `knowledge` (1) | Human Design, Mayan calendar, and Life Numerology. Solar-term timelines, lunar and solar conversions, almanac windows, birth-time rectification, and cross-tradition profiles and timelines. Offline `place_lookup` |
| Psychometrics and compatibility | `psychometrics` (5) and `compatibility` (5) | IPIP Big Five, Jungian type, Enneagram, romantic competence, and psychometric comparisons. BaZi, Sukuyo, Vedic, Ziwei, and cross-tradition compatibility |

## Data sources and classical editions

FateBridge bases its calculations on published standards and verifiable historical editions:

| Layer | Published standards and primary sources | Role in engine |
|---|---|---|
| Astronomical ephemerides and time scales | Derivatives of NASA JPL DE440 and DE441, ERFA 2.0.1 and IAU SOFA, Swiss Ephemeris 2.10.03, and IERS 20 C04 UT1 from Paris Observatory | Solar longitudes, exact solar-term instants, planetary positions, precession, nutation, aberration, and conversions between TDB and UT1 |
| Calendars, geomagnetism, and offline places | Hong Kong Observatory 4,800 published solar-term dates from 1901 to 2100, NAOJ and DDBC historical calendars, NOAA and BGS World Magnetic Model 2025, and 9,935 offline places: 3,602 in China and 6,333 outside China from AreaCity and GeoNames | Solar-term and lunar boundary cross-checks, magnetic declination, and offline coordinate and timezone resolution |
| Classical editions and reference archive | Archival catalog IDs listed in [NOTICE](NOTICE), including *Zengshan Buyi* (`NLC416-12jh005345-45344`), *Zhang Guo Xingzong Daquan* (`10020000001141`), *Heluo Lishu* (`NLC416-13jh000625-42999`), Siku Quanshu *Sanming Tonghui*, *Yuan Shi* 54, Mei Wending *Dongzhi Kao*, and University of Tokyo SAT and CBETA `T1299` (*Xiuyao Jing*). We also cross-checked school divergences against an internal archive of over 1,200 metaphysics and psychology reference books. This archive is not distributed with this repository | Classical calculation rules, stars, and divergent school definitions |
| Psychometric scales | Publicly documented scales (`ipip_big_five`, `jungian_type`, `enneagram`, `romantic_competence`, and `psychometrics_compare`) | Structured scoring decoupled from symbolic traditions with `epistemic_class` |

## Open-source scope

This repository includes calculation code and reference data, and excludes commercial interpretation text:

- Included: the deterministic calculation engine, automated test suites, and offline public-standard datasets for astronomy, calendars, geomagnetism, and places.
- Excluded: LLM interpretation prompts, prose fortune-telling text banks, and copyrighted third-party modern books.

## Verification, contributing, and licensing

Run `uv run --extra dev python -m pytest --collect-only -q tests/` to inspect the live test count. To run the self-contained suite without external ephemeris files, run `uv run --extra dev python scripts/run_ci_checks.py`.

Use these commands for documentation checks, contract tests, and the full CI gate:

```bash
uv run --extra dev python scripts/check_docs.py
uv run --extra dev python -m pytest -q tests/quality/test_documentation_integrity.py tests/quality/test_doc_tool_counts.py
uv run --extra dev python scripts/run_ci_checks.py --full
```

If you report a calculation bug or open a pull request, attach primary-source citations or reproducible input charts. Review [pyproject.toml](pyproject.toml) before editing. Release history appears in [CHANGELOG.md](CHANGELOG.md). Report security vulnerabilities privately under [SECURITY.md](SECURITY.md). Project code uses the Apache-2.0 license in [LICENSE](LICENSE), and third-party notices appear in [NOTICE](NOTICE).
