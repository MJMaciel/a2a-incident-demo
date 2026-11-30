from mcp_ops_tools.application.ports.outbound.log_repository import LogRepository
from mcp_ops_tools.domain.entities.log_entry import LogEntry
from mcp_ops_tools.domain.entities.log_query import LogQuery


class SearchLogs:
    """Caso de uso: buscar logs a partir de una consulta ya validada.

    Es el puerto de entrada: la tool MCP lo llama, y él llama al puerto
    de salida. No sabe nada de fastmcp ni de SQLite.
    """

    def __init__(self, repository: LogRepository) -> None:
        self._repository = repository

    async def execute(self, query: LogQuery) -> list[LogEntry]:
        return await self._repository.search(query)
