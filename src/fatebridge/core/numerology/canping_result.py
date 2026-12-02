"""Build Canping results from calculated pillars and compact evidence."""

from __future__ import annotations

from typing import Any

from fatebridge.core.astro.profiles import summarize_observed_models
from fatebridge.core.metaphysics.seed import (
    build_local_metaphysics_seed,
    build_metaphysics_analysis_context,
)
from fatebridge.core.numerology.canping import calculate as _canping_calculate
from fatebridge.core.numerology.canping import canping_evidence
from fatebridge.core.numerology.numerology_inputs import (
    attach_birth_clock,
    attach_pillar_links,
    normalize_numerology_utc_offset,
    numerology_birth_clock,
    numerology_seed_time,
    parse_birth_clock,
    resolve_numerology_longitude,
    resolve_numerology_timezone,
    verified_computed_pillars,
)
from fatebridge.core.numerology.timing import (
    APPENDIX,
    CONTINUOUS,
    build_canping_timing,
    build_schedule_basis,
)
from fatebridge.utils.birth_input import canonical_gender
from fatebridge.utils.civil_time import normalize_date_text
from fatebridge.utils.coordinates import parse_geo_coordinate
from fatebridge.utils.formatting import create_pillar_dict


def _normalize_canping_method(value: Any) -> str:
    text = f"{value if value is not None else ''}".strip().lower()
    if text not in {"gu", "ming"}:
        raise ValueError("method 仅支持 gu（原典日支）或 ming（月支变法）。")
    return text


def build_canping_result(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_minute: int | None = None,
    birth_second: int | None = None,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    birth_latitude: float | str | None = None,
    birth_longitude: float | str | None = None,
    gender: str | None = None,
    method: str = "gu",
    dayun_method: str = APPENDIX,
    analysis_datetime: str | None = None,
    use_true_solar_time: bool = False,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    """Resolve the birth clock before evaluating the selected Canping schedule."""
    if not isinstance(gender, str):
        raise ValueError(
            "参评男女条文与配运方向需要明确gender为male或female，不能默认性别。"
        )
    try:
        normalized_gender = canonical_gender(gender)
    except ValueError:
        raise ValueError(
            "参评男女条文与配运方向需要明确gender为male或female，不能默认性别。"
        ) from None
    if normalized_gender not in {"male", "female"}:
        raise ValueError(
            "参评男女条文与配运方向需要明确gender为male或female，不能默认性别。"
        )
    if dayun_method not in {APPENDIX, CONTINUOUS}:
        raise ValueError("dayun_method仅支持bazi_appendix_v1或bazi_continuous_v1。")
    normalized_method = _normalize_canping_method(method)
    parsed_latitude = parse_geo_coordinate(birth_latitude, axis="latitude")
    parsed_longitude, longitude_source = resolve_numerology_longitude(
        birth_longitude, use_true_solar_time
    )
    birth_date = normalize_date_text(
        f"{birth_year:04d}-{birth_month:02d}-{birth_day:02d}"
    )
    if birth_minute is not None and birth_second is not None:
        time_text = f"{birth_hour:02d}:{birth_minute:02d}:{birth_second:02d}"
    elif birth_minute is not None:
        time_text = f"{birth_hour:02d}:{birth_minute:02d}"
    elif birth_second is not None:
        time_text = f"{birth_hour:02d}::{birth_second:02d}"
    else:
        time_text = f"{birth_hour:02d}"
    birth_clock = parse_birth_clock(time_text)
    timezone_name = resolve_numerology_timezone(birth_timezone)
    input_normalized = {
        "date": birth_date,
        "time": birth_clock.normalized_clock,
        "timezone": timezone_name,
        "latitude": parsed_latitude,
        "longitude": parsed_longitude,
        "gender": normalized_gender,
        "method": normalized_method,
        "dayun_method": dayun_method,
        "analysis_datetime": analysis_datetime,
        "use_true_solar_time": use_true_solar_time,
    }
    confirmed_offset = normalize_numerology_utc_offset(birth_utc_offset)
    if confirmed_offset is not None:
        input_normalized["birth_utc_offset"] = confirmed_offset
    seed_time = numerology_seed_time(
        birth_date,
        birth_clock.normalized_clock,
        timezone_name,
        confirmed_offset,
    )
    seed = build_local_metaphysics_seed(
        date_text=birth_date,
        time_text=seed_time,
        timezone_name=timezone_name,
        lat=parsed_latitude,
        lon=parsed_longitude,
        use_true_solar_time=use_true_solar_time,
    )
    year_stem, year_branch = seed.pillars["year"]
    year_gz = f"{year_stem}{year_branch}"
    month_branch = seed.pillars["month"][1]
    day_branch = seed.pillars["day"][1]
    hour_branch = seed.pillars["hour"][1]
    pillar_links = verified_computed_pillars(
        {k: "".join(seed.pillars[k]) for k in ("year", "month", "day", "hour")}
    )
    result = _canping_calculate(
        year_gz=year_gz,
        month_branch=month_branch,
        day_branch=day_branch,
        hour_branch=hour_branch,
        gender=normalized_gender,
        method=normalized_method,
        compact_verses=True,
    )
    timing, periods, series = build_canping_timing(
        birth=seed.input_datetime,
        zone=seed.timezone,
        gender=normalized_gender,
        month_pillar=seed.pillars["month"],
        calculation=result,
        method=dayun_method,
        analysis_datetime=analysis_datetime,
        window_start=window_start,
        window_end=window_end,
    )
    result["dayun"] = periods
    result["timing"] = timing
    analysis_context = {
        **input_normalized,
        **build_metaphysics_analysis_context(seed),
        "longitude": parsed_longitude,
    }
    clock = numerology_birth_clock(
        seed,
        parsed_longitude,
        longitude_source,
        birth_utc_offset=confirmed_offset,
        input_clock=birth_clock,
    )
    basis = build_schedule_basis(dayun_method, timing, clock)
    timing["schedule_basis"] = basis
    evidence = canping_evidence(result)
    attach_birth_clock(evidence, clock)
    attach_pillar_links(evidence, pillar_links)
    solar_models = [
        seed.calendar_context[term_key].get("ephemeris_model")
        for term_key in ("current_solar_term", "next_solar_term")
        if isinstance(seed.calendar_context.get(term_key), dict)
    ]
    solar_model, _ = summarize_observed_models(solar_models)
    if solar_model is not None:
        evidence["ephemeris_model"] = solar_model
    four_pillars = create_pillar_dict(seed.pillars)

    return {
        "analysis_type": "邵子参评数 / 金锁银匙",
        "analysis_context": analysis_context,
        "four_pillars": four_pillars,
        "element": result["element"],
        "part_name": result["part_name"],
        "day_palace_branch": result["day_palace_branch"],
        "benming": result["benming"],
        "dayun": result["dayun"],
        "liunian_series": series,
        "canping_timing": timing,
        "numerology_evidence": evidence,
    }
