"""Regression tests for Ziwei, Canping, Liuyao, Guolao, and Suzhan contracts."""

from __future__ import annotations

import fatebridge


def test_ziwei_timing_cross_timezone_window_matches_main_daxian() -> None:
    d = "2025-05-17T17:00:00+00:00"
    res = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "age_divide": "birthday",
            "analysis_timezone": "UTC",
            "window_start": d,
            "window_end": d,
        },
        include=["calendar_basis", "yearly_list", "decadal_list"],
        format="json",
    )
    assert res["nominal_age"] == 36
    assert res["yearly_list"][0]["nominal_age"] == 36
    assert res["decadal_list"][0]["palace_branch"] == res["scopes"]["decadal"]["branch"]


def test_ziwei_timing_unwindowed_birthday_annual_list_matches_age() -> None:
    res = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "age_divide": "birthday",
            "analysis_year": 2024,
            "analysis_month": 2,
            "analysis_day": 15,
            "analysis_hour": 12,
        },
        include=["yearly_list"],
        format="json",
    )
    assert res["nominal_age"] == 34
    rows_2024 = [r for r in res["yearly_list"] if r["lunar_year"] == 2024]
    assert any(r["nominal_age"] == 34 for r in rows_2024)


def test_ziwei_birth_chart_reading_view_exposes_brightness_source() -> None:
    res = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "brightness_source": "ziwei_doushu_qs",
        },
        fields=["reading_view.palaces.*.stars_detail.*.brightness_source"],
        format="json",
    )
    assert res != {}
    assert "ziwei_doushu_qs" in str(res)


def test_canping_auto_mode_handles_year_outside_de440_range() -> None:
    res = fatebridge.run(
        "canping",
        {
            "birth_date": "1582-01-01",
            "birth_time": "00:00",
            "gender": "male",
            "birth_timezone": "Asia/Shanghai",
            "use_true_solar_time": False,
        },
        fields=["four_pillars", "run_metadata.ephemeris_model"],
        format="json",
    )
    assert "error" not in res
    assert res["four_pillars"]["year"]["stem"] == "辛"
    assert res["four_pillars"]["year"]["branch"] == "巳"


def test_liuyao_method_time_rejects_lines_and_gua_code() -> None:
    base = {
        "analysis_year": 2024,
        "analysis_month": 2,
        "analysis_day": 10,
        "analysis_hour": 10,
        "analysis_timezone": "Asia/Shanghai",
    }
    r_lines = fatebridge.run(
        "liuyao",
        {**base, "method": "time", "lines": [{"value": 0, "change": True}] * 6},
        format="json",
    )
    assert r_lines["error_code"] == "validation_error"
    assert r_lines["issues"][0]["code"] == "conflicting_casting_input"

    r_gua = fatebridge.run(
        "liuyao", {**base, "method": "time", "gua_code": "111111"}, format="json"
    )
    assert r_gua["error_code"] == "validation_error"
    assert r_gua["issues"][0]["code"] == "conflicting_casting_input"


def test_liuyao_dst_error_identifies_event_clock_not_birth_clock() -> None:
    res = fatebridge.run(
        "liuyao",
        {
            "analysis_year": 2023,
            "analysis_month": 11,
            "analysis_day": 5,
            "analysis_hour": 1,
            "analysis_minute": 30,
            "analysis_timezone": "America/New_York",
        },
        format="json",
    )
    assert res["error_code"] == "validation_error"
    assert "出生钟时" not in str(res)


def test_guolao_dongwei_daxian_invariant_across_analysis_dates() -> None:
    base = {
        "birth_date": "1990-05-15",
        "birth_time": "10:30",
        "birth_timezone": "Asia/Shanghai",
        "birth_longitude": 116.4,
        "birth_latitude": 39.9,
    }
    ages = []
    for day in (None, "2006-01-01", "2006-01-15", "2006-01-21"):
        args = dict(base)
        if day:
            args["analysis_datetime"] = f"{day}T00:00:00+00:00"
        res = fatebridge.run(
            "guolao_chart", args, fields=["dongwei_daxian"], format="json"
        )
        ages.append(res["dongwei_daxian"]["childhood_exit_age"])
    assert len(set(ages)) == 1, f"childhood_exit_age drifted: {ages}"


