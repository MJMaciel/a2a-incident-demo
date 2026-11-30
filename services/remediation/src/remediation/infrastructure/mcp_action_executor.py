"""Adaptador MCP: ejecuta una ActionRequest llamando a la tool del mismo nombre.

Traduce los parámetros (texto en el dominio) a los tipos que espera cada
tool (int, bool), y la respuesta de la tool a un resumen legible.
"""

import logging
from typing import Any

from fastmcp import Client
from fastmcp.exceptions import McpError
from mcp_types import TextContent

from remediation.application.ports import (
    ActionExecutorUnavailableError,
    ActionRejectedError,
    ExecutionReport,
)
from remediation.domain.action_request import ActionRequest
from remediation.domain.catalog import ActionKind

logger = logging.getLogger(__name__)


class McpActionExecutor:
    def __init__(self, client: Client[Any]) -> None:
        self._client = client

    async def execute(self, request: ActionRequest) -> ExecutionReport:
        arguments = _arguments_for(request)
        try:
            async with self._client:
                result = await self._client.call_tool(
                    request.kind.value, arguments, raise_on_error=False
                )
        except McpError as error:
            raise ActionRejectedError(str(error)) from error
        except Exception as error:
            logger.error(
                "action.unavailable",
                extra={"action": request.kind, "error": str(error)},
            )
            raise ActionExecutorUnavailableError(str(error)) from error

        if result.is_error:
            text = " ".join(b.text for b in result.content if isinstance(b, TextContent))
            raise ActionRejectedError(text or "the tool returned an error")
        return _report(request, result.structured_content or {})


def _arguments_for(request: ActionRequest) -> dict[str, Any]:
    arguments: dict[str, Any] = {
        "service": request.service,
        "reason": request.rationale,
    }
    if request.kind is ActionKind.SCALE_SERVICE:
        arguments["replicas"] = request.replicas
    elif request.kind is ActionKind.TOGGLE_FEATURE_FLAG:
        arguments["flag"] = request.flag
        arguments["enabled"] = request.enabled
    elif request.kind is ActionKind.ROLLBACK_DEPLOY:
        arguments["target_version"] = request.target_version
    return arguments


def _report(request: ActionRequest, payload: dict[str, Any]) -> ExecutionReport:
    changed = bool(payload.get("changed", False))
    before = payload.get("before", {})
    after = payload.get("after", {})
    changes = [
        f"{key} {before.get(key)} -> {after.get(key)}"
        for key in ("version", "replicas", "memory_mb", "flags")
        if before.get(key) != after.get(key)
    ]
    detail = ", ".join(changes) if changes else "already applied, nothing changed"
    return ExecutionReport(
        summary=f"{request.kind} on {request.service}: {detail}", changed=changed
    )
