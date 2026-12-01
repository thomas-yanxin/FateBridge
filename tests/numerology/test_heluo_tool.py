"""Heluo named examples, transformation rules, sovereign/Nayin tables, and budgets."""

from __future__ import annotations

import json
import time

from fatebridge.core.heluo.chart import (
    TWELVE_SOVEREIGN_HEXAGRAMS,
    assess_nayin_relation,
    calculate,
    sixty_jiazi_nayin_table,
    transform_houtian,
)
from fatebridge.core.heluo.heluo import build_heluo_result
from fatebridge.services.divination import calculate_heluo_analysis

_CASE1 = {"year": "甲子", "month": "丁卯", "day": "庚申", "hour": "庚辰"}


def test_heluo_documented_anchors() -> None:
    """heluoLocal.js:3-4 算例：甲子…→天風姤/上九；丁巳…→水風井。"""
    c1 = calculate(
        four_pillars=_CASE1,
        gender="male",
        hour_zhi="辰",
        birth_year=1924,
        month_zhi="卯",
    )
    assert c1["xian"]["name"] == "天風姤"
    assert c1["xian"]["yuan"] == 6  # 上九

    c2 = calculate(
        four_pillars={"year": "丁巳", "month": "丙午", "day": "壬寅", "hour": "辛丑"},
        gender="male",
        hour_zhi="丑",
        birth_year=1917,
        month_zhi="午",
    )
    assert c2["xian"]["name"] == "水風井"


def test_heluo_service_shape() -> None:
    result = calculate_heluo_analysis(
        birth_year=2000,
        birth_month=5,
        birth_day=15,
        birth_hour=9,
        birth_minute=33,
        birth_timezone="+08:00",
        gender="male",
        birth_longitude=121.47,
    )
    assert result["analysis_type"] == "河洛理数"
    assert result["chart"]["xian"]["name"] and result["chart"]["hou"]["name"]
    assert len(result["dayun"]["all"]) == 12  # 先天 6 段 + 后天 6 段
    assert result["solar_term"]["term"] == "立夏"
    assert set(result["four_pillars"]) == {"year", "month", "day", "hour"}


def test_heluo_zhizun_bian_er_bu_yi() -> None:
    """三至尊卦(坎為水/水雷屯/水山蹇) 九五阴令/上六阳令『变而不易』特例覆盖。"""

    lines = [0, 1, 0, 0, 1, 0]  # 坎為水
    # 上六(yuan=6) + 阳令 → 变而不易：只翻爻、不互换上下卦、元堂位不动。
    hou = transform_houtian("坎為水", lines, 6, True)
    assert hou["yuan"] == 6
    assert hou["lines"] == [0, 1, 0, 0, 1, 1]


def test_heluo_oracle_1984_sovereign_and_nayin_fortune() -> None:
    """§7.6 Heluo oracle (1984 甲子 丙寅 戊辰 甲寅 男) + 十二辟卦 + 六十甲子纳音吉凶."""
    c = calculate(
        four_pillars={"year": "甲子", "month": "丙寅", "day": "戊辰", "hour": "甲寅"},
        gender="male",
        hour_zhi="寅",
        birth_year=1984,
        month_zhi="寅",
    )
    assert (c["tian_num"], c["tian_gua"]) == (3, "震")
    assert (c["di_num"], c["di_gua"]) == (2, "坤")
    assert (c["xian"]["name"], c["xian"]["yuan"]) == ("雷地豫", 1)
    assert (c["hou"]["name"], c["hou"]["yuan"]) == ("震為雷", 4)
    assert len(TWELVE_SOVEREIGN_HEXAGRAMS) == 12
    assert c["sovereign_hexagram"]["month_sovereign"]["gua"] == "地天泰"
    assert len(sixty_jiazi_nayin_table()) == 60
    rel = assess_nayin_relation("甲子", "乙巳")
    assert rel["natal_nayin"] == "海中金" and rel["target_nayin"] == "覆灯火"
    assert rel["relation"] == "岁克本命" and rel["auspiciousness"] == "凶"


