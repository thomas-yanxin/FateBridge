"""Regression tests for Unicode U+4DC0..U+4DFF hexagram symbols and Tongshefa zong hexagrams."""

from __future__ import annotations

from fatebridge.application.execution import run_tool
from fatebridge.application.tool_catalog import all_catalog
from fatebridge.core.divination import lookup_hexagram_by_number


def test_all_64_hexagrams_use_standard_unicode_symbols() -> None:
    symbols = []
    for index in range(1, 65):
        hexagram = lookup_hexagram_by_number(index)
        expected = chr(0x4DC0 + index - 1)
        assert hexagram["symbol"] == expected
        symbols.append(hexagram["symbol"])
    assert len(set(symbols)) == 64
    assert symbols[0] == "䷀"
    assert symbols[1] == "䷁"
    assert symbols[63] == "䷿"


def test_four_gua_combination_includes_zong_left_and_zong_right() -> None:
    spec = next(s for s in all_catalog() if s.name == "four_gua_combination")
    payload = {
        "taiyin": "xun",
        "taiyang": "kun",
        "shaoyang": "zhen",
        "shaoyin": "dui",
    }
    res = run_tool(spec, payload).payload
    assert res["zong_left"]["binary_code"] == res["base_left"]["binary_code"][::-1]
    assert res["zong_right"]["binary_code"] == res["base_right"]["binary_code"][::-1]
    assert set(res["zong_relations"]) == {"upper", "lower"}
