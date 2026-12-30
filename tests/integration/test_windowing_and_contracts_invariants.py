"""Architectural invariant tests for WindowPolicy SSoT, silent-trap elimination, pushdown, and canonical contracts."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

import fatebridge
from fatebridge.application.tool_catalog import all_catalog
from fatebridge.core.contracts import astro as astro_contracts
from fatebridge.core.contracts import bazi as bazi_contracts
from fatebridge.core.contracts import western_timing as western_contracts
from fatebridge.core.requests.astrology import (
    AstroGermanyRequest,
    AstroRelativeFlatRequest,
)
from fatebridge.core.requests.base import AnalysisLocationMixin
from fatebridge.core.requests.bazi_timing import (
    LiuriAnalysisRequest,
    LiushiAnalysisRequest,
    LiuyueAnalysisRequest,
    TimingAnalysisRequest,
)
from fatebridge.core.requests.western_events import AstroElectionRequest
from fatebridge.core.requests.western_timing import (
    WesternHellenisticTimingRequest,
    WesternReturnRequest,
    WesternTimingRequest,
    WesternTransitRequest,
)
from fatebridge.core.time_window import TimeWindowMixin, WindowPolicy

_BIRTH_ASTRO = dict(
    birth_year=1990,
    birth_month=5,
    birth_day=15,
    birth_hour=10,
    birth_minute=30,
    birth_timezone="Asia/Shanghai",
    birth_longitude=116.4074,
    birth_latitude=39.9042,
)
_BIRTH_BAZI = dict(
    birth_year=1990,
    birth_month=5,
    birth_day=15,
    birth_hour=10,
    birth_minute=30,
    gender="male",
    birth_timezone="Asia/Shanghai",
    birth_place="北京",
)


def test_every_windowed_request_model_declares_window_policy_and_emits_schema_metadata() -> (
    None
):
    windowed_specs = [
        spec
        for spec in all_catalog()
        if issubclass(spec.request_model, TimeWindowMixin)
    ]
    assert len(windowed_specs) >= 17
    for spec in windowed_specs:
        model = spec.request_model
        policy = getattr(model, "window_policy", None)
        assert isinstance(policy, WindowPolicy), spec.name
        policy_dict = policy.to_schema_dict()
        assert policy_dict, f"{spec.name} ({model.__name__}) has empty WindowPolicy"
        schema = model.model_json_schema()
        assert schema.get("x-window-policy") == policy_dict, spec.name
        we_desc = schema["properties"]["window_end"]["description"]
        assert policy.describe() in we_desc, spec.name


def test_window_policy_fail_fast_limits_and_exclusivity() -> None:
    with pytest.raises(ValidationError) as exc_wt:
        WesternTimingRequest(
            **_BIRTH_ASTRO,
            window_start="2026-01-01",
            window_end="2028-12-31",
        )
    assert any(e["type"] == "time_window_too_wide" for e in exc_wt.value.errors())

    ok_non_transit = WesternTimingRequest(
        **_BIRTH_ASTRO,
        techniques=["firdaria", "profection"],
        window_start="2026-01-01",
        window_end="2028-12-31",
    )
    assert ok_non_transit.window_end == "2028-12-31"

    with pytest.raises(ValidationError):
        LiushiAnalysisRequest(
            **_BIRTH_BAZI,
            window_start="2026-04-06T00:00:00+08:00",
            window_end="2026-04-10T00:00:00+08:00",
        )
    with pytest.raises(ValidationError):
        LiuriAnalysisRequest(
            **_BIRTH_BAZI,
            window_start="2026-01-01",
            window_end="2026-02-15",
        )
    with pytest.raises(ValidationError):
        LiuyueAnalysisRequest(
            **_BIRTH_BAZI,
            window_start="2026-01-01",
            window_end="2029-06-30",
        )


def test_ziwei_timing_window_anchors_and_auto_enables_multi_year_lists() -> None:
    out = fatebridge.run(
        "ziwei_timing",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        gender="male",
        birth_timezone="Asia/Shanghai",
        window_start="2024-06-01",
        window_end="2026-06-30",
        format="json",
    )
    assert "error" not in out, out
    assert out["analysis_context"]["basis"] == "window_anchor_start"
    assert out["analysis_context"]["analysis_year"] == 2024
    years = [row["lunar_year"] for row in out["yearly_list"]]
    assert {2024, 2025, 2026}.issubset(set(years))
    month_years = {row["lunar_year"] for row in out["monthly_list"]}
    assert {2024, 2025, 2026}.issubset(month_years)

    long_win = fatebridge.run(
        "ziwei_timing",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        gender="male",
        birth_timezone="Asia/Shanghai",
        window_start="2020-01-01",
        window_end="2026-12-31",
        format="json",
    )
    assert "monthly_list" not in long_win
    assert long_win["yearly_list"]
    assert long_win["decadal_list"]

    only_years = fatebridge.run(
        "ziwei_timing",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        gender="male",
        birth_timezone="Asia/Shanghai",
        window_start="2025-01-01",
        window_end="2026-12-31",
        fields=["yearly_list"],
        format="json",
    )
    assert set(only_years) == {"yearly_list"}


def test_zodiacal_releasing_no_window_periods_and_level_caps() -> None:
    with pytest.raises(ValidationError) as exc_l4:
        WesternHellenisticTimingRequest(
            technique="zodiacal_releasing",
            **_BIRTH_ASTRO,
            window_start="2026-01-01",
            window_end="2026-06-01",
            max_level=4,
        )
    assert any(e["type"] == "time_window_too_wide" for e in exc_l4.value.errors())

    with pytest.raises(ValidationError) as exc_l3:
        WesternHellenisticTimingRequest(
            technique="zodiacal_releasing",
            **_BIRTH_ASTRO,
            window_start="2026-01-01",
            window_end="2033-01-01",
            max_level=3,
        )
    assert any(e["type"] == "time_window_too_wide" for e in exc_l3.value.errors())

    out = fatebridge.run(
        "hellenistic_timing",
        technique="zodiacal_releasing",
        **_BIRTH_ASTRO,
        window_start="2026-01-01",
        window_end="2026-03-01",
        max_level=4,
        lots=["spirit"],
        include=["*"],
        format="json",
    )
    assert "error" not in out, out
    track = out["spirit"]
    assert "window_periods" not in track
    assert track["level_4_timeline"]


def test_window_pushdown_for_pd_chart_bazi_luck_cycles_and_guolao() -> None:
    pd_chart = fatebridge.run(
        "primary_directions",
        mode="chart",
        **_BIRTH_ASTRO,
        analysis_year=2026,
        analysis_month=1,
        analysis_day=1,
        window_start="2045-01-01",
        window_end="2050-12-31",
        format="json",
    )
    assert "error" not in pd_chart, pd_chart
    aspects = pd_chart["aspects"]
    assert (
        aspects
    ), "Expected PD chart aspects in 2045..2050 window far from 2026 analysis_datetime"
    assert all(
        "2045-01-01" <= h["event_datetime"][:10] <= "2050-12-31" for h in aspects
    )

    luck_full = fatebridge.run(
        "bazi_timing",
        scope="luck_cycles",
        **_BIRTH_BAZI,
        analysis_year=2026,
        format="json",
    )
    luck_win = fatebridge.run(
        "bazi_timing",
        scope="luck_cycles",
        **_BIRTH_BAZI,
        analysis_year=2026,
        window_start="2025-01-01",
        window_end="2030-12-31",
        format="json",
    )
    assert 1 <= len(luck_win["dayun_timeline"]) < len(luck_full["dayun_timeline"])

    gl_full = fatebridge.run(
        "guolao_chart",
        **_BIRTH_ASTRO,
        include=["dongwei_daxian.periods"],
        format="json",
    )
    gl_win = fatebridge.run(
        "guolao_chart",
        **_BIRTH_ASTRO,
        window_start="2025-01-01",
        window_end="2030-12-31",
        include=["dongwei_daxian.periods"],
        format="json",
    )
    full_periods = gl_full["dongwei_daxian"]["periods"]
    win_periods = gl_win["dongwei_daxian"]["periods"]
    assert 1 <= len(win_periods) < len(full_periods)


def test_analysis_location_mixin_atomic_validation_and_wiring() -> None:
    for cls in (
        WesternReturnRequest,
        WesternTransitRequest,
        WesternTimingRequest,
    ):
        assert issubclass(cls, AnalysisLocationMixin)

    with pytest.raises(ValidationError) as exc:
        WesternReturnRequest(
            return_type="solar", **_BIRTH_ASTRO, analysis_longitude=0.0
        )
    assert any(e["type"] == "incomplete_analysis_location" for e in exc.value.errors())

    req = WesternReturnRequest(
        return_type="solar", **_BIRTH_ASTRO, analysis_place="伦敦"
    )
    assert req.analysis_longitude is not None
    assert req.analysis_latitude is not None
    assert req.analysis_timezone is not None
    assert "analysis_place" not in req.service_inputs()

    res = fatebridge.run(
        "transit_chart", **_BIRTH_ASTRO, analysis_place="伦敦", format="json"
    )
    assert "error" not in res, res
    assert (
        res["analysis_context"]["analysis_location"]["timezone"]
        == req.analysis_timezone
    )


def test_silent_mode_conflicts_fail_closed() -> None:
    with pytest.raises(ValidationError):
        TimingAnalysisRequest(**_BIRTH_BAZI, analysis_year=2026, analysis_age=36)
    with pytest.raises(ValidationError):
        AstroRelativeFlatRequest(
            inner_birth_year=1990,
            inner_birth_month=5,
            inner_birth_day=15,
            inner_birth_hour=10,
            inner_birth_longitude=116.4,
            inner_birth_latitude=39.9,
            inner_birth_timezone="Asia/Shanghai",
            outer_birth_year=1992,
            outer_birth_month=8,
            outer_birth_day=20,
            outer_birth_hour=14,
            outer_birth_longitude=121.4,
            outer_birth_latitude=31.2,
            outer_birth_timezone="Asia/Shanghai",
            relative_mode="compare",
            composite_house_method="mc_latitude",
        )
    with pytest.raises(ValidationError):
        AstroElectionRequest(
            analysis_year=2026,
            analysis_month=5,
            analysis_day=15,
            analysis_hour=10,
            analysis_longitude=116.4,
            analysis_latitude=39.9,
            analysis_timezone="Asia/Shanghai",
            max_candidate_windows=3,
        )
    with pytest.raises(ValidationError):
        AstroGermanyRequest(**_BIRTH_ASTRO, max_mixed_pair_contacts=5)
    with pytest.raises(ValidationError):
        WesternTransitRequest(
            **_BIRTH_ASTRO,
            window_start="2025-01-01",
            window_end="2027-12-31",
            transit_bodies=["sun", "jupiter"],
        )
    assert WesternTransitRequest(
        **_BIRTH_ASTRO,
        window_start="2025-01-01",
        window_end="2029-12-31",
        transit_bodies=["jupiter", "saturn", "uranus", "neptune", "pluto"],
    ).transit_bodies == ["jupiter", "saturn", "uranus", "neptune", "pluto"]
    with pytest.raises(ValidationError):
        WesternTimingRequest(
            **_BIRTH_ASTRO,
            techniques=["profection"],
            firdaria_night_order="nodes_after_mars",
        )

    snap = fatebridge.run(
        "transit_chart",
        **_BIRTH_ASTRO,
        analysis_year=2026,
        analysis_month=10,
        analysis_day=12,
        orb_limit=10.0,
        transit_bodies=["sun"],
        format="json",
    )
    assert "error" not in snap, snap
    assert snap["aspects"]
    assert all(h["source"] == "sun" for h in snap["aspects"])


def test_canonical_output_contracts_and_bazi_timeline_envelope() -> None:
    for name in (
        "ReturnChart",
        "TransitChart",
        "SolarArcChart",
        "ChartForYear",
        "ProfectionChart",
    ):
        assert hasattr(western_contracts, name)
    assert "retrograde" in western_contracts.TransitIngress.model_fields
    assert "retrograde" in western_contracts.TransitAspectEvent.model_fields

    for field in (
        "longitude_speed",
        "retrograde",
        "stationary",
        "declination",
        "out_of_bounds",
    ):
        assert field in astro_contracts.ChartPlanet.model_fields

    core_keys = {
        "order",
        "start",
        "end",
        "pillar",
        "stem",
        "branch",
        "element",
        "nayin",
        "stem_ten_god",
        "overall_effect",
        "natal_relations",
        "shensha",
    }
    overview = fatebridge.run("bazi_birth_chart", **_BIRTH_BAZI, format="json")
    yearly = fatebridge.run(
        "bazi_timing",
        scope="yearly",
        **_BIRTH_BAZI,
        window_start="2026-03-01",
        window_end="2027-06-01",
        format="json",
    )
    monthly = fatebridge.run(
        "bazi_timing",
        scope="monthly",
        **_BIRTH_BAZI,
        window_start="2026-05-01",
        window_end="2026-06-30",
        format="json",
    )
    daily = fatebridge.run(
        "bazi_timing",
        scope="daily",
        **_BIRTH_BAZI,
        window_start="2026-05-15",
        window_end="2026-05-16",
        format="json",
    )
    hourly = fatebridge.run(
        "bazi_timing",
        scope="hourly",
        **_BIRTH_BAZI,
        window_start="2026-05-15T08:00:00+08:00",
        window_end="2026-05-15T10:00:00+08:00",
        format="json",
    )
    for out, key, model_cls in (
        (yearly, "yearly_timeline", bazi_contracts.BaziYearlyTimelineItem),
        (monthly, "monthly_timeline", bazi_contracts.BaziMonthlyTimelineItem),
        (daily, "daily_timeline", bazi_contracts.BaziDailyTimelineItem),
        (hourly, "hourly_timeline", bazi_contracts.BaziHourlyTimelineItem),
    ):
        assert "error" not in out, out
        assert out["person_info"] == overview["person_info"]
        assert out[key]
        first = out[key][0]
        assert core_keys.issubset(
            first.keys()
        ), f"{key} missing {core_keys - first.keys()}"
        model_cls.model_validate(first)
