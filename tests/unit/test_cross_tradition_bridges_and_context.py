"""First-principles regression tests: unified subject/context, epistemic envelope, and 3-axis cross-tradition bridges."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

import fatebridge
import fatebridge.api as api
from fatebridge.application.examples import example_input
from fatebridge.application.tool_catalog import all_catalog, get_spec


def _p1_subject_full() -> dict[str, object]:
    return {
        "name": "P1",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "gender": "male",
        "birth_place": "北京",
        "psychometrics": {
            "ipip_big_five": {"ratings": [4, 3, 4, 2, 5] * 10},
            "jungian_type": {"ratings": [5, 4, 2, 5] * 8},
        },
        "life_events": [
            {"date": "2018-06-15", "label": "graduation"},
            {"date": "2020-09-01", "label": "relocation"},
        ],
    }


def _p2_subject_full() -> dict[str, object]:
    return {
        "name": "P2",
        "birth_year": 1992,
        "birth_month": 3,
        "birth_day": 2,
        "birth_hour": 14,
        "birth_minute": 15,
        "gender": "female",
        "birth_place": "上海",
        "psychometrics": {
            "ipip_big_five": {"ratings": [3, 4, 4, 3, 4] * 10},
            "jungian_type": {"ratings": [2, 5, 4, 2] * 8},
        },
    }


def _assert_no_summary_or_subjective_scores(payload: object) -> None:
    """Assert deterministic fact-only boundary: no prose summary or subjective score keys."""
    if isinstance(payload, dict):
        assert "summary" not in payload
        assert "overall_score" not in payload
        assert "compatibility_score" not in payload
        for value in payload.values():
            _assert_no_summary_or_subjective_scores(value)
    elif isinstance(payload, list):
        for item in payload:
            _assert_no_summary_or_subjective_scores(item)


def test_unified_subject_and_context_single_batch() -> None:
    """One SubjectProfile + one AnalysisContext drives BaZi, Western, psychometrics, rectification, timeline, and profile."""
    batch = fatebridge.batch(
        [
            {"id": "bazi", "tool": "bazi_birth_chart", "subject": "p1"},
            {"id": "western", "tool": "astrology_chart", "subject": "p1"},
            {
                "id": "ipip",
                "tool": "ipip_big_five",
                "subject": "p1",
                "arguments": {"action": "score"},
            },
            {
                "id": "mbti",
                "tool": "jungian_type",
                "subject": "p1",
                "arguments": {"action": "score"},
            },
            {
                "id": "rect",
                "tool": "birth_time_rectification",
                "subject": "p1",
                "arguments": {"start_hour": 8, "end_hour": 12, "traditions": ["bazi"]},
            },
            {
                "id": "tl",
                "tool": "cross_tradition_timeline",
                "subject": "p1",
                "arguments": {"traditions": ["bazi", "western"]},
            },
            {
                "id": "prof",
                "tool": "cross_tradition_profile",
                "subject": "p1",
                "arguments": {"traditions": ["bazi", "western", "psychometrics"]},
            },
        ],
        subjects={"p1": _p1_subject_full()},
        context={
            "analysis_year": 2026,
            "analysis_place": "北京",
            "window_start": "2018-01-01",
            "window_end": "2026-12-31",
        },
        as_of="2026-06-15T12:00:00Z",
        format="json",
    )
    assert "error" not in batch, batch
    by_id = {row["id"]: row for row in batch["results"]}
    assert set(by_id) == {"bazi", "western", "ipip", "mbti", "rect", "tl", "prof"}
    for call_id, row in by_id.items():
        assert row["ok"] is True, (call_id, row)

    tl_obs = [
        ev
        for ev in by_id["tl"]["result"]["events"]
        if ev.get("tradition") == "observation"
    ]
    assert len(tl_obs) == 2
    assert {ev["facts"]["label"] for ev in tl_obs} == {"graduation", "relocation"}

    prof_res = by_id["prof"]["result"]
    assert prof_res["status"] == "complete"
    assert set(prof_res["traditions"]) >= {"bazi", "western", "psychometrics"}
    assert set(prof_res["structural_index"]["psychometric_scales"]) == {
        "ipip_big_five",
        "jungian_type",
    }
    assert prof_res["subject_profile"]["life_event_count"] == 2


def test_unified_pair_subjects_single_batch() -> None:
    """A single subjects pair drives bazi_compatibility, relationship_chart, psychometrics_compare, and cross_tradition_compatibility."""
    batch = fatebridge.batch(
        [
            {
                "id": "bazi_cmp",
                "tool": "bazi_compatibility",
                "subjects": ["p1", "p2"],
                "arguments": {"relationship_type": "marriage"},
            },
            {
                "id": "rel_chart",
                "tool": "relationship_chart",
                "subjects": ["p1", "p2"],
                "arguments": {"relative_mode": "compare"},
            },
            {
                "id": "psy_cmp",
                "tool": "psychometrics_compare",
                "subjects": ["p1", "p2"],
                "arguments": {"scale": "jungian_type"},
            },
            {
                "id": "cross_cmp",
                "tool": "cross_tradition_compatibility",
                "subjects": ["p1", "p2"],
                "arguments": {
                    "relationship_type": "marriage",
                    "traditions": ["bazi", "western", "psychometrics"],
                },
            },
        ],
        subjects={"p1": _p1_subject_full(), "p2": _p2_subject_full()},
        as_of="2026-06-15T12:00:00Z",
        format="json",
    )
    assert "error" not in batch, batch
    by_id = {row["id"]: row for row in batch["results"]}
    for call_id, row in by_id.items():
        assert row["ok"] is True, (call_id, row)

    cross_res = by_id["cross_cmp"]["result"]
    assert cross_res["status"] == "complete"
    assert set(cross_res["traditions"]) == {"bazi", "western", "psychometrics"}
    assert set(cross_res["relationship_index"]["compared_psychometric_scales"]) == {
        "ipip_big_five",
        "jungian_type",
    }


def test_psychometrics_only_subject_and_error_edges() -> None:
    """Psychometrics-only subjects work on bridges/scales; missing requested scale yields structured error; list_items ignores missing answers."""
    psy_only_p1 = {
        "name": "Psy1",
        "psychometrics": {
            "ipip_big_five": {"ratings": [4, 3, 4, 2, 5] * 10},
        },
    }
    psy_only_p2 = {
        "name": "Psy2",
        "psychometrics": {
            "ipip_big_five": {"ratings": [3, 4, 3, 4, 3] * 10},
        },
    }

    batch = fatebridge.batch(
        [
            {
                "id": "ipip",
                "tool": "ipip_big_five",
                "subject": "p1",
                "arguments": {"action": "score"},
            },
            {
                "id": "list_only",
                "tool": "ipip_big_five",
                "subject": "p1",
                "arguments": {"action": "list_items"},
            },
            {
                "id": "missing_scale",
                "tool": "jungian_type",
                "subject": "p1",
                "arguments": {"action": "score"},
            },
            {
                "id": "cmp",
                "tool": "psychometrics_compare",
                "subjects": ["p1", "p2"],
                "arguments": {"scale": "ipip_big_five"},
            },
            {
                "id": "prof",
                "tool": "cross_tradition_profile",
                "subject": "p1",
                "arguments": {"traditions": ["bazi", "western", "psychometrics"]},
            },
            {
                "id": "pair_bridge",
                "tool": "cross_tradition_compatibility",
                "subjects": ["p1", "p2"],
                "arguments": {"traditions": ["bazi", "western", "psychometrics"]},
            },
        ],
        subjects={"p1": psy_only_p1, "p2": psy_only_p2},
        format="json",
    )
    by_id = {row["id"]: row for row in batch["results"]}
    assert by_id["ipip"]["ok"] is True
    assert by_id["list_only"]["ok"] is True
    assert by_id["list_only"]["result"]["mode"] == "list_items"

    assert by_id["missing_scale"]["ok"] is False
    issues = by_id["missing_scale"]["error"]["issues"]
    assert any(issue["code"] == "missing_subject_psychometrics" for issue in issues)

    assert by_id["cmp"]["ok"] is True
    assert by_id["cmp"]["result"]["status"] == "complete"

    prof = by_id["prof"]["result"]
    assert prof["status"] == "partial"
    assert "psychometrics" in prof["traditions"]
    unavail_prof = {row["tradition"] for row in prof["unavailable_traditions"]}
    assert {"bazi", "western"} <= unavail_prof

    pair = by_id["pair_bridge"]["result"]
    assert pair["status"] == "partial"
    assert "psychometrics" in pair["traditions"]
    unavail_pair = {row["tradition"] for row in pair["unavailable_traditions"]}
    assert {"bazi", "western"} <= unavail_pair


def test_epistemic_envelope_and_provenance_audit_layer() -> None:
    """Zero audit_provenance remains; provenance moves to audit; coverage/conflicts and result_status survive projection."""
    specs = all_catalog()
    assert len(specs) == 66
    for spec in specs:
        schema_json = json.dumps(spec.output_model.model_json_schema())
        assert "audit_provenance" not in schema_json, spec.name

    for tool_name, payload in [
        ("lunar_to_solar", {"lunar_year": 2023, "lunar_month": 2, "lunar_day": 15}),
        (
            "date_window_search",
            {
                "start_date": "2026-02-01",
                "end_date": "2026-02-10",
                "almanac": {"jianchu_in": ["cheng"]},
            },
        ),
        (
            "ipip_big_five",
            {"action": "score", "responses": {str(i): 3 for i in range(1, 51)}},
        ),
    ]:
        default_res = fatebridge.run(tool_name, payload, format="json")
        assert "provenance" not in default_res, (tool_name, default_res)
        assert "audit_provenance" not in default_res, (tool_name, default_res)
        audit_res = fatebridge.run(tool_name, payload, include=["audit"], format="json")
        assert "provenance" in audit_res, (tool_name, audit_res)
        assert "audit_provenance" not in audit_res, (tool_name, audit_res)

    ipip_partial = fatebridge.run(
        "ipip_big_five",
        {"action": "score", "responses": {str(i): 3 for i in range(1, 21)}},
        format="json",
    )
    assert ipip_partial["status"] == "insufficient_items"
    assert ipip_partial["coverage"]["mode"] == "questionnaire"
    assert ipip_partial["coverage"]["requested_analysis_status"] == "partial"
    assert len(ipip_partial["unavailable_fields"]) == 5

    ipip_proj = fatebridge.run(
        "ipip_big_five",
        {"action": "score", "responses": {str(i): 3 for i in range(1, 21)}},
        fields=["scale_id"],
        format="json",
    )
    assert "status" not in ipip_proj
    assert ipip_proj["run_metadata"]["result_status"] == "insufficient_items"

    cmp_partial = fatebridge.run(
        "psychometrics_compare",
        {
            "scale": "ipip_big_five",
            "person1_answers": {"1": 3, "2": 4},
            "person2_answers": {str(i): 4 for i in range(1, 51)},
        },
        format="json",
    )
    assert cmp_partial["status"] == "partial"
    assert cmp_partial["coverage"]["mode"] == "questionnaire_pair"
    assert len(cmp_partial["unavailable_fields"]) == 5

    cmp_proj = fatebridge.run(
        "psychometrics_compare",
        {
            "scale": "ipip_big_five",
            "person1_answers": {"1": 3, "2": 4},
            "person2_answers": {str(i): 4 for i in range(1, 51)},
        },
        fields=["scale_id"],
        format="json",
    )
    assert cmp_proj["run_metadata"]["result_status"] == "partial"

    bazi_cmp = fatebridge.run(
        "bazi_source_comparison",
        {
            "year_pillar": "丁未",
            "month_pillar": "癸卯",
            "day_pillar": "癸亥",
            "hour_pillar": "癸丑",
        },
        format="json",
    )
    assert bazi_cmp["status"] == "complete"
    assert any(
        c.get("conflict_id") == "bazi_strength_vs_classical"
        for c in bazi_cmp["conflicts"]
    )
    bazi_cmp_audit = fatebridge.run(
        "bazi_source_comparison",
        {
            "year_pillar": "丁未",
            "month_pillar": "癸卯",
            "day_pillar": "癸亥",
            "hour_pillar": "癸丑",
        },
        include=["audit"],
        format="json",
    )
    assert bazi_cmp_audit["coverage"]["mode"] == "classical_source_index"
    bazi_cmp_proj = fatebridge.run(
        "bazi_source_comparison",
        {
            "year_pillar": "丁未",
            "month_pillar": "癸卯",
            "day_pillar": "癸亥",
            "hour_pillar": "癸丑",
        },
        fields=["four_pillars"],
        format="json",
    )
    assert bazi_cmp_proj["run_metadata"]["has_conflicts"] is True


def test_three_axis_bridges_complete_partial_and_timeline_overlay() -> None:
    """Verify complete and degraded epistemic states and fact-only output for all 3 bridge tools."""
    prof_ex = example_input(get_spec("cross_tradition_profile"))
    prof_full = fatebridge.run("cross_tradition_profile", prof_ex, format="json")
    assert prof_full["status"] == "complete"
    assert "structural_index" in prof_full
    _assert_no_summary_or_subjective_scores(prof_full)

    prof_unk = fatebridge.run(
        "cross_tradition_profile",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_time_unknown": True,
            "gender": "male",
            "birth_place": "北京",
            "traditions": ["bazi", "ziwei", "western"],
        },
        format="json",
    )
    assert prof_unk["status"] == "partial"
    assert prof_unk["traditions"]["ziwei"]["status"] == "partial"

    compat_ex = example_input(get_spec("cross_tradition_compatibility"))
    compat_full = fatebridge.run(
        "cross_tradition_compatibility", compat_ex, format="json"
    )
    assert compat_full["status"] == "complete"
    assert "relationship_index" in compat_full
    _assert_no_summary_or_subjective_scores(compat_full)

    compat_unpaired = fatebridge.run(
        "cross_tradition_compatibility",
        {
            "relationship_type": "marriage",
            "person1_birth_year": 1990,
            "person1_birth_month": 5,
            "person1_birth_day": 15,
            "person1_birth_hour": 10,
            "person1_birth_minute": 30,
            "person1_gender": "male",
            "person1_birth_place": "北京",
            "person2_birth_year": 1992,
            "person2_birth_month": 3,
            "person2_birth_day": 2,
            "person2_birth_hour": 14,
            "person2_birth_minute": 15,
            "person2_gender": "female",
            "person2_birth_place": "上海",
            "person1_psychometrics": {"jungian_type": {"ratings": [4] * 32}},
            "traditions": ["bazi", "psychometrics"],
        },
        format="json",
    )
    assert compat_unpaired["status"] == "partial"
    unavail = {row["tradition"] for row in compat_unpaired["unavailable_traditions"]}
    assert "psychometrics" in unavail
    assert compat_unpaired["relationship_index"]["unpaired_psychometric_scales"] == [
        "jungian_type"
    ]
    assert "psychometrics.jungian_type" in compat_unpaired["unavailable_fields"]

    tl = fatebridge.run(
        "cross_tradition_timeline",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "gender": "male",
            "birth_place": "北京",
            "window_start": "2014-01-01",
            "window_end": "2014-12-31",
            "traditions": ["bazi"],
            "life_events": [{"date": "2014-06-15", "label": "graduation"}],
        },
        format="json",
    )
    obs = [ev for ev in tl["events"] if ev.get("tradition") == "observation"]
    assert len(obs) == 1
    assert obs[0]["event_kind"] == "life_event"
    assert obs[0]["at"] == "2014-06-15T00:00:00Z"
    assert obs[0]["facts"] == {"date": "2014-06-15", "label": "graduation"}


def test_cross_tradition_profile_delivers_degrees_within_angle_signs() -> None:
    result = fatebridge.run(
        "cross_tradition_profile",
        {
            "birth_year": 2000,
            "birth_month": 7,
            "birth_day": 20,
            "birth_hour": 17,
            "birth_minute": 42,
            "birth_timezone": "America/New_York",
            "birth_longitude": -73.98,
            "birth_latitude": 40.76,
            "traditions": ["western"],
        },
        format="json",
    )
    western = result["traditions"]["western"]
    assert western["ascendant"]["sign"] == "sagittarius"
    assert western["ascendant"]["degree_in_sign"] == pytest.approx(
        19.86379425, abs=1e-5
    )
    assert western["midheaven"]["sign"] == "libra"
    assert western["midheaven"]["degree_in_sign"] == pytest.approx(
        11.41090491, abs=1e-5
    )


@pytest.mark.parametrize(
    ("at", "event_kind", "field", "expected"),
    [
        ("2024-02-15T04:35:59Z", "firdaria_sub", "sub_planet", "saturn"),
        ("2024-02-15T04:36:00Z", "firdaria_sub", "sub_planet", "jupiter"),
        ("2024-07-20T21:41:59Z", "annual_profection", "age_years", 23),
        ("2024-07-20T21:42:00Z", "annual_profection", "age_years", 24),
    ],
)
def test_cross_tradition_timeline_excludes_periods_ending_at_window_start(
    at: str, event_kind: str, field: str, expected: str | int
) -> None:
    result = fatebridge.run(
        "cross_tradition_timeline",
        {
            "birth_date": "2000-07-20",
            "birth_hour": 17,
            "birth_minute": 42,
            "birth_timezone": "America/New_York",
            "birth_longitude": -73.98,
            "birth_latitude": 40.76,
            "window_start": at,
            "window_end": at,
            "traditions": ["western"],
        },
        format="json",
    )
    assert [
        event["facts"][field]
        for event in result["events"]
        if event["event_kind"] == event_kind
    ] == [expected]


def test_four_surface_parity_for_new_cross_tradition_bridges() -> None:
    """Verify Python SDK, REST API, and discover() metadata parity for the new cross-tradition bridges."""
    disc_compat = fatebridge.discover(
        intent="compatibility", detail="brief", format="json"
    )
    assert any(
        row["tool"] == "cross_tradition_compatibility" for row in disc_compat["tools"]
    )
    disc_natal = fatebridge.discover(intent="natal", detail="brief", format="json")
    assert any(row["tool"] == "cross_tradition_profile" for row in disc_natal["tools"])

    with TestClient(api.app) as client:
        for tool_name, endpoint in [
            ("cross_tradition_profile", "/api/profile/cross-tradition"),
            ("cross_tradition_compatibility", "/api/compatibility/cross-tradition"),
        ]:
            payload = example_input(get_spec(tool_name))
            py_out: dict[str, object] = fatebridge.run(
                tool_name, payload, format="json"
            )
            rest_resp = client.post(endpoint, json=payload, params={"format": "json"})
            assert rest_resp.status_code == 200, (tool_name, rest_resp.text)
            rest_out = rest_resp.json()
            assert rest_out["status"] == py_out["status"]
            assert rest_out["traditions"] == py_out["traditions"]
            if "structural_index" in py_out:
                assert rest_out["structural_index"] == py_out["structural_index"]
            if "relationship_index" in py_out:
                assert rest_out["relationship_index"] == py_out["relationship_index"]


def test_zero_copy_business_cache_preserves_view_isolation() -> None:
    """Shared business_cache avoids mutating cached results across callers or projections."""
    from fatebridge.application.execution import execute_with_receipt

    bazi_args = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "gender": "male",
        "birth_place": "北京",
    }
    batch_res = fatebridge.batch(
        [
            {
                "id": "pillars_only",
                "tool": "bazi_birth_chart",
                "arguments": bazi_args,
                "fields": ["four_pillars"],
            },
            {
                "id": "default_view",
                "tool": "bazi_birth_chart",
                "arguments": bazi_args,
            },
            {
                "id": "day_master_only",
                "tool": "bazi_birth_chart",
                "arguments": bazi_args,
                "fields": ["day_master"],
            },
        ],
        format="json",
    )
    by_id = {item["id"]: item["result"] for item in batch_res["results"]}
    assert set(by_id["pillars_only"]) - {"run_metadata"} == {"four_pillars"}
    assert "four_pillars" in by_id["default_view"]
    assert "day_master" in by_id["default_view"]
    assert (
        by_id["default_view"]["run_metadata"]["epistemic_class"]
        == "symbolic_calendrical"
    )
    assert set(by_id["day_master_only"]) - {"run_metadata"} == {"day_master"}

    spec = get_spec("bazi_birth_chart")
    assert spec is not None
    req = spec.request_model.model_validate(bazi_args)
    shared_cache: dict = {}
    first = execute_with_receipt(spec, req, business_cache=shared_cache)
    first.pop("four_pillars")
    first["mutated_root"] = True
    second = execute_with_receipt(spec, req, business_cache=shared_cache)
    assert "four_pillars" in second
    assert "mutated_root" not in second


def test_cross_tradition_hd_definition_and_bazi_pre_birth_window() -> None:
    prof = fatebridge.run(
        "cross_tradition_profile",
        {
            "birth_date": "1990-05-15",
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_place": "北京",
            "traditions": ["human_design"],
        },
        format="json",
    )
    assert prof["traditions"]["human_design"]["definition"] == "split"

    tl = fatebridge.run(
        "cross_tradition_timeline",
        {
            "birth_date": "2000-05-15",
            "birth_hour": 10,
            "birth_minute": 30,
            "gender": "male",
            "birth_place": "北京",
            "window_start": "1995-01-01",
            "window_end": "1999-12-31",
            "traditions": ["bazi"],
        },
        format="json",
    )
    assert tl["events"] == []
    assert any(
        item["tradition"] == "bazi" and item["reason"] == "window_precedes_birth"
        for item in tl["unavailable_traditions"]
    )


def test_profile_and_western_natal_keep_recorded_seconds() -> None:
    birth = dict(birth_date="2000-02-29", birth_place="南京", birth_time="08:58:40")
    profile = fatebridge.run(
        "cross_tradition_profile",
        birth | {"traditions": ["western", "bazi"]},
        format="json",
    )
    natal = fatebridge.run("astrology_chart", birth, format="json")
    minute = fatebridge.run(
        "astrology_chart", birth | {"birth_time": "08:58"}, format="json"
    )
    assert profile.get("status") == "complete"
    assert "08:58:40" in natal["person_info"]["birth_datetime"]
    asc = natal["angles"]["ascendant"]["longitude"]
    assert asc != minute["angles"]["ascendant"]["longitude"]
    west = profile["traditions"]["western"]
    assert west["ascendant"]["degree_in_sign"] == pytest.approx(asc % 30)


def test_uncertain_synastry_preserves_orb_range_in_compatibility() -> None:
    result = fatebridge.run(
        "cross_tradition_compatibility",
        dict(
            person1_birth_date="2000-02-29",
            person1_birth_place="南京",
            person1_birth_time_unknown=True,
            person2_birth_date="1997-11-03",
            person2_birth_place="西安",
            person2_birth_time="18:36",
            traditions=["western"],
        ),
        format="json",
    )
    aspects = result["traditions"]["western"]["tightest_aspects"]
    assert aspects
    for aspect in aspects:
        assert aspect["orb_range"]["min"] == aspect["orb"]
        assert aspect["orb_range"]["max"] >= aspect["orb"]


def test_compatibility_reports_each_actual_house_system() -> None:
    result = fatebridge.run(
        "cross_tradition_compatibility",
        dict(
            person1_birth_date="2000-02-29",
            person1_birth_time="08:58",
            person1_birth_timezone="Europe/Oslo",
            person1_birth_longitude=18.95,
            person1_birth_latitude=69.65,
            person2_birth_date="1997-11-03",
            person2_birth_place="西安",
            person2_birth_time="18:36",
            high_latitude_fallback="whole_sign",
            traditions=["western"],
        ),
        format="json",
    )
    west = result["traditions"]["western"]
    assert west["house_systems"] == {"person1": "whole_sign", "person2": "placidus"}
