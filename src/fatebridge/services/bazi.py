"""Standalone BaZi tool surfaces for FateBridge."""

from __future__ import annotations

import calendar
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from fatebridge.core.almanac import (
    DEFAULT_TIMEZONE,
    build_calendar_context,
    current_local_datetime,
    get_solar_terms_for_year,
)
from fatebridge.core.bazi.calendar import (
    BaZiCalendar,
    build_taixi,
    build_three_origins,
    resolve_month_duty,
)
from fatebridge.core.bazi.policies import (
    ChangshengSchool,
    DutyProfile,
    ZiHourPolicy,
)
from fatebridge.core.bazi.shensha import build_shensha_profile
from fatebridge.core.bazi.strength import analyze_elements_and_structure
from fatebridge.core.bazi.timing import TimingAnalysis
from fatebridge.core.execution_context import active_default_omit_paths
from fatebridge.core.solar_time import normalize_birth_time
from fatebridge.services._eastern_window import (
    apply_candidate_clock,
    candidate_clock_fields,
    resolve_eastern_birth_time_window,
    window_counts,
)
from fatebridge.services._window_runner import (
    evaluate_candidates,
    fold_invariant_values,
)
from fatebridge.services.birth_context import (
    BirthComputationContext,
    apply_civil_utc8_lunar_calendar,
    build_birth_computation_context,
)
from fatebridge.services.birth_payload import build_destiny_payload
from fatebridge.services.timing_state import (
    build_current_timing_state,
    format_dayun_section,
    redact_dayun_onset_fields,
)
from fatebridge.utils.birth_input import PersonInfo
from fatebridge.utils.data import Element, get_shishen


def _resolve_analysis_date_with_precision(
    analysis_year: int | None,
    analysis_month: int | None,
    analysis_day: int | None,
    *,
    timezone_name: str | None = None,
) -> tuple[datetime, bool]:
    if analysis_year is None and analysis_month is None and analysis_day is None:
        now = (
            current_local_datetime(timezone_name)
            if timezone_name is not None
            else current_local_datetime()
        )
        return now, True
    if (
        analysis_year is not None
        and analysis_month is not None
        and analysis_day is not None
    ):
        return datetime(analysis_year, analysis_month, analysis_day), False
    if analysis_year is not None and analysis_month is None and analysis_day is None:
        tz_name = timezone_name or DEFAULT_TIMEZONE
        lichun_term = next(
            term
            for term in get_solar_terms_for_year(analysis_year, tz_name)
            if term.name == "立春"
        )
        anchor = TimingAnalysis._next_supported_analysis_anchor(lichun_term, tz_name)
        if anchor is not None:
            return (
                datetime(
                    anchor.year, anchor.month, anchor.day, anchor.hour, anchor.minute
                ),
                False,
            )
    now = (
        current_local_datetime(timezone_name)
        if timezone_name is not None
        else current_local_datetime()
    )
    year = analysis_year if analysis_year is not None else now.year
    month = analysis_month if analysis_month is not None else now.month
    if analysis_day is not None:
        return datetime(year, month, analysis_day), False
    last_day = calendar.monthrange(year, month)[1]
    return datetime(year, month, min(now.day, last_day)), False


def _resolve_analysis_date(
    analysis_year: int | None,
    analysis_month: int | None,
    analysis_day: int | None,
    *,
    timezone_name: str | None = None,
) -> datetime:
    resolved, _ = _resolve_analysis_date_with_precision(
        analysis_year,
        analysis_month,
        analysis_day,
        timezone_name=timezone_name,
    )
    return resolved


