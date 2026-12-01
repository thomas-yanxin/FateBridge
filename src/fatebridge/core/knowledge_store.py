"""Look up bundled knowledge with explicit reference and curation provenance."""

from __future__ import annotations

import re
from collections.abc import Mapping
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, JsonValue, TypeAdapter, ValidationError
from typing_extensions import TypedDict

from fatebridge.core.knowledge_rule_tables import (
    KnowledgeCard,
    astro_rule_cards,
    qimen_rule_cards,
)
from fatebridge.utils.astro_vocab import (
    canonical_body_id,
    canonical_house_label,
    canonical_sign_id,
    to_snake_key,
)

RULE_REFERENCE_DOMAINS = {"astro", "qimen"}
RULE_REFERENCE_SOURCE = "fatebridge_rule_references"


class ToolValidationError(ValueError):
    def __init__(
        self,
        message: str,
        *,
        code: str,
        details: dict[str, JsonValue] | None = None,
    ) -> None:
        super().__init__(message)
        self.code: str = code
        self.details: dict[str, JsonValue] = details or {}


ASTRO_LABELS = {
    "sun": "太阳",
    "moon": "月亮",
    "mercury": "水星",
    "venus": "金星",
    "mars": "火星",
    "jupiter": "木星",
    "saturn": "土星",
    "uranus": "天王星",
    "neptune": "海王星",
    "pluto": "冥王星",
    "north_node": "北交",
    "south_node": "南交",
    "pars_fortuna": "福点",
    "pars_spirit": "灵点",
    "pars_venus": "爱点",
    "pars_mercury": "弱点",
    "pars_mars": "勇点",
    "pars_jupiter": "赢点",
    "pars_saturn": "罪点",
    "pars_father": "父权点",
    "pars_mother": "母爱点",
    "pars_brothers": "友情点",
    "pars_wedding_male": "婚姻点（男性）",
    "pars_wedding_female": "婚姻点（女性）",
    "pars_sons": "子嗣点",
    "pars_diseases": "灾厄点",
    "pars_life": "生命点",
    "pars_radix": "光耀点",
    "aries": "牡羊",
    "taurus": "金牛",
    "gemini": "双子",
    "cancer": "巨蟹",
    "leo": "狮子",
    "virgo": "室女",
    "libra": "天秤",
    "scorpio": "天蝎",
    "sagittarius": "射手",
    "capricorn": "摩羯",
    "aquarius": "宝瓶",
    "pisces": "双鱼",
}

_ASTRO_REVERSE_LABELS = {label: name for name, label in ASTRO_LABELS.items()}
_ASTRO_LOT_ALIASES = {
    "fortune": "pars_fortuna",
    "part_of_fortune": "pars_fortuna",
    "spirit": "pars_spirit",
    "part_of_spirit": "pars_spirit",
    "children": "pars_sons",
    "sons": "pars_sons",
}


def _astro_rule_card_labels() -> dict[str, str]:
    labels = dict(ASTRO_LABELS)
    for key, label in ASTRO_LABELS.items():
        labels[key.title()] = label
    return labels


def _normalize_astro_category_keys(
    categories: Mapping[str, dict[str, KnowledgeCard]],
) -> dict[str, dict[str, KnowledgeCard]]:
    normalized: dict[str, dict[str, KnowledgeCard]] = {}
    for category, entries in categories.items():
        if category == "planet":
            normalized[category] = {
                canonical_body_id(key): card for key, card in entries.items()
            }
        elif category == "sign":
            normalized[category] = {
                canonical_sign_id(key): card for key, card in entries.items()
            }
        elif category == "house":
            normalized[category] = {
                canonical_house_label(key): card for key, card in entries.items()
            }
        elif category == "lot":
            normalized[category] = {
                to_snake_key(key): card for key, card in entries.items()
            }
        else:
            normalized[category] = dict(entries)
    return normalized


QIMEN_GOD_ALIASES = {
    "腾蛇": "螣蛇",
    "符": "值符",
    "蛇": "螣蛇",
    "阴": "太阴",
    "合": "六合",
    "虎": "白虎",
    "玄": "玄武",
    "地": "九地",
    "天": "九天",
}

QIMEN_STAR_ALIASES = {
    "蓬": "天蓬",
    "任": "天任",
    "冲": "天冲",
    "辅": "天辅",
    "英": "天英",
    "芮": "天芮",
    "禽": "天禽",
    "柱": "天柱",
    "心": "天心",
    "天内": "天芮",
}


