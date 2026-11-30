from dataclasses import dataclass
from datetime import datetime

from commander.domain.errors.exceptions import InvalidErrorLogError, NaiveDatetimeError


@dataclass(frozen=True)
class ErrorLog:
    """El log de error que disparó el incidente, tal como lo reclamó el watcher.

    Es el modelo propio del commander: se parece al `LogEvent` de logs-analyst
    y al `LogEntry` del MCP server, pero cada servicio tiene el suyo.
    """

    id: int
    ts: datetime
    service: str
    message: str

    def __post_init__(self) -> None:
        if self.ts.utcoffset() is None:
            raise NaiveDatetimeError("ts")
        if not self.service.strip():
            raise InvalidErrorLogError("an error log needs its service")