def test_guolao_sidereal_life_mansion_matches_sun_at_mao_hour() -> None:
    base = {
        "birth_date": "1990-05-15",
        "birth_time": "06:00",
        "birth_timezone": "Asia/Shanghai",
        "birth_longitude": 116.4,
        "birth_latitude": 39.9,
        "use_true_solar_time": False,
        "mansion_frame": "modern_ecliptic",
    }
    trop = fatebridge.run(
        "guolao_chart",
        {**base, "zodiac_type": "tropical"},
        fields=["life_palace", "bodies"],
        format="json",
    )
    sid = fatebridge.run(
        "guolao_chart",
        {**base, "zodiac_type": "sidereal"},
        fields=["life_palace", "bodies"],
        format="json",
    )
    assert (
        trop["life_palace"]["mansion"]["su28"] == sid["life_palace"]["mansion"]["su28"]
    )
    assert (
        trop["life_palace"]["mansion"]["degree_lord"]
        == sid["life_palace"]["mansion"]["degree_lord"]
    )
    assert (
        abs(
            trop["life_palace"]["mansion"]["degree_in_mansion"]
            - sid["life_palace"]["mansion"]["degree_in_mansion"]
        )
        < 1e-6
    )


def test_suzhan_date_only_leap_month_lists_day_mansion_unavailable() -> None:
    res = fatebridge.run(
        "suzhan",
        {"analysis_year": 1995, "analysis_month": 9, "analysis_day": 25},
        fields=["sukuyo.day_mansion"],
        format="json",
    )
    assert res["sukuyo"]["day_mansion"] is None
    assert "sukuyo.day_mansion" in res["run_metadata"]["unavailable_fields"]


def test_ziwei_timing_unwindowed_birthday_includes_target_year() -> None:
    res = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "age_divide": "birthday",
            "analysis_year": 2025,
            "analysis_month": 2,
            "analysis_day": 20,
            "analysis_hour": 12,
        },
        include=["yearly_list"],
        format="json",
    )
    rows_2025 = [r for r in res["yearly_list"] if r["lunar_year"] == 2025]
    assert rows_2025, f"missing 2025 in {[r['lunar_year'] for r in res['yearly_list']]}"

    lichun = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1992-05-15",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "analysis_year": 2024,
            "analysis_month": 2,
            "analysis_day": 6,
            "analysis_hour": 12,
        },
        include=["yearly_list"],
        format="json",
    )
    assert any(r["lunar_year"] == 2024 for r in lichun["yearly_list"]), [
        r["lunar_year"] for r in lichun["yearly_list"]
    ]

    for byear, expected_age in ((1990, 34), (1991, 33)):
        r = fatebridge.run(
            "ziwei_timing",
            {
                "birth_date": f"{byear}-02-04",
                "birth_time": "22:30",
                "birth_timezone": "Asia/Shanghai",
                "birth_longitude": 116.4,
                "gender": "male",
                "age_divide": "birthday",
                "year_boundary_policy": "lichun",
                "analysis_year": 2024,
                "analysis_month": 2,
                "analysis_day": 4,
                "analysis_hour": 12,
            },
            include=["yearly_list"],
            format="json",
        )
        target_t = "2024-02-04T12:00:00+08:00"
        covering = [
            row for row in r["yearly_list"] if row["start"] <= target_t <= row["end"]
        ]
        assert covering, (byear, r["yearly_list"][:3])
        assert any(row["nominal_age"] == r["nominal_age"] for row in covering), (
            byear,
            r["nominal_age"],
            covering,
        )


