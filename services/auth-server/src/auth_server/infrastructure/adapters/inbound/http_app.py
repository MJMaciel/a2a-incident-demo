"""Adaptador de entrada HTTP: los endpoints OAuth2 del auth server.

Traduce formularios HTTP a llamadas al caso de uso, y errores OAuth del
dominio al formato estándar `{"error": ...}` de la RFC 6749.
"""

from typing import Annotated, Any

from fastapi import FastAPI, Form, Request
from fastapi.responses import JSONResponse

from auth_server.application.use_cases.issue_token import IssueToken, TokenRequest
from auth_server.domain.errors import (
    InvalidClientError,
    OAuthError,
    UnsupportedGrantTypeError,
)
from auth_server.infrastructure.adapters.outbound.rsa_signing_key import RsaSigningKey

# Las respuestas con tokens o errores de auth no se deben cachear (RFC 6749 §5.1).
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}

# Único lugar donde un error OAuth se convierte en código HTTP.
STATUS_BY_ERROR: dict[type[OAuthError], int] = {InvalidClientError: 401}


def create_app(issue_token: IssueToken, signing_key: RsaSigningKey, issuer: str) -> FastAPI:
    app = FastAPI(title="auth-server")

    @app.exception_handler(OAuthError)
    async def handle_oauth_error(_: Request, error: OAuthError) -> JSONResponse:
        body = {"error": error.error_code}
        if error.description:
            body["error_description"] = error.description
        status = STATUS_BY_ERROR.get(type(error), 400)
        return JSONResponse(body, status_code=status, headers=NO_STORE)

    @app.post("/token")
    async def token(
        grant_type: Annotated[str, Form()],
        client_id: Annotated[str, Form()],
        client_secret: Annotated[str, Form()],
        audience: Annotated[str, Form()],
        scope: Annotated[str, Form()] = "",
    ) -> JSONResponse:
        if grant_type != "client_credentials":
            raise UnsupportedGrantTypeError("only client_credentials is supported")

        issued = await issue_token.execute(
            TokenRequest(
                client_id=client_id,
                client_secret=client_secret,
                audience=audience,
                scopes=frozenset(scope.split()),  # los scopes viajan separados por espacios
            )
        )
        return JSONResponse(
            {
                "access_token": issued.access_token,
                "token_type": "Bearer",
                "expires_in": issued.expires_in,
                "scope": issued.scope,
            },
            headers=NO_STORE,
        )

    @app.get("/.well-known/jwks.json")
    async def jwks() -> dict[str, Any]:
        return signing_key.jwks()

    @app.get("/.well-known/oauth-authorization-server")
    async def metadata() -> dict[str, Any]:
        """Descubrimiento (RFC 8414): dónde pedir tokens y dónde están las claves."""
        return {
            "issuer": issuer,
            "token_endpoint": f"{issuer}/token",
            "jwks_uri": f"{issuer}/.well-known/jwks.json",
            "grant_types_supported": ["client_credentials"],
            "token_endpoint_auth_methods_supported": ["client_secret_post"],
        }

    return app
