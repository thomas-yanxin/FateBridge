"""Mei Hua application services (time-cast and explicit-source casting)."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from datetime import datetime, timedelta
from functools import lru_cache

from pydantic import JsonValue, TypeAdapter

from fatebridge.core.almanac import (
    LUNAR_SUPPORTED_SOLAR_END,
    LUNAR_SUPPORTED_SOLAR_START,
    build_calendar_context,
    get_day_ganzhi,
)
from fatebridge.core.bazi.calendar import BaZiCalendar
from fatebridge.core.divination import build_meihua_interpretation
from fatebridge.core.fengshui.directions import TRIGRAM_TO_ZH
from fatebridge.core.meihua.casting import (
    MeihuaUnspecifiedClockError,
    cast_explicit_meihua,
    resolve_meihua_cast_datetime,
    resolve_meihua_clock,
)
from fatebridge.core.meihua.relations import (
    build_meihua_evidence,
    ensure_observation_method_context,
)
from fatebridge.core.meihua.texts import (
    calendar_label_precision,
    explicit_ruleset,
    solar_reference_notice,
    solar_term_date_reference,
)
from fatebridge.core.meihua.topics import (
    apply_day_qi,
    apply_external_omens,
    apply_motion_context,
    apply_observation_context,
    apply_situational_responses,
    build_general_casting_readings,
    reported_day_qi_context,
)
from fatebridge.core.requests.base import BRANCH_TO_ZH
from fatebridge.core.requests.meihua import (
    MeihuaCasting,
    MeihuaDayQiContext,
    MeihuaInterpretationOptions,
)
from fatebridge.core.zhouyi import classical_hexagram
from fatebridge.utils.civil_time import NominalClockLabel
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.formatting import create_pillar_dict
from fatebridge.utils.places import DEFAULT_BIRTH_TIMEZONE

_BRANCH_ZH_BY_SLUG: dict[str, str] = {str(k): v for k, v in BRANCH_TO_ZH.items()}


def _validate_interpretation_options(
    *,
    analysis_mode: str,
    weather_context: Mapping[str, object] | None,
    response_context: Mapping[str, object] | None,
    observation_context: Mapping[str, object] | None,
    observer_activity: str | None,
    external_observations: list[dict[str, JsonValue]] | None,
) -> MeihuaInterpretationOptions:
    return MeihuaInterpretationOptions.model_validate(
        {
            "analysis_mode": analysis_mode,
            "weather_context": weather_context,
            "response_context": response_context,
            "observation_context": observation_context,
            "observer_activity": observer_activity,
            "external_observations": external_observations,
        }
    )


def _apply_meihua_overlays(
    chart: dict[str, object],
    interpretation: dict[str, object],
    options: MeihuaInterpretationOptions,
    *,
    normalized_observation: dict[str, object] | None,
    day_qi_context: dict[str, object] | None,
    declared_day_qi_path: str | None = None,
) -> dict[str, object] | None:
    apply_external_omens(
        chart,
        interpretation,
        (
            [
                item.model_dump(mode="json", exclude_none=True)
                for item in options.external_observations
            ]
            if options.external_observations is not None
            else None
        ),
    )
    apply_motion_context(
        chart,
        interpretation,
        observer_activity=options.observer_activity,
        observer_fact_path="analysis_context.observer_activity",
    )
    apply_observation_context(
        chart,
        interpretation,
        normalized_observation,
        context_fact_path="analysis_context.observation_context",
    )
    if declared_day_qi_path is not None:
        apply_day_qi(
            chart,
            interpretation,
            day_qi_context,
            declared_fact_path=declared_day_qi_path,
        )
    else:
        apply_day_qi(chart, interpretation, day_qi_context)
    normalized_response = (
        options.response_context.model_dump(mode="json")
        if options.response_context is not None
        else None
    )
    apply_situational_responses(
        chart,
        interpretation,
        normalized_response,
        context_fact_path="analysis_context.response_context",
    )
    return normalized_response


def _optional_context_fields(
    *,
    response_context: object,
    normalized_response: object,
    observation_context: object,
    normalized_observation: object,
    observer_activity: str | None,
    day_qi_context: object = None,
    normalized_day_qi: object = None,
) -> dict[str, object]:
    fields: dict[str, object] = {}
    if response_context is not None:
        fields["response_context"] = normalized_response
    if day_qi_context is not None:
        fields["day_qi_context"] = normalized_day_qi
    if observation_context is not None:
        fields["observation_context"] = normalized_observation
    if observer_activity is not None:
        fields["observer_activity"] = observer_activity
    return fields


def _validate_civil_part(
    value: int | None, *, field: str, message: str, code: str
) -> dict[str, JsonValue] | None:
    if value is not None and (type(value) is not int or not 0 <= value <= 59):
        return ParameterError(message, [{"path": field, "code": code}]).as_result()
    return None


def _translate_casting_to_zh(casting: dict[str, object]) -> dict[str, object]:
    translated = dict(casting)
    for field in ("hour_branch", "year_branch"):
        value = translated.get(field)
        if isinstance(value, str):
            translated[field] = _BRANCH_ZH_BY_SLUG.get(value, value)
    for field in ("upper_trigram", "lower_trigram"):
        value = translated.get(field)
        if isinstance(value, str):
            translated[field] = TRIGRAM_TO_ZH.get(value, value)
    return translated


@lru_cache(maxsize=1)
def _casting_adapter() -> TypeAdapter[MeihuaCasting]:
    return TypeAdapter(MeihuaCasting)


def normalize_day_qi_context(
    context: dict[str, JsonValue] | None, mode: str
) -> dict[str, object] | None:
    if context is None:
        return None
    if mode == "weather":
        raise ParameterError(
            "所选日气体用条款仅用于体用模式，不能套用天时占",
            [
                {
                    "path": "day_qi_context",
                    "code": "incompatible_with_mode",
                    "constraints": {"disallowed_modes": ["weather"]},
                }
            ],
        )
    return MeihuaDayQiContext.model_validate(context).model_dump(mode="json")


def calculate_meihua_cast(
    *,
    casting: dict[str, JsonValue],
    season_month_branch: str | None = None,
    analysis_mode: str = "body_use",
    weather_context: dict[str, JsonValue] | None = None,
    external_observations: list[dict[str, JsonValue]] | None = None,
    observer_activity: str | None = None,
    observation_context: dict[str, JsonValue] | None = None,
    day_qi_context: dict[str, JsonValue] | None = None,
    response_context: dict[str, JsonValue] | None = None,
) -> dict[str, JsonValue]:
    """Cast and interpret an explicit-input Meihua hexagram."""
    season_month_branch_zh: str | None = None
    if season_month_branch is not None:
        if season_month_branch not in _BRANCH_ZH_BY_SLUG:
            raise ParameterError(
                f"season_month_branch 必须为 {', '.join(_BRANCH_ZH_BY_SLUG)}",
                [
                    {
                        "path": "season_month_branch",
                        "code": "enum",
                        "constraints": {"allowed": list(_BRANCH_ZH_BY_SLUG)},
                    }
                ],
            )
        season_month_branch_zh = _BRANCH_ZH_BY_SLUG[season_month_branch]
    normalized_day_qi = normalize_day_qi_context(day_qi_context, analysis_mode)
    options = _validate_interpretation_options(
        analysis_mode=analysis_mode,
        weather_context=weather_context,
        response_context=response_context,
        observation_context=observation_context,
        observer_activity=observer_activity,
        external_observations=external_observations,
    )

    normalized_observation = (
        options.observation_context.model_dump(mode="json")
        if options.observation_context is not None
        else None
    )
    ensure_observation_method_context(casting.get("method"), normalized_observation)
    validated_casting = (
        _casting_adapter().validate_python(casting).model_dump(mode="json")
    )
    cast, trace = cast_explicit_meihua(_translate_casting_to_zh(validated_casting))
    for key in ("base_hexagram", "changed_hexagram"):
        cast[key]["classical"] = classical_hexagram(cast[key]["binary_code"])

    cast.update(
        build_meihua_evidence(
            cast,
            lunar_year=None,
            is_leap_month=False,
            timezone_name=None,
            month_branch=season_month_branch_zh,
            casting_trace=trace,
            selected_ruleset=(
                explicit_ruleset(casting_method="observed_categories")
                if cast["seed"]["casting_method"] == "observed_categories"
                else explicit_ruleset()
            ),
            calendar_policy={
                "context_status": (
                    "caller_supplied_month_branch"
                    if season_month_branch is not None
                    else "not_supplied"
                ),
                "date_basis": "no_civil_datetime_supplied",
                "hour_basis": (
                    "caller_supplied_branch"
                    if "hour_branch" in cast["seed"]
                    else "not_used_for_cast"
                ),
                "true_solar_time_applied": False,
            },
        )
    )
    interpretation = build_meihua_interpretation(
        cast,
        analysis_mode=analysis_mode,
        weather_context=weather_context,
    )
    if analysis_mode == "weather":
        interpretation["casting_readings"] = []
        interpretation["casting_comparison"] = {}
    else:
        interpretation.update(
            build_general_casting_readings(cast, season_month_branch_zh)
        )

    if cast["seed"].get("count_boundary_status") == "convention_changes_result":
        interpretation["status"] = "conditional_on_declared_convention"
    if cast["seed"].get("text_tone_basis") is not None:
        interpretation["status"] = "conditional_on_reported_tone_categories"
    if cast["seed"].get("observation_basis") is not None:
        interpretation["status"] = "conditional_on_reported_observation"

    day_qi_for_core = (
        {
            **normalized_day_qi,
            "day_branch": _BRANCH_ZH_BY_SLUG[str(normalized_day_qi["day_branch"])],
        }
        if normalized_day_qi is not None
        else None
    )
    normalized_response = _apply_meihua_overlays(
        cast,
        interpretation,
        options,
        normalized_observation=normalized_observation,
        day_qi_context=(
            reported_day_qi_context(day_qi_for_core)
            if day_qi_for_core is not None
            else None
        ),
        declared_day_qi_path="analysis_context.day_qi_context.day_branch",
    )

    return {
        **cast,
        "analysis_type": "梅花显式起卦",
        "analysis_context": {
            **_optional_context_fields(
                response_context=response_context,
                normalized_response=normalized_response,
                observation_context=observation_context,
                normalized_observation=normalized_observation,
                observer_activity=observer_activity,
                day_qi_context=day_qi_context,
                normalized_day_qi=normalized_day_qi,
            ),
            "casting": validated_casting,
            **(
                {"season_month_branch": season_month_branch}
                if season_month_branch is not None
                else {}
            ),
            "analysis_mode": analysis_mode,
            **(
                {"weather_context": weather_context}
                if weather_context is not None
                else {}
            ),
        },
        "interpretation": interpretation,
    }


def _civil_day_qi_context(
    moment: datetime, *, bazi_day_ganzhi: str
) -> dict[str, object]:
    """Build civil midnight vs. 23:00 zi-hour day-ganzhi candidates for Meihua."""
    civil = moment.date()
    selected = get_day_ganzhi(civil.year, civil.month, civil.day)
    zi_date = civil + timedelta(days=int(moment.hour == 23))
    zi = get_day_ganzhi(zi_date.year, zi_date.month, zi_date.day)
    candidates = [
        {
            "id": "local_midnight",
            "date": civil.isoformat(),
            "ganzhi": selected,
            "day_branch": selected[1],
        }
    ]
    if moment.hour == 23:
        candidates.append(
            {
                "id": "zi_start",
                "date": zi_date.isoformat(),
                "ganzhi": zi,
                "day_branch": zi[1],
            }
        )
    return {
        "selected_candidate_id": "local_midnight",
        "candidates": candidates,
        "bazi_day_ganzhi": bazi_day_ganzhi,
    }


def calculate_meihua_analysis(
    *,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int,
    analysis_minute: int | None = None,
    analysis_second: int | None = None,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_longitude: float | None = None,
    use_true_solar_time: bool = False,
    analysis_mode: str = "body_use",
    weather_context: dict[str, JsonValue] | None = None,
    external_observations: list[dict[str, JsonValue]] | None = None,
    observer_activity: str | None = None,
    observation_context: dict[str, JsonValue] | None = None,
    response_context: dict[str, JsonValue] | None = None,
) -> dict[str, JsonValue]:
    """梅花时卦分析工具 - 按指定时刻生成本卦、变卦、互卦、错卦、综卦与体用关系。"""
    options = _validate_interpretation_options(
        analysis_mode=analysis_mode,
        weather_context=weather_context,
        response_context=response_context,
        observation_context=observation_context,
        observer_activity=observer_activity,
        external_observations=external_observations,
    )
    if analysis_timezone is None and analysis_longitude is not None:
        return {
            **ParameterError(
                "提供了 analysis_longitude 时必须同时提供 analysis_timezone（或 analysis_place），"
                "不能按默认 Asia/Shanghai 推算真太阳时。",
                [
                    {
                        "path": "analysis_timezone",
                        "code": "timezone_required_with_longitude",
                    }
                ],
                status_code=400,
            ).as_result(),
            "status_code": 400,
        }
    timezone_name = analysis_timezone or DEFAULT_BIRTH_TIMEZONE
    if (
        err := _validate_civil_part(
            analysis_minute,
            field="analysis_minute",
            message="analysis_minute须为已确认的0至59整数分钟；未知时省略。",
            code="invalid_civil_minute",
        )
    ) is not None:
        return err
    if (
        err := _validate_civil_part(
            analysis_second,
            field="analysis_second",
            message="analysis_second须为已确认的0至59整秒；未知时省略，不支持闰秒标签60。",
            code="invalid_civil_second",
        )
    ) is not None:
        return err

    analysis_datetime = datetime(
        analysis_year,
        analysis_month,
        analysis_day,
        analysis_hour,
        0 if analysis_minute is None else analysis_minute,
        0 if analysis_second is None else analysis_second,
    )
    try:
        analysis_datetime, clock_resolution = resolve_meihua_clock(
            analysis_datetime,
            timezone_name,
            analysis_utc_offset,
            seconds_supplied=analysis_second is not None,
            minute_supplied=analysis_minute is not None,
            component_provenance="direct_service_optional_components",
        )
    except MeihuaUnspecifiedClockError as error:
        return ParameterError(
            str(error),
            [{"path": "analysis_timezone", "code": "unresolved_timezone_offset"}],
        ).as_result()
    except ParameterError as error:
        return {**error.as_result(), "status_code": 422}

    cast_datetime, solar_meta = resolve_meihua_cast_datetime(
        analysis_datetime,
        timezone_name=timezone_name,
        longitude=analysis_longitude,
        use_true_solar_time=use_true_solar_time,
    )
    if (
        not LUNAR_SUPPORTED_SOLAR_START
        <= cast_datetime.date()
        <= LUNAR_SUPPORTED_SOLAR_END
    ):
        return {
            "error": (
                f"起卦日期超出农历支持区间{LUNAR_SUPPORTED_SOLAR_START.isoformat()}"
                f"至{LUNAR_SUPPORTED_SOLAR_END.isoformat()}。"
            ),
            "error_code": "validation_error",
            "status_code": 422,
            "retryable": False,
            "issues": [{"path": "analysis_date", "code": "unsupported_calendar_date"}],
        }
    cast_label = NominalClockLabel.from_local_datetime(cast_datetime)
    pillars = BaZiCalendar.get_four_pillars(
        cast_label,
        timezone_name=timezone_name,
        civil_datetime=analysis_datetime,
    )
    calendar_context = build_calendar_context(
        cast_label,
        timezone_name=timezone_name,
        pillars=pillars,
        civil_datetime=analysis_datetime,
    )
    lunar_calendar = calendar_context.get("lunar_calendar") or {}
    raw_meihua = lunar_calendar.get("meihua")
    meihua = deepcopy(raw_meihua) if raw_meihua else None

    if not meihua:
        return {
            "error": "当前环境缺少农历上下文，无法生成梅花时卦。",
            "analysis_type": "梅花时卦分析",
            "error_code": "dependency_missing",
            "status_code": 503,
            "retryable": False,
        }

    meihua.update(
        {
            "ruleset_id": "meihua_lunar_time_v1",
            "year_boundary": "lunar_new_year",
            "leap_month_rule": "use_lunar_month_number_without_increment",
            "mutual_rule": "qian_kun_use_changed_hexagram_otherwise_base",
        }
    )
    for key in (
        "base_hexagram",
        "changed_hexagram",
    ):
        meihua[key]["classical"] = classical_hexagram(meihua[key]["binary_code"])
    meihua.update(
        build_meihua_evidence(
            meihua,
            lunar_year=lunar_calendar["year"],
            is_leap_month=lunar_calendar["is_leap_month"],
            timezone_name=timezone_name,
            month_branch=calendar_context["bazi_month_boundary"]["branch"],
        )
    )
    meihua["calendar_policy"]["true_solar_time_applied"] = solar_meta[
        "true_solar_time_applied"
    ]
    meihua["calendar_policy"]["civil_clock_resolution"] = clock_resolution
    label_precision = calendar_label_precision(cast_datetime.date())
    meihua["calendar_policy"]["label_precision"] = label_precision
    solar_reference = solar_term_date_reference(calendar_context)
    meihua["calendar_policy"]["solar_term_date_reference"] = solar_reference
    calendar_context["lunar_calendar"] = {**lunar_calendar, "meihua": meihua}
    interpretation = build_meihua_interpretation(
        meihua,
        analysis_mode=analysis_mode,
        weather_context=weather_context,
    )

    normalized_observation = (
        options.observation_context.model_dump(mode="json")
        if options.observation_context is not None
        else None
    )
    normalized_response = _apply_meihua_overlays(
        meihua,
        interpretation,
        options,
        normalized_observation=normalized_observation,
        day_qi_context=(
            _civil_day_qi_context(
                cast_datetime, bazi_day_ganzhi=str(lunar_calendar["day_ganzhi"])
            )
            if analysis_mode != "weather"
            else None
        ),
    )
    reference_notice = solar_reference_notice(solar_reference)
    if reference_notice is not None:
        interpretation["solar_term_date_reference_notice"] = reference_notice

    return {
        **meihua,
        "analysis_type": "梅花时卦分析",
        "analysis_context": {
            **_optional_context_fields(
                response_context=response_context,
                normalized_response=normalized_response,
                observation_context=observation_context,
                normalized_observation=normalized_observation,
                observer_activity=observer_activity,
            ),
            "analysis_datetime": calendar_context["solar_datetime"],
            "timezone": timezone_name,
            "civil_utc_offset": clock_resolution["resolved_utc_offset"],
            "civil_instant_utc": clock_resolution["instant_utc"],
            "analysis_mode": analysis_mode,
            **(
                {"weather_context": weather_context}
                if weather_context is not None
                else {}
            ),
            "lunar_display": lunar_calendar.get("display"),
            "current_jieqi": calendar_context["current_solar_term"]["name"],
            "next_jieqi": calendar_context["next_solar_term"]["name"],
        },
        "four_pillars": create_pillar_dict(pillars),
        "calendar_context": calendar_context,
        "interpretation": interpretation,
    }


def calculate_meihua_unified(
    *,
    mode: str = "time",
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    analysis_second: int | None = None,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_longitude: float | None = None,
    use_true_solar_time: bool = False,
    casting: dict[str, JsonValue] | None = None,
    season_month_branch: str | None = None,
    day_qi_context: dict[str, JsonValue] | None = None,
    analysis_mode: str = "body_use",
    weather_context: dict[str, JsonValue] | None = None,
    external_observations: list[dict[str, JsonValue]] | None = None,
    observer_activity: str | None = None,
    observation_context: dict[str, JsonValue] | None = None,
    response_context: dict[str, JsonValue] | None = None,
) -> dict[str, JsonValue]:
    """Dispatch unified meihua calls across time and explicit casting modes."""
    if mode == "explicit":
        assert casting is not None
        return calculate_meihua_cast(
            casting=casting,
            season_month_branch=season_month_branch,
            analysis_mode=analysis_mode,
            weather_context=weather_context,
            external_observations=external_observations,
            observer_activity=observer_activity,
            observation_context=observation_context,
            day_qi_context=day_qi_context,
            response_context=response_context,
        )
    assert analysis_year is not None and analysis_month is not None
    assert analysis_day is not None and analysis_hour is not None
    return calculate_meihua_analysis(
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
        analysis_second=analysis_second,
        analysis_timezone=analysis_timezone,
        analysis_utc_offset=analysis_utc_offset,
        analysis_longitude=analysis_longitude,
        use_true_solar_time=use_true_solar_time,
        analysis_mode=analysis_mode,
        weather_context=weather_context,
        external_observations=external_observations,
        observer_activity=observer_activity,
        observation_context=observation_context,
        response_context=response_context,
    )
