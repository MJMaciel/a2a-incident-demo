"""Adaptador de entrada: expone los casos de uso como tools MCP.

Cada tool hace solo tres cosas: parsear el input (el borde), llamar al caso
de uso y convertir el resultado a un esquema de salida. Ninguna regla de
negocio vive aquí.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Annotated

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.auth import TokenVerifier, require_scopes
from mcp_types import ToolAnnotations
from pydantic import Field

from mcp_ops_tools.application.use_cases.get_log_context import GetLogContext
from mcp_ops_tools.application.use_cases.get_service_state import GetServiceState
from mcp_ops_tools.application.use_cases.list_deploys import ListDeploys
from mcp_ops_tools.application.use_cases.operate_service import OperateService
from mcp_ops_tools.application.use_cases.search_logs import SearchLogs
from mcp_ops_tools.domain.entities.log_query import MAX_LIMIT, MIN_LIMIT, LogQuery
from mcp_ops_tools.domain.entities.service_state import MAX_REPLICAS, MIN_REPLICAS
from mcp_ops_tools.domain.errors.exceptions import DomainError
from mcp_ops_tools.domain.value_objects.log_level import LogLevel
from mcp_ops_tools.infrastructure.adapters.inbound.mcp.schemas import (
    ActionResultOut,
    DeployOut,
    ListDeploysResponse,
    LogContextResponse,
    LogEntryOut,
    SearchLogsResponse,
    ServiceStateOut,
)

READ_ONLY = ToolAnnotations(read_only_hint=True, idempotent_hint=True)
# Cambian el mundo, pero repetirlas deja el mismo estado (un agente puede reintentar).
ACTION = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True)
# Rollback reemplaza la versión en ejecución: se marca como destructiva.
DESTRUCTIVE_ACTION = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, idempotent_hint=True
)

Service = Annotated[str, Field(description="Exact service name, e.g. 'payments-api'.")]
Reason = Annotated[str, Field(min_length=1, description="Why this action is needed (audited).")]

INSTRUCTIONS = (
    "Read-only and operational tools over a simulated production environment. "
    "Read-only tools investigate (logs, service state, deploys). Action tools "
    "change the environment and are audited; call them only to remediate."
)


def build_server(
    search_logs: SearchLogs,
    get_service_state: GetServiceState,
    verifier: TokenVerifier,
    *,
    list_deploys: ListDeploys | None = None,
    get_log_context: GetLogContext | None = None,
    operate: OperateService | None = None,
) -> FastMCP:
    """Arma el servidor con los casos de uso ya construidos (los inyecta main.py).

    Cada grupo de tools se registra solo si recibe su caso de uso: los tests
    pueden armar un servidor con lo mínimo.
    """
    mcp = FastMCP(name="ops-tools", instructions=INSTRUCTIONS, auth=verifier)

    _add_core_tools(mcp, search_logs, get_service_state)

    if list_deploys is not None:
        _add_deploy_tools(mcp, list_deploys, get_service_state)
    if get_log_context is not None:
        _add_context_tools(mcp, get_log_context)
    if operate is not None:
        _add_action_tools(mcp, operate)
    return mcp


def _add_core_tools(
    mcp: FastMCP, search_logs: SearchLogs, get_service_state: GetServiceState
) -> None:
    @mcp.tool(name="search_logs", annotations=READ_ONLY, auth=require_scopes("ops:read"))
    async def search_logs_tool(
        service: Annotated[
            str | None,
            Field(description="Exact service name, e.g. 'payments-api'. Omit for all services."),
        ] = None,
        text: Annotated[
            str | None,
            Field(description="Text to find inside the log message (case-insensitive)."),
        ] = None,
        since: Annotated[
            datetime | None,
            Field(description="Inclusive start, ISO 8601. Without timezone it is read as UTC."),
        ] = None,
        until: Annotated[
            datetime | None,
            Field(description="Exclusive end, ISO 8601. Without timezone it is read as UTC."),
        ] = None,
        levels: Annotated[
            list[LogLevel] | None,
            Field(description="Levels to include. Omit for all levels."),
        ] = None,
        limit: Annotated[
            int,
            Field(ge=MIN_LIMIT, le=MAX_LIMIT, description="Maximum number of entries."),
        ] = 50,
    ) -> SearchLogsResponse:
        """Search logs, newest first.

        Use it to see what happened before or after an error, whether similar
        errors happened earlier or in other services, or whether a service is
        still failing.
        """
        with domain_errors_as_tool_errors():
            query = LogQuery(
                service=_clean(service),
                text=text,
                since=_as_utc(since),
                until=_as_utc(until),
                levels=tuple(levels or ()),
                limit=limit,
            )
            entries = await search_logs.execute(query)
        return SearchLogsResponse(
            count=len(entries),
            entries=[LogEntryOut.from_domain(entry) for entry in entries],
        )

    @mcp.tool(name="get_service_state", annotations=READ_ONLY, auth=require_scopes("ops:read"))
    async def get_service_state_tool(
        service: Annotated[
            str,
            Field(description="Exact service name, e.g. 'payments-api'."),
        ],
    ) -> ServiceStateOut:
        """Get the current state of a service: deployed version, replicas,
        memory usage and enabled feature flags."""
        with domain_errors_as_tool_errors():
            state = await get_service_state.execute(service.strip())
        return ServiceStateOut.from_domain(state)


def _add_deploy_tools(
    mcp: FastMCP, list_deploys: ListDeploys, get_service_state: GetServiceState
) -> None:
    @mcp.tool(name="list_deploys", annotations=READ_ONLY, auth=require_scopes("ops:read"))
    async def list_deploys_tool(
        service: Service,
        limit: Annotated[int, Field(ge=1, le=50, description="Maximum deploys.")] = 10,
    ) -> ListDeploysResponse:
        """List the versions deployed on a service, newest first, plus the
        current version. Use it to correlate errors with a recent deploy and
        to pick a valid target version for a rollback."""
        with domain_errors_as_tool_errors():
            deploys = await list_deploys.execute(service.strip(), limit)
            state = await get_service_state.execute(service.strip())
        return ListDeploysResponse(
            service=state.name,
            current_version=state.version,
            deploys=[DeployOut.from_domain(deploy) for deploy in deploys],
        )


def _add_context_tools(mcp: FastMCP, get_log_context: GetLogContext) -> None:
    @mcp.tool(name="get_log_context", annotations=READ_ONLY, auth=require_scopes("ops:read"))
    async def get_log_context_tool(
        log_id: Annotated[int, Field(description="Id of the log to look around.")],
        window: Annotated[
            int, Field(ge=1, le=50, description="Logs to include before and after.")
        ] = 10,
    ) -> LogContextResponse:
        """Get the logs of the same service right before and after a given
        log, in chronological order. Use it to see what led to an error."""
        with domain_errors_as_tool_errors():
            entries = await get_log_context.execute(log_id, window)
        return LogContextResponse(
            log_id=log_id, entries=[LogEntryOut.from_domain(entry) for entry in entries]
        )


def _add_action_tools(mcp: FastMCP, operate: OperateService) -> None:
    @mcp.tool(name="restart_service", annotations=ACTION, auth=require_scopes("ops:write"))
    async def restart_service_tool(service: Service, reason: Reason) -> ActionResultOut:
        """Restart a service. Frees accumulated memory. Low risk."""
        with domain_errors_as_tool_errors():
            outcome = await operate.restart(service.strip(), reason)
        return ActionResultOut.from_domain(outcome)

    @mcp.tool(name="clear_cache", annotations=ACTION, auth=require_scopes("ops:write"))
    async def clear_cache_tool(service: Service, reason: Reason) -> ActionResultOut:
        """Clear the cache of a service. Frees part of its memory. Low risk."""
        with domain_errors_as_tool_errors():
            outcome = await operate.clear_cache(service.strip(), reason)
        return ActionResultOut.from_domain(outcome)

    @mcp.tool(name="scale_service", annotations=ACTION, auth=require_scopes("ops:write"))
    async def scale_service_tool(
        service: Service,
        replicas: Annotated[
            int,
            Field(ge=MIN_REPLICAS, le=MAX_REPLICAS, description="Desired replicas."),
        ],
        reason: Reason,
    ) -> ActionResultOut:
        """Set the number of replicas of a service. Medium risk."""
        with domain_errors_as_tool_errors():
            outcome = await operate.scale(service.strip(), replicas, reason)
        return ActionResultOut.from_domain(outcome)

    @mcp.tool(name="toggle_feature_flag", annotations=ACTION, auth=require_scopes("ops:write"))
    async def toggle_feature_flag_tool(
        service: Service,
        flag: Annotated[str, Field(min_length=1, description="Feature flag name.")],
        enabled: Annotated[bool, Field(description="True to enable, false to disable.")],
        reason: Reason,
    ) -> ActionResultOut:
        """Enable or disable a feature flag on a service. Medium risk."""
        with domain_errors_as_tool_errors():
            outcome = await operate.toggle_flag(service.strip(), flag.strip(), enabled, reason)
        return ActionResultOut.from_domain(outcome)

    @mcp.tool(
        name="rollback_deploy",
        annotations=DESTRUCTIVE_ACTION,
        auth=require_scopes("ops:write"),
    )
    async def rollback_deploy_tool(
        service: Service,
        target_version: Annotated[
            str,
            Field(
                min_length=1,
                description="A version previously deployed on the service.",
            ),
        ],
        reason: Reason,
    ) -> ActionResultOut:
        """Roll a service back to a previously deployed version. High risk."""
        with domain_errors_as_tool_errors():
            outcome = await operate.rollback(service.strip(), target_version.strip(), reason)
        return ActionResultOut.from_domain(outcome)


@contextmanager
def domain_errors_as_tool_errors() -> Iterator[None]:
    """Traduce errores del dominio a errores de tool, en un solo lugar.

    Un ToolError llega al LLM como resultado con error y su mensaje, así el
    agente puede corregir la llamada en lugar de recibir un fallo opaco.
    """
    try:
        yield
    except DomainError as error:
        raise ToolError(error.message) from error


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _as_utc(value: datetime | None) -> datetime | None:
    """Parseo del borde: una fecha sin zona horaria se interpreta como UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
