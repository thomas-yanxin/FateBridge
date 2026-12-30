"""Regressions for civil/solar clocks, timezone offsets and explicit dates."""

from datetime import datetime, timedelta

import pytest

from fatebridge.core.almanac import get_solar_terms_for_year, localize_datetime
from fatebridge.core.bazi.calendar import BaZiCalendar
from fatebridge.core.bazi.timing import TimingAnalysis
from fatebridge.core.metaphysics.seed import (
    assemble_metaphysics_seed,
    build_analysis_seed,
)
from fatebridge.core.metaphysics.seed import (
    build_local_metaphysics_seed as _build_metaphysics_seed,
)
from fatebridge.core.solar_time import (
    SOLAR_TIME_STRATEGY_APPARENT,
    normalize_birth_time,
)
from fatebridge.core.ziwei.calendar import birth_clock_receipt
from fatebridge.services.bazi import _resolve_analysis_date, calculate_bazi_birth
from fatebridge.services.bazi_timing import calculate_dayun_analysis
from fatebridge.services.birth_context import (
    build_birth_computation_context as _build_birth_computation_context,
)
from fatebridge.services.calendar_tools import calculate_nongli_time
from fatebridge.utils.birth_input import create_person_info
from fatebridge.utils.civil_time import NominalClockLabel
from fatebridge.utils.timezones import parse_timezone_name


def _person(moment: datetime, *, longitude: float = 116.4074):
    return create_person_info(
        moment.year,
        moment.month,
        moment.day,
        moment.hour,
        gender="male",
        birth_minute=moment.minute,
        birth_timezone="Asia/Shanghai",
        birth_longitude=longitude,
        use_true_solar_time=True,
    )


@pytest.mark.parametrize("term_name", ["立春", "惊蛰", "清明", "立夏", "小寒"])
@pytest.mark.parametrize("direction", [-1, 1])
def test_solar_adjustment_does_not_move_seasonal_boundary(
    term_name: str, direction
) -> None:
    term = next(
        term
        for term in get_solar_terms_for_year(2024, "Asia/Shanghai")
        if term.name == term_name
    )
    moment = (term.moment + timedelta(minutes=direction * 2)).replace(second=0)
    person = _person(moment, longitude=60 if direction > 0 else 180)
    context = _build_birth_computation_context(person)
    civil_pillars = BaZiCalendar.get_four_pillars(moment)
    corrected_pillars = BaZiCalendar.get_four_pillars(
        context.normalized_birth_time.corrected_datetime
    )
    assert context.birth_pillars["year"] == civil_pillars["year"]
    assert context.birth_pillars["month"] == civil_pillars["month"]
    assert context.birth_pillars["day"] == corrected_pillars["day"]
    assert context.birth_pillars["hour"] == corrected_pillars["hour"]
    seasonal_context = context.birth_calendar_context
    assert seasonal_context["solar_term_delta"]["days_since_current"] >= 0
    assert seasonal_context["solar_term_delta"]["days_until_next"] >= 0
    assert (
        seasonal_context["lunar_calendar"]["jieqi"]
        == seasonal_context["current_solar_term"]["name"]
    )


def test_beijing_lichun_birth_and_metaphysics_paths_keep_civil_year_month() -> None:
    moment = datetime(2024, 2, 4, 16, 30)
    person = _person(moment)
    norm = normalize_birth_time(
        person, solar_time_strategy=SOLAR_TIME_STRATEGY_APPARENT
    )
    person_seed = assemble_metaphysics_seed(
        civil=localize_datetime(norm.input_datetime, norm.timezone),
        clock=NominalClockLabel.from_local_datetime(norm.corrected_datetime),
        timezone_name=norm.timezone,
        input_offset_visible=norm.input_datetime.utcoffset() is not None,
        longitude=norm.longitude,
        applied_true_solar=norm.applied,
        total_correction_minutes=norm.total_correction_minutes,
        birth_time_normalization=birth_clock_receipt(person, norm),
    )
    seeds = [
        person_seed,
        build_analysis_seed(
            analysis_year=2024,
            analysis_month=2,
            analysis_day=4,
            analysis_hour=16,
            analysis_minute=30,
            analysis_timezone="Asia/Shanghai",
            analysis_longitude=116.4074,
            use_true_solar_time=True,
        ),
        _build_metaphysics_seed(
            date_text="2024-02-04",
            time_text="16:30",
            timezone_name="Asia/Shanghai",
            lat=39.9042,
            lon=116.4074,
            use_true_solar_time=True,
        ),
    ]
    for seed in seeds:
        assert seed.pillars["year"] == ("甲", "辰")
        assert seed.pillars["month"] == ("丙", "寅")
        assert seed.calendar_context["current_solar_term"]["name"] == "立春"
        assert seed.calendar_context["lunar_calendar"]["jieqi"] == "立春"

    result = calculate_bazi_birth(
        person, analysis_year=2025, analysis_month=1, analysis_day=1
    )
    assert result["four_pillars"]["year"]["stem"] == "甲"
    assert result["four_pillars"]["month"]["stem"] == "丙"
    assert result["calendar_context"]["current_solar_term"]["name"] == "立春"
    nongli = calculate_nongli_time(
        analysis_year=2024,
        analysis_month=2,
        analysis_day=4,
        analysis_hour=16,
        analysis_minute=30,
        analysis_timezone="Asia/Shanghai",
        analysis_longitude=116.4074,
        use_true_solar_time=True,
    )
    assert nongli["year_ganzhi"] == "甲辰"
    assert nongli["month_ganzhi"] == "丙寅"
    assert nongli["jieqi"] == "立春"


