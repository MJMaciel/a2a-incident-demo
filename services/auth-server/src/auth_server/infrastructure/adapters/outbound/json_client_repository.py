import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from auth_server.domain.clients import ClientRegistration


class JsonClientRepository:
    """Implementa ClientRepository con clients cargados de un JSON al arrancar.

    El archivo guarda solo el hash de cada secreto, nunca el secreto en claro.
    """

    def __init__(self, clients: Iterable[ClientRegistration]) -> None:
        self._clients = {client.client_id: client for client in clients}

    @classmethod
    def from_file(cls, path: str | Path) -> "JsonClientRepository":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(_parse(item) for item in data["clients"])

    async def get(self, client_id: str) -> ClientRegistration | None:
        return self._clients.get(client_id)


def _parse(item: dict[str, Any]) -> ClientRegistration:
    return ClientRegistration(
        client_id=item["client_id"],
        secret_hash=item["secret_sha256"],
        grants={audience: frozenset(scopes) for audience, scopes in item["grants"].items()},
        token_ttl_seconds=item.get("token_ttl_seconds", 300),
    )
