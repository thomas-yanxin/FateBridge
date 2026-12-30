"""Lilly event-sequence conditions, distinct from complete house judgement.

P126's principal/principal prior separation and carrier/source prior separation
are two different facts. Reception receipts preserve the actual guest longitude
at each event; the radical chart's sect is held fixed and disclosed.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol

from fatebridge.core.astro.lilly import KINDS, reception
from fatebridge.core.classical_western import LIGHT_WEIGHT_ORDER
from fatebridge.core.planetary_event_order import (
    EventBodies,
    PlanetaryEventRecord,
    event_involves,
    ordered_contact,
)


class _UnresolvedInterval(EventBodies):
    interval_tt: list[float]


class AspectPhaseEvaluator(Protocol):
    def __call__(
        self, first_state: dict[str, Any], second_state: dict[str, Any], /
    ) -> dict[str, Any] | None: ...


def _condition(
    code: str, passed: bool | None, pages: list[int], detail: str
) -> dict[str, Any]:
    return dict(
        code=code,
        passed=passed,
        source_pages=pages,
        detail=detail,
        status=(
            "unverified"
            if passed is None
            else "satisfied" if passed else "not_satisfied"
        ),
    )


def _reception_receipt(
    receiver: str,
    guest: str,
    event: PlanetaryEventRecord,
    sect: str | None,
    allowed: tuple[str, ...] = KINDS,
) -> dict[str, Any]:
    central = reception(
        receiver, guest, event["states"][guest]["longitude"], sect, allowed=allowed
    )
    endpoints = [
        reception(receiver, guest, s["longitude"], sect, allowed=allowed)
        for s in event["state_brackets"][guest]
    ]
    uncertain = any(
        any(r[k] != central[k] for k in ("receives", "dignities", "unknown_dignities"))
        for r in endpoints
    )
    if any(r["receives"] != central["receives"] for r in endpoints):
        central = {**central, "receives": None}
    return {
        "julian_day_tt": event["julian_day_tt"],
        "root_bracket_tt": event["root_bracket_tt"],
        "chart_sect": sect,
        "reception": central,
        "endpoint_receptions": endpoints,
        "boundary_uncertainty": uncertain,
    }


def _build_path_record(
    mode: str,
    actors: list[str],
    conditions: list[dict[str, Any]],
    event_receipts: list[dict[str, Any]],
    **facts: Any,
) -> dict[str, Any]:
    values = [c["passed"] for c in conditions]
    accepted = False if False in values else None if None in values else True
    return {
        "mode": mode,
        "actors": actors,
        "conditions": conditions,
        "sequence_conditions_satisfied": accepted,
        "status": (
            "sequence_condition_not_met"
            if accepted is False
            else (
                "sequence_conditions_unverified"
                if accepted is None
                else "nominal_source_sequence_satisfied"
            )
        ),
        "event_receptions": event_receipts,
        "full_path_accepted": False,
        **facts,
    }


def _detect_direct_obstructions(
    *,
    events: list[PlanetaryEventRecord],
    unresolved_intervals: Sequence[_UnresolvedInterval],
    transitions: list[PlanetaryEventRecord],
    intervention: list[PlanetaryEventRecord],
    direct: dict[str, Any] | None,
    future: PlanetaryEventRecord | None,
    querent: str,
    quesited: str,
    states: dict[str, dict[str, Any]],
    velocities: list[Any],
    question_jd_tt: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    refranations: list[dict[str, Any]] = []
    prohibitions: list[dict[str, Any]] = []
    frustrations: list[dict[str, Any]] = []
    if not (
        direct
        and direct["phase"] == "applying"
        and all(v is not None and v != 0 for v in velocities)
        and (abs(velocities[0]) != abs(velocities[1]) or velocities[0] != velocities[1])
    ):
        return refranations, prohibitions, frustrations

    applicant, recipient = sorted(
        (querent, quesited),
        key=lambda p: (
            abs(states[p]["longitude_speed"]),
            LIGHT_WEIGHT_ORDER.index(p),
        ),
        reverse=True,
    )
    applicant_speed = states[applicant]["longitude_speed"]
    for event in transitions:
        if (
            event["kind"] == "station"
            and event["bodies"] == [applicant]
            and event["direction"] * applicant_speed < 0
        ):
            recipient_reversal_may_precede = any(
                e["kind"] == "station"
                and e["bodies"] == [recipient]
                and e["epoch_relation"] in {"future", "question_boundary"}
                and e["root_bracket_tt"][0] <= event["root_bracket_tt"][1]
                for e in events
            )
            principal_contact_may_precede = any(
                e["kind"] == "contact"
                and event_involves(e, querent, quesited)
                and e["epoch_relation"] in {"future", "question_boundary"}
                and e["root_bracket_tt"][0] <= event["root_bracket_tt"][1]
                for e in events
            ) or any(
                event_involves(interval, querent, quesited)
                and interval["interval_tt"][1] >= question_jd_tt
                and interval["interval_tt"][0] <= event["root_bracket_tt"][1]
                for interval in unresolved_intervals
            )
            if not recipient_reversal_may_precede and not principal_contact_may_precede:
                refranations.append(
                    {
                        "applicant": applicant,
                        "recipient": recipient,
                        "station": event,
                        "source_pages": [111],
                        "scope": "Applicant reverses direction before first principal contact in this window; recipient has no observed reversal before it. Not an assertion about all later contacts.",
                    }
                )
    if future is not None:
        for third in LIGHT_WEIGHT_ORDER:
            speed = states[third]["longitude_speed"]
            if (
                third in {querent, quesited}
                or speed is None
                or abs(speed) <= abs(applicant_speed)
            ):
                continue
            for a in intervention:
                if not event_involves(a, third, applicant):
                    continue
                for b in intervention:
                    if (
                        event_involves(b, third, recipient)
                        and a["root_bracket_tt"][1] < b["root_bracket_tt"][0]
                        and b["root_bracket_tt"][1] < future["root_bracket_tt"][0]
                        and all(
                            e["states"][p]["speed"] != 0
                            for e in (a, b)
                            for p in e["bodies"]
                        )
                        and abs(a["states"][third]["speed"])
                        > abs(a["states"][applicant]["speed"])
                        and abs(b["states"][third]["speed"])
                        > abs(b["states"][recipient]["speed"])
                    ):
                        prohibitions.append(
                            {
                                "interposer": third,
                                "applicant": applicant,
                                "recipient": recipient,
                                "first_contact": a,
                                "second_contact": b,
                                "source_pages": [110, 111],
                            }
                        )
        for c_evt in intervention:
            if (
                event_involves(c_evt, recipient)
                and not event_involves(c_evt, applicant)
                and c_evt["root_bracket_tt"][1] < future["root_bracket_tt"][0]
            ):
                third_body = next(b for b in c_evt["bodies"] if b != recipient)
                frustrations.append(
                    {
                        "applicant": applicant,
                        "recipient": recipient,
                        "intervening_planet": third_body,
                        "intervening_contact": c_evt,
                        "principal_contact": future,
                        "source_pages": [111, 112],
                    }
                )
                break
    return refranations, prohibitions, frustrations


def _build_direct_path(
    *,
    querent: str,
    quesited: str,
    sect: str | None,
    direct: dict[str, Any] | None,
    prior: PlanetaryEventRecord | None,
    future: PlanetaryEventRecord | None,
    future_order: bool | None,
    transitions: list[PlanetaryEventRecord],
    intervention: list[PlanetaryEventRecord],
    has_refranation: bool,
    has_prohibition: bool,
) -> dict[str, Any]:
    return _build_path_record(
        "direct",
        [querent, quesited],
        [
            _condition(
                "nominal_application_at_question",
                None if direct is None else direct["phase"] == "applying",
                [125],
                "Question geometry remains separate from actual future roots",
            ),
            _condition(
                "first_future_principal_contact_in_window",
                future_order,
                [125],
                "No event in a finite window is unknown, not proof that perfection can never occur",
            ),
            _condition(
                "same_aspect_at_nominal_application_and_future_contact",
                (
                    None
                    if direct is None or future is None
                    else direct["aspect"] == future["aspect"]
                ),
                [125],
                "A later different ray is not completion of the current application",
            ),
            _condition(
                "no_selected_refranation_pattern",
                False if has_refranation else None,
                [111, 125],
                "Positive reversal evidence can refute this route; absence does not certify all source variants",
            ),
            _condition(
                "no_selected_prohibition_pattern",
                False if has_prohibition else None,
                [110, 111, 125],
                "Selected p111 pattern only; other intervening events are exposed, not silently classified as prohibition",
            ),
        ],
        (
            [
                _reception_receipt(a, b, future, sect)
                for a, b in ((querent, quesited), (quesited, querent))
            ]
            if future
            else []
        ),
        prior_principal_contact=prior,
        future_contact=future,
        transitions=transitions,
        intervening_contacts=intervention,
    )


def _evaluate_translation_paths(
    *,
    events: list[PlanetaryEventRecord],
    unresolved_intervals: Sequence[EventBodies],
    querent: str,
    quesited: str,
    sect: str | None,
    states: dict[str, dict[str, Any]],
    velocities: list[Any],
    phase: AspectPhaseEvaluator,
    direct: dict[str, Any] | None,
    prior: PlanetaryEventRecord | None,
    prior_order: bool | None,
) -> list[dict[str, Any]]:
    paths: list[dict[str, Any]] = []
    for carrier in LIGHT_WEIGHT_ORDER:
        if carrier in {querent, quesited}:
            continue
        latest, latest_order = ordered_contact(
            events, unresolved_intervals, carrier, past=True
        )
        earliest, earliest_order = ordered_contact(
            events, unresolved_intervals, carrier
        )
        for source, target in ((querent, quesited), (quesited, querent)):
            last, last_order = ordered_contact(
                events, unresolved_intervals, carrier, source, past=True
            )
            following, following_order = ordered_contact(
                events, unresolved_intervals, carrier, target
            )
            if last is None or following is None or latest is None or earliest is None:
                continue
            if (
                last["root_bracket_tt"][1] < latest["root_bracket_tt"][0]
                or earliest["root_bracket_tt"][1] < following["root_bracket_tt"][0]
            ):
                continue
            if latest is not last or latest_order is None:
                last_order = None
            if earliest is not following or earliest_order is None:
                following_order = None
            speed = states[carrier]["longitude_speed"]
            lighter = LIGHT_WEIGHT_ORDER.index(carrier) > max(
                LIGHT_WEIGHT_ORDER.index(p) for p in (source, target)
            )
            faster = (
                None
                if speed is None or any(v is None for v in velocities)
                else all(abs(speed) > abs(v) for v in velocities)
            )
            received = _reception_receipt(
                source, carrier, last, sect, ("rulership", "triplicity", "bound")
            )
            now = phase(states[carrier], states[source])
            paths.append(
                _build_path_record(
                    "translation",
                    [source, carrier, target],
                    [
                        _condition(
                            "principals_previously_separated_by_conjunction_sextile_or_trine",
                            (
                                None
                                if prior is None or prior_order is None
                                else prior["aspect"]
                                in {"conjunction", "sextile", "trine"}
                            ),
                            [125, 126],
                            "This is the principal/principal contact, not the carrier/source contact; finite history and source orb recency remain explicit",
                        ),
                        _condition(
                            "principals_separating_from_prior_ray_at_question",
                            (
                                None
                                if direct is None
                                else (
                                    False
                                    if direct["phase"] != "separating"
                                    else (
                                        None
                                        if prior is None
                                        else direct["aspect"] == prior["aspect"]
                                    )
                                )
                            ),
                            [126],
                            "Principal separation is checked independently of the carrier's separating phase; selected p107 orb column and declared equality convention apply; the complete historical recency criterion remains open",
                        ),
                        _condition(
                            "carrier_last_contact_is_source",
                            last_order,
                            [111, 126],
                            "Last actual carrier contact before question, with strict nonoverlapping brackets",
                        ),
                        _condition(
                            "carrier_separating_from_source_at_question",
                            None if now is None else now["phase"] == "separating",
                            [111],
                            "Selected p107 column and instantaneous phase are declared; complete historical translation remains unverified",
                        ),
                        _condition(
                            "lighter_carrier",
                            lighter,
                            [111],
                            "Traditional ponderosity ordering",
                        ),
                        _condition(
                            "faster_carrier_at_question",
                            faster,
                            [111],
                            "Measured absolute longitude speeds, not invented default speeds",
                        ),
                        _condition(
                            "source_receives_carrier_at_prior_contact",
                            received["reception"]["receives"],
                            [126],
                            "Event guest degree, direction source receives carrier, allowed house/triplicity/term; question sect fixed",
                        ),
                        _condition(
                            "carrier_next_contact_is_recipient_before_other_planets",
                            following_order,
                            [126],
                            "Next actual carrier contact among all seven planets, including non-lunar carriers",
                        ),
                    ],
                    [received, _reception_receipt(target, carrier, following, sect)],
                    prior_principal_contact=prior,
                    prior_carrier_contact=last,
                    future_contact=following,
                )
            )
    return paths


def _evaluate_collection_paths(
    *,
    events: list[PlanetaryEventRecord],
    unresolved_intervals: Sequence[EventBodies],
    querent: str,
    quesited: str,
    sect: str | None,
) -> list[dict[str, Any]]:
    paths: list[dict[str, Any]] = []
    min_principal_idx = min(LIGHT_WEIGHT_ORDER.index(p) for p in (querent, quesited))
    for collector in LIGHT_WEIGHT_ORDER:
        if (
            collector in {querent, quesited}
            or LIGHT_WEIGHT_ORDER.index(collector) >= min_principal_idx
        ):
            continue
        a, order_a = ordered_contact(events, unresolved_intervals, querent, collector)
        b, order_b = ordered_contact(events, unresolved_intervals, quesited, collector)
        if a is None or b is None:
            continue
        receipts = [
            _reception_receipt(querent, collector, a, sect),
            _reception_receipt(quesited, collector, b, sect),
        ]
        paths.append(
            _build_path_record(
                "collection",
                [querent, quesited, collector],
                [
                    _condition(
                        "both_future_collector_contacts_computed",
                        None if None in (order_a, order_b) else True,
                        [111, 126],
                        "Each endpoint's actual first contact with collector is listed, at separate epochs",
                    ),
                    _condition(
                        "first_endpoint_receives_collector_at_its_contact",
                        receipts[0]["reception"]["receives"],
                        [126],
                        "Direction endpoint receives collector, evaluated at that contact's guest degree",
                    ),
                    _condition(
                        "second_endpoint_receives_collector_at_its_contact",
                        receipts[1]["reception"]["receives"],
                        [126],
                        "Reception of the first event cannot stand in for the second event",
                    ),
                    _condition(
                        "endpoints_do_not_behold_each_other_source_criterion",
                        None,
                        [126],
                        "Original behold/orb and house conditions require further source adjudication",
                    ),
                ],
                receipts,
                collection_contacts=[a, b],
            )
        )
    return paths


def evaluate_event_paths(
    history: dict[str, Any],
    querent: str,
    quesited: str,
    sect: str | None,
    states: dict[str, dict[str, Any]],
    phase: AspectPhaseEvaluator,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "status": "unavailable",
        "paths": [],
        "refranation_patterns": [],
        "prohibition_patterns": [],
        "frustration_patterns": [],
        "source_pages": [110, 111, 125, 126],
    }
    if (
        history.get("status") != "computed"
        or history.get("constant_velocity_projection") is not False
    ):
        result["unavailable_reason"] = history.get(
            "unavailable_reason", "Native event history unavailable"
        )
        return result
    if querent == quesited:
        result["status"] = "same_body_insufficient"
        return result
    result["status"] = "computed_conditions"
    events = history["events"]
    contacts = [
        e for e in events if e["kind"] == "contact" and e.get("topology") == "crossing"
    ]
    unresolved_intervals = history.get("unresolved_intervals", [])
    prior, prior_order = ordered_contact(
        events, unresolved_intervals, querent, quesited, past=True
    )
    future, future_order = ordered_contact(
        events, unresolved_intervals, querent, quesited
    )
    direct = phase(states[querent], states[quesited])
    transitions = [
        e
        for e in events
        if e["kind"] in {"station", "ingress"}
        and e["epoch_relation"] == "future"
        and any(p in e["bodies"] for p in (querent, quesited))
        and (future is None or e["root_bracket_tt"][0] <= future["root_bracket_tt"][1])
    ]
    intervention = [
        e
        for e in contacts
        if e["epoch_relation"] == "future"
        and len(set(e["bodies"]) & {querent, quesited}) == 1
        and (future is None or e["root_bracket_tt"][0] <= future["root_bracket_tt"][1])
    ]
    velocities = [states[p]["longitude_speed"] for p in (querent, quesited)]
    refranations, prohibitions, frustrations = _detect_direct_obstructions(
        events=events,
        unresolved_intervals=unresolved_intervals,
        transitions=transitions,
        intervention=intervention,
        direct=direct,
        future=future,
        querent=querent,
        quesited=quesited,
        states=states,
        velocities=velocities,
        question_jd_tt=history["question_julian_day_tt"],
    )
    result["refranation_patterns"] = refranations
    result["prohibition_patterns"] = prohibitions
    result["frustration_patterns"] = frustrations
    result["paths"].append(
        _build_direct_path(
            querent=querent,
            quesited=quesited,
            sect=sect,
            direct=direct,
            prior=prior,
            future=future,
            future_order=future_order,
            transitions=transitions,
            intervention=intervention,
            has_refranation=bool(refranations),
            has_prohibition=bool(prohibitions),
        )
    )
    result["paths"].extend(
        _evaluate_translation_paths(
            events=events,
            unresolved_intervals=unresolved_intervals,
            querent=querent,
            quesited=quesited,
            sect=sect,
            states=states,
            velocities=velocities,
            phase=phase,
            direct=direct,
            prior=prior,
            prior_order=prior_order,
        )
    )
    result["paths"].extend(
        _evaluate_collection_paths(
            events=events,
            unresolved_intervals=unresolved_intervals,
            querent=querent,
            quesited=quesited,
            sect=sect,
        )
    )
    return result
