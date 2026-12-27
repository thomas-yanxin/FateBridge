"""Output hygiene contracts: recursive snake_case, no CJK keys, truthful post-prune summary."""

from __future__ import annotations

import json
import re
from typing import Any

from fatebridge import run as run_tool_api
from fatebridge.application.examples import example_input
from fatebridge.services.tool_catalog import all_catalog

SNAKE_CASE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

# Explicitly documented domain-standard, numeric, and celestial-entity map keys
# that represent dynamic domain identifiers rather than schema field names.
DOMAIN_CODE_RE = re.compile(
    r"^(?:D([1-9]|[1-5][0-9]|60)|[A-Z][0-9]{2}|AL|UL|A([2-9]|1[0-1]))$"
)
NUMERIC_MAP_KEY_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")
ENTITY_MAP_KEYS = frozenset(
    {
        "Sun",
        "Moon",
        "Mercury",
        "Venus",
        "Mars",
        "Jupiter",
        "Saturn",
        "Uranus",
        "Neptune",
        "Pluto",
        "North Node",
        "South Node",
        "True Node",
        "Chiron",
        "Lilith",
        "Ceres",
        "Pallas",
        "Juno",
        "Vesta",
        "Rahu",
        "Ketu",
        "Ascendant",
        "Midheaven",
        "Algol",
        "Regulus",
        "Spica",
    }
)


_CHART_CODE_RE = re.compile(r"^D([1-9]|[1-5][0-9]|60)$")


def _walk_schema_non_snake_keys(
    schema: dict[str, Any],
    defs: dict[str, Any],
    path: str = "",
    seen: frozenset[str] = frozenset(),
) -> list[str]:
    hits: list[str] = []
    if "$ref" in schema:
        ref = schema["$ref"].split("/")[-1]
        if ref in seen:
            return hits
        return _walk_schema_non_snake_keys(defs.get(ref, {}), defs, path, seen | {ref})
    for key, prop in schema.get("properties", {}).items():
        next_path = f"{path}.{key}" if path else key
        if not SNAKE_CASE_RE.match(key) and not _CHART_CODE_RE.match(key):
            hits.append(next_path)
        if isinstance(prop, dict):
            hits.extend(_walk_schema_non_snake_keys(prop, defs, next_path, seen))
    for sub_key in ("items", "additionalProperties"):
        sub = schema.get(sub_key)
        if isinstance(sub, dict):
            hits.extend(_walk_schema_non_snake_keys(sub, defs, path, seen))
    for comb in ("anyOf", "oneOf", "allOf"):
        for opt in schema.get(comb, ()):
            if isinstance(opt, dict):
                hits.extend(_walk_schema_non_snake_keys(opt, defs, path, seen))
    return hits


def _walk_runtime_keys(
    node: Any,
    path: str = "",
    *,
    allow_domain_maps: bool = True,
) -> tuple[list[str], list[str]]:
    non_snake: list[str] = []
    cjk_keys: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            key_str = str(key)
            next_path = f"{path}.{key_str}" if path else key_str
            if CJK_RE.search(key_str):
                cjk_keys.append(next_path)
            is_valid_snake = bool(SNAKE_CASE_RE.match(key_str))
            is_allowed_map = allow_domain_maps and (
                bool(DOMAIN_CODE_RE.match(key_str))
                or bool(NUMERIC_MAP_KEY_RE.match(key_str))
                or key_str in ENTITY_MAP_KEYS
            )
            if not is_valid_snake and not is_allowed_map:
                non_snake.append(next_path)
            sub_snake, sub_cjk = _walk_runtime_keys(
                value, next_path, allow_domain_maps=allow_domain_maps
            )
            non_snake.extend(sub_snake)
            cjk_keys.extend(sub_cjk)
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            sub_snake, sub_cjk = _walk_runtime_keys(
                item, f"{path}[{idx}]", allow_domain_maps=allow_domain_maps
            )
            non_snake.extend(sub_snake)
            cjk_keys.extend(sub_cjk)
    return non_snake, cjk_keys