def test_ziwei_reverse_lichun_birthday_split_matches_day_divide() -> None:
    for day_divide, expected_age in (("current", 35), ("forward", 36)):
        r = fatebridge.run(
            "ziwei_timing",
            {
                "birth_date": "1990-02-04",
                "birth_time": "08:30",
                "birth_timezone": "Asia/Shanghai",
                "birth_longitude": 116.4,
                "gender": "male",
                "age_divide": "birthday",
                "year_boundary_policy": "lichun",
                "day_divide": day_divide,
                "analysis_year": 2025,
                "analysis_month": 2,
                "analysis_day": 3,
                "analysis_hour": 23,
            },
            include=["yearly_list"],
            format="json",
        )
        assert r["nominal_age"] == expected_age
        target_t = "2025-02-03T23:00:00+08:00"
        covering = [
            row for row in r["yearly_list"] if row["start"] <= target_t <= row["end"]
        ]
        assert len(covering) == 1, (day_divide, covering)
        assert covering[0]["nominal_age"] == expected_age, (day_divide, covering)


def test_ziwei_naive_utc_window_and_1900_lichun_birthday_row() -> None:
    naive_res = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "year_boundary_policy": "lichun",
            "analysis_timezone": "UTC",
            "window_start": "2025-02-03T17:00:00",
            "window_end": "2025-02-03T17:00:00",
        },
        include=["yearly_list", "decadal_list"],
        format="json",
    )
    assert naive_res["nominal_age"] == 36
    assert naive_res["yearly_list"][0]["nominal_age"] == 36
    assert (
        naive_res["decadal_list"][0]["palace_branch"]
        == naive_res["scopes"]["decadal"]["branch"]
    )

    early_1900 = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1900-01-20",
            "birth_time": "08:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "analysis_year": 1900,
            "analysis_month": 2,
            "analysis_day": 3,
            "analysis_hour": 23,
        },
        include=["yearly_list"],
        format="json",
    )
    assert early_1900["nominal_age"] == 1
    assert any(
        r["lunar_year"] == 1899 and r["nominal_age"] == 1
        for r in early_1900["yearly_list"]
    ), early_1900["yearly_list"][:3]


def test_ziwei_lunar_new_year_utc_and_1900_lunar_boundary_row() -> None:
    lny_utc = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "year_boundary_policy": "lunar_new_year",
            "analysis_timezone": "UTC",
            "window_start": "2025-01-28T17:00:00Z",
            "window_end": "2025-01-28T17:00:00Z",
        },
        include=["yearly_list", "monthly_list"],
        format="json",
    )
    assert lny_utc["scopes"]["yearly"]["palace_ganzhi"]
    assert lny_utc["yearly_list"][0]["lunar_year"] == 2024
    assert lny_utc["yearly_list"][0]["year_ganzhi"] == "甲辰"

    early_lny = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1900-01-20",
            "birth_time": "08:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lunar_new_year",
            "analysis_year": 1900,
            "analysis_month": 1,
            "analysis_day": 25,
            "analysis_hour": 23,
        },
        include=["yearly_list"],
        format="json",
    )
    assert any(
        r["lunar_year"] == 1899 and r["nominal_age"] == 1
        for r in early_lny["yearly_list"]
    ), early_lny["yearly_list"][:3]


def test_ziwei_2100_utc_partial_and_c1_normal_age_cross_tz() -> None:
    edge_2100 = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "year_boundary_policy": "lunar_new_year",
            "analysis_timezone": "UTC",
            "window_start": "2100-03-01",
            "window_end": "2100-12-31",
        },
        include=["yearly_list", "decadal_list"],
        format="json",
    )
    assert "error_code" not in edge_2100, edge_2100
    assert [
        (r["lunar_year"], r["nominal_age"], r["xiaoxian_branch"])
        for r in edge_2100["yearly_list"]
    ] == [(2100, 111, "午")], edge_2100["yearly_list"]

    edge_2100_bday = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1990-01-26",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lunar_new_year",
            "analysis_timezone": "UTC",
            "window_start": "2100-03-01",
            "window_end": "2100-12-31",
        },
        include=["yearly_list"],
        format="json",
    )
    assert [
        (r["lunar_year"], r["nominal_age"], r["xiaoxian_branch"])
        for r in edge_2100_bday["yearly_list"]
    ] == [(2100, 111, "酉")], edge_2100_bday["yearly_list"]

    c1 = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "year_boundary_policy": "lunar_new_year",
            "analysis_timezone": "UTC",
            "window_start": "2025-01-28T17:00:00Z",
            "window_end": "2025-01-28T17:00:00Z",
        },
        include=["yearly_list"],
        format="json",
    )
    assert c1["nominal_age"] == 36
    assert c1["yearly_list"][0]["nominal_age"] == 36
    assert c1["yearly_list"][0]["xiaoxian_branch"] == "卯"

    c1_bday = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1990-01-27",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lunar_new_year",
            "analysis_timezone": "UTC",
            "window_start": "2025-01-28T17:00:00Z",
            "window_end": "2025-01-28T17:00:00Z",
        },
        include=["yearly_list"],
        format="json",
    )
    assert c1_bday["nominal_age"] == 36
    assert c1_bday["yearly_list"][0]["nominal_age"] == 36
    assert c1_bday["yearly_list"][0]["xiaoxian_branch"] == "卯"