def _data_path(filename: str) -> Path:
    return Path(__file__).resolve().parents[1] / "data" / "knowledge" / filename


class GeneralSpiritText(TypedDict, total=False):
    intros: list[str]
    verses: list[str]
    extra: list[str]


class SupplementCategory(TypedDict):
    name: str
    count: int
    keys_sample: list[str]


class KnowledgeSupplementReceipt(TypedDict):
    id: str
    version: int
    source_file: str
    categories: list[SupplementCategory]


class KnowledgeBundle(TypedDict, total=False):
    domain: str
    description: str
    schema_version: int
    source: str
    generated_at: str
    categories: dict[str, dict[str, KnowledgeCard]]
    jiang_aliases: dict[str, str]
    jiang_info: dict[str, GeneralSpiritText]
    jiang_branch_note: dict[str, dict[str, str]]
    shen_entries: dict[str, KnowledgeCard]
    shen_info: dict[str, JsonValue]
    supplements: list[KnowledgeSupplementReceipt]


class KnowledgeSupplement(TypedDict):
    domain: Literal["bazi"]
    schema_version: int
    id: Annotated[str, Field(min_length=1)]
    version: int
    categories: Annotated[dict[str, dict[str, KnowledgeCard]], Field(min_length=1)]


KNOWLEDGE_JSON_OBJECT: TypeAdapter[dict[str, JsonValue]] = TypeAdapter(
    dict[str, JsonValue],
)
KNOWLEDGE_BUNDLE: TypeAdapter[KnowledgeBundle] = TypeAdapter(KnowledgeBundle)
KNOWLEDGE_SUPPLEMENT: TypeAdapter[KnowledgeSupplement] = TypeAdapter(
    KnowledgeSupplement
)


@lru_cache(maxsize=1)
def load_knowledge_bundles() -> dict[str, KnowledgeBundle]:
    bundles: dict[str, KnowledgeBundle] = {
        "astro": {
            "categories": _normalize_astro_category_keys(
                astro_rule_cards(_astro_rule_card_labels())
            )
        },
        "liureng": KNOWLEDGE_BUNDLE.validate_json(
            _data_path("liureng.json").read_bytes(), strict=True
        ),
        "qimen": {"categories": qimen_rule_cards()},
        "bazi": KNOWLEDGE_BUNDLE.validate_json(
            _data_path("bazi.json").read_bytes(), strict=True
        ),
    }
    # note (knowledge bundles): Supplements extend the sealed base without changing its source bytes.
    base = bundles["bazi"]["categories"]
    old_keys = {key for entries in base.values() for key in entries}
    supplements: list[KnowledgeSupplementReceipt] = []
    supplement_ids: set[str] = set()
    for filename in (
        "bazi-foundations.json",
        "bazi-source-contrasts.json",
        "bazi-frontmatter.json",
    ):
        raw = _data_path(filename).read_bytes()
        try:
            supplement = KNOWLEDGE_SUPPLEMENT.validate_json(raw, strict=True)
        except ValidationError as error:
            raise ValueError("Invalid BaZi knowledge supplement") from error
        if supplement["schema_version"] != 1:
            raise ValueError("Invalid BaZi knowledge supplement")
        supplement_id = supplement["id"]
        if supplement_id in supplement_ids:
            raise ValueError("Knowledge supplements cannot repeat component IDs")
        supplement_ids.add(supplement_id)
        categories = supplement["categories"]
        for category, entries in categories.items():
            if not category:
                raise ValueError("Knowledge supplement needs named categories")
            if category in base:
                raise ValueError("Knowledge supplement cannot replace a base category")
            if not entries:
                raise ValueError("Knowledge supplement needs nonempty entry mappings")
            if old_keys.intersection(entries):
                raise ValueError("Knowledge supplement cannot shadow existing keys")
            base[category] = entries
            old_keys.update(entries)
        supplements.append(
            {
                "id": supplement_id,
                "version": supplement["version"],
                "source_file": "data/knowledge/" + filename,
                "categories": [
                    {
                        "name": name,
                        "count": len(entries),
                        "keys_sample": sorted(entries),
                    }
                    for name, entries in categories.items()
                ],
            }
        )
    bundles["bazi"]["supplements"] = supplements
    return bundles


@lru_cache(maxsize=1)
def load_knowledge_index() -> dict[str, JsonValue]:
    return KNOWLEDGE_JSON_OBJECT.validate_json(_data_path("index.json").read_bytes())


