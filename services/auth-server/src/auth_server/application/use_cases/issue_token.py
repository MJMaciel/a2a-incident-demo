import uuid
from dataclasses import dataclass

from auth_server.application.ports.outbound.client_repository import ClientRepository
from auth_server.application.ports.outbound.clock import Clock
from auth_server.application.ports.outbound.token_signer import TokenSigner
from auth_server.domain.clients import hash_secret, secret_matches
from auth_server.domain.errors import InvalidClientError

# Se compara contra esto cuando el client no existe, para que la respuesta
# tarde lo mismo y no revele qué client_ids están registrados.
_DUMMY_SECRET_HASH = hash_secret("dummy-secret-used-only-for-constant-time")


@dataclass(frozen=True)
class TokenRequest:
    client_id: str
    client_secret: str
    audience: str
    scopes: frozenset[str]


@dataclass(frozen=True)
class IssuedToken:
    access_token: str
    expires_in: int
    scope: str


class IssueToken:
    """Caso de uso: emitir un access token con el grant client_credentials."""

    def __init__(
        self,
        clients: ClientRepository,
        signer: TokenSigner,
        clock: Clock,
        issuer: str,
    ) -> None:
        self._clients = clients
        self._signer = signer
        self._clock = clock
        self._issuer = issuer

    async def execute(self, request: TokenRequest) -> IssuedToken:
        client = await self._clients.get(request.client_id)
        if client is None:
            secret_matches(_DUMMY_SECRET_HASH, request.client_secret)
            raise InvalidClientError()
        if not client.verify_secret(request.client_secret):
            raise InvalidClientError()

        granted = client.authorize(request.audience, request.scopes)
        scope = " ".join(sorted(granted))
        now = self._clock.now()
        claims = {
            "iss": self._issuer,  # quién emitió el token
            "sub": client.client_id,  # a quién pertenece
            "aud": request.audience,  # qué agente lo acepta
            "iat": now,  # cuándo se emitió
            "nbf": now,  # no válido antes de este momento
            "exp": now + client.token_ttl_seconds,  # cuándo vence
            "jti": str(uuid.uuid4()),  # id único: auditoría y anti-replay
            "scope": scope,  # qué puede hacer, separado por espacios
        }
        return IssuedToken(
            access_token=self._signer.sign(claims),
            expires_in=client.token_ttl_seconds,
            scope=scope,
        )
