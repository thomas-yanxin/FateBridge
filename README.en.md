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

FateBridge runs local, deterministic Chinese metaphysics, astrology, and psychometrics calculations over MCP, REST API, CLI, and Python SDK. Every call returns structured facts, time conventions, and execution receipts.

FateBridge **0.1.5** exposes **64 business REST routes**, alongside `POST /api/batch` and Streamable HTTP MCP at `/mcp`. Three MCP tools (`discover_tools`, `run_calculation`, and `run_batch`) provide access to **64 capabilities** across **13 families**. The central catalog contains 64 entries, with 64 available through the CLI. Query live schemas with `fatebridge discover`, `GET /api/tools`, or MCP `discover_tools`.

FateBridge's calculation rules are cross-checked against over **1,200** metaphysics and psychology texts and proven in production at **a scale of tens of millions of users**.

## Quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.10 or newer. For the CLI, MCP server, or REST API, install the package and check its version and MCP connection.

```bash
uv tool install --python 3.12 "fatebridge==0.1.5"
fatebridge --version
fatebridge doctor --mcp
```

To import the SDK in a Python project, run `uv pip install "fatebridge==0.1.5"` in the project's virtual environment. For development, install from source as shown below and use `uv run fatebridge` to run the checkout.

```bash
git clone https://github.com/thomas-yanxin/FateBridge.git
cd FateBridge
uv sync --extra dev
uv run --extra dev fatebridge doctor
```

### Try the two new tools in 0.1.5

February 6, 2024 falls after Lichun and before Lunar New Year. `chinese_zodiac` returns the Dragon (龙) under the first convention and the Rabbit (兔) under the second, with `boundary_conflict=true`.

```bash
fatebridge chinese_zodiac --birth-date 2024-02-06 --birth-timezone Asia/Shanghai \
  --fields lichun.zodiac_zh lunar_new_year.zodiac_zh boundary_conflict
```

Use `sky_calendar` to find new and full moons in a three-day window. The result includes UTC and local times for the full moon on March 3, 2026.

```bash
fatebridge sky_calendar --start-date 2026-03-02 --end-date 2026-03-04 \
  --event-types lunation --fields events
```

Both examples work in a fresh environment. If external ephemeris files are absent and the calculation uses the Moshier approximation, the result reports `run_metadata.ephemeris_model="moshier"` and `engine_is_approximate=true`. Run `fatebridge doctor` to check search paths and data availability.

