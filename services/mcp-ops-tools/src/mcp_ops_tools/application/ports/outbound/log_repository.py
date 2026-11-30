from typing import Protocol

from mcp_ops_tools.domain.entities.log_entry import LogEntry
from mcp_ops_tools.domain.entities.log_query import LogQuery


class LogRepository(Protocol):
    """Puerto de salida: cualquier fuente de logs (SQLite, Mongo, Loki...).

    Contrato que debe cumplir toda implementación:
    - Devuelve como máximo `query.limit` entradas.
    - Ordenadas de la más reciente a la más antigua.
    - Lista vacía si no hay resultados, nunca `None`.
    - `since` es inclusivo y `until` exclusivo: [since, until).
    """

    async def search(self, query: LogQuery) -> list[LogEntry]: ...

    async def around(self, log_id: int, window: int) -> list[LogEntry]:
        """Hasta `window` logs antes y después de `log_id`, del mismo servicio.

        Orden cronológico, incluye el propio log. Lanza `LogNotFoundError`
        si `log_id` no existe.
        """
        ...
