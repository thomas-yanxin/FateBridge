"""End-to-end invariants for batch isolation, ephemeris downgrade propagation, strict type guards, and boundary rules."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

import fatebridge
from fatebridge.application.batch import BatchRequest, execute_batch
from fatebridge.application.execution import execute_with_receipt, run_tool
from fatebridge.application.response_delivery import deliver_response
from fatebridge.application.tool_catalog import all_catalog
from fatebridge.cli import run as cli_run
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.core.fengshui.bazhai import yangzhai_sanyao
from fatebridge.core.fengshui.models import Placement
from fatebridge.core.mayan.calendar import (
    classic_maya_for_date,
    dreamspell_for_date,
)
from fatebridge.utils.errors import EphemerisSourceError, ParameterError

SPECS = {spec.name: spec for spec in all_catalog()}


def test_batch_order_does_not_leak_qimen_solar_validation_or_bazi_minute_cache() -> (
    None
):
    payload = {
        "context": {
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
            "analysis_hour": 10,
            "analysis_timezone": "Asia/Shanghai",
        },
        "calls": [
            {"id": "omitted", "tool": "qimen"},
            {
                "id": "explicit",
                "tool": "qimen",
                "arguments": {"use_true_solar_time": True},
            },
        ],
    }
    first = execute_batch(SPECS, BatchRequest.model_validate(payload))
    swapped = execute_batch(
        SPECS,
        BatchRequest.model_validate(
            {**payload, "calls": list(reversed(payload["calls"]))}
        ),
    )
    by_id_1 = {item["id"]: item for item in first["results"]}
    by_id_2 = {item["id"]: item for item in swapped["results"]}
    assert by_id_1["omitted"]["ok"] is True
    assert by_id_2["omitted"]["ok"] is True
    assert by_id_1["explicit"]["ok"] is False
    assert by_id_2["explicit"]["ok"] is False

    bazi_batch = execute_batch(
        SPECS,
        BatchRequest.model_validate(
            {
                "subjects": {
                    "no_min": {
                        "gender": "male",
                        "birth_year": 1990,
                        "birth_month": 5,
                        "birth_day": 15,
                        "birth_hour": 10,
                        "birth_place": "北京",
                    },
                    "zero_min": {
                        "gender": "male",
                        "birth_year": 1990,
                        "birth_month": 5,
                        "birth_day": 15,
                        "birth_hour": 10,
                        "birth_minute": 0,
                        "birth_place": "北京",
                    },
                },
                "calls": [
                    {"id": "a", "tool": "bazi_birth_chart", "subject": "no_min"},
                    {"id": "b", "tool": "bazi_birth_chart", "subject": "zero_min"},
                ],
            }
        ),
    )
    res_a = bazi_batch["results"][0]["result"]
    res_b = bazi_batch["results"][1]["result"]
    assert res_a["four_pillars"] and res_b["four_pillars"]


def test_batch_place_override_invalidates_old_coords_and_timezone() -> None:
    batch = execute_batch(
        SPECS,
        BatchRequest.model_validate(
            {
                "subjects": {
                    "p1": {
                        "gender": "male",
                        "birth_year": 1990,
                        "birth_month": 5,
                        "birth_day": 15,
                        "birth_hour": 10,
                        "birth_minute": 30,
                        "birth_place": "北京",
                    }
                },
                "calls": [
                    {
                        "id": "london",
                        "tool": "astrology_chart",
                        "subject": "p1",
                        "arguments": {"birth_place": "London"},
                        "include": ["audit"],
                    },
                    {
                        "id": "bazi_london",
                        "tool": "bazi_birth_chart",
                        "subject": "p1",
                        "arguments": {"birth_place": "London"},
                    },
                ],
            }
        ),
    )
    assert batch["succeeded"] == 2
    by_id = {item["id"]: item["result"] for item in batch["results"]}
    out = by_id["london"]
    standalone = fatebridge.run(
        "astrology_chart",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_place="London",
        include=["audit"],
        format="json",
    )
    assert out["chart_profile"]["julian_day_ut1"] == pytest.approx(
        standalone["chart_profile"]["julian_day_ut1"], abs=1e-9
    )
    assert out["planets"] == standalone["planets"]
    assert out["angles"] == standalone["angles"]
    assert out["person_info"]["birth_timezone"] == "Europe/London"
    assert out["person_info"]["birth_longitude"] == pytest.approx(
        standalone["person_info"]["birth_longitude"], abs=1e-6
    )

    standalone_bazi = fatebridge.run(
        "bazi_birth_chart",
        gender="male",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_place="London",
        format="json",
    )
    bazi_out = by_id["bazi_london"]
    assert bazi_out["person_info"]["birth_timezone"] == "Europe/London"
    assert bazi_out["person_info"]["birth_longitude"] == pytest.approx(
        standalone_bazi["person_info"]["birth_longitude"], abs=1e-6
    )


def test_batch_context_analysis_datetime_matches_standalone_as_of() -> None:
    req = BatchRequest.model_validate(
        {
            "subjects": {
                "p1": {
                    "gender": "male",
                    "birth_year": 1990,
                    "birth_month": 5,
                    "birth_day": 15,
                    "birth_hour": 10,
                    "birth_minute": 30,
                    "birth_place": "北京",
                }
            },
            "context": {"analysis_datetime": "2024-02-04T12:00:00Z"},
            "calls": [{"id": "bazi", "tool": "bazi_timing", "subject": "p1"}],
        }
    )
    batch = execute_batch(SPECS, req)
    assert batch["succeeded"] == 1
    bazi_res = batch["results"][0]["result"]
    standalone = fatebridge.run(
        "bazi_timing",
        gender="male",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_place="北京",
        as_of="2024-02-04T12:00:00Z",
        format="json",
    )
    assert bazi_res["liunian"]["pillar"] == standalone["liunian"]["pillar"] == "甲辰"


def test_batch_subject_guards_unknown_hour_and_single_subject_rejection() -> None:
    consistent = execute_batch(
        SPECS,
        BatchRequest.model_validate(
            {
                "subjects": {
                    "p1": {
                        "birth_year": 1990,
                        "birth_month": 5,
                        "birth_day": 15,
                        "birth_hour": 10,
                        "birth_time": "10:59:58",
                        "gender": "male",
                    }
                },
                "calls": [{"id": "c", "tool": "bazi_birth_chart", "subject": "p1"}],
            }
        ),
    )
    assert consistent["results"][0]["ok"] is True
    assert (
        "10时59分58秒"
        in consistent["results"][0]["result"]["person_info"]["birth_datetime"]
    )

    with pytest.raises(
        (ParameterError, ValidationError), match="conflicting_birth_time|不一致"
    ):
        BatchRequest.model_validate(
            {
                "subjects": {
                    "p1": {
                        "birth_year": 1990,
                        "birth_month": 5,
                        "birth_day": 15,
                        "birth_hour": 11,
                        "birth_time": "10:59:58",
                        "gender": "male",
                    }
                },
                "calls": [{"id": "c", "tool": "bazi_birth_chart", "subject": "p1"}],
            }
        )

    batch = execute_batch(
        SPECS,
        BatchRequest.model_validate(
            {
                "subjects": {
                    "p1": {
                        "gender": "male",
                        "birth_year": 1990,
                        "birth_month": 5,
                        "birth_day": 15,
                        "birth_time_unknown": True,
                        "birth_place": "北京",
                    },
                    "p2": {"name": "ExtraPerson"},
                },
                "calls": [
                    {
                        "id": "zr",
                        "tool": "hellenistic_timing",
                        "subject": "p1",
                        "arguments": {"technique": "zodiacal_releasing"},
                    },
                    {"id": "maya", "tool": "mayan_calendar", "subjects": ["p1", "p2"]},
                    {"id": "num", "tool": "numerology", "subjects": ["p1", "p2"]},
                ],
            }
        ),
    )
    by_id = {item["id"]: item for item in batch["results"]}
    assert by_id["zr"]["ok"] is False
    assert by_id["maya"]["ok"] is False
    assert by_id["num"]["ok"] is False


def test_western_tools_honor_birth_second_and_birth_utc_offset() -> None:
    base = {
        "birth_year": 2024,
        "birth_month": 11,
        "birth_day": 3,
        "birth_hour": 1,
        "birth_minute": 30,
        "birth_second": 45,
        "birth_timezone": "America/New_York",
        "birth_utc_offset": "-05:00",
        "birth_latitude": 40.7128,
        "birth_longitude": -74.006,
    }
    firdaria = run_tool(
        SPECS["hellenistic_timing"],
        {**base, "technique": "firdaria"},
        as_of="2026-04-06T12:00:00Z",
    )
    assert not firdaria.failed, firdaria.payload

    ret = run_tool(
        SPECS["western_return"],
        {**base, "return_type": "solar", "analysis_year": 2025},
    )
    assert not ret.failed, ret.payload
    ret_sec0 = run_tool(
        SPECS["western_return"],
        {**base, "return_type": "solar", "birth_second": 0, "analysis_year": 2025},
    )
    assert not ret_sec0.failed, ret_sec0.payload
    assert ret.payload["return_datetime"] != ret_sec0.payload["return_datetime"]

    ret_edt = run_tool(
        SPECS["western_return"],
        {
            **base,
            "return_type": "solar",
            "birth_utc_offset": "-04:00",
            "analysis_year": 2025,
        },
    )
    assert not ret_edt.failed, ret_edt.payload
    assert ret.payload["return_datetime_utc"] != ret_edt.payload["return_datetime_utc"]


def test_unknown_hour_bazi_dayun_uncertainty_and_liuren_lichun_ambiguity() -> None:
    bazi_res = run_tool(
        SPECS["bazi_timing"],
        {
            "gender": "male",
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_time_unknown": True,
            "birth_timezone": "+08:00",
            "birth_place": "北京",
            "analysis_year": 1997,
            "analysis_month": 8,
            "analysis_day": 19,
            "analysis_hour": 8,
            "analysis_minute": 37,
        },
        include=["*"],
    )
    assert not bazi_res.failed, bazi_res.payload
    assert bazi_res.payload["dayun"]["status"] == "dayun_boundary_uncertain"
    assert "onset_window" in bazi_res.payload["dayun"]
    assert len(bazi_res.payload["dayun"]["candidates"]) == 2
    lunar_ctx = bazi_res.payload["calendar_context"].get("lunar_calendar") or {}
    assert "time_ganzhi" not in lunar_ctx
    assert "meihua" not in lunar_ctx

    liuren_res = run_tool(
        SPECS["liuren"],
        {
            "mode": "yearly_timing",
            "gender": "male",
            "birth_year": 1990,
            "birth_month": 2,
            "birth_day": 4,
            "birth_time_unknown": True,
            "birth_timezone": "Asia/Shanghai",
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 6,
            "analysis_hour": 9,
            "analysis_place": "北京",
            "year_boundary_policy": "lichun",
        },
    )
    assert not liuren_res.failed, liuren_res.payload
    assert liuren_res.payload["runyear"]["status"] == "boundary_ambiguous"
    cands = liuren_res.payload["runyear"]["birth_year_candidates"]
    assert {c["birth_lunar_year"] for c in cands} == {1989, 1990}


def test_ziwei_offset_seconds_window_tz_and_2101_rejection() -> None:
    base = {
        "gender": "male",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_place": "北京",
    }
    dst_fold = run_tool(
        SPECS["ziwei_timing"],
        {**base, "analysis_timezone": "America/New_York"},
        as_of="2024-11-03T01:30:00-05:00",
    )
    assert not dst_fold.failed, dst_fold.payload

    exact_sec = run_tool(
        SPECS["ziwei_timing"],
        {**base, "year_boundary_policy": "lichun"},
        as_of="2026-02-04T04:02:30+08:00",
    )
    assert not exact_sec.failed, exact_sec.payload
    assert ":30" in exact_sec.payload["analysis_context"]["corrected_datetime"]

    cny_win = run_tool(
        SPECS["ziwei_timing"],
        {
            **base,
            "year_boundary_policy": "lunar_new_year",
            "horoscope_divide": "normal",
            "window_start": "2024-02-10T00:00:00+08:00",
            "window_end": "2024-02-10T00:00:00+08:00",
        },
        include=["yearly_list", "monthly_list"],
    )
    assert not cny_win.failed, cny_win.payload
    assert [row["lunar_year"] for row in cny_win.payload["yearly_list"]] == [2024]
    assert [row["lunar_month"] for row in cny_win.payload["monthly_list"]] == [1]

    out_of_range = run_tool(
        SPECS["ziwei_timing"],
        {
            **base,
            "year_boundary_policy": "lunar_new_year",
            "window_start": "2101-01-01",
            "window_end": "2101-12-31",
        },
    )
    assert out_of_range.failed


def test_mercury_station_transit_finds_ingress_conjunction_and_strict_is_exact() -> (
    None
):
    res = run_tool(
        SPECS["transit_chart"],
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_timezone": "UTC",
            "birth_latitude": 0.0,
            "birth_longitude": -95.13392932,
            "house_system": "equal",
            "transit_bodies": ["mercury"],
            "window_start": "2024-04-01T17:00:00Z",
            "window_end": "2024-04-02T03:00:00Z",
        },
    )
    assert not res.failed, res.payload
    assert len(res.payload["ingresses"]) >= 1
    assert any(ev.get("is_exact") for ev in res.payload["aspect_events"])
    for ev in res.payload["aspect_events"]:
        if ev.get("orb_degrees", 0.0) > 1e-4:
            assert ev.get("is_exact") is False


def test_ephemeris_downgrade_propagation_and_projection_alert_preservation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    empty_home = tmp_path / "empty-home"
    empty_home.mkdir()
    monkeypatch.setenv("FATEBRIDGE_HOME", str(empty_home))
    monkeypatch.setenv("SE_EPHE_PATH", str(empty_home))
    monkeypatch.delenv("FATEBRIDGE_DE440_SOLAR_DIR", raising=False)
    vedic = run_tool(
        SPECS["vedic_chart"],
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_place": "北京",
        },
    )
    assert not vedic.failed, vedic.payload
    assert vedic.payload["run_metadata"]["engine_is_approximate"] is True
    assert vedic.payload["run_metadata"]["ephemeris_model"] == "moshier"

    raw_bazi = execute_with_receipt(
        SPECS["bazi_timing"],
        SPECS["bazi_timing"].request_model(
            gender="male",
            birth_year=1990,
            birth_month=5,
            birth_day=15,
            birth_hour=10,
            birth_place="北京",
        ),
        options=ExecutionOptions(),
    )
    projected = deliver_response(
        raw_bazi,
        spec=SPECS["bazi_timing"],
        fields=["run_metadata.run_id"],
    )
    meta = projected["run_metadata"]
    assert "current_time_frozen" in meta["warnings"]
    assert "clock_timezones" in meta and "as_of" in meta


def test_batch_duplicate_id_and_cli_read_error_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises((ParameterError, ValidationError)):
        BatchRequest.model_validate(
            {
                "calls": [
                    {
                        "id": "same",
                        "tool": "numerology",
                        "arguments": {
                            "birth_year": 1990,
                            "birth_month": 5,
                            "birth_day": 15,
                        },
                    },
                    {
                        "id": "same",
                        "tool": "numerology",
                        "arguments": {
                            "birth_year": 1991,
                            "birth_month": 6,
                            "birth_day": 16,
                        },
                    },
                ]
            }
        )

    out_file = tmp_path / "batch_out.json"
    req_file = tmp_path / "batch_req.json"
    req_file.write_text(
        json.dumps(
            {
                "calls": [
                    {
                        "id": "ok_call",
                        "tool": "numerology",
                        "arguments": {
                            "birth_year": 1990,
                            "birth_month": 5,
                            "birth_day": 15,
                        },
                    },
                    {
                        "id": "bad_call",
                        "tool": "qimen",
                        "arguments": {
                            "analysis_year": 2026,
                            "analysis_month": 5,
                            "analysis_day": 15,
                            "analysis_hour": 10,
                            "use_true_solar_time": True,
                        },
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    code_batch = cli_run(
        ["batch", "--request-file", str(req_file), "--out", str(out_file)]
    )
    _ = capsys.readouterr()
    assert code_batch == 0
    code_read = cli_run(["read", str(out_file), "bad_call", "--format", "json"])
    read_out = capsys.readouterr().out
    assert code_read == 1
    assert json.loads(read_out)["error_code"] == "validation_error"
    code_read_multi = cli_run(
        [
            "read",
            str(out_file),
            "ok_call",
            "bad_call",
            "--fields",
            "life_path",
            "--format",
            "json",
        ]
    )
    multi_out = json.loads(capsys.readouterr().out)
    assert code_read_multi == 0
    assert "life_path" in multi_out["ok_call"]
    assert multi_out["bad_call"]["error_code"] == "validation_error"
    assert multi_out["bad_call"]["error"]

    legacy_dup_file = tmp_path / "legacy_dup.json"
    legacy_dup_file.write_text(
        json.dumps(
            {
                "status": "ok",
                "succeeded": 2,
                "failed": 0,
                "results": [
                    {
                        "id": "same",
                        "tool": "numerology",
                        "ok": True,
                        "result": {"life_path": {"value": 3}},
                    },
                    {
                        "id": "same",
                        "tool": "numerology",
                        "ok": True,
                        "result": {"life_path": {"value": 8}},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    assert (
        cli_run(
            [
                "read",
                str(legacy_dup_file),
                "same",
                "--fields",
                "life_path.value",
                "--format",
                "json",
            ]
        )
        == 0
    )
    same_out = json.loads(capsys.readouterr().out)
    assert same_out["life_path"]["value"] == 3
    assert (
        cli_run(
            [
                "read",
                str(legacy_dup_file),
                "numerology#1",
                "--fields",
                "life_path.value",
                "--format",
                "json",
            ]
        )
        == 0
    )
    second_out = json.loads(capsys.readouterr().out)
    assert second_out["life_path"]["value"] == 8


def test_cli_flags_coordinate_parity_and_strict_type_guards(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = cli_run(
        [
            "lunar_calendar_time",
            "--analysis-year",
            "2026",
            "--analysis-month",
            "5",
            "--analysis-day",
            "15",
            "--analysis-hour",
            "12",
            "--analysis-minute",
            "0",
            "--analysis-timezone",
            "+08:00",
            "--analysis-longitude",
            "1e2",
            "--format",
            "json",
        ]
    )
    cli_payload = json.loads(capsys.readouterr().out)
    assert code == 0
    sdk_payload = fatebridge.run(
        "lunar_calendar_time",
        analysis_year=2026,
        analysis_month=5,
        analysis_day=15,
        analysis_hour=12,
        analysis_minute=0,
        analysis_timezone="+08:00",
        analysis_longitude="1e2",
        format="json",
    )
    assert (
        cli_payload["lunar_calendar"]["solar_datetime"]
        == sdk_payload["lunar_calendar"]["solar_datetime"]
    )

    bad_bool = run_tool(
        SPECS["bazi_birth_chart"],
        {
            "gender": "male",
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": False,
        },
    )
    assert bad_bool.failed

    bad_maya_int = run_tool(
        SPECS["mayan_calendar"],
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "analysis_datetime": 20260601,
        },
    )
    assert bad_maya_int.failed

    bad_maya_digits = run_tool(
        SPECS["mayan_calendar"],
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "analysis_datetime": "20260601",
        },
    )
    assert bad_maya_digits.failed


def test_fengshui_multidoor_order_invariance_and_jyotish_partial_coords() -> None:
    p_east = Placement(object_id="d1", purpose="door", location_direction="east")
    p_west = Placement(object_id="d2", purpose="door", location_direction="west")
    p_bed = Placement(object_id="b1", purpose="bed", location_direction="north")
    p_stove = Placement(object_id="s1", purpose="stove", facing_direction="south")

    res_ew = yangzhai_sanyao("坎", [p_east, p_west, p_bed, p_stove])
    res_we = yangzhai_sanyao("坎", [p_west, p_east, p_bed, p_stove])
    assert res_ew == res_we
    assert res_ew is not None
    assert res_ew["complete_sanyao"] is False
    assert res_ew["status"] == "ambiguous_multiple_roles"
    assert res_ew["ambiguous_roles"] == {"door": ["east", "west"]}

    partial_jyotish = run_tool(
        SPECS["vedic_chart"],
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_longitude": 0.0,
        },
    )
    assert partial_jyotish.failed


def test_hd_503_mayan_proleptic_psychometrics_response_scale_and_taiyi_minute() -> None:
    hd_err = EphemerisSourceError("required_swiss_backend_unavailable").as_result()
    assert hd_err["status_code"] == 503
    assert hd_err["error_code"] == "ephemeris_source_inconsistent"

    assert dreamspell_for_date(1, 1, 1)["kin"] is not None
    assert classic_maya_for_date(1, 1, 1)["long_count"]["formatted"]
    assert dreamspell_for_date(9999, 12, 31)["kin"] is not None
    assert classic_maya_for_date(9999, 12, 31)["long_count"]["formatted"]

    ipip = run_tool(SPECS["ipip_big_five"], {"action": "list_items"})
    assert not ipip.failed, ipip.payload
    assert "response_scale" in ipip.payload
    assert ipip.payload["response_scale"]["1"] == "Very Inaccurate"

    taiyi_missing = run_tool(
        SPECS["taiyi"],
        {
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 6,
            "analysis_hour": 9,
            "calculation_mode": "minute",
        },
    )
    assert taiyi_missing.failed

    jinkou_def = run_tool(
        SPECS["jinkou"],
        {
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 6,
            "analysis_hour": 9,
            "analysis_place": "北京",
            "birth_date": "1990-05-15",
        },
    )
    assert not jinkou_def.failed, jinkou_def.payload
    def_dump = json.dumps(jinkou_def.payload, ensure_ascii=False)
    assert "pdf_page" not in def_dump

    jinkou_audit = run_tool(
        SPECS["jinkou"],
        {
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 6,
            "analysis_hour": 9,
            "analysis_place": "北京",
            "birth_date": "1990-05-15",
        },
        include=["audit"],
    )
    assert not jinkou_audit.failed
    assert jinkou_audit.payload["year_fate"]["natal_branch_source"] == (
        "derived_from_birth_date"
    )

    heluo_pre_lichun = run_tool(
        SPECS["heluo"],
        {
            "gender": "male",
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_place": "北京",
            "window_start": "2024-01-15",
            "window_end": "2024-01-20",
        },
        include=["annual_timeline"],
    )
    assert not heluo_pre_lichun.failed, heluo_pre_lichun.payload
    assert [
        row["year_label"]
        for row in heluo_pre_lichun.payload["heluo_timing"]["annual_rows"]
    ] == [2023]

    canping_pre_lichun = run_tool(
        SPECS["canping"],
        {
            "gender": "male",
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_place": "北京",
            "window_start": "2024-01-15",
            "window_end": "2024-01-20",
        },
        include=["annual_series"],
    )
    assert not canping_pre_lichun.failed, canping_pre_lichun.payload
    assert [
        row["year"] for row in canping_pre_lichun.payload["liunian_series"]["rows"]
    ] == [2023]


def test_batch_default_omit_does_not_poison_full_include_cache_or_hide_moshier(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    subj = {
        "p1": {
            "gender": "male",
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_timezone": "Asia/Shanghai",
            "birth_place": "北京",
        }
    }
    batch_res = fatebridge.batch(
        subjects=subj,
        hoist_shared=False,
        as_of="2026-10-12T02:00:00Z",
        calls=[
            {"id": "c1", "tool": "astrology_chart", "subject": "p1"},
            {"id": "c2", "tool": "astrology_chart", "subject": "p1", "include": ["*"]},
            {"id": "b1", "tool": "bazi_birth_chart", "subject": "p1"},
            {"id": "b2", "tool": "bazi_birth_chart", "subject": "p1", "include": ["*"]},
        ],
        format="json",
    )
    by_id = {row["id"]: row["result"] for row in batch_res["results"]}
    assert "_omitted" not in by_id["c2"]["classical"]
    assert "_omitted" not in by_id["c2"]["planetary_hours"]
    assert "_omitted" not in by_id["b2"]["kongwang"]
    assert len(by_id["b2"]["shensha"]) > 5

    empty_home = tmp_path / "empty-ephe-home"
    empty_home.mkdir()
    monkeypatch.setenv("FATEBRIDGE_HOME", str(empty_home))
    monkeypatch.setenv("SE_EPHE_PATH", str(empty_home))
    monkeypatch.setenv("FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS", "0")
    monkeypatch.delenv("FATEBRIDGE_DE440_SOLAR_DIR", raising=False)
    from fatebridge.application.examples import example_input

    for tool_name in (
        "cross_tradition_timeline",
        "cross_tradition_compatibility",
        "birth_time_rectification",
        "date_window_search",
    ):
        outcome = run_tool(
            SPECS[tool_name],
            example_input(SPECS[tool_name]),
            as_of="2026-10-12T02:00:00Z",
        )
        assert not outcome.failed, (tool_name, outcome.payload)
        meta = outcome.payload["run_metadata"]
        assert meta["engine_is_approximate"] is True, (tool_name, meta)
        assert "approximate_engine" in meta["warnings"], (tool_name, meta)
        assert meta.get("ephemeris_model") in {"moshier", "mixed"}, (tool_name, meta)
