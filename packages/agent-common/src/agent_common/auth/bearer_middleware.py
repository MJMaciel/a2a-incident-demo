"""Middleware ASGI que exige un Bearer token en todo menos en la Agent Card.

La Agent Card es pública a propósito: es cómo el commander descubre este
agente y lee en `securitySchemes` qué token tiene que traer.

Es un middleware ASGI "puro" (una clase con `__call__(scope, receive, send)`)
y no un `BaseHTTPMiddleware` de Starlette: este último envuelve la respuesta
y complica el streaming (SSE), que A2A usa para mandar el progreso.

Las respuestas de error siguen RFC 6750: 401 con `WWW-Authenticate` cuando
el token falta o no sirve, 403 `insufficient_scope` cuando falta permiso.
"""

import logging
from collections.abc import Iterable

from starlette.authentication import AuthCredentials, SimpleUser
from starlette.datastructures import Headers
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from agent_common.auth.token_verifier import (
    AuthenticationError,
    InsufficientScopeError,
    JwtTokenVerifier,
    VerifierUnavailableError,
)

# Ruta estándar de A2A para la Agent Card (la misma que publica el SDK).
AGENT_CARD_PATH = "/.well-known/agent-card.json"

logger = logging.getLogger(__name__)


class BearerAuthMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        verifier: JwtTokenVerifier,
        realm: str,
        public_paths: Iterable[str] = (AGENT_CARD_PATH,),
    ) -> None:
        self._app = app
        self._verifier = verifier
        self._realm = realm
        self._public_paths = frozenset(public_paths)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in self._public_paths:
            await self._app(scope, receive, send)
            return

        path = scope["path"]
        scheme, _, token = Headers(scope=scope).get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            response = self._reject(path, 401, "invalid_request", "missing bearer token")
            await response(scope, receive, send)
            return

        try:
            caller = await self._verifier.verify(token.strip())
        except AuthenticationError as error:
            response = self._reject(path, 401, "invalid_token", str(error))
        except InsufficientScopeError as error:
            response = self._reject(
                path, 403, "insufficient_scope", str(error), error.required_scope
            )
        except VerifierUnavailableError as error:
            logger.error("auth.verifier_unavailable", extra={"path": path, "error": str(error)})
            response = JSONResponse({"error": "authorization server unavailable"}, status_code=503)
        else:
            scope.setdefault("state", {})["caller"] = caller
            # `user` y `auth` son las claves estándar de Starlette. El SDK de
            # A2A las lee para armar el ServerCallContext: así el executor sabe
            # quién llama y el TaskStore separa las tareas por cliente.
            scope["user"] = SimpleUser(caller.client_id)
            scope["auth"] = AuthCredentials(sorted(caller.scopes))
            await self._app(scope, receive, send)
            return
        await response(scope, receive, send)

    def _reject(
        self,
        path: str,
        status: int,
        error: str,
        description: str,
        required_scope: str | None = None,
    ) -> Response:
        # El motivo se loguea; el token nunca.
        logger.warning(
            "auth.rejected",
            extra={
                "path": path,
                "status": status,
                "error": error,
                "reason": description,
            },
        )
        challenge = f'Bearer realm="{self._realm}", error="{error}"'
        if required_scope:
            challenge += f', scope="{required_scope}"'
        return JSONResponse(
            {"error": error, "error_description": description},
            status_code=status,
            headers={"WWW-Authenticate": challenge},
        )
