import json
from datetime import datetime
from typing import Any

import pytest

import fatebridge.services.bazi as bazi_service
from fatebridge.application.examples import example_input
from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.application.tool_catalog import all_catalog
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.services.bazi import _resolve_analysis_date, calculate_bazi_birth
from fatebridge.services.bazi_timing import (
    calculate_comprehensive_timing,
    calculate_dayun_analysis,
)
from fatebridge.utils.birth_input import PersonInfo, create_person_info
from tests.fixtures.transports import mcp_payload
from tests.support.transports import SPECS, business


def _assert_isomorphic_subset(subset: Any, superset: Any, path: str = "$") -> None:
    if isinstance(subset, dict):
        assert isinstance(
            superset, dict
        ), f"{path}: expected dict, got {type(superset)}"
        for key, value in subset.items():
            assert key in superset, f"{path}.{key}: missing from full canonical payload"
            _assert_isomorphic_subset(value, superset[key], f"{path}.{key}")
    elif isinstance(subset, list):
        assert isinstance(
            superset, list
        ), f"{path}: expected list, got {type(superset)}"
        assert len(subset) == len(
            superset
        ), f"{path}: list length mismatch {len(subset)} != {len(superset)}"
        for index, (sub_item, super_item) in enumerate(zip(subset, superset)):
            _assert_isomorphic_subset(sub_item, super_item, f"{path}[{index}]")
    else:
        assert subset == superset, f"{path}: {subset!r} != {superset!r}"


def _business(payload: dict[str, Any], *, omit_summary: bool = False) -> dict[str, Any]:
    excluded = {"run_metadata", "summary"} if omit_summary else {"run_metadata"}
    return {k: v for k, v in payload.items() if k not in excluded}


def _build_person():
    return create_person_info(
        birth_year=1994,
        birth_month=8,
        birth_day=23,
        birth_hour=14,
        name="张三",
        gender="male",
        birth_place="上海",
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
    )


def test_calculate_bazi_birth_returns_snapshot_sections() -> None:
    result = calculate_bazi_birth(
        _build_person(),
        analysis_year=2028,
        analysis_month=4,
        analysis_day=1,
    )

    assert result["analysis_type"] == "bazi_birth_chart"
    assert result["engine"] == "fatebridge-offline"
    assert result["time_algorithm"] in {"direct_time", "true_solar_time"}
    assert set(result["four_pillars"]) == {"year", "month", "day", "hour"}
    assert set(result["three_origins"]) == {
        "taiyuan",
        "minggong",
        "shengong",
    }
    assert "structure_profile" in result
    assert "dominant_structure" in result["structure_profile"]
    assert result["timing_overview"]["liunian"]["pillar"] == "戊申"
    assert "liushi" not in result["timing_overview"]


def test_fastmcp_bazi_birth_omits_deleted_snapshot_fields() -> None:
    payload = mcp_payload(
        "bazi_birth_chart",
        birth_year=1994,
        birth_month=8,
        birth_day=23,
        birth_hour=14,
        name="张三",
        gender="male",
        birth_place="上海",
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        analysis_year=2028,
        analysis_month=4,
        analysis_day=1,
    )

    assert "four_pillars" in payload and "bazi_birth" not in payload
    assert "snapshot_text" not in payload
    assert "snapshot_export" not in payload


def test_solar_terms_for_year_conditional_emission_and_validation() -> None:
    specs = {spec.name: spec for spec in all_catalog()}
    spec = specs["solar_terms_for_year"]

    unfiltered = execute_with_receipt(spec, spec.request_model(analysis_year=2026))
    unfiltered_default = deliver_response(unfiltered, spec=spec)
    assert "solar_terms" in unfiltered_default
    assert len(unfiltered_default["solar_terms"]) == 24
    assert "selected_jieqi" not in unfiltered_default
    assert list(unfiltered_default["run_metadata"]["omitted_views"]) == [
        "audit",
    ]
    assert "omitted_fields" not in unfiltered_default["run_metadata"]

    filtered = execute_with_receipt(
        spec, spec.request_model(analysis_year=2026, jieqis=["立春", "冬至"])
    )
    filtered_default = deliver_response(filtered, spec=spec)
    filtered_full = deliver_response(filtered, spec=spec, include=["*"])
    assert "solar_terms" in filtered_default
    assert [term["name"] for term in filtered_default["solar_terms"]] == [
        "立春",
        "冬至",
    ]
    assert "selected_jieqi" not in filtered_default
    assert list(filtered_default["run_metadata"]["omitted_views"]) == [
        "audit",
    ]
    assert "omitted_fields" not in filtered_default["run_metadata"]
    _assert_isomorphic_subset(_business(filtered_default), _business(filtered_full))

    unknown_only = execute_with_receipt(
        spec, spec.request_model(analysis_year=2026, jieqis=["不存在节气"])
    )
    unknown_default = deliver_response(unknown_only, spec=spec)
    assert unknown_default["solar_terms"] == []
    assert "selected_jieqi" not in unknown_default
    assert unknown_default["warnings"]
    assert "omitted_fields" not in unknown_default["run_metadata"]


