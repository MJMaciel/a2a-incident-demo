from typing import Protocol

from mcp_ops_tools.domain.entities.service_state import ServiceState


class ServiceRepository(Protocol):
    """Puerto de salida: de dónde sale el estado de los servicios.

    Contrato que debe cumplir toda implementación:
    - Devuelve el estado actual del servicio `service`.
    - Si el servicio no existe, lanza `ServiceNotFoundError`; nunca devuelve `None`.
    """

    async def get_state(self, service: str) -> ServiceState: ...

    async def save(self, state: ServiceState) -> None:
        """Persiste el nuevo estado de un servicio que ya existe."""
        ...
