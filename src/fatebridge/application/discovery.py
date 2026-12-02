"""Progressive catalog discovery shared by REST, CLI, Python SDK, and MCP."""

from __future__ import annotations

import difflib
import json
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from fatebridge.application.batch import MAX_BATCH_CALLS, BatchRequest
from fatebridge.application.description import (
    describe_brief_spec,
    describe_shared_profiles,
    describe_spec,
    register_request_profiles,
    resolve_spec,
    summarize_spec,
)
from fatebridge.application.examples import batch_example_input
from fatebridge.application.tool_spec import (
    InputMode,
    Intent,
    ServiceResult,
    ToolSpec,
    Tradition,
)
from fatebridge.core.schema_cache import model_schema
from fatebridge.utils.errors import (
    ParameterError,
    unknown_tool_error,
    validation_error_result,
)

DiscoveryDetail = Literal["brief", "summary", "full"]

_CANONICAL_INTENTS: tuple[str, ...] = tuple(get_args(Intent))
_VALID_INTENTS: frozenset[str] = frozenset(_CANONICAL_INTENTS)
_CANONICAL_TRADITIONS: tuple[str, ...] = tuple(get_args(Tradition))
_VALID_TRADITIONS: frozenset[str] = frozenset(_CANONICAL_TRADITIONS)
_CANONICAL_INPUT_MODES: tuple[str, ...] = tuple(get_args(InputMode))
_VALID_INPUT_MODES: frozenset[str] = frozenset(_CANONICAL_INPUT_MODES)

_QUERY_SPLIT_RE = re.compile(r"[\s,，、;；/+]+")
_UNKNOWN_BIRTH_TIME_RE = re.compile(
    r"(?:不知道|未知|不知|忘了|忘记|不记得|没有|没记|无|缺)(?:出生)?(?:时辰|时间|时刻|生时)"
    r"|(?:unknown|without|no)[\s_]+(?:birth[\s_]*time|birth[\s_]*hour)",
    re.IGNORECASE,
)
_HORIZON_TIME_TERMS: frozenset[str] = frozenset(
    {
        "未来",
        "半年",
        "未来半年",
        "几个月",
        "个月",
        "季度",
        "今年",
        "明年",
        "近期",
    }
)


@dataclass(frozen=True, slots=True)
class _TopicExpansion:
    """Declarative mapping from natural query terms to target tools, traditions, and intents."""

    terms: frozenset[str]
    tools: frozenset[str] = frozenset()
    traditions: frozenset[str] = frozenset()
    intents: frozenset[str] = frozenset()


