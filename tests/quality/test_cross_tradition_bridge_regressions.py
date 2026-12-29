"""Regression tests for cross-tradition timelines, bridges, and compatibility tools."""

from __future__ import annotations

import fatebridge as fb

_A = {
    "birth_date": "1990-05-15",
    "birth_hour": 10,
    "birth_minute": 30,
    "birth_place": "北京",
    "gender": "male",
}
_B = {
    "birth_date": "1992-03-02",
    "birth_hour": 8,
    "birth_minute": 30,
    "birth_place": "北京",
    "gender": "female",
}


def _pair(a: dict[str, object] = _A, b: dict[str, object] = _B) -> dict[str, object]:
    return {f"person{i}_{k}": v for i, p in enumerate((a, b), 1) for k, v in p.items()}


def test_timeline_excludes_pre_birth_events() -> None:
    res = fb.run(
        "cross_tradition_timeline",
        {
            **_A,
            "traditions": ["western", "bazi", "vedic"],
            "window_start": "1989-01-01",
            "window_end": "1991-01-01",
        },
    )
    # Birth is 1990-05-15T01:30:00Z (China DST +09:00).
    for ev in res["events"]:
        end_or_at = ev.get("end_at") or ev["at"]
        assert end_or_at >= "1990-05-15T01:30:00Z", ev
        if ev["event_kind"] == "solar_return":
            assert ev["at"] >= "1990-05-15T01:30:00Z", ev


def test_timeline_ziwei_yearly_covers_final_fractional_second() -> None:
    t = "2026-02-16T15:59:59.500000Z"
    res = fb.run(
        "cross_tradition_timeline",
        {**_A, "traditions": ["ziwei"], "window_start": t, "window_end": t},
    )
    kinds = [ev["event_kind"] for ev in res["events"]]
    assert any("year" in k for k in kinds), res["events"]


def test_timeline_date_only_birth_day_with_ziwei_succeeds() -> None:
    res = fb.run(
        "cross_tradition_timeline",
        {
            **_A,
            "traditions": ["western", "ziwei", "bazi"],
            "window_start": "1990-05-15",
            "window_end": "1991-01-01",
        },
    )
    assert "error_code" not in res
    assert set(res["coverage"]["included_traditions"]) == {"western", "ziwei", "bazi"}


def test_timeline_discloses_default_shanghai_timezone() -> None:
    res = fb.run(
        "cross_tradition_timeline",
        {
            "birth_date": "1990-05-15",
            "birth_hour": 10,
            "gender": "male",
            "traditions": ["ziwei"],
            "window_start": "2026-01-01",
            "window_end": "2026-01-02",
        },
        include=["*"],
    )
    flags = (
        res.get("boundary_flags") or res.get("coverage", {}).get("boundary_flags") or []
    )
    warnings = res.get("run_metadata", {}).get("warnings") or []
    assert any(
        "timezone_defaulted_to_asia_shanghai" in x for x in (*flags, *warnings)
    ), (
        res.get("coverage"),
        res.get("run_metadata"),
    )


def test_psychometrics_only_bridge_no_shanghai_timezone_flag() -> None:
    p = {"jungian_type": {"ratings": [4] * 32}}
    prof = fb.run(
        "cross_tradition_profile",
        {"psychometrics": p, "traditions": ["psychometrics"]},
        include=["*"],
    )
    prof_flags = (
        prof.get("boundary_flags")
        or (prof.get("coverage") or {}).get("boundary_flags")
        or []
    )
    assert not any(
        "timezone_defaulted_to_asia_shanghai" in str(f) for f in prof_flags
    ), prof_flags

    comp = fb.run(
        "cross_tradition_compatibility",
        {
            "person1_psychometrics": p,
            "person2_psychometrics": p,
            "traditions": ["psychometrics"],
        },
        include=["*"],
    )
    comp_flags = (
        comp.get("boundary_flags")
        or (comp.get("coverage") or {}).get("boundary_flags")
        or []
    )
    assert not any(
        "timezone_defaulted_to_asia_shanghai" in str(f) for f in comp_flags
    ), comp_flags


def test_compatibility_brief_mentions_birth_time_window() -> None:
    brief = fb.discover(
        tools=["bazi_compatibility", "vedic_compatibility", "ziwei_compatibility"],
        detail="brief",
    )
    for tool in brief["tools"]:
        constraints = " ".join(tool["input"].get("constraints", ()))
        assert "person1_birth_time_window" in constraints, (tool["tool"], constraints)
        assert "person2_birth_time_window" in constraints, (tool["tool"], constraints)


