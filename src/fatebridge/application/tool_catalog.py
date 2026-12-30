"""Ordered assembly, lazy single-tool lookup, and contract enrichment for domain tools."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from functools import lru_cache
from typing import TYPE_CHECKING

from fatebridge.application.description import register_builtin_brief_spec
from fatebridge.application.domain_plugin import (
    DomainPlugin,
    TechnicalSynonym,
    assemble_catalog,
    register_domain_discovery_metadata,
)
from fatebridge.application.tool_spec import (
    _UNSET_OUTPUT_MODEL,
    _UNSET_REQUEST_MODEL,
    ToolSpec,
    register_birth_time_rectifier,
    register_psychometric_scales,
)

if TYPE_CHECKING:
    from pydantic import BaseModel


def _enrich_builtin_spec(spec: ToolSpec, *, family: str | None = None) -> ToolSpec:
    if not spec.rest_path:
        raise ValueError(f"ToolSpec {spec.name!r} must declare rest_path")
    if spec.tradition is None:
        raise ValueError(f"ToolSpec {spec.name!r} must declare tradition")
    if spec.epistemic_class is None:
        raise ValueError(f"ToolSpec {spec.name!r} must declare epistemic_class")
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
    return register_builtin_brief_spec(
        replace(
            spec,
            family=family if family is not None else spec.family,
            request_model=(
                spec.request_model if has_explicit_request else _UNSET_REQUEST_MODEL
            ),
            output_model=(
                spec.output_model if has_explicit_output else _UNSET_OUTPUT_MODEL
            ),
            required_output_fields=spec_dict.get("required_output_fields", ()),
        )
    )


_TOOL_CATALOG_MODULE: dict[str, tuple[str, str]] = {
    "bazi_birth_chart": ("bazi", "bazi"),
    "bazi_source_comparison": ("bazi", "bazi"),
    "chinese_zodiac": ("bazi", "bazi"),
    "bazi_compatibility": ("compatibility", "compatibility"),
    "sukuyo_compatibility": ("compatibility", "compatibility"),
    "vedic_compatibility": ("compatibility", "compatibility"),
    "ziwei_compatibility": ("compatibility", "compatibility"),
    "cross_tradition_compatibility": ("compatibility", "compatibility"),
    "bazi_timing": ("timing", "timing"),
    "solar_term_timeline": ("timing", "timing"),
    "solar_terms_for_year": ("timing", "timing"),
    "lunar_calendar_time": ("timing", "timing"),
    "lunar_to_solar": ("timing", "timing"),
    "almanac_window": ("timing", "timing"),
    "birth_time_rectification": ("timing", "timing"),
    "cross_tradition_timeline": ("timing", "timing"),
    "cross_tradition_profile": ("timing", "timing"),
    "date_window_search": ("timing", "timing"),
    "gua_lookup": ("divination", "divination"),
    "meihua": ("divination", "divination"),
    "four_gua_combination": ("divination", "divination"),
    "liuyao": ("divination", "divination"),
    "canping": ("divination", "divination"),
    "heluo": ("divination", "divination"),
    "suzhan": ("divination", "divination"),
    "astrology_dice": ("divination", "divination"),
    "ziwei_birth_chart": ("metaphysics", "ziwei"),
    "ziwei_timing": ("metaphysics", "ziwei"),
    "ziwei_rules": ("metaphysics", "ziwei"),
    "liuren": ("metaphysics", "sanshi"),
    "qimen": ("metaphysics", "sanshi"),
    "taiyi": ("metaphysics", "sanshi"),
    "jinkou": ("metaphysics", "sanshi"),
    "sanshi_combined_chart": ("metaphysics", "sanshi"),
    "place_lookup": ("knowledge", "reference"),
    "human_design": ("astro", "astrology"),
    "astrology_chart": ("astro", "astrology"),
    "western_specialized_chart": ("astro", "astrology"),
    "guolao_chart": ("astro", "astrology"),
    "vedic_chart": ("astro", "astrology"),
    "vimshottari_dasha": ("astro", "astrology"),
    "relationship_chart": ("astro", "astrology"),
    "astrocartography": ("astro", "astrology"),
    "western_timing": ("western_timing", "western_timing"),
    "western_return": ("western_timing", "western_timing"),
    "transit_chart": ("western_timing", "western_timing"),
    "western_progression": ("western_timing", "western_timing"),
    "hellenistic_timing": ("western_timing", "western_timing"),
    "primary_directions": ("western_timing", "western_timing"),
    "western_lifespan_technique": ("western_timing", "western_timing"),
    "western_event_chart": ("western_event", "western_events"),
    "sky_calendar": ("western_event", "western_events"),
    "fengshui_directions": ("fengshui", "fengshui"),
    "fengshui_minggua": ("fengshui", "fengshui"),
    "fengshui_school_analysis": ("fengshui", "fengshui"),
    "fengshui_flying_stars": ("fengshui", "fengshui"),
    "fengshui_assess": ("fengshui", "fengshui"),
    "mayan_calendar": ("mayan", "mayan"),
    "numerology": ("numerology", "life_numerology"),
    "ipip_big_five": ("psychometrics", "psychometrics"),
    "jungian_type": ("psychometrics", "psychometrics"),
    "romantic_competence": ("psychometrics", "psychometrics"),
    "enneagram": ("psychometrics", "psychometrics"),
    "psychometrics_compare": ("psychometrics", "psychometrics"),
    "face_reading": ("xiangxue", "xiangxue"),
    "palm_reading": ("xiangxue", "xiangxue"),
}

_KNOWN_TOOL_NAMES: tuple[str, ...] = tuple(sorted(_TOOL_CATALOG_MODULE))
_BIRTH_TIME_RECTIFIER_NAME = "birth_time_rectification"
_PSYCHOMETRIC_SCALE_NAMES: tuple[str, ...] = (
    "enneagram",
    "ipip_big_five",
    "jungian_type",
    "romantic_competence",
)


def _load_canonical_profile_models() -> tuple[type[BaseModel], ...]:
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

    return (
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


def _lazy_lunar_to_solar(
    lunar_year: int,
    lunar_month: int,
    lunar_day: int,
    *,
    is_leap_month: bool | None = None,
    timezone: str = "Asia/Shanghai",
) -> dict[str, object]:
    from fatebridge.core.lunar_converter import lunar_to_solar

    return dict(
        lunar_to_solar(
            lunar_year,
            lunar_month,
            lunar_day,
            is_leap_month=is_leap_month,
            timezone=timezone,
        )
    )


@lru_cache(maxsize=1)
def _ensure_shared_hooks_registered() -> None:
    from fatebridge.application.tool_spec import (
        register_canonical_profile_loader,
        register_lunar_converter,
    )

    register_birth_time_rectifier(_BIRTH_TIME_RECTIFIER_NAME)
    register_psychometric_scales(_PSYCHOMETRIC_SCALE_NAMES)
    register_canonical_profile_loader(_load_canonical_profile_models)
    register_lunar_converter(_lazy_lunar_to_solar)


def _import_raw_module_specs(module_name: str) -> Sequence[ToolSpec]:
    if module_name == "astrology":
        from fatebridge.application.catalog.astrology import SPECS

        return SPECS
    if module_name == "bazi":
        from fatebridge.application.catalog.bazi import SPECS

        return SPECS
    if module_name == "compatibility":
        from fatebridge.application.catalog.compatibility import SPECS

        return SPECS
    if module_name == "divination":
        from fatebridge.application.catalog.divination import SPECS

        return SPECS
    if module_name == "fengshui":
        from fatebridge.application.catalog.fengshui import SPECS

        return SPECS
    if module_name == "life_numerology":
        from fatebridge.application.catalog.life_numerology import SPECS

        return SPECS
    if module_name == "mayan":
        from fatebridge.application.catalog.mayan import SPECS

        return SPECS
    if module_name == "psychometrics":
        from fatebridge.application.catalog.psychometrics import SPECS

        return SPECS
    if module_name == "reference":
        from fatebridge.application.catalog.reference import SPECS

        return SPECS
    if module_name == "sanshi":
        from fatebridge.application.catalog.sanshi import SPECS

        return SPECS
    if module_name == "timing":
        from fatebridge.application.catalog.timing import SPECS

        return SPECS
    if module_name == "western_events":
        from fatebridge.application.catalog.western_events import SPECS

        return SPECS
    if module_name == "western_timing":
        from fatebridge.application.catalog.western_timing import SPECS

        return SPECS
    if module_name == "xiangxue":
        from fatebridge.application.catalog.xiangxue import SPECS

        return SPECS
    if module_name == "ziwei":
        from fatebridge.application.catalog.ziwei import SPECS

        return SPECS
    raise ValueError(f"Unknown catalog module: {module_name!r}")


@lru_cache(maxsize=None)
def _load_module_specs(family: str, module_name: str) -> dict[str, ToolSpec]:
    raw_specs = _import_raw_module_specs(module_name)
    return {spec.name: _enrich_builtin_spec(spec, family=family) for spec in raw_specs}


def get_spec(name: str) -> ToolSpec | None:
    """Resolve and enrich a single builtin ToolSpec without loading other modules."""
    entry = _TOOL_CATALOG_MODULE.get(name)
    if entry is None:
        return None
    _ensure_shared_hooks_registered()
    family, module_name = entry
    return _load_module_specs(family, module_name).get(name)


def get_specs(names: Sequence[str]) -> list[ToolSpec]:
    """Resolve known ToolSpecs in requested order."""
    loaded: list[ToolSpec] = []
    seen: set[str] = set()
    for name in names:
        if name in seen:
            continue
        spec = get_spec(name)
        if spec is not None:
            loaded.append(spec)
            seen.add(name)
    return loaded


def known_tool_names() -> tuple[str, ...]:
    """Return sorted known public tool names without importing catalog modules."""
    return _KNOWN_TOOL_NAMES


def _plugin(
    name: str,
    specs: Sequence[ToolSpec],
    *,
    synonyms: tuple[TechnicalSynonym, ...] = (),
    cjk_phrases: tuple[str, ...] = (),
    tradition_summaries: dict[str, str] | None = None,
) -> DomainPlugin:
    return DomainPlugin(
        name,
        tuple(specs),
        synonyms=synonyms,
        cjk_phrases=cjk_phrases,
        tradition_summaries=tradition_summaries or {},
    )


@lru_cache(maxsize=1)
def _load_full_catalog() -> tuple[tuple[DomainPlugin, ...], list[ToolSpec]]:
    _ensure_shared_hooks_registered()
    plugins: tuple[DomainPlugin, ...] = (
        _plugin(
            "bazi",
            tuple(_load_module_specs("bazi", "bazi").values()),
            synonyms=(
                TechnicalSynonym(
                    terms=frozenset({"八字", "四柱", "子平", "ba zi", "four pillars"}),
                    traditions=frozenset({"bazi"}),
                ),
            ),
            cjk_phrases=("十神", "神煞", "太岁"),
            tradition_summaries={"bazi": "四柱干支/十神/大运流年"},
        ),
        _plugin(
            "compatibility",
            tuple(_load_module_specs("compatibility", "compatibility").values()),
            synonyms=(
                TechnicalSynonym(
                    terms=frozenset({"宿曜", "二十七宿", "sukuyo"}),
                    traditions=frozenset({"sukuyo"}),
                ),
            ),
            tradition_summaries={"sukuyo": "农历27宿双向相性/日宿占(无需生时)"},
        ),
        _plugin(
            "timing",
            tuple(_load_module_specs("timing", "timing").values()),
            cjk_phrases=(
                "农历转阳历",
                "阴历转公历",
                "公历转农历",
                "生时校正",
                "生时校对",
                "定盘",
                "流月",
                "流日",
                "吉日",
                "黄道吉日",
            ),
        ),
        _plugin(
            "divination",
            tuple(_load_module_specs("divination", "divination").values()),
            synonyms=(
                TechnicalSynonym(
                    terms=frozenset(
                        {
                            "易经",
                            "周易",
                            "i ching",
                            "iching",
                            "hexagram",
                            "六爻",
                            "梅花",
                            "梅花易数",
                            "河洛",
                            "河洛理数",
                            "卦象",
                        }
                    ),
                    traditions=frozenset({"yijing"}),
                ),
            ),
            cjk_phrases=("占星骰",),
            tradition_summaries={"yijing": "六爻/梅花起卦与河洛/参评象数"},
        ),
        _plugin(
            "metaphysics",
            (
                *_load_module_specs("metaphysics", "ziwei").values(),
                *_load_module_specs("metaphysics", "sanshi").values(),
            ),
            synonyms=(
                TechnicalSynonym(
                    terms=frozenset({"紫微", "紫微斗数", "zi wei", "purple star"}),
                    traditions=frozenset({"ziwei"}),
                ),
                TechnicalSynonym(
                    terms=frozenset(
                        {
                            "奇门",
                            "奇门遁甲",
                            "六壬",
                            "大六壬",
                            "金口诀",
                            "太乙",
                            "三式",
                            "qimen",
                            "liuren",
                            "taiyi",
                            "jinkou",
                        }
                    ),
                    traditions=frozenset({"sanshi"}),
                ),
            ),
            cjk_phrases=("四化",),
            tradition_summaries={
                "ziwei": "十二宫/四化/运限格局",
                "sanshi": "奇门/大六壬/金口诀/太乙事件与方位(无需生辰)",
            },
        ),
        _plugin(
            "knowledge",
            tuple(_load_module_specs("knowledge", "reference").values()),
            synonyms=(
                TechnicalSynonym(
                    terms=frozenset(
                        {
                            "农历",
                            "阴历",
                            "农历转阳历",
                            "阴历转公历",
                            "公历转农历",
                            "lunar to solar",
                            "solar to lunar",
                            "节气",
                            "solar terms",
                            "黄历",
                            "通书",
                            "地名",
                        }
                    ),
                    traditions=frozenset({"reference"}),
                ),
            ),
            tradition_summaries={"reference": "节气/农历/原典词条/离线地名查表"},
        ),
        _plugin(
            "astro",
            tuple(_load_module_specs("astro", "astrology").values()),
            synonyms=(
                TechnicalSynonym(
                    terms=frozenset(
                        {"印占", "印度占星", "吠陀", "吠陀占星", "达莎", "jyotish"}
                    ),
                    traditions=frozenset({"vedic"}),
                ),
                TechnicalSynonym(
                    terms=frozenset({"西占", "星座"}),
                    traditions=frozenset({"western"}),
                ),
                TechnicalSynonym(
                    terms=frozenset({"占星", "星盘"}),
                    traditions=frozenset({"western", "vedic", "guolao"}),
                ),
                TechnicalSynonym(
                    terms=frozenset({"七政四余", "果老", "果老星宗", "政余", "guolao"}),
                    traditions=frozenset({"guolao"}),
                ),
                TechnicalSynonym(
                    terms=frozenset({"human design", "人类图", "bodygraph"}),
                    traditions=frozenset({"human_design"}),
                ),
                TechnicalSynonym(
                    terms=frozenset({"synastry"}),
                    traditions=frozenset({"western"}),
                    intents=frozenset({"compatibility"}),
                ),
            ),
            cjk_phrases=("太阳返照", "月亮返照", "行运", "法达", "希腊盘"),
            tradition_summaries={
                "western": "回归黄道星盘/合盘/推运/幸运地图/卜卦择时",
                "vedic": "恒星黄道/十六分盘(D9/D10)/Dasha分期",
                "guolao": "七政四余/赤经28宿/洞微大限",
                "human_design": "88°双时刻门线/通道/权威/合盘",
            },
        ),
        _plugin(
            "western_timing",
            tuple(_load_module_specs("western_timing", "western_timing").values()),
        ),
        _plugin(
            "western_event",
            tuple(_load_module_specs("western_event", "western_events").values()),
        ),
        _plugin(
            "fengshui",
            tuple(_load_module_specs("fengshui", "fengshui").values()),
            synonyms=(
                TechnicalSynonym(
                    terms=frozenset(
                        {
                            "风水",
                            "阳宅",
                            "罗盘",
                            "飞星",
                            "紫白飞星",
                            "玄空",
                            "八宅",
                            "命卦",
                            "金锁",
                            "feng shui",
                            "flying stars",
                            "eight mansions",
                        }
                    ),
                    traditions=frozenset({"fengshui"}),
                ),
            ),
            tradition_summaries={
                "fengshui": "罗盘/命卦/八宅/金锁/玄空/紫白飞星(无需生时)"
            },
        ),
        _plugin(
            "mayan",
            tuple(_load_module_specs("mayan", "mayan").values()),
            synonyms=(
                TechnicalSynonym(
                    terms=frozenset(
                        {
                            "玛雅",
                            "玛雅历",
                            "卓尔金",
                            "十三月亮历",
                            "mayan",
                            "mayan calendar",
                        }
                    ),
                    traditions=frozenset({"mayan"}),
                ),
            ),
            tradition_summaries={
                "mayan": "Dreamspell十三月亮历与古典玛雅长历法/合盘(无需生时)"
            },
        ),
        _plugin(
            "numerology",
            tuple(_load_module_specs("numerology", "life_numerology").values()),
            synonyms=(
                TechnicalSynonym(
                    terms=frozenset(
                        {"灵数", "生命灵数", "倒三角", "numerology", "life path"}
                    ),
                    traditions=frozenset({"numerology"}),
                ),
            ),
            tradition_summaries={
                "numerology": "西方生命灵数/倒三角密码/流年与合盘(无需生时)"
            },
        ),
        _plugin(
            "xiangxue",
            tuple(_load_module_specs("xiangxue", "xiangxue").values()),
            synonyms=(
                TechnicalSynonym(
                    terms=frozenset(
                        {
                            "面相",
                            "相面",
                            "相学",
                            "麻衣神相",
                            "神相全编",
                            "三停",
                            "十二宫",
                            "流年部位",
                            "五岳",
                            "气色",
                            "physiognomy",
                            "face reading",
                        }
                    ),
                    traditions=frozenset({"physiognomy"}),
                ),
                TechnicalSynonym(
                    terms=frozenset(
                        {
                            "手相",
                            "掌纹",
                            "看手相",
                            "掌中八卦",
                            "断掌",
                            "川字掌",
                            "生命线",
                            "智慧线",
                            "感情线",
                            "事业线",
                            "palmistry",
                            "chiromancy",
                            "palm reading",
                        }
                    ),
                    traditions=frozenset({"palmistry"}),
                ),
            ),
            tradition_summaries={
                "physiognomy": "百岁流年/三停五形/十二宫/四时气色",
                "palmistry": "手型/掌八卦九丘/三才纹/流年定年/指纹",
            },
        ),
        _plugin(
            "psychometrics",
            tuple(_load_module_specs("psychometrics", "psychometrics").values()),
            synonyms=(
                TechnicalSynonym(
                    terms=frozenset(
                        {
                            "心理",
                            "量表",
                            "测评",
                            "问卷",
                            "大五",
                            "big five",
                            "ipip",
                            "mbti",
                            "荣格",
                            "九型",
                            "九型人格",
                            "enneagram",
                            "恋爱能力",
                            "人格",
                        }
                    ),
                    traditions=frozenset({"psychometrics"}),
                ),
            ),
            tradition_summaries={
                "psychometrics": "大五/荣格16型/恋爱能力/九型人格量表(无需生辰)"
            },
        ),
    )
    catalog = assemble_catalog(plugins)
    known_names = {spec.name for spec in catalog}
    for spec in catalog:
        invalid_next = [n for n in spec.next_tools if n not in known_names]
        if invalid_next:
            raise ValueError(
                f"ToolSpec {spec.name!r} declares unknown next_tools: {invalid_next}"
            )
    register_domain_discovery_metadata(plugins)
    rectifiers = [spec.name for spec in catalog if spec.is_birth_time_rectifier]
    register_birth_time_rectifier(rectifiers[0] if rectifiers else None)
    register_psychometric_scales(
        spec.batch_policy.psychometric_scale
        for spec in catalog
        if spec.batch_policy.psychometric_scale
    )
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
        if all(name in _TOOL_CATALOG_MODULE for name in requested_exact):
            return get_specs(requested_exact)
    return all_catalog()


def select_specs_for_batch(tool_names: Sequence[str]) -> list[ToolSpec]:
    """Return requested specs when every batch call tool is known, else full catalog."""
    if all(name in _TOOL_CATALOG_MODULE for name in tool_names):
        return get_specs(tool_names)
    return all_catalog()
