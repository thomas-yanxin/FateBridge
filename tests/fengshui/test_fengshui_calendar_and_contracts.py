"""Calendar boundary precision guards, numeric input contracts, and AssessRequest UX."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Annotated

import pytest
from pydantic import TypeAdapter, ValidationError

from fatebridge.core.analytic_solar import MODEL_ID as ANALYTIC_MODEL_ID
from fatebridge.core.fengshui import models
from fatebridge.core.fengshui.calendar import (
    lichun_resolution,
    solar_month_context,
    year_context,
)
from fatebridge.core.fengshui.models import (
    AssessRequest,
    BazhaiRequest,
    GeomagneticReference,
    House,
    HousePeriod,
    JinsuoRequest,
    MingguaRequest,
    Placement,
    XuankongRequest,
)
from fatebridge.services.fengshui import (
    calculate_fengshui_assessment,
    calculate_monthly_stars,
    calculate_xuankong_natal,
)


@pytest.mark.parametrize(
    "model_name,field_name",
    [
        ("GeomagneticReference", "latitude"),
        ("GeomagneticReference", "longitude"),
        ("GeomagneticReference", "height_km_wgs84"),
        ("GeomagneticReference", "model_date"),
        ("GeomagneticReference", "decimal_year"),
        ("AnnualRequest", "effective_year"),
        ("AnnualRequest", "analysis_datetime"),
        ("AssessRequest", "effective_year"),
        ("AssessRequest", "analysis_datetime"),
        ("AssessRequest", "built_year"),
        ("AssessRequest", "period_number"),
        ("DirectionsRequest", "bearing_degrees"),
        ("House", "facing_degrees"),
        ("House", "bearing_uncertainty_degrees"),
        ("HousePeriod", "period_number"),
        ("HousePeriod", "event_year"),
        ("MingguaRequest", "birth_date"),
        ("MingguaRequest", "effective_birth_year"),
        ("MingguaRequest", "birth_year"),
        ("MingguaRequest", "birth_hour"),
        ("MonthlyRequest", "analysis_datetime"),
        ("MonthlyRequest", "effective_year"),
        ("MonthlyRequest", "solar_month_number"),
    ],
)
@pytest.mark.parametrize("invalid", [True, False, "2026", float("nan"), float("inf")])
def test_strict_numeric_and_calendar_guards(
    model_name: str, field_name: str, invalid
) -> None:
    cls = getattr(models, model_name)
    info = cls.model_fields[field_name]
    adapter = TypeAdapter(Annotated[(info.annotation, *info.metadata)])
    with pytest.raises(ValidationError):
        adapter.validate_python(invalid)


def test_exact_fractions_and_nonexistent_dst_handling() -> None:
    info = models.House.model_fields["facing_degrees"]
    adapter = TypeAdapter(Annotated[(info.annotation, *info.metadata)])
    assert adapter.validate_python(Decimal("22.5")) == 22.5
    assert adapter.validate_python(Fraction(45, 2)) == 22.5

    p_info = models.HousePeriod.model_fields["period_number"]
    p_adapter = TypeAdapter(Annotated[(p_info.annotation, *p_info.metadata)])
    assert p_adapter.validate_python(8.0) == 8
    with pytest.raises(ValidationError):
        p_adapter.validate_python(8.5)

    with pytest.raises(ValidationError):
        MingguaRequest(
            birth_date="2026-03-08",
            birth_hour=2,
            birth_minute=30,
            birth_timezone="America/New_York",
        )


def test_analytic_5s_boundary_guard_for_year_and_month(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setenv("SE_EPHE_PATH", str(tmp_path))
    monkeypatch.setenv("FATEBRIDGE_SOLAR_TERM_MODEL", "analytic")
    res = lichun_resolution(2024, "UTC")
    assert res["ephemeris_model"] == ANALYTIC_MODEL_ID
    root = datetime.fromisoformat(res["moment"])

    y_ctx = year_context(None, root, "UTC")
    assert y_ctx["effective_year_status"] == "requires_confirmation"
    assert y_ctx["candidate_effective_years"] == [2023, 2024]
    assert y_ctx["boundary_resolution"]["operational_guard_seconds"] == 5.0

    m_ctx = solar_month_context(None, None, root + timedelta(seconds=1), "UTC")
    assert m_ctx["month_status"] == "requires_confirmation"
    assert [
        (c["effective_solar_year"], c["solar_month_number"])
        for c in m_ctx["candidate_months"]
    ] == [
        (2023, 12),
        (2024, 1),
    ]


def test_assess_allows_effective_year_and_query_at_together_and_4_layer_overlay() -> (
    None
):
    req = AssessRequest.model_validate(
        {
            "methods": ["xuankong_natal", "annual_stars", "monthly_stars", "bazhai"],
            "effective_year": 2026,
            "analysis_datetime": "2026-02-04T12:00:00+08:00",
            "house": {"facing_degrees": 150.0, "north_reference": "magnetic"},
            "xuankong": {
                "period": {
                    "basis": "expert_confirmed",
                    "period_number": 7,
                    "evidence": "Period 7 oracle",
                }
            },
            "occupants": [
                {
                    "subject_id": "a",
                    "effective_birth_year": 1990,
                    "gender": "male",
                }
            ],
            "placements": [
                {
                    "object_id": "door",
                    "purpose": "door",
                    "location_direction": "southeast",
                }
            ],
        }
    )
    out = calculate_fengshui_assessment(req)
    assert out["status"] == "complete"
    assert out["layers"]["annual_stars"]["effective_year"] == 2026
    assert "daily_stars" in out["layers"]["monthly_stars"]
    assert "hourly_stars" in out["layers"]["monthly_stars"]
    overlay = out["palace_overlay"]
    assert set(overlay) == {
        "c",
        "northwest",
        "west",
        "northeast",
        "south",
        "north",
        "southwest",
        "east",
        "southeast",
    }
    assert set(overlay["c"]) >= {
        "natal_period_star",
        "natal_mountain_star",
        "natal_facing_star",
        "annual_star",
        "monthly_star",
        "daily_star",
        "hourly_star",
    }
    assert "layout_analysis" in out
    assert "annual_remedies" not in out["layout_analysis"]


def test_ergonomic_defaults_auto_ids_and_propagation() -> None:
    # Finite float accepts integer 0 and defaults height_km_wgs84=0.0, evidence=None
    geo = GeomagneticReference(latitude=0, longitude=0, decimal_year=2026)
    assert geo.height_km_wgs84 == 0.0 and geo.evidence is None

    # House defaults north_reference='magnetic' and supports facing_mountain when facing_degrees omitted
    h_deg = House(facing_degrees=180)
    assert h_deg.north_reference == "magnetic"
    assert House(facing_degrees=180, north_reference="true").north_reference == "true"
    h_mtn = House(facing_mountain="wu")
    assert h_mtn.facing_mountain == "wu"
    with pytest.raises(ValidationError):
        House(facing_degrees=180, facing_mountain="wu")
    with pytest.raises(ValidationError):
        House(facing_mountain="wu", sitting_trigram="li")

    # Placement auto-assigns object_id in BazhaiRequest and auto-populates facing_role
    p = Placement(purpose="bed", facing_direction="east")
    assert p.facing_role == "headboard"
    with pytest.raises(ValidationError):
        Placement(purpose="bed", facing_direction="east", facing_role="fire_mouth")
    with pytest.raises(ValidationError):
        Placement(purpose="bed", location_direction="north", facing_role="headboard")
    with pytest.raises(ValidationError):
        Placement.model_validate({"purpose": "bed", "location_direction": "N"})

    bz = BazhaiRequest.model_validate(
        {
            "house": {"facing_mountain": "wu"},
            "occupants": [
                {
                    "effective_birth_year": 1990,
                    "gender": "male",
                    "birth_timezone": "Asia/Shanghai",
                }
            ],
            "placements": [
                {
                    "purpose": "bed",
                    "location_direction": "north",
                    "facing_direction": "east",
                }
            ],
        }
    )
    assert bz.occupants[0].subject_id == "occupant_1"
    assert bz.placements[0].object_id == "placement_1"

    # EnvironmentFeature defaults and JinsuoRequest auto-IDs
    js = JinsuoRequest.model_validate(
        {"features": [{"direction": "north", "classification": "sand"}]}
    )
    assert js.features[0].object_id == "feature_1"
    assert js.features[0].classification_basis == "user_confirmed"
    assert js.features[0].evidence is None

    # HousePeriod defaults
    hp1 = HousePeriod(period_number=8, analysis_timezone="Asia/Shanghai")
    assert hp1.basis == "expert_confirmed" and hp1.evidence is None
    hp2 = HousePeriod(event_year=2004)
    assert hp2.basis == "construction_completion"
    hp3 = HousePeriod(basis="confirmed_major_renovation", event_year=2024)
    assert hp3.qualifies_for_period_reset is True

    # Old timezone_name is strictly rejected on all Fengshui time inputs
    for cls in (
        MingguaRequest,
        models.Occupant,
        models.AnnualRequest,
        models.MonthlyRequest,
        AssessRequest,
        HousePeriod,
    ):
        with pytest.raises(ValidationError):
            cls.model_validate({"timezone_name": "Asia/Shanghai"})

    # XuankongRequest & AssessRequest propagation + auto-methods + layout_analysis
    xk = XuankongRequest.model_validate(
        {
            "house": {"facing_degrees": 180},
            "period": {"period_number": 8},
            "current_period_number": 9,
            "city_gate": {},
            "interpretation": {
                "external_forms": [{"direction": "south", "water_present": True}]
            },
        }
    )
    assert xk.city_gate is not None and xk.city_gate.reference_period_number == 9
    assert (
        xk.interpretation is not None
        and xk.interpretation.current_period_number == 9
        and xk.interpretation.external_forms[0].observation_basis == "user_confirmed"
    )
    xk_out = calculate_xuankong_natal(xk)
    assert (
        xk_out["layers"]["xuankong_natal"]["city_gate_analysis"]["status"] == "complete"
    )

    assess = AssessRequest.model_validate(
        {
            "house": {"facing_degrees": 255},
            "built_year": 2004,
            "analysis_datetime": "2026-04-06T12:00:00+08:00",
            "analysis_timezone": "Asia/Shanghai",
            "placements": [{"purpose": "desk", "location_direction": "north"}],
            "xuankong": {
                "city_gate": {},
                "interpretation": {},
            },
        }
    )
    assert set(assess.selected_methods) == {
        "xuankong_natal",
        "annual_stars",
        "monthly_stars",
        "bazhai",
    }
    assert assess.xuankong is not None
    assert (
        assess.xuankong.period is not None and assess.xuankong.period.event_year == 2004
    )
    assert assess.xuankong.city_gate is not None
    assert assess.xuankong.city_gate.reference_period_number == 9
    assert assess.xuankong.interpretation is not None
    assert assess.xuankong.interpretation.current_period_number == 9
    assessed = calculate_fengshui_assessment(assess)
    assert assessed["status"] == "partial"
    assert "layout_analysis" in assessed
    assert "palace_overlay" in assessed


def test_removed_switches_and_constant_ruleset_ids() -> None:
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.execution_context import ExecutionOptions
    from fatebridge.services.tool_catalog import all_catalog

    for cls, bad_kwargs in (
        (models.DirectionsRequest, {"ruleset_id": "houtian_directions_v1"}),
        (models.MingguaRequest, {"ruleset_id": "bazhai_sitting_v1"}),
        (models.Occupant, {"ruleset_id": "bazhai_sitting_v1"}),
        (models.BazhaiRequest, {"ruleset_id": "bazhai_sitting_v1"}),
        (models.JinsuoRequest, {"ruleset_id": "jinsuo_basic_fixed_v1"}),
        (models.AnnualRequest, {"ruleset_id": "annual_zibai_lichun_v1"}),
        (models.MonthlyRequest, {"ruleset_id": "monthly_zibai_jie_v1"}),
        (models.MonthlyRequest, {"include_daily_hourly": False}),
        (models.CityGateRequest, {"ruleset_id": "shen_city_gate_v1"}),
        (models.FixedLingzhengRequest, {"ruleset_id": "shen_fixed_lingzheng_v1"}),
        (
            models.XuankongInterpretationRequest,
            {"ruleset_id": "xuankong_conditioned_v1"},
        ),
        (
            models.XuankongInterpretationRequest,
            {"timeliness_ruleset_id": "wang_zhongzhou_timeliness_v1"},
        ),
        (
            models.XuankongInterpretationRequest,
            {"host_guest_ruleset_id": "shen_2011_host_guest_v1"},
        ),
        (models.XuankongRequest, {"ruleset_id": "xuankong_zhongzhou_v1"}),
        (models.House, {"division_method": "24_mountains_15deg"}),
        (AssessRequest, {"analyze_layout": True, "effective_year": 2026}),
        (
            AssessRequest,
            {"jinsuo_ruleset_id": "jinsuo_basic_fixed_v1", "effective_year": 2026},
        ),
        (
            AssessRequest,
            {"annual_ruleset_id": "annual_zibai_lichun_v1", "effective_year": 2026},
        ),
    ):
        with pytest.raises(ValidationError):
            cls.model_validate(bad_kwargs)

    # MonthlyRequest with analysis_datetime always computes daily_stars & hourly_stars;
    # daily_hourly_palaces stays omitted by default via omit_views.
    monthly_raw = calculate_monthly_stars(
        models.MonthlyRequest(analysis_datetime="2026-02-04T12:00:00+08:00")
    )
    assert "palaces" in monthly_raw["layers"]["monthly_stars"]["daily_stars"]
    assert "palaces" in monthly_raw["layers"]["monthly_stars"]["hourly_stars"]

    specs = {s.name: s for s in all_catalog() if s.family == "fengshui"}
    options = ExecutionOptions(as_of="2026-10-12T12:00:00+08:00")
    m_spec = specs["fengshui_flying_stars"]
    m_exec = execute_with_receipt(
        m_spec,
        m_spec.request_model.model_validate(
            {"scope": "monthly", "analysis_datetime": "2026-02-04T12:00:00+08:00"}
        ),
        options=options,
    )
    m_default = deliver_response(m_exec, spec=m_spec)
    assert "daily_stars" in m_default["layers"]["monthly_stars"]
    assert "palaces" not in m_default["layers"]["monthly_stars"]["daily_stars"]
    assert "palaces" not in m_default["layers"]["monthly_stars"]["hourly_stars"]
    assert "daily_hourly_palaces" in m_default["run_metadata"]["omitted_views"]

    # Assess without placements skips layout_analysis
    no_layout = calculate_fengshui_assessment(
        AssessRequest.model_validate({"effective_year": 2026})
    )
    assert "layout_analysis" not in no_layout

    # Xuankong interpretation keeps constant ruleset_id output and optional doctrine overlays
    xk_res = calculate_xuankong_natal(
        XuankongRequest.model_validate(
            {
                "house": {"facing_degrees": 180},
                "period": {"period_number": 8},
                "current_period_number": 9,
                "interpretation": {},
            }
        )
    )
    interp = xk_res["layers"]["xuankong_natal"]["interpretation"]
    assert interp["ruleset_id"] == "xuankong_conditioned_v1"
    assert interp["timeliness_ruleset_id"] == "wang_zhongzhou_timeliness_v1"
    assert "host_guest_analysis" in interp
