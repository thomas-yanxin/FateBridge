"""Regression tests for Fengshui layering, timezone windows, and Moshier boundary guards."""

from __future__ import annotations

from pathlib import Path

import fatebridge


def test_fengshui_assess_reports_cross_layer_year_mismatch() -> None:
    res = fatebridge.run(
        "fengshui_assess",
        {
            "effective_year": 2025,
            "monthly": {"effective_year": 2024, "solar_month_number": 1},
        },
        fields=["status", "conflicts", "palace_overlay.c"],
        format="json",
    )
    assert any(
        c.get("type") == "cross_layer_year_mismatch"
        for c in (res.get("conflicts") or [])
    )


def test_fengshui_flying_stars_date_only_window_uses_analysis_timezone() -> None:
    date_only = fatebridge.run(
        "fengshui_flying_stars",
        {
            "scope": "annual",
            "analysis_timezone": "Asia/Shanghai",
            "window_start": "2026-02-04",
            "window_end": "2026-02-04",
        },
        fields=["status", "layers.annual_stars.periods.*.effective_year"],
        format="json",
    )
    years = [
        p["effective_year"] for p in date_only["layers"]["annual_stars"]["periods"]
    ]
    assert years == [2025, 2026]


def test_fengshui_flying_stars_moshier_guard_preserved_in_window(
    tmp_path: Path, monkeypatch
) -> None:
    empty_home = tmp_path / "empty_fb_home"
    empty_home.mkdir()
    monkeypatch.setenv("FATEBRIDGE_HOME", str(empty_home))
    t = "2024-02-04T16:27:07.800000+08:00"
    instant = fatebridge.run(
        "fengshui_flying_stars",
        {"scope": "annual", "analysis_datetime": t},
        format="json",
    )
    win = fatebridge.run(
        "fengshui_flying_stars",
        {"scope": "annual", "window_start": t, "window_end": t},
        format="json",
    )
    if instant.get("status") == "partial":
        assert win.get("status") == "partial"


def test_fengshui_flying_stars_valid_from_replays_inclusively() -> None:
    a = fatebridge.run(
        "fengshui_flying_stars",
        {"scope": "annual", "effective_year": 2026},
        format="json",
    )
    t = a["layers"]["annual_stars"]["time_context"]["valid_from"]
    b = fatebridge.run(
        "fengshui_flying_stars",
        {"scope": "annual", "analysis_datetime": t},
        format="json",
    )
    c = fatebridge.run(
        "fengshui_flying_stars",
        {"scope": "annual", "window_start": t, "window_end": t},
        format="json",
    )
    if b["layers"]["annual_stars"].get("status") == "partial":
        assert c["layers"]["annual_stars"]["status"] == "partial"
    else:
        assert b["layers"]["annual_stars"]["effective_year"] == 2026
        assert c["layers"]["annual_stars"]["periods"][0]["effective_year"] == 2026