_TOPIC_QUERY_EXPANSIONS: tuple[_TopicExpansion, ...] = (
    _TopicExpansion(
        terms=frozenset(
            {
                "事业",
                "工作",
                "职业",
                "职场",
                "升职",
                "跳槽",
                "创业",
                "仕途",
                "官禄",
                "就业",
                "career",
                "job",
                "work",
                "profession",
                "promotion",
            }
        ),
        tools=frozenset(
            {
                "bazi_overview",
                "bazi_birth_chart",
                "bazi_timing",
                "bazi_monthly_timing",
                "ziwei_birth_chart",
                "ziwei_timing",
                "astrology_chart",
                "western_timing",
                "astrocartography",
                "vedic_chart",
                "vimshottari_dasha",
                "guolao_chart",
                "human_design",
                "qimen",
                "liuyao",
                "liuren_chart",
                "jinkou",
                "canping",
                "heluo",
                "mayan_calendar",
                "numerology",
                "ipip_big_five",
                "jungian_type",
                "enneagram",
            }
        ),
        intents=frozenset({"natal", "timing"}),
    ),
    _TopicExpansion(
        terms=frozenset(
            {
                "感情",
                "恋爱",
                "婚姻",
                "桃花",
                "脱单",
                "伴侣",
                "复合",
                "配对",
                "合婚",
                "关系",
                "情感",
                "love",
                "marriage",
                "relationship",
                "romance",
                "partner",
                "synastry",
            }
        ),
        tools=frozenset(
            {
                "bazi_compatibility",
                "sukuyo_compatibility",
                "relationship_chart",
                "human_design",
                "mayan_calendar",
                "numerology",
                "romantic_competence",
                "bazi_overview",
                "bazi_birth_chart",
                "bazi_timing",
                "ziwei_birth_chart",
                "ziwei_timing",
                "astrology_chart",
                "western_timing",
                "vedic_chart",
                "guolao_chart",
                "liuyao",
                "meihua_time_cast",
                "qimen",
                "liuren_chart",
            }
        ),
        intents=frozenset({"compatibility"}),
    ),
    _TopicExpansion(
        terms=frozenset(
            {
                "财运",
                "财富",
                "投资",
                "理财",
                "发财",
                "赚钱",
                "收入",
                "生意",
                "wealth",
                "money",
                "finance",
            }
        ),
        tools=frozenset(
            {
                "bazi_overview",
                "bazi_birth_chart",
                "bazi_timing",
                "bazi_monthly_timing",
                "ziwei_birth_chart",
                "ziwei_timing",
                "astrology_chart",
                "western_timing",
                "vedic_chart",
                "vimshottari_dasha",
                "guolao_chart",
                "fengshui_assess",
                "fengshui_annual_stars",
                "fengshui_xuankong_house_chart",
                "qimen",
                "liuyao",
                "meihua_time_cast",
                "liuren_chart",
                "jinkou",
                "heluo",
                "numerology",
            }
        ),
        intents=frozenset({"natal", "timing"}),
    ),
    _TopicExpansion(
        terms=frozenset(
            {
                "运势",
                "运程",
                "时运",
                "趋势",
                "今年",
                "明年",
                "近期",
                "未来",
                "半年",
                "个月",
                "季度",
                "fortune",
                "forecast",
                "luck",
            }
        ),
        tools=frozenset(
            {
                "bazi_timing",
                "bazi_monthly_timing",
                "ziwei_timing",
                "western_timing",
                "vimshottari_dasha",
                "guolao_chart",
                "human_design",
                "liuren_yearly_timing",
                "taiyi",
                "heluo",
                "canping",
                "fengshui_annual_stars",
                "fengshui_monthly_stars",
                "mayan_calendar",
                "numerology",
                "transit_chart",
                "solar_return",
            }
        ),
        intents=frozenset({"timing"}),
    ),
    _TopicExpansion(
        terms=frozenset({"健康", "身体", "养生", "疾厄", "health"}),
        tools=frozenset(
            {
                "bazi_overview",
                "bazi_birth_chart",
                "bazi_timing",
                "bazi_monthly_timing",
                "ziwei_birth_chart",
                "astrology_chart",
                "vedic_chart",
                "guolao_chart",
                "human_design",
                "fengshui_assess",
                "fengshui_bazhai",
                "fengshui_jinsuo",
                "liuyao",
                "liuren_chart",
                "qimen",
                "ipip_big_five",
            }
        ),
        intents=frozenset({"natal"}),
    ),
    _TopicExpansion(
        terms=frozenset(
            {
                "学业",
                "考试",
                "升学",
                "考研",
                "留学",
                "study",
                "exam",
                "education",
            }
        ),
        tools=frozenset(
            {
                "bazi_overview",
                "bazi_birth_chart",
                "bazi_timing",
                "bazi_monthly_timing",
                "ziwei_birth_chart",
                "ziwei_timing",
                "astrology_chart",
                "vedic_chart",
                "qimen",
                "liuyao",
                "meihua_time_cast",
                "liuren_chart",
                "jinkou",
                "fengshui_assess",
                "fengshui_annual_stars",
                "jungian_type",
            }
        ),
        intents=frozenset({"event_divination", "timing"}),
    ),
    _TopicExpansion(
        terms=frozenset(
            {
                "择日",
                "择吉",
                "选日子",
                "黄道吉日",
                "搬家",
                "开业",
                "出行",
                "election",
                "auspicious",
            }
        ),
        tools=frozenset(
            {
                "election_chart",
                "qimen",
                "suzhan",
                "liuren_chart",
                "meihua_time_cast",
                "jinkou",
                "fengshui_annual_stars",
                "fengshui_monthly_stars",
                "lunar_calendar_time",
                "solar_terms_for_year",
            }
        ),
        intents=frozenset({"event_divination"}),
    ),
    _TopicExpansion(
        terms=frozenset(
            {
                "风水",
                "户型",
                "买房",
                "租房",
                "装修",
                "方位",
                "朝向",
                "家居",
                "fengshui",
                "house",
                "home",
                "direction",
            }
        ),
        tools=frozenset(
            {
                "fengshui_assess",
                "fengshui_directions",
                "fengshui_minggua",
                "fengshui_bazhai",
                "fengshui_jinsuo",
                "fengshui_annual_stars",
                "fengshui_monthly_stars",
                "fengshui_xuankong_house_chart",
                "qimen",
                "astrocartography",
            }
        ),
        intents=frozenset({"spatial"}),
    ),
    _TopicExpansion(
        terms=frozenset(
            {
                "性格",
                "心理",
                "自我探索",
                "测评",
                "问卷",
                "天赋",
                "personality",
                "psychology",
            }
        ),
        tools=frozenset(
            {
                "ipip_big_five",
                "jungian_type",
                "enneagram",
                "romantic_competence",
                "human_design",
                "bazi_overview",
                "ziwei_birth_chart",
                "astrology_chart",
                "vedic_chart",
                "mayan_calendar",
                "numerology",
            }
        ),
        traditions=frozenset({"psychometrics"}),
        intents=frozenset({"natal"}),
    ),
    _TopicExpansion(
        terms=frozenset(
            {
                "占卜",
                "问事",
                "决策",
                "找东西",
                "失物",
                "诉讼",
                "divination",
                "oracle",
                "decision",
            }
        ),
        tools=frozenset(
            {
                "liuyao",
                "meihua_time_cast",
                "meihua_cast",
                "four_gua_combination",
                "qimen",
                "liuren_chart",
                "jinkou",
                "taiyi",
                "sanshi_combined_chart",
                "horary_chart",
                "astrology_dice",
                "suzhan",
            }
        ),
        intents=frozenset({"event_divination"}),
    ),
    _TopicExpansion(
        terms=frozenset({"印占", "印度占星", "吠陀", "吠陀占星", "达莎", "jyotish"}),
        traditions=frozenset({"vedic"}),
    ),
    _TopicExpansion(
        terms=frozenset({"西占", "占星", "星座", "星盘"}),
        traditions=frozenset({"western"}),
    ),
    _TopicExpansion(
        terms=frozenset({"命盘", "排盘", "本命", "出生盘"}),
        intents=frozenset({"natal"}),
    ),
)

