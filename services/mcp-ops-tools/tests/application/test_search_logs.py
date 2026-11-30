import asyncio
from datetime import UTC, datetime

from mcp_ops_tools.application.use_cases.search_logs import SearchLogs
from mcp_ops_tools.domain.entities.log_entry import LogEntry
from mcp_ops_tools.domain.entities.log_query import LogQuery
from mcp_ops_tools.domain.value_objects.log_level import LogLevel


class FakeLogRepository:
    """Implementa el puerto LogRepository en memoria, sin base de datos.

    Además de devolver datos, recuerda qué consultas recibió (un "spy"),
    para poder verificar cómo lo llamó el caso de uso.
    """

    def __init__(self, entries: list[LogEntry] | None = None) -> None:
        self.entries = entries or []
        self.received: list[LogQuery] = []

    async def search(self, query: LogQuery) -> list[LogEntry]:
        self.received.append(query)
        return self.entries[: query.limit]


def make_entry(entry_id: int) -> LogEntry:
    return LogEntry(
        id=entry_id,
        ts=datetime(2026, 11, 28, 10, 0, tzinfo=UTC),
        service="payments-api",
        level=LogLevel.ERROR,
        message=f"error {entry_id}",
    )


def test_returns_entries_from_repository() -> None:
    entries = [make_entry(1), make_entry(2)]
    use_case = SearchLogs(FakeLogRepository(entries))

    result = asyncio.run(use_case.execute(LogQuery()))

    assert result == entries


def test_passes_the_same_query_to_repository() -> None:
    repository = FakeLogRepository()
    use_case = SearchLogs(repository)
    query = LogQuery(service="payments-api", levels=(LogLevel.ERROR,), limit=10)

    asyncio.run(use_case.execute(query))

    assert repository.received == [query]


def test_returns_empty_list_when_there_are_no_logs() -> None:
    use_case = SearchLogs(FakeLogRepository())

    result = asyncio.run(use_case.execute(LogQuery()))

    assert result == []
