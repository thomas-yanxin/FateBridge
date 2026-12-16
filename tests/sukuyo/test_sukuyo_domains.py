"""§7.7 Sukuyo oracles: T1299 fullmoon27, Sanjiu distances, Ryohan inversion, Kuyou, and budgets."""

from __future__ import annotations

import json
import time

import pytest

from fatebridge.core.sukuyo.calendar import (
    calendar_mansion,
    day_evidence,
    lunar_mansion,
)
from fatebridge.core.sukuyo.sanjiu import (
    assess_ryohan,
    kuyou_annual_star,
    kuyou_for_age,
    relation_between_su27,
)
from fatebridge.core.sukuyo.suzhan import build_suzhan_result
from fatebridge.services.sukuyo import calculate_sukuyo_compatibility


@pytest.mark.parametrize(
    "month,day,expected",
    [(1, 15, "翼"), (1, 1, "室"), (2, 17, "氐"), (5, 5, "星"), (8, 15, "娄")],
)
def test_t1299_fullmoon27_oracles(month: int, day: int, expected: str) -> None:
    assert lunar_mansion(month, day) == expected


def test_sanjiu_distance_rules() -> None:
    sym = relation_between_su27("危", "觜", distance_rule="symmetric")
    assert sym["relation"] == "親"
    assert sym["pair"] == "栄親"
    assert sym["distance"] == "中距离"

    cyc = relation_between_su27("危", "觜", distance_rule="cyclic")
    assert cyc["pair"] == "栄親"
    assert cyc["distance"] == "近距离"

    none_rule = relation_between_su27("危", "觜", distance_rule="none")
    assert none_rule["pair"] == "栄親"
    assert none_rule["distance"] is None

    assert relation_between_su27("危", "危")["distance"] is None
    assert relation_between_su27("危", "参")["relation"] == "業"
    assert relation_between_su27("危", "参")["distance"] is None


def test_ryohan_and_special_day_inversion() -> None:
    hit = assess_ryohan(
        8, 15, "火", relation="栄", special_labels=("甘露", "罗刹"), urgent=False
    )
    assert hit["in_ryohan"] is True
    assert hit["relation_inverted"] is True
    assert hit["sanjiu_polarity_group"] == "other_sanjiu"
    assert hit["urgent_reversal_applicable"] is False
    assert "effective_assessment" not in hit
    assert hit["special_days_inverted"] is True
    assert hit["inverted_special_labels"] == ["甘露"]

    urgent_hit = assess_ryohan(8, 15, "火", relation="壊", urgent=True)
    assert urgent_hit["in_ryohan"] is True
    assert urgent_hit["relation_inverted"] is True
    assert urgent_hit["sanjiu_polarity_group"] == "shuai_wei_huai"
    assert urgent_hit["urgent_reversal_applicable"] is True

    miss = assess_ryohan(8, 28, "火", relation="栄", special_labels=("甘露",))
    assert miss["in_ryohan"] is False
    assert miss["relation_inverted"] is False
    assert miss["urgent_reversal_applicable"] is False
    assert miss["special_days_inverted"] is False


def test_kuyou_annual_star() -> None:
    assert [kuyou_for_age(i)["star"] for i in range(1, 10)] == [
        "羅睺星",
        "土曜星",
        "水曜星",
        "金曜星",
        "日曜星",
        "火曜星",
        "計都星",
        "月曜星",
        "木曜星",
    ]
    assert kuyou_annual_star(1990, 2024)["star"] == "月曜星"
    assert kuyou_annual_star(1990, 2025)["star"] == "木曜星"


def test_sukuyo_day_evidence_ryohan_and_kuyou_integration() -> None:
    ctx = calendar_mansion("2024-08-04", "09:00:00", "+08:00")
    ev = day_evidence(ctx, natal_mansion="危", birth_year=1990, target_year=2024)
    assert ev["day_mansion"] == "张"
    assert "ryohan" in ev
    assert ev["kuyou_annual"]["star"] == "月曜星"