def _build_timing_overview(
    *,
    birth_context: BirthComputationContext,
    analysis_date: datetime,
    analysis_calendar: dict[str, Any] | None = None,
    include_liushi: bool = True,
) -> dict[str, Any]:
    timing_state = build_current_timing_state(
        birth_context,
        analysis_date=analysis_date,
        include_interactions=False,
    )
    dayun_result = timing_state["dayun_analysis"]
    liunian_result = timing_state["liunian_analysis"]
    liuyue_result = timing_state["liuyue_analysis"]
    liuri_result = timing_state["liuri_analysis"]
    liushi_result = timing_state["liushi_analysis"]

    dayun_payload = format_dayun_section(dayun_result, compact=True)
    if (birth_context.coverage or {}).get("mode") in {
        "three_pillars_hour_unknown",
        "date_only_hour_unknown",
    }:
        redact_dayun_onset_fields(dayun_payload)
    liuyue_info = liuyue_result["liuyue_info"]
    liuri_info = liuri_result["liuri_info"]
    liushi_info = liushi_result["liushi_info"]
    current_solar_term_name = (
        (analysis_calendar or {}).get("current_solar_term", {}).get("name", "unknown")
    )
    next_solar_term_name = (
        (analysis_calendar or {}).get("next_solar_term", {}).get("name", "unknown")
    )

    liunian_info = liunian_result["liunian_info"]
    liunian_overview: dict[str, Any] = {
        "pillar": liunian_info["pillar"],
        "stem_ten_god": liunian_info["stem_ten_god"],
    }
    sensitive = set(
        (birth_context.coverage or {}).get("boundary_sensitive_pillars", [])
    )
    if "day" in sensitive:
        candidates = birth_context.candidate_three_pillars or (
            birth_context.birth_pillars,
        )
        seen_days: dict[tuple[str, str], str] = {}
        for cand in candidates:
            d_pillar = cand["day"]
            if d_pillar not in seen_days:
                seen_days[d_pillar] = get_shishen(d_pillar[0], liunian_info["stem"])
        if len(set(seen_days.values())) > 1:
            liunian_overview["stem_ten_god"] = None
            liunian_overview["status"] = "boundary_ambiguous"
            liunian_overview["stem_ten_god_candidates"] = [
                {"day_pillar": f"{dp[0]}{dp[1]}", "stem_ten_god": tg}
                for dp, tg in seen_days.items()
            ]

    overview: dict[str, Any] = {
        "analysis_date": analysis_date.strftime("%Y-%m-%d"),
        "dayun": dayun_payload,
        "liunian": liunian_overview,
        "liuyue": {
            "pillar": liuyue_info["pillar"],
            "start_term": liuyue_info["solar_term_window"]["start_term"]["name"],
            "end_term": liuyue_info["solar_term_window"]["next_term"]["name"],
        },
        "liuri": {
            "pillar": liuri_info["pillar"],
            "weekday": liuri_info["weekday"],
        },
        "current_solar_term_name": current_solar_term_name,
        "next_solar_term_name": next_solar_term_name,
    }
    if include_liushi:
        overview["liushi"] = {
            "pillar": liushi_info["pillar"],
            "hour": liushi_info["hour"],
            "shichen": liushi_info["shichen"],
        }
    return overview


def _build_analysis_calendar(
    analysis_date: datetime,
    timezone_name: str,
    zi_hour_policy: ZiHourPolicy,
    has_clock_time: bool,
) -> dict[str, object]:
    analysis_pillars = BaZiCalendar.get_four_pillars(
        analysis_date,
        timezone_name=timezone_name,
        zi_hour_policy=zi_hour_policy,
    )
    if not has_clock_time:
        analysis_pillars = {
            key: value for key, value in analysis_pillars.items() if key != "hour"
        }
    analysis_calendar = build_calendar_context(
        analysis_date,
        timezone_name=timezone_name,
        pillars=analysis_pillars,
    )
    apply_civil_utc8_lunar_calendar(
        analysis_calendar,
        civil_datetime=analysis_date,
        timezone_name=timezone_name,
        pillars=analysis_pillars,
    )
    return analysis_calendar


def _pillars_str_map(pillars: dict[str, tuple[str, str]]) -> dict[str, str]:
    return {k: f"{v[0]}{v[1]}" for k, v in pillars.items()}


_CandRecord = tuple[
    dict[str, tuple[str, str]],
    dict[str, dict[str, Any]],
    dict[str, Any],
    dict[str, Any],
]


