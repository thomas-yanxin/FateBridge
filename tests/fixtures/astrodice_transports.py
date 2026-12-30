"""Shared Astrodice transport fixture."""

from fatebridge.application.tool_catalog import all_catalog

SPEC = next(spec for spec in all_catalog() if spec.name == "astrology_dice")
