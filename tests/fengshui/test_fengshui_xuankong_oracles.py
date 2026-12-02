"""XuanKong classical oracles: 432 Shen charts, triples, robbery, RuQiu, KongWang, city gate."""

from __future__ import annotations

import json
import math
from pathlib import Path

from fatebridge.core.fengshui.directions import MOUNTAINS_24
from fatebridge.core.fengshui.models import (
    Placement,
    XuankongInterpretationRequest,
    XuankongRequest,
)
from fatebridge.core.fengshui.xuankong import (
    _chart,
    analyze_natal_interpretation,
    xuankong_natal,
)

FIXTURE_PATH = (
    Path(__file__).parent / "fixtures" / "shen-natal-source-comparison-v2.json"
)
OUTER_DIRECTIONS = (
    "north",
    "northeast",
    "east",
    "southeast",
    "south",
    "southwest",
    "west",
    "northwest",
)
KNOWN_SHEN_TYPOS = {
    ("lower", 7, "申", "寅", "E"),
    ("replacement", 5, "子", "午", "S"),
    ("replacement", 9, "坤", "艮", "S"),
}


def _natal_req(period: int, facing: float, **extra) -> XuankongRequest:
    return XuankongRequest.model_validate(
        {
            "house": {"facing_degrees": facing, "north_reference": "magnetic"},
            "period": {
                "basis": "expert_confirmed",
                "period_number": period,
                "evidence": "Oracle reference fixture",
            },
            **extra,
        }
    )


def test_all_432_shen_charts_against_frozen_edition_corpus() -> None:
    corpus = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    assert len(corpus["rows"]) == 216
    assert len(corpus["replacement_rows"]) == 216

    mountain_names = [m["name"] for m in MOUNTAINS_24]
    mismatches = []
    for mode, rows in (
        ("lower", corpus["rows"]),
        ("replacement", corpus["replacement_rows"]),
    ):
        for row in rows:
            period = row["period"]
            facing_idx = mountain_names.index(row["facing_mountain"])
            chart = _chart(period, (facing_idx, mode, "test"))
            assert chart["period_number"] == period
            assert chart["sitting"]["name"] == row["sitting_mountain"]
            assert chart["facing"]["name"] == row["facing_mountain"]
            abbr_map = {
                "c": "c",
                "n": "north",
                "ne": "northeast",
                "e": "east",
                "se": "southeast",
                "s": "south",
                "sw": "southwest",
                "w": "west",
                "nw": "northwest",
            }
            for d, expected in row["diagram"]["palaces"].items():
                actual = chart["palaces"][abbr_map[d.lower()]]
                if (
                    actual["period_star_number"] != expected["period"]
                    or actual["mountain_star_number"] != expected["mountain"]
                    or actual["facing_star_number"] != expected["facing"]
                ):
                    mismatches.append(
                        (
                            mode,
                            period,
                            row["sitting_mountain"],
                            row["facing_mountain"],
                            d,
                        )
                    )

    assert set(mismatches) == KNOWN_SHEN_TYPOS


def test_ti_gua_five_yellow_does_not_replace_oracle() -> None:
    # §6 #5: Period 7, 264.0° (酉兼庚, replacement)
    res = xuankong_natal(_natal_req(7, 264.0))
    assert res["status"] == "complete"
    assert "chart" not in res
    assert len(res["candidates"]) == 1
    chart = res["candidates"][0]
    assert chart["chart_mode"] == "replacement"
    assert chart["facing"]["name"] == "酉"
    assert chart["sitting"]["name"] == "卯"
    assert chart["facing_subband"] == "jianxiang_replacement"
    assert chart["adjacent_mountain"] == "庚"
    # Sitting 卯(E) seed=5 borrows P7 heaven 酉(yin), flies 5 reverse without replacement
    m_trace = chart["flight_details"]["mountain"]
    assert m_trace["seed_star_number"] == 5
    assert m_trace["five_yellow_kept_without_replacement"] is True
    assert m_trace["center_star_number"] == 5
    assert m_trace["flight"] == "reverse"
    # Facing base[W]=9 -> 酉(9, yin reverse)
    f_trace = chart["flight_details"]["facing"]
    assert f_trace["seed_star_number"] == 9
    assert f_trace["center_star_number"] == 9
    assert f_trace["flight"] == "reverse"


def test_lianzhu_consecutive_triples_oracle() -> None:
    # §6 #1: Period 7, 150° (亥山巳向, lower) -> every palace is cyclic consecutive triple mod 9
    res = xuankong_natal(_natal_req(7, 150.0))
    assert len(res["candidates"]) == 1
    chart = res["candidates"][0]
    assert chart["sitting"]["name"] == "亥"
    assert chart["facing"]["name"] == "巳"
    assert chart["chart_mode"] == "lower"
    assert (
        chart["structure"]["classical_patterns"]["lianzhu_triples"]["all_nine_match"]
        is True
    )
    assert chart["palaces"]["c"]["period_star_number"] == 7
    assert chart["palaces"]["c"]["mountain_star_number"] == 8
    assert chart["palaces"]["c"]["facing_star_number"] == 6


