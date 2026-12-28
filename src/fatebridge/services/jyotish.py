"""Standalone Jyotish (Vedic chart & Dasha) service orchestration."""

from __future__ import annotations

from datetime import datetime, timezone
from fractions import Fraction
from typing import Any, Literal, TypedDict, cast

from pydantic import JsonValue
from typing_extensions import Required, Unpack

from fatebridge.core.astro.astrology_tables import SIGN_LABELS_ZH, SIGNS
from fatebridge.core.astro.birth import (
    AstroBirthInfo,
    GeocentricBirthInfo,
    build_astro_birth_info,
    build_geocentric_birth_info,
    require_resolved_birth_timezone,
)
from fatebridge.core.astro.geometry import normalize_angle
from fatebridge.core.astro.physical_epoch import PhysicalEpoch
from fatebridge.core.astro.profiles import summarize_observed_models
from fatebridge.core.astro.tt_epoch import TTInstant
from fatebridge.core.execution_context import current_datetime
from fatebridge.core.jyotish.dasha import (
    DashaGrid,
    ashtottari_dasha,
    chara_dasha,
    nakshatra,
    vimshottari,
    yogini_dasha,
)
from fatebridge.core.jyotish.ephemeris import (
    moon_longitude,
    positions,
    uncertainty_sample_offsets,
)
from fatebridge.core.jyotish.jyotish import RULESET, build_india
from fatebridge.core.jyotish.vargas import GRAHAS
from fatebridge.core.solar_model_policy import is_downgraded_ephemeris_model
from fatebridge.utils.birth_time_window import sample_window_times
from fatebridge.utils.civil_clock import resolve_civil_clock, resolve_civil_day_probes
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.house_systems import (
    normalize_offline_zodiac_code,
    resolve_offline_house_code,
)
from fatebridge.utils.places import (
    DEFAULT_BIRTH_TIMEZONE,
    resolve_birth_place_context,
)
from fatebridge.utils.timezones import parse_timezone_name


def _resolve_jyotish_location(
    birth_place: str | None,
    birth_longitude: float | None,
    birth_latitude: float | None,
    *,
    require_coordinates: bool,
) -> tuple[float | None, float | None, str]:
    place_text = (birth_place or "").strip()
    has_place = bool(place_text and place_text != "未提供")
    if (birth_longitude is None) != (birth_latitude is None):
        if has_place:
            place_ctx = resolve_birth_place_context(birth_place)
            eff_lon = (
                birth_longitude if birth_longitude is not None else place_ctx.longitude
            )
            eff_lat = (
                birth_latitude if birth_latitude is not None else place_ctx.latitude
            )
            if eff_lon is not None and eff_lat is not None:
                return eff_lon, eff_lat, "birth_place"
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
    if has_place:
        place_ctx = resolve_birth_place_context(birth_place)
        if place_ctx.longitude is not None and place_ctx.latitude is not None:
            return place_ctx.longitude, place_ctx.latitude, "birth_place"
    if require_coordinates:
        msg = "印占星盘需要 birth_longitude / birth_latitude，或提供 FateBridge 支持的 birth_place 以自动补全坐标。"
        raise ParameterError(
            msg,
            [
                {
                    "path": "birth_longitude",
                    "code": "missing_coordinates",
                    "message": msg,
                }
            ],
        )
    return None, None, "omitted"


def _build_jyotish_carrier(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_minute: int = 0,
    birth_second: int | None = 0,
    name: str | None = None,
    birth_place: str | None = None,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    eff_lon: float | None = None,
    eff_lat: float | None = None,
    solar_clock_ephemeris_policy: str = "auto",
    resolved_local_datetime: datetime | None = None,
) -> AstroBirthInfo | GeocentricBirthInfo:
    if eff_lon is not None and eff_lat is not None:
        return build_astro_birth_info(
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
            solar_clock_ephemeris_policy=solar_clock_ephemeris_policy,
            require_resolved_timezone=True,
            resolved_local_datetime=resolved_local_datetime,
        )
    return build_geocentric_birth_info(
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
        require_resolved_timezone=True,
        resolved_local_datetime=resolved_local_datetime,
    )


