from pathlib import Path

from mcp_ops_tools.domain.entities.deploy import Deploy
from mcp_ops_tools.infrastructure.adapters.outbound.persistence.database import (
    connect,
    from_db_ts,
    to_db_ts,
)

SELECT_FOR_SERVICE = (
    "SELECT service, version, deployed_at FROM deploys "
    "WHERE service = ? ORDER BY deployed_at DESC, id DESC LIMIT ?"
)
INSERT = "INSERT INTO deploys (service, version, deployed_at) VALUES (?, ?, ?)"


class SqliteDeployRepository:
    """Implementa el puerto DeployRepository sobre la tabla `deploys`."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = db_path

    async def list_for(self, service: str, limit: int) -> list[Deploy]:
        async with (
            connect(self._db_path) as db,
            db.execute(SELECT_FOR_SERVICE, (service, limit)) as cursor,
        ):
            rows = await cursor.fetchall()
        return [
            Deploy(row["service"], row["version"], from_db_ts(row["deployed_at"])) for row in rows
        ]

    async def record(self, deploy: Deploy) -> None:
        async with connect(self._db_path) as db:
            await db.execute(INSERT, (deploy.service, deploy.version, to_db_ts(deploy.deployed_at)))
            await db.commit()