def _path_exists(node: Any, dotted_path: str) -> bool:
    cur = node
    for part in dotted_path.split("."):
        if part == "*":
            return isinstance(cur, (dict, list)) and bool(cur)
        if not isinstance(cur, dict) or part not in cur:
            return False
        cur = cur[part]
    return True


def test_output_models_recursive_keys_are_snake_case() -> None:
    """Every output_model schema property at any depth must be English snake_case."""
    bad: dict[str, list[str]] = {}
    for spec in all_catalog():
        model = spec.output_model
        assert model is not None, spec.name
        schema = model.model_json_schema()
        hits = sorted(set(_walk_schema_non_snake_keys(schema, schema.get("$defs", {}))))
        if hits:
            bad[spec.name] = hits
    assert not bad, f"Non-snake_case output_model schema properties: {bad}"


def test_runtime_outputs_are_snake_case_without_cjk_keys_and_truthful_summary() -> None:
    """All registered tools emit snake_case keys (plus documented entity/code maps), zero CJK keys, and truthful post-prune summary."""
    snake_violations: dict[str, list[str]] = {}
    cjk_violations: dict[str, list[str]] = {}
    summary_violations: list[str] = []

    for spec in all_catalog():
        args = example_input(spec) or {}
        default_out = run_tool_api(spec.name, args)
        full_out = run_tool_api(spec.name, args, include=["*"])

        for label, payload in (("default", default_out), ("full", full_out)):
            non_snake, cjk = _walk_runtime_keys(payload)
            if non_snake:
                snake_violations[f"{spec.name}({label})"] = non_snake[:10]
            if cjk:
                cjk_violations[f"{spec.name}({label})"] = cjk[:10]

        if "summary" in default_out:
            summary_violations.append(
                f"{spec.name}: unexpected top-level prose summary in default payload"
            )
        omitted = default_out.get("run_metadata", {}).get("omitted_fields") or []
        for pattern in omitted:
            if "*" not in pattern and _path_exists(default_out, pattern):
                summary_violations.append(
                    f"{spec.name}: omitted path {pattern!r} leaked into default payload"
                )

    assert not snake_violations, f"Non-snake_case runtime keys: {snake_violations}"
    assert not cjk_violations, f"CJK runtime keys detected: {cjk_violations}"
    assert (
        not summary_violations
    ), f"Post-prune omission violations: {summary_violations}"


def test_astrology_dice_sky_context_keys_are_snake_case() -> None:
    """astrology_dice with sky context emits snake_case source_contexts keys."""
    for zodiac_type in ("tropical", "sidereal"):
        payload = run_tool_api(
            "astrology_dice",
            {
                "planet": "mars",
                "sign": "aries",
                "house": 1,
                "analysis_year": 2026,
                "analysis_month": 10,
                "analysis_day": 12,
                "analysis_hour": 12,
                "analysis_minute": 0,
                "analysis_timezone": "Asia/Shanghai",
                "analysis_latitude": 39.9,
                "analysis_longitude": 116.4,
                "zodiac_type": zodiac_type,
            },
            include=["*"],
        )
        non_snake, cjk = _walk_runtime_keys(payload)
        assert not non_snake, f"{zodiac_type}: non-snake_case keys {non_snake}"
        assert not cjk, f"{zodiac_type}: CJK keys {cjk}"
        source_contexts = payload["chart"]["params"]["chart_profile"][
            "apparent_position_policy"
        ]["source_contexts"]
        for key in source_contexts:
            assert SNAKE_CASE_RE.match(key), key


def _walk_gender_values(node: Any, path: str = "") -> list[tuple[str, Any]]:
    hits: list[tuple[str, Any]] = []
    if isinstance(node, dict):
        for key, value in node.items():
            next_path = f"{path}.{key}" if path else str(key)
            if key in {"gender", "questioner_gender"} and isinstance(value, str):
                hits.append((next_path, value))
            hits.extend(_walk_gender_values(value, next_path))
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            hits.extend(_walk_gender_values(item, f"{path}[{idx}]"))
    return hits


