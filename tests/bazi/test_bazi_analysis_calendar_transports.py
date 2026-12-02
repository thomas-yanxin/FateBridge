"""BaZi analysis dates and natal chart pillars remain independent on each surface."""

from datetime import datetime

import pytest

from fatebridge.core.almanac import localize_datetime
from fatebridge.core.bazi.calendar import BaZiCalendar
from fatebridge.core.bazi.timing import TimingAnalysis
from fatebridge.services.bazi import calculate_bazi_birth
from fatebridge.utils.birth_input import create_person_info
from tests.support.transports import SPECS, business

STAMP = "2025-02-04T04:37:49.123456Z"


@pytest.mark.parametrize(
    "analysis_day,as_of,expected_date,expected_solar_dt,expected_pillars,lunar_date",
    [
        (
            3,
            STAMP,
            "2024-02-03",
            "2024-02-03 00:00:00",
            ["癸卯", "乙丑", "丁酉"],
            (2023, 12, 24),
        ),
        (
            4,
            STAMP,
            "2024-02-04",
            "2024-02-04 00:00:00",
            ["癸卯", "乙丑", "戊戌"],
            (2023, 12, 25),
        ),
        (
            10,
            STAMP,
            "2024-02-10",
            "2024-02-10 00:00:00",
            ["甲辰", "丙寅", "甲辰"],
            (2024, 1, 1),
        ),
        (
            None,
            "2024-02-09T15:59:00Z",
            "2024-02-09",
            "2024-02-09 23:59:00",
            ["甲辰", "丙寅", "甲辰", "甲子"],
            (2023, 12, 30),
        ),
        (
            None,
            "2024-02-09T16:00:00Z",
            "2024-02-10",
            "2024-02-10 00:00:00",
            ["甲辰", "丙寅", "甲辰", "甲子"],
            (2024, 1, 1),
        ),
    ],
)
def test_natal_and_analysis_calendars_own_their_pillars_on_three_protocols(
    analysis_day,
    as_of,
    expected_date,
    expected_solar_dt,
    expected_pillars,
    lunar_date,
    surface_calls,
):
    birth = {
        "birth_year": 2000,
        "birth_month": 5,
        "birth_day": 1,
        "birth_hour": 9,
        "birth_minute": 0,
        "birth_place": "上海",
        "birth_timezone": "Asia/Shanghai",
        "use_true_solar_time": False,
        "gender": "male",
    }
    if analysis_day is not None:
        birth.update(analysis_year=2024, analysis_month=2, analysis_day=analysis_day)
    fields = [
        "four_pillars",
        "calendar_context.lunar_calendar",
        "analysis_date",
        "analysis_calendar",
        "timing_overview.liunian.pillar",
        "timing_overview.liuyue.pillar",
    ]
    controls = {
        "as_of": as_of,
        "fields": fields,
    }
    http, protocol, code, cli = surface_calls(
        SPECS["bazi_birth_chart"], birth, projection=controls
    )
    assert http.status_code == 200 and code == 0 and not protocol.is_error
    assert (
        business(http.json()) == business(protocol.structured_content) == business(cli)
    )
    natal = http.json()
    assert [p["stem"] + p["branch"] for p in natal["four_pillars"].values()] == [
        "庚辰",
        "庚辰",
        "己未",
        "己巳",
    ]
    keys = ("year_jieqi_ganzhi", "month_ganzhi", "day_ganzhi", "time_ganzhi")
    assert [natal["calendar_context"]["lunar_calendar"][k] for k in keys] == [
        "庚辰",
        "庚辰",
        "己未",
        "己巳",
    ]
    context = natal["analysis_calendar"]
    assert natal["analysis_date"] == expected_date
    assert context["solar_datetime"] == expected_solar_dt
    lunar = context["lunar_calendar"]
    if analysis_day is not None:
        assert "time_ganzhi" not in lunar
        assert [lunar[k] for k in keys[:3]] == expected_pillars
    else:
        assert [lunar[k] for k in keys] == expected_pillars
        shared = BaZiCalendar.get_four_pillars(
            datetime.fromisoformat(expected_solar_dt), timezone_name="Asia/Shanghai"
        )
        assert ["".join(p) for p in shared.values()] == expected_pillars
    assert natal["timing_overview"]["liunian"]["pillar"] == expected_pillars[0]
    assert natal["timing_overview"]["liuyue"]["pillar"] == expected_pillars[1]
    # HKO T2024c.txt, https://www.hko.gov.hk/tc/gts/time/calendar/text/files/T2024c.txt:
    # Feb 3 = 十二月廿四; Feb 4 = 廿五 / 立春; Feb 9 = 三十; Feb 10 = 正月初一.
    # These UTC+08 daily labels certify neither exact term instants nor pillar rules.
    assert (lunar["year"], lunar["month"], lunar["day"]) == lunar_date
    if expected_date == "2024-02-04":
        assert context["next_solar_term"]["name"] == "立春"
        assert context["next_solar_term"]["datetime_with_offset"].startswith(
            expected_date
        )

    # The public calendar entry must deliver the same complete calendar facts.
    controls["fields"] = ["calendar_context", "four_pillars"]
    cal_dt = datetime.fromisoformat(expected_solar_dt)
    http, protocol, code, cli = surface_calls(
        SPECS["lunar_calendar_time"],
        {
            "analysis_year": cal_dt.year,
            "analysis_month": cal_dt.month,
            "analysis_day": cal_dt.day,
            "analysis_hour": cal_dt.hour,
            "analysis_minute": cal_dt.minute,
            "analysis_timezone": "Asia/Shanghai",
            "use_true_solar_time": False,
        },
        projection=controls,
    )
    assert http.status_code == 200 and code == 0 and not protocol.is_error
    assert (
        business(http.json()) == business(protocol.structured_content) == business(cli)
    )
    if analysis_day is None:
        assert http.json()["calendar_context"] == context
        assert [
            p["stem"] + p["branch"] for p in http.json()["four_pillars"].values()
        ] == expected_pillars
    else:
        cal_lunar = http.json()["calendar_context"]["lunar_calendar"]
        assert {
            k: v for k, v in cal_lunar.items() if k not in {"time_ganzhi", "meihua"}
        } == lunar


