"""Regression tests for western natal, relationship, astrocartography, timing, lifespan, and sky calendar."""

from __future__ import annotations

import fatebridge as fb

_BASE_BIRTH = {
    "birth_date": "1990-05-15",
    "birth_time": "10:30",
    "birth_timezone": "Asia/Shanghai",
    "birth_longitude": 116.4,
    "birth_latitude": 39.9,
}

_SECOND_BIRTH = {
    **_BASE_BIRTH,
    "birth_date": "1992-03-02",
    "birth_time": "08:30",
}


def _pair(a: dict[str, object], b: dict[str, object]) -> dict[str, object]:
    return {
        f"{prefix}_{k}": v
        for prefix, person in (("inner", a), ("outer", b))
        for k, v in person.items()
    }


def test_batch_rejects_nonzero_birth_second_when_target_lacks_second() -> None:
    res = fb.batch(
        calls=[
            {
                "tool": "astrocartography",
                "subject": "a",
                "fields": ["person_info.utc_datetime"],
            }
        ],
        subjects={
            "a": {
                **_BASE_BIRTH,
                "birth_time": "10:30:45",
            }
        },
        format="json",
    )
    entry = res["results"][0]
    assert entry["ok"] is False
    assert entry["error"]["issues"][0] == {
        "path": "birth_second",
        "code": "unsupported_birth_second",
    }

    hour_only = fb.batch(
        calls=[
            {
                "tool": "astrocartography",
                "subject": "a",
                "arguments": {"birth_hour": 11},
                "fields": ["person_info.utc_datetime"],
            }
        ],
        subjects={"a": {**_BASE_BIRTH, "birth_time": "10:30:45"}},
        format="json",
    )
    assert hour_only["results"][0]["ok"] is False
    assert (
        hour_only["results"][0]["error"]["issues"][0]["code"]
        == "unsupported_birth_second"
    )

    unk_ovr = fb.batch(
        calls=[
            {
                "tool": "relationship_chart",
                "subjects": ["a", "b"],
                "arguments": {"inner_birth_time_unknown": True},
                "fields": ["status"],
            }
        ],
        subjects={
            "a": {**_BASE_BIRTH, "birth_time": "10:30:45"},
            "b": _SECOND_BIRTH,
        },
        format="json",
    )
    assert unk_ovr["results"][0]["ok"] is True


def test_true_node_extra_body_deduplicated_in_natal_and_acg() -> None:
    base_natal = fb.run(
        "astrology_chart",
        {**_BASE_BIRTH, "node_mode": "true"},
        include=["*"],
        format="json",
    )
    dup_natal = fb.run(
        "astrology_chart",
        {**_BASE_BIRTH, "node_mode": "true", "extra_bodies": ["true_node"]},
        include=["*"],
        format="json",
    )
    assert not [
        a
        for a in dup_natal["aspects"]
        if {a["source"], a["target"]} == {"north_node", "true_node"}
    ]
    assert len(dup_natal["aspects"]) == len(base_natal["aspects"])

    base_acg = fb.run(
        "astrocartography",
        {**_BASE_BIRTH, "node_mode": "true"},
        include=["parans"],
        format="json",
    )
    dup_acg = fb.run(
        "astrocartography",
        {**_BASE_BIRTH, "node_mode": "true", "extra_bodies": ["true_node"]},
        include=["parans"],
        format="json",
    )
    assert len(dup_acg["parans"]) == len(base_acg["parans"])
    assert "true_node" not in dup_acg.get("unavailable_bodies", [])


def test_relationship_repeated_hour_window_sample_count_consistent() -> None:
    dst_party = {
        "birth_date": "2023-11-05",
        "birth_timezone": "America/New_York",
        "birth_time_window": ["01:30", "01:30"],
    }
    res = fb.run(
        "relationship_chart", _pair(dst_party, dst_party), include=["*"], format="json"
    )
    cov = res["coverage"]
    assert cov["inner_sample_count"] == 2
    assert cov["outer_sample_count"] == 2
    assert res["birth_time_window"]["inner"]["sample_count"] == 2
    assert res["birth_time_window"]["outer"]["sample_count"] == 2


def test_relationship_clock_error_preserves_party_prefix() -> None:
    res = fb.run(
        "relationship_chart",
        {**_pair(_BASE_BIRTH, _SECOND_BIRTH), "outer_birth_utc_offset": "+09:00"},
        format="json",
    )
    assert res["error_code"] == "validation_error"
    assert res["issues"][0]["path"] == "outer_birth_utc_offset"

    res_inner = fb.run(
        "relationship_chart",
        {**_pair(_BASE_BIRTH, _SECOND_BIRTH), "inner_birth_utc_offset": "+08:00"},
        format="json",
    )
    assert res_inner["error_code"] == "validation_error"
    assert res_inner["issues"][0]["path"] == "inner_birth_utc_offset"


