"""Deterministic pan-psychology psychometric scale services."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import partial
from typing import Literal

from pydantic import JsonValue

from fatebridge.core.psychometrics.compare import (
    PsychometricScale,
    compare_psychometrics,
)
from fatebridge.core.psychometrics.enneagram import (
    EnneagramTypeKey,
    list_enneagram_items,
    score_enneagram,
)
from fatebridge.core.psychometrics.ipip_big_five import (
    BigFiveDomain,
    list_ipip_big_five_items,
    score_ipip_big_five,
)
from fatebridge.core.psychometrics.jungian_type import (
    JungianAxis,
    list_jungian_type_items,
    score_jungian_type,
)
from fatebridge.core.psychometrics.romantic_competence import (
    RomanticDimension,
    list_romantic_competence_items,
    score_romantic_competence,
)
from fatebridge.utils.errors import ParameterError


def _dispatch_scale_action(
    *,
    action: Literal["score", "list_items"],
    answers: Mapping[int, int] | None,
    list_fn: Callable[[], dict[str, JsonValue]],
    score_fn: Callable[[Mapping[int, int]], dict[str, JsonValue]],
) -> dict[str, JsonValue]:
    if action == "list_items":
        return list_fn()
    if answers is None:
        raise ParameterError(
            "action=score 时必须提供有效作答映射",
            [
                {
                    "path": "answers",
                    "code": "missing_required_parameter",
                    "constraints": {"required_when": {"action": "score"}},
                }
            ],
        )
    return score_fn(answers)


def calculate_ipip_big_five(
    *,
    action: Literal["score", "list_items"] = "score",
    answers: Mapping[int, int] | None = None,
    domain: BigFiveDomain | None = None,
) -> dict[str, JsonValue]:
    """Administer or score the public-domain 50-item IPIP Big-Five Factor Markers."""
    return _dispatch_scale_action(
        action=action,
        answers=answers,
        list_fn=partial(list_ipip_big_five_items, domain),
        score_fn=score_ipip_big_five,
    )


def calculate_jungian_type(
    *,
    action: Literal["score", "list_items"] = "score",
    answers: Mapping[int, int] | None = None,
    axis: JungianAxis | None = None,
) -> dict[str, JsonValue]:
    """Administer or score the 32-item Jungian Type bipolar assessment."""
    return _dispatch_scale_action(
        action=action,
        answers=answers,
        list_fn=partial(list_jungian_type_items, axis),
        score_fn=score_jungian_type,
    )


def calculate_romantic_competence(
    *,
    action: Literal["score", "list_items"] = "score",
    answers: Mapping[int, int] | None = None,
    dimension: RomanticDimension | None = None,
) -> dict[str, JsonValue]:
    """Administer or score the 30-item Romantic Competence & attachment assessment."""
    return _dispatch_scale_action(
        action=action,
        answers=answers,
        list_fn=partial(list_romantic_competence_items, dimension),
        score_fn=score_romantic_competence,
    )


def calculate_enneagram(
    *,
    action: Literal["score", "list_items"] = "score",
    answers: Mapping[int, int] | None = None,
    type_key: EnneagramTypeKey | None = None,
) -> dict[str, JsonValue]:
    """Administer or score the 45-item Enneagram 9-type assessment."""
    return _dispatch_scale_action(
        action=action,
        answers=answers,
        list_fn=partial(list_enneagram_items, type_key),
        score_fn=score_enneagram,
    )


def calculate_psychometrics_compare(
    *,
    scale: PsychometricScale,
    person1_answers: Mapping[int, int],
    person2_answers: Mapping[int, int],
) -> dict[str, JsonValue]:
    """Compare two individuals on the same psychometric scale with dimension deltas and structural facts."""
    return compare_psychometrics(
        scale=scale,
        person1_answers=person1_answers,
        person2_answers=person2_answers,
    )
