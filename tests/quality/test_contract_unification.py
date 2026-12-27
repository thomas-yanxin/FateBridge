"""Permanent quality gate locking in First-Principles Contract Unification invariants.

Prevents regressions across all registered FateBridge tools in:
1. Input JSON Schema strict `snake_case` property names & enum values + zero legacy fragmented input names.
2. Output Contracts strict `snake_case` static field names, zero gratuitous single-tool wrapper keys,
   and unified astrology entity fields (`id`, `longitude`, `degree_in_sign`, `cusp_longitude`, `sign_zh`,
   `label_zh`, `longitude_speed`).
3. Universal `batch.subjects` (`SubjectProfile`) & `batch.context` (`AnalysisContext`) interoperability
   across 16 diverse natal, timing, horary, divination, and fengshui tools.
"""

from __future__ import annotations

import re
import types
from collections.abc import Iterator
from typing import Annotated, Any, Literal, get_args, get_origin

import fatebridge
from fatebridge.application.batch import BatchRequest, execute_batch
from fatebridge.core.contracts.astro import (
    ChartProfile,
    LocalHouse,
    LocalObject,
    RelationshipProfile,
)
from fatebridge.core.contracts.jyotish import JyotishIndia, JyotishPoint, JyotishProfile
from fatebridge.core.contracts.western import WesternPoint
from fatebridge.core.contracts.western_events import ElectionPlanet, HoraryPlanet
from fatebridge.core.contracts.ziwei import ZiweiPalace, ZiweiReadingPalace
from fatebridge.core.fengshui.xuankong import XuankongNatalResult
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.utils.house_systems import HOUSE_SYSTEM_NAME_TO_LETTER

SNAKE_CASE_RE = re.compile(r"^[a-z][a-z0-9_]*$")

# Explicit external-standard / numeric string enum literals that legitimately
# do not start with a lowercase letter (e.g., library identifier "6tail",
# harmonic/dial angle strings "90"/"45"/"22.5").
ALLOWED_NON_SNAKE_ENUM_LITERALS: frozenset[str] = frozenset(
    {"6tail", "90", "45", "22.5"}
)

FORBIDDEN_LEGACY_INPUT_ENUMS: frozenset[str] = frozenset(
    {
        "Jupiter",
        "Sun",
        "Moon",
        "Mercury",
        "Venus",
        "Mars",
        "Saturn",
        "True Node",
        "Mean Node",
        "Tropic",
        "Tropical",
        "Sidereal",
        "Ptolemy",
        "Naibod",
        "Cardan",
        "Solar_Arc",
        "Van_Dam",
        "N",
        "NE",
        "E",
        "SE",
        "S",
        "SW",
        "W",
        "NW",
        "alcabitus",
        "astroapp_alchabitius",
        "fatebridge_mundane_semiarc",
    }
)

FORBIDDEN_LEGACY_INPUT_FIELDS: frozenset[str] = frozenset(
    {
        "return_place",
        "return_longitude",
        "return_latitude",
        "return_timezone",
        "question_year",
        "question_month",
        "question_day",
        "question_hour",
        "question_minute",
        "candidate_year",
        "candidate_month",
        "candidate_day",
        "candidate_hour",
        "candidate_minute",
        "timezone_name",
        "person1_zone",
        "person2_zone",
        "person1_date",
        "person2_date",
        "require_swiss_files",
        "orb",
    }
)

FORBIDDEN_SINGLE_TOOL_WRAPPER_KEYS: dict[str, tuple[str, ...]] = {
    "ziwei_birth_chart": ("ziwei_birth",),
    "ziwei_timing": ("ziwei_horoscope",),
    "vedic_chart": ("vedic_chart",),
    "vimshottari_dasha": ("vimshottari",),
    "guolao_chart": ("guolao",),
    "western_return": ("solar_return", "lunar_return"),
    "transit_chart": ("transit_chart",),
    "qimen": ("qimen",),
    "taiyi": ("taiyi",),
    "jinkou": ("jinkou",),
    "four_gua_combination": ("tongshefa",),
    "meihua": ("meihua",),
    "western_event_chart": ("election", "horary_chart"),
    "western_lifespan_technique": ("balbillus", "planetary_arc"),
}

