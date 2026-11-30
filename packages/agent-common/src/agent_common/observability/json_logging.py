"""Logs en JSON, una línea por evento.

Convención en todo el servicio: el mensaje es el nombre del evento
("task.completed") y los datos van como campos en `extra`:

    logger.info("tool.call", extra={"tool": "search_logs", "latency_ms": 41})

sale como:

    {"ts": "...", "level": "INFO", "service": "logs-analyst",
     "logger": "...", "event": "tool.call",
     "task_id": "...", "incident_id": "...", "tool": "search_logs", "latency_ms": 41}

Así se puede filtrar por campo (`incident_id`, `event`) en vez de buscar
texto. La configuración se hace una sola vez, en el `main.py` de cada servicio.
"""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from agent_common.observability import log_context

# Atributos que trae todo LogRecord: lo que no esté aquí vino por `extra`.
_STANDARD_ATTRS = frozenset(vars(logging.makeLogRecord({}))) | {"message", "asctime"}

# Librerías que hablan de más en INFO (httpx loguea cada request, el SDK de
# A2A loguea la Agent Card completa cada vez que la baja).
_NOISY_LOGGERS = ("httpx", "httpx2", "httpcore", "mcp", "sse_starlette", "a2a")


class WindowsConnectionResetFilter(logging.Filter):
    """Descarta un falso error conocido de asyncio en Windows.

    Cuando el otro lado cierra una conexión (por ejemplo al terminar un stream
    SSE), el event loop de Windows (Proactor) loguea un ConnectionResetError
    [WinError 10054] desde `_call_connection_lost`, aunque no pasó nada malo.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name != "asyncio" or not record.exc_info:
            return True
        error = record.exc_info[1]
        return not (
            isinstance(error, ConnectionResetError)
            and "_call_connection_lost" in record.getMessage()
        )


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self._service = service

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "service": self._service,
            "logger": record.name,
            "event": record.getMessage(),
        }
        payload.update(log_context.current())
        payload.update(
            {key: value for key, value in vars(record).items() if key not in _STANDARD_ATTRS}
        )
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(service: str, level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service))
    handler.addFilter(WindowsConnectionResetFilter())

    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    for name in _NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
