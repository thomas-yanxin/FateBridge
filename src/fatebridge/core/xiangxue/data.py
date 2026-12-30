"""Loaders and Five-Element helpers for packaged xiangxue rule bundles."""

from __future__ import annotations

import json
from copy import deepcopy
from functools import lru_cache
from importlib.resources import files
from typing import Any

FACE_RULES_FILE = "face-rules-v1.json"
PALM_RULES_FILE = "palm-rules-v1.json"

GENERATES: dict[str, str] = {
    "wood": "fire",
    "fire": "earth",
    "earth": "metal",
    "metal": "water",
    "water": "wood",
}

OVERCOMES: dict[str, str] = {
    "wood": "earth",
    "earth": "water",
    "water": "fire",
    "fire": "metal",
    "metal": "wood",
}

ELEMENT_ZH: dict[str, str] = {
    "wood": "木",
    "fire": "火",
    "earth": "土",
    "metal": "金",
    "water": "水",
}

RELATION_ZH: dict[str, str] = {
    "same": "比和",
    "generates_target": "我生",
    "generated_by_target": "生我",
    "overcomes_target": "我克",
    "overcome_by_target": "克我",
}


@lru_cache(maxsize=1)
def load_face_rules() -> dict[str, Any]:
    """Load the packaged classical physiognomy rules bundle."""
    raw = (
        files("fatebridge.data.xiangxue")
        .joinpath(FACE_RULES_FILE)
        .read_text(encoding="utf-8")
    )
    data: dict[str, Any] = json.loads(raw)
    return data


@lru_cache(maxsize=1)
def load_palm_rules() -> dict[str, Any]:
    """Load the packaged classical and Western palmistry rules bundle."""
    raw = (
        files("fatebridge.data.xiangxue")
        .joinpath(PALM_RULES_FILE)
        .read_text(encoding="utf-8")
    )
    data: dict[str, Any] = json.loads(raw)
    return data


def five_element_relation(subject_element: str, target_element: str) -> str:
    """Return the canonical Five-Element relation code from subject to target."""
    if subject_element == target_element:
        return "same"
    if GENERATES[subject_element] == target_element:
        return "generates_target"
    if GENERATES[target_element] == subject_element:
        return "generated_by_target"
    if OVERCOMES[subject_element] == target_element:
        return "overcomes_target"
    return "overcome_by_target"


def seasonal_element_state(observed_element: str, seasonal_element: str) -> str:
    """Return the Five-Element seasonal prosperity code for observed vs season."""
    if observed_element == seasonal_element:
        return "wang_prosperous"
    if GENERATES[seasonal_element] == observed_element:
        return "xiang_supported"
    if GENERATES[observed_element] == seasonal_element:
        return "xiu_resting"
    if OVERCOMES[observed_element] == seasonal_element:
        return "qiu_imprisoned"
    return "si_clashed"


def collect_sources(
    source_registry: dict[str, Any], source_ids: set[str]
) -> list[dict[str, str]]:
    """Return compact sorted source metadata entries for all cited source IDs."""
    items: list[dict[str, str]] = []
    for sid in sorted(source_ids):
        entry = source_registry[sid]
        items.append(
            {
                "id": str(entry["id"]),
                "title_zh": str(entry["title_zh"]),
                "license_or_status": str(entry["license_or_status"]),
            }
        )
    return items


def finalize_reading(
    result: dict[str, Any],
    rules: dict[str, Any],
    cited_source_ids: set[str],
    *,
    include_reference_tables: bool,
) -> dict[str, Any]:
    """Keep the reference bibliography independent of the optional view projection."""
    registry = rules["sources"]
    visible_ids = set(registry) if include_reference_tables else cited_source_ids
    result["sources"] = collect_sources(registry, visible_ids)
    result["coverage"]["cited_source_count"] = len(result["sources"])
    result["audit_details"].update(
        full_sources=[registry[sid] for sid in sorted(registry)],
        full_sources_scope="rule_bundle",
        applied_source_ids=sorted(cited_source_ids),
    )
    return deepcopy(result)
