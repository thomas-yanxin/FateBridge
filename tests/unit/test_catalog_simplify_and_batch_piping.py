"""Unit tests for western_lifespan_technique, bazi_birth_chart consolidation, BirthClockBase ergonomics, and $from batch piping."""

from __future__ import annotations

import json
from typing import get_args

import pytest
from jsonschema import Draft202012Validator

import fatebridge
from fatebridge.application.batch import BatchRequest, execute_batch
from fatebridge.core.requests.astrology import AstroNatalChartRequest
from fatebridge.core.requests.birth import AstroBirthRequest, BirthClockBase
from fatebridge.core.requests.western_lifespan import (
    WesternLifespanTechnique,
    WesternLifespanTechniqueRequest,
)
from fatebridge.services.tool_catalog import all_catalog, get_spec

_ASTRO_BIRTH = {
    "birth_year": 1990,
    "birth_month": 5,
    "birth_day": 15,
    "birth_hour": 10,
    "birth_minute": 30,
    "birth_timezone": "Asia/Shanghai",
    "birth_place": "北京",
    "birth_longitude": 116.4074,
    "birth_latitude": 39.9042,
}

_CANONICAL_PERSON = {
    "name": "测试甲",
    "gender": "male",
    "birth_date": "1990-05-15",
    "birth_hour": 10,
    "birth_minute": 30,
    "birth_timezone": "Asia/Shanghai",
    "birth_place": "北京",
    "birth_longitude": 116.4074,
}


def test_western_lifespan_technique_all_12_techniques_and_harmonic_chart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    catalog_names = {spec.name for spec in all_catalog()}
    assert "western_specialized_chart" in catalog_names
    assert "western_lifespan_technique" in catalog_names
    for old_name in get_args(WesternLifespanTechnique):
        assert old_name not in catalog_names

    spec_chart = get_spec("western_specialized_chart")
    assert spec_chart is not None and spec_chart.intent == ("natal", "timing")
    tech_spec = get_spec("western_lifespan_technique")
    assert tech_spec is not None
    assert tech_spec.rest_path == "/api/astrology/timing/lifespan-technique"

    harm_res = fatebridge.run(
        "western_specialized_chart",
        {**_ASTRO_BIRTH, "chart_kind": "harmonic"},
    )
    assert "error" not in harm_res, harm_res
    assert "harmonic" in harm_res

    for technique in get_args(WesternLifespanTechnique):
        res = fatebridge.run(
            "western_lifespan_technique",
            {**_ASTRO_BIRTH, "technique": technique},
        )
        assert "error" not in res, (technique, res)
        assert "analysis_context" in res
        assert "natal_reference" not in res
        assert "natal_reference" in res["run_metadata"].get("omitted_views", [])


