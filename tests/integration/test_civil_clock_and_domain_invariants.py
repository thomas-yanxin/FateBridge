"""Cross-domain invariants for civil clocks, DST, leap seconds, calendar boundaries, and delivery budgets."""

from __future__ import annotations

import json

import pytest

import fatebridge
from fatebridge.core.fengshui.directions import classify_facing_band
from fatebridge.core.public_output import AUDIT_VIEW_NAME
from fatebridge.services.tool_catalog import get_spec
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.places import lookup_place
from tests.support.budget import compact_json_bytes

# ---------------------------------------------------------------------------
# 1. Civil Clocks, DST, Leap Seconds & Ephemeris Honesty
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("tool_name", "extra"),
    [
        ("western_timing", {"analysis_year": 2020}),
        ("western_return", {"return_type": "solar", "analysis_year": 2026}),
        ("hellenistic_timing", {"technique": "profection", "analysis_year": 2020}),
    ],
)
def test_birth_tools_preserve_utc_offset_disambiguation_and_seconds(
    tool_name: str, extra: dict[str, object]
) -> None:
    base = {
        "birth_year": 2000,
        "birth_month": 10,
        "birth_day": 29,
        "birth_hour": 1,
        "birth_minute": 30,
        "birth_second": 45,
        "birth_timezone": "America/New_York",
        "birth_latitude": 40.0,
        "birth_longitude": 0.0,
        **extra,
    }
    ambig_res = fatebridge.run(tool_name, base)
    assert ambig_res["error_code"] == "validation_error"
    assert (
        ambig_res["issues"][0]["code"] == "ambiguous_local_time"
        or "ambiguous local time" in ambig_res["issues"][0]["message"]
    )
    assert set(ambig_res["issues"][0]["constraints"]["valid_offsets"]) == {
        "-04:00",
        "-05:00",
    }

    r_edt = fatebridge.run(tool_name, {**base, "birth_utc_offset": "-04:00"})
    r_est = fatebridge.run(tool_name, {**base, "birth_utc_offset": "-05:00"})
    assert "error" not in r_edt and "error" not in r_est
    assert r_edt != r_est


@pytest.mark.parametrize(
    ("tool_name", "extra"),
    [
        ("vedic_chart", {"birth_latitude": 40.0, "birth_longitude": 0.0}),
        ("vimshottari_dasha", {"birth_latitude": 40.0, "birth_longitude": 0.0}),
        ("human_design", {}),
    ],
)
def test_non_offset_birth_tools_reject_ambiguous_dst(
    tool_name: str, extra: dict[str, object]
) -> None:
    ambig_res = fatebridge.run(
        tool_name,
        {
            "birth_year": 2000,
            "birth_month": 10,
            "birth_day": 29,
            "birth_hour": 1,
            "birth_minute": 30,
            "birth_timezone": "America/New_York",
            **extra,
        },
    )
    assert ambig_res["error_code"] == "validation_error"
    assert (
        ambig_res["issues"][0]["code"] == "ambiguous_local_time"
        or "ambiguous local time" in ambig_res["issues"][0]["message"]
    )


@pytest.mark.parametrize(
    ("tool_name", "with_coords"),
    [
        ("vedic_chart", True),
        ("vimshottari_dasha", True),
        ("guolao_chart", True),
        ("human_design", False),
    ],
)
def test_leap_second_60_supported_consistently(
    tool_name: str, with_coords: bool
) -> None:
    payload: dict[str, object] = {
        "birth_year": 2016,
        "birth_month": 12,
        "birth_day": 31,
        "birth_hour": 23,
        "birth_minute": 59,
        "birth_second": 60,
        "birth_timezone": "UTC",
    }
    if with_coords:
        payload.update({"birth_latitude": 51.4779, "birth_longitude": 0.0})
    res = fatebridge.run(tool_name, payload)
    assert isinstance(res, dict)
    assert "error_code" not in res, res
    if tool_name == "human_design":
        assert ":60" in str(res["birth_utc"])
    else:
        assert ":60" in str(res["person_info"]["birth_datetime"])
        assert ":60" in str(res["person_info"]["utc_datetime"])

    # Polar + leap second combination remains consistent and honestly qualified.
    if tool_name == "vedic_chart":
        polar_leap = fatebridge.run(
            "vedic_chart",
            {
                "birth_year": 2016,
                "birth_month": 12,
                "birth_day": 31,
                "birth_hour": 23,
                "birth_minute": 59,
                "birth_second": 60,
                "birth_timezone": "UTC",
                "birth_latitude": 90.0,
                "birth_longitude": 0.0,
            },
        )
        assert "error_code" not in polar_leap, polar_leap
        assert ":60" in str(polar_leap["person_info"]["birth_datetime"])
        assert polar_leap["ascendant_status"] == "geographic_pole_meridian_convention"
        assert (
            polar_leap["angle_definition"]["fixed_direction_diurnal_rising_defined"]
            is False
        )