def test_gender_output_values_and_summary_absent() -> None:
    """All gender-accepting tools emit canonical English gender enums and omit top-level prose summary."""
    allowed_genders = {"male", "female", "unknown"}
    gender_leaks: list[tuple[str, str, str]] = []
    prose_summary_leaks: list[str] = []

    for spec in all_catalog():
        args = dict(example_input(spec) or {})
        default_out = run_tool_api(spec.name, args)
        if "summary" in default_out:
            prose_summary_leaks.append(spec.name)

        fields = spec.request_model.model_fields
        gender_keys = [
            k for k in ("gender", "person1_gender", "person2_gender") if k in fields
        ]
        if not gender_keys:
            continue
        zh_args = {**args, **{k: "男" for k in gender_keys}}
        for label, payload in (
            ("default", default_out),
            ("zh_input_full", run_tool_api(spec.name, zh_args, include=["*"])),
        ):
            for path, value in _walk_gender_values(payload):
                if value not in allowed_genders:
                    gender_leaks.append((f"{spec.name}({label})", path, value))

    assert (
        not prose_summary_leaks
    ), f"Tools still emitting top-level prose summary: {prose_summary_leaks}"
    assert not gender_leaks, f"Non-canonical gender values emitted: {gender_leaks}"


_FORBIDDEN_DEFAULT_OUTPUT_KEYS = frozenset(
    {
        "auspiciousness",
        "traditional_assessment",
        "effective_assessment",
        "symbolic_theme_zh",
        "target_classification",
        "agreed_matching_directions",
        "matches_convention",
        "expected_polarity",
        "traditional_activity_examples",
        "strategy",
        "perfected",
        "topic_reading",
        "interpretations",
        "advice",
        "suggestion",
        "recommendation",
        "probability",
        "likelihood",
        "overall_score",
        "lucky_score",
        "verdict",
        "fortune_score",
        "luck_score",
        "auspicious_score",
        "life_advice",
        "prose_summary",
        "commentary",
        "reading_text",
        "overall_rating",
        "rating_score",
        "prediction_score",
        "guidance",
        "fortune_level",
        "luck_rating",
        "fate_score",
        "good_or_bad",
        "prosperity_score",
        "compatibility_verdict",
        "narrative",
    }
)