def test_western_lifespan_technique_per_technique_validation_and_omit_views() -> None:
    # Forbidden cross-technique fields
    bad_cases = [
        {"technique": "age_point", "house_system": "placidus"},
        {"technique": "sidereal_progressions", "zodiac_type": "tropical"},
        {"technique": "balbillus_periods", "division": "thirds"},
        {"technique": "persian_directions", "arc_source": "moon"},
        {"technique": "planetary_ages", "window_start": "2025-01-01"},
        {"technique": "triplicity_ruler_periods", "window_end": "2026-01-01"},
        {"technique": "balbillus_periods", "analysis_year": 2026},
        {"technique": "numeric_aspect_periods", "max_age_years": 90.5},
        {"technique": "numeric_aspect_periods", "max_age_years": 150},
        {"technique": "declination_progressions", "orb_limit": 8.0},
        {"technique": "planetary_arc_directions", "max_hits": 1000},
        {
            "technique": "age_point",
            "window_start": "1990-01-01",
            "window_end": "2070-01-01",
        },
        {
            "technique": "planetary_arc_directions",
            "window_start": "2000-01-01",
            "window_end": "2030-01-01",
        },
    ]
    for extra in bad_cases:
        err = fatebridge.run("western_lifespan_technique", {**_ASTRO_BIRTH, **extra})
        assert err["error_code"] == "validation_error", (extra, err)

    # persian_directions allows max_hits up to 2000
    pd_ok = fatebridge.run(
        "western_lifespan_technique",
        {**_ASTRO_BIRTH, "technique": "persian_directions", "max_hits": 600},
    )
    assert "error" not in pd_ok

    # aspects omit_when flips cleanly between persian_directions/age_point and arc/sidereal
    persian_default = fatebridge.run(
        "western_lifespan_technique",
        {**_ASTRO_BIRTH, "technique": "persian_directions"},
    )
    assert "aspects" not in persian_default
    assert "aspects" in persian_default["run_metadata"]["omitted_views"]

    persian_windowed = fatebridge.run(
        "western_lifespan_technique",
        {
            **_ASTRO_BIRTH,
            "technique": "persian_directions",
            "window_start": "2025-01-01",
            "window_end": "2028-12-31",
        },
    )
    assert "aspects" in persian_windowed
    assert "aspects" not in persian_windowed["run_metadata"].get("omitted_views", [])

    arc_default = fatebridge.run(
        "western_lifespan_technique",
        {**_ASTRO_BIRTH, "technique": "planetary_arc_directions"},
    )
    assert "aspects" in arc_default
    assert "positions" not in arc_default

    arc_windowed = fatebridge.run(
        "western_lifespan_technique",
        {
            **_ASTRO_BIRTH,
            "technique": "planetary_arc_directions",
            "window_start": "2025-01-01",
            "window_end": "2027-12-31",
            "max_hits": 20,
        },
    )
    assert "aspects" not in arc_windowed
    assert "aspect_events" in arc_windowed
    assert "aspects" in arc_windowed["run_metadata"]["omitted_views"]

    decl_default = fatebridge.run(
        "western_lifespan_technique",
        {**_ASTRO_BIRTH, "technique": "declination_progressions"},
    )
    assert "parallels" in decl_default

    # Shared batch context with analysis_year does not break non-date lifespan techniques
    batch_res = fatebridge.batch(
        subjects={"p1": _CANONICAL_PERSON},
        context={"analysis_year": 2026, "analysis_month": 6, "analysis_day": 15},
        calls=[
            {
                "id": "bal",
                "tool": "western_lifespan_technique",
                "subject": "p1",
                "arguments": {"technique": "balbillus_periods"},
            },
            {
                "id": "ages",
                "tool": "western_lifespan_technique",
                "subject": "p1",
                "arguments": {"technique": "planetary_ages"},
            },
        ],
    )
    assert batch_res["failed"] == 0, batch_res
    assert batch_res["results"][1]["result"]["active_planet"] is not None
    assert (
        WesternLifespanTechniqueRequest.batch_context_fields(
            {"technique": "balbillus_periods"}
        )
        is not None
    )


