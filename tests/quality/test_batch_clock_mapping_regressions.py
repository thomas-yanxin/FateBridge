"""Regression tests for batch context/subject clock mapping invariants."""

from __future__ import annotations

from fastapi.testclient import TestClient

import fatebridge
from fatebridge.api import app


def _suzhan_signature(entry: dict[str, object]) -> tuple[object, ...]:
    if not entry["ok"]:
        err = entry["error"]
        assert isinstance(err, dict)
        issues = err.get("issues") or []
        codes = tuple(i.get("code") for i in issues)
        return (False, err["status_code"], err["error_code"], codes)
    cal = entry["result"]["sukuyo"]["calendar"]
    return (
        True,
        cal["input_datetime"],
        cal["lunar_day"],
        cal["natal_su27"],
    )


def _probe_suzhan(
    client: TestClient,
    dt: str,
    dst: str,
    off: str | None,
    hour: int,
    subject: dict[str, object],
    src: str | None = None,
    **edit: object,
) -> dict[str, object]:
    ctx: dict[str, object] = {"analysis_datetime": dt}
    if src is not None:
        ctx["analysis_timezone"] = src
    args: dict[str, object] = {
        "analysis_timezone": dst,
        "analysis_hour": hour,
        **{"analysis_" + k: v for k, v in edit.items()},
    }
    if off is not None:
        args["analysis_utc_offset"] = off
    payload = {
        "context": ctx,
        "subjects": {"s": subject},
        "hoist_shared": False,
        "calls": [
            {
                "tool": "suzhan",
                "subject": "s",
                "arguments": args,
                "include": ["*"],
            }
        ],
    }
    sdk_res = fatebridge.batch(**payload)["results"][0]
    http_resp = client.post("/api/batch", json=payload)
    assert http_resp.status_code == 200
    http_res = http_resp.json()["results"][0]
    assert _suzhan_signature(http_res) == _suzhan_signature(sdk_res)
    return sdk_res


def test_overseas_lunar_prc_alias_window_equivalence_and_isolation() -> None:
    base_sh = {
        "birth_calendar": "lunar",
        "birth_year": 1990,
        "birth_month": 4,
        "birth_day": 21,
        "birth_hour": 10,
        "birth_minute": 30,
        "gender": "male",
        "birth_timezone": "Asia/Shanghai",
    }
    r_sh = fatebridge.run("bazi_birth_chart", base_sh, fields=["four_pillars.day"])
    r_prc = fatebridge.run(
        "bazi_birth_chart",
        {**base_sh, "birth_timezone": "PRC"},
        fields=["four_pillars.day"],
    )
    assert r_sh["four_pillars"]["day"] == r_prc["four_pillars"]["day"]

    ny_exact = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_calendar": "lunar",
            "birth_year": 2024,
            "birth_month": 1,
            "birth_day": 1,
            "birth_hour": 20,
            "birth_minute": 30,
            "gender": "male",
            "birth_timezone": "America/New_York",
        },
        fields=["four_pillars.day"],
    )
    for window in (["20:30", "20:30"], ["20:30", "20:31"]):
        ny_win = fatebridge.run(
            "bazi_birth_chart",
            {
                "birth_calendar": "lunar",
                "birth_year": 2024,
                "birth_month": 1,
                "birth_day": 1,
                "birth_time_window": window,
                "gender": "male",
                "birth_timezone": "America/New_York",
            },
            fields=["four_pillars.day"],
        )
        assert ny_exact["four_pillars"]["day"] == ny_win["four_pillars"]["day"]

    # Ambiguous overseas lunar subject does not break unrelated calls, and valid override rescues it.
    amb_subj = {
        "birth_calendar": "lunar",
        "birth_year": 2024,
        "birth_month": 1,
        "birth_day": 1,
        "birth_time_window": ["10:30", "11:30"],
        "birth_timezone": "America/New_York",
        "gender": "male",
    }
    mixed_batch = fatebridge.batch(
        calls=[
            {"tool": "gua_lookup", "arguments": {"queries": ["乾"]}},
            {
                "tool": "bazi_birth_chart",
                "subject": "amb",
                "arguments": {"birth_place": "北京"},
                "fields": ["person_info.birth_datetime", "four_pillars.day"],
            },
        ],
        subjects={"amb": amb_subj},
    )
    assert mixed_batch["results"][0]["ok"] is True
    assert mixed_batch["results"][1]["ok"] is True
    assert mixed_batch["results"][1]["result"]["person_info"][
        "birth_datetime"
    ].startswith("2024年02月10日")

    def_batch = fatebridge.batch(
        calls=[{"tool": "bazi_birth_chart", "subject": "ny_no_clock"}],
        subjects={
            "ny_no_clock": {
                "birth_calendar": "lunar",
                "birth_year": 2024,
                "birth_month": 1,
                "birth_day": 1,
                "birth_timezone": "America/New_York",
                "gender": "male",
            }
        },
        defaults={"birth_time_window": ["10:30", "11:30"]},
    )
    assert def_batch["results"][0]["ok"] is False
    assert (
        def_batch["results"][0]["error"]["issues"][0]["code"]
        == "ambiguous_overseas_lunar_date_window"
    )

    dst_gap = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_calendar": "lunar",
            "birth_year": 2024,
            "birth_month": 10,
            "birth_day": 3,
            "birth_hour": 11,
            "birth_minute": 30,
            "birth_timezone": "America/New_York",
            "gender": "male",
        },
    )
    assert dst_gap["error_code"] == "validation_error"
    assert dst_gap["issues"][0]["code"] == "nonexistent_overseas_lunar_clock"