def test_suzhan_and_election_handle_dst_transitions() -> None:
    amb_base = {
        "analysis_year": 2024,
        "analysis_month": 11,
        "analysis_day": 3,
        "analysis_hour": 1,
        "analysis_minute": 30,
        "analysis_timezone": "America/New_York",
        "analysis_latitude": 40.7128,
        "analysis_longitude": -74.006,
    }
    res_edt = fatebridge.run(
        "suzhan",
        {**amb_base, "analysis_utc_offset": "-04:00"},
        include=["astronomy"],
    )
    res_est = fatebridge.run(
        "suzhan",
        {**amb_base, "analysis_utc_offset": "-05:00"},
        include=["astronomy"],
    )
    assert res_edt["astronomy"] != res_est["astronomy"]

    election = fatebridge.run(
        "western_event_chart",
        {
            "event_kind": "election",
            "analysis_year": 2024,
            "analysis_month": 3,
            "analysis_day": 10,
            "analysis_hour": 1,
            "analysis_minute": 30,
            "analysis_timezone": "America/New_York",
            "analysis_latitude": 40.7,
            "analysis_longitude": -74.0,
            "search_window_hours": 3,
        },
        include=["candidate_windows"],
    )
    assert len(election["candidate_windows"]) == 4


# ---------------------------------------------------------------------------
# 2. Chinese Calendar, BaZi, Ziwei & Divination Precision
# ---------------------------------------------------------------------------


def test_bazi_daily_hourly_ziwei_unknown_hour_and_los_angeles_lunar() -> None:
    bazi_birth = {
        "gender": "male",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_timezone": "Asia/Shanghai",
        "use_true_solar_time": False,
    }
    daily = fatebridge.run(
        "bazi_timing",
        {
            **bazi_birth,
            "scope": "daily",
            "window_start": "2024-02-04T23:10:00+08:00",
            "window_end": "2024-02-04T23:20:00+08:00",
        },
    )
    assert len(daily["daily_timeline"]) == 1
    assert daily["daily_timeline"][0]["pillar"] == "己亥"

    hourly = fatebridge.run(
        "bazi_timing",
        {
            **bazi_birth,
            "scope": "hourly",
            "birth_timezone": "Asia/Kathmandu",
            "window_start": "2024-02-04T13:10:00+05:45",
            "window_end": "2024-02-04T13:20:00+05:45",
        },
    )
    assert hourly["hourly_timeline"][0]["pillar"] == "己未"

    ziwei = fatebridge.run(
        "ziwei_timing",
        {
            **bazi_birth,
            "age_divide": "birthday",
            "analysis_year": 2025,
            "analysis_month": 2,
            "analysis_day": 1,
            "window_start": "2025-02-01",
            "window_end": "2025-02-01",
        },
        include=["decadal_list", "yearly_list"],
    )
    assert ziwei["nominal_age"] == 35
    assert ziwei["yearly_list"][0]["nominal_age"] == 35
    assert ziwei["decadal_list"][0]["age_range"] == "26~35"
    assert ziwei["yearly_list"][0]["xiaoxian_branch"] == "寅"

    unknown_ov = fatebridge.run(
        "bazi_birth_chart",
        {
            "gender": "male",
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_time_unknown": True,
            "birth_timezone": "Asia/Shanghai",
        },
        include=["*"],
    )
    assert unknown_ov["calendar_context"]["lunar_calendar"].get("time_ganzhi") is None
    assert unknown_ov["calendar_context"].get("plum_blossom_cast") is None

    la_lunar = fatebridge.run(
        "lunar_calendar_time",
        {
            "analysis_year": 2024,
            "analysis_month": 2,
            "analysis_day": 9,
            "analysis_hour": 8,
            "analysis_minute": 0,
            "analysis_timezone": "America/Los_Angeles",
            "use_true_solar_time": False,
        },
    )
    assert la_lunar["lunar_calendar"]["timezone"] == "+08:00"
    assert la_lunar["lunar_calendar"]["month"] == 1
    assert la_lunar["lunar_calendar"]["day"] == 1


