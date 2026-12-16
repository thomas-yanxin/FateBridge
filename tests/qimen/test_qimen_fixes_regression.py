"""Regression tests for Qimen Dunjia fei-plate, Zhirun lead, and pattern fixes."""

from __future__ import annotations

from itertools import product

import pytest

from fatebridge.core.contracts.qimen import QimenOutput
from fatebridge.core.qimen import (
    QIMEN_DOOR_DISPLAY,
    build_earth_plate,
    build_palace_geometry,
    build_qimen_board,
    build_qimen_leaders,
)
from fatebridge.core.qimen.board import FEI_GOD_PROFILES
from fatebridge.core.qimen.calendar import (
    QIMEN_ZHIRUN_MIN_LEAD_DAYS,
    build_continuous_zhirun_schedule,
)
from fatebridge.core.qimen.patterns import FIVE_JIA, NATIVE_DOORS
from fatebridge.services.sanshi import calculate_qimen_analysis
from tests.qimen.test_qimen_accuracy import _make_seed


def test_fei_god_profiles_place_taichang_at_index_5() -> None:
    assert FEI_GOD_PROFILES["yanyi_text"] == [
        "值符",
        "螣蛇",
        "太阴",
        "六合",
        "白虎",
        "太常",
        "玄武",
        "九地",
        "九天",
    ]
    assert FEI_GOD_PROFILES["yanyi_diagrams"] == [
        "值符",
        "螣蛇",
        "太阴",
        "六合",
        "勾陈",
        "太常",
        "朱雀",
        "九地",
        "九天",
    ]
    assert FEI_GOD_PROFILES["yanyi_text"][5] == "太常"
    assert FEI_GOD_PROFILES["yanyi_diagrams"][5] == "太常"


def test_fei_yang5_jiazi_yields_exact_fuyin_and_preserves_center_door() -> None:
    seed = _make_seed(
        day_ganzhi="甲子",
        time_ganzhi="甲子",
        current_term="谷雨",
        days_since_current=1.0,
    )
    board = build_qimen_board(seed, ju_method="chaibu", layout="fei")
    assert board["ju_text"] == "阳遁五局上元"
    assert board["zhishi"]["code"] == "中"
    assert board["zhishi"]["door"] is None
    assert board["zhishi"]["trigram"] == "中"
    assert board["zhifu"]["star"] == "天禽"
    assert board["zhifu"]["trigram"] == "中"
    assert board["structure"]["stars_fuyin"] is True
    assert board["structure"]["doors_fuyin"] is True
    assert board["structure"]["stems_fuyin"] is True
    for palace in board["palaces"]:
        if palace["trigram"] == "中":
            assert palace["door"] is None
            assert palace["star"] == "天禽"
            assert palace["god"] == "值符"
        else:
            assert palace["door"] == NATIVE_DOORS[palace["trigram"]]
            assert palace["heaven_stem"] == palace["earth_stem"]
    QimenOutput.model_validate(board)


@pytest.mark.parametrize("dun,ju", list(product(["阳遁", "阴遁"], range(1, 10))))
def test_all_1080_fei_boards_preserve_9_stars_gods_and_8_doors(
    dun: str, ju: int
) -> None:
    stems, branches = "甲乙丙丁戊己庚辛壬癸", "子丑寅卯辰巳午未申酉戌亥"
    for i in range(60):
        hour = stems[i % 10] + branches[i % 12]
        text = f'{dun}{"一二三四五六七八九"[ju - 1]}局上元'
        earth = build_earth_plate(text)
        leader = build_qimen_leaders(hour, earth, dun_type=dun, layout="fei")
        palaces = build_palace_geometry(
            earth=earth, leader=leader, time_ganzhi=hour, layout="fei"
        )
        assert sorted(p["star"] for p in palaces) == sorted(
            ["天蓬", "天芮", "天冲", "天辅", "天禽", "天心", "天柱", "天任", "天英"]
        )
        assert sorted(p["god"] for p in palaces) == sorted(
            FEI_GOD_PROFILES["yanyi_text"]
        )
        doors = [p["door"] for p in palaces if p["door"] is not None]
        assert sorted(doors) == sorted(QIMEN_DOOR_DISPLAY.values())
        assert sum(p["door"] is None for p in palaces) == 1


def test_zhirun_min_lead_days_is_9_classical_intercalation() -> None:
    assert QIMEN_ZHIRUN_MIN_LEAD_DAYS == 9
    # Prev Daxue is 甲午 (idx 30, futou 庚寅=26? No: 甲午=30, futou=甲午=30 -> lead 0)
    # Use initial Daxue at ord=100 (癸卯, idx 39 -> futou 甲午=30, lead=9) vs ord=99 (壬寅, idx 38, lead=8).
    sched_8 = build_continuous_zhirun_schedule(((99, "壬寅"),), ((280, 464),))
    sched_9 = build_continuous_zhirun_schedule(((100, "癸卯"),), ((280, 464),))
    # With 8-day lead, first Daxue is NOT repeated -> Winter Solstice starts after 15 days (ord 106)
    assert sched_8["00010416"][0] == "冬至"
    # With 9-day lead, first Daxue IS repeated -> ord 106 is still Daxue
    assert sched_9["00010416"][0] == "大雪"


