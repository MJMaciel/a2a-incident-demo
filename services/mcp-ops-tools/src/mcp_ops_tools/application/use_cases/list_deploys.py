from mcp_ops_tools.application.ports.outbound.deploy_repository import DeployRepository
from mcp_ops_tools.application.ports.outbound.service_repository import (
    ServiceRepository,
)
from mcp_ops_tools.domain.entities.deploy import Deploy


class ListDeploys:
    """Caso de uso: historial de versiones de un servicio (para evaluar un rollback)."""

    def __init__(self, deploys: DeployRepository, services: ServiceRepository) -> None:
        self._deploys = deploys
        self._services = services

    async def execute(self, service: str, limit: int = 10) -> list[Deploy]:
        # Un nombre mal escrito es un error, no un historial vacío.
        await self._services.get_state(service)
        return await self._deploys.list_for(service, limit)