FORBIDDEN_LEGACY_ASTRO_ENTITY_FIELDS: frozenset[str] = frozenset(
    {
        "point",
        "signlon",
        "sign_label",
        "point_label",
        "ayanamsha",
        "promittor",
        "orb_deg",
        "lon",
        "hsys",
        "zodiacal",
        "jieqi_year",
        "target_year_jieqi",
        "response_validity",
    }
)


def _walk_json_schema(
    node: Any,
    path: str = "",
) -> Iterator[tuple[str, str, str]]:
    """Yield `(kind, dotted_path, value)` for properties, enums, and consts."""
    if not isinstance(node, dict):
        return
    props = node.get("properties")
    if isinstance(props, dict):
        for prop_name, prop_schema in props.items():
            child_path = f"{path}.{prop_name}" if path else str(prop_name)
            yield ("property", child_path, str(prop_name))
            yield from _walk_json_schema(prop_schema, child_path)

    enum_values = node.get("enum")
    if isinstance(enum_values, list):
        for val in enum_values:
            if isinstance(val, str):
                yield ("enum", path, val)

    const_val = node.get("const")
    if isinstance(const_val, str):
        yield ("const", path, const_val)

    for sub_key, suffix in (("items", "[]"), ("additionalProperties", ".*")):
        sub = node.get(sub_key)
        if isinstance(sub, dict):
            yield from _walk_json_schema(sub, f"{path}{suffix}")

    for comb in ("anyOf", "oneOf", "allOf"):
        branches = node.get(comb)
        if isinstance(branches, list):
            for branch in branches:
                yield from _walk_json_schema(branch, path)

    defs = node.get("$defs")
    if isinstance(defs, dict):
        for def_name, def_schema in defs.items():
            yield from _walk_json_schema(def_schema, f"$defs.{def_name}")


def test_input_schemas_strict_snake_case_keys_enums_and_no_legacy_fields() -> None:
    """Every registered ToolSpec input schema uses strict snake_case properties & enums and zero legacy fields."""
    catalog = all_catalog()
    assert len(catalog) == 64

    non_snake_properties: list[tuple[str, str, str]] = []
    non_snake_enums: list[tuple[str, str, str]] = []
    forbidden_enum_hits: list[tuple[str, str, str]] = []
    legacy_field_hits: list[tuple[str, str, str]] = []

    for spec in catalog:
        schema = spec.request_model.model_json_schema()
        for kind, path, value in _walk_json_schema(schema):
            if kind == "property":
                if not SNAKE_CASE_RE.match(value):
                    non_snake_properties.append((spec.name, path, value))
                if value in FORBIDDEN_LEGACY_INPUT_FIELDS:
                    legacy_field_hits.append((spec.name, path, value))
            else:
                if value in FORBIDDEN_LEGACY_INPUT_ENUMS:
                    forbidden_enum_hits.append((spec.name, path, value))
                elif (
                    value not in ALLOWED_NON_SNAKE_ENUM_LITERALS
                    and not SNAKE_CASE_RE.match(value)
                ):
                    non_snake_enums.append((spec.name, path, value))

    assert (
        not non_snake_properties
    ), f"Non-snake_case input properties: {non_snake_properties}"
    assert (
        not forbidden_enum_hits
    ), f"Forbidden legacy input enum values: {forbidden_enum_hits}"
    assert not non_snake_enums, f"Non-snake_case input enum values: {non_snake_enums}"
    assert (
        not legacy_field_hits
    ), f"Legacy fragmented input field names still registered: {legacy_field_hits}"


