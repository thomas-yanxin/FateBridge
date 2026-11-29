"""
Tests for the 卜卦 (horary) evidence engine.

Synthetic states exercise aspect phase and lunar contacts. Service tests cover
significator assignment, source conditions and the snapshot.
"""

from fatebridge.core.astro.astrology_horary import (
    CATEGORY_LABELS_ZH,
    HOUSE_BY_CATEGORY,
    _applying_aspect,
    _moon_void_of_course,
)
from fatebridge.core.astro.astrology_tables import RULER_BY_SIGN
from fatebridge.services.western_horary import calculate_horary
from tests.fixtures.western_event_cases import QUESTION
from tests.support.lunar_sampler import sampled_motion
from tests.support.transports import AS_OF, SPECS, business


def _state(planet: str, longitude: float, speed: float) -> dict:
    """Synthetic significator state for the pure geometry tests."""
    return {
        "planet": planet,
        "planet_label": planet,
        "sign": "Aries",
        "sign_label": "白羊",
        "longitude": longitude % 360.0,
        "speed": speed,
        "dignities": [],
    }


def test_applying_aspect_detects_applying_conjunction() -> None:
    moon = _state("Moon", 8.0, 13.0)
    sun = _state("Sun", 12.0, 1.0)
    aspect = _applying_aspect(moon, sun)
    assert aspect is not None
    assert aspect["aspect"] == "conjunction"
    assert aspect["applying"] is True


def test_applying_aspect_detects_separating() -> None:
    moon = _state("Moon", 16.0, 13.0)
    sun = _state("Sun", 12.0, 1.0)
    aspect = _applying_aspect(moon, sun)
    assert aspect is not None
    assert aspect["aspect"] == "conjunction"
    assert aspect["applying"] is False


def test_applying_aspect_returns_none_outside_orb() -> None:
    a = _state("Saturn", 0.0, 0.1)
    b = _state("Mars", 47.0, 0.5)
    assert _applying_aspect(a, b) is None


def test_moon_void_of_course_true_when_no_applying_aspect_before_sign_exit() -> None:
    moon = _state("Moon", 29.0, 13.0)
    others = [_state("Saturn", 200.0, 0.1), _state("Jupiter", 250.0, 0.2)]
    result = _moon_void_of_course(
        moon, others, physical_motion=sampled_motion(moon, others)
    )
    assert result["void_of_course"] is True
    assert result["next_aspect"] is None


def test_moon_void_of_course_false_with_imminent_aspect() -> None:
    moon = _state("Moon", 5.0, 13.0)
    others = [_state("Mars", 9.0, 0.5)]
    result = _moon_void_of_course(
        moon, others, physical_motion=sampled_motion(moon, others)
    )
    assert result["void_of_course"] is False
    assert result["next_aspect"]["other"] == "Mars"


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
    payload = result["horary_chart"]
    asc_sign = payload["ascendant"]["sign"]
    assert payload["significators"]["querent"]["planet"] == RULER_BY_SIGN[asc_sign]
    assert payload["quesited_house"] == HOUSE_BY_CATEGORY["marriage"] == 7
    # QUESTION has Mars & Venus changing signs before direct contact and 19 intervening hits.
    assert payload["perfection"]["status"] == "post_ingress_contact_unverified"
    assert payload["perfection"]["perfected"] is False
    assert payload["perfection"]["before_ingress"] is False
    assert payload["perfection"]["intervening_contacts_count"] == 19
    assert payload["perfection"]["sequence_conditions_unverified"] is True
    assert payload["fortitudes"]["row_catalog"]
    assert payload["fortitudes"]["include_inactive_rows"] is False


def test_horary_unknown_category_is_rejected() -> None:
    result = calculate_horary(**QUESTION, category="not_a_topic")
    assert result["error_code"] == "validation_error"
    assert "horary_chart" not in result


def test_horary_envelope_has_moon_block() -> None:
    result = calculate_horary(**QUESTION, category="career")
    assert "void_of_course" in result["horary_chart"]["moon"]
    assert result["analysis_context"]["house_system"]
    assert (
        "verdict" not in result["horary_chart"]
        and "reasoning" not in result["horary_chart"]
    )


