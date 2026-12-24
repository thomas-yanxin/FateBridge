"""End-to-end Agent workflow integration tests covering all first-principles upgrades."""

from __future__ import annotations

import json
from typing import Any

import pytest

import fatebridge


def _assert_no_prose_or_ranking_keys(payload: Any) -> None:
    """Recursively guard against prose summaries, probabilities, or subjective scores."""
    forbidden = {
        "summary",
        "advice",
        "suggestion",
        "recommendation",
        "probability",
        "likelihood",
        "rank",
        "overall_score",
        "lucky_score",
    }
    if isinstance(payload, dict):
        for key, val in payload.items():
            assert str(key) not in forbidden, f"Forbidden key {key!r} leaked"
            _assert_no_prose_or_ranking_keys(val)
    elif isinstance(payload, list):
        for item in payload:
            _assert_no_prose_or_ranking_keys(item)


def test_workflow_lunar_to_solar_batch_piping_and_leap_ambiguity() -> None:
    """Workflow 1: lunar_to_solar -> $from piping -> bazi_birth_chart + leap-month partial ambiguity."""
    piped_batch = fatebridge.batch(
        as_of="2026-10-12T12:00:00+08:00",
        calls=[
            {
                "id": "l2s",
                "tool": "lunar_to_solar",
                "arguments": {
                    "lunar_year": 1990,
                    "lunar_month": 4,
                    "lunar_day": 21,
                },
            },
            {
                "id": "bazi",
                "tool": "bazi_birth_chart",
                "arguments": {
                    "birth_date": {"$from": "l2s", "path": "solar_date"},
                    "birth_hour": 10,
                    "birth_minute": 30,
                    "birth_place": "北京",
                    "gender": "male",
                },
            },
        ],
    )
    assert piped_batch["status"] == "ok", piped_batch
    assert piped_batch["failed"] == 0
    results = {row["id"]: row["result"] for row in piped_batch["results"]}
    assert results["l2s"]["status"] == "complete"
    assert results["l2s"]["solar_date"] == "1990-05-15"
    assert results["bazi"]["four_pillars"]["day"]["stem"] == "庚"
    assert results["bazi"]["four_pillars"]["day"]["branch"] == "辰"

    # Leap-month year with omitted is_leap_month must return status="partial" + both candidates
    ambiguous = fatebridge.run(
        "lunar_to_solar",
        {"lunar_year": 2023, "lunar_month": 2, "lunar_day": 15},
    )
    assert ambiguous["status"] == "partial"
    assert ambiguous["leap_month_ambiguous"] is True
    assert ambiguous["solar_date"] is None
    assert len(ambiguous["candidates"]) == 2
    assert {c["solar_date"] for c in ambiguous["candidates"]} == {
        "2023-03-06",
        "2023-04-05",
    }
    assert [c["is_leap_month"] for c in ambiguous["candidates"]] == [False, True]
    _assert_no_prose_or_ranking_keys(ambiguous)


def test_workflow_cross_tradition_unknown_birth_time_never_fabricates_noon() -> None:
    """Workflow 2: single canonical birth_date_only subject runs across BaZi, Western, Vedic, and HD."""
    res = fatebridge.batch(
        as_of="2026-10-12T12:00:00+08:00",
        subjects={
            "client": {
                "gender": "female",
                "birth_date": "1990-05-15",
                "birth_time_unknown": True,
                "birth_place": "上海",
            }
        },
        calls=[
            {"id": "bz_chart", "tool": "bazi_birth_chart", "subject": "client"},
            {
                "id": "bz_luck",
                "tool": "bazi_timing",
                "subject": "client",
                "arguments": {"scope": "luck_cycles"},
            },
            {"id": "west", "tool": "astrology_chart", "subject": "client"},
            {"id": "vedic", "tool": "vedic_chart", "subject": "client"},
            {"id": "hd", "tool": "human_design", "subject": "client"},
        ],
    )
    assert res["status"] == "ok", res
    assert res["succeeded"] == 5
    shared = res.get("shared") or {}

    def _resolve(val: Any) -> Any:
        if isinstance(val, dict) and set(val) == {"$ref"}:
            return shared[str(val["$ref"]).removeprefix("#/shared/")]
        return val

    by_id = {row["id"]: row["result"] for row in res["results"]}

    assert by_id["bz_chart"]["four_pillars"]["hour"] is None
    assert (
        _resolve(by_id["bz_chart"]["coverage"])["mode"] == "three_pillars_hour_unknown"
    )
    assert (
        _resolve(by_id["bz_luck"]["coverage"])["mode"] == "three_pillars_hour_unknown"
    )

    # Western & Vedic must report status="partial" and never emit ascendant/house cusps from 12:00
    assert by_id["west"]["status"] == "partial"
    assert by_id["west"]["angles"] is None
    assert "ascendant" in by_id["west"]["unavailable_fields"]

    assert by_id["vedic"]["status"] == "partial"
    assert "ascendant" in by_id["vedic"]["unavailable_fields"]
    assert "rising_nakshatra" in by_id["vedic"]["unavailable_fields"]

    # Human Design omits birth-time-dependent gate/profile claims cleanly
    assert by_id["hd"]["status"] == "partial"
    assert by_id["hd"]["unavailable_fields"]