def _walk_forbidden_keys(node: object, prefix: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(node, dict):
        for k, v in node.items():
            path = f"{prefix}.{k}" if prefix else str(k)
            if k in _FORBIDDEN_DEFAULT_OUTPUT_KEYS:
                hits.append(path)
            hits.extend(_walk_forbidden_keys(v, path))
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            hits.extend(_walk_forbidden_keys(item, f"{prefix}[{idx}]"))
    return hits


def test_default_outputs_contain_no_editorialized_verdict_keys() -> None:
    """Default responses across all tools must not emit editorialized verdicts or removed prose keys."""
    leaks: list[tuple[str, list[str]]] = []
    for spec in all_catalog():
        args = dict(example_input(spec) or {})
        out = run_tool_api(spec.name, args)
        found = _walk_forbidden_keys(out)
        if found:
            leaks.append((spec.name, found))
    assert not leaks, f"Forbidden keys found in default outputs: {leaks}"


def _walk_schema_forbidden_keys(
    schema: dict[str, Any],
    defs: dict[str, Any],
    *,
    path: str = "",
    depth: int = 0,
    seen: frozenset[str] = frozenset(),
) -> list[str]:
    hits: list[str] = []
    if "$ref" in schema:
        ref = schema["$ref"].split("/")[-1]
        if ref in seen:
            return hits
        return _walk_schema_forbidden_keys(
            defs.get(ref, {}), defs, path=path, depth=depth, seen=seen | {ref}
        )
    for key, prop in schema.get("properties", {}).items():
        next_path = f"{path}.{key}" if path else key
        if (depth == 0 and key == "summary") or key in _FORBIDDEN_DEFAULT_OUTPUT_KEYS:
            hits.append(next_path)
        if isinstance(prop, dict):
            hits.extend(
                _walk_schema_forbidden_keys(
                    prop, defs, path=next_path, depth=depth + 1, seen=seen
                )
            )
    for sub_key in ("items", "additionalProperties"):
        sub = schema.get(sub_key)
        if isinstance(sub, dict):
            hits.extend(
                _walk_schema_forbidden_keys(
                    sub, defs, path=path, depth=depth + 1, seen=seen
                )
            )
    for comb in ("anyOf", "oneOf", "allOf"):
        for opt in schema.get(comb, ()):
            if isinstance(opt, dict):
                hits.extend(
                    _walk_schema_forbidden_keys(
                        opt, defs, path=path, depth=depth, seen=seen
                    )
                )
    return hits


def test_output_models_statically_forbid_editorial_verdict_and_summary_fields() -> None:
    """Output model schemas must never declare top-level prose summary or editorial verdict keys."""
    bad: dict[str, list[str]] = {}
    for spec in all_catalog():
        assert spec.output_model is not None, spec.name
        schema = spec.output_model.model_json_schema()
        hits = sorted(set(_walk_schema_forbidden_keys(schema, schema.get("$defs", {}))))
        if hits:
            bad[spec.name] = hits
    assert not bad, f"Forbidden editorial/summary keys in output_model schemas: {bad}"


def test_structural_delivery_view_gating_and_neutral_defaults() -> None:
    """Verify view gating, schema completeness, and neutral defaults on key divination/event tools."""
    # 1. suzhan without analysis_hour omits activity/clothing fields from candidate_days by default
    suzhan_default = run_tool_api(
        "suzhan",
        {
            "analysis_year": 2024,
            "analysis_month": 9,
            "analysis_day": 9,
            "analysis_timezone": "America/New_York",
            "activity": "clothing",
        },
    )
    days = suzhan_default["sukuyo"]["candidate_days"]
    assert days and all(
        "activity_assessment" not in d and "clothing_reference" not in d for d in days
    )
    suzhan_with_view = run_tool_api(
        "suzhan",
        {
            "analysis_year": 2024,
            "analysis_month": 9,
            "analysis_day": 9,
            "analysis_timezone": "America/New_York",
            "activity": "clothing",
        },
        include=["activity_and_doctrines"],
    )
    assert all(
        "clothing_reference" in d for d in suzhan_with_view["sukuyo"]["candidate_days"]
    )

    # 2. western_event_chart(election) defaults topic_id="general" and omits heuristic score in scan windows
    election_out = run_tool_api(
        "western_event_chart",
        {
            "event_kind": "election",
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
            "analysis_hour": 10,
            "analysis_minute": 0,
            "analysis_timezone": "Asia/Shanghai",
            "analysis_latitude": 39.9,
            "analysis_longitude": 116.4,
            "search_window_hours": 2,
        },
    )
    assert election_out["topic_id"] == "general"
    assert all("score" not in w for w in election_out["candidate_windows"])

    # 3. heluo declares nayin_relation/gregorian_bounds in schema and gates selected_texts behind classical_texts
    from fatebridge.core.contracts.heluo import HeluoTimingRow

    row_props = HeluoTimingRow.model_json_schema()["properties"]
    assert {"nayin_relation", "gregorian_bounds"} <= set(row_props)
    assert "auspiciousness" not in row_props
    heluo_args = {
        "birth_year": 2000,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 9,
        "birth_minute": 33,
        "birth_timezone": "Asia/Shanghai",
        "gender": "male",
        "use_true_solar_time": False,
        "analysis_year": 2026,
    }
    heluo_default = run_tool_api("heluo", heluo_args)
    assert (
        "auspiciousness"
        not in heluo_default["heluo_timing"]["selected_annual"]["nayin_relation"]
    )
    assert "selected_texts" not in heluo_default["heluo_timing"]
    heluo_texts = run_tool_api("heluo", heluo_args, include=["classical_texts"])
    assert "selected_texts" in heluo_texts["heluo_timing"]

    # 4. canping and liuyao gate classical texts by default and restore on include
    canping_args = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_timezone": "Asia/Shanghai",
        "gender": "male",
        "use_true_solar_time": False,
        "method": "ming",
    }
    canping_default = run_tool_api("canping", canping_args)
    assert "verses" not in canping_default["benming"]
    canping_texts = run_tool_api("canping", canping_args, include=["classical_texts"])
    assert canping_texts["benming"]["verses"]

    liuyao_args = {
        "analysis_year": 2026,
        "analysis_month": 10,
        "analysis_day": 12,
        "analysis_hour": 12,
        "analysis_minute": 0,
        "analysis_timezone": "+08:00",
        "analysis_latitude": 39.9042,
        "analysis_longitude": 116.4074,
        "seed": 42,
    }
    liuyao_default = run_tool_api("liuyao", liuyao_args)
    assert "moving_text" not in liuyao_default["liuyao_evidence"]
    liuyao_texts = run_tool_api(
        "liuyao", liuyao_args, include=["classical_and_calendar"]
    )
    assert "moving_text" in liuyao_texts["liuyao_evidence"]