_TRADITION_COMPUTES: dict[str, str] = {
    "bazi": "四柱干支/十神/大运流年",
    "ziwei": "十二宫/四化/运限格局",
    "western": "回归黄道星盘/合盘/推运/幸运地图/卜卦择时",
    "vedic": "恒星黄道/十六分盘(D9/D10)/Dasha分期",
    "guolao": "七政四余/赤经28宿/洞微大限",
    "human_design": "88°双时刻门线/通道/权威/合盘",
    "sukuyo": "农历27宿双向相性/日宿占(无需生时)",
    "mayan": "Dreamspell十三月亮历与古典玛雅长历法/合盘(无需生时)",
    "numerology": "西方生命灵数/倒三角密码/流年与合盘(无需生时)",
    "sanshi": "奇门/大六壬/金口诀/太乙事件与方位(无需生辰)",
    "yijing": "六爻/梅花起卦与河洛/参评象数",
    "fengshui": "罗盘/命卦/八宅/金锁/玄空/紫白飞星(无需生时)",
    "psychometrics": "大五/荣格16型/恋爱能力/九型人格量表(无需生辰)",
    "reference": "节气/农历/原典词条/离线地名查表",
}


class DiscoveryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    family: str | None = None
    intent: str | None = None
    tradition: str | None = None
    input_mode: str | None = None
    q: str | None = None
    tool: str | None = None
    tools: list[str] | None = None
    detail: DiscoveryDetail | None = None

    @field_validator("q", mode="before")
    @classmethod
    def _normalize_q(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return None
            return stripped if any(_QUERY_SPLIT_RE.split(stripped)) else None
        return value

    @field_validator("tools", mode="before")
    @classmethod
    def _parse_tools_list(cls, value: object) -> list[str] | None:
        if value is None:
            return None
        if isinstance(value, str):
            parts = [part.strip() for part in value.split(",") if part.strip()]
            if not parts:
                raise PydanticCustomError(
                    "empty_tools", "tools 至少包含一个工具名", {"path": "tools"}
                )
            return parts
        if isinstance(value, (list, tuple)):
            parts = [str(item).strip() for item in value if str(item).strip()]
            if not parts:
                raise PydanticCustomError(
                    "empty_tools", "tools 至少包含一个工具名", {"path": "tools"}
                )
            return parts
        raise ValueError("tools 须为工具名列表或逗号分隔字符串")

    @model_validator(mode="after")
    def _exclusive_tool_and_tools(self) -> DiscoveryQuery:
        if self.tool is not None and self.tools is not None:
            raise PydanticCustomError(
                "conflicting_tool_filters",
                "tool 与 tools 不能同时指定",
                {"path": "tools"},
            )
        return self


def _parse_csv_facet(
    raw: str,
    *,
    allowed: set[str] | frozenset[str],
    ordered_allowed: list[str],
    path: str,
    code: str,
    message: str,
) -> list[str]:
    values = [part.strip() for part in raw.split(",")]
    if any(not item or item not in allowed for item in values):
        raise ParameterError(
            message,
            [
                {
                    "path": path,
                    "code": code,
                    "constraints": {"allowed": ordered_allowed},
                }
            ],
        )
    return values


def _term_matches_token(term: str, tok: str) -> bool:
    if tok == term:
        return True
    if len(tok) < 2 or len(term) < 2:
        return False
    # Allow compound Chinese phrase matching (e.g. "事业运势", "八字看事业")
    # while keeping ASCII matches boundary-aware so "work" does not match "framework".
    if term.isascii():
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", tok))
    return term in tok


def _matched_topic_expansions(tokens: list[str]) -> list[int]:
    triggered: list[int] = []
    for tok in tokens:
        if len(tok) < 2 or _UNKNOWN_BIRTH_TIME_RE.search(tok):
            continue
        for idx, expansion in enumerate(_TOPIC_QUERY_EXPANSIONS):
            if any(_term_matches_token(term, tok) for term in expansion.terms):
                if idx not in triggered:
                    triggered.append(idx)
    return triggered


def _score_spec_for_tokens(
    spec: ToolSpec,
    tokens: list[str],
    triggered_expansions: list[int],
) -> tuple[int, int, int, int]:
    """Score one tool against deduplicated query tokens across weighted tiers."""
    spec_name_cf = spec.name.casefold()
    normalized_keywords = tuple(
        dict.fromkeys(kw.casefold() for kw in spec.keywords if kw)
    )
    tier_a = " ".join(
        (
            spec.name,
            spec.operation_label_zh,
            spec.tradition or "",
            " ".join(spec.intent),
            " ".join(spec.input_modes),
            " ".join(spec.keywords),
        )
    ).casefold()
    tier_b = " ".join((spec.summary, spec.family)).casefold()
    tier_c = " ".join(
        f"{view_name} {view.purpose}" for view_name, view in spec.omit_views.items()
    ).casefold()

    score = 0
    matched_tokens = 0
    matched_expansions: set[int] = set()
    matched_tool_expansions: set[int] = set()
    for tok in tokens:
        tok_score = 0
        scoring_tok = tok
        if _UNKNOWN_BIRTH_TIME_RE.search(tok):
            if "birth_date_only" in spec.input_modes:
                tok_score += 12
                if any(
                    marker in tier_a or marker in tier_b
                    for marker in ("无需生时", "三柱", "不知时辰", "未知时辰")
                ):
                    tok_score += 4
            else:
                scoring_tok = _UNKNOWN_BIRTH_TIME_RE.sub("", tok).strip()
                if not scoring_tok:
                    continue

        if scoring_tok == spec_name_cf or scoring_tok in normalized_keywords:
            tok_score += 12
        elif scoring_tok in tier_a:
            tok_score += 6
        elif scoring_tok in tier_b:
            tok_score += 3
        elif scoring_tok in tier_c:
            tok_score += 1
        if len(scoring_tok) >= 2:
            for exp_idx in triggered_expansions:
                expansion = _TOPIC_QUERY_EXPANSIONS[exp_idx]
                if not any(
                    _term_matches_token(term, scoring_tok) for term in expansion.terms
                ):
                    continue
                if spec.name in expansion.tools or (
                    spec.tradition is not None
                    and spec.tradition in expansion.traditions
                ):
                    tok_score += 4
                    matched_expansions.add(exp_idx)
                    matched_tool_expansions.add(exp_idx)
                elif (
                    not expansion.tools
                    and not expansion.traditions
                    and any(
                        intent_name in expansion.intents for intent_name in spec.intent
                    )
                ):
                    tok_score += 2
                    matched_expansions.add(exp_idx)
        if len(scoring_tok) >= 3:
            reverse_hits = sum(
                1 for kw in normalized_keywords if len(kw) >= 2 and kw in scoring_tok
            )
            tok_score += 5 * reverse_hits
        if tok_score > 0:
            score += tok_score
            matched_tokens += 1
    return (
        matched_tokens,
        len(matched_expansions),
        len(matched_tool_expansions),
        score,
    )


def _filter_and_rank_by_query(specs: list[ToolSpec], q: str) -> list[ToolSpec]:
    tokens = list(
        dict.fromkeys(
            tok for part in _QUERY_SPLIT_RE.split(q.strip()) if (tok := part.casefold())
        )
    )
    if not tokens:
        return specs

    triggered_expansions = _matched_topic_expansions(tokens)
    has_horizon_term = any(
        any(term in tok for term in _HORIZON_TIME_TERMS) for tok in tokens
    )

    scored: list[tuple[ToolSpec, int, int, int, int]] = []
    for spec in specs:
        matched_tokens, exp_hits, tool_exp_hits, score = _score_spec_for_tokens(
            spec, tokens, triggered_expansions
        )
        if score > 0:
            scored.append((spec, matched_tokens, exp_hits, tool_exp_hits, score))

    full_matches = [item for item in scored if item[1] == len(tokens)]
    candidates = full_matches if full_matches else scored
    if len(triggered_expansions) >= 2 and has_horizon_term:
        intersection = [
            item for item in candidates if item[2] == len(triggered_expansions)
        ]
        if intersection:
            candidates = intersection
    candidates.sort(
        key=lambda item: (
            -item[1],
            -item[2],
            -item[3],
            -item[4],
            item[0].tradition or "",
            item[0].name,
        )
    )
    return [item[0] for item in candidates]


def _build_input_mode_counts(pool: list[ToolSpec]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for spec in pool:
        for mode in set(spec.input_modes):
            counts[mode] += 1
    return dict(sorted(counts.items()))


def _build_tradition_profiles(pool: list[ToolSpec]) -> dict[str, str]:
    tradition_modes: dict[str, set[str]] = defaultdict(set)
    for spec in pool:
        if spec.tradition:
            tradition_modes[spec.tradition].update(spec.input_modes)
    profiles: dict[str, str] = {}
    for trad in sorted(tradition_modes):
        desc = _TRADITION_COMPUTES.get(trad, trad)
        modes = sorted(tradition_modes[trad])
        profiles[trad] = f"{desc} [{','.join(modes)}]" if modes else desc
    return profiles


def _build_by_intent_index(specs: list[ToolSpec]) -> dict[str, dict[str, list[str]]]:
    """Group tools into a 2D index: intent -> tradition -> [tool_names]."""
    grouped: dict[str, dict[str, list[str]]] = {}
    for spec in specs:
        trad = spec.tradition or "other"
        for intent_name in spec.intent:
            grouped.setdefault(intent_name, {}).setdefault(trad, []).append(spec.name)

    ordered: dict[str, dict[str, list[str]]] = {}
    for canonical_intent in _CANONICAL_INTENTS:
        trads = grouped.get(canonical_intent)
        if trads:
            ordered[canonical_intent] = dict(sorted(trads.items()))
    for extra_intent in sorted(grouped):
        if extra_intent not in ordered:
            ordered[extra_intent] = dict(sorted(grouped[extra_intent].items()))
    return ordered


def _factor_shared_input_properties(
    records: list[ServiceResult],
) -> tuple[list[ServiceResult], dict[str, object]]:
    """Hoist identical input_schema properties shared by >=2 tools when hoisting saves bytes."""
    if len(records) < 2:
        return records, {}

    counts: dict[str, Counter[str]] = defaultdict(Counter)
    schemas_by_key: dict[tuple[str, str], dict[str, object]] = {}

    for rec in records:
        schema = rec.get("input_schema")
        if not isinstance(schema, dict):
            continue
        props = schema.get("properties")
        if not isinstance(props, dict):
            continue
        for pname, pschema in props.items():
            if not isinstance(pname, str) or not isinstance(pschema, dict):
                continue
            canonical = json.dumps(
                pschema, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            # Never hoist properties containing local $ref to avoid dangling $defs links.
            if '"$ref"' in canonical:
                continue
            counts[pname][canonical] += 1
            schemas_by_key[(pname, canonical)] = pschema

    shared: dict[str, object] = {}
    chosen_key: dict[str, str] = {}
    for pname, counter in sorted(counts.items()):
        top_key, top_count = counter.most_common(1)[0]
        if top_count < 2:
            continue
        prop_bytes = len(top_key.encode("utf-8"))
        ref_bytes = len(
            json.dumps(
                {"$ref": f"#/shared_input_properties/{pname}"},
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        )
        # Strictly hoist only when net wire bytes decrease.
        if (top_count - 1) * prop_bytes > top_count * ref_bytes + len(pname) + 4:
            shared[pname] = schemas_by_key[(pname, top_key)]
            chosen_key[pname] = top_key

    if not shared:
        return records, {}

    factored: list[ServiceResult] = []
    for rec in records:
        copied = dict(rec)
        schema = copied.get("input_schema")
        if isinstance(schema, dict) and isinstance(schema.get("properties"), dict):
            new_props: dict[str, object] = {}
            for pname, pschema in schema["properties"].items():
                if pname in chosen_key and isinstance(pschema, dict):
                    canonical = json.dumps(
                        pschema,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                    if canonical == chosen_key[pname]:
                        new_props[pname] = {
                            "$ref": f"#/shared_input_properties/{pname}"
                        }
                        continue
                new_props[pname] = pschema
            copied["input_schema"] = {**schema, "properties": new_props}
        factored.append(copied)
    return factored, shared


def _factor_shared_output_shapes(
    records: list[ServiceResult],
) -> tuple[list[ServiceResult], dict[str, str]]:
    """Hoist identical output_shape strings repeated >=2 times losslessly when bytes shrink."""
    if len(records) < 2:
        return records, {}

    occ_counts: Counter[str] = Counter()
    for rec in records:
        shape = rec.get("output_shape")
        if not isinstance(shape, dict):
            continue
        for shape_val in shape.values():
            if isinstance(shape_val, str) and len(shape_val) >= 20:
                occ_counts[shape_val] += 1

    candidates = sorted(
        (
            (count * len(val.encode("utf-8")), val)
            for val, count in occ_counts.items()
            if count >= 2
        ),
        key=lambda item: (-item[0], item[1]),
    )

    shared_shapes: dict[str, str] = {}
    token_by_shape: dict[str, str] = {}
    seq = 1
    for _, val in candidates:
        token = f"#s{seq}"
        cnt = occ_counts[val]
        val_bytes = len(val.encode("utf-8"))
        tok_bytes = len(token.encode("utf-8"))
        if cnt * val_bytes > cnt * tok_bytes + tok_bytes + val_bytes + 6:
            shared_shapes[token] = val
            token_by_shape[val] = token
            seq += 1

    if not shared_shapes:
        return records, {}

    factored: list[ServiceResult] = []
    for rec in records:
        copied = dict(rec)
        shape = copied.get("output_shape")
        if isinstance(shape, dict):
            copied["output_shape"] = {
                k: token_by_shape.get(v, v) if isinstance(v, str) else v
                for k, v in shape.items()
            }
        factored.append(copied)
    return factored, shared_shapes


def _collect_shared_profiles(records: list[ServiceResult]) -> dict[str, str]:
    used_profiles: list[str] = []
    for rec in records:
        inp = rec.get("input")
        if isinstance(inp, dict):
            profs = inp.get("input_profiles")
            if isinstance(profs, list):
                used_profiles.extend(p for p in profs if isinstance(p, str))
    return describe_shared_profiles(used_profiles)


def _factor_shared_input_models(
    records: list[ServiceResult],
) -> tuple[list[ServiceResult], dict[str, str]]:
    """Hoist consistent nested input_models definitions to top-level shared_input_models."""
    if len(records) < 2:
        return records, {}
    definitions_by_name: dict[str, set[str]] = defaultdict(set)
    first_def: dict[str, str] = {}
    for rec in records:
        models = rec.get("input_models")
        if not isinstance(models, dict):
            continue
        for model_name, sig in models.items():
            if isinstance(model_name, str) and isinstance(sig, str):
                definitions_by_name[model_name].add(sig)
                first_def.setdefault(model_name, sig)

    hoisted: dict[str, str] = {
        name: first_def[name]
        for name, sigs in definitions_by_name.items()
        if len(sigs) == 1
    }
    if not hoisted:
        return records, {}

    factored: list[ServiceResult] = []
    for rec in records:
        copied = dict(rec)
        models = copied.get("input_models")
        if isinstance(models, dict):
            remaining = {k: v for k, v in models.items() if k not in hoisted}
            if remaining:
                copied["input_models"] = remaining
            else:
                copied.pop("input_models", None)
        factored.append(copied)
    return factored, hoisted


def select_mcp_specs(
    specs: list[ToolSpec],
    *,
    family: str | None = None,
) -> list[ToolSpec]:
    """Select an explicit MCP loading profile without changing domain contracts."""
    return select_specs(specs, family=family)


def select_specs(
    specs: list[ToolSpec],
    *,
    family: str | None = None,
    intent: str | None = None,
    tradition: str | None = None,
    input_mode: str | None = None,
    q: str | None = None,
    tool: str | None = None,
    tools: list[str] | None = None,
    allowed_names: set[str] | None = None,
) -> list[ToolSpec]:
    """Filter declarations before materializing any expensive schemas."""
    selected = specs
    if allowed_names is not None:
        selected = [spec for spec in selected if spec.name in allowed_names]
    if family is not None:
        known_families = {spec.family for spec in specs}
        families = _parse_csv_facet(
            family,
            allowed=known_families,
            ordered_allowed=sorted(known_families),
            path="family",
            code="unknown_family",
            message="工具分类无效",
        )
        selected = [spec for spec in selected if spec.family in families]
    if intent is not None:
        intents = _parse_csv_facet(
            intent,
            allowed=_VALID_INTENTS,
            ordered_allowed=list(_CANONICAL_INTENTS),
            path="intent",
            code="unknown_intent",
            message="工具意图分类无效",
        )
        intent_set = set(intents)
        selected = [spec for spec in selected if intent_set.intersection(spec.intent)]
    if tradition is not None:
        traditions = _parse_csv_facet(
            tradition,
            allowed=_VALID_TRADITIONS,
            ordered_allowed=list(_CANONICAL_TRADITIONS),
            path="tradition",
            code="unknown_tradition",
            message="工具体系分类无效",
        )
        tradition_set = set(traditions)
        selected = [spec for spec in selected if spec.tradition in tradition_set]
    if input_mode is not None:
        input_modes = _parse_csv_facet(
            input_mode,
            allowed=_VALID_INPUT_MODES,
            ordered_allowed=list(_CANONICAL_INPUT_MODES),
            path="input_mode",
            code="unknown_input_mode",
            message="工具输入形态分类无效",
        )
        input_mode_set = set(input_modes)
        selected = [
            spec for spec in selected if input_mode_set.intersection(spec.input_modes)
        ]
    if tool is not None:
        resolved = resolve_spec(selected, tool)
        if resolved is None:
            raise unknown_tool_error(tool, (spec.name for spec in selected))
        selected = [resolved]
    elif tools is not None:
        by_name = {spec.name: spec for spec in selected}
        candidates = sorted(by_name)
        ordered: list[ToolSpec] = []
        seen: set[str] = set()
        for name in tools:
            resolved = by_name.get(name)
            if resolved is None:
                raise unknown_tool_error(name, candidates, path="tools")
            if name not in seen:
                ordered.append(resolved)
                seen.add(name)
        selected = ordered
    if q:
        selected = _filter_and_rank_by_query(selected, q)
    return selected


def _build_tool_list_envelope(
    records: list[ServiceResult],
    *,
    effective_detail: DiscoveryDetail,
    unmatched: list[dict[str, object]] | None = None,
    prefix: ServiceResult | None = None,
) -> ServiceResult:
    """Factor shared brief/full blocks and assemble the unified tools[] envelope."""
    shared_props: dict[str, object] = {}
    if len(records) >= 2 and effective_detail == "full":
        records, shared_props = _factor_shared_input_properties(records)

    shared_profiles: dict[str, str] = {}
    shared_input_models: dict[str, str] = {}
    shared_output_shapes: dict[str, str] = {}
    if effective_detail == "brief":
        shared_profiles = _collect_shared_profiles(records)
        records, shared_input_models = _factor_shared_input_models(records)
        records, shared_output_shapes = _factor_shared_output_shapes(records)

    result: ServiceResult = {
        **(prefix or {}),
        "matched_count": len(records),
        "detail": effective_detail,
        "tools": records,
    }
    if shared_profiles:
        result["shared_profiles"] = shared_profiles
    if shared_input_models:
        result["shared_input_models"] = shared_input_models
    if shared_output_shapes:
        result["shared_output_shapes"] = shared_output_shapes
    if shared_props:
        result["shared_input_properties"] = shared_props
    if unmatched:
        result["unknown_tools"] = unmatched
    return result


def _resolve_requested_tools(
    specs: list[ToolSpec],
    *,
    query: DiscoveryQuery,
    effective_detail: DiscoveryDetail,
    describe: Callable[[ToolSpec], ServiceResult],
    pool: list[ToolSpec],
    allowed_names: set[str] | None,
) -> ServiceResult:
    """Resolve tool/tools requests against facet filters with partial-match tolerance."""
    facet_pool = select_specs(
        specs,
        family=query.family,
        intent=query.intent,
        tradition=query.tradition,
        input_mode=query.input_mode,
        q=query.q,
        allowed_names=allowed_names,
    )
    requested_names = list(
        dict.fromkeys([query.tool] if query.tool is not None else (query.tools or []))
    )
    full_by_name = {spec.name: spec for spec in pool}
    filtered_by_name = {spec.name: spec for spec in facet_pool}
    batch_allowed = (
        query.family is None
        and query.intent is None
        and query.tradition is None
        and query.input_mode is None
        and query.q is None
    )
    suggestion_candidates = sorted(
        set(filtered_by_name) | ({"batch"} if batch_allowed else set())
    )

    if effective_detail == "brief":
        register_request_profiles(
            filtered_by_name[name]
            for name in requested_names
            if name in filtered_by_name
        )

    records: list[ServiceResult] = []
    unmatched: list[dict[str, object]] = []
    for name in requested_names:
        if name == "batch" and batch_allowed:
            batch_rec = describe_batch_interface(detail=effective_detail)
            batch_rec.pop("detail", None)
            records.append(batch_rec)
        elif name in filtered_by_name:
            records.append(describe(filtered_by_name[name]))
        elif name == "batch" or name in full_by_name:
            unmatched.append({"tool": name, "code": "filtered_out"})
        else:
            miss_entry: dict[str, object] = {
                "tool": name,
                "code": "unknown_tool",
            }
            suggestions = difflib.get_close_matches(
                name, suggestion_candidates, n=5, cutoff=0.4
            )
            if suggestions:
                miss_entry["suggestions"] = suggestions
            unmatched.append(miss_entry)

    if not records:
        issue_path = "tool" if query.tool is not None else "tools"
        issues: list[dict[str, object]] = []
        for miss in unmatched:
            miss_name = str(miss["tool"])
            miss_code = str(miss["code"])
            issue: dict[str, object] = {
                "path": issue_path,
                "code": miss_code,
                "message": (
                    f"工具不符合筛选条件: {miss_name}"
                    if miss_code == "filtered_out"
                    else f"未知工具: {miss_name}"
                ),
            }
            if "suggestions" in miss:
                issue["constraints"] = {"suggestions": miss["suggestions"]}
            issues.append(issue)
        err_msg = (
            str(issues[0]["message"])
            if len(unmatched) == 1
            else "未找到匹配的工具: "
            + ", ".join(str(item["tool"]) for item in unmatched)
        )
        raise ParameterError(
            err_msg,
            issues,
            status_code=404,
            error_code="unknown_tool",
        )

    return _build_tool_list_envelope(
        records,
        effective_detail=effective_detail,
        unmatched=unmatched,
    )


def discover_specs(
    specs: list[ToolSpec],
    *,
    family: str | None = None,
    intent: str | None = None,
    tradition: str | None = None,
    input_mode: str | None = None,
    q: str | None = None,
    tool: str | None = None,
    tools: list[str] | str | None = None,
    detail: str | None = None,
    allowed_names: set[str] | None = None,
) -> ServiceResult:
    try:
        query = DiscoveryQuery.model_validate(
            dict(
                family=family,
                intent=intent,
                tradition=tradition,
                input_mode=input_mode,
                q=q,
                tool=tool,
                tools=tools,
                detail=detail,
            )
        )
    except ValidationError as exc:
        failure = validation_error_result(exc, root_model=DiscoveryQuery)
        raise ParameterError(failure["error"], failure["issues"]) from None

    effective_detail: DiscoveryDetail = (
        query.detail
        if query.detail is not None
        else (
            "brief"
            if (query.tool is not None or query.tools is not None)
            else "summary"
        )
    )

    has_filter = any(
        value is not None
        for value in (
            query.tool,
            query.tools,
            query.family,
            query.intent,
            query.tradition,
            query.input_mode,
            query.q,
        )
    )
    if effective_detail in {"full", "brief"} and not has_filter:
        code = (
            "filter_required_for_full_detail"
            if effective_detail == "full"
            else "filter_required_for_brief_detail"
        )
        raise ParameterError(
            f"detail={effective_detail} 需配合 tool、tools、family、intent、tradition、input_mode 或 q 过滤，避免全量输出超出上下文预算",
            [
                {
                    "path": "detail",
                    "code": code,
                    "constraints": {
                        "require_one_of": [
                            "tool",
                            "tools",
                            "family",
                            "intent",
                            "tradition",
                            "input_mode",
                            "q",
                        ]
                    },
                }
            ],
        )

    pool = (
        [spec for spec in specs if spec.name in allowed_names]
        if allowed_names is not None
        else specs
    )
    describe: Callable[[ToolSpec], ServiceResult]
    if effective_detail == "full":
        describe = describe_spec
    elif effective_detail == "brief":
        describe = describe_brief_spec
    else:
        describe = summarize_spec

    if query.tool is not None or query.tools is not None:
        return _resolve_requested_tools(
            specs,
            query=query,
            effective_detail=effective_detail,
            describe=describe,
            pool=pool,
            allowed_names=allowed_names,
        )

    selected = select_specs(
        specs,
        **query.model_dump(exclude={"detail", "tool", "tools"}),
        allowed_names=allowed_names,
    )

    families = dict(sorted(Counter(spec.family for spec in pool).items()))
    traditions = dict(
        sorted(Counter(spec.tradition for spec in pool if spec.tradition).items())
    )
    counts = {
        "rest": sum(bool(spec.rest_path) for spec in pool),
        "mcp": len(pool),
        "total": len(pool),
    }
    if effective_detail == "summary" and not has_filter:
        return {
            "counts": counts,
            "families": families,
            "traditions": traditions,
            "input_modes": _build_input_mode_counts(pool),
            "tradition_profiles": _build_tradition_profiles(pool),
            "matched_count": len(selected),
            "detail": effective_detail,
            "by_intent": _build_by_intent_index(selected),
        }

    if effective_detail == "brief":
        register_request_profiles(selected)
    records = [describe(spec) for spec in selected]
    return _build_tool_list_envelope(
        records,
        effective_detail=effective_detail,
        prefix={
            "counts": counts,
            "families": families,
            "traditions": traditions,
        },
    )


def describe_batch_interface(detail: DiscoveryDetail | None = None) -> ServiceResult:
    """Return the shared self-description contract for batch execution across CLI, REST, MCP, and Python SDK."""
    example_input = batch_example_input()
    BatchRequest.model_validate(example_input)
    base: ServiceResult = {
        "tool": "batch",
        "summary": "在单次无状态调用中对一个或多个对象（subjects）批量执行多个计算工具（calls），共享冻结时刻 as_of 并按调用隔离错误。",
        "surfaces": {
            "cli": True,
            "rest": "/api/batch",
            "mcp": True,
            "python": True,
        },
        "rest_path": "/api/batch",
        "mcp_tool": "run_batch",
        "limits": {"max_calls": MAX_BATCH_CALLS},
    }
    if detail == "brief":
        return {
            **base,
            "detail": "brief",
            "input": {
                "subjects": "dict[str, dict]",
                "context": "dict",
                "defaults": "dict",
                "calls": "list[{id?, tool*, subject?, subjects?, arguments?, include?, fields?}]",
                "as_of": "str",
                "stop_on_error": "bool=false",
            },
            "example_input": example_input,
            "cli_example": "fatebridge batch --request-file batch.json",
        }
    return {
        **base,
        **({"detail": detail} if detail is not None else {}),
        "input_schema": model_schema(BatchRequest),
        "example_input": example_input,
        "cli_example": "fatebridge batch --request-file batch.json",
    }
