"""Golden regression tests for BaZi, calendar, timing, and compatibility fixes."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from fatebridge.analysis.bazi_timing_effects import BaziTimingEffectsAnalysis
from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.core.bazi.compatibility import (
    analyze_cross_shensha,
    analyze_day_pillar_synergy,
)
from fatebridge.core.bazi.relations import (
    collect_pillar_pair_interactions,
    collect_target_branch_relations,
    pair_relations,
)
from fatebridge.core.bazi.shensha import (
    CI_GUAN_PILLARS,
    DE_XIU_GROUPS,
    HONG_YAN_TARGETS,
    TUI_SHEN_PILLARS,
    build_shensha_profile,
)
from fatebridge.core.bazi.strength import (
    DIAOHOU_TABLE,
    analyze_elements_and_structure,
)
from fatebridge.core.bazi.timing import analyze_timing_interactions
from fatebridge.core.requests.bazi_timing import TimingAnalysisRequest
from fatebridge.core.requests.compatibility import (
    SukuyoCompatibilityRequest,
    TwoPersonCompatibilityRequest,
)
from fatebridge.core.solar_time import normalize_birth_time
from fatebridge.services.bazi import calculate_bazi_birth
from fatebridge.services.bazi_timing import (
    calculate_comprehensive_timing,
    calculate_jieqi_timeline_analysis,
)
from fatebridge.services.birth_context import build_birth_computation_context
from fatebridge.services.calendar_tools import calculate_nongli_time
from fatebridge.services.timing_uncertainty import analyze_birth_time_range
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.utils.birth_input import PersonInfo
from fatebridge.utils.errors import validation_error_result

SPECS = {spec.name: spec for spec in all_catalog()}


def test_kongwang_strips_display_suffix_and_checks_sida_nayin() -> None:
    pillars = {
        "year": ("甲", "子"),
        "month": ("丙", "寅"),
        "day": ("甲", "子"),
        "hour": ("壬", "辰"),  # 长流水 (water NaYin)
    }
    profile = build_shensha_profile(pillars=pillars, gender="male")
    kw = profile["kongwang"]
    assert kw["by_pillar"]["day"] == ["戌", "亥"]
    assert kw["day_kongwang"] == ["戌", "亥"]
    assert kw["sida_kongwang_element"] == "water"
    assert kw["sida_kongwang"] == {
        "element": "water",
        "positions": ["hour"],
        "triggered": True,
    }
    entries = {row["label"]: row["value"] for row in profile["natal_entries"]}
    assert entries["日柱空亡"] == "戌亥空"
    assert entries["年柱空亡"] == "戌亥空"

    # 甲寅旬 (子丑空) -> metal missing; 庚午(路旁土), 辛巳(白蜡金 -> hour triggers)
    metal_pillars = {
        "year": ("庚", "午"),
        "month": ("己", "卯"),
        "day": ("甲", "寅"),
        "hour": ("辛", "巳"),
    }
    kw_metal = build_shensha_profile(pillars=metal_pillars, gender="female")["kongwang"]
    assert kw_metal["by_pillar"]["day"] == ["子", "丑"]
    assert kw_metal["sida_kongwang_element"] == "metal"
    assert kw_metal["sida_kongwang"] == {
        "element": "metal",
        "positions": ["hour"],
        "triggered": True,
    }


def test_compatibility_six_harm_and_peach_blossom_union() -> None:
    p1 = {
        "year": ("甲", "申"),  # 桃花=酉
        "month": ("丙", "寅"),
        "day": ("甲", "子"),  # 子未害
        "hour": ("庚", "午"),
    }
    p2 = {
        "year": ("乙", "酉"),
        "month": ("丁", "卯"),
        "day": ("乙", "未"),
        "hour": ("辛", "巳"),
    }
    synergy = analyze_day_pillar_synergy(p1, p2)
    assert synergy["branch_six_harm"] is True

    # Year branch 申 -> 酉; Day branch 寅 -> 卯; BOTH must match p2's year(酉) & month(卯)
    p1_both = {
        "year": ("甲", "申"),
        "month": ("丙", "寅"),
        "day": ("丙", "寅"),
        "hour": ("庚", "午"),
    }
    cross = analyze_cross_shensha(p1_both, p2)
    pb = next(
        row
        for row in cross["person1_activated_by_person2"]
        if row["star"] == "peach_blossom"
    )
    assert set(pb["positions"]) == {"year", "month"}


def test_timing_uncertainty_dayun_info_real_nominal_age_and_zi_policy() -> None:
    # Active Dayun populates period & pillar from dayun_info
    adult = PersonInfo(
        name="adult",
        gender="male",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    adult_res = calculate_comprehensive_timing(
        adult,
        analysis_year=2026,
        analysis_month=6,
        analysis_day=15,
        analysis_hour=12,
        birth_time_uncertainty_minutes=10,
    )
    dayun_cand = adult_res["birth_time_sensitivity"]["current_dayun_candidates"][0]
    assert dayun_cand["status"] == "active"
    assert dayun_cand["period"] is not None
    assert dayun_cand["pillar"] is not None

    # Pre-Dayun computes real nominal_age (2025-05-15 -> 2026-06-15 = age 1 -> 虚岁 2)
    kid = PersonInfo(
        name="kid",
        gender="male",
        birth_year=2025,
        birth_month=5,
        birth_day=15,
        birth_hour=23,
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    rollover = analyze_birth_time_range(
        kid,
        5,
        analysis_moment=datetime(2026, 6, 15, 12, 0),
        zi_hour_policy="day_rollover_at_23",
    )
    night_same = analyze_birth_time_range(
        kid,
        5,
        analysis_moment=datetime(2026, 6, 15, 12, 0),
        zi_hour_policy="night_zi_same_day_same_hour_stem",
    )
    assert rollover["current_dayun_candidates"][0]["nominal_age"] == 2
    assert rollover["pillars_candidates"][0]["pillars"]["day"] == "乙酉"
    assert night_same["pillars_candidates"][0]["pillars"]["day"] == "甲申"
    assert night_same["pillars_candidates"][0]["pillars"]["hour"] == "甲子"


def test_timing_request_rejects_unknown_hour_with_uncertainty() -> None:
    with pytest.raises(ValidationError) as exc_info:
        TimingAnalysisRequest(
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            birth_time_unknown=True,
            birth_time_uncertainty_minutes=15,
        )
    err = validation_error_result(exc_info.value)
    assert err["status_code"] == 422
    assert err["error_code"] == "validation_error"
    assert err["issues"][0]["path"] == "birth_time_uncertainty_minutes"


def test_shensha_tui_shen_tables_new_stars_and_three_pillar_mode() -> None:
    assert TUI_SHEN_PILLARS == frozenset({"丁丑", "壬辰", "丁未", "壬戌"})
    assert "己" in DE_XIU_GROUPS[1][2]
    assert "庚" in DE_XIU_GROUPS[2][2]
    assert CI_GUAN_PILLARS["癸"] == "丙子"
    assert HONG_YAN_TARGETS["乙"] == "申"

    # 3-pillar mode computes all 9 day/month/year-valid stars, omits hour-only stars
    three_pillars = {
        "year": ("庚", "辰"),
        "month": ("戊", "寅"),
        "day": (
            "庚",
            "辰",
        ),  # 魁罡, 日支申为丧门/吊客? 辰+2=午(丧门), 辰-2=寅(吊客 -> month!)
    }
    p3 = build_shensha_profile(pillars=three_pillars, gender="male")
    labels_3 = {row["label"] for row in p3["natal_entries"]}
    assert {
        "天罗地网",
        "十恶大败",
        "阴阳差错",
        "十灵日",
        "四废日",
        "童子煞",
        "魁罡",
        "孤鸾煞",
        "天赦日",
        "年支丧门",
        "年支吊客",
        "年支勾绞煞",
        "年支元辰",
    } <= labels_3
    assert "截路空亡" not in labels_3
    assert "金神" not in labels_3
    triggered_3 = {row["label"] for row in p3["triggered_natal"]}
    assert {"魁罡", "年支吊客"} <= triggered_3

    # 4-pillar mode hits 金神 (乙丑时) and 天赦日 (春戊寅日) and 孤鸾煞 (乙巳日)
    four_pillars = {
        "year": ("甲", "子"),
        "month": ("丙", "寅"),
        "day": ("戊", "寅"),  # 春戊寅 = 天赦日; 甲子年阳男元辰 = 未
        "hour": ("乙", "丑"),  # 乙丑时 = 金神
    }
    p4 = build_shensha_profile(pillars=four_pillars, gender="male")
    triggered_4 = {row["label"]: row["hits"] for row in p4["triggered_natal"]}
    assert "天赦日" in triggered_4
    assert "金神" in triggered_4
    assert triggered_4["金神"] == [{"pillar": "hour", "value": "乙丑"}]


def test_strength_diaohou_double_roots_and_pattern_reconciliation() -> None:
    assert DIAOHOU_TABLE["庚"]["寅"] == ("丙", ("甲", "丁"))
    assert DIAOHOU_TABLE["壬"]["酉"] == ("甲", ())
    assert DIAOHOU_TABLE["癸"]["亥"] == ("庚", ("辛", "丙", "戊"))

    # Double-root charts rescued to strong
    for ps in (
        ("癸丑", "戊午", "丙午", "壬辰"),
        ("戊辰", "辛酉", "丙午", "癸巳"),
    ):
        pillars = {
            "year": (ps[0][0], ps[0][1]),
            "month": (ps[1][0], ps[1][1]),
            "day": (ps[2][0], ps[2][1]),
            "hour": (ps[3][0], ps[3][1]),
        }
        res = analyze_elements_and_structure(pillars)
        assert res["day_master"]["strength"] == "strong", ps

    # Reference annotations accuracy >= 102/123
    ref_path = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "fatebridge"
        / "data"
        / "reference"
        / "bazi-source-annotations.json"
    )
    records = json.loads(ref_path.read_text(encoding="utf-8"))["records"]
    zh_map = {"强": "strong", "弱": "weak", "中和": "balanced", "平": "balanced"}
    known = [r for r in records if r.get("retained_strength_annotation") in zh_map]
    agreed = sum(
        1
        for r in known
        if analyze_elements_and_structure(
            {
                pos: (p[0], p[1])
                for pos, p in zip(("year", "month", "day", "hour"), r["pillars"])
            }
        )["day_master"]["strength"]
        == zh_map[r["retained_strength_annotation"]]
    )
    assert agreed >= 102, f"expected >= 102/{len(known)}, got {agreed}"

    # No contradiction between dominant_structure and top-level favorable/avoid elements
    zheng_guan_formed = {
        "year": ("戊", "辰"),
        "month": ("庚", "申"),
        "day": ("乙", "卯"),
        "hour": ("癸", "未"),
    }
    res_zg = analyze_elements_and_structure(zheng_guan_formed)
    sp = res_zg["structure_profile"]
    dom = sp["dominant_structure"]
    assert dom["key"] == "zheng_guan"
    assert dom["formation_status"] in {"formed", "broken_with_rescue"}
    assert set(dom["useful_elements"]) <= set(res_zg["favorable_elements"])
    assert set(dom["avoid_elements"]).isdisjoint(set(res_zg["favorable_elements"]))
    assert set(dom["useful_elements"]).isdisjoint(set(res_zg["avoid_elements"]))
    assert isinstance(sp["fuyi_elements"], list) and sp["fuyi_elements"]
    assert isinstance(sp["tiaohou_elements"], list) and sp["tiaohou_elements"]
    assert isinstance(sp["tongguan_elements"], list)

    # 通关用神: Water-Fire clash (壬子 丙午 癸亥 丁巳) mediated by Wood
    clash_chart = {
        "year": ("壬", "子"),
        "month": ("丙", "午"),
        "day": ("癸", "亥"),
        "hour": ("丁", "巳"),
    }
    res_tg = analyze_elements_and_structure(clash_chart)
    assert "wood" in res_tg["structure_profile"]["tongguan_elements"]

    # Strict output validation on bazi_birth_chart
    spec = SPECS["bazi_birth_chart"]
    req = spec.request_model(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_place="北京",
        gender="male",
    )
    out = deliver_response(execute_with_receipt(spec, req), spec=spec, request=req)
    spec.output_model.model_validate(out)


def test_lunar_calendar_uses_civil_utc8_while_tst_governs_ganzhi() -> None:
    # 2024-02-10 00:10 Asia/Shanghai (UTC+8) = 正月初一, while 60°E TST is 2024-02-09 (癸卯日)
    nongli = calculate_nongli_time(
        analysis_year=2024,
        analysis_month=2,
        analysis_day=10,
        analysis_hour=0,
        analysis_minute=10,
        analysis_timezone="Asia/Shanghai",
        analysis_longitude=60.0,
        use_true_solar_time=True,
    )
    assert (nongli["month_int"], nongli["day_int"]) == (1, 1)
    assert nongli["day_ganzhi"] == "癸卯"

    person = PersonInfo(
        name="tst",
        gender="male",
        birth_year=2024,
        birth_month=2,
        birth_day=10,
        birth_hour=0,
        birth_minute=10,
        birth_timezone="Asia/Shanghai",
        birth_longitude=60.0,
        use_true_solar_time=True,
    )
    ctx = build_birth_computation_context(person)
    assert ctx.birth_calendar_context["lunar_calendar"]["display"] == "正月初一"
    assert ctx.birth_pillars["day"] == ("癸", "卯")


def test_china_dst_civil_clock_advisory() -> None:
    dst_civil = PersonInfo(
        name="dst",
        gender="male",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    summary = normalize_birth_time(dst_civil).as_dict()
    assert summary["civil_clock_advisory"]["code"] == "china_dst_active_in_civil_clock"
    assert "china_dst_active_in_civil_clock" in summary["resolution_advisory"]

    # When TST is enabled, DST is subtracted so advisory is not emitted
    dst_tst = dst_civil.model_copy(
        update={"use_true_solar_time": True, "birth_longitude": 116.4}
    )
    summary_tst = normalize_birth_time(dst_tst).as_dict()
    assert "civil_clock_advisory" not in summary_tst

    # Check bazi_birth_chart strict validation preserves advisory
    res = calculate_bazi_birth(dst_civil)
    assert (
        res["person_info"]["time_adjustment"]["civil_clock_advisory"]["code"]
        == "china_dst_active_in_civil_clock"
    )


def test_compatibility_requests_validation_and_descriptions() -> None:
    req = TwoPersonCompatibilityRequest(
        person1_birth_year=1990,
        person1_birth_month=5,
        person1_birth_day=15,
        person1_birth_hour=10,
        person2_birth_year=1992,
        person2_birth_month=3,
        person2_birth_day=2,
        person2_birth_hour=8,
    )
    assert req.person1_name is None and req.person2_name is None

    with pytest.raises(ValidationError) as place_err:
        TwoPersonCompatibilityRequest(
            person1_birth_year=1990,
            person1_birth_month=5,
            person1_birth_day=15,
            person1_birth_hour=10,
            person1_birth_place="Atlantis_Unknown_City",
            person2_birth_year=1992,
            person2_birth_month=3,
            person2_birth_day=2,
            person2_birth_hour=8,
        )
    err = validation_error_result(place_err.value)
    assert err["status_code"] == 422
    assert err["issues"][0]["code"] == "unknown_place"

    with pytest.raises(ValidationError) as sec_err:
        TwoPersonCompatibilityRequest(
            person1_birth_year=1990,
            person1_birth_month=5,
            person1_birth_day=15,
            person1_birth_hour=10,
            person1_birth_second=30,
            person2_birth_year=1992,
            person2_birth_month=3,
            person2_birth_day=2,
            person2_birth_hour=8,
        )
    assert (
        validation_error_result(sec_err.value)["issues"][0]["path"]
        == "person1_birth_minute"
    )

    desc = SukuyoCompatibilityRequest.model_fields["distance_rule"].description or ""
    assert "cyclic" in desc
    assert "directional" not in desc


def test_fanyin_tomb_indicators_xiaoyun_lichun_and_multiyear_jieqi() -> None:
    # fanyin + tomb_clash (辰戌) + tomb_combination (子丑)
    natal = {
        "year": ("甲", "子"),
        "month": ("丙", "辰"),
        "day": ("乙", "丑"),
        "hour": ("丁", "卯"),
    }
    pair_rows = pair_relations(
        "source", "target", {"source": ("庚", "午"), "target": ("甲", "子")}
    )
    assert any(
        r["kind"] == "fanyin" and r.get("traditional_label") == "反吟"
        for r in pair_rows
    )

    compact = collect_pillar_pair_interactions(("壬", "戌"), ("丙", "辰"))
    assert any(
        r["type"] == "tomb_clash" and r.get("traditional_label") == "墓库相冲"
        for r in compact
    )

    branch_rels = collect_target_branch_relations(
        "戌", natal, "liunian", target_stem="壬"
    )
    assert any(r["type"] == "fanyin" for r in branch_rels)
    assert any(r["type"] == "tomb_clash" for r in branch_rels)

    timing_ix = analyze_timing_interactions(
        natal,
        {
            "dayun": {"stem": "庚", "branch": "午"},
            "liunian": {"stem": "戊", "branch": "戌"},
            "liuyue": {"stem": "甲", "branch": "子"},
        },
    )
    rule_ids = {r["rule_id"] for r in timing_ix["relations"]}
    assert {"fanyin", "tomb_clash", "tomb_combination"} <= rule_ids

    # Pre-立春 xiaoyun_timeline uses BaZi year (2024, not 2025)
    pre_lichun_pillars = {
        "year": ("甲", "辰"),
        "month": ("丁", "丑"),
        "day": ("癸", "亥"),
        "hour": ("戊", "午"),
    }
    dy = BaziTimingEffectsAnalysis.analyze_dayun_effects(
        pre_lichun_pillars,
        datetime(2025, 1, 20, 12, 0),
        "male",
        0,
        timezone_name="Asia/Shanghai",
    )
    assert dy["status"] == "before_dayun"
    assert dy["xiaoyun_timeline"][0]["year"] == 2024

    # Multi-year solar_terms in solar_term_timeline
    adult = PersonInfo(
        name="jq",
        gender="male",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    jq = calculate_jieqi_timeline_analysis(
        adult, window_start="2025-11-01", window_end="2026-03-01"
    )
    years = {
        datetime.fromisoformat(
            item.get("datetime_with_offset") or item["datetime_utc"]
        ).year
        for item in jq["solar_terms"]
    }
    assert {2025, 2026} <= years
