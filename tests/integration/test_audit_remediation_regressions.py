"""Regression tests for all objective bugs found in the 2026-12-24 audit.

Tests assert independent invariants (zoneinfo conversions, per-minute scans,
direct-vs-batched parity, honest epistemic redaction, and CLI exit codes)
without freezing production output values.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import fatebridge
from fatebridge.core.contracts.bazi import BaziBirthChartOutput, BaziTimingOutput
from fatebridge.core.contracts.ziwei import ZiweiBirthChartOutput

CLI_CMD = [sys.executable, "-m", "fatebridge.cli"]


def _iso(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


# ---------------------------------------------------------------------------
# Priority #1 + Siblings: shared UTC instant & duplicate clock components
# ---------------------------------------------------------------------------


def test_shared_utc_instant_preserved_across_places_and_tools() -> None:
    utc_str = "2027-11-03T12:10:00Z"
    expected_utc = _iso(utc_str)
    places = [
        ("纽约", "America/New_York"),
        ("东京", "Asia/Tokyo"),
        ("上海", "Asia/Shanghai"),
    ]
    calls = []
    for i, (place, _) in enumerate(places):
        calls.append(
            {
                "id": f"shared_{i}",
                "tool": "transit_chart",
                "subject": "p",
                "arguments": {"analysis_place": place},
                "fields": ["analysis_datetime", "moon.longitude"],
            }
        )
        calls.append(
            {
                "id": f"explicit_{i}",
                "tool": "transit_chart",
                "subject": "p",
                "arguments": {"analysis_place": place, "analysis_datetime": utc_str},
                "fields": ["analysis_datetime", "moon.longitude"],
            }
        )
    # Non-analysis_datetime tools that DO accept analysis_timezone (Sibling 1A)
    for i, (place, _) in enumerate(places):
        calls.append(
            {
                "id": f"qimen_{i}",
                "tool": "qimen",
                "arguments": {"analysis_place": place},
                "fields": ["analysis_context.timezone", "day_ganzhi", "time_ganzhi"],
            }
        )
    res = fatebridge.batch(
        calls,
        subjects={
            "p": {
                "birth_date": "1991-11-03",
                "birth_time": "10:00",
                "birth_place": "上海",
                "gender": "male",
            }
        },
        context={"analysis_datetime": utc_str},
    )
    assert res["failed"] == 0, res
    by_id = {x["id"]: x["result"] for x in res["results"]}
    moon_lons = set()
    for i, (_, zone) in enumerate(places):
        shared = by_id[f"shared_{i}"]
        explicit = by_id[f"explicit_{i}"]
        assert shared == explicit
        assert _iso(shared["analysis_datetime"]) == expected_utc
        assert (
            shared["analysis_datetime"]
            == expected_utc.astimezone(ZoneInfo(zone)).isoformat()
        )
        moon_lons.add(round(shared["moon"]["longitude"], 9))
    assert len(moon_lons) == 1
    # All three qimen calls convert the same UTC instant into their respective local timezones.
    assert by_id["qimen_0"]["analysis_context"]["timezone"] == "America/New_York"
    assert by_id["qimen_1"]["analysis_context"]["timezone"] == "Asia/Tokyo"
    assert by_id["qimen_2"]["analysis_context"]["timezone"] == "Asia/Shanghai"
    q_hours = {by_id[f"qimen_{i}"]["time_ganzhi"] for i in range(3)}
    assert len(q_hours) == 3


def test_duplicate_minute_and_timezone_override_do_not_shift_or_crash() -> None:
    res = fatebridge.batch(
        [
            {
                "id": "tr0",
                "tool": "transit_chart",
                "subject": "p",
                "arguments": {},
                "fields": ["analysis_datetime"],
            },
            {
                "id": "tr1",
                "tool": "transit_chart",
                "subject": "p",
                "arguments": {"analysis_minute": 10},
                "fields": ["analysis_datetime"],
            },
            {
                "id": "tr2",
                "tool": "transit_chart",
                "subject": "p",
                "arguments": {"analysis_minute": 11},
                "fields": ["analysis_datetime"],
            },
            {
                "id": "wt0",
                "tool": "western_timing",
                "subject": "p",
                "arguments": {"techniques": ["profection", "transit"]},
                "fields": ["time_lords.annual_profection.activated_house"],
            },
            {
                "id": "wt1",
                "tool": "western_timing",
                "subject": "p",
                "arguments": {
                    "analysis_minute": 10,
                    "techniques": ["profection", "transit"],
                },
                "fields": ["time_lords.annual_profection.activated_house"],
            },
            {
                "id": "sr0",
                "tool": "western_return",
                "subject": "p",
                "arguments": {"return_type": "solar"},
                "fields": ["return_datetime"],
            },
            {
                "id": "sr1",
                "tool": "western_return",
                "subject": "p",
                "arguments": {"analysis_minute": 10, "return_type": "solar"},
                "fields": ["return_datetime"],
            },
            # Sibling 1B: analysis_timezone override alone under pinned UTC instant
            {
                "id": "fs_tz",
                "tool": "fengshui_flying_stars",
                "arguments": {"scope": "monthly", "analysis_timezone": "Asia/Tokyo"},
                "fields": ["status", "layers.monthly_stars.time_context.local_moment"],
            },
        ],
        subjects={
            "p": {
                "birth_date": "1991-11-03",
                "birth_time": "10:00",
                "birth_place": "上海",
                "gender": "male",
            }
        },
        context={
            "analysis_datetime": "2027-11-03T08:10:00-04:00",
            "analysis_timezone": "America/New_York",
        },
    )
    assert res["failed"] == 0, res
    by_id = {x["id"]: x["result"] for x in res["results"]}
    assert by_id["tr0"] == by_id["tr1"]
    assert _iso(by_id["tr2"]["analysis_datetime"]) == _iso("2027-11-03T08:11:00-04:00")
    assert by_id["wt0"] == by_id["wt1"]
    assert by_id["sr0"] == by_id["sr1"]
    assert by_id["fs_tz"]["status"] == "complete"
    assert _iso(
        by_id["fs_tz"]["layers"]["monthly_stars"]["time_context"]["local_moment"]
    ) == _iso("2027-11-03T08:10:00-04:00")


# ---------------------------------------------------------------------------
# Priority #2: explicit timezone preserved across layered coordinates
# ---------------------------------------------------------------------------


def test_explicit_context_and_subject_timezone_preserved_with_coords() -> None:
    split = fatebridge.batch(
        [
            {
                "id": "s",
                "tool": "suzhan",
                "arguments": {
                    "activity": "relocation",
                    "analysis_latitude": 34.05,
                    "analysis_longitude": -118.25,
                },
            },
            {
                "id": "l",
                "tool": "liuyao",
                "arguments": {
                    "coins": [7, 9, 6, 7, 8, 7],
                    "focus_line": 1,
                    "timing_days": 7,
                    "analysis_latitude": 34.05,
                    "analysis_longitude": -118.25,
                },
                "include": ["timing_candidates"],
            },
        ],
        context={
            "analysis_year": 2027,
            "analysis_month": 3,
            "analysis_day": 14,
            "analysis_hour": 9,
            "analysis_minute": 30,
            "analysis_timezone": "America/Los_Angeles",
        },
    )
    together = fatebridge.batch(
        [
            {
                "id": "s",
                "tool": "suzhan",
                "arguments": {
                    "activity": "relocation",
                    "analysis_year": 2027,
                    "analysis_month": 3,
                    "analysis_day": 14,
                    "analysis_hour": 9,
                    "analysis_minute": 30,
                    "analysis_timezone": "America/Los_Angeles",
                    "analysis_latitude": 34.05,
                    "analysis_longitude": -118.25,
                },
            },
            {
                "id": "l",
                "tool": "liuyao",
                "arguments": {
                    "coins": [7, 9, 6, 7, 8, 7],
                    "focus_line": 1,
                    "timing_days": 7,
                    "analysis_year": 2027,
                    "analysis_month": 3,
                    "analysis_day": 14,
                    "analysis_hour": 9,
                    "analysis_minute": 30,
                    "analysis_timezone": "America/Los_Angeles",
                    "analysis_latitude": 34.05,
                    "analysis_longitude": -118.25,
                },
                "include": ["timing_candidates"],
            },
        ],
    )
    assert split["failed"] == 0 and together["failed"] == 0
    s_by = {x["id"]: x["result"] for x in split["results"]}
    t_by = {x["id"]: x["result"] for x in together["results"]}
    assert s_by["s"]["analysis_context"]["timezone"] == "America/Los_Angeles"
    assert s_by["s"]["sukuyo"]["day_mansion"] == t_by["s"]["sukuyo"]["day_mansion"]
    assert (
        s_by["l"]["liuyao_evidence"]["timing_candidates"]["windows"][0]["start_at"]
        == t_by["l"]["liuyao_evidence"]["timing_candidates"]["windows"][0]["start_at"]
    )


def test_birth_split_timezone_and_coords_all_succeed() -> None:
    tools = [
        ("bazi_birth_chart", {"birth_longitude": -74.006}),
        ("ziwei_birth_chart", {"birth_longitude": -74.006}),
        ("astrology_chart", {"birth_longitude": -74.006, "birth_latitude": 40.7128}),
        ("vedic_chart", {"birth_longitude": -74.006, "birth_latitude": 40.7128}),
        ("guolao_chart", {"birth_longitude": -74.006, "birth_latitude": 40.7128}),
        (
            "cross_tradition_profile",
            {"birth_longitude": -74.006, "birth_latitude": 40.7128},
        ),
        (
            "birth_time_rectification",
            {
                "birth_longitude": -74.006,
                "birth_latitude": 40.7128,
                "traditions": ["bazi", "western"],
            },
        ),
    ]
    res = fatebridge.batch(
        [
            {"id": name, "tool": name, "subject": "p", "arguments": args}
            for name, args in tools
        ],
        subjects={
            "p": {
                "birth_date": "1992-05-12",
                "birth_time": "08:30",
                "birth_timezone": "America/New_York",
                "gender": "female",
            }
        },
    )
    assert res["failed"] == 0, [x for x in res["results"] if not x["ok"]]


# ---------------------------------------------------------------------------
# Secondary: almanac/date_window_search timezone, fengshui synthesis, modes
# ---------------------------------------------------------------------------


def test_calendar_window_tools_inherit_context_timezone_not_lunar_to_solar() -> None:
    res = fatebridge.batch(
        [
            {
                "id": "search",
                "tool": "date_window_search",
                "arguments": {
                    "start_date": "2027-03-14",
                    "end_date": "2027-03-14",
                    "granularity": "hour",
                    "almanac": {"hour_branch_in": ["丑"]},
                },
            },
            {
                "id": "almanac",
                "tool": "almanac_window",
                "arguments": {"start_date": "2027-03-14", "end_date": "2027-03-14"},
            },
            {
                "id": "l2s",
                "tool": "lunar_to_solar",
                "arguments": {"lunar_year": 2024, "lunar_month": 1, "lunar_day": 1},
            },
        ],
        context={"analysis_timezone": "America/Los_Angeles"},
    )
    assert res["failed"] == 0, res
    by_id = {x["id"]: x["result"] for x in res["results"]}
    assert by_id["search"]["timezone"] == "America/Los_Angeles"
    assert by_id["search"]["scanned_count"] == 23
    assert by_id["almanac"]["timezone"] == "America/Los_Angeles"
    # lunar_to_solar is a pure reference lookup; it must not inherit consultation timezone.
    assert by_id["l2s"]["solar_date"] == "2024-02-10"


def test_fengshui_assess_preserves_datetime_with_effective_year_and_monthly_overrides() -> (
    None
):
    ctx = {
        "analysis_datetime": "2027-06-20T09:30:00-07:00",
        "analysis_timezone": "America/Los_Angeles",
    }
    res = fatebridge.batch(
        [
            {"id": "base", "tool": "fengshui_assess", "arguments": {}},
            {
                "id": "year",
                "tool": "fengshui_assess",
                "arguments": {"effective_year": 2027},
            },
            {
                "id": "empty_monthly",
                "tool": "fengshui_assess",
                "arguments": {"monthly": {}},
            },
            {
                "id": "new_rule",
                "tool": "fengshui_assess",
                "arguments": {"monthly": {"hourly_dun_rule": "solstice_split"}},
            },
        ],
        context=ctx,
        hoist_shared=False,
    )
    assert res["failed"] == 0, res
    by_id = {x["id"]: x["result"] for x in res["results"]}
    for cid in ("base", "year", "empty_monthly", "new_rule"):
        assert by_id[cid]["status"] == "complete"
        assert set(by_id[cid]["coverage"]["implemented_layers"]) == {
            "annual_stars",
            "monthly_stars",
        }
    assert (
        by_id["new_rule"]["layers"]["monthly_stars"]["hourly_stars"][
            "center_star_number"
        ]
        == 6
    )


def test_mixed_batch_blocks_forbidden_context_fields_including_defaults() -> None:
    res = fatebridge.batch(
        [
            {
                "id": "meihua_exp",
                "tool": "meihua",
                "arguments": {
                    "mode": "explicit",
                    "casting": {
                        "method": "object_count",
                        "count": 13,
                        "hour_branch": "chou",
                    },
                },
            },
            {
                "id": "fs_house",
                "tool": "fengshui_flying_stars",
                "arguments": {
                    "scope": "house_chart",
                    "house": {"facing_degrees": 174, "north_reference": "magnetic"},
                    "period": {"event_year": 2018, "basis": "construction_completion"},
                },
            },
            {
                "id": "wl_age",
                "tool": "western_lifespan_technique",
                "subject": "p",
                "arguments": {"technique": "age_point"},
            },
            {
                "id": "we_mundane",
                "tool": "western_event_chart",
                "arguments": {"event_kind": "mundane_ingress"},
            },
            {
                "id": "wr_planet",
                "tool": "western_return",
                "subject": "p",
                "arguments": {"return_type": "planetary"},
            },
            {
                "id": "wt_prof",
                "tool": "western_timing",
                "subject": "p",
                "arguments": {"techniques": ["profection"]},
            },
            {
                "id": "wp_sec",
                "tool": "western_progression",
                "subject": "p",
                "arguments": {"technique": "secondary_progression"},
            },
        ],
        subjects={
            "p": {
                "birth_date": "1991-11-03",
                "birth_time": "10:00",
                "birth_place": "上海",
                "gender": "male",
            }
        },
        context={
            "analysis_datetime": "2027-06-20T09:30:00-07:00",
            "analysis_place": "Los Angeles, CA",
            "window_start": "2027-01-01",
            "window_end": "2027-12-31",
        },
    )
    assert res["failed"] == 0, [x for x in res["results"] if not x["ok"]]

    # Mode supplied via defaults must also trigger batch_context_fields.
    res_def = fatebridge.batch(
        [
            {
                "id": "mh_def",
                "tool": "meihua",
                "arguments": {
                    "casting": {
                        "method": "object_count",
                        "count": 13,
                        "hour_branch": "chou",
                    }
                },
            }
        ],
        defaults={"mode": "explicit"},
        context={"analysis_datetime": "2027-06-20T09:30:00-07:00"},
    )
    assert res_def["failed"] == 0, res_def


# ---------------------------------------------------------------------------
# Priority #3 + Siblings: BaZi windows, Lichun, 22:51 gap, handoff, timeline
# ---------------------------------------------------------------------------


def test_bazi_single_shichen_dayun_uncertainty_and_cross_shichen_scoping() -> None:
    base = {
        "birth_date": "1992-05-12",
        "birth_timezone": "Asia/Shanghai",
        "birth_place": "上海",
        "gender": "female",
    }
    # 08:00-08:20 spans 辛丑 (08:00-08:08) and 壬寅 (08:09-08:20) at 2024-08-11 12:00.
    bc = fatebridge.run(
        "bazi_birth_chart",
        {
            **base,
            "birth_time_window": ["08:00", "08:20"],
            "analysis_year": 2024,
            "analysis_month": 8,
            "analysis_day": 11,
        },
        include=["*"],
    )
    BaziBirthChartOutput.model_validate(bc, context={"full_result": True})
    assert bc["status"] == "partial"
    assert bc["timing_overview"]["dayun"]["status"] == "dayun_boundary_uncertain"
    assert bc["timing_overview"]["dayun"]["current_dayun"] is None
    assert bc["timing_overview"]["dayun"]["start"] is None
    assert bc["timing_overview"]["dayun"]["first_dayun"]["start"] is None
    assert "08:00-08:20" in bc["person_info"]["birth_datetime"]

    for scope in ("luck_cycles", "comprehensive"):
        bt = fatebridge.run(
            "bazi_timing",
            {
                **base,
                "birth_time_window": ["08:00", "08:20"],
                "scope": scope,
                "analysis_year": 2024,
                "analysis_month": 8,
                "analysis_day": 11,
                "analysis_hour": 12,
            },
            include=["*"],
        )
        if scope == "comprehensive":
            BaziTimingOutput.model_validate(bt, context={"full_result": True})
        assert bt["status"] == "partial"
        assert bt["dayun"]["status"] == "dayun_boundary_uncertain"
        assert bt["dayun"]["current_dayun"] is None
        assert bt["dayun"]["start"] is None
        assert bt["dayun"]["end"] is None
        assert bt["dayun"]["first_dayun"]["start"] is None
        assert "dayun.current_dayun" in bt["unavailable_fields"]
        assert "08:00-08:20" in bt["person_info"]["birth_datetime"]

    bt_monthly = fatebridge.run(
        "bazi_timing",
        {
            **base,
            "birth_time_window": ["08:00", "08:20"],
            "scope": "monthly",
            "analysis_year": 2024,
            "analysis_month": 8,
            "analysis_day": 11,
            "analysis_hour": 12,
        },
    )
    assert bt_monthly["status"] == "partial"
    assert "dayun_exact_onset_hour" in bt_monthly["unavailable_fields"]

    # Cross-shichen 08:40-09:05: every minute is 壬寅, must NOT inject 00:00/23:59 辛丑!
    multi = fatebridge.run(
        "bazi_timing",
        {
            **base,
            "birth_time_window": ["08:40", "09:05"],
            "scope": "luck_cycles",
            "analysis_year": 2024,
            "analysis_month": 8,
            "analysis_day": 11,
            "analysis_hour": 12,
        },
    )
    assert multi["dayun"]["status"] == "active"
    assert multi["dayun"]["current_dayun"] == "壬寅"
    assert multi["dayun"].get("candidates") is None
    assert multi["dayun"]["start"] is None


def test_window_gap_2251_lichun_minute_and_rectification_handoff() -> None:
    # 1. No missing minute (22:51) in Shanghai 22:40-23:05
    gap = fatebridge.run(
        "bazi_timing",
        {
            "birth_date": "1992-05-12",
            "birth_place": "上海",
            "gender": "female",
            "birth_time_window": ["22:40", "23:05"],
            "scope": "luck_cycles",
            "analysis_year": 2024,
        },
        include=["coverage"],
    )
    cands = gap["coverage"]["day_pillar_candidates"]
    assert cands[0]["clock_window"] == "22:40-22:50"
    assert cands[1]["clock_window"] == "22:51-23:05"

    # 2. Lichun 1992-02-04 21:48:16 inside ["21:00", "21:48"]
    lichun_bt = fatebridge.run(
        "bazi_timing",
        {
            "birth_date": "1992-02-04",
            "birth_place": "上海",
            "gender": "female",
            "birth_time_window": ["21:00", "21:48"],
            "use_true_solar_time": False,
            "scope": "luck_cycles",
            "analysis_year": 2027,
        },
    )
    assert lichun_bt["status"] == "partial"
    assert lichun_bt["dayun"]["direction"] is None
    dirs = {r["direction"] for r in lichun_bt["dayun_boundary_ranges"]}
    assert dirs == {"backward", "forward"}

    # 3. Urumqi default TST handoff parity between bazi_birth_chart and birth_time_rectification
    bz = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "1990-06-15",
            "birth_time_window": ["09:00", "10:50"],
            "birth_place": "乌鲁木齐",
        },
    )
    rc = fatebridge.run(
        "birth_time_rectification",
        {
            "birth_date": "1990-06-15",
            "birth_time_window": ["09:00", "10:50"],
            "birth_place": "乌鲁木齐",
            "traditions": ["bazi"],
        },
        include=["candidates"],
    )
    assert [c["shichen"] for c in bz["birth_time_window_candidates"]] == [
        c["shichen"] for c in rc["candidates"]
    ]


def test_timeline_prenatal_western_window_and_dst_utc_endpoints() -> None:
    # Prenatal window AND birth_time_unknown=True must both return unavailable with 0 events.
    for extra in (
        {"birth_time_window": ["08:00", "08:20"]},
        {"birth_time_unknown": True},
    ):
        tl_pre = fatebridge.run(
            "cross_tradition_timeline",
            {
                "birth_date": "1992-05-12",
                "birth_place": "上海",
                "gender": "female",
                "traditions": ["bazi", "ziwei", "western"],
                "window_start": "1990-01-01",
                "window_end": "1990-12-31",
                **extra,
            },
        )
        assert tl_pre["status"] == "unavailable"
        assert tl_pre["events"] == []
        assert all(
            u["reason"] == "window_precedes_birth"
            for u in tl_pre["unavailable_traditions"]
        )

    # Western annual profection conflict (House 1 vs House 12) must not collapse to 12.
    tl_prof = fatebridge.run(
        "cross_tradition_timeline",
        {
            "birth_date": "1991-11-03",
            "birth_time_window": ["18:50", "19:10"],
            "birth_place": "上海",
            "traditions": ["western"],
            "window_start": "2027-11-03T11:00:00Z",
            "window_end": "2027-11-03T11:01:00Z",
        },
    )
    assert "western.annual_profection" in tl_prof["unavailable_fields"]
    assert not [
        e for e in tl_prof["events"] if e.get("event_kind") == "annual_profection"
    ]

    # Western Firdaria conflict (Venus/Venus vs Sun/Mars) must not collapse.
    tl_fird = fatebridge.run(
        "cross_tradition_timeline",
        {
            "birth_date": "1990-06-15",
            "birth_time_window": ["18:50", "19:10"],
            "birth_timezone": "UTC",
            "birth_longitude": 0.0,
            "birth_latitude": 51.5,
            "traditions": ["western"],
            "window_start": "2000-06-15T05:10:00Z",
            "window_end": "2000-06-15T05:15:00Z",
        },
    )
    assert "western.firdaria" in tl_fird["unavailable_fields"]
    assert not [e for e in tl_fird["events"] if e.get("event_kind") == "firdaria_sub"]

    # DST spring gap and fall fold UTC endpoints succeed in birth-window mode.
    for ws, we in (
        ("2025-03-09T02:00:00Z", "2025-03-09T02:30:00Z"),
        ("2025-11-02T01:00:00Z", "2025-11-02T01:30:00Z"),
    ):
        tl_dst = fatebridge.run(
            "cross_tradition_timeline",
            {
                "birth_date": "1994-04-01",
                "birth_place": "纽约",
                "birth_timezone": "America/New_York",
                "birth_time_window": ["13:40", "13:50"],
                "traditions": ["western"],
                "window_start": ws,
                "window_end": we,
            },
        )
        assert "error" not in tl_dst
        assert tl_dst["status"] in {"complete", "partial"}


# ---------------------------------------------------------------------------
# Priority #4 + Siblings: ZiWei uncertainty, untimed context, downstream
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("birth_date", ["2024-02-10", "1992-02-04"])
def test_ziwei_unknown_matches_full_day_window_and_is_context_honest(
    birth_date: str,
) -> None:
    unk = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_date": birth_date,
            "birth_time_unknown": True,
            "birth_place": "北京",
            "gender": "female",
        },
        include=["*"],
    )
    win = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_date": birth_date,
            "birth_time_window": ["00:00", "23:59"],
            "birth_place": "北京",
            "gender": "female",
        },
        include=["*"],
    )
    ZiweiBirthChartOutput.model_validate(unk, context={"full_result": True})
    ZiweiBirthChartOutput.model_validate(win, context={"full_result": True})
    assert unk["status"] == win["status"] == "partial"
    assert unk["year_stem"] is None and win["year_stem"] is None
    assert unk["lunar_date"] is None and win["lunar_date"] is None
    assert unk["sihua"] is None and win["sihua"] is None
    assert unk["analysis_context"]["input_datetime"] is None
    assert unk["analysis_context"]["civil_instant_utc"] is None
    assert unk["calendar_basis"]["placement_datetime"] is None
    assert unk["calendar_basis"]["civil_instant_utc"] is None
    assert set(unk["unavailable_fields"]) == set(win["unavailable_fields"])

    # Downstream: ziwei_compatibility & cross_tradition_profile propagate uncertainty.
    compat = fatebridge.run(
        "ziwei_compatibility",
        {
            "person1_birth_date": birth_date,
            "person1_birth_time_unknown": True,
            "person1_birth_place": "北京",
            "person1_gender": "female",
            "person2_birth_date": "1992-07-20",
            "person2_birth_hour": 10,
            "person2_birth_place": "上海",
            "person2_gender": "male",
        },
    )
    assert compat["person_info"]["person1"]["year_stem"] is None
    assert compat["person_info"]["person1"]["lunar_date"] is None
    assert "person1.year_stem" in compat["unavailable_fields"]

    prof = fatebridge.run(
        "cross_tradition_profile",
        {
            "birth_date": birth_date,
            "birth_time_unknown": True,
            "birth_place": "北京",
            "gender": "female",
            "traditions": ["ziwei"],
        },
    )
    assert prof["traditions"]["ziwei"]["year_stem"] is None


def test_ziwei_sibling_boundaries_and_horoscope_person_info_honesty() -> None:
    # 1. Positive TST crossing forward to CNY (2024-02-09 Harbin)
    harbin = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_date": "2024-02-09",
            "birth_time_unknown": True,
            "birth_place": "哈尔滨",
            "gender": "female",
        },
    )
    assert harbin["year_stem"] is None
    assert harbin["lunar_date"] is None

    # 2. 23:34 Lichun crossing under year_boundary_policy="lichun" (2017-02-03 Beijing)
    lichun_23 = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_date": "2017-02-03",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "use_true_solar_time": False,
            "year_boundary_policy": "lichun",
            "gender": "female",
        },
    )
    assert lichun_23["year_stem"] is None

    # 3. Leap-month boundary (2023-03-22 Beijing, 闰二月初一)
    leap_zw = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_date": "2023-03-22",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "gender": "female",
        },
    )
    assert leap_zw["lunar_date"] is None

    # 4. Large negative TST (1990-05-15 Beijing DST): 亥时 must be present!
    dst_bj = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_date": "1990-05-15",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "gender": "female",
        },
    )
    assert "亥" in {c["shichen"] for c in dst_bj["candidates"]}

    # 5. ziwei_timing must not leak candidate-0 normalized_birth_datetime
    zt = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "2024-02-10",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "gender": "female",
            "analysis_year": 2026,
        },
        include=["*"],
    )
    assert "normalized_birth_datetime" not in zt["person_info"]


# ---------------------------------------------------------------------------
# Secondary: Polar isolation, relocated house receipts, election/horary DST
# ---------------------------------------------------------------------------


def test_polar_isolation_relocated_receipts_and_dst_event_offsets() -> None:
    # 69.65°N default isolates Western cleanly without crashing multi-tradition calls.
    for tool, extra in (
        ("cross_tradition_profile", {"traditions": ["bazi", "western"]}),
        (
            "cross_tradition_timeline",
            {
                "traditions": ["bazi", "western"],
                "window_start": "2026-01-01",
                "window_end": "2026-12-31",
            },
        ),
    ):
        res = fatebridge.run(
            tool,
            {
                "birth_date": "1989-09-12",
                "birth_time": "01:50",
                "birth_latitude": 69.65,
                "birth_longitude": 18.96,
                "birth_timezone": "Europe/Oslo",
                "gender": "male",
                **extra,
            },
        )
        assert res["status"] == "partial"
        assert any(
            u["tradition"] == "western"
            and u["reason"] == "high_latitude_houses_unavailable"
            for u in res["unavailable_traditions"]
        )

    # Explicit high_latitude_fallback="whole_sign" succeeds and discloses receipt.
    sr = fatebridge.run(
        "western_return",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:00",
            "birth_place": "北京",
            "return_type": "solar",
            "analysis_year": 2026,
            "analysis_latitude": 69.65,
            "analysis_longitude": 18.96,
            "analysis_timezone": "Europe/Oslo",
            "high_latitude_fallback": "whole_sign",
        },
    )
    assert sr["analysis_context"]["house_system"] == "whole_sign"
    assert sr["analysis_context"]["natal_house_system"] == "placidus"
    assert sr["analysis_context"]["high_latitude_fallback_applied"] is True
    assert sr["house_system"] == "whole_sign"
    assert sr["high_latitude_fallback_applied"] is True

    # DST fall-back election & horary emit distinct offset-aware analysis_datetime.
    for extra in (
        {"event_kind": "election", "topic_id": "general"},
        {"event_kind": "horary", "quesited_house": 7},
    ):
        d1 = fatebridge.run(
            "western_event_chart",
            {
                "analysis_year": 2024,
                "analysis_month": 11,
                "analysis_day": 3,
                "analysis_hour": 1,
                "analysis_minute": 30,
                "analysis_timezone": "America/New_York",
                "analysis_utc_offset": "-04:00",
                "analysis_longitude": -74.006,
                "analysis_latitude": 40.7128,
                **extra,
            },
        )
        d2 = fatebridge.run(
            "western_event_chart",
            {
                "analysis_year": 2024,
                "analysis_month": 11,
                "analysis_day": 3,
                "analysis_hour": 1,
                "analysis_minute": 30,
                "analysis_timezone": "America/New_York",
                "analysis_utc_offset": "-05:00",
                "analysis_longitude": -74.006,
                "analysis_latitude": 40.7128,
                **extra,
            },
        )
        assert (
            d1["analysis_context"]["analysis_datetime"] == "2024-11-03T01:30:00-04:00"
        )
        assert (
            d2["analysis_context"]["analysis_datetime"] == "2024-11-03T01:30:00-05:00"
        )


# ---------------------------------------------------------------------------
# Priority #5 + Siblings: CLI readback, summaries, exit codes, omitted views
# ---------------------------------------------------------------------------


def test_cli_readback_collision_summaries_exit_codes_and_omitted_views(
    tmp_path: Path,
) -> None:
    # 1. ID colliding with field name `dayun`: `--fields dayun` MUST equal `--fields *.dayun`.
    cap_req = tmp_path / "cap_req.json"
    cap_out = tmp_path / "cap.json"
    cap_req.write_text(
        json.dumps(
            {
                "calls": [
                    {
                        "id": "dayun",
                        "tool": "bazi_timing",
                        "subject": "p",
                        "arguments": {"analysis_year": 2026},
                    },
                    {
                        "id": "second",
                        "tool": "bazi_timing",
                        "subject": "p",
                        "arguments": {"analysis_year": 2039},
                    },
                ],
                "subjects": {
                    "p": {
                        "birth_date": "1992-05-12",
                        "birth_time": "08:30",
                        "birth_place": "上海",
                        "gender": "female",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    br = subprocess.run(
        [*CLI_CMD, "batch", "--request-file", str(cap_req), "--out", str(cap_out)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert br.returncode == 0
    r_bare = subprocess.run(
        [*CLI_CMD, "read", str(cap_out), "--fields", "dayun"],
        capture_output=True,
        text=True,
    )
    r_star = subprocess.run(
        [*CLI_CMD, "read", str(cap_out), "--fields", "*.dayun"],
        capture_output=True,
        text=True,
    )
    assert r_bare.returncode == 0 and r_star.returncode == 0
    d_bare = json.loads(r_bare.stdout)
    d_star = json.loads(r_star.stdout)
    assert set(d_bare) == {"dayun", "second"}
    assert "dayun" in d_bare["dayun"]
    assert set(d_bare["dayun"]) <= {"dayun", "run_metadata"}
    assert "person_info" not in d_bare["dayun"]
    assert d_bare == d_star

    # Ambiguous dotted path (dayun.status is valid as both prefixed and inner).
    r_amb = subprocess.run(
        [*CLI_CMD, "read", str(cap_out), "--fields", "dayun.status"],
        capture_output=True,
        text=True,
    )
    assert r_amb.returncode == 1
    assert json.loads(r_amb.stdout)["issues"][0]["code"] == "ambiguous_projection_path"

    # 2. stop_on_error reports skipped count and submitted total.
    stop_req = tmp_path / "stop_req.json"
    stop_out = tmp_path / "stop.json"
    stop_req.write_text(
        json.dumps(
            {
                "stop_on_error": True,
                "calls": [
                    {
                        "id": "a",
                        "tool": "place_lookup",
                        "arguments": {"query": "朝阳"},
                    },
                    {
                        "id": "b",
                        "tool": "place_lookup",
                        "arguments": {"bad_field": "x"},
                    },
                    {
                        "id": "c",
                        "tool": "place_lookup",
                        "arguments": {"query": "北京"},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    sr = subprocess.run(
        [*CLI_CMD, "batch", "--request-file", str(stop_req), "--out", str(stop_out)],
        capture_output=True,
        text=True,
    )
    summary = json.loads(sr.stdout)["summary"]
    assert summary["total"] == 3
    assert summary["ok"] == 1
    assert summary["failed"] == 1
    assert summary["skipped"] == 1
    assert summary["degraded_count"] == 1

    # 3. All-error saved file exits 1 with or without explicit call_ids.
    err_req = tmp_path / "err_req.json"
    err_out = tmp_path / "err.json"
    err_req.write_text(
        json.dumps(
            {
                "calls": [
                    {"id": "e1", "tool": "no_such_tool_1", "arguments": {}},
                    {"id": "e2", "tool": "no_such_tool_2", "arguments": {}},
                ]
            }
        ),
        encoding="utf-8",
    )
    subprocess.run(
        [*CLI_CMD, "batch", "--request-file", str(err_req), "--out", str(err_out)],
        capture_output=True,
        text=True,
    )
    r_err0 = subprocess.run(
        [*CLI_CMD, "read", str(err_out)], capture_output=True, text=True
    )
    r_err2 = subprocess.run(
        [*CLI_CMD, "read", str(err_out), "e1", "e2"], capture_output=True, text=True
    )
    assert r_err0.returncode == 1 and r_err2.returncode == 1

    # 4. Reading an unsaved omitted view fails with omitted_in_saved_payload.
    bz_file = tmp_path / "bz.json"
    bz_saved = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "1992-05-12",
            "birth_time": "08:30",
            "birth_place": "上海",
            "gender": "female",
        },
    )
    bz_file.write_text(json.dumps(bz_saved, ensure_ascii=False), encoding="utf-8")
    r_om = subprocess.run(
        [*CLI_CMD, "read", str(bz_file), "--fields", "timing_overview"],
        capture_output=True,
        text=True,
    )
    assert r_om.returncode == 1
    err_om = json.loads(r_om.stdout)
    assert err_om["issues"][0]["code"] == "omitted_in_saved_payload"
    assert err_om["issues"][0]["constraints"]["required_include"] == ["timing_overview"]

    # 5. Online projection preserves ambiguous/not_found in run_metadata.result_status.
    amb = fatebridge.run("place_lookup", {"query": "朝阳"}, fields=["candidates"])
    assert amb["run_metadata"]["result_status"] == "ambiguous"
