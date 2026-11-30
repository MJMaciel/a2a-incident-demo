"""Tests del adaptador MCP con un cliente en memoria (sin HTTP ni base de datos).

Los repositorios son fakes: aquí se prueba solo lo que hace el borde
(parsear, validar, traducir errores, serializar), no el SQL.
"""

import asyncio
from datetime import UTC, datetime
from typing import Any

import mcp_types
import pytest
from fastmcp import Client, FastMCP
from fastmcp.client.client import CallToolResult
from fastmcp.exceptions import McpError, ToolError
from fastmcp.server.auth import AccessToken, TokenVerifier
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser

from mcp_ops_tools.application.use_cases.get_service_state import GetServiceState
from mcp_ops_tools.application.use_cases.search_logs import SearchLogs
from mcp_ops_tools.domain.entities.log_entry import LogEntry
from mcp_ops_tools.domain.entities.log_query import LogQuery
from mcp_ops_tools.domain.entities.service_state import ServiceState
from mcp_ops_tools.domain.errors.exceptions import ServiceNotFoundError
from mcp_ops_tools.domain.value_objects.log_level import LogLevel
from mcp_ops_tools.infrastructure.adapters.inbound.mcp.server import build_server

T0 = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)


class FakeLogRepository:
    def __init__(self, entries: list[LogEntry] | None = None) -> None:
        self.entries = entries or []
        self.received: list[LogQuery] = []

    async def search(self, query: LogQuery) -> list[LogEntry]:
        self.received.append(query)
        return self.entries[: query.limit]


class FakeServiceRepository:
    def __init__(self, states: dict[str, ServiceState] | None = None) -> None:
        self.states = states or {}

    async def get_state(self, service: str) -> ServiceState:
        try:
            return self.states[service]
        except KeyError:
            raise ServiceNotFoundError(service) from None


TEST_TOKEN = AccessToken(
    token="test-token",
    client_id="test-client",
    scopes=["ops:read", "ops:act"],
)


class FakeTokenVerifier(TokenVerifier):
    """Accepts any token and grants every scope: auth is not what these tests cover."""

    async def verify_token(self, token: str) -> AccessToken | None:
        return TEST_TOKEN


def authenticate_as_test_client() -> None:
    """Act as an authenticated caller.

    The in-memory client has no HTTP layer, so no verifier ever runs; the scope
    checks on the tools read the caller from this context var instead.
    """
    auth_context_var.set(AuthenticatedUser(TEST_TOKEN))


def make_server(
    logs: FakeLogRepository | None = None,
    services: FakeServiceRepository | None = None,
) -> FastMCP:
    return build_server(
        search_logs=SearchLogs(logs or FakeLogRepository()),
        get_service_state=GetServiceState(services or FakeServiceRepository()),
        verifier=FakeTokenVerifier(),
    )


def call(server: FastMCP, tool: str, arguments: dict[str, Any]) -> CallToolResult:
    async def _call() -> CallToolResult:
        authenticate_as_test_client()
        async with Client(server) as client:
            return await client.call_tool(tool, arguments)

    return asyncio.run(_call())


def list_tools(server: FastMCP) -> list[mcp_types.Tool]:
    async def _list() -> list[mcp_types.Tool]:
        authenticate_as_test_client()
        async with Client(server) as client:
            return await client.list_tools()

    return asyncio.run(_list())


def test_exposes_both_tools_as_read_only() -> None:
    tools = {tool.name: tool for tool in list_tools(make_server())}

    assert set(tools) == {"search_logs", "get_service_state"}
    for tool in tools.values():
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True


def test_search_logs_returns_serialized_entries() -> None:
    entry = LogEntry(id=7, ts=T0, service="payments-api", level=LogLevel.ERROR, message="boom")
    entry = LogEntry(id=7, ts=T0, service="payments-api", level=LogLevel.ERROR, message="boom")
    server = make_server(logs=FakeLogRepository([entry]))

    result = call(server, "search_logs", {"service": "payments-api"})

    assert result.structured_content is not None
    assert result.structured_content["count"] == 1
    assert result.structured_content["entries"][0]["message"] == "boom"


def test_search_logs_reads_naive_dates_as_utc() -> None:
    logs = FakeLogRepository()

    call(make_server(logs=logs), "search_logs", {"since": "2026-11-28T10:00:00"})

    assert logs.received[0].since == T0


def test_search_logs_rejects_unknown_level() -> None:
    with pytest.raises((ToolError, McpError)):
        call(make_server(), "search_logs", {"levels": ["FATAL"]})


def test_search_logs_rejects_limit_above_maximum() -> None:
    with pytest.raises((ToolError, McpError)):
        call(make_server(), "search_logs", {"limit": 500})


def test_domain_errors_reach_the_client_with_their_message() -> None:
    arguments = {"since": "2026-11-28T11:00:00Z", "until": "2026-11-28T10:00:00Z"}

    with pytest.raises(ToolError, match="since date must be less than until"):
        call(make_server(), "search_logs", arguments)


def test_get_service_state_returns_state() -> None:
    state = ServiceState(
        name="payments-api",
        version="v2.3.1",
        replicas=3,
        memory_mb=512,
        flags=frozenset({"new-checkout"}),
    )
    server = make_server(services=FakeServiceRepository({"payments-api": state}))

    result = call(server, "get_service_state", {"service": "payments-api"})

    assert result.structured_content is not None
    assert result.structured_content["version"] == "v2.3.1"
    assert result.structured_content["flags"] == ["new-checkout"]


def test_get_service_state_reports_unknown_service() -> None:
    with pytest.raises(ToolError, match="not found"):
        call(make_server(), "get_service_state", {"service": "ghost-service"})