def test_output_contracts_strict_snake_case_flat_envelopes_and_unified_astro_entities() -> (
    None
):
    """All output models enforce snake_case static fields, flat single-purpose envelopes, and unified astro entities."""
    catalog = all_catalog()
    by_name = {spec.name: spec for spec in catalog}

    non_snake_output_props: list[tuple[str, str, str]] = []
    for spec in catalog:
        schema = spec.output_model.model_json_schema()
        for kind, path, value in _walk_json_schema(schema):
            if kind == "property" and not SNAKE_CASE_RE.match(value):
                non_snake_output_props.append((spec.name, path, value))
    assert (
        not non_snake_output_props
    ), f"Non-snake_case output schema fields: {non_snake_output_props}"

    wrapper_violations: list[tuple[str, str]] = []
    for tool_name, forbidden_keys in FORBIDDEN_SINGLE_TOOL_WRAPPER_KEYS.items():
        spec = by_name[tool_name]
        top_fields = set(spec.output_model.model_fields)
        for wrapper_key in forbidden_keys:
            if wrapper_key in top_fields:
                wrapper_violations.append((tool_name, wrapper_key))
    assert (
        not wrapper_violations
    ), f"Gratuitous single-tool wrapper keys remain: {wrapper_violations}"

    from fatebridge.core.contracts.sanshi import LiurenChartOutput

    assert "liuren" not in LiurenChartOutput.model_fields

    # Vedic varga charts use lowercase d1..d60, never D1..D60.
    vedic_schema = by_name["vedic_chart"].output_model.model_json_schema()
    vedic_props = {
        value
        for kind, _, value in _walk_json_schema(vedic_schema)
        if kind == "property"
    }
    assert {"d1", "d9", "d10", "d60"} <= vedic_props
    assert not ({"D1", "D9", "D10", "D60"} & vedic_props)

    # Astrology entity contracts and Jyotish ayanamsa spelling use unified field names.
    for entity_cls in (
        WesternPoint,
        HoraryPlanet,
        ElectionPlanet,
        LocalObject,
        LocalHouse,
        JyotishPoint,
        JyotishIndia,
        JyotishProfile,
    ):
        fields = set(entity_cls.model_fields)
        legacy = fields & FORBIDDEN_LEGACY_ASTRO_ENTITY_FIELDS
        assert (
            not legacy
        ), f"{entity_cls.__name__} still defines legacy fields: {legacy}"

    # Legacy output compatibility duplicates must stay absent.
    for profile_cls in (ChartProfile, RelationshipProfile):
        legacy_profile_fields = set(profile_cls.model_fields) & {"hsys", "zodiacal"}
        assert (
            not legacy_profile_fields
        ), f"{profile_cls.__name__} still defines legacy fields: {legacy_profile_fields}"
    assert "stars" not in ZiweiPalace.model_fields
    assert "stars_detail" in ZiweiPalace.model_fields
    assert "stars" not in ZiweiReadingPalace.model_fields
    assert "chart" not in XuankongNatalResult.__annotations__
    assert "candidates" in XuankongNatalResult.__annotations__

    assert "id" in WesternPoint.model_fields
    assert "degree_in_sign" in WesternPoint.model_fields
    assert "longitude" in WesternPoint.model_fields
    assert "sign_zh" in WesternPoint.model_fields
    assert "label_zh" in WesternPoint.model_fields
    assert "longitude_speed" in HoraryPlanet.model_fields
    assert "longitude_speed" in ElectionPlanet.model_fields
    assert "longitude_speed" in JyotishPoint.model_fields
    assert "cusp_longitude" in LocalHouse.model_fields
    assert "ayanamsa" in JyotishIndia.model_fields