def test_ziwei_birthday_cutoff_santiago_fold_and_2101_reject() -> None:
    cutoff = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1989-01-26",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lunar_new_year",
            "analysis_timezone": "UTC",
            "window_start": "2100-12-30T16:00:00Z",
            "window_end": "2100-12-30T16:00:00Z",
        },
        include=["decadal_list", "yearly_list"],
        format="json",
    )
    assert "error_code" not in cutoff, cutoff
    assert cutoff["nominal_age"] == 112
    assert [(d["age_range"], d["palace_branch"]) for d in cutoff["decadal_list"]] == [
        ("103~112", "午")
    ], cutoff["decadal_list"]
    assert [
        (y["lunar_year"], y["nominal_age"], y["xiaoxian_branch"])
        for y in cutoff["yearly_list"]
    ] == [(2100, 112, "丑")], cutoff["yearly_list"]

    santiago = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1990-04-06",
            "birth_time": "10:30",
            "birth_timezone": "America/Santiago",
            "birth_longitude": -70.66,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "analysis_timezone": "America/New_York",
            "window_start": "2025-04-06T03:30:00Z",
            "window_end": "2025-04-06T03:30:00Z",
        },
        include=["yearly_list"],
        format="json",
    )
    assert "error_code" not in santiago, santiago
    assert [
        (y["nominal_age"], y["xiaoxian_branch"]) for y in santiago["yearly_list"]
    ] == [(35, "寅")], santiago["yearly_list"]

    sh_2101 = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "year_boundary_policy": "lunar_new_year",
            "analysis_timezone": "Asia/Shanghai",
            "analysis_year": 2100,
            "analysis_month": 12,
            "analysis_day": 31,
            "analysis_hour": 12,
            "window_start": "2101-01-01T00:00:00",
            "window_end": "2101-01-01T01:00:00",
        },
        format="json",
    )
    assert sh_2101.get("error_code") == "validation_error", sh_2101
    assert sh_2101.get("status_code") == 422, sh_2101


def test_ziwei_utc_2100_decade_nuuk_dst_and_lichun_post_2100() -> None:
    utc_2100 = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "year_boundary_policy": "lunar_new_year",
            "analysis_timezone": "UTC",
            "analysis_year": 2100,
            "analysis_month": 12,
            "analysis_day": 31,
            "analysis_hour": 12,
            "window_start": "2100-12-31T16:00:00Z",
            "window_end": "2100-12-31T16:00:00Z",
        },
        include=["decadal_list", "yearly_list"],
        format="json",
    )
    assert "error_code" not in utc_2100, utc_2100
    assert [(d["age_range"], d["palace_branch"]) for d in utc_2100["decadal_list"]] == [
        ("106~115", "戌")
    ], utc_2100["decadal_list"]
    assert [
        (y["lunar_year"], y["nominal_age"], y["xiaoxian_branch"])
        for y in utc_2100["yearly_list"]
    ] == [(2100, 111, "午")], utc_2100["yearly_list"]

    nuuk = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1990-03-30",
            "birth_time": "10:30",
            "birth_timezone": "America/Nuuk",
            "birth_longitude": -51.75,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "analysis_timezone": "UTC",
            "window_start": "2025-03-30T01:30:00Z",
            "window_end": "2025-03-30T01:30:00Z",
        },
        include=["decadal_list", "yearly_list"],
        format="json",
    )
    assert "error_code" not in nuuk, nuuk
    assert nuuk["nominal_age"] == 36
    assert [(y["nominal_age"], y["xiaoxian_branch"]) for y in nuuk["yearly_list"]] == [
        (36, "卯")
    ], nuuk["yearly_list"]
    assert [(d["age_range"], d["palace_branch"]) for d in nuuk["decadal_list"]] == [
        ("36~45", "卯")
    ], nuuk["decadal_list"]

    lichun_2100 = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1989-05-15",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "horoscope_divide": "exact",
            "analysis_timezone": "Asia/Shanghai",
            "analysis_year": 2100,
            "analysis_month": 12,
            "analysis_day": 31,
            "analysis_hour": 12,
        },
        include=["yearly_list"],
        format="json",
    )
    assert "error_code" not in lichun_2100, lichun_2100
    years = sorted({y["lunar_year"] for y in lichun_2100["yearly_list"]})
    assert years == list(range(2100, 2110)), years