def test_divination_and_metaphysics_boundary_invariants() -> None:
    mh_false = fatebridge.run(
        "meihua",
        {
            "mode": "time",
            "analysis_year": 2024,
            "analysis_month": 6,
            "analysis_day": 5,
            "analysis_hour": 12,
            "analysis_minute": 20,
            "analysis_timezone": "+08:00",
            "analysis_longitude": 90.0,
            "use_true_solar_time": False,
        },
        include=["*"],
    )
    mh_true = fatebridge.run(
        "meihua",
        {
            "mode": "time",
            "analysis_year": 2024,
            "analysis_month": 6,
            "analysis_day": 5,
            "analysis_hour": 12,
            "analysis_minute": 20,
            "analysis_timezone": "+08:00",
            "analysis_longitude": 90.0,
            "use_true_solar_time": True,
        },
        include=["*"],
    )
    assert (
        mh_false["four_pillars"]["month"]
        == mh_true["four_pillars"]["month"]
        == {"stem": "庚", "branch": "午"}
    )

    gua_res = fatebridge.run("gua_lookup", {"queries": ["澤山鹹"]})
    assert gua_res["results"][0]["binary_code"] == "001110"

    cp = fatebridge.run(
        "canping",
        {
            "gender": "male",
            "birth_year": 1984,
            "birth_month": 2,
            "birth_day": 14,
            "birth_hour": 4,
            "birth_minute": 0,
            "birth_timezone": "+08:00",
            "use_true_solar_time": False,
            "method": "gu",
            "analysis_datetime": "2001-02-10T12:00:00+08:00",
            "window_start": "2001-02-10",
            "window_end": "2001-02-10",
        },
        include=["liunian_series"],
    )
    assert cp["canping_timing"]["selected"]["dayun_branch"] == "卯"
    assert cp["canping_timing"]["selected"]["num_shun"] == 3114
    assert cp["liunian_series"]["rows"][0]["dayun_branch"] == "卯"
    assert cp["liunian_series"]["rows"][0]["num_shun"] == 3114

    hl = fatebridge.run(
        "heluo",
        {
            "gender": "male",
            "birth_year": 1984,
            "birth_month": 2,
            "birth_day": 14,
            "birth_hour": 4,
            "birth_minute": 0,
            "birth_timezone": "+08:00",
            "use_true_solar_time": False,
            "analysis_year": 2024,
            "window_start": "2025-01-15",
            "window_end": "2025-01-15",
        },
        include=["*"],
    )
    assert any(r["year_label"] == 2024 for r in hl["heluo_timing"]["annual_rows"])

    lr_known = fatebridge.run(
        "liuren",
        {
            "mode": "chart",
            "gender": "male",
            "birth_date": "1990-05-15",
            "year_boundary_policy": "lichun",
            "analysis_year": 2024,
            "analysis_month": 2,
            "analysis_day": 4,
            "analysis_hour": 18,
            "analysis_minute": 0,
            "analysis_timezone": "+08:00",
        },
    )
    assert lr_known["birth_year_derivation"]["year_fate_age"] == 35

    lr_unk = fatebridge.run(
        "liuren",
        {
            "mode": "yearly_timing",
            "gender": "male",
            "birth_year": 2024,
            "birth_month": 2,
            "birth_day": 4,
            "birth_time_unknown": True,
            "birth_timezone": "+08:00",
            "year_boundary_policy": "lichun",
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 20,
            "analysis_hour": 14,
            "analysis_timezone": "+08:00",
        },
    )
    assert lr_unk["runyear"]["status"] == "boundary_ambiguous"
    assert len(lr_unk["runyear"]["birth_year_candidates"]) == 2

    qm = fatebridge.run(
        "qimen",
        {
            "analysis_year": 2024,
            "analysis_month": 12,
            "analysis_day": 26,
            "analysis_hour": 17,
            "analysis_minute": 20,
            "analysis_second": 32,
            "analysis_timezone": "+08:00",
            "use_true_solar_time": False,
            "qimen_options": {"ju_method": "maoshan"},
        },
    )
    assert qm["ju_number"] == 1 and qm["yuan"] == "上元"

    ty = fatebridge.run(
        "taiyi",
        {
            "calculation_mode": "fate",
            "gender": "male",
            "analysis_year": 2024,
            "analysis_month": 12,
            "analysis_day": 21,
            "analysis_hour": 14,
            "analysis_timezone": "+08:00",
        },
        include=["*"],
    )
    assert ty["ruleset"]["time_granularity"] == "double_hour"

    sanshi_ok = fatebridge.run(
        "sanshi_combined_chart",
        {
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 4,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "+08:00",
            "use_true_solar_time": False,
        },
    )
    assert isinstance(sanshi_ok, dict)


