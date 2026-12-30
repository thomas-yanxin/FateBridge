"""Progressive catalog discovery shared by REST, CLI, Python SDK, and MCP."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from fatebridge.application.batch_models import MAX_BATCH_CALLS
from fatebridge.application.description import (
    describe_brief_spec,
    describe_models_brief,
    describe_shared_profiles,
    describe_spec,
    resolve_spec,
    summarize_spec,
)
from fatebridge.application.domain_plugin import (
    TechnicalSynonym,
    registered_domain_cjk_phrases,
    registered_domain_synonyms,
    registered_tradition_summaries,
)
from fatebridge.application.examples import batch_example_input, example_input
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
    unknown_tool_issue,
    validation_error_result,
)

DiscoveryDetail = Literal["brief", "summary", "full"]
MAX_FULL_DISCOVERY_BYTES = 120_000

_CANONICAL_INTENTS: tuple[str, ...] = tuple(get_args(Intent))
_VALID_INTENTS: frozenset[str] = frozenset(_CANONICAL_INTENTS)
_CANONICAL_TRADITIONS: tuple[str, ...] = tuple(get_args(Tradition))
_VALID_TRADITIONS: frozenset[str] = frozenset(_CANONICAL_TRADITIONS)
_CANONICAL_INPUT_MODES: tuple[str, ...] = tuple(get_args(InputMode))
_VALID_INPUT_MODES: frozenset[str] = frozenset(_CANONICAL_INPUT_MODES)

_QUERY_SPLIT_RE = re.compile(r"[\s,，、;；/+]+")
_MULTIWORD_PHRASES: tuple[str, ...] = (
    "birth time rectification",
    "mercury retrograde",
    "auspicious date",
    "chinese astrology",
    "vedic astrology",
    "lunar to solar",
    "solar to lunar",
    "eight mansions",
    "mayan calendar",
    "human design",
    "flying stars",
    "purple star",
    "solar terms",
    "natal chart",
    "birth chart",
    "solar return",
    "lunar return",
    "four pillars",
    "fixed stars",
    "fixed star",
    "moon phase",
    "feng shui",
    "life path",
    "big five",
    "i ching",
    "zi wei",
    "ba zi",
)
_UNKNOWN_BIRTH_TIME_RE = re.compile(
    r"(?:不知道|未知|不知|忘了|忘记|不记得|没有|没记|无|缺)(?:出生)?(?:时辰|时间|时刻|生时)"
    r"|(?:unknown|without|no)[\s_]+(?:birth[\s_]*time|birth[\s_]*hour)"
    r"|不知道几点(?:出生)?",
    re.IGNORECASE,
)
_BIRTH_DATE_ONLY_PHRASES: tuple[str, ...] = (
    "时辰未知",
    "不知生时",
    "无生时",
    "无需生时",
    "仅生日",
    "只知道生日",
    "birth_date_only",
    "unknown_hour",
    "unknown_time",
    "no_birth_time",
)
_NATURAL_SENTENCE_RE = re.compile(
    r"[?？!！。]|[吗呢吧啊了的我和你他她它谁啥么怎哪]"
    r"|(?:什么|怎么|如何|为何|为什么|适合|可以|能否|会不会|请问|帮我|告诉)"
)


@dataclass(frozen=True, slots=True)
class _ParsedQuery:
    """Normalized search query split into required input modes and scoring tokens."""

    tokens: tuple[str, ...]
    triggered_expansions: tuple[int, ...]
    required_input_modes: frozenset[str]


_BASE_INTENT_SYNONYMS: tuple[TechnicalSynonym, ...] = (
    TechnicalSynonym(
        terms=frozenset(
            {"命盘", "排盘", "本命", "出生盘", "natal chart", "birth chart"}
        ),
        intents=frozenset({"natal"}),
    ),
    TechnicalSynonym(
        terms=frozenset({"合盘", "配对", "合婚", "synastry"}),
        intents=frozenset({"compatibility"}),
    ),
    TechnicalSynonym(
        terms=frozenset(
            {"推运", "流年", "大运", "运限", "solar return", "lunar return"}
        ),
        intents=frozenset({"timing"}),
    ),
    TechnicalSynonym(
        terms=frozenset({"择日", "择吉", "auspicious date"}),
        intents=frozenset({"event_divination", "reference"}),
    ),
    TechnicalSynonym(
        terms=frozenset({"占卜", "起卦", "问卦", "择时", "divination"}),
        intents=frozenset({"event_divination"}),
    ),
    TechnicalSynonym(
        terms=frozenset(
            {
                "未知时辰",
                "时辰未知",
                "不知时辰",
                "不知生时",
                "无生时",
                "无需生时",
                "不知道出生时间",
                "不知道几点",
                "三柱",
                "仅生日",
                "只知道生日",
                "birth_date_only",
                "unknown_hour",
                "unknown_time",
                "no_birth_time",
            }
        ),
        input_modes=frozenset({"birth_date_only"}),
    ),
)


@lru_cache(maxsize=4)
def _compiled_discovery_lexicon(
    domain_synonyms: tuple[TechnicalSynonym, ...],
    domain_cjk_phrases: tuple[str, ...],
) -> tuple[
    tuple[TechnicalSynonym, ...],
    tuple[str, ...],
    frozenset[str],
]:
    all_synonyms = (*_BASE_INTENT_SYNONYMS, *domain_synonyms)
    cjk_phrases = tuple(
        sorted(
            {
                term
                for syn in all_synonyms
                for term in syn.terms
                if not term.isascii() and len(term) >= 2
            }
            | set(domain_cjk_phrases),
            key=lambda t: (-len(t), t),
        )
    )
    return all_synonyms, cjk_phrases, frozenset(cjk_phrases)


def _active_discovery_lexicon() -> tuple[
    tuple[TechnicalSynonym, ...],
    tuple[str, ...],
    frozenset[str],
]:
    return _compiled_discovery_lexicon(
        registered_domain_synonyms(),
        registered_domain_cjk_phrases(),
    )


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
    include_output_schema: bool = False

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
                raise PydanticCustomError("empty_tools", "tools 至少包含一个工具名")
            return parts
        if isinstance(value, (list, tuple)):
            parts = [str(item).strip() for item in value if str(item).strip()]
            if not parts:
                raise PydanticCustomError("empty_tools", "tools 至少包含一个工具名")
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
    if term.isascii():
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", tok))
    return term in tok


def _matched_topic_expansions(
    tokens: Sequence[str], synonyms: Sequence[TechnicalSynonym]
) -> list[int]:
    triggered: list[int] = []
    for tok in tokens:
        if len(tok) < 2:
            continue
        for idx, synonym in enumerate(synonyms):
            if any(_term_matches_token(term, tok) for term in synonym.terms):
                if idx not in triggered:
                    triggered.append(idx)
    return triggered


def _parse_query(
    q: str | None,
    *,
    synonyms: Sequence[TechnicalSynonym],
    cjk_phrases: Sequence[str],
) -> _ParsedQuery:
    """Normalize raw query, extract hard unknown-birth-time constraints, and tokenize."""
    if not q:
        return _ParsedQuery(
            tokens=(), triggered_expansions=(), required_input_modes=frozenset()
        )
    normalized = " ".join(q.strip().split())
    required_modes: set[str] = set()
    cleaned = normalized
    if _UNKNOWN_BIRTH_TIME_RE.search(cleaned):
        required_modes.add("birth_date_only")
        cleaned = _UNKNOWN_BIRTH_TIME_RE.sub(" ", cleaned)
    for phrase in _BIRTH_DATE_ONLY_PHRASES:
        if phrase.isascii():
            pattern = re.compile(
                rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", re.IGNORECASE
            )
            if pattern.search(cleaned):
                required_modes.add("birth_date_only")
                cleaned = pattern.sub(" ", cleaned)
        elif phrase in cleaned:
            required_modes.add("birth_date_only")
            cleaned = cleaned.replace(phrase, " ")
    if "三柱" in cleaned:
        required_modes.add("birth_date_only")

    extracted_phrases: list[str] = []
    for phrase in _MULTIWORD_PHRASES:
        pattern = re.compile(
            rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", re.IGNORECASE
        )
        if pattern.search(cleaned):
            extracted_phrases.append(phrase)
            cleaned = pattern.sub(" ", cleaned)

    for cjk_term in cjk_phrases:
        if cjk_term in cleaned:
            extracted_phrases.append(cjk_term)
            cleaned = cleaned.replace(cjk_term, " ")

    tokens = tuple(
        dict.fromkeys(
            [
                *extracted_phrases,
                *(
                    tok
                    for part in _QUERY_SPLIT_RE.split(cleaned.strip())
                    if (tok := part.casefold())
                ),
            ]
        )
    )
    triggered = tuple(_matched_topic_expansions(tokens, synonyms)) if tokens else ()
    return _ParsedQuery(
        tokens=tokens,
        triggered_expansions=triggered,
        required_input_modes=frozenset(required_modes),
    )


def _matches_tier_c(tok: str, view_names_cf: str, view_purposes_cf: str) -> bool:
    """Match omit_views names/purposes without mid-word CJK substring false positives."""
    if tok.isascii():
        pattern = rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])"
        return bool(
            re.search(pattern, view_names_cf) or re.search(pattern, view_purposes_cf)
        )
    if not view_purposes_cf:
        return False
    cjk_edge = (
        rf"(?<![\u4e00-\u9fff]){re.escape(tok)}|{re.escape(tok)}(?![\u4e00-\u9fff])"
    )
    return bool(re.search(cjk_edge, view_purposes_cf))


def _text_has_token(text_cf: str, tok: str) -> bool:
    if tok.isascii():
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", text_cf))
    return tok in text_cf


def _score_spec_for_tokens(
    spec: ToolSpec,
    tokens: Sequence[str],
    triggered_expansions: Sequence[int],
    synonyms: Sequence[TechnicalSynonym],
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
            " ".join(spec.keywords),
        )
    ).casefold()
    tier_b = " ".join((spec.summary, spec.family)).casefold()
    view_names_cf = " ".join(spec.omit_views).casefold()
    view_purposes_cf = " ".join(
        view.purpose for view in spec.omit_views.values()
    ).casefold()

    score = 0
    matched_tokens = 0
    matched_expansions: set[int] = set()
    matched_tool_expansions: set[int] = set()
    for tok in tokens:
        if tok.isascii() and len(tok) < 2:
            continue
        tok_score = 0
        if tok == spec_name_cf or tok in normalized_keywords:
            tok_score += 12
        elif _text_has_token(tier_a, tok):
            tok_score += 6
        elif _text_has_token(tier_b, tok):
            tok_score += 3
        elif _matches_tier_c(tok, view_names_cf, view_purposes_cf):
            tok_score += 1
        if len(tok) >= 2:
            for exp_idx in triggered_expansions:
                synonym = synonyms[exp_idx]
                if not any(_term_matches_token(term, tok) for term in synonym.terms):
                    continue
                mode_ok = not synonym.input_modes or any(
                    mode in synonym.input_modes for mode in spec.input_modes
                )
                trad_ok = not synonym.traditions or (
                    spec.tradition is not None and spec.tradition in synonym.traditions
                )
                intent_ok = not synonym.intents or any(
                    intent_name in synonym.intents for intent_name in spec.intent
                )
                if mode_ok and trad_ok and intent_ok:
                    tok_score += (
                        (8 if synonym.input_modes else 0)
                        + (4 if synonym.traditions else 0)
                        + (4 if synonym.intents else 0)
                    )
                    matched_expansions.add(exp_idx)
                    if synonym.input_modes or synonym.traditions:
                        matched_tool_expansions.add(exp_idx)
        if 3 <= len(tok) <= 8 and not _NATURAL_SENTENCE_RE.search(tok):
            reverse_hits = 0
            for kw in normalized_keywords:
                if len(kw) < 2:
                    continue
                if kw.isascii():
                    if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", tok):
                        reverse_hits += 1
                elif kw in tok:
                    reverse_hits += 1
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
    synonyms, cjk_phrases, cjk_technical_set = _active_discovery_lexicon()
    parsed = _parse_query(q, synonyms=synonyms, cjk_phrases=cjk_phrases)
    pool = (
        [
            spec
            for spec in specs
            if parsed.required_input_modes.intersection(spec.input_modes)
        ]
        if parsed.required_input_modes
        else specs
    )
    if not parsed.tokens:
        if parsed.required_input_modes:
            return sorted(pool, key=lambda spec: (spec.tradition or "", spec.name))
        return pool

    scored: list[tuple[ToolSpec, int, int, int, int]] = []
    for spec in pool:
        matched_tokens, exp_hits, tool_exp_hits, score = _score_spec_for_tokens(
            spec, parsed.tokens, parsed.triggered_expansions, synonyms
        )
        if score > 0:
            scored.append((spec, matched_tokens, exp_hits, tool_exp_hits, score))

    required_tokens = [
        tok
        for tok in parsed.tokens
        if tok.isascii()
        or tok in cjk_technical_set
        or not _NATURAL_SENTENCE_RE.search(tok)
    ]
    full_matches = (
        [item for item in scored if item[1] >= len(required_tokens)]
        if required_tokens
        else scored
    )
    candidates = full_matches if full_matches else scored
    if len(parsed.triggered_expansions) >= 2:
        intersection_matches = [
            item for item in candidates if item[2] >= len(parsed.triggered_expansions)
        ]
        if intersection_matches:
            candidates = intersection_matches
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
    summaries = registered_tradition_summaries()
    profiles: dict[str, str] = {}
    for trad in sorted(tradition_modes):
        desc = summaries.get(trad, trad)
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


def _balanced_brace_blocks(text: str) -> list[str]:
    """Return every balanced {...} substring inside text of length >= 20."""
    blocks: list[str] = []
    stack: list[int] = []
    for idx, ch in enumerate(text):
        if ch == "{":
            stack.append(idx)
        elif ch == "}" and stack:
            start = stack.pop()
            if idx - start + 1 >= 20:
                blocks.append(text[start : idx + 1])
    return blocks


def _replace_exact_brace_block(text: str, target: str, token: str) -> str:
    """Replace exact balanced {...} spans equal to target with token."""
    if target not in text:
        return text
    out: list[str] = []
    stack: list[int] = []
    cursor = 0
    tlen = len(target)
    for idx, ch in enumerate(text):
        if ch == "{":
            stack.append(idx)
        elif ch == "}" and stack:
            start = stack.pop()
            if (
                idx - start + 1 == tlen
                and start >= cursor
                and text[start : idx + 1] == target
            ):
                out.append(text[cursor:start])
                out.append(token)
                cursor = idx + 1
    out.append(text[cursor:])
    return "".join(out)


@lru_cache(maxsize=256)
def _factor_shared_output_shapes_cached(
    shape_key: tuple[tuple[tuple[str, str], ...] | None, ...],
) -> tuple[tuple[dict[str, str] | None, ...], dict[str, str]]:
    pseudo_records: list[ServiceResult] = [
        {"output_shape": dict(items)} if items is not None else {}
        for items in shape_key
    ]
    factored, shared = _factor_shared_output_shapes_uncached(pseudo_records)
    shapes_out = tuple(
        (
            cast_shape
            if isinstance((cast_shape := rec.get("output_shape")), dict)
            else None
        )
        for rec in factored
    )
    return shapes_out, shared


def _factor_shared_output_shapes(
    records: list[ServiceResult],
) -> tuple[list[ServiceResult], dict[str, str]]:
    """Hoist repeated top-level (#sN) and nested (#mN) output_shape blocks losslessly when bytes shrink."""
    if not records:
        return records, {}
    key_parts: list[tuple[tuple[str, str], ...] | None] = []
    hashable = True
    for rec in records:
        shape = rec.get("output_shape")
        if isinstance(shape, dict):
            items = tuple(shape.items())
            if not all(isinstance(k, str) and isinstance(v, str) for k, v in items):
                hashable = False
                break
            key_parts.append(items)
        else:
            key_parts.append(None)
    if hashable:
        shapes_out, shared = _factor_shared_output_shapes_cached(tuple(key_parts))
        factored: list[ServiceResult] = []
        for rec, new_shape in zip(records, shapes_out, strict=True):
            copied = dict(rec)
            if new_shape is not None:
                copied["output_shape"] = dict(new_shape)
            factored.append(copied)
        return factored, dict(shared)
    return _factor_shared_output_shapes_uncached(records)


def _factor_shared_output_shapes_uncached(
    records: list[ServiceResult],
) -> tuple[list[ServiceResult], dict[str, str]]:
    if not records:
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
    seq_s = 1
    for _, val in candidates:
        token = f"#s{seq_s}"
        cnt = occ_counts[val]
        val_bytes = len(val.encode("utf-8"))
        tok_bytes = len(token.encode("utf-8"))
        if cnt * val_bytes > cnt * tok_bytes + tok_bytes + val_bytes + 6:
            shared_shapes[token] = val
            token_by_shape[val] = token
            seq_s += 1

    working_shapes: list[dict[str, str] | None] = []
    for rec in records:
        shape = rec.get("output_shape")
        if isinstance(shape, dict):
            working_shapes.append(
                {
                    k: token_by_shape.get(v, v) if isinstance(v, str) else v
                    for k, v in shape.items()
                }
            )
        else:
            working_shapes.append(None)

    seq_m = 1
    brace_blocks = lru_cache(maxsize=None)(_balanced_brace_blocks)
    while True:
        block_counts: Counter[str] = Counter()
        for shape in working_shapes:
            if shape is None:
                continue
            for val in shape.values():
                if isinstance(val, str) and "{" in val:
                    for block in brace_blocks(val):
                        block_counts[block] += 1
        for tok, val in shared_shapes.items():
            if "{" in val:
                for block in brace_blocks(val):
                    if block != val:
                        block_counts[block] += 1

        reused = False
        for existing_tok, existing_val in list(shared_shapes.items()):
            if existing_val.startswith("{") and block_counts.get(existing_val, 0) >= 1:
                val_bytes = len(existing_val.encode("utf-8"))
                tok_bytes = len(existing_tok.encode("utf-8"))
                if val_bytes > tok_bytes:
                    for shape in working_shapes:
                        if shape is None:
                            continue
                        for k, v in list(shape.items()):
                            if isinstance(v, str) and existing_val in v:
                                shape[k] = _replace_exact_brace_block(
                                    v, existing_val, existing_tok
                                )
                    for tok2, val2 in list(shared_shapes.items()):
                        if tok2 != existing_tok and existing_val in val2:
                            shared_shapes[tok2] = _replace_exact_brace_block(
                                val2, existing_val, existing_tok
                            )
                    reused = True
        if reused:
            continue

        best_block: str | None = None
        best_savings = 0
        next_tok = f"#m{seq_m}"
        tok_bytes = len(next_tok.encode("utf-8"))
        for block, cnt in sorted(
            block_counts.items(), key=lambda kv: (-len(kv[0]), kv[0])
        ):
            if cnt < 2:
                continue
            val_bytes = len(block.encode("utf-8"))
            savings = cnt * val_bytes - (cnt * tok_bytes + tok_bytes + val_bytes + 6)
            if savings > best_savings:
                best_savings = savings
                best_block = block

        if best_block is None:
            break

        shared_shapes[next_tok] = best_block
        seq_m += 1
        for shape in working_shapes:
            if shape is None:
                continue
            for k, v in list(shape.items()):
                if isinstance(v, str) and best_block in v:
                    shape[k] = _replace_exact_brace_block(v, best_block, next_tok)
        for tok2, val2 in list(shared_shapes.items()):
            if tok2 != next_tok and best_block in val2:
                shared_shapes[tok2] = _replace_exact_brace_block(
                    val2, best_block, next_tok
                )

    if not shared_shapes:
        return records, {}

    factored: list[ServiceResult] = []
    for rec, new_shape in zip(records, working_shapes, strict=True):
        copied = dict(rec)
        if new_shape is not None:
            copied["output_shape"] = new_shape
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
    """Factor shared brief blocks and assemble the unified tools[] envelope."""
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
    structural_pool = select_specs(
        specs,
        family=query.family,
        intent=query.intent,
        tradition=query.tradition,
        input_mode=query.input_mode,
        allowed_names=allowed_names,
    )
    requested_names = list(
        dict.fromkeys([query.tool] if query.tool is not None else (query.tools or []))
    )
    full_by_name = {spec.name: spec for spec in pool}
    structural_by_name = {spec.name: spec for spec in structural_pool}
    synonyms, cjk_phrases, _ = _active_discovery_lexicon()
    parsed_q = _parse_query(query.q, synonyms=synonyms, cjk_phrases=cjk_phrases)
    batch_allowed = (
        query.family is None
        and query.intent is None
        and query.tradition is None
        and query.input_mode is None
        and query.q is None
    )
    suggestion_candidates = sorted(
        set(structural_by_name) | ({"batch"} if batch_allowed else set())
    )

    records: list[ServiceResult] = []
    unmatched: list[dict[str, object]] = []
    for raw_name in requested_names:
        name = "batch" if raw_name == "run_batch" else raw_name
        if name == "batch" and batch_allowed:
            batch_rec = describe_batch_interface(
                detail=effective_detail,
                specs=pool,
                include_output_schema=query.include_output_schema,
            )
            batch_rec.pop("detail", None)
            records.append(batch_rec)
        elif name in structural_by_name:
            spec = structural_by_name[name]
            if (
                parsed_q.required_input_modes
                and not parsed_q.required_input_modes.intersection(spec.input_modes)
            ):
                unmatched.append({"tool": name, "code": "filtered_out"})
            elif (
                parsed_q.tokens
                and _score_spec_for_tokens(
                    spec, parsed_q.tokens, parsed_q.triggered_expansions, synonyms
                )[3]
                <= 0
            ):
                unmatched.append({"tool": name, "code": "filtered_out"})
            else:
                rec = describe(spec)
                if (
                    effective_detail == "brief"
                    and len(requested_names) == 1
                    and "example_input" not in rec
                ):
                    ex = example_input(spec)
                    if ex is not None:
                        rec["example_input"] = ex
                records.append(rec)
        elif name == "batch" or name in full_by_name:
            unmatched.append({"tool": raw_name, "code": "filtered_out"})
        else:
            miss_entry: dict[str, object] = {
                "tool": name,
                "code": "unknown_tool",
            }
            semantic_issue = unknown_tool_issue(name, suggestion_candidates)
            semantic_constraints = semantic_issue.get("constraints")
            suggestions = (
                semantic_constraints.get("suggestions")
                if isinstance(semantic_constraints, dict)
                else None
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

    env = _build_tool_list_envelope(
        records,
        effective_detail=effective_detail,
        unmatched=unmatched,
    )
    _enforce_full_discovery_budget(
        env, effective_detail=effective_detail, count=len(records)
    )
    return env


def _enforce_full_discovery_budget(
    envelope: ServiceResult,
    *,
    effective_detail: DiscoveryDetail,
    count: int,
) -> None:
    if effective_detail != "full" or count <= 1:
        return
    serialized_bytes = len(
        json.dumps(envelope, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    if serialized_bytes > MAX_FULL_DISCOVERY_BYTES:
        raise ParameterError(
            f"detail='full' 批量返回体积 {serialized_bytes} 字节超过 {MAX_FULL_DISCOVERY_BYTES} 字节上限，请改用 detail='brief'、按单工具查询 tool='...' 或省略 include_output_schema=True",
            [
                {
                    "path": "detail",
                    "code": "full_discovery_budget_exceeded",
                    "constraints": {
                        "actual_bytes": serialized_bytes,
                        "max_bytes": MAX_FULL_DISCOVERY_BYTES,
                        "matched_count": count,
                        "recommended_detail": "brief",
                    },
                }
            ],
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
    include_output_schema: bool = False,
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
                include_output_schema=include_output_schema,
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
    if query.include_output_schema and effective_detail != "full":
        raise ParameterError(
            "include_output_schema=true 仅支持与 detail='full' 配合使用",
            [
                {
                    "path": "include_output_schema",
                    "code": "include_output_schema_requires_full_detail",
                    "constraints": {
                        "required_detail": "full",
                        "actual_detail": effective_detail,
                    },
                }
            ],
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
        describe = lambda spec: describe_spec(
            spec, include_output_schema=query.include_output_schema
        )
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
        **query.model_dump(
            exclude={"detail", "tool", "tools", "include_output_schema"}
        ),
        allowed_names=allowed_names,
    )
    if (
        effective_detail == "full"
        and query.tool is None
        and query.tools is None
        and len(selected) > 12
    ):
        raise ParameterError(
            f"detail='full' 匹配到 {len(selected)} 个工具（超过 12 个上限），请改用 detail='brief' 或用 tool/tools 精确指定以防撑爆上下文",
            [
                {
                    "path": "detail",
                    "code": "too_many_tools_for_full_detail",
                    "constraints": {
                        "matched_count": len(selected),
                        "max_full_tools": 12,
                        "recommended_detail": "brief",
                    },
                }
            ],
        )

    families = dict(sorted(Counter(spec.family for spec in pool).items()))
    traditions = dict(
        sorted(Counter(spec.tradition for spec in pool if spec.tradition).items())
    )
    counts = {
        "total": len(pool),
        "rest": sum(bool(spec.rest_path) for spec in pool),
        "mcp_capabilities": len(pool),
        "mcp_protocol_tools": 3,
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

    if effective_detail == "full" and len(selected) > 1:
        records = []
        accumulated_bytes = 256
        for spec in selected:
            rec = describe(spec)
            records.append(rec)
            accumulated_bytes += (
                len(
                    json.dumps(rec, ensure_ascii=False, separators=(",", ":")).encode(
                        "utf-8"
                    )
                )
                + 1
            )
            if accumulated_bytes > MAX_FULL_DISCOVERY_BYTES:
                raise ParameterError(
                    f"detail='full' 批量返回体积超过 {MAX_FULL_DISCOVERY_BYTES} 字节上限，请改用 detail='brief'、按单工具查询 tool='...' 或省略 include_output_schema=True",
                    [
                        {
                            "path": "detail",
                            "code": "full_discovery_budget_exceeded",
                            "constraints": {
                                "actual_bytes": accumulated_bytes,
                                "max_bytes": MAX_FULL_DISCOVERY_BYTES,
                                "matched_count": len(selected),
                                "recommended_detail": "brief",
                            },
                        }
                    ],
                )
    else:
        records = [describe(spec) for spec in selected]
    env = _build_tool_list_envelope(
        records,
        effective_detail=effective_detail,
        prefix={
            "counts": counts,
            "families": families,
            "traditions": traditions,
        },
    )
    if query.q and not selected:
        env["discovery_hint"] = (
            "未命中精确技术词；可按 intent/tradition/input_mode 筛选，或调用无参 discover_tools() 查看 14 体系与 6 意图索引。"
        )
    _enforce_full_discovery_budget(
        env, effective_detail=effective_detail, count=len(records)
    )
    return env


def describe_batch_interface(
    detail: DiscoveryDetail | None = None,
    *,
    specs: Sequence[ToolSpec] | None = None,
    include_output_schema: bool = True,
) -> ServiceResult:
    """Return the shared self-description contract for batch execution across CLI, REST, MCP, and Python SDK."""
    from fatebridge.application.batch import BatchRequest
    from fatebridge.application.batch_models import BatchResponse

    example_input = batch_example_input(specs=specs)
    BatchRequest.model_validate(example_input)
    base: ServiceResult = {
        "tool": "batch",
        "summary": "在单次无状态调用中对一个或多个对象（subjects）批量执行多个计算工具（calls），共享冻结时刻 as_of 并按调用隔离错误；arguments 内支持 {'$from': '<prior_call_id>', 'path': '<dot.path>'} 引用前序成功调用结果。",
        "surfaces": {
            "cli": "fatebridge batch",
            "rest": "/api/batch",
            "mcp": "run_batch",
            "python": "fatebridge.batch",
        },
        "limits": {"max_calls": MAX_BATCH_CALLS},
    }
    if detail == "brief":
        input_sig, input_models, output_shape = describe_models_brief(
            BatchRequest, BatchResponse
        )
        return {
            **base,
            "detail": "brief",
            "input": input_sig,
            **({"input_models": input_models} if input_models else {}),
            "output_shape": output_shape,
            "example_input": example_input,
            "cli_example": "fatebridge batch --request-file batch.json",
        }
    if detail == "summary":
        return {
            **base,
            "detail": "summary",
            "example_input": example_input,
            "cli_example": "fatebridge batch --request-file batch.json",
        }
    return {
        **base,
        **({"detail": detail} if detail is not None else {}),
        "input_schema": model_schema(BatchRequest),
        **(
            {"output_schema": model_schema(BatchResponse)}
            if include_output_schema
            else {}
        ),
        "example_input": example_input,
        "cli_example": "fatebridge batch --request-file batch.json",
    }