def test_workflow_birth_time_rectification_and_event_hits() -> None:
    """Workflow 3: birth_time_rectification emits structured candidate diff & event hits without scores."""
    out = fatebridge.run(
        "birth_time_rectification",
        {
            "birth_date": "1990-05-15",
            "gender": "male",
            "birth_place": "上海",
            "start_hour": 6,
            "end_hour": 13,
            "traditions": ["bazi", "ziwei", "western"],
            "use_true_solar_time": False,
            "life_events": [
                {"date": "2014-06-15", "label": "graduation"},
            ],
        },
        include=["candidates"],
    )
    assert out["status"] == "complete"
    assert [c["slot_id"] for c in out["candidates"]] == [
        "06:00",
        "08:00",
        "10:00",
        "12:00",
    ]
    assert isinstance(out["invariant_markers"], dict)
    assert "bazi" in out["invariant_markers"]
    assert "year_pillar" in out["invariant_markers"]["bazi"]

    axes = {ax["axis"]: ax for ax in out["discriminating_axes"]}
    assert "bazi.hour_pillar" in axes
    assert len(axes["bazi.hour_pillar"]["slot_values"]) == 4
    assert all(
        set(sv.keys()) == {"slot_id", "value"}
        for sv in axes["bazi.hour_pillar"]["slot_values"]
    )
    assert len(out["event_hits"]) == 1
    assert len(out["event_hits"][0]["candidate_hits"]) == 4
    _assert_no_prose_or_ranking_keys(out)


def test_workflow_almanac_window_structured_filtering() -> None:
    """Workflow 4: almanac_window filters date intervals strictly via structured rules."""
    out = fatebridge.run(
        "almanac_window",
        {
            "start_date": "2026-05-01",
            "end_date": "2026-05-10",
            "exclude_clash_branches": ["zi"],
            "jianchu_in": ["jian", "chu", "man", "ding", "cheng", "kai"],
        },
    )
    assert out["status"] == "complete"
    assert out["scanned_days_count"] == 10
    assert out["returned_count"] == len(out["days"])
    for day in out["days"]:
        assert day["clash_branch"] != "子"
        assert "date" in day
    _assert_no_prose_or_ranking_keys(out)


def test_workflow_extended_compatibility_via_shared_subjects_batch() -> None:
    """Workflow 5: shared subjects drive vedic, ziwei, and psychometrics comparison together."""
    answers_1 = {str(i): 5 if i % 2 else 2 for i in range(1, 33)}
    answers_2 = {str(i): 2 if i % 2 else 5 for i in range(1, 33)}
    res = fatebridge.batch(
        as_of="2026-10-12T12:00:00+08:00",
        subjects={
            "p1": {
                "gender": "male",
                "birth_date": "1990-05-15",
                "birth_hour": 10,
                "birth_minute": 30,
                "birth_place": "北京",
            },
            "p2": {
                "gender": "female",
                "birth_date": "1992-08-20",
                "birth_hour": 14,
                "birth_minute": 15,
                "birth_place": "上海",
            },
        },
        calls=[
            {"id": "vedic_c", "tool": "vedic_compatibility", "subjects": ["p1", "p2"]},
            {"id": "ziwei_c", "tool": "ziwei_compatibility", "subjects": ["p1", "p2"]},
            {
                "id": "psy_c",
                "tool": "psychometrics_compare",
                "arguments": {
                    "scale": "jungian_type",
                    "person1_answers": answers_1,
                    "person2_answers": answers_2,
                },
            },
        ],
    )
    assert res["status"] == "ok", res
    assert res["succeeded"] == 3
    by_id = {row["id"]: row["result"] for row in res["results"]}
    assert by_id["vedic_c"]["max_points"] == 36.0
    assert len(by_id["vedic_c"]["kootas"]) == 8
    assert len(by_id["ziwei_c"]["palace_overlay"]) == 3
    assert len(by_id["ziwei_c"]["person1_to_person2_flying_sihua"]) == 2
    assert by_id["psy_c"]["scale"] == "jungian_type"
    assert by_id["psy_c"]["structural_pairing"]
    assert json.dumps(by_id, ensure_ascii=False)


