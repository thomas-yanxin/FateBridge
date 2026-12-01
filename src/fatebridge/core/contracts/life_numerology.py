"""Public output contracts for Western & Life Path Numerology."""

from __future__ import annotations

from typing import Annotated, Literal

from fatebridge.core.contracts.base import (
    FULL_FACT,
    PRESENT_FACT,
    AuditOutput,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.life_numerology.calculator import NumerologySystem
from fatebridge.core.receipt_models import RunMetadata


class NumberReductionOutput(PartialOutput):
    raw_sum: Annotated[int | None, FULL_FACT] = None
    reduction_chain: Annotated[list[int] | None, FULL_FACT] = None
    value: Annotated[int | None, FULL_FACT] = None
    single_digit: Annotated[int | None, FULL_FACT] = None
    is_master_number: Annotated[bool | None, FULL_FACT] = None
    karmic_debt: Annotated[int | None, PRESENT_FACT] = None


class DigitCountsOutput(PartialOutput):
    digit_1: int | None = None
    digit_2: int | None = None
    digit_3: int | None = None
    digit_4: int | None = None
    digit_5: int | None = None
    digit_6: int | None = None
    digit_7: int | None = None
    digit_8: int | None = None
    digit_9: int | None = None


class NatalGridOutput(PartialOutput):
    innate_digit_counts: Annotated[DigitCountsOutput | None, FULL_FACT] = None
    full_digit_counts: Annotated[DigitCountsOutput | None, FULL_FACT] = None
    present_numbers: Annotated[list[int] | None, FULL_FACT] = None
    missing_numbers: Annotated[list[int] | None, FULL_FACT] = None
    primary_lines: Annotated[list[str] | None, FULL_FACT] = None
    minor_diagonals: Annotated[list[str] | None, FULL_FACT] = None


class LifeCodeOuterCodesOutput(PartialOutput):
    left_top: Annotated[int | None, FULL_FACT] = None
    left_bottom: Annotated[int | None, FULL_FACT] = None
    left_sum: Annotated[int | None, FULL_FACT] = None
    right_top: Annotated[int | None, FULL_FACT] = None
    right_bottom: Annotated[int | None, FULL_FACT] = None
    right_sum: Annotated[int | None, FULL_FACT] = None
    bottom_sum: Annotated[int | None, FULL_FACT] = None


class LifeCodeTriangleOutput(PartialOutput):
    row_1: Annotated[list[int] | None, FULL_FACT] = None
    row_2: Annotated[list[int] | None, FULL_FACT] = None
    row_3: Annotated[list[int] | None, FULL_FACT] = None
    main_code: Annotated[int | None, FULL_FACT] = None
    outer_codes: Annotated[LifeCodeOuterCodesOutput | None, FULL_FACT] = None
    subconscious_code: Annotated[int | None, FULL_FACT] = None


class PinnacleCycleOutput(PartialOutput):
    index: Annotated[int | None, FULL_FACT] = None
    start_age: Annotated[int | None, FULL_FACT] = None
    end_age: Annotated[int | None, PRESENT_FACT] = None
    number: Annotated[NumberReductionOutput | None, FULL_FACT] = None


class ChallengeCycleOutput(PartialOutput):
    index: Annotated[int | None, FULL_FACT] = None
    start_age: Annotated[int | None, FULL_FACT] = None
    end_age: Annotated[int | None, PRESENT_FACT] = None
    number: Annotated[int | None, FULL_FACT] = None


class LifePeriodCycleOutput(PartialOutput):
    index: Annotated[int | None, FULL_FACT] = None
    start_age: Annotated[int | None, FULL_FACT] = None
    end_age: Annotated[int | None, PRESENT_FACT] = None
    number: Annotated[NumberReductionOutput | None, FULL_FACT] = None


class LifespanCyclesOutput(PartialOutput):
    pinnacles: Annotated[list[PinnacleCycleOutput] | None, FULL_FACT] = None
    challenges: Annotated[list[ChallengeCycleOutput] | None, FULL_FACT] = None
    life_period_cycles: Annotated[list[LifePeriodCycleOutput] | None, FULL_FACT] = None


class LetterValueOutput(PartialOutput):
    letter: Annotated[str | None, FULL_FACT] = None
    value: Annotated[int | None, FULL_FACT] = None


class LetterBreakdownEntryOutput(PartialOutput):
    index: Annotated[int | None, FULL_FACT] = None
    word_index: Annotated[int | None, FULL_FACT] = None
    letter: Annotated[str | None, FULL_FACT] = None
    value: Annotated[int | None, FULL_FACT] = None
    is_vowel: Annotated[bool | None, FULL_FACT] = None


class NameProfileOutput(PartialOutput):
    normalized_name: Annotated[str | None, FULL_FACT] = None
    word_count: Annotated[int | None, FULL_FACT] = None
    system: Annotated[NumerologySystem | None, FULL_FACT] = None
    expression_number: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    soul_urge_number: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    personality_number: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    maturity_number: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    balance_number: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    hidden_passion_numbers: Annotated[list[int] | None, FULL_FACT] = None
    karmic_lesson_numbers: Annotated[list[int] | None, FULL_FACT] = None
    subconscious_self_number: Annotated[int | None, FULL_FACT] = None
    cornerstone: Annotated[LetterValueOutput | None, FULL_FACT] = None
    capstone: Annotated[LetterValueOutput | None, FULL_FACT] = None
    first_vowel: Annotated[LetterValueOutput | None, PRESENT_FACT] = None
    digit_counts: Annotated[DigitCountsOutput | None, FULL_FACT] = None
    letter_breakdown: list[LetterBreakdownEntryOutput] | None = None


class TransitLetterOutput(PartialOutput):
    track: Annotated[Literal["physical", "mental", "spiritual"] | None, FULL_FACT] = (
        None
    )
    source_text: Annotated[str | None, FULL_FACT] = None
    letter: Annotated[str | None, FULL_FACT] = None
    value: Annotated[int | None, FULL_FACT] = None
    start_age: Annotated[int | None, FULL_FACT] = None
    end_age: Annotated[int | None, FULL_FACT] = None
    cycle_number: Annotated[int | None, FULL_FACT] = None


class NumerologyTimingOutput(PartialOutput):
    analysis_date: Annotated[str | None, FULL_FACT] = None
    age: Annotated[int | None, FULL_FACT] = None
    universal_year: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    universal_month: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    universal_day: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    personal_year: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    personal_month: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    personal_day: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    active_pinnacle_index: Annotated[int | None, FULL_FACT] = None
    active_challenge_index: Annotated[int | None, FULL_FACT] = None
    active_period_cycle_index: Annotated[int | None, FULL_FACT] = None
    essence_number: NumberReductionOutput | None = None
    transit_letters: list[TransitLetterOutput] | None = None


class NumerologyCoreProfileOutput(PartialOutput):
    birth_date: Annotated[str | None, FULL_FACT] = None
    life_path: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    life_path_straight_sum: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    life_path_methods_agree: Annotated[bool | None, FULL_FACT] = None
    talent_digits: Annotated[list[int] | None, FULL_FACT] = None
    birthday_number: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    attitude_number: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    generation_number: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    natal_grid: Annotated[NatalGridOutput | None, FULL_FACT] = None
    life_code_triangle: Annotated[LifeCodeTriangleOutput | None, FULL_FACT] = None
    lifespan_cycles: Annotated[LifespanCyclesOutput | None, FULL_FACT] = None


class NumerologyCompatibilityOutput(PartialOutput):
    person2_birth_date: Annotated[str | None, FULL_FACT] = None
    person2_core: Annotated[NumerologyCoreProfileOutput | None, FULL_FACT] = None
    life_path_sum_reduction: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    life_path_difference: Annotated[int | None, FULL_FACT] = None
    shared_present_numbers: Annotated[list[int] | None, FULL_FACT] = None
    shared_missing_numbers: Annotated[list[int] | None, FULL_FACT] = None
    person1_fills_for_person2: Annotated[list[int] | None, FULL_FACT] = None
    person2_fills_for_person1: Annotated[list[int] | None, FULL_FACT] = None
    combined_grid_missing_numbers: Annotated[list[int] | None, FULL_FACT] = None
    combined_digit_counts: Annotated[DigitCountsOutput | None, FULL_FACT] = None
    person2_name_profile: NameProfileOutput | None = None


class NumerologyProvenance(AuditOutput):
    method_id: str | None = None
    system: NumerologySystem | None = None
    master_numbers: list[int] | None = None
    karmic_debt_numbers: list[int] | None = None
    life_path_primary_rule: str | None = None
    life_path_secondary_rule: str | None = None
    natal_grid_rule: str | None = None
    life_code_triangle_rule: str | None = None
    pinnacle_boundary_rule: str | None = None
    life_period_cycle_boundary_rule: str | None = None
    y_vowel_rule: str | None = None
    primary_grid_lines: dict[str, list[int]] | None = None
    minor_grid_diagonals: dict[str, list[int]] | None = None


class NumerologyOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    birth_date: Annotated[str | None, FULL_FACT] = None
    system: Annotated[NumerologySystem | None, FULL_FACT] = None
    life_path: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    life_path_straight_sum: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    life_path_methods_agree: Annotated[bool | None, FULL_FACT] = None
    talent_digits: Annotated[list[int] | None, FULL_FACT] = None
    birthday_number: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    attitude_number: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    generation_number: Annotated[NumberReductionOutput | None, FULL_FACT] = None
    natal_grid: Annotated[NatalGridOutput | None, FULL_FACT] = None
    life_code_triangle: Annotated[LifeCodeTriangleOutput | None, FULL_FACT] = None
    lifespan_cycles: Annotated[LifespanCyclesOutput | None, FULL_FACT] = None
    name_profile: NameProfileOutput | None = None
    timing: NumerologyTimingOutput | None = None
    compatibility: NumerologyCompatibilityOutput | None = None
    provenance: Annotated[NumerologyProvenance | None, FULL_FACT] = None
