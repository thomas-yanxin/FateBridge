# FateBridge

确定性计算引擎，只输出结构化事实——绝不输出散文 `summary`、主观吉凶评分或生活建议。

- **诚实与边界**：未知事实与分歧分层保留（`status="partial"`、`coverage`、`conflicts`），严禁猜测未知出生时刻或缺失坐标。
- **1.0 前不保留兼容**：直接删除过时接口、字段与别名并同步更新调用方和测试。
- **精度与测试独立性**：不牺牲数值/星历精度；不用生产输出反向冻结测试期望；保留无关工作区改动。
- **验证**：`uv run --extra dev python scripts/run_ci_checks.py --full`。
