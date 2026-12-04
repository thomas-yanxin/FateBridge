"""Standalone Jyotish (Vedic chart & Dasha) service orchestration."""

from __future__ import annotations

from datetime import datetime
from fractions import Fraction
from typing import Any, Literal, TypedDict

from typing_extensions import Required, Unpack

from fatebridge.core.astro.birth import build_astro_birth_info
from fatebridge.core.astro.physical_epoch import PhysicalEpoch
from fatebridge.core.astro.profiles import summarize_observed_models
from fatebridge.core.astro.tt_epoch import TTInstant
from fatebridge.core.execution_context import current_datetime
from fatebridge.core.jyotish.dasha import (
    DashaGrid,
    ashtottari_dasha,
    chara_dasha,
    vimshottari,
    yogini_dasha,
)
from fatebridge.core.jyotish.ephemeris import (
    moon_longitude,
    positions,
    uncertainty_sample_offsets,
)
from fatebridge.core.jyotish.jyotish import build_india
from fatebridge.core.solar_model_policy import is_downgraded_ephemeris_model
from fatebridge.utils.civil_clock import resolve_civil_clock
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.house_systems import (
    normalize_offline_zodiac_code,
    resolve_offline_house_code,
)
from fatebridge.utils.timezones import (
    is_unspecified_local_time,
    parse_timezone_name,
    validate_local_clock,
)

_DEFAULT_DELHI_LONGITUDE = 77.2090
_DEFAULT_DELHI_LATITUDE = 28.6139


def _default_delhi_if_no_place(
    birth_place: str | None,
    birth_longitude: float | None,
    birth_latitude: float | None,
) -> tuple[float | None, float | None, str]:
    place_text = (birth_place or "").strip()
    has_place = bool(place_text and place_text != "未提供")
    if (birth_longitude is None) != (birth_latitude is None):
        if has_place:
            return birth_longitude, birth_latitude, "birth_place"
        missing = "birth_latitude" if birth_longitude is not None else "birth_longitude"
        raise ParameterError(
            f"提供了单轴坐标时必须成对提供经纬度，缺少 {missing}。",
            [{"path": missing, "code": "incomplete_birth_location"}],
        )
    if birth_longitude is not None and birth_latitude is not None:
        return (
            birth_longitude,
            birth_latitude,
            "birth_place" if has_place else "explicit_coordinates",
        )
    if not has_place:
        return _DEFAULT_DELHI_LONGITUDE, _DEFAULT_DELHI_LATITUDE, "default_new_delhi"
    return birth_longitude, birth_latitude, "birth_place"


def calculate_vedic_chart(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_minute: int = 0,
    birth_second: int = 0,
    name: str | None = None,
    birth_place: str | None = None,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    birth_longitude: float | None = None,
    birth_latitude: float | None = None,
    ayanamsa: str = "lahiri",
    node_mode: str = "mean",
    ashtakavarga_profile: Literal["rao", "aiyar"] = "rao",
    saptavargaja_profile: str = "santhanam_27",
    drekkana_profile: str = "santhanam_27_6",
    cheshta_model: str = "simon1994_j2000",
    ephemeris_policy: str = "auto",
    birth_time_uncertainty_minutes: float | None = None,
) -> dict[str, Any]:
    """Standalone Vedic Chart calculation without 135 KB Western natal payload (<10 ms)."""
    eff_lon, eff_lat, location_source = _default_delhi_if_no_place(
        birth_place, birth_longitude, birth_latitude
    )
    birth = build_astro_birth_info(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        name=name,
        birth_place=birth_place,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_longitude=eff_lon,
        birth_latitude=eff_lat,
        use_true_solar_time=False,
        require_resolved_timezone=True,
    )
    india = build_india(
        birth,
        ayanamsa=ayanamsa,
        node_mode=node_mode,
        ashtakavarga_profile=ashtakavarga_profile,
        birth_time_uncertainty_minutes=birth_time_uncertainty_minutes,
        ephemeris_policy=ephemeris_policy,
        saptavargaja_profile=saptavargaja_profile,
        drekkana_profile=drekkana_profile,
        cheshta_model=cheshta_model,
    )
    asc = india["charts"]["d1"]["ascendant"]
    return {
        **india,
        "person_info": {
            "name": birth.name,
            "birth_datetime": birth.local_isoformat,
            "utc_datetime": birth.utc_isoformat,
            "birth_timezone": birth.timezone,
            "birth_longitude": birth.longitude,
            "birth_latitude": birth.latitude,
            "birth_place": birth.birth_place,
            "location_source": location_source,
        },
    }


