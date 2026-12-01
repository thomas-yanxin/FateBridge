"""统摄法四卦组合（复用 core/divination.py 卦象构建与互错算子）。"""

from __future__ import annotations

from typing import Any, TypedDict

from fatebridge.core.divination import (
    BAGUA_BY_NAME,
    build_hexagram,
    build_inverted_hexagram,
    build_mutual_hexagram,
    build_opposite_hexagram,
)
from fatebridge.core.hexagram_relations import ELEMENT_CONTROLS, ELEMENT_GENERATES


class TrigramPayload(TypedDict):
    name: str
    nature: str
    element: str
    lines: list[int]
    symbol: str


class HexagramPayload(TypedDict):
    name: str
    upper: TrigramPayload
    lower: TrigramPayload
    lines: list[int]
    binary_code: str
    symbol: str


class TongSheFaResult(TypedDict):
    analysis_type: str
    analysis_context: dict[str, str]
    selected: dict[str, str]
    base_left: HexagramPayload
    base_right: HexagramPayload
    mutual_left: HexagramPayload
    mutual_right: HexagramPayload
    opposite_left: HexagramPayload
    opposite_right: HexagramPayload
    zong_left: HexagramPayload
    zong_right: HexagramPayload
    left_elem: str
    right_elem: str
    lower_left_elem: str
    lower_right_elem: str
    main_relation: str
    lower_relation: str
    mutual_relations: dict[str, str]
    opposite_relations: dict[str, str]
    zong_relations: dict[str, str]


def _bagua(name: str) -> TrigramPayload:
    source = BAGUA_BY_NAME[name]
    return {
        "name": name,
        "nature": source["nature"],
        "element": source["element"],
        "lines": list(source["lines"]),
        "symbol": source["symbol"],
    }


def _to_tongshefa_hexagram(raw: dict[str, Any]) -> HexagramPayload:
    upper = _bagua(raw["upper"]["name"])
    lower = _bagua(raw["lower"]["name"])
    lines = list(raw["lines"])
    return {
        "name": raw["name"],
        "upper": upper,
        "lower": lower,
        "lines": lines,
        "binary_code": raw["binary_code"],
        "symbol": raw["symbol"],
    }


def _hex(upper: TrigramPayload, lower: TrigramPayload) -> HexagramPayload:
    return _to_tongshefa_hexagram(build_hexagram(upper["name"], lower["name"]))


def _element_relationship(left_element: str, right_element: str) -> str:
    if left_element == right_element:
        return "思同实"
    if ELEMENT_GENERATES[left_element] == right_element:
        return "思生实"
    if ELEMENT_CONTROLS[left_element] == right_element:
        return "思克实"
    if ELEMENT_GENERATES[right_element] == left_element:
        return "实生思"
    if ELEMENT_CONTROLS[right_element] == left_element:
        return "实克思"
    return "思同实"


def _hexagram_pair_relations(
    left: HexagramPayload, right: HexagramPayload
) -> dict[str, str]:
    return {
        "upper": _element_relationship(
            left["upper"]["element"], right["upper"]["element"]
        ),
        "lower": _element_relationship(
            left["lower"]["element"], right["lower"]["element"]
        ),
    }


def build_tongshefa_result(
    *,
    taiyin: str | None = None,
    taiyang: str | None = None,
    shaoyang: str | None = None,
    shaoyin: str | None = None,
) -> TongSheFaResult:
    """Compute Tongshefa left/right base, mutual, opposite hexagrams and relations."""
    selected: dict[str, str] = {}
    for field, value in (
        ("taiyin", taiyin),
        ("taiyang", taiyang),
        ("shaoyang", shaoyang),
        ("shaoyin", shaoyin),
    ):
        if value is None or value not in BAGUA_BY_NAME:
            raise ValueError(f"{field}必须为乾、兑、离、震、巽、坎、艮或坤")
        selected[field] = value

    raw_left = build_hexagram(selected["taiyin"], selected["shaoyang"])
    raw_right = build_hexagram(selected["taiyang"], selected["shaoyin"])
    base_left = _to_tongshefa_hexagram(raw_left)
    base_right = _to_tongshefa_hexagram(raw_right)
    mutual_left = _to_tongshefa_hexagram(build_mutual_hexagram(raw_left))
    mutual_right = _to_tongshefa_hexagram(build_mutual_hexagram(raw_right))
    opposite_left = _to_tongshefa_hexagram(build_opposite_hexagram(raw_left))
    opposite_right = _to_tongshefa_hexagram(build_opposite_hexagram(raw_right))
    zong_left = _to_tongshefa_hexagram(build_inverted_hexagram(raw_left))
    zong_right = _to_tongshefa_hexagram(build_inverted_hexagram(raw_right))

    left_element = base_left["upper"]["element"]
    right_element = base_right["upper"]["element"]
    lower_left_element = base_left["lower"]["element"]
    lower_right_element = base_right["lower"]["element"]
    main_relation = _element_relationship(left_element, right_element)
    lower_relation = _element_relationship(lower_left_element, lower_right_element)
    mutual_relations = _hexagram_pair_relations(mutual_left, mutual_right)
    opposite_relations = _hexagram_pair_relations(opposite_left, opposite_right)
    zong_relations = _hexagram_pair_relations(zong_left, zong_right)

    return {
        "analysis_type": "统摄法分析",
        "analysis_context": selected,
        "selected": selected,
        "base_left": base_left,
        "base_right": base_right,
        "mutual_left": mutual_left,
        "mutual_right": mutual_right,
        "opposite_left": opposite_left,
        "opposite_right": opposite_right,
        "zong_left": zong_left,
        "zong_right": zong_right,
        "left_elem": left_element,
        "right_elem": right_element,
        "lower_left_elem": lower_left_element,
        "lower_right_elem": lower_right_element,
        "main_relation": main_relation,
        "lower_relation": lower_relation,
        "mutual_relations": mutual_relations,
        "opposite_relations": opposite_relations,
        "zong_relations": zong_relations,
    }
