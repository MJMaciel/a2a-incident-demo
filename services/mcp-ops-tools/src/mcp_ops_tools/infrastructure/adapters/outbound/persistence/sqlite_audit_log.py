import json
from pathlib import Path

from mcp_ops_tools.application.ports.outbound.audit_log import AuditEntry
from mcp_ops_tools.infrastructure.adapters.outbound.persistence.database import (
    connect,
    to_db_ts,
)

INSERT = "INSERT INTO audit (at, action, service, details, reason) VALUES (?, ?, ?, ?, ?)"


class SqliteAuditLog:
    """Implementa el puerto AuditLog sobre la tabla `audit` (solo inserta)."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = db_path

    async def record(self, entry: AuditEntry) -> None:
        async with connect(self._db_path) as db:
            await db.execute(
                INSERT,
                (
                    to_db_ts(entry.at),
                    entry.action,
                    entry.service,
                    json.dumps(dict(entry.details), sort_keys=True),
                    entry.reason,
                ),
            )
            await db.commit()
