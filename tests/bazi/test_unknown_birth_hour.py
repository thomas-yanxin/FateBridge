"""Tests for explicit unknown birth hour (birth_time_unknown=True) 3-pillar mode."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from fatebridge.application.batch import BatchRequest, execute_batch
from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.core.requests.bazi import BaziBirthRequest
from fatebridge.core.requests.bazi_timing import TimingAnalysisRequest
from fatebridge.core.requests.compatibility import TwoPersonCompatibilityRequest
from fatebridge.core.requests.sanshi import LiurenUnifiedRequest
from fatebridge.services.tool_catalog import get_specs
from tests.support.budget import DEFAULT_PAYLOAD_BUDGET_BYTES, compact_json_bytes


def test_unknown_birth_hour_requires_explicit_opt_in_and_rejects_conflicts() -> None:
    with pytest.raises(ValidationError) as missing_err:
        BaziBirthRequest(
            birth_year=2003,
            birth_month=2,
            birth_day=6,
            gender="male",
        )
    assert missing_err.value.errors()[0]["type"] == "missing_birth_hour"

    with pytest.raises(ValidationError) as conflict_err:
        BaziBirthRequest(
            birth_year=2003,
            birth_month=2,
            birth_day=6,
            birth_hour=10,
            birth_time_unknown=True,
            gender="male",
        )
    assert conflict_err.value.errors()[0]["type"] == "conflicting_unknown_birth_time"

    with pytest.raises(ValidationError) as minute_conflict:
        TimingAnalysisRequest(
            birth_year=2003,
            birth_month=2,
            birth_day=6,
            birth_minute=30,
            birth_time_unknown=True,
            gender="male",
        )
    assert minute_conflict.value.errors()[0]["type"] == "conflicting_unknown_birth_time"


def test_unknown_birth_hour_three_pillars_bazi_and_liuren_runyear() -> None:
    specs = {
        spec.name: spec
        for spec in get_specs(
            [
                "bazi_birth_chart",
                "bazi_timing",
                "liuren",
            ]
        )
    }
    opts = ExecutionOptions(as_of="2026-04-06T09:30:00+08:00")
    base = {
        "name": "案例对象",
        "gender": "male",
        "birth_year": 2003,
        "birth_month": 2,
        "birth_day": 6,
        "birth_time_unknown": True,
        "birth_place": "杭州西湖区",
        "use_true_solar_time": False,
    }

    overview = deliver_response(
        execute_with_receipt(
            specs["bazi_birth_chart"],
            BaziBirthRequest(**base),
            options=opts,
        ),
        spec=specs["bazi_birth_chart"],
    )
    assert overview["four_pillars"]["hour"] is None
    assert {"year", "month", "day"} <= overview["ten_gods"].keys()
    assert overview["ten_gods"]["status"] == "boundary_ambiguous"
    assert overview["ten_gods"]["day"] is None
    assert len(overview["ten_gods"]["candidates"]) >= 2
    assert overview["structure_profile"]["assessment_status"] == "boundary_ambiguous"
    assert overview["day_master"].get("strength") is None
    assert overview["coverage"]["mode"] == "three_pillars_hour_unknown"
    assert "day" in overview["coverage"]["boundary_sensitive_pillars"]
    assert overview["coverage"]["computed_pillars"] == ["year", "month", "day"]
    assert overview["coverage"]["boundary_sensitive_pillars"] == ["day"]
    assert overview["coverage"]["known_pillars"] == ["year", "month"]
    assert "day_pillar_candidates" in overview["coverage"]
    candidates = overview["coverage"]["day_pillar_candidates"]
    assert len(candidates) == 2
    assert candidates[0]["clock_window"] == "00:00-22:59"
    assert candidates[0]["selected_as_anchor"] is True
    assert candidates[1]["clock_window"] == "23:00-23:59"
    assert candidates[1]["selected_as_anchor"] is False
    assert candidates[0]["pillar"] != candidates[1]["pillar"]
    assert any("23:00" in w for w in overview["coverage"]["boundary_warnings"])
    assert "hour_pillar" in overview["coverage"]["omitted_components"]
    assert compact_json_bytes(overview) <= DEFAULT_PAYLOAD_BUDGET_BYTES

    birth_chart = deliver_response(
        execute_with_receipt(
            specs["bazi_birth_chart"], BaziBirthRequest(**base), options=opts
        ),
        spec=specs["bazi_birth_chart"],
        include=["three_origins"],
    )
    assert birth_chart["four_pillars"]["hour"] is None
    assert set(birth_chart["three_origins"]) == {"taiyuan"}
    assert birth_chart["coverage"]["mode"] == "three_pillars_hour_unknown"
    birth_chart_default = deliver_response(
        execute_with_receipt(
            specs["bazi_birth_chart"], BaziBirthRequest(**base), options=opts
        ),
        spec=specs["bazi_birth_chart"],
    )
    assert compact_json_bytes(birth_chart_default) <= DEFAULT_PAYLOAD_BUDGET_BYTES

    timing = deliver_response(
        execute_with_receipt(
            specs["bazi_timing"],
            TimingAnalysisRequest(
                **base, analysis_year=2026, analysis_month=4, analysis_day=6
            ),
            options=opts,
        ),
        spec=specs["bazi_timing"],
    )
    assert timing["four_pillars"]["hour"] is None
    assert timing["coverage"]["mode"] == "three_pillars_hour_unknown"
    assert compact_json_bytes(timing) <= DEFAULT_PAYLOAD_BUDGET_BYTES

    runyear = deliver_response(
        execute_with_receipt(
            specs["liuren"],
            LiurenUnifiedRequest(
                **base,
                mode="yearly_timing",
                analysis_year=2026,
                analysis_month=4,
                analysis_day=6,
                analysis_hour=9,
                analysis_place="杭州西湖区",
            ),
            options=opts,
        ),
        spec=specs["liuren"],
    )
    assert runyear["runyear"]["birth_lunar_year"] == 2003
    assert runyear["coverage"]["mode"] == "date_only_hour_unknown"
    assert runyear["coverage"]["known_pillars"] == []
    assert "computed_pillars" not in runyear["coverage"]
    assert "boundary_sensitive_pillars" not in runyear["coverage"]
    assert "day_pillar_candidates" not in runyear["coverage"]


def test_unknown_birth_hour_lichun_solar_term_boundary_warning() -> None:
    specs = {spec.name: spec for spec in get_specs(["bazi_birth_chart"])}
    req = BaziBirthRequest(
        gender="male",
        birth_year=2003,
        birth_month=2,
        birth_day=4,
        birth_time_unknown=True,
        birth_place="杭州西湖区",
    )
    res = execute_with_receipt(
        specs["bazi_birth_chart"], req, options=ExecutionOptions()
    )
    warnings = res["coverage"]["boundary_warnings"]
    assert any("立春" in w for w in warnings), warnings
    assert res["coverage"]["computed_pillars"] == ["year", "month", "day"]
    assert res["coverage"]["boundary_sensitive_pillars"] == ["year", "month", "day"]
    assert res["coverage"]["known_pillars"] == []


@pytest.mark.parametrize(
    "policy",
    ["night_zi_same_day_next_hour_stem", "night_zi_same_day_same_hour_stem"],
)
def test_unknown_birth_hour_night_zi_policies_avoid_day_boundary_sensitivity(
    policy: str,
) -> None:
    specs = {spec.name: spec for spec in get_specs(["bazi_birth_chart"])}
    # Non-jie date
    req = BaziBirthRequest(
        gender="male",
        birth_year=2003,
        birth_month=2,
        birth_day=6,
        birth_time_unknown=True,
        birth_place="杭州西湖区",
        use_true_solar_time=False,
        zi_hour_policy=policy,  # type: ignore[arg-type]
    )
    res = execute_with_receipt(
        specs["bazi_birth_chart"], req, options=ExecutionOptions()
    )
    cov = res["coverage"]
    assert cov["computed_pillars"] == ["year", "month", "day"]
    assert cov["boundary_sensitive_pillars"] == []
    assert cov["known_pillars"] == ["year", "month", "day"]
    assert "day_pillar_candidates" not in cov
    assert cov["boundary_warnings"] == []

    # True solar time shifts civil midnight west of standard meridian into previous day
    solar_req = BaziBirthRequest(
        gender="male",
        birth_year=2003,
        birth_month=2,
        birth_day=6,
        birth_time_unknown=True,
        birth_place="乌鲁木齐",
        use_true_solar_time=True,
        zi_hour_policy=policy,  # type: ignore[arg-type]
    )
    solar_cov = execute_with_receipt(
        specs["bazi_birth_chart"], solar_req, options=ExecutionOptions()
    )["coverage"]
    assert "day" in solar_cov["boundary_sensitive_pillars"]
    assert len(solar_cov["day_pillar_candidates"]) >= 2

    # Jie (惊蛰 2003-03-06) under night-zi policy marks only month sensitive
    jie_req = BaziBirthRequest(
        gender="male",
        birth_year=2003,
        birth_month=3,
        birth_day=6,
        birth_time_unknown=True,
        birth_place="杭州西湖区",
        use_true_solar_time=False,
        zi_hour_policy=policy,  # type: ignore[arg-type]
    )
    jie_res = execute_with_receipt(
        specs["bazi_birth_chart"], jie_req, options=ExecutionOptions()
    )
    jie_cov = jie_res["coverage"]
    assert jie_cov["boundary_sensitive_pillars"] == ["month"]
    assert jie_cov["known_pillars"] == ["year", "day"]
    assert any("惊蛰" in w for w in jie_cov["boundary_warnings"])


def test_unknown_birth_hour_bazi_monthly_timing_window_scan() -> None:
    with pytest.raises(ValidationError) as missing_err:
        TimingAnalysisRequest(
            scope="monthly",
            birth_year=2003,
            birth_month=2,
            birth_day=6,
            gender="male",
        )
    assert missing_err.value.errors()[0]["type"] == "missing_birth_hour"

    with pytest.raises(ValidationError) as conflict_err:
        TimingAnalysisRequest(
            scope="monthly",
            birth_year=2003,
            birth_month=2,
            birth_day=6,
            birth_hour=10,
            birth_time_unknown=True,
            gender="male",
        )
    assert conflict_err.value.errors()[0]["type"] == "conflicting_unknown_birth_time"

    spec = get_specs(["bazi_timing"])[0]
    opts = ExecutionOptions(as_of="2026-04-06T09:30:00+08:00")
    req = TimingAnalysisRequest(
        scope="monthly",
        birth_year=2003,
        birth_month=2,
        birth_day=6,
        birth_time_unknown=True,
        birth_place="杭州西湖区",
        gender="male",
        window_start="2026-02-05",
        window_end="2026-04-10",
    )
    canonical = execute_with_receipt(spec, req, options=opts)
    default_out = deliver_response(canonical, spec=spec, request=req)
    full_out = deliver_response(canonical, spec=spec, include=["*"], request=req)
    spec.output_model.model_validate(default_out)
    spec.output_model.model_validate(full_out)

    assert default_out["coverage"]["mode"] == "three_pillars_hour_unknown"
    assert default_out["coverage"]["known_pillars"] == ["year", "month"]
    assert default_out["timeline_sampling"]["month_boundary"] == "solar_term_jie"
    assert len(default_out["monthly_timeline"]) == 3
    assert compact_json_bytes(default_out) <= DEFAULT_PAYLOAD_BUDGET_BYTES


def test_unknown_birth_hour_bazi_compatibility_validation_and_modes() -> None:
    with pytest.raises(ValidationError) as missing_p1:
        TwoPersonCompatibilityRequest(
            person1_birth_year=1990,
            person1_birth_month=5,
            person1_birth_day=15,
            person2_birth_year=1992,
            person2_birth_month=3,
            person2_birth_day=2,
            person2_birth_hour=8,
        )
    assert missing_p1.value.errors()[0]["type"] == "missing_birth_hour"

    with pytest.raises(ValidationError) as missing_p2:
        TwoPersonCompatibilityRequest(
            person1_birth_year=1990,
            person1_birth_month=5,
            person1_birth_day=15,
            person1_birth_time_unknown=True,
            person2_birth_year=1992,
            person2_birth_month=3,
            person2_birth_day=2,
        )
    assert missing_p2.value.errors()[0]["type"] == "missing_birth_hour"

    with pytest.raises(ValidationError) as conflict_p2:
        TwoPersonCompatibilityRequest(
            person1_birth_year=1990,
            person1_birth_month=5,
            person1_birth_day=15,
            person1_birth_hour=10,
            person2_birth_year=1992,
            person2_birth_month=3,
            person2_birth_day=2,
            person2_birth_minute=15,
            person2_birth_time_unknown=True,
        )
    assert conflict_p2.value.errors()[0]["type"] == "conflicting_unknown_birth_time"

    spec = get_specs(["bazi_compatibility"])[0]
    # Mixed: person1 unknown hour, person2 known hour
    mixed_req = TwoPersonCompatibilityRequest(
        person1_birth_year=1990,
        person1_birth_month=5,
        person1_birth_day=15,
        person1_birth_time_unknown=True,
        person1_birth_place="北京",
        person1_gender="male",
        person2_birth_year=1992,
        person2_birth_month=3,
        person2_birth_day=2,
        person2_birth_hour=8,
        person2_birth_place="上海",
        person2_gender="female",
        relationship_type="marriage",
    )
    mixed_canon = execute_with_receipt(spec, mixed_req)
    mixed_out = deliver_response(mixed_canon, spec=spec, request=mixed_req)
    mixed_full = deliver_response(
        mixed_canon, spec=spec, include=["*"], request=mixed_req
    )
    spec.output_model.model_validate(mixed_out)
    spec.output_model.model_validate(mixed_full)

    assert mixed_out["natal_contexts"]["person1"]["four_pillars"]["hour"] is None
    assert mixed_out["natal_contexts"]["person2"]["four_pillars"]["hour"] is not None
    assert mixed_out["coverage"]["mode"] == "three_pillars_hour_unknown"
    assert mixed_out["coverage"]["unknown_hour_persons"] == ["person1"]
    assert set(mixed_out["coverage"]["persons"]) == {"person1"}
    assert any(
        "day_pillar_synergy" in w and "directional_ten_gods" in w
        for w in mixed_out["coverage"]["boundary_warnings"]
    )
    assert all(
        not any(pos == "person1.hour" for pos in pair["positions"])
        for pair in mixed_out["cross_chart_relations"]["pairs"]
    )
    assert all(
        star["pillar"] != "hour"
        for star in mixed_full["directional_ten_gods"]["person1_to_person2"]["stars"]
    )
    p2_to_p1 = mixed_full["directional_ten_gods"]["person2_to_person1"]
    assert p2_to_p1["status"] == "boundary_ambiguous"
    assert p2_to_p1["target_day_stem"] is None
    assert p2_to_p1["candidates"]
    assert all(
        any(star["pillar"] == "hour" for star in cand["conditional_stars"])
        for cand in p2_to_p1["candidates"]
    )
    assert compact_json_bytes(mixed_out) <= DEFAULT_PAYLOAD_BUDGET_BYTES

    # Both unknown hour with night_zi policy (no day boundary warning)
    both_req = TwoPersonCompatibilityRequest(
        person1_birth_year=1990,
        person1_birth_month=5,
        person1_birth_day=15,
        person1_birth_time_unknown=True,
        person1_birth_place="北京",
        person1_use_true_solar_time=False,
        person1_zi_hour_policy="night_zi_same_day_next_hour_stem",
        person2_birth_year=1992,
        person2_birth_month=3,
        person2_birth_day=2,
        person2_birth_time_unknown=True,
        person2_birth_place="上海",
        person2_use_true_solar_time=False,
        person2_zi_hour_policy="night_zi_same_day_next_hour_stem",
    )
    both_canon = execute_with_receipt(spec, both_req)
    both_out = deliver_response(both_canon, spec=spec, request=both_req)
    spec.output_model.model_validate(both_out)
    assert both_out["natal_contexts"]["person1"]["four_pillars"]["hour"] is None
    assert both_out["natal_contexts"]["person2"]["four_pillars"]["hour"] is None
    assert both_out["coverage"]["unknown_hour_persons"] == ["person1", "person2"]
    assert set(both_out["coverage"]["persons"]) == {"person1", "person2"}
    assert both_out["coverage"]["boundary_warnings"] == []
    assert compact_json_bytes(both_out) <= DEFAULT_PAYLOAD_BUDGET_BYTES


def test_batch_unknown_birth_hour_end_to_end() -> None:
    specs = {
        spec.name: spec
        for spec in get_specs(
            [
                "bazi_birth_chart",
                "bazi_timing",
                "liuren",
                "qimen",
                "jinkou",
                "meihua",
                "western_event_chart",
            ]
        )
    }
    req = BatchRequest.model_validate(
        {
            "subjects": {
                "client": {
                    "gender": "male",
                    "birth_date": "2003-02-06",
                    "birth_time_unknown": True,
                    "birth_place": "杭州西湖区",
                }
            },
            "context": {
                "analysis_datetime": "2026-04-06T09:30:00+08:00",
                "analysis_place": "杭州西湖区",
            },
            "calls": [
                {"id": "bc", "tool": "bazi_birth_chart", "subject": "client"},
                {"id": "bt", "tool": "bazi_timing", "subject": "client"},
                {
                    "id": "bm",
                    "tool": "bazi_timing",
                    "subject": "client",
                    "arguments": {
                        "scope": "monthly",
                        "window_start": "2026-02-05",
                        "window_end": "2026-04-10",
                    },
                },
                {
                    "id": "ly",
                    "tool": "liuren",
                    "subject": "client",
                    "arguments": {"mode": "yearly_timing"},
                },
                {"id": "jk", "tool": "jinkou", "subject": "client"},
                {
                    "id": "lr",
                    "tool": "liuren",
                    "subject": "client",
                    "arguments": {"mode": "chart"},
                },
            ],
            "as_of": "2026-04-06T09:30:00+08:00",
        }
    )
    res = execute_batch(specs, req)
    assert res["status"] == "ok", res
    assert res["succeeded"] == 6
    by_id = {item["id"]: item["result"] for item in res["results"]}
    shared = res.get("shared") or {}

    def _resolve(val: object) -> object:
        if isinstance(val, dict) and set(val) == {"$ref"}:
            return shared[str(val["$ref"]).removeprefix("#/shared/")]
        return val

    assert by_id["bc"]["four_pillars"]["hour"] is None
    assert _resolve(by_id["bm"]["coverage"])["mode"] == "three_pillars_hour_unknown"
    assert len(by_id["bm"]["monthly_timeline"]) == 3
    assert _resolve(by_id["jk"]["birth_year_derivation"])["birth_year_ganzhi"] == "癸未"
    assert _resolve(by_id["lr"]["birth_year_derivation"])["natal_branch"] == "未"


def test_unknown_hour_1990_05_15_never_adjudicates_and_guards_day_anchors() -> None:
    specs = {s.name: s for s in get_specs(["bazi_birth_chart"])}
    base_kwargs: dict[str, object] = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_time_unknown": True,
        "birth_timezone": "Asia/Shanghai",
        "gender": "male",
    }

    bc_req = BaziBirthRequest(**base_kwargs)
    bc_raw = execute_with_receipt(
        specs["bazi_birth_chart"],
        bc_req,
        options=ExecutionOptions(as_of="2026-10-12T02:00:00Z"),
    )
    bc_default = deliver_response(
        bc_raw, spec=specs["bazi_birth_chart"], request=bc_req
    )
    bc_full = deliver_response(
        bc_raw,
        spec=specs["bazi_birth_chart"],
        request=bc_req,
        include=[
            "strength_model",
            "structure_details",
            "three_origins",
            "shensha",
            "timing_overview",
        ],
    )

    assert compact_json_bytes(bc_default) <= DEFAULT_PAYLOAD_BUDGET_BYTES
    assert [c["pillar"] for c in bc_default["coverage"]["day_pillar_candidates"]] == [
        "庚辰",
        "辛巳",
    ]
    assert bc_default["coverage"]["boundary_sensitive_pillars"] == ["day"]
    assert bc_default["structure_profile"]["assessment_status"] == "boundary_ambiguous"
    assert "strength" not in bc_default["day_master"]
    assert "strength_model" not in bc_default
    assert bc_full["day_master"]["strength"] is None
    assert bc_full["favorable_elements"] is None
    assert bc_full["strength_model"]["status"] == "boundary_ambiguous"
    assert bc_full["strength_model"]["strength_level"] is None
    assert (
        bc_full["strength_model"]["basis"]
        == "engineering_weights_not_unique_classical_rule"
    )
    assert len(bc_full["strength_model"]["candidates"]) == 2
    assert bc_full["three_origins"]["taiyuan"]["status"] == "boundary_ambiguous"
    assert bc_full["three_origins"]["taiyuan"]["ten_god"] is None
    assert bc_full["kongwang"]["status"] == "boundary_ambiguous"
    assert bc_full["kongwang"]["day_kongwang"] is None
    assert bc_full["timing_overview"]["liunian"]["status"] == "boundary_ambiguous"
    assert bc_full["timing_overview"]["liunian"]["stem_ten_god"] is None


def test_unknown_hour_lichun_2003_02_04_guards_year_and_month_derivations() -> None:
    specs = {s.name: s for s in get_specs(["bazi_birth_chart"])}
    kwargs: dict[str, object] = {
        "birth_year": 2003,
        "birth_month": 2,
        "birth_day": 4,
        "birth_time_unknown": True,
        "birth_timezone": "Asia/Shanghai",
        "birth_place": "北京",
        "gender": "male",
    }

    bc_req = BaziBirthRequest(**kwargs)
    bc_raw = execute_with_receipt(
        specs["bazi_birth_chart"],
        bc_req,
        options=ExecutionOptions(as_of="2026-10-12T02:00:00Z"),
    )
    bc_default = deliver_response(
        bc_raw,
        spec=specs["bazi_birth_chart"],
        request=bc_req,
    )
    bc_full = deliver_response(
        bc_raw,
        spec=specs["bazi_birth_chart"],
        request=bc_req,
        include=["three_origins", "shensha", "timing_overview"],
    )
    assert compact_json_bytes(bc_default) <= DEFAULT_PAYLOAD_BUDGET_BYTES
    assert set(bc_default["coverage"]["boundary_sensitive_pillars"]) == {
        "year",
        "month",
        "day",
    }
    assert [c["pillar"] for c in bc_default["coverage"]["year_pillar_candidates"]] == [
        "壬午",
        "癸未",
    ]
    assert [c["pillar"] for c in bc_default["coverage"]["month_pillar_candidates"]] == [
        "癸丑",
        "甲寅",
    ]
    assert bc_full["three_origins"]["taiyuan"]["status"] == "boundary_ambiguous"
    assert bc_full["three_origins"]["taiyuan"]["anchor_pillar"] == "month"
    assert bc_full["three_origins"]["taiyuan"]["pillar"] is None
    assert bc_full["kongwang"]["status"] == "boundary_ambiguous"
    assert bc_full["kongwang"]["year_kongwang"] is None
    assert bc_full["timing_overview"]["dayun"]["status"] == "dayun_boundary_uncertain"
    assert bc_full["timing_overview"]["dayun"]["current_dayun"] is None
    assert bc_full["timing_overview"]["dayun"]["first_dayun"] is None
    assert [
        c["dayun_pillar"] for c in bc_full["timing_overview"]["dayun"]["candidates"]
    ] == ["丙辰", "辛亥"]


def test_boundary_sensitive_nulls_and_window_scoping_epistemic_honesty() -> None:
    import fatebridge

    unk_2024 = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 2024,
            "birth_month": 2,
            "birth_day": 4,
            "birth_time_unknown": True,
            "birth_place": "北京",
            "gender": "female",
        },
    )
    assert unk_2024["status"] == "partial"
    assert unk_2024["four_pillars"] == {
        "year": None,
        "month": None,
        "day": None,
        "hour": None,
    }
    assert unk_2024["element_distribution"] is None
    assert len(unk_2024["coverage"]["three_pillar_candidates"]) >= 3
    for field in ("year_pillar", "month_pillar", "day_pillar", "element_distribution"):
        assert field in unk_2024["unavailable_fields"]

    win_clean = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_time_window": ["09:00", "13:00"],
            "birth_place": "上海",
            "gender": "male",
        },
    )
    assert win_clean["status"] == "partial"
    assert win_clean["coverage"]["known_pillars"] == ["year", "month", "day"]
    assert "boundary_sensitive_pillars" not in win_clean["coverage"]
    assert win_clean["four_pillars"]["year"] == {"stem": "庚", "branch": "午"}
    assert win_clean["four_pillars"]["month"] == {"stem": "辛", "branch": "巳"}
    assert win_clean["four_pillars"]["day"] == {"stem": "庚", "branch": "辰"}
    assert win_clean["four_pillars"]["hour"] is None
    assert "己亥" not in str(win_clean)

    win_lichun = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 2024,
            "birth_month": 2,
            "birth_day": 4,
            "birth_time_window": ["15:00", "17:00"],
            "birth_place": "北京",
            "gender": "female",
        },
    )
    assert win_lichun["status"] == "partial"
    assert win_lichun["coverage"]["boundary_sensitive_pillars"] == ["year", "month"]
    assert win_lichun["coverage"]["known_pillars"] == ["day"]
    assert win_lichun["four_pillars"]["year"] is None
    assert win_lichun["four_pillars"]["month"] is None
    assert win_lichun["four_pillars"]["day"] == {"stem": "戊", "branch": "戌"}
    assert win_lichun["four_pillars"]["hour"] is None
    assert win_lichun["element_distribution"] is None
    cand_ym = {
        (
            f"{c['four_pillars']['year']['stem']}{c['four_pillars']['year']['branch']}",
            f"{c['four_pillars']['month']['stem']}{c['four_pillars']['month']['branch']}",
        )
        for c in win_lichun["birth_time_window_candidates"]
    }
    assert ("癸卯", "乙丑") in cand_ym
    assert ("甲辰", "丙寅") in cand_ym
