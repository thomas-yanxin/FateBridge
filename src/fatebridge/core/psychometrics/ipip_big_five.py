"""Deterministic scoring and item specification for the 50-item IPIP Big-Five Factor Markers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Mapping, cast

from pydantic import JsonValue

from fatebridge.core.psychometrics.engine import (
    RESPONSE_ANCHORS_ACCURACY,
    DimensionSpec,
    DimensionStatus,
    ScaleItem,
    ScaleSpec,
    build_scale_provenance,
    compute_response_diagnostics,
    list_scale_items,
    score_likert_scale,
)
from fatebridge.utils.data import load_package_json

BigFiveDomain = Literal[
    "extraversion",
    "agreeableness",
    "conscientiousness",
    "emotional_stability",
    "intellect",
]

SCALE_ID = "ipip_big_five_50"
METHOD_ID = "fatebridge.ipip_big_five_50.contract_v1"
ITEMS_PER_DOMAIN = 10
MIN_ANSWERED_PER_DOMAIN = 8
TOTAL_ITEMS = 50

DOMAIN_ORDER: tuple[BigFiveDomain, ...] = (
    "extraversion",
    "agreeableness",
    "conscientiousness",
    "emotional_stability",
    "intellect",
)

DOMAIN_METADATA: dict[BigFiveDomain, tuple[int, str, str]] = {
    "extraversion": (1, "Extraversion", "外向性"),
    "agreeableness": (2, "Agreeableness", "宜人性"),
    "conscientiousness": (3, "Conscientiousness", "尽责性"),
    "emotional_stability": (4, "Emotional Stability", "情绪稳定性"),
    "intellect": (5, "Intellect / Imagination", "智识/开放性"),
}

RESPONSE_ANCHORS: dict[str, str] = dict(RESPONSE_ANCHORS_ACCURACY)


@dataclass(frozen=True)
class IpipItem:
    """One item from Goldberg (1992) IPIP 50-item Big-Five Factor Markers."""

    item_id: int
    domain: BigFiveDomain
    factor: int
    keying: Literal[1, -1]
    text: str
    gloss_zh: str


def _item(
    item_id: int,
    domain: BigFiveDomain,
    keying: Literal[1, -1],
    text: str,
    gloss_zh: str,
) -> IpipItem:
    return IpipItem(
        item_id=item_id,
        domain=domain,
        factor=DOMAIN_METADATA[domain][0],
        keying=keying,
        text=text,
        gloss_zh=gloss_zh,
    )


IPIP_BIG_FIVE_ITEMS: tuple[IpipItem, ...] = tuple(
    _item(
        cast(int, row["item_id"]),
        cast(BigFiveDomain, row["domain"]),
        cast(Literal[1, -1], row["keying"]),
        cast(str, row["text"]),
        cast(str, row["gloss_zh"]),
    )
    for row in cast(
        list[dict[str, object]],
        load_package_json("psychometrics", "ipip_big_five_items.json"),
    )
)

ITEMS_BY_ID: dict[int, IpipItem] = {item.item_id: item for item in IPIP_BIG_FIVE_ITEMS}
ITEMS_BY_DOMAIN: dict[BigFiveDomain, tuple[IpipItem, ...]] = {
    domain: tuple(item for item in IPIP_BIG_FIVE_ITEMS if item.domain == domain)
    for domain in DOMAIN_ORDER
}

IPIP_SCALE_SPEC = ScaleSpec(
    scale_id=SCALE_ID,
    method_id=METHOD_ID,
    scale_name="IPIP Big-Five Factor Markers (50-item)",
    scale_name_zh="IPIP 50题大五人格因子标记量表",
    author="Lewis R. Goldberg (1992/1999); Goldberg et al. (2006)",
    license="Public Domain",
    scale_url="https://ipip.ori.org/new_ipip-50-item-scale.htm",
    scoring_url="https://ipip.ori.org/newBigFive5broadKey.htm",
    dimensions=tuple(
        DimensionSpec(
            key=domain,
            order=DOMAIN_METADATA[domain][0],
            name=DOMAIN_METADATA[domain][1],
            label_zh=DOMAIN_METADATA[domain][2],
            total_items=ITEMS_PER_DOMAIN,
            min_answered=MIN_ANSWERED_PER_DOMAIN,
        )
        for domain in DOMAIN_ORDER
    ),
    items=tuple(
        ScaleItem(
            item_id=item.item_id,
            dimension=item.domain,
            keying=item.keying,
            text=item.text,
            gloss_zh=item.gloss_zh,
        )
        for item in IPIP_BIG_FIVE_ITEMS
    ),
    response_scale=RESPONSE_ANCHORS,
    reverse_scoring_rule="6 - raw_score for keying=-1",
    missing_item_policy="prorate_domain_mean_if_answered_ge_8_else_insufficient_items",
    items_per_dimension=ITEMS_PER_DOMAIN,
    min_answered_per_dimension=MIN_ANSWERED_PER_DOMAIN,
    provenance_dimensions_key="domains",
    provenance_items_per_dim_key="items_per_domain",
    provenance_min_answered_key="min_answered_per_domain",
    provenance_extra={
        "references": [
            "Goldberg, L. R. (1992). The development of markers for the Big-Five factor structure. Psychological Assessment, 4(1), 26-42.",
            "Goldberg, L. R. (1999). A broad-bandwidth, public domain, personality inventory measuring the lower-level facets of several five-factor models. Personality Psychology in Europe, 7, 7-28.",
            "Goldberg, L. R., Johnson, J. A., Eber, H. W., Hogan, R., Ashton, M. C., Cloninger, C. R., & Gough, H. G. (2006). The international personality item pool and the future of public-domain personality measures. Journal of Research in Personality, 40(1), 84-96.",
        ]
    },
)


def scale_provenance() -> dict[str, JsonValue]:
    """Return authoritative public-domain provenance for IPIP Big-Five 50."""
    return build_scale_provenance(IPIP_SCALE_SPEC)


def list_ipip_big_five_items(
    domain: BigFiveDomain | None = None,
) -> dict[str, JsonValue]:
    """Return the 50-item IPIP Big-Five questionnaire (or one domain subset)."""
    return list_scale_items(
        IPIP_SCALE_SPEC,
        dimension=domain,
        dimension_filter_key="domain_filter",
        item_dimension_key="domain",
    )


def score_ipip_big_five(
    answers: Mapping[int, int],
) -> dict[str, JsonValue]:
    """Deterministically score validated 1..5 item responses for IPIP Big-Five 50."""
    raw_result = score_likert_scale(
        IPIP_SCALE_SPEC,
        answers,
        item_dimension_key="domain",
        dimensions_key="domains",
    )
    raw_domains = cast(dict[str, dict[str, JsonValue]], raw_result["domains"])
    domain_entries: dict[BigFiveDomain, dict[str, JsonValue]] = {}
    for domain in DOMAIN_ORDER:
        entry = raw_domains[domain]
        factor, _name_en, label_zh = DOMAIN_METADATA[domain]
        status = cast(DimensionStatus, entry["status"])
        answered = entry["answered_count"]
        raw_sum = entry["raw_sum"]
        pomp_score: float | None = (
            float(round((raw_sum - answered) * 25.0 / answered, 2))
            if status != "insufficient_items"
            and isinstance(raw_sum, int)
            and isinstance(answered, int)
            and answered > 0
            else None
        )
        domain_entries[domain] = {
            "domain": domain,
            "domain_label_zh": label_zh,
            "factor": factor,
            "status": status,
            "answered_count": answered,
            "missing_count": entry["missing_count"],
            "total_items": entry["total_items"],
            "missing_item_ids": entry["missing_item_ids"],
            "raw_sum": raw_sum,
            "prorated_sum": entry["prorated_sum"],
            "mean": entry["mean"],
            "pomp_score": pomp_score,
        }

    es = domain_entries["emotional_stability"]
    es_mean = es["mean"]
    es_prorated = es["prorated_sum"]
    es_pomp = es["pomp_score"]
    neuroticism_mirror: dict[str, JsonValue] = {
        "source_domain": "emotional_stability",
        "label": "Neuroticism",
        "label_zh": "神经质（情绪稳定性反向镜像）",
        "status": es["status"],
        "mean": (
            round(6.0 - float(es_mean), 4)
            if isinstance(es_mean, (int, float))
            else None
        ),
        "prorated_sum": (
            round(60.0 - float(es_prorated), 4)
            if isinstance(es_prorated, (int, float))
            else None
        ),
        "pomp_score": (
            round(100.0 - float(es_pomp), 2)
            if isinstance(es_pomp, (int, float))
            else None
        ),
    }

    response_diagnostics = compute_response_diagnostics(
        answers,
        item_ids=[item.item_id for item in IPIP_BIG_FIVE_ITEMS],
    )

    domains_payload: dict[str, JsonValue] = {
        domain: entry for domain, entry in domain_entries.items()
    }
    result: dict[str, JsonValue] = {
        "mode": raw_result["mode"],
        "scale_id": raw_result["scale_id"],
        "status": raw_result["status"],
        "answered_count": raw_result["answered_count"],
        "missing_count": raw_result["missing_count"],
        "total_items": raw_result["total_items"],
        "norms_available": False,
        "domains": domains_payload,
        "neuroticism_mirror": neuroticism_mirror,
        "response_diagnostics": response_diagnostics,
        "coverage": raw_result["coverage"],
        "item_breakdown": raw_result["item_breakdown"],
        "provenance": raw_result["provenance"],
    }
    if "unavailable_fields" in raw_result:
        result["unavailable_fields"] = raw_result["unavailable_fields"]
    return result