def test_partner_validation_errors_preserve_prefix_and_issues() -> None:
    for tool in ("vedic_compatibility", "ziwei_compatibility"):
        res = fb.run(tool, {**_pair(), "person2_birth_utc_offset": "+05:00"})
        assert res["error_code"] == "validation_error"
        assert res["issues"][0]["path"] == "person2_birth_utc_offset", (tool, res)

    sk = fb.run(
        "sukuyo_compatibility",
        {
            "person1_birth_date": "1990-05-15",
            "person2_birth_date": "1992-03-02",
            "person2_birth_timezone": "Invalid/Zone",
        },
    )
    assert sk["error_code"] == "validation_error"
    assert sk.get("issues"), sk
    assert sk["issues"][0]["path"] == "person2_birth_timezone", sk

    # Ziwei partner window with mismatched offset must preserve person2_ prefix.
    p2_win = fb.run(
        "ziwei_compatibility",
        {
            "person1_birth_date": _A["birth_date"],
            "person1_birth_hour": _A["birth_hour"],
            "person1_birth_minute": _A["birth_minute"],
            "person1_birth_place": _A["birth_place"],
            "person1_gender": _A["gender"],
            "person2_birth_date": _B["birth_date"],
            "person2_birth_time_window": ["08:00", "08:30"],
            "person2_birth_place": _B["birth_place"],
            "person2_birth_utc_offset": "+05:00",
            "person2_gender": _B["gender"],
        },
    )
    assert p2_win["error_code"] == "validation_error", p2_win
    assert p2_win["issues"][0]["path"] == "person2_birth_utc_offset", p2_win

    # Nonexistent DST spring-forward window for partner 2 must preserve person2_ prefix.
    p2_gap = fb.run(
        "ziwei_compatibility",
        {
            "person1_birth_date": _A["birth_date"],
            "person1_birth_hour": _A["birth_hour"],
            "person1_birth_minute": _A["birth_minute"],
            "person1_birth_place": _A["birth_place"],
            "person1_gender": _A["gender"],
            "person2_birth_date": "2023-03-12",
            "person2_birth_time_window": ["02:00", "02:30"],
            "person2_birth_timezone": "America/New_York",
            "person2_gender": _B["gender"],
        },
    )
    assert p2_gap["error_code"] == "validation_error", p2_gap
    assert p2_gap["issues"][0]["path"] == "person2_birth_utc_offset", p2_gap

    # Adding explicit -05:00 to partner 2 spring-forward gap must still report person2_birth_utc_offset.
    p2_gap_off = fb.run(
        "ziwei_compatibility",
        {
            "person1_birth_date": _A["birth_date"],
            "person1_birth_hour": _A["birth_hour"],
            "person1_birth_minute": _A["birth_minute"],
            "person1_birth_place": _A["birth_place"],
            "person1_gender": _A["gender"],
            "person2_birth_date": "2023-03-12",
            "person2_birth_time_window": ["02:00", "02:30"],
            "person2_birth_timezone": "America/New_York",
            "person2_birth_utc_offset": "-05:00",
            "person2_gender": _B["gender"],
        },
    )
    assert p2_gap_off["error_code"] == "validation_error", p2_gap_off
    assert p2_gap_off["issues"][0]["path"] == "person2_birth_utc_offset", p2_gap_off

    # F16 with Beijing birth hour 08 must clamp date-only window cleanly.
    f16_08 = fb.run(
        "cross_tradition_timeline",
        {
            **_A,
            "birth_hour": 8,
            "traditions": ["western", "ziwei", "bazi"],
            "window_start": "1990-05-15",
            "window_end": "1991-01-01",
        },
    )
    assert "error_code" not in f16_08, f16_08
    assert set(f16_08["coverage"]["included_traditions"]) == {
        "western",
        "ziwei",
        "bazi",
    }

    # F16 with naive datetime window_start="1990-05-15T00:00:00" must clamp cleanly.
    f16_naive = fb.run(
        "cross_tradition_timeline",
        {
            **_A,
            "birth_hour": 10,
            "traditions": ["western", "ziwei", "bazi"],
            "window_start": "1990-05-15T00:00:00",
            "window_end": "1991-01-01",
        },
    )
    assert "error_code" not in f16_naive, f16_naive
    assert set(f16_naive["coverage"]["included_traditions"]) == {
        "western",
        "ziwei",
        "bazi",
    }

    # BaZi, Sukuyo, and Vedic partner error prefixes/structured issues.
    bz_gap = fb.run(
        "bazi_compatibility",
        {
            "person1_birth_date": _A["birth_date"],
            "person1_birth_hour": _A["birth_hour"],
            "person1_birth_minute": _A["birth_minute"],
            "person1_birth_place": _A["birth_place"],
            "person1_gender": _A["gender"],
            "person2_birth_date": "2023-03-12",
            "person2_birth_time_window": ["02:00", "02:30"],
            "person2_birth_timezone": "America/New_York",
            "person2_gender": _B["gender"],
        },
    )
    assert bz_gap["error_code"] == "validation_error", bz_gap
    assert bz_gap["issues"][0]["path"] == "person2_birth_utc_offset", bz_gap

    sk_gap = fb.run(
        "sukuyo_compatibility",
        {
            "person1_birth_date": _A["birth_date"],
            "person2_birth_date": "2023-03-12",
            "person2_birth_hour": 2,
            "person2_birth_minute": 15,
            "person2_birth_timezone": "America/New_York",
        },
    )
    assert sk_gap["error_code"] == "validation_error", sk_gap
    assert sk_gap["issues"][0]["path"] == "person2_birth_utc_offset", sk_gap

    vd_tz = fb.run(
        "vedic_compatibility",
        {
            "person1_birth_date": _A["birth_date"],
            "person1_birth_hour": _A["birth_hour"],
            "person1_birth_minute": _A["birth_minute"],
            "person1_birth_place": _A["birth_place"],
            "person1_gender": _A["gender"],
            "person2_birth_date": _B["birth_date"],
            "person2_birth_time_window": ["08:00", "08:30"],
            "person2_birth_timezone": "Invalid/Zone",
            "person2_gender": _B["gender"],
        },
    )
    assert vd_tz["error_code"] == "validation_error", vd_tz
    assert vd_tz["issues"][0]["path"] == "person2_birth_timezone", vd_tz

    # 2100 timeline window must succeed with all 3 traditions (no 422 for lunar year 2104).
    tl_2100 = fb.run(
        "cross_tradition_timeline",
        {
            **_A,
            "birth_hour": 10,
            "traditions": ["western", "ziwei", "bazi"],
            "window_start": "2100-03-01",
            "window_end": "2100-12-31",
        },
    )
    assert "error_code" not in tl_2100, tl_2100
    assert set(tl_2100["coverage"]["included_traditions"]) == {
        "western",
        "ziwei",
        "bazi",
    }

    # Date-only partner skipped date in Pacific/Apia must preserve structured issues.
    sk_apia = fb.run(
        "sukuyo_compatibility",
        {
            "person1_birth_date": _A["birth_date"],
            "person2_birth_date": "2011-12-30",
            "person2_birth_timezone": "Pacific/Apia",
        },
    )
    assert sk_apia["error_code"] == "validation_error", sk_apia
    assert sk_apia.get("issues"), sk_apia
    assert sk_apia["issues"][0]["path"] == "person2_birth_date", sk_apia
    assert sk_apia["issues"][0]["code"] == "nonexistent_local_date", sk_apia

    # Beijing 1970-05-15 10:30, 10-year window crossing China DST (1980-07-01..1990-06-30)
    # must succeed without false time_window_too_wide.
    tl_dst_10y = fb.run(
        "cross_tradition_timeline",
        {
            "birth_year": 1970,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "gender": "male",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "birth_latitude": 39.9,
            "traditions": ["western", "ziwei", "bazi"],
            "window_start": "1980-07-01",
            "window_end": "1990-06-30",
        },
    )
    assert "error_code" not in tl_dst_10y, tl_dst_10y
    assert len(tl_dst_10y["events"]) == 58, len(tl_dst_10y["events"])
    from collections import Counter

    counts = Counter(ev["tradition"] for ev in tl_dst_10y["events"])
    assert dict(counts) == {"western": 32, "ziwei": 13, "bazi": 13}, dict(counts)
    assert set(tl_dst_10y["coverage"]["included_traditions"]) == {
        "western",
        "ziwei",
        "bazi",
    }

    # Multi-year unsupported Ziwei timeline (2100-12-31T15:59:59Z .. 2110-12-31T15:59:59Z)
    # must reject with HTTP 422 instead of returning complete with 1 second of coverage.
    tl_post_2100 = fb.run(
        "cross_tradition_timeline",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "gender": "male",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "birth_latitude": 39.9,
            "traditions": ["ziwei"],
            "window_start": "2100-12-31T15:59:59Z",
            "window_end": "2110-12-31T15:59:59Z",
        },
    )
    assert tl_post_2100.get("error_code") == "validation_error", tl_post_2100
    assert tl_post_2100.get("status_code") == 422, tl_post_2100

    # Explicit ISO end past 2100-12-31T15:59:59.999999Z must NOT be silently clamped.
    tl_post_2100_same_day = fb.run(
        "cross_tradition_timeline",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "gender": "male",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "birth_latitude": 39.9,
            "traditions": ["ziwei"],
            "window_start": "2100-12-31T15:59:59Z",
            "window_end": "2100-12-31T23:59:59Z",
        },
    )
    assert (
        tl_post_2100_same_day.get("error_code") == "validation_error"
    ), tl_post_2100_same_day
    assert tl_post_2100_same_day.get("status_code") == 422, tl_post_2100_same_day
