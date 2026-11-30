from mcp_ops_tools.application.ports.outbound.service_repository import (
    ServiceRepository,
)
from mcp_ops_tools.domain.entities.service_state import ServiceState


class GetServiceState:
    """Caso de uso: obtener el estado actual de un servicio.

    Puerto de entrada de la tool `get_service_state`. Si el servicio no
    existe, deja pasar `ServiceNotFoundError`: traducirlo a una respuesta
    de la tool es trabajo del adaptador MCP.
    """

    def __init__(self, repository: ServiceRepository) -> None:
        self._repository = repository

    async def execute(self, service: str) -> ServiceState:
        return await self._repository.get_state(service)
