"""Adaptadores SQLite del commander: cola de logs, incidentes y verificación.

Comparte la base con el MCP server y el simulador (WAL + busy_timeout para
que convivan). La tabla `logs` la crea el mundo (mcp-ops-tools); la tabla
`incidents` es del commander y la crea `init_incidents`.

Fechas: texto ISO 8601 en UTC con microsegundos, el mismo formato canónico
que usa mcp-ops-tools, así comparar textos equivale a comparar fechas.
"""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import aiosqlite

from commander.application.ports import QueueStatus
from commander.domain.entities.incident import Incident
from commander.domain.value_objects.error_log import ErrorLog
from commander.domain.value_objects.fingerprint import Fingerprint
from commander.domain.value_objects.incident_status import TERMINAL_STATUSES

BUSY_TIMEOUT_MS = 5000

INCIDENTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    id           TEXT PRIMARY KEY,
    fingerprint  TEXT NOT NULL,
    service      TEXT NOT NULL,
    log_id       INTEGER NOT NULL,
    status       TEXT NOT NULL,
    opened_at    TEXT NOT NULL,
    closed_at    TEXT,
    root_cause   TEXT,
    timeline     TEXT NOT NULL  -- arreglo JSON de {at, status, note}
);
CREATE INDEX IF NOT EXISTS idx_incidents_service ON incidents (service, closed_at);
"""


def to_db_ts(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def from_db_ts(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


@asynccontextmanager
async def connect(db_path: str | Path) -> AsyncIterator[aiosqlite.Connection]:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        await db.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        yield db


async def init_incidents(db_path: str | Path) -> None:
    """Crea la tabla del commander. Falla claro si el mundo no existe todavía."""
    async with connect(db_path) as db:
        async with db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'logs'"
        ) as cursor:
            if await cursor.fetchone() is None:
                raise RuntimeError(
                    f"table 'logs' not found in {db_path}: start mcp-ops-tools or run "
                    "ops-simulator reset first (they create the world schema)"
                )
        await db.executescript(INCIDENTS_SCHEMA)
        await db.commit()


# --- cola ---

# Una sola sentencia elige y marca la fila: SQLite toma el lock de escritura
# para toda la sentencia, así que dos watchers nunca reclaman el mismo log.
# RETURNING requiere SQLite 3.35+ (Python 3.13 trae una versión más nueva).
CLAIM = """
UPDATE logs
SET status = 'processing', locked_at = ?, attempts = attempts + 1
WHERE id = (
    SELECT id FROM logs
    WHERE status = 'unprocessed' AND level = 'ERROR'
    ORDER BY id
    LIMIT 1
)
RETURNING id, ts, service, message
"""

RELEASE_EXPIRED = """
UPDATE logs
SET status = CASE WHEN attempts >= ? THEN 'failed' ELSE 'unprocessed' END,
    locked_at = NULL
WHERE status = 'processing' AND locked_at < ?
"""


class SqliteLogQueue:
    def __init__(self, db_path: str | Path) -> None:
        self._db_path = db_path

    async def claim(self) -> ErrorLog | None:
        async with connect(self._db_path) as db:
            async with db.execute(CLAIM, (to_db_ts(datetime.now(UTC)),)) as cursor:
                row = await cursor.fetchone()
            await db.commit()
        if row is None:
            return None
        return ErrorLog(
            id=row["id"],
            ts=from_db_ts(row["ts"]),
            service=row["service"],
            message=row["message"],
        )

    async def complete(
        self,
        log_id: int,
        status: QueueStatus,
        incident_id: str,
        fingerprint: Fingerprint,
    ) -> None:
        async with connect(self._db_path) as db:
            await db.execute(
                "UPDATE logs SET status = ?, incident_id = ?, fingerprint = ?, locked_at = NULL "
                "WHERE id = ?",
                (status.value, incident_id, fingerprint.value, log_id),
            )
            await db.commit()

    async def release(self, log_id: int) -> None:
        async with connect(self._db_path) as db:
            await db.execute(
                "UPDATE logs SET status = 'unprocessed', locked_at = NULL "
                "WHERE id = ? AND status = 'processing'",
                (log_id,),
            )
            await db.commit()

    async def release_expired(self, lease_seconds: float, max_attempts: int) -> int:
        limit = to_db_ts(datetime.now(UTC) - timedelta(seconds=lease_seconds))
        async with connect(self._db_path) as db:
            cursor = await db.execute(RELEASE_EXPIRED, (max_attempts, limit))
            await db.commit()
        return cursor.rowcount


# --- incidentes ---

UPSERT_INCIDENT = """
INSERT INTO incidents (id, fingerprint, service, log_id, status, opened_at, closed_at,
                       root_cause, timeline)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (id) DO UPDATE SET
    status = excluded.status,
    closed_at = excluded.closed_at,
    root_cause = excluded.root_cause,
    timeline = excluded.timeline