When upgrading from 0.1.4, use `technique="given_year"` in `western_progression` for the target date chart and annual and monthly profections. `secondary_progression` now uses one day per year. See the [upgrade notes](https://github.com/thomas-yanxin/FateBridge/blob/v0.1.5/CHANGELOG.md) for changes to birth time rectification, CLI readback, and MCP.

### Check daylight saving time and true solar time

This BaZi chart shows how historical daylight saving time and Urumqi's longitude affect the hour pillar.

```bash
fatebridge bazi_birth_chart \
	--birth-year 1986 --birth-month 5 --birth-day 4 \
	--birth-hour 23 --birth-minute 30 --gender male \
	--birth-place 乌鲁木齐 --birth-timezone Asia/Shanghai \
	--fields status four_pillars time_algorithm person_info.time_adjustment
```

This excerpt shows the four pillars and the clock corrections.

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

FateBridge detects 1986 China daylight saving time (`60.0` minutes), resolves Urumqi coordinates offline (`-129.54` minutes), and adds the equation of time (`+3.24` minutes). It shifts the 23:30 civil clock time by `-186.3` minutes to `壬戌` hour instead of rolling over to the next day.

### MCP, REST, and Python SDK

After installation, launch a server or call the engine from Python:

- Start the standalone stdio MCP server with `fatebridge-mcp`.
- Start the REST server (which also mounts Streamable HTTP MCP at `/mcp`) with `fatebridge-api`.
- Call `fatebridge.run` directly from Python:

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
)
```

Both the mounted `/mcp` endpoint and `fatebridge-mcp --transport streamable-http` handle requests statelessly, so each request can reach any worker. Handshake-era clients still send `initialize`, and the server omits `Mcp-Session-Id` in the response. Standalone GET event streams return HTTP 405. Send tool requests over POST.

### Tool discovery and batch execution

Inspect available tools or run up to 64 calculations against a shared context:

```bash
fatebridge discover --input-mode event_clock
fatebridge discover bazi_birth_chart vedic_chart --detail brief
```

Pass the following payload to `fatebridge batch --request-file -`, MCP `run_batch`, or `POST /api/batch`:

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

- Unknown birth times and missing coordinates are never guessed. Omitting `birth_hour` without `--birth-time-unknown` fails with `validation_error`. Passing `--birth-time-unknown` returns `status="partial"`, lists `unavailable_fields`, and points callers to `birth_time_rectification`.
- Competing school conventions remain explicit request parameters. Tools expose `zi_hour_policy`, `natal_leap_month_policy`, `day_divide`, `sihua_source`, `brightness_source`, and `bazi_source_comparison`, and report `conflicts` when sources disagree.
- Deterministic computation stays separate from interpretation. Outputs tag their domain via `epistemic_class`, separating symbolic calendars such as `symbolic_calendrical` from psychometric scales.

<details>
<summary>Show a live partial-status output for an unknown birth time</summary>

```bash
fatebridge bazi_birth_chart \
	--birth-year 1990 --birth-month 5 --birth-day 15 \
	--birth-time-unknown --gender male \
	--birth-place 北京 --birth-timezone Asia/Shanghai \
	--fields status four_pillars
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

## Edge cases handled by default

This table compares typical toy-library defaults with FateBridge behavior on production edge cases:

| Edge case | Typical library behavior | FateBridge behavior |
|---|---|---|
| 1986 to 1991 China DST | Ignores historical DST, shifting charts by one hour | Detects historical DST intervals and reports `daylight_saving_minutes` |
| True solar time and places | Uses civil zone time or calls external geocoding APIs | Resolves 9,935 places offline with longitude and equation-of-time offsets, never guessing omitted places |
| Zi hour, leap months, and schools | Hardcodes one school or drops disagreements | Exposes `zi_hour_policy`, `day_divide`, `natal_leap_month_policy`, `sihua_source`, `brightness_source`, and `bazi_source_comparison` |
| High-latitude house cusps | Fails silently or distorts Placidus houses | Applies explicit `high_latitude_fallback` rules |
| Unknown time or time windows | Throws an error or defaults silently to noon | Supports `birth_time_unknown` and `birth_time_window`, returning `status="partial"` and `unavailable_fields` |
| Feng Shui magnetic declination | Treats geographic north as compass north | Computes site- and year-specific declination using bundled NOAA WMM2025 |

## Calculation coverage

All 64 tools belong to 13 families. Run `fatebridge list` or `fatebridge discover` to inspect live schemas, or combine up to 64 heterogeneous calls in one `run_batch` or `POST /api/batch` request:

| Domain | Families and tool counts | Covered capabilities |
|---|---|---|
| Chinese metaphysics | `bazi` (3), `metaphysics` (8), `divination` (8), `fengshui` (5), and `guolao_chart` in `astro` (1) | BaZi natal charts, source comparison, and Chinese zodiac, Ziwei Doushu natal, timing, and rule tables, Da Liuren, Qimen Dunjia, Taiyi, Jinkoujue, and Sanshi, Liuyao, Meihua, Yijing hexagrams, Canping, Heluo, Suzhan, and astrology dice, Feng Shui Minggua, directions, Flying Stars, and site assessment, plus Guolao Seven Governors |
| Western and Vedic astrology | Western and Vedic tools in `astro` (6), `western_timing` (7), and `western_event` (2) | Western natal, specialized, relationship, and astrocartography charts, transits, solar and lunar returns, progressions, Hellenistic timing, primary directions, and lifespan techniques, horary, electional, ingress charts, and sky calendar, plus Vedic natal charts and Vimshottari Dasha |
| Cross-cultural and calendrical | `human_design` in `astro` (1), `mayan` (1), `numerology` (1), `timing` (10), and `knowledge` (1) | Human Design, Mayan calendar, Life Numerology, solar-term timelines, lunar and solar conversions, almanac windows, birth-time rectification, cross-tradition profiles and timelines, and offline `place_lookup` |
| Psychometrics and compatibility | `psychometrics` (5) and `compatibility` (5) | IPIP Big Five, Jungian type, Enneagram, romantic competence, and psychometric comparisons, plus BaZi, Sukuyo, Vedic, Ziwei, and cross-tradition compatibility |