def test_qixing_dajie_seven_stars_robbery_oracle() -> None:
    # Canonical 离宫真打劫: Period 7, 165° (壬山丙向, lower) -> 双星到向 at s, (s, e, nw) parental triples
    res_li = xuankong_natal(_natal_req(7, 165.0))
    assert len(res_li["candidates"]) == 1
    chart_li = res_li["candidates"][0]
    assert chart_li["sitting"]["name"] == "壬"
    assert chart_li["facing"]["name"] == "丙"
    robbery_li = chart_li["structure"]["classical_patterns"]["qixing_dajie"]
    assert robbery_li["matched"] is True
    assert robbery_li["double_star_to_facing"] is True
    assert robbery_li["li_gong_dajie"]["matched"] is True
    assert robbery_li["li_gong_dajie"]["period_group"] == [2, 5, 8]
    assert robbery_li["li_gong_dajie"]["facing_group"] == [1, 4, 7]
    assert robbery_li["li_gong_dajie"]["palace_triples"] == {
        "south": [2, 7, 7],
        "east": [5, 1, 4],
        "northwest": [8, 4, 1],
    }
    assert robbery_li["kan_gong_dajie"]["matched"] is False

    # Canonical 坎宫假打劫: Period 7, 0° (午山子向, lower) -> 双星到向 at n, (n, se, w) parental triples
    res_kan = xuankong_natal(_natal_req(7, 0.0))
    assert len(res_kan["candidates"]) == 1
    chart_kan = res_kan["candidates"][0]
    assert chart_kan["sitting"]["name"] == "午"
    assert chart_kan["facing"]["name"] == "子"
    robbery_kan = chart_kan["structure"]["classical_patterns"]["qixing_dajie"]
    assert robbery_kan["matched"] is True
    assert robbery_kan["double_star_to_facing"] is True
    assert robbery_kan["kan_gong_dajie"]["matched"] is True
    assert robbery_kan["kan_gong_dajie"]["period_group"] == [3, 6, 9]
    assert robbery_kan["kan_gong_dajie"]["facing_group"] == [1, 4, 7]
    assert robbery_kan["kan_gong_dajie"]["palace_triples"] == {
        "north": [3, 7, 7],
        "southeast": [6, 1, 4],
        "west": [9, 4, 1],
    }
    assert robbery_kan["li_gong_dajie"]["matched"] is False

    # Period 8, 225° (艮山坤向, lower) is parental_triples (全局父母三般卦) but NOT 双星到向 -> qixing_dajie=False
    res_non = xuankong_natal(_natal_req(8, 225.0))
    patterns_non = res_non["candidates"][0]["structure"]["classical_patterns"]
    assert patterns_non["parental_triples"]["all_nine_match"] is True
    assert patterns_non["qixing_dajie"]["double_star_to_facing"] is False
    assert patterns_non["qixing_dajie"]["matched"] is False


def test_lingxing_ruqiu_and_eval_period_distribution_oracle() -> None:
    # §6 #3: Period 8, 150° (亥山巳向), current_period_number=9 -> mountain 9 in Center
    res_hai = xuankong_natal(_natal_req(8, 150.0, current_period_number=9))
    st = res_hai["candidates"][0]["structure"]
    assert st["lingxing_ruqiu"]["lingxing_ruqiu"] is False
    assert st["eval_lingxing_ruqiu"]["mountain_in_center"] is True
    assert st["eval_lingxing_ruqiu"]["lingxing_ruqiu"] is True
    assert st["eval_period_distribution"]["eval_period_number"] == 9

    # Period 8, 330° (巳山亥向), current_period_number=9 -> facing 9 in Center
    res_si = xuankong_natal(_natal_req(8, 330.0, current_period_number=9))
    eval_rq = res_si["candidates"][0]["structure"]["eval_lingxing_ruqiu"]
    assert eval_rq["facing_in_center"] is True
    assert eval_rq["lingxing_ruqiu"] is True


def test_kongwang_and_exact_dividing_line_candidates() -> None:
    # §6 #4: 22.5 -> da_kongwang; 37.5 -> yinyang_chacuo; 180.0 -> zhengxiang
    r22 = xuankong_natal(_natal_req(8, 22.5))
    assert r22["orientation_context"]["kongwang"] == "da_kongwang"
    assert len(r22["candidates"]) == 2
    assert r22["status"] == "partial"

    r37 = xuankong_natal(_natal_req(8, 37.5))
    assert r37["orientation_context"]["kongwang"] == "yinyang_chacuo"
    assert len(r37["candidates"]) == 2

    r180 = xuankong_natal(_natal_req(8, 180.0))
    assert r180["orientation_context"]["kongwang"] is None
    assert r180["orientation_context"]["facing_subband"] == "zhengxiang"
    assert r180["status"] == "complete"

    # Exact 64.5° dividing line produces [lower, replacement], while nextafter picks one
    assert (
        xuankong_natal(_natal_req(7, math.nextafter(64.5, -math.inf)))["candidates"][0][
            "chart_mode"
        ]
        == "lower"
    )
    assert [
        c["chart_mode"] for c in xuankong_natal(_natal_req(7, 64.5))["candidates"]
    ] == ["lower", "replacement"]
    assert (
        xuankong_natal(_natal_req(7, math.nextafter(64.5, math.inf)))["candidates"][0][
            "chart_mode"
        ]
        == "replacement"
    )