def test_sukuyo_latency_and_audit_payload_budget() -> None:
    build_suzhan_result(
        analysis_year=2024,
        analysis_month=8,
        analysis_day=4,
        analysis_hour=9,
        analysis_minute=0,
        analysis_timezone="+08:00",
    )
    t0 = time.perf_counter()
    res = build_suzhan_result(
        analysis_year=2024,
        analysis_month=8,
        analysis_day=4,
        analysis_hour=9,
        analysis_minute=0,
        analysis_timezone="+08:00",
    )
    ms = (time.perf_counter() - t0) * 1000
    sz = len(json.dumps(res, ensure_ascii=False))
    assert ms < 15.0, f"Suzhan took {ms:.2f}ms >= 15ms"
    assert sz < 20 * 1024, f"Suzhan audit payload {sz}B >= 20KB"

    calculate_sukuyo_compatibility(
        person1_birth_year=1990,
        person1_birth_month=6,
        person1_birth_day=15,
        person1_birth_hour=9,
        person1_birth_minute=33,
        person1_birth_timezone="+08:00",
        person2_birth_year=1992,
        person2_birth_month=8,
        person2_birth_day=20,
        person2_birth_hour=14,
        person2_birth_minute=0,
        person2_birth_timezone="+08:00",
    )
    t1 = time.perf_counter()
    compat = calculate_sukuyo_compatibility(
        person1_birth_year=1990,
        person1_birth_month=6,
        person1_birth_day=15,
        person1_birth_hour=9,
        person1_birth_minute=33,
        person1_birth_timezone="+08:00",
        person2_birth_year=1992,
        person2_birth_month=8,
        person2_birth_day=20,
        person2_birth_hour=14,
        person2_birth_minute=0,
        person2_birth_timezone="+08:00",
    )
    ms2 = (time.perf_counter() - t1) * 1000
    sz2 = len(json.dumps(compat, ensure_ascii=False))
    assert ms2 < 15.0, f"Compat took {ms2:.2f}ms >= 15ms"
    assert sz2 < 20 * 1024, f"Compat audit payload {sz2}B >= 20KB"


def test_unknown_dates_explain_all_four_directed_relationship_rows() -> None:
    from fatebridge.services.sukuyo import calculate_sukuyo_compatibility

    result = calculate_sukuyo_compatibility(
        person1_name="甲",
        person1_birth_year=1346,
        person1_birth_month=7,
        person1_birth_day=17,
        person1_birth_timezone="+08:00",
        person2_name="乙",
        person2_birth_year=1346,
        person2_birth_month=8,
        person2_birth_day=29,
        person2_birth_timezone="+08:00",
        calendar_basis="japanese_naoj_historical_utc09",
    )
    assert result["pair"] is None
    rows = result["candidate_relation_analysis"]["rows"]
    assert {(r["person1_su27"], r["person2_su27"]) for r in rows} == {
        ("奎", "房"),
        ("奎", "心"),
        ("娄", "房"),
        ("娄", "心"),
    }
    assert all(not r["applied_to_primary"] for r in rows)


