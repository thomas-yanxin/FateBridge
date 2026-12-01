"""Regression tests for Da Liu Ren patterns, 五行俱顺 life stages, and yearly timing."""

from __future__ import annotations

from fatebridge.core.contracts.liuren import Liuren
from fatebridge.core.metaphysics.liureng import (
    build_life_stages,
    build_liureng_board,
    course_conditions,
    derive_selection,
    life_stage_cycle,
    twelve_god_layout,
)
from fatebridge.core.metaphysics.seed import build_analysis_seed
from fatebridge.core.requests.sanshi import LiurenYearlyTimingRequest
from fatebridge.services.sanshi import (
    calculate_liureng_gods,
    calculate_liureng_runyear,
)
from fatebridge.utils.birth_input import create_person_info
from fatebridge.utils.data import EARTHLY_BRANCHES, SEXAGENARY_CYCLE


def test_liuren_720_zhanguan_wuyin_xunqi_and_due_split() -> None:
    zhan_discrepancies = 0
    wuyin_hits = 0
    sanqi_hits = 0
    due_counts = {"幼度厄": 0, "长度厄": 0, "无禄": 0, "绝嗣": 0}
    legacy_due_hits = 0
    for day_gz in SEXAGENARY_CYCLE:
        for shift in range(12):
            sky = {
                b: EARTHLY_BRANCHES[(i + shift) % 12]
                for i, b in enumerate(EARTHLY_BRANCHES)
            }
            earth = {v: k for k, v in sky.items()}
            sel = derive_selection(day_gz, sky)
            layout = twelve_god_layout(
                hour_branch="子",
                month_general_branch=EARTHLY_BRANCHES[shift],
                day_stem=day_gz[0],
                is_diurnal=True,
            )
            trans = {
                p: {
                    "branch": b,
                    "god": layout["god_by_sky"][b],
                    "earth_branch": earth[b],
                }
                for p, b in zip(("initial", "middle", "final"), sel["branches"])
            }
            cc = course_conditions(day_gz, trans)
            names = sel["classification"]["named_patterns"]
            if ("B01" in cc["matched_ids"]) != ("斩关" in names):
                zhan_discrepancies += 1
            if "芜淫" in names:
                wuyin_hits += 1
            if "三奇" in names:
                sanqi_hits += 1
            if "度厄" in names:
                legacy_due_hits += 1
            for k in due_counts:
                if k in names:
                    due_counts[k] += 1
    assert zhan_discrepancies == 0
    assert wuyin_hits == 28
    assert sanqi_hits == 186
    assert legacy_due_hits == 0
    assert due_counts == {"幼度厄": 24, "长度厄": 16, "无禄": 5, "绝嗣": 7}


def test_liuren_five_element_forward_default_and_ziping_option() -> None:
    sky = {b: b for b in EARTHLY_BRANCHES}
    for stem, expected_cs in (
        ("甲", "亥"),
        ("乙", "亥"),
        ("丙", "寅"),
        ("丁", "寅"),
        ("戊", "寅"),
        ("己", "寅"),
        ("庚", "巳"),
        ("辛", "巳"),
        ("壬", "申"),
        ("癸", "申"),
    ):
        cycle = life_stage_cycle(stem)
        assert cycle[expected_cs] == "长生"
        ls = build_life_stages(stem, sky)
        assert ls["direction"] == "顺"
        assert ls["changsheng_branch"] == expected_cs

    # Ziping Yin-Yang option remains available
    assert life_stage_cycle("乙", school="ziping_yinyang")["午"] == "长生"
    assert build_life_stages("乙", sky, school="ziping_yinyang")["direction"] == "逆"

    # 日禄 preserves 甲寅乙卯丙戊巳丁己午庚申辛酉壬亥癸子 even on Yin stems
    seed = build_analysis_seed(
        analysis_year=2026,
        analysis_month=4,
        analysis_day=5,  # 己日 or check day_lu directly
        analysis_hour=12,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    board = build_liureng_board(seed)
    Liuren.model_validate(board)
    day_lu = next(s for s in board["auxiliary_stars"]["stars"] if s["id"] == "day_lu")
    expected_lu = dict(zip("甲乙丙丁戊己庚辛壬癸", "寅卯巳午巳午申酉亥子"))[
        seed.pillars["day"][0]
    ]
    assert day_lu["branch"] == expected_lu


def test_liuren_chart_wires_birth_date_to_emptiness_and_god_yin() -> None:
    res = calculate_liureng_gods(
        analysis_year=2026,
        analysis_month=4,
        analysis_day=6,
        analysis_hour=9,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
        birth_date="2003-02-06",
    )
    assert "error" not in res
    assert res["birth_year_derivation"]["natal_branch"] == "未"
    assert res["emptiness_evidence"]["year_fate_earth_branches"] == {
        "natal": "未",
        "annual": None,
    }
    assert res["emptiness_evidence"]["nianming_status"] == "partial"
    wei_upper = next(
        row["sky_branch"] for row in res["twelve_board"] if row["earth_branch"] == "未"
    )
    assert res["god_yin"]["year_fate_uppers"] == {"natal": wei_upper, "annual": None}


def test_liuren_yearly_timing_defaults_tst_on_and_supports_lichun_boundary() -> None:
    assert LiurenYearlyTimingRequest.model_fields["use_true_solar_time"].default is True
    assert (
        LiurenYearlyTimingRequest.model_fields["birth_year_boundary"].default
        == "lunar_new_year"
    )

    person = create_person_info(
        birth_year=2003,
        birth_month=2,
        birth_day=2,
        birth_hour=12,
        name="边界",
        gender="male",
        birth_place="杭州",
        birth_timezone="Asia/Shanghai",
    )
    lny = calculate_liureng_runyear(
        person,
        analysis_year=2026,
        analysis_month=4,
        analysis_day=6,
        analysis_hour=9,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
        birth_year_boundary="lunar_new_year",
        window_start="2026-01-01",
        window_end="2026-12-31",
    )
    lc = calculate_liureng_runyear(
        person,
        analysis_year=2026,
        analysis_month=4,
        analysis_day=6,
        analysis_hour=9,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
        birth_year_boundary="lichun",
        window_start="2026-01-01",
        window_end="2026-12-31",
    )
    assert lny["runyear"]["year_fate"]["natal"]["subject_ganzhi"] == "癸未"
    assert lc["runyear"]["year_fate"]["natal"]["subject_ganzhi"] == "壬午"
    assert lny["runyear"]["age"] == 24
    assert lc["runyear"]["age"] == 25
    assert lny["runyear"]["age_calendar"]["year_boundary"] == "正月初一00:00"
    assert lc["runyear"]["age_calendar"]["year_boundary"] == "立春"
    assert [row["lunar_year"] for row in lc["runyear"]["annual_timeline"]] == [
        2025,
        2026,
    ]