def test_city_gate_pure_geometric_complete_and_primary_secondary() -> None:
    res = xuankong_natal(
        _natal_req(
            8,
            180.0,
            city_gate={
                "reference_period_number": 9,
                "period_evidence": "Period 9 geometric gate query",
            },
        )
    )
    cg = res["city_gate_analysis"]
    assert cg["status"] == "complete"
    assert cg["missing_inputs"] == []
    gates = {g["direction"]: g for g in cg["candidates"][0]["gates"]}
    # Facing 午(s, 9): adjacent se(4, 4-9 HeTu) = primary; sw(2) = secondary
    assert gates["southeast"]["gate_type"] == "primary"
    assert gates["southeast"]["gate_type_zh"] == "正城门"
    assert gates["southeast"]["hetu_generation_pair"] is True
    assert gates["southwest"]["gate_type"] == "secondary"
    assert gates["southwest"]["gate_type_zh"] == "副城门"
    assert isinstance(gates["southeast"]["usable"], bool)


def test_natal_interpretation_timeliness_host_guest_and_lingzheng() -> None:
    natal = xuankong_natal(_natal_req(8, 225.0))
    interp_req = XuankongInterpretationRequest.model_validate(
        {
            "current_period_number": 9,
            "period_evidence": "Period 9 evaluation",
            "fixed_lingzheng": {"observations": []},
            "external_forms": [
                {
                    "direction": d,
                    "mountain_present": False,
                    "water_present": False,
                    "observation_basis": "measured",
                    "evidence": f"{d} verified absent",
                }
                for d in OUTER_DIRECTIONS
            ],
        }
    )
    interp = analyze_natal_interpretation(
        interp_req,
        natal,
        [Placement(object_id="bed", purpose="bed", location_direction="north")],
    )
    assert interp["timeliness_ruleset_id"] == "wang_zhongzhou_timeliness_v1"
    assert interp["host_guest_analysis"]["status"] == "computed_relations"
    assert (
        interp["fixed_lingzheng_analysis"]["candidates"][0]["zheng_direction"]
        == "south"
    )
    assert (
        interp["fixed_lingzheng_analysis"]["candidates"][0]["ling_direction"] == "north"
    )
    assert interp["candidates"][0]["eval_lingxing_ruqiu"]["eval_period_number"] == 9


def test_city_gate_shengqi_star_usability() -> None:
    # Period 8, 315° (巽山乾向): primary gate n (1-6 HeTu) flies 4 forward -> star 9 (生气星) at n -> usable=True
    res = xuankong_natal(
        _natal_req(
            8,
            315.0,
            city_gate={
                "reference_period_number": 8,
                "period_evidence": "Period 8 shengqi city gate check",
            },
        )
    )
    gates = {
        g["direction"]: g for g in res["city_gate_analysis"]["candidates"][0]["gates"]
    }
    assert gates["north"]["gate_type"] == "primary"
    assert gates["north"]["flight"] == "forward"
    assert gates["north"]["star_at_gate"] == 9
    assert gates["north"]["reference_star_reaches_gate_by_reverse_flight"] is False
    assert gates["north"]["shengqi_star_reaches_gate"] is True
    assert gates["north"]["usable"] is True


def test_subband_and_chart_mode_consistency_and_diyun_and_double_stars() -> None:
    # Check 0.5° increments across 360°: facing_subband never contradicts chart_mode
    for step in range(720):
        deg = step * 0.5
        res = xuankong_natal(_natal_req(8, deg))
        for cand in res["candidates"]:
            if cand["chart_mode"] == "lower":
                assert cand["facing_subband"] in {"zhengxiang", "jianxiang_lower"}
            else:
                assert cand["facing_subband"] == "jianxiang_replacement"

    # P7 壬山丙向(lower): facing center star = 2 -> (5-2)%9+1 = 4 periods = 80 years
    res_p7 = xuankong_natal(_natal_req(7, 165.0))
    st_p7 = res_p7["candidates"][0]["structure"]
    assert st_p7["diyun"]["facing_center_star"] == 2
    assert st_p7["diyun"]["periods"] == 4
    assert st_p7["diyun"]["years"] == 80
    assert st_p7["diyun"]["ruqiu_period_number"] == 1
    combos = {
        c["direction"]: c["code"]
        for c in st_p7["classical_patterns"]["double_star_combinations"]
    }
    assert combos["south"] == "qi_chi_die_lin"
    assert combos["east"] == "si_yi_tong_gong"
    assert combos["northwest"] == "si_yi_tong_gong"
    assert combos["c"] == "dou_niu_sha"
