"""Composition root de remediation."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import uvicorn
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore
from fastmcp import Client
from starlette.applications import Starlette
from starlette.middleware import Middleware

from agent_common.auth.bearer_middleware import BearerAuthMiddleware
from agent_common.auth.token_verifier import JwtTokenVerifier, jwks_key_resolver
from agent_common.observability.json_logging import configure_logging
from remediation.application.remediate import Remediate
from remediation.domain.catalog import Risk
from remediation.domain.policy import RemediationPolicy
from remediation.infrastructure.a2a import (
    AGENT_NAME,
    RemediationExecutor,
    build_agent_card,
)
from remediation.infrastructure.mcp_action_executor import McpActionExecutor
from remediation.infrastructure.tokens import BearerTokenAuth, OAuthTokenProvider

REQUIRED_SCOPE = "remediation:execute"
# Con qué audience y scope este agente le habla al MCP server (ejecuta acciones).
MCP_AUDIENCE = "ops-tools"
MCP_SCOPE = "ops:write"


def main() -> None:
    configure_logging(AGENT_NAME, os.environ.get("LOG_LEVEL", "INFO"))

    host = os.environ.get("REMEDIATION_HOST", "127.0.0.1")
    port = int(os.environ.get("REMEDIATION_PORT", "8102"))
    public_url = os.environ.get("REMEDIATION_PUBLIC_URL", f"http://{host}:{port}/")
    auth_issuer = os.environ.get("AUTH_ISSUER", "http://127.0.0.1:9000")
    auth_timeout = float(os.environ.get("AUTH_TIMEOUT_SECONDS", "30"))
    client_id = os.environ.get("REMEDIATION_CLIENT_ID", "remediation-agent")
    client_secret = os.environ.get("REMEDIATION_CLIENT_SECRET")
    if not client_secret:
        raise SystemExit(
            "REMEDIATION_CLIENT_SECRET is not set (the secret printed by auth-hash-secret)"
        )
    mcp_url = os.environ.get("OPS_MCP_URL", "http://127.0.0.1:8001/mcp")
    # La decisión de negocio más importante del servicio es configuración:
    # hasta qué riesgo se actúa sin un humano.
    max_auto_risk = Risk.parse(os.environ.get("REMEDIATION_MAX_AUTO_RISK", "medium"))

    http_auth = httpx.AsyncClient(timeout=auth_timeout)
    tokens = OAuthTokenProvider(http_auth, f"{auth_issuer}/token", client_id, client_secret)
    # El token se pide en cada request (con caché): se renueva solo al vencer.
    mcp_client = Client(
        mcp_url,
        auth=BearerTokenAuth(tokens, audience=MCP_AUDIENCE, scopes=(MCP_SCOPE,)),
    )
    remediate = Remediate(
        RemediationPolicy(max_auto_risk=max_auto_risk), McpActionExecutor(mcp_client)
    )
    card = build_agent_card(public_url, auth_issuer, REQUIRED_SCOPE)
    verifier = JwtTokenVerifier(
        jwks_key_resolver(f"{auth_issuer}/.well-known/jwks.json"),
        issuer=auth_issuer,
        audience=AGENT_NAME,
        required_scope=REQUIRED_SCOPE,
    )

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        async with http_auth, mcp_client:
            yield

    handler = DefaultRequestHandler(
        agent_executor=RemediationExecutor(remediate),
        task_store=InMemoryTaskStore(),
        agent_card=card,
    )
    app = Starlette(
        routes=[
            *create_agent_card_routes(card),
            *create_jsonrpc_routes(handler, rpc_url="/"),
        ],
        middleware=[Middleware(BearerAuthMiddleware, verifier=verifier, realm=AGENT_NAME)],
        lifespan=lifespan,
    )
    uvicorn.run(app, host=host, port=port, log_config=None)


if __name__ == "__main__":
    main()