def test_horary_saturn_station_identity_and_event_order_reach_three_surfaces(
    surface_calls,
):
    # JPL Horizons target 6 (system barycenter), IAU2006/2000A true ecliptic.
    reference_tt = 2459875.672683134
    fields = [
        "horary_chart.perfection.event_history",
        "horary_chart.perfection.lilly_conditions.event_paths",
    ]
    response, protocol, code, cli = surface_calls(
        SPECS["horary_chart"],
        {
            "question_year": 2022,
            "question_month": 10,
            "question_day": 30,
            "question_hour": 12,
            "timezone_name": "UTC",
            "longitude": 0,
            "latitude": 40,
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
    perfection = result["horary_chart"]["perfection"]
    history = perfection["event_history"]
    assert history["status"] == "computed"
    assert "Saturn" in history["ephemeris_reference_points"]["system_barycenters"]
    station = next(
        event
        for event in history["events"]
        if event["kind"] == "station" and event["bodies"] == ["Saturn"]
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
    from fatebridge.core.contracts.western import Horary, HoraryChartOutput
    from fatebridge.core.execution_context import ExecutionOptions

    spec = SPECS["horary_chart"]
    req = spec.request_model.model_validate({**QUESTION, "category": "marriage"})
    raw = execute_with_receipt(spec, req, options=ExecutionOptions(as_of=AS_OF))
    default_out = deliver_response(raw, spec=spec, request=req)
    full_out = deliver_response(raw, spec=spec, request=req, include=["*"])
    HoraryChartOutput.model_validate(default_out)
    HoraryChartOutput.model_validate(full_out)
    Horary.model_validate(full_out["horary_chart"])
    assert "chart_almuten" in (evidence_views(spec) or {})
    almuten_view = deliver_response(
        raw, spec=spec, request=req, include=["chart_almuten"]
    )
    assert "chart_almuten" in almuten_view["horary_chart"]
    assert "ephemeris_source_identity" in almuten_view["horary_chart"]


def test_horary_antiscia_canonical_keys_and_inapplicable_empty_dicts() -> None:
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.contracts.western import HoraryChartOutput
    from fatebridge.core.execution_context import ExecutionOptions
    from tests.fixtures.surface_payloads import J2000_UNRESOLVED_ASC_SITE

    spec = SPECS["horary_chart"]
    opts = ExecutionOptions(as_of=AS_OF)

    # 1. Antiscia contacts use canonical source/target/aspect/orb keys.
    req_std = spec.request_model.model_validate({**QUESTION, "category": "marriage"})
    raw_std = execute_with_receipt(spec, req_std, options=opts)
    full_std = deliver_response(raw_std, spec=spec, request=req_std, include=["*"])
    HoraryChartOutput.model_validate(full_std)
    antiscia = full_std["horary_chart"]["antiscia_contacts"]
    assert antiscia
    for row in antiscia:
        assert set(row.keys()) == {"source", "target", "aspect", "orb"}
        assert row["aspect"] in {"antiscia", "contra_antiscia"}

    # 2. Absent lunar contacts in p126_127_dwelling emit {} rather than None.
    req_gen = spec.request_model.model_validate(
        {
            "question_year": 2026,
            "question_month": 6,
            "question_day": 15,
            "question_hour": 10,
            "question_minute": 0,
            "timezone_name": "+08:00",
            "longitude": 116.4074,
            "latitude": 39.9042,
            "category": "general",
        }
    )
    raw_gen = execute_with_receipt(spec, req_gen, options=opts)
    full_gen = deliver_response(raw_gen, spec=spec, request=req_gen, include=["*"])
    HoraryChartOutput.model_validate(full_gen)
    dwelling = full_gen["horary_chart"]["perfection"]["lilly_conditions"][
        "p126_127_dwelling"
    ]
    assert dwelling["prior_lunar_contact"] == {}
    assert dwelling["next_lunar_contact"] == {}

    # 3. Polar unresolved ascendant emits {} for unresolvable dict containers.
    req_polar = spec.request_model.model_validate(
        {
            "question_year": 2000,
            "question_month": 1,
            "question_day": 1,
            "question_hour": 12,
            "question_minute": 0,
            "timezone_name": "UTC",
            "longitude": J2000_UNRESOLVED_ASC_SITE["birth_longitude"],
            "latitude": J2000_UNRESOLVED_ASC_SITE["birth_latitude"],
            "category": "general",
            "house_system": "W",
        }
    )
    raw_polar = execute_with_receipt(spec, req_polar, options=opts)
    full_polar = deliver_response(
        raw_polar, spec=spec, request=req_polar, include=["*"]
    )
    HoraryChartOutput.model_validate(full_polar)
    polar_hc = full_polar["horary_chart"]
    assert polar_hc["perfection"]["status"] == "underdetermined_reference_geometry"
    assert polar_hc["significators"]["querent"] == {}
    assert polar_hc["significators"]["quesited"] == {}
    assert polar_hc["significators"]["directed_sign_relationship"] == {}
    assert polar_hc["perfection"]["lilly_conditions"] == {}
    assert polar_hc["ascendant"]["longitude"] is None


def test_horary_polar_default_omits_backend_convention_and_view_restores_it() -> None:
    import json

    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.execution_context import ExecutionOptions
    from tests.fixtures.surface_payloads import J2000_UNRESOLVED_ASC_SITE

    spec = SPECS["horary_chart"]
    opts = ExecutionOptions(as_of=AS_OF)

    for category, house_system in (
        ("general", "W"),
        ("general", "R"),
        ("marriage", "W"),
    ):
        req = spec.request_model.model_validate(
            {
                "question_year": 2000,
                "question_month": 1,
                "question_day": 1,
                "question_hour": 12,
                "question_minute": 0,
                "timezone_name": "UTC",
                "longitude": J2000_UNRESOLVED_ASC_SITE["birth_longitude"],
                "latitude": J2000_UNRESOLVED_ASC_SITE["birth_latitude"],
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
        assert "backend_convention" not in default_out["horary_chart"]
        omitted = default_out["run_metadata"].get("omitted_fields") or []
        assert "horary_chart.backend_convention" in omitted

        restored = deliver_response(
            raw, spec=spec, request=req, include=["backend_convention"]
        )
        assert "backend_convention" in restored["horary_chart"]
        assert "perfection" in restored["horary_chart"]["backend_convention"]
        restored_omitted = restored["run_metadata"].get("omitted_fields") or []
        assert "horary_chart.backend_convention" not in restored_omitted