def test_bazi_timing_slims_nested_nodes_and_stays_isomorphic() -> None:
    specs = {spec.name: spec for spec in all_catalog()}
    spec = specs["bazi_timing"]
    inputs = dict(example_input(spec) or {})
    canonical = execute_with_receipt(spec, spec.request_model(**inputs))

    default_payload = deliver_response(canonical, spec=spec)
    full_payload = deliver_response(canonical, spec=spec, include=["*"])

    _assert_isomorphic_subset(
        _business(default_payload, omit_summary=True),
        _business(full_payload, omit_summary=True),
    )
    assert "summary" not in default_payload
    assert "summary" not in full_payload
    assert "interaction_analysis" not in default_payload
    assert "interaction_analysis" in full_payload


@pytest.mark.parametrize(
    "extra_inputs",
    [
        {"birth_place": "北京"},
        {
            "name": "测试超长名字边界测试",
            "birth_place": "北京市朝阳区",
            "birth_second": 30,
        },
    ],
)
def test_bazi_timing_before_dayun_adversarial_budget_and_isomorphism(
    extra_inputs: dict[str, Any],
) -> None:
    specs = {spec.name: spec for spec in all_catalog()}
    spec = specs["bazi_timing"]
    req = spec.request_model(
        birth_year=2024,
        birth_month=2,
        birth_day=4,
        birth_hour=17,
        birth_minute=0,
        birth_longitude=116.4,
        gender="male",
        analysis_year=2025,
        analysis_month=5,
        analysis_day=1,
        analysis_hour=12,
        **extra_inputs,
    )
    canonical = execute_with_receipt(spec, req)

    default_payload = deliver_response(canonical, spec=spec)
    full_payload = deliver_response(canonical, spec=spec, include=["*"])
    default_bytes = len(json.dumps(default_payload, ensure_ascii=False).encode("utf-8"))

    assert (
        default_bytes <= 10240
    ), f"bazi_timing before_dayun exceeded 10240 B: {default_bytes}"
    assert default_payload["dayun"]["status"] == "before_dayun"
    assert len(default_payload["dayun"]["xiaoyun_timeline"]) == 10
    _assert_isomorphic_subset(
        _business(default_payload, omit_summary=True),
        _business(full_payload, omit_summary=True),
    )
    assert "summary" not in default_payload
    assert "summary" not in full_payload
    assert "interaction_analysis" not in default_payload
    assert "interaction_analysis" in full_payload

    omitted_views = default_payload["run_metadata"]["omitted_views"]
    assert "analysis_calendar" in omitted_views
    assert "omitted_fields" not in default_payload["run_metadata"]

    restored = deliver_response(
        canonical,
        spec=spec,
        include=[
            "analysis_calendar.analysis_date_context.current_solar_term.civil_point",
            "analysis_calendar.analysis_date_context.lunar_calendar.previous_jieqi",
        ],
    )
    ctx = restored["analysis_calendar"]["analysis_date_context"]
    assert "civil_point" in ctx["current_solar_term"]
    assert "previous_jieqi" in ctx["lunar_calendar"]
    assert "analysis_calendar" not in restored["run_metadata"].get("omitted_views", [])
    assert (
        "analysis_calendar.analysis_date_context.current_solar_term.civil_point"
        not in restored["run_metadata"].get("omitted_fields", [])
    )
    assert (
        "analysis_calendar.analysis_date_context.lunar_calendar.previous_jieqi"
        not in restored["run_metadata"].get("omitted_fields", [])
    )
    assert (
        "analysis_calendar.analysis_date_context.lunar_calendar.next_jieqi"
        in restored["run_metadata"].get("omitted_fields", [])
    )
    _assert_isomorphic_subset(
        _business(restored, omit_summary=True),
        _business(full_payload, omit_summary=True),
    )
    assert "summary" not in restored
    assert "combined_effects" not in restored


