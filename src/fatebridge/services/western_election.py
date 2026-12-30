"""Cast and render a Western electional chart."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fatebridge.core.astro.astrology_election import (
    TOPIC_MASTER,
    build_election_payload,
)
from fatebridge.core.astro.iers_ut1 import use_ut1_source
from fatebridge.core.astro.native_chart import NativeSubject
from fatebridge.core.western_clock_origin import event_wall_datetime
from fatebridge.core.western_event_clock import build_event_subject
from fatebridge.services._window_runner import evaluate_candidates
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.house_systems import (
    canonical_house_system_name,
    house_system_fields,
    normalize_zodiac_type,
)
from fatebridge.utils.timezones import format_utc_offset, parse_timezone_name


def _search_election_windows(
    *,
    subject: NativeSubject,
    analysis_local: datetime,
    analysis_timezone: str | None,
    analysis_longitude: float,
    analysis_latitude: float,
    analysis_clock_basis: str,
    house_system: str,
    normalized_zodiac: str,
    topic_id: str,
    name: str | None,
    search_window_hours: int,
    max_candidate_windows: int | None,
) -> dict[str, object]:
    """Evaluate candidate hourly windows across `search_window_hours`."""
    zone_info = (
        parse_timezone_name(analysis_timezone)
        if analysis_clock_basis == "civil" and analysis_timezone is not None
        else None
    )
    anchor_utc = (
        datetime.fromisoformat(subject.iso_formatted_utc_datetime).astimezone(
            timezone.utc
        )
        if zone_info is not None and subject.iso_formatted_utc_datetime is not None
        else None
    )
    step = max(1, search_window_hours // 24)
    offsets = range(0, search_window_hours + 1, step)

    def _eval_offset(h_off: int) -> dict[str, object]:
        if anchor_utc is not None and zone_info is not None:
            cand_local = (anchor_utc + timedelta(hours=h_off)).astimezone(zone_info)
            cand_dt = cand_local.replace(tzinfo=None)
            cand_offset_td = cand_local.utcoffset()
            cand_offset = (
                format_utc_offset(cand_offset_td)
                if cand_offset_td is not None
                else None
            )
            cand_label = cand_local.isoformat()
        else:
            cand_dt = analysis_local + timedelta(hours=h_off)
            cand_offset = None
            cand_label = cand_dt.isoformat()
        c_subj, _ = build_event_subject(
            name=name or "择日候选",
            local_datetime=cand_dt,
            longitude=analysis_longitude,
            latitude=analysis_latitude,
            timezone_name=analysis_timezone,
            utc_offset=cand_offset,
            clock_basis=analysis_clock_basis,
            house_system=house_system,
            zodiac_type=normalized_zodiac,
        )
        c_eval = build_election_payload(
            c_subj, topic_id=topic_id, clock_basis=analysis_clock_basis
        )
        c_codes = {f["code"] for f in c_eval.get("factors", [])}
        c_unresolved = {u["code"] for u in c_eval.get("unresolved_factors", [])}
        return {
            "datetime": cand_label,
            "offset_hours": h_off,
            "moon_void_of_course": c_eval["moon"]["void_of_course"],
            "planetary_hour_match": c_eval.get("planetary_hour_match"),
            "factor_codes": sorted(c_codes),
            "unresolved_factor_codes": sorted(c_unresolved),
        }

    windows = evaluate_candidates(list(offsets), _eval_offset)
    selected_windows = (
        windows[:max_candidate_windows]
        if max_candidate_windows is not None
        else windows
    )
    meta: dict[str, object] = {
        "candidate_windows_total_count": len(windows),
        "candidate_windows": selected_windows,
    }
    if len(selected_windows) < len(windows):
        meta["candidate_windows_truncated"] = True
    return meta


def calculate_election(
    *,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_longitude: float,
    analysis_latitude: float,
    topic_id: str = "general",
    name: str | None = None,
    house_system: str = "regiomontanus",
    zodiac_type: str = "tropical",
    analysis_calendar: str = "proleptic_gregorian",
    analysis_clock_basis: str = "civil",
    analysis_hour_origin: str = "midnight",
    ut1_source: str = "swiss_delta_t",
    search_window_hours: int = 0,
    max_candidate_windows: int | None = None,
) -> dict[str, object]:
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
            utc_offset=analysis_utc_offset,
            clock_basis=analysis_clock_basis,
            house_system=house_system,
            zodiac_type=normalized_zodiac,
        )
        clock_conversion.update(
            input_hour_origin=analysis_hour_origin,
            hour_origin_conversion=hour_origin_conversion,
        )
        payload = build_election_payload(
            subject, topic_id=topic_id, clock_basis=analysis_clock_basis
        )
        if search_window_hours > 0:
            payload.update(
                _search_election_windows(
                    subject=subject,
                    analysis_local=analysis_local,
                    analysis_timezone=analysis_timezone,
                    analysis_longitude=analysis_longitude,
                    analysis_latitude=analysis_latitude,
                    analysis_clock_basis=analysis_clock_basis,
                    house_system=house_system,
                    normalized_zodiac=normalized_zodiac,
                    topic_id=topic_id,
                    name=name,
                    search_window_hours=search_window_hours,
                    max_candidate_windows=max_candidate_windows,
                )
            )

        context = {
            "tool": label,
            "analysis_datetime": (
                (subject.iso_formatted_local_datetime or analysis_local.isoformat())
                if analysis_clock_basis == "civil"
                else analysis_local.isoformat()
            ),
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
            "engine": "fatebridge-offline",
        }
        return {
            "analysis_type": "西占择日",
            "engine": "fatebridge-offline",
            "analysis_context": context,
            "calendar_conversion": calendar_conversion,
            "clock_conversion": clock_conversion,
            **payload,
        }
