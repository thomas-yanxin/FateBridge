"""Contract tests for time_window, TimeWindowMixin, post-pruning summary_builder, and discovery budgets."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client
from pydantic import ValidationError

import fatebridge
from fatebridge.application.batch import BatchRequest, execute_batch
from fatebridge.application.execution import run_tool
from fatebridge.application.response_delivery import deliver_response
from fatebridge.cli import run as cli_run
from fatebridge.core.requests.base import (
    BRANCH_TO_ZH,
    CARDINAL_INGRESS_TO_ZH,
    LIUQIN_TO_ZH,
    TRIGRAM_TO_ZH,
    CardinalIngress,
    EarthlyBranch,
    LiuqinKinship,
    TrigramSlug,
)
from fatebridge.core.time_window import (
    TimeWindowMixin,
    overlaps_window,
    parse_window_bound,
)
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.utils.errors import validation_error_result
from tests.support.transports import cached_mcp_app

SPECS = {spec.name: spec for spec in all_catalog()}


class _WindowedRequest(TimeWindowMixin):
    label: str = "test"


def test_overlaps_window_and_time_window_mixin_contracts() -> None:
    # Inclusive date-only bounds include intra-day instants on end date.
    assert overlaps_window(
        "2026-03-15T14:30:00Z",
        "2026-03-15T18:00:00Z",
        "2026-03-15",
        "2026-03-15",
    )
    assert overlaps_window(
        "2026-03-15T23:30:00Z",
        "2026-03-16T01:00:00Z",
        "2026-03-16",
        "2026-03-16",
    )
    assert not overlaps_window(
        "2026-03-15",
        "2026-03-15",
        "2026-03-16",
        "2026-03-17",
    )

    # Timezone offset normalization (+08:00 vs UTC).
    assert overlaps_window(
        "2026-03-15T16:30:00+08:00",  # 08:30Z
        "2026-03-15T18:30:00+08:00",  # 10:30Z
        "2026-03-15T09:00:00Z",
        "2026-03-15T10:00:00Z",
    )
    assert not overlaps_window(
        "2026-03-15T16:30:00+08:00",  # 08:30Z
        "2026-03-15T17:00:00+08:00",  # 09:00Z
        "2026-03-15T09:00:01Z",
        "2026-03-15T12:00:00Z",
    )

    # Python datetime (subclass of date) vs plain date handling.
    dt_bound = parse_window_bound(datetime(2026, 3, 15, 12, 0), is_end=True)
    d_bound = parse_window_bound(date(2026, 3, 15), is_end=True)
    assert dt_bound == datetime(2026, 3, 15, 12, 0, tzinfo=timezone.utc)
    assert d_bound == datetime(2026, 3, 15, 23, 59, 59, 999999, tzinfo=timezone.utc)

    # Lowercase ISO-8601 't' separator and 'z' UTC suffix.
    assert parse_window_bound("2026-03-15t12:00:00z") == datetime(
        2026, 3, 15, 12, 0, tzinfo=timezone.utc
    )
    assert overlaps_window(
        "2026-03-15t12:00:00z",
        "2026-03-15t13:00:00z",
        "2026-03-15",
        "2026-03-15",
    )

    # Open-ended intervals.
    assert overlaps_window("2026-03-01", None, "2026-04-01", "2026-04-30")
    assert not overlaps_window("2026-05-01", None, "2026-04-01", "2026-04-30")
    assert overlaps_window(None, "2026-04-15", "2026-04-01", "2026-04-30")
    assert not overlaps_window(None, "2026-03-15", "2026-04-01", "2026-04-30")

    # Mixin validation: valid window, invalid dates, inverted window.
    valid = _WindowedRequest(
        window_start="2026-03-15T12:00:00+08:00", window_end="2026-03-15"
    )
    assert valid.window_start == "2026-03-15T12:00:00+08:00"
    assert valid.window_end == "2026-03-15"

    for bad_date in ("2026-02-30", "2026-03-15T25:00:00Z", "not-a-date", ""):
        with pytest.raises(ValidationError) as exc_info:
            _WindowedRequest(window_start=bad_date)
        err = validation_error_result(exc_info.value, root_model=_WindowedRequest)
        assert err["status_code"] == 422
        assert err["issues"][0]["path"] == "window_start"

    with pytest.raises(ValidationError) as order_exc:
        _WindowedRequest(window_start="2026-03-16", window_end="2026-03-15")
    order_err = validation_error_result(order_exc.value, root_model=_WindowedRequest)
    assert order_err["status_code"] == 422
    assert order_err["issues"][0]["code"] == "invalid_time_window"
    assert order_err["issues"][0]["path"] == "window_end"

    # Canonical English request enum translation maps are complete.
    assert len(BRANCH_TO_ZH) == 12
    assert len(TRIGRAM_TO_ZH) == 8
    assert len(LIUQIN_TO_ZH) == 5
    assert len(CARDINAL_INGRESS_TO_ZH) == 4
    assert EarthlyBranch is not None and TrigramSlug is not None
    assert LiuqinKinship is not None and CardinalIngress is not None


def test_post_pruning_summary_builder_hook_and_batch_cache_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fatebridge.application.batch as batch_mod

    seen_requests: list[object] = []

    def _build_summary(delivered: dict[str, object], request: object) -> str:
        seen_requests.append(request)
        if "results" in delivered:
            return "full:results_present"
        return "pruned:results_omitted"

    from fatebridge.application.tool_spec import OmitView

    omitted_spec = replace(
        SPECS["gua_lookup"],
        omit_views={"results": OmitView(paths=("results",), purpose="test")},
        summary_builder=_build_summary,
    )

    # run_tool path: default vs include=["*"] vs fields excluding/including summary
    default_out = run_tool(
        omitted_spec, {"queries": ["乾"]}, as_of="2026-10-12T12:00:00+08:00"
    )
    assert not default_out.failed
    assert default_out.payload["summary"] == "pruned:results_omitted"
    assert "results" not in default_out.payload

    full_out = run_tool(
        omitted_spec,
        {"queries": ["乾"]},
        include=["*"],
        as_of="2026-10-12T12:00:00+08:00",
    )
    assert not full_out.failed
    assert full_out.payload["summary"] == "full:results_present"
    assert "results" in full_out.payload

    proj_no_summary = run_tool(
        omitted_spec,
        {"queries": ["乾"]},
        fields=["analysis_type"],
        as_of="2026-10-12T12:00:00+08:00",
    )
    assert "summary" not in proj_no_summary.payload

    proj_with_summary = run_tool(
        omitted_spec,
        {"queries": ["乾"]},
        fields=["summary"],
        as_of="2026-10-12T12:00:00+08:00",
    )
    assert proj_with_summary.payload["summary"] == "pruned:results_omitted"

    proj_with_results = run_tool(
        omitted_spec,
        {"queries": ["乾"]},
        fields=["summary", "results"],
        as_of="2026-10-12T12:00:00+08:00",
    )
    assert proj_with_results.payload["summary"] == "full:results_present"

    # failed=True never invokes summary_builder
    count_before = len(seen_requests)
    failed_delivered = deliver_response(
        {"error": "boom", "error_code": "validation_error"},
        spec=omitted_spec,
        failed=True,
    )
    assert "summary" not in failed_delivered
    assert len(seen_requests) == count_before

    # execute_batch path: raw_call_cache hits stay isolated across different deliveries
    exec_calls = 0
    orig_exec = batch_mod.execute_with_receipt

    def spy_exec(spec, request, *, options=None):
        nonlocal exec_calls
        exec_calls += 1
        return orig_exec(spec, request, options=options)

    monkeypatch.setattr(batch_mod, "execute_with_receipt", spy_exec)
    req = BatchRequest.model_validate(
        {
            "as_of": "2026-10-12T12:00:00+08:00",
            "calls": [
                {
                    "id": "default",
                    "tool": "gua_lookup",
                    "arguments": {"queries": ["乾"]},
                },
                {
                    "id": "full",
                    "tool": "gua_lookup",
                    "arguments": {"queries": ["乾"]},
                    "include": ["*"],
                },
                {
                    "id": "proj",
                    "tool": "gua_lookup",
                    "arguments": {"queries": ["乾"]},
                    "fields": ["analysis_type"],
                },
            ],
        }
    )
    batch_res = execute_batch({"gua_lookup": omitted_spec}, req)
    assert exec_calls == 1
    by_id = {item["id"]: item["result"] for item in batch_res["results"]}
    assert by_id["default"]["summary"] == "pruned:results_omitted"
    assert by_id["full"]["summary"] == "full:results_present"
    assert "summary" not in by_id["proj"]


@pytest.mark.asyncio
async def test_discovery_funnel_budgets_and_three_surface_parity(
    rest: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    sample_tools = [
        "bazi_birth_chart",
        "ziwei_birth_chart",
        "astrology_chart",
        "vedic_chart",
        "guolao_chart",
        "primary_directions",
        "liuren_yearly_timing",
    ]

    # 1. Unfiltered summary CLI JSON <= 6 KiB and includes high-level tools via 2D by_intent index.
    capsys.readouterr()
    assert cli_run(["discover"]) == 0
    cli_unfiltered_text = capsys.readouterr().out
    assert len(cli_unfiltered_text.encode("utf-8")) <= 6_144
    cli_unfiltered = json.loads(cli_unfiltered_text)
    flat_names = {
        name
        for traditions in cli_unfiltered["by_intent"].values()
        for names in traditions.values()
        for name in names
    }
    assert {
        "primary_directions",
        "solar_arc",
        "liuren_yearly_timing",
        "guolao_chart",
    } <= flat_names

    # 2. Unfiltered detail="brief" returns 422 across all 4 surfaces.
    with pytest.raises(Exception) as sdk_exc:
        fatebridge.discover(detail="brief")
    assert getattr(sdk_exc.value, "status_code", None) == 422
    assert (
        getattr(sdk_exc.value, "issues", [])[0]["code"]
        == "filter_required_for_brief_detail"
    )

    rest_422 = rest.get("/api/tools", params={"detail": "brief"})
    assert rest_422.status_code == 422
    assert rest_422.json()["issues"][0]["code"] == "filter_required_for_brief_detail"

    capsys.readouterr()
    assert cli_run(["discover", "--detail", "brief"]) == 1
    cli_422 = json.loads(capsys.readouterr().out)
    assert cli_422["status_code"] == 422
    assert cli_422["issues"][0]["code"] == "filter_required_for_brief_detail"

    async with Client(cached_mcp_app()) as client:
        mcp_422 = await client.call_tool(
            "discover_tools", {"detail": "brief"}, raise_on_error=False
        )
        assert mcp_422.is_error
        assert mcp_422.structured_content["status_code"] == 422
        assert (
            mcp_422.structured_content["issues"][0]["code"]
            == "filter_required_for_brief_detail"
        )

        # 3. 7-tool brief <= 36 KiB CLI JSON (includes lossless output_shape with zero +N truncation, divergence-safe shared_profiles, inline enums & view paths) and parity across CLI, REST, MCP.
        capsys.readouterr()
        assert cli_run(["discover", *sample_tools, "--detail", "brief"]) == 0
        cli_brief_text = capsys.readouterr().out
        assert len(cli_brief_text.encode("utf-8")) <= 36_864
        cli_brief = json.loads(cli_brief_text)

        rest_brief = rest.get(
            "/api/tools", params={"tools": ",".join(sample_tools), "detail": "brief"}
        )
        assert rest_brief.status_code == 200
        mcp_brief = await client.call_tool(
            "discover_tools", {"tools": sample_tools, "detail": "brief"}
        )
        assert not mcp_brief.is_error
        assert cli_brief == rest_brief.json() == mcp_brief.structured_content

        by_name = {item["tool"]: item for item in cli_brief["tools"]}
        assert "d1" in by_name["vedic_chart"]["output_shape"]["charts"]
        assert "d10" in by_name["vedic_chart"]["evidence_views"]
        assert "input" in by_name["primary_directions"]
