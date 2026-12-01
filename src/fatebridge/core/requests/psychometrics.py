"""Request contracts for psychometric assessments."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import Field, StrictInt, field_validator, model_validator
from pydantic_core import PydanticCustomError

from fatebridge.core.psychometrics.enneagram import TOTAL_ITEMS as ENNEAGRAM_TOTAL_ITEMS
from fatebridge.core.psychometrics.enneagram import EnneagramTypeKey
from fatebridge.core.psychometrics.ipip_big_five import TOTAL_ITEMS as IPIP_TOTAL_ITEMS
from fatebridge.core.psychometrics.ipip_big_five import BigFiveDomain
from fatebridge.core.psychometrics.jungian_type import (
    TOTAL_ITEMS as JUNGIAN_TOTAL_ITEMS,
)
from fatebridge.core.psychometrics.jungian_type import JungianAxis
from fatebridge.core.psychometrics.romantic_competence import (
    TOTAL_ITEMS as ROMANTIC_TOTAL_ITEMS,
)
from fatebridge.core.psychometrics.romantic_competence import RomanticDimension
from fatebridge.core.requests.base import FateBridgeBaseRequest

TOTAL_ITEMS = IPIP_TOTAL_ITEMS
LikertScore = Annotated[StrictInt, Field(ge=1, le=5)]


def _parse_item_id(key: object, max_items: int) -> int | None:
    if isinstance(key, bool):
        return None
    if isinstance(key, int):
        return key if 1 <= key <= max_items else None
    if isinstance(key, str) and key.isascii() and key.isdigit():
        item_id = int(key)
        if 1 <= item_id <= max_items and str(item_id) == key:
            return item_id
    return None


class LikertScaleRequestBase(FateBridgeBaseRequest):
    """Shared request contract base for deterministic 1..5 Likert scales."""

    scale_total_items: ClassVar[int] = IPIP_TOTAL_ITEMS
    filter_field_name: ClassVar[str] = "dimension"

    action: Literal["score", "list_items"] = Field(
        default="score",
        description=(
            "操作模式：list_items 列出量表标准题项与计分方向；"
            "score 对1-5分整数作答进行确定性计分。"
        ),
    )
    responses: dict[str, LikertScore | None] | None = Field(
        default=None,
        description=(
            "按题号（'1'..'N'）映射的1-5分整数作答（JSON对象，CLI支持 --responses '{\"1\":5,...}'）；"
            "缺题可省略或设为 null，不可与 ratings 同时提供。"
        ),
    )
    ratings: list[LikertScore | None] | None = Field(
        default=None,
        min_length=1,
        description=(
            "按第1..N题顺序提交的1-5分整数列表（CLI支持 --ratings 5 1 4 ...）；"
            "缺题可设为 null，不可与 responses 同时提供。"
        ),
    )

    @field_validator("responses", mode="before")
    @classmethod
    def _normalize_response_keys(cls, value: object) -> object:
        if value is None or not isinstance(value, dict):
            return value
        max_items = cls.scale_total_items
        normalized: dict[str, object] = {}
        for raw_key, raw_score in value.items():
            item_id = _parse_item_id(raw_key, max_items)
            if item_id is None:
                raise PydanticCustomError(
                    "invalid_item_id",
                    "题号必须为 '1' 到 '{max_items}' 的规范整数：{item_key}",
                    {
                        "item_key": str(raw_key),
                        "max_items": max_items,
                        "path": "responses",
                    },
                )
            canonical_key = str(item_id)
            if canonical_key in normalized:
                raise PydanticCustomError(
                    "duplicate_item_id",
                    "存在重复题号：{item_id}",
                    {"item_id": item_id, "path": "responses"},
                )
            normalized[canonical_key] = raw_score
        return normalized

    def _answered_map(self) -> dict[int, int]:
        if self.responses is not None:
            return {
                int(key): score
                for key, score in self.responses.items()
                if score is not None
            }
        if self.ratings is not None:
            return {
                index + 1: score
                for index, score in enumerate(self.ratings)
                if score is not None
            }
        return {}

    @model_validator(mode="after")
    def _validate_mode_inputs(self) -> "LikertScaleRequestBase":
        if self.action == "list_items":
            if self.responses is not None or self.ratings is not None:
                raise PydanticCustomError(
                    "invalid_mode_parameters",
                    "action=list_items 时不应提供 responses 或 ratings",
                    {"path": "responses" if self.responses is not None else "ratings"},
                )
            return self

        filter_field = type(self).filter_field_name
        if getattr(self, filter_field, None) is not None:
            raise PydanticCustomError(
                "invalid_mode_parameters",
                f"action=score 时不支持 {filter_field} 筛选参数",
                {"path": filter_field},
            )
        if self.responses is not None and self.ratings is not None:
            raise PydanticCustomError(
                "conflicting_inputs",
                "responses 与 ratings 不能同时提供，请二选一",
                {"path": "ratings"},
            )
        if self.responses is None and self.ratings is None:
            raise PydanticCustomError(
                "missing_responses",
                "action=score 时必须提供 responses 或 ratings",
                {"path": "responses"},
            )
        if not self._answered_map():
            raise PydanticCustomError(
                "empty_responses",
                "至少需要提供 1 道有效（1-5 整数）作答",
                {"path": "responses" if self.responses is not None else "ratings"},
            )
        return self

    def service_inputs(self) -> dict[str, str | dict[int, int] | None]:
        filter_field = type(self).filter_field_name
        if self.action == "list_items":
            return {
                "action": "list_items",
                filter_field: getattr(self, filter_field),
            }
        return {
            "action": "score",
            "answers": self._answered_map(),
        }


class IpipBigFiveRequest(LikertScaleRequestBase):
    """Request contract for administering or scoring IPIP Big-Five 50."""

    scale_total_items: ClassVar[int] = IPIP_TOTAL_ITEMS
    filter_field_name: ClassVar[str] = "domain"
    input_constraints: ClassVar[tuple[str, ...]] = (
        "action='score' requires responses XOR ratings and forbids domain; action='list_items' forbids responses and ratings",
    )

    action: Literal["score", "list_items"] = Field(
        default="score",
        description=(
            "操作模式：list_items 列出50道标准IPIP题项与计分方向；"
            "score 对1-5分整数作答进行确定性正反向计分。"
        ),
    )
    responses: dict[str, LikertScore | None] | None = Field(
        default=None,
        description=(
            "按题号（'1'..'50'）映射的1-5分整数作答（JSON对象，CLI支持 --responses '{\"1\":5,...}'）；"
            "缺题可省略或设为 null，不可与 ratings 同时提供。"
        ),
    )
    ratings: list[LikertScore | None] | None = Field(
        default=None,
        min_length=1,
        max_length=IPIP_TOTAL_ITEMS,
        description=(
            "按第1..50题顺序提交的1-5分整数列表（CLI支持 --ratings 5 1 4 ...）；"
            "缺题可设为 null，不可与 responses 同时提供。"
        ),
    )
    domain: BigFiveDomain | None = Field(
        default=None,
        description=(
            "仅在 action=list_items 时可选筛选单个维度："
            "extraversion / agreeableness / conscientiousness / emotional_stability / intellect。"
        ),
    )


class JungianTypeRequest(LikertScaleRequestBase):
    """Request contract for administering or scoring the 32-item Jungian Type scale."""

    scale_total_items: ClassVar[int] = JUNGIAN_TOTAL_ITEMS
    filter_field_name: ClassVar[str] = "axis"
    input_constraints: ClassVar[tuple[str, ...]] = (
        "action='score' requires responses XOR ratings and forbids axis; action='list_items' forbids responses and ratings",
    )

    action: Literal["score", "list_items"] = Field(
        default="score",
        description=(
            "操作模式：list_items 列出32道荣格心理类型（I/E与16型四维）双极题项；"
            "score 对1-5分整数作答计算四维倾向、四字母类型、气质型与Grant八维认知功能栈。"
        ),
    )
    responses: dict[str, LikertScore | None] | None = Field(
        default=None,
        description=(
            "按题号（'1'..'32'）映射的1-5分整数作答（JSON对象）；"
            "缺题可省略或设为 null，不可与 ratings 同时提供。"
        ),
    )
    ratings: list[LikertScore | None] | None = Field(
        default=None,
        min_length=1,
        max_length=JUNGIAN_TOTAL_ITEMS,
        description=(
            "按第1..32题顺序提交的1-5分整数列表；"
            "缺题可设为 null，不可与 responses 同时提供。"
        ),
    )
    axis: JungianAxis | None = Field(
        default=None,
        description="仅在 action=list_items 时可选筛选单个维度轴：ie / sn / tf / jp。",
    )


class RomanticCompetenceRequest(LikertScaleRequestBase):
    """Request contract for administering or scoring the 30-item Romantic Competence scale."""

    scale_total_items: ClassVar[int] = ROMANTIC_TOTAL_ITEMS
    filter_field_name: ClassVar[str] = "dimension"
    input_constraints: ClassVar[tuple[str, ...]] = (
        "action='score' requires responses XOR ratings and forbids dimension; action='list_items' forbids responses and ratings",
    )

    action: Literal["score", "list_items"] = Field(
        default="score",
        description=(
            "操作模式：list_items 列出30道恋爱能力五维题项；"
            "score 对1-5分整数作答计算五维能力分、二维依恋象限与综合指数。"
        ),
    )
    responses: dict[str, LikertScore | None] | None = Field(
        default=None,
        description=(
            "按题号（'1'..'30'）映射的1-5分整数作答（JSON对象）；"
            "缺题可省略或设为 null，不可与 ratings 同时提供。"
        ),
    )
    ratings: list[LikertScore | None] | None = Field(
        default=None,
        min_length=1,
        max_length=ROMANTIC_TOTAL_ITEMS,
        description=(
            "按第1..30题顺序提交的1-5分整数列表；"
            "缺题可设为 null，不可与 responses 同时提供。"
        ),
    )
    dimension: RomanticDimension | None = Field(
        default=None,
        description=(
            "仅在 action=list_items 时可选筛选单个维度："
            "attachment_security / intimacy_openness / communication_repair / empathy_attunement / boundary_autonomy。"
        ),
    )


class EnneagramRequest(LikertScaleRequestBase):
    """Request contract for administering or scoring the 45-item Enneagram scale."""

    scale_total_items: ClassVar[int] = ENNEAGRAM_TOTAL_ITEMS
    filter_field_name: ClassVar[str] = "type_key"
    input_constraints: ClassVar[tuple[str, ...]] = (
        "action='score' requires responses XOR ratings and forbids type_key; action='list_items' forbids responses and ratings",
    )

    action: Literal["score", "list_items"] = Field(
        default="score",
        description=(
            "操作模式：list_items 列出45道九型人格题项；"
            "score 对1-5分整数作答计算九型均值、自模份额、z分数、侧翼、三元组(Tritype)与动态箭头。"
        ),
    )
    responses: dict[str, LikertScore | None] | None = Field(
        default=None,
        description=(
            "按题号（'1'..'45'）映射的1-5分整数作答（JSON对象）；"
            "缺题可省略或设为 null，不可与 ratings 同时提供。"
        ),
    )
    ratings: list[LikertScore | None] | None = Field(
        default=None,
        min_length=1,
        max_length=ENNEAGRAM_TOTAL_ITEMS,
        description=(
            "按第1..45题顺序提交的1-5分整数列表；"
            "缺题可设为 null，不可与 responses 同时提供。"
        ),
    )
    type_key: EnneagramTypeKey | None = Field(
        default=None,
        description="仅在 action=list_items 时可选筛选单个人格型号：type_1 .. type_9。",
    )
