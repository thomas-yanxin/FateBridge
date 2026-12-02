"""Shared CLI, REST, and MCP help strings and validation for response delivery controls."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from fatebridge.core.execution_context import ExecutionOptions

FIELDS_FLAG_DESC = "仅返回选定字段：支持顶层键、点号路径、'*'、视图名或 'audit'。"

INCLUDE_FLAG_DESC = "展开路径、视图名、'audit' 或 '*'。"


class CallControls(BaseModel):
    """Canonical per-call response delivery and clock controls."""

    model_config = ConfigDict(extra="forbid")

    include: list[str] | None = Field(
        default=None, description=INCLUDE_FLAG_DESC, strict=True
    )
    fields: list[str] | None = Field(
        default=None, description=FIELDS_FLAG_DESC, strict=True
    )
    as_of: str | None = Field(
        default=None,
        description=ExecutionOptions.model_fields["as_of"].description,
    )

    @field_validator("as_of")
    @classmethod
    def aware_timestamp(cls, value: str | None) -> str | None:
        return ExecutionOptions.aware_timestamp(value)