def test_unresolved_leap_candidate_and_declared_half_matrix() -> None:
    from fatebridge.services.sukuyo import calculate_sukuyo_compatibility

    unresolved = calculate_sukuyo_compatibility(
        person1_birth_year=2025,
        person1_birth_month=7,
        person1_birth_day=25,
        person1_birth_timezone="+08:00",
        person2_birth_year=2025,
        person2_birth_month=3,
        person2_birth_day=4,
        person2_birth_timezone="+08:00",
    )
    assert not unresolved["candidate_relation_analysis"][
        "candidate_set_complete_within_profile"
    ]
    assert unresolved["pair"] is None

    declared = calculate_sukuyo_compatibility(
        person1_birth_year=1341,
        person1_birth_month=5,
        person1_birth_day=24,
        person1_birth_timezone="+09:00",
        person2_birth_year=1349,
        person2_birth_month=7,
        person2_birth_day=24,
        person2_birth_timezone="+09:00",
        calendar_basis="japanese_naoj_historical_utc09",
        calendar_profile="hinoo_t1299_host27",
        person1_calendar_day_part="first_half",
        person2_calendar_day_part="first_half",
    )
    assert declared["pair"] is None
    assert set(declared["person1"]["calendar"]["candidate_su27s"]) == {"参", "毕"}
    assert set(declared["person2"]["calendar"]["candidate_su27s"]) == {"星", "鬼"}
    analysis = declared["candidate_relation_analysis"]
    assert len(analysis["rows"]) == 2
    assert len(analysis["unconstrained_rows"]) == 4
    assert analysis["shared_reconstruction_analysis"]["unsupported_row_count"] == 2


@pytest.mark.parametrize("civil", ["1346-08-30", "1346-08-29"])
def test_heart_source_restriction_is_retained_beside_general_favorable_day(
    civil: str,
) -> None:
    from fatebridge.core.sukuyo.calendar import calendar_mansion, day_evidence

    c = calendar_mansion(
        civil,
        time_text="23:30:00" if civil.endswith("29") else "12:00:00",
        zone="+08:00" if civil.endswith("29") else "+09:00",
        calendar_basis="japanese_naoj_historical_utc09",
    )
    d = day_evidence(c)
    assert d["day_mansion"] == "心" and d["activity_assessment"] == {}
    assert "reading_text" not in d
    assert any(
        item["assessment"] == "favorable"
        for item in d["calendar_day"]["classifications"]
    )


@pytest.mark.parametrize("part", [None, "first_half"])
def test_unresolved_mansion_retains_candidate_list_and_palace(
    part: str | None,
) -> None:
    from fatebridge.core.sukuyo.calendar import calendar_mansion, day_evidence

    c = calendar_mansion(
        "1341-05-24",
        time_text="12:00:00",
        zone="+09:00",
        calendar_basis="japanese_naoj_historical_utc09",
        calendar_profile="hinoo_t1299_host27",
        calendar_day_part=part,
    )
    d = day_evidence(c)
    assert d["day_mansion"] is None and set(c["candidate_su27s"]) == {"参", "毕"}
    assert "reading_text" not in d
    assert d["palace_reference"]["mansion_candidates"] == ["参", "毕"]


def test_pair_structured_data_preserves_date_candidates_and_resolved_palace() -> None:
    from fatebridge.services.sukuyo import calculate_sukuyo_compatibility

    r = calculate_sukuyo_compatibility(
        person1_name="甲",
        person1_birth_year=1346,
        person1_birth_month=7,
        person1_birth_day=17,
        person1_birth_timezone="+08:00",
        person2_name="乙",
        person2_birth_year=1346,
        person2_birth_month=8,
        person2_birth_day=29,
        person2_birth_timezone="+08:00",
        calendar_basis="japanese_naoj_historical_utc09",
    )
    assert r["person2"]["palace_reference"]["selected_palace"]["name"] == "蝎宫"
    assert r["person1"]["calendar"]["date_support"]["utc_support_intervals"]
    assert r["person2"]["calendar"]["date_support"]["utc_support_intervals"]
    assert "candidate_relation_analysis" in r


