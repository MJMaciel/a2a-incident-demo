from pathlib import Path

import aiosqlite

from mcp_ops_tools.domain.entities.log_entry import LogEntry
from mcp_ops_tools.domain.entities.log_query import LogQuery
from mcp_ops_tools.domain.errors.exceptions import LogNotFoundError
from mcp_ops_tools.domain.value_objects.log_level import LogLevel
from mcp_ops_tools.infrastructure.adapters.outbound.persistence.database import (
    connect,
    from_db_ts,
    to_db_ts,
)

LIKE_ESCAPE = "\\"


class SqliteLogRepository:
    """Implementa el puerto LogRepository sobre la tabla `logs`.

    Es el único lugar del servicio que conoce el SQL de logs.
    """

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = db_path

    async def search(self, query: LogQuery) -> list[LogEntry]:
        sql, params = build_search_sql(query)
        async with connect(self._db_path) as db, db.execute(sql, params) as cursor:
            rows = await cursor.fetchall()
        return [_to_entry(row) for row in rows]

    async def around(self, log_id: int, window: int) -> list[LogEntry]:
        async with connect(self._db_path) as db:
            async with db.execute(SELECT_BY_ID, (log_id,)) as cursor:
                target = await cursor.fetchone()
            if target is None:
                raise LogNotFoundError(log_id)
            service = target["service"]
            async with db.execute(SELECT_BEFORE, (service, log_id, window)) as cursor:
                before = await cursor.fetchall()
            async with db.execute(SELECT_AFTER, (service, log_id, window)) as cursor:
                after = await cursor.fetchall()
        rows = [*reversed(list(before)), target, *after]
        return [_to_entry(row) for row in rows]


_COLUMNS = "SELECT id, ts, service, level, message FROM logs"
SELECT_BY_ID = f"{_COLUMNS} WHERE id = ?"
SELECT_BEFORE = f"{_COLUMNS} WHERE service = ? AND id < ? ORDER BY id DESC LIMIT ?"
SELECT_AFTER = f"{_COLUMNS} WHERE service = ? AND id > ? ORDER BY id ASC LIMIT ?"


def build_search_sql(query: LogQuery) -> tuple[str, list[object]]:
    """Traduce un LogQuery a SQL parametrizado.

    Los valores siempre viajan como parámetros (`?`); el texto del SQL solo
    se arma con fragmentos fijos, así no hay inyección posible.
    """
    conditions: list[str] = []
    params: list[object] = []

    if query.service is not None:
        conditions.append("service = ?")
        params.append(query.service)
    if query.text:
        conditions.append(f"message LIKE ? ESCAPE '{LIKE_ESCAPE}'")
        params.append(f"%{_escape_like(query.text)}%")
    if query.since is not None:
        conditions.append("ts >= ?")
        params.append(to_db_ts(query.since))
    if query.until is not None:
        conditions.append("ts < ?")
        params.append(to_db_ts(query.until))
    if query.levels:
        placeholders = ", ".join("?" for _ in query.levels)
        conditions.append(f"level IN ({placeholders})")
        params.extend(level.value for level in query.levels)

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    sql = (
        "SELECT id, ts, service, level, message FROM logs "
        f"{where} ORDER BY ts DESC, id DESC LIMIT ?"
    )
    params.append(query.limit)
    return sql, params


def _escape_like(text: str) -> str:
    """Evita que `%` y `_` del texto buscado actúen como comodines."""
    return (
        text.replace(LIKE_ESCAPE, LIKE_ESCAPE * 2)
        .replace("%", f"{LIKE_ESCAPE}%")
        .replace("_", f"{LIKE_ESCAPE}_")
    )


def _to_entry(row: aiosqlite.Row) -> LogEntry:
    return LogEntry(
        id=row["id"],
        ts=from_db_ts(row["ts"]),
        service=row["service"],
        level=LogLevel(row["level"]),
        message=row["message"],
    )
