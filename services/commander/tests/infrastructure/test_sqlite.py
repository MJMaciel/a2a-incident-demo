"""Cola e incidentes contra un SQLite real en una carpeta temporal."""

import asyncio
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from commander.application.ports import QueueStatus
from commander.domain.entities.incident import Incident
from commander.domain.value_objects.error_log import ErrorLog
from commander.domain.value_objects.reports import DiagnosisReport
from commander.infrastructure.sqlite import (
    SqliteIncidentStore,
    SqliteLogQueue,
    SqliteRecoveryCheck,
    init_incidents,
    to_db_ts,
)

T0 = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)

# La tabla `logs` la crea el mundo (mcp-ops-tools); aquí basta su forma.
LOGS_TABLE = """
CREATE TABLE logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, service TEXT NOT NULL,
    level TEXT NOT NULL, message TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'unprocessed',
    attempts INTEGER NOT NULL DEFAULT 0, locked_at TEXT, fingerprint TEXT, incident_id TEXT
)
"""


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "ops.db"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(LOGS_TABLE)
    asyncio.run(init_incidents(path))
    return path


def add_log(db_path: Path, message: str, level: str = "ERROR", minutes: int = 0) -> None:
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute(
            "INSERT INTO logs (ts, service, level, message) VALUES (?, 'payments-api', ?, ?)",
            (to_db_ts(T0 + timedelta(minutes=minutes)), level, message),
        )


def status_of(db_path: Path, log_id: int) -> str:
    with closing(sqlite3.connect(db_path)) as db:
        return str(db.execute("SELECT status FROM logs WHERE id = ?", (log_id,)).fetchone()[0])


def test_init_fails_clearly_without_the_world_schema(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="logs"):
        asyncio.run(init_incidents(tmp_path / "empty.db"))


def test_claim_takes_only_errors_oldest_first_and_never_twice(db_path: Path) -> None:
    add_log(db_path, "fine", level="INFO")
    add_log(db_path, "first error")
    add_log(db_path, "second error")
    queue = SqliteLogQueue(db_path)

    async def claim_concurrently() -> list[ErrorLog | None]:
        return list(await asyncio.gather(*(queue.claim() for _ in range(4))))

    claimed = [log for log in asyncio.run(claim_concurrently()) if log is not None]

    assert sorted(log.message for log in claimed) == ["first error", "second error"]
    assert status_of(db_path, 2) == "processing"


def test_expired_leases_go_back_or_fail_after_max_attempts(db_path: Path) -> None:
    add_log(db_path, "boom")
    queue = SqliteLogQueue(db_path)
    asyncio.run(queue.claim())

    assert asyncio.run(queue.release_expired(lease_seconds=-1, max_attempts=3)) == 1
    assert status_of(db_path, 1) == "unprocessed"

    asyncio.run(queue.claim())
    asyncio.run(queue.claim())  # ya no hay otro: sigue siendo el mismo log
    asyncio.run(queue.release_expired(lease_seconds=-1, max_attempts=2))
    assert status_of(db_path, 1) == "failed"


def test_related_incident_covers_open_and_recently_closed(db_path: Path) -> None:
    store = SqliteIncidentStore(db_path, cooldown_s=60)
    log = ErrorLog(id=1, ts=T0, service="payments-api", message="OOMKilled")
    incident = Incident.open(log, T0)
    asyncio.run(store.save(incident))

    # Abierto: cualquier ERROR del mismo servicio le pertenece, aunque el
    # mensaje sea otro (OOMKilled y OutOfMemoryError son el mismo leak).
    assert asyncio.run(store.find_related("payments-api", T0 + timedelta(hours=1))) == incident.id

    incident.record_diagnosis(DiagnosisReport("unknown", 0.1), T0 + timedelta(minutes=5))
    asyncio.run(store.save(incident))

    # Cerrado a los 5 min, con 1 min de cooldown: absorbe hasta el minuto 6.
    within_cooldown = T0 + timedelta(minutes=5, seconds=30)
    after_cooldown = T0 + timedelta(minutes=7)
    assert asyncio.run(store.find_related("payments-api", within_cooldown)) == incident.id
    assert asyncio.run(store.find_related("payments-api", after_cooldown)) is None


def test_complete_marks_the_log_and_recovery_counts_errors(db_path: Path) -> None:
    add_log(db_path, "OOMKilled", minutes=0)
    add_log(db_path, "OOMKilled", minutes=10)
    queue = SqliteLogQueue(db_path)
    log = asyncio.run(queue.claim())
    assert log is not None
    incident = Incident.open(log, T0)

    asyncio.run(queue.complete(log.id, QueueStatus.RESOLVED, incident.id, incident.fingerprint))

    assert status_of(db_path, log.id) == "resolved"
    recovery = SqliteRecoveryCheck(db_path)
    assert asyncio.run(recovery.errors_since("payments-api", T0 + timedelta(minutes=5))) == 1


def test_other_services_are_not_related(db_path: Path) -> None:
    store = SqliteIncidentStore(db_path)
    log = ErrorLog(id=1, ts=T0, service="payments-api", message="OOMKilled")
    asyncio.run(store.save(Incident.open(log, T0)))

    assert asyncio.run(store.find_related("orders-api", T0)) is None


def test_abandoned_incidents_are_closed_as_failed(db_path: Path) -> None:
    store = SqliteIncidentStore(db_path, cooldown_s=0)
    log = ErrorLog(id=1, ts=T0, service="payments-api", message="OOMKilled")
    asyncio.run(store.save(Incident.open(log, T0)))  # quedó en diagnosing

    assert asyncio.run(store.close_abandoned("commander restarted")) == 1

    with closing(sqlite3.connect(db_path)) as db:
        status, timeline = db.execute("SELECT status, timeline FROM incidents").fetchone()
    assert status == "failed"
    assert "commander restarted" in timeline
    # Ya no bloquea al servicio: un ERROR posterior abre un incidente nuevo.
    later = datetime.now(UTC) + timedelta(minutes=1)
    assert asyncio.run(store.find_related("payments-api", later)) is None
