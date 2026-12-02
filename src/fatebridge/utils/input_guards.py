"""Shared input type guards preventing bool-as-number and epoch-timestamp coercions."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, get_args, get_origin

from pydantic import BaseModel, BeforeValidator
from pydantic_core import PydanticCustomError

from fatebridge.utils.typing_utils import UNION_ORIGINS, unwrap_annotated

_ISO_DATE_RE = re.compile(r"^\s*-?\d{4,}-\d{2}-\d{2}\s*$")
_ISO_DATETIME_RE = re.compile(r"^\s*-?\d{4,}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}")


def _number_kind(annotation: object) -> str | None:
    unwrapped = unwrap_annotated(annotation)
    if unwrapped is int:
        return "integer"
    if unwrapped is float:
        return "number"
    origin = get_origin(unwrapped)
    args = get_args(unwrapped)
    if origin is Literal and args and all(type(v) in (int, float) for v in args):
        return "number" if any(type(v) is float for v in args) else "integer"
    if origin in UNION_ORIGINS:
        kinds = [_number_kind(arg) for arg in args if arg is not type(None)]
        if kinds and all(kinds):
            return "number" if "number" in kinds else "integer"
    return None


def _contains_number_type(annotation: object) -> bool:
    unwrapped = unwrap_annotated(annotation)
    if _number_kind(unwrapped) is not None:
        return True
    return any(
        _contains_number_type(arg) for arg in get_args(unwrapped) if arg is not Ellipsis
    )


def _allows_bool_literal(annotation: object, value: bool) -> bool:
    unwrapped = unwrap_annotated(annotation)
    if unwrapped is bool:
        return True
    origin = get_origin(unwrapped)
    if origin is Literal:
        return any(type(arg) is bool and arg is value for arg in get_args(unwrapped))
    if origin in UNION_ORIGINS:
        return any(_allows_bool_literal(arg, value) for arg in get_args(unwrapped))
    return False


def reject_bool_numbers(annotation: object, value: Any) -> Any:
    """Reject bool coerced into int/float fields and non-finite float/Decimal values."""
    unwrapped = unwrap_annotated(annotation)
    if value is None:
        return value
    kind = _number_kind(unwrapped)
    if isinstance(value, bool) and _contains_number_type(unwrapped):
        if _allows_bool_literal(unwrapped, value):
            return value
        raise PydanticCustomError(
            "int_type" if kind == "integer" else "float_type",
            (
                "Input should be a valid integer"
                if kind == "integer"
                else "Input should be a valid number"
            ),
        )
    if kind is not None:
        if isinstance(value, float) and not math.isfinite(value):
            raise PydanticCustomError(
                "finite_number", "Input should be a finite number"
            )
        if isinstance(value, Decimal) and not value.is_finite():
            raise PydanticCustomError(
                "finite_number", "Input should be a finite number"
            )
        return value
    origin = get_origin(unwrapped)
    args = get_args(unwrapped)
    if origin in UNION_ORIGINS:
        choices = [arg for arg in args if arg is not type(None)]
        if len(choices) == 1:
            return reject_bool_numbers(choices[0], value)
    if origin is list and isinstance(value, list) and args:
        return [reject_bool_numbers(args[0], item) for item in value]
    if origin is dict and isinstance(value, dict) and len(args) == 2:
        return {key: reject_bool_numbers(args[1], item) for key, item in value.items()}
    return value


@dataclass(frozen=True)
class BoolNumberGuard:
    """Callable BeforeValidator rejecting bool-to-number coercion on annotated fields."""

    annotation: object

    def __call__(self, value: Any) -> Any:
        return reject_bool_numbers(self.annotation, value)


def attach_bool_number_guards(cls: type[BaseModel]) -> None:
    """Attach BoolNumberGuard to any field whose type annotation includes int or float."""
    changed = False
    for info in cls.model_fields.values():
        if _contains_number_type(info.annotation):
            info.metadata = [
                item
                for item in info.metadata
                if not (
                    isinstance(item, BeforeValidator)
                    and isinstance(item.func, BoolNumberGuard)
                )
            ] + [BeforeValidator(BoolNumberGuard(info.annotation))]
            changed = True
    if changed and cls.__pydantic_complete__:
        cls.model_rebuild(force=True)


class StrictNumericBaseModel(BaseModel):
    """BaseModel subclass that prevents bool->int/float coercion and non-finite floats."""

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        attach_bool_number_guards(cls)


def validate_iso_datetime_input(value: object) -> object:
    """Accept datetime instances or explicit ISO-8601 date+clock strings; reject numeric timestamps."""
    if value is None or isinstance(value, datetime):
        return value
    if isinstance(value, str) and _ISO_DATETIME_RE.match(value):
        return value
    raise PydanticCustomError(
        "datetime_type", "Input should be an explicit ISO-8601 date and clock"
    )


def validate_iso_date_or_datetime_input(value: object) -> object:
    """Accept date/datetime instances or explicit ISO-8601 strings; reject numeric timestamps."""
    if value is None or isinstance(value, (date, datetime)):
        return value
    if isinstance(value, str) and (
        _ISO_DATE_RE.fullmatch(value) or _ISO_DATETIME_RE.match(value)
    ):
        return value
    raise PydanticCustomError(
        "datetime_type", "Input should be an explicit ISO-8601 date or datetime"
    )


IsoDatetime = Annotated[datetime | None, BeforeValidator(validate_iso_datetime_input)]
IsoDateOrDatetime = Annotated[
    datetime | date | None, BeforeValidator(validate_iso_date_or_datetime_input)
]
IsoDateOrDatetimeAsDatetime = Annotated[
    datetime | None, BeforeValidator(validate_iso_date_or_datetime_input)
]
