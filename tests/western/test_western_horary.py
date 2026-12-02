"""
Tests for the 卜卦 (horary) evidence engine.

Synthetic states exercise aspect phase and lunar contacts. Service tests cover
significator assignment, source conditions and the snapshot.
"""

from fractions import Fraction

import pytest

from fatebridge.core.astro.astrology_horary import (
    CATEGORY_LABELS_ZH,
    HOUSE_BY_CATEGORY,
    _applying_aspect,
    _moon_void_of_course,
)
from fatebridge.core.astro.astrology_tables import RULER_BY_SIGN
from fatebridge.core.astro.horary_motion import solve_lunar_contacts
from fatebridge.services.western_horary import calculate_horary
from tests.support.transports import AS_OF, SPECS, business

QUESTION = dict(
    analysis_year=2024,
    analysis_month=6,
    analysis_day=1,
    analysis_hour=14,
    analysis_minute=30,
    analysis_timezone="Asia/Shanghai",
    analysis_longitude=116.4,
    analysis_latitude=39.9,
)


def _sampled_motion(moon: dict, others: list[dict]) -> dict:
    states = {"moon": moon}
    states.update((row.get("id", f"target_{i}"), row) for i, row in enumerate(others))

    def sample(planet: str, at: float) -> dict:
        row = states[planet]
        return {
            "longitude": float(
                Fraction(row["longitude"])
                + Fraction(row["longitude_speed"]) * Fraction(at)
            ),
            "speed": row["longitude_speed"],
        }

    return solve_lunar_contacts(
        0.0, sample, bodies=tuple(p for p in states if p != "moon")
    )


def _state(planet: str, longitude: float, speed: float) -> dict:
    """Synthetic significator state for the pure geometry tests."""
    return {
        "id": planet,
        "label_zh": planet,
        "sign": "aries",
        "sign_zh": "白羊",
        "longitude": longitude % 360.0,
        "longitude_speed": speed,
        "dignities": [],
    }


def test_applying_aspect_detects_applying_conjunction() -> None:
    moon = _state("moon", 8.0, 13.0)
    sun = _state("sun", 12.0, 1.0)
    aspect = _applying_aspect(moon, sun)
    assert aspect is not None
    assert aspect["aspect"] == "conjunction"
    assert aspect["applying"] is True


def test_applying_aspect_detects_separating() -> None:
    moon = _state("moon", 16.0, 13.0)
    sun = _state("sun", 12.0, 1.0)
    aspect = _applying_aspect(moon, sun)
    assert aspect is not None
    assert aspect["aspect"] == "conjunction"
    assert aspect["applying"] is False


def test_applying_aspect_returns_none_outside_orb() -> None:
    a = _state("saturn", 0.0, 0.1)
    b = _state("mars", 47.0, 0.5)
    assert _applying_aspect(a, b) is None


def test_moon_void_of_course_true_when_no_applying_aspect_before_sign_exit() -> None:
    moon = _state("moon", 29.0, 13.0)
    others = [_state("saturn", 200.0, 0.1), _state("jupiter", 250.0, 0.2)]
    result = _moon_void_of_course(
        moon, others, physical_motion=_sampled_motion(moon, others)
    )
    assert result["void_of_course"] is True
    assert result["next_aspect"] is None


def test_moon_void_of_course_false_with_imminent_aspect() -> None:
    moon = _state("moon", 5.0, 13.0)
    others = [_state("mars", 9.0, 0.5)]
    result = _moon_void_of_course(
        moon, others, physical_motion=_sampled_motion(moon, others)
    )
    assert result["void_of_course"] is False
    assert result["next_aspect"]["other"] == "mars"


def test_house_by_category_covers_allowed_consultation_topics() -> None:
    for topic in (
        "general",
        "wealth",
        "family",
        "property",
        "marriage",
        "lawsuit",
        "theft",
        "travel",
        "career",
        "hope",
        "enemy",
    ):
        assert topic in HOUSE_BY_CATEGORY
        assert topic in CATEGORY_LABELS_ZH


