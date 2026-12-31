# FateBridge

<p align="center">
  <img src="assets/fatebridge-banner.png" alt="FateBridge 银色莫比乌斯环与星轨横幅" width="100%">
</p>

<p align="center">
  <strong>面向 AI 应用的确定性术数、占星与心理测量计算引擎</strong>
</p>

<p align="center">
  简体中文 · <a href="README.en.md">English</a>
</p>

<p align="center">
  <a href="https://pypi.org/project/fatebridge/"><img src="https://img.shields.io/pypi/v/fatebridge.svg" alt="PyPI"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue.svg" alt="Python"></a>
  <a href="https://github.com/thomas-yanxin/FateBridge/actions/workflows/ci.yml"><img src="https://github.com/thomas-yanxin/FateBridge/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue.svg" alt="License"></a>
  <a href="https://www.modelscope.cn/mcp/servers/thomas/FateBridge"><img src="https://img.shields.io/badge/ModelScope-MCP%20Server-624AFF.svg" alt="ModelScope MCP Server"></a>
</p>

FateBridge 在本地执行确定性的术数、占星与心理测量计算，支持通过 MCP、REST API、CLI 和 Python SDK 调用。四端默认输出面向人与 Agent 阅读的紧凑 Markdown 排盘单，并支持通过 `format="json"`（CLI `--format json`、REST `?format=json`）获取原始规范 JSON、时间口径与运行回执。

FateBridge **0.2.0** 提供 66 个业务 REST 路由，支持 `POST /api/batch` 批处理，并在 `/mcp` 挂载 Streamable HTTP MCP 服务。MCP 通过三个入口（`discover_tools`、`run_calculation`、`run_batch`）提供 66 项业务能力，覆盖 14 个 family。目录共有 66 条记录，CLI 可执行 66 条。运行 `fatebridge discover`、请求 `GET /api/tools` 或调用 MCP `discover_tools` 可获取实时参数与结构定义。

计算口径与边界规则对照 1,200 余册术数典籍和心理学文献校对，已在千万级用户生产环境中运行验证。

## 快速开始

