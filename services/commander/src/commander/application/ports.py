"""Puertos de salida del commander.

A diferencia de logs-analyst (donde el LLM elige la tool y el puerto es
genérico), aquí el workflow es fijo: el commander sabe exactamente qué pide
y a quién. Por eso los puertos son tipados y hablan en términos del dominio
(`DiagnosisReport`, `RemediationReport`): cómo se descubre al agente, con qué
token se le habla y en qué JSON viaja el pedido es problema de los adaptadores.
"""

from datetime import datetime
from enum import StrEnum
from typing import Protocol

from commander.domain.entities.incident import Incident
from commander.domain.value_objects.error_log import ErrorLog
from commander.domain.value_objects.fingerprint import Fingerprint
from commander.domain.value_objects.reports import (
    DiagnosisReport,
    ProposedAction,
    RemediationReport,
)


class PeerUnavailableError(Exception):
    """No se pudo obtener respuesta útil de otro agente.

    Cubre: ningún agente ofrece la skill, el agente no responde, rechazó el
    pedido, falló la tarea o devolvió algo ilegible. Para el workflow todos
    significan lo mismo: el incidente falla con este motivo.
    """


class Analyst(Protocol):
    async def diagnose(self, log: ErrorLog, incident_id: str) -> DiagnosisReport: ...


class Remediator(Protocol):
    async def remediate(self, action: ProposedAction, incident_id: str) -> RemediationReport: ...


class RecoveryCheck(Protocol):
    async def errors_since(self, service: str, since: datetime) -> int:
        """Cuántos logs ERROR escribió `service` desde `since`."""
        ...

    async def healthy_logs_since(self, service: str, since: datetime) -> int:
        """Cuántos logs no-ERROR escribió `service` desde `since`.

        Un servicio caído tampoco escribe ERRORs: sin latido no hay recuperación.
        """
        ...


class IncidentStore(Protocol):
    async def save(self, incident: Incident) -> None:
        """Crea o actualiza el incidente (con su estado y su timeline)."""
        ...

    async def find_related(self, service: str, log_ts: datetime) -> str | None:
        """El id del incidente al que pertenece un ERROR de `service`, si existe.

        Se agrupa por servicio, no por huella: un mismo problema produce
        mensajes distintos (OOMKilled y OutOfMemoryError son el mismo leak).
        Pertenece si el incidente del servicio sigue abierto, o si se cerró
        hace menos que el cooldown respecto del momento del log.
        """
        ...

    async def close_abandoned(self, reason: str) -> int:
        """Marca como FAILED los incidentes que quedaron sin cerrar (por
        ejemplo, si el proceso murió a mitad). Devuelve cuántos cerró."""
        ...


class Clock(Protocol):
    def now(self) -> datetime: ...


class QueueStatus(StrEnum):
    """Estados de un log en la cola. El watcher es su único dueño."""

    UNPROCESSED = "unprocessed"
    PROCESSING = "processing"
    RESOLVED = "resolved"
    ESCALATED = "escalated"
    FAILED = "failed"
    IGNORED = "ignored"  # duplicado de un incidente ya abierto


class LogQueue(Protocol):
    """La tabla de logs vista como cola de trabajo (claim + lease).

    Es un puerto distinto del `LogRepository` del MCP server: aquel es una
    consulta de lectura; este escribe estados de forma atómica.
    """

    async def claim(self) -> ErrorLog | None:
        """Toma el ERROR sin procesar más antiguo y lo marca `processing`.

        Atómico: dos watchers nunca reciben el mismo log. `None` si no hay.
        """
        ...

    async def complete(
        self,
        log_id: int,
        status: QueueStatus,
        incident_id: str,
        fingerprint: Fingerprint,
    ) -> None: ...

    async def release(self, log_id: int) -> None:
        """Devuelve un log a `unprocessed` (por ejemplo, al apagar)."""
        ...

    async def release_expired(self, lease_seconds: float, max_attempts: int) -> int:
        """Logs en `processing` con el lease vencido: vuelven a la cola, o a
        `failed` si ya agotaron sus intentos. Devuelve cuántos se movieron."""
        ...