"""

FIND_RELATED = """
SELECT id FROM incidents
WHERE service = ?
  AND (closed_at IS NULL OR closed_at >= ?)
ORDER BY opened_at DESC
LIMIT 1
"""


class SqliteIncidentStore:
    """`cooldown_s`: un incidente cerrado sigue "absorbiendo" los logs con su
    huella durante este tiempo. Evita que, apenas falla o se resuelve uno, el
    siguiente ERROR igual abra otro incidente al instante (y se encadenen
    decenas de investigaciones del mismo problema)."""

    def __init__(self, db_path: str | Path, cooldown_s: float = 120.0) -> None:
        self._db_path = db_path
        self._cooldown = timedelta(seconds=cooldown_s)

    async def save(self, incident: Incident) -> None:
        timeline = incident.timeline
        closed_at = to_db_ts(timeline[-1].at) if incident.status in TERMINAL_STATUSES else None
        root_cause = incident.diagnosis.root_cause if incident.diagnosis else None
        entries = [
            {"at": to_db_ts(entry.at), "status": entry.status.value, "note": entry.note}
            for entry in timeline
        ]
        async with connect(self._db_path) as db:
            await db.execute(
                UPSERT_INCIDENT,
                (
                    incident.id,
                    incident.fingerprint.value,
                    incident.log.service,
                    incident.log.id,
                    incident.status.value,
                    to_db_ts(timeline[0].at),
                    closed_at,
                    root_cause,
                    json.dumps(entries),
                ),
            )
            await db.commit()

    async def find_related(self, service: str, log_ts: datetime) -> str | None:
        async with connect(self._db_path) as db:
            # closed_at >= log_ts - cooldown  <=>  el log ocurrió antes de que
            # terminara el cooldown del incidente.
            limit = to_db_ts(log_ts - self._cooldown)
            async with db.execute(FIND_RELATED, (service, limit)) as cursor:
                row = await cursor.fetchone()
        return None if row is None else str(row["id"])

    async def close_abandoned(self, reason: str) -> int:
        now = to_db_ts(datetime.now(UTC))
        async with connect(self._db_path) as db:
            # json_insert con '$[#]' agrega al final del arreglo del timeline.
            cursor = await db.execute(
                "UPDATE incidents SET status = 'failed', closed_at = ?, "
                "timeline = json_insert(timeline, '$[#]', "
                "json_object('at', ?, 'status', 'failed', 'note', ?)) "
                "WHERE closed_at IS NULL",
                (now, now, reason),
            )
            await db.commit()
        return cursor.rowcount


# --- verificación ---


class SqliteRecoveryCheck:
    """Mira la misma tabla de logs: ¿el servicio siguió escribiendo ERRORs?"""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = db_path

    async def errors_since(self, service: str, since: datetime) -> int:
        async with (
            connect(self._db_path) as db,
            db.execute(
                "SELECT COUNT(*) AS n FROM logs WHERE service = ? AND level = 'ERROR' AND ts >= ?",
                (service, to_db_ts(since)),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return int(row["n"]) if row else 0

    async def healthy_logs_since(self, service: str, since: datetime) -> int:
        async with (
            connect(self._db_path) as db,
            db.execute(
                "SELECT COUNT(*) AS n FROM logs WHERE service = ? AND level != 'ERROR' AND ts >= ?",
                (service, to_db_ts(since)),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return int(row["n"]) if row else 0


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)
