"""OAuth2 client credentials: logs-analyst consigue un token para el MCP server.

El MCP es un `audience` propio ("ops-tools"): un token para otro servicio no
sirve ahí. Se cachea un token por (audience, scopes) hasta poco antes de que
venza.

`BearerTokenAuth` engancha esto al cliente MCP: cada request sale con su
token, y si el MCP responde 401 (token revocado, clave rotada) se pide uno
nuevo y se reintenta una vez.

Ojo: el `Client` de fastmcp usa `httpx2`, no `httpx`. Por eso `BearerTokenAuth`
hereda de `httpx2.Auth`, mientras que el pedido al auth-server usa `httpx`.
"""

import asyncio
import logging
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass

import httpx
import httpx2

logger = logging.getLogger(__name__)

# Se renueva un poco antes del vencimiento para no usar un token en su último segundo.
REFRESH_MARGIN_S = 30


class TokenError(Exception):
    """El auth-server no entregó un token (credenciales, grants o caída)."""


@dataclass
class _CachedToken:
    value: str
    expires_at: float


class OAuthTokenProvider:
    def __init__(
        self,
        http: httpx.AsyncClient,
        token_url: str,
        client_id: str,
        client_secret: str,
    ) -> None:
        self._http = http
        self._token_url = token_url
        self._client_id = client_id
        self._client_secret = client_secret
        self._cache: dict[tuple[str, str], _CachedToken] = {}
        self._lock = asyncio.Lock()

    async def token_for(self, audience: str, scopes: tuple[str, ...]) -> str:
        key = (audience, " ".join(sorted(scopes)))
        async with self._lock:  # dos requests a la vez no piden dos tokens
            cached = self._cache.get(key)
            if cached and cached.expires_at - REFRESH_MARGIN_S > time.monotonic():
                return cached.value
            token = await self._request(audience, key[1])
            self._cache[key] = token
            return token.value

    def invalidate(self, audience: str) -> None:
        for key in [k for k in self._cache if k[0] == audience]:
            del self._cache[key]

    async def _request(self, audience: str, scope: str) -> _CachedToken:
        form = {
            "grant_type": "client_credentials",
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "audience": audience,
            "scope": scope,
        }
        try:
            response = await self._http.post(self._token_url, data=form)
        except httpx.HTTPError as error:
            raise TokenError(f"auth-server unreachable: {error}") from error
        if response.status_code != 200:
            raise TokenError(f"token request for '{audience}' failed: {response.text}")
        body = response.json()
        logger.info(
            "auth.token_issued",
            extra={"audience": audience, "scope": body.get("scope")},
        )
        return _CachedToken(body["access_token"], time.monotonic() + float(body["expires_in"]))


class BearerTokenAuth(httpx2.Auth):
    # Para poder reenviar el request tras un 401, httpx2 tiene que leer el body antes.
    requires_request_body = True

    def __init__(self, tokens: OAuthTokenProvider, audience: str, scopes: tuple[str, ...]) -> None:
        self._tokens = tokens
        self._audience = audience
        self._scopes = scopes

    async def async_auth_flow(
        self, request: httpx2.Request
    ) -> AsyncGenerator[httpx2.Request, httpx2.Response]:
        request.headers["Authorization"] = f"Bearer {await self._token()}"
        response = yield request
        if response.status_code == 401:
            self._tokens.invalidate(self._audience)
            request.headers["Authorization"] = f"Bearer {await self._token()}"
            yield request

    async def _token(self) -> str:
        return await self._tokens.token_for(self._audience, self._scopes)