def test_solar_clock_crossing_midnight_preserves_existing_lunar_and_day_rules() -> None:
    person = _person(datetime(2024, 2, 10, 0, 10), longitude=60)
    context = _build_birth_computation_context(person)
    solar_clock = context.normalized_birth_time.corrected_datetime
    assert solar_clock.date() == datetime(2024, 2, 9).date()
    assert context.birth_calendar_context["lunar_calendar"]["display"] == "正月初一"
    assert (
        context.birth_pillars["day"]
        == BaZiCalendar.get_four_pillars(solar_clock)["day"]
    )


def test_dayun_boundaries_use_civil_instant_after_solar_correction() -> None:
    moment = datetime(2024, 2, 4, 16, 30)
    person = _person(moment)
    expected = TimingAnalysis.calculate_dayun_start_details(moment, "male")
    result = calculate_dayun_analysis(person, analysis_age=12)
    assert result["dayun"]["start_age_precise"] == expected["start_age_precise"]
    assert result["dayun"]["direction"] == "forward"


@pytest.mark.parametrize(
    "value, hours",
    [("5.5", 5.5), ("UTC+8", 8), ("+0530", 5.5), ("-05:30", -5.5)],
)
def test_normalization_and_calendar_share_offset_parser(value: str, hours) -> None:
    moment = datetime(2024, 2, 4, 16, 30)
    expected = timedelta(hours=hours)
    assert parse_timezone_name(value).utcoffset(moment) == expected
    assert localize_datetime(moment, value).utcoffset() == expected
    person = create_person_info(2024, 2, 4, 16, gender="male", birth_timezone=value)
    result = calculate_bazi_birth(
        person, analysis_year=2025, analysis_month=1, analysis_day=1
    )
    assert "error" not in result
    assert result["calendar_context"]["timezone"] == value


@pytest.mark.parametrize(
    "value",
    ["UTC+08:90", "+08:60", "UTC-8:-30", "UTC+24", "UTC+15:01", "1e3"],
)
def test_normalization_and_calendar_reject_malformed_offsets(value: str) -> None:
    with pytest.raises(ValueError, match="Invalid birth timezone"):
        parse_timezone_name(value)
    with pytest.raises(ValueError, match="Invalid birth timezone"):
        localize_datetime(datetime(2024, 2, 4), value)


def test_complete_invalid_analysis_date_is_rejected() -> None:
    with pytest.raises(ValueError, match="day is out of range"):
        _resolve_analysis_date(2025, 2, 31)
    with pytest.raises(ValueError, match="day is out of range"):
        calculate_bazi_birth(
            _person(datetime(1990, 4, 6, 9)),
            analysis_year=2025,
            analysis_month=2,
            analysis_day=31,
        )
    assert _resolve_analysis_date(2024, 2, 29) == datetime(2024, 2, 29)


def test_partial_analysis_date_rejects_explicit_invalid_day(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "fatebridge.services.bazi.current_local_datetime",
        lambda: datetime(2025, 1, 31),
    )
    with pytest.raises(ValueError, match="day is out of range"):
        _resolve_analysis_date(None, 2, 31)
    assert _resolve_analysis_date(None, 2, None) == datetime(2025, 2, 28)


def _civil_pillars(
    year: int, month: int, day: int, hour: int, minute: int
) -> dict[str, str]:
    from fatebridge.services.bazi import calculate_bazi_birth
    from fatebridge.utils.birth_input import create_person_info

    person = create_person_info(
        birth_year=year,
        birth_month=month,
        birth_day=day,
        birth_hour=hour,
        birth_minute=minute,
        name="边界",
        gender="male",
        birth_place="北京",
        birth_timezone="Asia/Shanghai",
        use_true_solar_time=False,
    )
    four = calculate_bazi_birth(person)["four_pillars"]
    return {key: value["stem"] + value["branch"] for key, value in four.items()}


def test_year_pillar_uses_true_lichun_instant_not_civil_date() -> None:
    """1972-02-04 23:00：立春(02-05 01:20)之前，年柱必须是「辛亥」而非「壬子」。"""
    pillars = _civil_pillars(1972, 2, 4, 23, 0)
    assert pillars["year"] == "辛亥"
    assert pillars["month"] == "辛丑"


def test_month_pillar_uses_true_xiaoshu_instant_not_civil_date() -> None:
    """1936-07-07 05:05：小暑(07-07 15:58)之前约 11 小时，月柱必须是午月「甲午」。"""
    pillars = _civil_pillars(1936, 7, 7, 5, 5)
    assert pillars["month"] == "甲午"