def test_unknown_birth_time_invariants_across_all_supported_tools() -> None:
    """All birth_time_unknown-enabled tools report honest status/coverage without fabricating noon."""
    base_person = {
        "birth_date": "1992-05-15",
        "birth_time_unknown": True,
        "birth_place": "北京",
        "gender": "male",
    }
    pair_person = {
        "person1_birth_date": "1992-05-15",
        "person1_birth_time_unknown": True,
        "person1_birth_place": "北京",
        "person1_gender": "male",
        "person2_birth_date": "1993-08-20",
        "person2_birth_hour": 14,
        "person2_birth_place": "北京",
        "person2_gender": "female",
    }
    cases: list[tuple[str, dict[str, object], set[str]]] = [
        ("bazi_birth_chart", dict(base_person), {"partial"}),
        (
            "chinese_zodiac",
            {
                "birth_date": "1992-05-15",
                "birth_time_unknown": True,
                "birth_timezone": "Asia/Shanghai",
            },
            {"complete", "partial"},
        ),
        (
            "bazi_compatibility",
            dict(pair_person),
            {"partial"},
        ),
        (
            "sukuyo_compatibility",
            {
                "person1_birth_date": "1992-05-15",
                "person1_birth_time_unknown": True,
                "person1_birth_timezone": "Asia/Shanghai",
                "person2_birth_date": "1993-08-20",
                "person2_birth_hour": 14,
                "person2_birth_timezone": "Asia/Shanghai",
            },
            {"complete", "partial"},
        ),
        ("vedic_compatibility", dict(pair_person), {"partial"}),
        ("ziwei_compatibility", dict(pair_person), {"partial"}),
        (
            "bazi_timing",
            {
                **base_person,
                "scope": "comprehensive",
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
            },
            {"partial"},
        ),
        (
            "cross_tradition_timeline",
            {
                **base_person,
                "window_start": "2026-01-01",
                "window_end": "2026-12-31",
            },
            {"partial"},
        ),
        ("ziwei_birth_chart", dict(base_person), {"partial"}),
        (
            "ziwei_timing",
            {
                **base_person,
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
            },
            {"partial"},
        ),
        (
            "liuren",
            {
                **base_person,
                "mode": "yearly_timing",
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
                "analysis_hour": 10,
                "analysis_place": "北京",
            },
            {"partial"},
        ),
        ("human_design", dict(base_person), {"partial"}),
        ("astrology_chart", dict(base_person), {"partial"}),
        ("vedic_chart", dict(base_person), {"partial"}),
        (
            "vimshottari_dasha",
            {
                **base_person,
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
            },
            {"partial"},
        ),
        (
            "relationship_chart",
            {
                "inner_birth_date": "1992-05-15",
                "inner_birth_time_unknown": True,
                "inner_birth_place": "北京",
                "outer_birth_date": "1993-08-20",
                "outer_birth_hour": 14,
                "outer_birth_place": "北京",
            },
            {"partial"},
        ),
        (
            "transit_chart",
            {
                **base_person,
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
            },
            {"partial"},
        ),
        (
            "fengshui_minggua",
            {
                "birth_date": "1992-05-15",
                "birth_time_unknown": True,
                "gender": "male",
            },
            {"complete", "partial"},
        ),
        ("cross_tradition_profile", dict(base_person), {"partial"}),
        ("cross_tradition_compatibility", dict(pair_person), {"partial"}),
    ]
    discovered_unknown_tools = {
        spec.name
        for spec in all_catalog()
        if "birth_time_unknown" in spec.request_model.model_fields
        or any(
            k.endswith("_birth_time_unknown") for k in spec.request_model.model_fields
        )
    }
    covered_tools = {name for name, _, _ in cases}
    assert covered_tools == discovered_unknown_tools, (
        f"Missing unknown-birth-time invariant cases: "
        f"{sorted(discovered_unknown_tools - covered_tools)}"
    )

    for tool_name, payload, allowed_statuses in cases:
        out = run_tool_api(tool_name, payload)
        assert out.get("status") in allowed_statuses, (tool_name, out)
        assert isinstance(out.get("coverage"), dict), (tool_name, out)
        assert not _walk_forbidden_keys(out), (tool_name, _walk_forbidden_keys(out))


