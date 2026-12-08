"""Modern physical phase events in TT, independent of any classical profile.

The complete input window is scanned, with each detected crossing bracketed.
No almanac times, source calendar coefficients or civil offsets seed the solver.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Literal, Protocol

from fatebridge.core.astro.geometry import Angle, angle_fraction
from fatebridge.core.astro.tt_epoch import TTInstant


class PhaseAtJulianDay(Protocol):
    def __call__(self, julian_day_tt: float, /) -> Angle: ...


@dataclass(frozen=True)
class PhaseCrossing:
    lower_tt: TTInstant
    upper_tt: TTInstant
    target_elongation: int
    residual: Fraction

    @property
    def tt(self) -> TTInstant:
        return self.upper_tt


def phase_crossings_tt(
    start_tt: TTInstant,
    end_tt: TTInstant,
    phase_at: PhaseAtJulianDay,
    *,
    step_degrees: Literal[45, 90],
    include_end: bool = False,
    phase_float_at: Any | None = None,
) -> list[PhaseCrossing]:
    """Find first on-or-post crossing source points in the exact TT window."""
    left = start_tt.as_float()
    if left < start_tt.days:
        left = math.nextafter(left, math.inf)
    last = end_tt.as_float()
    if last > end_tt.days or (last == end_tt.days and not include_end):
        last = math.nextafter(last, -math.inf)
    if left > last:
        return []

    rows: list[PhaseCrossing] = []
    max_residual = 1e-6
    phase_f_fn = phase_float_at or (lambda t: float(phase_at(t)))
    phase_f = float(phase_f_fn(left)) % 360.0
    start_res_f = phase_f % step_degrees
    if start_res_f < max_residual + 1e-7:
        phase = angle_fraction(phase_at(left))
        start_residual = phase % step_degrees
        if start_residual < max_residual:
            # The first eligible grid point can already be just past a crossing.
            # Only consult its predecessor for a point within the root tolerance.
            previous = left
            crosses_at_start = start_residual == 0
            if not crosses_at_start:
                previous = math.nextafter(left, -math.inf)
                advance = (phase - angle_fraction(phase_at(previous))) % 360
                crosses_at_start = start_residual < advance < 30
            if crosses_at_start:
                rows.append(
                    PhaseCrossing(
                        TTInstant.from_float(previous),
                        TTInstant.from_float(left),
                        int(phase - start_residual) % 360,
                        start_residual,
                    )
                )

    while left < last:
        right = min(left + 1.0, last)
        if right <= left:
            raise ValueError("窗口小于可表示JD间隔")
        next_phase_f = float(phase_f_fn(right)) % 360.0
        advance_f = (next_phase_f - phase_f) % 360.0
        if not 0.0 < advance_f < 30.0:
            raise ValueError("日采样黄经差越界，不跨越未知相位或漏项")
        dist_f = step_degrees - phase_f % step_degrees
        if dist_f <= advance_f + 1e-9:
            phase = angle_fraction(phase_at(left))
            next_phase = angle_fraction(phase_at(right))
            advance = (next_phase - phase) % 360
            distance = step_degrees - phase % step_degrees
            if distance <= advance:
                lo, hi = left, right
                angle = int(phase + distance) % 360
                residual = advance - distance
                d_lo = float(phase - angle)
                if d_lo >= 180.0:
                    d_lo -= 360.0
                d_hi = float(next_phase - angle)
                if d_hi < -180.0:
                    d_hi += 360.0
                tol = 8.0 * math.ulp(max(abs(lo), abs(hi), 1.0))
                if phase_float_at is not None and abs(hi - lo) > tol:
                    for step in range(40):
                        if abs(hi - lo) <= tol:
                            break
                        mid = (lo + hi) / 2
                        if mid in (lo, hi):
                            break
                        cand = mid
                        if step % 3 != 2:
                            denom = d_hi - d_lo
                            if denom != 0.0 and math.isfinite(denom):
                                sec = lo - d_lo * (hi - lo) / denom
                                if lo < sec < hi:
                                    cand = sec
                        df = math.remainder(float(phase_f_fn(cand)) - angle, 360.0)
                        if df < 0.0:
                            lo, d_lo = cand, df
                        else:
                            hi, d_hi = cand, df
                    residual = (angle_fraction(phase_at(hi)) - angle + 180) % 360 - 180
                for step in range(64):
                    mid = (lo + hi) / 2
                    if mid in (lo, hi):
                        break
                    cand = mid
                    if step % 3 != 2:
                        denom = d_hi - d_lo
                        if denom != 0.0 and math.isfinite(denom):
                            sec = lo - d_lo * (hi - lo) / denom
                            if lo < sec < hi:
                                cand = sec
                    difference = (
                        angle_fraction(phase_at(cand)) - angle + 180
                    ) % 360 - 180
                    if difference < 0:
                        lo, d_lo = cand, float(difference)
                    else:
                        hi, residual, d_hi = cand, difference, float(difference)
                if residual >= max_residual:
                    raise ValueError("相位求根未收敛，不输出近似猜测")
                rows.append(
                    PhaseCrossing(
                        TTInstant.from_float(lo),
                        TTInstant.from_float(hi),
                        angle,
                        residual,
                    )
                )
        left, phase_f = right, next_phase_f
    return rows