def test_transit_no_false_grazing_at_orb_local_maximum() -> None:
    res = fb.run(
        "transit_chart",
        {
            **_BASE_BIRTH,
            "analysis_datetime": "2026-10-12T12:00:00+08:00",
            "transit_bodies": ["venus"],
            "window_start": "2026-09-01",
            "window_end": "2026-11-30",
        },
        include=["*"],
        format="json",
    )
    merc_grazing = [e for e in res["grazing_events"] if e["target"] == "mercury"]
    assert merc_grazing == []
    merc_exact = [e for e in res["aspect_events"] if e["target"] == "mercury"]
    assert len(merc_exact) == 2

    sid = fb.run(
        "transit_chart",
        {
            **_BASE_BIRTH,
            "zodiac_type": "sidereal",
            "analysis_datetime": "2026-03-15T12:00:00+08:00",
            "transit_bodies": ["jupiter"],
            "window_start": "2026-02-01",
            "window_end": "2026-04-30",
        },
        include=["*"],
        format="json",
    )
    assert any(
        e["source"] == "jupiter"
        and e["target"] == "neptune"
        and e["aspect"] == "opposition"
        for e in sid["grazing_events"]
    ), sid["grazing_events"]

    sid_shifted = fb.run(
        "transit_chart",
        {
            **_BASE_BIRTH,
            "zodiac_type": "sidereal",
            "analysis_datetime": "2026-03-15T12:00:00+08:00",
            "transit_bodies": ["jupiter"],
            "window_start": "2026-02-01T03:40:00Z",
            "window_end": "2026-04-30T03:40:00Z",
        },
        include=["*"],
        format="json",
    )
    assert any(
        e["source"] == "jupiter"
        and e["target"] == "neptune"
        and e["aspect"] == "opposition"
        for e in sid_shifted["grazing_events"]
    ), sid_shifted["grazing_events"]

    res_shifted = fb.run(
        "transit_chart",
        {
            **_BASE_BIRTH,
            "analysis_datetime": "2026-10-12T12:00:00+08:00",
            "transit_bodies": ["venus"],
            "window_start": "2026-09-01T03:40:00Z",
            "window_end": "2026-11-30T03:40:00Z",
        },
        include=["*"],
        format="json",
    )
    assert [e for e in res_shifted["grazing_events"] if e["target"] == "mercury"] == []


def test_return_window_excludes_prenatal_returns() -> None:
    for kind in ("solar", "lunar"):
        res = fb.run(
            "western_return",
            {
                **_BASE_BIRTH,
                "analysis_datetime": "2026-10-12T12:00:00+08:00",
                "return_type": kind,
                "window_start": "1989-05-01",
                "window_end": "1990-05-16",
            },
            include=["*"],
            format="json",
        )
        assert res["returns_total_count"] == 1
        assert (
            res["returns_in_window"][0]["return_datetime_utc"] >= "1990-05-15T01:30:00"
        )


def test_western_timing_discloses_snapshot_only_for_progression_windows() -> None:
    for tech in ("secondary_progression", "tertiary_progression"):
        res = fb.run(
            "western_timing",
            {
                **_BASE_BIRTH,
                "techniques": [tech],
                "window_start": "2027-01-01",
                "window_end": "2027-01-31",
            },
            include=["*"],
            format="json",
        )
        assert "error_code" not in res
        warnings = res["run_metadata"]["warnings"]
        assert f"window_ignored_for_snapshot_techniques:{tech}" in warnings


def test_lifespan_subperiods_respect_max_age_years() -> None:
    bal = fb.run(
        "western_lifespan_technique",
        {
            **_BASE_BIRTH,
            "technique": "balbillus_periods",
            "max_age_years": 1,
            "window_start": "1996-06-01",
            "window_end": "1996-06-05",
        },
        include=["*"],
        format="json",
    )
    for period in bal["periods"]:
        assert period["start_age_years"] < 1.0
        for sub in period["subperiods"]:
            assert sub["start_age_years"] < 1.0

    bal_max = fb.run(
        "western_lifespan_technique",
        {
            **_BASE_BIRTH,
            "technique": "balbillus_periods",
            "max_age_years": 120,
            "window_start": "2113-01-01",
            "window_end": "2113-12-31",
        },
        include=["*"],
        format="json",
    )
    for period in bal_max["periods"]:
        for sub in period["subperiods"]:
            assert sub["start_age_years"] < 120.0


