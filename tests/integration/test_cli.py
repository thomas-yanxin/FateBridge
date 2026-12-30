"""CLI surface tests — the CLI is built from the same central tool catalog."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from fatebridge.application.execution import result_is_error
from fatebridge.application.tool_catalog import all_catalog
from fatebridge.cli import run
from fatebridge.cli_arguments import _BooleanFlagAction
from fatebridge.core import de440_solar
from fatebridge.core.ephemeris_runtime import has_swiss_data_files


def test_missing_required_flag_emits_json_on_stdout(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(["bazi_birth_chart", "--birth-year", "1990"])
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert code == 2
    assert payload["error_code"] == "usage_error"
    assert "birth" in payload["error"]


def test_result_is_error_uses_shared_envelope() -> None:
    assert result_is_error({"error": "x"}) is True
    assert result_is_error({"ok": 1}) is False


def test_cli_runs_bazi_birth_chart(capsys: pytest.CaptureFixture[str]) -> None:
    code = run(
        [
            "bazi_birth_chart",
            "--birth-year",
            "1990",
            "--birth-month",
            "6",
            "--birth-day",
            "15",
            "--birth-hour",
            "10",
            "--gender",
            "male",
            "--format",
            "json",
        ]
    )
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert code == 0
    assert "four_pillars" in payload
    assert "day_master" in payload
    assert isinstance(payload.get("run_metadata"), dict)


def test_cli_fields_projection_trims_payload(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(
        [
            "bazi_birth_chart",
            "--birth-year",
            "1990",
            "--birth-month",
            "6",
            "--birth-day",
            "15",
            "--birth-hour",
            "10",
            "--gender",
            "male",
            "--fields",
            "four_pillars",
            "--format",
            "json",
        ]
    )
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert code == 0
    assert set(payload) <= {"four_pillars", "run_metadata"}
    assert "four_pillars" in payload
    assert "day_master" not in payload


def test_cli_fields_dotted_subpath_prunes_block(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(
        [
            "bazi_birth_chart",
            "--birth-year",
            "1990",
            "--birth-month",
            "6",
            "--birth-day",
            "15",
            "--birth-hour",
            "10",
            "--gender",
            "male",
            "--fields",
            "day_master",
            "--format",
            "json",
        ]
    )
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert code == 0
    assert set(payload) <= {"day_master", "run_metadata"}
    assert "element" in payload["day_master"]
    assert isinstance(payload.get("run_metadata"), dict)


def test_discover_flat_tool_emits_schema_and_example(
    capsys: pytest.CaptureFixture[str],
) -> None:
    brief_code = run(["discover", "bazi_birth_chart", "--format", "json"])
    brief_payload = json.loads(capsys.readouterr().out)
    assert brief_code == 0
    assert brief_payload["matched_count"] == 1
    assert brief_payload["detail"] == "brief"
    assert len(brief_payload["tools"]) == 1
    brief_info = brief_payload["tools"][0]
    assert brief_info["tool"] == "bazi_birth_chart"
    assert "input" in brief_info and "output_shape" in brief_info
    assert "input_schema" not in brief_info
    assert "birth_year" not in brief_info["input"]["required"]
    assert (
        "provide birth_date or birth_year + birth_month + birth_day"
        in brief_info["input"]["constraints"]
    )

    code = run(["discover", "bazi_birth_chart", "--detail", "full", "--format", "json"])
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert code == 0
    assert payload["matched_count"] == 1
    assert payload["detail"] == "full"
    assert len(payload["tools"]) == 1
    info = payload["tools"][0]
    assert info["tool"] == "bazi_birth_chart"
    assert info["surfaces"]["cli"] is True
    assert info["surfaces"]["rest"] == "/api/bazi/birth-chart"
    assert info["input_schema"]["properties"]["birth_year"]["type"] == "integer"
    date_schema = Draft202012Validator(info["input_schema"])
    assert date_schema.is_valid({"birth_date": "1990-05-15", "birth_time": "10:30"})
    assert date_schema.is_valid({"birth_year": 1990, "birth_month": 5, "birth_day": 15})
    assert not date_schema.is_valid({"birth_year": 1990, "birth_month": 5})
    assert not date_schema.is_valid({"birth_date": None})
    assert not date_schema.is_valid({"birth_date": ""})
    assert "output_schema" not in info
    assert info["cli_example"].startswith("fatebridge bazi_birth_chart")
    assert "--birth-year" in info["cli_example"]

    code_with_out = run(
        [
            "discover",
            "bazi_birth_chart",
            "--detail",
            "full",
            "--include-output-schema",
            "--format",
            "json",
        ]
    )
    assert code_with_out == 0
    info_with_out = json.loads(capsys.readouterr().out)["tools"][0]
    assert isinstance(info_with_out["output_schema"], dict)


def test_discover_required_birth_clock_accepts_time_shorthand(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert (
        run(["discover", "western_timing", "--detail", "full", "--format", "json"]) == 0
    )
    contract = json.loads(capsys.readouterr().out)["tools"][0]
    validator = Draft202012Validator(contract["input_schema"])
    assert validator.is_valid({"birth_date": "1990-05-15", "birth_time": "10:30"})
    assert validator.is_valid({"birth_date": "1990-05-15", "birth_hour": 10})
    assert not validator.is_valid({"birth_date": "1990-05-15"})
    assert not validator.is_valid({"birth_date": "1990-05-15", "birth_time": None})


def test_discover_relationship_tool_lists_shared_surface(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(
        ["discover", "relationship_chart", "--detail", "full", "--format", "json"]
    )
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert code == 0
    assert payload["matched_count"] == 1
    info = payload["tools"][0]
    assert info["tool"] == "relationship_chart"
    assert info["surfaces"]["rest"] == "/api/astrology/relationship-chart"
    assert info["surfaces"]["cli"] is True
    assert info["cli_example"].startswith("fatebridge relationship_chart")


def test_discover_multi_tool_brief_mode_and_lazy_catalog_parity(
    capsys: pytest.CaptureFixture[str],
) -> None:
    import subprocess
    import sys

    from fatebridge.application.tool_catalog import known_tool_names

    assert set(known_tool_names()) == {spec.name for spec in all_catalog()}

    assert (
        run(
            [
                "discover",
                "qimen",
                "liuren",
                "jinkou",
                "--detail",
                "brief",
                "--format",
                "json",
            ]
        )
        == 0
    )
    brief_payload = json.loads(capsys.readouterr().out)
    assert brief_payload["detail"] == "brief"
    assert brief_payload["matched_count"] == 3
    assert [t["tool"] for t in brief_payload["tools"]] == [
        "qimen",
        "liuren",
        "jinkou",
    ]
    first_brief = brief_payload["tools"][0]
    assert "input" in first_brief
    assert "output_shape" in first_brief
    assert "required_fields" not in first_brief
    assert "fields" not in first_brief
    assert "cli_example" not in first_brief
    assert "example_input" not in first_brief
    assert "input_schema" not in first_brief

    assert (
        run(
            [
                "discover",
                "--tools",
                "qimen,liuren",
                "--detail",
                "brief",
                "--format",
                "json",
            ]
        )
        == 0
    )
    csv_payload = json.loads(capsys.readouterr().out)
    assert csv_payload["matched_count"] == 2

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "fatebridge",
            "discover",
            "qimen",
            "liuren",
            "jinkou",
            "--detail",
            "brief",
            "--format",
            "json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    mod_payload = json.loads(proc.stdout)
    assert mod_payload["matched_count"] == 3


def test_discover_unknown_tool_returns_nonzero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(["discover", "no_such_tool"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 2
    assert payload["error_code"] == "unknown_tool"
    assert payload["issues"][0]["code"] == "unknown_tool"
    assert "no_such_tool" in payload["error"]


def test_discover_without_tool_returns_summary_manifest(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(["discover", "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["counts"]["total"] == len(all_catalog())
    assert sum(payload["families"].values()) == len(all_catalog())


def test_cli_validation_error_returns_nonzero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(
        [
            "bazi_birth_chart",
            "--birth-year",
            "1990",
            "--birth-month",
            "13",
            "--birth-day",
            "15",
            "--birth-hour",
            "10",
        ]
    )
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert code == 1
    assert payload["error_code"] == "validation_error"


def test_cli_invalid_input_renders_clean_error_shape(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(
        [
            "bazi_birth_chart",
            "--birth-year",
            "1990",
            "--birth-month",
            "2",
            "--birth-day",
            "31",
            "--birth-hour",
            "10",
        ]
    )
    out = capsys.readouterr().out
    assert code == 1
    payload = json.loads(out)
    assert payload["status_code"] == 422
    assert payload["error_code"] == "validation_error"
    assert payload["issues"] == [
        {
            "path": "birth_date",
            "code": "invalid_calendar_date",
            "message": "无效的公历日期，请核对年、月、日及闰年。",
        }
    ]


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        ([], False),
        (["--flag"], True),
        (["--flag", "true"], True),
        (["--flag", "false"], False),
        (["--flag=false"], False),
        (["--flag", "no"], False),
        (["--no-flag"], False),
    ],
)
def test_bool_flag_accepts_bare_negated_and_explicit_values(
    arguments: list[str], expected: bool
) -> None:
    """One flag supports both shell switch syntax and explicit boolean values."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--flag", dest="flag", action=_BooleanFlagAction, default=False)
    assert parser.parse_args(arguments).flag is expected


