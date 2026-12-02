"""Cast and render a Western electional chart."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fatebridge.core.astro.astrology_election import (
    TOPIC_MASTER,
    build_election_payload,
)
from fatebridge.core.astro.iers_ut1 import use_ut1_source
from fatebridge.core.western_clock_origin import event_wall_datetime
from fatebridge.core.western_event_clock import build_event_subject
from fatebridge.utils.civil_time import ZonedCalendar
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.house_systems import (
    canonical_house_system_name,
    house_system_fields,
    normalize_zodiac_type,
)
from fatebridge.utils.timezones import parse_timezone_name

_ELECTION_SCORING_POLICY: dict[str, Any] = {
    "policy_id": "fatebridge_election_window_heuristic_v1",
    "weights": {
        "moon_not_void_of_course": 3,
        "planetary_hour_match": 2,
        "benefic_on_angle": 2,
        "malefic_on_angle": -3,
        "moon_combust_or_via_combusta": -2,
        "moon_under_beams": -1,
        "mercury_or_significator_retrograde": -1,
    },
    "scope": "Heuristic composite ranking over objective electional factors; weights are explicit engineering convention rather than a universal classical formula.",
}


def calculate_election(
    *,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_longitude: float,
    analysis_latitude: float,
    topic_id: str = "marriage",
    name: str | None = None,
    house_system: str = "regiomontanus",
    zodiac_type: str = "tropical",
    analysis_calendar: str = "proleptic_gregorian",
    analysis_clock_basis: str = "civil",
    analysis_hour_origin: str = "midnight",
    ut1_source: str = "swiss_delta_t",
    search_window_hours: int = 0,
    max_candidate_windows: int | None = None,
) -> dict[str, Any]:
    """评估某候选时刻对指定用事主题的客观天象条件。"""
    label = "择日"
    with use_ut1_source(ut1_source):
        if topic_id not in TOPIC_MASTER:
            raise ParameterError(
                "未知的择日主题；请使用公开 topic_id 枚举",
                [
                    {
                        "path": "topic_id",
                        "code": "enum",
                        "constraints": {"allowed": sorted(TOPIC_MASTER)},
                    }
                ],
            )
        house_system = canonical_house_system_name(house_system)
        normalized_zodiac = str(normalize_zodiac_type(zodiac_type))
        analysis_local, calendar_conversion, hour_origin_conversion = (
            event_wall_datetime(
                analysis_year,
                analysis_month,
                analysis_day,
                analysis_hour,
                analysis_minute,
                analysis_calendar,
                analysis_hour_origin,
                second=analysis_second,
            )
        )
        subject, clock_conversion = build_event_subject(
            name=name or "择日盘",
            local_datetime=analysis_local,
            longitude=analysis_longitude,
            latitude=analysis_latitude,
            timezone_name=analysis_timezone,
            clock_basis=analysis_clock_basis,
            house_system=house_system,
            zodiac_type=normalized_zodiac,
        )
        clock_conversion.update(
            input_hour_origin=analysis_hour_origin,
            hour_origin_conversion=hour_origin_conversion,
        )
        payload = build_election_payload(subject, topic_id=topic_id)
        if search_window_hours > 0:
            step_hours = max(1, search_window_hours // 24)
            offsets = list(range(0, search_window_hours + 1, step_hours))
            if offsets[-1] != search_window_hours:
                offsets.append(search_window_hours)
            base_utc = (
                ZonedCalendar.from_isoformat(subject.iso_formatted_utc_datetime).utc
                if analysis_clock_basis == "civil"
                and subject.iso_formatted_utc_datetime is not None
                else None
            )
            civil_zone = (
                parse_timezone_name(clock_conversion["effective_civil_timezone"])
                if analysis_clock_basis == "civil"
                and clock_conversion.get("effective_civil_timezone")
                else None
            )
            windows: list[dict[str, Any]] = []
            for h_off in offsets:
                if base_utc is not None and civil_zone is not None:
                    cand_dt = ZonedCalendar(
                        base_utc.shifted(timedelta(hours=h_off)), civil_zone
                    ).require_datetime()
                    c_subj, _ = build_event_subject(
                        name=name or "择日候选",
                        local_datetime=cand_dt,
                        longitude=analysis_longitude,
                        latitude=analysis_latitude,
                        timezone_name=analysis_timezone,
                        clock_basis=analysis_clock_basis,
                        house_system=house_system,
                        zodiac_type=normalized_zodiac,
                        allow_aware_civil_datetime=True,
                    )
                else:
                    cand_dt = analysis_local + timedelta(hours=h_off)
                    c_subj, _ = build_event_subject(
                        name=name or "择日候选",
                        local_datetime=cand_dt,
                        longitude=analysis_longitude,
                        latitude=analysis_latitude,
                        timezone_name=analysis_timezone,
                        clock_basis=analysis_clock_basis,
                        house_system=house_system,
                        zodiac_type=normalized_zodiac,
                    )
                c_eval = build_election_payload(c_subj, topic_id=topic_id)
                c_codes = {f["code"] for f in c_eval.get("factors", [])}
                score = 0
                if c_eval["moon"]["void_of_course"] is False:
                    score += 3
                if c_eval.get("planetary_hour_match"):
                    score += 2
                if any(c.startswith("benefic_on_angle_") for c in c_codes):
                    score += 2
                if any(c.startswith("malefic_on_angle_") for c in c_codes):
                    score -= 3
                if "moon_combust" in c_codes or "moon_via_combusta" in c_codes:
                    score -= 2
                if "moon_under_beams" in c_codes:
                    score -= 1
                if (
                    "mercury_retrograde" in c_codes
                    or "significator_retrograde" in c_codes
                ):
                    score -= 1
                windows.append(
                    {
                        "datetime": cand_dt.isoformat(),
                        "offset_hours": h_off,
                        "score": score,
                        "moon_void_of_course": c_eval["moon"]["void_of_course"],
                        "planetary_hour_match": c_eval.get("planetary_hour_match"),
                        "factor_codes": sorted(c_codes),
                    }
                )
            windows.sort(key=lambda w: (-w["score"], w["offset_hours"]))
            payload["scoring_policy"] = _ELECTION_SCORING_POLICY
            payload["candidate_windows_total_count"] = len(windows)
            selected_windows = (
                windows[:max_candidate_windows]
                if max_candidate_windows is not None
                else windows
            )
            payload["candidate_windows"] = selected_windows
            if len(selected_windows) < len(windows):
                payload["candidate_windows_truncated"] = True

        engine_label = str(
            (payload.get("calculation_basis") or {}).get("engine_backend")
            or "fatebridge-offline"
        )
        context = {
            "tool": label,
            "analysis_datetime": analysis_local.isoformat(),
            "input_calendar": calendar_conversion["input_calendar"],
            "input_date": calendar_conversion["input_date"],
            "timezone": clock_conversion["effective_civil_timezone"],
            "input_clock_basis": analysis_clock_basis,
            "ut1_source": ut1_source,
            "input_hour_origin": analysis_hour_origin,
            "chart_timezone": clock_conversion["chart_timezone"],
            "topic_id": topic_id,
            "topic_label": payload["topic_label"],
            "location": {
                "longitude": analysis_longitude,
                "latitude": analysis_latitude,
            },
            **house_system_fields(house_system),
            "zodiac_type": normalized_zodiac,
            "engine": engine_label,
        }
        return {
            "analysis_type": "西占择日",
            "engine": engine_label,
            "analysis_context": context,
            "calendar_conversion": calendar_conversion,
            "clock_conversion": clock_conversion,
            **payload,
        }
