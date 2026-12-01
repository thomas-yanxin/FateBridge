"""Deterministic scoring and item specification for the 50-item IPIP Big-Five Factor Markers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Mapping

from pydantic import JsonValue

BigFiveDomain = Literal[
    "extraversion",
    "agreeableness",
    "conscientiousness",
    "emotional_stability",
    "intellect",
]
DomainStatus = Literal["complete", "prorated", "insufficient_items"]
ScaleStatus = Literal["complete", "partial", "insufficient_items"]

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

RESPONSE_ANCHORS: dict[str, str] = {
    "1": "Very Inaccurate",
    "2": "Moderately Inaccurate",
    "3": "Neither Accurate Nor Inaccurate",
    "4": "Moderately Accurate",
    "5": "Very Accurate",
}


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


IPIP_BIG_FIVE_ITEMS: tuple[IpipItem, ...] = (
    _item(1, "extraversion", 1, "Am the life of the party.", "在聚会中能活跃气氛。"),
    _item(
        2, "agreeableness", -1, "Feel little concern for others.", "对他人较少关心。"
    ),
    _item(3, "conscientiousness", 1, "Am always prepared.", "总是事先做好准备。"),
    _item(4, "emotional_stability", -1, "Get stressed out easily.", "容易感到压力。"),
    _item(5, "intellect", 1, "Have a rich vocabulary.", "词汇量丰富。"),
    _item(6, "extraversion", -1, "Don't talk a lot.", "话不多。"),
    _item(7, "agreeableness", 1, "Am interested in people.", "对他人感兴趣。"),
    _item(8, "conscientiousness", -1, "Leave my belongings around.", "东西随手乱放。"),
    _item(
        9,
        "emotional_stability",
        1,
        "Am relaxed most of the time.",
        "大多数时候都很放松。",
    ),
    _item(
        10,
        "intellect",
        -1,
        "Have difficulty understanding abstract ideas.",
        "理解抽象概念有困难。",
    ),
    _item(
        11, "extraversion", 1, "Feel comfortable around people.", "在人群中感到自在。"
    ),
    _item(12, "agreeableness", -1, "Insult people.", "会冒犯或侮辱他人。"),
    _item(13, "conscientiousness", 1, "Pay attention to details.", "注重细节。"),
    _item(14, "emotional_stability", -1, "Worry about things.", "常常忧虑事情。"),
    _item(15, "intellect", 1, "Have a vivid imagination.", "想象力丰富生动。"),
    _item(16, "extraversion", -1, "Keep in the background.", "习惯退居幕后。"),
    _item(
        17,
        "agreeableness",
        1,
        "Sympathize with others' feelings.",
        "能体察并同情他人感受。",
    ),
    _item(
        18, "conscientiousness", -1, "Make a mess of things.", "常把事情弄得一团糟。"
    ),
    _item(19, "emotional_stability", 1, "Seldom feel blue.", "很少感到忧郁。"),
    _item(
        20,
        "intellect",
        -1,
        "Am not interested in abstract ideas.",
        "对抽象概念不感兴趣。",
    ),
    _item(21, "extraversion", 1, "Start conversations.", "会主动开启对话。"),
    _item(
        22,
        "agreeableness",
        -1,
        "Am not interested in other people's problems.",
        "对他人的困扰不感兴趣。",
    ),
    _item(
        23,
        "conscientiousness",
        1,
        "Get chores done right away.",
        "琐事会立刻动手做完。",
    ),
    _item(24, "emotional_stability", -1, "Am easily disturbed.", "容易心神不宁。"),
    _item(25, "intellect", 1, "Have excellent ideas.", "常有很好的点子。"),
    _item(26, "extraversion", -1, "Have little to say.", "没什么话可说。"),
    _item(27, "agreeableness", 1, "Have a soft heart.", "心肠柔软、富有恻隐之心。"),
    _item(
        28,
        "conscientiousness",
        -1,
        "Often forget to put things back in their proper place.",
        "常忘记把东西放回原位。",
    ),
    _item(29, "emotional_stability", -1, "Get upset easily.", "容易心烦或沮丧。"),
    _item(30, "intellect", -1, "Do not have a good imagination.", "缺乏良好的想象力。"),
    _item(
        31,
        "extraversion",
        1,
        "Talk to a lot of different people at parties.",
        "在聚会上会和许多不同的人交谈。",
    ),
    _item(
        32,
        "agreeableness",
        -1,
        "Am not really interested in others.",
        "对他人其实不太感兴趣。",
    ),
    _item(33, "conscientiousness", 1, "Like order.", "喜欢有条理、讲求秩序。"),
    _item(34, "emotional_stability", -1, "Change my mood a lot.", "情绪起伏很大。"),
    _item(35, "intellect", 1, "Am quick to understand things.", "理解事物很快。"),
    _item(
        36,
        "extraversion",
        -1,
        "Don't like to draw attention to myself.",
        "不喜欢引人注意。",
    ),
    _item(
        37,
        "agreeableness",
        1,
        "Take time out for others.",
        "愿意花时间照顾或帮助他人。",
    ),
    _item(38, "conscientiousness", -1, "Shirk my duties.", "会逃避自己的职责。"),
    _item(
        39,
        "emotional_stability",
        -1,
        "Have frequent mood swings.",
        "经常出现情绪波动。",
    ),
    _item(40, "intellect", 1, "Use difficult words.", "会使用较生僻或高深的词汇。"),
    _item(
        41,
        "extraversion",
        1,
        "Don't mind being the center of attention.",
        "不介意成为众人关注的焦点。",
    ),
    _item(42, "agreeableness", 1, "Feel others' emotions.", "能感受到他人的情绪。"),
    _item(43, "conscientiousness", 1, "Follow a schedule.", "按计划表或日程行事。"),
    _item(44, "emotional_stability", -1, "Get irritated easily.", "容易烦躁或生气。"),
    _item(45, "intellect", 1, "Spend time reflecting on things.", "会花时间反思事物。"),
    _item(
        46, "extraversion", -1, "Am quiet around strangers.", "在陌生人面前比较沉默。"
    ),
    _item(47, "agreeableness", 1, "Make people feel at ease.", "能让人感到轻松自在。"),
    _item(
        48,
        "conscientiousness",
        1,
        "Am exacting in my work.",
        "做事严谨、对自己要求高。",
    ),
    _item(49, "emotional_stability", -1, "Often feel blue.", "经常感到忧郁低落。"),
    _item(50, "intellect", 1, "Am full of ideas.", "点子很多、思维活跃。"),
)

ITEMS_BY_ID: dict[int, IpipItem] = {item.item_id: item for item in IPIP_BIG_FIVE_ITEMS}
ITEMS_BY_DOMAIN: dict[BigFiveDomain, tuple[IpipItem, ...]] = {
    domain: tuple(item for item in IPIP_BIG_FIVE_ITEMS if item.domain == domain)
    for domain in DOMAIN_ORDER
}


def scale_provenance() -> dict[str, JsonValue]:
    """Return authoritative public-domain provenance for IPIP Big-Five 50."""
    return {
        "method_id": METHOD_ID,
        "scale_id": SCALE_ID,
        "scale_name": "IPIP Big-Five Factor Markers (50-item)",
        "scale_name_zh": "IPIP 50题大五人格因子标记量表",
        "author": "Lewis R. Goldberg (1992/1999); Goldberg et al. (2006)",
        "references": [
            "Goldberg, L. R. (1992). The development of markers for the Big-Five factor structure. Psychological Assessment, 4(1), 26-42.",
            "Goldberg, L. R. (1999). A broad-bandwidth, public domain, personality inventory measuring the lower-level facets of several five-factor models. Personality Psychology in Europe, 7, 7-28.",
            "Goldberg, L. R., Johnson, J. A., Eber, H. W., Hogan, R., Ashton, M. C., Cloninger, C. R., & Gough, H. G. (2006). The international personality item pool and the future of public-domain personality measures. Journal of Research in Personality, 40(1), 84-96.",
        ],
        "license": "Public Domain",
        "scale_url": "https://ipip.ori.org/new_ipip-50-item-scale.htm",
        "scoring_url": "https://ipip.ori.org/newBigFive5broadKey.htm",
        "domains": {
            domain: {
                "factor": DOMAIN_METADATA[domain][0],
                "name": DOMAIN_METADATA[domain][1],
                "label_zh": DOMAIN_METADATA[domain][2],
            }
            for domain in DOMAIN_ORDER
        },
        "response_scale": dict(RESPONSE_ANCHORS),
        "reverse_scoring_rule": "6 - raw_score for keying=-1",
        "missing_item_policy": "prorate_domain_mean_if_answered_ge_8_else_insufficient_items",
        "min_answered_per_domain": MIN_ANSWERED_PER_DOMAIN,
        "items_per_domain": ITEMS_PER_DOMAIN,
        "total_items": TOTAL_ITEMS,
    }


def list_ipip_big_five_items(
    domain: BigFiveDomain | None = None,
) -> dict[str, JsonValue]:
    """Return the 50-item IPIP Big-Five questionnaire (or one domain subset)."""
    selected = ITEMS_BY_DOMAIN[domain] if domain is not None else IPIP_BIG_FIVE_ITEMS
    items: list[JsonValue] = [
        {
            "item_id": item.item_id,
            "domain": item.domain,
            "keying": item.keying,
            "text": item.text,
            "gloss_zh": item.gloss_zh,
        }
        for item in selected
    ]
    return {
        "mode": "list_items",
        "scale_id": SCALE_ID,
        **({"domain_filter": domain} if domain is not None else {}),
        "item_count": len(items),
        "items": items,
        "provenance": scale_provenance(),
    }


def score_ipip_big_five(
    answers: Mapping[int, int],
) -> dict[str, JsonValue]:
    """Deterministically score validated 1..5 item responses for IPIP Big-Five 50."""
    for item_id, raw_score in answers.items():
        if isinstance(item_id, bool) or item_id not in ITEMS_BY_ID:
            raise ValueError(f"无效题号：{item_id}（必须为 1–50 整数）")
        if (
            isinstance(raw_score, bool)
            or not isinstance(raw_score, int)
            or not (1 <= raw_score <= 5)
        ):
            raise ValueError(f"第 {item_id} 题作答无效：{raw_score}（必须为 1–5 整数）")

    breakdown: list[JsonValue] = []
    domain_raw_sums: dict[BigFiveDomain, int] = {d: 0 for d in DOMAIN_ORDER}
    domain_answered_counts: dict[BigFiveDomain, int] = {d: 0 for d in DOMAIN_ORDER}
    domain_missing_ids: dict[BigFiveDomain, list[int]] = {d: [] for d in DOMAIN_ORDER}

    for item in IPIP_BIG_FIVE_ITEMS:
        submitted_score = answers.get(item.item_id)
        if submitted_score is None:
            domain_missing_ids[item.domain].append(item.item_id)
            breakdown.append(
                {
                    "item_id": item.item_id,
                    "domain": item.domain,
                    "keying": item.keying,
                    "raw_score": None,
                    "scored_value": None,
                    "status": "missing",
                }
            )
            continue
        scored_value = submitted_score if item.keying == 1 else 6 - submitted_score
        domain_raw_sums[item.domain] += scored_value
        domain_answered_counts[item.domain] += 1
        breakdown.append(
            {
                "item_id": item.item_id,
                "domain": item.domain,
                "keying": item.keying,
                "raw_score": submitted_score,
                "scored_value": scored_value,
                "status": "answered",
            }
        )

    domains_payload: dict[str, dict[str, JsonValue]] = {}
    insufficient_domains = 0
    for domain in DOMAIN_ORDER:
        factor, _name_en, label_zh = DOMAIN_METADATA[domain]
        answered = domain_answered_counts[domain]
        missing_ids: list[JsonValue] = list(domain_missing_ids[domain])
        missing = len(missing_ids)
        raw_sum = domain_raw_sums[domain]
        if answered == ITEMS_PER_DOMAIN:
            status: DomainStatus = "complete"
            mean: float | None = float(round(raw_sum / answered, 4))
            prorated_sum: float | None = float(raw_sum)
            pomp_score: float | None = float(
                round((raw_sum - answered) * 25.0 / answered, 2)
            )
        elif answered >= MIN_ANSWERED_PER_DOMAIN:
            status = "prorated"
            mean = float(round(raw_sum / answered, 4))
            prorated_sum = float(round(raw_sum * ITEMS_PER_DOMAIN / answered, 4))
            pomp_score = float(round((raw_sum - answered) * 25.0 / answered, 2))
        else:
            status = "insufficient_items"
            mean = None
            prorated_sum = None
            pomp_score = None
            insufficient_domains += 1
        domains_payload[domain] = {
            "domain": domain,
            "domain_label_zh": label_zh,
            "factor": factor,
            "status": status,
            "answered_count": answered,
            "missing_count": missing,
            "total_items": ITEMS_PER_DOMAIN,
            "missing_item_ids": missing_ids,
            "raw_sum": raw_sum,
            "prorated_sum": prorated_sum,
            "mean": mean,
            "pomp_score": pomp_score,
        }

    es = domains_payload["emotional_stability"]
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

    answered_raw = [
        answers[item.item_id] for item in IPIP_BIG_FIVE_ITEMS if item.item_id in answers
    ]
    n_answered = len(answered_raw)
    response_validity: dict[str, JsonValue] = {
        "straight_lining": n_answered >= 2 and len(set(answered_raw)) == 1,
        "extreme_response_rate": (
            round(sum(1 for val in answered_raw if val in (1, 5)) / n_answered, 4)
            if n_answered > 0
            else None
        ),
        "acquiescence_mean": (
            round(sum(answered_raw) / n_answered, 4) if n_answered > 0 else None
        ),
        "answered_count": n_answered,
    }

    total_answered = sum(domain_answered_counts.values())
    total_missing = TOTAL_ITEMS - total_answered
    if total_answered == TOTAL_ITEMS:
        overall_status: ScaleStatus = "complete"
    elif insufficient_domains == len(DOMAIN_ORDER):
        overall_status = "insufficient_items"
    else:
        overall_status = "partial"

    result: dict[str, JsonValue] = {
        "mode": "score",
        "scale_id": SCALE_ID,
        "status": overall_status,
        "answered_count": total_answered,
        "missing_count": total_missing,
        "total_items": TOTAL_ITEMS,
        "norms_available": False,
        "domains": dict(domains_payload),
        "neuroticism_mirror": neuroticism_mirror,
        "response_validity": response_validity,
        "item_breakdown": breakdown,
        "provenance": scale_provenance(),
    }
    return result