def test_return_inclusive_birth_instant_accepted_and_preserved() -> None:
    res = fb.run(
        "western_return",
        {
            **_BASE_BIRTH,
            "analysis_datetime": "2026-10-12T12:00:00+08:00",
            "return_type": "solar",
            "window_start": "1990-05-15T01:29:59Z",
            "window_end": "1990-05-15T01:30:00Z",
        },
        include=["*"],
        format="json",
    )
    assert "error_code" not in res
    assert res["returns_total_count"] == 1
    assert res["returns_in_window"][0]["return_datetime_utc"].startswith(
        "1990-05-15T01:30:00"
    )

    after_birth = fb.run(
        "western_return",
        {
            **_BASE_BIRTH,
            "analysis_datetime": "2026-10-12T12:00:00+08:00",
            "return_type": "solar",
            "window_start": "1990-05-15T01:30:00.000001Z",
            "window_end": "1990-05-16T00:00:00Z",
        },
        include=["*"],
        format="json",
    )
    assert after_birth["returns_total_count"] == 0

    b91 = {
        **_BASE_BIRTH,
        "birth_date": "1991-05-13",
        "birth_time": "10:30",
    }
    at_b91 = fb.run(
        "western_return",
        {
            **b91,
            "return_type": "solar",
            "analysis_datetime": "1991-05-13T10:30:00+09:00",
        },
        fields=["return_datetime_utc"],
        format="json",
    )
    assert at_b91["return_datetime_utc"].startswith("1991-05-13T01:30:00"), at_b91
    win_b91 = fb.run(
        "western_return",
        {
            **b91,
            "return_type": "solar",
            "window_start": "1991-05-13T01:29:59Z",
            "window_end": "1991-05-13T01:30:00Z",
        },
        fields=["returns_total_count", "returns_in_window.*.return_datetime_utc"],
        format="json",
    )
    assert win_b91["returns_total_count"] == 1, win_b91
    assert win_b91["returns_in_window"][0]["return_datetime_utc"].startswith(
        "1991-05-13T01:30:00"
    ), win_b91
    after_1s = fb.run(
        "western_return",
        {
            **b91,
            "return_type": "solar",
            "analysis_datetime": "1991-05-13T10:30:01+09:00",
        },
        fields=["return_datetime_utc"],
        format="json",
    )
    assert (
        after_1s["return_datetime_utc"]
        == win_b91["returns_in_window"][0]["return_datetime_utc"]
    ), (
        after_1s,
        win_b91,
    )


def test_sky_calendar_eclipse_when_syzygy_precedes_start_date() -> None:
    res = fb.run(
        "sky_calendar",
        {
            "start_date": "2027-07-19",
            "end_date": "2027-07-19",
            "timezone": "Asia/Shanghai",
            "event_types": ["eclipse"],
        },
        include=["*"],
        format="json",
    )
    assert len(res["events"]) == 1
    assert res["events"][0]["eclipse_body"] == "lunar"

    res_solar = fb.run(
        "sky_calendar",
        {
            "start_date": "2026-08-13",
            "end_date": "2026-08-13",
            "timezone": "Asia/Shanghai",
            "event_types": ["eclipse"],
        },
        include=["*"],
        format="json",
    )
    assert len(res_solar["events"]) == 1
    assert res_solar["events"][0]["eclipse_body"] == "solar"


def test_sky_calendar_deduplicates_bodies() -> None:
    unique = fb.run(
        "sky_calendar",
        {
            "start_date": "2026-03-01",
            "end_date": "2026-03-31",
            "bodies": ["sun", "jupiter"],
        },
        include=["*"],
        format="json",
    )
    dup = fb.run(
        "sky_calendar",
        {
            "start_date": "2026-03-01",
            "end_date": "2026-03-31",
            "bodies": ["sun", "sun", "jupiter", "jupiter"],
        },
        include=["*"],
        format="json",
    )
    assert dup["events_total_count"] == unique["events_total_count"]
    assert dup["events"] == unique["events"]
    assert dup["analysis_context"]["bodies"] == ["sun", "jupiter"]


def test_western_event_chart_brief_discloses_mode_dependent_house_default() -> None:
    brief = fb.discover(tools=["western_event_chart"], detail="brief", format="json")
    tool = brief["tools"][0]
    constraints = " ".join(tool["input"].get("constraints", ()))
    assert "regiomontanus" in constraints
    assert "placidus" in constraints


def test_sky_calendar_enforces_2100_end_date_limit() -> None:
    res = fb.run(
        "sky_calendar",
        {"start_date": "2100-12-31", "end_date": "2101-01-05"},
        format="json",
    )
    assert res["error_code"] == "validation_error"
    assert res["issues"][0]["code"] == "date_out_of_range"
    assert res["issues"][0]["path"] == "end_date"

    res_omit = fb.run(
        "sky_calendar",
        {"start_date": "2100-12-31"},
        format="json",
    )
    assert res_omit["error_code"] == "validation_error"
    assert res_omit["issues"][0]["code"] == "date_out_of_range"
    assert res_omit["issues"][0]["path"] == "end_date"