# ---------------------------------------------------------------------------
# 3. Western & Jyotish Precision
# ---------------------------------------------------------------------------


def test_western_and_jyotish_precision_invariants() -> None:
    narrow = fatebridge.run(
        "transit_chart",
        {
            "birth_year": 2000,
            "birth_month": 7,
            "birth_day": 6,
            "birth_hour": 2,
            "birth_minute": 11,
            "birth_timezone": "UTC",
            "birth_latitude": 0.0,
            "birth_longitude": 0.0,
            "window_start": "2026-03-20T14:45:57.400000Z",
            "window_end": "2026-03-20T14:45:57.401000Z",
        },
    )
    assert narrow["ingresses"] == []

    station = fatebridge.run(
        "transit_chart",
        {
            "birth_year": 2000,
            "birth_month": 7,
            "birth_day": 6,
            "birth_hour": 2,
            "birth_minute": 11,
            "birth_timezone": "UTC",
            "birth_latitude": 0.0,
            "birth_longitude": 0.0,
            "transit_bodies": ["jupiter"],
            "window_start": "2001-01-25T00:00:00Z",
            "window_end": "2001-01-25T23:59:59Z",
        },
        include=["*"],
    )
    jup_hits = [
        e
        for e in station["aspect_events"]
        if e["source"] == "jupiter"
        and e["target"] == "jupiter"
        and e["aspect"] == "conjunction"
        and e["is_exact"]
    ]
    assert len(jup_hits) == 2

    prof = fatebridge.run(
        "hellenistic_timing",
        {
            "technique": "profection",
            "birth_year": 2000,
            "birth_month": 1,
            "birth_day": 1,
            "birth_hour": 12,
            "birth_timezone": "UTC",
            "birth_latitude": 40.0,
            "birth_longitude": 0.0,
            "analysis_year": 2020,
            "window_start": "2035-01-01",
        },
    )
    assert prof["profections"]

    vedic = fatebridge.run(
        "vedic_chart",
        {
            "birth_year": 2000,
            "birth_month": 1,
            "birth_day": 1,
            "birth_hour": 12,
            "birth_minute": 0,
            "birth_timezone": "UTC",
            "birth_latitude": 51.4779,
            "birth_longitude": 0.0,
        },
    )
    assert vedic["panchanga"]["tithi"]["end_utc"].startswith("2000-01-02T07:49:4")

    pd_eq = fatebridge.run(
        "primary_directions",
        {
            "mode": "chart",
            "birth_year": 2000,
            "birth_month": 1,
            "birth_day": 1,
            "birth_hour": 12,
            "birth_timezone": "UTC",
            "birth_latitude": 40.0,
            "birth_longitude": 0.0,
            "pd_direction_mode": "mundane",
            "pd_method": "equatorial",
            "pd_aspects": [0],
            "pd_max_age_years": 100,
        },
    )
    pd_al = fatebridge.run(
        "primary_directions",
        {
            "mode": "chart",
            "birth_year": 2000,
            "birth_month": 1,
            "birth_day": 1,
            "birth_hour": 12,
            "birth_timezone": "UTC",
            "birth_latitude": 40.0,
            "birth_longitude": 0.0,
            "pd_direction_mode": "mundane",
            "pd_method": "alcabitius",
            "pd_aspects": [0],
            "pd_max_age_years": 100,
        },
    )
    assert pd_eq["aspects"] != pd_al["aspects"]
    assert pd_eq["coordinate_system"] != pd_al["coordinate_system"]


