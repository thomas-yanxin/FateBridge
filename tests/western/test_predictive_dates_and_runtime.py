"""Regression cases for date handling and shared ephemeris configuration."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Event
from types import SimpleNamespace

import pytest

from fatebridge.core import ephemeris_runtime as runtime
from fatebridge.core.predictive import _common, returns
from fatebridge.core.predictive.profections import (
    monthly_profection_index,
    monthly_profection_segment,
)
from fatebridge.core.predictive.transit import build_transit_payload
from fatebridge.services.western_timing import calculate_western_timing_analysis
from fatebridge.utils.errors import EphemerisSourceError
from fatebridge.utils.timezones import parse_timezone_name
from tests.support.ephemeris_context import empty_ephemeris_path
from tests.support.transports import SPECS, inputs


def _birth_info():
    return _common.build_predictive_birth_info(
        birth_year=1990,
        birth_month=6,
        birth_day=15,
        birth_hour=10,
        birth_timezone="Asia/Shanghai",
        birth_longitude=116.4,
        birth_latitude=39.9,
    )


@pytest.mark.parametrize(
    "analysis_year,before_birth",
    [(1989, True), (2500, False)],
)
def test_timing_aggregate_validates_age_and_preserves_far_future_layers(
    analysis_year: int, before_birth: bool
) -> None:
    if before_birth:
        with pytest.raises(ValueError, match="分析时刻不能早于出生时刻"):
            with empty_ephemeris_path():
                calculate_western_timing_analysis(
                    birth_year=1990,
                    birth_month=5,
                    birth_day=17,
                    birth_hour=15,
                    birth_minute=30,
                    birth_timezone="UTC",
                    birth_longitude=0.0,
                    birth_latitude=40.0,
                    analysis_year=analysis_year,
                    analysis_month=5,
                    analysis_day=20,
                    analysis_hour=12,
                    analysis_minute=0,
                    house_system="whole_sign",
                )
        return
    with empty_ephemeris_path():
        result = calculate_western_timing_analysis(
            birth_year=1990,
            birth_month=5,
            birth_day=17,
            birth_hour=15,
            birth_minute=30,
            birth_timezone="UTC",
            birth_longitude=0.0,
            birth_latitude=40.0,
            analysis_year=analysis_year,
            analysis_month=5,
            analysis_day=20,
            analysis_hour=12,
            analysis_minute=0,
            house_system="whole_sign",
        )
    assert "error" not in result
    assert (
        result["time_lords"]["zodiacal_releasing"]["spirit"]["current_level_1"] is None
    )
    assert result["time_lords"]["firdaria"]["current_major"] is not None
    assert "summary" not in result
    assert (
        result["returns"]["solar_return"]["calculation_basis"]["ephemeris_model"]
        == "moshier"
    )
    assert result["returns"]["solar_return"]["solver"]["event_not_after_analysis"]
    assert result["returns"]["lunar_return"]["solver"]["event_not_after_analysis"]
    assert result["transits"]["current_transit"]["analysis_datetime"].startswith(
        str(analysis_year)
    )
    assert result["directions"]["secondary_progression"]["sun"]["longitude"] >= 0


def test_partial_analysis_date_preserves_every_supplied_field(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 10, 9, tzinfo=tz)

    monkeypatch.setattr(_common, "datetime", FixedDatetime)
    info = _birth_info()
    result = _common.build_analysis_datetime(info, analysis_year=2030, analysis_month=2)
    assert result.isoformat() == "2030-02-09T00:00:00+08:00"
    assert _common.build_analysis_datetime(info, analysis_day=4).day == 4
    with pytest.raises(ValueError):
        _common.build_analysis_datetime(info, 2025, 2, 31)


@pytest.mark.parametrize(
    "now, year, month, expected",
    [
        (datetime(2026, 10, 31), 2030, 2, "2030-02-28"),
        (datetime(2026, 10, 31), 2028, 2, "2028-02-29"),
        (datetime(2026, 10, 31), None, 4, "2026-04-30"),
        (datetime(2024, 2, 29), 2025, None, "2025-02-28"),
    ],
)
def test_default_analysis_day_fits_target_month(
    monkeypatch: pytest.MonkeyPatch,
    now,
    year: int | None,
    month: int | None,
    expected: str,
) -> None:
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.replace(tzinfo=tz)

    monkeypatch.setattr(_common, "datetime", FixedDatetime)
    result = _common.build_analysis_datetime(_birth_info(), year, month)
    assert result.isoformat() == f"{expected}T00:00:00+08:00"


def test_explicit_invalid_analysis_day_is_not_clamped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 10, 31, tzinfo=tz)

    monkeypatch.setattr(_common, "datetime", FixedDatetime)
    with pytest.raises(ValueError, match="day is out of range"):
        _common.build_analysis_datetime(_birth_info(), 2030, 2, 31)


def test_transit_timezone_conversion_preserves_the_instant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fatebridge.core.predictive.transit as transit

    captured = {}

    def capture_subject(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(calculation_basis={})

    monkeypatch.setattr(transit, "build_subject", capture_subject)
    point = {"sign_zh": "test", "house": 1}
    monkeypatch.setattr(
        transit,
        "extract_named_points",
        lambda *args: dict.fromkeys(("sun", "moon", "ascendant", "midheaven"), point),
    )
    monkeypatch.setattr(transit, "extract_named_longitudes", lambda *args: {})
    monkeypatch.setattr(transit, "collect_aspect_hits", lambda **kwargs: [])
    moment = datetime(2026, 10, 9, 10, tzinfo=parse_timezone_name("Asia/Shanghai"))
    payload = build_transit_payload(
        _birth_info(),
        None,
        analysis_datetime=moment,
        analysis_longitude=-74,
        analysis_latitude=40.7,
        analysis_timezone="America/New_York",
    )
    assert captured["local_datetime"].isoformat() == "2026-10-08T22:00:00-04:00"
    assert captured["local_datetime"] == moment
    assert payload["analysis_datetime"] == "2026-10-08T22:00:00-04:00"


@pytest.mark.parametrize("raises", [False, True])
@pytest.mark.parametrize("env_path", [None, "/environment/ephe"])
def test_native_subject_keeps_operator_path_even_on_failure(
    monkeypatch: pytest.MonkeyPatch, raises: bool, env_path: str | None
) -> None:
    from fatebridge.core.astro import native_chart

    paths = []
    original_set_path = runtime.swe.set_ephe_path

    def set_path(path):
        paths.append(path)
        original_set_path(path)

    monkeypatch.setattr(runtime.swe, "set_ephe_path", set_path)
    monkeypatch.setattr(runtime, "_configured_path", "/operator/ephe")
    if env_path is None:
        monkeypatch.delenv("SE_EPHE_PATH", raising=False)
    else:
        monkeypatch.setenv("SE_EPHE_PATH", env_path)
    if raises:

        def fail(*args, **kwargs):
            raise RuntimeError("native ephemeris failure")

        monkeypatch.setattr(native_chart, "_swisseph_planet_state", fail)
        with pytest.raises(RuntimeError, match="native ephemeris failure"):
            _common.build_natal_subject(_birth_info())
    else:
        assert _common.build_natal_subject(_birth_info()).name
    assert paths and set(paths) == {env_path or "/operator/ephe"}


@pytest.mark.parametrize("env_path", [None, "/environment/ephe"])
def test_return_solver_failure_preserves_operator_path(
    monkeypatch: pytest.MonkeyPatch, env_path: str | None
) -> None:
    subject = _common.build_natal_subject(_birth_info())
    paths = []
    original_set_path = runtime.swe.set_ephe_path

    def set_path(path):
        paths.append(path)
        original_set_path(path)

    monkeypatch.setattr(runtime.swe, "set_ephe_path", set_path)
    monkeypatch.setattr(runtime, "_configured_path", "/operator/ephe")
    if env_path is None:
        monkeypatch.delenv("SE_EPHE_PATH", raising=False)
    else:
        monkeypatch.setenv("SE_EPHE_PATH", env_path)

    def fail(*args, **kwargs):
        raise RuntimeError("return failure")

    monkeypatch.setattr(returns, "_longitude_tt", fail)
    with pytest.raises(RuntimeError, match="return failure"):
        returns.build_return_payload(
            subject,
            analysis_datetime=datetime(2026, 10, 9, tzinfo=parse_timezone_name("UTC")),
            analysis_longitude=116.4,
            analysis_latitude=39.9,
            analysis_timezone="Asia/Shanghai",
        )
    assert paths and set(paths) == {env_path or "/operator/ephe"}


@pytest.mark.parametrize("env_path", [None, "/environment/ephe"])
def test_concurrent_direct_call_waits_for_third_party_path_restoration(
    monkeypatch: pytest.MonkeyPatch, env_path: str | None
) -> None:
    state = {"path": "/operator/ephe"}
    attempted = Event()
    finished = Event()
    fake_swe = SimpleNamespace(
        set_ephe_path=lambda path: state.update(path=path),
        calc_ut=lambda *args: state["path"],
    )
    monkeypatch.setattr(runtime, "swe", fake_swe)
    monkeypatch.setattr(runtime, "_configured_path", state["path"])
    if env_path is None:
        monkeypatch.delenv("SE_EPHE_PATH", raising=False)
    else:
        monkeypatch.setenv("SE_EPHE_PATH", env_path)

    def direct_call():
        attempted.set()
        result = runtime.ephemeris_call("calc_ut", 0)
        finished.set()
        return result

    with ThreadPoolExecutor(max_workers=1) as executor:
        with runtime.preserve_ephemeris_path():
            fake_swe.set_ephe_path("/third-party/ephe")
            future = executor.submit(direct_call)
            assert attempted.wait(2)
            assert not finished.wait(0.1)
        assert future.result(timeout=2) == (env_path or "/operator/ephe")


def test_predictive_chart_does_not_change_subsequent_core_precision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fatebridge.core.astro.chart import build_core_chart_payload

    pytest.importorskip("swisseph")
    paths = []
    real_set_path = runtime.swe.set_ephe_path
    original_path = runtime._configured_path

    def capture_path(path):
        paths.append(path)
        real_set_path(path)

    monkeypatch.setattr(runtime.swe, "set_ephe_path", capture_path)
    monkeypatch.setattr(runtime, "_configured_path", original_path)
    before = build_core_chart_payload(_birth_info(), "chart")
    _common.build_natal_subject(_birth_info())
    assert paths[-1] == (original_path or "")
    after = build_core_chart_payload(_birth_info(), "chart")
    assert before == after


@pytest.mark.parametrize(
    "failure",
    [EphemerisSourceError("model_changed"), RuntimeError("unexpected house failure")],
)
def test_native_house_failure_preserves_source_and_programming_errors(
    monkeypatch: pytest.MonkeyPatch, failure
) -> None:
    from fatebridge.core.astro import native_chart

    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(native_chart, "ephemeris_call", fail)
    with pytest.raises(type(failure)) as caught:
        _common.build_natal_subject(_birth_info())
    assert caught.value is failure


@pytest.mark.native_engine_fault
def test_predictive_house_source_error_reaches_rest_mcp_cli(
    monkeypatch: pytest.MonkeyPatch, surface_calls
) -> None:
    from fatebridge.core.astro import native_chart

    def fail(*args, **kwargs):
        raise EphemerisSourceError("model_changed")

    monkeypatch.setattr(native_chart, "ephemeris_call", fail)
    spec = SPECS["transit_chart"]
    http, protocol, code, local = surface_calls(spec, inputs(spec))
    assert http.status_code == 503 and protocol.is_error and code != 0
    for output in (http.json(), protocol.structured_content, local):
        assert output["error_code"] == "ephemeris_source_inconsistent"
        assert output["issues"][0]["code"] == "model_changed"
        assert output["retryable"] is False


@pytest.mark.parametrize("zone", ["UTC", "America/New_York", "Australia/Lord_Howe"])
def test_month_segments_partition_elapsed_time_across_offset_changes(zone: str) -> None:
    tz = parse_timezone_name(zone)
    start = datetime(2023, 3, 1, 12, tzinfo=tz)
    end = datetime(2024, 3, 1, 12, tzinfo=tz)
    utc_start, utc_end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    previous_end = utc_start
    for index in range(12):
        left, right = monthly_profection_segment(start, end, index)
        left, right = left.astimezone(timezone.utc), right.astimezone(timezone.utc)
        assert left == previous_end
        assert left == utc_start + (utc_end - utc_start) * index / 12
        assert right == utc_start + (utc_end - utc_start) * (index + 1) / 12
        assert monthly_profection_index(start, end, left) == index
        assert (
            monthly_profection_index(start, end, right - timedelta(microseconds=1))
            == index
        )
        previous_end = right
    assert previous_end == utc_end


def test_index_uses_the_same_representable_boundaries_as_the_timeline() -> None:
    start = datetime(2023, 1, 1, tzinfo=timezone.utc)
    end = start + timedelta(days=365, microseconds=5)
    for index in range(1, 12):
        boundary, _ = monthly_profection_segment(start, end, index)
        assert monthly_profection_index(start, end, boundary) == index
        assert (
            monthly_profection_index(start, end, boundary - timedelta(microseconds=1))
            == index - 1
        )


def test_public_secondary_progression_uses_day_for_year_chart(surface_calls) -> None:
    spec = SPECS["western_progression"]
    payload = {
        "technique": "secondary_progression",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 17,
        "birth_hour": 7,
        "birth_minute": 30,
        "birth_timezone": "UTC",
        "birth_longitude": 0.0,
        "birth_latitude": 51.4779,
        "analysis_datetime": "2024-04-10T19:00:00Z",
    }
    fields = ["calculation_options", "progressed_datetime", "sun", "moon"]
    response, protocol, code, local = surface_calls(
        spec,
        payload,
        params=[("fields", field) for field in fields],
        options={"fields": fields},
        flags=["--fields", *fields],
    )
    assert response.status_code == 200 and code == 0 and not protocol.is_error
    outputs = [response.json(), local, protocol.structured_content]
    assert outputs[0] == outputs[1] == outputs[2]
    chart = outputs[0]
    assert chart["calculation_options"]["house_method"] == "naibod_in_ra"
    assert datetime.fromisoformat(chart["progressed_datetime"]) == datetime(
        1990, 6, 20, 5, 9, 1, 893493, tzinfo=timezone.utc
    )
    assert chart["sun"]["longitude"] == pytest.approx(88.6316840242, abs=0.002)
    assert chart["moon"]["longitude"] == pytest.approx(52.4437991595, abs=0.002)


@pytest.mark.parametrize(
    "analysis_year,analysis_day,expected_start,expected_end",
    [
        (2024, 28, "2023-02-28", "2024-02-29"),
        (2024, 29, "2024-02-29", "2025-02-28"),
        (2025, 28, "2025-02-28", "2026-02-28"),
    ],
)
def test_leap_birth_year_and_active_month_agree_on_all_transports(
    analysis_year: int,
    analysis_day: int,
    expected_start: str,
    expected_end: str,
    surface_calls,
) -> None:
    spec = SPECS["western_progression"]
    payload = {
        "technique": "given_year",
        "name": "Leap boundary reference",
        "birth_year": 2000,
        "birth_month": 2,
        "birth_day": 29,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_place": "Greenwich",
        "birth_timezone": "UTC",
        "birth_longitude": 0,
        "birth_latitude": 0,
        "analysis_year": analysis_year,
        "analysis_month": 2,
        "analysis_day": analysis_day,
        "analysis_hour": 10,
        "analysis_minute": 30,
    }
    fields = [
        "year_start",
        "year_end",
        "monthly_profections",
        "annual_profection",
        "analysis_datetime",
    ]
    response, protocol, code, local = surface_calls(
        spec,
        payload,
        params=[("fields", field) for field in fields],
        options={"fields": fields},
        flags=["--fields", *fields],
    )
    assert response.status_code == 200 and code == 0 and not protocol.is_error
    outputs = [response.json(), local, protocol.structured_content]
    results = [{field: output[field] for field in fields} for output in outputs]
    assert results[0] == results[1] == results[2]
    result = results[0]
    zone = parse_timezone_name("UTC")
    expected_start_dt = datetime.fromisoformat(expected_start + "T10:30:00+00:00")
    expected_end_dt = datetime.fromisoformat(expected_end + "T10:30:00+00:00")
    assert result["year_start"] == expected_start_dt.astimezone(zone).isoformat()
    assert result["year_end"] == expected_end_dt.astimezone(zone).isoformat()
    target = datetime(analysis_year, 2, analysis_day, 10, 30, tzinfo=timezone.utc)
    assert datetime.fromisoformat(result["analysis_datetime"]) == target
    months = result["monthly_profections"]
    assert months[0]["start"] == result["year_start"]
    assert months[-1]["end"] == result["year_end"]
    for row in months:
        duration = datetime.fromisoformat(row["end"]) - datetime.fromisoformat(
            row["start"]
        )
        assert abs(duration - (expected_end_dt - expected_start_dt) / 12) <= timedelta(
            microseconds=1
        )
    active = [row for row in months if row["active"]]
    assert len(active) == 1
    assert active[0]["house"] == result["annual_profection"]["monthly_house"]