@lru_cache(maxsize=1)
def _domain_index_by_name() -> dict[str, dict[str, Any]]:
    domain_index = load_knowledge_index().get("domains")
    assert isinstance(domain_index, list)
    by_name: dict[str, dict[str, Any]] = {}
    for domain_record in domain_index:
        assert isinstance(domain_record, dict)
        name = domain_record.get("domain")
        if isinstance(name, str):
            by_name[name] = domain_record
    return by_name


def _domain_index(domain: str) -> dict[str, Any]:
    if domain in RULE_REFERENCE_DOMAINS:
        return {
            "domain": domain,
            "categories": [
                {"name": name, "count": len(entries), "keys_sample": sorted(entries)}
                for name, entries in load_knowledge_bundles()[domain][
                    "categories"
                ].items()
            ],
        }
    return dict(_domain_index_by_name().get(domain, {}))


class KnowledgeProvenance(TypedDict, total=False):
    source_domain: str
    domain: str
    category: str | None
    key: str | None
    bundle_version: JsonValue
    build_timestamp: JsonValue
    upstream_source_marker: JsonValue
    coverage: dict[str, Any]
    reference_only: bool
    personal_applicability_assessed: bool
    supplements: list[KnowledgeSupplementReceipt]
    coverage_scope: str
    review_status: JsonValue
    build_timestamp_scope: str
    entry_curation: dict[str, JsonValue]


def _knowledge_provenance(
    *, domain: str, category: str | None = None, key: str | None = None
) -> KnowledgeProvenance:
    if domain in RULE_REFERENCE_DOMAINS:
        return {
            "source_domain": RULE_REFERENCE_SOURCE,
            "domain": domain,
            "category": category,
            "key": key,
            "coverage": _domain_index(domain),
            "reference_only": True,
            "personal_applicability_assessed": False,
        }
    index = load_knowledge_index()
    provenance: KnowledgeProvenance = {
        "source_domain": "xingque_hover_docs",
        "domain": domain,
        "category": category,
        "key": key,
        "bundle_version": index.get("bundle_version"),
        "build_timestamp": index.get("build_timestamp"),
        "upstream_source_marker": index.get(
            "upstream_source_marker", "xingque_hover_docs"
        ),
        "coverage": _domain_index(domain),
    }
    supplements = [
        supplement
        for supplement in load_knowledge_bundles()
        .get(domain, {})
        .get("supplements", [])
        if category is None
        or any(
            category_record["name"] == category
            for category_record in supplement["categories"]
        )
    ]
    if supplements:
        provenance["supplements"] = list(supplements)
        provenance["coverage_scope"] = "original_index_plus_declared_supplements"
    return provenance


def _normalize_house_key(key: str) -> str:
    text = (key or "").strip()
    if not text:
        return ""
    match = re.search(r"(\d+)", text)
    if match:
        number = int(match.group(1))
        if 1 <= number <= 12:
            return f"house_{number}"
    normalized = (
        text.replace("第", "").replace("宫", "").replace("房", "").strip().lower()
    )
    aliases = {
        "asc": "house_1",
        "命": "house_1",
    }
    if normalized in aliases:
        return aliases[normalized]
    return canonical_house_label(text)


def _normalize_astro_key(category: str, key: str) -> str:
    text = (key or "").strip()
    if not text:
        return ""
    if category == "house":
        return _normalize_house_key(text)
    if category == "aspect":
        return text
    if text in _ASTRO_REVERSE_LABELS:
        return _ASTRO_REVERSE_LABELS[text]
    if category == "planet":
        return canonical_body_id(text)
    if category == "sign":
        return canonical_sign_id(text)
    if category == "lot":
        snake = to_snake_key(text)
        return _ASTRO_LOT_ALIASES.get(snake, snake)
    return to_snake_key(text)


def _normalize_qimen_key(category: str, key: str) -> str:
    text = (key or "").strip()
    if category == "stem":
        return text[:1]
    if category == "door":
        return text if text.endswith("门") else f"{text}门"
    if category == "star":
        return QIMEN_STAR_ALIASES.get(text, text)
    if category == "god":
        return QIMEN_GOD_ALIASES.get(text, text)
    return text


def _normalize_liureng_branch(key: str) -> str:
    match = re.search(r"[子丑寅卯辰巳午未申酉戌亥]", key or "")
    return match.group(0) if match else ""


