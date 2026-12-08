"""Declarative domain plugin contract for FateBridge."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from threading import Lock

from fatebridge.application.tool_spec import ToolSpec


@dataclass(frozen=True, slots=True)
class TechnicalSynonym:
    """Declarative mapping from domain/technical aliases to search facets."""

    terms: frozenset[str]
    traditions: frozenset[str] = frozenset()
    intents: frozenset[str] = frozenset()
    input_modes: frozenset[str] = frozenset()


@dataclass(frozen=True)
class DomainPlugin:
    """One self-contained calculation domain registered into the shared engine."""

    name: str
    specs: tuple[ToolSpec, ...]
    synonyms: tuple[TechnicalSynonym, ...] = ()
    cjk_phrases: tuple[str, ...] = ()
    tradition_summaries: Mapping[str, str] = field(default_factory=dict)


_SYNONYM_REGISTRY_LOCK = Lock()
_DOMAIN_SYNONYMS: tuple[TechnicalSynonym, ...] = ()
_DOMAIN_CJK_PHRASES: tuple[str, ...] = ()
_TRADITION_SUMMARIES: dict[str, str] = {}


def register_domain_discovery_metadata(plugins: Sequence[DomainPlugin]) -> None:
    """Register domain discovery synonyms, CJK phrases, and tradition summaries."""
    global _DOMAIN_SYNONYMS, _DOMAIN_CJK_PHRASES, _TRADITION_SUMMARIES
    synonyms: list[TechnicalSynonym] = []
    cjk_phrases: list[str] = []
    summaries: dict[str, str] = {}
    for plugin in plugins:
        synonyms.extend(plugin.synonyms)
        cjk_phrases.extend(plugin.cjk_phrases)
        summaries.update(plugin.tradition_summaries)
    with _SYNONYM_REGISTRY_LOCK:
        _DOMAIN_SYNONYMS = tuple(synonyms)
        _DOMAIN_CJK_PHRASES = tuple(dict.fromkeys(cjk_phrases))
        _TRADITION_SUMMARIES = summaries


def registered_domain_synonyms() -> tuple[TechnicalSynonym, ...]:
    """Return registered domain discovery synonyms."""
    with _SYNONYM_REGISTRY_LOCK:
        return _DOMAIN_SYNONYMS


def registered_domain_cjk_phrases() -> tuple[str, ...]:
    """Return registered domain CJK compound phrases."""
    with _SYNONYM_REGISTRY_LOCK:
        return _DOMAIN_CJK_PHRASES


def registered_tradition_summaries() -> Mapping[str, str]:
    """Return registered tradition profile summary descriptions."""
    with _SYNONYM_REGISTRY_LOCK:
        return dict(_TRADITION_SUMMARIES)


def assemble_catalog(plugins: Sequence[DomainPlugin]) -> list[ToolSpec]:
    """Flatten registered domain plugins while enforcing unique tool names."""
    catalog: list[ToolSpec] = []
    seen_names: set[str] = set()
    for plugin in plugins:
        for spec in plugin.specs:
            if spec.name in seen_names:
                raise ValueError(f"Duplicate tool {spec.name} in domain {plugin.name}")
            seen_names.add(spec.name)
            catalog.append(spec)
    return catalog
