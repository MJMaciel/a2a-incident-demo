import json
from pathlib import Path

import aiosqlite

from mcp_ops_tools.domain.entities.service_state import ServiceState
from mcp_ops_tools.domain.errors.exceptions import ServiceNotFoundError
from mcp_ops_tools.infrastructure.adapters.outbound.persistence.database import connect

SELECT_STATE = "SELECT name, version, replicas, memory_mb, flags FROM world_state WHERE name = ?"


class SqliteServiceRepository:
    """Implementa el puerto ServiceRepository sobre la tabla `world_state`."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = db_path

    async def get_state(self, service: str) -> ServiceState:
        async with (
            connect(self._db_path) as db,
            db.execute(SELECT_STATE, (service,)) as cursor,
        ):
            row = await cursor.fetchone()
        if row is None:
            raise ServiceNotFoundError(service)
        return _to_state(row)

    async def save(self, state: ServiceState) -> None:
        async with connect(self._db_path) as db:
            cursor = await db.execute(UPDATE_STATE, _to_params(state))
            await db.commit()
        if cursor.rowcount == 0:
            raise ServiceNotFoundError(state.name)


UPDATE_STATE = (
    "UPDATE world_state SET version = ?, replicas = ?, memory_mb = ?, flags = ? WHERE name = ?"
)


def _to_params(state: ServiceState) -> tuple[object, ...]:
    flags = json.dumps(sorted(state.flags))
    return (state.version, state.replicas, state.memory_mb, flags, state.name)


def _to_state(row: aiosqlite.Row) -> ServiceState:
    return ServiceState(
        name=row["name"],
        version=row["version"],
        replicas=row["replicas"],
        memory_mb=row["memory_mb"],
        flags=frozenset(json.loads(row["flags"])),
    )