def test_bazi_birth_chart_and_monthly_timing_adversarial_budget_and_isomorphism() -> (
    None
):
    specs = {spec.name: spec for spec in all_catalog()}
    birth_spec = specs["bazi_birth_chart"]
    birth_req = birth_spec.request_model(
        name="测试超长名字边界",
        birth_year=2024,
        birth_month=2,
        birth_day=4,
        birth_hour=17,
        birth_minute=0,
        birth_second=30,
        birth_place="北京市朝阳区",
        birth_longitude=116.4,
        gender="male",
    )
    birth_canonical = execute_with_receipt(birth_spec, birth_req)
    birth_default = deliver_response(birth_canonical, spec=birth_spec)
    birth_full = deliver_response(birth_canonical, spec=birth_spec, include=["*"])
    birth_bytes = len(json.dumps(birth_default, ensure_ascii=False).encode("utf-8"))

    assert birth_bytes <= 9500, f"bazi_birth_chart exceeded 9500 B: {birth_bytes}"
    assert "shensha_triggered" not in birth_default
    assert "shensha" in birth_default["run_metadata"]["omitted_views"]
    _assert_isomorphic_subset(_business(birth_default), _business(birth_full))

    birth_with_triggered = deliver_response(
        birth_canonical, spec=birth_spec, include=["shensha_triggered"]
    )
    assert "shensha_triggered" in birth_with_triggered
    assert "shensha" not in birth_with_triggered["run_metadata"].get(
        "omitted_views", []
    )
    assert "shensha_triggered" not in birth_with_triggered["run_metadata"].get(
        "omitted_fields", []
    )

    monthly_spec = specs["bazi_timing"]
    monthly_req = monthly_spec.request_model(
        scope="monthly",
        name="测试超长名字边界测试",
        birth_year=1984,
        birth_month=2,
        birth_day=4,
        birth_hour=23,
        birth_minute=30,
        birth_second=15,
        birth_place="北京市朝阳区",
        birth_longitude=116.4,
        gender="male",
        analysis_year=2025,
        analysis_month=5,
        analysis_day=1,
    )
    monthly_canonical = execute_with_receipt(monthly_spec, monthly_req)
    monthly_default = deliver_response(monthly_canonical, spec=monthly_spec)
    monthly_full = deliver_response(monthly_canonical, spec=monthly_spec, include=["*"])
    monthly_bytes = len(json.dumps(monthly_default, ensure_ascii=False).encode("utf-8"))

    assert (
        monthly_bytes <= 9500
    ), f"bazi_monthly_timing exceeded 9500 B: {monthly_bytes}"
    _assert_isomorphic_subset(_business(monthly_default), _business(monthly_full))


@pytest.mark.parametrize(
    ("analysis_year", "birth_timezone"),
    [
        (1900, "Asia/Shanghai"),
        (2024, "America/New_York"),
        (2100, "Asia/Shanghai"),
    ],
)
def test_solar_term_timeline_historical_and_future_years_isomorphic_budget(
    analysis_year: int,
    birth_timezone: str,
) -> None:
    specs = {spec.name: spec for spec in all_catalog()}
    spec = specs["solar_term_timeline"]
    ex = example_input(spec) or {}
    req = spec.request_model(
        **{
            **ex,
            "name": "测试超长名字边界测试",
            "birth_place": "北京市朝阳区",
            "birth_second": 15,
            "analysis_year": analysis_year,
            "birth_timezone": birth_timezone,
        }
    )
    canonical = execute_with_receipt(spec, req)
    default_payload = deliver_response(canonical, spec=spec)
    full_payload = deliver_response(canonical, spec=spec, include=["*"])
    default_bytes = len(json.dumps(default_payload, ensure_ascii=False).encode("utf-8"))

    assert (
        default_bytes <= 10240
    ), f"solar_term_timeline {analysis_year} {birth_timezone} exceeded 10 KiB: {default_bytes}"
    _assert_isomorphic_subset(_business(default_payload), _business(full_payload))
    omitted_views = default_payload["run_metadata"]["omitted_views"]
    assert isinstance(omitted_views, dict) and len(omitted_views) > 0
    assert all(name in spec.omit_views or name == "audit" for name in omitted_views)


