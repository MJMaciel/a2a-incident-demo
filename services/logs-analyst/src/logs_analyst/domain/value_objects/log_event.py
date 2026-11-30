from dataclasses import dataclass
from datetime import datetime

from logs_analyst.domain.errors.exceptions import NaiveDatetimeError


@dataclass(frozen=True)
class LogEvent:
    """El log de error que dispara una investigación.

    Es el modelo propio de este agente, no el `LogEntry` del MCP server:
    cada servicio define el suyo, aunque se parezcan, para no acoplarse.
    """

    id: int
    ts: datetime
    service: str
    message: str

    def __post_init__(self) -> None:
        if self.ts.utcoffset() is None:
            raise NaiveDatetimeError("ts")