def _tips_to_rendered_text(title: str, tips: list[str]) -> str:
    lines = [f"[{title}]"]
    for tip in tips:
        tip_text = tip.strip()
        if not tip_text:
            continue
        if tip_text == "==":
            lines.append("")
            continue
        lines.append(f"- {tip_text}")
    return "\n".join(lines).strip()


def _build_liureng_house_entry(
    bundle: KnowledgeBundle, jiang_name: str, tian_branch: str, di_branch: str
) -> dict[str, Any]:
    aliases = bundle.get("jiang_aliases", {})
    jiang_info = bundle.get("jiang_info", {})
    jiang_branch_note = bundle.get("jiang_branch_note", {})
    normalized_name = aliases.get(jiang_name, jiang_name)
    general_spirit = jiang_info.get(normalized_name)
    if not general_spirit:
        raise ToolValidationError(
            f"Unknown 六壬将神: {jiang_name}",
            code="knowledge.liureng.unknown_jiang",
            details={"jiang_name": jiang_name},
        )
    tian = _normalize_liureng_branch(tian_branch)
    di = _normalize_liureng_branch(di_branch)
    if not tian or not di:
        raise ToolValidationError(
            "六壬将盘悬浮知识需要有效的天盘地支与地盘地支。",
            code="knowledge.liureng.invalid_branch",
            details={"tian_branch": tian_branch, "di_branch": di_branch},
        )
    shen_entries = bundle.get("shen_entries", {})
    tian_entry = shen_entries.get(tian, {"title": f"{tian}神", "tips": []})
    di_entry = shen_entries.get(di, {"title": f"{di}神", "tips": []})
    notes = jiang_branch_note.get(normalized_name, {})
    tips: list[str] = []
    tips.extend(general_spirit.get("intros", []))
    for line in general_spirit.get("verses", []):
        tips.append(f"**{line}**")
    tips.extend(general_spirit.get("extra", []))
    tips.extend(
        [
            "==",
            f"**天盘神：**{tian_entry.get('title', tian)}",
            f"{tian}——{notes.get(tian, '未载于《将》文。')}。",
            "==",
            f"**地盘神：**{di_entry.get('title', di)}",
            f"{di}——{notes.get(di, '未载于《将》文。')}。",
        ]
    )
    return {
        "domain": "liureng",
        "category": "house",
        "key": normalized_name,
        "query_normalized": {
            "jiang_name": normalized_name,
            "tian_branch": tian,
            "di_branch": di,
        },
        "title": jiang_name or normalized_name,
        "lines": [line for line in tips if line and line != "=="],
        "rendered_text": _tips_to_rendered_text(jiang_name or normalized_name, tips),
        "source": "xingque_hover_docs",
        "bundle_version": load_knowledge_index().get("bundle_version"),
        "provenance": _knowledge_provenance(
            domain="liureng", category="house", key=normalized_name
        ),
        "citation": f"Xingque hover knowledge · liureng/house/{normalized_name}",
    }


def build_knowledge_registry(
    domain: str | None = None,
    *,
    keys_sample_limit: int | None = 4,
) -> dict[str, Any]:
    bundles = load_knowledge_bundles()
    index = load_knowledge_index()
    domains = [domain] if domain else sorted(bundles)
    result_domains: list[dict[str, Any]] = []
    for name in domains:
        bundle = bundles.get(name)
        if not bundle:
            raise ToolValidationError(
                f"Unknown knowledge domain: {name}",
                code="knowledge.unknown_domain",
                details={"domain": name},
            )
        if name != "liureng":
            categories = []
            for category, entries in bundle.get("categories", {}).items():
                ordered = sorted(entries)
                sample = (
                    ordered
                    if keys_sample_limit is None
                    else ordered[:keys_sample_limit]
                )
                categories.append(
                    {
                        "name": category,
                        "count": len(ordered),
                        "keys_sample": sample,
                        "keys_complete": len(sample) == len(ordered),
                        "supports": ["read"],
                        "reference_only": True,
                    }
                )
        else:
            shen_keys = sorted(bundle.get("shen_entries", {}))
            shen_sample = (
                shen_keys
                if keys_sample_limit is None
                else shen_keys[:keys_sample_limit]
            )
            house_keys = sorted(bundle.get("jiang_info", {}))
            house_sample = (
                house_keys
                if keys_sample_limit is None
                else house_keys[:keys_sample_limit]
            )
            categories = [
                {
                    "name": "shen",
                    "count": len(shen_keys),
                    "keys_sample": shen_sample,
                    "keys_complete": len(shen_sample) == len(shen_keys),
                    "supports": ["read"],
                    "reference_only": True,
                },
                {
                    "name": "house",
                    "count": len(house_keys),
                    "keys_sample": house_sample,
                    "keys_complete": len(house_sample) == len(house_keys),
                    "supports": ["read", "jiang_name+tian_branch+di_branch"],
                    "reference_only": True,
                },
            ]
        result_domains.append(
            {
                "domain": name,
                "source": (
                    RULE_REFERENCE_SOURCE
                    if name in RULE_REFERENCE_DOMAINS
                    else "xingque_hover_docs"
                ),
                **(
                    {}
                    if name in RULE_REFERENCE_DOMAINS
                    else {"bundle_version": index.get("bundle_version")}
                ),
                "provenance": _knowledge_provenance(domain=name),
                "categories": categories,
            }
        )
    if domain in RULE_REFERENCE_DOMAINS:
        return {
            "source": RULE_REFERENCE_SOURCE,
            "provenance": _knowledge_provenance(domain=domain),
            "domains": result_domains,
        }
    return {
        "source": "xingque_hover_docs",
        "bundle_version": index.get("bundle_version"),
        "provenance": {
            "source_domain": "xingque_hover_docs",
            "bundle_version": index.get("bundle_version"),
            "build_timestamp": index.get("build_timestamp"),
            "upstream_source_marker": index.get(
                "upstream_source_marker", "xingque_hover_docs"
            ),
        },
        "domains": result_domains,
    }


