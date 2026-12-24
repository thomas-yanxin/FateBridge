"""Unit tests for deterministic birth-time candidate diff and event rectification."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from pydantic import ValidationError

import fatebridge
from fatebridge.core.contracts.rectification import BirthTimeRectificationOutput
from fatebridge.core.rectification import (
    build_shichen_slots,
    compute_marker_diff,
    match_angle_transits,
    match_bazi_hour_pillar_relations,
    match_ziwei_liunian_sihua,
)
from fatebridge.core.requests.rectification import (
    BirthTimeRectificationRequest,
    RectificationEvent,
)
from fatebridge.services.rectification import calculate_birth_time_rectification


def test_rectification_request_module_has_zero_any() -> None:
    req_path = (
        Path(__file__).resolve().parents[2]
        / "src/fatebridge/core/requests/rectification.py"
    )
    tree = ast.parse(req_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        assert not (isinstance(node, ast.Name) and node.id == "Any")
        assert not (isinstance(node, ast.Attribute) and node.attr == "Any")


def test_rectification_request_validation() -> None:
    with pytest.raises(ValidationError) as bad_range:
        BirthTimeRectificationRequest(
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            birth_place="上海",
            start_hour=16,
            end_hour=10,
        )
    assert bad_range.value.errors()[0]["type"] == "invalid_hour_range"

    with pytest.raises(ValidationError):
        BirthTimeRectificationRequest(
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            birth_timezone="Asia/Shanghai",
            traditions=["western"],
        )

    with pytest.raises(ValidationError):
        BirthTimeRectificationRequest(
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            birth_place="上海",
            life_events=[RectificationEvent(date="2020-02-30", label="bad")],
        )

    with pytest.raises(ValidationError):
        BirthTimeRectificationRequest(
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            birth_place="上海",
            life_events=[
                RectificationEvent(date=f"{2010 + i}-01-01", label=f"e{i}")
                for i in range(11)
            ],
        )


def test_shichen_slot_generation_and_marker_diff() -> None:
    full_slots = build_shichen_slots(0, 23)
    assert [s["slot_id"] for s in full_slots] == [
        "00:00",
        "02:00",
        "04:00",
        "06:00",
        "08:00",
        "10:00",
        "12:00",
        "14:00",
        "16:00",
        "18:00",
        "20:00",
        "22:00",
        "23:30",
    ]
    assert full_slots[-1]["shichen"] == "晚子"
    partial_slots = build_shichen_slots(7, 14)
    assert [s["slot_id"] for s in partial_slots] == ["08:00", "10:00", "12:00", "14:00"]
    odd_single = build_shichen_slots(23, 23)
    assert [s["slot_id"] for s in odd_single] == ["23:30"]
    assert odd_single[0]["shichen"] == "晚子"

    invariant, discriminating = compute_marker_diff(
        ["00:00", "02:00"],
        [
            {"bazi": {"day_pillar": "庚辰", "hour_pillar": "丙子"}},
            {"bazi": {"day_pillar": "庚辰", "hour_pillar": "丁丑"}},
        ],
        [("bazi", "day_pillar"), ("bazi", "hour_pillar")],
    )
    assert invariant == {"bazi": {"day_pillar": "庚辰"}}
    assert len(discriminating) == 1
    assert discriminating[0]["axis"] == "bazi.hour_pillar"
    assert discriminating[0]["slot_values"] == [
        {"slot_id": "00:00", "value": "丙子"},
        {"slot_id": "02:00", "value": "丁丑"},
    ]


def test_pure_event_hit_primitives() -> None:
    bazi_hits = match_bazi_hour_pillar_relations("丙", "午", "庚", "子")
    rels = {h["relation"] for h in bazi_hits}
    assert "branch_clash" in rels
    assert "stem_overcoming" in rels

    angle_hits = match_angle_transits(
        {"jupiter": 91.2, "saturn": 200.0},
        asc_longitude=90.0,
        mc_longitude=25.0,
        orb_limit=2.0,
    )
    assert len(angle_hits) == 1
    assert angle_hits[0]["transit_body"] == "jupiter"
    assert angle_hits[0]["natal_angle"] == "ascendant"
    assert angle_hits[0]["aspect"] == "conjunction"
    assert angle_hits[0]["orb"] <= 2.0

    zw_hits = match_ziwei_liunian_sihua(
        {"lu": "天机", "quan": "天梁", "ke": "紫微", "ji": "太阴"},
        [
            {
                "palace_name": "命宫",
                "palace_branch": "寅",
                "stars_detail": [{"name": "天机"}],
            },
            {
                "palace_name": "财帛宫",
                "palace_branch": "戌",
                "stars_detail": [{"name": "太阴"}],
            },
        ],
        shen_branch="戌",
    )
    assert len(zw_hits) == 2
    assert zw_hits[0]["matched_targets"] == ["命宫"]
    assert zw_hits[1]["matched_targets"] == ["身宫"]


def test_rectification_all_traditions_and_events_strict_validation() -> None:
    req = BirthTimeRectificationRequest(
        name="校时测试",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_place="上海",
        gender="male",
        start_hour=6,
        end_hour=15,
        traditions=["bazi", "ziwei", "western", "human_design"],
        use_true_solar_time=False,
        life_events=[
            RectificationEvent(date="2014-06-15", label="graduation"),
            RectificationEvent(date="2020-09-01", label="career_shift"),
        ],
    )
    res = calculate_birth_time_rectification(**req.service_inputs())
    validated = BirthTimeRectificationOutput.model_validate(
        res, context={"full_result": True}
    )
    assert validated.status == "complete"
    assert res["unavailable_fields"] == []
    assert [c["slot_id"] for c in res["candidates"]] == [
        "06:00",
        "08:00",
        "10:00",
        "12:00",
        "14:00",
    ]
    assert res["search_window"]["candidate_count"] == 5

    # Verify structural markers exist for all 4 traditions in each candidate
    for cand in res["candidates"]:
        assert set(cand["bazi"]) >= {
            "hour_pillar",
            "hour_stem_ten_god",
            "dayun_direction",
            "dayun_start_age",
            "first_dayun",
        }
        assert set(cand["ziwei"]) >= {
            "ming_palace",
            "ming_main_stars",
            "shen_palace",
            "daxian_direction",
        }
        assert set(cand["western"]) >= {"asc_sign", "mc_sign", "moon_sign"}
        assert set(cand["human_design"]) >= {"type", "authority", "profile"}

    # Invariant vs discriminating axes are strictly disjoint
    inv_keys = {
        f"{trad}.{field}"
        for trad, fields in res["invariant_markers"].items()
        for field in fields
    }
    disc_keys = {d["axis"] for d in res["discriminating_axes"]}
    assert not (inv_keys & disc_keys)
    assert "bazi.hour_pillar" in disc_keys
    assert "western.asc_sign" in disc_keys
    assert "ziwei.ming_palace" in disc_keys

    # Event hits matrix covers every event x every candidate slot
    assert len(res["event_hits"]) == 2
    for ev_hit in res["event_hits"]:
        assert ev_hit["liunian_pillar"]
        assert ev_hit["ziwei_lunar_year_stem"]
        assert [s["slot_id"] for s in ev_hit["candidate_hits"]] == [
            "06:00",
            "08:00",
            "10:00",
            "12:00",
            "14:00",
        ]
        for slot_hit in ev_hit["candidate_hits"]:
            assert isinstance(slot_hit["bazi_hits"], list)
            assert isinstance(slot_hit["western_hits"], list)
            assert isinstance(slot_hit["ziwei_hits"], list)
            for w_hit in slot_hit["western_hits"]:
                assert w_hit["orb"] <= 2.0

    # Zero probabilities, ranking scores, or prose advice anywhere in output
    forbidden_keys = {
        "probability",
        "probabilities",
        "score",
        "scores",
        "rank",
        "ranking",
        "confidence",
        "summary",
        "advice",
    }

    def _walk_keys(obj: object) -> None:
        if isinstance(obj, dict):
            assert not (set(obj.keys()) & forbidden_keys)
            for val in obj.values():
                _walk_keys(val)
        elif isinstance(obj, list):
            for item in obj:
                _walk_keys(item)

    _walk_keys(res)


def test_rectification_unknown_gender_marks_partial_and_preserves_structural_diff() -> (
    None
):
    req = BirthTimeRectificationRequest(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_place="上海",
        gender="unknown",
        start_hour=0,
        end_hour=5,
        traditions=["bazi", "ziwei"],
        use_true_solar_time=False,
    )
    res = calculate_birth_time_rectification(**req.service_inputs())
    BirthTimeRectificationOutput.model_validate(res, context={"full_result": True})
    assert res["status"] == "partial"
    assert set(res["unavailable_fields"]) == {
        "bazi.dayun_start",
        "ziwei.daxian_direction",
    }
    assert [c["slot_id"] for c in res["candidates"]] == ["00:00", "02:00", "04:00"]
    for cand in res["candidates"]:
        assert cand["bazi"]["dayun_direction"] is None
        assert cand["ziwei"]["daxian_direction"] is None
        assert cand["ziwei"]["ming_palace"]


def test_rectification_vedic_tradition_and_excludes_moon_on_date_only_events() -> None:
    req = BirthTimeRectificationRequest(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_place="上海",
        gender="male",
        start_hour=6,
        end_hour=13,
        traditions=["western", "vedic"],
        life_events=[
            RectificationEvent(date="2014-06-15", label="graduation"),
        ],
    )
    res = calculate_birth_time_rectification(**req.service_inputs())
    BirthTimeRectificationOutput.model_validate(res, context={"full_result": True})
    assert res["status"] == "complete"
    assert res["traditions"] == ["western", "vedic"]
    for cand in res["candidates"]:
        assert set(cand["vedic"]) >= {
            "lagna_sign",
            "lagna_longitude",
            "rising_nakshatra",
            "moon_rashi",
            "moon_nakshatra",
            "moon_pada",
        }
    disc_axes = {d["axis"] for d in res["discriminating_axes"]}
    assert "vedic.lagna_sign" in disc_axes
    assert "vedic.rising_nakshatra" in disc_axes
    for slot_hit in res["event_hits"][0]["candidate_hits"]:
        for w_hit in slot_hit["western_hits"]:
            assert w_hit["transit_body"] != "moon"


def test_rectification_full_day_late_zi_and_lichun_split() -> None:
    full_res = calculate_birth_time_rectification(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_place="上海",
        gender="male",
        start_hour=0,
        end_hour=23,
        traditions=["bazi"],
        use_true_solar_time=False,
    )
    BirthTimeRectificationOutput.model_validate(full_res, context={"full_result": True})
    assert len(full_res["candidates"]) == 13
    assert full_res["candidates"][-1]["slot_id"] == "23:30"
    assert full_res["candidates"][-1]["shichen"] == "晚子"
    day_pillars = {c["bazi"]["day_pillar"] for c in full_res["candidates"]}
    assert len(day_pillars) == 2
    assert any(d["axis"] == "bazi.day_pillar" for d in full_res["discriminating_axes"])

    lichun_full = calculate_birth_time_rectification(
        birth_year=2024,
        birth_month=2,
        birth_day=4,
        birth_place="北京",
        gender="female",
        start_hour=0,
        end_hour=23,
        traditions=["bazi"],
        use_true_solar_time=False,
    )
    BirthTimeRectificationOutput.model_validate(
        lichun_full, context={"full_result": True}
    )
    lichun_axes = {d["axis"] for d in lichun_full["discriminating_axes"]}
    assert {"bazi.year_pillar", "bazi.month_pillar", "bazi.day_pillar"} <= lichun_axes
    ym_pairs = {
        (c["bazi"]["year_pillar"], c["bazi"]["month_pillar"])
        for c in lichun_full["candidates"]
    }
    assert ("癸卯", "乙丑") in ym_pairs
    assert ("甲辰", "丙寅") in ym_pairs

    lichun_win = calculate_birth_time_rectification(
        birth_year=2024,
        birth_month=2,
        birth_day=4,
        birth_place="北京",
        gender="female",
        birth_time_window=["15:00", "17:00"],
        traditions=["bazi"],
    )
    BirthTimeRectificationOutput.model_validate(
        lichun_win, context={"full_result": True}
    )
    win_ym = {
        (c["bazi"]["year_pillar"], c["bazi"]["month_pillar"])
        for c in lichun_win["candidates"]
    }
    assert ("癸卯", "乙丑") in win_ym
    assert ("甲辰", "丙寅") in win_ym


@pytest.mark.parametrize("use_true_solar_time", [False, True])
def test_rectification_keeps_both_utc_instants_and_event_rows(
    use_true_solar_time: bool,
) -> None:
    request = {
        "birth_date": "2024-11-03",
        "birth_timezone": "America/New_York",
        "birth_time_window": ["01:30", "01:30"],
        "birth_longitude": -73.98,
        "birth_latitude": 40.76,
        "use_true_solar_time": use_true_solar_time,
        "traditions": ["western"],
        "life_events": [{"date": "2025-08-09"}],
    }
    result = fatebridge.run("birth_time_rectification", request, include=["candidates"])
    candidates = result["candidates"]
    assert [row["local_datetime"] for row in candidates] == [
        "2024-11-03T01:30:00-04:00",
        "2024-11-03T01:30:00-05:00",
    ]
    ids = [row["slot_id"] for row in candidates]
    assert len(set(ids)) == 2
    assert [row["slot_id"] for row in result["event_hits"][0]["candidate_hits"]] == ids
    assert (
        abs(
            candidates[0]["western"]["mc_longitude"]
            - candidates[1]["western"]["mc_longitude"]
        )
        > 10
    )

    selected = fatebridge.run(
        "birth_time_rectification",
        request | {"birth_utc_offset": "-05:00"},
        include=["candidates"],
    )
    assert [row["local_datetime"] for row in selected["candidates"]] == [
        "2024-11-03T01:30:00-05:00"
    ]


def test_rectification_keeps_fold_inside_a_wider_shichen() -> None:
    result = fatebridge.run(
        "birth_time_rectification",
        {
            "birth_date": "2024-11-03",
            "birth_timezone": "America/New_York",
            "birth_time_window": ["01:45", "02:59"],
            "traditions": ["bazi"],
        },
        include=["candidates"],
    )
    clocks = [row["local_datetime"] for row in result["candidates"]]
    assert len(clocks) == 2
    assert [clock[-6:] for clock in clocks] == ["-04:00", "-05:00"]


@pytest.mark.parametrize(
    ("birth_date", "zone", "minute"),
    [
        ("2024-03-10", "America/New_York", "02:30"),
        ("2011-12-30", "Pacific/Apia", "11:00"),
    ],
)
def test_rectification_rejects_a_window_without_a_civil_instant(
    birth_date: str,
    zone: str,
    minute: str,
) -> None:
    result = fatebridge.run(
        "birth_time_rectification",
        {
            "birth_date": birth_date,
            "birth_timezone": zone,
            "birth_time_window": [minute, minute],
            "traditions": ["bazi"],
        },
    )
    assert result["issues"][0]["code"] == "nonexistent_local_time"


def test_rectification_keeps_event_with_a_nonexistent_noon() -> None:
    result = fatebridge.run(
        "birth_time_rectification",
        {
            "birth_date": "1999-01-15",
            "birth_timezone": "Africa/Khartoum",
            "birth_time_window": ["11:00", "11:00"],
            "gender": "male",
            "traditions": ["bazi"],
            "life_events": [{"date": "2000-01-15"}],
        },
    )
    assert result["status"] == "partial"
    event = result["event_hits"][0]
    assert event["date"] == "2000-01-15"
    assert event["anchor_status"] == "nonexistent_local_time"
    assert "candidate_hits" not in event
