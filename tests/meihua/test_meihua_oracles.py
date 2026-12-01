"""Meihua, GuaLookup (1-64), and Tongshefa oracle, party-count, and payload-budget tests."""

from __future__ import annotations

import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from pydantic import TypeAdapter

from fatebridge.core.divination import lookup_gua
from fatebridge.core.meihua.casting import resolve_meihua_cast_datetime
from fatebridge.core.meihua.texts import lookup_trigram_wanwu
from fatebridge.core.requests.meihua import MeihuaCasting
from fatebridge.services.meihua import calculate_meihua_analysis, calculate_meihua_cast
from fatebridge.services.yijing import (
    calculate_gua_lookup,
    calculate_tongshefa_analysis,
)
from tests.support.transports import AS_OF, SPECS, business

ALL_12_CAST_METHODS = [
    {"method": "existing", "hexagram_code": "010111", "moving_line": 4},
    {
        "method": "sound_groups",
        "first_count": 11,
        "second_count": 1,
        "hour_branch": "zi",
    },
    {"method": "object_count", "count": 9, "hour_branch": "you"},
    {
        "method": "observed_trigrams",
        "upper_trigram": "li",
        "lower_trigram": "dui",
        "hour_branch": "chen",
    },
    {
        "method": "observed_categories",
        "subject_category": "elder_person",
        "subject_description": "单一长者",
        "single_subject_confirmed": True,
        "direction": "southeast",
        "direction_role": "toward",
        "hour_branch": "mao",
    },
    {"method": "length_zhang_chi", "zhang": 1, "chi": 8, "cun": 3},
    {"method": "length_chi_cun", "chi": 1, "cun": 8, "fen": 3, "hour_branch": "mao"},
    {"method": "text_tones", "tones": [1, 4, 3, 3, 1, 1]},
    {"method": "text_strokes", "strokes": [6, 8]},
    {
        "method": "single_character_strokes",
        "script_style": "regular",
        "left_strokes": 7,
        "right_strokes": 4,
        "total_strokes": 11,
    },
    {"method": "text_count", "character_count": 11},
    {
        "method": "lunar_time_added_count",
        "year_branch": "zi",
        "lunar_month": 12,
        "lunar_day": 30,
        "hour_branch": "wu",
        "added_count": 7,
    },
]


def test_meihua_time_cast_2024_05_20_14_30_oracle() -> None:
    res = calculate_meihua_analysis(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=14,
        analysis_minute=30,
        analysis_timezone="Asia/Shanghai",
    )
    assert "meihua" not in res
    assert res["base_hexagram"]["name"] == "坎为水"
    assert res["changed_hexagram"]["name"] == "风水涣"
    assert res["mutual_hexagram"]["name"] == "山雷颐"
    assert res["seed"]["moving_line"] == 6
    assert res["body_trigram"]["name"] == "坎"
    assert res["use_trigram"]["name"] == "坎"
    assert res["body_use_relation"] == "体用比和"

    # 体党 / 用党 counts (坎水体, 坎水用 -> 本互变中3个坎水卦)
    party = res["party_counts"]
    assert party["trigram_counts"]["body_party"] == 3
    assert party["trigram_counts"]["use_party"] == 3
    assert party["dominant_party"] == "equal"

    # Static clause walls & counseling prose stripped
    interp = res["interpretation"]
    for removed in (
        "seasonal_qualification",
        "stage_emphasis",
        "trigram_relation_symbols",
        "internal_countercontrol",
    ):
        assert removed not in interp
    assert "evidence_scope" not in interp
    for stage in res["stage_relations"]:
        assert "meaning" not in stage
        assert stage["traditional_tendency"] in {"比和", "泄出", "克出", "生入", "克入"}


