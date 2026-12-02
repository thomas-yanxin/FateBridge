"""House/zodiac selection and precision provenance profiles."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from fatebridge.core.astro import runtime
from fatebridge.core.astro.reference import (
    CORE_CHART_DEFAULT_HOUSE_LABELS_ZH,
    CORE_CHART_DEFAULT_HOUSE_SYSTEMS,
    CORE_CHART_DEFAULT_ZODIACAL,
    NON_PHYSICAL_BODIES,
    RELATIVE_HOUSE_SYSTEM_SPECS,
    RELATIVE_ZODIACAL_LABELS_ZH,
)
from fatebridge.utils.house_systems import (
    InvalidHouseCodeError,
    InvalidHouseSystemError,
    UnsupportedGauquelinError,
    resolve_offline_house_code,
)

ANALYTICAL_MEAN_NODE_MODEL = "swisseph_analytical_mean_node"
ANALYTICAL_MEAN_APOGEE_MODEL = "swisseph_analytical_mean_apogee"


def native_factor_model(body_id: int, returned_flags: int) -> str:
    """Mean-node and mean-apogee flags echo the request, not a loaded vector ephemeris.

    Swiss 2.10.03 sweph.c delegates these points to swi_mean_node() and
    swi_mean_apog() in swemmoon.c. Frame/nutation handling is separate from
    their mean elements.
    """
    if runtime.swe is not None:
        if body_id == runtime.swe.MEAN_NODE:
            return ANALYTICAL_MEAN_NODE_MODEL
        if body_id == getattr(runtime.swe, "MEAN_APOG", 12):
            return ANALYTICAL_MEAN_APOGEE_MODEL
    return runtime.ephemeris_model_from_retflag(returned_flags)


def physical_ephemeris_summary(models: Mapping[str, str]) -> str:
    """Summarize physical bodies, keeping reference points and quality apart."""
    physical = {
        model for name, model in models.items() if name not in NON_PHYSICAL_BODIES
    }
    if not physical:
        return "none"
    if len(physical) == 1:
        return next(iter(physical))
    return "mixed"


_NON_PHYSICAL_MODEL_LABELS = frozenset(
    {
        "",
        "analytical_mean_node",
        ANALYTICAL_MEAN_NODE_MODEL,
        ANALYTICAL_MEAN_APOGEE_MODEL,
    }
)


def summarize_observed_models(
    models: Iterable[str | None],
) -> tuple[str | None, list[str]]:
    """Aggregate observed physical ephemeris model strings into (summary, sorted_list)."""
    cleaned = sorted(
        {
            model
            for model in models
            if isinstance(model, str) and model not in _NON_PHYSICAL_MODEL_LABELS
        }
    )
    if not cleaned:
        return None, []
    if len(cleaned) == 1:
        return cleaned[0], cleaned
    return "mixed", cleaned


def _derive_engine_profile(
    *profiles: dict[str, Any] | None,
) -> dict[str, str]:
    precisions = {
        str(profile["engine_precision"])
        for profile in profiles
        if profile is not None and profile.get("engine_precision")
    }
    backends = {
        str(profile["engine_backend"])
        for profile in profiles
        if profile is not None and profile.get("engine_backend")
    }

    if not precisions:
        engine_precision = "approximate_orbital_model"
    elif len(precisions) == 1:
        engine_precision = next(iter(precisions))
    else:
        engine_precision = "mixed_precision_runtime_model"

    if not backends:
        if engine_precision == "ephemeris_runtime_model":
            engine_backend = "swisseph_api"
        elif engine_precision == "mixed_precision_runtime_model":
            engine_backend = "mixed_runtime_backends"
        else:
            engine_backend = "unspecified_approximation"
    elif len(backends) == 1:
        engine_backend = next(iter(backends))
    else:
        engine_backend = "mixed_runtime_backends"

    return {
        "engine_precision": engine_precision,
        "engine_backend": engine_backend,
    }


def _coerce_house_system_code(hsys: object) -> int | None:
    """Translate a user-facing house-system identifier into the internal 0-9 code."""
    if hsys is None:
        return None
    try:
        return resolve_offline_house_code(hsys)
    except (InvalidHouseSystemError, InvalidHouseCodeError, UnsupportedGauquelinError):
        return None


def _resolve_offline_house_system(hsys: Any, *, context_label: str) -> dict[str, Any]:
    resolved = _coerce_house_system_code(hsys)
    if resolved is None or resolved not in RELATIVE_HOUSE_SYSTEM_SPECS:
        raise ValueError(
            f"{context_label}离线模式仅支持规范 snake_case 离线宫制名（whole_sign、alcabitius、regiomontanus、placidus、koch、vehlow_equal、polich_page、sripati、equal_mc、equal）。"
        )
    if runtime.swe is None and resolved not in {0, 9}:
        raise ValueError(
            f"当前环境缺少 swisseph，{context_label}离线模式仅能在 whole_sign(整宫制) 或 equal(等宫制) 下运行。"
        )
    spec = RELATIVE_HOUSE_SYSTEM_SPECS[resolved]
    return {"value": spec.get("public_code", resolved), **spec}


def _resolve_relative_house_system(hsys: Any) -> dict[str, Any]:
    return _resolve_offline_house_system(hsys, context_label="relative 关系盘")


def _resolve_core_chart_house_system(
    hsys: Any,
    *,
    chart_variant: str,
) -> dict[str, Any]:
    if hsys in (None, ""):
        default_house_system = CORE_CHART_DEFAULT_HOUSE_SYSTEMS[chart_variant]
        # These defaults use the local house layout without a Swiss house code.
        if default_house_system in ("whole_sign", "equal"):
            return {
                "value": None,
                "key": default_house_system,
                "label_zh": CORE_CHART_DEFAULT_HOUSE_LABELS_ZH[default_house_system],
                "source": "variant_default",
            }
        # For swisseph-backed defaults (e.g. "equal_mc"), look up the full spec so
        # _relative_house_layout has the swisseph_code it needs.  We do NOT call
        # _resolve_offline_house_system here because that raises when swe is None;
        # _relative_house_layout already handles swe=None gracefully.
        for code, spec in RELATIVE_HOUSE_SYSTEM_SPECS.items():
            if spec["key"] == default_house_system:
                return {
                    "value": code,
                    **spec,
                    "source": "variant_default",
                }
        return {
            "value": None,
            "key": default_house_system,
            "label_zh": CORE_CHART_DEFAULT_HOUSE_LABELS_ZH.get(
                default_house_system, default_house_system
            ),
            "source": "variant_default",
        }
    return {
        **_resolve_offline_house_system(hsys, context_label="核心星盘"),
        "source": "explicit",
    }


def _resolve_offline_zodiacal_mode(
    zodiacal: Any,
    *,
    context_label: str,
) -> dict[str, Any]:
    try:
        resolved = int(zodiacal)
    except (TypeError, ValueError):
        raise ValueError(
            f"{context_label}离线模式暂仅支持 zodiacal=0(回归黄道) 或 zodiacal=1(恒星黄道/Lahiri)。"
        )
    if resolved not in RELATIVE_ZODIACAL_LABELS_ZH:
        raise ValueError(
            f"{context_label}离线模式暂仅支持 zodiacal=0(回归黄道) 或 zodiacal=1(恒星黄道/Lahiri)。"
        )
    return {
        "value": resolved,
        "zodiac": "sidereal" if resolved == 1 else "tropical",
        "label_zh": RELATIVE_ZODIACAL_LABELS_ZH[resolved],
        "sidereal": resolved == 1,
    }


def _resolve_relative_zodiacal_mode(zodiacal: Any) -> dict[str, Any]:
    return _resolve_offline_zodiacal_mode(
        zodiacal,
        context_label="relative 关系盘",
    )


def _resolve_core_chart_zodiacal_mode(
    zodiacal: Any,
    *,
    chart_variant: str,
) -> dict[str, Any]:
    if zodiacal in (None, ""):
        return {
            **_resolve_offline_zodiacal_mode(
                CORE_CHART_DEFAULT_ZODIACAL[chart_variant],
                context_label="核心星盘",
            ),
            "source": "variant_default",
        }
    return {
        **_resolve_offline_zodiacal_mode(
            zodiacal,
            context_label="核心星盘",
        ),
        "source": "explicit",
    }


def _relative_zodiac_profile_overrides(
    zodiacal_info: dict[str, Any],
    *,
    ayanamsha: float | None = None,
) -> dict[str, Any]:
    overrides: dict[str, Any] = {
        "zodiac": zodiacal_info["zodiac"],
        "zodiac_label_zh": zodiacal_info["label_zh"],
    }
    if ayanamsha is not None:
        overrides["ayanamsha"] = round(ayanamsha, 4)
    return overrides
