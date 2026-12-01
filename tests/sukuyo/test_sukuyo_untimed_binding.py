"""Reject corrupted time-layer declarations before output projection."""

from copy import deepcopy

import pytest

from fatebridge.application.execution import OutputContractError, validate_output
from fatebridge.core.requests.divination import SuZhanRequest
from fatebridge.core.sukuyo.suzhan import build_suzhan_result
from fatebridge.services.tool_catalog import all_catalog

SPEC = next(s for s in all_catalog() if s.name == "suzhan")


@pytest.fixture(scope="module")
def untimed():
    request = SuZhanRequest(
        analysis_year=2024,
        analysis_month=8,
        analysis_day=4,
        analysis_timezone="+08:00",
        calendar_profile="hinoo_t1299_host27",
    )
    return request, build_suzhan_result(**request.service_inputs())


@pytest.mark.parametrize(
    "fault",
    [
        "chart",
        "astronomy",
        "missing_chart",
        "missing_astronomy",
        "imputed",
        "mode",
        "calendar_clock",
        "layer",
        "clock_request",
        "missing_calendar",
    ],
)
def test_rejects_invalid_date_only_layer_before_projection(untimed, fault: str) -> None:
    request, original = untimed
    result = deepcopy(original)
    if fault in {"chart", "astronomy"}:
        result[fault] = {"fabricated": True}
    elif fault.startswith("missing_"):
        del result[fault.removeprefix("missing_").replace("calendar", "sukuyo")]
    elif fault == "imputed":
        result["params"]["birth_time_imputed"] = True
    elif fault == "mode":
        result["params"]["calculation_mode"] = "chart"
    elif fault == "calendar_clock":
        result["sukuyo"]["calendar"]["birth_time_known"] = True
    elif fault == "layer":
        result["validation"]["calculation_layers"]["astronomy"] = "computed"
    elif fault == "clock_request":
        request = request.model_copy(update={"analysis_hour": 9})
    else:
        pass
    with pytest.raises(OutputContractError):
        validate_output(SPEC, result, request=request)


def test_correct_unknown_layers_validate_and_known_clock_still_requires_chart(
    untimed,
) -> None:
    request, result = untimed
    validate_output(SPEC, result, request=request)
    request = request.model_copy(
        update={
            "analysis_hour": 9,
            "analysis_latitude": 31.22,
            "analysis_longitude": 121.47,
        }
    )
    known = build_suzhan_result(**request.service_inputs())
    validate_output(SPEC, known, request=request)
    known["chart"] = None
    with pytest.raises(OutputContractError):
        validate_output(SPEC, known, request=request)


@pytest.fixture(scope="module")
def timed(untimed):
    request, _ = untimed
    request = request.model_copy(
        update={
            "analysis_hour": 9,
            "analysis_latitude": 31.22,
            "analysis_longitude": 121.47,
        }
    )
    return request, build_suzhan_result(**request.service_inputs())


@pytest.mark.parametrize(
    "fault",
    [
        "calendar_false",
        "all_unknown_declarations",
        "date_only_mode",
        "unknown_method",
        "birth_time_known",
        "chart_computed",
        "imputed",
        "astronomy_computed",
        "layer_chart",
        "layer_calendar",
        "layer_astronomy",
    ],
)
def test_known_clock_rejects_unknown_or_contradictory_declarations(
    timed, untimed, fault: str
) -> None:
    request, original = timed
    result = deepcopy(original)
    if fault == "calendar_false":
        result["sukuyo"]["calendar"]["birth_time_known"] = False
    elif fault == "all_unknown_declarations":
        result["params"] = deepcopy(untimed[1]["params"])
        result["validation"] = deepcopy(untimed[1]["validation"])
    elif fault == "date_only_mode":
        result["params"]["calculation_mode"] = "calendar_date_only"
    elif fault == "unknown_method":
        result["params"]["su28_method"] = "not_computed_birth_time_unknown"
    elif fault in {"birth_time_known", "chart_computed", "astronomy_computed"}:
        result["params"][fault] = False
    elif fault == "imputed":
        result["params"]["birth_time_imputed"] = True
    else:
        layers = {
            "calendar": result["sukuyo"]["calendar"]["status"],
            "chart": "computed",
            "astronomy": "computed",
        }
        layers[fault.removeprefix("layer_")] = "not_computed_birth_time_unknown"
        result["validation"]["calculation_layers"] = layers
    with pytest.raises(OutputContractError):
        validate_output(SPEC, result, request=request)


def test_unknown_clock_boolean_flags_are_not_integer_placeholders(untimed) -> None:
    request, original = untimed
    result = deepcopy(original)
    result["params"]["birth_time_imputed"] = 0
    with pytest.raises(OutputContractError):
        validate_output(SPEC, result, request=request)


def test_suzhan_empty_dict_acceptance_and_post_prune_summary() -> None:
    from fatebridge.application.execution import run_tool

    timed_args = {
        "analysis_year": 2025,
        "analysis_month": 3,
        "analysis_day": 4,
        "analysis_hour": 12,
        "analysis_minute": 0,
        "analysis_timezone": "+08:00",
        "analysis_latitude": 31.22,
        "analysis_longitude": 121.47,
        "natal_mansion": "奎",
        "activity": "marriage",
    }
    default_out = run_tool(SPEC, timed_args).payload
    assert "chart" not in default_out and "astronomy" not in default_out
    assert "已生成星图" not in default_out["summary"]
    assert "默认省略" not in default_out["summary"]
    assert default_out["summary"].startswith("历日宿")
    assert {"diagram", "astronomy", "audit"} <= set(
        default_out["run_metadata"]["omitted_views"]
    )

    diagram_out = run_tool(SPEC, timed_args, include=["diagram"]).payload
    assert "已生成星图" in diagram_out["summary"]
    assert "天文宿位" not in diagram_out["summary"]

    full_out = run_tool(SPEC, timed_args, include=["*"]).payload
    assert "已生成星图" in full_out["summary"]
    assert "天文宿位" in full_out["summary"]
    assert set(full_out["astronomy"]["lunar_phase_reference"]["source_longitudes"]) == {
        "sun",
        "moon",
    }

    summary_only = run_tool(SPEC, timed_args, fields=["summary"]).payload
    assert summary_only["summary"] == "宿占结果已按所选字段返回。"

    partial_cal = run_tool(
        SPEC, timed_args, fields=["sukuyo.calendar", "summary"]
    ).payload
    assert partial_cal["summary"] == "宿占结果已按所选字段返回。"

    partial_mansion = run_tool(
        SPEC, timed_args, fields=["sukuyo.day_mansion", "summary"]
    ).payload
    assert "钟时未知" not in partial_mansion["summary"]
    assert partial_mansion["summary"].startswith("历日宿")
