"""Output hygiene contracts: recursive snake_case, no CJK keys, truthful post-prune summary."""

from __future__ import annotations

import json
import re
from typing import Any

from fatebridge import run as run_tool_api
from fatebridge.application.examples import example_input
from fatebridge.core.response_models import output_model_for
from fatebridge.services.knowledge import calculate_knowledge_registry
from fatebridge.services.tool_catalog import CATALOG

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
    for spec in CATALOG:
        model = output_model_for(spec.name)
        schema = model.model_json_schema()
        hits = sorted(set(_walk_schema_non_snake_keys(schema, schema.get("$defs", {}))))
        if hits:
            bad[spec.name] = hits
    assert not bad, f"Non-snake_case output_model schema properties: {bad}"


def test_runtime_outputs_are_snake_case_without_cjk_keys_and_truthful_summary() -> None:
    """All 91 tools emit snake_case keys (plus documented entity/code maps), zero CJK keys, and truthful post-prune summary."""
    snake_violations: dict[str, list[str]] = {}
    cjk_violations: dict[str, list[str]] = {}
    summary_violations: list[str] = []

    for spec in CATALOG:
        args = example_input(spec) or {}
        default_out = run_tool_api(spec.name, args)
        full_out = run_tool_api(spec.name, args, include=["*"])

        for label, payload in (("default", default_out), ("full", full_out)):
            non_snake, cjk = _walk_runtime_keys(payload)
            if non_snake:
                snake_violations[f"{spec.name}({label})"] = non_snake[:10]
            if cjk:
                cjk_violations[f"{spec.name}({label})"] = cjk[:10]

        if "summary" in default_out and not isinstance(default_out["summary"], str):
            summary_violations.append(
                f"{spec.name}: default summary must be str, got {type(default_out['summary']).__name__}"
            )
        omitted = default_out.get("run_metadata", {}).get("omitted_fields") or []
        for pattern in omitted:
            if "*" not in pattern and _path_exists(default_out, pattern):
                summary_violations.append(
                    f"{spec.name}: omitted path {pattern!r} leaked into default payload"
                )

    vedic_default = run_tool_api(
        "vedic_chart",
        example_input(next(s for s in CATALOG if s.name == "vedic_chart")) or {},
    )
    assert "D9" not in vedic_default.get("summary", "")
    assert "D10" not in vedic_default.get("summary", "")

    assert not snake_violations, f"Non-snake_case runtime keys: {snake_violations}"
    assert not cjk_violations, f"CJK runtime keys detected: {cjk_violations}"
    assert (
        not summary_violations
    ), f"Post-prune summary/omission violations: {summary_violations}"


def test_interpret_astrology_dice_sky_context_keys_are_snake_case() -> None:
    """interpret_astrology_dice with sky context emits snake_case source_contexts keys."""
    for zodiac_type in ("Tropic", "Sidereal"):
        payload = run_tool_api(
            "interpret_astrology_dice",
            {
                "planet": "Mars",
                "sign": "Aries",
                "house": 1,
                "date": "2026-10-12",
                "time": "12:00",
                "timezone": "Asia/Shanghai",
                "latitude": 39.9,
                "longitude": 116.4,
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
        for target in (
            "mercury",
            "venus",
            "mars",
            "jupiter",
            "saturn",
            "uranus",
            "neptune",
            "pluto",
        ):
            assert f"{target}_solar_policy_unbent_ray" in source_contexts


def test_knowledge_catalog_payload_is_concise() -> None:
    """knowledge_catalog canonical response stays concise under 8 KiB."""
    payload = calculate_knowledge_registry()
    size = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    assert size < 8192, f"knowledge_catalog payload too large: {size} bytes"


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


def test_gender_output_values_and_summary_builders_are_canonical() -> None:
    """All gender-accepting tools emit canonical English gender enums and all summary tools define summary_builder."""
    allowed_genders = {"male", "female", "unknown"}
    gender_leaks: list[tuple[str, str, str]] = []
    missing_builders: list[str] = []

    for spec in CATALOG:
        args = dict(example_input(spec) or {})
        default_out = run_tool_api(spec.name, args)
        if "summary" in default_out and spec.summary_builder is None:
            missing_builders.append(spec.name)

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
        not missing_builders
    ), f"Summary-emitting tools without summary_builder: {missing_builders}"
    assert not gender_leaks, f"Non-canonical gender values emitted: {gender_leaks}"
