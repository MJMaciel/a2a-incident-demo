"""Tests del adaptador MCP contra un servidor fastmcp real, en memoria.

`Client(server)` conecta sin red: se prueba el protocolo MCP de verdad
(listar, llamar, errores) sin levantar mcp-ops-tools.
"""

import asyncio
import json

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from logs_analyst.application.dto.tools import ToolCall
from logs_analyst.application.errors import ToolGatewayUnavailableError
from logs_analyst.infrastructure.adapters.outbound.mcp.mcp_tool_gateway import (
    McpToolGateway,
)


def build_server() -> FastMCP:
    server = FastMCP("fake-ops-tools")

    @server.tool(name="search_logs")
    def search_logs(service: str) -> dict[str, int]:
        """Search recent logs of a service."""
        return {"count": 3}

    @server.tool(name="get_service_state")
    def get_service_state(service: str) -> dict[str, str]:
        """Current state of a service."""
        raise ToolError(f"service '{service}' not found")

    return server


def gateway() -> McpToolGateway:
    return McpToolGateway(Client(build_server()))


class BrokenClient:
    """Simula un servidor caído: falla al conectar."""

    async def __aenter__(self) -> "BrokenClient":
        raise ConnectionError("connection refused")

    async def __aexit__(self, *exc_info: object) -> None:
        return None


def test_lists_tools_as_tool_specs() -> None:
    specs = asyncio.run(gateway().list_tools())

    by_name = {spec.name: spec for spec in specs}
    assert set(by_name) == {"search_logs", "get_service_state"}
    assert by_name["search_logs"].description == "Search recent logs of a service."
    assert "service" in by_name["search_logs"].input_schema["properties"]


def test_structured_result_is_returned_as_json_text() -> None:
    call = ToolCall(name="search_logs", arguments={"service": "payments-api"})

    result = asyncio.run(gateway().call_tool(call))

    assert not result.is_error
    assert json.loads(result.content) == {"count": 3}


def test_tool_failure_is_an_error_result_not_an_exception() -> None:
    call = ToolCall(name="get_service_state", arguments={"service": "ghost"})

    result = asyncio.run(gateway().call_tool(call))

    assert result.is_error
    assert "ghost" in result.content


def test_invalid_arguments_are_an_error_result() -> None:
    result = asyncio.run(gateway().call_tool(ToolCall(name="search_logs")))

    assert result.is_error


def test_unknown_tool_is_an_error_result() -> None:
    result = asyncio.run(gateway().call_tool(ToolCall(name="format_disk")))

    assert result.is_error


def test_unreachable_server_raises_unavailable() -> None:
    broken = McpToolGateway(BrokenClient())  # type: ignore[arg-type]

    with pytest.raises(ToolGatewayUnavailableError):
        asyncio.run(broken.list_tools())
    with pytest.raises(ToolGatewayUnavailableError):
        asyncio.run(broken.call_tool(ToolCall(name="search_logs")))
