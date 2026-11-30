"""Adaptador MCP: implementa el puerto `ToolGateway` con el cliente de fastmcp.

Traduce en los dos sentidos:
- `mcp_types.Tool` -> `ToolSpec` (lo que la aplicación entiende).
- `ToolCall` -> llamada MCP, y su resultado -> `ToolResult` como texto.

Y separa los dos tipos de falla que define el contrato del puerto:
- El servidor respondió con un error (la tool falló, argumentos inválidos,
  tool inexistente): `ToolResult(is_error=True)`, para que el LLM se corrija.
- No se pudo hablar con el servidor: `ToolGatewayUnavailableError`.
"""

import json
import logging
import time
from collections.abc import Sequence
from typing import Any

from fastmcp import Client
from fastmcp.exceptions import McpError
from mcp_types import ContentBlock, TextContent

from logs_analyst.application.dto.tools import ToolCall, ToolResult, ToolSpec
from logs_analyst.application.errors import ToolGatewayUnavailableError

logger = logging.getLogger(__name__)


class McpToolGateway:
    def __init__(self, client: Client[Any]) -> None:
        # El cliente se crea en el composition root (URL, auth, timeouts).
        # Este adaptador solo lo usa: no sabe si es HTTP o en memoria.
        self._client = client

    async def list_tools(self) -> list[ToolSpec]:
        try:
            # El cliente es reentrante: si el composition root ya tiene la
            # sesión abierta, esto reutiliza la conexión en vez de abrir otra.
            async with self._client:
                tools = await self._client.list_tools()
        except Exception as error:
            logger.error(
                "tool.unavailable",
                extra={"operation": "list_tools", "error": str(error)},
            )
            raise ToolGatewayUnavailableError(f"cannot list tools: {error}") from error
        return [
            ToolSpec(
                name=tool.name,
                description=tool.description or "",
                input_schema=tool.input_schema,
            )
            for tool in tools
        ]

    async def call_tool(self, call: ToolCall) -> ToolResult:
        started = time.perf_counter()
        try:
            async with self._client:
                result = await self._client.call_tool(
                    call.name, dict(call.arguments), raise_on_error=False
                )
        except McpError as error:
            # El servidor respondió, pero rechazó el pedido (por ejemplo,
            # argumentos que no cumplen el schema). El LLM puede corregirlo.
            logger.info(
                "tool.call",
                extra={
                    "tool": call.name,
                    "is_error": True,
                    "latency_ms": _ms_since(started),
                    "error": str(error),
                },
            )
            return ToolResult(content=f"tool call rejected: {error}", is_error=True)
        except Exception as error:
            # Cualquier otra cosa en este borde es I/O: red caída, servidor
            # apagado, timeout de conexión. No hay nada que el LLM pueda hacer.
            logger.error("tool.unavailable", extra={"tool": call.name, "error": str(error)})
            raise ToolGatewayUnavailableError(f"cannot call '{call.name}': {error}") from error
        logger.info(
            "tool.call",
            extra={
                "tool": call.name,
                "is_error": result.is_error,
                "latency_ms": _ms_since(started),
            },
        )
        return ToolResult(
            content=_as_text(result.structured_content, result.content),
            is_error=result.is_error,
        )


def _ms_since(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def _as_text(structured: Any, blocks: Sequence[ContentBlock]) -> str:
    """El LLM lee texto: se prefiere el JSON estructurado si la tool lo devuelve."""
    if structured is not None:
        return json.dumps(structured, ensure_ascii=False, default=str)
    return "\n".join(block.text for block in blocks if isinstance(block, TextContent))