def _jyotish_longitude_range(longitudes: list[float]) -> dict[str, float]:
    base = longitudes[0]
    rel = [((lon - base + 180.0) % 360.0) - 180.0 for lon in longitudes]
    return {
        "start": longitudes[0],
        "end": longitudes[-1],
        "min": normalize_angle(base + min(rel)),
        "max": normalize_angle(base + max(rel)),
        "span_degrees": round(max(rel) - min(rel), 6),
    }


_UNKNOWN_DAY_PROBE_TIMES: tuple[tuple[int, int, int], ...] = tuple(
    (hour, 0, 0) for hour in range(0, 24, 2)
) + (
    (23, 59, 59),
)


def _calculate_unknown_birth_time_vedic_chart(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    name: str | None,
    birth_place: str | None,
    birth_timezone: str | None,
    birth_utc_offset: str | None,
    eff_lon: float | None,
    eff_lat: float | None,
    location_source: str,
    ayanamsa: str,
    node_mode: str,
    ephemeris_policy: str,
    probe_times: tuple[tuple[int, int, int], ...] = _UNKNOWN_DAY_PROBE_TIMES,
    birth_time_window: list[str] | None = None,
) -> dict[str, object]:
    place_ctx = resolve_birth_place_context(birth_place)
    tz_name = birth_timezone or place_ctx.timezone or "UTC"
    tz_source = (
        "birth_timezone"
        if birth_timezone
        else "birth_place" if place_ctx.timezone else "default_utc"
    )
    require_resolved_birth_timezone(tz_source)
    resolved_lon = eff_lon if eff_lon is not None else place_ctx.longitude
    resolved_lat = eff_lat if eff_lat is not None else place_ctx.latitude
    probes = resolve_civil_day_probes(
        birth_year,
        birth_month,
        birth_day,
        tz_name,
        probe_times,
        explicit_offset=birth_utc_offset,
    )
    sample_births: list[AstroBirthInfo | GeocentricBirthInfo] = []
    sample_positions: list[dict[str, object]] = []
    for _, local_dt in probes:
        b_info = _build_jyotish_carrier(
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            birth_hour=local_dt.hour,
            birth_minute=local_dt.minute,
            birth_second=local_dt.second,
            name=name,
            birth_place=birth_place,
            birth_timezone=tz_name,
            birth_utc_offset=None,
            eff_lon=resolved_lon,
            eff_lat=resolved_lat,
            resolved_local_datetime=local_dt,
        )
        pos = positions(
            b_info,
            ayanamsa=ayanamsa,
            node_mode=node_mode,
            ephemeris_policy=ephemeris_policy,
            cheshta_model="unadjudicated",
        )
        sample_births.append(b_info)
        sample_positions.append(pos)

    planet_records: list[dict[str, object]] = []
    moon_nakshatra_candidates: list[dict[str, object]] = []
    for graha in GRAHAS:
        lons: list[float] = []
        for pos in sample_positions:
            longitudes_map = pos["longitudes"]
            assert isinstance(longitudes_map, dict)
            val = longitudes_map[graha]
            assert isinstance(val, (int, float))
            lons.append(float(val))
        lon_range = _jyotish_longitude_range(lons)
        rashi_candidates: list[str] = []
        nak_candidates: list[dict[str, object]] = []
        seen_nak_names: dict[str, dict[str, object]] = {}
        for lon in lons:
            sign = SIGNS[int(normalize_angle(lon) // 30)]
            if sign not in rashi_candidates:
                rashi_candidates.append(sign)
            nk = nakshatra(lon)
            nk_name = str(nk["name"])
            if nk_name not in seen_nak_names:
                entry: dict[str, object] = {
                    "index": nk["index"],
                    "name": nk_name,
                    "lord": nk["lord"],
                    "padas": [int(nk["pada"])],
                }
                seen_nak_names[nk_name] = entry
                nak_candidates.append(entry)
            else:
                padas = seen_nak_names[nk_name]["padas"]
                assert isinstance(padas, list)
                pada = int(nk["pada"])
                if pada not in padas:
                    padas.append(pada)
        rashi_invariant = len(rashi_candidates) == 1
        nak_invariant = len(nak_candidates) == 1
        invariant_sign = rashi_candidates[0] if rashi_invariant else None
        if graha == "moon":
            moon_nakshatra_candidates = nak_candidates
        planet_records.append(
            {
                "id": graha,
                "longitude": None,
                "longitude_range": lon_range,
                "sign": invariant_sign,
                "sign_zh": SIGN_LABELS_ZH[invariant_sign] if invariant_sign else None,
                "rashi_invariant": rashi_invariant,
                "rashi_candidates": rashi_candidates,
                "nakshatra_invariant": nak_invariant,
                "nakshatra_candidates": nak_candidates,
                "house": None,
                "ascendant_resolved": False,
                "status": (
                    "rashi_invariant" if rashi_invariant else "time_sensitive_rashi"
                ),
            }
        )

    moon_nakshatra_invariant = len(moon_nakshatra_candidates) == 1
    moon_nakshatra = (
        str(moon_nakshatra_candidates[0]["name"]) if moon_nakshatra_invariant else None
    )
    unavailable_fields = [
        "ascendant",
        "rising_nakshatra",
        "houses",
        "bhava_chalit",
        "divisional_charts",
        "d2",
        "d3",
        "d4",
        "d7",
        "d9",
        "d10",
        "d12",
        "d16",
        "d20",
        "d24",
        "d27",
        "d30",
        "d40",
        "d45",
        "d60",
        "strengths",
        "ashtakavarga",
        "yogas",
        "chara_karakas",
        "arudha_padas",
        "upagrahas",
        "panchanga",
    ]
    if moon_nakshatra is None:
        unavailable_fields.append("moon_nakshatra")

    first_pos = sample_positions[0]
    return {
        "status": "partial",
        "ruleset_id": RULESET,
        "ayanamsa": ayanamsa,
        "ayanamsa_degrees": first_pos["ayanamsa_degrees"],
        "moon_nakshatra": moon_nakshatra,
        "moon_nakshatra_invariant": moon_nakshatra_invariant,
        "moon_nakshatra_candidates": moon_nakshatra_candidates,
        "rising_nakshatra": None,
        "rising_nakshatra_status": (
            "unavailable_birth_time_window"
            if birth_time_window is not None
            else "unavailable_birth_time_unknown"
        ),
        "ascendant_status": (
            "unavailable_birth_time_window"
            if birth_time_window is not None
            else "unavailable_birth_time_unknown"
        ),
        "sampling_policy": (
            f"birth_time_window_{birth_time_window[0]}_{birth_time_window[1]}"
            if birth_time_window is not None
            else "civil_day_2h_grid_plus_235959"
        ),
        "evaluated_instants": [b.local_isoformat for b in sample_births],
        "unavailable_fields": unavailable_fields,
        **(
            {
                "birth_time_window": {
                    "window": list(birth_time_window),
                    "sample_count": len(sample_births),
                },
                "coverage": {
                    "mode": "birth_time_window",
                    "window": list(birth_time_window),
                    "sample_count": len(sample_births),
                },
            }
            if birth_time_window is not None
            else {
                "coverage": {
                    "mode": "birth_time_unknown",
                    "sample_count": len(sample_births),
                }
            }
        ),
        "profile": {
            "engine": "swisseph_api",
            "zodiac": "sidereal",
            "ayanamsa": ayanamsa,
            "ayanamsa_id": first_pos["ayanamsa_id"],
            "house_system": "whole_sign",
            "node_mode": node_mode,
            "ascendant_status": "unavailable_birth_time_unknown",
            "ascendant_resolved": False,
            "swisseph_version": first_pos["swisseph_version"],
            "ephemeris_model": first_pos["ephemeris_model"],
            "ephemeris_models": first_pos["ephemeris_models"],
        },
        "planets": planet_records,
        "houses": None,
        "charts": {
            "d1": {
                "division": 1,
                "method": "parashari_rashi_without_lagna",
                "ascendant_status": "unavailable_birth_time_unknown",
                "ascendant_resolved": False,
                "ascendant": None,
                "houses": None,
                "planets": planet_records,
            }
        },
        "bhava_chalit": None,
        "strengths": None,
        "ashtakavarga": None,
        "yogas": None,
        "chara_karakas": None,
        "arudha_padas": None,
        "upagrahas": None,
        "panchanga": None,
        "person_info": {
            "name": sample_births[0].name,
            "birth_datetime": (
                f"{birth_year:04d}-{birth_month:02d}-{birth_day:02d} "
                f"({f'{birth_time_window[0]}-{birth_time_window[1]}' if birth_time_window is not None else 'birth_time_unknown'})"
            ),
            "utc_datetime": None,
            "birth_timezone": sample_births[0].timezone,
            "birth_longitude": resolved_lon,
            "birth_latitude": resolved_lat,
            "birth_place": sample_births[0].birth_place,
            "location_source": location_source,
        },
    }


def calculate_vedic_chart(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int | None = None,
    birth_time_unknown: bool = False,
    birth_time_window: list[str] | None = None,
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
    pts: tuple[tuple[int, int, int], ...] = ()
    exact_window_meta: dict[str, object] | None = None
    if birth_time_window is not None:
        if birth_time_uncertainty_minutes is not None:
            raise ParameterError(
                "birth_time_window 不能同时指定 birth_time_uncertainty_minutes",
                [
                    {
                        "path": "birth_time_window",
                        "code": "conflicting_birth_time_window",
                    }
                ],
            )
        pts = tuple(
            (h, m, 0)
            for h, m in sample_window_times(
                birth_time_window[0], birth_time_window[1], step_minutes=30
            )
        )
    eff_lon, eff_lat, location_source = _resolve_jyotish_location(
        birth_place,
        birth_longitude,
        birth_latitude,
        require_coordinates=not birth_time_unknown and len(pts) <= 1,
    )
    if birth_time_window is not None:
        if len(pts) > 1:
            return _calculate_unknown_birth_time_vedic_chart(
                birth_year=birth_year,
                birth_month=birth_month,
                birth_day=birth_day,
                name=name,
                birth_place=birth_place,
                birth_timezone=birth_timezone,
                birth_utc_offset=birth_utc_offset,
                eff_lon=eff_lon,
                eff_lat=eff_lat,
                location_source=location_source,
                ayanamsa=ayanamsa,
                node_mode=node_mode,
                ephemeris_policy=ephemeris_policy,
                probe_times=pts,
                birth_time_window=birth_time_window,
            )
        birth_hour, birth_minute, birth_second = pts[0]
        exact_window_meta = {
            "status": "complete",
            "birth_time_window": {"window": list(birth_time_window), "sample_count": 1},
            "coverage": {
                "mode": "birth_time_window",
                "window": list(birth_time_window),
                "sample_count": 1,
            },
        }
    if birth_time_unknown:
        if birth_time_uncertainty_minutes is not None:
            raise ParameterError(
                "birth_time_unknown=True 时不能同时指定 birth_time_uncertainty_minutes",
                [
                    {
                        "path": "birth_time_uncertainty_minutes",
                        "code": "conflicting_uncertainty_with_unknown_birth_time",
                    }
                ],
            )
        return _calculate_unknown_birth_time_vedic_chart(
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            name=name,
            birth_place=birth_place,
            birth_timezone=birth_timezone,
            birth_utc_offset=birth_utc_offset,
            eff_lon=eff_lon,
            eff_lat=eff_lat,
            location_source=location_source,
            ayanamsa=ayanamsa,
            node_mode=node_mode,
            ephemeris_policy=ephemeris_policy,
        )
    if birth_hour is None:
        raise ParameterError(
            "缺少出生时辰 birth_hour；如确实未知请显式设置 birth_time_unknown=True",
            [{"path": "birth_hour", "code": "missing_birth_hour"}],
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
        **(exact_window_meta or {}),
    }


class VimshottariBirthArguments(TypedDict, total=False):
    birth_year: Required[int]
    birth_month: Required[int]
    birth_day: Required[int]
    birth_hour: int | None
    birth_minute: int
    birth_second: int | None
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
    birth_time_unknown: bool
    birth_time_window: list[str] | None


def _sampled_dasha_facts(
    samples: list[dict[str, JsonValue]], unavailable: set[str], *, view: str = ""
) -> dict[str, JsonValue]:
    """Retain sampled agreement and align timeline rows by period identity."""
    facts: dict[str, JsonValue] = {}
    prefix = f"{view}." if view else ""
    identity = "sign" if view == "chara" else "lord"
    for field in dict.fromkeys(field for sample in samples for field in sample):
        values = [sample.get(field) for sample in samples]
        path = f"{prefix}{field}"
        if field == "timeline":
            timelines = cast(list[list[dict[str, JsonValue]]], values)
            sequences = {
                tuple(row[identity] for row in timeline) for timeline in timelines
            }
            if len(sequences) == 1:
                facts[field] = [
                    _sampled_dasha_facts(list(rows), unavailable, view=f"{path}.*")
                    for rows in zip(*timelines)
                ]
                continue
        elif field in {"current_major", "current_sub"}:
            periods = cast(list[dict[str, str] | None], values)
            chains = {
                (
                    (cast(dict[str, str] | None, sample["current_major"]) or {}).get(
                        identity
                    ),
                    (row or {}).get(identity),
                )
                for sample, row in zip(samples, periods)
            }
            if len(chains) > 1:
                facts[field] = None
                unavailable.add(path)
                continue

        first = values[0]
        if all(value == first for value in values[1:]):
            facts[field] = first
        elif field in {
            "seed",
            "birth_balance",
            "timeline_scope",
            "current_major",
            "current_sub",
            "applicability_evidence",
        } and all(isinstance(value, dict) for value in values):
            facts[field] = _sampled_dasha_facts(
                cast(list[dict[str, JsonValue]], values), unavailable, view=path
            )
        else:
            facts[field] = None
            unavailable.add(path)
    return facts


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
    eff_lon, eff_lat, location_source = _resolve_jyotish_location(
        birth_args.get("birth_place"),
        birth_args.get("birth_longitude"),
        birth_args.get("birth_latitude"),
        require_coordinates=False,
    )
    window = birth_args.get("birth_time_window")
    unknown_hour = bool(birth_args.get("birth_time_unknown", False))
    if window is not None or unknown_hour:
        if birth_time_uncertainty_minutes is not None:
            raise ParameterError(
                (
                    "birth_time_window 不能同时指定 birth_time_uncertainty_minutes"
                    if window is not None
                    else "birth_time_unknown=True 时不能同时指定 birth_time_uncertainty_minutes"
                ),
                [
                    {
                        "path": (
                            "birth_time_window"
                            if window is not None
                            else "birth_time_uncertainty_minutes"
                        ),
                        "code": (
                            "conflicting_birth_time_window"
                            if window is not None
                            else "conflicting_uncertainty_with_unknown_birth_time"
                        ),
                    }
                ],
            )
        if window is not None:
            pts: tuple[tuple[int, int, int], ...] = tuple(
                (h, m, 0)
                for h, m in sample_window_times(window[0], window[1], step_minutes=30)
            )
            if len(pts) == 1:
                single_args: dict[str, Any] = {
                    k: v
                    for k, v in birth_args.items()
                    if k not in {"birth_time_window", "birth_time_unknown"}
                }
                single_args["birth_hour"] = pts[0][0]
                single_args["birth_minute"] = pts[0][1]
                single_args["birth_second"] = 0
                out_single = calculate_vimshottari(
                    analysis_timezone=analysis_timezone,
                    analysis_utc_offset=analysis_utc_offset,
                    analysis_year=analysis_year,
                    analysis_month=analysis_month,
                    analysis_day=analysis_day,
                    analysis_hour=analysis_hour,
                    analysis_minute=analysis_minute,
                    year_basis=year_basis,
                    dasha_depth=dasha_depth,
                    ayanamsa=ayanamsa,
                    node_mode=node_mode,
                    ephemeris_policy=ephemeris_policy,
                    window_start=window_start,
                    window_end=window_end,
                    birth_time_uncertainty_minutes=None,
                    house_system=house_system,
                    zodiac_type=zodiac_type,
                    gender=gender,
                    **single_args,
                )
                out_single["birth_time_window"] = {
                    "window": list(window),
                    "sample_count": 1,
                }
                if out_single.get("coverage") is None:
                    out_single["coverage"] = {
                        "mode": "birth_time_window",
                        "window": list(window),
                        "sample_count": 1,
                    }
                return out_single
        else:
            pts = _UNKNOWN_DAY_PROBE_TIMES

        place_ctx = resolve_birth_place_context(birth_args.get("birth_place"))
        tz_name = birth_args.get("birth_timezone") or place_ctx.timezone or "UTC"
        tz_src = (
            "birth_timezone"
            if birth_args.get("birth_timezone")
            else "birth_place" if place_ctx.timezone else "default_utc"
        )
        require_resolved_birth_timezone(tz_src)
        probes = resolve_civil_day_probes(
            int(birth_args["birth_year"]),
            int(birth_args["birth_month"]),
            int(birth_args["birth_day"]),
            tz_name,
            pts,
            explicit_offset=birth_args.get("birth_utc_offset"),
        )
        probe_carriers: list[AstroBirthInfo | GeocentricBirthInfo] = []
        probe_positions: list[dict[str, Any]] = []
        for _, local_dt in probes:
            carrier = _build_jyotish_carrier(
                birth_year=int(birth_args["birth_year"]),
                birth_month=int(birth_args["birth_month"]),
                birth_day=int(birth_args["birth_day"]),
                birth_hour=local_dt.hour,
                birth_minute=local_dt.minute,
                birth_second=local_dt.second,
                name=birth_args.get("name"),
                birth_place=birth_args.get("birth_place"),
                birth_timezone=tz_name,
                birth_utc_offset=None,
                eff_lon=eff_lon,
                eff_lat=eff_lat,
                solar_clock_ephemeris_policy=ephemeris_policy,
                resolved_local_datetime=local_dt,
            )
            probe_carriers.append(carrier)
            probe_positions.append(
                positions(
                    carrier,
                    ayanamsa=ayanamsa,
                    node_mode=node_mode,
                    ephemeris_policy=ephemeris_policy,
                    cheshta_model="unadjudicated",
                )
            )
        birth_metadata = probe_carriers[0]
        target_timezone = (
            birth_metadata.timezone if analysis_timezone is None else analysis_timezone
        )
        zone = parse_timezone_name(target_timezone)
        need_now = (
            analysis_year is None
            or (analysis_month is None and analysis_year is None)
            or (
                analysis_day is None
                and analysis_year is None
                and analysis_month is None
            )
        )
        now = (
            current_datetime(zone, target_timezone, issue_path="analysis_timezone")
            if need_now
            else None
        )
        y_val = now.year if analysis_year is None else analysis_year  # type: ignore[union-attr]
        m_val = (
            analysis_month
            if analysis_month is not None
            else (1 if analysis_year is not None else now.month)  # type: ignore[union-attr]
        )
        d_val = (
            analysis_day
            if analysis_day is not None
            else (
                1
                if analysis_year is not None or analysis_month is not None
                else now.day  # type: ignore[union-attr]
            )
        )
        analysis_dt = resolve_civil_clock(
            datetime(y_val, m_val, d_val, analysis_hour or 0, analysis_minute or 0),
            target_timezone,
            explicit_offset=analysis_utc_offset,
            offset_field="analysis_utc_offset",
            timezone_field="analysis_timezone",
        )
        analysis_utc = analysis_dt.astimezone(timezone.utc)
        valid_pairs = [
            (c, p)
            for c, p in zip(probe_carriers, probe_positions)
            if (b_utc := c.effective_utc_calendar.as_datetime()) is not None
            and b_utc <= analysis_utc
        ]
        if not valid_pairs:
            raise ParameterError(
                "所选出生时辰或范围晚于大运推算目标时刻。",
                [{"path": "analysis_date", "code": "target_precedes_birth"}],
            )
        probe_carriers = [c for c, _ in valid_pairs]
        probe_positions = [p for _, p in valid_pairs]
        probe_dashas = [
            vimshottari(
                c.effective_utc_calendar,
                float(p["longitudes"]["moon"]),
                analysis_dt,
                year_basis=year_basis,
                dasha_depth=dasha_depth,
                window_start=window_start,
                window_end=window_end,
            )
            for c, p in zip(probe_carriers, probe_positions)
        ]
        unavailable: set[str] = set()
        sampled_dasha = _sampled_dasha_facts(probe_dashas, unavailable)
        asc_signs = {
            int(p["ascendant"] // 30.0) if p["ascendant"] is not None else None
            for p in probe_positions
        }
        same_ascendant_sign = len(asc_signs) == 1 and None not in asc_signs
        all_models: set[str] = set()
        for p in probe_positions:
            for mod in p.get("ephemeris_models") or ():
                if isinstance(mod, str) and mod:
                    all_models.add(mod)
        sum_model, sorted_mods = summarize_observed_models(list(all_models))
        down_mods = [m for m in sorted_mods if is_downgraded_ephemeris_model(m)]
        eff_mod = down_mods[0] if down_mods else sum_model

        probe_yoginis = [
            yogini_dasha(
                c.effective_utc_calendar,
                float(p["longitudes"]["moon"]),
                analysis_dt,
                year_basis=year_basis,
                window_start=window_start,
                window_end=window_end,
            )
            for c, p in zip(probe_carriers, probe_positions)
        ]
        yogini_out = _sampled_dasha_facts(probe_yoginis, unavailable, view="yogini")

        probe_ash = [
            ashtottari_dasha(
                c.effective_utc_calendar,
                float(p["longitudes"]["moon"]),
                analysis_dt,
                year_basis=year_basis,
                window_start=window_start,
                window_end=window_end,
                longitudes=p["longitudes"],
                ascendant=p["ascendant"] if same_ascendant_sign else None,
            )
            for c, p in zip(probe_carriers, probe_positions)
        ]
        ash_out = _sampled_dasha_facts(probe_ash, unavailable, view="ashtottari")
        if ash_out["applicable"] is None:
            unavailable.add("ashtottari.applicable")
        chara_out = None
        if same_ascendant_sign:
            probe_charas = [
                chara_dasha(
                    c.effective_utc_calendar,
                    p["longitudes"],
                    p["ascendant"],
                    analysis_dt,
                    year_basis=year_basis,
                    window_start=window_start,
                    window_end=window_end,
                )
                for c, p in zip(probe_carriers, probe_positions)
            ]
            chara_out = _sampled_dasha_facts(probe_charas, unavailable, view="chara")
        else:
            unavailable.add("chara")

        sample_count = len(probe_carriers)
        window_coverage = {"window": list(window)} if window is not None else {}
        sample_coverage = {
            "mode": "birth_time_window" if window is not None else "birth_time_unknown",
            "sample_count": sample_count,
            "stability_basis": "sampled_instants",
            **window_coverage,
        }
        birth_lords = list(
            dict.fromkeys(sample["birth_balance"]["lord"] for sample in probe_dashas)
        )
        major_lords = list(
            dict.fromkeys(sample["current_major"]["lord"] for sample in probe_dashas)
        )
        sub_lords = list(
            dict.fromkeys(
                f"{sample['current_major']['lord']}/{sample['current_sub']['lord']}"
                for sample in probe_dashas
            )
        )
        candidates = {
            "birth_lord_candidates": birth_lords,
            "current_major_candidates": major_lords,
            "current_sub_candidates": sub_lords,
            "seed_nakshatra_candidates": list(
                dict.fromkeys(sample["seed"]["name"] for sample in probe_dashas)
            ),
            "seed_pada_candidates": list(
                dict.fromkeys(sample["seed"]["pada"] for sample in probe_dashas)
            ),
        }
        return {
            **sampled_dasha,
            "status": "partial",
            "unavailable_fields": sorted(unavailable),
            **(
                {
                    "birth_time_window": {
                        **window_coverage,
                        "sample_count": sample_count,
                    },
                }
                if window is not None
                else {}
            ),
            "coverage": {
                **sample_coverage,
                **candidates,
                "evaluated_instants": [
                    carrier.local_isoformat for carrier in probe_carriers
                ],
                "birth_lord_stable_in_samples": len(birth_lords) == 1,
                "current_major_stable_in_samples": len(major_lords) == 1,
                "current_sub_stable_in_samples": len(sub_lords) == 1,
            },
            "birth_time_sensitivity": {
                "status": "assessed",
                **sample_coverage,
                **candidates,
            },
            "ephemeris_model": eff_mod,
            "ephemeris_models": sorted_mods,
            "analysis_context": {
                "analysis_datetime": analysis_dt.isoformat(),
                "timezone": target_timezone,
                "ayanamsa": ayanamsa,
            },
            "person_info": {
                "name": birth_metadata.name,
                "birth_datetime": (
                    f"{int(birth_args['birth_year']):04d}-{int(birth_args['birth_month']):02d}-{int(birth_args['birth_day']):02d} "
                    f"({f'{window[0]}-{window[1]}' if window is not None else 'birth_time_unknown'})"
                ),
                "utc_datetime": None,
                "birth_timezone": birth_metadata.timezone,
                "birth_longitude": eff_lon,
                "birth_latitude": eff_lat,
                "birth_place": birth_metadata.birth_place,
                "location_source": location_source,
            },
            "yogini": yogini_out,
            "ashtottari": ash_out,
            "chara": chara_out,
        }

    raw_hour = birth_args.get("birth_hour")
    if raw_hour is None:
        raise ParameterError(
            "缺少出生时辰 birth_hour；如仅知大概时段请提供 birth_time_window",
            [{"path": "birth_hour", "code": "missing_birth_hour"}],
        )
    birth: AstroBirthInfo | GeocentricBirthInfo = _build_jyotish_carrier(
        birth_year=int(birth_args["birth_year"]),
        birth_month=int(birth_args["birth_month"]),
        birth_day=int(birth_args["birth_day"]),
        birth_hour=int(raw_hour),
        birth_minute=int(birth_args.get("birth_minute", 0)),
        birth_second=birth_args.get("birth_second", 0),
        name=birth_args.get("name"),
        birth_place=birth_args.get("birth_place"),
        birth_timezone=birth_args.get("birth_timezone"),
        birth_utc_offset=birth_args.get("birth_utc_offset"),
        eff_lon=eff_lon,
        eff_lat=eff_lat,
        solar_clock_ephemeris_policy=ephemeris_policy,
    )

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
    has_coords = isinstance(birth, AstroBirthInfo)
    asc_usable = (
        has_coords
        and bool(pos.get("ascendant_resolved", True))
        and pos["ascendant"] is not None
    )
    polar_unresolved = has_coords and not asc_usable
    output: dict[str, object] = {
        **result,
        "status": "complete" if asc_usable else "partial",
        "ephemeris_model": effective_model,
        "ephemeris_models": sorted_models,
        **(
            {
                "unavailable_fields": ["chara", "ashtottari.applicable"],
                "coverage": {
                    "mode": (
                        "polar_ascendant_unresolved"
                        if polar_unresolved
                        else "missing_coordinates"
                    ),
                    "omitted": ["chara", "ashtottari.applicable"],
                },
            }
            if not asc_usable
            else {}
        ),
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
            "birth_longitude": (
                birth.longitude if isinstance(birth, AstroBirthInfo) else None
            ),
            "birth_latitude": (
                birth.latitude if isinstance(birth, AstroBirthInfo) else None
            ),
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
        ascendant=pos["ascendant"] if asc_usable else None,
    )
    output["chara"] = (
        chara_dasha(
            birth.effective_utc_calendar,
            pos["longitudes"],
            pos["ascendant"],
            analysis,
            year_basis=year_basis,
            window_start=window_start,
            window_end=window_end,
        )
        if asc_usable
        else None
    )
    return output
