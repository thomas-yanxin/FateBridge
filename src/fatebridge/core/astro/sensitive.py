"""Sensitive-point equivalence from Udo Rudolph's 1996 published excerpt.

Printed p.14 equates MA+JU-ZE=MC with MC/ZE=MA/JU. When a midpoint
equation is reduced modulo P, its sum equation is reduced modulo 2P.
Failing to double the period or the orb changes the mathematical claim.
"""

import math
from fractions import Fraction
from typing import Any, Mapping

SOURCE: dict[str, Any] = {
    "id": "udo_rudolph_1996_abc_excerpt",
    "author": "Udo Rudolph",
    "title": "ABC fuer Planetenbilder, first German edition 1996, ISBN 3-00-000881-0",
    "sections": ["printed p.14"],
    "scope": "Published sensitive-point equivalence excerpt (p.14)",
}


def _delta(first: Fraction, second: Fraction, period: int) -> Fraction:
    return (first - second + Fraction(period, 2)) % period - Fraction(period, 2)


def _display_angle(value: Fraction) -> float:
    result = float(value % 360)
    return min(result, math.nextafter(360.0, 0.0))


def sensitive_equivalence(
    a: str,
    b: str,
    c: str,
    d: str,
    values: Mapping[str, Fraction],
    *,
    midpoint_period: int,
    midpoint_orb: Fraction,
) -> dict[str, Any]:
    """Equivalent occupied sensitive point for one actual four-factor contact.

    The returned folded relation need not be a direct conjunction. Direct
    occupancy is assessed separately in the full 360-degree circle.
    """
    point = (values[a] + values[b] - values[c]) % 360
    period = midpoint_period * 2
    folded = _delta(point, values[d], period)
    direct = _delta(point, values[d], 360)
    return {
        "plus": [a, b],
        "minus": c,
        "occupant": d,
        "equation": f"{a}+{b}-{c}={d}",
        "longitude": _display_angle(point),
        "occupant_longitude": _display_angle(values[d]),
        "period_degrees": period,
        "signed_orb": float(folded),
        "orb": float(abs(folded)),
        "maximum_orb_degrees": float(midpoint_orb * 2),
        "direct_signed_orb": float(direct),
        "direct_orb": float(abs(direct)),
        "occupancy": "direct" if abs(direct) <= midpoint_orb * 2 else "folded_only",
        "rule_id": "hamburg.sensitive_point_equivalence.v1",
    }