def test_ziwei_1998_decade_stjohns_buenos_aires_and_lny_unwindowed() -> None:
    d98 = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1998-05-15",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "year_boundary_policy": "lunar_new_year",
            "analysis_timezone": "UTC",
            "analysis_year": 2100,
            "analysis_month": 12,
            "analysis_day": 31,
            "analysis_hour": 12,
            "window_start": "2100-12-31T16:00:00Z",
            "window_end": "2100-12-31T16:00:00Z",
        },
        include=["decadal_list"],
        format="json",
    )
    assert "error_code" not in d98, d98
    assert [(d["age_range"], d["palace_branch"]) for d in d98["decadal_list"]] == [
        ("94~103", "酉")
    ], d98["decadal_list"]

    stj = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1975-11-07",
            "birth_time": "20:30",
            "birth_timezone": "America/St_Johns",
            "birth_longitude": -52.7,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "analysis_timezone": "America/New_York",
            "window_start": "2010-11-07T03:00:00Z",
            "window_end": "2010-11-07T03:00:00Z",
        },
        include=["decadal_list", "yearly_list"],
        format="json",
    )
    assert "error_code" not in stj, stj
    assert stj["nominal_age"] == 35
    assert [(y["nominal_age"], y["xiaoxian_branch"]) for y in stj["yearly_list"]] == [
        (35, "亥")
    ], stj["yearly_list"]
    assert [(d["age_range"], d["palace_branch"]) for d in stj["decadal_list"]] == [
        ("26~35", "亥")
    ], stj["decadal_list"]

    ba = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1939-05-15",
            "birth_time": "10:30",
            "birth_timezone": "America/Argentina/Buenos_Aires",
            "birth_longitude": -58.38,
            "gender": "male",
            "year_boundary_policy": "lunar_new_year",
            "analysis_timezone": "UTC",
            "window_start": "1974-01-23T03:30:00Z",
            "window_end": "1974-01-23T03:30:00Z",
        },
        include=["yearly_list"],
        format="json",
    )
    assert "error_code" not in ba, ba
    assert [(y["nominal_age"], y["xiaoxian_branch"]) for y in ba["yearly_list"]] == [
        (36, "子")
    ], ba["yearly_list"]

    lny_2100 = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1989-05-15",
            "birth_time": "10:30",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lunar_new_year",
            "horoscope_divide": "exact",
            "analysis_timezone": "Asia/Shanghai",
            "analysis_year": 2100,
            "analysis_month": 12,
            "analysis_day": 31,
            "analysis_hour": 12,
        },
        include=["yearly_list"],
        format="json",
    )
    assert "error_code" not in lny_2100, lny_2100
    assert sorted({y["lunar_year"] for y in lny_2100["yearly_list"]}) == list(
        range(2100, 2110)
    ), lny_2100["yearly_list"]


