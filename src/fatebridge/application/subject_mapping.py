"""Subject, analysis-context, and location mapping helpers for batch execution."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy

from pydantic import BaseModel
from pydantic.fields import FieldInfo

from fatebridge.application.location_clock import (
    _CLK_PARTS,
    _context_aware_datetime_string,
    _date_string,
    _effective_place_location,
    _nonblank_str,
    _param_error,
    _resolve_context_clock_instant,
    _resolve_location_mapping,
    _strip_overridden_location_fields,
)
from fatebridge.application.subject_models import (
    AnalysisContext,
    BatchCallLike,
    SubjectProfile,
    SubjectPsychometricResponseSet,
)
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    ToolSpec,
    birth_time_rectifier_constraints,
)
from fatebridge.utils.places import resolve_birth_place_context, resolve_place_location
from fatebridge.utils.timezones import parse_timezone_name
from fatebridge.utils.typing_utils import non_none_branches, unwrap_optional

__all__ = [
    "resolve_call_arguments",
    "resolve_call_with_clock",
]


def _enforce_unknown_birth_time(
    resolved: dict[str, object],
    call_args: Mapping[str, object],
    model_fields: Mapping[str, FieldInfo],
    *,
    spec_name: str,
    profile: SubjectProfile,
    prefix: str = "",
    subject_key: str | None = None,
    date_clock: bool = False,
    input_modes: tuple[str, ...] = (),
) -> None:
    is_unknown = profile.birth_time_unknown is True
    has_window = profile.birth_time_window is not None
    if not is_unknown and not has_window:
        return
    if date_clock:
        for ck in (
            "analysis_hour",
            "analysis_minute",
            "analysis_second",
            "analysis_datetime",
        ):
            if ck not in call_args:
                resolved.pop(ck, None)
        if (
            "analysis_hour" in model_fields
            and model_fields["analysis_hour"].is_required()
            and call_args.get("analysis_hour") is None
        ):
            mode_label = (
                "birth_time_unknown=True" if is_unknown else "birth_time_window"
            )
            code = (
                "birth_time_unknown_unsupported"
                if is_unknown
                else "birth_time_window_unsupported"
            )
            constraints = birth_time_rectifier_constraints(
                "定盘" if is_unknown else "收窄时刻"
            )
            raise _param_error(
                f"对象 {subject_key!r} 声明了 {mode_label}，但工具 {spec_name} 需要确定的小时信息",
                "analysis_hour",
                code,
                **constraints,
            )
        return
    unknown_key = f"{prefix}birth_time_unknown"
    win_key = f"{prefix}birth_time_window"
    hour_key = f"{prefix}birth_hour"
    clock_keys = (
        hour_key,
        f"{prefix}birth_minute",
        f"{prefix}birth_second",
        f"{prefix}birth_time",
    )
    if has_window and any(k in call_args for k in (*clock_keys, unknown_key)):
        if win_key not in call_args:
            resolved.pop(win_key, None)
        return
    for ck in clock_keys:
        if ck not in call_args:
            resolved.pop(ck, None)
    if is_unknown and win_key not in call_args:
        resolved.pop(win_key, None)
    if (
        is_unknown
        and unknown_key not in model_fields
        and hour_key in model_fields
        and (
            model_fields[hour_key].is_required()
            or (win_key in model_fields and "birth_date_only" not in input_modes)
        )
        and call_args.get(hour_key) is None
    ):
        constraints = birth_time_rectifier_constraints("定盘")
        raise _param_error(
            f"工具 {spec_name} 不支持未知时辰（birth_time_unknown=True），且不能由 defaults 补填 {hour_key}",
            hour_key,
            "birth_time_unknown_unsupported",
            **constraints,
        )
    if (
        has_window
        and win_key not in model_fields
        and hour_key in model_fields
        and call_args.get(hour_key) is None
        and call_args.get(unknown_key) is not True
    ):
        constraints = birth_time_rectifier_constraints("收窄时刻")
        raise _param_error(
            f"工具 {spec_name} 不支持 birth_time_window，且不能由 defaults 补填 {hour_key}",
            hour_key,
            "birth_time_window_unsupported",
            **constraints,
        )


def _unwrap_list_item_model(annotation: object) -> type[BaseModel] | None:
    from typing import get_args, get_origin

    for branch in non_none_branches(annotation):
        if get_origin(branch) is list and (members := get_args(branch)):
            if isinstance((item := unwrap_optional(members[0])), type) and issubclass(
                item, BaseModel
            ):
                return item
    return None


def _map_subject_with_prefix(
    subject_key: str,
    profile: SubjectProfile,
    target_fields: Mapping[str, FieldInfo],
    *,
    prefix: str = "",
    target_prefix: str | None = None,
    include_true_solar_time: bool = True,
    explicit_args: Mapping[str, object] | None = None,
    include_subject_id: bool = False,
) -> dict[str, object]:
    args = explicit_args or {}
    mapped: dict[str, object] = (
        {"subject_id": subject_key}
        if include_subject_id and "subject_id" in target_fields
        else {}
    )
    clk_prefix = target_prefix or f"{prefix}birth_"
    name_field = f"{prefix}name"
    name_val = (
        profile.name
        if profile.name is not None
        else (
            subject_key
            if name_field in target_fields and target_fields[name_field].is_required()
            else None
        )
    )
    is_analysis = target_prefix == "analysis_"
    skip_clock = not is_analysis and (
        f"{prefix}effective_birth_year" in args
        or (prefix == "" and "effective_birth_year" in args)
    )
    partial_ymd = profile.birth_year is not None and (
        profile.birth_month is None or profile.birth_day is None
    )
    allow_partial = is_analysis or (
        "birth_year" in target_fields and target_fields["birth_year"].is_required()
    )

    candidates: dict[str, object | None] = {
        name_field: name_val,
        f"{prefix}full_name": None if is_analysis else profile.full_name,
        f"{prefix}gender": profile.gender,
    }
    overrides_date = not is_analysis and (
        args.get(f"{prefix}birth_date") is not None
        or args.get(f"{prefix}birth_calendar") is not None
    )
    overrides_ymd_part = not is_analysis and any(
        args.get(f"{prefix}birth_{p}") is not None for p in ("year", "month", "day")
    )
    overrides_time_string = (
        not is_analysis and args.get(f"{prefix}birth_time") is not None
    )
    overrides_time = overrides_time_string or (
        not is_analysis
        and any(
            args.get(f"{prefix}birth_{k}") is not None
            for k in ("hour", "minute", "second")
        )
    )
    if not skip_clock:
        for k in _CLK_PARTS:
            if overrides_date and k in {"year", "month", "day"}:
                continue
            if overrides_time_string and k in {"hour", "minute", "second"}:
                continue
            candidates[f"{clk_prefix}{k}"] = (
                None
                if (k == "year" and partial_ymd and not allow_partial)
                else getattr(profile, f"birth_{k}")
            )
        if not is_analysis:
            if not overrides_date and not overrides_ymd_part:
                candidates[f"{prefix}birth_date"] = _date_string(
                    profile.birth_date,
                    profile.birth_year,
                    profile.birth_month,
                    profile.birth_day,
                )
            if not overrides_time:
                candidates[f"{prefix}birth_time_unknown"] = profile.birth_time_unknown
                if (
                    profile.birth_time_window is not None
                    and f"{prefix}birth_time_unknown" not in args
                    and not any(
                        f"{prefix}birth_{k}" in args
                        for k in ("hour", "minute", "second", "time")
                    )
                ):
                    candidates[f"{prefix}birth_time_window"] = list(
                        profile.birth_time_window
                    )
    if include_true_solar_time:
        candidates[f"{prefix}use_true_solar_time"] = profile.use_true_solar_time
    if not is_analysis:
        if (
            f"{prefix}life_events" in target_fields
            and profile.life_events is not None
            and f"{prefix}life_events" not in args
        ):
            candidates[f"{prefix}life_events"] = [
                ev.model_dump(exclude_none=True) for ev in profile.life_events
            ]
        if (
            f"{prefix}psychometrics" in target_fields
            and profile.psychometrics is not None
            and f"{prefix}psychometrics" not in args
        ):
            candidates[f"{prefix}psychometrics"] = {
                scale: entry.model_dump(exclude_none=True)
                for scale, entry in profile.psychometrics.items()
            }
    candidates.update(
        _resolve_location_mapping(
            profile,
            source_prefix="birth_",
            field_prefix=clk_prefix,
            explicit_args=args,
            target_fields=target_fields,
            include_utc_offset=not skip_clock,
        )
    )
    mapped.update(
        {k: v for k, v in candidates.items() if k in target_fields and v is not None}
    )
    return mapped


def _is_date_clock_target(
    policy: BatchInputPolicy, target_fields: Mapping[str, FieldInfo]
) -> bool:
    return policy.subject_mode == "date_clock" or (
        "analysis_year" in target_fields
        and "birth_year" not in target_fields
        and "birth_date" not in target_fields
    )


def _map_analysis_context(
    context: AnalysisContext,
    target_fields: Mapping[str, FieldInfo],
    *,
    request_model: type[BaseModel],
    policy: BatchInputPolicy,
    explicit_args: Mapping[str, object],
    defaults: Mapping[str, object],
    requires_full_analysis_location: bool = False,
    hook_args: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Map shared AnalysisContext clock and location fields to a tool's contract."""
    basis = (
        explicit_args.get(policy.context_clock_basis_field)
        or defaults.get(policy.context_clock_basis_field)
        if policy.context_clock_basis_field
        else None
    )
    is_solar = isinstance(basis, str) and basis in policy.solar_clock_bases
    skip_clock = (
        explicit_args.get("analysis_age") is not None
        or defaults.get("analysis_age") is not None
    )
    loc = _resolve_location_mapping(
        context,
        source_prefix="analysis_",
        field_prefix="analysis_",
        explicit_args=explicit_args,
        target_fields=target_fields,
        include_utc_offset=not is_solar,
    )
    if is_solar:
        loc.pop("analysis_timezone", None)
    else:
        if (
            policy.context_timezone_field is not None
            and policy.context_timezone_field in target_fields
            and explicit_args.get(policy.context_timezone_field) is None
        ):
            _, _, eff_ctx_tz = _effective_place_location(
                context.analysis_longitude,
                context.analysis_latitude,
                context.analysis_timezone,
                context._resolved_place,
            )
            if eff_ctx_tz is not None:
                loc[policy.context_timezone_field] = eff_ctx_tz
        if requires_full_analysis_location:
            eff_place = explicit_args.get("analysis_place") or loc.get("analysis_place")
            eff_lon = (
                explicit_args.get("analysis_longitude")
                if explicit_args.get("analysis_longitude") is not None
                else loc.get("analysis_longitude")
            )
            eff_lat = (
                explicit_args.get("analysis_latitude")
                if explicit_args.get("analysis_latitude") is not None
                else loc.get("analysis_latitude")
            )
            if (
                _nonblank_str(eff_place) is None
                and (eff_lon is None or eff_lat is None)
                and "analysis_timezone" not in explicit_args
            ):
                loc.pop("analysis_timezone", None)
                loc.pop("analysis_utc_offset", None)

    clock_overrides = {
        k: explicit_args[f"analysis_{k}"]
        for k in _CLK_PARTS
        if explicit_args.get(f"analysis_{k}") is not None
    }
    has_ymd = bool(clock_overrides)
    overrides_analysis_date = explicit_args.get("analysis_date") is not None
    overrides_analysis_time = explicit_args.get("analysis_time") is not None
    overrides_analysis_dt = explicit_args.get("analysis_datetime") is not None
    candidates: dict[str, object | None] = dict(loc)
    aware_dt: str | None = None
    if (
        "analysis_datetime" in target_fields
        and not overrides_analysis_dt
        and not skip_clock
        and not overrides_analysis_date
        and not overrides_analysis_time
    ):
        exp_place = _nonblank_str(explicit_args.get("analysis_place"))
        exp_tz = _nonblank_str(explicit_args.get("analysis_timezone")) or (
            resolve_place_location(exp_place, place_field="analysis_place").timezone
            if exp_place
            else None
        )
        aware_dt = _context_aware_datetime_string(
            context,
            clock_overrides=clock_overrides if has_ymd else None,
            timezone_override=exp_tz,
            utc_offset_override=_nonblank_str(explicit_args.get("analysis_utc_offset")),
            has_location_override=exp_place is not None
            or explicit_args.get("analysis_longitude") is not None
            or explicit_args.get("analysis_latitude") is not None,
        )
        if aware_dt is not None:
            candidates["analysis_datetime"] = aware_dt
    if not skip_clock and not overrides_analysis_dt and aware_dt is None:
        for k in _CLK_PARTS:
            if (overrides_analysis_date or has_ymd) and k in {"year", "month", "day"}:
                if explicit_args.get(f"analysis_{k}") is not None:
                    continue
                if overrides_analysis_date:
                    continue
            if (overrides_analysis_time or has_ymd) and k in {
                "hour",
                "minute",
                "second",
            }:
                if overrides_analysis_time:
                    continue
            candidates[f"analysis_{k}"] = getattr(context, f"analysis_{k}")
    if policy.true_solar_time_scope == "analysis":
        candidates["use_true_solar_time"] = context.use_true_solar_time
    if context.window_start is not None and explicit_args.get("window_start") is None:
        candidates["window_start"] = context.window_start
    if context.window_end is not None and explicit_args.get("window_end") is None:
        candidates["window_end"] = context.window_end

    hook = getattr(request_model, "batch_context_fields", None)
    hook_fields = (
        hook(hook_args if hook_args is not None else explicit_args)
        if callable(hook)
        else None
    )
    allowed_set = set(hook_fields) if hook_fields is not None else None
    return {
        k: v
        for k, v in candidates.items()
        if k in target_fields
        and v is not None
        and (allowed_set is None or k in allowed_set)
    }