def test_heluo_modern_gregorian_year_and_budget() -> None:
    """Verify Gregorian analysis_year Lichun bounds and <15ms / <25KB audit budget."""
    build_heluo_result(
        birth_year=1984,
        birth_month=2,
        birth_day=14,
        birth_hour=4,
        birth_minute=0,
        birth_timezone="+08:00",
        gender="male",
        use_true_solar_time=False,
    )
    t0 = time.perf_counter()
    res = build_heluo_result(
        birth_year=1984,
        birth_month=2,
        birth_day=14,
        birth_hour=4,
        birth_minute=0,
        birth_timezone="+08:00",
        gender="male",
        use_true_solar_time=False,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000
    payload_bytes = len(json.dumps(res, ensure_ascii=False))
    assert elapsed_ms < 15.0, f"Heluo took {elapsed_ms:.2f}ms >= 15ms"
    assert payload_bytes < 25 * 1024, f"Heluo audit payload {payload_bytes}B >= 25KB"
    assert "nayin_fortune" in res["judge"]

    res_yr = build_heluo_result(
        birth_year=1984,
        birth_month=2,
        birth_day=14,
        birth_hour=4,
        birth_minute=0,
        birth_timezone="+08:00",
        gender="male",
        analysis_year=2025,
        use_true_solar_time=False,
    )
    annual = res_yr["heluo_timing"]["selected_annual"]
    assert annual["year_label"] == 2025
    assert annual["gregorian_bounds"]["gregorian_year"] == 2025
    assert annual["nayin_fortune"]["target_ganzhi"] == annual["ganzhi"]


def test_heluo_window_filter_views_empty_selected_and_source_collections() -> None:
    import re

    from fatebridge.application.execution import run_tool
    from fatebridge.services.knowledge import calculate_knowledge_read
    from fatebridge.services.tool_catalog import all_catalog

    spec = next(s for s in all_catalog() if s.name == "heluo")
    args = {
        "birth_year": 1984,
        "birth_month": 2,
        "birth_day": 14,
        "birth_hour": 4,
        "birth_minute": 0,
        "birth_timezone": "+08:00",
        "gender": "male",
        "use_true_solar_time": False,
    }
    default_out = run_tool(spec, args).payload
    assert default_out["heluo_timing"]["selected_annual"] == {}
    assert default_out["heluo_timing"]["selected_month"] == {}
    assert default_out["heluo_timing"]["selected_day"] == {}

    full_timeline = run_tool(spec, args, include=["annual_timeline"]).payload[
        "heluo_timing"
    ]["annual_rows"]
    windowed = run_tool(
        spec,
        {**args, "window_start": "2020-01-01", "window_end": "2030-12-31"},
        include=["body_relations", "najia"],
    ).payload
    years = [row["year_label"] for row in windowed["heluo_timing"]["annual_rows"]]
    expected_years = [
        row["year_label"] for row in full_timeline if 2020 <= row["year_label"] <= 2030
    ]
    assert years == expected_years
    assert len(years) < len(full_timeline)
    assert all(2020 <= y <= 2030 for y in years)
    assert "yang_ling" in windowed["chart"]
    assert "yuan_tang" in windowed["judge"]
    assert "de_ti" in windowed["judge"]
    assert "de_sheng" in windowed["judge"]

    snake_re = re.compile(r"^[a-z][a-z0-9_]*$")
    for domain, key in (
        ("heluo", "heluoTiaowen"),
        ("heluo", "body_structure"),
        ("canping", "canpingTiaowen"),
    ):
        rec = calculate_knowledge_read(
            domain=domain, category="source_collections", key=key
        )["reference_details"]["record"]

        def _check(obj: object) -> None:
            if isinstance(obj, dict):
                for k, v in obj.items():
                    assert isinstance(k, str) and snake_re.match(k), (key, k)
                    _check(v)
            elif isinstance(obj, list):
                for item in obj[:5]:
                    _check(item)

        _check(rec)


def test_heluo_annual_sequence_parity_1990_06_15_covers_all_years() -> None:
    """Verify period yang/yin line parity uses pre-flip period['yang'] so 9/6-year spans align."""
    from fatebridge.application.execution import run_tool
    from fatebridge.services.tool_catalog import all_catalog

    spec = next(s for s in all_catalog() if s.name == "heluo")
    args = {
        "birth_year": 1990,
        "birth_month": 6,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_timezone": "Asia/Shanghai",
        "gender": "male",
        "use_true_solar_time": False,
    }
    full = run_tool(spec, args, include=["*"]).payload
    total_years = sum(p["years"] for p in full["dayun"]["all"])
    annual_rows = full["heluo_timing"]["annual_rows"]
    year_labels = [row["year_label"] for row in annual_rows]
    assert len(annual_rows) == total_years
    assert len(set(year_labels)) == total_years
    assert year_labels == list(
        range(full["chart"]["cycle_year"], full["chart"]["cycle_year"] + total_years)
    )

    res_2026 = run_tool(spec, {**args, "analysis_year": 2026}).payload
    assert res_2026["heluo_timing"]["selected_annual"]["year_label"] == 2026


def test_numerology_canonical_birth_dialect_place_resolution_and_batch() -> None:
    import pytest
    from pydantic import ValidationError

    from fatebridge.application.batch import BatchRequest, execute_batch
    from fatebridge.core.requests.divination import CanpingRequest, HeluoRequest
    from fatebridge.services.tool_catalog import all_catalog

    for model_cls in (HeluoRequest, CanpingRequest):
        req = model_cls.model_validate(
            {
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 15,
                "birth_hour": 10,
                "birth_minute": 30,
                "birth_place": "北京",
                "gender": "female",
            }
        )
        assert req.birth_longitude is not None
        assert req.birth_latitude is not None
        assert req.birth_timezone == "Asia/Shanghai"
        assert "birth_place" not in req.service_inputs()
        with pytest.raises(ValidationError):
            model_cls.model_validate(
                {
                    "date": "1990-05-15",
                    "time": "10:30",
                    "gender": "female",
                }
            )
        with pytest.raises(ValidationError):
            model_cls.model_validate(
                {
                    "birth_year": 1990,
                    "birth_month": 5,
                    "birth_day": 15,
                    "birth_hour": 10,
                    "birth_place": "北京",
                    "gender": "女",
                }
            )

    catalog = {spec.name: spec for spec in all_catalog()}
    batch_req = BatchRequest.model_validate(
        {
            "subjects": {
                "p1": {
                    "birth_year": 1990,
                    "birth_month": 5,
                    "birth_day": 15,
                    "birth_hour": 10,
                    "birth_minute": 30,
                    "birth_place": "北京",
                    "gender": "male",
                }
            },
            "calls": [
                {
                    "id": "h",
                    "tool": "heluo",
                    "subject": "p1",
                    "fields": ["chart.xian.name"],
                },
                {"id": "c", "tool": "canping", "subject": "p1", "fields": ["element"]},
            ],
        }
    )
    batch_out = execute_batch(catalog, batch_req)
    assert all(not item.get("is_error") for item in batch_out["results"])
    assert batch_out["results"][0]["result"]["chart"]["xian"]["name"]
    assert batch_out["results"][1]["result"]["element"] in {
        "金",
        "木",
        "水",
        "火",
        "土",
    }
