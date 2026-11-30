"""Verifica los access tokens que emite el auth-server.

Este agente es un *resource server* (en términos de OAuth2): no emite tokens,
solo comprueba los que recibe. Un token es válido si:
- lo firmó el auth-server (firma RS256 con una clave publicada en su JWKS),
- lo emitió ese issuer (`iss`),
- está dirigido a ESTE agente (`aud` = "logs-analyst"); un token pedido para
  metrics-analyst no sirve aquí,
- no está vencido (`exp`, con un margen chico por relojes desfasados),
- y trae el scope que habilita la operación (`logs:analyze`).
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import jwt
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError

# El algoritmo se fija aquí, nunca se lee del token: si se aceptara el `alg`
# del header, un atacante podría pedir "none" o confundir RS256 con HS256.
ALGORITHMS = ["RS256"]
REQUIRED_CLAIMS = ["exp", "iat", "iss", "aud", "sub"]

# Dado un token, devuelve la clave pública con la que verificarlo.
KeyResolver = Callable[[str], Awaitable[Any]]


@dataclass(frozen=True)
class Caller:
    """Quién llama, según el token ya verificado."""

    client_id: str
    scopes: frozenset[str]


class AuthenticationError(Exception):
    """Token ausente, mal formado, mal firmado, vencido o para otro agente: 401."""


class InsufficientScopeError(Exception):
    """Token válido, pero sin permiso para esta operación: 403."""

    def __init__(self, required_scope: str) -> None:
        self.required_scope = required_scope
        super().__init__(f"token lacks the '{required_scope}' scope")


class VerifierUnavailableError(Exception):
    """No se pudo obtener el JWKS del auth-server: 503, no es culpa del cliente."""


class JwtTokenVerifier:
    def __init__(
        self,
        resolve_key: KeyResolver,
        issuer: str,
        audience: str,
        required_scope: str,
        leeway_seconds: float = 30,
    ) -> None:
        self._resolve_key = resolve_key
        self._issuer = issuer
        self._audience = audience
        self._required_scope = required_scope
        self._leeway = leeway_seconds

    async def verify(self, token: str) -> Caller:
        try:
            key = await self._resolve_key(token)
            claims = jwt.decode(
                token,
                key,
                algorithms=ALGORITHMS,
                audience=self._audience,
                issuer=self._issuer,
                leeway=self._leeway,
                options={"require": REQUIRED_CLAIMS},
            )
        except PyJWKClientConnectionError as error:
            raise VerifierUnavailableError(str(error)) from error
        except jwt.PyJWTError as error:
            # Incluye: firma inválida, vencido, aud/iss incorrectos, kid desconocido.
            raise AuthenticationError(str(error)) from error

        # RFC 9068 (JWT access tokens): `scope` es un string separado por espacios.
        scopes = frozenset(str(claims.get("scope", "")).split())
        if self._required_scope not in scopes:
            raise InsufficientScopeError(self._required_scope)
        return Caller(client_id=str(claims["sub"]), scopes=scopes)


def jwks_key_resolver(jwks_url: str, cache_seconds: float = 300) -> KeyResolver:
    """Resolver de producción: busca la clave por `kid` en el JWKS del auth-server.

    `PyJWKClient` cachea el JWKS, y si llega un `kid` desconocido (el
    auth-server rotó su clave) lo vuelve a descargar. Es síncrono (usa
    urllib), así que se corre en un thread para no bloquear el event loop.
    """
    client = PyJWKClient(jwks_url, cache_jwk_set=True, lifespan=cache_seconds)

    async def resolve(token: str) -> Any:
        return await asyncio.to_thread(client.get_signing_key_from_jwt, token)

    return resolve