def test_omitted_target_date_uses_person_timezone_at_frozen_utc_across_transports(
    surface_calls,
) -> None:
    spec = SPECS["bazi_birth_chart"]
    request = dict(
        birth_year=1992,
        birth_month=8,
        birth_day=15,
        birth_hour=14,
        birth_minute=30,
        birth_timezone="America/New_York",
        birth_longitude=-74.0,
        birth_place="New York",
        gender="male",
        name="虚构D1",
        use_true_solar_time=True,
    )
    fields = ["analysis_date", "analysis_calendar.solar_datetime"]
    params = dict(fields=fields)
    http, protocol, code, output = surface_calls(
        spec,
        request,
        params={**params, "as_of": "2026-10-12T02:00:00Z"},
        options={**params, "as_of": "2026-10-12T02:00:00Z"},
        flags=["--fields", *fields],
        cli_first=False,
    )
    assert http.status_code == 200 and not protocol.is_error and code == 0
    assert (
        business(http.json())
        == business(protocol.structured_content)
        == business(output)
    )
    assert output["analysis_date"] == "2026-10-11"
    assert output["analysis_calendar"]["solar_datetime"] == "2026-10-11 22:00:00"


def test_lichun_boundary_day_keeps_midnight_and_noon_transitions_liunian() -> None:
    person = create_person_info(
        1992,
        8,
        15,
        14,
        "虚构D1",
        "male",
        "北京",
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        birth_longitude=116.4074,
    )
    birth = calculate_bazi_birth(
        person, analysis_year=2027, analysis_month=2, analysis_day=4
    )
    assert birth["analysis_date"] == "2027-02-04"
    assert birth["analysis_calendar"]["solar_datetime"] == "2027-02-04 00:00:00"
    assert birth["analysis_calendar"]["next_solar_term"]["name"] == "立春"
    assert birth["timing_overview"]["liunian"]["pillar"] == "丙午"
    noon = TimingAnalysis.calculate_liunian(
        2027,
        moment=localize_datetime(datetime(2027, 2, 4, 12), "Asia/Shanghai"),
        timezone_name="Asia/Shanghai",
    )
    assert noon["stem"] + noon["branch"] == "丁未"