def test_cli_bool_flag_explicit_value_runs(capsys: pytest.CaptureFixture[str]) -> None:
    code = run(
        [
            "bazi_birth_chart",
            "--birth-year",
            "2000",
            "--birth-month",
            "12",
            "--birth-day",
            "10",
            "--birth-hour",
            "9",
            "--gender",
            "male",
            "--use-true-solar-time",
            "false",
            "--format",
            "json",
        ]
    )
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert code == 0
    assert not result_is_error(payload)


def test_ipip_ratings_preserve_an_unanswered_interior_slot(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A null rating leaves item 2 unanswered and keeps the next rating on item 3."""
    command = [
        "ipip_big_five",
        "--include",
        "*",
        "--as-of",
        "2026-10-12T02:00:00Z",
        "--format",
        "json",
    ]
    assert run([*command, "--responses", '{"1":5,"3":4}']) == 0
    expected = json.loads(capsys.readouterr().out)
    expected.pop("run_metadata", None)
    assert run([*command, "--ratings", "5", "null", "4"]) == 0
    captured = capsys.readouterr()
    actual = json.loads(captured.out)
    actual.pop("run_metadata", None)
    assert actual == expected
    assert expected["answered_count"] == 2
    assert captured.err == ""


def test_cli_astro_chart_accepts_gender_and_rejects_unknown_flag(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(
        [
            "astrology_chart",
            "--birth-year",
            "2000",
            "--birth-month",
            "12",
            "--birth-day",
            "10",
            "--birth-hour",
            "9",
            "--birth-minute",
            "55",
            "--birth-place",
            "南通",
            "--unknown-flag",
            "male",
        ]
    )
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert code == 2, payload
    assert payload["error_code"] == "usage_error"

    ok_code = run(
        [
            "astrology_chart",
            "--birth-year",
            "2000",
            "--birth-month",
            "12",
            "--birth-day",
            "10",
            "--birth-hour",
            "9",
            "--birth-minute",
            "55",
            "--birth-place",
            "南通",
            "--gender",
            "male",
            "--format",
            "json",
        ]
    )
    ok_payload = json.loads(capsys.readouterr().out)
    assert ok_code == 0, ok_payload
    assert ok_payload.get("planets")


def test_cli_bool_flag_unparseable_value_emits_json_usage_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(
        [
            "bazi_birth_chart",
            "--birth-year",
            "2000",
            "--birth-month",
            "12",
            "--birth-day",
            "10",
            "--birth-hour",
            "9",
            "--use-true-solar-time",
            "maybe",
        ]
    )
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert code == 2
    assert payload["error_code"] == "usage_error"
    assert "true/false" in payload["error"]


def _write(path: Path, text: str) -> str:
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_request_file_supplies_required_and_optional_fields(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    subject = _write(
        tmp_path / "request.json",
        json.dumps(
            {
                "name": "测试甲",
                "gender": "female",
                "birth_year": 1988,
                "birth_month": 8,
                "birth_day": 8,
                "birth_hour": 8,
                "birth_minute": 8,
                "birth_longitude": 120.0,
                "birth_timezone": "Asia/Shanghai",
                "use_true_solar_time": True,
            }
        ),
    )
    code = run(
        [
            "bazi_birth_chart",
            "--request-file",
            subject,
            "--include",
            "*",
            "--format",
            "json",
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["person_info"]["name"] == "测试甲"
    assert payload["person_info"]["gender"] == "female"
    assert payload["time_algorithm"] == "true_solar_time"
    hour = payload["four_pillars"]["hour"]
    assert hour["stem"] + hour["branch"] == "庚辰"


def test_cli_flag_overrides_request_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    subject = _write(
        tmp_path / "s.json",
        json.dumps(
            {
                "gender": "female",
                "birth_year": 1988,
                "birth_month": 8,
                "birth_day": 8,
                "birth_hour": 8,
            }
        ),
    )
    code = run(
        [
            "bazi_birth_chart",
            "--request-file",
            subject,
            "--birth-year",
            "1990",
            "--format",
            "json",
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    year = payload["four_pillars"]["year"]
    assert year["stem"] + year["branch"] == "庚午"


def test_request_file_reused_across_tools(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    subject = _write(
        tmp_path / "s.json",
        json.dumps(
            {
                "gender": "female",
                "birth_year": 1988,
                "birth_month": 8,
                "birth_day": 8,
                "birth_hour": 8,
                "birth_minute": 8,
                "birth_longitude": 120.0,
                "birth_timezone": "Asia/Shanghai",
                "use_true_solar_time": True,
            }
        ),
    )
    code = run(
        [
            "ziwei_birth_chart",
            "--request-file",
            subject,
            "--include",
            "*",
            "--format",
            "json",
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    ming_gong = payload["ming_gong"]["ganzhi"]
    assert isinstance(ming_gong, str) and len(ming_gong) == 2


def test_request_file_missing_path_is_usage_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(["bazi_birth_chart", "--request-file", "/no/such/file.json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 2
    assert payload["error_code"] == "usage_error"


def test_request_file_invalid_json_is_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    subject = _write(tmp_path / "bad.json", "{not valid json")
    code = run(["bazi_birth_chart", "--request-file", subject])
    payload = json.loads(capsys.readouterr().out)
    assert code == 2
    assert payload["error_code"] == "usage_error"


def _full_subject(tmp_path: Path) -> str:
    return _write(
        tmp_path / "request.json",
        json.dumps(
            {
                "name": "测试甲",
                "gender": "female",
                "birth_year": 1988,
                "birth_month": 8,
                "birth_day": 8,
                "birth_hour": 8,
                "birth_minute": 8,
                "birth_longitude": 120.0,
                "birth_timezone": "Asia/Shanghai",
                "use_true_solar_time": True,
            }
        ),
    )


@pytest.mark.parametrize("value", [True, None])
def test_request_file_rejects_unknown_keys_before_calculation(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    value: bool | None,
) -> None:
    subject_path = _full_subject(tmp_path)
    with open(subject_path, encoding="utf-8") as stream:
        subject = json.load(stream)
    subject["birth_huor"] = value
    _write(tmp_path / "request.json", json.dumps(subject))

    def unexpected_calculation(*args, **kwargs):
        pytest.fail("Invalid request keys must fail before any calculation")

    monkeypatch.setattr(
        "fatebridge.application.execution.execute_with_receipt", unexpected_calculation
    )
    code = run(["bazi_birth_chart", "--request-file", subject_path])
    payload = json.loads(capsys.readouterr().out)
    assert code == 1
    assert payload["error_code"] == "validation_error"
    assert len(payload["issues"]) == 1
    issue = payload["issues"][0]
    assert issue["path"] == "birth_huor"
    assert issue["code"] == "extra_forbidden"
    assert issue["message"] == "Extra inputs are not permitted"
    assert issue["constraints"]["suggestions"] == [
        "birth_hour",
        "birth_year",
        "birth_month",
        "birth_second",
        "birth_minute",
    ]
    assert "birth_hour" in issue["constraints"]["allowed_fields"]


@pytest.mark.parametrize(
    "command", ["bazi_birth_chart", "ziwei_birth_chart", "astrology_chart"]
)
def test_full_request_file_remains_reusable_across_current_birth_contracts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    subject_path = _full_subject(tmp_path)
    if command == "astrology_chart":
        with open(subject_path, encoding="utf-8") as stream:
            clock_only = json.load(stream)
        clock_only.pop("gender", None)
        subject_path = _write(tmp_path / "astro_request.json", json.dumps(clock_only))
    args = [command, "--request-file", subject_path, "--format", "json"]
    if command == "astrology_chart":
        args.extend(["--birth-latitude", "30.0"])
    code = run(args)
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert "error_code" not in payload


def test_request_file_rejects_tool_options_not_in_selected_contract(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    subject_path = _full_subject(tmp_path)
    with open(subject_path, encoding="utf-8") as stream:
        subject = json.load(stream)
    subject["house_system"] = "equal_mc"
    _write(tmp_path / "request.json", json.dumps(subject))
    code = run(["bazi_birth_chart", "--request-file", subject_path])
    payload = json.loads(capsys.readouterr().out)
    assert code == 1
    assert len(payload["issues"]) == 1
    issue = payload["issues"][0]
    assert issue["path"] == "house_system"
    assert issue["code"] == "extra_forbidden"
    assert issue["message"] == "Extra inputs are not permitted"
    assert "birth_hour" in issue["constraints"]["allowed_fields"]
    assert "house_system" not in issue["constraints"]["allowed_fields"]
    astro_subject = {k: v for k, v in subject.items() if k != "gender"}
    astro_path = _write(tmp_path / "astro_request.json", json.dumps(astro_subject))
    code = run(
        [
            "astrology_chart",
            "--request-file",
            astro_path,
            "--birth-latitude",
            "30.0",
            "--include",
            "*",
            "--format",
            "json",
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["chart_profile"]["house_system_code"] == 8


def test_cli_default_supports_runtime_projection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    subject = _full_subject(tmp_path)
    as_of = "2026-10-12T12:00:00+08:00"

    assert (
        run(
            [
                "bazi_birth_chart",
                "--request-file",
                subject,
                "--as-of",
                as_of,
                "--format",
                "json",
            ]
        )
        == 0
    )
    standalone_raw = capsys.readouterr().out
    standalone = json.loads(standalone_raw)
    assert "snapshot_text" not in standalone
    assert "runtime" not in standalone["run_metadata"]
    assert "duration_ms" not in standalone["run_metadata"]
    assert "run_id" not in standalone["run_metadata"]
    assert "audit" in standalone["run_metadata"]["omitted_views"]
    assert standalone["run_metadata"]["as_of"] == "2026-10-12T04:00:00Z"
    assert "replay" not in standalone["run_metadata"]

    assert (
        run(
            [
                "bazi_birth_chart",
                "--request-file",
                subject,
                "--as-of",
                as_of,
                "--include",
                "audit",
                "--format",
                "json",
            ]
        )
        == 0
    )
    audited = json.loads(capsys.readouterr().out)
    assert "duration_ms" in audited["run_metadata"]
    assert "audit" not in audited["run_metadata"].get("omitted_views", [])

    assert (
        run(
            [
                "bazi_birth_chart",
                "--request-file",
                subject,
                "--as-of",
                as_of,
                "--fields",
                "run_metadata.as_of",
                "--format",
                "json",
            ]
        )
        == 0
    )
    replay_payload = json.loads(capsys.readouterr().out)
    assert replay_payload["run_metadata"]["as_of"] == "2026-10-12T04:00:00Z"

    assert (
        run(
            [
                "bazi_birth_chart",
                "--request-file",
                subject,
                "--as-of",
                as_of,
                "--fields",
                "day_master",
                "--format",
                "json",
            ]
        )
        == 0
    )
    projected = json.loads(capsys.readouterr().out)
    assert set(projected) == {"day_master", "run_metadata"}

    assert (
        run(
            [
                "bazi_birth_chart",
                "--request-file",
                subject,
                "--as-of",
                as_of,
                "--fields",
                "four_pillars",
                "ten_gods",
                "--format",
                "json",
            ]
        )
        == 0
    )
    expanded = json.loads(capsys.readouterr().out)
    assert expanded["four_pillars"] == standalone["four_pillars"]
    assert expanded["ten_gods"]

    assert (
        run(
            [
                "bazi_birth_chart",
                "--request-file",
                subject,
                "--fields",
                "missing",
            ]
        )
        == 1
    )
    err = json.loads(capsys.readouterr().out)
    assert len(err["issues"]) == 1
    assert err["issues"][0]["path"] == "missing"
    assert err["issues"][0]["code"] == "unknown_projection_path"
    assert err["issues"][0]["constraints"]["available"]


def test_batch_self_description_and_discover_batch(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from fatebridge.application.batch import MAX_BATCH_CALLS, BatchRequest

    assert run(["batch", "--schema"]) == 0
    schema_payload = json.loads(capsys.readouterr().out)
    assert schema_payload["tool"] == "batch"
    assert schema_payload["surfaces"] == {
        "cli": "fatebridge batch",
        "rest": "/api/batch",
        "mcp": "run_batch",
        "python": "fatebridge.batch",
    }
    assert "rest_path" not in schema_payload
    assert "mcp_tool" not in schema_payload
    assert schema_payload["limits"] == {"max_calls": MAX_BATCH_CALLS}
    assert schema_payload["cli_example"] == "fatebridge batch --request-file batch.json"
    assert "calls" in schema_payload["input_schema"]["properties"]
    BatchRequest.model_validate(schema_payload["example_input"])

    assert run(["batch", "--example"]) == 0
    example_payload = json.loads(capsys.readouterr().out)
    assert example_payload == schema_payload["example_input"]

    assert run(["discover", "batch", "--format", "json"]) == 0
    discover_payload = json.loads(capsys.readouterr().out)
    assert discover_payload["matched_count"] == 1
    assert discover_payload["detail"] == "brief"
    batch_brief = discover_payload["tools"][0]
    assert batch_brief["tool"] == "batch"
    assert batch_brief["surfaces"] == schema_payload["surfaces"]
    assert "calls:list[BatchCall]" in batch_brief["input"]["required"]
    assert "subjects:dict[str,SubjectProfile]={}" in batch_brief["input"]["optional"]
    assert {"BatchCall", "SubjectProfile", "AnalysisContext"} <= set(
        batch_brief["input_models"]
    )
    assert {
        "status",
        "as_of",
        "succeeded",
        "failed",
        "results",
        "shared",
    } <= set(batch_brief["output_shape"])
    assert "input_schema" not in batch_brief

    assert (
        run(["discover", "--tool", "batch", "--detail", "full", "--format", "json"])
        == 0
    )
    discover_full_payload = json.loads(capsys.readouterr().out)
    assert discover_full_payload["matched_count"] == 1
    assert discover_full_payload["detail"] == "full"
    batch_full = discover_full_payload["tools"][0]
    assert batch_full["tool"] == "batch"
    assert batch_full["input_schema"] == schema_payload["input_schema"]
    assert batch_full["cli_example"] == schema_payload["cli_example"]
    assert "example_note" not in batch_full

    assert run(["batch"]) == 2
    usage_payload = json.loads(capsys.readouterr().out)
    assert usage_payload["error_code"] == "usage_error"


def test_cli_list_includes_batch_footer_and_preload_stdin(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import io

    from fatebridge.cli_inputs import preload_request

    assert run(["list"]) == 0
    list_out = capsys.readouterr().out
    assert "batch" in list_out
    assert "--schema" in list_out

    monkeypatch.setattr(
        "sys.stdin",
        io.StringIO(
            json.dumps(
                {
                    "birth_year": 1990,
                    "birth_month": 5,
                    "birth_day": 15,
                    "birth_hour": 10,
                    "gender": "male",
                }
            )
        ),
    )
    loaded = preload_request(["bazi_birth_chart", "--request-file", "-"])
    assert loaded is not None and loaded["birth_year"] == 1990


def test_discover_bazi_timing_examples_include_analysis_date_fields(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for tool_name, expected_flags in (
        ("bazi_timing", ("--analysis-year", "--analysis-month", "--analysis-day")),
        ("solar_term_timeline", ("--analysis-year",)),
    ):
        assert run(["discover", tool_name, "--detail", "full", "--format", "json"]) == 0
        info = json.loads(capsys.readouterr().out)["tools"][0]
        assert "analysis_year" in info["example_input"]
        for flag in expected_flags:
            assert flag in info["cli_example"], (tool_name, flag)
    assert run(["discover", "bazi_timing", "--detail", "full", "--format", "json"]) == 0
    timing_info = json.loads(capsys.readouterr().out)["tools"][0]
    assert "analysis_month" in timing_info["example_input"]


@pytest.mark.parametrize("bad_flag", ["--includ", "--fiel", "--as-o"])
def test_cli_rejects_abbreviated_misspelled_flags(
    capsys: pytest.CaptureFixture[str],
    bad_flag: str,
) -> None:
    code = run(["gua_lookup", "--queries", "乾", bad_flag, "*"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 2
    assert payload["error_code"] == "usage_error"
    assert bad_flag in payload["error"]


def test_cli_defaults_to_compact_json_and_supports_pretty_flag(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    batch_file = _write(
        tmp_path / "batch.json",
        json.dumps(
            {
                "as_of": "2026-10-12T02:00:00Z",
                "calls": [
                    {
                        "id": "g1",
                        "tool": "gua_lookup",
                        "arguments": {"queries": ["乾"]},
                        "fields": ["results"],
                    }
                ],
            }
        ),
    )
    commands: list[list[str]] = [
        ["discover", "--format", "json"],
        ["discover", "bazi_birth_chart", "--format", "json"],
        ["discover", "batch", "--format", "json"],
        ["doctor", "--family", "bazi"],
        ["batch", "--schema"],
        ["batch", "--example"],
        ["batch", "--request-file", batch_file, "--format", "json"],
        [
            "gua_lookup",
            "--queries",
            "乾",
            "--as-of",
            "2026-10-12T02:00:00Z",
            "--format",
            "json",
        ],
    ]

    for cmd in commands:
        assert run(cmd) == 0
        compact_out = capsys.readouterr().out.rstrip("\n")
        assert "\n" not in compact_out, cmd
        compact_payload = json.loads(compact_out)
        assert compact_out == json.dumps(
            compact_payload, ensure_ascii=False, separators=(",", ":"), default=str
        ), cmd

        assert run([*cmd, "--pretty"]) == 0
        pretty_out = capsys.readouterr().out.rstrip("\n")
        assert "\n" in pretty_out, cmd
        pretty_payload = json.loads(pretty_out)

        def _strip_volatile(obj: object) -> object:
            if isinstance(obj, dict):
                return {
                    k: _strip_volatile(v)
                    for k, v in obj.items()
                    if k
                    not in {
                        "duration_ms",
                        "total_duration_ms",
                        "generated_at",
                        "run_id",
                    }
                }
            if isinstance(obj, list):
                return [_strip_volatile(item) for item in obj]
            return obj

        assert _strip_volatile(pretty_payload) == _strip_volatile(compact_payload), cmd

    assert run(["--pretty", "doctor", "--family", "bazi"]) == 0
    root_pretty_out = capsys.readouterr().out.rstrip("\n")
    assert "\n" in root_pretty_out
    assert json.loads(root_pretty_out)["ok"] is True


def test_cli_batch_out_manifest_self_contained(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    req_file = _write(
        tmp_path / "batch_dup.json",
        json.dumps(
            {
                "subjects": {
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
                },
                "as_of": "2026-10-12T04:00:00Z",
                "calls": [
                    {
                        "id": "b1",
                        "tool": "bazi_birth_chart",
                        "subject": "p1",
                        "arguments": {"analysis_year": 2025},
                    },
                    {
                        "id": "b2",
                        "tool": "bazi_birth_chart",
                        "subject": "p1",
                        "arguments": {"analysis_year": 2025},
                    },
                ],
            },
            ensure_ascii=False,
        ),
    )

    assert run(["batch", "--request-file", req_file, "--format", "json"]) == 0
    hoisted_payload = json.loads(capsys.readouterr().out)
    assert "shared" in hoisted_payload

    out_file = tmp_path / "nested" / "batch_out.json"
    assert (
        run(
            [
                "batch",
                "--request-file",
                req_file,
                "--out",
                str(out_file),
                "--format",
                "json",
            ]
        )
        == 0
    )
    receipt_raw = capsys.readouterr().out.rstrip("\n")
    assert "\n" not in receipt_raw
    receipt = json.loads(receipt_raw)
    written_bytes = out_file.read_bytes()
    assert written_bytes.endswith(b"\n")
    assert receipt["status"] == "ok"
    assert receipt["output_file"] == str(out_file.resolve())
    assert receipt["output_bytes"] == len(written_bytes)
    expected_warnings = (
        0 if (de440_solar.atlas_available() or has_swiss_data_files()) else 2
    )
    assert receipt["summary"] == {
        "total": 2,
        "ok": 2,
        "failed": 0,
        "skipped": 0,
        "degraded_count": 0,
        "warnings_count": expected_warnings,
        "truncated_count": 0,
    }
    assert len(receipt["calls"]) == 2
    assert all(c["ok"] is True and c["bytes"] > 0 for c in receipt["calls"])
    written_payload = json.loads(written_bytes.decode("utf-8"))
    assert "shared" not in written_payload
    for item in written_payload["results"]:
        assert not any(
            isinstance(val, dict) and "$ref" in val for val in item["result"].values()
        )

    pretty_out = tmp_path / "pretty_out.json"
    assert (
        run(
            [
                "batch",
                "--request-file",
                req_file,
                "--out",
                str(pretty_out),
                "--format",
                "json",
                "--pretty",
            ]
        )
        == 0
    )
    pretty_receipt_raw = capsys.readouterr().out.rstrip("\n")
    assert "\n" in pretty_receipt_raw
    pretty_receipt = json.loads(pretty_receipt_raw)
    assert "dereferenced" not in pretty_receipt
    assert pretty_receipt["output_bytes"] == len(pretty_out.read_bytes())
    assert "\n" in pretty_out.read_text(encoding="utf-8").rstrip("\n")
    assert "shared" not in json.loads(pretty_out.read_text(encoding="utf-8"))

    from fatebridge.application import batch as batch_mod

    orig_execute = batch_mod.execute_batch

    def _mock_execute_batch(specs, req, hoist_shared=True):  # noqa: ANN001, ANN202
        return {
            "status": "partial_error",
            "succeeded": 2,
            "failed": 1,
            "results": [
                {
                    "id": "warn_trunc",
                    "tool": "transit_chart",
                    "ok": True,
                    "result": {
                        "aspect_events_truncated": True,
                        "run_metadata": {"warnings": ["hits_truncated"]},
                    },
                },
                {
                    "id": "nested_trunc",
                    "tool": "western_timing",
                    "ok": True,
                    "result": {
                        "transits": {"aspect_events_truncated": True},
                        "run_metadata": {
                            "warnings": ["current_time_frozen", "hits_truncated"]
                        },
                    },
                },
                {
                    "id": "bad_call",
                    "tool": "unknown_x",
                    "ok": False,
                    "error": {
                        "error": "unknown tool",
                        "error_code": "unknown_tool",
                        "retryable": False,
                    },
                },
            ],
        }

    monkeypatch.setattr(batch_mod, "execute_batch", _mock_execute_batch)
    manifest_out = tmp_path / "manifest_out.json"
    assert (
        run(
            [
                "batch",
                "--request-file",
                req_file,
                "--out",
                str(manifest_out),
                "--format",
                "json",
            ]
        )
        == 0
    )
    partial_receipt = json.loads(capsys.readouterr().out)
    assert partial_receipt["status"] == "partial_error"
    assert partial_receipt["summary"] == {
        "total": 3,
        "ok": 2,
        "failed": 1,
        "skipped": 0,
        "degraded_count": 0,
        "warnings_count": 3,
        "truncated_count": 2,
    }
    assert partial_receipt["calls"][0]["warnings"] == ["hits_truncated"]
    assert partial_receipt["calls"][0]["truncated"] is True
    assert partial_receipt["calls"][1]["warnings"] == [
        "current_time_frozen",
        "hits_truncated",
    ]
    assert partial_receipt["calls"][1]["truncated"] is True
    assert partial_receipt["calls"][2]["error_code"] == "unknown_tool"
    monkeypatch.setattr(batch_mod, "execute_batch", orig_execute)

    bad_req = _write(
        tmp_path / "bad_top.json",
        json.dumps(
            {
                "subjects": {},
                "calls": [{"tool": "bazi_birth_chart", "subject": "missing"}],
            }
        ),
    )
    missing_out = tmp_path / "should_not_exist.json"
    assert run(["batch", "--request-file", bad_req, "--out", str(missing_out)]) == 1
    err_payload = json.loads(capsys.readouterr().out)
    assert err_payload["error_code"] == "validation_error"
    assert not missing_out.exists()


def test_cli_read_resolves_refs_and_projects_fields(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import io

    shared_pillars = {
        "year": {"stem": "庚", "branch": "午"},
        "month": {"stem": "辛", "branch": "巳"},
        "day": {"stem": "庚", "branch": "辰"},
        "hour": {"stem": "辛", "branch": "巳"},
    }
    events = [
        {
            "transiting_body": "jupiter",
            "natal_body": "sun",
            "aspect": "trine",
            "orb_deg": 0.1 * idx,
            "exact_at": f"2026-0{(idx % 9) + 1}-10T08:00:00Z",
        }
        for idx in range(6)
    ]
    hoisted_batch = {
        "status": "partial_error",
        "succeeded": 2,
        "failed": 1,
        "results": [
            {
                "id": "b1",
                "tool": "bazi_birth_chart",
                "ok": True,
                "result": {
                    "four_pillars": {"$ref": "#/shared/four_pillars"},
                    "day_master": {"stem": "庚", "element": "金"},
                },
            },
            {
                "id": "tr",
                "tool": "transit_chart",
                "ok": True,
                "result": {
                    "four_pillars": {"$ref": "#/shared/four_pillars"},
                    "aspect_events": events,
                },
            },
            {
                "id": "bad",
                "tool": "unknown_x",
                "ok": False,
                "error": {
                    "error": "unknown tool",
                    "error_code": "unknown_tool",
                    "retryable": False,
                },
            },
        ],
        "shared": {"four_pillars": shared_pillars},
    }
    batch_file = _write(
        tmp_path / "hoisted_batch.json",
        json.dumps(hoisted_batch, ensure_ascii=False),
    )

    assert run(["read", batch_file, "--format", "json"]) == 0
    all_raw = capsys.readouterr().out.rstrip("\n")
    assert "\n" not in all_raw
    all_out = json.loads(all_raw)
    assert set(all_out) == {"b1", "tr", "bad"}
    assert all_out["b1"]["four_pillars"] == shared_pillars
    assert all_out["tr"]["aspect_events"] == events
    assert all_out["bad"]["error_code"] == "unknown_tool"

    # Default read output is human-readable Markdown
    assert run(["read", batch_file]) == 0
    md_out = capsys.readouterr().out
    assert "b1" in md_out and "tr" in md_out and "unknown_tool" in md_out

    assert (
        run(
            [
                "read",
                batch_file,
                "tr",
                "--fields",
                "aspect_events",
                "--format",
                "json",
                "--pretty",
            ]
        )
        == 0
    )
    tr_raw = capsys.readouterr().out.rstrip("\n")
    assert "\n" in tr_raw
    tr_out = json.loads(tr_raw)
    assert set(tr_out) == {"aspect_events"}
    assert tr_out["aspect_events"] == events

    assert (
        run(
            [
                "read",
                batch_file,
                "b1",
                "tr",
                "--fields",
                "*.four_pillars.year",
                "--format",
                "json",
            ]
        )
        == 0
    )
    multi_out = json.loads(capsys.readouterr().out)
    assert multi_out == {
        "b1": {"four_pillars": {"year": {"stem": "庚", "branch": "午"}}},
        "tr": {"four_pillars": {"year": {"stem": "庚", "branch": "午"}}},
    }

    assert (
        run(
            [
                "read",
                batch_file,
                "b1",
                "tr",
                "--fields",
                "four_pillars",
                "--format",
                "json",
            ]
        )
        == 0
    )
    inner_multi = json.loads(capsys.readouterr().out)
    assert inner_multi == {
        "b1": {"four_pillars": shared_pillars},
        "tr": {"four_pillars": shared_pillars},
    }
    assert (
        run(
            [
                "read",
                batch_file,
                "b1",
                "tr",
                "--fields",
                "day_master",
                "--format",
                "json",
            ]
        )
        == 0
    )
    het_multi = json.loads(capsys.readouterr().out)
    assert het_multi == {
        "b1": {"day_master": {"stem": "庚", "element": "金"}},
        "tr": {},
    }
    assert (
        run(
            [
                "read",
                batch_file,
                "b1",
                "tr",
                "--fields",
                "no_such_field",
                "--format",
                "json",
            ]
        )
        == 1
    )
    multi_err = json.loads(capsys.readouterr().out)
    assert multi_err["error_code"] == "validation_error"
    assert multi_err["issues"][0]["code"] == "unknown_projection_path"

    assert (
        run(
            [
                "read",
                batch_file,
                "b1",
                "tr",
                "--fields",
                "b1.day_master",
                "--format",
                "json",
            ]
        )
        == 0
    )
    outer_prefixed = json.loads(capsys.readouterr().out)
    assert outer_prefixed == {"b1": {"day_master": {"stem": "庚", "element": "金"}}}

    single_tool = {
        "results": [
            {
                "query_text": f"q{i}",
                "hexagram_name": f"hex{i}",
                "binary_code": "111111",
                "trigram_upper": "qian",
            }
            for i in range(4)
        ]
    }
    monkeypatch.setattr(
        "sys.stdin",
        io.StringIO(json.dumps(single_tool, ensure_ascii=False)),
    )
    assert run(["read", "-", "--fields", "results", "--format", "json"]) == 0
    single_out = json.loads(capsys.readouterr().out)
    assert single_out == single_tool

    assert run(["read", batch_file, "missing_id", "--format", "json"]) == 1
    unk_err = json.loads(capsys.readouterr().out)
    assert unk_err["error_code"] == "validation_error"
    assert unk_err["issues"][0]["code"] == "unknown_call_id"
    assert unk_err["issues"][0]["constraints"]["available"] == ["b1", "tr", "bad"]

    assert run(["read", batch_file, "b1", "--fields", "no_such_field"]) == 1
    field_err = json.loads(capsys.readouterr().out)
    assert field_err["error_code"] == "validation_error"
    assert field_err["issues"][0]["code"] == "unknown_projection_path"
    assert "four_pillars" in field_err["issues"][0]["constraints"]["available"]

    single_file = _write(
        tmp_path / "single.json", json.dumps(single_tool, ensure_ascii=False)
    )
    assert run(["read", single_file, "b1"]) == 1
    nonbatch_err = json.loads(capsys.readouterr().out)
    assert nonbatch_err["error_code"] == "validation_error"
    assert nonbatch_err["issues"][0]["code"] == "unsupported_call_id_filter"

    assert run(["read", str(tmp_path / "does_not_exist.json")]) == 2
    missing_err = json.loads(capsys.readouterr().out)
    assert missing_err["error_code"] == "usage_error"


def test_cli_unknown_command_and_discover_rejects_removed_surface_flag(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(["bazi_birth_chat"]) == 2
    err = json.loads(capsys.readouterr().out)
    assert err["error_code"] == "unknown_tool"
    assert err["status_code"] == 404
    assert "bazi_birth_chart" in err["issues"][0]["constraints"]["suggestions"]

    assert run(["discover", "--surface", "python", "--detail", "summary"]) == 2
    surf_err = json.loads(capsys.readouterr().out)
    assert surf_err["error_code"] == "usage_error"

    assert run(["discover", "--detail", "summary", "--format", "json"]) == 0
    disc = json.loads(capsys.readouterr().out)
    assert disc["matched_count"] > 0


def test_cli_help_formatting_across_all_parsers_and_batch_help(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Every parser (root, built-ins, and all 81 tool subcommands) formats help without % crashes."""
    from fatebridge.cli_arguments import build_parser

    root_parser = build_parser(command="__root__")
    root_help = root_parser.format_help()
    assert "--version" in root_help

    subparsers_action = next(
        action
        for action in root_parser._actions
        if isinstance(action, argparse._SubParsersAction)
    )
    builtins = ("list", "discover", "doctor", "batch", "read", "fetch-data")
    for cmd in builtins:
        help_text = subparsers_action.choices[cmd].format_help()
        assert cmd in help_text

    specs = all_catalog()
    assert len(specs) == 66
    for spec in specs:
        tool_parser = build_parser(command=spec.name)
        tool_sub = next(
            action
            for action in tool_parser._actions
            if isinstance(action, argparse._SubParsersAction)
        )
        assert spec.name in tool_sub.choices[spec.name].format_help()

    capsys.readouterr()
    assert run(["batch", "--help"]) == 0
    batch_help = capsys.readouterr().out
    assert "100%" in batch_help
    assert "--out" in batch_help


def test_cli_version_flags(capsys: pytest.CaptureFixture[str]) -> None:
    """Both --version and -V print fatebridge version and exit 0."""
    from fatebridge import __version__ as APP_VERSION

    for flag in ("--version", "-V"):
        capsys.readouterr()
        assert run([flag]) == 0
        out = capsys.readouterr().out.strip()
        assert out == f"fatebridge {APP_VERSION}"


def test_cli_read_consistent_ids_for_omitted_and_duplicate_entries(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """cli read indexes omitted/duplicate IDs identically in full and filtered modes."""
    handcrafted = {
        "status": "ok",
        "succeeded": 3,
        "failed": 0,
        "results": [
            {"id": None, "tool": "gua_lookup", "ok": True, "result": {"n": 0}},
            {"id": "same", "tool": "gua_lookup", "ok": True, "result": {"n": 1}},
            {"id": "same", "tool": "gua_lookup", "ok": True, "result": {"n": 2}},
        ],
    }
    batch_file = _write(tmp_path / "dup_ids.json", json.dumps(handcrafted))

    assert run(["read", batch_file, "--format", "json"]) == 0
    full_out = json.loads(capsys.readouterr().out)
    assert list(full_out) == ["gua_lookup#0", "same", "gua_lookup#2"]
    assert full_out["gua_lookup#0"] == {"n": 0}
    assert full_out["same"] == {"n": 1}
    assert full_out["gua_lookup#2"] == {"n": 2}

    for cid, expected_n in (("gua_lookup#0", 0), ("same", 1), ("gua_lookup#2", 2)):
        assert run(["read", batch_file, cid, "--format", "json"]) == 0
        filtered = json.loads(capsys.readouterr().out)
        assert filtered == {"n": expected_n}


def test_cli_read_audit_and_as_of_parity_with_online(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """cli read --fields audit / run_metadata.as_of / view names match online delivery."""
    import fatebridge

    req_file = _write(
        tmp_path / "req.json",
        json.dumps(
            {
                "subjects": {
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
                },
                "as_of": "2026-10-12T12:00:00+08:00",
                "calls": [
                    {"id": "b1", "tool": "bazi_birth_chart", "subject": "p1"},
                    {
                        "id": "b1_aud",
                        "tool": "bazi_birth_chart",
                        "subject": "p1",
                        "include": ["audit"],
                    },
                    {"id": "bt", "tool": "bazi_timing", "subject": "p1"},
                    {
                        "id": "ac",
                        "tool": "astrology_chart",
                        "subject": "p1",
                        "include": ["*"],
                    },
                ],
            },
            ensure_ascii=False,
        ),
    )
    out_file = tmp_path / "batch_out.json"
    assert run(["batch", "--request-file", req_file, "--out", str(out_file)]) == 0
    capsys.readouterr()

    assert (
        run(
            [
                "read",
                str(out_file),
                "b1",
                "--fields",
                "run_metadata.as_of",
                "--format",
                "json",
            ]
        )
        == 0
    )
    b1_as_of = json.loads(capsys.readouterr().out)
    assert set(b1_as_of) == {"run_metadata"}
    assert b1_as_of["run_metadata"]["as_of"] == "2026-10-12T04:00:00Z"
    online_b1_as_of = fatebridge.run(
        "bazi_birth_chart",
        {
            "gender": "male",
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_timezone": "Asia/Shanghai",
            "birth_place": "北京",
        },
        as_of="2026-10-12T12:00:00+08:00",
        fields=["run_metadata.as_of"],
        format="json",
    )
    assert b1_as_of == online_b1_as_of

    assert run(["read", str(out_file), "b1", "--fields", "audit"]) == 1
    b1_audit_err = json.loads(capsys.readouterr().out)
    assert b1_audit_err["issues"][0]["code"] == "omitted_in_saved_payload"
    assert b1_audit_err["issues"][0]["constraints"]["required_include"] == ["audit"]

    assert (
        run(["read", str(out_file), "b1_aud", "--fields", "audit", "--format", "json"])
        == 0
    )
    b1_aud_full = json.loads(capsys.readouterr().out)
    assert b1_aud_full["run_metadata"]["as_of"] == "2026-10-12T04:00:00Z"
    assert b1_aud_full["run_metadata"]["run_id"]
    assert "analysis_type" in b1_aud_full

    assert (
        run(
            [
                "read",
                str(out_file),
                "ac",
                "--fields",
                "audit",
                "planets.*.id",
                "--format",
                "json",
            ]
        )
        == 0
    )
    ac_union = json.loads(capsys.readouterr().out)
    assert isinstance(ac_union, dict)
    assert len(ac_union["planets"]) == 11
    assert ac_union["planets"][0]["id"] == "sun"
    assert ac_union["planets"][0]["dignity"]["scope"]
    assert ac_union["planets"][7] == {"id": "uranus"}
    assert ac_union["run_metadata"]["run_id"]

    assert (
        run(
            [
                "read",
                str(out_file),
                "b1",
                "bt",
                "--fields",
                "run_metadata.as_of",
                "--format",
                "json",
            ]
        )
        == 0
    )
    multi_as_of = json.loads(capsys.readouterr().out)
    assert multi_as_of["b1"] == online_b1_as_of
    assert multi_as_of["bt"]["run_metadata"]["as_of"] == "2026-10-12T04:00:00Z"

    assert (
        run(
            [
                "read",
                str(out_file),
                "b1_aud",
                "ac",
                "--fields",
                "b1_aud.audit",
                "*.run_metadata.as_of",
                "ac.houses",
                "ac.dignity",
                "--format",
                "json",
            ]
        )
        == 0
    )
    prefixed = json.loads(capsys.readouterr().out)
    assert isinstance(prefixed, dict)
    assert prefixed["b1_aud"]["run_metadata"]["run_id"]
    assert prefixed["b1_aud"]["run_metadata"]["as_of"] == "2026-10-12T04:00:00Z"
    assert "analysis_type" in prefixed["b1_aud"]
    assert "houses" in prefixed["ac"]
    assert prefixed["ac"]["run_metadata"]["as_of"] == "2026-10-12T04:00:00Z"


def test_cli_request_file_missing_business_fields_is_validation_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Missing required business fields in --request-file (file or '-') map to validation_error (exit 1)."""
    import io

    partial_file = _write(tmp_path / "partial.json", json.dumps({"birth_year": 1990}))
    code_file = run(["bazi_birth_chart", "--request-file", partial_file])
    payload_file = json.loads(capsys.readouterr().out)
    assert code_file == 1
    assert payload_file["error_code"] == "validation_error"
    assert any(issue["code"] == "missing" for issue in payload_file["issues"])

    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    code_stdin = run(["bazi_birth_chart", "--request-file", "-"])
    payload_stdin = json.loads(capsys.readouterr().out)
    assert code_stdin == 1
    assert payload_stdin["error_code"] == "validation_error"
    assert any(issue["code"] == "missing" for issue in payload_stdin["issues"])

    code_flag = run(
        ["bazi_birth_chart", "--request-file", partial_file, "--unknown-flag", "1"]
    )
    payload_flag = json.loads(capsys.readouterr().out)
    assert code_flag == 2
    assert payload_flag["error_code"] == "usage_error"
