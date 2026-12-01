from __future__ import annotations

from datetime import datetime, timedelta, timezone
from itertools import product

import pytest

from fatebridge.application.execution import run_tool
from fatebridge.core.metaphysics.common import MetaphysicsSeed
from fatebridge.core.qimen import (
    QIMEN_STAR_DISPLAY,
    build_earth_plate,
    build_palace_geometry,
    build_qimen_board,
    build_qimen_leaders,
    qimen_futou_for_ganzhi,
)
from fatebridge.services.sanshi import (
    calculate_qimen_analysis,
    calculate_sanshiunited_analysis,
)
from fatebridge.utils.civil_time import NominalClockLabel
from tests.support.transports import AS_OF, SPECS, business


def _make_seed(
    *,
    day_ganzhi: str,
    time_ganzhi: str,
    current_term: str,
    days_since_current: float,
    term_day_ganzhi: str | None = None,
) -> MetaphysicsSeed:
    civil = datetime(2028, 4, 6, 9, 33, tzinfo=timezone(timedelta(hours=8)))
    return MetaphysicsSeed(
        input_datetime=civil,
        clock=NominalClockLabel.from_local_datetime(civil),
        timezone="+08:00",
        longitude=121.4737,
        applied_true_solar=False,
        total_correction_minutes=0.0,
        pillars={
            "year": ("戊", "申"),
            "month": ("丙", "辰"),
            "day": (day_ganzhi[0], day_ganzhi[1]),
            "hour": (time_ganzhi[0], time_ganzhi[1]),
        },
        calendar_context={
            "current_solar_term": {
                "name": current_term,
                "day_ganzhi": term_day_ganzhi,
            },
            "solar_term_delta": {
                "days_since_current": days_since_current,
            },
        },
        input_offset_visible=False,
    )


def test_build_qimen_board_uses_day_ganzhi_for_sanyuan() -> None:
    seed = _make_seed(
        day_ganzhi="辛酉",
        time_ganzhi="癸巳",
        current_term="清明",
        days_since_current=2.0,
    )

    result = build_qimen_board(seed)

    assert result["yuan"] == "下元"
    assert result["ju_number"] == 6
    assert result["ju_text"] == "阳遁六局下元"


def test_build_qimen_board_resolves_futou_from_day_ganzhi() -> None:
    seed = _make_seed(
        day_ganzhi="辛酉",
        time_ganzhi="癸巳",
        current_term="清明",
        days_since_current=2.0,
        term_day_ganzhi="乙丑",
    )

    result = build_qimen_board(seed)

    assert result["fu_tou"] == qimen_futou_for_ganzhi("辛酉")
    assert result["fu_tou"] != "乙丑"


def test_sanshiunited_qimen_matches_dedicated_qimen_service() -> None:
    dedicated = calculate_qimen_analysis(
        analysis_year=2028,
        analysis_month=4,
        analysis_day=6,
        analysis_hour=9,
        analysis_minute=33,
        analysis_timezone="+08:00",
        analysis_longitude=121.4667,
    )
    aggregate = calculate_sanshiunited_analysis(
        analysis_year=2028,
        analysis_month=4,
        analysis_day=6,
        analysis_hour=9,
        analysis_minute=33,
        analysis_timezone="+08:00",
        analysis_latitude="31n13",
        analysis_longitude="121e28",
    )

    assert aggregate["qimen"]["ju_text"] == dedicated["ju_text"]
    assert aggregate["qimen"]["fu_tou"] == dedicated["fu_tou"]
    assert "subresults" not in aggregate


def test_calculate_qimen_analysis_keeps_day_reference_and_uses_hour_xun() -> None:
    result = calculate_qimen_analysis(
        analysis_year=2028,
        analysis_month=4,
        analysis_day=6,
        analysis_hour=9,
        analysis_minute=33,
        analysis_timezone="+08:00",
        analysis_longitude=121.4667,
    )

    assert result["ju_text"] == "阳遁六局下元"
    assert result["yuan"] == "下元"
    assert result["ju_number"] == 6
    assert result["fu_tou"] == "己未"
    assert result["day_xun_head"] == "甲寅"
    assert result["xun_head"] == "甲申"
    assert result["day_kongwang"] == "子丑空"
    assert result["kongwang"] == "午未空"
    assert result["zhifu"]["star"] == "天任"
    assert result["zhishi"]["door"] == "生门"