def test_ziwei_stjohns_forward_kiritimati_and_apia_neighbor() -> None:
    for ts in ("2010-11-07T02:30:00Z", "2010-11-07T02:30:59Z"):
        stj = fatebridge.run(
            "ziwei_timing",
            {
                "birth_date": "1975-11-07",
                "birth_time": "20:30",
                "birth_timezone": "America/St_Johns",
                "birth_longitude": -52.7,
                "gender": "male",
                "age_divide": "birthday",
                "year_boundary_policy": "lichun",
                "analysis_timezone": "UTC",
                "window_start": ts,
                "window_end": ts,
            },
            include=["decadal_list", "yearly_list"],
            format="json",
        )
        assert "error_code" not in stj, (ts, stj)
        assert stj["nominal_age"] == 36
        assert [
            (y["nominal_age"], y["xiaoxian_branch"]) for y in stj["yearly_list"]
        ] == [(36, "子")], (ts, stj["yearly_list"])
        assert [(d["age_range"], d["palace_branch"]) for d in stj["decadal_list"]] == [
            ("36~45", "戌")
        ], (ts, stj["decadal_list"])

    stj_fwd = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1953-10-30",
            "birth_time": "06:30",
            "birth_timezone": "America/St_Johns",
            "birth_longitude": -52.7,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "day_divide": "forward",
            "analysis_timezone": "America/New_York",
            "window_start": "1988-10-30T02:00:00Z",
            "window_end": "1988-10-30T02:00:00Z",
        },
        include=["decadal_list", "yearly_list"],
        format="json",
    )
    assert "error_code" not in stj_fwd, stj_fwd
    assert stj_fwd["nominal_age"] == 35
    assert [
        (y["nominal_age"], y["xiaoxian_branch"]) for y in stj_fwd["yearly_list"]
    ] == [(35, "巳")], stj_fwd["yearly_list"]
    assert [(d["age_range"], d["palace_branch"]) for d in stj_fwd["decadal_list"]] == [
        ("26~35", "巳")
    ], stj_fwd["decadal_list"]

    kir = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1989-01-26",
            "birth_time": "10:30",
            "birth_timezone": "Pacific/Kiritimati",
            "birth_longitude": -157.4,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lunar_new_year",
            "analysis_timezone": "Pacific/Pago_Pago",
            "analysis_year": 2100,
            "analysis_month": 12,
            "analysis_day": 30,
            "analysis_hour": 12,
            "window_start": "2100-12-31T10:00:00Z",
            "window_end": "2100-12-31T10:00:00Z",
        },
        include=["decadal_list", "yearly_list"],
        format="json",
    )
    assert "error_code" not in kir, kir
    assert kir["nominal_age"] == 112
    assert [(d["age_range"], d["palace_branch"]) for d in kir["decadal_list"]] == [
        ("103~112", "午")
    ], kir["decadal_list"]
    assert [(y["nominal_age"], y["xiaoxian_branch"]) for y in kir["yearly_list"]] == [
        (112, "丑")
    ], kir["yearly_list"]

    apia = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1975-12-31",
            "birth_time": "20:30",
            "birth_timezone": "Pacific/Apia",
            "birth_longitude": -171.75,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "analysis_timezone": "UTC",
            "window_start": "2011-07-10T17:00:00Z",
            "window_end": "2011-07-10T17:00:00Z",
        },
        include=["yearly_list"],
        format="json",
    )
    assert "error_code" not in apia, apia
    assert apia["nominal_age"] == 36
    assert [(y["nominal_age"], y["xiaoxian_branch"]) for y in apia["yearly_list"]] == [
        (36, "子")
    ], apia["yearly_list"]