def test_bazi_overview_folded_into_compact_bazi_birth_chart() -> None:
    assert get_spec("bazi_overview") is None
    err = fatebridge.run("bazi_overview", _CANONICAL_PERSON)
    assert err["error_code"] == "unknown_tool"

    default_res = fatebridge.run("bazi_birth_chart", _CANONICAL_PERSON)
    assert "error" not in default_res
    default_bytes = len(
        json.dumps(default_res, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
    )
    assert (
        default_bytes <= 3600
    ), f"bazi_birth_chart default size {default_bytes} > 3600"

    # Full output retains all bazi_overview + bazi_birth_chart fields
    full_res = fatebridge.run("bazi_birth_chart", _CANONICAL_PERSON, include=["*"])
    for key in (
        "person_info",
        "four_pillars",
        "day_master",
        "element_distribution",
        "element_seasonal_phase",
        "favorable_elements",
        "avoid_elements",
        "ten_gods",
        "structure_profile",
        "strength_model",
        "intra_month_duty",
        "patterns",
        "calendar_context",
        "three_origins",
        "taixi",
        "kongwang",
        "shensha",
        "timing_overview",
    ):
        assert key in full_res, key

    # Explicit analysis_year un-omits timing_overview automatically
    dated_res = fatebridge.run(
        "bazi_birth_chart", {**_CANONICAL_PERSON, "analysis_year": 2026}
    )
    assert "timing_overview" in dated_res


def test_birth_clock_base_gender_and_birth_date_ergonomics() -> None:
    req = BirthClockBase(**_CANONICAL_PERSON)
    assert (req.birth_year, req.birth_month, req.birth_day) == (1990, 5, 15)
    assert req.gender == "male"
    assert "birth_date" not in req.service_inputs()
    assert "gender" in req.service_inputs()

    astro_req = AstroBirthRequest(**_CANONICAL_PERSON)
    astro_inputs = astro_req.service_inputs()
    assert "gender" not in astro_inputs
    assert "birth_date" not in astro_inputs

    natal_req = AstroNatalChartRequest(**_CANONICAL_PERSON)
    natal_inputs = natal_req.service_inputs()
    assert "gender" not in natal_inputs
    assert "birth_date" not in natal_inputs

    # Same canonical person dict succeeds directly on fatebridge.run across traditions
    for tool_name, extra in (
        ("bazi_birth_chart", {}),
        ("bazi_timing", {}),
        ("ziwei_birth_chart", {}),
        ("astrology_chart", {}),
        ("western_specialized_chart", {"chart_kind": "hellenistic"}),
        ("western_timing", {}),
        ("western_return", {"return_type": "solar"}),
    ):
        res = fatebridge.run(tool_name, {**_CANONICAL_PERSON, **extra})
        assert "error" not in res, (tool_name, res)

    # Rejects conflicts, invalid dates, bad format, and unknown extra fields
    for bad in (
        {**_CANONICAL_PERSON, "birth_year": 1991},
        {**_CANONICAL_PERSON, "birth_month": 6},
        {**_CANONICAL_PERSON, "birth_day": 16},
        {**_CANONICAL_PERSON, "birth_date": "1990/05/15"},
        {**_CANONICAL_PERSON, "birth_date": "1990-02-30"},
        {**_CANONICAL_PERSON, "unknown_extra_key": 1},
    ):
        err = fatebridge.run("astrology_chart", bad)
        assert err["error_code"] == "validation_error", (bad, err)


def test_batch_cross_call_from_piping_and_error_isolation() -> None:
    specs = {spec.name: spec for spec in all_catalog()}

    # 1. Pipe scalar + list-indexed values across calls
    req_ok = BatchRequest.model_validate(
        {
            "calls": [
                {
                    "id": "terms",
                    "tool": "solar_terms_for_year",
                    "arguments": {"analysis_year": 2026},
                },
                {
                    "id": "bazi",
                    "tool": "bazi_birth_chart",
                    "arguments": {
                        "birth_date": {
                            "$from": "terms",
                            "path": "solar_terms.0.datetime_local",
                        },
                        "birth_hour": 10,
                        "birth_place": "北京",
                        "gender": "male",
                    },
                },
            ]
        }
    )
    # Note: datetime_local is ISO datetime; test valid YYYY-MM-DD piping via analysis_date from bazi -> bazi_timing!
    assert req_ok.calls[1].id == "bazi"

    pipe_res = fatebridge.batch(
        subjects={"p1": _CANONICAL_PERSON},
        calls=[
            {
                "id": "chart",
                "tool": "bazi_birth_chart",
                "subject": "p1",
                "arguments": {
                    "analysis_year": 2026,
                    "analysis_month": 6,
                    "analysis_day": 15,
                },
            },
            {
                "id": "yearly",
                "tool": "bazi_timing",
                "subject": "p1",
                "arguments": {
                    "scope": "yearly",
                    "analysis_year": 2026,
                    "analysis_month": 6,
                    "analysis_day": 15,
                    "birth_place": {
                        "$from": "chart",
                        "path": "person_info.birth_place",
                    },
                },
            },
            {
                "id": "terms",
                "tool": "solar_terms_for_year",
                "arguments": {"analysis_year": 2026},
            },
            {
                "id": "lookup_list_pipe",
                "tool": "gua_lookup",
                "arguments": {
                    "queries": [
                        {"$from": "terms", "path": "solar_terms.0.name"},
                    ]
                },
            },
        ],
    )
    # First 3 calls succeed; 4th demonstrates list-element $from resolution (fails on unknown gua name, not $from!)
    by_id = {entry["id"]: entry for entry in pipe_res["results"]}
    assert by_id["chart"]["ok"] is True
    assert by_id["yearly"]["ok"] is True, by_id["yearly"]
    assert by_id["terms"]["ok"] is True
    # Confirm list-element $from actually resolved "小寒" into gua_lookup instead of unresolved_call_reference
    assert by_id["lookup_list_pipe"]["error"][
        "error_code"
    ] != "validation_error" or all(
        issue["code"] != "unresolved_call_reference"
        for issue in by_id["lookup_list_pipe"]["error"].get("issues", [])
    )

    # 2. Successful nested list index piping: solar_terms.0.year? Use bazi_timing(scope=yearly) -> yearly_timeline.0.year!
    chain_res = fatebridge.batch(
        subjects={"p1": _CANONICAL_PERSON},
        calls=[
            {
                "id": "yt",
                "tool": "bazi_timing",
                "subject": "p1",
                "arguments": {
                    "scope": "yearly",
                    "window_start": "2026-01-01",
                    "window_end": "2028-12-31",
                },
            },
            {
                "id": "st",
                "tool": "solar_terms_for_year",
                "arguments": {
                    "analysis_year": {"$from": "yt", "path": "yearly_timeline.0.year"},
                },
            },
        ],
    )
    assert chain_res["status"] == "ok", chain_res
    assert chain_res["failed"] == 0
    assert (
        chain_res["results"][1]["result"]["year"]
        == chain_res["results"][0]["result"]["yearly_timeline"][0]["year"]
    )

    # 3. Forward reference, unknown call ID, missing path, out-of-range index, failed dependency
    err_batch = execute_batch(
        specs,
        BatchRequest.model_validate(
            {
                "calls": [
                    {
                        "id": "fwd",
                        "tool": "solar_terms_for_year",
                        "arguments": {
                            "analysis_year": {"$from": "ok_terms", "path": "year"}
                        },
                    },
                    {
                        "id": "ok_terms",
                        "tool": "solar_terms_for_year",
                        "arguments": {"analysis_year": 2026},
                    },
                    {
                        "id": "bad_id",
                        "tool": "solar_terms_for_year",
                        "arguments": {
                            "analysis_year": {"$from": "nonexistent", "path": "year"}
                        },
                    },
                    {
                        "id": "bad_path",
                        "tool": "solar_terms_for_year",
                        "arguments": {
                            "analysis_year": {
                                "$from": "ok_terms",
                                "path": "solar_terms.999.name",
                            }
                        },
                    },
                    {
                        "id": "bad_shape",
                        "tool": "solar_terms_for_year",
                        "arguments": {"analysis_year": {"$from": "ok_terms"}},
                    },
                    {
                        "id": "will_fail",
                        "tool": "solar_terms_for_year",
                        "arguments": {"analysis_year": 999999},
                    },
                    {
                        "id": "dep_failed",
                        "tool": "solar_terms_for_year",
                        "arguments": {
                            "analysis_year": {"$from": "will_fail", "path": "year"}
                        },
                    },
                ]
            }
        ),
    )
    assert err_batch["status"] == "partial_error"
    assert err_batch["succeeded"] == 1
    assert err_batch["failed"] == 6
    err_by_id = {entry["id"]: entry for entry in err_batch["results"]}
    assert err_by_id["ok_terms"]["ok"] is True
    for ref_fail_id in ("fwd", "bad_id", "bad_path", "bad_shape"):
        issues = err_by_id[ref_fail_id]["error"]["issues"]
        assert issues[0]["code"] == "unresolved_call_reference", (ref_fail_id, issues)
    dep_issues = err_by_id["dep_failed"]["error"]["issues"]
    assert dep_issues[0]["code"] == "dependency_call_failed", dep_issues


@pytest.mark.parametrize(
    ("tool_name", "prefixes"),
    [
        ("bazi_compatibility", ("person1_", "person2_")),
        ("sukuyo_compatibility", ("person1_", "person2_")),
        ("vedic_compatibility", ("person1_", "person2_")),
        ("ziwei_compatibility", ("person1_", "person2_")),
        ("relationship_chart", ("inner_", "outer_")),
    ],
)
def test_pair_birth_date_shorthands_expand_strip_and_reject_conflicts(
    tool_name: str, prefixes: tuple[str, str]
) -> None:
    spec = get_spec(tool_name)
    assert spec is not None
    contract = fatebridge.discover(tool=tool_name, detail="full")["tools"][0]
    validator = Draft202012Validator(contract["input_schema"])
    components = contract["example_input"]
    payload = dict(components)
    expected_dates: dict[str, tuple[int, int, int]] = {}
    for prefix in prefixes:
        y = int(payload.pop(f"{prefix}birth_year"))
        m = int(payload.pop(f"{prefix}birth_month"))
        d = int(payload.pop(f"{prefix}birth_day"))
        expected_dates[prefix] = (y, m, d)
        payload[f"{prefix}birth_date"] = f"{y:04d}-{m:02d}-{d:02d}"

    assert validator.is_valid(components)
    assert validator.is_valid(payload)
    for prefix in prefixes:
        date_field = f"{prefix}birth_date"
        mixed = {name: value for name, value in payload.items() if name != date_field}
        assert not validator.is_valid(mixed)
        for field in ("birth_year", "birth_month", "birth_day"):
            mixed[prefix + field] = components[prefix + field]
        assert validator.is_valid(mixed)

    parsed = spec.request_model(**payload)
    for prefix, (y, m, d) in expected_dates.items():
        assert getattr(parsed, f"{prefix}birth_year") == y
        assert getattr(parsed, f"{prefix}birth_month") == m
        assert getattr(parsed, f"{prefix}birth_day") == d

    service_kwargs = parsed.service_inputs()
    for prefix in prefixes:
        assert f"{prefix}birth_date" not in service_kwargs

    first_prefix = prefixes[0]
    conflict_payload = {
        **payload,
        f"{first_prefix}birth_year": expected_dates[first_prefix][0] + 1,
    }
    err = fatebridge.run(tool_name, conflict_payload)
    assert err["error_code"] == "validation_error", err
    assert err["issues"][0]["code"] == "conflicting_birth_date", err


def test_pair_birth_date_shorthand_end_to_end_and_batch_from_discovery() -> None:
    for tool_name, prefixes in (
        ("bazi_compatibility", ("person1_", "person2_")),
        ("vedic_compatibility", ("person1_", "person2_")),
        ("relationship_chart", ("inner_", "outer_")),
    ):
        spec = get_spec(tool_name)
        assert spec is not None
        payload = dict(
            fatebridge.discover(tool=tool_name, detail="full")["tools"][0][
                "example_input"
            ]
        )
        for prefix in prefixes:
            y = int(payload.pop(f"{prefix}birth_year"))
            m = int(payload.pop(f"{prefix}birth_month"))
            d = int(payload.pop(f"{prefix}birth_day"))
            payload[f"{prefix}birth_date"] = f"{y:04d}-{m:02d}-{d:02d}"
        out = fatebridge.run(tool_name, payload)
        assert "error" not in out, (tool_name, out)

    batch_summary = fatebridge.discover(tool="batch", detail="summary")["tools"][0]
    assert "$from" in batch_summary["summary"]

    batch_full = fatebridge.discover(tool="batch", detail="full")["tools"][0]
    assert "$from" in batch_full["summary"]
    call_props = batch_full["input_schema"]["$defs"]["BatchCall"]["properties"]
    assert "$from" in call_props["arguments"]["description"]


def test_subject_mapping_window_suzhan_override_and_hd_partner_guards() -> None:
    # 1. Optional-hour tools without birth_time_window support must return birth_time_window_unsupported
    win_subj = {
        "p1": {
            "birth_date": "1990-02-04",
            "birth_time_window": ["07:00", "09:00"],
            "birth_place": "北京",
            "gender": "male",
        }
    }
    res_unsupported = fatebridge.batch(
        [
            {"id": "cp", "tool": "canping", "subject": "p1"},
            {"id": "mg", "tool": "fengshui_minggua", "subject": "p1"},
        ],
        subjects=win_subj,
    )
    assert res_unsupported["status"] == "error"
    for item in res_unsupported["results"]:
        assert item["ok"] is False
        assert item["error"]["issues"][0]["code"] == "birth_time_window_unsupported"

    # 2. suzhan (optional analysis_hour, birth_date_only) must accept birth_time_unknown=True subject
    unk_subj = {
        "p1": {
            "birth_date": "1990-05-15",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "gender": "male",
        }
    }
    res_suzhan = fatebridge.batch(
        [{"id": "sz", "tool": "suzhan", "subject": "p1"}],
        subjects=unk_subj,
    )
    assert res_suzhan["status"] == "ok", res_suzhan

    # 3. call.arguments birth_date cleanly overrides subject birth_year/month/day
    base_subj = {
        "p1": {
            "birth_date": "1990-05-15",
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_place": "北京",
            "gender": "male",
        }
    }
    res_override = fatebridge.batch(
        [
            {
                "id": "bz",
                "tool": "bazi_birth_chart",
                "subject": "p1",
                "arguments": {"birth_date": "1991-06-20"},
            }
        ],
        subjects=base_subj,
    )
    assert res_override["status"] == "ok", res_override
    assert (
        "1991年06月20日"
        in res_override["results"][0]["result"]["person_info"]["birth_datetime"]
    )

    # 4. human_design partner with unknown/window time raises structured subjects.1 error
    hd_err = fatebridge.batch(
        [{"id": "hd", "tool": "human_design", "subjects": ["timed", "unk"]}],
        subjects={
            "timed": {
                "birth_date": "1990-05-15",
                "birth_hour": 10,
                "birth_place": "北京",
            },
            "unk": {
                "birth_date": "1992-03-02",
                "birth_time_unknown": True,
                "birth_place": "北京",
            },
        },
    )
    assert hd_err["status"] == "error"
    issue = hd_err["results"][0]["error"]["issues"][0]
    assert issue["path"] == "subjects.1"
    assert issue["code"] == "birth_time_unknown_unsupported"


def test_batch_from_omitted_view_partial_defaults_and_explicit_seed_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fatebridge.application.execution as exec_mod

    # 1. $from referencing an omitted view gives omitted_view + required_include hint
    omitted_ref = fatebridge.batch(
        [
            {
                "id": "bz",
                "tool": "bazi_birth_chart",
                "arguments": {
                    "birth_date": "1990-05-15",
                    "birth_hour": 10,
                    "birth_place": "北京",
                },
            },
            {
                "id": "lt",
                "tool": "lunar_calendar_time",
                "arguments": {
                    "analysis_datetime": {
                        "$from": "bz",
                        "path": "calendar_context.solar_datetime",
                    }
                },
            },
        ]
    )
    assert omitted_ref["failed"] == 1
    omitted_issue = omitted_ref["results"][1]["error"]["issues"][0]
    assert omitted_issue["constraints"]["omitted_view"] == "calendar_basis"
    assert omitted_issue["constraints"]["required_include"] == ["calendar_basis"]

    # 2. $from reading null from a status="partial" upstream reports partial_dependency_value
    partial_ref = fatebridge.batch(
        [
            {
                "id": "l2s",
                "tool": "lunar_to_solar",
                "arguments": {"lunar_year": 1995, "lunar_month": 8, "lunar_day": 15},
            },
            {
                "id": "bz",
                "tool": "bazi_birth_chart",
                "arguments": {
                    "birth_date": {"$from": "l2s", "path": "solar_date"},
                    "birth_hour": 9,
                },
            },
        ]
    )
    assert partial_ref["failed"] == 1
    partial_issue = partial_ref["results"][1]["error"]["issues"][0]
    assert partial_issue["code"] == "partial_dependency_value"
    assert len(partial_issue["constraints"]["candidates"]) == 2

    # 3. $from in defaults is rejected clearly
    bad_defaults = fatebridge.batch(
        [{"id": "bz", "tool": "bazi_birth_chart"}],
        defaults={"birth_date": {"$from": "other", "path": "solar_date"}},
    )
    assert bad_defaults["error_code"] == "validation_error"
    assert bad_defaults["issues"][0]["code"] == "unsupported_reference_in_defaults"

    # 4. Explicit deterministic seed hits business_cache in execute_batch
    call_count = 0
    orig_invoke = exec_mod.invoke_validated_service

    def _counting_invoke(spec, request, **kwargs):
        nonlocal call_count
        if spec.name == "liuyao":
            call_count += 1
        return orig_invoke(spec, request, **kwargs)

    monkeypatch.setattr(exec_mod, "invoke_validated_service", _counting_invoke)
    seeded = fatebridge.batch(
        [
            {
                "id": "ly1",
                "tool": "liuyao",
                "arguments": {
                    "seed": 42,
                    "analysis_year": 2026,
                    "analysis_month": 5,
                    "analysis_day": 15,
                    "analysis_hour": 10,
                    "analysis_minute": 0,
                    "analysis_timezone": "+08:00",
                    "analysis_latitude": 39.9042,
                    "analysis_longitude": 116.4074,
                },
            },
            {
                "id": "ly2",
                "tool": "liuyao",
                "arguments": {
                    "seed": 42,
                    "analysis_year": 2026,
                    "analysis_month": 5,
                    "analysis_day": 15,
                    "analysis_hour": 10,
                    "analysis_minute": 0,
                    "analysis_timezone": "+08:00",
                    "analysis_latitude": 39.9042,
                    "analysis_longitude": 116.4074,
                },
            },
        ]
    )
    assert seeded["status"] == "ok", seeded
    assert call_count == 1
