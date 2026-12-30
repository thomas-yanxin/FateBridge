"""Cast and render Western ingress and planetary return charts."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any, Literal, cast

from pydantic import JsonValue

from fatebridge.core.astro import runtime
from fatebridge.core.astro.astrology_events import (
    CARDINAL_INGRESS_LABELS,
    CARDINAL_INGRESSES,
    RETURN_BODIES,
    LongitudeCrossing,
    ReturnBodySpec,
    _julian_day_tt,
)
from fatebridge.core.astro.astrology_events import (
    _planet_motion as _events_planet_motion,
)
from fatebridge.core.astro.astrology_events import (
    planet_motion_at_utc,
    resolve_cardinal_ingress,
    resolve_planet_returns,
    resolve_planet_returns_in_window,
)
from fatebridge.core.astro.birth import AstroBirthInfo, GeocentricBirthInfo
from fatebridge.core.astro.physical_epoch import (
    PhysicalEpoch,
    local_leap_second_label,
    utc_representation,
)
from fatebridge.core.astro.profiles import (
    native_factor_model,
    summarize_observed_models,
)
from fatebridge.core.astro.western_points import (
    longitude_to_point_dict,
    planet_label,
)
from fatebridge.core.predictive._common import (
    build_analysis_datetime,
    build_predictive_birth_info,
    build_subject,
    extract_reference_points,
)
from fatebridge.core.requests.base import CARDINAL_INGRESS_TO_ZH, CardinalIngress
from fatebridge.core.time_window import overlaps_window, parse_window_bound
from fatebridge.utils.civil_time import UTCCalendar, ZonedCalendar, utc_calendar
from fatebridge.utils.errors import (
    EphemerisSourceError,
    ParameterError,
)
from fatebridge.utils.house_systems import (
    canonical_house_system_name,
    house_system_fields,
    house_system_name_for_letter,
    normalize_zodiac_type,
)
from fatebridge.utils.timezones import is_unspecified_local_time, parse_timezone_name


def calculate_mundane(
    *,
    analysis_year: int,
    ingress_term: CardinalIngress = "vernal_equinox",
    analysis_longitude: float,
    analysis_latitude: float,
    analysis_timezone: str = "+08:00",
    name: str | None = None,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    high_latitude_fallback: str = "error",
) -> dict[str, Any]:
    """在某年某节气（vernal_equinox/summer_solstice/autumnal_equinox/winter_solstice）的精确入宫时刻排世俗盘。"""
    label = "世俗入宫盘"
    house_system = canonical_house_system_name(house_system)
    normalized_zodiac = str(normalize_zodiac_type(zodiac_type))
    ingress_term_zh = CARDINAL_INGRESS_TO_ZH[ingress_term]
    ingress = resolve_cardinal_ingress(analysis_year, ingress_term_zh)
    epoch = PhysicalEpoch.from_tt(ingress.tt)
    ingress_utc = epoch.require_datetime()
    utc_label = ingress_utc.isoformat()

    subject = build_subject(
        name=name or f"{analysis_year}{ingress_term_zh}世俗盘",
        physical_epoch=epoch,
        longitude=analysis_longitude,
        latitude=analysis_latitude,
        timezone_name=analysis_timezone,
        house_system=house_system,
        zodiac_type=normalized_zodiac,
        high_latitude_fallback=high_latitude_fallback,
    )
    local_label = subject.iso_formatted_local_datetime
    points = extract_reference_points(subject)
    calculation_basis = subject.calculation_basis
    effective_house_system = (
        house_system_name_for_letter(subject.houses_system_identifier) or house_system
    )
    house_fields = house_system_fields(effective_house_system)

    context: dict[str, JsonValue] = {
        "tool": label,
        "analysis_year": analysis_year,
        "ingress_term": ingress_term,
        "ingress_term_label": CARDINAL_INGRESS_LABELS[ingress_term_zh],
        "ingress_longitude": CARDINAL_INGRESSES[ingress_term_zh]["longitude"],
        "ingress_datetime_utc": utc_label,
        "ingress_datetime_local": local_label,
        "location": {
            "longitude": analysis_longitude,
            "latitude": analysis_latitude,
            "timezone": analysis_timezone,
        },
        "house_system": house_fields["house_system"],
        "house_system_code": house_fields["house_system_code"],
        "house_system_label_zh": house_fields["house_system_label_zh"],
        "zodiac_type": normalized_zodiac,
        "engine": calculation_basis["engine_backend"],
    }
    payload: dict[str, JsonValue] = {
        "calculation_basis": calculation_basis,
        "system": "mundane_ingress",
        "system_label": "世俗入宫盘",
        "ingress_term": ingress_term,
        "ingress_datetime_utc": utc_label,
        "ingress_datetime_local": local_label,
        "ascendant": points["ascendant"],
        "midheaven": points["midheaven"],
        "points": {**points},
    }
    return {
        "analysis_type": "西占世俗入宫盘",
        "engine": calculation_basis["engine_backend"],
        "analysis_context": context,
        **payload,
    }


def _format_return_crossing(
    event: LongitudeCrossing,
    local_tz: tzinfo,
) -> tuple[dict[str, JsonValue], str]:
    moment, utc_label = event.utc_datetime, event.utc_label
    local_label = None
    if moment is not None:
        utc_label = moment.isoformat()
    if utc_label is not None:
        if event.utc_is_leap_second:
            local_label = local_leap_second_label(utc_label, local_tz)
        else:
            calendar = (
                utc_calendar(moment)
                if moment is not None
                else ZonedCalendar.from_isoformat(utc_label).utc
            )
            local = ZonedCalendar(calendar, local_tz)
            if not is_unspecified_local_time(local.rule_sample()):
                local_label = local.isoformat()
    event_record: dict[str, JsonValue] = {
        "datetime_utc": utc_label,
        "datetime_local": local_label,
    }
    if moment is None:
        event_record["julian_day_tt"] = event.tt.as_float()
        event_record["utc_representation"] = utc_representation(
            utc_label, moment, event.utc_is_leap_second
        )
    if local_label is not None:
        display_date = local_label.partition("T")[0]
    elif utc_label is not None:
        display_date = f"{utc_label.partition('T')[0]}（UTC）"
    else:
        display_date = "UTC 钟面无唯一表示"
    return event_record, display_date


def _resolve_return_window_bounds(
    window_start: str | None,
    window_end: str | None,
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
) -> tuple[datetime | None, datetime | None]:
    """Parse optional return-search bounds and clamp them to birth UTC."""
    if window_start is None and window_end is None:
        return None, None
    if window_start is not None and window_end is not None:
        ws_utc = parse_window_bound(window_start, is_end=False)
        we_utc = parse_window_bound(window_end, is_end=True)
    elif window_start is not None:
        ws_utc = parse_window_bound(window_start, is_end=False)
        we_utc = ws_utc + timedelta(days=3653)
    else:
        assert window_end is not None
        we_utc = parse_window_bound(window_end, is_end=True)
        ws_utc = we_utc - timedelta(days=3653)
    birth_utc_dt = birth_info.utc_calendar.as_datetime()
    if birth_utc_dt is None:
        birth_utc_dt = birth_info.local_datetime.astimezone(timezone.utc)
    if we_utc <= birth_utc_dt:
        return None, None
    if ws_utc < birth_utc_dt:
        ws_utc = birth_utc_dt
    return ws_utc, we_utc


def _collect_event_models(
    event: LongitudeCrossing,
    observed_models: set[str],
) -> None:
    """Record planetary and ephemeris model identifiers reported by `event`."""
    if not isinstance(event.source_identity, dict):
        return
    backend = event.source_identity.get("backend")
    if not isinstance(backend, dict):
        return
    p_models = backend.get("planetary_models")
    if isinstance(p_models, dict):
        observed_models.update(m for m in p_models.values() if isinstance(m, str))
    e_model = backend.get("ephemeris_model")
    if isinstance(e_model, str):
        observed_models.add(e_model)


def _format_chiron_unavailable(
    body_name: str,
    body_err: BaseException,
    *,
    is_windowed: bool,
) -> dict[str, JsonValue]:
    entry: dict[str, JsonValue] = {
        "id": body_name,
        "label_zh": "凯龙星",
        "status": "unavailable",
        "unavailable_reason": str(body_err),
        "natal_position": None,
        "most_recent_return": None,
        "next_return": None,
    }
    if is_windowed:
        entry["returns_in_window"] = []
        entry["returns_total_count"] = 0
        entry["returns_truncated"] = False
    return entry


def _build_extrareturn_entry(
    *,
    body_name: str,
    spec: ReturnBodySpec,
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    reference_utc: UTCCalendar,
    birth_tt: float | None,
    reference_tt: float | None,
    sidereal: bool,
    use_fast_motion: bool,
    use_fast_resolve: bool,
    is_windowed: bool,
    ws_utc: datetime | None,
    we_utc: datetime | None,
    window_start: str | None,
    window_end: str | None,
    max_returns: int | None,
    local_tz: tzinfo,
    observed_models: set[str],
) -> dict[str, JsonValue]:
    raw_pid = spec["planet_id"]
    raw_period = spec["period_days"]
    assert isinstance(raw_pid, int) and isinstance(raw_period, (int, float))
    planet_id = int(raw_pid)
    period_days = float(raw_period)
    natal_motion = (
        _events_planet_motion(
            birth_tt, planet_id, sidereal=sidereal, collect_files=True
        )
        if use_fast_motion and birth_tt is not None
        else planet_motion_at_utc(planet_id, birth_info.utc_calendar, sidereal=sidereal)
    )
    natal_longitude = natal_motion[0]
    if len(natal_motion) >= 3 and isinstance(natal_motion[2], int):
        observed_models.add(native_factor_model(planet_id, natal_motion[2]))
    if use_fast_resolve:
        resolved = resolve_planet_returns(
            planet_id,
            natal_longitude,
            period_days=period_days,
            reference_utc=reference_utc,
            past=1,
            future=1,
            sidereal=sidereal,
            natal_motion=natal_motion,
            not_before_utc=birth_info.utc_calendar,
            not_before_tt=birth_tt,
            reference_tt=reference_tt,
        )
    else:
        resolved = resolve_planet_returns(
            planet_id,
            natal_longitude,
            period_days=period_days,
            reference_utc=reference_utc,
            past=1,
            future=1,
            sidereal=sidereal,
            natal_motion=natal_motion,
            not_before_utc=birth_info.utc_calendar,
        )
    window_crossings: tuple[LongitudeCrossing, ...] = ()
    if is_windowed and ws_utc is not None and we_utc is not None:
        window_crossings = resolve_planet_returns_in_window(
            planet_id,
            natal_longitude,
            period_days=period_days,
            start_utc=ws_utc,
            end_utc=we_utc,
            sidereal=sidereal,
            natal_motion=natal_motion,
            not_before_utc=birth_info.utc_calendar,
            not_before_tt=birth_tt,
            max_returns=None,
        )
    most_recent = resolved.past[-1] if resolved.past else None
    upcoming = resolved.future[0] if resolved.future else None
    return_moments: dict[str, JsonValue] = {}
    for key, event in (
        ("most_recent_return", most_recent),
        ("next_return", upcoming),
    ):
        if event is None:
            return_moments[key] = None
            continue
        _collect_event_models(event, observed_models)
        event_record, _ = _format_return_crossing(event, local_tz)
        return_moments[key] = event_record
    if is_windowed:
        window_records: list[JsonValue] = []
        for w_event in window_crossings:
            _collect_event_models(w_event, observed_models)
            w_record, _ = _format_return_crossing(w_event, local_tz)
            w_utc = w_record.get("datetime_utc")
            if isinstance(w_utc, str) and not overlaps_window(
                w_utc, w_utc, window_start, window_end
            ):
                continue
            window_records.append(w_record)
        total_count = len(window_records)
        if max_returns is not None:
            return_moments["returns_in_window"] = window_records[:max_returns]
            return_moments["returns_total_count"] = total_count
            return_moments["returns_truncated"] = total_count > max_returns
        else:
            return_moments["returns_in_window"] = window_records
            return_moments["returns_total_count"] = total_count
            return_moments["returns_truncated"] = False
    body_label = "凯龙星" if body_name == "chiron" else planet_label(body_name)
    return {
        "id": body_name,
        "label_zh": body_label,
        "natal_position": longitude_to_point_dict(body_name, natal_longitude),
        **return_moments,
    }


def _build_extrareturn_envelope(
    *,
    label: str,
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    analysis_local: datetime,
    house_system: str,
    normalized_zodiac: str,
    returns: list[JsonValue],
    observed_models: set[str],
    window_start: str | None,
    window_end: str | None,
) -> dict[str, Any]:
    ephemeris_model: str | None = None
    if len(observed_models) == 1:
        ephemeris_model = next(iter(observed_models))
    elif len(observed_models) > 1:
        ephemeris_model = "mixed"
    house_fields = house_system_fields(house_system)
    context: dict[str, JsonValue] = {
        "tool": label,
        "birth_datetime": birth_info.local_datetime.isoformat(),
        "timezone": birth_info.timezone,
        "reference_datetime": analysis_local.isoformat(),
        "house_system": house_fields["house_system"],
        "house_system_code": house_fields["house_system_code"],
        "house_system_label_zh": house_fields["house_system_label_zh"],
        "zodiac_type": normalized_zodiac,
        "engine": "fatebridge-offline",
    }
    summary_model, sorted_models = summarize_observed_models(observed_models)
    if summary_model is not None:
        context["ephemeris_model"] = summary_model
        ephemeris_model = summary_model
    calculation_basis: dict[str, JsonValue] = {
        "engine_backend": "fatebridge-offline",
        "time_scale": "TT",
        "zodiac_type": normalized_zodiac,
    }
    if summary_model is not None:
        calculation_basis["ephemeris_model"] = summary_model
    if sorted_models:
        calculation_basis["ephemeris_models"] = list(sorted_models)
    payload: dict[str, JsonValue] = {
        "system": "extra_returns",
        "system_label": "多重回归（土/木/火/金/水/月交/凯龙返照）",
        "calculation_basis": calculation_basis,
        "reference_datetime": analysis_local.isoformat(),
        "returns": returns,
    }
    if ephemeris_model is not None:
        payload["ephemeris_model"] = ephemeris_model
    if window_start is not None:
        payload["window_start"] = window_start
    if window_end is not None:
        payload["window_end"] = window_end
    return {
        "analysis_type": "西占多重回归",
        "engine": "fatebridge-offline",
        "analysis_context": context,
        **payload,
    }


def calculate_extrareturns(
    *,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    window_start: str | None = None,
    window_end: str | None = None,
    max_returns: int | None = None,
    **birth_kwargs: Any,
) -> dict[str, Any]:
    """求土星 / 木星 / 月交点回到本命黄经的最近一次与下一次返照时刻。"""
    label = "多重回归"
    normalized_zodiac = str(normalize_zodiac_type(zodiac_type))
    if normalized_zodiac not in {"tropical", "sidereal"}:
        raise ParameterError(
            "Unsupported zodiac_type; use tropical or sidereal",
            [
                {
                    "path": "zodiac_type",
                    "code": "enum",
                    "constraints": {"allowed": ["tropical", "sidereal"]},
                }
            ],
        )
    sidereal = normalized_zodiac == "sidereal"
    house_system = canonical_house_system_name(house_system)
    birth_info = build_predictive_birth_info(
        birth_year=birth_kwargs["birth_year"],
        birth_month=birth_kwargs["birth_month"],
        birth_day=birth_kwargs["birth_day"],
        birth_hour=birth_kwargs["birth_hour"],
        birth_minute=birth_kwargs.get("birth_minute", 0),
        birth_second=birth_kwargs.get("birth_second", 0),
        birth_timezone=birth_kwargs.get("birth_timezone"),
        birth_utc_offset=birth_kwargs.get("birth_utc_offset"),
        birth_longitude=birth_kwargs["birth_longitude"],
        birth_latitude=birth_kwargs["birth_latitude"],
        name=birth_kwargs.get("name"),
        birth_place=birth_kwargs.get("birth_place"),
    )
    analysis_local = build_analysis_datetime(
        birth_info,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
    )
    reference_utc = utc_calendar(analysis_local)
    local_tz = parse_timezone_name(birth_info.timezone)
    is_windowed = window_start is not None or window_end is not None
    ws_utc, we_utc = _resolve_return_window_bounds(window_start, window_end, birth_info)

    returns: list[JsonValue] = []
    observed_models: set[str] = set()
    chiron_errors: tuple[type[BaseException], ...] = (
        EphemerisSourceError,
        ValueError,
        RuntimeError,
    ) + runtime.native_ephemeris_errors()
    use_fast_motion = (
        planet_motion_at_utc.__module__ == "fatebridge.core.astro.astrology_events"
        and planet_motion_at_utc.__name__ == "planet_motion_at_utc"
    )
    use_fast_resolve = (
        resolve_planet_returns.__module__ == "fatebridge.core.astro.astrology_events"
        and resolve_planet_returns.__name__ == "resolve_planet_returns"
    )
    birth_tt = _julian_day_tt(birth_info.utc_calendar) if use_fast_motion else None
    reference_tt = _julian_day_tt(reference_utc) if use_fast_resolve else None
    with runtime.preserve_ephemeris_path():
        for body_name, spec in RETURN_BODIES.items():
            try:
                returns.append(
                    _build_extrareturn_entry(
                        body_name=body_name,
                        spec=spec,
                        birth_info=birth_info,
                        reference_utc=reference_utc,
                        birth_tt=birth_tt,
                        reference_tt=reference_tt,
                        sidereal=sidereal,
                        use_fast_motion=use_fast_motion,
                        use_fast_resolve=use_fast_resolve,
                        is_windowed=is_windowed,
                        ws_utc=ws_utc,
                        we_utc=we_utc,
                        window_start=window_start,
                        window_end=window_end,
                        max_returns=max_returns,
                        local_tz=local_tz,
                        observed_models=observed_models,
                    )
                )
            except chiron_errors as body_err:
                if body_name == "chiron":
                    returns.append(
                        _format_chiron_unavailable(
                            body_name, body_err, is_windowed=is_windowed
                        )
                    )
                    continue
                raise

    return _build_extrareturn_envelope(
        label=label,
        birth_info=birth_info,
        analysis_local=analysis_local,
        house_system=house_system,
        normalized_zodiac=normalized_zodiac,
        returns=returns,
        observed_models=observed_models,
        window_start=window_start,
        window_end=window_end,
    )


def calculate_western_event_chart(
    *,
    event_kind: str,
    **kwargs: Any,
) -> dict[str, object]:
    """Dispatch horary, election, or mundane ingress event chart computation."""
    if event_kind == "mundane_ingress":
        allowed = {
            "analysis_year",
            "ingress_term",
            "analysis_longitude",
            "analysis_latitude",
            "analysis_timezone",
            "name",
            "house_system",
            "zodiac_type",
            "high_latitude_fallback",
        }
        return calculate_mundane(**{k: v for k, v in kwargs.items() if k in allowed})
    if event_kind == "horary":
        from fatebridge.services.western_horary import calculate_horary

        allowed = {
            "analysis_year",
            "analysis_month",
            "analysis_day",
            "analysis_hour",
            "analysis_minute",
            "analysis_second",
            "analysis_timezone",
            "analysis_utc_offset",
            "analysis_longitude",
            "analysis_latitude",
            "category",
            "quesited_house",
            "name",
            "house_system",
            "zodiac_type",
            "orb_profile",
            "radicality_context",
            "analysis_calendar",
            "analysis_clock_basis",
            "analysis_hour_origin",
            "ut1_source",
            "turned_from_house",
            "turned_house",
        }
        return calculate_horary(**{k: v for k, v in kwargs.items() if k in allowed})
    from fatebridge.services.western_election import calculate_election

    allowed = {
        "analysis_year",
        "analysis_month",
        "analysis_day",
        "analysis_hour",
        "analysis_minute",
        "analysis_second",
        "analysis_timezone",
        "analysis_utc_offset",
        "analysis_longitude",
        "analysis_latitude",
        "topic_id",
        "name",
        "house_system",
        "zodiac_type",
        "analysis_calendar",
        "analysis_clock_basis",
        "analysis_hour_origin",
        "ut1_source",
        "search_window_hours",
        "max_candidate_windows",
    }
    return calculate_election(**{k: v for k, v in kwargs.items() if k in allowed})


def calculate_sky_calendar(
    *,
    start_date: str,
    end_date: str | None = None,
    timezone: str = "Asia/Shanghai",
    zodiac_type: Literal["tropical", "sidereal"] = "tropical",
    bodies: Sequence[str] | None = None,
    event_types: Sequence[str] | None = None,
    include_lunar_aspects: bool = False,
    max_events: int | None = None,
) -> dict[str, object]:
    """Compute a chronological western astronomical sky calendar event stream."""
    from fatebridge.core.predictive.sky_calendar import SkyEventType, build_sky_calendar

    return build_sky_calendar(
        start_date=start_date,
        end_date=end_date,
        timezone_name=timezone,
        zodiac_type=zodiac_type,
        bodies=bodies,
        event_types=cast(Sequence[SkyEventType] | None, event_types),
        include_lunar_aspects=include_lunar_aspects,
        max_events=max_events,
    )
