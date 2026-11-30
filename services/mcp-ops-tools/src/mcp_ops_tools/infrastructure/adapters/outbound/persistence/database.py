from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import aiosqlite

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
BUSY_TIMEOUT_MS = 5000


async def init_db(db_path: str | Path) -> None:
    """Crea las tablas si no existen. Es idempotente: se puede llamar siempre."""
    async with aiosqlite.connect(db_path) as db:
        await db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        await db.commit()


@asynccontextmanager
async def connect(db_path: str | Path) -> AsyncIterator[aiosqlite.Connection]:
    """Abre una conexión configurada igual para todos los repositorios."""
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        await db.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        yield db


def to_db_ts(value: datetime) -> str:
    """datetime con zona horaria -> texto canónico en UTC."""
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def from_db_ts(value: str) -> datetime:
    """Texto de la base -> datetime en UTC.

    La base guarda siempre UTC; si una fila vieja no trae zona horaria,
    se asume UTC en lugar de fallar.
    """
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)