def test_equivalent_offsets_and_omitted_default_zero_invariance() -> None:
    with TestClient(app) as client:
        for s_extra in (
            {"birth_time_unknown": True},
            {"birth_time_window": ["00:00", "23:59"]},
        ):
            subj = {"birth_date": "1990-01-10", **s_extra}
            kolkata = [
                _suzhan_signature(
                    _probe_suzhan(client, dt, "Asia/Kolkata", "+05:30", 2, subj)
                )
                for dt in (
                    "2024-07-11T03:15:00+05:30",
                    "2024-07-11T03:45:00+06:00",
                )
            ]
            assert kolkata == [(True, "2024-07-11T02:00:00+05:30", 6, "轸")] * 2

            karachi = [
                _suzhan_signature(
                    _probe_suzhan(client, dt, "Asia/Karachi", "+05:00", 2, subj)
                )
                for dt in (
                    "2024-07-11T03:15:00+05:30",
                    "2024-07-11T03:45:00+06:00",
                )
            ]
            assert karachi == [(True, "2024-07-11T02:00:00+05:00", 6, "轸")] * 2

            defaults = [
                _suzhan_signature(
                    _probe_suzhan(
                        client,
                        "2024-07-11T03:30:00+06:00",
                        "Asia/Kolkata",
                        "+05:30",
                        2,
                        subj,
                        **extra,
                    )
                )
                for extra in ({}, {"minute": 0})
            ]
            assert defaults == [(True, "2024-07-11T02:00:00+05:30", 6, "轸")] * 2

        unc = {"birth_date": "1990-01-10", "birth_time_unknown": True}
        midnight_defaults = [
            _suzhan_signature(
                _probe_suzhan(
                    client,
                    "2024-12-30T23:30:00+05:00",
                    "Asia/Kolkata",
                    "+05:30",
                    23,
                    unc,
                    month=7,
                    **extra,
                )
            )
            for extra in ({}, {"minute": 0})
        ]
        assert midnight_defaults == [(True, "2024-07-30T23:00:00+05:30", 26, "参")] * 2


def test_partial_date_overrides_across_month_and_year_boundaries() -> None:
    unc = {"birth_date": "1990-01-10", "birth_time_unknown": True}
    with TestClient(app) as client:
        for dt, day, expected_dt, expected_lunar in (
            (
                "2024-01-31T23:30:00+05:00",
                30,
                "2024-01-30T23:00:00+05:30",
                (21, "氐"),
            ),
            (
                "2024-12-31T23:30:00+05:00",
                12,
                "2024-12-12T23:00:00+05:30",
                (13, "参"),
            ),
            (
                "2023-02-28T23:30:00+05:00",
                28,
                "2023-02-28T23:00:00+05:30",
                (10, "柳"),
            ),
        ):
            for extra in ({}, {"minute": 0}):
                res = _probe_suzhan(
                    client,
                    dt,
                    "Asia/Kolkata",
                    "+05:30",
                    23,
                    unc,
                    day=day,
                    **extra,
                )
                assert _suzhan_signature(res) == (True, expected_dt, *expected_lunar)

        for edit, expected in (
            ({"month": 7}, (True, "2024-07-31T23:00:00+05:30", 27, "井")),
            ({"year": 2023}, (True, "2023-12-31T23:00:00+05:30", 20, "轸")),
        ):
            for extra in ({}, {"minute": 0}):
                res = _probe_suzhan(
                    client,
                    "2024-12-31T23:30:00+05:00",
                    "Asia/Kolkata",
                    "+05:30",
                    23,
                    unc,
                    **edit,
                    **extra,
                )
                assert _suzhan_signature(res) == expected

        jul11_subj = {"birth_date": "2024-07-11", "birth_time_unknown": True}
        redundant = [
            _suzhan_signature(
                _probe_suzhan(
                    client,
                    "2024-07-11T05:30:00Z",
                    "America/New_York",
                    "-04:00",
                    1,
                    jul11_subj,
                    minute=31,
                    second=0,
                    **extra,
                )
            )
            for extra in ({}, {"year": 2024}, {"month": 7}, {"year": 2024, "month": 7})
        ]
        assert redundant == [(True, "2024-07-11T01:31:00-04:00", 6, "轸")] * 4


