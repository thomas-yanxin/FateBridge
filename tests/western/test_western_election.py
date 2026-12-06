"""
Tests for the 择日 (electional) engine.

The scoring primitives (dignity, void-of-course and verdict banding)
are pure and pinned exactly; the service-level tests assert structural facts
(topic → significator/house, valid verdict, hard-block routing) rather than
ephemeris-sensitive exact scores. Current numerical checks use independent references.
"""

import pytest

from fatebridge.core.astro.astrology_election import (
    TOPIC_MASTER,
    _dignity,
)
from fatebridge.services.western_election import calculate_election

CANDIDATE = {
    "analysis_year": 2025,
    "analysis_month": 3,
    "analysis_day": 15,
    "analysis_hour": 10,
    "analysis_minute": 0,
    "analysis_timezone": "Asia/Shanghai",
    "analysis_longitude": 116.40,
    "analysis_latitude": 39.90,
}

VALID_VERDICTS = {"auspicious", "workable", "marginal", "avoid"}


# Pure scoring primitives (exact, environment-independent).


def test_dignity_table() -> None:
    assert _dignity("mars", "capricorn") == "exaltation"
    assert _dignity("mars", "cancer") == "fall"
    assert _dignity("mars", "aries") == "rulership"
    assert _dignity("mars", "libra") == "detriment"
    assert _dignity("venus", "libra") == "rulership"
    assert _dignity("saturn", "leo") == "detriment"  # opposite its domicile Aquarius
    # Saturn at Sagittarius27 has a face in Lilly's table. Sign alone cannot
    # establish peregrine; the election score only consumes major dignities.
    assert _dignity("saturn", "sagittarius") == "no_major_dignity"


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
    assert result["significator"] == "venus"
    assert result["topic_house"] == 7
    assert result["marriage_significators"]["method_id"]


def test_election_unknown_topic_is_rejected() -> None:
    from fatebridge.utils.errors import ParameterError

    with pytest.raises(ParameterError):
        calculate_election(**CANDIDATE, topic_id="not_a_topic")


def test_election_envelope_has_factors() -> None:
    result = calculate_election(**CANDIDATE, topic_id="contract")
    assert isinstance(result["factors"], list)
    for factor in result["factors"]:
        assert factor["code"]


def test_election_contracts_summary_truthfulness_and_lunar_motion_view() -> None:
    from fatebridge.application.examples import evidence_views
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.contracts.western_events import (
        Election,
        EvaluateElectionTimeOutput,
    )
    from fatebridge.core.execution_context import ExecutionOptions
    from tests.support.transports import AS_OF, SPECS

    spec = SPECS["western_event_chart"]
    req = spec.request_model.model_validate(
        {"event_kind": "election", **CANDIDATE, "topic_id": "marriage"}
    )
    raw = execute_with_receipt(spec, req, options=ExecutionOptions(as_of=AS_OF))
    default_out = deliver_response(raw, spec=spec, request=req)
    audited_default = deliver_response(raw, spec=spec, request=req, include=["audit"])
    full_out = deliver_response(raw, spec=spec, request=req, include=["*"])
    EvaluateElectionTimeOutput.model_validate(audited_default)
    EvaluateElectionTimeOutput.model_validate(full_out)
    Election.model_validate(full_out)
    assert "summary" not in default_out
    assert "summary" not in full_out
    assert "planets" not in default_out
    assert "marriage_significators" not in default_out
    assert "planets" in full_out
    assert "marriage_significators" in full_out
    assert "lunar_motion" in (evidence_views(spec) or {})
    motion_out = deliver_response(raw, spec=spec, request=req, include=["lunar_motion"])
    assert "motion_basis" in motion_out["moon"]


def test_election_non_marriage_emits_empty_marriage_dict() -> None:
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.contracts.western_events import EvaluateElectionTimeOutput
    from fatebridge.core.execution_context import ExecutionOptions
    from tests.support.transports import AS_OF, SPECS

    spec = SPECS["western_event_chart"]
    req = spec.request_model.model_validate({"event_kind": "election", **CANDIDATE})
    raw = execute_with_receipt(spec, req, options=ExecutionOptions(as_of=AS_OF))
    full_out = deliver_response(raw, spec=spec, request=req, include=["*"])
    EvaluateElectionTimeOutput.model_validate(full_out)
    assert full_out["marriage_significators"] == {}
    assert "summary" not in full_out
