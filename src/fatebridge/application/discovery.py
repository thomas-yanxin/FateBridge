"""Progressive catalog discovery shared by REST, CLI, Python SDK, and MCP."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Callable
from functools import partial
from typing import Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from fatebridge.application.description import (
    describe_brief_spec,
    describe_input_spec,
    describe_spec,
    resolve_spec,
    summarize_spec,
)
from fatebridge.application.examples import batch_example_input
from fatebridge.application.tool_spec import Intent, ServiceResult, ToolSpec, Tradition
from fatebridge.utils.errors import (
    ParameterError,
    unknown_tool_error,
    validation_error_result,
)

ToolSurface = Literal["rest", "mcp", "cli"]
DiscoveryDetail = Literal["brief", "summary", "full"]

_CANONICAL_INTENTS: tuple[str, ...] = tuple(get_args(Intent))
_VALID_INTENTS: frozenset[str] = frozenset(_CANONICAL_INTENTS)
_CANONICAL_TRADITIONS: tuple[str, ...] = tuple(get_args(Tradition))
_VALID_TRADITIONS: frozenset[str] = frozenset(_CANONICAL_TRADITIONS)


class DiscoveryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    family: str | None = None
    intent: str | None = None
    tradition: str | None = None
    q: str | None = None
    tool: str | None = None
    tools: list[str] | None = None
    surface: ToolSurface | None = None
    detail: DiscoveryDetail = "summary"
    include_output_schema: bool = False

    @field_validator("q", mode="before")
    @classmethod
    def _normalize_q(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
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


def _search_corpus(spec: ToolSpec) -> str:
    view_terms = " ".join(
        f"{view_name} {view.purpose}" for view_name, view in spec.omit_views.items()
    )
    return " ".join(
        (
            spec.name,
            spec.summary,
            spec.operation_label_zh,
            spec.family,
            spec.tradition or "",
            " ".join(spec.intent),
            view_terms,
        )
    ).casefold()


def _build_by_intent_index(specs: list[ToolSpec]) -> dict[str, dict[str, list[str]]]:
    """Group tools into a 2D routing index: intent -> tradition -> [tool_names]."""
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


def select_mcp_specs(
    specs: list[ToolSpec],
    *,
    family: str | None = None,
) -> list[ToolSpec]:
    """Select an explicit MCP loading profile without changing domain contracts."""
    return select_specs(specs, family=family, surface="mcp")


def select_specs(
    specs: list[ToolSpec],
    *,
    family: str | None = None,
    intent: str | None = None,
    tradition: str | None = None,
    q: str | None = None,
    tool: str | None = None,
    tools: list[str] | None = None,
    surface: ToolSurface | None = None,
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
    if surface:
        available = {
            "rest": lambda spec: bool(spec.rest_path),
            "mcp": lambda spec: spec.expose_mcp,
            "cli": lambda _spec: True,
        }
        selected = [spec for spec in selected if available[surface](spec)]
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
        needle = q.strip().casefold()
        if needle:
            selected = [spec for spec in selected if needle in _search_corpus(spec)]
    return selected


def discover_specs(
    specs: list[ToolSpec],
    *,
    family: str | None = None,
    intent: str | None = None,
    tradition: str | None = None,
    q: str | None = None,
    tool: str | None = None,
    tools: list[str] | str | None = None,
    surface: str | None = None,
    detail: str = "summary",
    include_output_schema: bool = False,
    allowed_names: set[str] | None = None,
) -> ServiceResult:
    try:
        query = DiscoveryQuery.model_validate(
            dict(
                family=family,
                intent=intent,
                tradition=tradition,
                q=q,
                tool=tool,
                tools=tools,
                surface=surface,
                detail=detail,
                include_output_schema=include_output_schema,
            )
        )
    except ValidationError as exc:
        failure = validation_error_result(exc, root_model=DiscoveryQuery)
        raise ParameterError(failure["error"], failure["issues"]) from None

    has_filter = any(
        value is not None
        for value in (
            query.tool,
            query.tools,
            query.family,
            query.intent,
            query.tradition,
            query.q,
        )
    )
    if query.detail in {"full", "brief"} and not has_filter:
        code = (
            "filter_required_for_full_detail"
            if query.detail == "full"
            else "filter_required_for_brief_detail"
        )
        raise ParameterError(
            f"detail={query.detail} 需配合 tool、tools、family、intent、tradition 或 q 过滤，避免全量输出超出上下文预算",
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
    selected = select_specs(
        specs,
        **query.model_dump(exclude={"detail", "include_output_schema"}),
        allowed_names=allowed_names,
    )
    describe: Callable[[ToolSpec], ServiceResult]
    if query.detail == "full":
        describe = partial(
            describe_spec, include_output_schema=query.include_output_schema
        )
    elif query.detail == "brief":
        describe = describe_brief_spec
    elif query.tool is not None or query.tools is not None:
        describe = describe_input_spec
    else:
        describe = summarize_spec

    if (
        query.tool is not None
        and query.tools is None
        and query.family is None
        and query.intent is None
        and query.tradition is None
        and query.q is None
    ):
        return {
            **describe(selected[0]),
            "detail": query.detail,
        }

    families = dict(sorted(Counter(spec.family for spec in pool).items()))
    traditions = dict(
        sorted(Counter(spec.tradition for spec in pool if spec.tradition).items())
    )
    counts = {
        "rest": sum(bool(spec.rest_path) for spec in pool),
        "mcp": sum(spec.expose_mcp for spec in pool),
        "total": len(pool),
    }
    if query.detail == "summary" and not has_filter:
        return {
            "counts": counts,
            "families": families,
            "traditions": traditions,
            "matched_count": len(selected),
            "detail": query.detail,
            "by_intent": _build_by_intent_index(selected),
        }

    records = [describe(spec) for spec in selected]
    shared_props: dict[str, object] = {}
    if len(records) >= 2 and (query.detail == "full" or query.tools is not None):
        records, shared_props = _factor_shared_input_properties(records)

    if query.tools is not None:
        result: ServiceResult = {
            "matched_count": len(records),
            "detail": query.detail,
            "tools": records,
        }
        if shared_props:
            result["shared_input_properties"] = shared_props
        return result

    result = {
        "counts": counts,
        "families": families,
        "traditions": traditions,
        "matched_count": len(selected),
        "detail": query.detail,
        "tools": records,
    }
    if shared_props:
        result["shared_input_properties"] = shared_props
    return result


def describe_batch_interface() -> ServiceResult:
    """Return the shared self-description contract for batch execution across CLI, REST, and MCP."""
    from fatebridge.application.batch import MAX_BATCH_CALLS, BatchRequest

    example_input = batch_example_input()
    BatchRequest.model_validate(example_input)
    return {
        "tool": "batch",
        "summary": "在单次无状态调用中对一个或多个对象（subjects）批量执行多个计算工具（calls），共享冻结时刻 as_of 并按调用隔离错误。",
        "surface": ["cli", "rest", "mcp"],
        "rest_path": "/api/batch",
        "mcp_tool": "run_batch",
        "limits": {"max_calls": MAX_BATCH_CALLS},
        "input_schema": BatchRequest.model_json_schema(),
        "example_input": example_input,
        "cli_example": "fatebridge batch --request-file batch.json",
    }