# ---------------------------------------------------------------------------
# 4. Fengshui Fractions, Boundaries & Schema Discovery
# ---------------------------------------------------------------------------


def test_fengshui_direction_and_period_invariants() -> None:
    band = classify_facing_band(64.49999999999999)
    assert band["facing_subband"] == "jianxiang_lower"

    bazhai = fatebridge.run(
        "fengshui_school_analysis",
        {
            "school": "bazhai",
            "house": {"facing_degrees": 23.0, "bearing_uncertainty_degrees": 0.5},
        },
    )
    assert [
        c["sitting_trigram"] for c in bazhai["layers"]["bazhai"]["house_candidates"]
    ] == ["坤"]

    mg = fatebridge.run(
        "fengshui_minggua",
        {"gender": "male", "birth_date": "2024-02-04", "birth_timezone": "+08:00"},
    )
    assert len(mg["layers"]["minggua"]["candidates"]) == 2

    zibai = fatebridge.run(
        "fengshui_flying_stars",
        {
            "scope": "monthly",
            "analysis_datetime": "2026-06-19T12:00:00+08:00",
            "hourly_dun_rule": "solstice_split",
        },
    )
    assert zibai["layers"]["monthly_stars"]["hourly_stars"]["center_star_number"] == 7

    assess = fatebridge.run(
        "fengshui_assess",
        {
            "methods": ["monthly_stars"],
            "monthly": {"window_start": "2026-04-01", "window_end": "2026-05-01"},
            "placements": [{"purpose": "bed", "location_direction": "north"}],
        },
    )
    assert len(assess["layout_analysis"]["placement_findings"]) == 2
    assert (
        len(json.dumps(get_spec("fengshui_assess").output_model.model_json_schema()))
        < 6_000
    )


# ---------------------------------------------------------------------------
# 5. Mayan & Life Numerology
# ---------------------------------------------------------------------------


def test_mayan_and_numerology_boundary_invariants() -> None:
    m_0001 = fatebridge.run(
        "mayan_calendar",
        {"birth_year": 1, "birth_month": 1, "birth_day": 1},
    )
    assert m_0001["natal"]["dreamspell"]["kin"] is not None

    m_9949 = fatebridge.run(
        "mayan_calendar",
        {"birth_year": 9949, "birth_month": 1, "birth_day": 1},
        include=["*"],
    )
    assert len(m_9949["destiny_cycle_52_years"]) == 51
    assert m_9949["destiny_cycle_52_years_total_count"] == 52
    assert m_9949["destiny_cycle_52_years_truncated"] is True

    chrono_res = fatebridge.run(
        "mayan_calendar",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "analysis_year": 1989,
            "analysis_month": 4,
            "analysis_day": 1,
        },
    )
    assert chrono_res["error_code"] == "validation_error"
    assert chrono_res["issues"][0]["code"] == "chronology_error"

    n_lukasz_unicode = fatebridge.run(
        "numerology",
        {"birth_year": 1990, "birth_month": 5, "birth_day": 15, "full_name": "Łukasz"},
    )
    n_lukasz_ascii = fatebridge.run(
        "numerology",
        {"birth_year": 1990, "birth_month": 5, "birth_day": 15, "full_name": "Lukasz"},
    )
    assert (
        n_lukasz_unicode["name_profile"]["expression_number"]
        == n_lukasz_ascii["name_profile"]["expression_number"]
    )

    n_gross_unicode = fatebridge.run(
        "numerology",
        {"birth_year": 1990, "birth_month": 5, "birth_day": 15, "full_name": "Groß"},
    )
    n_gross_ascii = fatebridge.run(
        "numerology",
        {"birth_year": 1990, "birth_month": 5, "birth_day": 15, "full_name": "Gross"},
    )
    assert (
        n_gross_unicode["name_profile"]["expression_number"]
        == n_gross_ascii["name_profile"]["expression_number"]
    )

    n_mixed = fatebridge.run(
        "numerology",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "full_name": "李 Alice",
        },
    )
    assert n_mixed["name_profile"]["ignored_characters"] == ["李"]
    assert "warnings" in n_mixed["run_metadata"]


