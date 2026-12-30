"""Native MCP calls and catalog records for residential tools."""

from fastmcp import Client

import fatebridge.mcp_server as mcp
from fatebridge.application.tool_catalog import all_catalog
from tests.support.transports import call_calculation

SPECS = {
    s.name.removeprefix("fengshui_"): s for s in all_catalog() if s.family == "fengshui"
}

_PUBLIC_NAMES = {key: spec.name for key, spec in SPECS.items()}


async def mcp_call(name, inputs):
    call_inputs = (
        {"include": ["*"], **inputs}
        if "include" not in inputs and "fields" not in inputs
        else inputs
    )
    async with Client(mcp.app) as client:
        return await call_calculation(
            client,
            _PUBLIC_NAMES.get(name, "fengshui_" + name),
            call_inputs,
            raise_on_error=False,
        )