def test_ziwei_chronological_segments_monthly_disjoint_and_khandyga() -> None:
    stj_unwin = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1975-11-07",
            "birth_time": "20:30",
            "birth_timezone": "America/St_Johns",
            "birth_longitude": -52.7,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "analysis_timezone": "UTC",
            "analysis_year": 2010,
            "analysis_month": 11,
            "analysis_day": 7,
            "analysis_hour": 2,
            "analysis_minute": 30,
        },
        include=["yearly_list"],
        format="json",
    )
    assert "error_code" not in stj_unwin, stj_unwin
    rows_2010 = [r for r in stj_unwin["yearly_list"] if r["lunar_year"] == 2010]
    from datetime import datetime as _dt

    for a, b in zip(rows_2010, rows_2010[1:]):
        assert _dt.fromisoformat(a["end"]) < _dt.fromisoformat(b["start"]), rows_2010

    stj_win = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1975-11-07",
            "birth_time": "20:30",
            "birth_timezone": "America/St_Johns",
            "birth_longitude": -52.7,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "analysis_timezone": "UTC",
            "window_start": "2010-11-07T02:00:00Z",
            "window_end": "2010-11-07T04:00:00Z",
        },
        include=["yearly_list"],
        format="json",
    )
    assert "error_code" not in stj_win, stj_win
    assert [r["nominal_age"] for r in stj_win["yearly_list"]] == [
        35,
        36,
        35,
        36,
    ], stj_win["yearly_list"]

    stj_m = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1975-11-07",
            "birth_time": "20:30",
            "birth_timezone": "America/St_Johns",
            "birth_longitude": -52.7,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "analysis_timezone": "America/St_Johns",
            "window_start": "1989-10-29T02:30:00Z",
            "window_end": "1989-10-29T02:30:00Z",
        },
        include=["monthly_list"],
        format="json",
    )
    assert "error_code" not in stj_m, stj_m
    assert [(m["lunar_month"], m["month_ganzhi"]) for m in stj_m["monthly_list"]] == [
        (10, "乙亥")
    ], stj_m["monthly_list"]

    kh = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1904-12-15",
            "birth_time": "18:30",
            "birth_timezone": "Asia/Khandyga",
            "birth_longitude": 135.55,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "day_divide": "forward",
            "analysis_timezone": "UTC",
            "window_start": "1919-12-14T14:58:00Z",
            "window_end": "1919-12-14T14:58:00Z",
        },
        include=["decadal_list", "yearly_list"],
        format="json",
    )
    assert "error_code" not in kh, kh
    assert kh["nominal_age"] == 15
    assert [(y["nominal_age"], y["xiaoxian_branch"]) for y in kh["yearly_list"]] == [
        (15, "子")
    ], kh["yearly_list"]
    assert [(d["age_range"], d["palace_branch"]) for d in kh["decadal_list"]] == [
        ("6~15", "卯")
    ], kh["decadal_list"]


def test_ziwei_tzif_unspecified_offset_excluded_from_date_only_bounds() -> None:
    from datetime import date, timezone

    from fatebridge.utils.timezones import exact_civil_day_bounds, parse_timezone_name

    _, end_dt = exact_civil_day_bounds(
        date(1994, 1, 31), parse_timezone_name("Antarctica/Vostok")
    )
    assert end_dt.astimezone(timezone.utc).isoformat() == (
        "1994-01-31T16:59:59.999999+00:00"
    )

    vostok = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1959-02-01",
            "birth_time": "12:30",
            "birth_timezone": "Asia/Bangkok",
            "birth_longitude": 100.5,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "analysis_timezone": "Antarctica/Vostok",
            "window_start": "1994-01-31",
            "window_end": "1994-01-31",
        },
        include=["yearly_list", "decadal_list"],
        format="json",
    )
    assert "error_code" not in vostok, vostok
    assert [
        (y["nominal_age"], y["xiaoxian_branch"]) for y in vostok["yearly_list"]
    ] == [(35, "寅")], vostok["yearly_list"]
    assert [(d["age_range"], d["palace_branch"]) for d in vostok["decadal_list"]] == [
        ("26~35", "酉")
    ], vostok["decadal_list"]

    _, davis_end = exact_civil_day_bounds(
        date(1964, 10, 31), parse_timezone_name("Antarctica/Davis")
    )
    assert davis_end.astimezone(timezone.utc).isoformat() == (
        "1964-10-31T16:59:59.999999+00:00"
    )
    davis = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1959-02-01",
            "birth_time": "12:30",
            "birth_timezone": "Asia/Bangkok",
            "birth_longitude": 100.5,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "analysis_timezone": "Antarctica/Davis",
            "window_start": "1994-01-31",
            "window_end": "1994-01-31",
        },
        include=["yearly_list", "decadal_list"],
        format="json",
    )
    assert "error_code" not in davis, davis


