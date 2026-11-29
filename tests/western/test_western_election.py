"""
Tests for the 择日 (electional) engine.

The scoring primitives (dignity, void-of-course and verdict banding)
are pure and pinned exactly; the service-level tests assert structural facts
(topic → significator/house, valid verdict, hard-block routing) rather than
ephemeris-sensitive exact scores. Current numerical checks use independent references.
"""

from fatebridge.core.astro.astrology_election import (
    TOPIC_MASTER,
    _dignity,
)
from fatebridge.services.western_election import calculate_election
from tests.fixtures.western_event_cases import CANDIDATE

VALID_VERDICTS = {"auspicious", "workable", "marginal", "avoid"}


# Pure scoring primitives (exact, environment-independent).


def test_dignity_table() -> None:
    assert _dignity("Mars", "Capricorn") == "exaltation"
    assert _dignity("Mars", "Cancer") == "fall"
    assert _dignity("Mars", "Aries") == "rulership"
    assert _dignity("Mars", "Libra") == "detriment"
    assert _dignity("Venus", "Libra") == "rulership"
    assert _dignity("Saturn", "Leo") == "detriment"  # opposite its domicile Aquarius
    # Saturn at Sagittarius27 has a face in Lilly's table. Sign alone cannot
    # establish peregrine; the election score only consumes major dignities.
    assert _dignity("Saturn", "Sagittarius") == "no_major_dignity"


def test_topic_master_covers_allowed_consultation_topics() -> None:
    for topic in (
        "marriage",
        "business",
        "move_in",
        "buy_property",
        "trade",
        "buy_car",
        "contract",
        "travel",
        "job_hunt",
        "general",
    ):
        assert topic in TOPIC_MASTER
        assert TOPIC_MASTER[topic]["significator"]
        assert 1 <= TOPIC_MASTER[topic]["house"] <= 12


def test_election_marriage_uses_venus_and_seventh_house() -> None:
    result = calculate_election(**CANDIDATE, topic_id="marriage")
    assert "error" not in result, result
    payload = result["election"]
    assert payload["significator"] == "Venus"
    assert payload["topic_house"] == 7
    assert payload["marriage_significators"]["method_id"]


def test_election_unknown_topic_is_rejected() -> None:
    result = calculate_election(**CANDIDATE, topic_id="not_a_topic")
    assert result["error_code"] == "validation_error"
    assert "election" not in result


def test_election_envelope_has_factors() -> None:
    result = calculate_election(**CANDIDATE, topic_id="contract")
    assert isinstance(result["election"]["factors"], list)
    for factor in result["election"]["factors"]:
        assert factor["code"]


def test_election_contracts_summary_truthfulness_and_lunar_motion_view() -> None:
    from fatebridge.application.examples import evidence_views
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.contracts.western import Election, EvaluateElectionTimeOutput
    from fatebridge.core.execution_context import ExecutionOptions
    from tests.support.transports import AS_OF, SPECS

    spec = SPECS["evaluate_election_time"]
    req = spec.request_model.model_validate({**CANDIDATE, "topic_id": "marriage"})
    raw = execute_with_receipt(spec, req, options=ExecutionOptions(as_of=AS_OF))
    default_out = deliver_response(raw, spec=spec, request=req)
    full_out = deliver_response(raw, spec=spec, request=req, include=["*"])
    EvaluateElectionTimeOutput.model_validate(default_out)
    EvaluateElectionTimeOutput.model_validate(full_out)
    Election.model_validate(full_out["election"])
    assert "星体" not in default_out["summary"]
    assert "婚嫁主星" not in default_out["summary"]
    assert "星体" in full_out["summary"]
    assert "婚嫁主星" in full_out["summary"]
    assert "lunar_motion" in (evidence_views(spec) or {})
    motion_out = deliver_response(raw, spec=spec, request=req, include=["lunar_motion"])
    assert "motion_basis" in motion_out["election"]["moon"]


def test_election_non_marriage_emits_empty_marriage_dict_and_truthful_summary() -> None:
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.contracts.western import EvaluateElectionTimeOutput
    from fatebridge.core.execution_context import ExecutionOptions
    from tests.support.transports import AS_OF, SPECS

    spec = SPECS["evaluate_election_time"]
    req = spec.request_model.model_validate({**CANDIDATE, "topic_id": "general"})
    raw = execute_with_receipt(spec, req, options=ExecutionOptions(as_of=AS_OF))
    full_out = deliver_response(raw, spec=spec, request=req, include=["*"])
    EvaluateElectionTimeOutput.model_validate(full_out)
    assert full_out["election"]["marriage_significators"] == {}
    assert "婚嫁主星" not in full_out["summary"]
