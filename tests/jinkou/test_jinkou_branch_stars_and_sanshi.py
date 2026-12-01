"""Regression tests for SanShi center-5 symmetry, request forwarding, and Jinkou stars."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fatebridge.core.contracts.jinkou import Jinkou, require_complete_branch_stars
from fatebridge.core.contracts.sanshi import SanshiCombinedChartOutput
from fatebridge.core.metaphysics.jinkou import build_jinkou_board
from fatebridge.core.metaphysics.sanshi_correspondences import palace_correspondences
from fatebridge.core.metaphysics.seed import build_analysis_seed
from fatebridge.core.requests.sanshi import SanShiUnitedRequest
from fatebridge.services.sanshi import calculate_sanshiunited_analysis


def test_sanshi_center_5_lodging_symmetry_gen8_and_fei() -> None:
    # Find a timestamp where a Taiyi marker lands in center 5
    gen8 = calculate_sanshiunited_analysis(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=14,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
        qimen_options={"lodging_policy": "gen8"},
        taiyi_options={"calculation_mode": "year"},
    )
    SanshiCombinedChartOutput.model_validate(gen8)

    # Force a taiyi marker to center 5 to verify Qimen + Liuren symmetric lodging
    fake_taiyi = {
        "core_board": {
            **gen8["taiyi"]["core_board"],
            "main_vice_general": 5,
        }
    }
    corr_gen8 = palace_correspondences(fake_taiyi, gen8["qimen"], gen8["liuren"])
    entry5 = next(e for e in corr_gen8["entries"] if e["taiyi_number"] == 5)
    assert entry5["qimen"]["trigram"] == "艮"
    assert entry5["qimen"]["index"] == 8
    assert entry5["qimen"]["star"] is not None
    assert entry5["liuren"]["status"] == "center_lodged_gen8"
    assert [c["earth_branch"] for c in entry5["liuren"]["sector_candidates"]] == [
        "丑",
        "寅",
    ]

    # When layout="fei", center 5 keeps Qimen's actual 中五宫 without lodging
    fei_res = calculate_sanshiunited_analysis(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=14,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
        qimen_options={"layout": "fei"},
    )
    corr_fei = palace_correspondences(fake_taiyi, fei_res["qimen"], fei_res["liuren"])
    entry5_fei = next(e for e in corr_fei["entries"] if e["taiyi_number"] == 5)
    assert entry5_fei["qimen"]["trigram"] == "中"
    assert entry5_fei["qimen"]["index"] == 5
    assert entry5_fei["qimen"]["star"] == fei_res["qimen"]["palaces"][4]["star"]
    assert entry5_fei["qimen"]["star"] is not None


def test_sanshi_request_liuren_yue_enum_and_option_forwarding() -> None:
    with pytest.raises(ValidationError):
        SanShiUnitedRequest(
            analysis_year=2026,
            analysis_month=5,
            analysis_day=15,
            analysis_hour=10,
            liuren_yue="申",  # type: ignore[arg-type]
        )

    req = SanShiUnitedRequest(
        analysis_year=2026,
        analysis_month=5,
        analysis_day=15,
        analysis_hour=10,
        analysis_timezone="Asia/Shanghai",
        analysis_utc_offset="+08:00",
        analysis_latitude=39.9042,
        analysis_longitude=116.4074,
        liuren_yue="shen",
        liuren_diurnal_mode="sunrise_sunset",
        liuren_month_general_mode="true_solar_longitude",
        liuren_shehai_method="meng_zhong_first",
        liuren_harm_include_terminal=True,
    )
    res = calculate_sanshiunited_analysis(**req.service_inputs())
    assert "error" not in res
    SanshiCombinedChartOutput.model_validate(res)
    assert res["liuren"]["month_general"]["branch"] == "申"
    assert res["liuren"]["meta"]["diurnal_mode"] == "sunrise_sunset"
    assert res["liuren"]["meta"]["month_general_mode"] == "true_solar_longitude"
    assert res["liuren"]["meta"]["shehai_method"] == "meng_zhong_first"
    assert res["liuren"]["meta"]["harm_include_terminal"] is True
    assert "civil_clock_resolution" in res["qimen"]["calendar_policy"]
    assert "civil_clock_resolution" in res["taiyi"]["calendar_rules"]
    assert "civil_clock_resolution" in res["taiyi"]["calendar_summary"]


def test_jinkou_expanded_17_branch_stars() -> None:
    seed = build_analysis_seed(
        analysis_year=2026,
        analysis_month=4,
        analysis_day=6,
        analysis_hour=12,
        analysis_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    board = build_jinkou_board(seed, None, di_fen="申", gender="male")
    Jinkou.model_validate(board)
    require_complete_branch_stars(board)
    checks = {c["id"]: c for c in board["branch_stars"]["checks"]}
    assert list(checks) == [
        "tianxi",
        "tianma",
        "yima",
        "sangche",
        "sangmen",
        "diaoke",
        "tianshe",
        "youdu",
        "ludu",
        "jiesha",
        "zaisha",
        "tiande",
        "yuede",
        "huagai",
        "taohua",
        "wugui",
        "feifu",
    ]
    # 2026 丙午年 (y=午 -> 飞符=戌), 辰月 (m_idx=2 -> 天德=亥, 月德=亥, 五鬼=辰)
    assert checks["feifu"]["target"] == "戌"
    assert checks["tiande"]["target"] == "亥"
    assert checks["yuede"]["target"] == "亥"
    assert checks["wugui"]["target"] == "辰"
    # Verify 游都/鲁都 clash symmetry & 劫煞/灾煞/华盖/桃花
    day_stem, day_branch = board["branch_stars"]["day_ganzhi"]
    expected_youdu = dict(zip("甲乙丙丁戊己庚辛壬癸", "丑子寅巳申丑子寅巳申"))[day_stem]
    expected_ludu = dict(zip("甲乙丙丁戊己庚辛壬癸", "未午申亥寅未午申亥寅"))[day_stem]
    assert checks["youdu"]["target"] == expected_youdu
    assert checks["ludu"]["target"] == expected_ludu
    assert (
        checks["jiesha"]["target"]
        == dict(zip("子丑寅卯辰巳午未申酉戌亥", "巳寅亥申巳寅亥申巳寅亥申"))[day_branch]
    )
    assert (
        checks["zaisha"]["target"]
        == dict(zip("子丑寅卯辰巳午未申酉戌亥", "午卯子酉午卯子酉午卯子酉"))[day_branch]
    )