# ---------------------------------------------------------------------------
# 6. Discovery, Warnings Propagation, Place Lookup, Psychometrics & Delivery
# ---------------------------------------------------------------------------


def test_discovery_warnings_places_psychometrics_and_delivery_budgets() -> None:
    assert "western_return" in {
        t["tool"] for t in fatebridge.discover(q="日返")["tools"]
    }
    unk_tools = {t["tool"] for t in fatebridge.discover(q="不知道出生时辰")["tools"]}
    assert "bazi_birth_chart" in unk_tools

    bazi_all = {t["tool"] for t in fatebridge.discover(q="八字")["tools"]}
    assert {"bazi_birth_chart", "bazi_timing"} <= bazi_all
    bazi_timing_structured = {
        t["tool"]
        for t in fatebridge.discover(intent="timing", tradition="bazi")["tools"]
    }
    assert "bazi_timing" in bazi_timing_structured
    # Natural-language horizon phrase does not trigger hardcoded monthly-tool boosting.
    assert fatebridge.discover(q="未来半年")["matched_count"] == 0

    # Warnings preserved under fields projection
    st = fatebridge.run(
        "solar_terms_for_year",
        {"analysis_year": 2026, "jieqis": ["无效"]},
        fields=["solar_terms"],
    )
    assert st["solar_terms"] == []
    assert any("未识别" in w for w in st["run_metadata"]["warnings"])

    lt_err = fatebridge.run(
        "lunar_calendar_time",
        {
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 4,
            "analysis_hour": 12,
            "use_true_solar_time": True,
        },
        fields=["year_ganzhi"],
    )
    assert lt_err["error_code"] == "validation_error"
    assert any(
        issue["code"] == "longitude_required_for_true_solar_time"
        for issue in lt_err["issues"]
    )
    lt_ok = fatebridge.run(
        "lunar_calendar_time",
        {
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 4,
            "analysis_hour": 12,
        },
        fields=["year_ganzhi"],
    )
    assert "error_code" not in lt_ok and "year_ganzhi" in lt_ok

    # Place lookup truncation honesty
    sp = lookup_place("Springfield", limit=1)
    assert sp["status"] == "ambiguous"
    assert len(sp["candidates"]) == 1
    assert sp["candidates_total_count"] > 1
    assert sp["candidates_truncated"] is True

    # Psychometrics top-level response_scale
    for scale_tool in ("ipip_big_five", "romantic_competence", "enneagram"):
        li = fatebridge.run(scale_tool, {"action": "list_items"})
        assert "response_scale" in li
        assert set(li["response_scale"]) == {"1", "2", "3", "4", "5"}

    # Enneagram all-tied <= 10,240 B by default, full ties via include=["tie_candidates"]
    tied_en = fatebridge.run(
        "enneagram", {"responses": {str(i): 3 for i in range(1, 46)}}
    )
    assert compact_json_bytes(tied_en) <= 10_240
    tied_full = fatebridge.run(
        "enneagram",
        {"responses": {str(i): 3 for i in range(1, 46)}},
        include=["tie_candidates"],
    )
    assert len(tied_full["candidate_profiles"]) == 9

    # Astrocartography default <= 10,240 B & audit restores telemetry
    acg_example = fatebridge.discover(tool="astrocartography", detail="full")["tools"][
        0
    ]["example_input"]
    acg = fatebridge.run("astrocartography", acg_example)
    assert compact_json_bytes(acg) <= 10_240
    assert AUDIT_VIEW_NAME in acg["run_metadata"]["omitted_views"]
    acg_audit = fatebridge.run("astrocartography", acg_example, include=["audit"])
    assert "gast_degrees" in acg_audit["chart_profile"]