def _walk_schema_matching_keys(
    schema: dict[str, Any],
    defs: dict[str, Any],
    predicate: Any,
    *,
    path: str = "",
    seen: frozenset[str] = frozenset(),
) -> list[str]:
    hits: list[str] = []
    if "$ref" in schema:
        ref = schema["$ref"].split("/")[-1]
        if ref in seen:
            return hits
        return _walk_schema_matching_keys(
            defs.get(ref, {}), defs, predicate, path=path, seen=seen | {ref}
        )
    for key, prop in schema.get("properties", {}).items():
        next_path = f"{path}.{key}" if path else key
        if predicate(key):
            hits.append(next_path)
        if isinstance(prop, dict):
            hits.extend(
                _walk_schema_matching_keys(
                    prop, defs, predicate, path=next_path, seen=seen
                )
            )
    for sub_key in ("items", "additionalProperties"):
        sub = schema.get(sub_key)
        if isinstance(sub, dict):
            hits.extend(
                _walk_schema_matching_keys(sub, defs, predicate, path=path, seen=seen)
            )
    for comb in ("anyOf", "oneOf", "allOf"):
        for opt in schema.get(comb, ()):
            if isinstance(opt, dict):
                hits.extend(
                    _walk_schema_matching_keys(
                        opt, defs, predicate, path=path, seen=seen
                    )
                )
    return hits


def _walk_runtime_matching_keys(
    node: object, predicate: Any, prefix: str = ""
) -> list[str]:
    hits: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            key_str = str(key)
            path = f"{prefix}.{key_str}" if prefix else key_str
            if predicate(key_str):
                hits.append(path)
            hits.extend(_walk_runtime_matching_keys(value, predicate, path))
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            hits.extend(
                _walk_runtime_matching_keys(item, predicate, f"{prefix}[{idx}]")
            )
    return hits