def _autoresolve_bare_category(
    domain: str, categories: Mapping[str, dict[str, KnowledgeCard]], lookup_key: str
) -> str:
    """Resolve a key against the complete category inventory for its domain."""
    if not categories:
        raise ToolValidationError(
            f"Category is required for domain '{domain}'",
            code=f"knowledge.{domain}.category_required",
            details={"domain": domain},
        )
    candidate_categories: list[str] = []
    for category, entries in categories.items():
        if domain == "astro":
            normalized_key = _normalize_astro_key(category, lookup_key)
        elif domain == "qimen":
            normalized_key = _normalize_qimen_key(category, lookup_key)
        else:
            normalized_key = lookup_key
        if normalized_key in entries:
            candidate_categories.append(category)
    if len(candidate_categories) == 1:
        return candidate_categories[0]
    elif not candidate_categories:
        raise ToolValidationError(
            f"Unknown {domain} knowledge key: {lookup_key}",
            code=f"knowledge.{domain}.unknown_key",
            details={
                "key": lookup_key,
                "available_categories": [name for name in sorted(categories)],
            },
        )
    else:
        raise ToolValidationError(
            f"Ambiguous knowledge key '{lookup_key}' in domain '{domain}'; specify a category",
            code=f"knowledge.{domain}.ambiguous_key",
            details={
                "key": lookup_key,
                "candidate_categories": [name for name in candidate_categories],
            },
        )