@pytest.mark.parametrize("dun,ju", list(product(["阳遁", "阴遁"], range(1, 10))))
def test_all_1080_boards_preserve_stars_stems_doors_gods_and_leaders(dun, ju) -> None:
    stems, branches = "甲乙丙丁戊己庚辛壬癸", "子丑寅卯辰巳午未申酉戌亥"
    for i in range(60):
        hour = stems[i % 10] + branches[i % 12]
        text = f'{dun}{"一二三四五六七八九"[ju-1]}局上元'
        earth = build_earth_plate(text)
        leader = build_qimen_leaders(hour, earth, dun_type=dun)
        palaces = build_palace_geometry(earth=earth, leader=leader)
        outer = [p for p in palaces if p["trigram"] != "中"]
        assert sorted(
            s for p in outer for s in [p["star"], *p["hosted_stars"]]
        ) == sorted(["天蓬", "天芮", "天冲", "天辅", "天禽", "天心", "天柱", "天任", "天英"])
        assert sorted(s for p in outer for s in p["heaven_stems"]) == sorted(
            "戊己庚辛壬癸丁丙乙"
        )
        assert len({p["door"] for p in outer}) == 8
        assert len({p["god"] for p in outer}) == 8
        assert sum(p["god"] == "值符" for p in palaces) == 1
        center = palaces[4]
        assert (
            center["door"]
            is center["god"]
            is center["star"]
            is center["heaven_stem"]
            is None
        )
        at = next(p for p in outer if p["trigram"] == leader["star_gong"])
        assert QIMEN_STAR_DISPLAY[leader["star"]] in [
            at["star"],
            *at["hosted_stars"],
        ]
        assert leader["zhifu_heaven_stem"] in at["heaven_stems"]
        assert at["god"] == "值符"
        if i % 10 == 0:
            assert all(p["heaven_stem"] == p["earth_stem"] for p in outer)
        else:
            pass


@pytest.mark.parametrize(
    "method,month,day,hour,term,ju,conflicts",
    [
        ("zhirun", 1, 19, 23, "大寒", "阳遁三局上元", []),
        ("chaibu", 1, 19, 23, "小寒", "阳遁二局上元", []),
        ("zhirun", 7, 5, 8, "小暑", "阴遁八局上元", []),
        (
            "chaibu",
            7,
            5,
            8,
            "夏至",
            "阴遁九局上元",
            [
                (
                    "vol4-yin9-gengchen-door",
                    "坎",
                    "坤",
                    "unresolved_print_rule_disagreement",
                )
            ],
        ),
        (
            "chaibu",
            6,
            26,
            8,
            "夏至",
            "阴遁三局中元",
            [
                (
                    "de-shi-yin3-renchen",
                    "杜门",
                    "开门",
                    "unresolved_scan_rule_disagreement",
                )
            ],
        ),
    ],
)
def test_ju_method_keeps_printed_conflicts_visible_across_transports(
    method: str,
    month: int,
    day: int,
    hour: int,
    term: str,
    ju: str,
    conflicts: list[tuple[str, str, str, str]],
    surface_calls,
) -> None:
    http, mcp, code, cli = surface_calls(
        SPECS["qimen"],
        {
            "analysis_year": 2026,
            "analysis_month": month,
            "analysis_day": day,
            "analysis_hour": hour,
            "analysis_timezone": "+08:00",
            "use_true_solar_time": False,
            "qimen_options": {"ju_method": method},
        },
        projection={
            "fields": ["ju_method", "ju_term", "ju_text", "source_disagreements"],
        },
        rest_as_of=AS_OF,
    )
    assert http.status_code == 200, http.text
    assert not mcp.is_error and code == 0
    assert business(http.json()) == business(mcp.structured_content) == business(cli)
    board = cli
    assert (board["ju_method"], board["ju_term"], board["ju_text"]) == (
        method,
        term,
        ju,
    )
    assert [
        (row["case_id"], row["source_value"], row["computed_value"], row["status"])
        for row in board["source_disagreements"]
    ] == conflicts


def test_zhirun_continuous_across_2000_to_2029_boundaries() -> None:
    from fatebridge.core.qimen.calendar import build_zhirun_map

    for year in range(2000, 2029):
        m1 = build_zhirun_map(year, "Asia/Shanghai")
        m2 = build_zhirun_map(year + 1, "Asia/Shanghai")
        diffs = [
            key
            for key in (m1.keys() & m2.keys())
            if int(key[:4]) >= year - 1 and m1[key] != m2[key]
        ]
        assert not diffs, (year, diffs)

    # Known 2010-11-24..12-25 transitions under classical 9-day Zhirun must agree across 2010 and 2011 maps.
    m2010 = build_zhirun_map(2010, "Asia/Shanghai")
    m2011 = build_zhirun_map(2011, "Asia/Shanghai")
    assert m2010["20101124"] == m2011["20101124"] == ("小雪", "戊寅")
    assert m2010["20101125"] == m2011["20101125"] == ("大雪", "己卯")
    assert m2010["20101209"] == m2011["20101209"] == ("大雪", "癸巳")
    assert m2010["20101210"] == m2011["20101210"] == ("大雪", "甲午")
    assert m2010["20101225"] == m2011["20101225"] == ("冬至", "己酉")


