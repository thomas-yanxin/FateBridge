"""Request contracts for Astrocartography."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from fatebridge.core.requests.astrology import _AstroChartFields
from fatebridge.core.requests.base import FateBridgeBaseRequest
from fatebridge.utils.astro_vocab import ExtraBodyName


class GeoCoordinateInput(FateBridgeBaseRequest):
    """Explicit geographic coordinate point for astrocartography relocation."""

    label: str | None = Field(
        default=None,
        description="Optional human-readable label for the evaluated coordinate point.",
    )
    latitude: float = Field(
        ge=-90.0,
        le=90.0,
        allow_inf_nan=False,
        description="Geographic latitude in degrees [-90, 90].",
    )
    longitude: float = Field(
        ge=-180.0,
        le=180.0,
        allow_inf_nan=False,
        description="Geographic east longitude in degrees [-180, 180].",
    )


class AstrocartographyRequest(_AstroChartFields):
    """Request model for deterministic Astrocartography, Local Space, and Parans."""

    birth_hour: int = Field(ge=0, le=23, description="Birth hour (0-23)")

    use_true_solar_time: bool = Field(
        default=False,
        description=(
            "Compute apparent solar time adjustment (longitude + equation of time) while "
            "preserving the recorded civil physical instant. Default OFF."
        ),
    )

    node_mode: Literal["mean", "true"] = Field(
        default="mean",
        description="Lunar node mode: 'mean' (default) or 'true' (osculating true node).",
    )
    high_latitude_fallback: Literal["error", "porphyry", "whole_sign"] = Field(
        default="error",
        description="Fallback when the requested quadrant houses cannot be computed: error (default), porphyry, or whole_sign.",
    )
    target_places: list[str] = Field(
        default_factory=list,
        description="Optional list of place names to resolve and evaluate with full relocated charts.",
    )
    target_coordinates: list[GeoCoordinateInput] = Field(
        default_factory=list,
        description="Optional list of explicit geographic coordinates to evaluate with full relocated charts.",
    )
    orb_degrees: float = Field(
        default=2.0,
        gt=0.0,
        le=10.0,
        allow_inf_nan=False,
        description="Maximum spherical angular orb in degrees (0 < orb_degrees <= 10) for ACG line matches.",
    )
    country: str | None = Field(
        default=None,
        description="Optional ISO 3166-1 alpha-2 country code filter (e.g. 'CN', 'US') when scanning major cities.",
    )
    continent: str | None = Field(
        default=None,
        description="Optional two-letter continent code filter (e.g. 'AS', 'EU', 'NA') when scanning major cities.",
    )
    max_cities: int = Field(
        default=25,
        ge=1,
        le=100,
        description="Maximum number of matched major cities returned, sorted by tightest angular orb.",
    )
    extra_bodies: list[ExtraBodyName] = Field(
        default_factory=list,
        description="Optional additional bodies/points alongside the 10 main planets, north_node, and chiron.",
    )
