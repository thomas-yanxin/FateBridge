"""Shared CLI, REST, and MCP help strings for response delivery controls."""

FIELDS_FLAG_DESC = (
    "仅返回选定字段：接受顶层键、点号子路径（如 'day_master.stem'）、'*' 通配路径或 evidence_views 视图名（含 'audit'）；"
    "可与 include 组合（作为最终白名单投影）；严格校验路径，无效报错并提示可用字段；"
    "仅在显式请求或存在告警/近似/截断/时钟时返回 run_metadata。"
)

INCLUDE_FLAG_DESC = (
    "在默认输出基础上展开路径、evidence_views 视图名、'audit'（学术溯源与完整执行回执）或 '*'（无损全量）；"
    "可与 fields 组合（例如 include=['audit'] + fields=[...] 只取指定切片的完整溯源版）；"
    "支持 '*' 通配，无效报错并提示可用字段与建议。"
)