def test_no_certified_keys_in_schemas_or_outputs() -> None:
    """No output contract schema or runtime tool output (default or full) may emit *_certified keys."""
    is_certified = lambda key: key.endswith("_certified")
    schema_leaks: dict[str, list[str]] = {}
    runtime_leaks: dict[str, list[str]] = {}

    for spec in all_catalog():
        assert spec.output_model is not None, spec.name
        schema = spec.output_model.model_json_schema()
        schema_hits = sorted(
            set(
                _walk_schema_matching_keys(
                    schema, schema.get("$defs", {}), is_certified
                )
            )
        )
        if schema_hits:
            schema_leaks[spec.name] = schema_hits

        args = dict(example_input(spec) or {})
        for label, payload in (
            ("default", run_tool_api(spec.name, args)),
            ("full", run_tool_api(spec.name, args, include=["*"])),
        ):
            hits = _walk_runtime_matching_keys(payload, is_certified)
            if hits:
                runtime_leaks[f"{spec.name}({label})"] = hits[:10]

    assert not schema_leaks, f"*_certified keys in output schemas: {schema_leaks}"
    assert not runtime_leaks, f"*_certified keys in runtime outputs: {runtime_leaks}"


def test_guolao_chart_retains_de_sha_and_jie_sha() -> None:
    """guolao_chart must retain de_sha (的杀) and jie_sha (劫杀) in runtime output."""
    spec = next(s for s in all_catalog() if s.name == "guolao_chart")
    out = run_tool_api("guolao_chart", dict(example_input(spec) or {}), include=["*"])
    assert {"de_sha", "jie_sha"} <= set(out["god_sign_index"])
    assert {"de_sha", "jie_sha"} <= set(out["god_positions"]["branches"])


def test_semantic_tool_aliases_exist_in_catalog() -> None:
    """Every tool name referenced in _SEMANTIC_TOOL_ALIASES must exist in all_catalog()."""
    from fatebridge.utils.errors import _SEMANTIC_TOOL_ALIASES

    catalog_names = {spec.name for spec in all_catalog()}
    missing = {
        alias: [tool for tool in targets if tool not in catalog_names]
        for alias, targets in _SEMANTIC_TOOL_ALIASES.items()
        if any(tool not in catalog_names for tool in targets)
    }
    assert not missing, f"Drifted tool names in _SEMANTIC_TOOL_ALIASES: {missing}"


def test_no_silent_birth_time_or_coordinate_defaults_in_request_models() -> None:
    """Request models never default unknown birth times or coordinates, and require explicit unknown flags."""
    prefixes = ("", "person1_", "person2_", "inner_", "outer_")
    guarded_suffixes = (
        "birth_hour",
        "birth_latitude",
        "birth_longitude",
        "birth_place",
    )
    bad_defaults: list[tuple[str, str, object]] = []
    date_only_capable = {"chinese_zodiac", "liuren", "fengshui_minggua"}
    accepted_omitted: list[tuple[str, object, object]] = []

    for spec in all_catalog():
        fields = spec.request_model.model_fields
        for prefix in prefixes:
            for suffix in guarded_suffixes:
                fname = f"{prefix}{suffix}"
                if fname not in fields:
                    continue
                default_val = fields[fname].default
                if default_val is not None and repr(default_val) != "PydanticUndefined":
                    bad_defaults.append((spec.name, fname, default_val))

        if (
            "birth_hour" in fields
            and "birth_time_unknown" in fields
            and spec.name not in date_only_capable
        ):
            payload = dict(example_input(spec) or {})
            for key in (
                "birth_hour",
                "birth_minute",
                "birth_time",
                "birth_time_unknown",
                "birth_time_window",
            ):
                payload.pop(key, None)
            res = run_tool_api(spec.name, payload)
            if res.get("error_code") != "validation_error":
                accepted_omitted.append(
                    (spec.name, res.get("status"), res.get("error_code"))
                )

    assert (
        not bad_defaults
    ), f"Non-None static defaults on birth time or coordinates: {bad_defaults}"
    assert (
        not accepted_omitted
    ), f"Tools accepted omitted birth_hour without birth_time_unknown: {accepted_omitted}"