def test_universal_batch_subjects_and_context_interoperability_across_16_tools() -> (
    None
):
    """One canonical SubjectProfile + AnalysisContext drives 16 tools across all traditions with flat snake_case outputs."""
    specs = {spec.name: spec for spec in all_catalog()}
    batch_request = BatchRequest.model_validate(
        {
            "subjects": {
                "p1": {
                    "birth_year": 1990,
                    "birth_month": 5,
                    "birth_day": 15,
                    "birth_hour": 10,
                    "birth_minute": 30,
                    "gender": "male",
                    "birth_place": "北京",
                }
            },
            "context": {
                "analysis_year": 2026,
                "analysis_month": 10,
                "analysis_day": 12,
                "analysis_hour": 12,
                "analysis_place": "北京",
            },
            "as_of": "2026-10-12T04:00:00Z",
            "calls": [
                {"id": "bazi", "tool": "bazi_birth_chart", "subject": "p1"},
                {"id": "ziwei", "tool": "ziwei_birth_chart", "subject": "p1"},
                {"id": "heluo", "tool": "heluo", "subject": "p1"},
                {"id": "canping", "tool": "canping", "subject": "p1"},
                {"id": "vedic", "tool": "vedic_chart", "subject": "p1"},
                {"id": "dasha", "tool": "vimshottari_dasha", "subject": "p1"},
                {"id": "guolao", "tool": "guolao_chart", "subject": "p1"},
                {"id": "hd", "tool": "human_design", "subject": "p1"},
                {"id": "astro", "tool": "astrology_chart", "subject": "p1"},
                {
                    "id": "sr",
                    "tool": "western_return",
                    "subject": "p1",
                    "arguments": {"return_type": "solar"},
                },
                {
                    "id": "transit",
                    "tool": "transit_chart",
                    "subject": "p1",
                    "arguments": {"transit_bodies": ["jupiter"]},
                },
                {"id": "qimen", "tool": "qimen"},
                {"id": "liuyao", "tool": "liuyao"},
                {
                    "id": "horary",
                    "tool": "western_event_chart",
                    "arguments": {"event_kind": "horary"},
                },
                {"id": "minggua", "tool": "fengshui_minggua", "subject": "p1"},
                {
                    "id": "annual_stars",
                    "tool": "fengshui_flying_stars",
                    "arguments": {"scope": "annual"},
                },
            ],
        }
    )

    payload = execute_batch(specs, batch_request)
    assert payload["status"] == "ok", [
        (r["id"], r.get("error")) for r in payload["results"] if not r.get("ok")
    ]
    assert payload["succeeded"] == 16
    assert payload["failed"] == 0

    by_id = {entry["id"]: entry["result"] for entry in payload["results"]}
    assert all(entry["ok"] for entry in payload["results"])

    # Flat top-level shapes on single-purpose tools (no legacy wrapper keys)
    assert "ming_gong" in by_id["ziwei"] and "ziwei_birth" not in by_id["ziwei"]
    assert "charts" in by_id["vedic"] and "vedic_chart" not in by_id["vedic"]
    assert "d1" in by_id["vedic"]["charts"] and "D1" not in by_id["vedic"]["charts"]
    assert "current_major" in by_id["dasha"] and "vimshottari" not in by_id["dasha"]
    assert "bodies" in by_id["guolao"] and "guolao" not in by_id["guolao"]
    assert "ascendant" in by_id["sr"] and "solar_return" not in by_id["sr"]
    assert "aspects" in by_id["transit"] and "transit_chart" not in by_id["transit"]
    assert "palaces" in by_id["qimen"] and "qimen" not in by_id["qimen"]
    assert "significators" in by_id["horary"] and "horary_chart" not in by_id["horary"]

    # Every tool's returned keys are strict snake_case (except $ref / dynamic data keys)
    for call_id, result in by_id.items():
        if isinstance(result, dict):
            top_keys = [k for k in result if k != "run_metadata"]
            assert all(SNAKE_CASE_RE.match(k) for k in top_keys), (call_id, top_keys)


def _extract_property_enum_and_types(
    prop_schema: dict[str, Any],
) -> tuple[list[Any] | None, set[str]]:
    branches = prop_schema.get("anyOf") or prop_schema.get("oneOf") or [prop_schema]
    types: set[str] = set()
    enum_values: list[Any] | None = None
    for branch in branches:
        if not isinstance(branch, dict):
            continue
        btype = branch.get("type")
        if isinstance(btype, str):
            types.add(btype)
        if isinstance(branch.get("enum"), list):
            enum_values = branch["enum"]
    return enum_values, types