class VimshottariBirthArguments(TypedDict, total=False):
    birth_year: Required[int]
    birth_month: Required[int]
    birth_day: Required[int]
    birth_hour: Required[int]
    birth_minute: int
    birth_second: int
    birth_microsecond: int
    birth_clock_basis: str
    birth_timezone: str | None
    birth_utc_offset: str | None
    birth_longitude: float | None
    birth_latitude: float | None
    name: str | None
    birth_place: str | None
    use_true_solar_time: bool
    solar_clock_ephemeris_policy: str
    require_resolved_timezone: bool
    allow_native_solar_epoch: bool


def calculate_vimshottari(
    *,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    year_basis: str = "julian_365_25",
    dasha_depth: int = 2,
    ayanamsa: str = "lahiri",
    node_mode: str = "mean",
    ephemeris_policy: str = "auto",
    window_start: str | None = None,
    window_end: str | None = None,
    birth_time_uncertainty_minutes: float | None = None,
    house_system: str | None = None,
    zodiac_type: str | None = None,
    gender: str | None = None,
    **birth_kwargs: Unpack[VimshottariBirthArguments],
) -> dict[str, Any]:
    """Fast (<3 ms) Vimshottari / Yogini / Ashtottari / Chara Dasha calculation."""
    hsys = None if house_system is None else resolve_offline_house_code(house_system)
    zodiacal = (
        None if zodiac_type is None else normalize_offline_zodiac_code(zodiac_type)
    )
    if hsys not in {None, 0} or zodiacal not in {None, 1}:
        field = "house_system" if hsys not in {None, 0} else "zodiac_type"
        raise ParameterError(
            "Vimshottari 使用恒星黄道与整宫制。",
            [
                {
                    "path": field,
                    "code": "invalid_parameter",
                    "constraints": {
                        "allowed_house_systems": ["whole_sign"],
                        "allowed_zodiac_types": ["sidereal"],
                    },
                }
            ],
        )

    birth_args: dict[str, Any] = {
        k: v
        for k, v in birth_kwargs.items()
        if k in VimshottariBirthArguments.__annotations__
    }
    birth_args["solar_clock_ephemeris_policy"] = ephemeris_policy
    birth_args["require_resolved_timezone"] = True
    eff_lon, eff_lat, location_source = _default_delhi_if_no_place(
        birth_args.get("birth_place"),
        birth_args.get("birth_longitude"),
        birth_args.get("birth_latitude"),
    )
    birth_args["birth_longitude"] = eff_lon
    birth_args["birth_latitude"] = eff_lat
    if birth_args.get("birth_clock_basis", "civil") == "civil":
        birth_args["use_true_solar_time"] = False
    birth = build_astro_birth_info(**birth_args)

    target_timezone = birth.timezone if analysis_timezone is None else analysis_timezone
    zone = parse_timezone_name(target_timezone)
    need_now = (
        analysis_year is None
        or (analysis_month is None and analysis_year is None)
        or (analysis_day is None and analysis_year is None and analysis_month is None)
    )
    now = (
        current_datetime(zone, target_timezone, issue_path="analysis_timezone")
        if need_now
        else None
    )
    if analysis_year is None:
        assert now is not None
        year = now.year
    else:
        year = analysis_year
    month = (
        analysis_month
        if analysis_month is not None
        else (1 if analysis_year is not None else now.month)  # type: ignore[union-attr]
    )
    day = (
        analysis_day
        if analysis_day is not None
        else (
            1
            if analysis_year is not None or analysis_month is not None
            else now.day  # type: ignore[union-attr]
        )
    )
    analysis = resolve_civil_clock(
        datetime(year, month, day, analysis_hour or 0, analysis_minute or 0),
        target_timezone,
        explicit_offset=analysis_utc_offset,
        offset_field="analysis_utc_offset",
        timezone_field="analysis_timezone",
    )

    pos = positions(
        birth,
        ayanamsa=ayanamsa,
        node_mode=node_mode,
        ephemeris_policy=ephemeris_policy,
    )
    moon_lon = pos["longitudes"]["moon"]
    sampled_models: set[str] = {
        str(m) for m in (pos.get("ephemeris_models") or ()) if isinstance(m, str) and m
    }

    result = vimshottari(
        birth.effective_utc_calendar,
        moon_lon,
        analysis,
        year_basis=year_basis,
        dasha_depth=dasha_depth,
        window_start=window_start,
        window_end=window_end,
    )
    if birth_time_uncertainty_minutes is None:
        result["birth_time_sensitivity"] = {
            "status": "not_assessed",
            "uncertainty_minutes": None,
        }
    else:
        offsets = uncertainty_sample_offsets(birth_time_uncertainty_minutes)
        grid = DashaGrid(
            analysis,
            year_basis,
            None,
            dasha_depth,
            uncertainty_minutes=birth_time_uncertainty_minutes,
        )
        base_tt = birth.time_scales.tt
        if base_tt is None:
            raise ValueError("印占不以缺失的 TT 时间尺度计算星位。")
        for off in offsets:
            if off == 0.0:
                grid.observe_moon(0.0, moon_lon)
            else:
                s_moment = PhysicalEpoch.from_tt(
                    TTInstant(base_tt.days + Fraction(off) / 86400)
                )
                sample = moon_longitude(
                    birth,
                    moment=s_moment,
                    ayanamsa=ayanamsa,
                    ephemeris_policy=ephemeris_policy,
                )
                sample_model = sample.get("ephemeris_model")
                if isinstance(sample_model, str) and sample_model:
                    sampled_models.add(sample_model)
                grid.observe_moon(off, sample["moon_longitude"])
        result["birth_time_sensitivity"] = grid.result()

    summary_model, sorted_models = summarize_observed_models(
        [*pos.get("ephemeris_models", ()), *sampled_models]
    )
    downgraded_models = [m for m in sorted_models if is_downgraded_ephemeris_model(m)]
    effective_model = downgraded_models[0] if downgraded_models else summary_model
    output: dict[str, Any] = {
        **result,
        "ephemeris_model": effective_model,
        "ephemeris_models": sorted_models,
        **(
            {
                "clock_precision_note": "analysis_hour_and_minute_omitted_using_local_midnight_anchor"
            }
            if analysis_year is not None
            and analysis_hour is None
            and analysis_minute is None
            else {}
        ),
        "analysis_context": {
            "analysis_datetime": analysis.isoformat(),
            "timezone": target_timezone,
            "ayanamsa": ayanamsa,
        },
        "person_info": {
            "name": birth.name,
            "birth_datetime": birth.local_isoformat,
            "utc_datetime": birth.utc_isoformat,
            "birth_timezone": birth.timezone,
            "birth_longitude": birth.longitude,
            "birth_latitude": birth.latitude,
            "birth_place": birth.birth_place,
            "location_source": location_source,
        },
    }
    output["yogini"] = yogini_dasha(
        birth.effective_utc_calendar,
        moon_lon,
        analysis,
        year_basis=year_basis,
        window_start=window_start,
        window_end=window_end,
    )
    output["ashtottari"] = ashtottari_dasha(
        birth.effective_utc_calendar,
        moon_lon,
        analysis,
        year_basis=year_basis,
        window_start=window_start,
        window_end=window_end,
        longitudes=pos["longitudes"],
        ascendant=pos["ascendant"],
    )
    output["chara"] = chara_dasha(
        birth.effective_utc_calendar,
        pos["longitudes"],
        pos["ascendant"],
        analysis,
        year_basis=year_basis,
        window_start=window_start,
        window_end=window_end,
    )
    return output
