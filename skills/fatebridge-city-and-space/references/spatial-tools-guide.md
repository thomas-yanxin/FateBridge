# 幸运地图与空间风水工具消费指南

## 1. 幸运地图 (`astrocartography`)

### 四类行星线现实体验对照

| 轴线 | 对应生活领域 | 常见顺遂行星 | 常见高压行星与注意点 |
| :--- | :--- | :--- | :--- |
| MC（天顶线） | 事业能见度、晋升与公众标签 | 太阳、木星、金星、水星 | 土星（高责任与长期积累）、冥王（权力博弈或深层转型） |
| IC（天底线） | 心理归属感、家宅安稳与私生活 | 月亮、金星、木星 | 火星（居家生活节奏快或易躁）、天王（居住环境或作息易变动） |
| ASC（上升线） | 个人状态展示、行动力与第一印象 | 太阳、木星、金星、火星 | 土星（外在克制严肃）、海王（个人边界容易模糊） |
| DSC（下降线） | 亲密关系、重要合伙人与贵人 | 金星、木星、太阳、月亮 | 冥王与火星（吸引高强度或高磨合的一对一关系） |

### 常用 `include` 视图

- `body_line_proximities`：每个目标城市与各行星线的精确角距与方位。
- `parans`：该城市所在纬度上，两颗行星同时落在四轴上的交点效应。
- `relocated_details`：以该城市为参考地点重算后的宫位与四轴变化。
- `local_space`：以出生地为原点辐射向四周的地平方位线。

## 2. 风水工具约束与视图速查

| 工具 (`tool`) | 参数与互斥约束 | 常用 `include` 视图 |
| :--- | :--- | :--- |
| `fengshui_minggua` | `birth_date`、`birth_year` 与 `effective_birth_year` 互斥；`year_boundary` 默认为 `lichun`（立春） | `time_context` |
| `fengshui_directions` | 传 `bearing_degrees`（0 到 360）时必须同传 `north_reference`（`magnetic` 或 `true`）；可选 `geomagnetic_reference` 换算 WMM2025/IGRF-14 磁偏角 | `audit` |
| `fengshui_school_analysis` | `school="bazhai"` 禁止传 `features`；`school="jinsuo"` 禁止传 `house`、`occupants` 和 `placements` | `house_details`, `occupant_sectors`, `twenty_four_mountains` |
| `fengshui_flying_stars` | `scope="annual"` 或 `"monthly"` 时 `effective_year` 与 `analysis_datetime` 互斥；`monthly` 须配 `effective_year` 与 `solar_month_number`；`house_chart` 禁止传年、月时间字段 | `annual_stars_details`, `monthly_stars_details`, `daily_hourly_palaces`, `natal_candidates`, `natal_patterns`, `natal_interpretation` |
| `fengshui_assess` | `built_year`、`period_number` 和 `xuankong.period` 三者不能同时出现 | `layout_details`, `bazhai_details`, `jinsuo_details`, `annual_stars_details`, `monthly_stars_details`, `natal_candidates`, `natal_patterns`, `natal_interpretation` |

## 3. 租房场景信息收集顺序

用户问租房风水与工位布局时，先用最小信息启动：

1. 先询问出生年份与性别，调用 `fengshui_minggua` 与当年 `fengshui_flying_stars(scope="annual")` 给出立即可用的方位参考。
2. 若用户想细看整套房屋格局，请用户站在屋内面向入户门外或主采光大窗外，用手机指南针读取度数并标注为磁北读数，再补充房屋大致建成年份即可，不要求专业罗盘。
