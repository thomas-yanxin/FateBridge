"""Cast and render a Western horary chart."""

from __future__ import annotations

from typing import Any

from fatebridge.core.astro.astrology_horary import (
    CATEGORY_LABELS_ZH,
    HOUSE_BY_CATEGORY,
    build_horary_payload,
)
from fatebridge.core.astro.iers_ut1 import use_ut1_source
from fatebridge.core.astro.lilly_orbs import DEFAULT_ORB_PROFILE, full_orbs
from fatebridge.core.western_clock_origin import event_wall_datetime
from fatebridge.core.western_event_clock import build_event_subject
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.house_systems import (
    canonical_house_system_name,
    house_system_fields,
    normalize_zodiac_type,
)


def calculate_horary(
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
    category: str = "general",
    quesited_house: int | None = None,
    name: str | None = None,
    house_system: str = "regiomontanus",
    zodiac_type: str = "tropical",
    orb_profile: str = DEFAULT_ORB_PROFILE,
    radicality_context: dict[str, Any] | None = None,
    analysis_calendar: str = "proleptic_gregorian",
    analysis_clock_basis: str = "civil",
    analysis_hour_origin: str = "midnight",
    ut1_source: str = "swiss_delta_t",
    turned_from_house: int | None = None,
    turned_house: int | None = None,
) -> dict[str, object]:
    """按提问时刻核算相位、月亮事件与原典条件的核验状态。"""
    label = "卜卦证据"
    with use_ut1_source(ut1_source):
        if category not in HOUSE_BY_CATEGORY:
            raise ParameterError(
                "未知的卜卦类别；请使用公开 category 枚举",
                [
                    {
                        "path": "category",
                        "code": "enum",
                        "constraints": {"allowed": sorted(HOUSE_BY_CATEGORY)},
                    }
                ],
            )
        if quesited_house is not None and category != "general":
            raise ParameterError(
                "quesited_house 与非 general 的 category 不能同时指定",
                [{"path": "quesited_house", "code": "conflicting_quesited_selector"}],
            )
        full_orbs(orb_profile)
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
            name=name or "卜卦盘",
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
        payload = build_horary_payload(
            subject,
            category=category,
            quesited_house=quesited_house,
            orb_profile=orb_profile,
            radicality_context=radicality_context,
            clock_basis=analysis_clock_basis,
            turned_from_house=turned_from_house,
            turned_house=turned_house,
        )

        engine_label = str(
            (payload.get("calculation_basis") or {}).get("engine_backend")
            or "fatebridge-offline"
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
            "category": category,
            "category_label": CATEGORY_LABELS_ZH[category],
            "location": {
                "longitude": analysis_longitude,
                "latitude": analysis_latitude,
            },
            **house_system_fields(house_system),
            "zodiac_type": normalized_zodiac,
            "orb_profile": orb_profile,
            "radicality_context": payload["radicality"]["reported_context"],
            "engine": engine_label,
        }
        return {
            "analysis_type": "西占卜卦",
            "engine": engine_label,
            "analysis_context": context,
            "calendar_conversion": calendar_conversion,
            "clock_conversion": clock_conversion,
            **payload,
        }
