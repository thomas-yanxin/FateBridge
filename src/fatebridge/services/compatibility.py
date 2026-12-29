"""Compute both natal inputs once and publish cross-chart relations, 纳音, 鸳鸯合, 喜用互补, 神煞互照."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from itertools import product
from typing import Literal, cast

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
    win_cands: list[dict[str, object]],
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
            try:
                win_res = resolve_eastern_birth_time_window(
                    base_person,
                    win,
                    birth_utc_offset=base_person.birth_utc_offset,
                )
            except ParameterError as exc:
                raise prefix_parameter_error(exc, f"{role}_") from exc
            except LocalClockError as exc:
                raise prefix_local_clock_error(exc, f"{role}_") from exc
            cands = win_res.candidates
            if win_res.is_single_invariant:
                cand = cands[0]
                eff_persons[role] = apply_candidate_clock(
                    base_person, cand, fallback_offset=base_person.birth_utc_offset
                )
                window_meta[role] = {
                    "window": list(win),
                    "shichen_count": 1,
                    "resolved_shichen": cast(JsonValue, cand["shichen"]),
                    "slot_id": cast(JsonValue, cand["slot_id"]),
                    "time_range": cast(JsonValue, cand["time_range"]),
                }
            else:
                window_roles.add(role)
                window_bounds_by_role[role] = (win[0], win[1])
                eff_persons[role] = base_person.model_copy(
                    update={
                        "birth_hour": None,
                        "birth_minute": 0,
                        "birth_second": None,
                        "birth_time_unknown": True,
                    }
                )
                window_meta[role] = {
                    "window": list(win),
                    **window_counts(cands),
                }
                window_candidates[role] = cast(
                    JsonValue,
                    _bazi_window_shichen_candidates(
                        base_person,
                        cands,
                        field_prefix=f"{role}_",
                        zi_hour_policy=policies[role],
                    ),
                )
        elif base_person.birth_time_unknown:
            pure_unknown_roles.add(role)

    contexts = {
        "person1": build_birth_computation_context(
            eff_persons["person1"],
            field_prefix="person1_",
            zi_hour_policy=person1_zi_hour_policy,
            window_bounds=window_bounds_by_role["person1"],
        ),
        "person2": build_birth_computation_context(
            eff_persons["person2"],
            field_prefix="person2_",
            zi_hour_policy=person2_zi_hour_policy,
            window_bounds=window_bounds_by_role["person2"],
        ),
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

    payload: dict[str, JsonValue] = {
        "relationship_type": relationship_type,
        "person_info": {
            role: {
                "name": chart["person_info"]["name"],
                "birth_datetime": chart["person_info"]["birth_datetime"],
                "normalized_birth_datetime": chart["person_info"][
                    "normalized_birth_datetime"
                ],
                "gender": chart["person_info"]["gender"],
            }
            for role, chart in natal_charts.items()
        },
        "natal_contexts": {
            role: {
                "four_pillars": chart["four_pillars"],
                "calendar_context": chart["calendar_context"],
                "element_distribution": chart["element_distribution"],
                "day_master": chart["day_master"],
                "preference_assessment": {
                    "assessment_status": chart["structure_profile"][
                        "assessment_status"
                    ],
                    "dominant_structure": (
                        chart["structure_profile"].get("dominant_structure") or {}
                    ).get("label"),
                    "useful_elements": chart["structure_profile"]["useful_elements"],
                    "avoid_elements": chart["structure_profile"]["avoid_elements"],
                    "neutral_elements": chart["structure_profile"]["neutral_elements"],
                },
            }
            for role, chart in natal_charts.items()
        },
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
        omitted_components: list[JsonValue] = []
        boundary_warnings: list[JsonValue] = []
        persons_coverage: dict[str, JsonValue] = {}
        for role in unknown_roles:
            cov = natal_charts[role]["coverage"]
            persons_coverage[role] = {
                k: v
                for k, v in cov.items()
                if k
                not in {
                    "boundary_warnings",
                    "omitted_components",
                    "reference_clock_policy",
                    "computed_pillars",
                    "known_pillars",
                    "three_pillar_candidates",
                    "lunar_date_candidates",
                }
            }
            omitted_components.extend([f"{role}.hour_pillar", f"{role}.hour_ten_gods"])
            sens_pillars = cov.get("boundary_sensitive_pillars") or []
            if sens_pillars:
                for pos in sens_pillars:
                    omitted_components.append(f"{role}.{pos}_pillar")
                omitted_components.append(f"{role}.element_distribution")
            for warning in cov.get("boundary_warnings", []):
                boundary_warnings.append(f"[{role}] {warning}")
            if "day" in cov.get("boundary_sensitive_pillars", []):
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
        unknown_hour_persons: list[JsonValue] = list(unknown_roles)
        cov_mode = (
            "birth_time_window"
            if (window_roles and not pure_unknown_roles)
            else "three_pillars_hour_unknown"
        )
        payload["status"] = "partial"
        payload["unavailable_fields"] = omitted_components
        payload["coverage"] = {
            "mode": cov_mode,
            "unknown_hour_persons": unknown_hour_persons,
            "persons": persons_coverage,
            "omitted_components": omitted_components,
            "boundary_warnings": boundary_warnings,
        }
        if window_candidates:
            payload["birth_time_window_candidates"] = window_candidates
    elif window_meta:
        payload["status"] = "complete"
        payload["coverage"] = {
            "mode": "birth_time_window",
            "persons": window_meta,
        }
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

    def _build_vedic_carrier(
        *,
        h: int,
        m: int,
        s: int,
        resolved_local: datetime | None = None,
    ) -> AstroBirthInfo | GeocentricBirthInfo:
        offset_arg = birth_utc_offset if resolved_local is None else None
        try:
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
        except ParameterError as exc:
            raise prefix_parameter_error(exc, prefix) from exc
        except LocalClockError as exc:
            raise prefix_local_clock_error(exc, prefix) from exc

    def _carrier_at(local: datetime) -> AstroBirthInfo | GeocentricBirthInfo:
        return _build_vedic_carrier(
            h=local.hour,
            m=local.minute,
            s=local.second,
            resolved_local=local,
        )

    if birth_time_window is not None:
        zone = parse_timezone_name(
            effective_timezone, issue_path=f"{prefix}birth_timezone"
        )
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
            birth_hour, birth_minute, birth_second = clock.hour, clock.minute, 0
        else:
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
            for local in probes:
                probe_birth = _carrier_at(local)
                pos = positions(
                    probe_birth,
                    ayanamsa=ayanamsa,
                    node_mode=node_mode,
                    ephemeris_policy=ephemeris_policy,
                    cheshta_model="unadjudicated",
                )
                raw_models = pos.get("ephemeris_models") or ()
                for m_name in raw_models:
                    if isinstance(m_name, str) and m_name:
                        win_observed_models.add(m_name)
                lons = cast(dict[str, float], pos["longitudes"])
                state = moon_lunar_state(float(lons["moon"]))
                group_key = (
                    state.rashi_index,
                    state.nakshatra_index,
                    state.vashya,
                )
                if group_key not in win_padas_by_group:
                    win_padas_by_group[group_key] = [state.pada]
                    win_states.append(state)
                elif state.pada not in win_padas_by_group[group_key]:
                    win_padas_by_group[group_key].append(state.pada)
                if bool(pos.get("ascendant_resolved", False)):
                    m_rashi = int((float(lons["mars"]) % 360.0) // 30.0)
                    a_rashi = int((float(pos["ascendant"]) % 360.0) // 30.0)
                    mars_houses.add(((m_rashi - a_rashi) % 12) + 1)
                else:
                    mars_houses.add(None)
            inv_mars = next(iter(mars_houses)) if len(mars_houses) == 1 else None
            return _ResolvedVedicPerson(
                person_info={
                    "name": probe_birth.name,
                    "gender": gender,
                    "birth_datetime": f"{birth_year:04d}-{birth_month:02d}-{birth_day:02d} ({birth_time_window[0]}-{birth_time_window[1]})",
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
                    tuple(
                        win_padas_by_group[(s.rashi_index, s.nakshatra_index, s.vashya)]
                    )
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
        ref_birth = _carrier_at(first_valid.astimezone(tzinfo))

        states: list[LunarState] = []
        padas_by_group: dict[tuple[int, int, str], list[int]] = {}
        observed_models: set[str] = set()
        step_seconds = 7200  # 2h grid (< 1.2° lunar motion << 3.333° per pada)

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
                sample_utc = start_dt + timedelta(seconds=sec)
                sample = moon_longitude(
                    ref_birth,
                    moment=sample_utc,
                    ayanamsa=ayanamsa,
                    ephemeris_policy=ephemeris_policy,
                )
                model = sample.get("ephemeris_model")
                if isinstance(model, str) and model:
                    observed_models.add(model)
                state = moon_lunar_state(float(sample["moon_longitude"]))
                group_key = (
                    state.rashi_index,
                    state.nakshatra_index,
                    state.vashya,
                )
                if group_key not in padas_by_group:
                    padas_by_group[group_key] = [state.pada]
                    states.append(state)
                elif state.pada not in padas_by_group[group_key]:
                    padas_by_group[group_key].append(state.pada)

        return _ResolvedVedicPerson(
            person_info={
                "name": ref_birth.name,
                "gender": gender,
                "birth_datetime": civil.isoformat(),
                "utc_datetime": None,
                "birth_timezone": ref_birth.timezone,
                "birth_longitude": (
                    ref_birth.longitude
                    if isinstance(ref_birth, AstroBirthInfo)
                    else None
                ),
                "birth_latitude": (
                    ref_birth.latitude
                    if isinstance(ref_birth, AstroBirthInfo)
                    else None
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

    if birth_hour is None:
        raise ParameterError(
            f"缺少 {prefix}birth_hour；如未知请设置 {prefix}birth_time_unknown=True。",
            [{"path": f"{prefix}birth_hour", "code": "missing_birth_hour"}],
        )
    birth = _build_vedic_carrier(
        h=birth_hour,
        m=birth_minute,
        s=0 if birth_second is None else birth_second,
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

    raw_models = pos.get("ephemeris_models") or ()
    models = tuple(str(m) for m in raw_models if isinstance(m, str) and m)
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
    if p1.birth_time_unknown or p2.birth_time_unknown:
        manglik_dosha: (
            dict[str, JsonValue]
            | Literal[
                "unavailable_unknown_birth_time",
                "unavailable_birth_time_window",
                "unavailable_missing_coordinates",
                "unavailable_unresolved_ascendant",
            ]
        ) = "unavailable_unknown_birth_time"
    elif missing_coords_persons:
        manglik_dosha = "unavailable_missing_coordinates"
    elif p1.mars_house is None or p2.mars_house is None:
        manglik_dosha = (
            "unavailable_birth_time_window"
            if windowed_persons
            else "unavailable_unresolved_ascendant"
        )
    else:
        manglik_dosha = evaluate_manglik_from_houses(p1.mars_house, p2.mars_house)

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

    unknown_persons: list[JsonValue] = []
    if p1.birth_time_unknown:
        unknown_persons.append("person1")
    if p2.birth_time_unknown:
        unknown_persons.append("person2")

    if len(p1.lunar_states) == 1 and len(p2.lunar_states) == 1:
        s1 = p1.lunar_states[0]
        s2 = p2.lunar_states[0]
        padas1 = p1.candidate_padas_by_group[0]
        padas2 = p2.candidate_padas_by_group[0]
        same_nak_ambiguous_pada = (
            s1.nakshatra_index == s2.nakshatra_index
            and (len(padas1) > 1 or len(padas2) > 1)
            and bool(set(padas1) & set(padas2))
        )
        if not same_nak_ambiguous_pada:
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
                cancellations = list(
                    cast(list[JsonValue], core_res["parihara_cancellations"])
                )
                if (
                    "nadi_dosha_cancelled_same_nakshatra_different_pada"
                    not in cancellations
                ):
                    cancellations.append(
                        "nadi_dosha_cancelled_same_nakshatra_different_pada"
                    )
                core_res["parihara_cancellations"] = cancellations
            cov_mode: str = (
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
                "person_info": {
                    "person1": p1.person_info,
                    "person2": p2.person_info,
                },
                "person1_lunar": _lunar_signature_with_padas(s1, padas1),
                "person2_lunar": _lunar_signature_with_padas(s2, padas2),
                **core_res,
                "coverage": cov,
                "provenance": provenance,
            }
            if vedic_win_meta:
                out["birth_time_window"] = vedic_win_meta
            return out

    boundary_persons: list[JsonValue] = []
    p1_ambig_pada = (
        len(p1.lunar_states) == 1
        and len(p2.lunar_states) == 1
        and p1.lunar_states[0].nakshatra_index == p2.lunar_states[0].nakshatra_index
        and len(p1.candidate_padas_by_group[0]) > 1
    )
    p2_ambig_pada = (
        len(p1.lunar_states) == 1
        and len(p2.lunar_states) == 1
        and p1.lunar_states[0].nakshatra_index == p2.lunar_states[0].nakshatra_index
        and len(p2.candidate_padas_by_group[0]) > 1
    )
    if len(p1.lunar_states) > 1 or p1_ambig_pada:
        boundary_persons.append("person1")
    if len(p2.lunar_states) > 1 or p2_ambig_pada:
        boundary_persons.append("person2")

    candidates: list[JsonValue] = []
    totals: list[float] = []
    nadi_flags: set[bool] = set()
    bhakoot_flags: set[bool] = set()
    for (s1, padas1), (s2, padas2) in product(
        zip(p1.lunar_states, p1.candidate_padas_by_group),
        zip(p2.lunar_states, p2.candidate_padas_by_group),
    ):
        pada_supports: tuple[tuple[tuple[int, ...], tuple[int, ...]], ...]
        if s1.nakshatra_index == s2.nakshatra_index and (
            len(padas1) > 1 or len(padas2) > 1
        ):
            pada_supports = tuple(
                ((first_pada,), (second_pada,))
                for first_pada, second_pada in product(padas1, padas2)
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
            total_val = cast(float, c_res["koota_points_total"])
            totals.append(total_val)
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
        "person_info": {
            "person1": p1.person_info,
            "person2": p2.person_info,
        },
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
    cands: list[dict[str, object]] | None = None,
    birth_time_window: list[str] | None = None,
) -> tuple[
    dict[str, JsonValue],
    list[dict[str, JsonValue]],
    dict[str, object],
    dict[str, list[str]],
]:
    if cands is None:
        cands = resolve_eastern_birth_time_window(
            person,
            ["00:00", "23:59"],
            birth_utc_offset=birth_utc_offset,
            boundary_terms=("立春",) if year_boundary_policy == "lichun" else (),
        ).candidates
    cand_rows: list[dict[str, JsonValue]] = []
    ref_chart: dict[str, object] | None = None
    ref_seed = None
    year_stems: set[str] = set()
    lunar_keys: set[tuple[object, ...]] = set()
    out_of_lunar_range_slots: list[str] = []
    for cand in cands:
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
    ziwei_win_meta: dict[str, JsonValue] = {}
    p1_win_cands: list[dict[str, object]] | None = None
    p2_win_cands: list[dict[str, object]] | None = None
    if person1_birth_time_window is not None:
        p1_probe = build_person_info(
            name=person1_name,
            birth_year=person1_birth_year,
            birth_month=person1_birth_month,
            birth_day=person1_birth_day,
            birth_hour=None,
            birth_time_unknown=True,
            birth_minute=0,
            birth_second=None,
            gender=person1_gender,
            birth_place=person1_birth_place,
            birth_timezone=person1_birth_timezone,
            birth_utc_offset=person1_birth_utc_offset,
            birth_longitude=person1_birth_longitude,
            use_true_solar_time=person1_use_true_solar_time,
            true_solar_explicit=person1_true_solar_explicit,
        )
        try:
            p1_res = resolve_eastern_birth_time_window(
                p1_probe,
                person1_birth_time_window,
                birth_utc_offset=person1_birth_utc_offset,
                boundary_terms=("立春",) if year_boundary_policy == "lichun" else (),
            )
        except ParameterError as exc:
            raise prefix_parameter_error(exc, "person1_") from exc
        except LocalClockError as exc:
            raise prefix_local_clock_error(exc, "person1_") from exc
        cands = p1_res.candidates
        if p1_res.is_single_invariant:
            person1_birth_hour = int(cands[0]["representative_hour"])  # type: ignore[call-overload]
            person1_birth_minute = int(cands[0]["representative_minute"])  # type: ignore[call-overload]
            person1_birth_second = None
            if isinstance(cands[0].get("birth_utc_offset"), str):
                person1_birth_utc_offset = str(cands[0]["birth_utc_offset"])
            ziwei_win_meta["person1"] = {
                "window": list(person1_birth_time_window),
                "shichen_count": 1,
                "resolved_shichen": cast(JsonValue, cands[0]["shichen"]),
                "slot_id": cast(JsonValue, cands[0]["slot_id"]),
            }
        else:
            p1_win_cands = cands
            ziwei_win_meta["person1"] = {
                "window": list(person1_birth_time_window),
                **window_counts(cands),
            }
    if person2_birth_time_window is not None:
        p2_probe = build_person_info(
            name=person2_name,
            birth_year=person2_birth_year,
            birth_month=person2_birth_month,
            birth_day=person2_birth_day,
            birth_hour=None,
            birth_time_unknown=True,
            birth_minute=0,
            birth_second=None,
            gender=person2_gender,
            birth_place=person2_birth_place,
            birth_timezone=person2_birth_timezone,
            birth_utc_offset=person2_birth_utc_offset,
            birth_longitude=person2_birth_longitude,
            use_true_solar_time=person2_use_true_solar_time,
            true_solar_explicit=person2_true_solar_explicit,
        )
        try:
            p2_res = resolve_eastern_birth_time_window(
                p2_probe,
                person2_birth_time_window,
                birth_utc_offset=person2_birth_utc_offset,
                boundary_terms=("立春",) if year_boundary_policy == "lichun" else (),
            )
        except ParameterError as exc:
            raise prefix_parameter_error(exc, "person2_") from exc
        except LocalClockError as exc:
            raise prefix_local_clock_error(exc, "person2_") from exc
        cands = p2_res.candidates
        if p2_res.is_single_invariant:
            person2_birth_hour = int(cands[0]["representative_hour"])  # type: ignore[call-overload]
            person2_birth_minute = int(cands[0]["representative_minute"])  # type: ignore[call-overload]
            person2_birth_second = None
            if isinstance(cands[0].get("birth_utc_offset"), str):
                person2_birth_utc_offset = str(cands[0]["birth_utc_offset"])
            ziwei_win_meta["person2"] = {
                "window": list(person2_birth_time_window),
                "shichen_count": 1,
                "resolved_shichen": cast(JsonValue, cands[0]["shichen"]),
                "slot_id": cast(JsonValue, cands[0]["slot_id"]),
            }
        else:
            p2_win_cands = cands
            ziwei_win_meta["person2"] = {
                "window": list(person2_birth_time_window),
                **window_counts(cands),
            }

    person1 = build_person_info(
        name=person1_name,
        birth_year=person1_birth_year,
        birth_month=person1_birth_month,
        birth_day=person1_birth_day,
        birth_hour=person1_birth_hour,
        birth_time_unknown=person1_birth_time_unknown or p1_win_cands is not None,
        birth_minute=person1_birth_minute,
        birth_second=person1_birth_second,
        gender=person1_gender,
        birth_place=person1_birth_place,
        birth_timezone=person1_birth_timezone,
        birth_utc_offset=person1_birth_utc_offset,
        birth_longitude=person1_birth_longitude,
        use_true_solar_time=person1_use_true_solar_time,
        true_solar_explicit=person1_true_solar_explicit,
    )
    person2 = build_person_info(
        name=person2_name,
        birth_year=person2_birth_year,
        birth_month=person2_birth_month,
        birth_day=person2_birth_day,
        birth_hour=person2_birth_hour,
        birth_time_unknown=person2_birth_time_unknown or p2_win_cands is not None,
        birth_minute=person2_birth_minute,
        birth_second=person2_birth_second,
        gender=person2_gender,
        birth_place=person2_birth_place,
        birth_timezone=person2_birth_timezone,
        birth_utc_offset=person2_birth_utc_offset,
        birth_longitude=person2_birth_longitude,
        use_true_solar_time=person2_use_true_solar_time,
        true_solar_explicit=person2_true_solar_explicit,
    )

    if (
        person1_birth_time_unknown
        or person2_birth_time_unknown
        or p1_win_cands is not None
        or p2_win_cands is not None
    ):
        partial_person_summary: dict[str, JsonValue] = {}
        extra_candidates: dict[str, JsonValue] = {}
        ref_chart: dict[str, object] | None = None
        extra_unavail: list[str] = []
        extra_cov: dict[str, JsonValue] = {}
        for role, p, unknown, win, win_cands, off in (
            (
                "person1",
                person1,
                person1_birth_time_unknown,
                person1_birth_time_window,
                p1_win_cands,
                person1_birth_utc_offset,
            ),
            (
                "person2",
                person2,
                person2_birth_time_unknown,
                person2_birth_time_window,
                p2_win_cands,
                person2_birth_utc_offset,
            ),
        ):
            if unknown or win_cands is not None:
                try:
                    p_summary, p_cands, r_chart, p_meta = _ziwei_unknown_compat_bundle(
                        p,
                        birth_utc_offset=off,
                        school=school,
                        astro_type=astro_type,
                        rule_profile=rule_profile,
                        sihua_source=sihua_source,
                        brightness_source=brightness_source,
                        day_divide=day_divide,
                        year_boundary_policy=year_boundary_policy,
                        natal_leap_month_policy=natal_leap_month_policy,
                        cands=win_cands,
                        birth_time_window=win if win_cands is not None else None,
                    )
                except ParameterError as exc:
                    raise prefix_parameter_error(exc, f"{role}_") from exc
                except LocalClockError as exc:
                    raise prefix_local_clock_error(exc, f"{role}_") from exc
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
                try:
                    seed = build_ziwei_person_seed(p, birth_utc_offset=off)
                except ParameterError as exc:
                    raise prefix_parameter_error(exc, f"{role}_") from exc
                except LocalClockError as exc:
                    raise prefix_local_clock_error(exc, f"{role}_") from exc
                chart = build_ziwei_chart(
                    seed,
                    p.gender or "unknown",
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
                partial_person_summary[role] = {
                    "name": p.name or "未提供",
                    "gender": canonical_gender(p.gender),
                    "birth_datetime": format_birth_datetime_display(
                        seed.input_datetime, include_minutes=True
                    ),
                    "normalized_birth_datetime": format_birth_datetime_display(
                        seed.clock, include_minutes=True
                    ),
                    "birth_place": p.birth_place or "未提供",
                    "birth_timezone": seed.timezone,
                    "birth_longitude": seed.longitude,
                    "time_algorithm": (
                        "真太阳时" if seed.applied_true_solar else "直接时间"
                    ),
                    "ming_gong": cast(JsonValue, chart["ming_gong"]),
                    "shen_gong": cast(JsonValue, chart["shen_gong"]),
                    "wuxing_ju": cast(JsonValue, chart["wuxing_ju"]),
                    "year_stem": cast(JsonValue, chart["year_stem"]),
                    "lunar_date": cast(JsonValue, chart["lunar_date"]),
                }
                if ref_chart is None:
                    ref_chart = chart
        if ref_chart is None:
            raise ParameterError(
                "所选出生时辰窗口超出农历受支持年份范围（1899-2100）。",
                [{"path": "birth_date", "code": "out_of_supported_range"}],
            )
        ruleset = cast(dict[str, JsonValue], ref_chart.get("ruleset") or {})
        return {
            "status": "partial",
            "school": cast(JsonValue, ref_chart["school"]),
            "astro_type": cast(JsonValue, ref_chart["astro_type"]),
            "person_info": partial_person_summary,
            "coverage": {
                "mode": (
                    "birth_time_window"
                    if (
                        (p1_win_cands is not None or p2_win_cands is not None)
                        and not person1_birth_time_unknown
                        and not person2_birth_time_unknown
                    )
                    else "birth_time_unknown"
                ),
                "person1_birth_time_unknown": person1_birth_time_unknown,
                "person2_birth_time_unknown": person2_birth_time_unknown,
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

    try:
        seed1 = build_ziwei_person_seed(
            person1, birth_utc_offset=person1_birth_utc_offset
        )
    except ParameterError as exc:
        raise prefix_parameter_error(exc, "person1_") from exc
    except LocalClockError as exc:
        raise prefix_local_clock_error(exc, "person1_") from exc
    try:
        seed2 = build_ziwei_person_seed(
            person2, birth_utc_offset=person2_birth_utc_offset
        )
    except ParameterError as exc:
        raise prefix_parameter_error(exc, "person2_") from exc
    except LocalClockError as exc:
        raise prefix_local_clock_error(exc, "person2_") from exc

    chart1 = build_ziwei_chart(
        seed1,
        person1.gender or "unknown",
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
    chart2 = build_ziwei_chart(
        seed2,
        person2.gender or "unknown",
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

    resolved_school, resolved_profile = resolve_school_and_profile(school, rule_profile)
    resolved_sihua_source = validate_sihua_source(sihua_source)
    sihua_rules = sihua_rules_for(
        ZIWEI_SIHUA_RULES,
        resolved_profile,
        sihua_source=resolved_sihua_source,
        school=resolved_school,
    )
    overlay = build_ziwei_compatibility(chart1, chart2, sihua_rules=sihua_rules)

    person_summary = {}
    for role, person, seed, chart in (
        ("person1", person1, seed1, chart1),
        ("person2", person2, seed2, chart2),
    ):
        person_summary[role] = {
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

    return {
        "status": "complete",
        "school": cast(JsonValue, chart1["school"]),
        "astro_type": cast(JsonValue, chart1["astro_type"]),
        "person_info": cast(JsonValue, person_summary),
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