def test_dayun_analysis_exposes_precise_start_age_and_direction() -> None:
    """With the display ``start_age`` ceil-rounded to 8 for a chart whose real
    起运 is ~7.25岁, consumers need ``start_age_precise`` to reconcile the
    fractional ``dayun_age`` and show the correct 顺/逆行 direction."""
    person = PersonInfo(
        name="zhang",
        gender="male",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        birth_longitude=121.47,
        use_true_solar_time=True,
    )
    result = calculate_dayun_analysis(person, analysis_age=30)
    info = result["dayun"]
    assert info["start_age"] == 8
    assert info["start_age_precise"] is not None
    assert 7.0 <= info["start_age_precise"] < 8.0
    assert abs(info["dayun_age"] + info["start_age_precise"] - 30) < 0.02
    assert info["direction"] == "forward"


def test_unknown_gender_limits_dayun_without_losing_natal_or_liunian() -> None:
    person = create_person_info(1990, 5, 20, 10, "t", birth_place="北京")
    birth_result = calculate_bazi_birth(person, analysis_year=2026)
    assert "error" not in birth_result
    assert birth_result["four_pillars"]
    assert (
        birth_result["timing_overview"]["dayun"]["status"]
        == "unavailable_missing_gender"
    )
    assert birth_result["timing_overview"]["dayun"]["current_dayun"] is None
    assert birth_result["timing_overview"]["liunian"]["pillar"] == "丙午"

    timing_result = calculate_comprehensive_timing(
        person,
        analysis_year=2026,
        analysis_month=6,
        analysis_day=15,
        analysis_hour=12,
    )
    assert "error" not in timing_result
    assert timing_result["dayun"]["status"] == "unavailable_missing_gender"
    assert timing_result["dayun"]["current_dayun"] is None
    assert timing_result["liunian"]["pillar"] == "丙午"


@pytest.mark.parametrize(
    "gender, expected_dayun",
    [
        ("male", "乙酉"),
        ("female", "丁丑"),
    ],
)
def test_canonical_gender_selects_dayun_direction(
    gender: str, expected_dayun: str
) -> None:
    person = create_person_info(1990, 5, 20, 10, "t", gender, "北京")
    birth_dayun = calculate_bazi_birth(person, analysis_year=2026)["timing_overview"][
        "dayun"
    ]
    timing_dayun = calculate_comprehensive_timing(
        person,
        analysis_year=2026,
        analysis_month=6,
        analysis_day=15,
        analysis_hour=12,
    )["dayun"]
    assert birth_dayun["current_dayun"] == expected_dayun
    assert timing_dayun["current_dayun"] == expected_dayun


def test_canonical_gender_and_gender_zh_reject_legacy_aliases() -> None:
    from pydantic import ValidationError

    from fatebridge.utils.birth_input import canonical_gender, gender_zh

    assert canonical_gender(None) == "unknown"
    assert canonical_gender(None, default="male") == "male"
    assert canonical_gender("male") == "male"
    assert canonical_gender("female") == "female"
    assert canonical_gender("unknown") == "unknown"
    assert gender_zh("male") == "男"
    assert gender_zh("female") == "女"
    assert gender_zh("unknown") == "未知"
    assert gender_zh(None) == "未知"

    for legacy in (
        "男",
        "女",
        "未知",
        "m",
        "f",
        "M",
        "F",
        "1",
        "0",
        "乾",
        "坤",
        "阳",
        "阴",
        "MALE",
        "",
        True,
        False,
    ):
        with pytest.raises(ValueError):
            canonical_gender(legacy)
        with pytest.raises(ValueError):
            gender_zh(legacy)
        with pytest.raises(ValidationError):
            create_person_info(1990, 5, 20, 10, "t", legacy, "北京")  # type: ignore[arg-type]


def test_timing_auto_derives_correct_dayun_and_liunian() -> None:
    person = create_person_info(1990, 6, 15, 10, "t", "male", "北京")
    result = calculate_comprehensive_timing(
        person,
        analysis_year=2026,
        analysis_month=6,
        analysis_day=15,
        analysis_hour=12,
    )
    assert result["liunian"]["pillar"] == "丙午"
    assert result["dayun"]["current_dayun"] == "乙酉"
    assert abs(result["dayun"]["dayun_age"] - 28.56) < 0.5


@pytest.mark.parametrize(
    "year, month, expected_day", [(2030, 6, 30), (2025, 2, 28), (2024, 2, 29)]
)
def test_resolve_analysis_date_clamps_defaulted_clock_day(
    monkeypatch: pytest.MonkeyPatch, year: int, month: int, expected_day: int
) -> None:
    monkeypatch.setattr(
        bazi_service, "current_local_datetime", lambda: datetime(year, 1, 31)
    )
    assert _resolve_analysis_date(None, month, None) == datetime(
        year, month, expected_day
    )


