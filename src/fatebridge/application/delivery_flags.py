"""Shared CLI, REST, and MCP help strings and validation for response delivery controls."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from fatebridge.application.projection import projection_syntax_issues
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.utils.errors import ParameterError

OutputFormat = Literal["markdown", "json"]

FIELDS_FLAG_DESC = (
    "仅返回选定字段。支持键名、点号路径、'*'、视图名或 'audit'。"
    "在数组中选取每项的字段时用 '*'，如 aspect_events.*.source。"
)

INCLUDE_FLAG_DESC = "展开路径、视图名、'audit' 或 '*'。"

FORMAT_FLAG_DESC = "格式：'markdown'（默认）或 'json'。"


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
    format: OutputFormat = Field(default="markdown", description=FORMAT_FLAG_DESC)

    @field_validator("as_of")
    @classmethod
    def aware_timestamp(cls, value: str | None) -> str | None:
        return ExecutionOptions.aware_timestamp(value)

    @model_validator(mode="after")
    def _validate_projection_syntax(self) -> CallControls:
        if self.include:
            inc_issues = projection_syntax_issues(self.include)
            if inc_issues:
                raise ParameterError("输出包含字段无效", inc_issues)
        if self.fields:
            field_issues = projection_syntax_issues(self.fields)
            if field_issues:
                raise ParameterError("输出字段投影无效", field_issues)
        return self
