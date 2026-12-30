"""Pure deterministic engine for Western & Life Path Numerology."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from pydantic import JsonValue

from fatebridge.utils.civil_time import parse_iso_datetime
from fatebridge.utils.errors import ParameterError

NumerologySystem = Literal["pythagorean", "chaldean"]

MASTER_NUMBERS: frozenset[int] = frozenset({11, 22, 33})
KARMIC_DEBT_NUMBERS: frozenset[int] = frozenset({13, 14, 16, 19})
STANDARD_VOWELS: frozenset[str] = frozenset({"A", "E", "I", "O", "U"})

PYTHAGOREAN_LETTER_VALUES: dict[str, int] = {
    chr(ord("A") + offset): (offset % 9) + 1 for offset in range(26)
}

CHALDEAN_LETTER_VALUES: dict[str, int] = {
    "A": 1,
    "B": 2,
    "C": 3,
    "D": 4,
    "E": 5,
    "F": 8,
    "G": 3,
    "H": 5,
    "I": 1,
    "J": 1,
    "K": 2,
    "L": 3,
    "M": 4,
    "N": 5,
    "O": 7,
    "P": 8,
    "Q": 1,
    "R": 2,
    "S": 3,
    "T": 4,
    "U": 6,
    "V": 6,
    "W": 6,
    "X": 5,
    "Y": 1,
    "Z": 7,
}

PRIMARY_GRID_LINES: tuple[tuple[str, tuple[int, int, int]], ...] = (
    ("1_2_3", (1, 2, 3)),
    ("4_5_6", (4, 5, 6)),
    ("7_8_9", (7, 8, 9)),
    ("1_4_7", (1, 4, 7)),
    ("2_5_8", (2, 5, 8)),
    ("3_6_9", (3, 6, 9)),
    ("1_5_9", (1, 5, 9)),
    ("3_5_7", (3, 5, 7)),
)

MINOR_GRID_DIAGONALS: tuple[tuple[str, tuple[int, int]], ...] = (
    ("2_4", (2, 4)),
    ("2_6", (2, 6)),
    ("4_8", (4, 8)),
    ("6_8", (6, 8)),
)

_NON_LETTER_SPLIT_RE = re.compile(r"[^A-Za-z]+")
_APOSTROPHE_RE = re.compile(r"['\u2019]")
_LATIN_TRANSLITERATION_MAP: dict[str, str] = {
    "Ł": "L",
    "ł": "l",
    "ß": "SS",
    "ẞ": "SS",
    "Æ": "AE",
    "æ": "ae",
    "Œ": "OE",
    "œ": "oe",
    "Ø": "O",
    "ø": "o",
    "Đ": "D",
    "đ": "d",
    "Ð": "D",
    "ð": "d",
    "Þ": "TH",
    "þ": "th",
    "ı": "i",
    "İ": "I",
    "Ħ": "H",
    "ħ": "h",
    "Ŧ": "T",
    "ŧ": "t",
    "Ŋ": "N",
    "ŋ": "n",
    "Ĳ": "IJ",
    "ĳ": "ij",
}
_LATIN_TRANSLITERATION_TABLE = str.maketrans(_LATIN_TRANSLITERATION_MAP)


@dataclass(frozen=True)
class NumberReduction:
    """Lossless Pythagorean/Chaldean reduction preserving intermediate steps."""

    raw_sum: int
    reduction_chain: tuple[int, ...]
    value: int
    single_digit: int
    is_master_number: bool
    karmic_debt: int | None

    def to_dict(self) -> dict[str, JsonValue]:
        chain: list[JsonValue] = list(self.reduction_chain)
        return {
            "raw_sum": self.raw_sum,
            "reduction_chain": chain,
            "value": self.value,
            "single_digit": self.single_digit,
            "is_master_number": self.is_master_number,
            "karmic_debt": self.karmic_debt,
        }


def _int_list(values: Iterable[int]) -> list[JsonValue]:
    return list(values)


def _digit_sum(n: int) -> int:
    total = 0
    while n > 0:
        total += n % 10
        n //= 10
    return total


def _reduce_single_digit_allow_zero(n: int) -> int:
    if n < 0:
        raise ParameterError(
            "数字缩减输入不能为负数",
            [{"path": "value", "code": "negative_number"}],
        )
    cur = n
    while cur >= 10:
        cur = _digit_sum(cur)
    return cur


def reduce_number(
    n: int, *, preserve_master: bool = True, include_karmic_debt: bool = True
) -> NumberReduction:
    """Reduce a non-negative integer while preserving its full reduction chain."""
    if n < 0:
        raise ParameterError(
            "数字缩减输入不能为负数",
            [{"path": "value", "code": "negative_number"}],
        )
    chain: list[int] = [n]
    cur = n
    while cur >= 10:
        cur = _digit_sum(cur)
        chain.append(cur)
    single_digit = chain[-1]
    value = single_digit
    if preserve_master:
        for step in chain:
            if step in MASTER_NUMBERS:
                value = step
                break
    karmic_debt = (
        next((step for step in chain if step in KARMIC_DEBT_NUMBERS), None)
        if include_karmic_debt
        else None
    )
    return NumberReduction(
        raw_sum=n,
        reduction_chain=tuple(chain),
        value=value,
        single_digit=single_digit,
        is_master_number=value in MASTER_NUMBERS,
        karmic_debt=karmic_debt,
    )


def _validate_calendar_date(year: int, month: int, day: int, *, path: str) -> date:
    try:
        return date(year, month, day)
    except ValueError as exc:
        raise ParameterError(
            f"无效公历日期：{year:04d}-{month:02d}-{day:02d}",
            [{"path": path, "code": "invalid_calendar_date"}],
        ) from exc


def _digit_counts_map(digits: list[int]) -> dict[str, int]:
    counts = {f"digit_{d}": 0 for d in range(1, 10)}
    for digit in digits:
        if 1 <= digit <= 9:
            counts[f"digit_{digit}"] += 1
    return counts


def _compute_natal_grid(
    *,
    year: int,
    month: int,
    day: int,
    talent_digits: list[int],
    life_path_straight_single: int,
) -> dict[str, JsonValue]:
    date_str = f"{year:04d}{month:02d}{day:02d}"
    innate_digits = [int(ch) for ch in date_str if ch != "0"]
    innate_counts = _digit_counts_map(innate_digits)

    full_digits = list(innate_digits)
    full_digits.extend(d for d in talent_digits if 1 <= d <= 9)
    if 1 <= life_path_straight_single <= 9:
        full_digits.append(life_path_straight_single)
    full_counts = _digit_counts_map(full_digits)

    present_numbers = [d for d in range(1, 10) if full_counts[f"digit_{d}"] > 0]
    missing_numbers = [d for d in range(1, 10) if full_counts[f"digit_{d}"] == 0]
    present_set = set(present_numbers)

    innate_present_numbers = [
        d for d in range(1, 10) if innate_counts[f"digit_{d}"] > 0
    ]
    innate_missing_numbers = [
        d for d in range(1, 10) if innate_counts[f"digit_{d}"] == 0
    ]
    innate_present_set = set(innate_present_numbers)

    primary_lines = [
        line_id
        for line_id, required in PRIMARY_GRID_LINES
        if all(d in present_set for d in required)
    ]
    full_empty_lines = [
        line_id
        for line_id, required in PRIMARY_GRID_LINES
        if all(d not in present_set for d in required)
    ]
    innate_primary_lines = [
        line_id
        for line_id, required in PRIMARY_GRID_LINES
        if all(d in innate_present_set for d in required)
    ]
    innate_empty_lines = [
        line_id
        for line_id, required in PRIMARY_GRID_LINES
        if all(d not in innate_present_set for d in required)
    ]
    minor_diagonals = [
        diag_id
        for diag_id, required in MINOR_GRID_DIAGONALS
        if all(d in present_set for d in required)
    ]

    innate_counts_json: dict[str, JsonValue] = dict(innate_counts)
    full_counts_json: dict[str, JsonValue] = dict(full_counts)
    present_json: list[JsonValue] = list(present_numbers)
    missing_json: list[JsonValue] = list(missing_numbers)
    innate_present_json: list[JsonValue] = list(innate_present_numbers)
    innate_missing_json: list[JsonValue] = list(innate_missing_numbers)
    primary_json: list[JsonValue] = list(primary_lines)
    full_empty_json: list[JsonValue] = list(full_empty_lines)
    innate_primary_json: list[JsonValue] = list(innate_primary_lines)
    innate_empty_json: list[JsonValue] = list(innate_empty_lines)
    minor_json: list[JsonValue] = list(minor_diagonals)

    return {
        "innate_digit_counts": innate_counts_json,
        "full_digit_counts": full_counts_json,
        "innate_present_numbers": innate_present_json,
        "innate_missing_numbers": innate_missing_json,
        "innate_primary_lines": innate_primary_json,
        "innate_empty_lines": innate_empty_json,
        "present_numbers": present_json,
        "missing_numbers": missing_json,
        "primary_lines": primary_json,
        "full_empty_lines": full_empty_json,
        "minor_diagonals": minor_json,
    }


def _reduce_triangle_pair(a: int, b: int) -> tuple[int, bool]:
    """Reduce a base pair in the Chinese Life Code Triangle, applying 0 + 0 = 5."""
    if a == 0 and b == 0:
        return 5, True
    return _reduce_single_digit_allow_zero(a + b), False


def _compute_life_code_triangle(
    *, year: int, month: int, day: int
) -> dict[str, JsonValue]:
    date_tokens = f"{day:02d}{month:02d}{year // 100:02d}{year % 100:02d}"
    row_1 = [int(ch) for ch in date_tokens]
    i_val, z_i = _reduce_triangle_pair(row_1[0], row_1[1])
    j_val, z_j = _reduce_triangle_pair(row_1[2], row_1[3])
    k_val, z_k = _reduce_triangle_pair(row_1[4], row_1[5])
    l_val, z_l = _reduce_triangle_pair(row_1[6], row_1[7])
    zero_pair_rule_applied = z_i or z_j or z_k or z_l
    row_2 = [i_val, j_val, k_val, l_val]

    m_val = _reduce_single_digit_allow_zero(i_val + j_val)
    n_val = _reduce_single_digit_allow_zero(k_val + l_val)
    row_3 = [m_val, n_val]

    main_code = _reduce_single_digit_allow_zero(m_val + n_val)

    x_code = _reduce_single_digit_allow_zero(i_val + m_val)
    w_code = _reduce_single_digit_allow_zero(j_val + m_val)
    s_code = _reduce_single_digit_allow_zero(x_code + w_code)

    v_code = _reduce_single_digit_allow_zero(k_val + n_val)
    u_code = _reduce_single_digit_allow_zero(l_val + n_val)
    t_code = _reduce_single_digit_allow_zero(v_code + u_code)

    p_code = _reduce_single_digit_allow_zero(m_val + main_code)
    q_code = _reduce_single_digit_allow_zero(n_val + main_code)
    r_code = _reduce_single_digit_allow_zero(p_code + q_code)

    subconscious_code = _reduce_single_digit_allow_zero(i_val + l_val + main_code)

    inner_triplets = [
        f"{i_val}{j_val}{m_val}",
        f"{k_val}{l_val}{n_val}",
        f"{m_val}{n_val}{main_code}",
    ]
    left_triplets = [
        f"{i_val}{m_val}{x_code}",
        f"{j_val}{m_val}{w_code}",
        f"{x_code}{w_code}{s_code}",
    ]
    right_triplets = [
        f"{k_val}{n_val}{v_code}",
        f"{l_val}{n_val}{u_code}",
        f"{v_code}{u_code}{t_code}",
    ]
    top_outer_triplets = [
        f"{m_val}{main_code}{p_code}",
        f"{n_val}{main_code}{q_code}",
        f"{p_code}{q_code}{r_code}",
    ]
    all_12_triplets: list[JsonValue] = [
        *inner_triplets,
        *left_triplets,
        *right_triplets,
        *top_outer_triplets,
    ]

    row_1_json: list[JsonValue] = list(row_1)
    row_2_json: list[JsonValue] = list(row_2)
    row_3_json: list[JsonValue] = list(row_3)

    return {
        "row_1": row_1_json,
        "row_2": row_2_json,
        "row_3": row_3_json,
        "main_code": main_code,
        "zero_pair_rule_applied": zero_pair_rule_applied,
        "codes": {
            "i_code": i_val,
            "j_code": j_val,
            "k_code": k_val,
            "l_code": l_val,
            "m_code": m_val,
            "n_code": n_val,
            "o_code": main_code,
        },
        "outer_codes": {
            "p_code": p_code,
            "q_code": q_code,
            "r_code": r_code,
            "s_code": s_code,
            "t_code": t_code,
            "u_code": u_code,
            "v_code": v_code,
            "w_code": w_code,
            "x_code": x_code,
        },
        "combined_codes": {
            "inner": list(inner_triplets),
            "left": list(left_triplets),
            "right": list(right_triplets),
            "top_outer": list(top_outer_triplets),
            "all_12": all_12_triplets,
        },
        "subconscious_code": subconscious_code,
    }


def _compute_lifespan_cycles(
    *,
    year: int,
    month: int,
    day: int,
    life_path_single: int,
) -> dict[str, JsonValue]:
    m_single = reduce_number(month, preserve_master=False).single_digit
    d_single = reduce_number(day, preserve_master=False).single_digit
    y_single = reduce_number(year, preserve_master=False).single_digit

    p1_num = reduce_number(m_single + d_single, preserve_master=True)
    p2_num = reduce_number(d_single + y_single, preserve_master=True)
    p3_num = reduce_number(p1_num.value + p2_num.value, preserve_master=True)
    p4_num = reduce_number(m_single + y_single, preserve_master=True)

    p1_end = 36 - life_path_single
    p2_end = p1_end + 9
    p3_end = p2_end + 9
    phase_bounds: tuple[tuple[int, int | None], ...] = (
        (0, p1_end),
        (p1_end + 1, p2_end),
        (p2_end + 1, p3_end),
        (p3_end + 1, None),
    )

    pinnacles: list[JsonValue] = [
        {
            "index": idx,
            "start_age": start_age,
            "end_age": end_age,
            "number": number.to_dict(),
        }
        for idx, ((start_age, end_age), number) in enumerate(
            zip(phase_bounds, (p1_num, p2_num, p3_num, p4_num), strict=True),
            start=1,
        )
    ]

    c1_val = abs(m_single - d_single)
    c2_val = abs(d_single - y_single)
    c3_val = abs(c1_val - c2_val)
    c4_val = abs(m_single - y_single)
    challenges: list[JsonValue] = [
        {
            "index": idx,
            "start_age": start_age,
            "end_age": end_age,
            "number": value,
        }
        for idx, ((start_age, end_age), value) in enumerate(
            zip(phase_bounds, (c1_val, c2_val, c3_val, c4_val), strict=True),
            start=1,
        )
    ]

    cycle1_end = 36 - life_path_single
    cycle2_end = cycle1_end + 27
    cycle_specs: tuple[tuple[int, int | None, NumberReduction], ...] = (
        (0, cycle1_end, reduce_number(month, preserve_master=True)),
        (cycle1_end + 1, cycle2_end, reduce_number(day, preserve_master=True)),
        (cycle2_end + 1, None, reduce_number(year, preserve_master=True)),
    )
    life_period_cycles: list[JsonValue] = [
        {
            "index": idx,
            "start_age": start_age,
            "end_age": end_age,
            "number": number.to_dict(),
        }
        for idx, (start_age, end_age, number) in enumerate(cycle_specs, start=1)
    ]

    return {
        "pinnacles": pinnacles,
        "challenges": challenges,
        "life_period_cycles": life_period_cycles,
    }


def _compute_core_birth_numbers(
    *, year: int, month: int, day: int
) -> tuple[dict[str, JsonValue], NumberReduction]:
    month_red = reduce_number(month, preserve_master=True)
    day_red = reduce_number(day, preserve_master=True)
    year_red = reduce_number(year, preserve_master=True)

    life_path = reduce_number(
        month_red.value + day_red.value + year_red.value,
        preserve_master=True,
    )

    date_str = f"{year:04d}{month:02d}{day:02d}"
    straight_total = sum(int(ch) for ch in date_str)
    life_path_straight = reduce_number(straight_total, preserve_master=True)
    talent_digits = (
        [int(ch) for ch in str(straight_total)] if straight_total >= 10 else []
    )
    intermediate_chain_digits: list[JsonValue] = [
        int(ch)
        for step in life_path_straight.reduction_chain[1:-1]
        for ch in str(step)
        if ch != "0"
    ]
    methods_agree = life_path.value == life_path_straight.value

    attitude_number = reduce_number(month + day, preserve_master=True)
    natal_grid = _compute_natal_grid(
        year=year,
        month=month,
        day=day,
        talent_digits=talent_digits,
        life_path_straight_single=life_path_straight.single_digit,
    )
    life_code_triangle = _compute_life_code_triangle(year=year, month=month, day=day)
    lifespan_cycles = _compute_lifespan_cycles(
        year=year,
        month=month,
        day=day,
        life_path_single=life_path.single_digit,
    )

    talent_digits_json: list[JsonValue] = list(talent_digits)

    core_payload: dict[str, JsonValue] = {
        "birth_date": f"{year:04d}-{month:02d}-{day:02d}",
        "life_path": life_path.to_dict(),
        "life_path_straight_sum": life_path_straight.to_dict(),
        "life_path_methods_agree": methods_agree,
        "talent_digits": talent_digits_json,
        "intermediate_chain_digits": intermediate_chain_digits,
        "birthday_number": day_red.to_dict(),
        "attitude_number": attitude_number.to_dict(),
        "generation_number": year_red.to_dict(),
        "natal_grid": natal_grid,
        "life_code_triangle": life_code_triangle,
        "lifespan_cycles": lifespan_cycles,
    }
    return core_payload, life_path


def _normalize_numerology_name_detailed(
    full_name: str, *, path: str = "full_name"
) -> tuple[list[str], list[str]]:
    """CLDR-transliterate and NFKD-fold Latin letters, tracking ignored non-Latin chars."""
    canonical = unicodedata.normalize("NFD", full_name)
    transliterated = canonical.translate(_LATIN_TRANSLITERATION_TABLE)
    decomposed = unicodedata.normalize("NFKD", transliterated)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    ignored_chars = list(
        dict.fromkeys(
            ch
            for ch in stripped
            if unicodedata.category(ch)[:1] in {"L", "N"}
            and not ch.isascii()
            or ("0" <= ch <= "9")
        )
    )
    without_apostrophes = _APOSTROPHE_RE.sub("", stripped)
    words = [
        token.upper()
        for token in _NON_LETTER_SPLIT_RE.split(without_apostrophes)
        if token
    ]
    if not words:
        raise ParameterError(
            f"{path} 规范化后不包含有效的英文字母 A-Z",
            [{"path": path, "code": "no_ascii_letters"}],
        )
    return words, ignored_chars


def normalize_numerology_name(full_name: str, *, path: str = "full_name") -> list[str]:
    """Transliterate and NFKD-fold Latin names to uppercase ASCII A-Z word tokens."""
    words, _ = _normalize_numerology_name_detailed(full_name, path=path)
    return words


def _is_vowel_in_word(word: str, idx: int) -> bool:
    ch = word[idx]
    if ch in STANDARD_VOWELS:
        return True
    if ch != "Y":
        return False
    left_is_vowel = idx > 0 and word[idx - 1] in STANDARD_VOWELS
    right_is_vowel = idx + 1 < len(word) and word[idx + 1] in STANDARD_VOWELS
    return not left_is_vowel and not right_is_vowel


def _letter_map_for_system(system: NumerologySystem) -> dict[str, int]:
    if system == "pythagorean":
        return PYTHAGOREAN_LETTER_VALUES
    if system == "chaldean":
        return CHALDEAN_LETTER_VALUES
    raise ParameterError(
        f"不支持的灵数字母映射体系：{system}",
        [
            {
                "path": "system",
                "code": "invalid_system",
                "constraints": {"allowed": ["pythagorean", "chaldean"]},
            }
        ],
    )


def _reduce_name_sum(total: int, *, use_karmic: bool) -> NumberReduction:
    return reduce_number(
        total,
        preserve_master=True,
        include_karmic_debt=use_karmic,
    )


def _score_name_words(
    words: list[str],
    letter_map: dict[str, int],
    max_digit: int,
    *,
    use_karmic: bool,
) -> tuple[
    list[dict[str, JsonValue]],
    list[int],
    list[int],
    list[int],
    dict[int, int],
    dict[str, JsonValue] | None,
    list[JsonValue],
]:
    letter_breakdown: list[dict[str, JsonValue]] = []
    all_values: list[int] = []
    vowel_values: list[int] = []
    consonant_values: list[int] = []
    digit_counts: dict[int, int] = {d: 0 for d in range(1, max_digit + 1)}
    first_vowel: dict[str, JsonValue] | None = None
    word_numbers: list[JsonValue] = []
    global_idx = 0
    for word_idx, word in enumerate(words):
        word_all: list[int] = []
        word_vowels: list[int] = []
        word_consonants: list[int] = []
        for char_idx, letter in enumerate(word):
            val = letter_map[letter]
            is_vowel = _is_vowel_in_word(word, char_idx)
            letter_breakdown.append(
                {
                    "index": global_idx,
                    "word_index": word_idx,
                    "letter": letter,
                    "value": val,
                    "is_vowel": is_vowel,
                }
            )
            all_values.append(val)
            word_all.append(val)
            digit_counts[val] += 1
            if is_vowel:
                vowel_values.append(val)
                word_vowels.append(val)
                if first_vowel is None and word_idx == 0:
                    first_vowel = {"letter": letter, "value": val}
            else:
                consonant_values.append(val)
                word_consonants.append(val)
            global_idx += 1
        word_numbers.append(
            {
                "word_index": word_idx,
                "word": word,
                "expression": _reduce_name_sum(
                    sum(word_all), use_karmic=use_karmic
                ).to_dict(),
                "soul_urge": _reduce_name_sum(
                    sum(word_vowels), use_karmic=use_karmic
                ).to_dict(),
                "personality": _reduce_name_sum(
                    sum(word_consonants), use_karmic=use_karmic
                ).to_dict(),
            }
        )
    if first_vowel is None:
        first_vowel = next(
            (
                {"letter": entry["letter"], "value": entry["value"]}
                for entry in letter_breakdown
                if entry["is_vowel"] is True
            ),
            None,
        )
    return (
        letter_breakdown,
        all_values,
        vowel_values,
        consonant_values,
        digit_counts,
        first_vowel,
        word_numbers,
    )


def _compute_name_profile(
    *,
    full_name: str,
    system: NumerologySystem,
    life_path: NumberReduction,
    path: str = "full_name",
) -> tuple[dict[str, JsonValue], list[str]]:
    words, ignored_chars = _normalize_numerology_name_detailed(full_name, path=path)
    letter_map = _letter_map_for_system(system)
    max_digit = 9 if system == "pythagorean" else 8
    use_karmic = system != "chaldean"
    (
        letter_breakdown,
        all_values,
        vowel_values,
        consonant_values,
        digit_counts,
        first_vowel,
        word_numbers,
    ) = _score_name_words(words, letter_map, max_digit, use_karmic=use_karmic)

    expression_number = _reduce_name_sum(sum(all_values), use_karmic=use_karmic)
    soul_urge_number = _reduce_name_sum(sum(vowel_values), use_karmic=use_karmic)
    personality_number = _reduce_name_sum(sum(consonant_values), use_karmic=use_karmic)
    maturity_number = _reduce_name_sum(
        life_path.value + expression_number.value, use_karmic=use_karmic
    )
    balance_number = _reduce_name_sum(
        sum(letter_map[word[0]] for word in words), use_karmic=use_karmic
    )
    max_count = max(digit_counts.values())
    first_word = words[0]
    profile: dict[str, JsonValue] = {
        "normalized_name": " ".join(words),
        "word_count": len(words),
        "system": system,
        "expression_number": expression_number.to_dict(),
        "soul_urge_number": soul_urge_number.to_dict(),
        "personality_number": personality_number.to_dict(),
        "maturity_number": maturity_number.to_dict(),
        "balance_number": balance_number.to_dict(),
        "hidden_passion_numbers": [
            d for d in range(1, max_digit + 1) if digit_counts[d] == max_count
        ],
        "karmic_lesson_numbers": [
            d for d in range(1, max_digit + 1) if digit_counts[d] == 0
        ],
        "subconscious_self_number": sum(
            1 for d in range(1, max_digit + 1) if digit_counts[d] > 0
        ),
        "cornerstone": {"letter": first_word[0], "value": letter_map[first_word[0]]},
        "capstone": {"letter": first_word[-1], "value": letter_map[first_word[-1]]},
        "first_vowel": first_vowel,
        "digit_counts": {
            f"digit_{d}": digit_counts[d] for d in range(1, max_digit + 1)
        },
        "word_numbers": word_numbers,
        "letter_breakdown": list(letter_breakdown),
    }
    if ignored_chars:
        profile["ignored_characters"] = list(ignored_chars)
    return profile, words


def _active_cycle_index(age: int, cycles: list[JsonValue]) -> int:
    for item in cycles:
        assert isinstance(item, dict)
        start_age = item["start_age"]
        end_age = item["end_age"]
        assert isinstance(start_age, int)
        if end_age is None:
            if age >= start_age:
                idx = item["index"]
                assert isinstance(idx, int)
                return idx
        else:
            assert isinstance(end_age, int)
            if start_age <= age <= end_age:
                idx = item["index"]
                assert isinstance(idx, int)
                return idx
    raise ParameterError(
        f"无法为年龄 {age} 匹配有效周期",
        [{"path": "age", "code": "cycle_out_of_range"}],
    )


def _transit_for_track(
    *,
    track: Literal["physical", "mental", "spiritual"],
    source_text: str,
    age: int,
    letter_map: dict[str, int],
) -> dict[str, JsonValue]:
    durations = [letter_map[ch] for ch in source_text]
    total_duration = sum(durations)
    cycle_number = (age // total_duration) + 1
    cycle_base_age = (cycle_number - 1) * total_duration
    offset = age % total_duration

    cursor = 0
    for letter, duration in zip(source_text, durations, strict=True):
        if cursor <= offset < cursor + duration:
            start_age = cycle_base_age + cursor
            return {
                "track": track,
                "source_text": source_text,
                "letter": letter,
                "value": duration,
                "start_age": start_age,
                "end_age": start_age + duration - 1,
                "cycle_number": cycle_number,
            }
        cursor += duration
    raise ParameterError(
        "姓名行运字母周期计算失败",
        [{"path": "full_name", "code": "transit_calculation_failed"}],
    )


def _compute_transit_letters(
    *, words: list[str], age: int, system: NumerologySystem
) -> tuple[list[JsonValue], dict[str, JsonValue], str]:
    letter_map = _letter_map_for_system(system)
    if len(words) >= 3:
        tracks: list[tuple[Literal["physical", "mental", "spiritual"], str]] = [
            ("physical", words[0]),
            ("mental", "".join(words[1:-1])),
            ("spiritual", words[-1]),
        ]
        mental_track_source = "middle_name"
    elif len(words) == 2:
        tracks = [
            ("physical", words[0]),
            ("mental", words[-1]),
            ("spiritual", words[-1]),
        ]
        mental_track_source = "surname_fallback"
    else:
        tracks = [
            ("physical", words[0]),
            ("mental", words[0]),
            ("spiritual", words[0]),
        ]
        mental_track_source = "single_name_fallback"

    raw_transits = [
        _transit_for_track(
            track=track, source_text=text, age=age, letter_map=letter_map
        )
        for track, text in tracks
    ]
    essence_sum = sum(int(str(item["value"])) for item in raw_transits)
    essence_number = reduce_number(
        essence_sum,
        preserve_master=True,
        include_karmic_debt=(system != "chaldean"),
    )
    transit_letters: list[JsonValue] = list(raw_transits)
    return transit_letters, essence_number.to_dict(), mental_track_source


def _resolve_analysis_date(
    *,
    analysis_year: int | None,
    analysis_month: int | None,
    analysis_day: int | None,
    analysis_datetime: datetime | str | None,
) -> date | None:
    parsed_dt: datetime | None = None
    if analysis_datetime is not None:
        if isinstance(analysis_datetime, datetime):
            parsed_dt = analysis_datetime
        elif isinstance(analysis_datetime, str):
            try:
                parsed_dt = parse_iso_datetime(analysis_datetime)
            except ValueError as exc:
                raise ParameterError(
                    f"analysis_datetime 格式无效：{analysis_datetime}",
                    [{"path": "analysis_datetime", "code": "invalid_datetime"}],
                ) from exc

    provided_parts = [analysis_year, analysis_month, analysis_day]
    if any(part is not None for part in provided_parts) and not all(
        part is not None for part in provided_parts
    ):
        raise ParameterError(
            "analysis_year、analysis_month、analysis_day 必须同时提供",
            [{"path": "analysis_year", "code": "incomplete_analysis_date"}],
        )

    if (
        analysis_year is not None
        and analysis_month is not None
        and analysis_day is not None
    ):
        part_date = _validate_calendar_date(
            analysis_year, analysis_month, analysis_day, path="analysis_date"
        )
        if parsed_dt is not None and parsed_dt.date() != part_date:
            raise ParameterError(
                "analysis_datetime 与 analysis_year/month/day 日期不一致",
                [{"path": "analysis_datetime", "code": "conflicting_analysis_date"}],
            )
        return part_date

    if parsed_dt is not None:
        return parsed_dt.date()
    return None


def _compute_timing(
    *,
    birth_date: date,
    analysis_date: date,
    lifespan_cycles: dict[str, JsonValue],
    name_words: list[str] | None,
    system: NumerologySystem,
) -> dict[str, JsonValue]:
    if analysis_date < birth_date:
        raise ParameterError(
            "分析日期不能早于出生日期",
            [{"path": "analysis_date", "code": "analysis_before_birth"}],
        )

    age = (
        analysis_date.year
        - birth_date.year
        - (
            1
            if (analysis_date.month, analysis_date.day)
            < (birth_date.month, birth_date.day)
            else 0
        )
    )

    universal_year = reduce_number(analysis_date.year, preserve_master=True)
    a_month = reduce_number(analysis_date.month, preserve_master=True)
    a_day = reduce_number(analysis_date.day, preserve_master=True)

    universal_month = reduce_number(
        universal_year.value + a_month.value, preserve_master=True
    )
    universal_day = reduce_number(
        universal_month.value + a_day.value, preserve_master=True
    )

    b_month = reduce_number(birth_date.month, preserve_master=True)
    b_day = reduce_number(birth_date.day, preserve_master=True)

    personal_year = reduce_number(
        b_month.value + b_day.value + universal_year.value,
        preserve_master=True,
    )
    personal_month = reduce_number(
        personal_year.value + a_month.value, preserve_master=True
    )
    personal_day = reduce_number(
        personal_month.value + a_day.value, preserve_master=True
    )

    rollover_cal_year = (
        analysis_date.year
        if (analysis_date.month, analysis_date.day)
        >= (birth_date.month, birth_date.day)
        else analysis_date.year - 1
    )
    rollover_universal_year = reduce_number(rollover_cal_year, preserve_master=True)
    personal_year_birthday_rollover = reduce_number(
        b_month.value + b_day.value + rollover_universal_year.value,
        preserve_master=True,
    )

    pinnacles = lifespan_cycles["pinnacles"]
    challenges = lifespan_cycles["challenges"]
    period_cycles = lifespan_cycles["life_period_cycles"]
    assert isinstance(pinnacles, list)
    assert isinstance(challenges, list)
    assert isinstance(period_cycles, list)

    timing_payload: dict[str, JsonValue] = {
        "analysis_date": analysis_date.isoformat(),
        "age": age,
        "universal_year": universal_year.to_dict(),
        "universal_month": universal_month.to_dict(),
        "universal_day": universal_day.to_dict(),
        "personal_year": personal_year.to_dict(),
        "personal_year_birthday_rollover": personal_year_birthday_rollover.to_dict(),
        "personal_year_methods_agree": (
            personal_year.value == personal_year_birthday_rollover.value
        ),
        "personal_month": personal_month.to_dict(),
        "personal_day": personal_day.to_dict(),
        "active_pinnacle_index": _active_cycle_index(age, pinnacles),
        "active_challenge_index": _active_cycle_index(age, challenges),
        "active_period_cycle_index": _active_cycle_index(age, period_cycles),
    }

    if name_words is not None:
        transit_letters, essence_number, mental_track_source = _compute_transit_letters(
            words=name_words, age=age, system=system
        )
        timing_payload["essence_number"] = essence_number
        timing_payload["mental_track_source"] = mental_track_source
        timing_payload["transit_letters"] = transit_letters

    return timing_payload


def _compute_compatibility(
    *,
    person1_core: dict[str, JsonValue],
    person1_life_path: NumberReduction,
    person2_birth_year: int,
    person2_birth_month: int,
    person2_birth_day: int,
    person2_full_name: str | None,
    system: NumerologySystem,
) -> dict[str, JsonValue]:
    _validate_calendar_date(
        person2_birth_year,
        person2_birth_month,
        person2_birth_day,
        path="person2_birth_date",
    )
    person2_core, person2_life_path = _compute_core_birth_numbers(
        year=person2_birth_year,
        month=person2_birth_month,
        day=person2_birth_day,
    )

    grid1 = person1_core["natal_grid"]
    grid2 = person2_core["natal_grid"]
    assert isinstance(grid1, dict)
    assert isinstance(grid2, dict)

    p1_present_raw = grid1["present_numbers"]
    p1_missing_raw = grid1["missing_numbers"]
    p2_present_raw = grid2["present_numbers"]
    p2_missing_raw = grid2["missing_numbers"]
    counts1_raw = grid1["full_digit_counts"]
    counts2_raw = grid2["full_digit_counts"]
    assert isinstance(p1_present_raw, list)
    assert isinstance(p1_missing_raw, list)
    assert isinstance(p2_present_raw, list)
    assert isinstance(p2_missing_raw, list)
    assert isinstance(counts1_raw, dict)
    assert isinstance(counts2_raw, dict)

    p1_present = {int(str(x)) for x in p1_present_raw}
    p1_missing = {int(str(x)) for x in p1_missing_raw}
    p2_present = {int(str(x)) for x in p2_present_raw}
    p2_missing = {int(str(x)) for x in p2_missing_raw}

    combined_present = p1_present | p2_present
    combined_digit_counts: dict[str, JsonValue] = {
        f"digit_{d}": int(str(counts1_raw[f"digit_{d}"]))
        + int(str(counts2_raw[f"digit_{d}"]))
        for d in range(1, 10)
    }

    life_path_sum_reduction = reduce_number(
        person1_life_path.value + person2_life_path.value,
        preserve_master=True,
    )
    life_path_difference = abs(
        person1_life_path.single_digit - person2_life_path.single_digit
    )

    shared_present_json = _int_list(sorted(p1_present & p2_present))
    shared_missing_json = _int_list(sorted(p1_missing & p2_missing))
    p1_fills_json = _int_list(sorted(p1_present & p2_missing))
    p2_fills_json = _int_list(sorted(p2_present & p1_missing))
    combined_missing_json = _int_list(sorted(set(range(1, 10)) - combined_present))

    compat_payload: dict[str, JsonValue] = {
        "person2_birth_date": person2_core["birth_date"],
        "person2_core": person2_core,
        "life_path_sum_reduction": life_path_sum_reduction.to_dict(),
        "life_path_difference": life_path_difference,
        "shared_present_numbers": shared_present_json,
        "shared_missing_numbers": shared_missing_json,
        "person1_fills_for_person2": p1_fills_json,
        "person2_fills_for_person1": p2_fills_json,
        "combined_grid_missing_numbers": combined_missing_json,
        "combined_digit_counts": combined_digit_counts,
    }

    if person2_full_name is not None:
        p2_name_profile, _ = _compute_name_profile(
            full_name=person2_full_name,
            system=system,
            life_path=person2_life_path,
            path="person2_full_name",
        )
        compat_payload["person2_name_profile"] = p2_name_profile

    return compat_payload


def _build_provenance(system: NumerologySystem) -> dict[str, JsonValue]:
    master_json = _int_list(sorted(MASTER_NUMBERS))
    karmic_json = _int_list(sorted(KARMIC_DEBT_NUMBERS)) if system != "chaldean" else []
    primary_lines_json: dict[str, JsonValue] = {
        f"line_{line_id}": _int_list(digits) for line_id, digits in PRIMARY_GRID_LINES
    }
    minor_diags_json: dict[str, JsonValue] = {
        f"line_{diag_id}": _int_list(digits) for diag_id, digits in MINOR_GRID_DIAGONALS
    }
    return {
        "method_id": "fatebridge.life_numerology.v1",
        "system": system,
        "master_numbers": master_json,
        "karmic_debt_numbers": karmic_json,
        "life_path_primary_rule": "pythagorean_component_first_preserving_11_22_33",
        "life_path_secondary_rule": "straight_8_digit_sum_with_talent_digits",
        "natal_grid_rule": "innate_yyyymmdd_plus_talent_digits_plus_straight_life_path_single_digit",
        "life_code_triangle_rule": "dd_mm_cc_yy_five_tier_single_digit_reduction_with_outer_and_subconscious_codes",
        "pinnacle_boundary_rule": "p1_end = 36 - life_path_single_digit; p2 = +9; p3 = +9; p4 = open",
        "life_period_cycle_boundary_rule": "c1_end = 36 - life_path_single_digit; c2_end = c1_end + 27; c3 = open",
        "y_vowel_rule": "y_is_vowel_iff_neither_adjacent_letter_in_word_is_aeiou",
        "name_transliteration_rule": "cldr_latin_ascii_then_nfkd",
        "primary_grid_lines": primary_lines_json,
        "minor_grid_diagonals": minor_diags_json,
    }


def calculate_numerology_profile(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    full_name: str | None = None,
    system: NumerologySystem = "pythagorean",
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_datetime: datetime | str | None = None,
    person2_birth_year: int | None = None,
    person2_birth_month: int | None = None,
    person2_birth_day: int | None = None,
    person2_full_name: str | None = None,
) -> dict[str, JsonValue]:
    """Compute complete Western & Life Path Numerology deterministic facts."""
    _letter_map_for_system(system)
    birth_date = _validate_calendar_date(
        birth_year, birth_month, birth_day, path="birth_date"
    )

    core_payload, life_path = _compute_core_birth_numbers(
        year=birth_year,
        month=birth_month,
        day=birth_day,
    )

    result: dict[str, JsonValue] = {
        **core_payload,
        "system": system,
    }

    name_words: list[str] | None = None
    if full_name is not None:
        name_profile, name_words = _compute_name_profile(
            full_name=full_name,
            system=system,
            life_path=life_path,
            path="full_name",
        )
        result["name_profile"] = name_profile

    analysis_date = _resolve_analysis_date(
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_datetime=analysis_datetime,
    )
    if analysis_date is not None:
        lifespan_cycles = core_payload["lifespan_cycles"]
        assert isinstance(lifespan_cycles, dict)
        result["timing"] = _compute_timing(
            birth_date=birth_date,
            analysis_date=analysis_date,
            lifespan_cycles=lifespan_cycles,
            name_words=name_words,
            system=system,
        )

    p2_parts = [person2_birth_year, person2_birth_month, person2_birth_day]
    if any(part is not None for part in p2_parts):
        if not all(part is not None for part in p2_parts):
            raise ParameterError(
                "person2_birth_year、person2_birth_month、person2_birth_day 必须同时提供",
                [
                    {
                        "path": "person2_birth_year",
                        "code": "incomplete_person2_birth_date",
                    }
                ],
            )
        assert person2_birth_year is not None
        assert person2_birth_month is not None
        assert person2_birth_day is not None
        result["compatibility"] = _compute_compatibility(
            person1_core=core_payload,
            person1_life_path=life_path,
            person2_birth_year=person2_birth_year,
            person2_birth_month=person2_birth_month,
            person2_birth_day=person2_birth_day,
            person2_full_name=person2_full_name,
            system=system,
        )
    elif person2_full_name is not None:
        raise ParameterError(
            "提供 person2_full_name 时必须同时提供 person2_birth_year/month/day",
            [
                {
                    "path": "person2_birth_year",
                    "code": "person2_full_name_requires_birth_date",
                }
            ],
        )

    result["provenance"] = _build_provenance(system)
    warnings: list[JsonValue] = []
    name_profile_val = result.get("name_profile")
    if isinstance(name_profile_val, dict):
        ignored_p1 = name_profile_val.get("ignored_characters")
        if isinstance(ignored_p1, list) and ignored_p1:
            chars_text = "".join(str(ch) for ch in ignored_p1)
            warnings.append(
                f"full_name 包含非字母字符（{chars_text}），已从字母计分中排除"
            )
    compat_val = result.get("compatibility")
    if isinstance(compat_val, dict):
        p2_profile = compat_val.get("person2_name_profile")
        if isinstance(p2_profile, dict):
            ignored_p2 = p2_profile.get("ignored_characters")
            if isinstance(ignored_p2, list) and ignored_p2:
                chars_text = "".join(str(ch) for ch in ignored_p2)
                warnings.append(
                    f"person2_full_name 包含非字母字符（{chars_text}），已从字母计分中排除"
                )
    if warnings:
        result["warnings"] = warnings
    return result
