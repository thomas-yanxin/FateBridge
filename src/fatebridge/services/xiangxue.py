"""Service wrappers for deterministic physiognomy and palmistry calculations."""

from __future__ import annotations

from fatebridge.core.xiangxue import (
    FaceReadingRequest,
    PalmReadingRequest,
    evaluate_face_reading,
    evaluate_palm_reading,
)


def calculate_face_reading(request: FaceReadingRequest) -> dict[str, object]:
    """Run deterministic classical physiognomy (面相) rule evaluation."""
    return evaluate_face_reading(request)


def calculate_palm_reading(request: PalmReadingRequest) -> dict[str, object]:
    """Run deterministic Chinese and Western palmistry (手相) rule evaluation."""
    return evaluate_palm_reading(request)
