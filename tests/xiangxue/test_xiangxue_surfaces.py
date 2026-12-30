"""4-surface, discovery, and batch integration tests for face_reading and palm_reading."""

from __future__ import annotations

import json

import pytest
from fastmcp import Client

import fatebridge
from fatebridge.cli import run as cli_run
from tests.support.transports import cached_mcp_app, rest


def test_discovery_finds_face_and_palm_reading() -> None:
    """Natural Chinese/English queries surface face_reading and palm_reading."""
    face_res = fatebridge.discover(q="面相", format="json")
    assert "face_reading" in {row["tool"] for row in face_res["tools"]}

    palm_res = fatebridge.discover(q="手相", format="json")
    assert "palm_reading" in {row["tool"] for row in palm_res["tools"]}

    fam_res = fatebridge.discover(family="xiangxue", detail="brief", format="json")
    assert {row["tool"] for row in fam_res["tools"]} == {
        "face_reading",
        "palm_reading",
    }


def test_four_surface_parity_and_batch_integration(rest, tmp_path, capsys) -> None:
    """REST, MCP, SDK, CLI, and batch share identical deterministic outputs."""
    face_payload = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "gender": "male",
        "analysis_year": 2026,
        "analysis_month": 5,
        "analysis_day": 20,
        "three_divisions": {"upper": 68, "middle": 70, "lower": 66},
        "complexion": {"color": "chi_red", "luster": "luminous"},
    }
    palm_payload = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "gender": "male",
        "dominant_hand": "right",
        "analysis_year": 2026,
        "palm_geometry": {
            "palm_length": 10.2,
            "palm_width": 9.8,
            "middle_finger_length": 8.4,
        },
        "line_events": [
            {"line": "fate_line", "position_ratio": 0.5, "event_type": "intersection"}
        ],
    }

    sdk_face = fatebridge.run("face_reading", face_payload, format="json")
    sdk_palm = fatebridge.run("palm_reading", palm_payload, format="json")
    assert sdk_face["annual_age_site"]["current_site"]["site_id"] == "zhong_yang"
    assert sdk_face["complexion_timing"]["season"] == "summer"
    assert "classical_citations" not in sdk_face
    assert "reference_tables" not in sdk_face
    assert sdk_palm["line_timing"]["event_anchors"][0]["estimated_age"] == 35.0
    assert sdk_palm["hand_shape"]["western_four_element"]["element"] == "earth"

    sdk_face_full = fatebridge.run(
        "face_reading", face_payload, include=["classical_citations"], format="json"
    )
    assert sdk_face_full["classical_citations"]

    rest_face = rest.post(
        "/api/xiangxue/face-reading", json=face_payload, params={"format": "json"}
    )
    assert rest_face.status_code == 200
    assert rest_face.json()["annual_age_site"] == sdk_face["annual_age_site"]
    rest_palm = rest.post(
        "/api/xiangxue/palm-reading", json=palm_payload, params={"format": "json"}
    )
    assert rest_palm.status_code == 200
    assert rest_palm.json()["line_timing"] == sdk_palm["line_timing"]

    req_file = tmp_path / "face.json"
    req_file.write_text(json.dumps(face_payload, ensure_ascii=False), encoding="utf-8")
    exit_code = cli_run(
        ["face_reading", "--request-file", str(req_file), "--format", "json"]
    )
    assert exit_code == 0
    cli_face = json.loads(capsys.readouterr().out)
    assert cli_face["annual_age_site"] == sdk_face["annual_age_site"]

    batch = fatebridge.batch(
        [
            {"id": "bazi", "tool": "bazi_birth_chart", "subject": "p1"},
            {
                "id": "face",
                "tool": "face_reading",
                "subject": "p1",
                "arguments": {
                    "three_divisions": {"upper": 68, "middle": 70, "lower": 66}
                },
            },
            {
                "id": "palm",
                "tool": "palm_reading",
                "subject": "p1",
                "arguments": {"dominant_hand": "right"},
            },
        ],
        subjects={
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
        context={
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 20,
            "analysis_hour": 12,
            "analysis_timezone": "Asia/Shanghai",
        },
        format="json",
    )
    assert batch["status"] == "ok"
    assert batch["succeeded"] == 3


@pytest.mark.asyncio
async def test_mcp_surface_runs_xiangxue_tools() -> None:
    """MCP run_calculation executes face_reading and palm_reading cleanly."""
    async with Client(cached_mcp_app(families="xiangxue")) as client:
        res = await client.call_tool(
            "run_calculation",
            {
                "tool": "face_reading",
                "arguments": {"nominal_age": 28, "gender": "male"},
                "format": "json",
            },
        )
        assert not res.is_error
        assert (
            res.structured_content["annual_age_site"]["current_site"]["site_id"]
            == "yin_tang"
        )
