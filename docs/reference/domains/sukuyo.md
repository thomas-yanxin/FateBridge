# 宿曜与宿占参考

[文档中心](../../README.md) · [API 参考](../api-reference.md) · [算法覆盖](../algorithm-coverage.md) · [宿占合同](../../contracts/suzhan.json) · [宿曜相性合同](../../contracts/sukuyo_compatibility.json)

`suzhan`（宿占）与 `sukuyo_compatibility`（宿曜双人相性）保留实际所选宿主历法、配宿档案与原典条文。历日宿名、天文角距与行为条文各有适用条件，不能互换身份。

## 工具速查

| 工具名（MCP / CLI） | REST 路由（`POST`） | 核心输入 | 调用合同 |
| --- | --- | --- | --- |
| `suzhan` | `/api/divination/suzhan` | `analysis_year`/`analysis_month`/`analysis_day`、`calendar_basis`、`calendar_profile`；已知钟时需 `analysis_hour`（可选 `analysis_minute`）、`analysis_timezone`、`analysis_latitude`、`analysis_longitude`（或 `analysis_place`） | [suzhan.json](../../contracts/suzhan.json) |
| `sukuyo_compatibility` | `/api/compatibility/sukuyo` | `person1_birth_year`/`month`/`day`（可选 `hour`/`minute`/`timezone`）、`person2_birth_year`/`month`/`day`（可选 `hour`/`minute`/`timezone`）、`distance_rule` | [sukuyo_compatibility.json](../../contracts/sukuyo_compatibility.json) |

## 核心规则与口径

- **宿主历法（`calendar_basis`）**：支持现代中国农历（`chinese_hko_utc08`，UTC+08）、HuTime 日本逐日参考（`japanese_hutime_1002_1_utc09`，UTC+09，1872-02-09 至 2031-01-22）及 NAOJ 日本历史月朔参考（`japanese_naoj_historical_utc09`，UTC+09，0001-01-01 至 1872-12-31）；超出对应历法支持范围直接报错，不静默切换。
- **配宿档案（`calendar_profile`）**：`t1299_fullmoon27` 按 T1299 望日逆顺及生日加十三法配宿；`hinoo_t1299_host27` 应用 T2465 的闰月、小月分宿条件（需在初一前后半有歧义时传入 `calendar_day_part` / `person1_calendar_day_part` / `person2_calendar_day_part`）。当地日期已知而出生时刻未知时，系统转换到宿主时区并保留全部可能日期与候选宿。
- **时间与坐标要求**：`suzhan` 在已知钟时（`analysis_hour`）下计算星图时须提供完整经纬度（`analysis_latitude` / `analysis_longitude`，`0°` 有效，或可解析 `analysis_place`）；钟时未知时可省略 `analysis_hour` 与坐标，仅返回日期与历日候选宿。

## 输出与视图

- **相性计算**：双人相性按本命宿之间的有向模环关系计算三九秘法位置（`distance_rule` 支持 `symmetric` 与 `directional`）；存在候选宿时传播为候选关系列表，不取均值。
- **条文与前提**：条文查询区分三九日、六宫宿、二十七宿四足（`textual_pada` / `person1_textual_pada` / `person2_textual_pada`，按宿名查表）与十二宫前提，并随同一次结果交付各自版本、来源及异读。

## 调用示例

查看完整输入参数、视图与输出骨架：

```bash
uv run --extra dev fatebridge discover suzhan sukuyo_compatibility --detail brief
```
