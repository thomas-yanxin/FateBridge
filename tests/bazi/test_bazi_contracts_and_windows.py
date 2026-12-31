"""BaZi and Chinese calendar contract, English schema, compression, window scan, and evidence view tests."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

import fatebridge
from fatebridge.application.batch import BatchRequest, execute_batch
from fatebridge.application.examples import (
    evidence_views,
    example_input,
)
from fatebridge.application.execution import execute_with_receipt
from fatebridge.application.response_delivery import deliver_response
from fatebridge.application.tool_catalog import all_catalog
from fatebridge.core.astro.utc_policy import leap_table

_CHINESE_RE = re.compile(r"[\u4e00-\u9fff]")

BAZI_AND_CALENDAR_TOOLS = [
    "bazi_birth_chart",
    "bazi_compatibility",
    "bazi_source_comparison",
    "bazi_timing",
    "solar_term_timeline",
    "solar_terms_for_year",
    "lunar_calendar_time",
]

NATAL_TOOLS = [
    "bazi_birth_chart",
]

TIMING_SCOPES = [
    "comprehensive",
    "luck_cycles",
    "yearly",
    "monthly",
    "daily",
    "hourly",
]

SPECS = {spec.name: spec for spec in all_catalog()}


def _collect_dict_keys(obj: Any, prefix: str = "$") -> list[str]:
    paths: list[str] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            path = f"{prefix}.{key}"
            paths.append(path)
            paths.extend(_collect_dict_keys(value, path))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            paths.extend(_collect_dict_keys(item, f"{prefix}[{idx}]"))
    return paths


@pytest.mark.parametrize("tool_name", BAZI_AND_CALENDAR_TOOLS)
def test_bazi_and_calendar_tools_have_zero_chinese_dict_keys_and_pass_validation_within_10kib(
    tool_name: str,
) -> None:
    spec = SPECS[tool_name]
    payload = example_input(spec) or {}
    canonical = execute_with_receipt(spec, spec.request_model(**payload))
    default_out = deliver_response(canonical, spec=spec)
    full_out = deliver_response(canonical, spec=spec, include=["*"])

    spec.output_model.model_validate(default_out)
    spec.output_model.model_validate(full_out)

    compact_bytes = len(
        json.dumps(default_out, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
    )
    assert (
        compact_bytes <= 10240
    ), f"{tool_name} default payload exceeded 10 KiB: {compact_bytes} B"

    chinese_keys = [
        p for p in _collect_dict_keys(full_out) if _CHINESE_RE.search(p.split(".")[-1])
    ]
    assert not chinese_keys, f"{tool_name} exposed Chinese dict keys: {chinese_keys}"


@pytest.mark.parametrize("tool_name", NATAL_TOOLS)
def test_bazi_natal_tools_share_unified_root_envelope(tool_name: str) -> None:
    spec = SPECS[tool_name]
    payload = example_input(spec) or {}
    canonical = execute_with_receipt(spec, spec.request_model(**payload))
    full_out = deliver_response(canonical, spec=spec, include=["*"])

    assert full_out["analysis_type"] == tool_name
    assert "bazi_birth" not in full_out
    assert not any(k.endswith("_analysis") for k in full_out)
    assert "coverage" not in full_out

    for expected_root_key in (
        "person_info",
        "four_pillars",
        "day_master",
        "element_distribution",
        "element_seasonal_phase",
        "structure_profile",
        "favorable_elements",
        "avoid_elements",
        "patterns",
        "calendar_context",
    ):
        assert expected_root_key in full_out, f"{tool_name} missing {expected_root_key}"

    if tool_name == "bazi_birth_chart":
        for birth_key in ("three_origins", "taixi", "shensha", "timing_overview"):
            assert birth_key in full_out, f"{tool_name} missing {birth_key}"
        assert isinstance(full_out["timing_overview"]["dayun"]["child_limit"], dict)

    assert set(full_out["element_distribution"]) == {
        "wood",
        "fire",
        "earth",
        "metal",
        "water",
    }
    assert set(full_out["element_seasonal_phase"]) == {
        "wood",
        "fire",
        "earth",
        "metal",
        "water",
    }
    assert full_out["person_info"]["gender"] in {"male", "female", "unknown"}
    assert full_out["day_master"]["strength"] in {"strong", "balanced", "weak"}


@pytest.mark.parametrize("scope", TIMING_SCOPES)
def test_timing_tools_emit_top_level_element_distribution_and_natal_relations(
    scope: str,
) -> None:
    spec = SPECS["bazi_timing"]
    payload = {**(example_input(spec) or {}), "scope": scope}
    if scope == "hourly":
        payload.setdefault("analysis_hour", 12)
    req = spec.request_model(**payload)
    canonical = execute_with_receipt(spec, req)
    full_out = deliver_response(canonical, spec=spec, include=["*"], request=req)

    assert set(full_out["element_distribution"]) == {
        "wood",
        "fire",
        "earth",
        "metal",
        "water",
    }
    assert "detailed_analysis" not in full_out
    if scope == "comprehensive":
        for slot in ("liuyue", "liuri", "liushi"):
            assert "natal_relations" in full_out[slot]
            assert "branch_relations" not in full_out[slot]
        assert "summary" not in full_out


def test_bazi_timing_omit_and_include_projections() -> None:
    spec = SPECS["bazi_timing"]
    payload = example_input(spec) or {}
    req = spec.request_model(**payload)
    canonical = execute_with_receipt(spec, req)

    default_out = deliver_response(canonical, spec=spec, request=req)
    full_out = deliver_response(canonical, spec=spec, include=["*"], request=req)
    projected = deliver_response(
        canonical,
        spec=spec,
        fields=["liunian", "combined_effects"],
        request=req,
    )
    inc_effects = deliver_response(
        canonical, spec=spec, include=["combined_effects"], request=req
    )

    assert "summary" not in default_out
    assert "combined_effects" not in default_out
    assert "interaction_analysis" not in default_out
    assert "combined_effects" in full_out
    assert "interaction_analysis" in full_out
    assert {k for k in projected if k != "run_metadata"} == {
        "liunian",
        "combined_effects",
    }
    if "run_metadata" in projected:
        assert projected["run_metadata"]["engine_is_approximate"] is True
        assert projected["run_metadata"]["ephemeris_model"] == "moshier"
    assert "combined_effects" in inc_effects
    assert "interaction_analysis" not in inc_effects


def test_bazi_monthly_timing_twelve_months_density_and_size_budget() -> None:
    spec = SPECS["bazi_timing"]
    payload = {
        **(example_input(spec) or {}),
        "scope": "monthly",
        "window_start": "2026-02-05",
        "window_end": "2027-02-03",
    }
    canonical = execute_with_receipt(spec, spec.request_model(**payload))

    default_out = deliver_response(canonical, spec=spec)
    full_out = deliver_response(canonical, spec=spec, include=["*"])

    spec.output_model.model_validate(default_out)
    spec.output_model.model_validate(full_out)

    compact_bytes = len(
        json.dumps(default_out, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
    )
    assert (
        compact_bytes <= 18432
    ), f"bazi_monthly_timing(12m window) exceeded 18 KiB: {compact_bytes} B"

    timeline = default_out["monthly_timeline"]
    assert len(timeline) == 12
    for row in timeline:
        assert "element_effects" not in row
        assert "solar_term_window" not in row
        assert "natal_relations" in row
        assert "shensha" in row
        assert set(row["interactions"]) == {"dayun", "liunian"}

    for full_row in full_out["monthly_timeline"]:
        assert "element_effects" in full_row
        assert "solar_term_window" in full_row


def test_range_window_scans_and_hourly_72h_guardrail() -> None:
    hourly_spec = SPECS["bazi_timing"]
    base_hourly = {**(example_input(hourly_spec) or {}), "scope": "hourly"}

    hourly_window_req = hourly_spec.request_model(
        **{
            **base_hourly,
            "window_start": "2026-04-06T08:00:00+08:00",
            "window_end": "2026-04-06T20:00:00+08:00",
        }
    )
    hourly_out = deliver_response(
        execute_with_receipt(hourly_spec, hourly_window_req), spec=hourly_spec
    )
    hourly_spec.output_model.model_validate(hourly_out)
    assert len(hourly_out["hourly_timeline"]) == 13
    assert all("element_effects" not in item for item in hourly_out["hourly_timeline"])

    with pytest.raises(ValidationError) as exc_too_large:
        hourly_spec.request_model(
            **{
                **base_hourly,
                "window_start": "2026-04-06T00:00:00+08:00",
                "window_end": "2026-04-10T00:00:00+08:00",
            }
        )
    assert any(
        err.get("type") == "time_window_too_wide"
        for err in exc_too_large.value.errors()
    )

    daily_spec = SPECS["bazi_timing"]
    base_daily = {**(example_input(daily_spec) or {}), "scope": "daily"}
    daily_out = deliver_response(
        execute_with_receipt(
            daily_spec,
            daily_spec.request_model(
                **{
                    **base_daily,
                    "window_start": "2026-04-06T00:00:00+08:00",
                    "window_end": "2026-04-08T23:59:59+08:00",
                }
            ),
        ),
        spec=daily_spec,
    )
    assert [row["date"] for row in daily_out["daily_timeline"]] == [
        "2026-04-06",
        "2026-04-07",
        "2026-04-08",
        "2026-04-09",
    ]
    assert daily_out["daily_timeline"][-1]["start"].startswith("2026-04-08T23:00:00")

    daily_non_rollover = deliver_response(
        execute_with_receipt(
            daily_spec,
            daily_spec.request_model(
                **{
                    **base_daily,
                    "zi_hour_policy": "night_zi_same_day_next_hour_stem",
                    "window_start": "2026-04-06T00:00:00+08:00",
                    "window_end": "2026-04-08T23:59:59+08:00",
                }
            ),
        ),
        spec=daily_spec,
    )
    assert [row["date"] for row in daily_non_rollover["daily_timeline"]] == [
        "2026-04-06",
        "2026-04-07",
        "2026-04-08",
    ]

    yearly_spec = SPECS["bazi_timing"]
    base_yearly = {**(example_input(yearly_spec) or {}), "scope": "yearly"}
    yearly_out = deliver_response(
        execute_with_receipt(
            yearly_spec,
            yearly_spec.request_model(
                **{
                    **base_yearly,
                    "window_start": "2027-03-01T00:00:00+08:00",
                    "window_end": "2028-12-31T23:59:59+08:00",
                }
            ),
        ),
        spec=yearly_spec,
    )
    assert [row["year"] for row in yearly_out["yearly_timeline"]] == [2027, 2028]


def _clock_analysis(
    zone: str,
    start: str,
    end: str,
    *,
    scope: str = "daily",
    as_of: str = "2025-01-01T00:00:00Z",
    **options: str,
) -> dict:
    return fatebridge.run(
        "bazi_timing",
        {
            "scope": scope,
            "birth_date": "1992-03-08",
            "birth_time": "12:00",
            "birth_timezone": zone,
            "use_true_solar_time": False,
            "window_start": start,
            "window_end": end,
            **options,
        },
        as_of=as_of,
        format="json",
    )


def _clock_timeline(
    zone: str, start: str, end: str, *, scope: str = "daily", **options: str
) -> list[dict]:
    result = _clock_analysis(zone, start, end, scope=scope, **options)
    return result[f"{scope}_timeline"]


def test_gregorian_year_ends_on_last_existing_civil_date() -> None:
    options = {"scope": "yearly", "year_boundary_policy": "gregorian"}
    zone = "Pacific/Kiritimati"
    rows = _clock_timeline(zone, "1995-01-01", "1995-01-01", **options)
    assert [row["year"] for row in rows] == [1995]
    earlier, later = _clock_timeline(zone, "1994-12-30", "1995-01-01", **options)
    assert earlier["end"] == "1994-12-30T23:59:59.999999-10:00"
    assert later["start"] == "1995-01-01T00:00:00+14:00"


@pytest.mark.parametrize(
    ("scope", "layer"), [("yearly", "liunian"), ("monthly", "liuyue")]
)
def test_lichun_timeline_boundary_replays_on_both_sides(scope: str, layer: str) -> None:
    zone = "Asia/Shanghai"
    before, after = _clock_timeline(zone, "2021-02-01", "2021-02-06", scope=scope)
    start = datetime.fromisoformat(after["start"])
    previous = start - timedelta.resolution
    assert datetime.fromisoformat(before["end"]) == (
        start if scope == "monthly" else previous
    )
    assert before["pillar"] != after["pillar"]
    for point, expected in ((previous, before), (start, after)):
        at = point.isoformat()
        result = _clock_analysis(zone, at, at, scope=scope, as_of=at)
        assert result[layer]["pillar"] == expected["pillar"]
        assert [row["pillar"] for row in result[f"{scope}_timeline"]] == [
            expected["pillar"]
        ]


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (
            "2024-10-06T02:31:00+11:00",
            "2024-10-06T02:39:00+11:00",
            [("2024-10-06T02:30:00+11:00", "2024-10-06T02:59:59.999999+11:00")],
        ),
        (
            "2024-04-07T01:55:00+11:00",
            "2024-04-07T01:35:00+10:30",
            [
                ("2024-04-07T01:00:00+11:00", "2024-04-07T01:59:59.999999+11:00"),
                ("2024-04-07T01:30:00+10:30", "2024-04-07T01:59:59.999999+10:30"),
            ],
        ),
    ],
)
def test_hourly_timeline_includes_partial_hours_at_clock_changes(
    start: str, end: str, expected: list[tuple[str, str]]
) -> None:
    rows = _clock_timeline("Australia/Lord_Howe", start, end, scope="hourly")
    assert [(row["start"], row["end"]) for row in rows] == expected


def test_daily_timeline_includes_both_occurrences_of_last_hour() -> None:
    rows = _clock_timeline(
        "America/Santiago",
        "2019-04-06T23:00:00-04:00",
        "2019-04-06T23:59:00-04:00",
        zi_hour_policy="night_zi_same_day_same_hour_stem",
    )
    assert [(row["start"], row["end"]) for row in rows] == [
        ("2019-04-06T00:00:00-03:00", "2019-04-06T23:59:59.999999-04:00")
    ]


def test_daily_timeline_skipped_civil_date_preserves_actual_late_zi() -> None:
    window = ("Pacific/Apia", "2011-12-29", "2011-12-31")
    midnight = _clock_timeline(
        *window, zi_hour_policy="night_zi_same_day_same_hour_stem"
    )
    assert [row["date"] for row in midnight] == ["2011-12-29", "2011-12-31"]
    late_zi = _clock_timeline(*window)
    assert [(row["date"], row["pillar"]) for row in late_zi] == [
        ("2011-12-29", "戊午"),
        ("2011-12-30", "己未"),
        ("2011-12-31", "庚申"),
        ("2012-01-01", "辛酉"),
    ]
    assert late_zi[1]["start"] == "2011-12-29T23:00:00-10:00"
    assert late_zi[1]["end"] == "2011-12-29T23:59:59.999999-10:00"
    assert late_zi[1]["weekday"] == "friday"
    assert late_zi[2]["start"] == "2011-12-31T00:00:00+14:00"


def test_lunar_calendar_time_omits_optional_gender_and_precision_fields() -> None:
    spec = SPECS["lunar_calendar_time"]
    payload = {
        "analysis_year": 2026,
        "analysis_month": 4,
        "analysis_day": 1,
        "analysis_hour": 9,
        "analysis_timezone": "Asia/Shanghai",
        "use_true_solar_time": False,
    }
    canonical = execute_with_receipt(spec, spec.request_model(**payload))
    default_out = deliver_response(canonical, spec=spec)

    assert "gender" not in default_out
    assert "person_info" not in default_out
    assert "civil_point" not in default_out["lunar_calendar"]["previous_jieqi"]
    assert "comparison_policy" not in default_out["lunar_calendar"]["next_jieqi"]


@pytest.mark.parametrize("tool_name", BAZI_AND_CALENDAR_TOOLS)
def test_bazi_and_calendar_evidence_views_work_for_both_include_and_fields(
    tool_name: str,
) -> None:
    spec = SPECS[tool_name]
    views = evidence_views(spec)
    if not views:
        return
    payload = example_input(spec) or {}
    canonical = execute_with_receipt(spec, spec.request_model(**payload))

    for view_name in views:
        if tool_name == "bazi_timing" and view_name == "birth_time_sensitivity":
            view_payload = {**payload, "birth_time_uncertainty_minutes": 30}
        elif tool_name == "bazi_timing" and view_name == "dayun_boundary_ranges":
            view_payload = {
                **{
                    k: v
                    for k, v in payload.items()
                    if k not in {"birth_hour", "birth_minute", "birth_time"}
                },
                "birth_time_unknown": True,
            }
        else:
            view_payload = payload
        view_canonical = (
            execute_with_receipt(spec, spec.request_model(**view_payload))
            if view_payload is not payload
            else canonical
        )
        included = deliver_response(view_canonical, spec=spec, include=[view_name])
        spec.output_model.model_validate(included)
        assert view_name not in (included["run_metadata"].get("omitted_views") or [])
        fields = views[view_name]["fields"]
        if fields and not any("*" in path for path in fields):
            projected = deliver_response(view_canonical, spec=spec, fields=fields)
            spec.output_model.model_validate(projected)
            assert any(k != "run_metadata" for k in projected)


def test_solar_terms_for_year_filtered_supports_audit_view() -> None:
    spec = SPECS["solar_terms_for_year"]
    req = spec.request_model(
        analysis_year=2026, analysis_timezone="Asia/Shanghai", jieqis=["立春", "冬至"]
    )
    canonical = execute_with_receipt(spec, req)

    default_out = deliver_response(canonical, spec=spec, request=req)
    assert list(default_out["run_metadata"]["omitted_views"]) == ["audit"]
    assert all("civil_point" not in term for term in default_out["solar_terms"])

    included = deliver_response(canonical, spec=spec, include=["audit"], request=req)
    assert "audit" not in (included["run_metadata"].get("omitted_views") or [])
    assert "omitted_fields" not in included["run_metadata"]
    assert [term["name"] for term in included["solar_terms"]] == ["立春", "冬至"]
    assert all("civil_point" in term for term in included["solar_terms"])


@pytest.mark.parametrize(
    "year, month, day, term_name, projected",
    [(2021, 12, 21, "冬至", False), (2084, 3, 19, "春分", True)],
)
def test_calendar_term_discloses_future_civil_projection(
    monkeypatch: pytest.MonkeyPatch,
    year: int,
    month: int,
    day: int,
    term_name: str,
    projected: bool,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_SOLAR_TERM_MODEL", "analytic")
    annual_input = {
        "analysis_year": year,
        "analysis_timezone": "Asia/Hong_Kong",
        "jieqis": [term_name],
    }
    lunar_input = {
        "analysis_year": year,
        "analysis_month": month,
        "analysis_day": day,
        "analysis_hour": 12,
        "analysis_timezone": "Asia/Hong_Kong",
        "use_true_solar_time": False,
    }
    for audit in (False, True):
        annual = fatebridge.run(
            "solar_terms_for_year",
            annual_input,
            include=["audit"] if audit else None,
            format="json",
        )
        lunar = fatebridge.run(
            "lunar_calendar_time",
            lunar_input,
            include=["audit", "calendar_basis"] if audit else None,
            format="json",
        )
        term = annual["solar_terms"][0]
        assert term["name"] == term_name
        assert lunar["lunar_calendar"]["next_jieqi"] == term
        if audit:
            assert lunar["calendar_context"]["next_solar_term"] == term
        assert ("civil_point" in term) is audit
        if projected:
            assert term["assumed_tt_minus_utc_seconds"] == pytest.approx(
                32.184 + leap_table()["entries"][-1]["tai_minus_utc_seconds"]
            )
        else:
            assert "assumed_tt_minus_utc_seconds" not in term


def test_bazi_timing_windows_reject_mixed_naive_and_aware_bounds() -> None:
    hourly_spec = SPECS["bazi_timing"]
    base_hourly = {**(example_input(hourly_spec) or {}), "scope": "hourly"}

    with pytest.raises(ValidationError) as exc_info:
        hourly_spec.request_model(
            **{
                **base_hourly,
                "window_start": "2026-02-04T08:00:00",
                "window_end": "2026-02-04T01:00:00Z",
            }
        )
    assert any(
        err.get("type") == "mixed_time_window_timezone"
        for err in exc_info.value.errors()
    )

    aware_req = hourly_spec.request_model(
        **{
            **base_hourly,
            "window_start": "2026-02-04T08:00:00+08:00",
            "window_end": "2026-02-04T01:00:00Z",
        }
    )
    aware_out = deliver_response(
        execute_with_receipt(hourly_spec, aware_req),
        spec=hourly_spec,
        request=aware_req,
    )
    assert len(aware_out["hourly_timeline"]) == 2


def test_execute_batch_covers_bazi_timing_compatibility_and_lunar_calendar_dst() -> (
    None
):
    batch_out = execute_batch(
        SPECS,
        BatchRequest.model_validate(
            {
                "subjects": {
                    "p1": {
                        "name": "Alice",
                        "gender": "female",
                        "birth_year": 1990,
                        "birth_month": 5,
                        "birth_day": 15,
                        "birth_hour": 10,
                        "birth_minute": 30,
                        "birth_timezone": "Asia/Shanghai",
                    },
                    "p2": {
                        "name": "Bob",
                        "gender": "male",
                        "birth_year": 1992,
                        "birth_month": 3,
                        "birth_day": 2,
                        "birth_hour": 8,
                        "birth_minute": 30,
                        "birth_timezone": "Asia/Shanghai",
                    },
                },
                "context": {
                    "analysis_datetime": "2026-04-06T10:00:00+08:00",
                    "analysis_place": "北京",
                },
                "calls": [
                    {
                        "id": "timing_core",
                        "tool": "bazi_timing",
                        "subject": "p1",
                        "fields": ["analysis_context", "four_pillars"],
                    },
                    {
                        "id": "compat",
                        "tool": "bazi_compatibility",
                        "subjects": ["p1", "p2"],
                        "arguments": {"relationship_type": "marriage"},
                    },
                    {
                        "id": "lunar_dst",
                        "tool": "lunar_calendar_time",
                    },
                ],
            }
        ),
    )
    assert batch_out["status"] == "ok", batch_out
    by_id = {row["id"]: row for row in batch_out["results"]}
    assert by_id["timing_core"]["ok"] is True
    timing_res = by_id["timing_core"]["result"]
    assert {k for k in timing_res if k != "run_metadata"} == {
        "analysis_context",
        "four_pillars",
    }
    if "run_metadata" in timing_res:
        assert timing_res["run_metadata"]["engine_is_approximate"] is True
        assert timing_res["run_metadata"]["ephemeris_model"] == "moshier"
    assert by_id["compat"]["ok"] is True
    assert by_id["compat"]["result"]["relationship_type"] == "marriage"
    assert by_id["lunar_dst"]["ok"] is True


def test_english_enum_discriminators_in_timing_dayun_shensha_and_structure() -> None:
    timing_spec = SPECS["bazi_timing"]
    timing_req = timing_spec.request_model(**(example_input(timing_spec) or {}))
    timing_full = deliver_response(
        execute_with_receipt(timing_spec, timing_req),
        spec=timing_spec,
        include=["*"],
        request=timing_req,
    )
    bureaus = [
        rel["bureau"]
        for rel in timing_full["interaction_analysis"]["relations"]
        if "bureau" in rel
    ]
    assert bureaus
    assert all(b in {"wood", "fire", "earth", "metal", "water"} for b in bureaus)

    luck_spec = SPECS["bazi_timing"]
    luck_req = luck_spec.request_model(
        scope="luck_cycles",
        birth_year=2024,
        birth_month=6,
        birth_day=1,
        birth_hour=14,
        birth_timezone="Asia/Shanghai",
        gender="female",
        analysis_year=2026,
        analysis_month=6,
        analysis_day=1,
        birth_time_uncertainty_minutes=30,
    )
    luck_out = deliver_response(
        execute_with_receipt(luck_spec, luck_req),
        spec=luck_spec,
        include=["birth_time_sensitivity"],
        request=luck_req,
    )
    assert luck_out["dayun_timeline"]
    for item in luck_out["dayun_timeline"]:
        assert "start" in item and "end" in item
        assert "start_at" not in item and "end_at" not in item
    directions = [
        event["source"]["direction"]
        for event in luck_out["birth_time_sensitivity"]["dayun_event_analysis"][
            "events"
        ]
        if "direction" in event.get("source", {})
    ]
    assert directions
    assert all(d in {"forward", "backward"} for d in directions)

    birth_spec = SPECS["bazi_birth_chart"]
    birth_req = birth_spec.request_model(**(example_input(birth_spec) or {}))
    birth_full = deliver_response(
        execute_with_receipt(birth_spec, birth_req),
        spec=birth_spec,
        include=["*"],
        request=birth_req,
    )
    for row in birth_full["shensha_triggered"]:
        assert not _CHINESE_RE.search(row["anchor"])
        for hit in row["hits"]:
            assert isinstance(hit, dict)
            assert not any(_CHINESE_RE.search(k) for k in hit)
            if "pillar" in hit:
                assert not _CHINESE_RE.search(hit["pillar"])
            if "kind" in hit:
                assert not _CHINESE_RE.search(hit["kind"])
    for entry in birth_full["shensha"]:
        assert entry["value"] != "未触发"
        assert not entry["value"].startswith(("年柱", "月柱", "日柱", "时柱"))
    for entry in birth_full["three_origins_shensha"]:
        assert not entry["value"].startswith(("胎元", "命宫", "身宫", "胎息"))

    dominant = birth_full["structure_profile"]["dominant_structure"]
    assert dominant["category"] in {
        "hua_qi",
        "zhuan_wang",
        "cong_ge",
        "liang_shen_cheng_xiang",
        "yue_ren_jian_lu",
        "zheng_ge",
    }
    if dominant.get("selection_rule") is not None:
        assert dominant["selection_rule"] in {
            "jian_lu",
            "yue_ren",
            "za_qi_transparent",
            "month_branch_transparent",
            "za_qi_principal",
            "month_branch_principal",
        }


def test_bazi_timing_birth_time_sensitivity_slimming_preserves_decision_entropy() -> (
    None
):
    spec = SPECS["bazi_timing"]
    req = spec.request_model(
        birth_year=2024,
        birth_month=6,
        birth_day=1,
        birth_hour=13,
        birth_minute=5,
        birth_timezone="Asia/Shanghai",
        birth_place="北京",
        gender="female",
        analysis_year=2026,
        analysis_month=6,
        analysis_day=1,
        birth_time_uncertainty_minutes=30,
    )
    canonical = execute_with_receipt(spec, req)
    default_out = deliver_response(canonical, spec=spec, request=req)
    included_out = deliver_response(
        canonical, spec=spec, include=["birth_time_sensitivity"], request=req
    )

    spec.output_model.model_validate(default_out)
    spec.output_model.model_validate(included_out)
    compact_bytes = len(
        json.dumps(default_out, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
    )
    assert compact_bytes <= 10240

    bts_core = default_out["birth_time_sensitivity"]
    for kept_key in (
        "status",
        "status_scope",
        "dayun_assessment_status",
        "boundary_ranges_vary",
        "affected_fields",
        "uncertainty_minutes",
        "unavailable_fields",
        "birth_at_range",
        "pillars_candidates",
        "current_dayun_candidates",
    ):
        assert kept_key in bts_core, kept_key
    for omitted_key in (
        "event_analysis",
        "dayun_event_analysis",
        "dayun_boundary_ranges",
        "sampling_policy",
    ):
        assert omitted_key not in bts_core, omitted_key
        assert omitted_key in included_out["birth_time_sensitivity"], omitted_key

    assert "birth_time_sensitivity" in default_out["run_metadata"]["omitted_views"]
    assert "birth_time_sensitivity" not in (
        included_out["run_metadata"].get("omitted_views") or []
    )


def test_eastern_window_splits_only_at_the_requested_calendar_boundary() -> None:
    common = {
        "birth_timezone": "Asia/Shanghai",
        "birth_place": "北京",
        "birth_longitude": 116.4,
        "gender": "female",
        "use_true_solar_time": False,
    }
    equinox = common | {
        "birth_date": "2024-03-20",
        "birth_time_window": ["11:01", "11:15"],
    }
    bazi = fatebridge.run("bazi_birth_chart", equinox, format="json")
    assert bazi["status"] == "complete"
    assert bazi["four_pillars"]["hour"] == {"stem": "戊", "branch": "午"}
    ziwei = fatebridge.run(
        "ziwei_birth_chart", equinox | {"year_boundary_policy": "lichun"}, format="json"
    )
    assert ziwei["status"] == "complete"
    assert ziwei["ming_gong"]["branch"] == ziwei["shen_gong"]["branch"] == "酉"

    jingzhe = common | {
        "birth_date": "2024-03-05",
        "birth_time_window": ["10:16", "10:30"],
    }
    bazi = fatebridge.run("bazi_birth_chart", jingzhe, format="json")
    assert bazi["coverage"]["boundary_sensitive_pillars"] == ["month"]
    assert {row["month"] for row in bazi["coverage"]["three_pillar_candidates"]} == {
        "丙寅",
        "丁卯",
    }
    ziwei = fatebridge.run(
        "ziwei_birth_chart", jingzhe | {"year_boundary_policy": "lichun"}, format="json"
    )
    assert ziwei["status"] == "complete"

    lichun = common | {
        "birth_date": "2024-02-04",
        "birth_time_window": ["16:20", "16:35"],
    }
    ziwei = fatebridge.run(
        "ziwei_birth_chart", lichun | {"year_boundary_policy": "lichun"}, format="json"
    )
    assert ziwei["status"] == "partial"
    assert "year_stem" in ziwei["coverage"]["boundary_sensitive_fields"]


def test_bazi_monthly_timing_36_months_window() -> None:
    spec = SPECS["bazi_timing"]
    assert (
        spec.request_model.window_policy.compact_badge()
        == "<=120y (luck_cycles<=120y; yearly<=20y; monthly<=36m; daily<=31d; hourly<=72h)"
    )
    base = {**(example_input(spec) or {}), "scope": "monthly"}

    req_36 = spec.request_model(
        **{**base, "window_start": "2026-01-01", "window_end": "2028-11-30"}
    )
    out_36 = deliver_response(
        execute_with_receipt(spec, req_36), spec=spec, request=req_36
    )
    spec.output_model.model_validate(out_36)
    assert len(out_36["monthly_timeline"]) == 36

    req_30m = spec.request_model(
        **{**base, "window_start": "2026-01-01", "window_end": "2028-06-30"}
    )
    out_30m = deliver_response(
        execute_with_receipt(spec, req_30m), spec=spec, request=req_30m
    )
    spec.output_model.model_validate(out_30m)
    assert len(out_30m["monthly_timeline"]) >= 29

    with pytest.raises(ValidationError) as exc_37m:
        spec.request_model(
            **{**base, "window_start": "2026-01-01", "window_end": "2029-01-31"}
        )
    assert any(e["type"] == "time_window_too_wide" for e in exc_37m.value.errors())


def test_wave2_bazi_regressions_strength_dst_duty_windows_and_child_limit() -> None:
    from datetime import datetime
    from fractions import Fraction
    from zoneinfo import ZoneInfo

    import fatebridge
    from fatebridge.core.almanac import get_solar_terms_for_year
    from fatebridge.core.bazi.strength import analyze_elements_and_structure
    from fatebridge.core.bazi.timing import DayunStartResolution

    cong_res = analyze_elements_and_structure(
        {
            "year": ("戊", "申"),
            "month": ("庚", "申"),
            "day": ("甲", "戌"),
            "hour": ("戊", "辰"),
        }
    )
    assert cong_res["structure_profile"]["dominant_structure"]["key"] == "cong_sha"
    assert cong_res["structure_profile"]["dominant_structure"]["label"] == "从杀格"

    dst_gap = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "2024-03-10",
            "birth_time_window": ["01:30", "03:30"],
            "birth_timezone": "America/New_York",
            "gender": "male",
        },
        format="json",
    )
    assert dst_gap["status"] in {"complete", "partial"}
    assert dst_gap["four_pillars"]["day"] is not None

    dst_fold = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "2024-11-03",
            "birth_time_window": ["00:30", "02:30"],
            "birth_timezone": "America/New_York",
            "gender": "female",
        },
        format="json",
    )
    assert dst_fold["status"] in {"complete", "partial"}

    duty_boundary = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "2003-02-06",
            "birth_time_unknown": True,
            "birth_place": "杭州西湖区",
            "gender": "male",
        },
        fields=["intra_month_duty"],
        format="json",
    )
    duty = duty_boundary["intra_month_duty"]
    assert duty["ten_god"] is None
    assert len(duty["selected_ten_god_candidates"]) >= 2

    capped = fatebridge.run(
        "bazi_timing",
        {
            "birth_date": "1990-05-15",
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_place": "北京",
            "gender": "male",
            "scope": "luck_cycles",
            "max_age_years": 35,
        },
        format="json",
    )
    assert all(item["age_range"]["start"] < 35 for item in capped["dayun_timeline"])

    for scope_name in ("monthly", "hourly"):
        clean_win = fatebridge.run(
            "bazi_timing",
            {
                "birth_date": "2024-02-04",
                "birth_time_window": ["10:00", "12:00"],
                "birth_place": "北京",
                "gender": "female",
                "scope": scope_name,
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
                "analysis_hour": 10,
            },
            format="json",
        )
        assert not clean_win["coverage"].get("boundary_sensitive_pillars")
        assert clean_win["element_distribution"] is not None
        assert clean_win["element_effects"] is not None

        lichun_win = fatebridge.run(
            "bazi_timing",
            {
                "birth_date": "2024-02-04",
                "birth_time_window": ["16:00", "17:00"],
                "birth_place": "北京",
                "gender": "female",
                "scope": scope_name,
                "analysis_year": 2026,
                "analysis_month": 5,
                "analysis_day": 15,
                "analysis_hour": 10,
            },
            format="json",
        )
        assert set(lichun_win["coverage"]["boundary_sensitive_pillars"]) >= {
            "year",
            "month",
        }
        assert lichun_win["element_distribution"] is None
        assert lichun_win["element_effects"] is None

    tz = ZoneInfo("Asia/Shanghai")
    birth_dt = datetime(2024, 5, 1, 12, 0, tzinfo=tz)
    term = next(
        t for t in get_solar_terms_for_year(2024, "Asia/Shanghai") if t.name == "立夏"
    )
    res = DayunStartResolution(
        birth=birth_dt,
        target_term=term,
        forward_direction=True,
        year_stem="甲",
        nominal_days=Fraction(23 * 3600 + 59 * 60 + 59, 120 * 86400)
        + Fraction(9, 10 * 120 * 86400),
    )
    cd = res.child_limit_countdown(birth_dt)
    assert cd["minutes"] < 60
    assert cd["hours"] < 24
    assert cd["days"] == 1 and cd["hours"] == 0 and cd["minutes"] == 0
