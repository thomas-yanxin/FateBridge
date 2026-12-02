"""Tests for Mayan Calendar (Dreamspell 13-Moon & Classic Maya GMT 584283)."""

from __future__ import annotations

import re
from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from fatebridge.application.execution import run_tool
from fatebridge.core.contracts.mayan import MayanCalendarOutput
from fatebridge.core.mayan.calendar import (
    GAP_KINS,
    LEAP_DAY_POLICY,
    build_mayan_calendar_result,
    classic_maya_for_date,
    dreamspell_for_date,
    dreamspell_kin_for_date,
    dreamspell_signature_from_kin,
)
from fatebridge.core.requests.mayan import MayanCalendarRequest
from fatebridge.services.catalog.mayan import SPECS
from fatebridge.services.mayan import calculate_mayan_calendar

_SNAKE_CASE_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def _assert_strict_snake_case_keys(obj: object, path: str = "$") -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            assert isinstance(key, str), f"Non-string key at {path}: {key!r}"
            assert _SNAKE_CASE_RE.match(
                key
            ), f"Non-snake_case or CJK key at {path}: {key!r}"
            _assert_strict_snake_case_keys(value, f"{path}.{key}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_strict_snake_case_keys(item, f"{path}[{idx}]")


@pytest.mark.parametrize(
    ("year", "month", "day", "expected_kin", "tone_num", "seal_code"),
    [
        (2013, 7, 26, 164, 8, "yellow_seed"),
        (2012, 12, 21, 207, 12, "blue_hand"),
        (1987, 7, 26, 34, 8, "white_wizard"),
        (2019, 7, 26, 14, 1, "white_wizard"),
        (2025, 7, 26, 124, 7, "yellow_seed"),
        (2026, 7, 26, 229, 8, "red_moon"),
    ],
)
def test_dreamspell_canonical_anchors(
    year: int,
    month: int,
    day: int,
    expected_kin: int,
    tone_num: int,
    seal_code: str,
) -> None:
    profile = dreamspell_for_date(year, month, day)
    assert profile["is_hunab_ku_leap_day"] is False
    assert profile["leap_day_policy"] == LEAP_DAY_POLICY
    assert profile["kin"] == expected_kin
    tone = profile["tone"]
    seal = profile["seal"]
    assert isinstance(tone, dict) and tone["number"] == tone_num
    assert isinstance(seal, dict) and seal["code"] == seal_code


def test_feb29_hunab_ku_leap_day_policy() -> None:
    feb28 = dreamspell_for_date(2024, 2, 28)
    feb29 = dreamspell_for_date(2024, 2, 29)
    mar01 = dreamspell_for_date(2024, 3, 1)

    feb28_kin = feb28["kin"]
    mar01_kin = mar01["kin"]
    assert isinstance(feb28_kin, int)
    assert isinstance(mar01_kin, int)
    assert mar01_kin == (feb28_kin % 260) + 1

    assert feb29["is_hunab_ku_leap_day"] is True
    assert feb29["leap_day_policy"] == "hunab_ku_0_0_no_kin_advance"
    assert feb29["kin"] is None
    assert feb29["tone"] is None
    assert feb29["seal"] is None
    assert feb29["oracle"] is None
    assert feb29["adjacent_before_kin"] == feb28_kin
    assert feb29["adjacent_after_kin"] == mar01_kin

    moon = feb29["thirteen_moon_date"]
    assert isinstance(moon, dict)
    assert moon["is_hunab_ku"] is True
    assert moon["is_day_out_of_time"] is False
    assert moon["moon_number"] is None
    assert moon["day_of_moon"] is None
    assert moon["plasma"] is None
    year_bearer = moon["year_bearer"]
    assert isinstance(year_bearer, dict)
    assert year_bearer["kin"] == dreamspell_kin_for_date(2023, 7, 26)

    # Classic Maya still advances normally across Feb 28 -> Feb 29 -> Mar 1
    c28 = classic_maya_for_date(2024, 2, 28)
    c29 = classic_maya_for_date(2024, 2, 29)
    c01 = classic_maya_for_date(2024, 3, 1)
    assert (
        c29["long_count"]["total_days_from_epoch"]  # type: ignore[index]
        == c28["long_count"]["total_days_from_epoch"] + 1  # type: ignore[index]
    )
    assert (
        c01["long_count"]["total_days_from_epoch"]  # type: ignore[index]
        == c29["long_count"]["total_days_from_epoch"] + 1  # type: ignore[index]
    )


def test_jul25_day_out_of_time_and_jul26_new_year() -> None:
    jul24 = dreamspell_for_date(2025, 7, 24)
    jul25 = dreamspell_for_date(2025, 7, 25)
    jul26 = dreamspell_for_date(2025, 7, 26)

    m24 = jul24["thirteen_moon_date"]
    m25 = jul25["thirteen_moon_date"]
    m26 = jul26["thirteen_moon_date"]
    assert isinstance(m24, dict) and isinstance(m25, dict) and isinstance(m26, dict)

    assert m24["moon_number"] == 13
    assert m24["day_of_moon"] == 28
    assert m24["plasma"] == 7

    assert m25["is_day_out_of_time"] is True
    assert m25["is_hunab_ku"] is False
    assert m25["moon_number"] is None
    assert m25["day_of_moon"] is None
    assert m25["plasma"] is None
    assert jul25["kin"] == 123

    assert m26["is_day_out_of_time"] is False
    assert m26["moon_number"] == 1
    assert m26["day_of_moon"] == 1
    assert m26["plasma"] == 1
    assert jul26["kin"] == 124
    assert m26["year_bearer"]["kin"] == 124  # type: ignore[index]


def test_gap_portal_symmetry_and_mystic_column() -> None:
    assert len(GAP_KINS) == 52
    for kin in range(1, 261):
        assert (kin in GAP_KINS) == ((261 - kin) in GAP_KINS)
        sig = dreamspell_signature_from_kin(kin)
        assert sig["is_gap_portal"] is (kin in GAP_KINS)
        assert sig["is_mystic_column"] is (121 <= kin <= 140)
        if 121 <= kin <= 140:
            assert sig["is_gap_portal"] is False


def test_oracle_involutions_and_guide_invariants_across_all_260_kins() -> None:
    oracles = {
        kin: dreamspell_signature_from_kin(kin)["oracle"] for kin in range(1, 261)
    }
    for kin in range(1, 261):
        oracle = oracles[kin]
        assert isinstance(oracle, dict)
        assert oracle["destiny"]["kin"] == kin  # type: ignore[index]

        analog_kin = oracle["analog"]["kin"]  # type: ignore[index]
        antipode_kin = oracle["antipode"]["kin"]  # type: ignore[index]
        occult_kin = oracle["occult"]["kin"]  # type: ignore[index]
        guide = oracle["guide"]
        assert isinstance(guide, dict)

        assert oracles[analog_kin]["analog"]["kin"] == kin  # type: ignore[index]
        assert oracles[antipode_kin]["antipode"]["kin"] == kin  # type: ignore[index]
        assert oracles[occult_kin]["occult"]["kin"] == kin  # type: ignore[index]
        assert occult_kin == 261 - kin

        destiny_tone = oracle["destiny"]["tone_number"]  # type: ignore[index]
        assert guide["tone_number"] == destiny_tone
        assert guide["color"] == oracle["destiny"]["color"]  # type: ignore[index]
        if destiny_tone in (1, 6, 11):
            assert guide["kin"] == kin


def test_classic_maya_gmt_584283_2012_12_21_and_calendar_round() -> None:
    classic = classic_maya_for_date(2012, 12, 21)
    assert classic["correlation_constant"] == 584283
    assert classic["long_count"]["formatted"] == "13.0.0.0.0"  # type: ignore[index]
    assert classic["long_count"]["total_days_from_epoch"] == 1872000  # type: ignore[index]
    assert classic["tzolkin"]["formatted"] == "4 Ahaw"  # type: ignore[index]
    assert classic["haab"]["formatted"] == "3 K'ank'in"  # type: ignore[index]
    assert classic["lord_of_the_night"] == "G9"
    assert classic["calendar_round_day"] == (1872000 % 18980) + 1

    next_day = classic_maya_for_date(2012, 12, 22)
    assert next_day["long_count"]["formatted"] == "13.0.0.0.1"  # type: ignore[index]
    assert next_day["tzolkin"]["formatted"] == "5 Imix'"  # type: ignore[index]
    assert next_day["haab"]["formatted"] == "4 K'ank'in"  # type: ignore[index]
    assert next_day["lord_of_the_night"] == "G1"

    later = date(2012, 12, 21) + timedelta(days=18980)
    round_later = classic_maya_for_date(later.year, later.month, later.day)
    assert round_later["tzolkin"]["formatted"] == classic["tzolkin"]["formatted"]  # type: ignore[index]
    assert round_later["haab"]["formatted"] == classic["haab"]["formatted"]  # type: ignore[index]
    assert round_later["calendar_round_day"] == classic["calendar_round_day"]


def test_timing_solar_return_and_52_year_destiny_cycle() -> None:
    # Born 1990-05-15; analyzed on 2026-07-26 (after 2026 birthday -> age 36)
    res_after = build_mayan_calendar_result(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        analysis_year=2026,
        analysis_month=7,
        analysis_day=26,
    )
    timing = res_after["timing"]
    assert isinstance(timing, dict)
    assert timing["analysis_date"] == "2026-07-26"
    assert timing["transit_date"]["dreamspell"]["kin"] == 229  # type: ignore[index]
    sr = timing["solar_return"]
    assert isinstance(sr, dict)
    assert sr["birthday_year"] == 2026
    assert sr["solar_return_date"] == "2026-05-15"
    assert sr["age_years"] == 36
    assert sr["destiny_cycle_year"] == 36
    assert sr["kin"] == dreamspell_kin_for_date(2026, 5, 15)
    assert sr["relation_to_natal_kin"]["same_earth_family"] is True  # type: ignore[index]

    # Analyzed before birthday -> active birthday year is 2025 (age 35)
    res_before = build_mayan_calendar_result(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        analysis_year=2026,
        analysis_month=3,
        analysis_day=1,
    )
    sr_before = res_before["timing"]["solar_return"]  # type: ignore[index]
    assert sr_before["birthday_year"] == 2025
    assert sr_before["destiny_cycle_year"] == 35

    cycle = res_after["destiny_cycle_52_years"]
    assert isinstance(cycle, list)
    assert len(cycle) == 52
    assert cycle[0]["kin"] == res_after["natal"]["dreamspell"]["kin"]  # type: ignore[index]
    assert cycle[36]["kin"] == sr["kin"]
    # 52-year periodicity: year 52 repeats natal kin
    assert dreamspell_kin_for_date(1990 + 52, 5, 15) == cycle[0]["kin"]


def test_compatibility_combined_kin_oracle_roles_and_distances() -> None:
    # 2013-07-26 (Kin 164) and 2012-12-21 (Kin 207)
    res = calculate_mayan_calendar(
        birth_year=2013,
        birth_month=7,
        birth_day=26,
        person2_birth_year=2012,
        person2_birth_month=12,
        person2_birth_day=21,
    )
    compat = res["compatibility"]
    assert isinstance(compat, dict)
    expected_combined = ((164 + 207 - 1) % 260) + 1
    assert compat["combined_kin"]["kin"] == expected_combined  # type: ignore[index]
    assert compat["kin_distance"] == min((207 - 164) % 260, (164 - 207) % 260)
    assert compat["same_tone"] is False
    assert compat["same_seal"] is False
    assert compat["same_color"] is False

    # Occult pair check: Kin 164 (2013-07-26) + Kin 97 (261 - 164 = 97 -> 2013-05-20)
    d1 = date(2013, 7, 26) - timedelta(days=67)
    assert dreamspell_kin_for_date(d1.year, d1.month, d1.day) == 97
    occult_res = calculate_mayan_calendar(
        birth_year=2013,
        birth_month=7,
        birth_day=26,
        person2_birth_year=d1.year,
        person2_birth_month=d1.month,
        person2_birth_day=d1.day,
    )
    roles = occult_res["compatibility"]["oracle_roles"]  # type: ignore[index]
    assert roles["is_occult_pair"] is True
    assert roles["person2_primary_role_in_person1"] == "occult"
    assert roles["person1_primary_role_in_person2"] == "occult"
    assert occult_res["compatibility"]["combined_kin"]["kin"] == 1  # type: ignore[index]


def test_request_validation_and_feb29_timing() -> None:
    # Invalid calendar date rejected
    with pytest.raises(ValidationError):
        MayanCalendarRequest(birth_year=2025, birth_month=2, birth_day=29)

    # Incomplete analysis date rejected
    with pytest.raises(ValidationError):
        MayanCalendarRequest(
            birth_year=1990, birth_month=5, birth_day=15, analysis_year=2026
        )

    # Conflicting analysis_datetime vs analysis_year/month/day rejected
    with pytest.raises(ValidationError):
        MayanCalendarRequest(
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            analysis_year=2026,
            analysis_month=7,
            analysis_day=26,
            analysis_datetime="2026-07-27T12:00:00+08:00",
        )

    # Incomplete person2 date rejected
    with pytest.raises(ValidationError):
        MayanCalendarRequest(
            birth_year=1990, birth_month=5, birth_day=15, person2_birth_year=1992
        )

    # Direct service invalid date raises ParameterError; SDK run returns shared validation_error envelope
    import fatebridge
    from fatebridge.utils.errors import ParameterError

    with pytest.raises(ParameterError):
        calculate_mayan_calendar(birth_year=2025, birth_month=2, birth_day=30)
    invalid_res = fatebridge.run(
        "mayan_calendar", {"birth_year": 2025, "birth_month": 2, "birth_day": 30}
    )
    assert invalid_res["error_code"] == "validation_error"
    assert invalid_res["status_code"] == 422
    assert invalid_res["retryable"] is False

    # Feb 29 birth + timing works cleanly (uses actual birthday year 2026 -> age 26)
    feb29_timing = calculate_mayan_calendar(
        birth_year=2000,
        birth_month=2,
        birth_day=29,
        analysis_datetime="2026-07-26T09:30:00+08:00",
    )
    MayanCalendarOutput.model_validate(feb29_timing, context={"full_result": True})
    feb29_sr = feb29_timing["timing"]["solar_return"]  # type: ignore[index]
    assert feb29_sr["birthday_year"] == 2026
    assert feb29_sr["age_years"] == 26
    assert feb29_sr["destiny_cycle_year"] == 26
    assert feb29_sr["is_leap_birthday_year"] is False
    assert feb29_sr["solar_return_date"] is None
    assert feb29_sr["is_hunab_ku_leap_day"] is False
    assert feb29_sr["adjacent_before_kin"] == dreamspell_kin_for_date(2026, 2, 28)
    assert feb29_sr["adjacent_after_kin"] == dreamspell_kin_for_date(2026, 3, 1)

    feb29_leap = calculate_mayan_calendar(
        birth_year=1992,
        birth_month=2,
        birth_day=29,
        analysis_year=2024,
        analysis_month=5,
        analysis_day=1,
    )
    MayanCalendarOutput.model_validate(feb29_leap, context={"full_result": True})
    feb29_leap_sr = feb29_leap["timing"]["solar_return"]  # type: ignore[index]
    assert feb29_leap_sr["birthday_year"] == 2024
    assert feb29_leap_sr["age_years"] == 32
    assert feb29_leap_sr["is_leap_birthday_year"] is True
    assert feb29_leap_sr["solar_return_date"] == "2024-02-29"
    assert feb29_leap_sr["is_hunab_ku_leap_day"] is True


def test_tool_spec_strict_validation_omit_views_audit_and_snake_case(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    spec = SPECS[0]
    assert spec.name == "mayan_calendar"

    default_outcome = run_tool(
        spec,
        {
            "birth_year": 2013,
            "birth_month": 7,
            "birth_day": 26,
            "analysis_datetime": "2026-07-26T12:00:00+08:00",
            "person2_birth_year": 2012,
            "person2_birth_month": 12,
            "person2_birth_day": 21,
        },
    )
    assert not default_outcome.failed
    payload = default_outcome.payload
    _assert_strict_snake_case_keys(payload)

    # Default omits destiny_cycle_52_years and Tier-2 audit provenance
    assert "natal" in payload
    assert "timing" in payload
    assert "compatibility" in payload
    assert "destiny_cycle_52_years" not in payload
    assert "provenance" not in payload
    assert "destiny_cycle" in payload["run_metadata"]["omitted_views"]  # type: ignore[index]

    # include=["destiny_cycle", "audit"] restores both losslessly
    expanded = run_tool(
        spec,
        {"birth_year": 2013, "birth_month": 7, "birth_day": 26},
        include=["destiny_cycle", "audit"],
    )
    assert not expanded.failed
    assert len(expanded.payload["destiny_cycle_52_years"]) == 52  # type: ignore[arg-type]
    assert expanded.payload["provenance"]["gmt_correlation_constant"] == 584283  # type: ignore[index]
    _assert_strict_snake_case_keys(expanded.payload)

    # fields projection works cleanly alongside analysis_year/month/day
    projected = run_tool(
        spec,
        {
            "birth_year": 2013,
            "birth_month": 7,
            "birth_day": 26,
            "analysis_year": 2026,
            "analysis_month": 7,
            "analysis_day": 26,
        },
        fields=["natal.dreamspell.kin", "timing.transit_date.dreamspell.kin"],
    )
    assert not projected.failed
    assert projected.payload == {
        "natal": {"dreamspell": {"kin": 164}},
        "timing": {"transit_date": {"dreamspell": {"kin": 229}}},
    }


def test_dreamspell_chromatics_clans_time_cells_pulsars_and_classic_year_bearer() -> (
    None
):
    # Chromatic #1: Kin 5..9 (Red Blood), #2: Kin 10..14 (White Truth),
    # #3: Kin 15..19 (Blue Sky), #52: Kin 260..4 (Yellow Fire)
    k5 = dreamspell_signature_from_kin(5)
    assert k5["chromatic"] == {
        "number": 1,
        "position": 1,
        "color": "red",
        "clan": "blood",
        "clan_name_en": "Blood",
        "clan_name_zh": "血族",
        "start_kin": 5,
        "end_kin": 9,
    }
    assert k5["seal"]["clan"] == "blood"  # type: ignore[index]
    assert k5["harmonic"]["time_cell"] == "store"  # type: ignore[index]
    assert k5["tone"]["dimensional_pulsar"] == "time_4d"  # type: ignore[index]
    assert k5["tone"]["overtone_pulsar"] == "5_10"  # type: ignore[index]

    k10 = dreamspell_signature_from_kin(10)
    assert k10["chromatic"]["number"] == 2  # type: ignore[index]
    assert k10["chromatic"]["clan"] == "truth"  # type: ignore[index]
    assert k10["chromatic"]["start_kin"] == 10  # type: ignore[index]
    assert k10["chromatic"]["end_kin"] == 14  # type: ignore[index]

    k15 = dreamspell_signature_from_kin(15)
    assert k15["chromatic"]["number"] == 3  # type: ignore[index]
    assert k15["chromatic"]["clan"] == "sky"  # type: ignore[index]
    assert k15["chromatic"]["start_kin"] == 15  # type: ignore[index]
    assert k15["chromatic"]["end_kin"] == 19  # type: ignore[index]

    k260 = dreamspell_signature_from_kin(260)
    assert k260["chromatic"]["number"] == 52  # type: ignore[index]
    assert k260["chromatic"]["position"] == 1  # type: ignore[index]
    assert k260["chromatic"]["color"] == "yellow"  # type: ignore[index]
    assert k260["chromatic"]["clan"] == "fire"  # type: ignore[index]
    assert k260["chromatic"]["start_kin"] == 260  # type: ignore[index]
    assert k260["chromatic"]["end_kin"] == 4  # type: ignore[index]
    assert k260["harmonic"]["time_cell"] == "matrix"  # type: ignore[index]

    k4 = dreamspell_signature_from_kin(4)
    assert k4["chromatic"]["number"] == 52  # type: ignore[index]
    assert k4["chromatic"]["position"] == 5  # type: ignore[index]
    assert k4["chromatic"]["clan"] == "fire"  # type: ignore[index]
    assert k4["harmonic"]["time_cell"] == "input"  # type: ignore[index]

    # Classic Maya Year Bearers must always fall in {ik, manik, eb, kaban}
    for yr in (2012, 2013, 2014, 2015, 2026):
        cm = classic_maya_for_date(yr, 8, 1)
        yb = cm["year_bearer"]
        assert isinstance(yb, dict)
        assert yb["code"] in {"ik", "manik", "eb", "kaban"}