def test_ziwei_vostok_utc_coverage_and_typed_unresolved_offset() -> None:
    cov = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1959-02-04",
            "birth_time": "12:30",
            "birth_timezone": "Antarctica/Vostok",
            "birth_longitude": 106.87,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "analysis_timezone": "UTC",
            "analysis_year": 1994,
            "analysis_month": 1,
            "analysis_day": 30,
            "analysis_hour": 12,
            "window_start": "1994-02-01",
            "window_end": "1994-02-01",
        },
        include=["yearly_list", "decadal_list"],
        format="json",
    )
    assert "error_code" not in cov, cov
    assert [(y["nominal_age"], y["xiaoxian_branch"]) for y in cov["yearly_list"]] == [
        (35, "寅")
    ], cov["yearly_list"]
    assert [(d["age_range"], d["palace_branch"]) for d in cov["decadal_list"]] == [
        ("26~35", "酉")
    ], cov["decadal_list"]

    for tz_name, day_str in (
        ("Antarctica/Vostok", "1994-02-01"),
        ("Antarctica/Vostok", "1994-06-01"),
        ("Antarctica/Davis", "1964-11-01"),
    ):
        err = fatebridge.run(
            "ziwei_timing",
            {
                "birth_date": "1959-02-01",
                "birth_time": "12:30",
                "birth_timezone": "Asia/Bangkok",
                "birth_longitude": 100.5,
                "gender": "male",
                "age_divide": "birthday",
                "year_boundary_policy": "lichun",
                "analysis_timezone": tz_name,
                "window_start": day_str,
                "window_end": day_str,
            },
            include=["yearly_list", "decadal_list"],
            format="json",
        )
        assert err["status_code"] == 422, (tz_name, day_str, err)
        assert err["error_code"] == "validation_error", (tz_name, day_str, err)
        assert err["issues"][0]["code"] == "unresolved_timezone_offset", (
            tz_name,
            day_str,
            err,
        )


def test_ziwei_vostok_7h_gap_between_partial_and_undefined_days() -> None:
    gap = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1959-02-01",
            "birth_time": "12:30",
            "birth_timezone": "Antarctica/Vostok",
            "birth_longitude": 106.87,
            "gender": "male",
            "age_divide": "birthday",
            "year_boundary_policy": "lichun",
            "analysis_timezone": "UTC",
            "analysis_year": 1994,
            "analysis_month": 1,
            "analysis_day": 30,
            "analysis_hour": 12,
            "window_start": "1994-01-31T17:00:00Z",
            "window_end": "1994-01-31T23:59:59.999999Z",
        },
        include=["yearly_list", "decadal_list"],
        format="json",
    )
    assert "error_code" not in gap, gap
    assert [(y["nominal_age"], y["xiaoxian_branch"]) for y in gap["yearly_list"]] == [
        (35, "寅")
    ], gap["yearly_list"]
    assert [(d["age_range"], d["palace_branch"]) for d in gap["decadal_list"]] == [
        ("26~35", "酉")
    ], gap["decadal_list"]


def test_liuyao_explicit_utc_offset_no_unbound_local_error() -> None:
    bat = fatebridge.batch(
        context={"analysis_datetime": "2024-02-10T20:30:00-05:00"},
        calls=[{"tool": "liuyao"}],
        format="json",
    )
    assert bat["results"][0]["ok"] is True, bat
    assert bat["results"][0]["result"]["current_code"] == "110001", bat["results"][0]

    for off in ("-05:00", "-04:00"):
        solo = fatebridge.run(
            "liuyao",
            {
                "analysis_year": 2024,
                "analysis_month": 11,
                "analysis_day": 3,
                "analysis_hour": 1,
                "analysis_minute": 30,
                "analysis_timezone": "America/New_York",
                "analysis_utc_offset": off,
            },
            format="json",
        )
        assert "error_code" not in solo, (off, solo)