def test_qimen_2024_12_23_zhirun_chaibu_maoshan_fei_and_lodging() -> None:
    import json

    common = dict(
        analysis_year=2024,
        analysis_month=12,
        analysis_day=23,
        analysis_hour=12,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    zhirun = calculate_qimen_analysis(**common, qimen_options={"ju_method": "zhirun"})
    chaibu = calculate_qimen_analysis(**common, qimen_options={"ju_method": "chaibu"})
    maoshan = calculate_qimen_analysis(**common, qimen_options={"ju_method": "maoshan"})
    fei = calculate_qimen_analysis(**common, qimen_options={"layout": "fei"})
    gen8 = calculate_qimen_analysis(**common, qimen_options={"lodging_policy": "gen8"})
    yg = calculate_qimen_analysis(
        **common, qimen_options={"lodging_policy": "yin_gen_yang_kun"}
    )

    assert zhirun["ju_term"] == "大雪"
    assert zhirun["ju_text"] == "阴遁一局下元"
    assert chaibu["ju_term"] == "冬至"
    assert chaibu["ju_text"] == "阳遁四局下元"
    assert maoshan["ju_term"] == "冬至"
    assert maoshan["ju_text"] == "阳遁一局上元"

    # Debloated audit payload < 20 KB
    assert len(json.dumps(zhirun, ensure_ascii=False)) < 20_000

    # Feipan places 9 stars & 9 gods across all 9 palaces including center
    assert fei["palaces"][4]["star"] == "天禽"
    assert fei["palaces"][4]["god"] is not None
    assert len({p["star"] for p in fei["palaces"]}) == 9
    assert len({p["god"] for p in fei["palaces"]}) == 9

    # Lodging policies
    assert any(
        p["trigram"] == "艮" and p["hosted_stars"] == ["天禽"] for p in gen8["palaces"]
    )
    assert any(
        p["trigram"] == "艮" and p["hosted_stars"] == ["天禽"] for p in yg["palaces"]
    )

    # Hidden stems, horse star, void palaces, and empty center door_hexagram
    assert set(zhirun["hidden_stems_palace_map"]) == {
        "kan_1",
        "kun_2",
        "zhen_3",
        "xun_4",
        "zhong_5",
        "qian_6",
        "dui_7",
        "gen_8",
        "li_9",
    }
    assert zhirun["palaces"][4]["door_hexagram"] == {}
    assert zhirun["horse_star"]["branch"] == "申"
    assert zhirun["void_palaces"]["hour"]

    # Legacy camelCase palaceShift is rejected; snake_case palace_shift=0 is accepted
    bad_shift = calculate_qimen_analysis(**common, qimen_options={"palaceShift": 0})
    assert "error" in bad_shift
    ok_shift = calculate_qimen_analysis(**common, qimen_options={"palace_shift": 0})
    assert "error" not in ok_shift

    from fatebridge.application.examples import evidence_views
    from fatebridge.services.tool_catalog import all_catalog

    qimen_spec = next(s for s in all_catalog() if s.name == "qimen")
    views = evidence_views(qimen_spec) or {}
    assert "hidden_stems" in views
    assert all(v.get("purpose") and "when" not in v for v in views.values())


def test_sanshi_corner_lodging_modes() -> None:
    for mode, expected_prefix in (
        ("both", "corner_lodged_both"),
        ("first_branch", "corner_lodged_first"),
        ("second_branch", "corner_lodged_second"),
        ("unassessed", "not_assessed"),
    ):
        res = calculate_sanshiunited_analysis(
            analysis_year=2028,
            analysis_month=4,
            analysis_day=6,
            analysis_hour=9,
            analysis_minute=33,
            analysis_timezone="+08:00",
            analysis_latitude="31n13",
            analysis_longitude="121e28",
            corner_lodging=mode,
        )
        entries = res["synthesis"]["palace_correspondences"]["entries"]
        assert any(e["liuren"]["status"] == expected_prefix for e in entries)


def test_qimen_request_accepts_palace_shift_zero_and_rejects_invalid() -> None:
    base_payload = {
        "analysis_year": 2026,
        "analysis_month": 5,
        "analysis_day": 15,
        "analysis_hour": 10,
        "analysis_timezone": "Asia/Shanghai",
        "use_true_solar_time": False,
    }
    ok = run_tool(
        SPECS["qimen"],
        {**base_payload, "qimen_options": {"palace_shift": 0}},
    )
    assert not ok.failed and ok.status_code == 200

    legacy = run_tool(
        SPECS["qimen"],
        {**base_payload, "qimen_options": {"palaceShift": 0}},
    )
    assert legacy.failed and legacy.status_code == 422
    assert any(
        issue.get("code") == "extra_forbidden"
        and issue.get("path") == "qimen_options.palaceShift"
        for issue in legacy.payload.get("issues", [])
    )

    for bad_val in (1, -1, False, 0.0, "0"):
        bad = run_tool(
            SPECS["qimen"],
            {**base_payload, "qimen_options": {"palace_shift": bad_val}},
        )
        assert bad.failed and bad.status_code == 422

    with_lat = run_tool(
        SPECS["qimen"],
        {**base_payload, "analysis_latitude": 39.9042},
    )
    assert not with_lat.failed and with_lat.status_code == 200
    assert "qimen" not in with_lat.payload and "palaces" in with_lat.payload