@pytest.mark.parametrize("year, month", [(2030, 6), (2025, 2), (2024, 2)])
def test_resolve_analysis_date_rejects_explicit_invalid_day(
    year: int, month: int
) -> None:
    with pytest.raises(ValueError, match="day is out of range"):
        _resolve_analysis_date(year, month, 31)
    with pytest.raises(ValueError, match="day is out of range"):
        _resolve_analysis_date(None, month, 31)


@pytest.mark.parametrize(
    "case_input,expected_strength,expected_structure,expected_status",
    [
        (
            dict(
                birth_year=1992,
                birth_month=8,
                birth_day=15,
                birth_hour=14,
                birth_minute=30,
                birth_timezone="Asia/Shanghai",
                birth_longitude=116.4074,
                birth_place="北京",
                gender="male",
                name="虚构D1",
                use_true_solar_time=True,
            ),
            "strong",
            "正官格",
            "broken",
        ),
        pytest.param(
            dict(
                birth_year=1965,
                birth_month=12,
                birth_day=17,
                birth_hour=16,
                name="reviewer16",
                gender="female",
                birth_timezone="Asia/Shanghai",
                use_true_solar_time=False,
            ),
            "strong",
            "偏印格",
            "broken_with_rescue",
            id="1965-winter-rootless-wood",
        ),
    ],
)
def test_bazi_birth_chart_retains_structure_formation_and_ten_gods_across_transports(
    case_input: dict[str, Any],
    expected_strength: str,
    expected_structure: str,
    expected_status: str,
    surface_calls,
) -> None:
    spec = SPECS["bazi_birth_chart"]
    fields = ["day_master", "structure_profile", "ten_gods"]
    params = dict(fields=fields)
    http, protocol, code, output = surface_calls(
        spec,
        case_input,
        params={**params, "as_of": "2026-10-12T02:00:00Z"},
        options={**params, "as_of": "2026-10-12T02:00:00Z"},
        flags=["--fields", *fields],
        cli_first=False,
    )
    assert http.status_code == 200 and not protocol.is_error and code == 0
    assert (
        business(http.json())
        == business(protocol.structured_content)
        == business(output)
    )
    assert "classical_adjudication" not in output["day_master"]
    assert "strength_model" not in output
    dominant = output["structure_profile"]["dominant_structure"]
    assert dominant["label"] == expected_structure
    assert dominant["formation_status"] == expected_status
    assert {
        "formation_status",
        "obstructions",
        "rescues",
        "transparent_stems",
    } <= dominant.keys()
    assert "reason" not in dominant
    assert set(output["ten_gods"]) == {"year", "month", "day", "hour"}

    req = spec.request_model(**case_input)
    default_raw = execute_with_receipt(
        spec, req, options=ExecutionOptions(as_of="2026-10-12T02:00:00Z")
    )
    default_output = deliver_response(default_raw, spec=spec, request=req)
    assert "strength" not in default_output["day_master"]
    assert "support_share" not in default_output["day_master"]
    assert "engineering_index" not in default_output["day_master"]
    assert "classical_adjudication" not in default_output["day_master"]
    assert "strength_model" not in default_output
    assert "favorable_elements" not in default_output
    assert "avoid_elements" not in default_output
    assert "useful_elements" not in default_output["structure_profile"]
    assert (
        "useful_elements"
        not in default_output["structure_profile"]["dominant_structure"]
    )
    assert (
        "avoid_elements"
        not in default_output["structure_profile"]["dominant_structure"]
    )
    assert "strength_model" in default_output["run_metadata"]["omitted_views"]

    model_fields = ["day_master", "strength_model", "favorable_elements"]
    model_params = {"include": ["strength_model"], "fields": model_fields}
    _, _, _, model_output = surface_calls(
        spec,
        case_input,
        params={**model_params, "as_of": "2026-10-12T02:00:00Z"},
        options={**model_params, "as_of": "2026-10-12T02:00:00Z"},
        flags=["--include", "strength_model", "--fields", *model_fields],
        cli_first=False,
    )
    assert model_output["day_master"]["strength"] == expected_strength
    assert model_output["strength_model"]["strength_level"] == expected_strength
    assert model_output["strength_model"]["method_id"] == "bazi_engineering_strength_v1"
    assert (
        model_output["strength_model"]["basis"]
        == "engineering_weights_not_unique_classical_rule"
    )
