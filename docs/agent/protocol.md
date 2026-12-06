# FateBridge Agent 消费协议

## 批处理（`batch` / `run_batch`）

- 顶层字段：`subjects`、`context`、`defaults`、`calls`（每条业务参数放入 `calls[].arguments`，支持 `{"$from": "<prior_call_id>", "path": "<dot.path>"}` 跨调用引用前序调用结果）、`as_of`、`stop_on_error`。
- 响应包络：`{status, succeeded, failed, results[].{id, tool, ok, result|error}, as_of?, shared?}`（`status` 为 `ok` / `partial_error` / `error`；`ok` 与 `result`/`error` 互斥）。

## MCP 传输（`stdio` 与 Streamable HTTP）

- 默认本地 `stdio`：`fatebridge-mcp`；远程或 HTTP 客户端使用 `fatebridge-mcp --transport streamable-http --host 127.0.0.1 --port 8001 --path /mcp`（或环境变量 `FATEBRIDGE_MCP_TRANSPORT=streamable-http`），或在 REST 服务 `fatebridge-api` 的 `/mcp` 路径直接复用同一 `APIKey` 鉴权（`FATEBRIDGE_API_KEYS`）。

## 统一错误包络（10 种顶层 `error_code`）

`validation_error`、`unknown_tool`、`authentication_required`、`dependency_missing`、`ephemeris_calculation_failed`、`ephemeris_source_inconsistent`、`numerology_source_inconsistent`、`timeout`、`internal_error`、`usage_error`（仅 `retryable=true` 可重试）。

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
    {"id": "bazi", "tool": "bazi_birth_chart", "subject": "p1", "fields": ["four_pillars", "day_master"]},
    {"id": "qimen", "tool": "qimen", "arguments": {"analysis_year": 2026}}
  ]
}
```