## Data sources and classical editions

FateBridge anchors its calculations to published standards and verifiable historical editions:

| Layer | Published standards and primary sources | Role in engine |
|---|---|---|
| Astronomical ephemerides and time scales | NASA and JPL DE440 and DE441 derivatives, ERFA 2.0.1 and IAU SOFA, Swiss Ephemeris 2.10.03, and IERS 20 C04 UT1 from Paris Observatory | Solar longitudes, exact solar-term instants, planetary positions, precession, nutation, aberration, and TDB and UT1 conversions |
| Calendars, geomagnetism, and offline places | Hong Kong Observatory 4,800 published solar-term dates from 1901 to 2100, NAOJ and DDBC historical calendars, NOAA and BGS World Magnetic Model 2025, and 9,935 offline places (3,602 in China and 6,333 worldwide from AreaCity and GeoNames) | Solar-term and lunar boundary cross-checks, magnetic declination, and offline coordinate and timezone resolution |
| Classical editions and reference archive | Archival catalog IDs listed in [the third-party notices](NOTICE), including *Zengshan Buyi* (`NLC416-12jh005345-45344`), *Zhang Guo Xingzong Daquan* (`10020000001141`), *Heluo Lishu* (`NLC416-13jh000625-42999`), Siku Quanshu *Sanming Tonghui*, *Yuan Shi* 54, Mei Wending *Dongzhi Kao*, and University of Tokyo SAT and CBETA `T1299` (*Xiuyao Jing*). School divergences were also cross-checked against an internal archive of over 1,200 metaphysics and psychology reference books that is not distributed with this repository | Classical calculation rules, stars, and divergent school definitions |
| Psychometric scales | Publicly documented scales (`ipip_big_five`, `jungian_type`, `enneagram`, `romantic_competence`, and `psychometrics_compare`) | Structured scoring decoupled from symbolic traditions via `epistemic_class` |

## Open-source scope

The repository defines clear boundaries between included artifacts and commercial exclusions:

- The repository ships the deterministic calculation engine, offline public-standard astronomical, calendar, geomagnetic, and place datasets, and automated test suites.
- The repository excludes LLM interpretation prompts, prose fortune-telling text banks, and copyrighted third-party modern books.

## Verification, contributing, and licensing

Run `uv run --extra dev python -m pytest --collect-only -q tests/` to inspect the live test count, and run `uv run --extra dev python scripts/run_ci_checks.py` to execute the self-contained suite without external ephemeris files.

Run the documentation checks, contract tests, and full CI gate:

```bash
uv run --extra dev python scripts/check_docs.py
uv run --extra dev python -m pytest -q tests/quality/test_documentation_integrity.py tests/quality/test_doc_tool_counts.py
uv run --extra dev python scripts/run_ci_checks.py --full
```

When reporting convention bugs or opening pull requests, attach primary-source citations or reproducible input charts. Review [project conventions](AGENTS.md) and [package configuration](pyproject.toml) before editing, and report security vulnerabilities privately under [the security policy](SECURITY.md). Project code uses [the Apache-2.0 license](LICENSE), and third-party notices appear in [the third-party notices](NOTICE).
