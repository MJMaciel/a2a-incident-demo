import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from mcp_ops_tools.domain.entities.log_entry import LogEntry
from mcp_ops_tools.domain.entities.log_query import LogQuery
from mcp_ops_tools.domain.value_objects.log_level import LogLevel
from mcp_ops_tools.infrastructure.adapters.outbound.persistence.sqlite_log_repository import (
    SqliteLogRepository,
)

T0 = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)


def search(db_path: Path, query: LogQuery) -> list[LogEntry]:
    return asyncio.run(SqliteLogRepository(db_path).search(query))


def test_filters_by_service(db_path: Path, add_log: Callable[..., None]) -> None:
    add_log(T0, "timeout", service="payments-api")
    add_log(T0, "timeout", service="orders-api")

    result = search(db_path, LogQuery(service="orders-api"))

    assert [entry.service for entry in result] == ["orders-api"]


def test_filters_by_levels(db_path: Path, add_log: Callable[..., None]) -> None:
    add_log(T0, "started", level="INFO")
    add_log(T0, "slow response", level="WARNING")
    add_log(T0, "crashed", level="ERROR")

    result = search(db_path, LogQuery(levels=(LogLevel.WARNING, LogLevel.ERROR)))

    assert {entry.level for entry in result} == {LogLevel.WARNING, LogLevel.ERROR}


def test_text_search_treats_percent_as_literal(db_path: Path, add_log: Callable[..., None]) -> None:
    add_log(T0, "disk at 100% usage")
    add_log(T0, "connection refused")

    result = search(db_path, LogQuery(text="%"))

    assert [entry.message for entry in result] == ["disk at 100% usage"]


def test_time_window_includes_since_and_excludes_until(
    db_path: Path, add_log: Callable[..., None]
) -> None:
    add_log(T0, "before")
    add_log(T0 + timedelta(minutes=5), "inside")
    add_log(T0 + timedelta(minutes=10), "at until")

    query = LogQuery(since=T0 + timedelta(minutes=5), until=T0 + timedelta(minutes=10))
    result = search(db_path, query)

    assert [entry.message for entry in result] == ["inside"]


def test_returns_newest_first_and_respects_limit(
    db_path: Path, add_log: Callable[..., None]
) -> None:
    add_log(T0, "first")
    add_log(T0 + timedelta(minutes=1), "second")
    add_log(T0 + timedelta(minutes=2), "third")

    result = search(db_path, LogQuery(limit=2))

    assert [entry.message for entry in result] == ["third", "second"]


def test_timestamps_come_back_in_utc(db_path: Path, add_log: Callable[..., None]) -> None:
    buenos_aires = timezone(timedelta(hours=-3))
    add_log(datetime(2026, 11, 28, 7, 0, tzinfo=buenos_aires), "local time")

    [entry] = search(db_path, LogQuery())

    assert entry.ts == T0
    assert entry.ts.utcoffset() == timedelta(0)


def test_returns_empty_list_when_nothing_matches(db_path: Path) -> None:
    assert search(db_path, LogQuery(service="ghost-service")) == []
