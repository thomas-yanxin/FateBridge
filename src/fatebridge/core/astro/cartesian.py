"""Cartesian source states, fixed vector/matrix ops, and shared algebraic primitives."""

from __future__ import annotations

import math
from typing import NamedTuple, Protocol, Sequence, TypeVar

from fatebridge.utils.errors import EphemerisSourceError

Vector3 = tuple[float, float, float]
Vector = tuple[float, ...]
Matrix = tuple[Vector, ...]
_Self = TypeVar("_Self")


class _AlgebraicScalar(Protocol):
    def __add__(self: _Self, other: _Self, /) -> _Self: ...

    def __sub__(self: _Self, other: _Self, /) -> _Self: ...

    def __mul__(self: _Self, other: _Self, /) -> _Self: ...


_S = TypeVar("_S", bound=_AlgebraicScalar)


class CartesianState(NamedTuple):
    position: Vector3
    velocity: Vector3


class CartesianMotion(NamedTuple):
    """A position and its local directional rate, absent at a genuine corner."""

    position: Vector3
    velocity: Vector3 | None


def dot(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) == 3 and len(b) == 3:
        return math.fsum((a[0] * b[0], a[1] * b[1], a[2] * b[2]))
    return math.fsum(x * y for x, y in zip(a, b))


def add(a: Sequence[float], b: Sequence[float]) -> Vector:
    return tuple(x + y for x, y in zip(a, b))


def sub(a: Sequence[float], b: Sequence[float]) -> Vector:
    return tuple(x - y for x, y in zip(a, b))


def scale(a: Sequence[float], value: float) -> Vector:
    return tuple(x * value for x in a)


def cross(a: Sequence[float], b: Sequence[float]) -> Vector3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def norm(a: Sequence[float]) -> float:
    return math.hypot(*a)


def unit(a: Sequence[float]) -> Vector:
    size = norm(a)
    if not math.isfinite(size) or size <= 0:
        raise EphemerisSourceError("coordinate_values_unavailable")
    return tuple(x / size for x in a)


def transpose(a: Sequence[Sequence[float]]) -> Matrix:
    return tuple(zip(*a))


def mv(a: Sequence[Sequence[float]], v: Sequence[float]) -> Vector:
    return tuple(dot(row, v) for row in a)


def mm(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> Matrix:
    if len(a) == 3 and len(b) == 3:
        r0, r1, r2 = a
        b0 = (b[0][0], b[1][0], b[2][0])
        b1 = (b[0][1], b[1][1], b[2][1])
        b2 = (b[0][2], b[1][2], b[2][2])
        if (
            len(r0) == 3
            and len(r1) == 3
            and len(r2) == 3
            and len(b[0]) == 3
            and len(b[1]) == 3
            and len(b[2]) == 3
        ):
            fsum = math.fsum
            return (
                (
                    fsum((r0[0] * b0[0], r0[1] * b0[1], r0[2] * b0[2])),
                    fsum((r0[0] * b1[0], r0[1] * b1[1], r0[2] * b1[2])),
                    fsum((r0[0] * b2[0], r0[1] * b2[1], r0[2] * b2[2])),
                ),
                (
                    fsum((r1[0] * b0[0], r1[1] * b0[1], r1[2] * b0[2])),
                    fsum((r1[0] * b1[0], r1[1] * b1[1], r1[2] * b1[2])),
                    fsum((r1[0] * b2[0], r1[1] * b2[1], r1[2] * b2[2])),
                ),
                (
                    fsum((r2[0] * b0[0], r2[1] * b0[1], r2[2] * b0[2])),
                    fsum((r2[0] * b1[0], r2[1] * b1[1], r2[2] * b1[2])),
                    fsum((r2[0] * b2[0], r2[1] * b2[1], r2[2] * b2[2])),
                ),
            )
    columns = transpose(b)
    return tuple(tuple(dot(row, column) for column in columns) for row in a)


def madd(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> Matrix:
    return tuple(add(x, y) for x, y in zip(a, b))


def rotate_vector(vector: Vector3, matrix: Sequence[Sequence[float]]) -> Vector3:
    x, y, z = mv(matrix, vector)
    return x, y, z


def vec_dot(a: Sequence[_S], b: Sequence[_S], zero: _S) -> _S:
    total = zero
    for x, y in zip(a, b):
        total = total + x * y
    return total


def vec_add(a: Sequence[_S], b: Sequence[_S]) -> list[_S]:
    return [x + y for x, y in zip(a, b)]


def vec_sub(a: Sequence[_S], b: Sequence[_S]) -> list[_S]:
    return [x - y for x, y in zip(a, b)]


def vec_scale(a: Sequence[_S], value: _S) -> list[_S]:
    return [x * value for x in a]


def vec_cross(a: Sequence[_S], b: Sequence[_S]) -> list[_S]:
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