def test_dst_rollback_ambiguity_and_exact_projected_clock_invariance() -> None:
    unc = {"birth_date": "1990-01-10", "birth_time_unknown": True}
    with TestClient(app) as client:
        amb_res = _probe_suzhan(
            client,
            "2024-11-03T00:30:00",
            "+05:30",
            "+05:30",
            1,
            unc,
            src="America/New_York",
        )
        assert _suzhan_signature(amb_res) == (
            False,
            400,
            "validation_error",
            ("ambiguous_local_time",),
        )

        exp_res = _probe_suzhan(
            client,
            "2024-11-03T00:30:00-04:00",
            "+05:30",
            "+05:30",
            1,
            unc,
            src="America/New_York",
        )
        assert _suzhan_signature(exp_res) == (
            True,
            "2024-11-03T01:00:00+05:30",
            3,
            "箕",
        )

        # Exact projected clock matches stay invariant across birth dates, representations, and redundant dates.
        for bdate in ("2024-11-03", "1990-01-10"):
            h_subj = {"birth_date": bdate, "birth_time_unknown": True}
            for dt in ("2024-11-02T23:30:00-05:00", "2024-11-03T04:30:00Z"):
                for extra in (
                    {},
                    {"year": 2024},
                    {"month": 11},
                    {"year": 2024, "month": 11},
                ):
                    h_res = _probe_suzhan(
                        client,
                        dt,
                        "America/Havana",
                        None,
                        0,
                        h_subj,
                        minute=30,
                        second=0,
                        **extra,
                    )
                    assert _suzhan_signature(h_res) == (
                        True,
                        "2024-11-03T00:30:00-04:00",
                        3,
                        "箕",
                    )


def test_year_boundary_aliases_and_destination_projection_overflow() -> None:
    unc = {"birth_date": "1990-01-10", "birth_time_unknown": True}
    with TestClient(app) as client:
        for dt, hour, zone, alias in (
            (
                "0001-01-01T00:00:00+10:04:52",
                0,
                "Australia/Sydney",
                "Australia/NSW",
            ),
            (
                "9999-12-31T23:59:59-05:00",
                23,
                "America/New_York",
                "US/Eastern",
            ),
        ):
            sigs = [
                _suzhan_signature(
                    _probe_suzhan(client, dt, zone, None, hour, unc, src=src)
                )
                for src in (zone, alias, None)
            ]
            assert sigs == [(False, 400, "validation_error", ())] * 3

        for dt, off, hour, extra, exp_status, exp_codes in (
            ("0001-01-01T00:30:00Z", "-00:30", 0, {}, 400, ()),
            (
                "0001-01-01T00:30:00Z",
                "-00:30",
                0,
                {"minute": 0},
                422,
                ("datetime_out_of_range",),
            ),
            (
                "9999-12-31T23:30:00Z",
                "+00:30",
                23,
                {},
                422,
                ("datetime_out_of_range",),
            ),
            ("9999-12-31T23:30:00Z", "+00:30", 23, {"minute": 0}, 400, ()),
        ):
            res = _probe_suzhan(client, dt, off, off, hour, unc, **extra)
            assert _suzhan_signature(res) == (
                False,
                exp_status,
                "validation_error",
                exp_codes,
            )

        for subj in (
            {"birth_date": "1990-01-10", "birth_time": "11:22:33"},
            {"birth_date": "1990-01-10"},
        ):
            for dt, off, hour, extra in (
                ("0001-01-01T00:30:00Z", "-00:30", 0, {"minute": 0}),
                ("9999-12-31T23:30:00Z", "+00:30", 23, {}),
            ):
                for off_arg in (off, None):
                    res = _probe_suzhan(client, dt, off, off_arg, hour, subj, **extra)
                    assert _suzhan_signature(res) == (
                        False,
                        422,
                        "validation_error",
                        ("datetime_out_of_range",),
                    )
