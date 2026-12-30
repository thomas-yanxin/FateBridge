"""Compute both natal inputs once and publish cross-chart relations, 纳音, 鸳鸯合, 喜用互补, 神煞互照."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from itertools import product
from typing import Literal, TypeVar, cast

from pydantic import JsonValue

from fatebridge.core.astro.birth import (
    AstroBirthInfo,
    GeocentricBirthInfo,
    build_astro_birth_info,
    build_geocentric_birth_info,
)
from fatebridge.core.astro.profiles import summarize_observed_models
from fatebridge.core.bazi.compatibility import (
    analyze_cross_shensha_candidates,
    analyze_day_pillar_synergy_candidates,
    analyze_nayin_compatibility_candidates,
    compute_directional_ten_gods_candidates,
    cross_chart_relations_candidates,
)
from fatebridge.core.bazi.policies import ZiHourPolicy
from fatebridge.core.bazi.relations import ELEMENT_TO_EN, element_relation
from fatebridge.core.jyotish.ashtakoota import (
    LunarState,
    compute_ashtakoota,
    evaluate_manglik_from_houses,
    moon_lunar_state,
)
from fatebridge.core.jyotish.ephemeris import moon_longitude, positions
from fatebridge.core.metaphysics.common import MetaphysicsSeed
from fatebridge.core.ziwei.calendar import build_ziwei_person_seed
from fatebridge.core.ziwei.chart import build_ziwei_chart
from fatebridge.core.ziwei.compatibility import build_ziwei_compatibility
from fatebridge.core.ziwei.tables import (
    DEFAULT_ZIWEI_ASTRO_TYPE,
    DEFAULT_ZIWEI_DAY_DIVIDE,
    DEFAULT_ZIWEI_PROFILE,
    DEFAULT_ZIWEI_SCHOOL,
    DEFAULT_ZIWEI_YEAR_DIVIDE,
    ZIWEI_SIHUA_RULES,
    ZiweiBrightnessSource,
    ZiweiNatalLeapMonthPolicy,
    resolve_school_and_profile,
    sihua_rules_for,
    validate_sihua_source,
)
from fatebridge.services._eastern_window import (
    apply_candidate_clock,
    candidate_clock_fields,
    resolve_eastern_birth_time_window,
    window_counts,
)
from fatebridge.services.birth_context import (
    build_birth_computation_context,
    build_person_info,
)
from fatebridge.services.birth_payload import build_destiny_payload
from fatebridge.utils.birth_input import Gender, PersonInfo, canonical_gender
from fatebridge.utils.civil_clock import civil_clock_range_preimages
from fatebridge.utils.data import STEM_ELEMENTS, Element
from fatebridge.utils.errors import (
    LocalClockError,
    ParameterError,
    prefix_local_clock_error,
    prefix_parameter_error,
)
from fatebridge.utils.formatting import format_birth_datetime_display
from fatebridge.utils.places import resolve_birth_place_context
from fatebridge.utils.timezones import parse_timezone_name


def _evaluate_element_relationship(
    p1_candidates: tuple[dict[str, tuple[str, str]], ...],
    p2_candidates: tuple[dict[str, tuple[str, str]], ...],
    p1_fallback_element: str | None,
    p2_fallback_element: str | None,
) -> dict[str, JsonValue]:
    if len(p1_candidates) == 1 and len(p2_candidates) == 1:
        assert p1_fallback_element is not None and p2_fallback_element is not None
        elem_rel = element_relation(
            Element[str(p1_fallback_element).upper()],
            Element[str(p2_fallback_element).upper()],
        )
        return {
            "person1_element": p1_fallback_element,
            "person2_element": p2_fallback_element,
            "relationship_type": elem_rel,
        }
    seen_stems: list[tuple[str, str]] = []
    for c1 in p1_candidates:
        for c2 in p2_candidates:
            pair = (c1["day"][0], c2["day"][0])
            if pair not in seen_stems:
                seen_stems.append(pair)
    rows: list[dict[str, JsonValue]] = []
    for s1, s2 in seen_stems:
        e1 = STEM_ELEMENTS[s1][0]
        e2 = STEM_ELEMENTS[s2][0]
        rows.append(
            {
                "person1_day_stem": s1,
                "person2_day_stem": s2,
                "person1_element": ELEMENT_TO_EN[e1],
                "person2_element": ELEMENT_TO_EN[e2],
                "relationship_type": element_relation(e1, e2),
            }
        )
    p1_elems = {row["person1_element"] for row in rows}
    p2_elems = {row["person2_element"] for row in rows}
    rels = {row["relationship_type"] for row in rows}
    out: dict[str, JsonValue] = {
        "person1_element": rows[0]["person1_element"] if len(p1_elems) == 1 else None,
        "person2_element": rows[0]["person2_element"] if len(p2_elems) == 1 else None,
        "relationship_type": rows[0]["relationship_type"] if len(rels) == 1 else None,
    }
    if len(p1_elems) > 1 or len(p2_elems) > 1 or len(rels) > 1:
        out["status"] = "boundary_ambiguous"
        dedup_cands: list[JsonValue] = []
        seen_cand_keys: set[tuple[object, object]] = set()
        for row in rows:
            key = (
                row["person1_element"] if len(p1_elems) > 1 else None,
                row["person2_element"] if len(p2_elems) > 1 else None,
            )
            if key in seen_cand_keys:
                continue
            seen_cand_keys.add(key)
            cand: dict[str, JsonValue] = {}
            if len(p1_elems) > 1:
                cand["person1_day_stem"] = row["person1_day_stem"]
                cand["person1_element"] = row["person1_element"]
            if len(p2_elems) > 1:
                cand["person2_day_stem"] = row["person2_day_stem"]
                cand["person2_element"] = row["person2_element"]
            cand["relationship_type"] = row["relationship_type"]
            dedup_cands.append(cand)
        out["candidates"] = dedup_cands
    return out


def _bazi_window_shichen_candidates(
    person: PersonInfo,
    win_cands: Sequence[Mapping[str, object]],
    *,
    field_prefix: str,
    zi_hour_policy: ZiHourPolicy,
) -> list[dict[str, JsonValue]]:
    rows: list[dict[str, JsonValue]] = []
    for cand in win_cands:
        cand_person = apply_candidate_clock(
            person, cand, fallback_offset=person.birth_utc_offset
        )
        ctx = build_birth_computation_context(
            cand_person,
            field_prefix=field_prefix,
            zi_hour_policy=zi_hour_policy,
        )
        chart = build_destiny_payload(ctx)
        rows.append(
            {
                **candidate_clock_fields(cand),
                "four_pillars": cast(JsonValue, chart["four_pillars"]),
                "hour_pillar": cast(JsonValue, chart["four_pillars"]["hour"]),
                "day_master_strength": cast(JsonValue, chart["day_master"]["strength"]),
                "dominant_structure": cast(
                    JsonValue, chart["structure_profile"]["dominant_structure"]
                ),
                "useful_elements": cast(JsonValue, chart["favorable_elements"]),
                "avoid_elements": cast(JsonValue, chart["avoid_elements"]),
            }
        )
    return rows


_T = TypeVar("_T")


def _run_prefixed(role: str, fn: Callable[[], _T]) -> _T:
    prefix = role if role.endswith("_") else f"{role}_"
    try:
        return fn()
    except ParameterError as exc:
        raise prefix_parameter_error(exc, prefix) from exc
    except LocalClockError as exc:
        raise prefix_local_clock_error(exc, prefix) from exc


def _resolve_bazi_party_window(
    role: str,
    base_person: PersonInfo,
    win: list[str],
    zi_hour_policy: ZiHourPolicy,
) -> tuple[
    PersonInfo,
    dict[str, JsonValue],
    list[dict[str, JsonValue]] | None,
    tuple[str, str] | None,
]:
    win_res = _run_prefixed(
        role,
        lambda: resolve_eastern_birth_time_window(
            base_person,
            win,
            birth_utc_offset=base_person.birth_utc_offset,
        ),
    )
    cands = win_res.candidates
    if win_res.is_single_invariant:
        cand = cands[0]
        return (
            apply_candidate_clock(
                base_person, cand, fallback_offset=base_person.birth_utc_offset
            ),
            {
                "window": list(win),
                "shichen_count": 1,
                "resolved_shichen": cast(JsonValue, cand["shichen"]),
                "slot_id": cast(JsonValue, cand["slot_id"]),
                "time_range": cast(JsonValue, cand["time_range"]),
            },
            None,
            None,
        )
    masked = base_person.model_copy(
        update={
            "birth_hour": None,
            "birth_minute": 0,
            "birth_second": None,
            "birth_time_unknown": True,
        }
    )
    meta: dict[str, JsonValue] = {"window": list(win), **window_counts(cands)}
    cand_rows = _bazi_window_shichen_candidates(
        base_person,
        cands,
        field_prefix=f"{role}_",
        zi_hour_policy=zi_hour_policy,
    )
    return masked, meta, cand_rows, (win[0], win[1])


_EXCLUDED_COVERAGE_KEYS = frozenset(
    {
        "boundary_warnings",
        "omitted_components",
        "reference_clock_policy",
        "computed_pillars",
        "known_pillars",
        "three_pillar_candidates",
        "lunar_date_candidates",
    }
)


def _build_bazi_unknown_coverage(
    unknown_roles: list[str],
    natal_charts: dict[str, dict[str, JsonValue]],
    window_roles: set[str],
    pure_unknown_roles: set[str],
) -> tuple[list[JsonValue], dict[str, JsonValue]]:
    omitted_components: list[JsonValue] = []
    boundary_warnings: list[JsonValue] = []
    persons_coverage: dict[str, JsonValue] = {}
    for role in unknown_roles:
        cov = cast(dict[str, JsonValue], natal_charts[role]["coverage"])
        persons_coverage[role] = {
            k: v for k, v in cov.items() if k not in _EXCLUDED_COVERAGE_KEYS
        }
        omitted_components.extend([f"{role}.hour_pillar", f"{role}.hour_ten_gods"])
        sens_pillars = cast(
            list[JsonValue], cov.get("boundary_sensitive_pillars") or []
        )
        if sens_pillars:
            for pos in sens_pillars:
                omitted_components.append(f"{role}.{pos}_pillar")
            omitted_components.append(f"{role}.element_distribution")
        for warning in cast(list[JsonValue], cov.get("boundary_warnings") or []):
            boundary_warnings.append(f"[{role}] {warning}")
        if "day" in sens_pillars:
            boundary_warnings.append(
                f"[{role}] 日柱存在边界敏感性，day_pillar_synergy 与 directional_ten_gods 随候选项变化。"
            )
    omitted_components.extend(
        [
            "cross_chart_hour_relations",
            "cross_shensha_hour_hits",
            "directional_ten_gods_hour_stars",
        ]
    )
    cov_mode = (
        "birth_time_window"
        if (window_roles and not pure_unknown_roles)
        else "three_pillars_hour_unknown"
    )
    return omitted_components, {
        "mode": cov_mode,
        "unknown_hour_persons": list[JsonValue](unknown_roles),
        "persons": persons_coverage,
        "omitted_components": omitted_components,
        "boundary_warnings": boundary_warnings,
    }


def _build_bazi_person_and_natal_contexts(
    natal_charts: dict[str, dict[str, JsonValue]],
) -> tuple[dict[str, JsonValue], dict[str, JsonValue]]:
    person_info: dict[str, JsonValue] = {}
    natal_contexts: dict[str, JsonValue] = {}
    for role, chart in natal_charts.items():
        pi = cast(dict[str, JsonValue], chart["person_info"])
        sp = cast(dict[str, JsonValue], chart["structure_profile"])
        dom = cast(dict[str, JsonValue], sp.get("dominant_structure") or {})
        person_info[role] = {
            "name": pi["name"],
            "birth_datetime": pi["birth_datetime"],
            "normalized_birth_datetime": pi["normalized_birth_datetime"],
            "gender": pi["gender"],
        }
        natal_contexts[role] = {
            "four_pillars": chart["four_pillars"],
            "calendar_context": chart["calendar_context"],
            "element_distribution": chart["element_distribution"],
            "day_master": chart["day_master"],
            "preference_assessment": {
                "assessment_status": sp["assessment_status"],
                "dominant_structure": dom.get("label"),
                "useful_elements": sp["useful_elements"],
                "avoid_elements": sp["avoid_elements"],
                "neutral_elements": sp["neutral_elements"],
            },
        }
    return person_info, natal_contexts


def calculate_compatibility_analysis(
    person1: PersonInfo,
    person2: PersonInfo,
    relationship_type: Literal[
        "general", "marriage", "friendship", "business", "family"
    ] = "general",
    *,
    person1_zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    person2_zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    person1_birth_time_window: list[str] | None = None,
    person2_birth_time_window: list[str] | None = None,
) -> dict[str, JsonValue]:
    """Build both natal charts once and compute full compatibility facts."""
    window_meta: dict[str, JsonValue] = {}
    window_candidates: dict[str, JsonValue] = {}
    window_roles: set[str] = set()
    pure_unknown_roles: set[str] = set()
    eff_persons: dict[str, PersonInfo] = {"person1": person1, "person2": person2}
    policies = {
        "person1": person1_zi_hour_policy,
        "person2": person2_zi_hour_policy,
    }
    window_bounds_by_role: dict[str, tuple[str, str] | None] = {
        "person1": None,
        "person2": None,
    }
    for role, win in (
        ("person1", person1_birth_time_window),
        ("person2", person2_birth_time_window),
    ):
        base_person = eff_persons[role]
        if win is not None:
            updated, meta, cand_rows, bounds = _resolve_bazi_party_window(
                role, base_person, win, policies[role]
            )
            eff_persons[role] = updated
            window_meta[role] = meta
            if cand_rows is not None:
                window_roles.add(role)
                window_bounds_by_role[role] = bounds
                window_candidates[role] = cast(JsonValue, cand_rows)
        elif base_person.birth_time_unknown:
            pure_unknown_roles.add(role)

    contexts = {
        role: build_birth_computation_context(
            eff_persons[role],
            field_prefix=f"{role}_",
            zi_hour_policy=policies[role],
            window_bounds=window_bounds_by_role[role],
        )
        for role in ("person1", "person2")
    }
    natal_charts = {
        role: build_destiny_payload(context) for role, context in contexts.items()
    }
    p1_candidates = contexts["person1"].candidate_three_pillars or (
        contexts["person1"].birth_pillars,
    )
    p2_candidates = contexts["person2"].candidate_three_pillars or (
        contexts["person2"].birth_pillars,
    )
    unknown_roles = [
        role for role in ("person1", "person2") if "coverage" in natal_charts[role]
    ]
    any_boundary_sensitive = any(
        bool(
            (natal_charts[role].get("coverage") or {}).get("boundary_sensitive_pillars")
        )
        for role in unknown_roles
    )
    comp_status = (
        "boundary_ambiguous"
        if any_boundary_sensitive
        else (
            "incomplete_missing_hour"
            if unknown_roles
            else "not_adjudicated_engineering_cutoff_omitted"
        )
    )
    person_info, natal_contexts = _build_bazi_person_and_natal_contexts(natal_charts)
    payload: dict[str, JsonValue] = {
        "relationship_type": relationship_type,
        "person_info": person_info,
        "natal_contexts": natal_contexts,
        "element_relationship": _evaluate_element_relationship(
            p1_candidates,
            p2_candidates,
            natal_charts["person1"]["day_master"].get("element"),
            natal_charts["person2"]["day_master"].get("element"),
        ),
        "nayin_comparison": analyze_nayin_compatibility_candidates(
            p1_candidates, p2_candidates
        ),
        "day_pillar_synergy": analyze_day_pillar_synergy_candidates(
            p1_candidates, p2_candidates
        ),
        "element_complementarity": {
            "status": comp_status,
            "basis": "element_distribution_without_20pct_engineering_cutoff",
            "person1_element_distribution": (
                None
                if "person1" in unknown_roles
                else natal_charts["person1"]["element_distribution"]
            ),
            "person2_element_distribution": (
                None
                if "person2" in unknown_roles
                else natal_charts["person2"]["element_distribution"]
            ),
        },
        "cross_shensha": analyze_cross_shensha_candidates(p1_candidates, p2_candidates),
        "cross_chart_relations": cross_chart_relations_candidates(
            p1_candidates, p2_candidates
        ),
        "directional_ten_gods": compute_directional_ten_gods_candidates(
            p1_candidates, p2_candidates
        ),
    }
    if unknown_roles:
        omitted_components, cov_payload = _build_bazi_unknown_coverage(
            unknown_roles, natal_charts, window_roles, pure_unknown_roles
        )
        payload["status"] = "partial"
        payload["unavailable_fields"] = omitted_components
        payload["coverage"] = cov_payload
        if window_candidates:
            payload["birth_time_window_candidates"] = window_candidates
    elif window_meta:
        payload["status"] = "complete"
        payload["coverage"] = {"mode": "birth_time_window", "persons": window_meta}
    if window_meta:
        payload["birth_time_window"] = window_meta
    return payload


@dataclass(frozen=True)
class _ResolvedVedicPerson:
    person_info: dict[str, JsonValue]
    lunar_states: tuple[LunarState, ...]
    candidate_padas_by_group: tuple[tuple[int, ...], ...]
    mars_house: int | None
    ascendant_resolved: bool
    birth_time_unknown: bool
    birth_time_window: list[str] | None
    sample_count: int
    gender: Gender
    ephemeris_models: tuple[str, ...]


def _lunar_signature_with_padas(
    state: LunarState,
    padas: tuple[int, ...],
) -> dict[str, JsonValue]:
    sig = cast(dict[str, JsonValue], state.signature())
    if len(padas) == 1:
        sig["pada"] = padas[0]
    else:
        sig["pada"] = None
        sig["candidate_padas"] = list(padas)
    return sig


def _resolve_vedic_location(
    *,
    prefix: str,
    birth_place: str | None,
    birth_timezone: str | None,
    birth_longitude: float | None,
    birth_latitude: float | None,
) -> tuple[float | None, float | None, str, str]:
    place_text = (birth_place or "").strip()
    has_place = bool(place_text and place_text != "未提供")
    if (birth_longitude is None) != (birth_latitude is None) and not has_place:
        missing = (
            f"{prefix}birth_latitude"
            if birth_longitude is not None
            else f"{prefix}birth_longitude"
        )
        raise ParameterError(
            f"提供了单轴坐标时必须成对提供经纬度，缺少 {missing}。",
            [{"path": missing, "code": "incomplete_birth_location"}],
        )

    eff_lon = birth_longitude
    eff_lat = birth_latitude
    resolved_place = None
    if eff_lon is not None and eff_lat is not None:
        location_source = "birth_place" if has_place else "explicit_coordinates"
    elif has_place:
        resolved_place = resolve_birth_place_context(birth_place)
        eff_lon = resolved_place.longitude
        eff_lat = resolved_place.latitude
        location_source = (
            "birth_place" if eff_lon is not None and eff_lat is not None else "omitted"
        )
    else:
        location_source = "omitted"

    effective_timezone = birth_timezone
    if not effective_timezone:
        if resolved_place is None:
            resolved_place = resolve_birth_place_context(birth_place)
        effective_timezone = resolved_place.timezone
        if not effective_timezone:
            raise ParameterError(
                f"未知出生时区不能默认为UTC；请提供 {prefix}birth_timezone 或可唯一识别时区的 {prefix}birth_place",
                [{"path": f"{prefix}birth_timezone", "code": "missing_timezone"}],
            )
    return eff_lon, eff_lat, effective_timezone, location_source


def _build_vedic_carrier(
    *,
    prefix: str,
    name: str | None,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    h: int,
    m: int,
    s: int,
    birth_place: str | None,
    birth_timezone: str | None,
    birth_utc_offset: str | None,
    eff_lon: float | None,
    eff_lat: float | None,
    resolved_local: datetime | None = None,
) -> AstroBirthInfo | GeocentricBirthInfo:
    offset_arg = birth_utc_offset if resolved_local is None else None

    def _build() -> AstroBirthInfo | GeocentricBirthInfo:
        if eff_lon is not None and eff_lat is not None:
            return build_astro_birth_info(
                birth_year=birth_year,
                birth_month=birth_month,
                birth_day=birth_day,
                birth_hour=h,
                birth_minute=m,
                birth_second=s,
                name=name,
                birth_place=birth_place,
                birth_timezone=birth_timezone,
                birth_utc_offset=offset_arg,
                birth_longitude=eff_lon,
                birth_latitude=eff_lat,
                use_true_solar_time=False,
                require_resolved_timezone=True,
                resolved_local_datetime=resolved_local,
            )
        return build_geocentric_birth_info(
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            birth_hour=h,
            birth_minute=m,
            birth_second=s,
            name=name,
            birth_place=birth_place,
            birth_timezone=birth_timezone,
            birth_utc_offset=offset_arg,
            require_resolved_timezone=True,
            resolved_local_datetime=resolved_local,
        )

    return _run_prefixed(prefix, _build)


def _record_lunar_sample(
    moon_lon: float,
    states: list[LunarState],
    padas_by_group: dict[tuple[int, int, str], list[int]],
) -> None:
    state = moon_lunar_state(moon_lon)
    group_key = (state.rashi_index, state.nakshatra_index, state.vashya)
    if group_key not in padas_by_group:
        padas_by_group[group_key] = [state.pada]
        states.append(state)
    elif state.pada not in padas_by_group[group_key]:
        padas_by_group[group_key].append(state.pada)


def _sample_vedic_window(
    *,
    prefix: str,
    name: str | None,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_time_window: list[str],
    gender: Gender,
    birth_place: str | None,
    birth_timezone: str | None,
    effective_timezone: str,
    birth_utc_offset: str | None,
    eff_lon: float | None,
    eff_lat: float | None,
    location_source: str,
    ayanamsa: str,
    node_mode: str,
    ephemeris_policy: str,
) -> _ResolvedVedicPerson | tuple[int, int, int]:
    zone = parse_timezone_name(effective_timezone, issue_path=f"{prefix}birth_timezone")
    preimages = civil_clock_range_preimages(
        date(birth_year, birth_month, birth_day),
        zone,
        birth_time_window,
        explicit_offset=birth_utc_offset,
        offset_field=f"{prefix}birth_utc_offset",
        timezone_field=f"{prefix}birth_timezone",
    )
    if birth_time_window[0] == birth_time_window[1] and len(preimages) == 1:
        clock = time.fromisoformat(birth_time_window[0])
        return clock.hour, clock.minute, 0

    probes: list[datetime] = []
    for utc_start, utc_end in preimages:
        start = utc_start.as_datetime()
        assert start is not None
        last_second = int(utc_end.elapsed_since(utc_start).total_seconds()) - 1
        probes.extend(
            (start + timedelta(seconds=sec)).astimezone(zone)
            for sec in (*range(0, last_second, 1800), last_second)
        )
    win_states: list[LunarState] = []
    win_padas_by_group: dict[tuple[int, int, str], list[int]] = {}
    win_observed_models: set[str] = set()
    mars_houses: set[int | None] = set()
    probe_birth: AstroBirthInfo | GeocentricBirthInfo | None = None
    for local in probes:
        probe_birth = _build_vedic_carrier(
            prefix=prefix,
            name=name,
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            h=local.hour,
            m=local.minute,
            s=local.second,
            birth_place=birth_place,
            birth_timezone=birth_timezone,
            birth_utc_offset=birth_utc_offset,
            eff_lon=eff_lon,
            eff_lat=eff_lat,
            resolved_local=local,
        )
        pos = positions(
            probe_birth,
            ayanamsa=ayanamsa,
            node_mode=node_mode,
            ephemeris_policy=ephemeris_policy,
            cheshta_model="unadjudicated",
        )
        for m_name in pos.get("ephemeris_models") or ():
            if isinstance(m_name, str) and m_name:
                win_observed_models.add(m_name)
        lons = cast(dict[str, float], pos["longitudes"])
        _record_lunar_sample(float(lons["moon"]), win_states, win_padas_by_group)
        if bool(pos.get("ascendant_resolved", False)):
            m_rashi = int((float(lons["mars"]) % 360.0) // 30.0)
            a_rashi = int((float(pos["ascendant"]) % 360.0) // 30.0)
            mars_houses.add(((m_rashi - a_rashi) % 12) + 1)
        else:
            mars_houses.add(None)
    assert probe_birth is not None
    inv_mars = next(iter(mars_houses)) if len(mars_houses) == 1 else None
    return _ResolvedVedicPerson(
        person_info={
            "name": probe_birth.name,
            "gender": gender,
            "birth_datetime": (
                f"{birth_year:04d}-{birth_month:02d}-{birth_day:02d} "
                f"({birth_time_window[0]}-{birth_time_window[1]})"
            ),
            "utc_datetime": None,
            "birth_timezone": probe_birth.timezone,
            "birth_longitude": eff_lon,
            "birth_latitude": eff_lat,
            "birth_place": probe_birth.birth_place,
            "location_source": location_source,
            "birth_time_unknown": False,
        },
        lunar_states=tuple(win_states),
        candidate_padas_by_group=tuple(
            tuple(win_padas_by_group[(s.rashi_index, s.nakshatra_index, s.vashya)])
            for s in win_states
        ),
        mars_house=inv_mars,
        ascendant_resolved=inv_mars is not None,
        birth_time_unknown=False,
        birth_time_window=list(birth_time_window),
        sample_count=len(probes),
        gender=gender,
        ephemeris_models=tuple(sorted(win_observed_models)),
    )


def _sample_vedic_unknown(
    *,
    prefix: str,
    name: str | None,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    gender: Gender,
    birth_place: str | None,
    birth_timezone: str | None,
    effective_timezone: str,
    birth_utc_offset: str | None,
    eff_lon: float | None,
    eff_lat: float | None,
    location_source: str,
    ayanamsa: str,
    ephemeris_policy: str,
) -> _ResolvedVedicPerson:
    tzinfo = parse_timezone_name(
        effective_timezone, issue_path=f"{prefix}birth_timezone"
    )
    civil = date(birth_year, birth_month, birth_day)
    preimages = civil_clock_range_preimages(
        civil,
        tzinfo,
        explicit_offset=birth_utc_offset,
        offset_field=f"{prefix}birth_utc_offset",
        timezone_field=f"{prefix}birth_timezone",
    )
    first_valid = preimages[0][0].as_datetime()
    assert first_valid is not None
    local = first_valid.astimezone(tzinfo)
    ref_birth = _build_vedic_carrier(
        prefix=prefix,
        name=name,
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        h=local.hour,
        m=local.minute,
        s=local.second,
        birth_place=birth_place,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        eff_lon=eff_lon,
        eff_lat=eff_lat,
        resolved_local=local,
    )

    states: list[LunarState] = []
    padas_by_group: dict[tuple[int, int, str], list[int]] = {}
    observed_models: set[str] = set()
    step_seconds = 7200
    for utc_start, utc_end in preimages:
        start_dt = utc_start.as_datetime()
        end_dt = utc_end.as_datetime()
        assert start_dt is not None and end_dt is not None
        total_seconds = max(1, int((end_dt - start_dt).total_seconds()))
        offsets_sec = list(range(0, total_seconds, step_seconds))
        last_sec = max(0, total_seconds - 1)
        if not offsets_sec or offsets_sec[-1] != last_sec:
            offsets_sec.append(last_sec)
        for sec in offsets_sec:
            sample = moon_longitude(
                ref_birth,
                moment=start_dt + timedelta(seconds=sec),
                ayanamsa=ayanamsa,
                ephemeris_policy=ephemeris_policy,
            )
            model = sample.get("ephemeris_model")
            if isinstance(model, str) and model:
                observed_models.add(model)
            _record_lunar_sample(
                float(sample["moon_longitude"]), states, padas_by_group
            )

    return _ResolvedVedicPerson(
        person_info={
            "name": ref_birth.name,
            "gender": gender,
            "birth_datetime": civil.isoformat(),
            "utc_datetime": None,
            "birth_timezone": ref_birth.timezone,
            "birth_longitude": (
                ref_birth.longitude if isinstance(ref_birth, AstroBirthInfo) else None
            ),
            "birth_latitude": (
                ref_birth.latitude if isinstance(ref_birth, AstroBirthInfo) else None
            ),
            "birth_place": ref_birth.birth_place,
            "location_source": location_source,
            "birth_time_unknown": True,
        },
        lunar_states=tuple(states),
        candidate_padas_by_group=tuple(
            tuple(padas_by_group[(s.rashi_index, s.nakshatra_index, s.vashya)])
            for s in states
        ),
        mars_house=None,
        ascendant_resolved=False,
        birth_time_unknown=True,
        birth_time_window=None,
        sample_count=0,
        gender=gender,
        ephemeris_models=tuple(sorted(observed_models)),
    )


def _resolve_vedic_person_inputs(
    *,
    prefix: str,
    name: str | None,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int | None,
    birth_time_unknown: bool,
    birth_time_window: list[str] | None = None,
    birth_minute: int,
    birth_second: int | None,
    gender: Gender,
    birth_place: str | None,
    birth_timezone: str | None,
    birth_utc_offset: str | None,
    birth_longitude: float | None,
    birth_latitude: float | None,
    ayanamsa: str,
    node_mode: str,
    ephemeris_policy: str,
) -> _ResolvedVedicPerson:
    eff_lon, eff_lat, effective_timezone, location_source = _resolve_vedic_location(
        prefix=prefix,
        birth_place=birth_place,
        birth_timezone=birth_timezone,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
    )
    if birth_time_window is not None:
        win_result = _sample_vedic_window(
            prefix=prefix,
            name=name,
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            birth_time_window=birth_time_window,
            gender=gender,
            birth_place=birth_place,
            birth_timezone=birth_timezone,
            effective_timezone=effective_timezone,
            birth_utc_offset=birth_utc_offset,
            eff_lon=eff_lon,
            eff_lat=eff_lat,
            location_source=location_source,
            ayanamsa=ayanamsa,
            node_mode=node_mode,
            ephemeris_policy=ephemeris_policy,
        )
        if isinstance(win_result, _ResolvedVedicPerson):
            return win_result
        birth_hour, birth_minute, birth_second = win_result

    if birth_time_unknown:
        if birth_hour is not None or birth_second is not None or birth_minute != 0:
            raise ParameterError(
                f"{prefix}birth_time_unknown=True 时不能提供具体时分秒。",
                [
                    {
                        "path": f"{prefix}birth_hour",
                        "code": "conflicting_unknown_birth_time",
                    }
                ],
            )
        return _sample_vedic_unknown(
            prefix=prefix,
            name=name,
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            gender=gender,
            birth_place=birth_place,
            birth_timezone=birth_timezone,
            effective_timezone=effective_timezone,
            birth_utc_offset=birth_utc_offset,
            eff_lon=eff_lon,
            eff_lat=eff_lat,
            location_source=location_source,
            ayanamsa=ayanamsa,
            ephemeris_policy=ephemeris_policy,
        )

    if birth_hour is None:
        raise ParameterError(
            f"缺少 {prefix}birth_hour；如未知请设置 {prefix}birth_time_unknown=True。",
            [{"path": f"{prefix}birth_hour", "code": "missing_birth_hour"}],
        )
    birth = _build_vedic_carrier(
        prefix=prefix,
        name=name,
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        h=birth_hour,
        m=birth_minute,
        s=0 if birth_second is None else birth_second,
        birth_place=birth_place,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        eff_lon=eff_lon,
        eff_lat=eff_lat,
    )
    pos = positions(
        birth,
        ayanamsa=ayanamsa,
        node_mode=node_mode,
        ephemeris_policy=ephemeris_policy,
    )
    longitudes = cast(dict[str, float], pos["longitudes"])
    state = moon_lunar_state(float(longitudes["moon"]))
    asc_resolved = bool(pos.get("ascendant_resolved", True))
    mars_house: int | None = None
    if asc_resolved:
        mars_rashi = int((float(longitudes["mars"]) % 360.0) // 30.0)
        asc_rashi = int((float(pos["ascendant"]) % 360.0) // 30.0)
        mars_house = ((mars_rashi - asc_rashi) % 12) + 1
    models = tuple(
        str(m) for m in (pos.get("ephemeris_models") or ()) if isinstance(m, str) and m
    )
    return _ResolvedVedicPerson(
        person_info={
            "name": birth.name,
            "gender": gender,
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
            "birth_time_unknown": False,
        },
        lunar_states=(state,),
        candidate_padas_by_group=((state.pada,),),
        mars_house=mars_house,
        ascendant_resolved=asc_resolved,
        birth_time_unknown=False,
        birth_time_window=(
            list(birth_time_window) if birth_time_window is not None else None
        ),
        sample_count=1,
        gender=gender,
        ephemeris_models=models,
    )


_ManglikResult = (
    dict[str, JsonValue]
    | Literal[
        "unavailable_unknown_birth_time",
        "unavailable_birth_time_window",
        "unavailable_missing_coordinates",
        "unavailable_unresolved_ascendant",
    ]
)


def _evaluate_manglik_dosha(
    p1: _ResolvedVedicPerson,
    p2: _ResolvedVedicPerson,
    missing_coords_persons: list[JsonValue],
    windowed_persons: list[JsonValue],
) -> _ManglikResult:
    if p1.birth_time_unknown or p2.birth_time_unknown:
        return "unavailable_unknown_birth_time"
    if missing_coords_persons:
        return "unavailable_missing_coordinates"
    if p1.mars_house is None or p2.mars_house is None:
        return (
            "unavailable_birth_time_window"
            if windowed_persons
            else "unavailable_unresolved_ascendant"
        )
    return evaluate_manglik_from_houses(p1.mars_house, p2.mars_house)


def _build_vedic_single_result(
    p1: _ResolvedVedicPerson,
    p2: _ResolvedVedicPerson,
    *,
    manglik_dosha: _ManglikResult,
    unknown_persons: list[JsonValue],
    windowed_persons: list[JsonValue],
    missing_coords_persons: list[JsonValue],
    vedic_win_meta: dict[str, JsonValue],
    provenance: dict[str, JsonValue],
) -> dict[str, JsonValue]:
    s1, s2 = p1.lunar_states[0], p2.lunar_states[0]
    padas1, padas2 = p1.candidate_padas_by_group[0], p2.candidate_padas_by_group[0]
    core_res = compute_ashtakoota(
        s1,
        s2,
        person1_gender=p1.gender,
        person2_gender=p2.gender,
        manglik_dosha=manglik_dosha,
    )
    if (
        s1.nakshatra_index == s2.nakshatra_index
        and (len(padas1) > 1 or len(padas2) > 1)
        and not (set(padas1) & set(padas2))
    ):
        cancellations = list(cast(list[JsonValue], core_res["parihara_cancellations"]))
        if "nadi_dosha_cancelled_same_nakshatra_different_pada" not in cancellations:
            cancellations.append("nadi_dosha_cancelled_same_nakshatra_different_pada")
        core_res["parihara_cancellations"] = cancellations
    cov_mode = (
        "untimed_lunar_invariant"
        if unknown_persons
        else ("birth_time_window" if windowed_persons else "timed")
    )
    cov: dict[str, JsonValue] = {
        "mode": cov_mode,
        "unknown_birth_time_persons": unknown_persons,
        "boundary_crossing_persons": [],
    }
    if windowed_persons:
        cov["windowed_persons"] = windowed_persons
    if missing_coords_persons:
        cov["missing_coordinates_persons"] = missing_coords_persons
    out_status: Literal["complete", "partial"] = (
        "partial"
        if (
            (not unknown_persons and bool(missing_coords_persons))
            or (
                isinstance(manglik_dosha, str)
                and manglik_dosha.startswith("unavailable_")
            )
        )
        else "complete"
    )
    out: dict[str, JsonValue] = {
        "status": out_status,
        **(
            {"unavailable_fields": ["doshas.manglik_dosha"]}
            if out_status == "partial"
            else {}
        ),
        "person_info": {"person1": p1.person_info, "person2": p2.person_info},
        "person1_lunar": _lunar_signature_with_padas(s1, padas1),
        "person2_lunar": _lunar_signature_with_padas(s2, padas2),
        **core_res,
        "coverage": cov,
        "provenance": provenance,
    }
    if vedic_win_meta:
        out["birth_time_window"] = vedic_win_meta
    return out


def _build_vedic_partial_result(
    p1: _ResolvedVedicPerson,
    p2: _ResolvedVedicPerson,
    *,
    manglik_dosha: _ManglikResult,
    unknown_persons: list[JsonValue],
    windowed_persons: list[JsonValue],
    missing_coords_persons: list[JsonValue],
    vedic_win_meta: dict[str, JsonValue],
    provenance: dict[str, JsonValue],
) -> dict[str, JsonValue]:
    both_single = len(p1.lunar_states) == 1 and len(p2.lunar_states) == 1
    same_nak = (
        both_single
        and p1.lunar_states[0].nakshatra_index == p2.lunar_states[0].nakshatra_index
    )
    boundary_persons: list[JsonValue] = []
    if len(p1.lunar_states) > 1 or (
        same_nak and len(p1.candidate_padas_by_group[0]) > 1
    ):
        boundary_persons.append("person1")
    if len(p2.lunar_states) > 1 or (
        same_nak and len(p2.candidate_padas_by_group[0]) > 1
    ):
        boundary_persons.append("person2")

    candidates: list[JsonValue] = []
    totals: list[float] = []
    nadi_flags: set[bool] = set()
    bhakoot_flags: set[bool] = set()
    for (s1, padas1), (s2, padas2) in product(
        zip(p1.lunar_states, p1.candidate_padas_by_group),
        zip(p2.lunar_states, p2.candidate_padas_by_group),
    ):
        if s1.nakshatra_index == s2.nakshatra_index and (
            len(padas1) > 1 or len(padas2) > 1
        ):
            pada_supports: tuple[tuple[tuple[int, ...], tuple[int, ...]], ...] = tuple(
                ((fp,), (sp,)) for fp, sp in product(padas1, padas2)
            )
        else:
            pada_supports = ((padas1, padas2),)
        for first_support, second_support in pada_supports:
            cand_s1 = replace(s1, pada=first_support[0])
            cand_s2 = replace(s2, pada=second_support[0])
            c_res = compute_ashtakoota(
                cand_s1,
                cand_s2,
                person1_gender=p1.gender,
                person2_gender=p2.gender,
                manglik_dosha=manglik_dosha,
            )
            totals.append(cast(float, c_res["koota_points_total"]))
            c_doshas = cast(dict[str, JsonValue], c_res["doshas"])
            nadi_flags.add(bool(c_doshas["nadi_dosha"]))
            bhakoot_flags.add(bool(c_doshas["bhakoot_dosha"]))
            candidates.append(
                {
                    "person1_lunar": _lunar_signature_with_padas(
                        cand_s1, first_support
                    ),
                    "person2_lunar": _lunar_signature_with_padas(
                        cand_s2, second_support
                    ),
                    **c_res,
                }
            )

    p1_cands: list[JsonValue] = [
        _lunar_signature_with_padas(s, padas)
        for s, padas in zip(p1.lunar_states, p1.candidate_padas_by_group)
    ]
    p2_cands: list[JsonValue] = [
        _lunar_signature_with_padas(s, padas)
        for s, padas in zip(p2.lunar_states, p2.candidate_padas_by_group)
    ]
    unavail_fields: list[JsonValue] = ["kootas"]
    if len(p1.lunar_states) != 1:
        unavail_fields.append("person1_lunar")
    if len(p2.lunar_states) != 1:
        unavail_fields.append("person2_lunar")
    if len(set(totals)) != 1:
        unavail_fields.append("koota_points_total")
    if len(nadi_flags) != 1:
        unavail_fields.append("doshas.nadi_dosha")
    if len(bhakoot_flags) != 1:
        unavail_fields.append("doshas.bhakoot_dosha")
    if manglik_dosha is None or str(manglik_dosha).startswith("unavailable_"):
        unavail_fields.append("doshas.manglik_dosha")
    out_partial: dict[str, JsonValue] = {
        "status": "partial",
        "unavailable_fields": unavail_fields,
        "person_info": {"person1": p1.person_info, "person2": p2.person_info},
        "person1_lunar": (
            _lunar_signature_with_padas(
                p1.lunar_states[0], p1.candidate_padas_by_group[0]
            )
            if len(p1.lunar_states) == 1
            else None
        ),
        "person2_lunar": (
            _lunar_signature_with_padas(
                p2.lunar_states[0], p2.candidate_padas_by_group[0]
            )
            if len(p2.lunar_states) == 1
            else None
        ),
        "kootas": None,
        "koota_points_total": totals[0] if len(set(totals)) == 1 else None,
        "koota_points_range": {"min": min(totals), "max": max(totals)},
        "max_points": 36.0,
        "doshas": {
            "nadi_dosha": next(iter(nadi_flags)) if len(nadi_flags) == 1 else None,
            "bhakoot_dosha": (
                next(iter(bhakoot_flags)) if len(bhakoot_flags) == 1 else None
            ),
            "manglik_dosha": manglik_dosha,
        },
        "parihara_cancellations": [],
        "candidates": candidates,
        "coverage": {
            "mode": "untimed_lunar_boundary_crossing",
            "unknown_birth_time_persons": unknown_persons,
            "boundary_crossing_persons": boundary_persons,
            "person1_lunar_candidates": p1_cands,
            "person2_lunar_candidates": p2_cands,
            **({"windowed_persons": windowed_persons} if windowed_persons else {}),
            **(
                {"missing_coordinates_persons": missing_coords_persons}
                if missing_coords_persons
                else {}
            ),
        },
        "provenance": provenance,
    }
    if vedic_win_meta:
        out_partial["birth_time_window"] = vedic_win_meta
    return out_partial


def calculate_vedic_compatibility(
    *,
    person1_birth_year: int,
    person1_birth_month: int,
    person1_birth_day: int,
    person1_birth_hour: int | None = None,
    person1_birth_time_unknown: bool = False,
    person1_birth_time_window: list[str] | None = None,
    person1_birth_minute: int = 0,
    person1_birth_second: int | None = None,
    person1_name: str | None = None,
    person1_gender: Gender = "unknown",
    person1_birth_place: str | None = None,
    person1_birth_timezone: str | None = None,
    person1_birth_utc_offset: str | None = None,
    person1_birth_longitude: float | None = None,
    person1_birth_latitude: float | None = None,
    person2_birth_year: int,
    person2_birth_month: int,
    person2_birth_day: int,
    person2_birth_hour: int | None = None,
    person2_birth_time_unknown: bool = False,
    person2_birth_time_window: list[str] | None = None,
    person2_birth_minute: int = 0,
    person2_birth_second: int | None = None,
    person2_name: str | None = None,
    person2_gender: Gender = "unknown",
    person2_birth_place: str | None = None,
    person2_birth_timezone: str | None = None,
    person2_birth_utc_offset: str | None = None,
    person2_birth_longitude: float | None = None,
    person2_birth_latitude: float | None = None,
    ayanamsa: str = "lahiri",
    node_mode: str = "mean",
    ephemeris_policy: str = "auto",
) -> dict[str, JsonValue]:
    """Compute Vedic Ashtakoota (8-Koota) points, classical doshas, and parihara cancellations."""
    p1 = _resolve_vedic_person_inputs(
        prefix="person1_",
        name=person1_name,
        birth_year=person1_birth_year,
        birth_month=person1_birth_month,
        birth_day=person1_birth_day,
        birth_hour=person1_birth_hour,
        birth_time_unknown=person1_birth_time_unknown,
        birth_time_window=person1_birth_time_window,
        birth_minute=person1_birth_minute,
        birth_second=person1_birth_second,
        gender=person1_gender,
        birth_place=person1_birth_place,
        birth_timezone=person1_birth_timezone,
        birth_utc_offset=person1_birth_utc_offset,
        birth_longitude=person1_birth_longitude,
        birth_latitude=person1_birth_latitude,
        ayanamsa=ayanamsa,
        node_mode=node_mode,
        ephemeris_policy=ephemeris_policy,
    )
    p2 = _resolve_vedic_person_inputs(
        prefix="person2_",
        name=person2_name,
        birth_year=person2_birth_year,
        birth_month=person2_birth_month,
        birth_day=person2_birth_day,
        birth_hour=person2_birth_hour,
        birth_time_unknown=person2_birth_time_unknown,
        birth_time_window=person2_birth_time_window,
        birth_minute=person2_birth_minute,
        birth_second=person2_birth_second,
        gender=person2_gender,
        birth_place=person2_birth_place,
        birth_timezone=person2_birth_timezone,
        birth_utc_offset=person2_birth_utc_offset,
        birth_longitude=person2_birth_longitude,
        birth_latitude=person2_birth_latitude,
        ayanamsa=ayanamsa,
        node_mode=node_mode,
        ephemeris_policy=ephemeris_policy,
    )

    missing_coords_persons: list[JsonValue] = [
        role
        for role, person in (("person1", p1), ("person2", p2))
        if person.person_info.get("location_source") == "omitted"
    ]
    windowed_persons: list[JsonValue] = [
        role
        for role, person in (("person1", p1), ("person2", p2))
        if person.birth_time_window is not None
    ]
    vedic_win_meta: dict[str, JsonValue] = {
        role: {
            "window": cast(JsonValue, list(person.birth_time_window)),
            "sample_count": person.sample_count,
        }
        for role, person in (("person1", p1), ("person2", p2))
        if person.birth_time_window is not None
    }
    unknown_persons: list[JsonValue] = [
        role
        for role, person in (("person1", p1), ("person2", p2))
        if person.birth_time_unknown
    ]
    manglik_dosha = _evaluate_manglik_dosha(
        p1, p2, missing_coords_persons, windowed_persons
    )
    _, combined_models = summarize_observed_models(
        [*p1.ephemeris_models, *p2.ephemeris_models]
    )
    provenance: dict[str, JsonValue] = {
        "ruleset_id": "parashari_ashtakoota_v1",
        "ayanamsa": ayanamsa,
        "node_mode": node_mode,
        "ephemeris_policy": ephemeris_policy,
        "ephemeris_models": list(combined_models),
    }

    if len(p1.lunar_states) == 1 and len(p2.lunar_states) == 1:
        s1, s2 = p1.lunar_states[0], p2.lunar_states[0]
        padas1, padas2 = p1.candidate_padas_by_group[0], p2.candidate_padas_by_group[0]
        same_nak_ambiguous_pada = (
            s1.nakshatra_index == s2.nakshatra_index
            and (len(padas1) > 1 or len(padas2) > 1)
            and bool(set(padas1) & set(padas2))
        )
        if not same_nak_ambiguous_pada:
            return _build_vedic_single_result(
                p1,
                p2,
                manglik_dosha=manglik_dosha,
                unknown_persons=unknown_persons,
                windowed_persons=windowed_persons,
                missing_coords_persons=missing_coords_persons,
                vedic_win_meta=vedic_win_meta,
                provenance=provenance,
            )

    return _build_vedic_partial_result(
        p1,
        p2,
        manglik_dosha=manglik_dosha,
        unknown_persons=unknown_persons,
        windowed_persons=windowed_persons,
        missing_coords_persons=missing_coords_persons,
        vedic_win_meta=vedic_win_meta,
        provenance=provenance,
    )


def _ziwei_unknown_compat_bundle(
    person: PersonInfo,
    *,
    birth_utc_offset: str | None,
    school: str,
    astro_type: str,
    rule_profile: str,
    sihua_source: str,
    brightness_source: ZiweiBrightnessSource,
    day_divide: str,
    year_boundary_policy: str,
    natal_leap_month_policy: ZiweiNatalLeapMonthPolicy | None,
    cands: Sequence[Mapping[str, object]] | None = None,
    birth_time_window: list[str] | None = None,
) -> tuple[
    dict[str, JsonValue],
    list[dict[str, JsonValue]],
    dict[str, object],
    dict[str, list[str]],
]:
    if cands is None:
        resolved_cands: Sequence[Mapping[str, object]] = (
            resolve_eastern_birth_time_window(
                person,
                ["00:00", "23:59"],
                birth_utc_offset=birth_utc_offset,
                boundary_terms=("立春",) if year_boundary_policy == "lichun" else (),
            ).candidates
        )
    else:
        resolved_cands = cands
    cand_rows: list[dict[str, JsonValue]] = []
    ref_chart: dict[str, object] | None = None
    ref_seed = None
    year_stems: set[str] = set()
    lunar_keys: set[tuple[object, ...]] = set()
    out_of_lunar_range_slots: list[str] = []
    for cand in resolved_cands:
        cand_person = apply_candidate_clock(
            person, cand, fallback_offset=birth_utc_offset
        )
        try:
            cand_seed = build_ziwei_person_seed(
                cand_person, birth_utc_offset=cand_person.birth_utc_offset
            )
            chart = build_ziwei_chart(
                cand_seed,
                cand_person.gender or "unknown",
                school=school,
                astro_type=astro_type,
                rule_profile=rule_profile,
                sihua_source=sihua_source,
                brightness_source=brightness_source,
                day_divide=day_divide,
                year_divide=year_boundary_policy,
                natal_leap_month_policy=natal_leap_month_policy,
                include_calendar_basis=False,
            )
        except (ValueError, ParameterError) as exc:
            if (
                isinstance(exc, ParameterError)
                and any(
                    iss.get("code") == "out_of_supported_range" for iss in exc.issues
                )
            ) or "仅支持公历" in str(exc):
                out_of_lunar_range_slots.append(str(cand["slot_id"]))
                continue
            raise
        ming = chart["ming_gong"]
        shen = chart["shen_gong"]
        by_name = {p["palace_name"]: p for p in chart["palaces"]}
        ming_palace = by_name.get(ming["name"], {})
        cand_rows.append(
            {
                **candidate_clock_fields(cand),
                "ming_palace_branch": cast(JsonValue, ming.get("branch")),
                "ming_palace_ganzhi": cast(JsonValue, ming_palace.get("palace_ganzhi")),
                "shen_palace_branch": cast(JsonValue, shen.get("branch")),
                "five_elements_class": cast(JsonValue, chart["wuxing_ju"].get("label")),
            }
        )
        year_stems.add(str(chart["year_stem"]))
        ld = chart["lunar_date"]
        lunar_keys.add(
            (ld.get("year"), ld.get("month"), ld.get("day"), ld.get("is_leap_month"))
        )
        if ref_chart is None:
            ref_chart = chart
            ref_seed = cand_seed
    if ref_chart is None or ref_seed is None:
        raise ParameterError(
            "所选出生时辰窗口超出农历受支持年份范围（1899-2100）。",
            [{"path": "birth_date", "code": "out_of_supported_range"}],
        )
    boundary_sensitive: list[str] = []
    if len(year_stems) > 1:
        boundary_sensitive.append("year_stem")
    if len(lunar_keys) > 1:
        boundary_sensitive.append("lunar_date")
    summary: dict[str, JsonValue] = {
        "name": person.name or "未提供",
        "gender": canonical_gender(person.gender),
        "birth_datetime": (
            f"{person.birth_year:04d}-{person.birth_month:02d}-{person.birth_day:02d} ({birth_time_window[0]}-{birth_time_window[1]})"
            if birth_time_window is not None
            else f"{person.birth_year:04d}-{person.birth_month:02d}-{person.birth_day:02d} (时段未知)"
        ),
        "birth_time_unknown": birth_time_window is None,
        "birth_place": person.birth_place or "未提供",
        "birth_timezone": ref_seed.timezone,
        "birth_longitude": ref_seed.longitude,
        "time_algorithm": "真太阳时" if ref_seed.applied_true_solar else "直接时间",
        "ming_gong": None,
        "shen_gong": None,
        "wuxing_ju": None,
        "year_stem": (
            cast(JsonValue, ref_chart["year_stem"]) if len(year_stems) == 1 else None
        ),
        "lunar_date": (
            cast(JsonValue, ref_chart["lunar_date"]) if len(lunar_keys) == 1 else None
        ),
    }
    return (
        summary,
        cand_rows,
        ref_chart,
        {
            "boundary_sensitive_fields": boundary_sensitive,
            "out_of_lunar_range_slots": out_of_lunar_range_slots,
        },
    )


@dataclass(frozen=True)
class _ZiweiChartOptions:
    school: str
    astro_type: str
    rule_profile: str
    sihua_source: str
    brightness_source: ZiweiBrightnessSource
    day_divide: str
    year_boundary_policy: str
    natal_leap_month_policy: ZiweiNatalLeapMonthPolicy | None


@dataclass(frozen=True)
class _ZiweiPartyInput:
    role: str
    birth_year: int
    birth_month: int
    birth_day: int
    birth_hour: int | None
    birth_time_unknown: bool
    birth_time_window: list[str] | None
    birth_minute: int
    birth_second: int | None
    name: str | None
    gender: Gender
    birth_place: str | None
    birth_timezone: str | None
    birth_utc_offset: str | None
    birth_longitude: float | None
    use_true_solar_time: bool
    true_solar_explicit: bool

    def build_person(
        self,
        *,
        hour: int | None,
        minute: int,
        second: int | None,
        offset: str | None,
        unknown: bool,
    ) -> PersonInfo:
        return build_person_info(
            name=self.name,
            birth_year=self.birth_year,
            birth_month=self.birth_month,
            birth_day=self.birth_day,
            birth_hour=hour,
            birth_time_unknown=unknown,
            birth_minute=minute,
            birth_second=second,
            gender=self.gender,
            birth_place=self.birth_place,
            birth_timezone=self.birth_timezone,
            birth_utc_offset=offset,
            birth_longitude=self.birth_longitude,
            use_true_solar_time=self.use_true_solar_time,
            true_solar_explicit=self.true_solar_explicit,
        )


def _resolve_ziwei_party_window(
    party: _ZiweiPartyInput,
    opts: _ZiweiChartOptions,
) -> tuple[
    PersonInfo,
    str | None,
    dict[str, JsonValue] | None,
    Sequence[Mapping[str, object]] | None,
]:
    if party.birth_time_window is None:
        return (
            party.build_person(
                hour=party.birth_hour,
                minute=party.birth_minute,
                second=party.birth_second,
                offset=party.birth_utc_offset,
                unknown=party.birth_time_unknown,
            ),
            party.birth_utc_offset,
            None,
            None,
        )
    probe = party.build_person(
        hour=None,
        minute=0,
        second=None,
        offset=party.birth_utc_offset,
        unknown=True,
    )
    win_res = _run_prefixed(
        party.role,
        lambda: resolve_eastern_birth_time_window(
            probe,
            party.birth_time_window or [],
            birth_utc_offset=party.birth_utc_offset,
            boundary_terms=("立春",) if opts.year_boundary_policy == "lichun" else (),
        ),
    )
    cands = win_res.candidates
    if win_res.is_single_invariant:
        cand = cands[0]
        eff_off = (
            str(cand["birth_utc_offset"])
            if isinstance(cand.get("birth_utc_offset"), str)
            else party.birth_utc_offset
        )
        person = party.build_person(
            hour=cand["representative_hour"],
            minute=cand["representative_minute"],
            second=None,
            offset=eff_off,
            unknown=party.birth_time_unknown,
        )
        meta: dict[str, JsonValue] = {
            "window": list(party.birth_time_window),
            "shichen_count": 1,
            "resolved_shichen": cast(JsonValue, cand["shichen"]),
            "slot_id": cast(JsonValue, cand["slot_id"]),
        }
        return person, eff_off, meta, None
    person = party.build_person(
        hour=party.birth_hour,
        minute=party.birth_minute,
        second=party.birth_second,
        offset=party.birth_utc_offset,
        unknown=True,
    )
    meta = {"window": list(party.birth_time_window), **window_counts(cands)}
    return person, party.birth_utc_offset, meta, cands


def _summarize_ziwei_party(
    person: PersonInfo,
    seed: MetaphysicsSeed,
    chart: dict[str, object],
) -> dict[str, JsonValue]:
    return {
        "name": person.name or "未提供",
        "gender": canonical_gender(person.gender),
        "birth_datetime": format_birth_datetime_display(
            seed.input_datetime, include_minutes=True
        ),
        "normalized_birth_datetime": format_birth_datetime_display(
            seed.clock, include_minutes=True
        ),
        "birth_place": person.birth_place or "未提供",
        "birth_timezone": seed.timezone,
        "birth_longitude": seed.longitude,
        "time_algorithm": "真太阳时" if seed.applied_true_solar else "直接时间",
        "ming_gong": cast(JsonValue, chart["ming_gong"]),
        "shen_gong": cast(JsonValue, chart["shen_gong"]),
        "wuxing_ju": cast(JsonValue, chart["wuxing_ju"]),
        "year_stem": cast(JsonValue, chart["year_stem"]),
        "lunar_date": cast(JsonValue, chart["lunar_date"]),
    }


def _build_ziwei_chart_for_person(
    role: str,
    person: PersonInfo,
    offset: str | None,
    opts: _ZiweiChartOptions,
) -> tuple[MetaphysicsSeed, dict[str, object]]:
    seed = _run_prefixed(
        role, lambda: build_ziwei_person_seed(person, birth_utc_offset=offset)
    )
    chart = build_ziwei_chart(
        seed,
        person.gender or "unknown",
        school=opts.school,
        astro_type=opts.astro_type,
        rule_profile=opts.rule_profile,
        sihua_source=opts.sihua_source,
        brightness_source=opts.brightness_source,
        day_divide=opts.day_divide,
        year_divide=opts.year_boundary_policy,
        natal_leap_month_policy=opts.natal_leap_month_policy,
        include_calendar_basis=False,
    )
    return seed, chart


def _build_ziwei_partial_compat(
    resolved_parties: list[
        tuple[
            _ZiweiPartyInput,
            PersonInfo,
            str | None,
            Sequence[Mapping[str, object]] | None,
        ]
    ],
    opts: _ZiweiChartOptions,
    ziwei_win_meta: dict[str, JsonValue],
) -> dict[str, JsonValue]:
    partial_person_summary: dict[str, JsonValue] = {}
    extra_candidates: dict[str, JsonValue] = {}
    ref_chart: dict[str, object] | None = None
    extra_unavail: list[str] = []
    extra_cov: dict[str, JsonValue] = {}
    for party, person, off, win_cands in resolved_parties:
        role = party.role
        if party.birth_time_unknown or win_cands is not None:

            def _load_bundle() -> tuple[
                dict[str, JsonValue],
                list[dict[str, JsonValue]],
                dict[str, object],
                dict[str, list[str]],
            ]:
                return _ziwei_unknown_compat_bundle(
                    person,
                    birth_utc_offset=off,
                    school=opts.school,
                    astro_type=opts.astro_type,
                    rule_profile=opts.rule_profile,
                    sihua_source=opts.sihua_source,
                    brightness_source=opts.brightness_source,
                    day_divide=opts.day_divide,
                    year_boundary_policy=opts.year_boundary_policy,
                    natal_leap_month_policy=opts.natal_leap_month_policy,
                    cands=win_cands,
                    birth_time_window=(
                        party.birth_time_window if win_cands is not None else None
                    ),
                )

            p_summary, p_cands, r_chart, p_meta = _run_prefixed(role, _load_bundle)
            partial_person_summary[role] = p_summary
            extra_candidates[f"{role}_candidates"] = cast(JsonValue, p_cands)
            if p_meta["boundary_sensitive_fields"]:
                for fld in p_meta["boundary_sensitive_fields"]:
                    extra_unavail.append(f"{role}.{fld}")
                extra_cov[f"{role}_boundary_sensitive_fields"] = cast(
                    JsonValue, p_meta["boundary_sensitive_fields"]
                )
            if p_meta["out_of_lunar_range_slots"]:
                if "out_of_lunar_range_slots" not in extra_unavail:
                    extra_unavail.append("out_of_lunar_range_slots")
                extra_cov[f"{role}_out_of_lunar_range_slots"] = cast(
                    JsonValue, p_meta["out_of_lunar_range_slots"]
                )
            if ref_chart is None:
                ref_chart = r_chart
        else:
            seed, chart = _build_ziwei_chart_for_person(role, person, off, opts)
            partial_person_summary[role] = _summarize_ziwei_party(person, seed, chart)
            if ref_chart is None:
                ref_chart = chart

    if ref_chart is None:
        raise ParameterError(
            "所选出生时辰窗口超出农历受支持年份范围（1899-2100）。",
            [{"path": "birth_date", "code": "out_of_supported_range"}],
        )
    has_win_cands = any(wc is not None for _, _, _, wc in resolved_parties)
    any_unknown = any(pt.birth_time_unknown for pt, _, _, _ in resolved_parties)
    ruleset = cast(dict[str, JsonValue], ref_chart.get("ruleset") or {})
    return {
        "status": "partial",
        "school": cast(JsonValue, ref_chart["school"]),
        "astro_type": cast(JsonValue, ref_chart["astro_type"]),
        "person_info": partial_person_summary,
        "coverage": {
            "mode": (
                "birth_time_window"
                if (has_win_cands and not any_unknown)
                else "birth_time_unknown"
            ),
            "person1_birth_time_unknown": resolved_parties[0][0].birth_time_unknown,
            "person2_birth_time_unknown": resolved_parties[1][0].birth_time_unknown,
            **extra_cov,
        },
        **({"birth_time_window": ziwei_win_meta} if ziwei_win_meta else {}),
        "unavailable_fields": [
            "person1_to_person2_flying_sihua",
            "person2_to_person1_flying_sihua",
            "palace_overlay",
            *extra_unavail,
        ],
        **extra_candidates,
        "provenance": {
            "school": cast(JsonValue, ref_chart.get("school")),
            "astro_type": cast(JsonValue, ref_chart.get("astro_type")),
            "rule_profile": ruleset.get("id"),
            "sihua_source": ruleset.get("sihua_source"),
            "sihua_rule": ruleset.get("sihua_rule"),
            "day_divide": ruleset.get("day_divide"),
            "year_divide": ruleset.get("year_divide"),
            "ruleset": dict(ruleset),
        },
    }


def calculate_ziwei_compatibility(
    *,
    person1_birth_year: int,
    person1_birth_month: int,
    person1_birth_day: int,
    person1_birth_hour: int | None = None,
    person1_birth_time_unknown: bool = False,
    person1_birth_time_window: list[str] | None = None,
    person1_birth_minute: int = 0,
    person1_birth_second: int | None = None,
    person1_name: str | None = None,
    person1_gender: Gender = "unknown",
    person1_birth_place: str | None = None,
    person1_birth_timezone: str | None = None,
    person1_birth_utc_offset: str | None = None,
    person1_birth_longitude: float | None = None,
    person1_use_true_solar_time: bool = True,
    person1_true_solar_explicit: bool = False,
    person2_birth_year: int,
    person2_birth_month: int,
    person2_birth_day: int,
    person2_birth_hour: int | None = None,
    person2_birth_time_unknown: bool = False,
    person2_birth_time_window: list[str] | None = None,
    person2_birth_minute: int = 0,
    person2_birth_second: int | None = None,
    person2_name: str | None = None,
    person2_gender: Gender = "unknown",
    person2_birth_place: str | None = None,
    person2_birth_timezone: str | None = None,
    person2_birth_utc_offset: str | None = None,
    person2_birth_longitude: float | None = None,
    person2_use_true_solar_time: bool = True,
    person2_true_solar_explicit: bool = False,
    school: str = DEFAULT_ZIWEI_SCHOOL,
    astro_type: str = DEFAULT_ZIWEI_ASTRO_TYPE,
    rule_profile: str = DEFAULT_ZIWEI_PROFILE,
    natal_leap_month_policy: ZiweiNatalLeapMonthPolicy | None = None,
    sihua_source: str = "rule_profile",
    brightness_source: ZiweiBrightnessSource = "rule_profile",
    day_divide: str = DEFAULT_ZIWEI_DAY_DIVIDE,
    year_boundary_policy: str = DEFAULT_ZIWEI_YEAR_DIVIDE,
) -> dict[str, JsonValue]:
    """Build two Ziwei natal charts and compute bidirectional flying Sihua & palace overlay."""
    opts = _ZiweiChartOptions(
        school=school,
        astro_type=astro_type,
        rule_profile=rule_profile,
        sihua_source=sihua_source,
        brightness_source=brightness_source,
        day_divide=day_divide,
        year_boundary_policy=year_boundary_policy,
        natal_leap_month_policy=natal_leap_month_policy,
    )
    parties = (
        _ZiweiPartyInput(
            role="person1",
            birth_year=person1_birth_year,
            birth_month=person1_birth_month,
            birth_day=person1_birth_day,
            birth_hour=person1_birth_hour,
            birth_time_unknown=person1_birth_time_unknown,
            birth_time_window=person1_birth_time_window,
            birth_minute=person1_birth_minute,
            birth_second=person1_birth_second,
            name=person1_name,
            gender=person1_gender,
            birth_place=person1_birth_place,
            birth_timezone=person1_birth_timezone,
            birth_utc_offset=person1_birth_utc_offset,
            birth_longitude=person1_birth_longitude,
            use_true_solar_time=person1_use_true_solar_time,
            true_solar_explicit=person1_true_solar_explicit,
        ),
        _ZiweiPartyInput(
            role="person2",
            birth_year=person2_birth_year,
            birth_month=person2_birth_month,
            birth_day=person2_birth_day,
            birth_hour=person2_birth_hour,
            birth_time_unknown=person2_birth_time_unknown,
            birth_time_window=person2_birth_time_window,
            birth_minute=person2_birth_minute,
            birth_second=person2_birth_second,
            name=person2_name,
            gender=person2_gender,
            birth_place=person2_birth_place,
            birth_timezone=person2_birth_timezone,
            birth_utc_offset=person2_birth_utc_offset,
            birth_longitude=person2_birth_longitude,
            use_true_solar_time=person2_use_true_solar_time,
            true_solar_explicit=person2_true_solar_explicit,
        ),
    )

    ziwei_win_meta: dict[str, JsonValue] = {}
    resolved_parties: list[
        tuple[
            _ZiweiPartyInput,
            PersonInfo,
            str | None,
            Sequence[Mapping[str, object]] | None,
        ]
    ] = []
    for party in parties:
        person, eff_off, win_meta, win_cands = _resolve_ziwei_party_window(party, opts)
        if win_meta is not None:
            ziwei_win_meta[party.role] = win_meta
        resolved_parties.append((party, person, eff_off, win_cands))

    if any(
        pt.birth_time_unknown or wc is not None for pt, _, _, wc in resolved_parties
    ):
        return _build_ziwei_partial_compat(resolved_parties, opts, ziwei_win_meta)

    (_, person1, off1, _), (_, person2, off2, _) = resolved_parties
    seed1, chart1 = _build_ziwei_chart_for_person("person1", person1, off1, opts)
    seed2, chart2 = _build_ziwei_chart_for_person("person2", person2, off2, opts)

    resolved_school, resolved_profile = resolve_school_and_profile(school, rule_profile)
    resolved_sihua_source = validate_sihua_source(sihua_source)
    sihua_rules = sihua_rules_for(
        ZIWEI_SIHUA_RULES,
        resolved_profile,
        sihua_source=resolved_sihua_source,
        school=resolved_school,
    )
    overlay = build_ziwei_compatibility(chart1, chart2, sihua_rules=sihua_rules)
    person_summary: dict[str, JsonValue] = {
        "person1": _summarize_ziwei_party(person1, seed1, chart1),
        "person2": _summarize_ziwei_party(person2, seed2, chart2),
    }
    return {
        "status": "complete",
        "school": cast(JsonValue, chart1["school"]),
        "astro_type": cast(JsonValue, chart1["astro_type"]),
        "person_info": person_summary,
        **(
            {
                "birth_time_window": ziwei_win_meta,
                "coverage": {"mode": "birth_time_window", "persons": ziwei_win_meta},
            }
            if ziwei_win_meta
            else {}
        ),
        **overlay,
    }
