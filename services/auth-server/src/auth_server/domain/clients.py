import hashlib
import hmac
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from auth_server.domain.errors import InvalidScopeError, InvalidTargetError


def hash_secret(secret: str) -> str:
    """SHA-256 del secreto.

    Alcanza porque los secretos de client son aleatorios y largos (los genera
    `auth-hash-secret`). Para contraseñas elegidas por personas haría falta un
    hash lento como argon2 o bcrypt.
    """
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _is_sha256_hex(value: str) -> bool:
    return len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def secret_matches(secret_hash: str, secret: str) -> bool:
    """Comparación en tiempo constante: no filtra cuántos caracteres coinciden."""
    return hmac.compare_digest(secret_hash, hash_secret(secret))


@dataclass(frozen=True)
class ClientRegistration:
    """Un client registrado y lo que tiene permitido pedir.

    `grants` mapea cada audiencia (el agente destino) a los scopes que este
    client puede pedir PARA ESA audiencia. Así un scope de un agente no se
    puede pedir en un token dirigido a otro.
    """

    client_id: str
    secret_hash: str
    grants: Mapping[str, frozenset[str]]
    token_ttl_seconds: int = 300

    def __post_init__(self) -> None:
        # Copia de solo lectura: nadie puede agregar permisos desde afuera.
        object.__setattr__(self, "grants", MappingProxyType(dict(self.grants)))
        if self.token_ttl_seconds <= 0:
            raise ValueError("token_ttl_seconds must be positive")
        # Un hash mal pegado haría fallar TODO pedido con un "invalid_client"
        # difícil de diagnosticar: mejor que el servidor no arranque.
        if not _is_sha256_hex(self.secret_hash):
            raise ValueError(
                f"client '{self.client_id}': secret_sha256 must be 64 hex characters "
                f"(got {len(self.secret_hash)}); generate it with auth-hash-secret"
            )

    def verify_secret(self, secret: str) -> bool:
        return secret_matches(self.secret_hash, secret)

    def authorize(self, audience: str, requested: frozenset[str]) -> frozenset[str]:
        """Devuelve los scopes concedidos o lanza el error OAuth que corresponde."""
        allowed = self.grants.get(audience)
        if allowed is None:
            raise InvalidTargetError(f"client may not request tokens for '{audience}'")
        if not requested:
            raise InvalidScopeError("at least one scope is required")
        denied = requested - allowed
        if denied:
            names = ", ".join(sorted(denied))
            raise InvalidScopeError(f"scopes not granted for '{audience}': {names}")
        return requested
