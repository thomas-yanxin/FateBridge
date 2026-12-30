"""Continuous scalar-obliquity Lahiri frame and analytic TT derivatives.

The complete state transform is R @ (gamma*v) + Rprime @ x. Its frame term
uses TT regardless of the separately declared vector-velocity scale. Native
orbital/aberration speeds and physical TT/TDB conversion need their own
qualification. No isolated J2000 identity shortcut is used here.

The pole coefficients use Vondrak, Capitaine & Wallace (2011/2012), as in
ERFA2.0.1 ltp/ltpecl/ltpequ. The separate scalar obliquity and Lahiri anchor
follow the inspected Swiss2.10.03 convention; scalar and coupled-vector
ecliptics are distinct approximations, not interchangeable reference frames.
"""

from __future__ import annotations

import math
from functools import lru_cache

from fatebridge.core.astro.cartesian import (
    Matrix,
    mm,
    mv,
    transpose,
)
from fatebridge.core.astro.nutation import nutation
from fatebridge.core.astro.reference_frames import (
    DATA,
    ecliptic_rotation,
    pair,
    pmat76,
    precession,
)
from fatebridge.core.astro.tt_epoch import TTInstant

DEG = 180.0 / math.pi


@lru_cache(maxsize=1)
def anchor() -> tuple[Matrix, float]:
    tt = float(DATA["anchor_tt"])
    matrix, _ = precession(tt)
    values, _ = pair(tt, "pepol", "peper")
    rotation, _ = ecliptic_rotation(values[1])
    correction = mv(mm(mm(rotation, pmat76(tt)), transpose(matrix)), (1.0, 0.0, 0.0))
    initial = math.fsum(float(x) for x in DATA["anchor_origin_degrees_terms"]) / DEG
    return mm(rotation, matrix), initial - math.atan2(correction[1], correction[0])


def _mean_origin(matrix: Matrix, matrix_d: Matrix) -> tuple[float, float]:
    anchor_matrix, constant = anchor()
    basis = mv(anchor_matrix, matrix[0])
    basis_d = mv(anchor_matrix, matrix_d[0])
    x, y = basis[:2]
    xd, yd = basis_d[:2]
    origin = constant - math.atan2(y, x)
    origin_d = -(x * yd - y * xd) / (x * x + y * y)
    return origin, origin_d


def apparent_lahiri_origin(tt: float | TTInstant) -> tuple[float, float]:
    """Complete apparent offset and analytic rate, in degrees and degrees/TT day.

    Reuse the continuous mean origin, then add the complete 77-term nutation.
    Unlike the qualified auxiliary frame's input domain, evaluation also
    accepts the adjacent TT years required by civil-date and rate stencils.
    This is the declared parameter model, not physical clock certification.
    """
    origin, origin_d = _mean_origin(*precession(tt))
    dpsi, _, dpsi_d, _ = nutation(tt)
    return (origin * DEG + dpsi) % 360.0, origin_d * DEG + dpsi_d