def test_gender_and_house_system_input_schemas_enforce_strict_canonical_enums() -> None:
    """Every public tool with gender or house_system enforces strict canonical enums with zero legacy aliases."""
    catalog = all_catalog()
    canonical_house_systems = set(HOUSE_SYSTEM_NAME_TO_LETTER)
    gender_tools_checked = 0
    house_system_tools_checked = 0

    for spec in catalog:
        props = spec.request_model.model_json_schema().get("properties", {})
        for prop_name, prop_schema in props.items():
            if prop_name == "gender" or prop_name.endswith("_gender"):
                gender_tools_checked += 1
                enum_values, types = _extract_property_enum_and_types(prop_schema)
                assert enum_values in (
                    ["male", "female", "unknown"],
                    ["male", "female"],
                ), (spec.name, prop_name, prop_schema)
                assert "integer" not in types and "boolean" not in types, (
                    spec.name,
                    prop_name,
                    types,
                )
            elif prop_name == "house_system":
                house_system_tools_checked += 1
                enum_values, types = _extract_property_enum_and_types(prop_schema)
                assert "integer" not in types, (spec.name, prop_schema)
                assert enum_values is not None and len(enum_values) >= 10, (
                    spec.name,
                    prop_schema,
                )
                assert all(
                    isinstance(v, str)
                    and SNAKE_CASE_RE.match(v)
                    and v in canonical_house_systems
                    for v in enum_values
                ), (spec.name, enum_values)

    assert gender_tools_checked >= 15
    assert house_system_tools_checked >= 15


def test_legacy_gender_and_house_system_inputs_fail_with_validation_error() -> None:
    """Legacy gender aliases and house_system codes/letters/Chinese names fail at validation."""
    base_bazi = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_place": "北京",
    }
    for bad_gender in ("男", "女", "m", "f", "1", True):
        err = fatebridge.run("bazi_birth_chart", {**base_bazi, "gender": bad_gender})
        assert err["error_code"] == "validation_error", (bad_gender, err)

    base_astro = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_place": "北京",
    }
    for bad_house in (3, "3", "P", "W", "Placidus", "普拉西德"):
        err_offline = fatebridge.run(
            "astrology_chart", {**base_astro, "house_system": bad_house}
        )
        assert err_offline["error_code"] == "validation_error", (bad_house, err_offline)
        err_timing = fatebridge.run(
            "western_timing", {**base_astro, "house_system": bad_house}
        )
        assert err_timing["error_code"] == "validation_error", (bad_house, err_timing)

    for bad_zodiac in ("Tropical", "Sidereal", "TROPICAL"):
        err_astro = fatebridge.run(
            "astrology_chart", {**base_astro, "zodiac_type": bad_zodiac}
        )
        assert err_astro["error_code"] == "validation_error", (bad_zodiac, err_astro)
        err_timing = fatebridge.run(
            "western_timing", {**base_astro, "zodiac_type": bad_zodiac}
        )
        assert err_timing["error_code"] == "validation_error", (bad_zodiac, err_timing)