def read_knowledge_entry(
    payload: Mapping[str, str | int | None],
) -> dict[str, Any]:
    bundles = load_knowledge_bundles()
    domain = f"{payload.get('domain') or ''}".strip()
    category = f"{payload.get('category') or ''}".strip()
    key = f"{payload.get('key') or ''}".strip()
    if domain not in bundles:
        raise ToolValidationError(
            f"Unknown knowledge domain: {domain}",
            code="knowledge.unknown_domain",
            details={"domain": domain},
        )
    if not category and key:
        category = _autoresolve_bare_category(
            domain, bundles[domain].get("categories", {}), key
        )
    if domain in RULE_REFERENCE_DOMAINS:
        bundle = bundles[domain]
        categories = bundle.get("categories", {})
        is_aspect = domain == "astro" and category == "aspect"
        if is_aspect and payload.get("aspect_degree") is not None:
            key = str(payload["aspect_degree"])
        normalizer = _normalize_astro_key if domain == "astro" else _normalize_qimen_key
        normalized_key = normalizer(category, key)
        entry = categories.get(category, {}).get(normalized_key)
        if not entry:
            raise ToolValidationError(
                f"Unknown {domain} knowledge key: {key}",
                code=f"knowledge.{domain}.unknown_key",
                details={
                    "category": category,
                    "key": key,
                    "normalized_key": normalized_key,
                },
            )
        query: dict[str, str | None] = {"key": normalized_key}
        title = entry["title"]
        tips = list(entry["tips"])
        if is_aspect:
            raw_a = f"{payload.get('object_a') or ''}".strip()
            raw_b = f"{payload.get('object_b') or ''}".strip()
            object_a = _normalize_astro_key("planet", raw_a) if raw_a else ""
            object_b = _normalize_astro_key("planet", raw_b) if raw_b else ""
            query.update(object_a=object_a or None, object_b=object_b or None)
            if object_a and object_b:
                first = ASTRO_LABELS.get(object_a, raw_a)
                second = ASTRO_LABELS.get(object_b, raw_b)
                title = f"{first} - {second}：{title}"
                tips.insert(0, f"对象：{first} 与 {second}")
        return {
            "domain": domain,
            "category": category,
            "key": normalized_key,
            "query_normalized": query,
            "title": title,
            "lines": tips,
            "rendered_text": _tips_to_rendered_text(title, tips),
            "source": RULE_REFERENCE_SOURCE,
            "provenance": _knowledge_provenance(
                domain=domain, category=category, key=normalized_key
            ),
            "citation": entry["citation"],
        }

    if domain == "liureng":
        bundle = bundles["liureng"]
        if category == "shen":
            normalized_key = _normalize_liureng_branch(key)
            entry = bundle.get("shen_entries", {}).get(normalized_key)
            if not entry:
                raise ToolValidationError(
                    f"Unknown 六壬地支 knowledge key: {key}",
                    code="knowledge.liureng.unknown_key",
                    details={"category": category, "key": key},
                )
            tips = list(entry.get("tips", []))
            return {
                "domain": domain,
                "category": category,
                "key": normalized_key,
                "query_normalized": {"key": normalized_key},
                "title": entry.get("title", normalized_key),
                "lines": [tip for tip in tips if tip and tip != "=="],
                "rendered_text": _tips_to_rendered_text(
                    entry.get("title", normalized_key), tips
                ),
                "source": "xingque_hover_docs",
                "bundle_version": load_knowledge_index().get("bundle_version"),
                "provenance": _knowledge_provenance(
                    domain=domain, category=category, key=normalized_key
                ),
                "citation": f"Xingque hover knowledge · {domain}/{category}/{normalized_key}",
            }
        if category == "house":
            return _build_liureng_house_entry(
                bundle,
                jiang_name=f"{payload.get('jiang_name') or key or ''}".strip(),
                tian_branch=f"{payload.get('tian_branch') or ''}".strip(),
                di_branch=f"{payload.get('di_branch') or ''}".strip(),
            )
        raise ToolValidationError(
            f"Unknown 六壬 knowledge category: {category}",
            code="knowledge.liureng.unknown_category",
            details={"category": category},
        )

    if domain == "bazi":
        bundle = bundles["bazi"]
        categories = bundle.get("categories", {})
        category_entries = categories.get(category, {})
        entry = category_entries.get(key)
        if not entry:
            raise ToolValidationError(
                f"Unknown 八字 knowledge key: {key}",
                code="knowledge.bazi.unknown_key",
                details={"category": category, "key": key},
            )
        tips = list(entry.get("tips", []))
        provenance = _knowledge_provenance(domain=domain, category=category, key=key)
        curation = entry.get("curation")
        if curation is not None:
            # note (knowledge cache): Readers must not be able to mutate the cached references.
            provenance = {
                **provenance,
                "source_domain": "fatebridge_curated_bazi",
                "review_status": curation.get(
                    "review_status", "source_scoped_curation"
                ),
                "build_timestamp_scope": "original_upstream_bundle_stamp_not_current_curation",
                "entry_curation": deepcopy(curation),
            }
        else:
            provenance = {**provenance, "review_status": "legacy_unreviewed"}
        return {
            "domain": domain,
            "category": category,
            "key": key,
            "query_normalized": {"key": key},
            "title": entry.get("title", key),
            "lines": [tip for tip in tips if tip and tip != "=="],
            "rendered_text": _tips_to_rendered_text(entry.get("title", key), tips),
            "source": "fatebridge_knowledge",
            "bundle_version": load_knowledge_index().get("bundle_version"),
            "provenance": provenance,
            "citation": (
                curation.get(
                    "citation", f"FateBridge knowledge · {domain}/{category}/{key}"
                )
                if curation is not None
                else f"FateBridge旧资料待逐条核对 · {domain}/{category}/{key}。"
            ),
        }

    raise ToolValidationError(
        f"Unknown knowledge domain: {domain}",
        code="knowledge.unknown_domain",
        details={"domain": domain},
    )
