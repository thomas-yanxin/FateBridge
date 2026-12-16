"""Tests for MCP Streamable HTTP transport, CLI flags, FastAPI mount, and API key parity."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

import fatebridge.api as api_module
import fatebridge.mcp_server as mcp_server
from fatebridge.utils.runtime import (
    get_mcp_host,
    get_mcp_path,
    get_mcp_port,
    get_mcp_transport,
)

_BIRTH_ARGS: dict[str, Any] = {
    "birth_year": 1990,
    "birth_month": 5,
    "birth_day": 15,
    "birth_hour": 10,
    "birth_minute": 30,
    "birth_timezone": "Asia/Shanghai",
    "gender": "male",
}
_AS_OF = "2026-10-12T12:00:00+08:00"
_INIT_PAYLOAD: dict[str, Any] = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "streamable-http-test", "version": "1.0"},
    },
}
_MCP_HEADERS: dict[str, str] = {"Accept": "application/json, text/event-stream"}


def _asgi_client_factory(
    asgi_app: Any,
) -> Callable[..., httpx2.AsyncClient]:
    def factory(**kwargs: Any) -> httpx2.AsyncClient:
        kwargs.setdefault("timeout", httpx2.Timeout(30.0, read=30.0))
        return httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=asgi_app),
            base_url="http://testserver",
            **kwargs,
        )

    return factory


def test_mcp_runtime_env_helpers_defaults_and_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for var in (
        "FATEBRIDGE_MCP_TRANSPORT",
        "FATEBRIDGE_MCP_HOST",
        "FATEBRIDGE_MCP_PORT",
        "FATEBRIDGE_MCP_PATH",
    ):
        monkeypatch.delenv(var, raising=False)

    assert get_mcp_transport() == "stdio"
    assert get_mcp_host() == "127.0.0.1"
    assert get_mcp_port() == 8001
    assert get_mcp_path() == "/mcp"

    monkeypatch.setenv("FATEBRIDGE_MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("FATEBRIDGE_MCP_HOST", "0.0.0.0")
    monkeypatch.setenv("FATEBRIDGE_MCP_PORT", "8099")
    monkeypatch.setenv("FATEBRIDGE_MCP_PATH", "custom-mcp")

    assert get_mcp_transport() == "streamable-http"
    assert get_mcp_host() == "0.0.0.0"
    assert get_mcp_port() == 8099
    assert get_mcp_path() == "/custom-mcp"

    monkeypatch.setenv("FATEBRIDGE_MCP_TRANSPORT", "sse")
    with pytest.raises(ValueError, match="FATEBRIDGE_MCP_TRANSPORT"):
        get_mcp_transport()

    monkeypatch.setenv("FATEBRIDGE_MCP_TRANSPORT", "stdio")
    monkeypatch.setenv("FATEBRIDGE_MCP_PORT", "70000")
    with pytest.raises(ValueError, match="FATEBRIDGE_MCP_PORT"):
        get_mcp_port()


def test_mcp_main_cli_defaults_to_stdio_and_supports_streamable_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import uvicorn

    monkeypatch.delenv("FATEBRIDGE_MCP_TRANSPORT", raising=False)
    stdio_calls: list[dict[str, Any]] = []

    class _DummyMcp:
        def run(self, **kwargs: Any) -> None:
            stdio_calls.append(kwargs)

    monkeypatch.setattr(mcp_server, "_default_mcp_app", lambda: _DummyMcp())
    mcp_server.main([])
    assert stdio_calls == [{"show_banner": False}]

    uvicorn_calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        uvicorn,
        "run",
        lambda app, **kwargs: uvicorn_calls.append({"app": app, **kwargs}),
    )
    mcp_server.main(
        [
            "--transport",
            "streamable-http",
            "--host",
            "127.0.0.1",
            "--port",
            "8123",
            "--path",
            "/mcp-v2",
        ]
    )
    assert len(uvicorn_calls) == 1
    assert uvicorn_calls[0]["host"] == "127.0.0.1"
    assert uvicorn_calls[0]["port"] == 8123
    assert uvicorn_calls[0]["app"].state.path == "/mcp-v2"


@pytest.mark.asyncio
async def test_create_mcp_http_app_streamable_http_round_trip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FATEBRIDGE_API_KEYS", raising=False)
    http_app = mcp_server.create_mcp_http_app(path="/mcp")

    async with http_app.router.lifespan_context(http_app):
        transport = StreamableHttpTransport(
            url="http://testserver/mcp",
            httpx_client_factory=_asgi_client_factory(http_app),
        )
        async with Client(transport) as client:
            tools = await client.list_tools()
            assert {t.name for t in tools} == {
                "discover_tools",
                "run_calculation",
                "run_batch",
            }
            assert client.server_info is not None
            assert client.server_info.name == "fatebridge"
            instructions = client.instructions or ""
            for token in (
                "lunar_to_solar",
                "birth_time_unknown",
                "birth_time_rectification",
                "almanac_window",
                "cross_tradition_timeline",
                "$from",
            ):
                assert token in instructions

            disc = await client.call_tool(
                "discover_tools", {"tool": "bazi_birth_chart"}
            )
            assert not disc.is_error
            assert disc.structured_content is not None
            assert disc.structured_content["matched_count"] == 1

            calc = await client.call_tool(
                "run_calculation",
                {
                    "tool": "bazi_birth_chart",
                    "arguments": _BIRTH_ARGS,
                    "as_of": _AS_OF,
                    "fields": ["four_pillars.day.stem"],
                },
            )
            assert not calc.is_error
            assert calc.structured_content is not None
            assert calc.structured_content["four_pillars"]["day"]["stem"] == "庚"

            batch = await client.call_tool(
                "run_batch",
                {
                    "subjects": {"p1": _BIRTH_ARGS},
                    "calls": [
                        {
                            "id": "bz",
                            "tool": "bazi_birth_chart",
                            "subject": "p1",
                            "fields": ["four_pillars.day.stem"],
                        },
                        {
                            "id": "mg",
                            "tool": "fengshui_minggua",
                            "subject": "p1",
                        },
                    ],
                    "as_of": _AS_OF,
                },
            )
            assert not batch.is_error
            assert batch.structured_content is not None
            assert batch.structured_content["status"] == "ok"
            assert batch.structured_content["succeeded"] == 2


def test_legacy_mcp_can_switch_http_app_instances() -> None:
    initial_app = mcp_server.create_mcp_http_app(apply_auth=False)
    followup_app = mcp_server.create_mcp_http_app(apply_auth=False)

    with TestClient(initial_app) as initial, TestClient(followup_app) as followup:
        init = initial.post("/mcp", json=_INIT_PAYLOAD, headers=_MCP_HEADERS)
        assert init.status_code == 200
        assert "mcp-session-id" not in init.headers

        headers = {
            **_MCP_HEADERS,
            "MCP-Protocol-Version": _INIT_PAYLOAD["params"]["protocolVersion"],
        }
        initialized = followup.post(
            "/mcp",
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            headers=headers,
        )
        assert initialized.status_code == 202

        listed = followup.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            headers=headers,
        )
        assert listed.status_code == 200
        if listed.headers["content-type"].startswith("text/event-stream"):
            data = next(
                line[5:]
                for line in listed.text.splitlines()
                if line.startswith("data:")
            )
            result = json.loads(data)
        else:
            result = listed.json()
        assert {tool["name"] for tool in result["result"]["tools"]} == {
            "discover_tools",
            "run_calculation",
            "run_batch",
        }


@pytest.mark.asyncio
async def test_create_mcp_http_app_enforces_api_key_auth(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_API_KEYS", "agent:secret-mcp-token")
    monkeypatch.setenv("FATEBRIDGE_API_KEY_HEADER_NAME", "X-API-Key")
    http_app = mcp_server.create_mcp_http_app(path="/mcp")

    with TestClient(http_app) as raw_client:
        unauth = raw_client.post("/mcp", json=_INIT_PAYLOAD, headers=_MCP_HEADERS)
        assert unauth.status_code == 401
        assert unauth.headers.get("www-authenticate") == "APIKey"
        assert unauth.json()["error_code"] == "authentication_required"

        wrong = raw_client.post(
            "/mcp",
            json=_INIT_PAYLOAD,
            headers={**_MCP_HEADERS, "X-API-Key": "wrong-token"},
        )
        assert wrong.status_code == 401
        assert wrong.json()["error_code"] == "authentication_required"

    async with http_app.router.lifespan_context(http_app):
        transport = StreamableHttpTransport(
            url="http://testserver/mcp",
            headers={"X-API-Key": "secret-mcp-token"},
            httpx_client_factory=_asgi_client_factory(http_app),
        )
        async with Client(transport) as client:
            res = await client.call_tool(
                "run_calculation",
                {
                    "tool": "bazi_birth_chart",
                    "arguments": _BIRTH_ARGS,
                    "as_of": _AS_OF,
                    "fields": ["four_pillars.day.stem"],
                },
            )
            assert not res.is_error
            assert res.structured_content is not None
            assert res.structured_content["four_pillars"]["day"]["stem"] == "庚"


@pytest.mark.asyncio
async def test_api_mounted_mcp_works_alongside_rest_and_enforces_auth(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api_module._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api_module,
        "API_KEY_AUTHENTICATOR",
        api_module.ApiKeyAuthenticator(
            header_name="X-API-Key",
            api_keys={"agent": "api-secret-key"},
        ),
    )
    for layer in api_module.app.user_middleware:
        if layer.cls.__name__ == "CORSMiddleware":
            monkeypatch.setitem(layer.kwargs, "allow_origins", ["https://app.example"])
            break
    api_module.app.middleware_stack = None

    try:
        with TestClient(api_module.app) as raw_client:
            # POST /mcp must not 307-redirect and must reject unauthenticated calls with 401 + CORS.
            unauth_mcp = raw_client.post(
                "/mcp",
                json=_INIT_PAYLOAD,
                headers={**_MCP_HEADERS, "Origin": "https://app.example"},
                follow_redirects=False,
            )
            assert unauth_mcp.status_code == 401
            assert unauth_mcp.headers.get("www-authenticate") == "APIKey"
            assert (
                unauth_mcp.headers.get("access-control-allow-origin")
                == "https://app.example"
            )
            assert unauth_mcp.json()["error_code"] == "authentication_required"

            # REST endpoints remain guarded alongside /mcp.
            unauth_rest = raw_client.post("/api/bazi/birth-chart", json=_BIRTH_ARGS)
            assert unauth_rest.status_code == 401

            auth_rest = raw_client.post(
                "/api/bazi/birth-chart",
                json=_BIRTH_ARGS,
                params={"as_of": _AS_OF, "fields": "four_pillars.day.stem"},
                headers={"X-API-Key": "api-secret-key"},
            )
            assert auth_rest.status_code == 200
            assert auth_rest.json()["four_pillars"]["day"]["stem"] == "庚"

            # Direct POST /mcp initialize returns 200 without trailing-slash redirect.
            direct_init = raw_client.post(
                "/mcp",
                json=_INIT_PAYLOAD,
                headers={**_MCP_HEADERS, "X-API-Key": "api-secret-key"},
                follow_redirects=False,
            )
            assert direct_init.status_code == 200
            assert "mcp-session-id" not in direct_init.headers

            # Metrics label /mcp accurately and OpenAPI omits raw Starlette /mcp mount.
            metrics_text = raw_client.get("/metrics").text
            assert (
                'fatebridge_http_requests_total{method="POST",path="/mcp",status="401"} 1.0'
                in metrics_text
            )
            assert (
                'fatebridge_http_requests_total{method="POST",path="/mcp",status="200"} 1.0'
                in metrics_text
            )
            assert "/mcp" not in api_module.app.openapi()["paths"]

        async with api_module.app.router.lifespan_context(api_module.app):
            transport = StreamableHttpTransport(
                url="http://testserver/mcp",
                headers={"X-API-Key": "api-secret-key"},
                httpx_client_factory=_asgi_client_factory(api_module.app),
            )
            async with Client(transport) as client:
                disc = await client.call_tool("discover_tools", {})
                assert not disc.is_error
                assert disc.structured_content is not None
                assert disc.structured_content["detail"] == "summary"

                calc = await client.call_tool(
                    "run_calculation",
                    {
                        "tool": "bazi_birth_chart",
                        "arguments": _BIRTH_ARGS,
                        "as_of": _AS_OF,
                        "fields": ["four_pillars.day.stem"],
                    },
                )
                assert not calc.is_error
                assert calc.structured_content is not None
                assert calc.structured_content["four_pillars"]["day"]["stem"] == "庚"

                batch = await client.call_tool(
                    "run_batch",
                    {
                        "subjects": {"p1": _BIRTH_ARGS},
                        "calls": [
                            {
                                "id": "bz",
                                "tool": "bazi_birth_chart",
                                "subject": "p1",
                                "fields": ["four_pillars.day.stem"],
                            }
                        ],
                        "as_of": _AS_OF,
                    },
                )
                assert not batch.is_error
                assert batch.structured_content is not None
                assert batch.structured_content["succeeded"] == 1
    finally:
        api_module.app.middleware_stack = None
