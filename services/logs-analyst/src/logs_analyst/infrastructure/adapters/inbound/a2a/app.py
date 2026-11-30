"""Arma la aplicación ASGI: rutas del SDK de A2A + middleware de auth.

- `create_agent_card_routes`: GET /.well-known/agent-card.json (público).
- `create_jsonrpc_routes`: POST / con JSON-RPC (SendMessage, streaming SSE,
  GetTask, CancelTask...). Todo el protocolo lo resuelve el SDK; lo nuestro
  es el executor.
- `BearerAuthMiddleware` envuelve todo y deja pasar solo la Agent Card.
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from a2a.server.agent_execution import AgentExecutor
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskStore
from a2a.types.a2a_pb2 import AgentCard
from starlette.applications import Starlette
from starlette.middleware import Middleware

from agent_common.auth.bearer_middleware import BearerAuthMiddleware
from agent_common.auth.token_verifier import JwtTokenVerifier

Lifespan = Callable[[Starlette], AbstractAsyncContextManager[None]]
RPC_PATH = "/"


def build_app(
    executor: AgentExecutor,
    agent_card: AgentCard,
    verifier: JwtTokenVerifier,
    task_store: TaskStore | None = None,
    lifespan: Lifespan | None = None,
) -> Starlette:
    handler = DefaultRequestHandler(
        agent_executor=executor,
        # En memoria: si el proceso se reinicia, se pierden las tareas.
        # El estado durable del incidente vive en la cola del commander.
        task_store=task_store or InMemoryTaskStore(),
        agent_card=agent_card,
    )
    return Starlette(
        routes=[
            *create_agent_card_routes(agent_card),
            *create_jsonrpc_routes(handler, rpc_url=RPC_PATH),
        ],
        middleware=[Middleware(BearerAuthMiddleware, verifier=verifier, realm=agent_card.name)],
        lifespan=lifespan,
    )
