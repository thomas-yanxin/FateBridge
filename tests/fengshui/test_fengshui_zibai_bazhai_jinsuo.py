"""ZiBai (Annual/Monthly/Daily/Hourly + 煞位), BaZhai (64-cell/MingGua/三要), JinSuo (8+24)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from fatebridge.core.fengshui.bazhai import bazhai, minggua, sectors, yangzhai_sanyao
from fatebridge.core.fengshui.jinsuo import jinsuo, jinsuo_24_mountains
from fatebridge.core.fengshui.models import (
    AnnualRequest,
    AssessRequest,
    BazhaiRequest,
    JinsuoRequest,
    MingguaRequest,
    MonthlyRequest,
    Placement,
)
from fatebridge.core.fengshui.zibai import (
    annual_stars,
    daily_stars,
    hourly_stars,
    monthly_stars,
)
from fatebridge.services.fengshui import (
    calculate_bazhai,
    calculate_fengshui_assessment,
    calculate_jinsuo,
)

MONTHLY_FIXTURE = Path(__file__).parent / "fixtures" / "monthly-integrity-v1.json"

# 《八宅明镜》大游年歌 64-cell oracle: sitting -> {palace_dir: star_name}
BAZHAI_64_ORACLE: dict[str, dict[str, str]] = {
    "坎": {
        "N": "伏位",
        "NE": "五鬼",
        "E": "天医",
        "SE": "生气",
        "S": "延年",
        "SW": "绝命",
        "W": "祸害",
        "NW": "六煞",
    },
    "艮": {
        "N": "五鬼",
        "NE": "伏位",
        "E": "六煞",
        "SE": "绝命",
        "S": "祸害",
        "SW": "生气",
        "W": "延年",
        "NW": "天医",
    },
    "震": {
        "N": "天医",
        "NE": "六煞",
        "E": "伏位",
        "SE": "延年",
        "S": "生气",
        "SW": "祸害",
        "W": "绝命",
        "NW": "五鬼",
    },
    "巽": {
        "N": "生气",
        "NE": "绝命",
        "E": "延年",
        "SE": "伏位",
        "S": "天医",
        "SW": "五鬼",
        "W": "六煞",
        "NW": "祸害",
    },
    "离": {
        "N": "延年",
        "NE": "祸害",
        "E": "生气",
        "SE": "天医",
        "S": "伏位",
        "SW": "六煞",
        "W": "五鬼",
        "NW": "绝命",
    },
    "坤": {
        "N": "绝命",
        "NE": "生气",
        "E": "祸害",
        "SE": "五鬼",
        "S": "六煞",
        "SW": "伏位",
        "W": "天医",
        "NW": "延年",
    },
    "兑": {
        "N": "祸害",
        "NE": "延年",
        "E": "绝命",
        "SE": "六煞",
        "S": "五鬼",
        "SW": "天医",
        "W": "伏位",
        "NW": "生气",
    },
    "乾": {
        "N": "六煞",
        "NE": "天医",
        "E": "五鬼",
        "SE": "祸害",
        "S": "绝命",
        "SW": "延年",
        "W": "生气",
        "NW": "伏位",
    },
}


@pytest.mark.parametrize(
    "year,expected_center", [(2024, 3), (2025, 2), (2026, 1), (2027, 9)]
)
def test_annual_zibai_and_afflictions(year: int, expected_center: int) -> None:
    res = annual_stars(AnnualRequest(effective_year=year))
    assert res["status"] == "complete"
    assert res["center_star_number"] == expected_center
    if year == 2026:
        aff = res["annual_afflictions"]
        assert aff["year_branch"] == "午"
        assert aff["taisui"] == {"branch": "午", "direction": "south"}
        assert aff["suipo"] == {"branch": "子", "direction": "north"}
        assert aff["sansha"]["direction"] == "north"
        assert aff["sansha"]["mountains"] == [
            {"role": "jiesha", "mountain": "亥", "direction": "northwest"},
            {"role": "zaisha", "mountain": "子", "direction": "north"},
            {"role": "suisha", "mountain": "丑", "direction": "northeast"},
        ]
        assert aff["lishi"] == {"direction": "southwest", "trigram": "坤"}
        assert aff["suixing"] == {
            "branch": "午",
            "direction": "south",
            "self_punishment": True,
        }
        assert aff["anjiansha"] == {
            "direction": "c",
            "trigger_star_number": 5,
            "taisui_direction": "south",
        }
        assert aff["wuhuang"]["direction"] == "south"
        assert aff["erhei"]["direction"] == "northwest"


def test_monthly_zibai_36_centers_and_lichun_rollover() -> None:
    fixture = json.loads(MONTHLY_FIXTURE.read_text(encoding="utf-8"))
    branch_to_year = {
        "子": 2020,
        "丑": 2021,
        "寅": 2022,
        "卯": 2023,
        "辰": 2024,
        "巳": 2025,
        "午": 2026,
        "未": 2027,
        "申": 2028,
        "酉": 2029,
        "戌": 2030,
        "亥": 2031,
    }
    for group in fixture["printed_center_columns"]:
        for branch in group["branches"]:
            yr = branch_to_year[branch]
            for month_num, expected_center in enumerate(group["centers"], start=1):
                res = monthly_stars(
                    MonthlyRequest(effective_year=yr, solar_month_number=month_num)
                )
                assert res["center_star_number"] == expected_center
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
                for d, offset in fixture["palace_offsets"].items():
                    assert (
                        res["palaces"][abbr_map[d.lower()]]["monthly_star_number"]
                        == (expected_center + offset - 1) % 9 + 1
                    )

    jan10 = monthly_stars(
        MonthlyRequest(
            analysis_datetime=datetime.fromisoformat("2027-01-10T12:00:00+08:00")
        )
    )
    assert jan10["time_context"]["effective_solar_year"] == 2026
    assert jan10["time_context"]["solar_month_number"] == 12
    assert jan10["center_star_number"] == 6


def test_daily_and_hourly_zibai_oracles() -> None:
    # §6 #6: 2026-02-04T12:00:00+08:00 (between 立春 & 雨水 -> [冬至, 雨水), 己酉 day index=45)
    t1 = datetime.fromisoformat("2026-02-04T12:00:00+08:00")
    d1 = daily_stars(t1, "Asia/Shanghai")
    assert d1["day_ganzhi"] == "己酉"
    assert d1["segment"]["anchor_term"] == "冬至"
    assert d1["segment"]["jiazi_anchor_star"] == 1
    assert d1["segment"]["progression_direction"] == "ascending"
    assert d1["center_star_number"] == 1  # wrap9(1 + 45) == 1
    assert d1["palaces"]["northwest"]["daily_star_number"] == 2

    # 己酉 -> 酉 ∈ {子午卯酉} after 冬至 -> 子=1 ascending; 12:00 = 午(idx=6) -> 7
    h1 = hourly_stars(t1, "Asia/Shanghai")
    assert h1["day_branch"] == "酉" and h1["hour_branch"] == "午"
    assert h1["zi_anchor_star"] == 1 and h1["center_star_number"] == 7

    # 2026-02-06T12:00:00+08:00 is 辛亥 day -> 亥 ∈ {寅申巳亥} after 冬至 -> 子=7 ascending
    t2 = datetime.fromisoformat("2026-02-06T12:00:00+08:00")
    h2 = hourly_stars(t2, "Asia/Shanghai")
    assert h2["day_branch"] == "亥" and h2["zi_anchor_star"] == 7
    assert h2["progression_direction"] == "ascending"
    assert h2["center_star_number"] == 4  # wrap9(7 + 6) == 4

    # Summer solstice yin_dun descending + reverse 9-palace flight (2026-07-15T12:00:00+08:00)
    t3 = datetime.fromisoformat("2026-07-15T12:00:00+08:00")
    d3 = daily_stars(t3, "Asia/Shanghai")
    assert d3["segment"]["dun_half"] == "yin_dun"
    assert d3["segment"]["progression_direction"] == "descending"
    assert d3["within_palace_flight"] == "reverse"
    assert (
        d3["palaces"]["northwest"]["daily_star_number"]
        == (d3["center_star_number"] - 2) % 9 + 1
    )
    h3 = hourly_stars(t3, "Asia/Shanghai")
    assert h3["dun_half"] == "yin_dun" and h3["progression_direction"] == "descending"
    assert h3["within_palace_flight"] == "reverse"
    assert (
        h3["palaces"]["northwest"]["hourly_star_number"]
        == (h3["center_star_number"] - 2) % 9 + 1
    )


def test_daily_zibai_2026_365_day_continuity_and_late_zi_rollover() -> None:
    start = datetime.fromisoformat("2026-01-01T00:05:00+08:00")
    prev_center: int | None = None
    turnarounds = 0
    for offset in range(365):
        day_start = start + timedelta(days=offset)
        day_noon = day_start.replace(hour=12, minute=0)
        day_pre_zi = day_start.replace(hour=22, minute=55)
        day_late = day_start.replace(hour=23, minute=30)
        d_start = daily_stars(day_start, "Asia/Shanghai")
        d_noon = daily_stars(day_noon, "Asia/Shanghai")
        d_pre_zi = daily_stars(day_pre_zi, "Asia/Shanghai")
        d_late = daily_stars(day_late, "Asia/Shanghai")
        # 00:00-22:59 stays within the civil day; 23:00-23:59 (晚子时) rolls over to next day
        assert (
            d_start["center_star_number"]
            == d_noon["center_star_number"]
            == d_pre_zi["center_star_number"]
        )
        assert d_start["segment"] == d_noon["segment"] == d_pre_zi["segment"]
        d_next = daily_stars(day_start + timedelta(days=1), "Asia/Shanghai")
        assert d_late["day_ganzhi"] == d_next["day_ganzhi"]
        assert d_late["center_star_number"] == d_next["center_star_number"]
        assert d_late["palaces"] == d_next["palaces"]
        cur = d_noon["center_star_number"]
        if prev_center is not None:
            step = (cur - prev_center) % 9
            if d_noon["segment"]["dun_half"] == "yang_dun":
                assert step in (
                    1,
                    0,
                ), f"Discontinuous jump on {day_noon.date()}: {prev_center}->{cur}"
            else:
                assert step in (
                    8,
                    0,
                ), f"Discontinuous jump on {day_noon.date()}: {prev_center}->{cur}"
            if step == 0:
                turnarounds += 1
        prev_center = cur
    # Two solstice Jiazi turnarounds in 2026 (2026-06-18->19: 9->9, 2026-12-15->16: 1->1)
    assert turnarounds == 2


def test_hourly_zibai_late_zi_day_rollover() -> None:
    # 2026-02-04 is 己酉; 23:30 advances to 庚戌 (戌 ∈ 辰戌丑未 -> 4) matching 2026-02-05 00:30
    pre_zi_daily = daily_stars(
        datetime.fromisoformat("2026-02-04T22:59:00+08:00"), "Asia/Shanghai"
    )
    late_zi_daily = daily_stars(
        datetime.fromisoformat("2026-02-04T23:30:00+08:00"), "Asia/Shanghai"
    )
    early_zi_daily = daily_stars(
        datetime.fromisoformat("2026-02-05T00:30:00+08:00"), "Asia/Shanghai"
    )
    assert pre_zi_daily["day_ganzhi"] == "己酉"
    assert late_zi_daily["day_ganzhi"] == early_zi_daily["day_ganzhi"] == "庚戌"
    assert late_zi_daily["center_star_number"] == early_zi_daily["center_star_number"]
    assert late_zi_daily["palaces"] == early_zi_daily["palaces"]

    late_zi = hourly_stars(
        datetime.fromisoformat("2026-02-04T23:30:00+08:00"), "Asia/Shanghai"
    )
    early_zi = hourly_stars(
        datetime.fromisoformat("2026-02-05T00:30:00+08:00"), "Asia/Shanghai"
    )
    assert late_zi["hour_branch"] == "子"
    assert late_zi["day_ganzhi"] == "庚戌"
    assert late_zi["day_branch"] == "戌"
    assert late_zi["zi_anchor_star"] == 4
    assert late_zi["center_star_number"] == early_zi["center_star_number"] == 4
    assert late_zi["palaces"] == early_zi["palaces"]


def test_bazhai_all_64_cells_and_minggua_and_sanyao() -> None:
    # §6 #7: Verify all 64 cells against 《八宅明镜》大游年歌
    abbr_map = {
        "n": "north",
        "ne": "northeast",
        "e": "east",
        "se": "southeast",
        "s": "south",
        "sw": "southwest",
        "w": "west",
        "nw": "northwest",
    }
    for base, expected_map in BAZHAI_64_ORACLE.items():
        computed = sectors(base, "house", "house_sitting_trigram")
        for direction, expected_star in expected_map.items():
            assert (
                computed[abbr_map[direction.lower()]]["star"]["name"] == expected_star
            )

    # MingGua 1990-05-15 male -> 坎1 East; female -> 艮8 West; raw 5 substitution
    m1990 = minggua(MingguaRequest(birth_date="1990-05-15", gender="male"))
    assert m1990["candidates"][0]["trigram"] == "坎"
    assert m1990["candidates"][0]["palace_number"] == 1
    assert m1990["candidates"][0]["group"] == "east"

    m_five_male = minggua(MingguaRequest(effective_birth_year=1995, gender="male"))
    assert m_five_male["candidates"][0]["substitution"] is True
    assert m_five_male["candidates"][0]["trigram"] == "坤"
    m_five_female = minggua(MingguaRequest(effective_birth_year=1999, gender="female"))
    assert m_five_female["candidates"][0]["substitution"] is True
    assert m_five_female["candidates"][0]["trigram"] == "艮"

    # 阳宅三要: East 4-house coherence (坎/离/震/巽); stove uses facing_direction (火门向吉)
    sanyao = yangzhai_sanyao(
        "坎",
        [
            Placement(
                object_id="door", purpose="door", location_direction="southeast"
            ),  # 巽木
            Placement(
                object_id="bed", purpose="bed", location_direction="north"
            ),  # 坎水
            Placement(
                object_id="stove",
                purpose="stove",
                location_direction="northeast",  # 灶压凶方 (艮土 West-4)
                facing_direction="east",  # 火门向吉 (震木 East-4)
            ),
        ],
    )
    assert sanyao is not None
    assert sanyao["complete_sanyao"] is True
    assert sanyao["east_west_coherence"] == "east_four_coherent"
    assert sanyao["nodes"]["stove"]["direction"] == "east"
    assert sanyao["relations"]["house_to_door"]["younian_star"]["name"] == "生气"
    assert sanyao["relations"]["house_to_master"]["younian_star"]["name"] == "伏位"
    assert sanyao["relations"]["door_to_master"]["younian_star"]["name"] == "生气"
    assert sanyao["relations"]["door_to_master"]["element_label"] == "主生门"

    # Stove with only location_direction (no facing_direction) does not enter sanyao stove node
    sanyao_no_fire_mouth = yangzhai_sanyao(
        "坎",
        [
            Placement(object_id="door", purpose="door", location_direction="southeast"),
            Placement(object_id="bed", purpose="bed", location_direction="north"),
            Placement(
                object_id="stove", purpose="stove", location_direction="northeast"
            ),
        ],
    )
    assert sanyao_no_fire_mouth is not None
    assert sanyao_no_fire_mouth["complete_sanyao"] is False
    assert "stove" not in sanyao_no_fire_mouth["nodes"]

    full = bazhai(
        BazhaiRequest.model_validate(
            {
                "house": {
                    "facing_degrees": 135.0,
                },  # sitting 乾, defaults north_reference="magnetic"
                "occupants": [
                    {
                        "effective_birth_year": 1990,
                        "gender": "male",
                    }
                ],
                "placements": [
                    {
                        "purpose": "door",
                        "location_direction": "northeast",
                    },
                    {"purpose": "bed", "location_direction": "southwest"},
                ],
            }
        )
    )
    assert full["house"]["north_reference"] == "magnetic"
    assert full["house"]["sitting_trigram"] == "乾"
    assert full["occupants"][0]["subject_id"] == "occupant_1"
    assert full["yangzhai_sanyao"]["east_west_coherence"] == "west_four_coherent"


def test_jinsuo_8_palaces_and_24_mountains() -> None:
    m24 = jinsuo_24_mountains()
    assert len(m24) == 24
    for m in (
        "zi",
        "gui",
        "ren",
        "wei",
        "kun",
        "shen",
        "jia",
        "mao",
        "yi",
        "chen",
        "xun",
        "si",
    ):
        assert m24[m]["preferred_classification"] == "sand"
    for m in (
        "xu",
        "qian",
        "hai",
        "geng",
        "you",
        "xin",
        "chou",
        "gen",
        "yin",
        "bing",
        "wu",
        "ding",
    ):
        assert m24[m]["preferred_classification"] == "water"

    res = jinsuo(
        JinsuoRequest.model_validate(
            {
                "features": [
                    {
                        "object_id": "east_hill",
                        "mountain": "jia",
                        "classification": "sand",
                        "classification_basis": "measured",
                        "evidence": "甲山有实山",
                    },
                    {
                        "object_id": "south_pond",
                        "mountain": "wu",
                        "classification": "water",
                        "classification_basis": "user_confirmed",
                        "evidence": "午方见水池",
                    },
                ]
            }
        )
    )
    assert res["status"] == "complete"
    assert all(f["finding"] == "matches_preference" for f in res["feature_findings"])

    with pytest.raises(ValidationError):
        JinsuoRequest.model_validate(
            {
                "features": [
                    {
                        "object_id": "bad",
                        "direction": "south",
                        "mountain": "jia",
                        "classification": "sand",
                        "classification_basis": "measured",
                        "evidence": "mismatch",
                    }
                ]
            }
        )


def test_fengshui_jinsuo_golden_values() -> None:
    empty_out = calculate_jinsuo(JinsuoRequest(features=[]))
    assert empty_out["status"] == "partial"
    assert empty_out["layers"]["jinsuo"]["missing_inputs"] == [
        "confirmed_environment_features"
    ]

    full_out = calculate_jinsuo(
        JinsuoRequest.model_validate(
            {
                "features": [
                    {
                        "object_id": "north_hill",
                        "direction": "north",
                        "classification": "sand",
                    },
                    {
                        "object_id": "south_hill",
                        "direction": "south",
                        "classification": "sand",
                    },
                    {
                        "object_id": "east_pond",
                        "mountain": "jia",
                        "classification": "water",
                    },
                    {
                        "object_id": "west_pond",
                        "mountain": "you",
                        "classification": "water",
                    },
                    {
                        "object_id": "sw_mixed",
                        "direction": "southwest",
                        "classification": "mixed",
                    },
                    {
                        "object_id": "nw_unknown",
                        "direction": "northwest",
                        "classification": "unknown",
                    },
                ]
            }
        )
    )
    assert full_out["status"] == "partial"
    layer = full_out["layers"]["jinsuo"]
    assert layer["missing_inputs"] == [
        "features.sw_mixed.single_confirmed_classification",
        "features.nw_unknown.single_confirmed_classification",
    ]
    by_id = {f["object_id"]: f for f in layer["feature_findings"]}
    assert by_id["north_hill"]["preferred_classification"] == "sand"
    assert by_id["north_hill"]["finding"] == "matches_preference"
    assert by_id["south_hill"]["preferred_classification"] == "water"
    assert by_id["south_hill"]["finding"] == "opposes_preference"
    assert by_id["east_pond"]["preferred_classification"] == "sand"
    assert by_id["east_pond"]["finding"] == "opposes_preference"
    assert by_id["west_pond"]["preferred_classification"] == "water"
    assert by_id["west_pond"]["finding"] == "matches_preference"
    assert by_id["sw_mixed"]["finding"] == "undetermined"
    assert by_id["nw_unknown"]["finding"] == "undetermined"
    assert {
        d: info["preferred_classification"] for d, info in layer["preferences"].items()
    } == {
        "north": "sand",
        "northeast": "water",
        "east": "sand",
        "southeast": "sand",
        "south": "water",
        "southwest": "sand",
        "west": "water",
        "northwest": "water",
    }


def test_fengshui_bazhai_golden_values_and_assess_monthly_daily_hourly_layout() -> None:
    # Golden Bazhai: 坐坎向离 (180°), 1990 male (坎1 East) + 1990 female (艮8 West),
    # door@se(巽木), bed@n(坎水, facing e 震木), stove@ne(艮土, facing s 离火火门).
    req = BazhaiRequest.model_validate(
        {
            "house": {"object_id": "home", "facing_degrees": 180.0},
            "occupants": [
                {
                    "subject_id": "husband",
                    "effective_birth_year": 1990,
                    "gender": "male",
                },
                {
                    "subject_id": "wife",
                    "effective_birth_year": 1990,
                    "gender": "female",
                },
            ],
            "placements": [
                {
                    "object_id": "door",
                    "purpose": "door",
                    "location_direction": "southeast",
                },
                {
                    "object_id": "bed",
                    "purpose": "bed",
                    "location_direction": "north",
                    "facing_direction": "east",
                    "subject_id": "husband",
                },
                {
                    "object_id": "stove",
                    "purpose": "stove",
                    "location_direction": "northeast",
                    "facing_direction": "south",
                    "subject_id": "husband",
                },
            ],
        }
    )
    out = calculate_bazhai(req)
    assert out["status"] == "complete"
    bz = out["layers"]["bazhai"]
    assert bz["house"]["sitting_trigram"] == "坎"
    sanyao = bz["yangzhai_sanyao"]
    # Stove sits at ne (West-4, 五鬼凶方) but faces s (离 East-4) -> east_four_coherent!
    assert sanyao["complete_sanyao"] is True
    assert sanyao["east_west_coherence"] == "east_four_coherent"
    assert sanyao["nodes"]["stove"]["direction"] == "south"
    assert sanyao["relations"]["house_to_door"]["younian_star"]["name"] == "生气"
    assert sanyao["relations"]["house_to_master"]["younian_star"]["name"] == "伏位"
    assert sanyao["relations"]["door_to_master"]["younian_star"]["name"] == "生气"
    assert sanyao["relations"]["master_to_stove"]["younian_star"]["name"] == "延年"
    assert sanyao["relations"]["door_to_stove"]["younian_star"]["name"] == "天医"

    stove_findings = [f for f in bz["placement_findings"] if f["object_id"] == "stove"]
    stove_loc = next(
        f
        for f in stove_findings
        if f["subject_id"] == "home" and f["aspect"] == "location"
    )
    stove_face = next(
        f
        for f in stove_findings
        if f["subject_id"] == "home" and f["aspect"] == "facing"
    )
    assert stove_loc["star"]["name"] == "五鬼"
    assert stove_face["star"]["name"] == "延年"
    assert "expected_polarity" not in stove_loc
    assert "matches_convention" not in stove_loc
    assert any(c["kind"] == "personal_direction_difference" for c in out["conflicts"])
    assert any(c["kind"] == "house_person_scope_difference" for c in out["conflicts"])

    # Assess wires monthly_stars, daily_stars, and hourly_stars into layout_analysis
    assess_req = AssessRequest.model_validate(
        {
            "methods": ["monthly_stars"],
            "analysis_datetime": "2026-02-04T12:00:00+08:00",
            "placements": [
                {
                    "object_id": "desk",
                    "purpose": "desk",
                    "location_direction": "northwest",
                }
            ],
        }
    )
    assess_out = calculate_fengshui_assessment(assess_req)
    layout = assess_out["layout_analysis"]
    methods_in_findings = {f["method"] for f in layout["placement_findings"]}
    assert methods_in_findings == {"monthly_stars", "daily_stars", "hourly_stars"}
    methods_in_elements = {e["method"] for e in layout["element_relationships"]}
    assert methods_in_elements == {"monthly_stars", "daily_stars", "hourly_stars"}


def test_wave6_xuankong_ren_diurnal_zibai_and_xikan() -> None:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from fatebridge.core.divination import lookup_hexagram_by_name
    from fatebridge.core.fengshui.calendar import zibai_solar_segment
    from fatebridge.core.fengshui.models import XuankongRequest
    from fatebridge.core.fengshui.xuankong import xuankong_natal
    from fatebridge.core.metaphysics.ren_diurnal import resolve_diurnal
    from fatebridge.services.fengshui import compose_fengshui_result

    # Xuankong replacement candidate flags ti_gua_applied=True (mode == "replacement")
    xk = xuankong_natal(
        XuankongRequest.model_validate(
            {
                "period": {"period_number": 8},
                "house": {"facing_mountain": "zi"},
            }
        )
    )
    repl = next(c for c in xk["candidates"] if c["chart_mode"] == "replacement")
    assert repl["ti_gua_applied"] is True

    # ZiBai solar segment at lower bound year 1800
    seg1800 = zibai_solar_segment(datetime(1800, 1, 15, 12, 0), "Asia/Shanghai")
    assert seg1800["jiazi_anchor_star"] > 0

    # Ren diurnal winter Beijing 06:30+08:00 is before sunrise (~07:35), must be night
    ren = resolve_diurnal(
        "卯",
        diurnal_mode="sunrise_sunset",
        instant=datetime(2024, 12, 21, 6, 30, tzinfo=ZoneInfo("Asia/Shanghai")),
        latitude=39.9042,
        longitude=116.4074,
    )
    assert ren["is_diurnal"] is False

    # compose_fengshui_result propagates partial status and missing_inputs
    composed = compose_fengshui_result(
        layers={
            "xuankong_natal": {
                "missing_inputs": [],
                "interpretation": {
                    "status": "partial",
                    "missing_inputs": ["facing_degrees"],
                },
            }
        },
        conflicts=[],
    )
    assert composed["status"] == "partial"
    assert "facing_degrees" in composed["coverage"]["missing_inputs"]

    # Hexagram lookup supports classical "习坎" alias
    assert lookup_hexagram_by_name("习坎")["name"] == "坎为水"