安装 [uv](https://docs.astral.sh/uv/getting-started/installation/) 和 Python 3.10 或更高版本。要使用 CLI、MCP 或 REST 服务，运行以下命令安装软件包并检查版本与 MCP 连接。

```bash
uv tool install --python 3.12 "fatebridge==0.2.0"
fatebridge --version
fatebridge doctor --mcp
```

要在 Python 项目中导入 SDK，在项目虚拟环境中运行 `uv pip install "fatebridge==0.2.0"`。从源码开发时，按以下步骤安装开发依赖。之后通过 `uv run fatebridge` 运行仓库中的版本。

```bash
git clone https://github.com/thomas-yanxin/FateBridge.git
cd FateBridge
uv sync --extra dev
uv run --extra dev fatebridge doctor
```

未安装外部星历文件时，若计算回退到 Moshier 近似星历，输出会标明 `run_metadata.ephemeris_model="moshier"` 和 `engine_is_approximate=true`。运行 `fatebridge doctor` 可检查星历搜索路径和本地数据状态。

### 复核夏令时和真太阳时

运行以下八字命盘命令，查看历史夏令时与乌鲁木齐经度对时柱的影响：

```bash
fatebridge bazi_birth_chart \
	--birth-year 1986 --birth-month 5 --birth-day 4 \
	--birth-hour 23 --birth-minute 30 --gender male \
	--birth-place 乌鲁木齐 --birth-timezone Asia/Shanghai \
	--fields status four_pillars time_algorithm person_info.time_adjustment \
	--format json
```

输出摘录如下，包含四柱和时间修正值：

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

FateBridge 识别了 1986 年中国夏令时并扣除 `60.0` 分钟，离线解析乌鲁木齐经度并应用 `-129.54` 分钟修正，同时加上 `3.24` 分钟的均时差。累计 `-186.3` 分钟的修正把钟表时间 23:30 定为 `壬戌` 时，而不会按未修正的钟表时间跨入次日子时。

### MCP、REST 与 Python SDK

安装完成后，按接入方式启动服务或调用 SDK：

- 启动独立 stdio MCP 服务，运行 `fatebridge-mcp`。
- 启动 REST 与 `/mcp` Streamable HTTP MCP 服务，运行 `fatebridge-api`。
- 调用 Python SDK，导入 `fatebridge` 并调用 `fatebridge.run`：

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

挂载的 `/mcp` 和独立启动的 `fatebridge-mcp --transport streamable-http` 均采用无状态传输，任意 worker 都可处理每个请求。需要握手的 MCP 客户端仍可调用 `initialize`。服务端省略 `Mcp-Session-Id`，独立的 GET 事件流请求返回 HTTP 405。客户端通过 POST 发送工具请求。

### 发现工具与批量计算

运行 `fatebridge discover` 查询工具目录：

```bash
fatebridge discover --input-mode event_clock
fatebridge discover bazi_birth_chart vedic_chart --detail brief
```

单次批处理最多执行 64 项计算。把以下请求体传给 `fatebridge batch --request-file -`、MCP `run_batch` 或 `POST /api/batch`：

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

## 未知输入与流派分歧

FateBridge 通过三项约束避免隐式假设：

- FateBridge 不猜测未知出生时刻或缺失坐标。省略 `birth_hour` 且未声明未知时，接口返回 `validation_error`。传入 `--birth-time-unknown` 会返回 `status="partial"`，列出 `unavailable_fields`，并提示使用 `birth_time_rectification`。
- 存在分歧的流派规则保持为显式参数。工具开放 `zi_hour_policy`、`natal_leap_month_policy`、`day_divide`、`sihua_source`、`brightness_source` 和 `bazi_source_comparison`。来源冲突时，输出返回 `conflicts`。
- 确定性计算与解释保持分离。输出通过 `epistemic_class` 标明体系类别，区分 `symbolic_calendrical` 类历算符号体系与心理测量量表。

<details>
<summary>查看未知出生时辰的实测部分结果示例</summary>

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

### 面相与手相如何复核

`face_reading` 和 `palm_reading` 接受结构化观测。左右以本人为准，镜像照片须先还原。两只手的掌型、掌区和掌纹请分两次提交，可合并在同一个 batch。十指斗箕可以同时录入。使用 `image_observed` 标明观测来自图片，工具不会读取原图。查看 `candidate_only`、`unavailable_fields` 和 `conflicts` 后再解释结果。

五眼用同一单位沿眼睛高度水平测量。从本人左脸缘起，依次经过左眼外眦、左眼内眦、右眼内眦、右眼外眦，最后到右脸缘。例如 `five_eyes={"left_temple":16,"left_eye":19,"intercanthal":25,"right_eye":22,"right_temple":18}` 返回内眦间距占总宽 25%。等分值 20% 仅供几何对照。

虚岁默认按公历年份差加一。传入两端完整公历日期并设 `nominal_age_basis="lunar_new_year"` 可按春节换岁。面相的 `age_system="completed_age"` 按周岁查表。默认第十二宫沿用父母宫，按《十二宫诀》查相貌宫时设 `twelfth_palace_school="appearance_palace"`。

西式掌丘按 Cheiro 图 XII 单独定位。例如 `mount_observations=[{"mount_id":"sun","prominence":"prominent"}]` 记录无名指根部下方的太阳丘。查 `reference_tables.western_mounts` 可见八处掌丘与火星平原。掌中八卦仍用 `trigram_observations`，两套观测独立计数。

手相的两套固定比例表和年龄窗口均为项目约定。选用 `timing_school="benham_saturn_crossings"` 时，沿事业线从腕横纹量至中指根，分别记录智慧线、感情线交点的弧长占比。两线位置正常时才能使用。例如 `saturn_crossings={"head_ratio":0.4,"heart_ratio":0.55,"normally_placed":true}` 使两处交点分别对应 30 和 45 岁。交点间按项目约定做线性插值。若智慧线与感情线完全合并，两条线均暂停定年及反查，Benham 法也缺少独立交点。查看 `line_timing.withheld_events` 中的原因和原始事件编号。

用 `include=["classical_citations","reference_tables","audit"]` 展开规则、出处和版本。只查表可传 `include_reference_tables=true`。原文、转述和项目约定分别标作 `quotation`、`paraphrase`、`project_convention`。这些结果用于传统文化研究，未验证个人预测效度。

## 默认处理的边界场景

下表对比常见排盘库与 FateBridge 在生产边界场景上的默认处理方式：

| 边界场景 | 常见排盘库做法 | FateBridge 处理方式 |
|---|---|---|
| 1986 至 1991 年中国夏令时 | 忽略历史夏令时，按固定东八区计算并产生 1 小时偏差 | 识别历史夏令时区间，扣除历史夏令时偏差，并在 `daylight_saving_minutes` 中记录 |
| 真太阳时与离线地名坐标 | 按标准时区排盘，或联网请求外部地图接口 | 离线解析 9,935 个地名经纬度，联合经度差和均时差计算真太阳时，未提供地点时不猜测 |
| 早晚子时、闰月与流派差异 | 硬编码单一流派规则，覆盖其他体系口径 | 开放 `zi_hour_policy`、`day_divide`、`natal_leap_month_policy`、`sihua_source`、`brightness_source` 与 `bazi_source_comparison` |
| 高纬度地区宫位系统退化 | Placidus 分宫制在高纬度地区静默失真或异常 | 通过 `high_latitude_fallback` 显式控制报错或回退规则 |
| 未知出生时刻与时间窗口 | 直接报错或默认按 12:00 算作完整命盘 | 支持 `birth_time_unknown` 与 `birth_time_window`，返回 `status="partial"` 与 `unavailable_fields` |
| 风水罗盘磁偏角 | 把地理真北直接当作磁北 | 内置 NOAA WMM2025 模型，按地点和年份计算磁偏角 |

### 地点与出生钟表

当工具需要用地名补齐时区或坐标时，`ambiguous_place` 会给出候选，`conflicting_place_and_coordinates` 表示地名与显式坐标冲突。单次调用只检查工具所需的位置参数。批处理的共享档案会补齐经度、纬度和时区。三者都已指定时，地名仅作为标签。

新疆出生记录可能使用不同钟表。若离线地名指向新疆，且未指定民用时区或 UTC 偏移，默认按北京时间计算，`run_metadata.warnings` 会包含 `xinjiang_clock_assumed_beijing_time`。双人调用会加上相应的人员前缀。请核对原记录，按实际钟表指定 `birth_timezone` 为 `Asia/Shanghai` 或 `Asia/Urumqi`。

### 合并时间窗口

`bazi_timing` 返回与查询相交的完整时段。流年、流日和流时包含两端，流月包含起点、不含终点。同一人按相同规则分段查询时，先将每行的 `start` 和 `end` 转为 UTC，按这对时间去重，再按统计范围裁剪。判断归属用时间线边界，节气展示时刻因舍入可能相差 1 微秒。

`transit_chart` 的行运事件时间使用 UTC，可能带小数秒。合并窗口时请按时刻排序，保留原始精度。

## 能力范围

全部 66 项能力分布在 14 个 family 中。运行 `fatebridge list` 或 `fatebridge discover` 可实时列出全部工具。调用 `run_batch` 或 `POST /api/batch` 可在同一上下文中组合任意体系：

| 领域 | 包含的 Family 与工具数 | 覆盖能力 |
|---|---|---|
| 中国传统术数 | `bazi` (3)、`metaphysics` (8)、`divination` (8)、`fengshui` (5)、`xiangxue` (2)，以及 `astro` 中的 `guolao_chart` (1) | 八字命盘、出处对照与十二生肖。紫微斗数本命、运限与规则库。大六壬、奇门遁甲、太乙神数、金口诀与三式合参。六爻、梅花易数、周易卦象、参评、河洛理数、速占与占星骰子。八宅、金锁、玄空飞星与方位评估。面相（百岁流年、三停五眼、五形、十二宫、四时气色）与手相（手型、掌中八卦、西式掌丘、三才纹、流年定年与斗箕）。七政四余 |
| 西方与印度占星 | `astro` 中的西方和印度占星工具 (6)、`western_timing` (7)、`western_event` (2) | 西方本命盘、专项盘、合盘与星图地理。行星行运、太阳和月亮返照、推进法、古典希腊法达与小限、主限法与全生命周期推运。卜卦、择日、世俗入宫盘与天象日历。印度吠陀本命与大运 |
| 跨文化体系与基础历算 | `astro` 中的 `human_design` (1)、`mayan` (1)、`numerology` (1)、`timing` (10)、`knowledge` (1) | 人类图、玛雅历与西方生命灵数。24 节气精算、农历公历互转、黄历择日、生时校正、跨体系画像与时间线对齐。离线地名查询 |
| 心理测量与跨体系合盘 | `psychometrics` (5)、`compatibility` (5) | IPIP 大五人格、荣格类型、九型人格、恋爱能力与跨量表对比。八字、宿曜、吠陀、紫微合盘及跨体系合盘桥接 |

## 数据来源与典籍出处

FateBridge 的天文历算、地理数据和古籍规则均有明确出处：

| 层次 | 公开标准与文献出处 | 在引擎中的用途 |
|---|---|---|
| 天文星历与时间尺度 | NASA 与 JPL DE440 和 DE441 衍生星历系数，ERFA 2.0.1 与 IAU SOFA，Swiss Ephemeris 2.10.03，以及巴黎天文台 IERS 20 C04 UT1 | 太阳黄经、节气精确时刻、行星位置、岁差章动、光行差及 TDB 与 UT1 时间尺度转换 |
| 历表、地磁与离线地名 | 香港天文台 1901 至 2100 年 4,800 条公布节气，NAOJ 与法鼓 DDBC 历史历表，NOAA 与 BGS WMM2025 地磁模型，以及 9,935 条离线地名（中国 3,602 条，中国境外 6,333 条，源自 AreaCity 与 GeoNames） | 节气与农历边界交叉校验，风水真北和磁北换算，以及离线经纬度与时区解析 |
| 古籍善本与参考书库 | [NOTICE](NOTICE) 记录了各善本馆藏编号，包括国家图书馆藏《增删卜易》（`NLC416-12jh005345-45344`）、日本东北大学图书馆藏《新编评注通玄先生张果星宗大全》（`10020000001141`）、国家图书馆藏《河洛理数》（`NLC416-13jh000625-42999`）、四库全书《三命通会》、《元史》卷五十四、梅文鼎《冬至攷》，以及东京大学 SAT 与 CBETA `T1299`《宿曜经》。规则与流派差异还对照内部整理的 1,200 余册术数和心理学参考书进行核验。受版权保护的第三方现代书籍不随本仓分发 | 界定传统术数规则、神煞定义和流派分歧口径 |
| 心理测量量表 | 公开心理测量量表体系（`ipip_big_five`、`jungian_type`、`enneagram`、`romantic_competence` 与 `psychometrics_compare`） | 输出与历算符号体系解耦的计分与结构化维度结果 |

## 开源边界

仓库包含以下内容，并排除商业解读资产：

- 包含确定性计算引擎源码，以及公开标准的离线星历、历表、地磁、地名数据和自动化回归测试套件。
- 不包含 LLM 解读提示词、商业化散文断语库或受版权保护的第三方现代书籍。

## 验证、贡献与许可

运行 `uv run --extra dev python -m pytest --collect-only -q tests/` 可核对当前收集的测试总数。运行 `uv run --extra dev python scripts/run_ci_checks.py` 可在隔离环境下执行不依赖外部星历文件的自包含测试套件。

执行以下命令运行文档校验、契约测试与完整 CI 门禁：

```bash
uv run --extra dev python scripts/check_docs.py
uv run --extra dev python -m pytest -q tests/quality/test_documentation_integrity.py tests/quality/test_doc_tool_counts.py
uv run --extra dev python scripts/run_ci_checks.py --full
```

提交针对计算口径的 Issue 或 Pull Request 时，附上原始典籍出处、天文标准或可复现的输入参数。项目配置见 [pyproject.toml](pyproject.toml)，版本变更见 [CHANGELOG.md](CHANGELOG.md)。安全漏洞按 [SECURITY.md](SECURITY.md) 私下反馈。项目代码采用 [LICENSE](LICENSE) 中的 Apache-2.0 许可，第三方数据与典籍声明见 [NOTICE](NOTICE)。
