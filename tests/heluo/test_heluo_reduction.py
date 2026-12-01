"""Regression tests for Heluo Tian/Di number reduction above 50/60."""

from __future__ import annotations

from fatebridge.core.heluo.chart import _reduce_di, _reduce_tian, calculate


def test_heluo_reduce_tian_loops_above_fifty() -> None:
    assert _reduce_tian(50) == 5
    assert _reduce_tian(51) == 1
    assert _reduce_tian(55) == 5
    assert _reduce_tian(60) == 1
    assert _reduce_tian(68) == 8
    assert _reduce_tian(72) == 2

    chart = calculate(
        four_pillars={"year": "丁酉", "month": "己酉", "day": "丁酉", "hour": "己酉"},
        gender="male",
        hour_zhi="酉",
        birth_year=1957,
        month_zhi="酉",
    )
    assert chart["tian"] == 68
    assert chart["tian_num"] == 8
    assert chart["tian_gua"] == "艮"


def test_heluo_reduce_di_loops_above_sixty() -> None:
    assert _reduce_di(60) == 3
    assert _reduce_di(68) == 8
    assert _reduce_di(70) == 1