def _subject_prefixes_for_call(
    spec: ToolSpec, call: BatchCallLike, subjects: Mapping[str, SubjectProfile]
) -> list[tuple[str, SubjectProfile]]:
    policy = spec.batch_policy
    if call.subjects is not None:
        if policy.subject_mode == "pair":
            return list(
                zip(
                    policy.pair_prefixes,
                    (subjects[k] for k in call.subjects),
                    strict=True,
                )
            )
        if policy.subject_mode == "birth_fields":
            return [("", subjects[call.subjects[0]])] + (
                [(policy.optional_pair_prefix, subjects[call.subjects[1]])]
                if policy.optional_pair_prefix and len(call.subjects) == 2
                else []
            )
        return []
    return (
        [("", subjects[call.subject])]
        if call.subject is not None
        and not _is_date_clock_target(policy, spec.request_model.model_fields)
        else []
    )


def _lookup_subject_psychometrics(
    profile: SubjectProfile, scale_name: str
) -> SubjectPsychometricResponseSet | None:
    psych_map = profile.psychometrics
    if not psych_map:
        return None
    for key, entry in psych_map.items():
        if key == scale_name:
            return entry
    return None


def _map_multi_subjects(
    spec: ToolSpec,
    subject_keys: list[str],
    subjects: Mapping[str, SubjectProfile],
    target_fields: Mapping[str, FieldInfo],
    *,
    explicit_args: Mapping[str, object],
    defaults: Mapping[str, object] | None = None,
) -> dict[str, object]:
    policy = spec.batch_policy
    if (
        policy.subject_mode == "subject_list"
        and policy.list_field
        and policy.list_field in target_fields
    ):
        im = _unwrap_list_item_model(target_fields[policy.list_field].annotation)
        inf = im.model_fields if im is not None else {}
        return {
            policy.list_field: [
                _map_subject_with_prefix(
                    k,
                    subjects[k],
                    inf,
                    include_true_solar_time=False,
                    include_subject_id=True,
                )
                for k in subject_keys
            ]
        }

    is_pair = policy.subject_mode == "pair"
    if is_pair and len(subject_keys) != 2:
        raise _param_error(
            f"工具 {spec.name} 需要恰好 2 个 subjects",
            "subjects",
            "invalid_subject_count",
            expected_count=2,
            actual_count=len(subject_keys),
        )
    if not is_pair and (
        policy.subject_mode != "birth_fields"
        or (policy.partner_field is None and policy.optional_pair_prefix is None)
    ):
        extra_kw: dict[str, object] = {}
        if (
            policy.subject_mode
            in {"birth_fields", "date_clock", "subject_list", "psychometrics"}
            and subject_keys
        ):
            extra_kw = {
                "hint": f"工具 {spec.name} 为单对象工具，请改用单数 'subject': '{subject_keys[0]}' 代替 'subjects'",
                "suggested_field": "subject",
            }
        raise _param_error(
            f"工具 {spec.name} 不支持多对象 subjects 映射",
            "subjects",
            "unsupported_subjects",
            **extra_kw,
        )
    if not is_pair and len(subject_keys) not in {1, 2}:
        raise _param_error(
            f"工具 {spec.name} 需要 1 或 2 个 subjects",
            "subjects",
            "invalid_subject_count",
            min_count=1,
            max_count=2,
            actual_count=len(subject_keys),
        )

    if is_pair:
        merged: dict[str, object] = {}
        defaults_map = defaults or {}
        scale_val = (
            explicit_args.get(policy.psychometric_scale_field)
            or defaults_map.get(policy.psychometric_scale_field)
            if policy.psychometric_scale_field
            else None
        )
        for key, prefix in zip(subject_keys, policy.pair_prefixes, strict=True):
            profile = subjects[key]
            merged.update(
                _map_subject_with_prefix(
                    key,
                    profile,
                    target_fields,
                    prefix=prefix,
                    explicit_args=explicit_args,
                )
            )
            ans_key = f"{prefix}answers"
            if (
                policy.psychometric_scale_field
                and ans_key in target_fields
                and ans_key not in explicit_args
                and isinstance(scale_val, str)
                and scale_val
            ):
                entry = _lookup_subject_psychometrics(profile, scale_val)
                if entry is None:
                    raise _param_error(
                        f"对象 {key!r} 缺少量表 {scale_val!r} 的心理作答数据",
                        f"subjects.{key}.psychometrics.{scale_val}",
                        "missing_subject_psychometrics",
                        scale=scale_val,
                        available_scales=sorted(profile.psychometrics or {}),
                    )
                merged[ans_key] = entry.to_answer_map()
        return merged

    merged = _map_subject_with_prefix(
        subject_keys[0],
        subjects[subject_keys[0]],
        target_fields,
        explicit_args=explicit_args,
    )
    if len(subject_keys) == 2:
        p2_key, p2 = subject_keys[1], subjects[subject_keys[1]]
        if policy.partner_field and policy.partner_field in target_fields:
            pm = unwrap_optional(target_fields[policy.partner_field].annotation)
            pf = (
                pm.model_fields
                if isinstance(pm, type) and issubclass(pm, BaseModel)
                else target_fields
            )
            pmap = _map_subject_with_prefix(
                p2_key, p2, pf, include_true_solar_time=False
            )
            if p2.birth_time_unknown or p2.birth_time_window is not None:
                if (
                    "birth_hour" in pf
                    and pf["birth_hour"].is_required()
                    and "birth_hour" not in pmap
                ):
                    mode_code = (
                        "birth_time_unknown_unsupported"
                        if p2.birth_time_unknown
                        else "birth_time_window_unsupported"
                    )
                    mode_label = (
                        "birth_time_unknown=True"
                        if p2.birth_time_unknown
                        else "birth_time_window"
                    )
                    constraints = birth_time_rectifier_constraints(
                        "定盘", include_discover_filter=False
                    )
                    raise _param_error(
                        f"工具 {spec.name} 的第二个对象 ({policy.partner_field}) 不支持 {mode_label}",
                        "subjects.1",
                        mode_code,
                        **constraints,
                    )
                for ck in ("birth_hour", "birth_minute", "birth_second"):
                    pmap.pop(ck, None)
            elif p2.birth_hour is not None and "birth_minute" not in pmap:
                pmap["birth_minute"] = 0
            merged[policy.partner_field] = pmap
        elif policy.optional_pair_prefix:
            merged.update(
                _map_subject_with_prefix(
                    p2_key,
                    p2,
                    target_fields,
                    prefix=policy.optional_pair_prefix,
                    explicit_args=explicit_args,
                )
            )
    return merged