def test_horary_querent_is_ascendant_ruler_and_quesited_house_matches_topic() -> None:
    result = calculate_horary(**QUESTION, category="marriage")
    assert "error" not in result, result
    asc_sign = result["ascendant"]["sign"]
    assert result["significators"]["querent"]["id"] == RULER_BY_SIGN[asc_sign]
    assert result["quesited_house"] == HOUSE_BY_CATEGORY["marriage"] == 7
    # QUESTION has Mars & Venus changing signs before direct contact and 19 intervening hits.
    assert result["perfection"]["status"] == "post_ingress_contact_unverified"
    assert "perfected" not in result["perfection"]
    assert result["rule_profile"]["contact_status"] == "post_ingress_contact_unverified"
    assert result["perfection"]["before_ingress"] is False
    assert result["perfection"]["intervening_contacts_count"] == 19
    assert result["perfection"]["sequence_conditions_unverified"] is True

    explicit_house = calculate_horary(**QUESTION, quesited_house=7)
    assert explicit_house["quesited_house"] == 7
    assert (
        explicit_house["significators"]["quesited"]["id"]
        == result["significators"]["quesited"]["id"]
    )
    with pytest.raises(Exception):
        calculate_horary(**QUESTION, category="marriage", quesited_house=7)
    assert result["fortitudes"]["row_catalog"]
    assert "include_inactive_rows" not in result["fortitudes"]
    catalog_codes = set(result["fortitudes"]["row_catalog"])
    for planet_payload in result["fortitudes"]["planets"].values():
        assert "inactive_row_codes" in planet_payload
        active_codes = {row["code"] for row in planet_payload["rows"]}
        inactive_codes = set(planet_payload["inactive_row_codes"])
        assert all(
            row["status"] in {"satisfied", "unknown"} for row in planet_payload["rows"]
        )
        assert not (active_codes & inactive_codes)
        assert active_codes | inactive_codes == catalog_codes


def test_horary_rejects_removed_include_inactive_fortitude_rows() -> None:
    from pydantic import ValidationError

    from fatebridge.core.requests.western_events import AstroHoraryRequest

    with pytest.raises(ValidationError):
        AstroHoraryRequest(**QUESTION, include_inactive_fortitude_rows=True)  # type: ignore[call-arg]


def test_horary_unknown_category_is_rejected() -> None:
    from fatebridge.utils.errors import ParameterError

    with pytest.raises(ParameterError):
        calculate_horary(**QUESTION, category="not_a_topic")


def test_horary_envelope_has_moon_block() -> None:
    result = calculate_horary(**QUESTION, category="career")
    assert "void_of_course" in result["moon"]
    assert result["analysis_context"]["house_system"]
    assert "verdict" not in result and "reasoning" not in result


def test_horary_saturn_station_identity_and_event_order_reach_three_surfaces(
    surface_calls,
):
    # JPL Horizons target 6 (system barycenter), IAU2006/2000A true ecliptic.
    reference_tt = 2459875.672683134
    fields = [
        "perfection.event_history",
        "perfection.lilly_conditions.event_paths",
    ]
    response, protocol, code, cli = surface_calls(
        SPECS["horary_chart"],
        {
            "analysis_year": 2022,
            "analysis_month": 10,
            "analysis_day": 30,
            "analysis_hour": 12,
            "analysis_timezone": "UTC",
            "analysis_longitude": 0,
            "analysis_latitude": 40,
            "category": "marriage",
        },
        projection={
            "fields": fields,
        },
        rest_as_of=AS_OF,
    )
    assert response.status_code == 200, response.text
    assert not protocol.is_error and code == 0
    result = response.json()
    assert business(result) == business(protocol.structured_content) == business(cli)
    perfection = result["perfection"]
    history = perfection["event_history"]
    assert history["status"] == "computed"
    assert "saturn" in history["ephemeris_reference_points"]["system_barycenters"]
    station = next(
        event
        for event in history["events"]
        if event["kind"] == "station" and event["bodies"] == ["saturn"]
    )
    assert station["epoch_relation"] == "past" and station["direction"] == 1
    assert abs(station["julian_day_tt"] - reference_tt) * 86400 <= 120
    times = [event["julian_day_tt"] for event in history["events"]]
    assert times == sorted(times)
    direct = next(
        path
        for path in perfection["lilly_conditions"]["event_paths"]["paths"]
        if path["mode"] == "direct"
    )
    eligible = [
        event
        for event in history["events"]
        if event["kind"] == "contact"
        and event["epoch_relation"] == "future"
        and event["topology"] == "crossing"
        and set(event["bodies"]) == set(direct["actors"])
    ]
    assert direct["future_contact"] == min(
        eligible, key=lambda event: event["root_bracket_tt"][0]
    )


def test_horary_contract_models_and_chart_almuten_view() -> None:
    from fatebridge.application.examples import evidence_views
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.contracts.western_events import Horary, HoraryChartOutput
    from fatebridge.core.execution_context import ExecutionOptions

    spec = SPECS["horary_chart"]
    req = spec.request_model.model_validate({**QUESTION, "category": "marriage"})
    raw = execute_with_receipt(spec, req, options=ExecutionOptions(as_of=AS_OF))
    audited_default = deliver_response(raw, spec=spec, request=req, include=["audit"])
    full_out = deliver_response(raw, spec=spec, request=req, include=["*"])
    HoraryChartOutput.model_validate(audited_default)
    HoraryChartOutput.model_validate(full_out)
    Horary.model_validate(full_out)
    assert "chart_almuten" in (evidence_views(spec) or {})
    almuten_view = deliver_response(
        raw, spec=spec, request=req, include=["chart_almuten"]
    )
    assert "chart_almuten" in almuten_view
    assert "ephemeris_source_identity" not in almuten_view
    assert "ephemeris_source_identity" in audited_default


