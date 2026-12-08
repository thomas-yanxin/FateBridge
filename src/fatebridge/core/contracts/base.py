"""Projection-compatible base for public business output contracts."""

from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    GetJsonSchemaHandler,
    JsonValue,
    SkipValidation,
    ValidationInfo,
    WithJsonSchema,
    model_validator,
)
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema

from fatebridge.core.public_output import (
    AUDIT_TIER_EXTRA_KEY,
    AUDIT_TIER_VALUE,
    is_integrity_field,
)

FULL_FACT = Field(json_schema_extra={"x-fatebridge-full-result": "non_null"})
PRESENT_FACT = Field(json_schema_extra={"x-fatebridge-full-result": "present"})
AUDIT_FACT = Field(
    default=None, json_schema_extra={AUDIT_TIER_EXTRA_KEY: AUDIT_TIER_VALUE}
)


def audit_field(
    *,
    default: Any = None,
    full_result: Literal["non_null", "present"] | None = None,
    description: str | None = None,
    **kwargs: Any,
) -> Any:
    """Declare a Tier-2 audit field, optionally combining full-result validation or Field kwargs."""
    raw_extra = kwargs.pop("json_schema_extra", None)
    extra: dict[str, Any] = dict(raw_extra) if isinstance(raw_extra, dict) else {}
    extra[AUDIT_TIER_EXTRA_KEY] = AUDIT_TIER_VALUE
    if full_result is not None:
        extra["x-fatebridge-full-result"] = full_result
    if description is not None:
        kwargs["description"] = description
    return Field(default=default, json_schema_extra=extra, **kwargs)


# note (public schema): Extension values retain their unrestricted wire schema.
OpenJsonValue = Annotated[JsonValue, SkipValidation(), WithJsonSchema({})]


class PartialOutput(BaseModel):
    """Validate present facts without inserting defaults or removing extensions.

    Object facts reachable by arbitrary field projection (including objects inside
    arrays, e.g. `array.*.leaf`) must be optional. Receipts preserved whole may
    retain required facts. Service results are validated but never serialized
    through these models.
    """

    model_config = ConfigDict(extra="allow", strict=True, defer_build=True)

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        schema = handler.resolve_ref_schema(handler(core_schema))
        properties = schema.get("properties", {})
        schema["properties"] = {
            name: value
            for name, value in properties.items()
            if not is_integrity_field(name)
        }
        if "required" in schema:
            schema["required"] = [
                name for name in schema["required"] if not is_integrity_field(name)
            ]
        return schema

    @model_validator(mode="after")
    def require_complete_facts(self, info: ValidationInfo) -> "PartialOutput":
        """Complete execution and projected public reads share one field contract."""
        if not info.context or not info.context.get("full_result"):
            return self
        is_partial = getattr(self, "status", None) == "partial"
        raw_unavailable = getattr(self, "unavailable_fields", None)
        unavailable_set = (
            set(raw_unavailable)
            if isinstance(raw_unavailable, (list, tuple, set))
            else set()
        )
        for name, field in type(self).model_fields.items():
            metadata = field.json_schema_extra
            if not isinstance(metadata, dict):
                continue
            requirement = metadata.get("x-fatebridge-full-result")
            if requirement and (
                name not in self.model_fields_set
                or (
                    requirement == "non_null"
                    and getattr(self, name) is None
                    and not (is_partial and name in unavailable_set)
                )
            ):
                raise ValueError(f"完整结果缺少必要事实：{name}")
            identity_field = metadata.get("x-fatebridge-full-result-unique-by")
            value = getattr(self, name)
            if isinstance(identity_field, str) and value is not None:
                identities = [getattr(row, identity_field) for row in value]
                if len(identities) != len(set(identities)):
                    raise ValueError(f"完整结果集合身份重复：{name}")
                required = metadata.get("x-fatebridge-full-result-identities", [])
                if not isinstance(required, list) or any(
                    item not in identities for item in required
                ):
                    raise ValueError(f"完整结果缺少必要集合成员：{name}")
        return self


class AuditOutput(PartialOutput):
    """Base contract for Tier-2 scholarly/engineering provenance models."""

    model_config = ConfigDict(
        extra="allow",
        strict=True,
        defer_build=True,
        json_schema_extra={AUDIT_TIER_EXTRA_KEY: AUDIT_TIER_VALUE},
    )


class ProjectedOutput(PartialOutput):
    """Base contract for tool output models supporting field projection."""