def _guard_taiyuan_and_taixi(
    cand_records: list[_CandRecord],
    sensitive: set[str],
) -> tuple[dict[str, dict[str, object]], dict[str, object]]:
    base_taiyuan: dict[str, object] = dict(cand_records[0][1]["taiyuan"])
    if "month" in sensitive:
        three_origins: dict[str, dict[str, object]] = {
            "taiyuan": {
                "label": "胎元",
                "status": "boundary_ambiguous",
                "anchor_pillar": "month",
                "stem": None,
                "branch": None,
                "pillar": None,
                "nayin": None,
                "hidden_stems": None,
                "ten_god": None,
                "candidates": [
                    {"pillars": _pillars_str_map(cand), **c_three["taiyuan"]}
                    for cand, c_three, _, _ in cand_records
                ],
            }
        }
    elif "day" in sensitive:
        ten_gods = [c_three["taiyuan"]["ten_god"] for _, c_three, _, _ in cand_records]
        is_same, _ = fold_invariant_values(ten_gods)
        if not is_same:
            base_taiyuan["ten_god"] = None
            base_taiyuan["status"] = "boundary_ambiguous"
            seen_tg: dict[str, str] = {}
            for cand, c_three, _, _ in cand_records:
                dp = f"{cand['day'][0]}{cand['day'][1]}"
                seen_tg.setdefault(dp, c_three["taiyuan"]["ten_god"])
            base_taiyuan["ten_god_candidates"] = [
                {"day_pillar": dp, "ten_god": tg} for dp, tg in seen_tg.items()
            ]
        three_origins = {"taiyuan": base_taiyuan}
    else:
        three_origins = {"taiyuan": base_taiyuan}

    if "day" in sensitive:
        seen_day_taixi: dict[str, dict[str, object]] = {}
        for cand, _, c_taixi, _ in cand_records:
            dp = f"{cand['day'][0]}{cand['day'][1]}"
            seen_day_taixi.setdefault(dp, c_taixi)
        if len(seen_day_taixi) > 1:
            taixi: dict[str, object] = {
                "label": "胎息",
                "status": "boundary_ambiguous",
                "anchor_pillar": "day",
                "stem": None,
                "branch": None,
                "pillar": None,
                "nayin": None,
                "hidden_stems": None,
                "ten_god": None,
                "candidates": [
                    {"day_pillar": dp, **tx} for dp, tx in seen_day_taixi.items()
                ],
            }
        else:
            taixi = dict(cand_records[0][2])
    else:
        taixi = dict(cand_records[0][2])
    return three_origins, taixi


def _merge_label_entries(
    cand_records: list[_CandRecord],
    lists: list[list[dict[str, str]]],
) -> list[dict[str, object]]:
    labels_order: list[str] = []
    per_cand_map: list[dict[str, str]] = []
    for entries in lists:
        mapping: dict[str, str] = {}
        for row in entries:
            lbl = row["label"]
            if lbl not in labels_order:
                labels_order.append(lbl)
            mapping[lbl] = row["value"]
        per_cand_map.append(mapping)
    merged: list[dict[str, object]] = []
    for lbl in labels_order:
        is_same, common = fold_invariant_values([m.get(lbl) for m in per_cand_map])
        if is_same and common is not None:
            merged.append({"label": lbl, "value": common})
        else:
            merged.append(
                {
                    "label": lbl,
                    "status": "boundary_ambiguous",
                    "value": None,
                    "candidates": [
                        {"pillars": _pillars_str_map(cand), "value": m.get(lbl)}
                        for (cand, _, _, _), m in zip(cand_records, per_cand_map)
                    ],
                }
            )
    return merged