def test_fengshui_monthly_moshier_guard_and_localized_effective_year_window(
    tmp_path, monkeypatch
) -> None:
    yr_win = fatebridge.run(
        "fengshui_flying_stars",
        {
            "scope": "annual",
            "effective_year": 2026,
            "analysis_timezone": "Asia/Shanghai",
            "window_start": "2026-02-04",
            "window_end": "2026-02-04",
        },
        format="json",
    )
    assert yr_win["layers"]["annual_stars"]["window_matched"] is True

    empty_home = tmp_path / "empty_fs_month"
    empty_home.mkdir()
    monkeypatch.setenv("FATEBRIDGE_HOME", str(empty_home))
    monkeypatch.setenv("SE_EPHE_PATH", str(empty_home))
    t = "2024-02-04T16:27:07.800000+08:00"
    instant = fatebridge.run(
        "fengshui_flying_stars",
        {"scope": "monthly", "analysis_datetime": t},
        format="json",
    )
    win = fatebridge.run(
        "fengshui_flying_stars",
        {"scope": "monthly", "window_start": t, "window_end": t},
        format="json",
    )
    if instant["layers"]["monthly_stars"].get("status") == "partial":
        assert win["layers"]["monthly_stars"].get("status") == "partial"

    t0 = "2024-02-04T16:27:07.800000+08:00"
    t1 = "2024-02-04T16:27:07.900000+08:00"
    for scope, key in (("annual", "annual_stars"), ("monthly", "monthly_stars")):
        inst = fatebridge.run(
            "fengshui_flying_stars",
            {"scope": scope, "analysis_datetime": t0},
            format="json",
        )
        span = fatebridge.run(
            "fengshui_flying_stars",
            {"scope": scope, "window_start": t0, "window_end": t1},
            format="json",
        )
        if inst["layers"][key].get("status") == "partial":
            assert span["layers"][key].get("status") == "partial"

    mixed_ok = fatebridge.run(
        "fengshui_flying_stars",
        {
            "scope": "annual",
            "analysis_timezone": "Asia/Shanghai",
            "window_start": "2026-02-04",
            "window_end": "2026-02-04T03:00:00+08:00",
        },
        format="json",
    )
    assert "error_code" not in mixed_ok

    mixed_rev = fatebridge.run(
        "fengshui_flying_stars",
        {
            "scope": "annual",
            "analysis_timezone": "Asia/Shanghai",
            "window_start": "2026-02-04T03:00:00+08:00",
            "window_end": "2026-02-03",
        },
        format="json",
    )
    assert mixed_rev["error_code"] == "validation_error"
    assert mixed_rev["issues"][0]["code"] == "invalid_time_window"

    low_yr = fatebridge.run(
        "fengshui_flying_stars",
        {
            "scope": "annual",
            "analysis_timezone": "Asia/Shanghai",
            "window_start": "0001-01-01",
            "window_end": "0001-01-02",
        },
        format="json",
    )
    assert low_yr["error_code"] == "validation_error"
    assert low_yr["status_code"] == 422

    high_yr = fatebridge.run(
        "fengshui_flying_stars",
        {
            "scope": "annual",
            "analysis_timezone": "Asia/Shanghai",
            "window_start": "2200-01-01",
            "window_end": "2200-01-02",
        },
        format="json",
    )
    assert high_yr["error_code"] == "validation_error"
    assert high_yr["issues"][0]["code"] == "time_window_out_of_range"

    low_dt = fatebridge.run(
        "fengshui_flying_stars",
        {
            "scope": "annual",
            "analysis_timezone": "Asia/Shanghai",
            "window_start": "0001-01-01T00:00:00+08:00",
            "window_end": "0001-01-02T00:00:00+08:00",
        },
        format="json",
    )
    assert low_dt["error_code"] == "validation_error"
    assert low_dt["status_code"] == 422

    high_dt = fatebridge.run(
        "fengshui_flying_stars",
        {
            "scope": "annual",
            "analysis_timezone": "Asia/Shanghai",
            "window_start": "2200-01-01T00:00:00+08:00",
            "window_end": "2200-01-02T00:00:00+08:00",
        },
        format="json",
    )
    assert high_dt["error_code"] == "validation_error"
    assert high_dt["issues"][0]["code"] == "time_window_out_of_range"

    for scope, key in (("annual", "annual_stars"), ("monthly", "monthly_stars")):
        edge_span = fatebridge.run(
            "fengshui_flying_stars",
            {
                "scope": scope,
                "window_start": "2024-02-04T16:27:02+08:00",
                "window_end": "2024-02-04T16:27:07.800000+08:00",
            },
            format="json",
        )
        assert edge_span["layers"][key].get("status") == "partial", (scope, edge_span)

    for ws, we in (
        ("1801-01-01T00:00:00+08:00", "1801-01-01T01:00:00+08:00"),
        ("2199-12-31T20:00:00-08:00", "2199-12-31T23:00:00-08:00"),
    ):
        edge_ok = fatebridge.run(
            "fengshui_flying_stars",
            {
                "scope": "annual",
                "analysis_timezone": "Asia/Shanghai",
                "window_start": ws,
                "window_end": we,
            },
            format="json",
        )
        assert "error_code" not in edge_ok, (ws, we, edge_ok)

    ann_multi = fatebridge.run(
        "fengshui_flying_stars",
        {
            "scope": "annual",
            "window_start": "2022-01-01",
            "window_end": "2024-02-04T16:27:07.800000+08:00",
        },
        fields=["status", "layers.annual_stars.periods.*.effective_year"],
        format="json",
    )
    assert "error_code" not in ann_multi, ann_multi
    assert ann_multi["status"] == "partial"
    assert len(ann_multi["layers"]["annual_stars"]["periods"]) == 3

    mon_multi = fatebridge.run(
        "fengshui_flying_stars",
        {
            "scope": "monthly",
            "window_start": "2022-01-01",
            "window_end": "2024-02-04T16:27:07.800000+08:00",
        },
        format="json",
    )
    assert mon_multi["status"] == "partial"
    assert len(mon_multi["layers"]["monthly_stars"]["periods"]) == 26

    for ws, we in (
        ("2199-12-31T20:00:00-08:00", "2200-12-31T20:00:00-08:00"),
        ("1800-01-01T00:00:00+08:00", "1801-01-01T00:00:00+08:00"),
    ):
        oor = fatebridge.run(
            "fengshui_flying_stars",
            {
                "scope": "annual",
                "analysis_timezone": "Asia/Shanghai",
                "window_start": ws,
                "window_end": we,
            },
            format="json",
        )
        assert oor["error_code"] == "validation_error", (ws, we, oor)
        assert oor["status_code"] == 422
        assert oor["issues"][0]["code"] == "time_window_out_of_range"

    fifty = fatebridge.run(
        "fengshui_flying_stars",
        {
            "scope": "annual",
            "analysis_timezone": "Asia/Shanghai",
            "window_start": "1974-03-01",
            "window_end": "2024-02-29",
        },
        format="json",
    )
    assert "error_code" not in fifty, fifty
    assert len(fifty["layers"]["annual_stars"]["periods"]) == 51

    from datetime import datetime, timedelta

    cand_ann = fatebridge.run(
        "fengshui_flying_stars",
        {"scope": "annual", "analysis_datetime": "2024-02-04T16:27:07.800000+08:00"},
        format="json",
    )
    c_intervals = cand_ann["layers"]["annual_stars"]["time_context"][
        "candidate_year_intervals"
    ]
    assert c_intervals, cand_ann
    t_vf = c_intervals[-1]["valid_from"]
    replay = fatebridge.run(
        "fengshui_flying_stars",
        {"scope": "annual", "analysis_datetime": t_vf},
        format="json",
    )
    r_ctx = replay["layers"]["annual_stars"]["time_context"]
    assert r_ctx.get("provisional_effective_year", r_ctx.get("effective_year")) == (
        c_intervals[-1]["effective_year"]
    )
    t_prev = (datetime.fromisoformat(t_vf) - timedelta(microseconds=1)).isoformat()
    replay_prev = fatebridge.run(
        "fengshui_flying_stars",
        {"scope": "annual", "analysis_datetime": t_prev},
        format="json",
    )
    p_ctx = replay_prev["layers"]["annual_stars"]["time_context"]
    assert p_ctx.get("provisional_effective_year", p_ctx.get("effective_year")) == (
        c_intervals[-1]["effective_year"] - 1
    )

    cand_mon = fatebridge.run(
        "fengshui_flying_stars",
        {"scope": "monthly", "analysis_datetime": "2024-02-04T16:27:07.800000+08:00"},
        format="json",
    )
    cm_intervals = cand_mon["layers"]["monthly_stars"]["time_context"][
        "candidate_months"
    ]
    assert cm_intervals, cand_mon
    tm_vf = cm_intervals[-1]["valid_from"]
    m_rep = fatebridge.run(
        "fengshui_flying_stars",
        {"scope": "monthly", "analysis_datetime": tm_vf},
        format="json",
    )
    mr_ctx = m_rep["layers"]["monthly_stars"]["time_context"]
    assert (
        mr_ctx.get(
            "provisional_effective_solar_year", mr_ctx.get("effective_solar_year")
        )
        == cm_intervals[-1]["effective_solar_year"]
    )
    assert (
        mr_ctx.get("provisional_solar_month_number", mr_ctx.get("solar_month_number"))
        == cm_intervals[-1]["solar_month_number"]
    )
    tm_prev = (datetime.fromisoformat(tm_vf) - timedelta(microseconds=1)).isoformat()
    m_prev = fatebridge.run(
        "fengshui_flying_stars",
        {"scope": "monthly", "analysis_datetime": tm_prev},
        format="json",
    )
    mp_ctx = m_prev["layers"]["monthly_stars"]["time_context"]
    assert (
        mp_ctx.get(
            "provisional_effective_solar_year", mp_ctx.get("effective_solar_year")
        )
        == 2023
    )
    assert (
        mp_ctx.get("provisional_solar_month_number", mp_ctx.get("solar_month_number"))
        == 12
    )

    for scope, key in (("annual", "annual_stars"), ("monthly", "monthly_stars")):
        for sep in ("T", "t"):
            naive_mix = fatebridge.run(
                "fengshui_flying_stars",
                {
                    "scope": scope,
                    "analysis_timezone": "Asia/Shanghai",
                    "window_start": f"2026-02-04{sep}17:00:00",
                    "window_end": "2026-02-04",
                },
                format="json",
            )
            assert "error_code" not in naive_mix, (scope, sep, naive_mix)
            assert naive_mix["layers"][key]["periods"], (scope, sep, naive_mix)