def test_all_astrology_and_event_tools_support_explicit_utc_offset_on_dst_fold() -> (
    None
):
    """Every birth/event chart tool resolves NYC DST fold with explicit offset and rejects gaps."""
    nyc_fold = {
        "birth_year": 2024,
        "birth_month": 11,
        "birth_day": 3,
        "birth_hour": 1,
        "birth_minute": 30,
        "birth_timezone": "America/New_York",
        "birth_place": "New York",
    }
    for tool, extra in (
        ("astrology_chart", {}),
        ("western_specialized_chart", {"chart_kind": "hellenistic"}),
        ("guolao_chart", {}),
        ("human_design", {}),
        ("astrocartography", {}),
    ):
        payload = {**extra, **nyc_fold}
        ambig = fatebridge.run(tool, payload)
        assert ambig["error_code"] == "validation_error", (tool, ambig)
        assert ambig["status_code"] in {400, 422}, (tool, ambig)
        assert ambig["issues"][0]["code"] == "ambiguous_local_time", (tool, ambig)

        ok_edt = fatebridge.run(tool, {**payload, "birth_utc_offset": "-04:00"})
        ok_est = fatebridge.run(tool, {**payload, "birth_utc_offset": "-05:00"})
        assert "error_code" not in ok_edt, (tool, ok_edt)
        assert "error_code" not in ok_est, (tool, ok_est)
        assert ok_edt != ok_est, tool

        gap = fatebridge.run(
            tool,
            {
                **payload,
                "birth_month": 3,
                "birth_day": 10,
                "birth_hour": 2,
                "birth_utc_offset": "-05:00",
            },
        )
        assert gap["error_code"] == "validation_error", (tool, gap)
        assert gap["status_code"] in {400, 422}, (tool, gap)
        assert gap["issues"][0]["code"] == "nonexistent_local_time", (tool, gap)

    rel_payload = {
        **{f"inner_{k}": v for k, v in nyc_fold.items()},
        **{f"outer_{k}": v for k, v in nyc_fold.items()},
        "inner_birth_utc_offset": "-04:00",
        "outer_birth_utc_offset": "-05:00",
    }
    rel_ok = fatebridge.run("relationship_chart", rel_payload)
    assert "error_code" not in rel_ok, rel_ok

    event_fold = {
        "analysis_year": 2024,
        "analysis_month": 11,
        "analysis_day": 3,
        "analysis_hour": 1,
        "analysis_minute": 30,
        "analysis_timezone": "America/New_York",
        "analysis_place": "New York",
    }
    for event_kind in ("horary", "election"):
        ambig = fatebridge.run(
            "western_event_chart", {"event_kind": event_kind, **event_fold}
        )
        assert ambig["error_code"] == "validation_error", (event_kind, ambig)
        assert ambig["status_code"] in {400, 422}, (event_kind, ambig)
        assert ambig["issues"][0]["code"] == "ambiguous_local_time", (
            event_kind,
            ambig,
        )

        ok_edt = fatebridge.run(
            "western_event_chart",
            {"event_kind": event_kind, **event_fold, "analysis_utc_offset": "-04:00"},
            include=["*"],
        )
        ok_est = fatebridge.run(
            "western_event_chart",
            {"event_kind": event_kind, **event_fold, "analysis_utc_offset": "-05:00"},
            include=["*"],
        )
        assert "error_code" not in ok_edt, (event_kind, ok_edt)
        assert "error_code" not in ok_est, (event_kind, ok_est)
        assert (
            ok_edt["clock_conversion"]["converted_utc"]
            != ok_est["clock_conversion"]["converted_utc"]
        )
