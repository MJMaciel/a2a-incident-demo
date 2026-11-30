from typing import Protocol

from logs_analyst.application.dto.tools import ToolCall, ToolResult, ToolSpec


class ToolGateway(Protocol):
    """Puerto hacia las tools externas (lo implementará el cliente MCP).

    Es genérico a propósito: el LLM elige qué tool usar en tiempo de
    ejecución, así que la aplicación necesita listarlas y llamarlas por nombre.

    Contrato:
    - `list_tools` devuelve las tools que ofrece el servidor.
    - `call_tool` devuelve `ToolResult(is_error=True)` cuando la tool falla
      por el pedido (argumentos inválidos, servicio inexistente): el agente
      puede leer el error y corregirse.
    - Lanza `ToolGatewayUnavailableError` si no puede hablar con el servidor.
    """

    async def list_tools(self) -> list[ToolSpec]: ...

    async def call_tool(self, call: ToolCall) -> ToolResult: ...
