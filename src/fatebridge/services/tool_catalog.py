"""Ordered assembly, lazy single-tool lookup, and contract enrichment for domain tools."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from functools import lru_cache

from fatebridge.application.domain_plugin import DomainPlugin, assemble_catalog
from fatebridge.application.tool_spec import (
    _UNSET_OUTPUT_MODEL,
    _UNSET_REQUEST_MODEL,
    ToolSpec,
)


def _enrich_builtin_spec(spec: ToolSpec, *, family: str | None = None) -> ToolSpec:
    if not spec.rest_path:
        raise ValueError(f"ToolSpec {spec.name!r} must declare rest_path")
    if spec.tradition is None:
        raise ValueError(f"ToolSpec {spec.name!r} must declare tradition")
    if not spec.intent:
        raise ValueError(f"ToolSpec {spec.name!r} must declare non-empty intent")
    if not spec.input_modes:
        raise ValueError(f"ToolSpec {spec.name!r} must declare non-empty input_modes")
    if not spec.keywords:
        raise ValueError(f"ToolSpec {spec.name!r} must declare non-empty keywords")
    spec_dict = object.__getattribute__(spec, "__dict__")
    has_explicit_output = (
        spec_dict.get("output_model", _UNSET_OUTPUT_MODEL) is not _UNSET_OUTPUT_MODEL
    )
    if not has_explicit_output and spec.output_model_loader is None:
        raise ValueError(
            f"ToolSpec {spec.name!r} must declare output_model or output_model_loader"
        )
    has_explicit_request = (
        spec_dict.get("request_model", _UNSET_REQUEST_MODEL) is not _UNSET_REQUEST_MODEL
    )
    return replace(
        spec,
        family=family if family is not None else spec.family,
        request_model=(
            spec.request_model if has_explicit_request else _UNSET_REQUEST_MODEL
        ),
        output_model=(
            spec.output_model if has_explicit_output else _UNSET_OUTPUT_MODEL
        ),
    )


@lru_cache(maxsize=1)
def _specs_by_name() -> dict[str, ToolSpec]:
    return {spec.name: spec for spec in all_catalog()}


def get_spec(name: str) -> ToolSpec | None:
    """Resolve and enrich a single builtin ToolSpec from the catalog."""
    return _specs_by_name().get(name)


def get_specs(names: Sequence[str]) -> list[ToolSpec]:
    """Resolve known ToolSpecs in requested order."""
    by_name = _specs_by_name()
    loaded: list[ToolSpec] = []
    seen: set[str] = set()
    for name in names:
        if name in seen:
            continue
        spec = by_name.get(name)
        if spec is not None:
            loaded.append(spec)
            seen.add(name)
    return loaded


def known_tool_names() -> tuple[str, ...]:
    """Return sorted known public tool names."""
    return tuple(sorted(_specs_by_name()))


def _plugin(name: str, specs: Sequence[ToolSpec]) -> DomainPlugin:
    return DomainPlugin(
        name, tuple(_enrich_builtin_spec(spec, family=name) for spec in specs)
    )


@lru_cache(maxsize=1)
def _load_full_catalog() -> tuple[tuple[DomainPlugin, ...], list[ToolSpec]]:
    from fatebridge.services.catalog.astrology import SPECS as ASTROLOGY_SPECS
    from fatebridge.services.catalog.bazi import SPECS as BAZI_SPECS
    from fatebridge.services.catalog.compatibility import SPECS as COMPATIBILITY_SPECS
    from fatebridge.services.catalog.divination import SPECS as DIVINATION_SPECS
    from fatebridge.services.catalog.fengshui import SPECS as FENGSHUI_SPECS
    from fatebridge.services.catalog.life_numerology import SPECS as NUMEROLOGY_SPECS
    from fatebridge.services.catalog.mayan import SPECS as MAYAN_SPECS
    from fatebridge.services.catalog.psychometrics import SPECS as PSYCHOMETRICS_SPECS
    from fatebridge.services.catalog.reference import SPECS as REFERENCE_SPECS
    from fatebridge.services.catalog.sanshi import SPECS as SANSHI_SPECS
    from fatebridge.services.catalog.timing import SPECS as TIMING_SPECS
    from fatebridge.services.catalog.western_events import SPECS as WESTERN_EVENTS_SPECS
    from fatebridge.services.catalog.western_timing import SPECS as WESTERN_TIMING_SPECS
    from fatebridge.services.catalog.ziwei import SPECS as ZIWEI_SPECS

    plugins: tuple[DomainPlugin, ...] = (
        _plugin("bazi", BAZI_SPECS),
        _plugin("compatibility", COMPATIBILITY_SPECS),
        _plugin("timing", TIMING_SPECS),
        _plugin("divination", DIVINATION_SPECS),
        _plugin("metaphysics", (*ZIWEI_SPECS, *SANSHI_SPECS)),
        _plugin("knowledge", REFERENCE_SPECS),
        _plugin("astro", ASTROLOGY_SPECS),
        _plugin("western_timing", WESTERN_TIMING_SPECS),
        _plugin("western_event", WESTERN_EVENTS_SPECS),
        _plugin("fengshui", FENGSHUI_SPECS),
        _plugin("mayan", MAYAN_SPECS),
        _plugin("numerology", NUMEROLOGY_SPECS),
        _plugin("psychometrics", PSYCHOMETRICS_SPECS),
    )
    catalog = assemble_catalog(plugins)
    known_names = {spec.name for spec in catalog}
    for spec in catalog:
        invalid_next = [n for n in spec.next_tools if n not in known_names]
        if invalid_next:
            raise ValueError(
                f"ToolSpec {spec.name!r} declares unknown next_tools: {invalid_next}"
            )
    from fatebridge.application.description import register_canonical_profile_models
    from fatebridge.core.fengshui.models import TimeInput
    from fatebridge.core.requests.base import (
        AnalysisDateFields,
        AnalysisLocationMixin,
        OptionalAnalysisClockFields,
        WesternChartSystemFields,
    )
    from fatebridge.core.requests.birth import BaziClockRequest, BirthClockBase
    from fatebridge.core.requests.western_events import WesternEventClockFields
    from fatebridge.core.time_window import TimeWindowMixin

    register_canonical_profile_models(
        (
            BirthClockBase,
            BaziClockRequest,
            AnalysisDateFields,
            OptionalAnalysisClockFields,
            WesternChartSystemFields,
            AnalysisLocationMixin,
            TimeWindowMixin,
            WesternEventClockFields,
            TimeInput,
        )
    )
    from fatebridge.application.batch import register_lunar_converter
    from fatebridge.core.lunar_converter import lunar_to_solar

    register_lunar_converter(lunar_to_solar)
    return plugins, catalog


def all_plugins() -> tuple[DomainPlugin, ...]:
    """Return the registered domain plugins, materializing them on first access."""
    return _load_full_catalog()[0]


def all_catalog() -> list[ToolSpec]:
    """Return the full enriched catalog, materializing it on first access."""
    return _load_full_catalog()[1]


def select_specs_for_discovery(
    requested_exact: Sequence[str], *, has_filters: bool
) -> list[ToolSpec]:
    """Return exact-matched specs when possible, else the full catalog."""
    if (
        requested_exact
        and not has_filters
        and not any(name in {"batch", "run_batch"} for name in requested_exact)
    ):
        known = _specs_by_name()
        if all(name in known for name in requested_exact):
            return get_specs(requested_exact)
    return all_catalog()


def select_specs_for_batch(tool_names: Sequence[str]) -> list[ToolSpec]:
    """Return requested specs when every batch call tool is known, else full catalog."""
    known = _specs_by_name()
    if all(name in known for name in tool_names):
        return get_specs(tool_names)
    return all_catalog()
