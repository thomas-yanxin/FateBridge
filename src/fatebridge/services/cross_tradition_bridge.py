"""Cross-tradition Subject Profile and Relationship Compatibility bridge services."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal, cast

from pydantic import JsonValue

from fatebridge.core.psychometrics.compare import (
    PsychometricScale,
    compare_psychometrics,
)
from fatebridge.core.psychometrics.enneagram import score_enneagram
from fatebridge.core.psychometrics.ipip_big_five import score_ipip_big_five
from fatebridge.core.psychometrics.jungian_type import score_jungian_type
from fatebridge.core.psychometrics.romantic_competence import score_romantic_competence
from fatebridge.core.requests.cross_tradition import (
    CompatibilityTradition,
    ProfileTradition,
)
from fatebridge.services.astrology import (
    calculate_core_chart_analysis,
    calculate_relative_chart_analysis,
)
from fatebridge.services.bazi import calculate_bazi_birth
from fatebridge.services.birth_context import build_person_info
from fatebridge.services.compatibility import (
    calculate_compatibility_analysis,
    calculate_vedic_compatibility,
    calculate_ziwei_compatibility,
)
from fatebridge.services.human_design import calculate_human_design
from fatebridge.services.jyotish import calculate_vedic_chart
from fatebridge.services.sukuyo import calculate_sukuyo_compatibility
from fatebridge.services.ziwei import calculate_ziwei_birth
from fatebridge.utils.birth_input import Gender, PersonInfo, canonical_gender
from fatebridge.utils.birth_time_window import sample_window_times
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.places import resolve_birth_place_context

_PSYCHOMETRIC_SCALE_ORDER: tuple[PsychometricScale, ...] = (
    "ipip_big_five",
    "jungian_type",
    "romantic_competence",
    "enneagram",
)


def _as_dict(value: object) -> dict[str, JsonValue]:
    return dict(value) if isinstance(value, Mapping) else {}


def _as_list(value: object) -> list[JsonValue]:
    return list(value) if isinstance(value, list) else []


def _collect_ephemeris_models(payload: Mapping[str, object], out: set[str]) -> None:
    for key in ("ephemeris_model", "solar_ephemeris_model"):
        val = payload.get(key)
        if isinstance(val, str) and val:
            out.add(val)
    for key in ("ephemeris_models", "ephemeris_models_observed"):
        coll = payload.get(key)
        if isinstance(coll, Sequence) and not isinstance(coll, (str, bytes)):
            for item in coll:
                if isinstance(item, str) and item:
                    out.add(item)
    for nested_key in (
        "chart_profile",
        "relationship_profile",
        "profile",
        "provenance",
    ):
        nested = payload.get(nested_key)
        if isinstance(nested, Mapping):
            _collect_ephemeris_models(nested, out)


def _resolve_party_location(
    *,
    birth_place: str | None,
    birth_timezone: str | None,
    birth_longitude: float | None,
    birth_latitude: float | None,
) -> tuple[str | None, float | None, float | None]:
    place_ctx = resolve_birth_place_context(birth_place)
    eff_tz = (
        birth_timezone.strip()
        if isinstance(birth_timezone, str) and birth_timezone.strip()
        else place_ctx.timezone
    )
    eff_lon = birth_longitude if birth_longitude is not None else place_ctx.longitude
    eff_lat = birth_latitude if birth_latitude is not None else place_ctx.latitude
    return eff_tz, eff_lon, eff_lat


def _has_single_window_sample(birth_time_window: Sequence[str] | None) -> bool:
    if birth_time_window is None or len(birth_time_window) != 2:
        return False
    pts = sample_window_times(
        str(birth_time_window[0]), str(birth_time_window[1]), step_minutes=30
    )
    return len(pts) <= 1


def _score_psychometric_scale(
    scale: PsychometricScale, answers: Mapping[int, int]
) -> dict[str, JsonValue]:
    if scale == "ipip_big_five":
        raw = score_ipip_big_five(answers)
        domains_raw = _as_dict(raw.get("domains"))
        domains_compact: dict[str, JsonValue] = {
            k: {
                "mean": _as_dict(v).get("mean"),
                "pomp_score": _as_dict(v).get("pomp_score"),
                "status": _as_dict(v).get("status"),
            }
            for k, v in domains_raw.items()
        }
        return {
            "status": raw.get("status"),
            "answered_count": raw.get("answered_count"),
            "total_items": raw.get("total_items"),
            "domains": domains_compact,
            "neuroticism_mirror_mean": _as_dict(raw.get("neuroticism_mirror")).get(
                "mean"
            ),
            "unavailable_fields": raw.get("unavailable_fields"),
        }
    if scale == "jungian_type":
        raw = score_jungian_type(answers)
        dich_raw = _as_dict(raw.get("dichotomies"))
        dich_compact: dict[str, JsonValue] = {
            k: {
                "mean": _as_dict(v).get("mean"),
                "dominant_pole": _as_dict(v).get("dominant_pole"),
                "polarity_score": _as_dict(v).get("polarity_score"),
                "status": _as_dict(v).get("status"),
            }
            for k, v in dich_raw.items()
        }
        return {
            "status": raw.get("status"),
            "answered_count": raw.get("answered_count"),
            "total_items": raw.get("total_items"),
            "type_code": raw.get("type_code"),
            "has_tie": raw.get("has_tie"),
            "candidate_type_codes": raw.get("candidate_type_codes"),
            "temperament_code": raw.get("temperament_code"),
            "dichotomies": dich_compact,
            "unavailable_fields": raw.get("unavailable_fields"),
        }
    if scale == "romantic_competence":
        raw = score_romantic_competence(answers)
        dims_raw = _as_dict(raw.get("dimensions"))
        dims_compact: dict[str, JsonValue] = {
            k: {
                "mean": _as_dict(v).get("mean"),
                "normalized_100": _as_dict(v).get("normalized_100"),
                "rank": _as_dict(v).get("rank"),
                "status": _as_dict(v).get("status"),
            }
            for k, v in dims_raw.items()
        }
        att = _as_dict(raw.get("attachment_model"))
        return {
            "status": raw.get("status"),
            "answered_count": raw.get("answered_count"),
            "total_items": raw.get("total_items"),
            "attachment_quadrant": att.get("quadrant"),
            "is_borderline": att.get("is_borderline"),
            "anxiety_score": att.get("anxiety_score"),
            "avoidance_score": att.get("avoidance_score"),
            "dimensions": dims_compact,
            "unavailable_fields": raw.get("unavailable_fields"),
        }
    raw = score_enneagram(answers)
    types_raw = _as_dict(raw.get("types"))
    types_compact: dict[str, JsonValue] = {
        k: {
            "mean": _as_dict(v).get("mean"),
            "rank": _as_dict(v).get("rank"),
            "status": _as_dict(v).get("status"),
        }
        for k, v in types_raw.items()
    }
    wing = _as_dict(raw.get("wing"))
    tritype = _as_dict(raw.get("tritype"))
    return {
        "status": raw.get("status"),
        "answered_count": raw.get("answered_count"),
        "total_items": raw.get("total_items"),
        "primary_type": raw.get("primary_type"),
        "has_primary_tie": raw.get("has_primary_tie"),
        "primary_type_candidates": raw.get("primary_type_candidates"),
        "wing_code": wing.get("wing_code"),
        "tritype_code": tritype.get("tritype_code"),
        "dominant_center": tritype.get("dominant_center"),
        "types": types_compact,
        "unavailable_fields": raw.get("unavailable_fields"),
    }


def _extract_bazi_profile(raw: Mapping[str, object]) -> dict[str, JsonValue]:
    fp = _as_dict(raw.get("four_pillars"))
    pillars_compact: dict[str, JsonValue] = {}
    for pos in ("year", "month", "day", "hour"):
        p_val = fp.get(pos)
        if isinstance(p_val, Mapping):
            stem = p_val.get("stem")
            branch = p_val.get("branch")
            pillars_compact[pos] = (
                f"{stem}{branch}"
                if isinstance(stem, str) and isinstance(branch, str)
                else None
            )
        else:
            pillars_compact[pos] = None
    dm = _as_dict(raw.get("day_master"))
    sp = _as_dict(raw.get("structure_profile"))
    dom = _as_dict(sp.get("dominant_structure"))
    return {
        "status": cast(JsonValue, raw.get("status") or "complete"),
        "pillars": pillars_compact,
        "day_master": {
            "stem": dm.get("stem"),
            "element": dm.get("element"),
            "polarity": dm.get("polarity"),
        },
        "assessment_status": sp.get("assessment_status"),
        "dominant_structure": dom.get("label") or sp.get("dominant_structure"),
        "element_distribution": cast(JsonValue, raw.get("element_distribution")),
        "favorable_elements": cast(JsonValue, raw.get("favorable_elements")),
        "avoid_elements": cast(JsonValue, raw.get("avoid_elements")),
    }


def _extract_ziwei_profile(raw: Mapping[str, object]) -> dict[str, JsonValue]:
    mg = _as_dict(raw.get("ming_gong"))
    sg = _as_dict(raw.get("shen_gong"))
    wx = _as_dict(raw.get("wuxing_ju"))
    rv = _as_dict(raw.get("reading_view"))
    ming_stars: list[JsonValue] = []
    ming_branch = mg.get("branch")
    for pal in _as_list(rv.get("palaces")):
        pal_d = _as_dict(pal)
        if pal_d.get("palace_name") == "命宫" or (
            ming_branch is not None and pal_d.get("palace_branch") == ming_branch
        ):
            ming_stars = _as_list(pal_d.get("major_stars"))
            break
    return {
        "status": cast(JsonValue, raw.get("status") or "complete"),
        "ming_gong": {
            "branch": mg.get("branch"),
            "ganzhi": mg.get("ganzhi"),
        },
        "shen_gong": {
            "branch": sg.get("branch"),
            "ganzhi": sg.get("ganzhi"),
        },
        "wuxing_ju": wx.get("label") or wx.get("element"),
        "year_stem": cast(JsonValue, raw.get("year_stem")),
        "ming_major_stars": ming_stars,
    }


def _extract_western_profile(raw: Mapping[str, object]) -> dict[str, JsonValue]:
    planets_by_id: dict[str, dict[str, JsonValue]] = {}
    for item in _as_list(raw.get("planets")):
        p = _as_dict(item)
        pid = p.get("id")
        if isinstance(pid, str):
            planets_by_id[pid] = p
    angles = _as_dict(raw.get("angles"))

    def _pt(entry: Mapping[str, JsonValue]) -> dict[str, JsonValue] | None:
        if not entry:
            return None
        degree = entry.get("degree_in_sign")
        longitude = entry.get("longitude")
        if degree is None and isinstance(longitude, (int, float)):
            degree = longitude % 30.0
        return {
            "sign": entry.get("sign"),
            "degree_in_sign": degree,
            "house": entry.get("house"),
        }

    sun = _pt(planets_by_id.get("sun", {}))
    moon = _pt(planets_by_id.get("moon", {}))
    asc = _pt(_as_dict(angles.get("ascendant")))
    mc = _pt(_as_dict(angles.get("midheaven")))
    return {
        "status": cast(JsonValue, raw.get("status") or "complete"),
        "sun": sun,
        "moon": moon,
        "ascendant": asc,
        "midheaven": mc,
        "element_balance": cast(JsonValue, raw.get("element_balance")),
        "modality_balance": cast(JsonValue, raw.get("modality_balance")),
    }


def _extract_vedic_profile(raw: Mapping[str, object]) -> dict[str, JsonValue]:
    charts = _as_dict(raw.get("charts"))
    d1 = _as_dict(charts.get("d1"))
    asc = _as_dict(d1.get("ascendant"))
    planets = _as_list(d1.get("planets"))
    moon_sign: JsonValue = None
    sun_sign: JsonValue = None
    for item in planets:
        p = _as_dict(item)
        if p.get("id") == "moon":
            moon_sign = p.get("sign")
        elif p.get("id") == "sun":
            sun_sign = p.get("sign")
    return {
        "status": cast(JsonValue, raw.get("status") or "complete"),
        "ayanamsa": cast(JsonValue, raw.get("ayanamsa")),
        "moon_nakshatra": cast(JsonValue, raw.get("moon_nakshatra")),
        "rising_nakshatra": cast(JsonValue, raw.get("rising_nakshatra")),
        "lagna_rashi": asc.get("sign"),
        "moon_rashi": moon_sign,
        "sun_rashi": sun_sign,
    }


def _extract_human_design_profile(raw: Mapping[str, object]) -> dict[str, JsonValue]:
    bg = _as_dict(raw.get("bodygraph"))
    cross = _as_dict(raw.get("incarnation_cross"))
    centers = _as_dict(bg.get("centers"))
    defined_centers: list[JsonValue] = list[JsonValue](
        sorted(
            k
            for k, v in centers.items()
            if isinstance(v, Mapping) and v.get("status") == "defined"
        )
    )
    return {
        "status": cast(JsonValue, raw.get("status") or "complete"),
        "type": bg.get("type"),
        "authority": bg.get("authority"),
        "profile": cast(JsonValue, raw.get("profile")),
        "definition": _as_dict(bg.get("definition")).get("kind")
        or _as_dict(bg.get("definition")).get("mode")
        or bg.get("definition"),
        "incarnation_cross_name": cross.get("name"),
        "defined_centers": defined_centers,
    }


def calculate_cross_tradition_profile(
    *,
    name: str | None = None,
    gender: Gender = "unknown",
    birth_year: int | None = None,
    birth_month: int | None = None,
    birth_day: int | None = None,
    birth_hour: int | None = None,
    birth_minute: int = 0,
    birth_second: int | None = None,
    birth_time_unknown: bool = False,
    birth_time_window: list[str] | None = None,
    birth_place: str | None = None,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    birth_longitude: float | None = None,
    birth_latitude: float | None = None,
    use_true_solar_time: bool = True,
    true_solar_explicit: bool = False,
    psychometrics: Mapping[PsychometricScale, Mapping[int, int]] | None = None,
    life_events: Sequence[Mapping[str, object]] = (),
    traditions: Sequence[ProfileTradition] | None = None,
    high_latitude_fallback: str = "error",
) -> dict[str, JsonValue]:
    """Assemble a unified cross-tradition factual subject profile across birth, astrology, and psychometrics."""
    has_birth_date = (
        birth_year is not None and birth_month is not None and birth_day is not None
    )
    has_psych = bool(psychometrics)
    resolved_gender = canonical_gender(gender)

    requested: list[ProfileTradition] = []
    if traditions is not None:
        for item in traditions:
            if item not in requested:
                requested.append(item)
    else:
        if has_birth_date:
            requested.extend(["bazi", "western"])
        if has_psych:
            requested.append("psychometrics")

    eff_tz, eff_lon, eff_lat = _resolve_party_location(
        birth_place=birth_place,
        birth_timezone=birth_timezone,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
    )

    person: PersonInfo | None = None
    if has_birth_date:
        assert (
            birth_year is not None and birth_month is not None and birth_day is not None
        )
        person = build_person_info(
            name=name,
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            birth_hour=birth_hour,
            birth_time_unknown=birth_time_unknown or birth_time_window is not None,
            birth_minute=birth_minute,
            birth_second=birth_second,
            gender=resolved_gender,
            birth_place=birth_place,
            birth_timezone=eff_tz,
            birth_utc_offset=birth_utc_offset,
            birth_longitude=eff_lon,
            use_true_solar_time=use_true_solar_time,
            true_solar_explicit=true_solar_explicit,
        )

    traditions_out: dict[str, dict[str, JsonValue]] = {}
    included: list[ProfileTradition] = []
    unavailable: list[dict[str, JsonValue]] = []
    unavailable_fields: list[str] = []
    boundary_flags: list[JsonValue] = []
    ephemeris_models: set[str] = set()
    psych_scales: list[str] = []
    any_sub_partial = False

    if birth_time_unknown:
        boundary_flags.append("birth_time_unknown")
    elif birth_time_window is not None:
        boundary_flags.append("birth_time_window")
    tz_default_trads = [t for t in requested if t in {"bazi", "ziwei", "sukuyo"}]
    if not eff_tz and tz_default_trads:
        boundary_flags.append(
            f"timezone_defaulted_to_asia_shanghai:{','.join(tz_default_trads)}"
        )

    def _add_unavailable(
        trad: ProfileTradition, reason: str, prereqs: Sequence[str]
    ) -> None:
        unavailable.append(
            {
                "tradition": trad,
                "reason": reason,
                "missing_prerequisites": list[JsonValue](prereqs),
            }
        )

    def _record_sub_unavailable(trad: str, raw: Mapping[str, object]) -> None:
        nonlocal any_sub_partial
        sub_status = raw.get("status")
        if sub_status in {"partial", "insufficient_items", "unavailable"}:
            any_sub_partial = True
        sub_unav = raw.get("unavailable_fields")
        if isinstance(sub_unav, list):
            for f in sub_unav:
                if isinstance(f, str) and f:
                    unavailable_fields.append(f"{trad}.{f}")

    for trad in requested:
        if trad == "psychometrics":
            if not psychometrics:
                _add_unavailable(
                    "psychometrics", "missing_psychometrics", ["psychometrics"]
                )
                continue
            psych_out: dict[str, JsonValue] = {}
            for scale in _PSYCHOMETRIC_SCALE_ORDER:
                ans = psychometrics.get(scale)
                if ans is None:
                    continue
                psych_scales.append(scale)
                scored = _score_psychometric_scale(scale, ans)
                if scored.get("status") != "complete":
                    any_sub_partial = True
                    boundary_flags.append(
                        f"psychometrics:{scale}:{scored.get('status')}"
                    )
                if scale == "jungian_type" and scored.get("has_tie"):
                    boundary_flags.append("psychometrics:jungian_type:tie")
                if scale == "enneagram" and scored.get("has_primary_tie"):
                    boundary_flags.append("psychometrics:enneagram:tie")
                sub_unav = scored.pop("unavailable_fields", None)
                if isinstance(sub_unav, list):
                    for uf in sub_unav:
                        if isinstance(uf, str):
                            unavailable_fields.append(f"psychometrics.{scale}.{uf}")
                psych_out[scale] = scored
            traditions_out["psychometrics"] = psych_out
            included.append("psychometrics")
            continue

        if person is None:
            _add_unavailable(
                trad,
                "missing_birth_date",
                ["birth_year", "birth_month", "birth_day"],
            )
            continue

        if trad == "bazi":
            bz_raw = calculate_bazi_birth(
                person,
                birth_time_window=birth_time_window,
            )
            _collect_ephemeris_models(bz_raw, ephemeris_models)
            _record_sub_unavailable("bazi", bz_raw)
            traditions_out["bazi"] = _extract_bazi_profile(bz_raw)
            included.append("bazi")
            continue

        if trad == "ziwei":
            if resolved_gender not in {"male", "female"}:
                _add_unavailable("ziwei", "gender_unknown", ["gender"])
                continue
            zw_raw = calculate_ziwei_birth(
                person,
                birth_utc_offset=birth_utc_offset,
                birth_time_window=birth_time_window,
            )
            _collect_ephemeris_models(zw_raw, ephemeris_models)
            _record_sub_unavailable("ziwei", zw_raw)
            traditions_out["ziwei"] = _extract_ziwei_profile(zw_raw)
            included.append("ziwei")
            continue

        assert (
            birth_year is not None and birth_month is not None and birth_day is not None
        )
        if not eff_tz:
            _add_unavailable(trad, "missing_timezone", ["birth_timezone"])
            continue

        needs_coords = not birth_time_unknown and (
            birth_time_window is None
            or (trad == "vedic" and _has_single_window_sample(birth_time_window))
        )
        if (
            trad in {"western", "vedic"}
            and needs_coords
            and (eff_lon is None or eff_lat is None)
        ):
            missing_coords = [
                axis
                for axis, val in (
                    ("birth_longitude", eff_lon),
                    ("birth_latitude", eff_lat),
                )
                if val is None
            ]
            _add_unavailable(trad, "missing_coordinates", missing_coords)
            continue

        if trad == "western":
            try:
                w_raw = calculate_core_chart_analysis(
                    birth_year=birth_year,
                    birth_month=birth_month,
                    birth_day=birth_day,
                    birth_hour=None if birth_time_unknown else birth_hour,
                    birth_time_unknown=birth_time_unknown,
                    birth_time_window=birth_time_window,
                    birth_minute=0 if birth_time_unknown else birth_minute,
                    birth_second=(
                        0
                        if (birth_time_unknown or birth_second is None)
                        else birth_second
                    ),
                    name=name,
                    birth_place=birth_place,
                    birth_timezone=eff_tz,
                    birth_utc_offset=birth_utc_offset,
                    birth_longitude=eff_lon,
                    birth_latitude=eff_lat,
                    use_true_solar_time=False,
                    high_latitude_fallback=high_latitude_fallback,
                )
            except (ValueError, ParameterError) as exc:
                msg = str(exc)
                if any(
                    tok in msg
                    for tok in (
                        "supplied latitude",
                        "geographic poles",
                        "原生宫头",
                        "象限宫制",
                    )
                ):
                    _add_unavailable(
                        "western",
                        "high_latitude_houses_unavailable",
                        ["house_system_or_high_latitude_fallback"],
                    )
                    continue
                raise
            _collect_ephemeris_models(w_raw, ephemeris_models)
            _record_sub_unavailable("western", w_raw)
            traditions_out["western"] = _extract_western_profile(w_raw)
            included.append("western")
            continue

        if trad == "vedic":
            v_raw = calculate_vedic_chart(
                birth_year=birth_year,
                birth_month=birth_month,
                birth_day=birth_day,
                birth_hour=None if birth_time_unknown else birth_hour,
                birth_time_unknown=birth_time_unknown,
                birth_time_window=birth_time_window,
                birth_minute=0 if birth_time_unknown else birth_minute,
                birth_second=(
                    0 if (birth_time_unknown or birth_second is None) else birth_second
                ),
                name=name,
                birth_place=birth_place,
                birth_timezone=eff_tz,
                birth_utc_offset=birth_utc_offset,
                birth_longitude=eff_lon,
                birth_latitude=eff_lat,
            )
            _collect_ephemeris_models(v_raw, ephemeris_models)
            _record_sub_unavailable("vedic", v_raw)
            traditions_out["vedic"] = _extract_vedic_profile(v_raw)
            included.append("vedic")
            continue

        if trad == "human_design":
            hd_raw = calculate_human_design(
                birth_year=birth_year,
                birth_month=birth_month,
                birth_day=birth_day,
                birth_hour=None if birth_time_unknown else birth_hour,
                birth_time_unknown=birth_time_unknown,
                birth_time_window=birth_time_window,
                birth_minute=0 if birth_time_unknown else birth_minute,
                birth_second=(
                    0 if (birth_time_unknown or birth_second is None) else birth_second
                ),
                name=name,
                birth_place=birth_place,
                birth_timezone=eff_tz,
                birth_utc_offset=birth_utc_offset,
            )
            _collect_ephemeris_models(hd_raw, ephemeris_models)
            _record_sub_unavailable("human_design", hd_raw)
            traditions_out["human_design"] = _extract_human_design_profile(hd_raw)
            included.append("human_design")

    coordinates_by_tradition: dict[str, JsonValue] = {}
    element_profiles: dict[str, JsonValue] = {}
    if "bazi" in traditions_out:
        bz = traditions_out["bazi"]
        dm = _as_dict(bz.get("day_master"))
        coordinates_by_tradition["bazi"] = {
            "day_master": dm.get("stem"),
            "day_master_element": dm.get("element"),
            "dominant_structure": bz.get("dominant_structure"),
        }
        if bz.get("element_distribution") is not None:
            element_profiles["bazi"] = bz["element_distribution"]
    if "ziwei" in traditions_out:
        zw = traditions_out["ziwei"]
        coordinates_by_tradition["ziwei"] = {
            "ming_branch": _as_dict(zw.get("ming_gong")).get("branch"),
            "wuxing_ju": zw.get("wuxing_ju"),
            "ming_major_stars": zw.get("ming_major_stars"),
        }
    if "western" in traditions_out:
        wt = traditions_out["western"]
        coordinates_by_tradition["western"] = {
            "sun_sign": _as_dict(wt.get("sun")).get("sign"),
            "moon_sign": _as_dict(wt.get("moon")).get("sign"),
            "ascendant_sign": _as_dict(wt.get("ascendant")).get("sign"),
        }
        if wt.get("element_balance") is not None:
            element_profiles["western"] = wt["element_balance"]
    if "vedic" in traditions_out:
        vd = traditions_out["vedic"]
        coordinates_by_tradition["vedic"] = {
            "lagna_rashi": vd.get("lagna_rashi"),
            "moon_rashi": vd.get("moon_rashi"),
            "moon_nakshatra": vd.get("moon_nakshatra"),
        }
    if "human_design" in traditions_out:
        hd = traditions_out["human_design"]
        coordinates_by_tradition["human_design"] = {
            "type": hd.get("type"),
            "authority": hd.get("authority"),
            "profile": hd.get("profile"),
        }
    if "psychometrics" in traditions_out:
        ps = traditions_out["psychometrics"]
        psych_coords: dict[str, JsonValue] = {}
        if "ipip_big_five" in ps:
            doms = _as_dict(_as_dict(ps["ipip_big_five"]).get("domains"))
            psych_coords["ipip_big_five"] = {
                k: _as_dict(v).get("mean") for k, v in doms.items()
            }
        if "jungian_type" in ps:
            jt = _as_dict(ps["jungian_type"])
            psych_coords["jungian_type"] = jt.get("type_code")
        if "romantic_competence" in ps:
            rc = _as_dict(ps["romantic_competence"])
            psych_coords["romantic_competence"] = rc.get("attachment_quadrant")
        if "enneagram" in ps:
            en = _as_dict(ps["enneagram"])
            psych_coords["enneagram"] = {
                "primary_type": en.get("primary_type"),
                "wing_code": en.get("wing_code"),
                "tritype_code": en.get("tritype_code"),
            }
        coordinates_by_tradition["psychometrics"] = psych_coords

    if not unavailable and not unavailable_fields and not any_sub_partial:
        status: Literal["complete", "partial", "unavailable"] = "complete"
    elif included:
        status = "partial"
    else:
        status = "unavailable"

    subject_meta: dict[str, JsonValue] = {
        "name": name or "未提供",
        "gender": resolved_gender,
        "has_birth_date": has_birth_date,
        "birth_date": (
            f"{birth_year:04d}-{birth_month:02d}-{birth_day:02d}"
            if has_birth_date
            else None
        ),
        "birth_time_unknown": birth_time_unknown,
        "birth_place": birth_place,
        "birth_timezone": eff_tz,
        "birth_longitude": eff_lon,
        "birth_latitude": eff_lat,
        "psychometric_scales": list[JsonValue](psych_scales),
        "life_event_count": len(life_events),
    }

    normalized_events: list[dict[str, JsonValue]] = [
        {
            "date": str(ev["date"]),
            **({"label": str(ev["label"])} if ev.get("label") is not None else {}),
        }
        for ev in life_events
        if isinstance(ev, Mapping) and ev.get("date") is not None
    ]

    missing_inputs: list[JsonValue] = list[JsonValue](
        sorted(
            {
                str(item)
                for entry in unavailable
                for item in _as_list(entry.get("missing_prerequisites"))
            }
        )
    )

    out: dict[str, JsonValue] = {
        "status": status,
        "subject_profile": subject_meta,
        "traditions": cast(dict[str, JsonValue], traditions_out),
        "structural_index": {
            "included_traditions": list[JsonValue](included),
            "psychometric_scales": list[JsonValue](psych_scales),
            "coordinates_by_tradition": coordinates_by_tradition,
            "element_profiles": element_profiles,
            "boundary_flags": boundary_flags,
        },
        "coverage": {
            "mode": "cross_tradition_profile",
            "requested_analysis_status": status,
            "requested_traditions": list[JsonValue](requested),
            "included_traditions": list[JsonValue](included),
            "unavailable_count": len(unavailable),
            "psychometric_scales": list[JsonValue](psych_scales),
            "birth_time_unknown": birth_time_unknown,
            "missing_inputs": missing_inputs,
        },
        "unavailable_traditions": list[JsonValue](unavailable),
        "conflicts": [],
        "provenance": {
            "method_id": "cross_tradition_subject_profile_v1",
            "tradition_order": list[JsonValue](requested),
            "ephemeris_models": list[JsonValue](sorted(ephemeris_models)),
            "psychometric_scales": list[JsonValue](psych_scales),
        },
    }
    if normalized_events:
        out["life_events"] = list[JsonValue](normalized_events)
    if unavailable_fields:
        out["unavailable_fields"] = list[JsonValue](dict.fromkeys(unavailable_fields))
    return out


def calculate_cross_tradition_compatibility(
    *,
    relationship_type: Literal[
        "general", "marriage", "friendship", "business", "family"
    ] = "general",
    person1_name: str | None = None,
    person1_gender: Gender = "unknown",
    person1_birth_year: int | None = None,
    person1_birth_month: int | None = None,
    person1_birth_day: int | None = None,
    person1_birth_hour: int | None = None,
    person1_birth_minute: int = 0,
    person1_birth_second: int | None = None,
    person1_birth_time_unknown: bool = False,
    person1_birth_time_window: list[str] | None = None,
    person1_birth_place: str | None = None,
    person1_birth_timezone: str | None = None,
    person1_birth_utc_offset: str | None = None,
    person1_birth_longitude: float | None = None,
    person1_birth_latitude: float | None = None,
    person1_use_true_solar_time: bool = True,
    person1_true_solar_explicit: bool = False,
    person1_psychometrics: Mapping[PsychometricScale, Mapping[int, int]] | None = None,
    person2_name: str | None = None,
    person2_gender: Gender = "unknown",
    person2_birth_year: int | None = None,
    person2_birth_month: int | None = None,
    person2_birth_day: int | None = None,
    person2_birth_hour: int | None = None,
    person2_birth_minute: int = 0,
    person2_birth_second: int | None = None,
    person2_birth_time_unknown: bool = False,
    person2_birth_time_window: list[str] | None = None,
    person2_birth_place: str | None = None,
    person2_birth_timezone: str | None = None,
    person2_birth_utc_offset: str | None = None,
    person2_birth_longitude: float | None = None,
    person2_birth_latitude: float | None = None,
    person2_use_true_solar_time: bool = True,
    person2_true_solar_explicit: bool = False,
    person2_psychometrics: Mapping[PsychometricScale, Mapping[int, int]] | None = None,
    traditions: Sequence[CompatibilityTradition] | None = None,
    high_latitude_fallback: str = "error",
) -> dict[str, JsonValue]:
    """Assemble a unified cross-tradition relationship compatibility index across natal and psychometric systems."""
    has_p1_date = (
        person1_birth_year is not None
        and person1_birth_month is not None
        and person1_birth_day is not None
    )
    has_p2_date = (
        person2_birth_year is not None
        and person2_birth_month is not None
        and person2_birth_day is not None
    )
    has_both_dates = has_p1_date and has_p2_date
    has_any_psych = bool(person1_psychometrics or person2_psychometrics)

    p1_gender = canonical_gender(person1_gender)
    p2_gender = canonical_gender(person2_gender)
    p1_tz, p1_lon, p1_lat = _resolve_party_location(
        birth_place=person1_birth_place,
        birth_timezone=person1_birth_timezone,
        birth_longitude=person1_birth_longitude,
        birth_latitude=person1_birth_latitude,
    )
    p2_tz, p2_lon, p2_lat = _resolve_party_location(
        birth_place=person2_birth_place,
        birth_timezone=person2_birth_timezone,
        birth_longitude=person2_birth_longitude,
        birth_latitude=person2_birth_latitude,
    )

    requested: list[CompatibilityTradition] = []
    if traditions is not None:
        for item in traditions:
            if item not in requested:
                requested.append(item)
    else:
        if has_both_dates:
            requested.extend(["bazi", "western"])
        if has_any_psych:
            requested.append("psychometrics")

    p1_person: PersonInfo | None = None
    p2_person: PersonInfo | None = None
    if has_both_dates:
        assert (
            person1_birth_year is not None
            and person1_birth_month is not None
            and person1_birth_day is not None
            and person2_birth_year is not None
            and person2_birth_month is not None
            and person2_birth_day is not None
        )
        p1_person = build_person_info(
            name=person1_name,
            birth_year=person1_birth_year,
            birth_month=person1_birth_month,
            birth_day=person1_birth_day,
            birth_hour=person1_birth_hour,
            birth_time_unknown=person1_birth_time_unknown
            or person1_birth_time_window is not None,
            birth_minute=person1_birth_minute,
            birth_second=person1_birth_second,
            gender=p1_gender,
            birth_place=person1_birth_place,
            birth_timezone=p1_tz,
            birth_utc_offset=person1_birth_utc_offset,
            birth_longitude=p1_lon,
            use_true_solar_time=person1_use_true_solar_time,
            true_solar_explicit=person1_true_solar_explicit,
        )
        p2_person = build_person_info(
            name=person2_name,
            birth_year=person2_birth_year,
            birth_month=person2_birth_month,
            birth_day=person2_birth_day,
            birth_hour=person2_birth_hour,
            birth_time_unknown=person2_birth_time_unknown
            or person2_birth_time_window is not None,
            birth_minute=person2_birth_minute,
            birth_second=person2_birth_second,
            gender=p2_gender,
            birth_place=person2_birth_place,
            birth_timezone=p2_tz,
            birth_utc_offset=person2_birth_utc_offset,
            birth_longitude=p2_lon,
            use_true_solar_time=person2_use_true_solar_time,
            true_solar_explicit=person2_true_solar_explicit,
        )

    traditions_out: dict[str, dict[str, JsonValue]] = {}
    included: list[CompatibilityTradition] = []
    unavailable: list[dict[str, JsonValue]] = []
    unavailable_fields: list[str] = []
    boundary_flags: list[JsonValue] = []
    ephemeris_models: set[str] = set()
    compared_scales: list[str] = []
    unpaired_scales: list[str] = []
    any_sub_partial = False

    if person1_birth_time_unknown or person2_birth_time_unknown:
        boundary_flags.append("birth_time_unknown")
    if person1_birth_time_window is not None or person2_birth_time_window is not None:
        boundary_flags.append("birth_time_window")
    tz_default_trads = [t for t in requested if t in {"bazi", "ziwei", "sukuyo"}]
    if (not p1_tz or not p2_tz) and tz_default_trads:
        boundary_flags.append(
            f"timezone_defaulted_to_asia_shanghai:{','.join(tz_default_trads)}"
        )

    def _add_unavailable(
        trad: CompatibilityTradition, reason: str, prereqs: Sequence[str]
    ) -> None:
        unavailable.append(
            {
                "tradition": trad,
                "reason": reason,
                "missing_prerequisites": list[JsonValue](prereqs),
            }
        )

    def _record_sub_unavailable(trad: str, raw: Mapping[str, object]) -> None:
        nonlocal any_sub_partial
        if raw.get("status") in {"partial", "insufficient_items", "unavailable"}:
            any_sub_partial = True
        sub_unav = raw.get("unavailable_fields")
        if isinstance(sub_unav, list):
            for f in sub_unav:
                if isinstance(f, str) and f:
                    unavailable_fields.append(f"{trad}.{f}")

    for trad in requested:
        if trad == "psychometrics":
            p1_ps = person1_psychometrics or {}
            p2_ps = person2_psychometrics or {}
            shared_scales = [
                s for s in _PSYCHOMETRIC_SCALE_ORDER if s in p1_ps and s in p2_ps
            ]
            unpaired_scales = [
                s for s in _PSYCHOMETRIC_SCALE_ORDER if (s in p1_ps) != (s in p2_ps)
            ]
            for us in unpaired_scales:
                unavailable_fields.append(f"psychometrics.{us}")
                any_sub_partial = True
            if not shared_scales:
                _add_unavailable(
                    "psychometrics",
                    "no_shared_psychometric_scales",
                    ["person1_psychometrics", "person2_psychometrics"],
                )
                continue
            psych_comp: dict[str, JsonValue] = {}
            for scale in shared_scales:
                compared_scales.append(scale)
                comp_raw = compare_psychometrics(
                    scale=scale,
                    person1_answers=p1_ps[scale],
                    person2_answers=p2_ps[scale],
                )
                if comp_raw.get("status") != "complete":
                    any_sub_partial = True
                dims_raw = _as_dict(comp_raw.get("dimensions"))
                dims_compact: dict[str, JsonValue] = {
                    k: {
                        "person1": _as_dict(v).get("person1"),
                        "person2": _as_dict(v).get("person2"),
                        "delta": _as_dict(v).get("delta"),
                        "abs_delta": _as_dict(v).get("abs_delta"),
                    }
                    for k, v in dims_raw.items()
                }
                sub_unav = comp_raw.get("unavailable_fields")
                if isinstance(sub_unav, list):
                    for uf in sub_unav:
                        if isinstance(uf, str):
                            unavailable_fields.append(f"psychometrics.{scale}.{uf}")
                psych_comp[scale] = {
                    "status": comp_raw.get("status"),
                    "dimensions": dims_compact,
                    "structural_pairing": comp_raw.get("structural_pairing"),
                }
            traditions_out["psychometrics"] = psych_comp
            included.append("psychometrics")
            continue

        if not has_both_dates or p1_person is None or p2_person is None:
            _add_unavailable(
                trad,
                "missing_pair_birth_date",
                [
                    "person1_birth_year",
                    "person1_birth_month",
                    "person1_birth_day",
                    "person2_birth_year",
                    "person2_birth_month",
                    "person2_birth_day",
                ],
            )
            continue

        if trad == "bazi":
            bz_raw = calculate_compatibility_analysis(
                p1_person,
                p2_person,
                relationship_type=relationship_type,
                person1_birth_time_window=person1_birth_time_window,
                person2_birth_time_window=person2_birth_time_window,
            )
            _record_sub_unavailable("bazi", bz_raw)
            ccr = _as_dict(bz_raw.get("cross_chart_relations"))
            traditions_out["bazi"] = {
                "status": cast(JsonValue, bz_raw.get("status") or "complete"),
                "element_relationship": cast(
                    JsonValue, bz_raw.get("element_relationship")
                ),
                "day_pillar_synergy": cast(JsonValue, bz_raw.get("day_pillar_synergy")),
                "nayin_comparison": cast(JsonValue, bz_raw.get("nayin_comparison")),
                "cross_chart_relation_counts": {
                    "pair_count": len(_as_list(ccr.get("pairs"))),
                    "group_count": len(_as_list(ccr.get("groups"))),
                },
            }
            included.append("bazi")
            continue

        if trad == "ziwei":
            missing_genders = [
                f"{role}_gender"
                for role, g in (("person1", p1_gender), ("person2", p2_gender))
                if g not in {"male", "female"}
            ]
            if missing_genders:
                _add_unavailable("ziwei", "gender_unknown", missing_genders)
                continue
            assert (
                person1_birth_year is not None
                and person1_birth_month is not None
                and person1_birth_day is not None
                and person2_birth_year is not None
                and person2_birth_month is not None
                and person2_birth_day is not None
            )
            zw_raw = calculate_ziwei_compatibility(
                person1_birth_year=person1_birth_year,
                person1_birth_month=person1_birth_month,
                person1_birth_day=person1_birth_day,
                person1_birth_hour=(
                    None if person1_birth_time_unknown else person1_birth_hour
                ),
                person1_birth_time_unknown=person1_birth_time_unknown,
                person1_birth_time_window=person1_birth_time_window,
                person1_birth_minute=(
                    0 if person1_birth_time_unknown else person1_birth_minute
                ),
                person1_birth_second=(
                    None if person1_birth_time_unknown else person1_birth_second
                ),
                person1_name=person1_name,
                person1_gender=p1_gender,
                person1_birth_place=person1_birth_place,
                person1_birth_timezone=p1_tz,
                person1_birth_utc_offset=person1_birth_utc_offset,
                person1_birth_longitude=p1_lon,
                person1_use_true_solar_time=person1_use_true_solar_time,
                person1_true_solar_explicit=person1_true_solar_explicit,
                person2_birth_year=person2_birth_year,
                person2_birth_month=person2_birth_month,
                person2_birth_day=person2_birth_day,
                person2_birth_hour=(
                    None if person2_birth_time_unknown else person2_birth_hour
                ),
                person2_birth_time_unknown=person2_birth_time_unknown,
                person2_birth_time_window=person2_birth_time_window,
                person2_birth_minute=(
                    0 if person2_birth_time_unknown else person2_birth_minute
                ),
                person2_birth_second=(
                    None if person2_birth_time_unknown else person2_birth_second
                ),
                person2_name=person2_name,
                person2_gender=p2_gender,
                person2_birth_place=person2_birth_place,
                person2_birth_timezone=p2_tz,
                person2_birth_utc_offset=person2_birth_utc_offset,
                person2_birth_longitude=p2_lon,
                person2_use_true_solar_time=person2_use_true_solar_time,
                person2_true_solar_explicit=person2_true_solar_explicit,
            )
            _collect_ephemeris_models(zw_raw, ephemeris_models)
            _record_sub_unavailable("ziwei", zw_raw)
            po = _as_dict(zw_raw.get("palace_overlay"))
            p12 = _as_dict(zw_raw.get("person1_to_person2_flying_sihua"))
            p21 = _as_dict(zw_raw.get("person2_to_person1_flying_sihua"))
            traditions_out["ziwei"] = {
                "status": cast(JsonValue, zw_raw.get("status") or "complete"),
                "ming_to_ming": po.get("ming_to_ming"),
                "person1_ming_to_person2_fuqi": po.get("person1_ming_to_person2_fuqi"),
                "person2_ming_to_person1_fuqi": po.get("person2_ming_to_person1_fuqi"),
                "person1_ming_hits_partner_ming": _as_dict(p12.get("ming_palace")).get(
                    "hits_partner_ming"
                ),
                "person1_ming_hits_partner_fuqi": _as_dict(p12.get("ming_palace")).get(
                    "hits_partner_fuqi"
                ),
                "person2_ming_hits_partner_ming": _as_dict(p21.get("ming_palace")).get(
                    "hits_partner_ming"
                ),
                "person2_ming_hits_partner_fuqi": _as_dict(p21.get("ming_palace")).get(
                    "hits_partner_fuqi"
                ),
            }
            included.append("ziwei")
            continue

        if trad == "sukuyo":
            assert (
                person1_birth_year is not None
                and person1_birth_month is not None
                and person1_birth_day is not None
                and person2_birth_year is not None
                and person2_birth_month is not None
                and person2_birth_day is not None
            )
            sk_raw = calculate_sukuyo_compatibility(
                person1_name=person1_name,
                person1_birth_year=person1_birth_year,
                person1_birth_month=person1_birth_month,
                person1_birth_day=person1_birth_day,
                person1_birth_hour=(
                    None if person1_birth_time_unknown else person1_birth_hour
                ),
                person1_birth_time_unknown=person1_birth_time_unknown,
                person1_birth_time_window=person1_birth_time_window,
                person1_birth_minute=(
                    0 if person1_birth_time_unknown else person1_birth_minute
                ),
                person1_birth_timezone=p1_tz,
                person2_name=person2_name,
                person2_birth_year=person2_birth_year,
                person2_birth_month=person2_birth_month,
                person2_birth_day=person2_birth_day,
                person2_birth_hour=(
                    None if person2_birth_time_unknown else person2_birth_hour
                ),
                person2_birth_time_unknown=person2_birth_time_unknown,
                person2_birth_time_window=person2_birth_time_window,
                person2_birth_minute=(
                    0 if person2_birth_time_unknown else person2_birth_minute
                ),
                person2_birth_timezone=p2_tz,
            )
            _record_sub_unavailable("sukuyo", sk_raw)
            traditions_out["sukuyo"] = {
                "status": cast(JsonValue, sk_raw.get("status") or "complete"),
                "person1_mansion": _as_dict(sk_raw.get("person1")).get("natal_su27"),
                "person2_mansion": _as_dict(sk_raw.get("person2")).get("natal_su27"),
                "pair": cast(JsonValue, sk_raw.get("pair")),
                "person1_to_person2": cast(JsonValue, sk_raw.get("person1_to_person2")),
                "person2_to_person1": cast(JsonValue, sk_raw.get("person2_to_person1")),
            }
            included.append("sukuyo")
            continue

        assert (
            person1_birth_year is not None
            and person1_birth_month is not None
            and person1_birth_day is not None
            and person2_birth_year is not None
            and person2_birth_month is not None
            and person2_birth_day is not None
        )
        missing_tz = [
            f"{role}_birth_timezone"
            for role, tz_val in (("person1", p1_tz), ("person2", p2_tz))
            if not tz_val
        ]
        if missing_tz:
            _add_unavailable(trad, "missing_timezone", missing_tz)
            continue

        if trad == "vedic":
            vd_raw = calculate_vedic_compatibility(
                person1_birth_year=person1_birth_year,
                person1_birth_month=person1_birth_month,
                person1_birth_day=person1_birth_day,
                person1_birth_hour=(
                    None if person1_birth_time_unknown else person1_birth_hour
                ),
                person1_birth_time_unknown=person1_birth_time_unknown,
                person1_birth_time_window=person1_birth_time_window,
                person1_birth_minute=(
                    0 if person1_birth_time_unknown else person1_birth_minute
                ),
                person1_birth_second=(
                    None if person1_birth_time_unknown else person1_birth_second
                ),
                person1_name=person1_name,
                person1_gender=p1_gender,
                person1_birth_place=person1_birth_place,
                person1_birth_timezone=p1_tz,
                person1_birth_utc_offset=person1_birth_utc_offset,
                person1_birth_longitude=p1_lon,
                person1_birth_latitude=p1_lat,
                person2_birth_year=person2_birth_year,
                person2_birth_month=person2_birth_month,
                person2_birth_day=person2_birth_day,
                person2_birth_hour=(
                    None if person2_birth_time_unknown else person2_birth_hour
                ),
                person2_birth_time_unknown=person2_birth_time_unknown,
                person2_birth_time_window=person2_birth_time_window,
                person2_birth_minute=(
                    0 if person2_birth_time_unknown else person2_birth_minute
                ),
                person2_birth_second=(
                    None if person2_birth_time_unknown else person2_birth_second
                ),
                person2_name=person2_name,
                person2_gender=p2_gender,
                person2_birth_place=person2_birth_place,
                person2_birth_timezone=p2_tz,
                person2_birth_utc_offset=person2_birth_utc_offset,
                person2_birth_longitude=p2_lon,
                person2_birth_latitude=p2_lat,
            )
            _collect_ephemeris_models(vd_raw, ephemeris_models)
            _record_sub_unavailable("vedic", vd_raw)
            traditions_out["vedic"] = {
                "status": cast(JsonValue, vd_raw.get("status") or "complete"),
                "koota_points_total": vd_raw.get("koota_points_total"),
                "koota_points_range": vd_raw.get("koota_points_range"),
                "max_points": vd_raw.get("max_points"),
                "doshas": vd_raw.get("doshas"),
                "parihara_cancellations": vd_raw.get("parihara_cancellations"),
            }
            included.append("vedic")
            continue

        if trad == "western":
            p1_needs_coords = not person1_birth_time_unknown and (
                person1_birth_time_window is None
                or _has_single_window_sample(person1_birth_time_window)
            )
            p2_needs_coords = not person2_birth_time_unknown and (
                person2_birth_time_window is None
                or _has_single_window_sample(person2_birth_time_window)
            )
            missing_coords: list[str] = []
            if p1_needs_coords and (p1_lon is None or p1_lat is None):
                if p1_lon is None:
                    missing_coords.append("person1_birth_longitude")
                if p1_lat is None:
                    missing_coords.append("person1_birth_latitude")
            if p2_needs_coords and (p2_lon is None or p2_lat is None):
                if p2_lon is None:
                    missing_coords.append("person2_birth_longitude")
                if p2_lat is None:
                    missing_coords.append("person2_birth_latitude")
            if missing_coords:
                _add_unavailable("western", "missing_coordinates", missing_coords)
                continue

            def _party_payload(
                *,
                fallback_name: str,
                nm: str | None,
                by: int,
                bm: int,
                bd: int,
                bh: int | None,
                bmin: int,
                bsec: int | None,
                unk: bool,
                win: list[str] | None,
                tz: str | None,
                off: str | None,
                lon: float | None,
                lat: float | None,
                place: str | None,
            ) -> dict[str, object]:
                p: dict[str, object] = {
                    "name": nm or fallback_name,
                    "birth_year": by,
                    "birth_month": bm,
                    "birth_day": bd,
                    "birth_hour": None if unk else bh,
                    "birth_time_unknown": unk,
                    "birth_minute": 0 if unk else bmin,
                    "birth_timezone": tz,
                    "birth_longitude": lon,
                    "birth_latitude": lat,
                    "birth_place": place,
                    "use_true_solar_time": False,
                }
                if not unk and bsec is not None:
                    p["birth_second"] = bsec
                if off is not None:
                    p["birth_utc_offset"] = off
                if win is not None:
                    p["birth_time_window"] = list(win)
                return p

            try:
                rel_raw = calculate_relative_chart_analysis(
                    inner_payload=_party_payload(
                        fallback_name="person1",
                        nm=person1_name,
                        by=person1_birth_year,
                        bm=person1_birth_month,
                        bd=person1_birth_day,
                        bh=person1_birth_hour,
                        bmin=person1_birth_minute,
                        bsec=person1_birth_second,
                        unk=person1_birth_time_unknown,
                        win=person1_birth_time_window,
                        tz=p1_tz,
                        off=person1_birth_utc_offset,
                        lon=p1_lon,
                        lat=p1_lat,
                        place=person1_birth_place,
                    ),
                    outer_payload=_party_payload(
                        fallback_name="person2",
                        nm=person2_name,
                        by=person2_birth_year,
                        bm=person2_birth_month,
                        bd=person2_birth_day,
                        bh=person2_birth_hour,
                        bmin=person2_birth_minute,
                        bsec=person2_birth_second,
                        unk=person2_birth_time_unknown,
                        win=person2_birth_time_window,
                        tz=p2_tz,
                        off=person2_birth_utc_offset,
                        lon=p2_lon,
                        lat=p2_lat,
                        place=person2_birth_place,
                    ),
                    relative_mode="compare",
                    high_latitude_fallback=high_latitude_fallback,
                )
            except (ValueError, ParameterError) as exc:
                msg = str(exc)
                if any(
                    tok in msg
                    for tok in (
                        "supplied latitude",
                        "geographic poles",
                        "原生宫头",
                        "象限宫制",
                    )
                ):
                    _add_unavailable(
                        "western",
                        "high_latitude_houses_unavailable",
                        ["house_system_or_high_latitude_fallback"],
                    )
                    continue
                raise
            _collect_ephemeris_models(rel_raw, ephemeris_models)
            _record_sub_unavailable("western", rel_raw)
            aspects_raw = [
                _as_dict(item) for item in _as_list(rel_raw.get("synastry_aspects"))
            ]
            aspects_sorted = sorted(
                aspects_raw,
                key=lambda a: (
                    (
                        float(orb)
                        if isinstance((orb := a.get("orb")), (int, float))
                        else 999.0
                    ),
                    str(a.get("source") or ""),
                    str(a.get("target") or ""),
                    str(a.get("aspect") or ""),
                ),
            )
            tightest: list[JsonValue] = [
                {
                    "source": a.get("source"),
                    "target": a.get("target"),
                    "aspect": a.get("aspect"),
                    "orb": a.get("orb"),
                    **{k: a[k] for k in ("orb_range", "invariant") if k in a},
                    "source_chart": a.get("source_chart"),
                    "target_chart": a.get("target_chart"),
                }
                for a in aspects_sorted[:10]
            ]
            rel_prof = _as_dict(rel_raw.get("relationship_profile"))
            house_systems: dict[str, JsonValue] = {}
            for party, chart in (
                ("person1", "inner_chart"),
                ("person2", "outer_chart"),
            ):
                profile = _as_dict(_as_dict(rel_raw.get(chart)).get("chart_profile"))
                if profile.get("house_system") is not None:
                    house_systems[party] = profile["house_system"]
            traditions_out["western"] = {
                "status": cast(JsonValue, rel_raw.get("status") or "complete"),
                "synastry_aspect_count": len(aspects_raw),
                "tightest_aspects": tightest,
                "house_system": rel_prof.get("house_system"),
                "house_systems": house_systems,
            }
            included.append("western")

    key_facts: dict[str, JsonValue] = {}
    if "bazi" in traditions_out:
        bz = traditions_out["bazi"]
        key_facts["bazi"] = {
            "element_relationship": _as_dict(bz.get("element_relationship")).get(
                "relationship_type"
            ),
            "yuanyang_he": _as_dict(bz.get("day_pillar_synergy")).get("yuanyang_he"),
        }
    if "ziwei" in traditions_out:
        zw = traditions_out["ziwei"]
        key_facts["ziwei"] = {
            "ming_to_ming_relations": _as_dict(zw.get("ming_to_ming")).get(
                "branch_relations"
            ),
            "person1_ming_hits_partner_fuqi": zw.get("person1_ming_hits_partner_fuqi"),
            "person2_ming_hits_partner_fuqi": zw.get("person2_ming_hits_partner_fuqi"),
        }
    if "western" in traditions_out:
        wt = traditions_out["western"]
        key_facts["western"] = {
            "synastry_aspect_count": wt.get("synastry_aspect_count"),
        }
    if "vedic" in traditions_out:
        vd = traditions_out["vedic"]
        key_facts["vedic"] = {
            "koota_points_total": vd.get("koota_points_total"),
            "max_points": vd.get("max_points"),
        }
    if "sukuyo" in traditions_out:
        sk = traditions_out["sukuyo"]
        key_facts["sukuyo"] = {
            "pair": sk.get("pair"),
        }
    if "psychometrics" in traditions_out:
        ps = traditions_out["psychometrics"]
        key_facts["psychometrics"] = {
            scale: {
                "status": _as_dict(ps[scale]).get("status"),
            }
            for scale in compared_scales
            if scale in ps
        }

    if not unavailable and not unavailable_fields and not any_sub_partial:
        status: Literal["complete", "partial", "unavailable"] = "complete"
    elif included:
        status = "partial"
    else:
        status = "unavailable"

    missing_inputs: list[JsonValue] = list[JsonValue](
        sorted(
            {
                str(item)
                for entry in unavailable
                for item in _as_list(entry.get("missing_prerequisites"))
            }
        )
    )

    out: dict[str, JsonValue] = {
        "status": status,
        "relationship_type": relationship_type,
        "pair_profile": {
            "person1": {
                "name": person1_name or "未提供",
                "gender": p1_gender,
                "has_birth_date": has_p1_date,
                "birth_time_unknown": person1_birth_time_unknown,
                "psychometric_scales": list[JsonValue](
                    sorted(person1_psychometrics or {})
                ),
            },
            "person2": {
                "name": person2_name or "未提供",
                "gender": p2_gender,
                "has_birth_date": has_p2_date,
                "birth_time_unknown": person2_birth_time_unknown,
                "psychometric_scales": list[JsonValue](
                    sorted(person2_psychometrics or {})
                ),
            },
        },
        "traditions": cast(dict[str, JsonValue], traditions_out),
        "relationship_index": {
            "included_traditions": list[JsonValue](included),
            "compared_psychometric_scales": list[JsonValue](compared_scales),
            "unpaired_psychometric_scales": list[JsonValue](unpaired_scales),
            "key_facts_by_tradition": key_facts,
            "boundary_flags": boundary_flags,
        },
        "coverage": {
            "mode": "cross_tradition_compatibility",
            "requested_analysis_status": status,
            "requested_traditions": list[JsonValue](requested),
            "included_traditions": list[JsonValue](included),
            "unavailable_count": len(unavailable),
            "psychometric_scales": list[JsonValue](compared_scales),
            "unpaired_psychometric_scales": list[JsonValue](unpaired_scales),
            "birth_time_unknown": (
                person1_birth_time_unknown or person2_birth_time_unknown
            ),
            "missing_inputs": missing_inputs,
        },
        "unavailable_traditions": list[JsonValue](unavailable),
        "conflicts": [],
        "provenance": {
            "method_id": "cross_tradition_compatibility_v1",
            "tradition_order": list[JsonValue](requested),
            "ephemeris_models": list[JsonValue](sorted(ephemeris_models)),
            "psychometric_scales": list[JsonValue](compared_scales),
        },
    }
    if unavailable_fields:
        out["unavailable_fields"] = list[JsonValue](dict.fromkeys(unavailable_fields))
    return out
