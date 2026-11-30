from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class AuditEntry:
    """Qué acción se ejecutó, sobre qué servicio, cuándo y por qué."""

    at: datetime
    action: str
    service: str
    details: Mapping[str, object]
    reason: str


class AuditLog(Protocol):
    """Puerto de salida: registro permanente de toda acción ejecutada."""

    async def record(self, entry: AuditEntry) -> None: ...
