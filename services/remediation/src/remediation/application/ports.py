"""Puertos de salida de remediation."""

from dataclasses import dataclass
from typing import Protocol

from remediation.domain.action_request import ActionRequest


class ActionRejectedError(Exception):
    """El sistema operado rechazó la acción (por ejemplo, versión inexistente)."""


class ActionExecutorUnavailableError(Exception):
    """No se pudo hablar con el sistema operado."""


@dataclass(frozen=True)
class ExecutionReport:
    summary: str
    changed: bool


class ActionExecutor(Protocol):
    """Ejecuta una acción ya aprobada (lo implementa el cliente MCP).

    Contrato:
    - Devuelve qué pasó, y si el estado cambió o la acción ya estaba aplicada.
    - Lanza `ActionRejectedError` si el sistema operado rechaza el pedido.
    - Lanza `ActionExecutorUnavailableError` si no lo puede contactar.
    """

    async def execute(self, request: ActionRequest) -> ExecutionReport: ...