def test_horary_antiscia_canonical_keys_and_inapplicable_empty_dicts() -> None:
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.contracts.western_events import HoraryChartOutput
    from fatebridge.core.execution_context import ExecutionOptions
    from tests.fixtures.surface_payloads import J2000_UNRESOLVED_ASC_SITE

    spec = SPECS["horary_chart"]
    opts = ExecutionOptions(as_of=AS_OF)

    # 1. Antiscia contacts use canonical source/target/aspect/orb keys.
    req_std = spec.request_model.model_validate({**QUESTION, "category": "marriage"})
    raw_std = execute_with_receipt(spec, req_std, options=opts)
    full_std = deliver_response(raw_std, spec=spec, request=req_std, include=["*"])
    HoraryChartOutput.model_validate(full_std)
    antiscia = full_std["antiscia_contacts"]
    assert antiscia
    for row in antiscia:
        assert set(row.keys()) == {"source", "target", "aspect", "orb"}
        assert row["aspect"] in {"antiscia", "contra_antiscia"}

    # 2. Absent lunar contacts in p126_127_dwelling emit {} rather than None.
    req_gen = spec.request_model.model_validate(
        {
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "analysis_hour": 10,
            "analysis_minute": 0,
            "analysis_timezone": "+08:00",
            "analysis_longitude": 116.4074,
            "analysis_latitude": 39.9042,
            "category": "general",
        }
    )
    raw_gen = execute_with_receipt(spec, req_gen, options=opts)
    full_gen = deliver_response(raw_gen, spec=spec, request=req_gen, include=["*"])
    HoraryChartOutput.model_validate(full_gen)
    dwelling = full_gen["perfection"]["lilly_conditions"]["p126_127_dwelling"]
    assert dwelling["prior_lunar_contact"] == {}
    assert dwelling["next_lunar_contact"] == {}

    # 3. Polar unresolved ascendant emits {} for unresolvable dict containers.
    req_polar = spec.request_model.model_validate(
        {
            "analysis_year": 2000,
            "analysis_month": 1,
            "analysis_day": 1,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "UTC",
            "analysis_longitude": J2000_UNRESOLVED_ASC_SITE["birth_longitude"],
            "analysis_latitude": J2000_UNRESOLVED_ASC_SITE["birth_latitude"],
            "category": "general",
            "house_system": "whole_sign",
        }
    )
    raw_polar = execute_with_receipt(spec, req_polar, options=opts)
    full_polar = deliver_response(
        raw_polar, spec=spec, request=req_polar, include=["*"]
    )
    HoraryChartOutput.model_validate(full_polar)
    assert full_polar["perfection"]["status"] == "underdetermined_reference_geometry"
    assert full_polar["significators"]["querent"] == {}
    assert full_polar["significators"]["quesited"] == {}
    assert full_polar["significators"]["directed_sign_relationship"] == {}
    assert full_polar["perfection"]["lilly_conditions"] == {}
    assert full_polar["ascendant"]["longitude"] is None


def test_horary_polar_default_omits_backend_convention_and_view_restores_it() -> None:
    import json

    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.execution_context import ExecutionOptions
    from tests.fixtures.surface_payloads import J2000_UNRESOLVED_ASC_SITE

    spec = SPECS["horary_chart"]
    opts = ExecutionOptions(as_of=AS_OF)

    for category, house_system in (
        ("general", "whole_sign"),
        ("general", "regiomontanus"),
        ("marriage", "whole_sign"),
    ):
        req = spec.request_model.model_validate(
            {
                "analysis_year": 2000,
                "analysis_month": 1,
                "analysis_day": 1,
                "analysis_hour": 12,
                "analysis_minute": 0,
                "analysis_timezone": "UTC",
                "analysis_longitude": J2000_UNRESOLVED_ASC_SITE["birth_longitude"],
                "analysis_latitude": J2000_UNRESOLVED_ASC_SITE["birth_latitude"],
                "category": category,
                "house_system": house_system,
            }
        )
        raw = execute_with_receipt(spec, req, options=opts)
        default_out = deliver_response(raw, spec=spec, request=req)
        size = len(
            json.dumps(default_out, ensure_ascii=False, separators=(",", ":")).encode(
                "utf-8"
            )
        )
        assert (
            size <= 10240
        ), f"{category}/{house_system} polar default size {size} > 10240"
        assert "backend_convention" not in default_out
        omitted_views = default_out["run_metadata"].get("omitted_views") or []
        assert "backend_convention" in omitted_views

        restored = deliver_response(
            raw, spec=spec, request=req, include=["backend_convention"]
        )
        assert "backend_convention" in restored
        assert "perfection" in restored["backend_convention"]
        restored_omitted_views = restored["run_metadata"].get("omitted_views") or []
        assert "backend_convention" not in restored_omitted_views