def resolve_call_with_clock(
    spec: ToolSpec,
    call: BatchCallLike,
    *,
    subjects: Mapping[str, SubjectProfile],
    defaults: Mapping[str, object],
    context: AnalysisContext | None = None,
    explicit_arguments: Mapping[str, object] | None = None,
) -> tuple[dict[str, object], str | None]:
    """Resolve call args (defaults < context < subject(s) < call.arguments) plus aware call as_of."""
    model_fields = spec.request_model.model_fields
    policy = spec.batch_policy
    call_args = explicit_arguments if explicit_arguments is not None else call.arguments
    resolved: dict[str, object] = {
        k: deepcopy(v) for k, v in defaults.items() if k in model_fields
    }
    allowed_context_fields: set[str] | None = None
    if context is not None:
        hook_args: dict[str, object] = {**defaults, **call_args}
        if call.subject is not None:
            sub_prof = subjects[call.subject]
            if (
                sub_prof.birth_time_unknown is True
                and "birth_time_unknown" not in hook_args
            ):
                hook_args["birth_time_unknown"] = True
            if (
                sub_prof.birth_time_window is not None
                and "birth_time_window" not in hook_args
            ):
                hook_args["birth_time_window"] = list(sub_prof.birth_time_window)
        hook = getattr(spec.request_model, "batch_context_fields", None)
        hook_fields = hook(hook_args) if callable(hook) else None
        allowed_context_fields = set(hook_fields) if hook_fields is not None else None
        resolved.update(
            _map_analysis_context(
                context,
                model_fields,
                request_model=spec.request_model,
                policy=policy,
                explicit_args=call_args,
                defaults=defaults,
                requires_full_analysis_location=hasattr(
                    spec.request_model, "_resolve_and_validate_analysis_location"
                ),
                hook_args=hook_args,
            )
        )
    if (
        policy.context_timezone_field is not None
        and policy.context_timezone_field in model_fields
        and policy.context_timezone_field not in resolved
        and defaults.get("analysis_timezone") is not None
        and policy.context_timezone_field not in call_args
    ):
        resolved[policy.context_timezone_field] = defaults["analysis_timezone"]

    if call.subjects is not None or call.subject is not None:
        for restriction in policy.subject_restrictions:
            if (
                call_args.get(restriction.arg_name)
                or defaults.get(restriction.arg_name)
            ) == restriction.disallowed_value:
                raise _param_error(
                    restriction.message,
                    "subjects" if call.subjects is not None else "subject",
                    "unsupported_subject",
                )

    if call.subjects is not None:
        resolved.update(
            _map_multi_subjects(
                spec,
                call.subjects,
                subjects,
                model_fields,
                explicit_args=call_args,
                defaults=defaults,
            )
        )
    elif call.subject is not None:
        if policy.subject_mode in {"none", "pair"}:
            code = (
                "unsupported_subject"
                if policy.subject_mode == "none"
                else "pair_subjects_required"
            )
            msg = (
                f"工具 {spec.name} 不支持对象 subject 映射"
                if policy.subject_mode == "none"
                else f"工具 {spec.name} 需要使用 subjects（2 个对象），不能使用单个 subject"
            )
            raise _param_error(msg, "subject", code)
        if policy.subject_mode == "psychometrics":
            effective_subject_fields = model_fields
            action = call_args.get("action") or defaults.get("action") or "score"
            if (
                action != "list_items"
                and "responses" not in call_args
                and "ratings" not in call_args
            ):
                scale_key = policy.psychometric_scale
                subject_profile = subjects[call.subject]
                entry = (
                    _lookup_subject_psychometrics(subject_profile, scale_key)
                    if scale_key
                    else None
                )
                if entry is None:
                    raise _param_error(
                        f"对象 {call.subject!r} 缺少量表 {scale_key!r} 的心理作答数据",
                        f"subjects.{call.subject}.psychometrics.{scale_key}",
                        "missing_subject_psychometrics",
                        scale=scale_key,
                        available_scales=sorted(subject_profile.psychometrics or {}),
                    )
                if entry.responses is not None:
                    resolved["responses"] = deepcopy(entry.responses)
                    resolved.pop("ratings", None)
                elif entry.ratings is not None:
                    resolved["ratings"] = list(entry.ratings)
                    resolved.pop("responses", None)
            elif "responses" in call_args and "ratings" not in call_args:
                resolved.pop("ratings", None)
            elif "ratings" in call_args and "responses" not in call_args:
                resolved.pop("responses", None)
        elif policy.subject_mode == "subject_list":
            effective_subject_fields = model_fields
            resolved.update(
                _map_multi_subjects(
                    spec,
                    [call.subject],
                    subjects,
                    model_fields,
                    explicit_args=call_args,
                )
            )
        else:
            subject_fields = model_fields
            for field_filter in policy.conditional_subject_fields:
                actual_val = call_args.get(
                    field_filter.arg_name, field_filter.default_value
                )
                if actual_val != field_filter.when_not_equals:
                    subject_fields = {
                        k: v
                        for k, v in subject_fields.items()
                        if k in field_filter.allowed_fields
                    }
            effective_subject_fields = subject_fields
            resolved.update(
                _map_subject_with_prefix(
                    call.subject,
                    subjects[call.subject],
                    subject_fields,
                    target_prefix=(
                        "analysis_"
                        if _is_date_clock_target(policy, subject_fields)
                        else None
                    ),
                    include_true_solar_time=policy.true_solar_time_scope == "birth",
                    explicit_args=call_args,
                )
            )
    else:
        effective_subject_fields = model_fields

    if (
        call.subjects is not None
        and len(call.subjects) == 2
        and policy.subject_mode == "birth_fields"
        and policy.optional_pair_prefix
    ):
        pp, preview = policy.optional_pair_prefix, {**resolved, **call_args}
        if not all(
            preview.get(f"{pp}birth_{c}") is not None for c in ("year", "month", "day")
        ) and not (
            f"{pp}full_name" in model_fields
            and _nonblank_str(preview.get(f"{pp}full_name")) is not None
        ):
            raise _param_error(
                f"工具 {spec.name} 的第二个对象 {call.subjects[1]!r} 缺少合盘所需的出生日期或全名字段",
                "subjects.1",
                "incomplete_pair_subject",
                subject_key=call.subjects[1],
                has_name_only=subjects[call.subjects[1]].name is not None,
            )

    bound_subjects = _subject_prefixes_for_call(spec, call, subjects)
    bound_prefixes = {prefix for prefix, _ in bound_subjects}
    for prefix in dict.fromkeys(
        (
            "",
            *policy.pair_prefixes,
            *((policy.optional_pair_prefix,) if policy.optional_pair_prefix else ()),
        )
    ):
        if prefix not in bound_prefixes:
            _strip_overridden_location_fields(
                resolved, call_args, prefix=f"{prefix}birth_"
            )
    for prefix, profile in bound_subjects:
        _strip_overridden_location_fields(
            resolved,
            call_args,
            prefix=f"{prefix}birth_",
            place_filled=profile._place_filled,
        )
        _enforce_unknown_birth_time(
            resolved,
            call_args,
            (
                effective_subject_fields
                if prefix == "" and call.subject is not None
                else model_fields
            ),
            spec_name=spec.name,
            profile=profile,
            prefix=prefix,
            input_modes=spec.input_modes,
        )

    is_date_clock = call.subject is not None and _is_date_clock_target(
        policy, model_fields
    )
    if is_date_clock and call.subject is not None:
        sub_prof = subjects[call.subject]
        _strip_overridden_location_fields(
            resolved, call_args, prefix="analysis_", place_filled=sub_prof._place_filled
        )
        _enforce_unknown_birth_time(
            resolved,
            call_args,
            model_fields,
            spec_name=spec.name,
            profile=sub_prof,
            subject_key=call.subject,
            date_clock=True,
        )
    elif context is not None:
        _strip_overridden_location_fields(
            resolved, call_args, prefix="analysis_", place_filled=context._place_filled
        )
    else:
        _strip_overridden_location_fields(resolved, call_args, prefix="analysis_")

    # Clear inherited defaults/subject/context date/time fields when call_args provides an alternate form
    for prefix in dict.fromkeys(
        (
            "",
            *policy.pair_prefixes,
            *((policy.optional_pair_prefix,) if policy.optional_pair_prefix else ()),
        )
    ):
        if call_args.get(f"{prefix}birth_date") is not None:
            for part in ("year", "month", "day"):
                if f"{prefix}birth_{part}" not in call_args:
                    resolved.pop(f"{prefix}birth_{part}", None)
        elif any(
            call_args.get(f"{prefix}birth_{part}") is not None
            for part in ("year", "month", "day")
        ):
            resolved.pop(f"{prefix}birth_date", None)
        if call_args.get(f"{prefix}birth_time") is not None:
            for part in ("hour", "minute", "second"):
                if f"{prefix}birth_{part}" not in call_args:
                    resolved.pop(f"{prefix}birth_{part}", None)
            if f"{prefix}birth_time_unknown" not in call_args:
                resolved.pop(f"{prefix}birth_time_unknown", None)
            if f"{prefix}birth_time_window" not in call_args:
                resolved.pop(f"{prefix}birth_time_window", None)
        elif any(
            call_args.get(f"{prefix}birth_{part}") is not None
            for part in ("hour", "minute", "second")
        ):
            for k in ("birth_time", "birth_time_unknown", "birth_time_window"):
                if f"{prefix}{k}" not in call_args:
                    resolved.pop(f"{prefix}{k}", None)
        elif call_args.get(f"{prefix}birth_time_unknown") is True:
            for k in (
                "birth_hour",
                "birth_minute",
                "birth_second",
                "birth_time",
                "birth_time_window",
            ):
                if f"{prefix}{k}" not in call_args:
                    resolved.pop(f"{prefix}{k}", None)
        elif call_args.get(f"{prefix}birth_time_window") is not None:
            for k in (
                "birth_hour",
                "birth_minute",
                "birth_second",
                "birth_time",
                "birth_time_unknown",
            ):
                if f"{prefix}{k}" not in call_args:
                    resolved.pop(f"{prefix}{k}", None)
    if call_args.get("analysis_datetime") is not None:
        for k in (
            "analysis_year",
            "analysis_month",
            "analysis_day",
            "analysis_hour",
            "analysis_minute",
            "analysis_second",
            "analysis_date",
            "analysis_time",
        ):
            if k not in call_args:
                resolved.pop(k, None)
    else:
        if call_args.get("analysis_date") is not None:
            for k in ("analysis_year", "analysis_month", "analysis_day"):
                if k not in call_args:
                    resolved.pop(k, None)
        elif any(
            call_args.get(f"analysis_{k}") is not None for k in ("year", "month", "day")
        ):
            resolved.pop("analysis_date", None)
        if call_args.get("analysis_time") is not None:
            for k in ("analysis_hour", "analysis_minute", "analysis_second"):
                if k not in call_args:
                    resolved.pop(k, None)
        elif any(
            call_args.get(f"analysis_{k}") is not None
            for k in ("hour", "minute", "second")
        ):
            resolved.pop("analysis_time", None)

    for key, value in call_args.items():
        resolved[key] = deepcopy(value)

    call_as_of: str | None = None
    basis = (
        call_args.get(policy.context_clock_basis_field)
        or defaults.get(policy.context_clock_basis_field)
        if policy.context_clock_basis_field
        else None
    )
    is_solar_call = isinstance(basis, str) and basis in policy.solar_clock_bases
    partial_clock_overrides = {
        c: call_args[f"analysis_{c}"]
        for c in _CLK_PARTS
        if call_args.get(f"analysis_{c}") is not None
    }
    has_non_partial_clock_ovr = any(
        k in call_args
        for k in (
            "analysis_date",
            "analysis_time",
            "analysis_datetime",
            "analysis_age",
        )
    )
    has_clock_ovr = bool(partial_clock_overrides) or has_non_partial_clock_ovr
    if (
        context is not None
        and context._resolved_instant is not None
        and not is_solar_call
        and not has_non_partial_clock_ovr
        and defaults.get("analysis_age") is None
        and "analysis_year" in model_fields
        and "analysis_datetime" not in model_fields
    ):
        effective_instant = (
            _resolve_context_clock_instant(
                context,
                clock_overrides=partial_clock_overrides,
            )
            if partial_clock_overrides
            else context._resolved_instant
        )
        if "analysis_timezone" in model_fields:
            tz_name = _nonblank_str(resolved.get("analysis_timezone")) or (
                resolve_place_location(pn, place_field="analysis_place").timezone
                if (pn := _nonblank_str(resolved.get("analysis_place")))
                else None
            )
        else:
            tz_name = _nonblank_str(resolved.get("birth_timezone")) or (
                resolve_birth_place_context(pn).timezone
                if (pn := _nonblank_str(resolved.get("birth_place")))
                else None
            )
        if tz_name is not None and effective_instant is not None:
            local_dt = effective_instant.astimezone(parse_timezone_name(tz_name))
            is_ambiguous = (
                local_dt.utcoffset()
                != local_dt.replace(fold=1 - local_dt.fold).utcoffset()
            )
            lossy_sec = local_dt.second != 0 and "analysis_second" not in model_fields
            lossy_fold = is_ambiguous and "analysis_utc_offset" not in model_fields
            if (
                not has_clock_ovr
                and (lossy_sec or lossy_fold)
                and "analysis_hour" in model_fields
                and not model_fields["analysis_year"].is_required()
            ):
                for ck in _CLK_PARTS:
                    resolved.pop(f"analysis_{ck}", None)
                call_as_of = _context_aware_datetime_string(context)
            else:
                for ck in _CLK_PARTS:
                    fn = f"analysis_{ck}"
                    if fn in model_fields and (
                        allowed_context_fields is None or fn in allowed_context_fields
                    ):
                        resolved[fn] = getattr(local_dt, ck)
                if (
                    is_ambiguous
                    and "analysis_utc_offset" in model_fields
                    and "analysis_utc_offset" not in call_args
                    and (
                        allowed_context_fields is None
                        or "analysis_utc_offset" in allowed_context_fields
                    )
                    and (uo := local_dt.utcoffset()) is not None
                ):
                    from fatebridge.utils.civil_clock import format_utc_offset

                    resolved["analysis_utc_offset"] = format_utc_offset(uo)

    return resolved, call_as_of


def resolve_call_arguments(
    spec: ToolSpec,
    call: BatchCallLike,
    *,
    subjects: Mapping[str, SubjectProfile],
    defaults: Mapping[str, object],
    context: AnalysisContext | None = None,
) -> dict[str, object]:
    """Resolve tool arguments with precedence defaults < context < subject(s) < call.arguments."""
    resolved, _ = resolve_call_with_clock(
        spec, call, subjects=subjects, defaults=defaults, context=context
    )
    return resolved
