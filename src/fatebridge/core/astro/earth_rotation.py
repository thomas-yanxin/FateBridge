"""Earth rotation and same-equator origins on explicitly supplied TT/UT1.

Published IERS 2010 expressions and ERFA S06/equation-of-origins arithmetic.
No native configuration, geographic geometry or physical ray is selected here.
"""

from __future__ import annotations

import math
from fractions import Fraction

from fatebridge.core.astro.cartesian import Matrix
from fatebridge.core.astro.tt_epoch import TTInstant
from fatebridge.core.astro.ut1_epoch import UT1Instant

MODERN_REFERENCE_JD_TT = 2451545


ERA_ORIGIN = Fraction("0.7790572732640")


ERA_RATE = Fraction("1.00273781191135448")


MODERN_HALF_WINDOW_DAYS = 2 * 36525.0


def selected_sidereal_model(julian_day_tt: float | TTInstant) -> int:
    point = TTInstant.from_value(julian_day_tt)
    return (
        3 if abs(point.days - MODERN_REFERENCE_JD_TT) <= MODERN_HALF_WINDOW_DAYS else 4
    )


def _era_turn(jd_ut1: float | UT1Instant) -> Fraction:
    point = UT1Instant.from_value(jd_ut1)
    return (ERA_ORIGIN + ERA_RATE * (point.days - 2451545)) % 1


def frame_gast(
    jd_ut1: float | UT1Instant, jd_tt: float | TTInstant, matrix: Matrix
) -> float:
    """GAST from the same equinox NPB, S06 CIO locator and precise ERA.

    ERFA gst06 permits a supplied NPB model. The native matrix need not be
    full IAU 2006/2000A; observed pole offsets and polar motion are separate.
    """
    import erfa

    ut1 = UT1Instant.from_value(jd_ut1)
    point = TTInstant.from_value(jd_tt)
    locator = float(erfa.s06(*point.as_parts(), matrix[2][0], matrix[2][1]))
    origins = float(erfa.eors(matrix, locator))
    return float((_era_turn(ut1) * 360 - Fraction(math.degrees(origins))) % 360) % 360
