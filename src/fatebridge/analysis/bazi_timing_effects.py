"""Analyze the effect of timed pillars on a natal BaZi chart."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime, timedelta
from fractions import Fraction
from typing import Any, Literal, TypedDict

from fatebridge.core.almanac import (
    BAZI_MONTH_START_TERMS,
    DEFAULT_TIMEZONE,
    elapsed_days_between,
    get_bazi_year,
    get_solar_terms_for_year,
    localize_datetime,
)
from fatebridge.core.bazi.calendar import BaZiCalendar
from fatebridge.core.bazi.policies import YearBoundaryPolicy, ZiHourPolicy
from fatebridge.core.bazi.relations import (
    ELEMENT_TO_EN,
    collect_pillar_pair_interactions,
    collect_target_branch_relations,
)
from fatebridge.core.bazi.shensha import timing_shensha
from fatebridge.core.bazi.strength import ELEMENT_COUNT_WEIGHTS, count_elements
from fatebridge.core.bazi.timing import (
    DayunStartResolution,
    DayunTimeline,
    TimingAnalysis,
    calculate_xiaoyun_pillar,
    calculate_xiaoyun_timeline,
)
from fatebridge.core.solar_time import calculate_solar_time_adjustment
from fatebridge.utils.birth_input import canonical_gender
from fatebridge.utils.civil_clock import local_interval_preimages
from fatebridge.utils.civil_time import (
    datetime_fromisoformat_preserving_offset as parse_iso_datetime,
)
from fatebridge.utils.civil_time import utc_ordering_key
from fatebridge.utils.data import BRANCH_HIDDEN_STEMS, Element, get_shishen
from fatebridge.utils.timezones import parse_timezone_name


class ElementShareChange(TypedDict):
    original: float
    new: float
    change: float
    change_type: Literal["increased", "decreased", "unchanged"]


class ElementShareCountingBasis(TypedDict):
    visible_stem: float
    branch_element: float
    each_hidden_stem: float
    timing_layer_weights: Literal["equal"]


class TimingElementEffects(TypedDict):
    counting_basis: ElementShareCountingBasis
    original_distribution: dict[str, float]
    new_distribution: dict[str, float]
    element_changes: dict[str, ElementShareChange]
    overall_effect: str


def analyze_element_strength_changes(
    original_pillars: dict[str, tuple[str, str]],
    timing_pillars: dict[str, dict[str, str]],
    original_element_counts: dict[Element, float] | None = None,
) -> TimingElementEffects:
    """计算时运叠加前后的结构占比与百分点差。"""
    source_counts = original_element_counts or count_elements(original_pillars)
    original_counts = {
        element: Fraction(source_counts.get(element, 0.0)) for element in Element
    }
    timing_counts = count_elements(
        {
            key: (pillar["stem"], pillar["branch"])
            for key, pillar in timing_pillars.items()
        }
    )
    combined_counts = {
        element: original_counts[element] + Fraction(timing_counts.get(element, 0.0))
        for element in Element
    }
    original_total = sum(original_counts.values())
    combined_total = sum(combined_counts.values())

    original_distribution: dict[str, float] = {}
    new_distribution: dict[str, float] = {}
    element_changes: dict[str, ElementShareChange] = {}
    for element in Element:
        element_name = ELEMENT_TO_EN[element]
        original_share = (
            100 * original_counts[element] / original_total if original_total else 0
        )
        new_share = (
            100 * combined_counts[element] / combined_total if combined_total else 0
        )
        change = new_share - original_share
        original_distribution[element_name] = float(original_share)
        new_distribution[element_name] = float(new_share)
        element_changes[element_name] = {
            "original": original_distribution[element_name],
            "new": new_distribution[element_name],
            "change": float(change),
            "change_type": (
                "increased"
                if change > 0
                else "decreased" if change < 0 else "unchanged"
            ),
        }

    return {
        "counting_basis": {
            "visible_stem": ELEMENT_COUNT_WEIGHTS["visible_stem"],
            "branch_element": ELEMENT_COUNT_WEIGHTS["branch_element"],
            "each_hidden_stem": ELEMENT_COUNT_WEIGHTS["each_hidden_stem"],
            "timing_layer_weights": "equal",
        },
        "original_distribution": original_distribution,
        "new_distribution": new_distribution,
        "element_changes": element_changes,
        "overall_effect": (
            "element_shares_changed"
            if any(change["change"] for change in element_changes.values())
            else "element_shares_unchanged"
        ),
    }


def _hidden_stems_with_ten_gods(day_stem: str, branch: str) -> list[dict[str, str]]:
    return [
        {"stem": stem, "ten_god": get_shishen(day_stem, stem)}
        for stem in BRANCH_HIDDEN_STEMS[branch]
    ]


def _qualify_timing_sensitivity(
    *,
    boundary_sensitive_pillars: Collection[str] | None,
    layer_stem: str,
    layer_branch: str,
    natal_relations: list[dict[str, Any]],
    shensha: list[dict[str, Any]],
    shishen_target: dict[str, Any],
    stem_key: str,
    candidate_pillars: Sequence[Mapping[str, tuple[str, str]]] | None = None,
) -> dict[str, Any] | None:
    """Qualify day/anchor-sensitive ten_gods, natal_relations, and shensha."""
    sensitive = set(boundary_sensitive_pillars or ())
    if not sensitive:
        return None

    for rel in natal_relations:
        touched: list[str] = []
        wp = rel.get("with_pillar")
        if isinstance(wp, str) and wp in sensitive:
            touched.append(wp)
        wps = rel.get("with_pillars")
        if isinstance(wps, list):
            for p in wps:
                if isinstance(p, str) and p in sensitive and p not in touched:
                    touched.append(p)
        if touched:
            rel["boundary_sensitive"] = True
            rel["relation_status"] = "boundary_ambiguous"
            rel["sensitive_pillars"] = touched
        else:
            rel["boundary_sensitive"] = False

    for star in shensha:
        anchor = str(star.get("anchor") or "")
        matched_anchor = next(
            (p for p in sensitive if anchor == p or anchor.startswith(f"{p}_")),
            None,
        )
        if matched_anchor is not None:
            star["boundary_sensitive"] = True
            star["status"] = "boundary_ambiguous"
        else:
            star["boundary_sensitive"] = False

    if "day" in sensitive:
        day_stems = (
            {cand["day"][0] for cand in candidate_pillars if "day" in cand}
            if candidate_pillars
            else set()
        )
        if len(day_stems) != 1:
            shishen_target[stem_key] = None
            shishen_target["ten_god_status"] = "boundary_ambiguous"
            shishen_target["hidden_stems"] = [
                {"stem": h, "ten_god": None} for h in BRANCH_HIDDEN_STEMS[layer_branch]
            ]
            if candidate_pillars:
                seen_days: list[tuple[str, str]] = []
                for cand in candidate_pillars:
                    dp = cand.get("day")
                    if dp is not None and dp not in seen_days:
                        seen_days.append(dp)
                shishen_target["ten_god_candidates"] = [
                    {
                        "day_pillar": f"{dp[0]}{dp[1]}",
                        stem_key: get_shishen(dp[0], layer_stem),
                        "hidden_stems": _hidden_stems_with_ten_gods(
                            dp[0], layer_branch
                        ),
                    }
                    for dp in seen_days
                ]

    return {
        "boundary_sensitive_pillars": sorted(sensitive),
        "status": "boundary_ambiguous",
    }


class BaziTimingEffectsAnalysis:
    """时运影响分析类"""

    analyze_element_strength_changes = staticmethod(analyze_element_strength_changes)

    @staticmethod
    def analyze_dayun_effects(
        birth_pillars: dict[str, tuple[str, str]],
        birth_date: datetime,
        gender: str | None,
        analysis_age: int,
        timezone_name: str = DEFAULT_TIMEZONE,
        original_element_counts: dict[Element, float] | None = None,
        *,
        analysis_moment: datetime | None = None,
        allow_missing_gender: bool = False,
        boundary_sensitive_pillars: Collection[str] | None = None,
        candidate_pillars: Sequence[Mapping[str, tuple[str, str]]] | None = None,
        probe_instants: Sequence[datetime] | None = None,
        use_true_solar_time: bool = False,
        longitude: float | None = None,
        solar_time_strategy: str = "apparent",
        zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
        precomputed_dayun: tuple[DayunStartResolution, DayunTimeline] | None = None,
        include_effects: bool = True,
    ) -> dict[str, Any]:
        """Select active Dayun (or pre-Dayun 小运 + ChildLimit) and compute element effects."""
        if allow_missing_gender and canonical_gender(gender) not in {"male", "female"}:
            return {
                "status": "unavailable_missing_gender",
                "message": "未提供顺逆所需的性别；大运未计算。",
                "timing_context": {
                    "status": "unavailable_missing_gender",
                    "selection_basis": (
                        "civil_calendar_moment"
                        if analysis_moment is not None
                        else "explicit_age_reference"
                    ),
                },
            }
        month_stem, month_branch = birth_pillars["month"]
        if precomputed_dayun is not None:
            resolution, timeline = precomputed_dayun
        else:
            resolution = TimingAnalysis.resolve_dayun_start(
                birth_date, gender, timezone_name
            )
            timeline = TimingAnalysis.build_dayun_timeline(
                resolution, gender, (month_stem, month_branch), timezone_name
            )
        start_info = timeline["start_details"]
        start_age = start_info["start_age_unrounded"]
        sequence = timeline["periods"]
        selection_basis = (
            "civil_calendar_moment"
            if analysis_moment is not None
            else "explicit_age_reference"
        )
        context: dict[str, Any] = {
            "selection_basis": selection_basis,
            "timeline": timeline,
        }
        birth_time_unknown = "hour" not in birth_pillars
        has_window_probes = bool(probe_instants)
        evaluate_uncertainty = birth_time_unknown or has_window_probes
        onset_interval: dict[str, str] | None = None
        first_dayun_differs = False
        directions_differ = False
        day_start_dt = resolution.birth
        eval_records: list[dict[str, Any]] = []
        eval_instants: list[datetime] = []

        if evaluate_uncertainty:
            tzinfo = parse_timezone_name(timezone_name)
            if has_window_probes and probe_instants is not None:
                by_utc: dict[tuple[int, int], datetime] = {}
                for dt in probe_instants:
                    loc = localize_datetime(dt, timezone_name)
                    by_utc[utc_ordering_key(loc)] = loc
                eval_instants = [by_utc[k] for k in sorted(by_utc)]
                day_start_dt = eval_instants[0]
            else:
                birth_d = localize_datetime(birth_date, timezone_name).date()
                day_start_naive = datetime(
                    birth_d.year, birth_d.month, birth_d.day, 0, 0, 0
                )
                preimages = local_interval_preimages(
                    day_start_naive, day_start_naive + timedelta(days=1), tzinfo
                )
                preimage_start = preimages[0][0].as_datetime()
                preimage_end = preimages[-1][1].as_datetime()
                assert preimage_start is not None and preimage_end is not None
                day_start_dt = preimage_start.astimezone(tzinfo)
                day_end_dt = (preimage_end - timedelta(microseconds=1)).astimezone(
                    tzinfo
                )
                raw_insts = [day_start_dt, day_end_dt]
                for term in get_solar_terms_for_year(birth_d.year, timezone_name):
                    if (
                        term.has_defined_local_clock
                        and term.moment.date() == birth_d
                        and term.name in BAZI_MONTH_START_TERMS
                    ):
                        pre_t = term.moment - timedelta(seconds=1)
                        if pre_t.date() == birth_d:
                            raw_insts.append(pre_t)
                        raw_insts.append(term.moment)
                        post_t = term.moment + timedelta(microseconds=1)
                        if post_t.date() == birth_d:
                            raw_insts.append(post_t)
                by_utc = {utc_ordering_key(dt): dt for dt in raw_insts}
                eval_instants = [by_utc[k] for k in sorted(by_utc)]

            def _pillars_for(dt: datetime) -> dict[str, tuple[str, str]]:
                if use_true_solar_time and longitude is not None:
                    adj = calculate_solar_time_adjustment(
                        dt, timezone_name, longitude, strategy=solar_time_strategy
                    )
                    solar_naive = dt.replace(tzinfo=None) + timedelta(
                        minutes=adj["total_correction_minutes"]
                    )
                    return BaZiCalendar.get_four_pillars(
                        solar_naive,
                        timezone_name=timezone_name,
                        civil_datetime=dt,
                        zi_hour_policy=zi_hour_policy,
                    )
                return BaZiCalendar.get_four_pillars(
                    dt,
                    timezone_name=timezone_name,
                    civil_datetime=dt,
                    zi_hour_policy=zi_hour_policy,
                )

            for dt in eval_instants:
                p_dt = _pillars_for(dt)
                res_dt = TimingAnalysis.resolve_dayun_start(dt, gender, timezone_name)
                tl_dt = TimingAnalysis.build_dayun_timeline(
                    res_dt, gender, p_dt["month"], timezone_name
                )
                onset_dt = parse_iso_datetime(tl_dt["start_at"])
                eval_records.append(
                    {
                        "dt": dt,
                        "clock": dt.strftime("%H:%M:%S"),
                        "res": res_dt,
                        "tl": tl_dt,
                        "onset": onset_dt,
                        "direction": (
                            "forward" if res_dt.forward_direction else "backward"
                        ),
                        "first_pillar": tl_dt["periods"][0]["pillar"],
                    }
                )

            first_dayun_differs = (
                len({(r["first_pillar"], r["direction"]) for r in eval_records}) > 1
            )
            directions_differ = len({r["direction"] for r in eval_records}) > 1
            earliest_onset = min(
                (r["onset"] for r in eval_records), key=utc_ordering_key
            )
            latest_onset = max((r["onset"] for r in eval_records), key=utc_ordering_key)
            onset_interval = {
                "earliest_start_at": earliest_onset.isoformat(),
                "latest_start_at": latest_onset.isoformat(),
            }

        if analysis_moment is not None:
            moment = localize_datetime(analysis_moment, timezone_name)
            instant = utc_ordering_key(moment)
            context["analysis_at"] = moment.isoformat()
            birth_floor = day_start_dt if evaluate_uncertainty else resolution.birth
            if instant < utc_ordering_key(birth_floor):
                return {
                    "status": "before_birth",
                    "child_limit": timeline["child_limit"],
                    "first_dayun": sequence[0],
                    "timing_context": context,
                    "message": "分析时刻早于出生时刻。",
                }
            if evaluate_uncertainty:
                assert onset_interval is not None
                distinct_states: dict[tuple[str, str | None, str], dict[str, Any]] = {}
                state_only_set: set[tuple[str, str | None]] = set()
                for rec in eval_records:
                    before_rec = instant < utc_ordering_key(rec["onset"])
                    if before_rec:
                        state: tuple[str, str | None] = ("before_dayun", None)
                    else:
                        matched = next(
                            (
                                item
                                for item in rec["tl"]["periods"]
                                if utc_ordering_key(parse_iso_datetime(item["start"]))
                                <= instant
                                < utc_ordering_key(parse_iso_datetime(item["end"]))
                            ),
                            None,
                        )
                        state = (
                            ("active", matched["pillar"])
                            if matched is not None
                            else ("beyond_calculation", None)
                        )
                    state_only_set.add(state)
                    skey = (state[0], state[1], rec["direction"])
                    if skey not in distinct_states:
                        distinct_states[skey] = {
                            "birth_clock": rec["clock"],
                            "status": state[0],
                            "dayun_pillar": state[1],
                            "first_start_at": rec["onset"].isoformat(),
                            "direction": rec["direction"],
                        }
                if len(state_only_set) > 1 or directions_differ:
                    context["onset_interval"] = onset_interval
                    first_cands: list[dict[str, Any]] = []
                    seen_first: set[tuple[str, str]] = set()
                    for rec in eval_records:
                        fk = (rec["first_pillar"], rec["direction"])
                        if fk not in seen_first:
                            seen_first.add(fk)
                            first_cands.append(rec["tl"]["periods"][0])
                    return {
                        "status": "dayun_boundary_uncertain",
                        "birth_time_unknown": birth_time_unknown,
                        "onset_window": onset_interval,
                        "onset_interval": onset_interval,
                        "candidates": list(distinct_states.values()),
                        "child_limit": (
                            None if has_window_probes else timeline["child_limit"]
                        ),
                        "first_dayun": None if first_dayun_differs else sequence[0],
                        **(
                            {"first_dayun_candidates": first_cands}
                            if first_dayun_differs
                            else {}
                        ),
                        "timing_context": context,
                        "message": "出生时刻范围跨越大运交运边界，无法确定单一在运状态。",
                    }
            start_at = parse_iso_datetime(timeline["start_at"])
            before_start = instant < utc_ordering_key(start_at)
            period_index = next(
                (
                    index
                    for index, item in enumerate(sequence)
                    if utc_ordering_key(parse_iso_datetime(item["start"]))
                    <= instant
                    < utc_ordering_key(parse_iso_datetime(item["end"]))
                ),
                len(sequence),
            )
            dayun_age = elapsed_days_between(start_at, moment) / 365.2425
        else:
            if evaluate_uncertainty and first_dayun_differs:
                assert onset_interval is not None
                context["onset_interval"] = onset_interval
                seen_fd: dict[tuple[str, str], dict[str, Any]] = {}
                first_cands = []
                for rec in eval_records:
                    fk = (rec["first_pillar"], rec["direction"])
                    if fk not in seen_fd:
                        seen_fd[fk] = {
                            "birth_clock": rec["clock"],
                            "first_dayun": rec["first_pillar"],
                            "direction": rec["direction"],
                            "first_start_at": rec["onset"].isoformat(),
                        }
                        first_cands.append(rec["tl"]["periods"][0])
                return {
                    "status": "dayun_boundary_uncertain",
                    "birth_time_unknown": birth_time_unknown,
                    "onset_window": onset_interval,
                    "onset_interval": onset_interval,
                    "candidates": list(seen_fd.values()),
                    "child_limit": (
                        None if has_window_probes else timeline["child_limit"]
                    ),
                    "first_dayun": None,
                    "first_dayun_candidates": first_cands,
                    "timing_context": context,
                    "message": "出生时刻范围跨节或换年干，大运排法随出生时刻变化，无法确定单一在运状态。",
                }
            moment = None
            elapsed_age = analysis_age - resolution.nominal_days / 3
            before_start = elapsed_age < 0
            period_index = int(elapsed_age // 10)
            dayun_age = analysis_age - start_age

        if before_start:
            if birth_time_unknown:
                return {
                    "status": "before_dayun_hour_unknown",
                    **(
                        {"onset_interval": onset_interval}
                        if onset_interval is not None
                        else {}
                    ),
                    "child_limit": timeline["child_limit"],
                    "first_dayun": None if first_dayun_differs else sequence[0],
                    **(
                        {
                            "first_dayun_candidates": [
                                rec["tl"]["periods"][0]
                                for rec in (eval_records[0], eval_records[-1])
                            ]
                        }
                        if first_dayun_differs and eval_records
                        else {}
                    ),
                    "timing_context": context,
                    "message": "起运前小运依赖出生时柱；出生时辰未知故略去小运推算。",
                }
            birth_bazi_year = get_bazi_year(resolution.birth, timezone_name)
            target_bazi_year = (
                get_bazi_year(moment, timezone_name)
                if moment is not None
                else birth_bazi_year + int(analysis_age)
            )
            nominal_age = max(1, target_bazi_year - birth_bazi_year + 1)
            xiaoyun = calculate_xiaoyun_pillar(
                birth_pillars["hour"], gender, start_info["year_stem"], nominal_age
            )
            if not include_effects:
                return {
                    "status": "before_dayun",
                    "xiaoyun_info": xiaoyun,
                }
            day_stem = birth_pillars["day"][0]
            xiaoyun["stem_ten_god"] = get_shishen(day_stem, xiaoyun["stem"])
            xiaoyun["hidden_stems"] = _hidden_stems_with_ten_gods(
                day_stem, xiaoyun["branch"]
            )
            xiaoyun["natal_relations"] = collect_target_branch_relations(
                xiaoyun["branch"],
                birth_pillars,
                "xiaoyun",
                target_stem=xiaoyun["stem"],
            )
            xiaoyun["shensha"] = timing_shensha(
                birth_pillars, xiaoyun["stem"], xiaoyun["branch"]
            )
            xiaoyun_timeline = calculate_xiaoyun_timeline(
                birth_pillars["hour"],
                gender,
                start_info["year_stem"],
                start_info["start_age_rounded"],
                get_bazi_year(resolution.birth, timezone_name),
            )
            timing_pillars = {
                "xiaoyun": {"stem": xiaoyun["stem"], "branch": xiaoyun["branch"]}
            }
            element_effects = (
                BaziTimingEffectsAnalysis.analyze_element_strength_changes(
                    birth_pillars,
                    timing_pillars,
                    original_element_counts=original_element_counts,
                )
            )
            return {
                "status": "before_dayun",
                "child_limit": timeline["child_limit"],
                "xiaoyun_info": xiaoyun,
                "xiaoyun_timeline": xiaoyun_timeline,
                "first_dayun": sequence[0],
                "element_effects": element_effects,
                "timing_context": context,
            }

        if period_index >= len(sequence):
            return {
                "status": "beyond_calculation",
                "message": "超出计算范围",
                "timing_context": context,
            }

        current_dayun = sequence[period_index]
        if not include_effects:
            return {
                "status": "active",
                "dayun_info": {
                    "stem": current_dayun["stem"],
                    "branch": current_dayun["branch"],
                },
            }
        years_in_period = (
            elapsed_days_between(
                parse_iso_datetime(current_dayun["start"]),
                localize_datetime(analysis_moment, timezone_name),
            )
            / 365.2425
            if analysis_moment is not None
            else dayun_age - period_index * 10
        )
        timing_pillars = {
            "dayun": {"stem": current_dayun["stem"], "branch": current_dayun["branch"]}
        }
        element_effects = BaziTimingEffectsAnalysis.analyze_element_strength_changes(
            birth_pillars,
            timing_pillars,
            original_element_counts=original_element_counts,
        )
        day_stem = birth_pillars["day"][0]
        dayun_info: dict[str, Any] = {
            **current_dayun,
            "stem_ten_god": get_shishen(day_stem, current_dayun["stem"]),
            "hidden_stems": _hidden_stems_with_ten_gods(
                day_stem, current_dayun["branch"]
            ),
            "natal_relations": collect_target_branch_relations(
                current_dayun["branch"],
                birth_pillars,
                "dayun",
                target_stem=current_dayun["stem"],
            ),
            "shensha": timing_shensha(
                birth_pillars, current_dayun["stem"], current_dayun["branch"]
            ),
        }
        sensitivity_meta = _qualify_timing_sensitivity(
            boundary_sensitive_pillars=boundary_sensitive_pillars,
            layer_stem=current_dayun["stem"],
            layer_branch=current_dayun["branch"],
            natal_relations=dayun_info["natal_relations"],
            shensha=dayun_info["shensha"],
            shishen_target=dayun_info,
            stem_key="stem_ten_god",
            candidate_pillars=candidate_pillars,
        )
        if sensitivity_meta is not None:
            dayun_info.update(sensitivity_meta)
        return {
            "timing_context": context,
            **(
                {"birth_time_unknown": True, "onset_interval": onset_interval}
                if birth_time_unknown and onset_interval is not None
                else {}
            ),
            "dayun_info": dayun_info,
            "child_limit": timeline["child_limit"],
            "age_info": {
                "analysis_age": analysis_age,
                "start_age": start_info["start_age_rounded"],
                "start_age_precise": start_info["start_age_precise"],
                "start_age_unrounded": start_info["start_age_unrounded"],
                "dayun_age": round(dayun_age, 2),
                "years_in_period": round(years_in_period, 2),
                "selection_basis": selection_basis,
                "direction": (
                    "forward" if start_info["forward_direction"] else "backward"
                ),
                "reference_term": start_info["reference_term"],
            },
            "element_effects": element_effects,
        }

    @staticmethod
    def analyze_liunian_effects(
        birth_pillars: dict[str, tuple[str, str]],
        target_year: int,
        original_element_counts: dict[Element, float] | None = None,
        *,
        moment: datetime | None = None,
        timezone_name: str | None = None,
        year_boundary_policy: YearBoundaryPolicy = "lichun",
        boundary_sensitive_pillars: Collection[str] | None = None,
        candidate_pillars: Sequence[Mapping[str, tuple[str, str]]] | None = None,
    ) -> dict[str, Any]:
        liunian_kwargs: dict[str, Any] = {
            "year_boundary_policy": year_boundary_policy,
            "include_solar_window": True,
        }
        if timezone_name is not None:
            liunian_kwargs["timezone_name"] = timezone_name
        if moment is not None:
            liunian_kwargs["moment"] = moment
        liunian_info = TimingAnalysis.calculate_liunian(target_year, **liunian_kwargs)
        day_stem = birth_pillars["day"][0]
        liunian_info["stem_ten_god"] = get_shishen(day_stem, liunian_info["stem"])
        liunian_info["hidden_stems"] = _hidden_stems_with_ten_gods(
            day_stem, liunian_info["branch"]
        )
        liunian_info["natal_relations"] = collect_target_branch_relations(
            liunian_info["branch"],
            birth_pillars,
            "liunian",
            target_stem=liunian_info["stem"],
        )
        liunian_info["shensha"] = timing_shensha(
            birth_pillars, liunian_info["stem"], liunian_info["branch"]
        )
        sensitivity_meta = _qualify_timing_sensitivity(
            boundary_sensitive_pillars=boundary_sensitive_pillars,
            layer_stem=liunian_info["stem"],
            layer_branch=liunian_info["branch"],
            natal_relations=liunian_info["natal_relations"],
            shensha=liunian_info["shensha"],
            shishen_target=liunian_info,
            stem_key="stem_ten_god",
            candidate_pillars=candidate_pillars,
        )
        if sensitivity_meta is not None:
            liunian_info.update(sensitivity_meta)

        timing_pillars = {
            "liunian": {"stem": liunian_info["stem"], "branch": liunian_info["branch"]}
        }
        element_effects = BaziTimingEffectsAnalysis.analyze_element_strength_changes(
            birth_pillars,
            timing_pillars,
            original_element_counts=original_element_counts,
        )
        return {
            "liunian_info": liunian_info,
            "element_effects": element_effects,
        }

    @staticmethod
    def analyze_liuyue_effects(
        birth_pillars: dict[str, tuple[str, str]],
        target_year: int,
        target_month: int,
        target_day: int = 1,
        timezone_name: str = DEFAULT_TIMEZONE,
        target_date: datetime | None = None,
        liuyue_info: dict[str, Any] | None = None,
        original_element_counts: dict[Element, float] | None = None,
        *,
        boundary_sensitive_pillars: Collection[str] | None = None,
        candidate_pillars: Sequence[Mapping[str, tuple[str, str]]] | None = None,
    ) -> dict[str, Any]:
        if liuyue_info is None:
            liuyue_info = TimingAnalysis.calculate_liuyue(
                target_year,
                target_month,
                target_day=target_day,
                timezone_name=timezone_name,
                target_date=target_date,
            )
        detailed_analysis = TimingAnalysis.analyze_liuyue_detailed(
            birth_pillars,
            target_year,
            target_month,
            target_day=target_day,
            timezone_name=timezone_name,
            target_date=target_date,
            liuyue_info=liuyue_info,
        )
        sensitivity_meta = _qualify_timing_sensitivity(
            boundary_sensitive_pillars=boundary_sensitive_pillars,
            layer_stem=liuyue_info["stem"],
            layer_branch=liuyue_info["branch"],
            natal_relations=detailed_analysis["natal_relations"],
            shensha=detailed_analysis["shensha"],
            shishen_target=detailed_analysis["shishen_analysis"],
            stem_key="stem_relation",
            candidate_pillars=candidate_pillars,
        )
        if sensitivity_meta is not None:
            detailed_analysis.update(sensitivity_meta)
        timing_pillars = {
            "liuyue": {"stem": liuyue_info["stem"], "branch": liuyue_info["branch"]}
        }
        element_effects = BaziTimingEffectsAnalysis.analyze_element_strength_changes(
            birth_pillars,
            timing_pillars,
            original_element_counts=original_element_counts,
        )
        return {
            "liuyue_info": liuyue_info,
            "detailed_analysis": detailed_analysis,
            "element_effects": element_effects,
        }

    @staticmethod
    def analyze_liuri_effects(
        birth_pillars: dict[str, tuple[str, str]],
        target_date: datetime,
        timezone_name: str = DEFAULT_TIMEZONE,
        liuri_info: dict[str, Any] | None = None,
        original_element_counts: dict[Element, float] | None = None,
        zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
        *,
        boundary_sensitive_pillars: Collection[str] | None = None,
        candidate_pillars: Sequence[Mapping[str, tuple[str, str]]] | None = None,
    ) -> dict[str, Any]:
        if liuri_info is None:
            liuri_info = TimingAnalysis.calculate_liuri(
                target_date, timezone_name=timezone_name, zi_hour_policy=zi_hour_policy
            )
        detailed_analysis = TimingAnalysis.analyze_liuri_detailed(
            birth_pillars,
            target_date,
            timezone_name=timezone_name,
            liuri_info=liuri_info,
            zi_hour_policy=zi_hour_policy,
        )
        sensitivity_meta = _qualify_timing_sensitivity(
            boundary_sensitive_pillars=boundary_sensitive_pillars,
            layer_stem=liuri_info["stem"],
            layer_branch=liuri_info["branch"],
            natal_relations=detailed_analysis["natal_relations"],
            shensha=detailed_analysis["shensha"],
            shishen_target=detailed_analysis["shishen_analysis"],
            stem_key="stem_relation",
            candidate_pillars=candidate_pillars,
        )
        if sensitivity_meta is not None:
            detailed_analysis.update(sensitivity_meta)
        timing_pillars = {
            "liuri": {"stem": liuri_info["stem"], "branch": liuri_info["branch"]}
        }
        element_effects = BaziTimingEffectsAnalysis.analyze_element_strength_changes(
            birth_pillars,
            timing_pillars,
            original_element_counts=original_element_counts,
        )
        return {
            "liuri_info": liuri_info,
            "detailed_analysis": detailed_analysis,
            "element_effects": element_effects,
        }

    @staticmethod
    def analyze_liushi_effects(
        birth_pillars: dict[str, tuple[str, str]],
        target_datetime: datetime,
        timezone_name: str = DEFAULT_TIMEZONE,
        liushi_info: dict[str, Any] | None = None,
        original_element_counts: dict[Element, float] | None = None,
        zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
        *,
        boundary_sensitive_pillars: Collection[str] | None = None,
        candidate_pillars: Sequence[Mapping[str, tuple[str, str]]] | None = None,
    ) -> dict[str, Any]:
        if liushi_info is None:
            liushi_info = TimingAnalysis.calculate_liushi(
                target_datetime,
                timezone_name=timezone_name,
                zi_hour_policy=zi_hour_policy,
            )
        detailed_analysis = TimingAnalysis.analyze_liushi_detailed(
            birth_pillars,
            target_datetime,
            timezone_name=timezone_name,
            liushi_info=liushi_info,
            zi_hour_policy=zi_hour_policy,
        )
        sensitivity_meta = _qualify_timing_sensitivity(
            boundary_sensitive_pillars=boundary_sensitive_pillars,
            layer_stem=liushi_info["stem"],
            layer_branch=liushi_info["branch"],
            natal_relations=detailed_analysis["natal_relations"],
            shensha=detailed_analysis["shensha"],
            shishen_target=detailed_analysis["shishen_analysis"],
            stem_key="stem_relation",
            candidate_pillars=candidate_pillars,
        )
        if sensitivity_meta is not None:
            detailed_analysis.update(sensitivity_meta)
        timing_pillars = {
            "liushi": {"stem": liushi_info["stem"], "branch": liushi_info["branch"]}
        }
        element_effects = BaziTimingEffectsAnalysis.analyze_element_strength_changes(
            birth_pillars,
            timing_pillars,
            original_element_counts=original_element_counts,
        )
        return {
            "liushi_info": liushi_info,
            "detailed_analysis": detailed_analysis,
            "element_effects": element_effects,
        }

    @staticmethod
    def analyze_liuyue_comprehensive(
        birth_pillars: dict[str, tuple[str, str]],
        target_year: int,
        target_month: int,
        include_liunian: bool = True,
        target_day: int = 1,
        timezone_name: str = DEFAULT_TIMEZONE,
        target_date: datetime | None = None,
        liuyue_info: dict[str, Any] | None = None,
        liunian_analysis: dict[str, Any] | None = None,
        original_element_counts: dict[Element, float] | None = None,
        year_boundary_policy: YearBoundaryPolicy = "lichun",
        dayun_pillar: tuple[str, str] | None = None,
        dayun_layer: Literal["dayun", "xiaoyun"] = "dayun",
        dayun_status: str | None = None,
        *,
        boundary_sensitive_pillars: Collection[str] | None = None,
        candidate_pillars: Sequence[Mapping[str, tuple[str, str]]] | None = None,
    ) -> dict[str, Any]:
        liuyue_analysis = BaziTimingEffectsAnalysis.analyze_liuyue_effects(
            birth_pillars,
            target_year,
            target_month,
            target_day=target_day,
            timezone_name=timezone_name,
            target_date=target_date,
            liuyue_info=liuyue_info,
            original_element_counts=original_element_counts,
            boundary_sensitive_pillars=boundary_sensitive_pillars,
            candidate_pillars=candidate_pillars,
        )
        result: dict[str, Any] = {
            "liuyue_analysis": liuyue_analysis,
            "combination_effects": {},
        }
        liuyue_s = liuyue_analysis["liuyue_info"]["stem"]
        liuyue_b = liuyue_analysis["liuyue_info"]["branch"]
        if include_liunian:
            if liunian_analysis is None:
                liunian_analysis = BaziTimingEffectsAnalysis.analyze_liunian_effects(
                    birth_pillars,
                    target_year,
                    original_element_counts=original_element_counts,
                    moment=target_date
                    or datetime(target_year, target_month, target_day),
                    timezone_name=timezone_name,
                    year_boundary_policy=year_boundary_policy,
                    boundary_sensitive_pillars=boundary_sensitive_pillars,
                    candidate_pillars=candidate_pillars,
                )
            result["liunian_analysis"] = liunian_analysis
            liunian_s = liunian_analysis["liunian_info"]["stem"]
            liunian_b = liunian_analysis["liunian_info"]["branch"]
            result["combination_effects"]["liuyue_liunian"] = {
                "liuyue_pillar": liuyue_analysis["liuyue_info"]["pillar"],
                "liunian_pillar": liunian_analysis["liunian_info"]["pillar"],
                "relations": collect_pillar_pair_interactions(
                    (liuyue_s, liuyue_b), (liunian_s, liunian_b)
                ),
            }
        if dayun_pillar is not None:
            result["combination_effects"]["liuyue_dayun"] = {
                "layer": dayun_layer,
                "pillar": f"{dayun_pillar[0]}{dayun_pillar[1]}",
                "liuyue_pillar": liuyue_analysis["liuyue_info"]["pillar"],
                "relations": collect_pillar_pair_interactions(
                    (liuyue_s, liuyue_b), dayun_pillar
                ),
            }
        elif dayun_status is not None:
            result["combination_effects"]["liuyue_dayun"] = {
                "status": dayun_status,
                "pillar": None,
                "relations": [],
            }
        return result