def test_sukuyo_canonical_inputs_and_batch_birth_fields() -> None:
    from pydantic import ValidationError

    from fatebridge.application.batch import BatchRequest, execute_batch
    from fatebridge.core.requests.divination import SuZhanRequest
    from fatebridge.services.tool_catalog import all_catalog

    req = SuZhanRequest(
        analysis_year=2024,
        analysis_month=8,
        analysis_day=4,
        analysis_place="北京",
    )
    assert req.analysis_hour is None
    assert req.house_system == "equal_mc"
    assert req.zodiac_type == "tropical"
    assert req.analysis_timezone == "Asia/Shanghai"
    assert req.analysis_longitude is not None and req.analysis_latitude is not None

    with pytest.raises(ValidationError):
        SuZhanRequest(
            analysis_year=2024,
            analysis_month=8,
            analysis_day=4,
            zodiac_type="Tropic",  # type: ignore[arg-type]
        )

    catalog = {spec.name: spec for spec in all_catalog()}
    batch_req = BatchRequest.model_validate(
        {
            "subjects": {
                "p1": {
                    "name": "甲",
                    "birth_year": 1990,
                    "birth_month": 6,
                    "birth_day": 15,
                    "birth_hour": 9,
                    "birth_minute": 33,
                    "birth_timezone": "+08:00",
                },
                "p2": {
                    "name": "乙",
                    "birth_year": 1992,
                    "birth_month": 8,
                    "birth_day": 20,
                    "birth_hour": 14,
                    "birth_minute": 0,
                    "birth_timezone": "+08:00",
                },
            },
            "calls": [
                {
                    "id": "sc",
                    "tool": "sukuyo_compatibility",
                    "subjects": ["p1", "p2"],
                    "fields": ["pair", "status"],
                }
            ],
        }
    )
    batch_out = execute_batch(catalog, batch_req)
    assert not batch_out["results"][0].get("is_error")
    assert batch_out["results"][0]["result"]["status"] == "complete"
    assert batch_out["results"][0]["result"]["pair"]


