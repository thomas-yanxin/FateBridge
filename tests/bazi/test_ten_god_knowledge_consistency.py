"""Ten-god calculation agrees with independent five-element/polarity relations."""

from itertools import product

import pytest

from fatebridge.utils.data import get_shishen, get_ten_god

STEMS = "甲乙丙丁戊己庚辛壬癸"
RELATIONS = {
    0: ("比肩", "劫财", "与日主同五行"),
    1: ("食神", "伤官", "日主所生"),
    2: ("偏财", "正财", "日主所克"),
    3: ("七杀", "正官", "克日主"),
    4: ("偏印", "正印", "生日主"),
}


def independent_relation(day, other):
    day_index, other_index = STEMS.index(day), STEMS.index(other)
    relation = (other_index // 2 - day_index // 2) % 5
    same_polarity = day_index % 2 == other_index % 2
    same_god, different_god, direction = RELATIONS[relation]
    return (
        same_god if same_polarity else different_god,
        direction,
        "同阴阳" if same_polarity else "异阴阳",
    )


@pytest.mark.parametrize("day,other", list(product(STEMS, repeat=2)))
def test_all_stem_pairs_match_both_calculators(day, other) -> None:
    expected, _direction, _polarity = independent_relation(day, other)
    assert get_ten_god(day, other).value == expected
    assert get_shishen(day, other) == expected


@pytest.mark.parametrize("day,other", [("甲", "庚"), ("乙", "辛")])
def test_classical_seven_killings_examples(day: str, other: str) -> None:
    assert independent_relation(day, other)[0] == "七杀"
    assert get_ten_god(day, other).value == "七杀"
    assert get_shishen(day, other) == "七杀"