def test_fengshui_assess_inherits_parent_timezone_into_monthly_window() -> None:
    inherited = fatebridge.run(
        "fengshui_assess",
        {
            "analysis_timezone": "UTC",
            "monthly": {
                "window_start": "2026-02-04T17:00:00Z",
                "window_end": "2026-02-04",
            },
        },
        format="json",
    )
    explicit = fatebridge.run(
        "fengshui_assess",
        {
            "analysis_timezone": "UTC",
            "monthly": {
                "analysis_timezone": "UTC",
                "window_start": "2026-02-04T17:00:00Z",
                "window_end": "2026-02-04",
            },
        },
        format="json",
    )
    assert "error_code" not in inherited, inherited
    assert "error_code" not in explicit, explicit
    assert len(inherited["layers"]["monthly_stars"]["periods"]) == 1
    assert (
        inherited["layers"]["monthly_stars"]["periods"]
        == explicit["layers"]["monthly_stars"]["periods"]
    )

    beirut = fatebridge.run(
        "fengshui_assess",
        {
            "analysis_timezone": "Asia/Beirut",
            "monthly": {
                "window_start": "2025-10-25T21:30:00Z",
                "window_end": "2025-10-25",
            },
        },
        format="json",
    )
    beirut_exp = fatebridge.run(
        "fengshui_assess",
        {
            "analysis_timezone": "Asia/Beirut",
            "monthly": {
                "window_start": "2025-10-25T21:30:00Z",
                "window_end": "2025-10-25T23:59:59.999999+02:00",
            },
        },
        format="json",
    )
    assert "error_code" not in beirut, beirut
    assert "error_code" not in beirut_exp, beirut_exp
    assert len(beirut["layers"]["monthly_stars"]["periods"]) == 1
    assert (
        beirut["layers"]["monthly_stars"]["periods"]
        == beirut_exp["layers"]["monthly_stars"]["periods"]
    )

    casey = fatebridge.run(
        "fengshui_assess",
        {
            "analysis_timezone": "Antarctica/Casey",
            "monthly": {
                "window_start": "2010-03-04T15:30:00Z",
                "window_end": "2010-03-04",
            },
        },
        format="json",
    )
    assert "error_code" not in casey, casey
    assert len(casey["layers"]["monthly_stars"]["periods"]) == 1

    for scope, key in (("annual", "annual_stars"), ("monthly", "monthly_stars")):
        tor = fatebridge.run(
            "fengshui_flying_stars",
            {
                "scope": scope,
                "analysis_timezone": "America/Toronto",
                "window_start": "1919-03-31",
                "window_end": "1919-03-31T04:45:00Z",
            },
            format="json",
        )
        assert "error_code" not in tor, (scope, tor)
        assert len(tor["layers"][key]["periods"]) == 1, (scope, tor)

    ny_38 = {
        "analysis_timezone": "America/New_York",
        "window_start": "2021-01-31T23:00:00",
        "window_end": "2024-02-28T01:00:00Z",
    }
    ny_fs = fatebridge.run(
        "fengshui_flying_stars", {"scope": "monthly", **ny_38}, format="json"
    )
    assert ny_fs["error_code"] == "validation_error", ny_fs
    assert ny_fs["status_code"] == 422, ny_fs
    assert ny_fs["issues"][0]["code"] == "time_window_too_wide", ny_fs
    ny_as = fatebridge.run(
        "fengshui_assess",
        {
            "analysis_timezone": "America/New_York",
            "monthly": {
                "window_start": "2021-01-31T23:00:00",
                "window_end": "2024-02-28T01:00:00Z",
            },
        },
        format="json",
    )
    assert ny_as["error_code"] == "validation_error", ny_as
    assert ny_as["status_code"] == 422, ny_as

    kw_fs = fatebridge.run(
        "fengshui_flying_stars",
        {
            "scope": "monthly",
            "analysis_timezone": "Pacific/Kwajalein",
            "window_start": "1968-01-01T00:00:00+11:00",
            "window_end": "1970-12-31",
        },
        format="json",
    )
    assert "error_code" not in kw_fs, kw_fs
    kw_as = fatebridge.run(
        "fengshui_assess",
        {
            "analysis_timezone": "Pacific/Kwajalein",
            "monthly": {
                "window_start": "1968-01-01T00:00:00+11:00",
                "window_end": "1970-12-31",
            },
        },
        format="json",
    )
    assert "error_code" not in kw_as, kw_as

    from datetime import timezone

    from fatebridge.core.time_window import parse_local_window_bound

    lo_0001 = parse_local_window_bound("0001-01-01", "America/New_York", is_end=False)
    hi_9999 = parse_local_window_bound("9999-12-31", "Asia/Shanghai", is_end=True)
    assert lo_0001.astimezone(timezone.utc).year == 1
    assert hi_9999.astimezone(timezone.utc).year == 9999


def test_fengshui_assess_nested_occupant_ignores_default_ny_timezone() -> None:
    res = fatebridge.batch(
        calls=[
            {"tool": "fengshui_assess", "subject": "s"},
            {"tool": "bazi_birth_chart", "subject": "p"},
        ],
        subjects={
            "s": {
                "birth_calendar": "lunar",
                "birth_year": 2023,
                "birth_month": 12,
                "birth_day": 25,
                "birth_hour": 20,
                "birth_minute": 30,
                "gender": "male",
            },
            "p": {
                "birth_date": "1990-04-12",
                "birth_time": "09:00",
                "gender": "male",
            },
        },
        defaults={"birth_timezone": "America/New_York"},
        format="json",
    )
    assert res["results"][0]["ok"] is True, res
    fs = res["results"][0]["result"]
    occ = fs["layers"]["bazhai"]["occupants"][0]
    assert occ["time_context"]["local_moment"] == "2024-02-04T20:30:00+08:00", occ
    assert occ["time_context"]["timezone_name"] == "Asia/Shanghai", occ
    assert occ["time_context"]["effective_year"] == 2024, occ
    assert occ["candidates"][0]["palace_number"] == 3, occ
    assert occ["candidates"][0]["trigram"] == "震", occ
