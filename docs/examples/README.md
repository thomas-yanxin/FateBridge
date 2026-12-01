# 可运行请求示例

[文档中心](../README.md) · [家居风水参考](../reference/domains/fengshui.md) · [接入协议](../agent/protocol.md)

本目录提供最小的可运行虚构请求示例，用于快速核对输入结构、字段投影与结果交付。实际使用时请替换为已确认的用户事实。

## 示例清单

| 示例文件 | 适用工具 | 用途说明 |
| --- | --- | --- |
| [demo-subject.json](../../examples/demo-subject.json) | `astrology_chart` 等含经纬度的出生盘工具 | 通用虚构人物出生档案模板 |
| [fengshui-home.json](fengshui-home.json) | `fengshui_assess` | 八宅、金锁砂水、年星与玄空分层住宅合参 |
| [fengshui-xuankong.json](fengshui-xuankong.json) | `fengshui_xuankong_house_chart` | 中州派历史定运与宅向宅盘 |
| [liuyao-conditional-demo.json](liuyao-conditional-demo.json) | `liuyao` | 旬空、动静与日级条件示例输入 |

## 运行示例

按[快速入门](../developer/getting-started.md)安装后，在仓库根目录执行 CLI（所有 82 个目录命令均支持 `--request-file`）：

```bash
uv run --extra dev fatebridge fengshui_assess --request-file docs/examples/fengshui-home.json \
  --fields status layers palace_overlay layout_analysis coverage
uv run --extra dev fatebridge fengshui_xuankong_house_chart --request-file docs/examples/fengshui-xuankong.json
uv run --extra dev fatebridge astrology_chart --request-file examples/demo-subject.json
uv run --extra dev fatebridge liuyao --request-file docs/examples/liuyao-conditional-demo.json
```

REST 可通过 `--data-binary @docs/examples/fengshui-home.json` 发送到对应 `POST` 路由（例如 `http://localhost:8010/api/fengshui/assess`）；MCP 直接将 JSON 文件解析为 `run_calculation` 的 `arguments` 对象参数。命令行参数详情可通过 `fatebridge discover <tool>` 查看。

## 批处理（`batch`）可运行示例

多工具或多主体共享出生与分析上下文时，将以下 JSON 保存后执行 `fatebridge batch --request-file <file>.json`（或发送至 `POST /api/batch` / MCP `run_batch`；CLI 默认输出紧凑单行 JSON，加 `--pretty` 缩进输出）。每条调用的业务参数放入 `arguments`，`context` 的 `analysis_*` 地点与时刻会自动透传至分析、事件与返照工具（除非在 `arguments` 中显式覆盖），重复结果子树自动提升至顶层 `shared`（`{"$ref": "#/shared/<key>"}`）：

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
    }
  },
  "context": {"analysis_year": 2026, "analysis_month": 10, "analysis_day": 12, "analysis_hour": 12, "analysis_timezone": "Asia/Shanghai", "analysis_place": "北京"},
  "calls": [
    {"id": "bazi", "tool": "bazi_overview", "subject": "p1", "fields": ["four_pillars", "day_master"]},
    {"id": "ziwei", "tool": "ziwei_timing", "subject": "p1", "arguments": {"window_start": "2026-01-01", "window_end": "2027-12-31", "include_yearly_list": true}, "include": ["mutagen_links"]}
  ]
}
```

核对响应时先检查协议状态与顶层错误包络，再查看各层 `status`、`coverage` 与 `run_metadata.omitted_views`（未归组或局部省略路径记入 `omitted_fields`）；`partial` 表示对应层范围受限但已有部分事实可解释。需要无损完整输出载荷时请省略 `--fields` 并传入 `include=["*"]`（CLI `--include "*"`），参见[输出控制与结果读取](../agent/protocol.md#输出控制与结果读取)。
