"""Describe the reference point of the actual native or bounded source.

Swiss general documentation 2.4 distinguishes planetary system barycenters
from centers of body. No CENTER_BODY flag is requested by the sky engine.
The coherent DE441 fallback retains the planetary-system source points and
reconstructs the Moon center from EMB, geocentric Moon and EMRAT. Knowing
these identities does not certify the source representation or optical model.
"""

from typing import Any

from fatebridge.core.astro.orbits import FALLBACK_MODELS, MEAN_NODE_MODEL, ORBITAL_MODEL
from fatebridge.core.astro.profiles import ANALYTICAL_MEAN_NODE_MODEL
from fatebridge.utils.astro_vocab import canonical_body_id

BODY_CENTERS = frozenset({"sun", "moon", "mercury", "venus"})
SYSTEM_BARYCENTERS = frozenset(
    {"mars", "jupiter", "saturn", "uranus", "neptune", "pluto"}
)
NATIVE_MODELS = frozenset({"swieph", "moshier", "jpl"})


def ephemeris_reference_points(
    planetary_models: dict[str, str], derived_points: list[str]
) -> dict[str, Any]:
    groups: dict[str, list[str]] = {
        "body_centers": [],
        "system_barycenters": [],
        "theoretical_points": [],
        "approximate_points": [],
        "unresolved_points": [],
    }
    for raw_name, model in planetary_models.items():
        name = canonical_body_id(raw_name)
        if name == "north_node" and model in {
            ANALYTICAL_MEAN_NODE_MODEL,
            MEAN_NODE_MODEL,
        }:
            key = "theoretical_points"
        elif model not in NATIVE_MODELS and model != ORBITAL_MODEL:
            key = (
                "approximate_points"
                if model in FALLBACK_MODELS
                else "unresolved_points"
            )
        elif name in BODY_CENTERS:
            key = "body_centers"
        elif name in SYSTEM_BARYCENTERS:
            key = "system_barycenters"
        elif name == "north_node":
            key = "theoretical_points"
        else:
            key = "unresolved_points"
        groups[key].append(name)
    notes = []
    if groups["system_barycenters"]:
        notes.append(
            "已确认系统质心："
            + "、".join(groups["system_barycenters"])
            + "；未应用这些行星的本体中心修正。"
        )
    if groups["body_centers"]:
        notes.append("本体中心：" + "、".join(groups["body_centers"]) + "。")
    if groups["approximate_points"]:
        notes.append(
            "近似参考点："
            + "、".join(groups["approximate_points"])
            + "；该近似不解析本体中心与系统质心的差异。"
        )
    if groups["unresolved_points"]:
        notes.append("参考点未确认：" + "、".join(groups["unresolved_points"]) + "。")
    return {
        "policy_id": "fatebridge_ephemeris_reference_points_v2",
        **groups,
        "derived_points": [canonical_body_id(p) for p in derived_points],
        "center_body_correction_applied": False,
        "source_section": "2.4",
        "note_zh": "".join(notes),
        "scope": "Geocentric reference-point identity; not absolute accuracy certification. Derived points inherit their source-coordinate limitations.",
    }
