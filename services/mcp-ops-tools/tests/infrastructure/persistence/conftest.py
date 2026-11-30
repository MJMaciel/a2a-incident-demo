import asyncio
import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest

from mcp_ops_tools.infrastructure.adapters.outbound.persistence.database import (
    init_db,
    to_db_ts,
)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """Una base SQLite real y vacía por test, en una carpeta temporal."""
    path = tmp_path / "ops.db"
    asyncio.run(init_db(path))
    return path


@pytest.fixture
def add_log(db_path: Path) -> Callable[..., None]:
    """Inserta un log directamente con sqlite3, sin pasar por el repositorio."""

    def _add(
        ts: datetime,
        message: str,
        service: str = "payments-api",
        level: str = "ERROR",
    ) -> None:
        with closing(sqlite3.connect(db_path)) as conn, conn:
            conn.execute(
                "INSERT INTO logs (ts, service, level, message) VALUES (?, ?, ?, ?)",
                (to_db_ts(ts), service, level, message),
            )

    return _add


@pytest.fixture
def add_service(db_path: Path) -> Callable[..., None]:
    """Inserta una fila en world_state directamente con sqlite3."""

    def _add(
        name: str,
        version: str = "v1.0.0",
        replicas: int = 2,
        memory_mb: int = 256,
        flags: list[str] | None = None,
    ) -> None:
        with closing(sqlite3.connect(db_path)) as conn, conn:
            conn.execute(
                "INSERT INTO world_state (name, version, replicas, memory_mb, flags) "
                "VALUES (?, ?, ?, ?, ?)",
                (name, version, replicas, memory_mb, json.dumps(flags or [])),
            )

    return _add
