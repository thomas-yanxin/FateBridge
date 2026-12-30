"""Output contracts for stateless batch execution."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

MAX_BATCH_CALLS = 64


class BatchCallSuccess(BaseModel):
    """Per-call success entry inside a batch execution response."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="调用标识（未显式指定时按索引生成）")
    tool: str = Field(description="工具名")
    ok: Literal[True] = Field(description="该次调用成功")
    result: dict[str, JsonValue] = Field(description="成功时的计算结果")


class BatchCallFailure(BaseModel):
    """Per-call error entry inside a batch execution response."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="调用标识（未显式指定时按索引生成）")
    tool: str = Field(description="工具名")
    ok: Literal[False] = Field(description="该次调用失败")
    error: dict[str, JsonValue] = Field(description="失败时的结构化错误包络")


BatchCallResult = Annotated[
    BatchCallSuccess | BatchCallFailure, Field(discriminator="ok")
]


class BatchResponse(BaseModel):
    """Unified stateless batch execution response contract."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "partial_error", "error"] = Field(description="整批执行状态")
    as_of: str | None = Field(
        default=None, description="共享冻结时刻（仅在显式指定或有子调用读钟时返回）"
    )
    succeeded: int = Field(description="成功调用数")
    failed: int = Field(description="失败调用数")
    skipped: int = Field(default=0, description="因止错策略而未执行的跳过调用数")
    results: list[BatchCallResult] = Field(description="按调用顺序排列的结果列表")
    shared: dict[str, JsonValue] | None = Field(
        default=None, description="跨调用无损提升的共享块（由 #/shared/ 引用）"
    )
