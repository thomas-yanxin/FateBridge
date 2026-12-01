"""Deterministic pan-psychology psychometric scale services."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

from pydantic import JsonValue

from fatebridge.core.psychometrics.ipip_big_five import (
    BigFiveDomain,
    list_ipip_big_five_items,
    score_ipip_big_five,
)
from fatebridge.utils.errors import ParameterError


def calculate_ipip_big_five(
    *,
    action: Literal["score", "list_items"] = "score",
    answers: Mapping[int, int] | None = None,
    domain: BigFiveDomain | None = None,
) -> dict[str, JsonValue]:
    """Administer or score the public-domain 50-item IPIP Big-Five Factor Markers."""
    if action == "list_items":
        return list_ipip_big_five_items(domain=domain)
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
    return score_ipip_big_five(answers)
