from typing import Protocol

from auth_server.domain.clients import ClientRegistration


class ClientRepository(Protocol):
    """De dónde salen los clients registrados.

    Devuelve `None` si el client no existe: aquí "no encontrado" es un caso
    normal que el caso de uso convierte en `invalid_client`.
    """

    async def get(self, client_id: str) -> ClientRegistration | None: ...
