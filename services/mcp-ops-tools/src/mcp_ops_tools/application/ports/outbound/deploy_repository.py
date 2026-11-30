from typing import Protocol

from mcp_ops_tools.domain.entities.deploy import Deploy


class DeployRepository(Protocol):
    """Puerto de salida: historial de despliegues de cada servicio."""

    async def list_for(self, service: str, limit: int) -> list[Deploy]:
        """Los despliegues más recientes primero. Lista vacía si no hay."""
        ...

    async def record(self, deploy: Deploy) -> None: ...