def _merge_triggered_natal(cand_records: list[_CandRecord]) -> list[dict[str, object]]:
    trig_labels: list[str] = []
    trig_maps: list[dict[str, dict[str, object]]] = []
    for _, _, _, c_sh in cand_records:
        mapping: dict[str, dict[str, object]] = {}
        for row in c_sh["triggered_natal"]:
            lbl = row["label"]
            if lbl not in trig_labels:
                trig_labels.append(lbl)
            mapping[lbl] = row
        trig_maps.append(mapping)
    triggered_natal: list[dict[str, object]] = []
    for lbl in trig_labels:
        rows = [m.get(lbl) for m in trig_maps]
        is_same, common = fold_invariant_values(rows)
        if is_same and common is not None:
            triggered_natal.append(common)
        else:
            sample = next(r for r in rows if r is not None)
            triggered_natal.append(
                {
                    "label": lbl,
                    "anchor": sample["anchor"],
                    "status": "boundary_ambiguous",
                    "hits": None,
                    "candidates": [
                        {
                            "pillars": _pillars_str_map(cand),
                            "hits": m[lbl]["hits"] if lbl in m else [],
                        }
                        for (cand, _, _, _), m in zip(cand_records, trig_maps)
                    ],
                }
            )
    return triggered_natal


def _guard_birth_chart_derivations(
    birth_context: BirthComputationContext,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """Guard taiyuan, taixi, kongwang, and shensha when anchor pillars are boundary-sensitive."""
    coverage = birth_context.coverage or {}
    sensitive = set(coverage.get("boundary_sensitive_pillars", []))
    candidates = birth_context.candidate_three_pillars or (birth_context.birth_pillars,)

    if not sensitive or len(candidates) <= 1:
        three_origins = build_three_origins(birth_context.birth_pillars)
        taixi = build_taixi(birth_context.birth_pillars)
        shensha_profile = build_shensha_profile(
            pillars=birth_context.birth_pillars,
            three_origins=three_origins,
            taixi=taixi,
            gender=birth_context.person.gender,
        )
        return three_origins, taixi, shensha_profile

    cand_records: list[_CandRecord] = []
    for cand in candidates:
        c_three = build_three_origins(cand)
        c_taixi = build_taixi(cand)
        c_shensha = build_shensha_profile(
            pillars=cand,
            three_origins=c_three,
            taixi=c_taixi,
            gender=birth_context.person.gender,
        )
        cand_records.append((cand, c_three, c_taixi, c_shensha))

    three_origins, taixi = _guard_taiyuan_and_taixi(cand_records, sensitive)
    kw_by_pillar: dict[str, Any] = {}
    for pos in ("year", "month", "day"):
        is_same, common = fold_invariant_values(
            [c_sh["kongwang"]["by_pillar"][pos] for _, _, _, c_sh in cand_records]
        )
        kw_by_pillar[pos] = common if pos not in sensitive and is_same else None
    year_same, year_kw = fold_invariant_values(
        [c_sh["kongwang"]["year_kongwang"] for _, _, _, c_sh in cand_records]
    )
    day_same, day_kw = fold_invariant_values(
        [c_sh["kongwang"]["day_kongwang"] for _, _, _, c_sh in cand_records]
    )
    kongwang: dict[str, Any] = {
        "status": "boundary_ambiguous",
        "year_kongwang": year_kw if "year" not in sensitive and year_same else None,
        "day_kongwang": day_kw if "day" not in sensitive and day_same else None,
        "by_pillar": kw_by_pillar,
        "candidates": [
            {
                "pillars": _pillars_str_map(cand),
                "by_pillar": c_sh["kongwang"]["by_pillar"],
            }
            for cand, _, _, c_sh in cand_records
        ],
    }
    return (
        three_origins,
        taixi,
        {
            "natal_entries": _merge_label_entries(
                cand_records,
                [c_sh["natal_entries"] for _, _, _, c_sh in cand_records],
            ),
            "triggered_natal": _merge_triggered_natal(cand_records),
            "three_origins_entries": _merge_label_entries(
                cand_records,
                [c_sh["three_origins_entries"] for _, _, _, c_sh in cand_records],
            ),
            "kongwang": kongwang,
        },
    )


def _build_single_window_bazi_birth(
    person: PersonInfo,
    cand: Mapping[str, object],
    start_hm: str,
    end_hm: str,
    *,
    analysis_year: int | None,
    analysis_month: int | None,
    analysis_day: int | None,
    zi_hour_policy: ZiHourPolicy,
    changsheng_school: ChangshengSchool,
    duty_profile: DutyProfile,
) -> dict[str, object]:
    cand_person = apply_candidate_clock(
        person, cand, fallback_offset=person.birth_utc_offset
    )
    single_result = calculate_bazi_birth(
        cand_person,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
    )
    has_analysis_date = any(
        v is not None for v in (analysis_year, analysis_month, analysis_day)
    )
    win_unavail: list[str] = []
    if start_hm != end_hm:
        bctx = build_birth_computation_context(
            cand_person,
            zi_hour_policy=zi_hour_policy,
            changsheng_school=changsheng_school,
            duty_profile=duty_profile,
            window_bounds=(start_hm, end_hm),
        )
        nbt = bctx.normalized_birth_time
        b_date = nbt.input_datetime.date()
        analysis_dt_win, has_clk_win = _resolve_analysis_date_with_precision(
            analysis_year,
            analysis_month,
            analysis_day,
            timezone_name=nbt.timezone,
        )
        analysis_cal_win = single_result.get("analysis_calendar")
        win_overview = _build_timing_overview(
            birth_context=bctx,
            analysis_date=analysis_dt_win,
            analysis_calendar=(
                analysis_cal_win if isinstance(analysis_cal_win, dict) else None
            ),
            include_liushi=has_clk_win,
        )
        dayun_ov = dict(win_overview.get("dayun") or {})
        redact_dayun_onset_fields(dayun_ov, redact_first_dayun=True)
        if dayun_ov.get("status") == "dayun_boundary_uncertain":
            dayun_ov["current_dayun"] = None
            if has_analysis_date:
                win_unavail.extend(
                    [
                        "timing_overview.dayun.current_dayun",
                        "dayun_exact_onset_hour",
                    ]
                )
        elif has_analysis_date:
            win_unavail.append("dayun_exact_onset_hour")
        win_overview["dayun"] = dayun_ov
        single_result["timing_overview"] = win_overview
        if has_analysis_date and isinstance(single_result.get("person_info"), dict):
            pinfo = dict(single_result["person_info"])
            pinfo["birth_datetime"] = (
                f"{b_date.year:04d}年{b_date.month:02d}月{b_date.day:02d}日 ({start_hm}-{end_hm})"
            )
            single_result["person_info"] = pinfo
    if win_unavail:
        single_result["status"] = "partial"
        single_result["unavailable_fields"] = win_unavail
    else:
        single_result["status"] = "complete"
    single_result["birth_time_window"] = {
        "window": [start_hm, end_hm],
        "shichen_count": 1,
        "resolved_shichen": cand["shichen"],
        "slot_id": cand["slot_id"],
        "time_range": cand["time_range"],
    }
    single_result["coverage"] = {
        "mode": "birth_time_window",
        "window": [start_hm, end_hm],
        "shichen_count": 1,
    }
    return single_result


def _build_multi_window_bazi_birth(
    person: PersonInfo,
    win_candidates: Sequence[Mapping[str, object]],
    solar_term_names: tuple[str, ...],
    start_hm: str,
    end_hm: str,
    *,
    analysis_year: int | None,
    analysis_month: int | None,
    analysis_day: int | None,
    zi_hour_policy: ZiHourPolicy,
    changsheng_school: ChangshengSchool,
    duty_profile: DutyProfile,
) -> dict[str, object]:
    cand_ctxs: list[BirthComputationContext] = []

    def _eval_cand(cand: Mapping[str, object]) -> dict[str, object]:
        cand_person = apply_candidate_clock(
            person, cand, fallback_offset=person.birth_utc_offset
        )
        cand_ctx = build_birth_computation_context(
            cand_person,
            zi_hour_policy=zi_hour_policy,
            changsheng_school=changsheng_school,
            duty_profile=duty_profile,
        )
        cand_ctxs.append(cand_ctx)
        cand_payload = build_destiny_payload(cand_ctx, analysis_type="bazi_birth_chart")
        return {
            "four_pillars": cand_payload["four_pillars"],
            "hour_pillar": cand_payload["four_pillars"]["hour"],
            "day_master_strength": cand_payload["day_master"]["strength"],
            "dominant_structure": cand_payload["structure_profile"][
                "dominant_structure"
            ],
            "useful_elements": cand_payload["favorable_elements"],
            "avoid_elements": cand_payload["avoid_elements"],
        }

    cand_entries = evaluate_candidates(
        win_candidates, _eval_cand, attach_clock=candidate_clock_fields
    )
    seen_combos: dict[
        tuple[tuple[str, str], tuple[str, str], tuple[str, str]],
        dict[str, tuple[str, str]],
    ] = {}
    for c_ctx in cand_ctxs:
        key = (
            c_ctx.birth_pillars["year"],
            c_ctx.birth_pillars["month"],
            c_ctx.birth_pillars["day"],
        )
        if key not in seen_combos:
            seen_combos[key] = {"year": key[0], "month": key[1], "day": key[2]}
    window_three_pillars = tuple(seen_combos.values())
    window_boundary_sensitive = [
        pos
        for pos in ("year", "month", "day")
        if len({c[pos] for c in window_three_pillars}) > 1
    ]
    window_known_pillars = [
        pos for pos in ("year", "month", "day") if pos not in window_boundary_sensitive
    ]

    anchor_ctx = cand_ctxs[len(cand_ctxs) // 2]
    anchor_three = {
        "year": anchor_ctx.birth_pillars["year"],
        "month": anchor_ctx.birth_pillars["month"],
        "day": anchor_ctx.birth_pillars["day"],
    }
    unknown_person = person.model_copy(
        update={
            "birth_hour": None,
            "birth_minute": 0,
            "birth_second": None,
            "birth_time_unknown": True,
        }
    )
    unknown_nbt = normalize_birth_time(unknown_person)
    anchor_cal_context = dict(anchor_ctx.birth_calendar_context)
    ea_three = analyze_elements_and_structure(
        anchor_three, changsheng_school=changsheng_school
    )
    raw_counts = ea_three["element_distribution_raw"]
    duty_three = resolve_month_duty(
        anchor_three["month"][1],
        anchor_cal_context["bazi_month_boundary"].get("days_since_start"),
        day_stem=anchor_three["day"][0],
        profile=duty_profile,
    )
    window_coverage: dict[str, Any] = {
        "mode": "birth_time_window",
        "window": [start_hm, end_hm],
        "candidate_count": len(win_candidates),
        "known_pillars": window_known_pillars,
        "omitted_from_single_adjudication": [
            "hour_pillar",
            "day_master.strength",
            "favorable_elements",
        ],
    }
    if window_boundary_sensitive:
        window_coverage["boundary_sensitive_pillars"] = window_boundary_sensitive
        anchor_key = (
            anchor_three["year"],
            anchor_three["month"],
            anchor_three["day"],
        )
        window_coverage["three_pillar_candidates"] = [
            {
                "year": "".join(c["year"]),
                "month": "".join(c["month"]),
                "day": "".join(c["day"]),
                "selected_as_anchor": k == anchor_key,
            }
            for k, c in seen_combos.items()
        ]
        if solar_term_names:
            window_coverage["solar_terms_crossed"] = list(solar_term_names)

    scoped_ctx = BirthComputationContext(
        person=unknown_person,
        normalized_birth_time=unknown_nbt,
        birth_pillars=anchor_three,
        birth_calendar_context=anchor_cal_context,
        element_analysis=ea_three,
        original_element_counts={
            element: float(raw_counts.get(element.value, 0.0)) for element in Element
        },
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
        intra_month_duty=duty_three,
        coverage=window_coverage,
        candidate_three_pillars=window_three_pillars,
        window_bounds=(start_hm, end_hm),
    )
    base_analysis = build_destiny_payload(scoped_ctx, analysis_type="bazi_birth_chart")
    three_origins, taixi, shensha_profile = _guard_birth_chart_derivations(scoped_ctx)
    analysis_date, has_clock_time = _resolve_analysis_date_with_precision(
        analysis_year,
        analysis_month,
        analysis_day,
        timezone_name=unknown_nbt.timezone,
    )
    analysis_calendar = _build_analysis_calendar(
        analysis_date, unknown_nbt.timezone, zi_hour_policy, has_clock_time
    )
    timing_overview = _build_timing_overview(
        birth_context=scoped_ctx,
        analysis_date=analysis_date,
        analysis_calendar=analysis_calendar,
        include_liushi=has_clock_time,
    )
    if isinstance(timing_overview.get("dayun"), dict):
        dayun_ov = dict(timing_overview["dayun"])
        redact_dayun_onset_fields(dayun_ov)
        timing_overview["dayun"] = dayun_ov
    unavail = [
        "hour_pillar",
        "day_master.strength",
        "favorable_elements",
        "dominant_structure",
    ]
    if window_boundary_sensitive:
        for pos in window_boundary_sensitive:
            unavail.append(f"{pos}_pillar")
        unavail.append("element_distribution")
    return {
        **base_analysis,
        "status": "partial",
        "engine": "fatebridge-offline",
        "time_algorithm": "three_pillars_hour_unknown",
        "analysis_date": analysis_date.strftime("%Y-%m-%d"),
        "three_origins": three_origins,
        "taixi": taixi,
        "kongwang": shensha_profile["kongwang"],
        "shensha": shensha_profile["natal_entries"],
        "shensha_triggered": shensha_profile["triggered_natal"],
        "three_origins_shensha": shensha_profile["three_origins_entries"],
        "analysis_calendar": analysis_calendar,
        "timing_overview": timing_overview,
        "birth_time_window": {
            "window": [start_hm, end_hm],
            **window_counts(win_candidates),
        },
        "unavailable_fields": unavail,
        "birth_time_window_candidates": cand_entries,
    }


def calculate_bazi_birth(
    person: PersonInfo,
    *,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
    birth_time_window: list[str] | None = None,
) -> dict[str, Any]:
    if birth_time_window is not None:
        start_hm, end_hm = birth_time_window[0], birth_time_window[1]
        win_res = resolve_eastern_birth_time_window(
            person,
            birth_time_window,
            birth_utc_offset=person.birth_utc_offset,
            preserve_civil_offset=True,
        )
        if win_res.is_single_invariant:
            return _build_single_window_bazi_birth(
                person,
                win_res.candidates[0],
                start_hm,
                end_hm,
                analysis_year=analysis_year,
                analysis_month=analysis_month,
                analysis_day=analysis_day,
                zi_hour_policy=zi_hour_policy,
                changsheng_school=changsheng_school,
                duty_profile=duty_profile,
            )
        return _build_multi_window_bazi_birth(
            person,
            win_res.candidates,
            tuple(win_res.solar_term_names),
            start_hm,
            end_hm,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            zi_hour_policy=zi_hour_policy,
            changsheng_school=changsheng_school,
            duty_profile=duty_profile,
        )

    birth_context = build_birth_computation_context(
        person,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
    )
    normalized = birth_context.normalized_birth_time
    analysis_date, has_clock_time = _resolve_analysis_date_with_precision(
        analysis_year,
        analysis_month,
        analysis_day,
        timezone_name=normalized.timezone,
    )
    base_analysis = build_destiny_payload(
        birth_context, analysis_type="bazi_birth_chart"
    )
    omitted = active_default_omit_paths()
    unknown_hour = person.birth_time_unknown
    safe_default_solar_range = (
        1800 <= person.birth_year <= 2200 and 1800 <= analysis_date.year <= 2200
    )
    skip_three_origins = bool(
        not unknown_hour
        and omitted is not None
        and {
            "three_origins",
            "taixi",
            "kongwang",
            "shensha",
            "shensha_triggered",
            "three_origins_shensha",
        }.issubset(omitted)
    )
    skip_analysis_cal = bool(
        not unknown_hour
        and omitted is not None
        and safe_default_solar_range
        and "analysis_calendar" in omitted
        and "timing_overview" in omitted
    )
    skip_timing_overview = bool(
        not unknown_hour
        and omitted is not None
        and safe_default_solar_range
        and "timing_overview" in omitted
    )

    if skip_three_origins:
        three_origins = {"_omitted": {"_omitted": True}}
        taixi = {"_omitted": True}
        shensha_profile = {
            "kongwang": {"_omitted": True},
            "natal_entries": [{"_omitted": True}],
            "triggered_natal": [],
            "three_origins_entries": [],
        }
    else:
        three_origins, taixi, shensha_profile = _guard_birth_chart_derivations(
            birth_context
        )

    analysis_calendar = (
        {"_omitted": True}
        if skip_analysis_cal
        else _build_analysis_calendar(
            analysis_date, normalized.timezone, zi_hour_policy, has_clock_time
        )
    )

    if skip_timing_overview:
        timing_overview = {"_omitted": True}
    else:
        timing_overview = _build_timing_overview(
            birth_context=birth_context,
            analysis_date=analysis_date,
            analysis_calendar=analysis_calendar,
            include_liushi=has_clock_time,
        )
    result: dict[str, object] = {
        **base_analysis,
        "status": "partial" if unknown_hour else "complete",
        "engine": "fatebridge-offline",
        "time_algorithm": (
            "three_pillars_hour_unknown"
            if unknown_hour
            else ("true_solar_time" if normalized.applied else "direct_time")
        ),
        "analysis_date": analysis_date.strftime("%Y-%m-%d"),
        "three_origins": three_origins,
        "taixi": taixi,
        "kongwang": shensha_profile["kongwang"],
        "shensha": shensha_profile["natal_entries"],
        "shensha_triggered": shensha_profile["triggered_natal"],
        "three_origins_shensha": shensha_profile["three_origins_entries"],
        "analysis_calendar": analysis_calendar,
        "timing_overview": timing_overview,
    }
    if unknown_hour:
        unavail = [
            "hour_pillar",
            "day_master.strength",
            "favorable_elements",
            "dominant_structure",
        ]
        sens = (birth_context.coverage or {}).get("boundary_sensitive_pillars") or []
        if sens:
            for pos in sens:
                if f"{pos}_pillar" not in unavail:
                    unavail.append(f"{pos}_pillar")
            if "element_distribution" not in unavail:
                unavail.append("element_distribution")
        result["unavailable_fields"] = unavail
    return result


def calculate_chinese_zodiac(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int | None = None,
    birth_minute: int | None = None,
    birth_second: int | None = None,
    birth_time_unknown: bool = False,
    birth_timezone: str = DEFAULT_TIMEZONE,
    birth_utc_offset: str | None = None,
    birth_lunar_explicit: bool = False,
    analysis_year: int | None = None,
    person2_birth_year: int | None = None,
    person2_birth_month: int | None = None,
    person2_birth_day: int | None = None,
    person2_birth_hour: int | None = None,
    person2_birth_minute: int | None = None,
    person2_birth_second: int | None = None,
    person2_birth_time_unknown: bool = False,
    person2_birth_timezone: str | None = None,
    person2_birth_utc_offset: str | None = None,
    person2_birth_lunar_explicit: bool = False,
) -> dict[str, object]:
    """Calculate Chinese zodiac under both 立春 and 农历正月初一 boundaries."""
    from fatebridge.core.chinese_zodiac import resolve_chinese_zodiac

    return resolve_chinese_zodiac(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute or 0,
        birth_second=birth_second or 0,
        birth_time_unknown=birth_time_unknown,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_lunar_explicit=birth_lunar_explicit,
        analysis_year=analysis_year,
        person2_birth_year=person2_birth_year,
        person2_birth_month=person2_birth_month,
        person2_birth_day=person2_birth_day,
        person2_birth_hour=person2_birth_hour,
        person2_birth_minute=person2_birth_minute or 0,
        person2_birth_second=person2_birth_second or 0,
        person2_birth_time_unknown=person2_birth_time_unknown,
        person2_birth_timezone=person2_birth_timezone,
        person2_birth_utc_offset=person2_birth_utc_offset,
        person2_birth_lunar_explicit=person2_birth_lunar_explicit,
    )