def test_naming_unification_guards() -> None:
    """Permanent guards for semantic naming unification across all domains and discovery."""
    from fatebridge.core.contracts.bazi import (
        LunarCalendarTimeOutput,
        SolarTermsForYearOutput,
        SolarTermTimelineOutput,
    )
    from fatebridge.core.contracts.psychometrics import (
        EnneagramOutput,
        IpipBigFiveOutput,
        JungianTypeOutput,
        RomanticCompetenceOutput,
    )
    from fatebridge.core.contracts.western import NatalReference
    from fatebridge.core.fengshui.models import MingguaRequest
    from fatebridge.services.tool_catalog import get_spec

    # 1. Western house is integer and NatalReference.sect is flat string
    assert WesternPoint.model_fields["house"].annotation is not None
    assert "int" in str(WesternPoint.model_fields["house"].annotation)
    assert "int" in str(ElectionPlanet.model_fields["house"].annotation)
    assert "int" in str(LocalObject.model_fields["house"].annotation)
    assert "Literal" in str(NatalReference.model_fields["sect"].annotation)
    assert "sect_label" in NatalReference.model_fields

    # 2. Psychometrics response_diagnostics & no response_validity
    for model in (
        IpipBigFiveOutput,
        JungianTypeOutput,
        RomanticCompetenceOutput,
        EnneagramOutput,
    ):
        assert "response_diagnostics" in model.model_fields
        assert "response_validity" not in model.model_fields

    # 3. Calendar outputs: no person_info on lunar_calendar_time, unified solar_terms
    assert "person_info" not in LunarCalendarTimeOutput.model_fields
    assert "solar_terms" in SolarTermsForYearOutput.model_fields
    assert "solar_terms" in SolarTermTimelineOutput.model_fields

    # 4. Minggua uses effective_birth_year + canonical birth_year; Feng Shui views match; Sukuyo REST route unified
    assert "effective_birth_year" in MingguaRequest.model_fields
    assert "birth_year" in MingguaRequest.model_fields
    assert "annual_stars_details" in get_spec("fengshui_flying_stars").omit_views
    assert "monthly_stars_details" in get_spec("fengshui_flying_stars").omit_views
    assert get_spec("sukuyo_compatibility").rest_path == "/api/sukuyo/compatibility"

    # 5. Discovery: order-invariant shared_profiles, run_batch alias, and clear counts
    summary = fatebridge.discover(detail="summary")
    assert summary["counts"]["mcp_protocol_tools"] == 3
    assert summary["counts"]["mcp_capabilities"] == summary["counts"]["total"]
    assert "mcp" not in summary["counts"]

    batch_direct = fatebridge.discover(tool="batch")
    batch_alias = fatebridge.discover(tool="run_batch")
    assert batch_direct == batch_alias

    dice_first = fatebridge.discover(tools=["astrology_dice", "western_event_chart"])
    horary_first = fatebridge.discover(tools=["western_event_chart", "astrology_dice"])
    assert dice_first["shared_profiles"] == horary_first["shared_profiles"]


def _has_single_value_literal(annotation: Any) -> tuple[bool, Any]:
    origin = get_origin(annotation)
    if origin is Annotated:
        return _has_single_value_literal(get_args(annotation)[0])
    if origin is Literal:
        args = get_args(annotation)
        if len(args) == 1:
            return True, args
        return False, None
    union_origin = get_origin(int | str)
    if origin in (types.UnionType, union_origin):
        for branch in get_args(annotation):
            if branch is type(None):
                continue
            bad, val = _has_single_value_literal(branch)
            if bad:
                return True, val
    return False, None


def test_no_single_value_literal_zero_choice_request_fields() -> None:
    """Request contracts must not declare single-value Literal zero-choice fields."""
    offenders: list[tuple[str, str, Any]] = []
    for spec in all_catalog():
        for fname, fi in spec.request_model.model_fields.items():
            bad, val = _has_single_value_literal(fi.annotation)
            if bad:
                offenders.append((spec.name, fname, val))
    assert not offenders, f"Single-value Literal request fields found: {offenders}"


