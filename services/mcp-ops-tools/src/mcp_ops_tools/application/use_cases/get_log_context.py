from mcp_ops_tools.application.ports.outbound.log_repository import LogRepository
from mcp_ops_tools.domain.entities.log_entry import LogEntry

MAX_WINDOW = 50


class GetLogContext:
    """Caso de uso: los logs vecinos de un log, para ver qué pasó alrededor."""

    def __init__(self, logs: LogRepository) -> None:
        self._logs = logs

    async def execute(self, log_id: int, window: int = 10) -> list[LogEntry]:
        return await self._logs.around(log_id, min(max(window, 1), MAX_WINDOW))