def test_suzhan_request_birth_year_urgent_batch_and_ryohan_activity_wiring() -> None:
    import fatebridge
    from fatebridge.application.batch import BatchRequest, execute_batch
    from fatebridge.core.requests.divination import SuZhanRequest
    from fatebridge.services.tool_catalog import all_catalog

    req = SuZhanRequest(
        analysis_year=2024,
        analysis_month=9,
        analysis_day=10,
        birth_year=1990,
        target_year=2024,
        urgent=True,
        natal_mansion="危",
        activity="travel",
    )
    assert req.birth_year == 1990 and req.target_year == 2024 and req.urgent is True

    # 1. Urgent Ryohan inversion wired into assess_activity (2024-09-10: lunar 8/8, in_ryohan, 危->斗=壊)
    urgent_res = fatebridge.run(
        "suzhan",
        analysis_year=2024,
        analysis_month=9,
        analysis_day=10,
        natal_mansion="危",
        activity="travel",
        birth_year=1990,
        target_year=2024,
        urgent=True,
        include=["activity_and_doctrines"],
    )
    assert urgent_res["sukuyo"]["kuyou_annual"]["star"] == "月曜星"
    assert urgent_res["sukuyo"]["ryohan"]["in_ryohan"] is True
    act = urgent_res["sukuyo"]["activity_assessment"]
    assert act["ryohan_applied"] is True and act["urgent"] is True
    sanjiu_rules = [r for r in act["matched_rules"] if r["layer"] == "sanjiu"]
    assert sanjiu_rules
    assert any(
        r["ryohan_inverted"] is True
        and r["original_assessment"] == "caution"
        and r["assessment"] == "favorable"
        for r in sanjiu_rules
    )

    # 2. 甘露 inverted + 罗刹 explicitly preserved in Ryohan (2024-09-05 & 2024-09-06)
    rasetsu_day = fatebridge.run(
        "suzhan",
        analysis_year=2024,
        analysis_month=9,
        analysis_day=5,
        natal_mansion="危",
        activity="travel",
        include=["activity_and_doctrines"],
    )
    assert rasetsu_day["sukuyo"]["ryohan"]["rasetsu_present"] is True
    assert rasetsu_day["sukuyo"]["ryohan"]["rasetsu_inverted"] is False
    assert (
        rasetsu_day["sukuyo"]["ryohan"]["rasetsu_status"]
        == "caution_preserved_in_ryohan"
    )
    assert (
        rasetsu_day["sukuyo"]["six_palace_reference"]["hits_six_harm_mansions"] is True
    )
    assert rasetsu_day["sukuyo"]["six_palace_reference"]["hit_palace_names"] == ["同"]
    rasetsu_rules = [
        r
        for r in rasetsu_day["sukuyo"]["activity_assessment"]["matched_rules"]
        if "罗刹" in r["selectors"]
    ]
    assert rasetsu_rules and all(
        r["assessment"] == "caution" and r["ryohan_inverted"] is False
        for r in rasetsu_rules
    )

    ganro_study = fatebridge.run(
        "suzhan",
        analysis_year=2024,
        analysis_month=9,
        analysis_day=6,
        natal_mansion="危",
        activity="study",
        include=["activity_and_doctrines"],
    )
    ganro_rules = [
        r
        for r in ganro_study["sukuyo"]["activity_assessment"]["matched_rules"]
        if "甘露" in r["selectors"]
    ]
    assert ganro_rules and all(
        r["assessment"] == "caution"
        and r["original_assessment"] == "favorable"
        and r["ryohan_inverted"] is True
        for r in ganro_rules
    )

    # 3. Leap month with leap_month_policy="unresolved" guards Ryohan
    leap_res = fatebridge.run(
        "suzhan",
        analysis_year=2025,
        analysis_month=7,
        analysis_day=25,
        natal_mansion="危",
        activity="travel",
        leap_month_policy="unresolved",
        include=["activity_and_doctrines"],
    )
    assert leap_res["sukuyo"]["ryohan"]["status"] == "unresolved_leap_month"
    assert leap_res["sukuyo"]["ryohan"]["in_ryohan"] is None
    assert leap_res["sukuyo"]["activity_assessment"]["ryohan_applied"] is False

    # 4. suzhan via run_batch with subject_mode="date_clock"
    catalog = {spec.name: spec for spec in all_catalog()}
    suzhan_batch = BatchRequest.model_validate(
        {
            "subjects": {
                "p1": {
                    "birth_year": 2024,
                    "birth_month": 9,
                    "birth_day": 10,
                    "birth_timezone": "+08:00",
                }
            },
            "calls": [
                {
                    "id": "sz",
                    "tool": "suzhan",
                    "subject": "p1",
                    "arguments": {
                        "natal_mansion": "危",
                        "birth_year": 1990,
                        "urgent": True,
                    },
                }
            ],
        }
    )
    out = execute_batch(catalog, suzhan_batch)
    assert not out["results"][0].get("is_error")
    sz = out["results"][0]["result"]
    assert sz["sukuyo"]["day_mansion"] == "斗"
    assert sz["sukuyo"]["kuyou_annual"]["star"] == "月曜星"
    assert sz["sukuyo"]["ryohan"]["sanjiu_polarity_group"] == "shuai_wei_huai"
    assert sz["sukuyo"]["ryohan"]["urgent_reversal_applicable"] is True


def test_wave3_suzhan_place_timezone_and_pre_cny_kuyou_error() -> None:
    import fatebridge
    from fatebridge.core.requests.divination import SuZhanRequest
    from fatebridge.utils.errors import ParameterError

    req_ny = SuZhanRequest.model_validate(
        {
            "analysis_year": 2024,
            "analysis_month": 5,
            "analysis_day": 15,
            "analysis_hour": 10,
            "analysis_place": "纽约",
        }
    )
    assert req_ny.analysis_timezone == "America/New_York"

    req_default = SuZhanRequest.model_validate(
        {"analysis_year": 2024, "analysis_month": 5, "analysis_day": 15}
    )
    assert req_default.analysis_timezone == "+08:00"

    err = fatebridge.run(
        "suzhan",
        {
            "analysis_year": 2024,
            "analysis_month": 1,
            "analysis_day": 15,
            "birth_year": 2024,
        },
    )
    assert err["error_code"] == "invalid_target_year" or err.get("status_code") == 422