def test_timed_birth_input_symmetry() -> None:
    """Every timed birth or timezone-bearing request accepts symmetric shorthand/offset fields."""
    prefixes = ("", "person1_", "person2_", "inner_", "outer_")
    missing_birth_time: list[tuple[str, str]] = []
    missing_utc_offset: list[tuple[str, str]] = []
    for spec in all_catalog():
        fields = spec.request_model.model_fields
        for prefix in prefixes:
            if f"{prefix}birth_hour" in fields and f"{prefix}birth_time" not in fields:
                missing_birth_time.append((spec.name, f"{prefix}birth_time"))
            if (
                f"{prefix}birth_timezone" in fields
                and f"{prefix}birth_utc_offset" not in fields
            ):
                missing_utc_offset.append((spec.name, f"{prefix}birth_utc_offset"))
    assert (
        not missing_birth_time
    ), f"Timed birth tools missing birth_time: {missing_birth_time}"
    assert (
        not missing_utc_offset
    ), f"Birth-timezone tools missing birth_utc_offset: {missing_utc_offset}"

    spec_by_name = {spec.name: spec for spec in all_catalog()}
    single_cases: list[tuple[str, dict[str, object]]] = [
        (
            "cross_tradition_timeline",
            {
                "birth_date": "1992-05-15",
                "birth_time": "14:30",
                "birth_place": "北京",
                "window_start": "2026-01-01",
                "window_end": "2026-12-31",
            },
        ),
        (
            "human_design",
            {"birth_date": "1992-05-15", "birth_time": "14:30", "birth_place": "北京"},
        ),
        (
            "vedic_chart",
            {"birth_date": "1992-05-15", "birth_time": "14:30", "birth_place": "北京"},
        ),
        (
            "vimshottari_dasha",
            {
                "birth_date": "1992-05-15",
                "birth_time": "14:30",
                "birth_place": "北京",
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
            },
        ),
        (
            "guolao_chart",
            {"birth_date": "1992-05-15", "birth_time": "14:30", "birth_place": "北京"},
        ),
        (
            "liuren",
            {
                "mode": "yearly_timing",
                "birth_date": "1992-05-15",
                "birth_time": "14:30",
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
                "analysis_hour": 10,
                "analysis_place": "北京",
            },
        ),
        (
            "canping",
            {
                "birth_date": "1992-05-15",
                "birth_time": "14:30",
                "birth_place": "北京",
                "gender": "male",
            },
        ),
        (
            "heluo",
            {
                "birth_date": "1992-05-15",
                "birth_time": "14:30",
                "birth_place": "北京",
                "gender": "male",
            },
        ),
        (
            "fengshui_minggua",
            {"birth_date": "1992-05-15", "birth_time": "14:30", "birth_place": "北京"},
        ),
    ]
    for tool_name, payload in single_cases:
        model = spec_by_name[tool_name].request_model.model_validate(payload)
        assert getattr(model, "birth_hour") == 14, tool_name
        assert getattr(model, "birth_minute") == 30, tool_name
        if hasattr(model, "service_inputs"):
            assert "birth_time" not in model.service_inputs(), tool_name

    pair_cases: list[tuple[str, dict[str, object], tuple[str, str]]] = [
        (
            "bazi_compatibility",
            {
                "person1_birth_date": "1992-05-15",
                "person1_birth_time": "14:30",
                "person1_birth_place": "北京",
                "person2_birth_date": "1993-08-20",
                "person2_birth_time": "08:45",
                "person2_birth_place": "上海",
            },
            ("person1_", "person2_"),
        ),
        (
            "sukuyo_compatibility",
            {
                "person1_birth_date": "1992-05-15",
                "person1_birth_time": "14:30",
                "person1_birth_timezone": "Asia/Shanghai",
                "person2_birth_date": "1993-08-20",
                "person2_birth_time": "08:45",
                "person2_birth_timezone": "Asia/Shanghai",
            },
            ("person1_", "person2_"),
        ),
        (
            "vedic_compatibility",
            {
                "person1_birth_date": "1992-05-15",
                "person1_birth_time": "14:30",
                "person1_birth_place": "北京",
                "person2_birth_date": "1993-08-20",
                "person2_birth_time": "08:45",
                "person2_birth_place": "上海",
            },
            ("person1_", "person2_"),
        ),
        (
            "ziwei_compatibility",
            {
                "person1_birth_date": "1992-05-15",
                "person1_birth_time": "14:30",
                "person1_birth_place": "北京",
                "person2_birth_date": "1993-08-20",
                "person2_birth_time": "08:45",
                "person2_birth_place": "上海",
            },
            ("person1_", "person2_"),
        ),
        (
            "relationship_chart",
            {
                "inner_birth_date": "1992-05-15",
                "inner_birth_time": "14:30",
                "inner_birth_place": "北京",
                "outer_birth_date": "1993-08-20",
                "outer_birth_time": "08:45",
                "outer_birth_place": "上海",
            },
            ("inner_", "outer_"),
        ),
    ]
    for tool_name, payload, (p1, p2) in pair_cases:
        model = spec_by_name[tool_name].request_model.model_validate(payload)
        assert getattr(model, f"{p1}birth_hour") == 14, tool_name
        assert getattr(model, f"{p1}birth_minute") == 30, tool_name
        assert getattr(model, f"{p2}birth_hour") == 8, tool_name
        assert getattr(model, f"{p2}birth_minute") == 45, tool_name
        if hasattr(model, "service_inputs"):
            dumped = model.service_inputs()
            assert f"{p1}birth_time" not in dumped, tool_name
            assert f"{p2}birth_time" not in dumped, tool_name