def test_workflow_cross_tradition_timeline_alignment() -> None:
    """Workflow 6: cross_tradition_timeline aligns events across traditions chronologically."""
    out = fatebridge.run(
        "cross_tradition_timeline",
        {
            "gender": "male",
            "birth_date": "1990-05-15",
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_place": "北京",
            "window_start": "2026-01-01",
            "window_end": "2026-12-31",
            "traditions": ["bazi", "ziwei", "western", "vedic"],
        },
    )
    assert out["status"] == "complete"
    assert out["events"]
    assert set(out["coverage"]["included_traditions"]) == {
        "bazi",
        "ziwei",
        "western",
        "vedic",
    }
    traditions_seen = {ev["tradition"] for ev in out["events"]}
    assert {"bazi", "ziwei", "vedic", "western"} <= traditions_seen
    kinds_seen = {ev["event_kind"] for ev in out["events"]}
    assert {"ziwei_decadal", "ziwei_yearly", "vimshottari_antardasha"} <= kinds_seen
    event_ats = [ev["at"] for ev in out["events"]]
    assert event_ats == sorted(event_ats)
    _assert_no_prose_or_ranking_keys(out)


def test_workflow_batch_shared_context_safety_and_geocentric_unknown_time() -> None:
    """Shared context never breaks hellenistic/unknown-time HD, and Western unknown-time accepts timezone alone."""
    res = fatebridge.batch(
        as_of="2026-10-12T12:00:00+08:00",
        subjects={
            "timed": {
                "gender": "male",
                "birth_date": "1990-05-15",
                "birth_hour": 10,
                "birth_minute": 30,
                "birth_place": "北京",
            },
            "unk_tz_only": {
                "gender": "female",
                "birth_date": "2024-03-20",
                "birth_time_unknown": True,
                "birth_timezone": "UTC",
            },
        },
        context={
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
            "analysis_hour": 12,
            "analysis_place": "北京",
        },
        calls=[
            {
                "id": "hellenistic",
                "tool": "western_specialized_chart",
                "subject": "timed",
                "arguments": {"chart_kind": "hellenistic"},
            },
            {"id": "hd_unk", "tool": "human_design", "subject": "unk_tz_only"},
            {"id": "astro_unk", "tool": "astrology_chart", "subject": "unk_tz_only"},
            {"id": "transit_unk", "tool": "transit_chart", "subject": "unk_tz_only"},
        ],
    )
    assert res["status"] == "ok", res
    assert res["failed"] == 0
    by_id = {row["id"]: row["result"] for row in res["results"]}
    assert by_id["astro_unk"]["status"] == "partial"
    assert by_id["astro_unk"]["angles"] is None
    assert by_id["astro_unk"]["person_info"]["birth_longitude"] is None
    assert by_id["astro_unk"]["person_info"]["birth_latitude"] is None
    assert by_id["transit_unk"]["status"] == "partial"
    assert by_id["transit_unk"]["house_emphasis"] is None

    rel = fatebridge.run(
        "relationship_chart",
        {
            "inner_birth_date": "2024-03-20",
            "inner_birth_time_unknown": True,
            "inner_birth_timezone": "UTC",
            "outer_birth_date": "1992-03-02",
            "outer_birth_time_unknown": True,
            "outer_birth_timezone": "UTC",
        },
    )
    assert rel["status"] == "partial"
    assert rel["relationship_profile"]["mode_status"] == "partial_birth_time_unknown"
    assert rel["coverage"]["inner_birth_time_unknown"] is True
    assert rel["coverage"]["outer_birth_time_unknown"] is True
    comp = fatebridge.run(
        "relationship_chart",
        {
            "relative_mode": "composite",
            "inner_birth_date": "2024-03-20",
            "inner_birth_time_unknown": True,
            "inner_birth_timezone": "UTC",
            "outer_birth_date": "1992-03-02",
            "outer_birth_time_unknown": True,
            "outer_birth_timezone": "UTC",
        },
    )
    assert comp["status"] == "partial"
    assert comp["chart"]["angles"] is None
    err = fatebridge.run(
        "relationship_chart",
        {
            "relative_mode": "timespace",
            "inner_birth_date": "2024-03-20",
            "inner_birth_time_unknown": True,
            "inner_birth_timezone": "UTC",
            "outer_birth_date": "1992-03-02",
            "outer_birth_time_unknown": True,
            "outer_birth_timezone": "UTC",
        },
    )
    assert err["error_code"] == "validation_error"
    assert err["issues"][0]["code"] == "missing_coordinates"