def test_fuyin_hidden_stems_enter_center_and_patterns_fixes() -> None:
    # 阳遁一局 甲子时: 坎一伏吟 -> 暗干入中五 ("中" -> "戊")
    seed_fuyin = _make_seed(
        day_ganzhi="甲子",
        time_ganzhi="甲子",
        current_term="冬至",
        days_since_current=1.0,
    )
    fuyin_board = build_qimen_board(seed_fuyin, ju_method="chaibu")
    assert fuyin_board["hidden_stems_palace_map"]["zhong_5"] == "戊"

    # 青龙返首 (戊+丙) & 飞鸟跌穴 (丙+戊) must fire even outside 甲子旬 (e.g. 甲戌旬!)
    # Check 戊/丙 combinations in 甲戌旬 across all 9 Yang-dun ju
    found_fan = False
    found_niao = False
    for ju in range(1, 10):
        e = build_earth_plate(f'阳遁{"一二三四五六七八九"[ju - 1]}局上元')
        for hour_gz in (
            "乙亥",
            "丙子",
            "丁丑",
            "戊寅",
            "己卯",
            "庚辰",
            "辛巳",
            "壬午",
            "癸未",
        ):
            s = _make_seed(
                day_ganzhi="甲子",
                time_ganzhi=hour_gz,
                current_term="冬至",
                days_since_current=1.0,
            )
            # Build with chaibu for matching ju: use ju directly via service or seed term
            from fatebridge.core.qimen.patterns import enrich_qimen_evidence

            leader = build_qimen_leaders(hour_gz, e, dun_type="阳遁")
            palaces = build_palace_geometry(earth=e, leader=leader, time_ganzhi=hour_gz)
            b = {
                "ju_text": f'阳遁{"一二三四五六七八九"[ju - 1]}局上元',
                "ju_term": "冬至",
                "ju_method": "chaibu",
                "layout": "direct",
                "day_ganzhi": "甲子",
                "time_ganzhi": hour_gz,
                "day_xun_head": "甲子",
                "day_kongwang": "戌亥空",
                "kongwang": "申酉空",
                "palaces": palaces,
            }
            enrich_qimen_evidence(b, seed=s, leader=leader)
            for pat in b["patterns"]:
                if pat["rule_id"] == "dragon_returns_head":
                    assert pat["facts"]["heaven_stem"] == "戊"
                    assert pat["facts"]["earth_stem"] == "丙"
                    found_fan = True
                if pat["rule_id"] == "flying_bird_enters_cave":
                    assert pat["facts"]["heaven_stem"] == "丙"
                    assert pat["facts"]["earth_stem"] == "戊"
                    found_niao = True
    assert found_fan and found_niao

    # 人假 in FIVE_JIA + 六仪入墓 + deduplicated dragon_dun
    assert ("human_jia", "人假", "惊门", frozenset("壬"), "九天") in FIVE_JIA
    res = calculate_qimen_analysis(
        analysis_year=2026,
        analysis_month=5,
        analysis_day=15,
        analysis_hour=10,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    QimenOutput.model_validate(res)
    from fatebridge.core.contracts import qimen as qimen_contracts

    assert not hasattr(qimen_contracts, "QimenOptions")
    assert "options_applied" not in QimenOutput.model_fields
    assert "reference" not in QimenOutput.model_fields
    # Ensure every palace has instrument_tombs list & no duplicate dragon_dun per palace
    dragon_palaces = [
        p["palace"] for p in res["patterns"] if p["rule_id"] == "dragon_dun"
    ]
    assert len(dragon_palaces) == len(set(dragon_palaces))
    for p in res["palaces"]:
        if p["trigram"] != "中":
            assert isinstance(p["instrument_tombs"], list)


def test_wave6_qimen_fei_yin_dun_and_jia_day_patterns() -> None:
    from fatebridge.services.sanshi import calculate_qimen_analysis

    # 2024-02-20 is a 甲寅 day; hidden stem for 甲寅 is 癸 -> 伏干格/飞干格 check 癸 vs 庚
    jia_day = calculate_qimen_analysis(
        analysis_year=2024,
        analysis_month=2,
        analysis_day=20,
        analysis_hour=10,
        analysis_minute=0,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    day_gz = (
        jia_day["four_pillars"]["day"]["stem"]
        + jia_day["four_pillars"]["day"]["branch"]
    )
    assert day_gz == "甲寅"
    has_geng_gui = any(
        "癸" in p["earth_stems"] and "庚" in p["heaven_stems"]
        for p in jia_day["palaces"]
    )
    has_gui_geng = any(
        "庚" in p["earth_stems"] and "癸" in p["heaven_stems"]
        for p in jia_day["palaces"]
    )
    names = {pat["name"] for pat in jia_day["patterns"]}
    if has_geng_gui:
        assert "伏干格" in names
    if has_gui_geng:
        assert "飞干格" in names

    # Yin Dun Feipan preserves 9 unique stars/gods and center 5 palace on Ju 1
    fei_yin = calculate_qimen_analysis(
        analysis_year=2024,
        analysis_month=12,
        analysis_day=23,
        analysis_hour=12,
        analysis_minute=0,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
        qimen_options={"layout": "fei", "ju_method": "zhirun"},
    )
    assert fei_yin["palaces"][4]["trigram"] == "中"
    assert len({p["star"] for p in fei_yin["palaces"]}) == 9
