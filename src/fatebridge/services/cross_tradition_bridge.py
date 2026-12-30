"""Cross-tradition Subject Profile and Relationship Compatibility bridge services."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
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


_HIGH_LAT_TOKENS: tuple[str, ...] = (
    "supplied latitude",
    "geographic poles",
    "原生宫头",
    "象限宫制",
)

_TZ_DEFAULT_TRADS: frozenset[str] = frozenset({"bazi", "ziwei", "sukuyo"})
_PARTIAL_SUB_STATUSES: frozenset[str] = frozenset(
    {"partial", "insufficient_items", "unavailable"}
)


def _is_high_lat_error(exc: Exception) -> bool:
    msg = str(exc)
    return any(tok in msg for tok in _HIGH_LAT_TOKENS)


def _dedupe_order(items: Sequence[str]) -> list[str]:
    out: list[str] = []
    for item in items:
        if item not in out:
            out.append(item)
    return out


def _collect_missing_inputs(
    unavailable: Sequence[Mapping[str, JsonValue]],
) -> list[JsonValue]:
    return list[JsonValue](
        sorted(
            {
                str(item)
                for entry in unavailable
                for item in _as_list(entry.get("missing_prerequisites"))
            }
        )
    )


def _resolve_bridge_status(
    unavailable: Sequence[object],
    unavailable_fields: Sequence[str],
    any_sub_partial: bool,
    included: Sequence[object],
) -> Literal["complete", "partial", "unavailable"]:
    if not unavailable and not unavailable_fields and not any_sub_partial:
        return "complete"
    return "partial" if included else "unavailable"


def _missing_coords_for(
    lon: float | None, lat: float | None, *, prefix: str = ""
) -> list[str]:
    missing: list[str] = []
    if lon is None:
        missing.append(f"{prefix}birth_longitude")
    if lat is None:
        missing.append(f"{prefix}birth_latitude")
    return missing


@dataclass(frozen=True)
class _PartyInput:
    name: str | None
    gender: Gender
    birth_year: int | None
    birth_month: int | None
    birth_day: int | None
    birth_hour: int | None
    birth_minute: int
    birth_second: int | None
    birth_time_unknown: bool
    birth_time_window: list[str] | None
    birth_place: str | None
    birth_timezone: str | None
    birth_utc_offset: str | None
    birth_longitude: float | None
    birth_latitude: float | None
    use_true_solar_time: bool
    true_solar_explicit: bool
    psychometrics: Mapping[PsychometricScale, Mapping[int, int]] | None
    resolved_gender: Gender
    eff_tz: str | None
    eff_lon: float | None
    eff_lat: float | None

    @property
    def has_birth_date(self) -> bool:
        return (
            self.birth_year is not None
            and self.birth_month is not None
            and self.birth_day is not None
        )

    def build_person(self) -> PersonInfo:
        assert (
            self.birth_year is not None
            and self.birth_month is not None
            and self.birth_day is not None
        )
        return build_person_info(
            name=self.name,
            birth_year=self.birth_year,
            birth_month=self.birth_month,
            birth_day=self.birth_day,
            birth_hour=self.birth_hour,
            birth_time_unknown=self.birth_time_unknown
            or self.birth_time_window is not None,
            birth_minute=self.birth_minute,
            birth_second=self.birth_second,
            gender=self.resolved_gender,
            birth_place=self.birth_place,
            birth_timezone=self.eff_tz,
            birth_utc_offset=self.birth_utc_offset,
            birth_longitude=self.eff_lon,
            use_true_solar_time=self.use_true_solar_time,
            true_solar_explicit=self.true_solar_explicit,
        )

    def western_payload(self, fallback_name: str) -> dict[str, object]:
        assert (
            self.birth_year is not None
            and self.birth_month is not None
            and self.birth_day is not None
        )
        p: dict[str, object] = {
            "name": self.name or fallback_name,
            "birth_year": self.birth_year,
            "birth_month": self.birth_month,
            "birth_day": self.birth_day,
            "birth_hour": None if self.birth_time_unknown else self.birth_hour,
            "birth_time_unknown": self.birth_time_unknown,
            "birth_minute": 0 if self.birth_time_unknown else self.birth_minute,
            "birth_timezone": self.eff_tz,
            "birth_longitude": self.eff_lon,
            "birth_latitude": self.eff_lat,
            "birth_place": self.birth_place,
            "use_true_solar_time": False,
        }
        if not self.birth_time_unknown and self.birth_second is not None:
            p["birth_second"] = self.birth_second
        if self.birth_utc_offset is not None:
            p["birth_utc_offset"] = self.birth_utc_offset
        if self.birth_time_window is not None:
            p["birth_time_window"] = list(self.birth_time_window)
        return p


def _make_party_input(
    *,
    name: str | None,
    gender: Gender,
    birth_year: int | None,
    birth_month: int | None,
    birth_day: int | None,
    birth_hour: int | None,
    birth_minute: int,
    birth_second: int | None,
    birth_time_unknown: bool,
    birth_time_window: list[str] | None,
    birth_place: str | None,
    birth_timezone: str | None,
    birth_utc_offset: str | None,
    birth_longitude: float | None,
    birth_latitude: float | None,
    use_true_solar_time: bool,
    true_solar_explicit: bool,
    psychometrics: Mapping[PsychometricScale, Mapping[int, int]] | None,
) -> _PartyInput:
    eff_tz, eff_lon, eff_lat = _resolve_party_location(
        birth_place=birth_place,
        birth_timezone=birth_timezone,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
    )
    return _PartyInput(
        name=name,
        gender=gender,
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_time_unknown=birth_time_unknown,
        birth_time_window=birth_time_window,
        birth_place=birth_place,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        use_true_solar_time=use_true_solar_time,
        true_solar_explicit=true_solar_explicit,
        psychometrics=psychometrics,
        resolved_gender=canonical_gender(gender),
        eff_tz=eff_tz,
        eff_lon=eff_lon,
        eff_lat=eff_lat,
    )


@dataclass
class _ProfileCtx:
    party: _PartyInput
    person: PersonInfo | None
    high_latitude_fallback: str
    traditions_out: dict[str, dict[str, JsonValue]] = field(default_factory=dict)
    included: list[ProfileTradition] = field(default_factory=list)
    unavailable: list[dict[str, JsonValue]] = field(default_factory=list)
    unavailable_fields: list[str] = field(default_factory=list)
    boundary_flags: list[JsonValue] = field(default_factory=list)
    ephemeris_models: set[str] = field(default_factory=set)
    psych_scales: list[str] = field(default_factory=list)
    any_sub_partial: bool = False

    def add_unavailable(
        self, trad: ProfileTradition, reason: str, prereqs: Sequence[str]
    ) -> None:
        self.unavailable.append(
            {
                "tradition": trad,
                "reason": reason,
                "missing_prerequisites": list[JsonValue](prereqs),
            }
        )

    def record_sub(self, trad: str, raw: Mapping[str, object]) -> None:
        if raw.get("status") in _PARTIAL_SUB_STATUSES:
            self.any_sub_partial = True
        sub_unav = raw.get("unavailable_fields")
        if isinstance(sub_unav, list):
            for f in sub_unav:
                if isinstance(f, str) and f:
                    self.unavailable_fields.append(f"{trad}.{f}")


def _run_profile_psychometrics(ctx: _ProfileCtx) -> None:
    psychometrics = ctx.party.psychometrics
    if not psychometrics:
        ctx.add_unavailable("psychometrics", "missing_psychometrics", ["psychometrics"])
        return
    psych_out: dict[str, JsonValue] = {}
    for scale in _PSYCHOMETRIC_SCALE_ORDER:
        ans = psychometrics.get(scale)
        if ans is None:
            continue
        ctx.psych_scales.append(scale)
        scored = _score_psychometric_scale(scale, ans)
        if scored.get("status") != "complete":
            ctx.any_sub_partial = True
            ctx.boundary_flags.append(f"psychometrics:{scale}:{scored.get('status')}")
        if scale == "jungian_type" and scored.get("has_tie"):
            ctx.boundary_flags.append("psychometrics:jungian_type:tie")
        if scale == "enneagram" and scored.get("has_primary_tie"):
            ctx.boundary_flags.append("psychometrics:enneagram:tie")
        sub_unav = scored.pop("unavailable_fields", None)
        if isinstance(sub_unav, list):
            for uf in sub_unav:
                if isinstance(uf, str):
                    ctx.unavailable_fields.append(f"psychometrics.{scale}.{uf}")
        psych_out[scale] = scored
    ctx.traditions_out["psychometrics"] = psych_out
    ctx.included.append("psychometrics")


def _run_profile_bazi(ctx: _ProfileCtx) -> None:
    assert ctx.person is not None
    bz_raw = calculate_bazi_birth(
        ctx.person, birth_time_window=ctx.party.birth_time_window
    )
    _collect_ephemeris_models(bz_raw, ctx.ephemeris_models)
    ctx.record_sub("bazi", bz_raw)
    ctx.traditions_out["bazi"] = _extract_bazi_profile(bz_raw)
    ctx.included.append("bazi")


def _run_profile_ziwei(ctx: _ProfileCtx) -> None:
    assert ctx.person is not None
    if ctx.party.resolved_gender not in {"male", "female"}:
        ctx.add_unavailable("ziwei", "gender_unknown", ["gender"])
        return
    zw_raw = calculate_ziwei_birth(
        ctx.person,
        birth_utc_offset=ctx.party.birth_utc_offset,
        birth_time_window=ctx.party.birth_time_window,
    )
    _collect_ephemeris_models(zw_raw, ctx.ephemeris_models)
    ctx.record_sub("ziwei", zw_raw)
    ctx.traditions_out["ziwei"] = _extract_ziwei_profile(zw_raw)
    ctx.included.append("ziwei")


def _check_profile_astro_prereqs(ctx: _ProfileCtx, trad: ProfileTradition) -> bool:
    p = ctx.party
    if not p.eff_tz:
        ctx.add_unavailable(trad, "missing_timezone", ["birth_timezone"])
        return False
    needs_coords = not p.birth_time_unknown and (
        p.birth_time_window is None
        or (trad == "vedic" and _has_single_window_sample(p.birth_time_window))
    )
    if (
        trad in {"western", "vedic"}
        and needs_coords
        and (p.eff_lon is None or p.eff_lat is None)
    ):
        ctx.add_unavailable(
            trad,
            "missing_coordinates",
            _missing_coords_for(p.eff_lon, p.eff_lat),
        )
        return False
    return True


def _run_profile_western(ctx: _ProfileCtx) -> None:
    if not _check_profile_astro_prereqs(ctx, "western"):
        return
    p = ctx.party
    assert (
        p.birth_year is not None
        and p.birth_month is not None
        and p.birth_day is not None
    )
    try:
        w_raw = calculate_core_chart_analysis(
            birth_year=p.birth_year,
            birth_month=p.birth_month,
            birth_day=p.birth_day,
            birth_hour=None if p.birth_time_unknown else p.birth_hour,
            birth_time_unknown=p.birth_time_unknown,
            birth_time_window=p.birth_time_window,
            birth_minute=0 if p.birth_time_unknown else p.birth_minute,
            birth_second=(
                0
                if (p.birth_time_unknown or p.birth_second is None)
                else p.birth_second
            ),
            name=p.name,
            birth_place=p.birth_place,
            birth_timezone=p.eff_tz,
            birth_utc_offset=p.birth_utc_offset,
            birth_longitude=p.eff_lon,
            birth_latitude=p.eff_lat,
            use_true_solar_time=False,
            high_latitude_fallback=ctx.high_latitude_fallback,
        )
    except (ValueError, ParameterError) as exc:
        if _is_high_lat_error(exc):
            ctx.add_unavailable(
                "western",
                "high_latitude_houses_unavailable",
                ["house_system_or_high_latitude_fallback"],
            )
            return
        raise
    _collect_ephemeris_models(w_raw, ctx.ephemeris_models)
    ctx.record_sub("western", w_raw)
    ctx.traditions_out["western"] = _extract_western_profile(w_raw)
    ctx.included.append("western")


def _run_profile_vedic(ctx: _ProfileCtx) -> None:
    if not _check_profile_astro_prereqs(ctx, "vedic"):
        return
    p = ctx.party
    assert (
        p.birth_year is not None
        and p.birth_month is not None
        and p.birth_day is not None
    )
    v_raw = calculate_vedic_chart(
        birth_year=p.birth_year,
        birth_month=p.birth_month,
        birth_day=p.birth_day,
        birth_hour=None if p.birth_time_unknown else p.birth_hour,
        birth_time_unknown=p.birth_time_unknown,
        birth_time_window=p.birth_time_window,
        birth_minute=0 if p.birth_time_unknown else p.birth_minute,
        birth_second=(
            0 if (p.birth_time_unknown or p.birth_second is None) else p.birth_second
        ),
        name=p.name,
        birth_place=p.birth_place,
        birth_timezone=p.eff_tz,
        birth_utc_offset=p.birth_utc_offset,
        birth_longitude=p.eff_lon,
        birth_latitude=p.eff_lat,
    )
    _collect_ephemeris_models(v_raw, ctx.ephemeris_models)
    ctx.record_sub("vedic", v_raw)
    ctx.traditions_out["vedic"] = _extract_vedic_profile(v_raw)
    ctx.included.append("vedic")


def _run_profile_human_design(ctx: _ProfileCtx) -> None:
    if not _check_profile_astro_prereqs(ctx, "human_design"):
        return
    p = ctx.party
    assert (
        p.birth_year is not None
        and p.birth_month is not None
        and p.birth_day is not None
    )
    hd_raw = calculate_human_design(
        birth_year=p.birth_year,
        birth_month=p.birth_month,
        birth_day=p.birth_day,
        birth_hour=None if p.birth_time_unknown else p.birth_hour,
        birth_time_unknown=p.birth_time_unknown,
        birth_time_window=p.birth_time_window,
        birth_minute=0 if p.birth_time_unknown else p.birth_minute,
        birth_second=(
            0 if (p.birth_time_unknown or p.birth_second is None) else p.birth_second
        ),
        name=p.name,
        birth_place=p.birth_place,
        birth_timezone=p.eff_tz,
        birth_utc_offset=p.birth_utc_offset,
    )
    _collect_ephemeris_models(hd_raw, ctx.ephemeris_models)
    ctx.record_sub("human_design", hd_raw)
    ctx.traditions_out["human_design"] = _extract_human_design_profile(hd_raw)
    ctx.included.append("human_design")


_PROFILE_DISPATCH: dict[ProfileTradition, Callable[[_ProfileCtx], None]] = {
    "bazi": _run_profile_bazi,
    "ziwei": _run_profile_ziwei,
    "western": _run_profile_western,
    "vedic": _run_profile_vedic,
    "human_design": _run_profile_human_design,
}


def _build_profile_coordinates(
    traditions_out: Mapping[str, Mapping[str, JsonValue]],
) -> tuple[dict[str, JsonValue], dict[str, JsonValue]]:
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
            psych_coords["jungian_type"] = _as_dict(ps["jungian_type"]).get("type_code")
        if "romantic_competence" in ps:
            psych_coords["romantic_competence"] = _as_dict(
                ps["romantic_competence"]
            ).get("attachment_quadrant")
        if "enneagram" in ps:
            en = _as_dict(ps["enneagram"])
            psych_coords["enneagram"] = {
                "primary_type": en.get("primary_type"),
                "wing_code": en.get("wing_code"),
                "tritype_code": en.get("tritype_code"),
            }
        coordinates_by_tradition["psychometrics"] = psych_coords
    return coordinates_by_tradition, element_profiles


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
    party = _make_party_input(
        name=name,
        gender=gender,
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_time_unknown=birth_time_unknown,
        birth_time_window=birth_time_window,
        birth_place=birth_place,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        use_true_solar_time=use_true_solar_time,
        true_solar_explicit=true_solar_explicit,
        psychometrics=psychometrics,
    )
    requested: list[ProfileTradition] = []
    if traditions is not None:
        requested = cast(list[ProfileTradition], _dedupe_order(traditions))
    else:
        if party.has_birth_date:
            requested.extend(["bazi", "western"])
        if psychometrics:
            requested.append("psychometrics")

    ctx = _ProfileCtx(
        party=party,
        person=party.build_person() if party.has_birth_date else None,
        high_latitude_fallback=high_latitude_fallback,
    )
    if birth_time_unknown:
        ctx.boundary_flags.append("birth_time_unknown")
    elif birth_time_window is not None:
        ctx.boundary_flags.append("birth_time_window")
    tz_default_trads = [t for t in requested if t in _TZ_DEFAULT_TRADS]
    if not party.eff_tz and tz_default_trads:
        ctx.boundary_flags.append(
            f"timezone_defaulted_to_asia_shanghai:{','.join(tz_default_trads)}"
        )

    for trad in requested:
        if trad == "psychometrics":
            _run_profile_psychometrics(ctx)
        elif ctx.person is None:
            ctx.add_unavailable(
                trad,
                "missing_birth_date",
                ["birth_year", "birth_month", "birth_day"],
            )
        else:
            _PROFILE_DISPATCH[trad](ctx)

    coordinates_by_tradition, element_profiles = _build_profile_coordinates(
        ctx.traditions_out
    )
    status = _resolve_bridge_status(
        ctx.unavailable, ctx.unavailable_fields, ctx.any_sub_partial, ctx.included
    )
    normalized_events: list[dict[str, JsonValue]] = [
        {
            "date": str(ev["date"]),
            **({"label": str(ev["label"])} if ev.get("label") is not None else {}),
        }
        for ev in life_events
        if isinstance(ev, Mapping) and ev.get("date") is not None
    ]
    out: dict[str, JsonValue] = {
        "status": status,
        "subject_profile": {
            "name": name or "未提供",
            "gender": party.resolved_gender,
            "has_birth_date": party.has_birth_date,
            "birth_date": (
                f"{birth_year:04d}-{birth_month:02d}-{birth_day:02d}"
                if party.has_birth_date
                else None
            ),
            "birth_time_unknown": birth_time_unknown,
            "birth_place": birth_place,
            "birth_timezone": party.eff_tz,
            "birth_longitude": party.eff_lon,
            "birth_latitude": party.eff_lat,
            "psychometric_scales": list[JsonValue](ctx.psych_scales),
            "life_event_count": len(life_events),
        },
        "traditions": cast(dict[str, JsonValue], ctx.traditions_out),
        "structural_index": {
            "included_traditions": list[JsonValue](ctx.included),
            "psychometric_scales": list[JsonValue](ctx.psych_scales),
            "coordinates_by_tradition": coordinates_by_tradition,
            "element_profiles": element_profiles,
            "boundary_flags": ctx.boundary_flags,
        },
        "coverage": {
            "mode": "cross_tradition_profile",
            "requested_analysis_status": status,
            "requested_traditions": list[JsonValue](requested),
            "included_traditions": list[JsonValue](ctx.included),
            "unavailable_count": len(ctx.unavailable),
            "psychometric_scales": list[JsonValue](ctx.psych_scales),
            "birth_time_unknown": birth_time_unknown,
            "missing_inputs": _collect_missing_inputs(ctx.unavailable),
        },
        "unavailable_traditions": list[JsonValue](ctx.unavailable),
        "conflicts": [],
        "provenance": {
            "method_id": "cross_tradition_subject_profile_v1",
            "tradition_order": list[JsonValue](requested),
            "ephemeris_models": list[JsonValue](sorted(ctx.ephemeris_models)),
            "psychometric_scales": list[JsonValue](ctx.psych_scales),
        },
    }
    if normalized_events:
        out["life_events"] = list[JsonValue](normalized_events)
    if ctx.unavailable_fields:
        out["unavailable_fields"] = list[JsonValue](
            dict.fromkeys(ctx.unavailable_fields)
        )
    return out


@dataclass
class _CompatCtx:
    relationship_type: Literal[
        "general", "marriage", "friendship", "business", "family"
    ]
    p1: _PartyInput
    p2: _PartyInput
    p1_person: PersonInfo | None
    p2_person: PersonInfo | None
    high_latitude_fallback: str
    traditions_out: dict[str, dict[str, JsonValue]] = field(default_factory=dict)
    included: list[CompatibilityTradition] = field(default_factory=list)
    unavailable: list[dict[str, JsonValue]] = field(default_factory=list)
    unavailable_fields: list[str] = field(default_factory=list)
    boundary_flags: list[JsonValue] = field(default_factory=list)
    ephemeris_models: set[str] = field(default_factory=set)
    compared_scales: list[str] = field(default_factory=list)
    unpaired_scales: list[str] = field(default_factory=list)
    any_sub_partial: bool = False

    def add_unavailable(
        self, trad: CompatibilityTradition, reason: str, prereqs: Sequence[str]
    ) -> None:
        self.unavailable.append(
            {
                "tradition": trad,
                "reason": reason,
                "missing_prerequisites": list[JsonValue](prereqs),
            }
        )

    def record_sub(self, trad: str, raw: Mapping[str, object]) -> None:
        if raw.get("status") in _PARTIAL_SUB_STATUSES:
            self.any_sub_partial = True
        sub_unav = raw.get("unavailable_fields")
        if isinstance(sub_unav, list):
            for f in sub_unav:
                if isinstance(f, str) and f:
                    self.unavailable_fields.append(f"{trad}.{f}")


def _run_compat_psychometrics(ctx: _CompatCtx) -> None:
    p1_ps = ctx.p1.psychometrics or {}
    p2_ps = ctx.p2.psychometrics or {}
    shared_scales = [s for s in _PSYCHOMETRIC_SCALE_ORDER if s in p1_ps and s in p2_ps]
    ctx.unpaired_scales = [
        s for s in _PSYCHOMETRIC_SCALE_ORDER if (s in p1_ps) != (s in p2_ps)
    ]
    for us in ctx.unpaired_scales:
        ctx.unavailable_fields.append(f"psychometrics.{us}")
        ctx.any_sub_partial = True
    if not shared_scales:
        ctx.add_unavailable(
            "psychometrics",
            "no_shared_psychometric_scales",
            ["person1_psychometrics", "person2_psychometrics"],
        )
        return
    psych_comp: dict[str, JsonValue] = {}
    for scale in shared_scales:
        ctx.compared_scales.append(scale)
        comp_raw = compare_psychometrics(
            scale=scale,
            person1_answers=p1_ps[scale],
            person2_answers=p2_ps[scale],
        )
        if comp_raw.get("status") != "complete":
            ctx.any_sub_partial = True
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
                    ctx.unavailable_fields.append(f"psychometrics.{scale}.{uf}")
        psych_comp[scale] = {
            "status": comp_raw.get("status"),
            "dimensions": dims_compact,
            "structural_pairing": comp_raw.get("structural_pairing"),
        }
    ctx.traditions_out["psychometrics"] = psych_comp
    ctx.included.append("psychometrics")


def _run_compat_bazi(ctx: _CompatCtx) -> None:
    assert ctx.p1_person is not None and ctx.p2_person is not None
    bz_raw = calculate_compatibility_analysis(
        ctx.p1_person,
        ctx.p2_person,
        relationship_type=ctx.relationship_type,
        person1_birth_time_window=ctx.p1.birth_time_window,
        person2_birth_time_window=ctx.p2.birth_time_window,
    )
    ctx.record_sub("bazi", bz_raw)
    ccr = _as_dict(bz_raw.get("cross_chart_relations"))
    ctx.traditions_out["bazi"] = {
        "status": cast(JsonValue, bz_raw.get("status") or "complete"),
        "element_relationship": cast(JsonValue, bz_raw.get("element_relationship")),
        "day_pillar_synergy": cast(JsonValue, bz_raw.get("day_pillar_synergy")),
        "nayin_comparison": cast(JsonValue, bz_raw.get("nayin_comparison")),
        "cross_chart_relation_counts": {
            "pair_count": len(_as_list(ccr.get("pairs"))),
            "group_count": len(_as_list(ccr.get("groups"))),
        },
    }
    ctx.included.append("bazi")


def _run_compat_ziwei(ctx: _CompatCtx) -> None:
    p1, p2 = ctx.p1, ctx.p2
    missing_genders = [
        f"{role}_gender"
        for role, g in (
            ("person1", p1.resolved_gender),
            ("person2", p2.resolved_gender),
        )
        if g not in {"male", "female"}
    ]
    if missing_genders:
        ctx.add_unavailable("ziwei", "gender_unknown", missing_genders)
        return
    assert (
        p1.birth_year is not None
        and p1.birth_month is not None
        and p1.birth_day is not None
        and p2.birth_year is not None
        and p2.birth_month is not None
        and p2.birth_day is not None
    )
    zw_raw = calculate_ziwei_compatibility(
        person1_birth_year=p1.birth_year,
        person1_birth_month=p1.birth_month,
        person1_birth_day=p1.birth_day,
        person1_birth_hour=None if p1.birth_time_unknown else p1.birth_hour,
        person1_birth_time_unknown=p1.birth_time_unknown,
        person1_birth_time_window=p1.birth_time_window,
        person1_birth_minute=0 if p1.birth_time_unknown else p1.birth_minute,
        person1_birth_second=None if p1.birth_time_unknown else p1.birth_second,
        person1_name=p1.name,
        person1_gender=p1.resolved_gender,
        person1_birth_place=p1.birth_place,
        person1_birth_timezone=p1.eff_tz,
        person1_birth_utc_offset=p1.birth_utc_offset,
        person1_birth_longitude=p1.eff_lon,
        person1_use_true_solar_time=p1.use_true_solar_time,
        person1_true_solar_explicit=p1.true_solar_explicit,
        person2_birth_year=p2.birth_year,
        person2_birth_month=p2.birth_month,
        person2_birth_day=p2.birth_day,
        person2_birth_hour=None if p2.birth_time_unknown else p2.birth_hour,
        person2_birth_time_unknown=p2.birth_time_unknown,
        person2_birth_time_window=p2.birth_time_window,
        person2_birth_minute=0 if p2.birth_time_unknown else p2.birth_minute,
        person2_birth_second=None if p2.birth_time_unknown else p2.birth_second,
        person2_name=p2.name,
        person2_gender=p2.resolved_gender,
        person2_birth_place=p2.birth_place,
        person2_birth_timezone=p2.eff_tz,
        person2_birth_utc_offset=p2.birth_utc_offset,
        person2_birth_longitude=p2.eff_lon,
        person2_use_true_solar_time=p2.use_true_solar_time,
        person2_true_solar_explicit=p2.true_solar_explicit,
    )
    _collect_ephemeris_models(zw_raw, ctx.ephemeris_models)
    ctx.record_sub("ziwei", zw_raw)
    po = _as_dict(zw_raw.get("palace_overlay"))
    p12 = _as_dict(zw_raw.get("person1_to_person2_flying_sihua"))
    p21 = _as_dict(zw_raw.get("person2_to_person1_flying_sihua"))
    ctx.traditions_out["ziwei"] = {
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
    ctx.included.append("ziwei")


def _run_compat_sukuyo(ctx: _CompatCtx) -> None:
    p1, p2 = ctx.p1, ctx.p2
    assert (
        p1.birth_year is not None
        and p1.birth_month is not None
        and p1.birth_day is not None
        and p2.birth_year is not None
        and p2.birth_month is not None
        and p2.birth_day is not None
    )
    sk_raw = calculate_sukuyo_compatibility(
        person1_name=p1.name,
        person1_birth_year=p1.birth_year,
        person1_birth_month=p1.birth_month,
        person1_birth_day=p1.birth_day,
        person1_birth_hour=None if p1.birth_time_unknown else p1.birth_hour,
        person1_birth_time_unknown=p1.birth_time_unknown,
        person1_birth_time_window=p1.birth_time_window,
        person1_birth_minute=0 if p1.birth_time_unknown else p1.birth_minute,
        person1_birth_timezone=p1.eff_tz,
        person2_name=p2.name,
        person2_birth_year=p2.birth_year,
        person2_birth_month=p2.birth_month,
        person2_birth_day=p2.birth_day,
        person2_birth_hour=None if p2.birth_time_unknown else p2.birth_hour,
        person2_birth_time_unknown=p2.birth_time_unknown,
        person2_birth_time_window=p2.birth_time_window,
        person2_birth_minute=0 if p2.birth_time_unknown else p2.birth_minute,
        person2_birth_timezone=p2.eff_tz,
    )
    ctx.record_sub("sukuyo", sk_raw)
    ctx.traditions_out["sukuyo"] = {
        "status": cast(JsonValue, sk_raw.get("status") or "complete"),
        "person1_mansion": _as_dict(sk_raw.get("person1")).get("natal_su27"),
        "person2_mansion": _as_dict(sk_raw.get("person2")).get("natal_su27"),
        "pair": cast(JsonValue, sk_raw.get("pair")),
        "person1_to_person2": cast(JsonValue, sk_raw.get("person1_to_person2")),
        "person2_to_person1": cast(JsonValue, sk_raw.get("person2_to_person1")),
    }
    ctx.included.append("sukuyo")


def _check_compat_pair_tz(ctx: _CompatCtx, trad: CompatibilityTradition) -> bool:
    missing_tz = [
        f"{role}_birth_timezone"
        for role, tz_val in (("person1", ctx.p1.eff_tz), ("person2", ctx.p2.eff_tz))
        if not tz_val
    ]
    if missing_tz:
        ctx.add_unavailable(trad, "missing_timezone", missing_tz)
        return False
    return True


def _run_compat_vedic(ctx: _CompatCtx) -> None:
    if not _check_compat_pair_tz(ctx, "vedic"):
        return
    p1, p2 = ctx.p1, ctx.p2
    assert (
        p1.birth_year is not None
        and p1.birth_month is not None
        and p1.birth_day is not None
        and p2.birth_year is not None
        and p2.birth_month is not None
        and p2.birth_day is not None
    )
    vd_raw = calculate_vedic_compatibility(
        person1_birth_year=p1.birth_year,
        person1_birth_month=p1.birth_month,
        person1_birth_day=p1.birth_day,
        person1_birth_hour=None if p1.birth_time_unknown else p1.birth_hour,
        person1_birth_time_unknown=p1.birth_time_unknown,
        person1_birth_time_window=p1.birth_time_window,
        person1_birth_minute=0 if p1.birth_time_unknown else p1.birth_minute,
        person1_birth_second=None if p1.birth_time_unknown else p1.birth_second,
        person1_name=p1.name,
        person1_gender=p1.resolved_gender,
        person1_birth_place=p1.birth_place,
        person1_birth_timezone=p1.eff_tz,
        person1_birth_utc_offset=p1.birth_utc_offset,
        person1_birth_longitude=p1.eff_lon,
        person1_birth_latitude=p1.eff_lat,
        person2_birth_year=p2.birth_year,
        person2_birth_month=p2.birth_month,
        person2_birth_day=p2.birth_day,
        person2_birth_hour=None if p2.birth_time_unknown else p2.birth_hour,
        person2_birth_time_unknown=p2.birth_time_unknown,
        person2_birth_time_window=p2.birth_time_window,
        person2_birth_minute=0 if p2.birth_time_unknown else p2.birth_minute,
        person2_birth_second=None if p2.birth_time_unknown else p2.birth_second,
        person2_name=p2.name,
        person2_gender=p2.resolved_gender,
        person2_birth_place=p2.birth_place,
        person2_birth_timezone=p2.eff_tz,
        person2_birth_utc_offset=p2.birth_utc_offset,
        person2_birth_longitude=p2.eff_lon,
        person2_birth_latitude=p2.eff_lat,
    )
    _collect_ephemeris_models(vd_raw, ctx.ephemeris_models)
    ctx.record_sub("vedic", vd_raw)
    ctx.traditions_out["vedic"] = {
        "status": cast(JsonValue, vd_raw.get("status") or "complete"),
        "koota_points_total": vd_raw.get("koota_points_total"),
        "koota_points_range": vd_raw.get("koota_points_range"),
        "max_points": vd_raw.get("max_points"),
        "doshas": vd_raw.get("doshas"),
        "parihara_cancellations": vd_raw.get("parihara_cancellations"),
    }
    ctx.included.append("vedic")


def _extract_western_synastry_summary(
    rel_raw: Mapping[str, object],
) -> dict[str, JsonValue]:
    aspects_raw = [_as_dict(item) for item in _as_list(rel_raw.get("synastry_aspects"))]
    aspects_sorted = sorted(
        aspects_raw,
        key=lambda a: (
            (float(orb) if isinstance((orb := a.get("orb")), (int, float)) else 999.0),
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
    for party, chart in (("person1", "inner_chart"), ("person2", "outer_chart")):
        profile = _as_dict(_as_dict(rel_raw.get(chart)).get("chart_profile"))
        if profile.get("house_system") is not None:
            house_systems[party] = profile["house_system"]
    return {
        "status": cast(JsonValue, rel_raw.get("status") or "complete"),
        "synastry_aspect_count": len(aspects_raw),
        "tightest_aspects": tightest,
        "house_system": rel_prof.get("house_system"),
        "house_systems": house_systems,
    }


def _run_compat_western(ctx: _CompatCtx) -> None:
    if not _check_compat_pair_tz(ctx, "western"):
        return
    missing_coords: list[str] = []
    for role, party in (("person1", ctx.p1), ("person2", ctx.p2)):
        needs_coords = not party.birth_time_unknown and (
            party.birth_time_window is None
            or _has_single_window_sample(party.birth_time_window)
        )
        if needs_coords and (party.eff_lon is None or party.eff_lat is None):
            missing_coords.extend(
                _missing_coords_for(party.eff_lon, party.eff_lat, prefix=f"{role}_")
            )
    if missing_coords:
        ctx.add_unavailable("western", "missing_coordinates", missing_coords)
        return
    try:
        rel_raw = calculate_relative_chart_analysis(
            inner_payload=ctx.p1.western_payload("person1"),
            outer_payload=ctx.p2.western_payload("person2"),
            relative_mode="compare",
            high_latitude_fallback=ctx.high_latitude_fallback,
        )
    except (ValueError, ParameterError) as exc:
        if _is_high_lat_error(exc):
            ctx.add_unavailable(
                "western",
                "high_latitude_houses_unavailable",
                ["house_system_or_high_latitude_fallback"],
            )
            return
        raise
    _collect_ephemeris_models(rel_raw, ctx.ephemeris_models)
    ctx.record_sub("western", rel_raw)
    ctx.traditions_out["western"] = _extract_western_synastry_summary(rel_raw)
    ctx.included.append("western")


_COMPAT_DISPATCH: dict[CompatibilityTradition, Callable[[_CompatCtx], None]] = {
    "bazi": _run_compat_bazi,
    "ziwei": _run_compat_ziwei,
    "sukuyo": _run_compat_sukuyo,
    "vedic": _run_compat_vedic,
    "western": _run_compat_western,
}


def _build_compat_key_facts(
    traditions_out: Mapping[str, Mapping[str, JsonValue]],
    compared_scales: Sequence[str],
) -> dict[str, JsonValue]:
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
        key_facts["western"] = {
            "synastry_aspect_count": traditions_out["western"].get(
                "synastry_aspect_count"
            ),
        }
    if "vedic" in traditions_out:
        vd = traditions_out["vedic"]
        key_facts["vedic"] = {
            "koota_points_total": vd.get("koota_points_total"),
            "max_points": vd.get("max_points"),
        }
    if "sukuyo" in traditions_out:
        key_facts["sukuyo"] = {"pair": traditions_out["sukuyo"].get("pair")}
    if "psychometrics" in traditions_out:
        ps = traditions_out["psychometrics"]
        key_facts["psychometrics"] = {
            scale: {"status": _as_dict(ps[scale]).get("status")}
            for scale in compared_scales
            if scale in ps
        }
    return key_facts


def _build_compat_response(
    ctx: _CompatCtx,
    requested: list[CompatibilityTradition],
) -> dict[str, JsonValue]:
    status = _resolve_bridge_status(
        ctx.unavailable, ctx.unavailable_fields, ctx.any_sub_partial, ctx.included
    )
    out: dict[str, JsonValue] = {
        "status": status,
        "relationship_type": ctx.relationship_type,
        "pair_profile": {
            "person1": {
                "name": ctx.p1.name or "未提供",
                "gender": ctx.p1.resolved_gender,
                "has_birth_date": ctx.p1.has_birth_date,
                "birth_time_unknown": ctx.p1.birth_time_unknown,
                "psychometric_scales": list[JsonValue](
                    sorted(ctx.p1.psychometrics or {})
                ),
            },
            "person2": {
                "name": ctx.p2.name or "未提供",
                "gender": ctx.p2.resolved_gender,
                "has_birth_date": ctx.p2.has_birth_date,
                "birth_time_unknown": ctx.p2.birth_time_unknown,
                "psychometric_scales": list[JsonValue](
                    sorted(ctx.p2.psychometrics or {})
                ),
            },
        },
        "traditions": cast(dict[str, JsonValue], ctx.traditions_out),
        "relationship_index": {
            "included_traditions": list[JsonValue](ctx.included),
            "compared_psychometric_scales": list[JsonValue](ctx.compared_scales),
            "unpaired_psychometric_scales": list[JsonValue](ctx.unpaired_scales),
            "key_facts_by_tradition": _build_compat_key_facts(
                ctx.traditions_out, ctx.compared_scales
            ),
            "boundary_flags": ctx.boundary_flags,
        },
        "coverage": {
            "mode": "cross_tradition_compatibility",
            "requested_analysis_status": status,
            "requested_traditions": list[JsonValue](requested),
            "included_traditions": list[JsonValue](ctx.included),
            "unavailable_count": len(ctx.unavailable),
            "psychometric_scales": list[JsonValue](ctx.compared_scales),
            "unpaired_psychometric_scales": list[JsonValue](ctx.unpaired_scales),
            "birth_time_unknown": (
                ctx.p1.birth_time_unknown or ctx.p2.birth_time_unknown
            ),
            "missing_inputs": _collect_missing_inputs(ctx.unavailable),
        },
        "unavailable_traditions": list[JsonValue](ctx.unavailable),
        "conflicts": [],
        "provenance": {
            "method_id": "cross_tradition_compatibility_v1",
            "tradition_order": list[JsonValue](requested),
            "ephemeris_models": list[JsonValue](sorted(ctx.ephemeris_models)),
            "psychometric_scales": list[JsonValue](ctx.compared_scales),
        },
    }
    if ctx.unavailable_fields:
        out["unavailable_fields"] = list[JsonValue](
            dict.fromkeys(ctx.unavailable_fields)
        )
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
    p1 = _make_party_input(
        name=person1_name,
        gender=person1_gender,
        birth_year=person1_birth_year,
        birth_month=person1_birth_month,
        birth_day=person1_birth_day,
        birth_hour=person1_birth_hour,
        birth_minute=person1_birth_minute,
        birth_second=person1_birth_second,
        birth_time_unknown=person1_birth_time_unknown,
        birth_time_window=person1_birth_time_window,
        birth_place=person1_birth_place,
        birth_timezone=person1_birth_timezone,
        birth_utc_offset=person1_birth_utc_offset,
        birth_longitude=person1_birth_longitude,
        birth_latitude=person1_birth_latitude,
        use_true_solar_time=person1_use_true_solar_time,
        true_solar_explicit=person1_true_solar_explicit,
        psychometrics=person1_psychometrics,
    )
    p2 = _make_party_input(
        name=person2_name,
        gender=person2_gender,
        birth_year=person2_birth_year,
        birth_month=person2_birth_month,
        birth_day=person2_birth_day,
        birth_hour=person2_birth_hour,
        birth_minute=person2_birth_minute,
        birth_second=person2_birth_second,
        birth_time_unknown=person2_birth_time_unknown,
        birth_time_window=person2_birth_time_window,
        birth_place=person2_birth_place,
        birth_timezone=person2_birth_timezone,
        birth_utc_offset=person2_birth_utc_offset,
        birth_longitude=person2_birth_longitude,
        birth_latitude=person2_birth_latitude,
        use_true_solar_time=person2_use_true_solar_time,
        true_solar_explicit=person2_true_solar_explicit,
        psychometrics=person2_psychometrics,
    )
    has_both_dates = p1.has_birth_date and p2.has_birth_date
    has_any_psych = bool(person1_psychometrics or person2_psychometrics)
    requested: list[CompatibilityTradition] = []
    if traditions is not None:
        requested = cast(list[CompatibilityTradition], _dedupe_order(traditions))
    else:
        if has_both_dates:
            requested.extend(["bazi", "western"])
        if has_any_psych:
            requested.append("psychometrics")

    ctx = _CompatCtx(
        relationship_type=relationship_type,
        p1=p1,
        p2=p2,
        p1_person=p1.build_person() if has_both_dates else None,
        p2_person=p2.build_person() if has_both_dates else None,
        high_latitude_fallback=high_latitude_fallback,
    )
    if p1.birth_time_unknown or p2.birth_time_unknown:
        ctx.boundary_flags.append("birth_time_unknown")
    if p1.birth_time_window is not None or p2.birth_time_window is not None:
        ctx.boundary_flags.append("birth_time_window")
    tz_default_trads = [t for t in requested if t in _TZ_DEFAULT_TRADS]
    if (not p1.eff_tz or not p2.eff_tz) and tz_default_trads:
        ctx.boundary_flags.append(
            f"timezone_defaulted_to_asia_shanghai:{','.join(tz_default_trads)}"
        )

    for trad in requested:
        if trad == "psychometrics":
            _run_compat_psychometrics(ctx)
        elif not has_both_dates or ctx.p1_person is None or ctx.p2_person is None:
            ctx.add_unavailable(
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
        else:
            _COMPAT_DISPATCH[trad](ctx)

    return _build_compat_response(ctx, requested)