def test_meihua_party_counts_and_true_solar_time_helper() -> None:
    cast_res = calculate_meihua_cast(
        casting={"method": "existing", "hexagram_code": "111101", "moving_line": 1}
    )
    # 111101 = 火天大有, moving line 1 (下卦乾动): 体=离(火), 用=乾(金)
    # 本: 离(火), 乾(金); 互: 兑(金), 乾(金); 变(火风鼎): 离(火), 巽(木)
    # 体党(火, 木生火): 离×2 + 巽×1 = 3; 用党(金, 土生金): 乾×2 + 兑×1 = 3
    party = cast_res["party_counts"]
    assert party["body_element"] == "火"
    assert party["use_element"] == "金"
    assert party["trigram_counts"]["body_party"] == 3
    assert party["trigram_counts"]["use_party"] == 3
    assert party["line_counts"]["yang_lines"] == 5
    assert party["line_counts"]["yin_lines"] == 1

    dt = datetime(2024, 5, 20, 14, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
    civil_dt, civil_meta = resolve_meihua_cast_datetime(dt, use_true_solar_time=False)
    assert civil_dt == dt and civil_meta["true_solar_time_applied"] is False
    solar_dt, solar_meta = resolve_meihua_cast_datetime(
        dt, longitude=116.4, use_true_solar_time=True
    )
    assert solar_meta["true_solar_time_applied"] is True
    assert solar_dt != dt
    with pytest.raises(ValueError):
        resolve_meihua_cast_datetime(dt, use_true_solar_time=True, longitude=None)


@pytest.mark.parametrize("casting", ALL_12_CAST_METHODS, ids=lambda p: p["method"])
def test_all_12_meihua_casting_methods_and_budget(casting: dict[str, object]) -> None:
    TypeAdapter(MeihuaCasting).validate_python(casting)
    calculate_meihua_cast(casting=casting)
    t0 = time.perf_counter()
    res = calculate_meihua_cast(casting=casting)
    dt_ms = (time.perf_counter() - t0) * 1000
    size_bytes = len(json.dumps(res, ensure_ascii=False).encode("utf-8"))
    assert "error" not in res
    assert res["party_counts"]["trigram_counts"]["body_party"] >= 1
    assert size_bytes < 25_000
    assert dt_ms < 15.0


def test_trigram_wanwu_lookup() -> None:
    qian = lookup_trigram_wanwu("乾")
    assert qian["element"] == "金" and qian["direction"] == "西北"
    with pytest.raises(ValueError):
        lookup_trigram_wanwu("未知")


def test_gua_lookup_king_wen_1_to_64_and_relations() -> None:
    res = calculate_gua_lookup(queries=["1", "64", "#11", "第13卦"])
    q1 = res["results"][0]
    assert q1["matched_query"] == "1"
    assert q1["name"] == "乾为天"
    assert q1["mutual_hexagram"]["name"] == "乾为天"
    assert q1["cuo_hexagram"]["name"] == "坤为地"
    assert q1["zong_hexagram"]["name"] == "乾为天"
    assert q1["bagong"] == {
        "palace": "乾",
        "palace_element": "金",
        "position": "本宫",
        "shi_line": 6,
        "ying_line": 3,
    }
    q64 = res["results"][1]
    assert q64["matched_query"] == "64"
    assert q64["name"] == "火水未济"
    assert q64["cuo_hexagram"]["name"] == "水火既济"
    assert q64["zong_hexagram"]["name"] == "水火既济"
    assert q64["bagong"]["palace"] == "离"
    assert res["results"][2]["name"] == "地天泰"
    assert res["results"][3]["name"] == "天火同人"

    with pytest.raises(ValueError):
        lookup_gua("0")
    with pytest.raises(ValueError):
        lookup_gua("65")
    assert calculate_gua_lookup(queries=["0"])["error_code"] == "validation_error"


def test_tongshefa_lower_mutual_opposite_relations_and_transports(
    surface_calls,
) -> None:
    payload = {
        "taiyin": "xun",
        "taiyang": "kun",
        "shaoyang": "zhen",
        "shaoyin": "zhen",
    }
    res = calculate_tongshefa_analysis(**payload)
    assert "tongshefa" not in res
    assert res["main_relation"] == "思克实"
    assert res["lower_relation"] == "思同实"
    assert res["mutual_relations"] == {"upper": "思同实", "lower": "思同实"}
    assert res["opposite_relations"] == {"upper": "实克思", "lower": "思同实"}

    http, mcp, code, cli = surface_calls(
        SPECS["four_gua_combination"],
        payload,
        rest_as_of=AS_OF,
    )
    assert http.status_code == 200 and code == 0 and not mcp.is_error
    assert business(http.json()) == business(cli) == business(mcp.structured_content)


def test_meihua_post_prune_weather_keys_and_line_oracles_view() -> None:
    from fatebridge.application.execution import run_tool

    time_spec = SPECS["meihua_time_cast"]
    time_args = {
        "analysis_year": 2024,
        "analysis_month": 5,
        "analysis_day": 20,
        "analysis_hour": 14,
        "analysis_minute": 30,
        "analysis_timezone": "Asia/Shanghai",
    }
    default_time = run_tool(time_spec, time_args).payload
    assert "summary" not in default_time
    assert "moving_line_oracle" not in default_time["interpretation"]
    assert "traditional_judgement" not in default_time["interpretation"]

    view_time = run_tool(time_spec, time_args, include=["line_oracles"]).payload
    assert "line_oracles" in view_time["interpretation"]
    assert "moving_line_oracle" in view_time["interpretation"]

    projected = run_tool(time_spec, time_args, fields=["base_hexagram.name"]).payload
    assert projected["base_hexagram"]["name"]

    weather_out = run_tool(
        SPECS["meihua_cast"],
        {
            "casting": {
                "method": "existing",
                "hexagram_code": "010111",
                "moving_line": 4,
            },
            "interpretation_topic": "weather",
        },
        include=["*"],
    ).payload
    assert set(weather_out["interpretation"]["weather"]["trigram_counts"]) == {
        "qian",
        "dui",
        "li",
        "zhen",
        "xun",
        "kan",
        "gen",
        "kun",
    }
    assert weather_out["interpretation"]["topic_reading"] == {}
    assert weather_out["interpretation"]["casting_readings"] == []


def test_meihua_outputs_omit_removed_disclaimer_boilerplate() -> None:
    forbidden = (
        "未据此断言现实",
        "也未核定现实婚姻结果",
        "不是现场作用或现实事件已验证",
        "不代表全书占法",
        "review_window_is_not_a_published_hko_interval",
        "observed_precision_certified",
        "original_text_uniquely_prescribes",
    )
    for topic in (
        "planning",
        "reputation",
        "wealth",
        "transaction",
        "travel",
        "meeting",
        "lost_property",
        "traveler",
        "household",
        "dwelling",
        "marriage",
        "dining",
    ):
        out = calculate_meihua_cast(
            casting={"method": "existing", "hexagram_code": "111101", "moving_line": 1},
            interpretation_topic=topic,
        )
        blob = json.dumps(out, ensure_ascii=False)
        for token in forbidden:
            assert token not in blob, f"unexpected {token!r} in topic={topic}"

    time_out = calculate_meihua_analysis(
        analysis_year=2057,
        analysis_month=9,
        analysis_day=28,
        analysis_hour=12,
        analysis_minute=0,
        analysis_second=15,
        analysis_timezone="Asia/Shanghai",
    )
    time_blob = json.dumps(time_out, ensure_ascii=False)
    for token in forbidden:
        assert token not in time_blob, f"unexpected {token!r} in meihua_time_cast"
    # Factual calendar precision metadata is still retained
    events = time_out["calendar_policy"]["label_precision"]["matched_events"]
    assert len(events) == 1
    assert events[0]["published_new_moon_date"] == "2057-09-28"


def test_meihua_analysis_request_accepts_analysis_latitude_and_place() -> None:
    from fatebridge.core.requests.divination import MeihuaAnalysisRequest

    req = MeihuaAnalysisRequest(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=14,
        analysis_place="北京",
    )
    assert req.analysis_latitude is not None
    assert req.analysis_longitude is not None
    assert req.analysis_timezone == "Asia/Shanghai"
    inputs = req.service_inputs()
    assert "analysis_place" not in inputs
    assert "analysis_latitude" not in inputs


def test_meihua_time_cast_uses_cast_datetime_consistently_with_tst() -> None:
    from fatebridge.core.almanac import get_day_ganzhi

    # 2024-05-20 00:10 at lon=104°E -> TST shifts ~64 min back to 2024-05-19 23:06
    res = calculate_meihua_analysis(
        analysis_year=2024,
        analysis_month=5,
        analysis_day=20,
        analysis_hour=0,
        analysis_minute=10,
        analysis_timezone="Asia/Shanghai",
        analysis_longitude=104.0,
        use_true_solar_time=True,
    )
    assert (
        res["calendar_policy"]["label_precision"]["selected_civil_date"] == "2024-05-19"
    )
    assert res["interpretation"]["day_qi"]["ganzhi"] == get_day_ganzhi(2024, 5, 19)

    # Crossing below LUNAR_SUPPORTED_SOLAR_START (1900-01-01) via TST -> 422 validation_error
    oob = calculate_meihua_analysis(
        analysis_year=1900,
        analysis_month=1,
        analysis_day=1,
        analysis_hour=0,
        analysis_minute=10,
        analysis_timezone="+08:00",
        analysis_longitude=104.0,
        use_true_solar_time=True,
    )
    assert oob["error_code"] == "validation_error"
    assert oob["status_code"] == 422


@pytest.mark.parametrize(
    "bad_casting",
    [
        {"method": "length_zhang_chi", "zhang": 0, "chi": 3},
        {"method": "length_zhang_chi", "zhang": 3, "chi": 0},
        {"method": "length_chi_cun", "chi": 0, "cun": 3, "hour_branch": "mao"},
        {"method": "length_chi_cun", "chi": 3, "cun": 0, "hour_branch": "mao"},
        {
            "method": "single_character_strokes",
            "script_style": "regular",
            "left_strokes": 0,
            "right_strokes": 5,
            "total_strokes": 5,
        },
        {
            "method": "single_character_strokes",
            "script_style": "regular",
            "left_strokes": 5,
            "right_strokes": 0,
            "total_strokes": 5,
        },
    ],
)
def test_meihua_cast_rejects_zero_trigram_source_counts(
    bad_casting: dict[str, object],
) -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        TypeAdapter(MeihuaCasting).validate_python(bad_casting)
