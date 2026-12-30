"""SanShi (Liuren, Qimen, Taiyi) and Jinkou calculation services."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any, Literal

from dateutil.tz import resolve_imaginary

from fatebridge.core.almanac import get_bazi_year, get_lunar_context, localize_datetime
from fatebridge.core.metaphysics.common import MetaphysicsSeed
from fatebridge.core.metaphysics.jinkou import (
    build_jinkou_board,
    build_jinkou_year_fate,
    build_natal_course,
    confirmed_natal_branch,
)
from fatebridge.core.metaphysics.liuren import (
    ShehaiMethod,
    add_year_fate_membership,
    apply_year_fate_emptiness,
    apply_year_fate_god_yin,
    build_liuren_board,
    build_liuren_runyear,
    build_liuren_runyear_timeline,
    build_year_fate,
)
from fatebridge.core.metaphysics.ren_calendar import (
    MonthGeneralMode,
    derive_birth_year_fate_from_date,
    require_ren_calendar,
    resolve_runyear_birth_clock,
    resolve_runyear_birth_zone,
)
from fatebridge.core.metaphysics.ren_diurnal import DiurnalMode
from fatebridge.core.metaphysics.ren_gods import DEFAULT_GUIREN_PROFILE, GuirenProfile
from fatebridge.core.metaphysics.sanshi import build_sanshiunited_result
from fatebridge.core.metaphysics.seed import (
    _analysis_context_payload,
    build_analysis_seed,
)
from fatebridge.core.metaphysics.taiyi import (
    DEFAULT_TABLE_POLICY,
    TaiyiShijiProfile,
    TaiyiTablePolicy,
    build_taiyi_board,
    civil_clock_resolution,
)
from fatebridge.core.qimen import build_qimen_with_options
from fatebridge.core.qimen.patterns import qimen_civil_clock_resolution
from fatebridge.core.requests.base import BRANCH_TO_ZH, EarthlyBranch
from fatebridge.services.birth_context import build_unknown_hour_coverage
from fatebridge.utils.birth_input import PersonInfo, canonical_gender
from fatebridge.utils.civil_time import utc_ordering_key
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.formatting import create_pillar_dict
from fatebridge.utils.timezones import parse_timezone_name


def _sanshi_envelope(
    analysis_type: str, seed: MetaphysicsSeed, body: Mapping[str, object]
) -> dict[str, object]:
    return {
        "analysis_type": analysis_type,
        "analysis_context": _analysis_context_payload(seed),
        "four_pillars": create_pillar_dict(seed.pillars),
        "calendar_context": seed.calendar_context,
        **body,
    }


def _build_liuren_board_for_seed(
    seed: MetaphysicsSeed,
    *,
    gender: str,
    is_diurnal: bool | None,
    diurnal_mode: DiurnalMode,
    month_general_mode: MonthGeneralMode,
    shehai_method: ShehaiMethod,
    harm_include_terminal: bool,
    guiren_profile: GuirenProfile,
    analysis_latitude: float | None,
    analysis_utc_offset: str | None,
) -> dict[str, Any]:
    seed.calendar_context["ren_calendar_policy"] = require_ren_calendar(
        seed,
        month_general_mode=month_general_mode,
        analysis_utc_offset=analysis_utc_offset,
    )
    liuren = build_liuren_board(
        seed,
        gender=gender,
        is_diurnal_override=is_diurnal,
        guiren_profile=guiren_profile,
        shehai_method=shehai_method,
        harm_include_terminal=harm_include_terminal,
        diurnal_mode=diurnal_mode,
        month_general_mode=month_general_mode,
        latitude=analysis_latitude,
    )
    liuren["engine"] = "fatebridge-offline"
    return liuren


def _require_zh_branch(value: EarthlyBranch | None, field: str) -> str | None:
    if value is None:
        return None
    if value not in BRANCH_TO_ZH:
        raise ParameterError(
            f"{field} 须为英文地支枚举 (zi..hai)，收到: {value!r}",
            [
                {
                    "path": field,
                    "code": "enum",
                    "constraints": {"allowed": list(BRANCH_TO_ZH)},
                }
            ],
        )
    return BRANCH_TO_ZH[value]


def _effective_runyear_birth_year(
    moment: datetime,
    birth_zone: str,
    year_boundary_policy: Literal["lunar_new_year", "lichun"],
) -> int:
    if year_boundary_policy == "lichun":
        return get_bazi_year(moment, birth_zone)
    birth_lunar = get_lunar_context(moment, timezone_name=birth_zone)
    if birth_lunar is None:
        raise ParameterError(
            "行年需要出生日期的农历年",
            [{"path": "birth_year", "code": "out_of_supported_range"}],
        )
    birth_lunar_year = birth_lunar.get("year")
    if not isinstance(birth_lunar_year, int) or isinstance(birth_lunar_year, bool):
        raise ParameterError(
            "行年需要有效的农历年",
            [{"path": "birth_year", "code": "out_of_supported_range"}],
        )
    return birth_lunar_year


def _validate_runyear_chronology(
    analysis_civil: datetime,
    birth_moment: datetime,
    birth_date_obj: date,
    birth_zone: str,
    *,
    unknown_hour: bool,
) -> None:
    too_early = (
        localize_datetime(analysis_civil, birth_zone).date() < birth_date_obj
        if unknown_hour
        else utc_ordering_key(analysis_civil) < utc_ordering_key(birth_moment)
    )
    if too_early:
        raise ParameterError(
            "行年分析日期不能早于出生日期",
            [{"path": "analysis_year", "code": "chronology_error"}],
        )


def _resolve_runyear_payload(
    *,
    person: PersonInfo,
    seed: MetaphysicsSeed,
    liuren: dict[str, Any],
    birth_date_obj: date,
    birth_moment: datetime,
    birth_zone: str,
    birth_clock: dict[str, object],
    target_year: int,
    unknown_hour: bool,
    year_boundary_policy: Literal["lunar_new_year", "lichun"],
    window_start: str | None,
    window_end: str | None,
) -> tuple[dict[str, object], list[dict[str, object]] | None]:
    gender = person.gender or "unknown"
    day_ganzhi = "".join(seed.pillars["day"])

    def _build_single_runyear(effective_year: int) -> dict[str, object]:
        entry = build_liuren_runyear(
            seed,
            gender=gender,
            birth_year=person.birth_year,
            birth_lunar_year=effective_year,
            age_reference_timezone=birth_zone,
            birth_year_boundary=year_boundary_policy,
        )
        entry["engine"] = "fatebridge-offline"
        entry["birth_civil_clock"] = birth_clock
        entry["year_fate"] = build_year_fate(
            liuren,
            day_ganzhi=day_ganzhi,
            birth_lunar_year=effective_year,
            runyear_ganzhi=entry["ganzhi"],
            runyear_reason=entry.get("reason"),
        )
        entry["annual_timeline"] = build_liuren_runyear_timeline(
            liuren,
            gender=gender,
            birth_lunar_year=effective_year,
            day_ganzhi=day_ganzhi,
            window_start=window_start,
            window_end=window_end,
            birth_year_boundary=year_boundary_policy,
            age_reference_timezone=birth_zone,
        )
        return entry

    if not unknown_hour:
        birth_eff = _effective_runyear_birth_year(
            birth_moment, birth_zone, year_boundary_policy
        )
        if birth_eff > target_year:
            raise ParameterError(
                "行年分析日期不能早于出生日期",
                [{"path": "analysis_year", "code": "chronology_error"}],
            )
        return _build_single_runyear(birth_eff), None

    birth_tzinfo = parse_timezone_name(birth_zone)
    y, m, d = birth_date_obj.year, birth_date_obj.month, birth_date_obj.day
    day_start = resolve_imaginary(
        datetime(y, m, d, 0, 0, 0).replace(tzinfo=birth_tzinfo)
    )
    day_end = resolve_imaginary(
        datetime(y, m, d, 23, 59, 59).replace(tzinfo=birth_tzinfo, fold=1)
    )
    eff_start = _effective_runyear_birth_year(
        day_start, birth_zone, year_boundary_policy
    )
    eff_end = _effective_runyear_birth_year(day_end, birth_zone, year_boundary_policy)
    valid_cands = [
        yr for yr in dict.fromkeys((eff_start, eff_end)) if yr <= target_year
    ]
    if not valid_cands:
        raise ParameterError(
            "行年分析日期不能早于出生日期",
            [{"path": "analysis_year", "code": "chronology_error"}],
        )
    if len(valid_cands) == 1:
        return _build_single_runyear(valid_cands[0]), None

    boundary_candidates: list[dict[str, object]] = []
    for clock_window, eff_yr in (("00:00:00", eff_start), ("23:59:59", eff_end)):
        cand = _build_single_runyear(eff_yr)
        boundary_candidates.append(
            {
                "birth_clock_sample": clock_window,
                "birth_lunar_year": eff_yr,
                "age": cand["age"],
                "ganzhi": cand["ganzhi"],
                "status": cand["status"],
                "year_fate": cand["year_fate"],
                "annual_timeline": cand["annual_timeline"],
            }
        )
    return (
        {
            "status": "boundary_ambiguous",
            "reason": "出生公历日跨越岁首/立春交节边界且出生时辰未知，存在两个可能出生年与行年，不单选正午时辰作单一结论。",
            "ganzhi": None,
            "age": None,
            "gender": canonical_gender(gender),
            "age_basis": (
                "立春年差加一；立春交节换岁"
                if year_boundary_policy == "lichun"
                else "农历年差加一；正月初一换岁"
            ),
            "rule_id": "liuren.runyear_bingyin_renshen",
            "source_section": "大六壬探原·年命",
            "engine": "fatebridge-offline",
            "birth_lunar_year": None,
            "birth_civil_clock": birth_clock,
            "birth_year_candidates": boundary_candidates,
        },
        boundary_candidates,
    )


def _apply_runyear_year_fate(
    liuren: dict[str, Any], runyear: Mapping[str, object]
) -> None:
    year_fate = runyear.get("year_fate")
    if not isinstance(year_fate, dict):
        return
    add_year_fate_membership(liuren, year_fate)
    natal_node = year_fate.get("natal")
    annual_node = year_fate.get("annual")
    natal_branch = (
        natal_node.get("earth_branch") if isinstance(natal_node, dict) else None
    )
    annual_branch = (
        annual_node.get("earth_branch") if isinstance(annual_node, dict) else None
    )
    if isinstance(natal_branch, str) or isinstance(annual_branch, str):
        apply_year_fate_emptiness(
            liuren["emptiness_evidence"],
            natal=natal_branch if isinstance(natal_branch, str) else None,
            annual=annual_branch if isinstance(annual_branch, str) else None,
        )


def calculate_liuren_gods(
    *,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_longitude: float | None = None,
    analysis_latitude: float | None = None,
    gender: str = "unknown",
    use_true_solar_time: bool = True,
    true_solar_explicit: bool = True,
    is_diurnal: bool | None = None,
    diurnal_mode: DiurnalMode = "clock",
    month_general_mode: MonthGeneralMode = "solar_term",
    shehai_method: ShehaiMethod = "depth_first",
    harm_include_terminal: bool = False,
    guiren_profile: GuirenProfile = DEFAULT_GUIREN_PROFILE,
    birth_date: str | None = None,
    year_boundary_policy: Literal["lunar_new_year", "lichun"] = "lunar_new_year",
) -> dict[str, object]:
    seed = build_analysis_seed(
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
        true_solar_explicit=true_solar_explicit,
    )
    derivation = (
        derive_birth_year_fate_from_date(
            birth_date,
            seed.input_datetime.date(),
            analysis_datetime=seed.input_datetime,
            boundary=year_boundary_policy,
            timezone_name=seed.timezone,
        )
        if birth_date is not None
        else None
    )
    liuren = _build_liuren_board_for_seed(
        seed,
        gender=gender,
        is_diurnal=is_diurnal,
        diurnal_mode=diurnal_mode,
        month_general_mode=month_general_mode,
        shehai_method=shehai_method,
        harm_include_terminal=harm_include_terminal,
        guiren_profile=guiren_profile,
        analysis_latitude=analysis_latitude,
        analysis_utc_offset=analysis_utc_offset,
    )
    if derivation is not None:
        liuren["birth_year_derivation"] = derivation
    natal_branch = derivation["natal_branch"] if derivation is not None else None
    if natal_branch is not None:
        apply_year_fate_emptiness(
            liuren["emptiness_evidence"],
            natal=natal_branch,
            annual=None,
        )
        natal_upper = next(
            row["sky_branch"]
            for row in liuren["twelve_board"]
            if row["earth_branch"] == natal_branch
        )
        apply_year_fate_god_yin(
            liuren,
            natal_upper=natal_upper,
            annual_upper=None,
        )
    return _sanshi_envelope("大六壬起课", seed, liuren)


def calculate_liuren_runyear(
    person: PersonInfo,
    *,
    birth_utc_offset: str | None = None,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_longitude: float | None = None,
    analysis_latitude: float | None = None,
    use_true_solar_time: bool = True,
    true_solar_explicit: bool = True,
    is_diurnal: bool | None = None,
    diurnal_mode: DiurnalMode = "clock",
    month_general_mode: MonthGeneralMode = "solar_term",
    shehai_method: ShehaiMethod = "depth_first",
    harm_include_terminal: bool = False,
    guiren_profile: GuirenProfile = DEFAULT_GUIREN_PROFILE,
    year_boundary_policy: Literal["lunar_new_year", "lichun"] = "lunar_new_year",
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, object]:
    seed = build_analysis_seed(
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
        true_solar_explicit=true_solar_explicit,
    )
    birth_zone, birth_zone_source = resolve_runyear_birth_zone(
        person.birth_timezone, person.birth_place, person.birth_longitude
    )
    unknown_hour = bool(getattr(person, "birth_time_unknown", False))
    birth_date_obj = date(person.birth_year, person.birth_month, person.birth_day)
    birth_moment, birth_clock = resolve_runyear_birth_clock(
        datetime(
            person.birth_year,
            person.birth_month,
            person.birth_day,
            (
                12
                if unknown_hour
                else (person.birth_hour if person.birth_hour is not None else 0)
            ),
            0 if unknown_hour else person.birth_minute,
            0 if unknown_hour else (person.birth_second or 0),
        ),
        birth_zone,
        birth_utc_offset,
        recorded_offset=person.birth_utc_offset,
    )
    birth_clock.update(birth_zone_source)
    analysis_civil = localize_datetime(seed.input_datetime, seed.timezone)
    _validate_runyear_chronology(
        analysis_civil,
        birth_moment,
        birth_date_obj,
        birth_zone,
        unknown_hour=unknown_hour,
    )
    liuren = _build_liuren_board_for_seed(
        seed,
        gender=person.gender or "unknown",
        is_diurnal=is_diurnal,
        diurnal_mode=diurnal_mode,
        month_general_mode=month_general_mode,
        shehai_method=shehai_method,
        harm_include_terminal=harm_include_terminal,
        guiren_profile=guiren_profile,
        analysis_latitude=analysis_latitude,
        analysis_utc_offset=analysis_utc_offset,
    )
    target_year = _effective_runyear_birth_year(
        localize_datetime(analysis_civil, birth_zone),
        birth_zone,
        year_boundary_policy,
    )
    runyear, boundary_candidates = _resolve_runyear_payload(
        person=person,
        seed=seed,
        liuren=liuren,
        birth_date_obj=birth_date_obj,
        birth_moment=birth_moment,
        birth_zone=birth_zone,
        birth_clock=birth_clock,
        target_year=target_year,
        unknown_hour=unknown_hour,
        year_boundary_policy=year_boundary_policy,
        window_start=window_start,
        window_end=window_end,
    )
    if boundary_candidates is None:
        _apply_runyear_year_fate(liuren, runyear)

    payload = _sanshi_envelope(
        "大六壬行年",
        seed,
        {
            "status": "partial" if unknown_hour else "complete",
            "runyear": runyear,
            "liuren": liuren,
        },
    )
    if unknown_hour:
        coverage = build_unknown_hour_coverage(
            birth_moment.date(),
            birth_zone,
            mode="date_only_hour_unknown",
            omitted_components=["birth_hour"],
        )
        unavailable_fields = ["birth_hour"]
        if boundary_candidates:
            sensitive = list(coverage.get("boundary_sensitive_pillars") or [])
            if "year" not in sensitive:
                sensitive.append("year")
            coverage["boundary_sensitive_pillars"] = sensitive
            unavailable_fields.append("runyear.year_fate")
        payload["unavailable_fields"] = unavailable_fields
        payload["coverage"] = coverage
    return payload


def calculate_qimen_analysis(
    *,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_longitude: float | None = None,
    analysis_latitude: float | None = None,
    use_true_solar_time: bool = True,
    true_solar_explicit: bool = True,
    qimen_options: dict[str, Any] | None = None,
) -> dict[str, object]:
    _ = analysis_latitude
    seed = build_analysis_seed(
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
        true_solar_explicit=true_solar_explicit,
    )
    qimen = build_qimen_with_options(seed, qimen_options)
    qimen["engine"] = "fatebridge-offline"
    if analysis_utc_offset is not None:
        qimen["calendar_policy"]["civil_clock_resolution"] = (
            qimen_civil_clock_resolution(seed, analysis_utc_offset)
        )
    return _sanshi_envelope("奇门遁甲", seed, qimen)


def calculate_taiyi_analysis(
    *,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_longitude: float | None = None,
    analysis_latitude: float | None = None,
    gender: str = "unknown",
    calculation_mode: str = "year",
    hour_profile: str | None = None,
    month_profile: str | None = None,
    year_profile: str | None = None,
    shiji_profile: TaiyiShijiProfile | None = None,
    table_policy: TaiyiTablePolicy = DEFAULT_TABLE_POLICY,
    use_true_solar_time: bool = False,
    true_solar_explicit: bool = True,
) -> dict[str, object]:
    _ = analysis_latitude
    seed = build_analysis_seed(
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
        true_solar_explicit=true_solar_explicit,
    )
    taiyi = build_taiyi_board(
        seed,
        gender=gender,
        calculation_mode=calculation_mode,
        hour_profile=hour_profile,
        month_profile=month_profile,
        year_profile=year_profile,
        day_profile="key_day_winter_jiazi_v1" if calculation_mode == "day" else None,
        shiji_profile=shiji_profile,
        table_policy=table_policy,
    )
    if analysis_utc_offset is not None:
        resolution = civil_clock_resolution(seed, analysis_utc_offset)
        taiyi["calendar_rules"]["civil_clock_resolution"] = resolution
        taiyi["calendar_summary"]["civil_clock_resolution"] = dict(resolution)
    taiyi["engine"] = "fatebridge-offline"
    return _sanshi_envelope("太乙神数", seed, taiyi)


def calculate_jinkou_analysis(
    *,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_longitude: float | None = None,
    analysis_latitude: float | None = None,
    gender: str = "unknown",
    di_fen: EarthlyBranch | None = None,
    natal_branch: EarthlyBranch | None = None,
    birth_year_ganzhi: str | None = None,
    year_fate_age: int | None = None,
    use_true_solar_time: bool = True,
    true_solar_explicit: bool = True,
    is_diurnal: bool | None = None,
    diurnal_mode: DiurnalMode = "clock",
    month_general_mode: MonthGeneralMode = "solar_term",
    birth_date: str | None = None,
    year_boundary_policy: Literal["lunar_new_year", "lichun"] = "lunar_new_year",
) -> dict[str, object]:
    di_fen_zh = _require_zh_branch(di_fen, "di_fen")
    natal_branch_zh = _require_zh_branch(natal_branch, "natal_branch")
    explicit_birth_year_ganzhi = birth_year_ganzhi
    explicit_year_fate_age = year_fate_age
    seed = build_analysis_seed(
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
        true_solar_explicit=true_solar_explicit,
    )
    derivation = (
        derive_birth_year_fate_from_date(
            birth_date,
            seed.input_datetime.date(),
            analysis_datetime=seed.input_datetime,
            boundary=year_boundary_policy,
            timezone_name=seed.timezone,
            birth_year_ganzhi=birth_year_ganzhi,
            natal_branch=natal_branch_zh,
            year_fate_age=year_fate_age,
        )
        if birth_date is not None
        else None
    )
    if derivation is not None:
        birth_year_ganzhi = derivation["birth_year_ganzhi"]
        year_fate_age = derivation["year_fate_age"]
    natal = confirmed_natal_branch(birth_year_ganzhi, natal_branch_zh, year_fate_age)
    natal_source = (
        "explicit_natal_branch"
        if natal_branch_zh is not None
        else (
            "explicit_birth_year_ganzhi"
            if explicit_birth_year_ganzhi is not None
            else ("derived_from_birth_date" if birth_year_ganzhi is not None else None)
        )
    )
    age_basis_value = (
        "derived_from_birth_date"
        if year_fate_age is not None and explicit_year_fate_age is None
        else "explicit_one_based_ordinal"
    )
    seed.calendar_context["ren_calendar_policy"] = require_ren_calendar(
        seed,
        month_general_mode=month_general_mode,
        analysis_utc_offset=analysis_utc_offset,
    )
    jinkou = build_jinkou_board(
        seed,
        None,
        gender=gender,
        di_fen=di_fen_zh,
        natal_branch=natal,
        natal_branch_source=natal_source,
        is_diurnal_override=is_diurnal,
        diurnal_mode=diurnal_mode,
        month_general_mode=month_general_mode,
        latitude=analysis_latitude,
    )
    jinkou["natal_course"] = build_natal_course(
        seed,
        None,
        birth_year_ganzhi=birth_year_ganzhi,
        natal_branch=natal_branch_zh,
        natal_branch_source=natal_source,
        gender=gender,
        is_diurnal=is_diurnal,
        diurnal_mode=diurnal_mode,
        month_general_mode=month_general_mode,
        latitude=analysis_latitude,
    )
    jinkou["year_fate"] = build_jinkou_year_fate(
        seed,
        None,
        birth_year_ganzhi=birth_year_ganzhi,
        age=year_fate_age,
        gender=gender,
        natal_branch=natal_branch_zh,
        natal_branch_source=natal_source,
        age_basis=age_basis_value,
        is_diurnal=is_diurnal,
        diurnal_mode=diurnal_mode,
        month_general_mode=month_general_mode,
        latitude=analysis_latitude,
    )
    if derivation is not None:
        jinkou["birth_year_derivation"] = derivation
    jinkou["engine"] = "fatebridge-offline"
    return _sanshi_envelope("金口诀", seed, jinkou)


def calculate_sanshiunited_analysis(
    *,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_latitude: float | str | None = None,
    analysis_longitude: float | str | None = None,
    qimen_options: dict[str, Any] | None = None,
    taiyi_options: dict[str, Any] | None = None,
    liuren_yue: EarthlyBranch | str | None = None,
    liuren_is_diurnal: bool | None = None,
    liuren_guiren_profile: GuirenProfile = DEFAULT_GUIREN_PROFILE,
    liuren_diurnal_mode: DiurnalMode = "clock",
    liuren_month_general_mode: MonthGeneralMode = "solar_term",
    liuren_shehai_method: ShehaiMethod = "depth_first",
    liuren_harm_include_terminal: bool = False,
    use_true_solar_time: bool = True,
    true_solar_explicit: bool = True,
    corner_lodging: Literal[
        "unassessed", "first_branch", "second_branch", "both"
    ] = "both",
) -> dict[str, object]:
    """三式合一本地聚合工具。"""
    return build_sanshiunited_result(
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
        analysis_second=analysis_second,
        analysis_timezone=analysis_timezone,
        analysis_utc_offset=analysis_utc_offset,
        analysis_latitude=analysis_latitude,
        analysis_longitude=analysis_longitude,
        qimen_options=qimen_options,
        taiyi_options=taiyi_options,
        liuren_yue=liuren_yue,
        liuren_is_diurnal=liuren_is_diurnal,
        liuren_guiren_profile=liuren_guiren_profile,
        liuren_diurnal_mode=liuren_diurnal_mode,
        liuren_month_general_mode=liuren_month_general_mode,
        liuren_shehai_method=liuren_shehai_method,
        liuren_harm_include_terminal=liuren_harm_include_terminal,
        use_true_solar_time=use_true_solar_time,
        true_solar_explicit=true_solar_explicit,
        corner_lodging=corner_lodging,
    )


def calculate_liuren_unified(
    *,
    mode: str = "chart",
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_longitude: float | None = None,
    analysis_latitude: float | None = None,
    name: str | None = None,
    gender: str = "unknown",
    birth_year: int | None = None,
    birth_month: int | None = None,
    birth_day: int | None = None,
    birth_hour: int | None = None,
    birth_time_unknown: bool = False,
    birth_minute: int | None = None,
    birth_second: int | None = None,
    birth_place: str | None = None,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    birth_longitude: float | None = None,
    use_true_solar_time: bool = True,
    true_solar_explicit: bool = True,
    is_diurnal: bool | None = None,
    diurnal_mode: DiurnalMode = "clock",
    month_general_mode: MonthGeneralMode = "solar_term",
    shehai_method: ShehaiMethod = "depth_first",
    harm_include_terminal: bool = False,
    guiren_profile: GuirenProfile = DEFAULT_GUIREN_PROFILE,
    year_boundary_policy: Literal["lunar_new_year", "lichun"] = "lunar_new_year",
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, object]:
    """Dispatch unified liuren calls across chart and yearly_timing modes."""
    if mode == "yearly_timing":
        assert (
            birth_year is not None and birth_month is not None and birth_day is not None
        )
        person_payload: dict[str, object] = {
            "name": name or "未提供",
            "birth_year": birth_year,
            "birth_month": birth_month,
            "birth_day": birth_day,
            "birth_hour": None if birth_time_unknown else birth_hour,
            "birth_time_unknown": birth_time_unknown,
            "gender": gender or "unknown",
            "birth_place": birth_place or "未提供",
            "birth_timezone": birth_timezone,
            "birth_utc_offset": birth_utc_offset,
            "birth_longitude": birth_longitude,
            "use_true_solar_time": use_true_solar_time,
            "true_solar_explicit": true_solar_explicit,
        }
        if not birth_time_unknown:
            person_payload["birth_minute"] = 0 if birth_minute is None else birth_minute
            if birth_second is not None:
                person_payload["birth_second"] = birth_second
        person = PersonInfo.model_validate(person_payload)
        return calculate_liuren_runyear(
            person,
            birth_utc_offset=birth_utc_offset,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            analysis_hour=analysis_hour,
            analysis_minute=analysis_minute,
            analysis_second=analysis_second,
            analysis_timezone=analysis_timezone,
            analysis_utc_offset=analysis_utc_offset,
            analysis_longitude=analysis_longitude,
            analysis_latitude=analysis_latitude,
            use_true_solar_time=use_true_solar_time,
            true_solar_explicit=true_solar_explicit,
            is_diurnal=is_diurnal,
            diurnal_mode=diurnal_mode,
            month_general_mode=month_general_mode,
            shehai_method=shehai_method,
            harm_include_terminal=harm_include_terminal,
            guiren_profile=guiren_profile,
            year_boundary_policy=year_boundary_policy,
            window_start=window_start,
            window_end=window_end,
        )
    birth_date_str = (
        f"{birth_year:04d}-{birth_month:02d}-{birth_day:02d}"
        if (
            birth_year is not None and birth_month is not None and birth_day is not None
        )
        else None
    )
    return calculate_liuren_gods(
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
        analysis_second=analysis_second,
        analysis_timezone=analysis_timezone,
        analysis_utc_offset=analysis_utc_offset,
        analysis_longitude=analysis_longitude,
        analysis_latitude=analysis_latitude,
        gender=gender or "unknown",
        use_true_solar_time=use_true_solar_time,
        true_solar_explicit=true_solar_explicit,
        is_diurnal=is_diurnal,
        diurnal_mode=diurnal_mode,
        month_general_mode=month_general_mode,
        shehai_method=shehai_method,
        harm_include_terminal=harm_include_terminal,
        guiren_profile=guiren_profile,
        birth_date=birth_date_str,
        year_boundary_policy=year_boundary_policy,
    )