def test_sukuyo_and_rectification_birth_utc_offset_execution() -> None:
    """Sukuyo compatibility and birth_time_rectification honor birth_utc_offset."""
    sukuyo_out = fatebridge.run(
        "sukuyo_compatibility",
        {
            "person1_birth_date": "2023-11-05",
            "person1_birth_time": "01:30",
            "person1_birth_timezone": "America/New_York",
            "person1_birth_utc_offset": "-05:00",
            "person2_birth_date": "1993-08-20",
            "person2_birth_time": "08:45",
            "person2_birth_timezone": "Asia/Shanghai",
            "person2_birth_utc_offset": "+08:00",
        },
        include=["calendar"],
    )
    assert sukuyo_out["person1"]["natal_su27"]
    assert sukuyo_out["person1"]["calendar"]["input_datetime"].endswith("-05:00")

    rect_out = fatebridge.run(
        "birth_time_rectification",
        {
            "birth_date": "2023-11-05",
            "birth_timezone": "America/New_York",
            "birth_utc_offset": "-05:00",
            "birth_time_window": ["01:00", "01:59"],
            "traditions": ["bazi"],
        },
        include=["candidates"],
    )
    assert rect_out["candidates"][0]["local_datetime"].endswith("-05:00")


def test_no_pre_1_0_pydantic_compat_aliases_or_deprecated_fields() -> None:
    """Pre-1.0 request/output contracts forbid Pydantic compat aliases and deprecated fields."""
    import ast
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    violations: list[str] = []
    forbidden_names = frozenset(
        {"AliasChoices", "validation_alias", "serialization_alias"}
    )
    for rel_dir in ("src/fatebridge/core/requests", "src/fatebridge/core/contracts"):
        for path in sorted((repo_root / rel_dir).rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and node.id in forbidden_names:
                    violations.append(
                        f"{path.relative_to(repo_root)}:{node.lineno}: {node.id}"
                    )
                elif isinstance(node, ast.keyword) and node.arg in forbidden_names:
                    violations.append(
                        f"{path.relative_to(repo_root)}:{node.lineno}: {node.arg}="
                    )
                elif (
                    isinstance(node, ast.keyword)
                    and node.arg == "deprecated"
                    and isinstance(node.value, ast.Constant)
                    and node.value.value is True
                ):
                    violations.append(
                        f"{path.relative_to(repo_root)}:{node.lineno}: deprecated=True"
                    )

    for spec in all_catalog():
        for model_label, model_cls in (
            ("request", spec.request_model),
            ("output", spec.output_model),
        ):
            assert model_cls is not None, (spec.name, model_label)
            for fname, fi in model_cls.model_fields.items():
                if fi.validation_alias is not None:
                    violations.append(
                        f"{spec.name}.{model_label}.{fname}: validation_alias={fi.validation_alias!r}"
                    )
                if fi.serialization_alias is not None:
                    violations.append(
                        f"{spec.name}.{model_label}.{fname}: serialization_alias={fi.serialization_alias!r}"
                    )
                if fi.deprecated:
                    violations.append(
                        f"{spec.name}.{model_label}.{fname}: deprecated={fi.deprecated!r}"
                    )

    assert (
        not violations
    ), f"Pre-1.0 Pydantic compat aliases/deprecations found: {violations}"
