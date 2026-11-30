"""Composition root de logs-analyst: el único lugar que conoce todas las piezas.

Lee la configuración, crea los adaptadores concretos (modelo de razonamiento,
cliente MCP, verificador JWT), los inyecta en el caso de uso, y levanta el
servidor A2A. El proveedor del LLM lo elige la fábrica (`LLM_PROVIDER`).
Nada más en el código sabe que existen httpx, fastmcp o uvicorn juntos.
"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import uvicorn
from fastmcp import Client
from starlette.applications import Starlette

from agent_common.auth.token_verifier import JwtTokenVerifier, jwks_key_resolver
from agent_common.observability.json_logging import configure_logging
from logs_analyst.application.use_cases.analyze_log import AnalyzeLog
from logs_analyst.infrastructure.adapters.inbound.a2a.agent_card import (
    AGENT_NAME,
    build_agent_card,
)
from logs_analyst.infrastructure.adapters.inbound.a2a.app import build_app
from logs_analyst.infrastructure.adapters.inbound.a2a.executor import (
    LogsAnalystExecutor,
)
from logs_analyst.infrastructure.adapters.outbound.mcp.mcp_tool_gateway import (
    McpToolGateway,
)
from logs_analyst.infrastructure.adapters.outbound.mcp.tokens import (
    BearerTokenAuth,
    OAuthTokenProvider,
)
from logs_analyst.infrastructure.adapters.outbound.reasoning_factory import (
    build_reasoning_model,
)

REQUIRED_SCOPE = "logs:analyze"
# Con qué audience y scope este agente le habla al MCP server (solo lectura).
MCP_AUDIENCE = "ops-tools"
MCP_SCOPE = "ops:read"


def main() -> None:
    # Lo primero: así hasta los errores de arranque salen en JSON.
    configure_logging(AGENT_NAME, os.environ.get("LOG_LEVEL", "INFO"))

    host = os.environ.get("LOGS_ANALYST_HOST", "127.0.0.1")
    port = int(os.environ.get("LOGS_ANALYST_PORT", "8101"))

    # La URL con la que otros llegan a este agente (puede diferir de host:port
    # detrás de un proxy o en Docker). Va en la Agent Card.
    public_url = os.environ.get("LOGS_ANALYST_PUBLIC_URL", f"http://{host}:{port}/")
    auth_issuer = os.environ.get("AUTH_ISSUER", "http://127.0.0.1:9000")
    auth_timeout = float(os.environ.get("AUTH_TIMEOUT_SECONDS", "30"))
    client_id = os.environ.get("LOGS_ANALYST_CLIENT_ID", "logs-analyst-agent")
    client_secret = os.environ.get("LOGS_ANALYST_CLIENT_SECRET")
    if not client_secret:
        raise SystemExit(
            "LOGS_ANALYST_CLIENT_SECRET is not set (the secret printed by auth-hash-secret)"
        )
    mcp_url = os.environ.get("OPS_MCP_URL", "http://127.0.0.1:8001/mcp")

    # --- adaptadores outbound ---
    # La fábrica lee las variables del proveedor elegido (LLM_PROVIDER, OLLAMA_*...).
    reasoning = build_reasoning_model(os.environ)
    http_auth = httpx.AsyncClient(timeout=auth_timeout)
    tokens = OAuthTokenProvider(http_auth, f"{auth_issuer}/token", client_id, client_secret)
    # El token se pide en cada request (con caché): se renueva solo al vencer.
    mcp_client = Client(
        mcp_url,
        auth=BearerTokenAuth(tokens, audience=MCP_AUDIENCE, scopes=(MCP_SCOPE,)),
    )

    # --- caso de uso ---
    analyze_log = AnalyzeLog(
        model=reasoning.model,
        tools=McpToolGateway(mcp_client),
    )

    # --- adaptadores inbound ---
    verifier = JwtTokenVerifier(
        jwks_key_resolver(f"{auth_issuer}/.well-known/jwks.json"),
        issuer=auth_issuer,
        audience=AGENT_NAME,
        required_scope=REQUIRED_SCOPE,
    )

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        # Abre la sesión MCP una vez al arrancar (el gateway la reutiliza) y
        # cierra las conexiones al apagar.
        async with http_auth, mcp_client:
            try:
                yield
            finally:
                await reasoning.aclose()

    app = build_app(
        executor=LogsAnalystExecutor(analyze_log),
        agent_card=build_agent_card(public_url, auth_issuer, REQUIRED_SCOPE),
        verifier=verifier,
        lifespan=lifespan,
    )
    # log_config=None: uvicorn no instala su formato y sus logs (incluido el
    # access log) pasan por el handler JSON de arriba.
    uvicorn.run(app, host=host, port=port, log_config=None)


if __name__ == "__main__":
    main()
