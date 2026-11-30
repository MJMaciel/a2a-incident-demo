"""Cliente A2A del commander: manda una tarea a un agente y espera su final.

- El token se pide para el `aud` = nombre del agente y con los scopes que
  la propia Agent Card declara en `security_requirements`: el commander no
  tiene scopes hardcodeados, los descubre.
- Consume el stream SSE: cada update de estado se loguea (`peer.progress`),
  así en los logs del commander se ve lo que va haciendo el otro agente.
- El `incident_id` viaja en la metadata del mensaje: el agente lo pone en
  sus propios logs, y se puede seguir un incidente entre servicios.
"""

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx
from a2a.client import ClientConfig, ClientFactory
from a2a.client.client import Client
from a2a.helpers import get_data_parts, get_message_text, new_data_part
from a2a.types.a2a_pb2 import AgentCard, Message, Role, SendMessageRequest, TaskState

from commander.application.ports import PeerUnavailableError
from commander.infrastructure.a2a.tokens import (
    BearerTokenAuth,
    OAuthTokenProvider,
    TokenError,
)

logger = logging.getLogger(__name__)

TERMINAL = frozenset(
    {
        TaskState.TASK_STATE_COMPLETED,
        TaskState.TASK_STATE_FAILED,
        TaskState.TASK_STATE_REJECTED,
        TaskState.TASK_STATE_CANCELED,
    }
)


@dataclass
class PeerReply:
    state: int = TaskState.TASK_STATE_UNSPECIFIED
    last_message: str = ""
    artifacts: dict[str, Any] = field(default_factory=dict)

    @property
    def state_name(self) -> str:
        return str(TaskState.Name(self.state))

    @property
    def completed(self) -> bool:
        return self.state == TaskState.TASK_STATE_COMPLETED


class PeerClient:
    def __init__(self, tokens: OAuthTokenProvider, timeout_s: float = 300.0) -> None:
        self._tokens = tokens
        self._timeout = timeout_s
        self._clients: dict[tuple[str, str], tuple[Client, httpx.AsyncClient]] = {}

    async def send(self, card: AgentCard, payload: dict[str, Any], incident_id: str) -> PeerReply:
        request = SendMessageRequest(
            message=Message(
                message_id=str(uuid.uuid4()),
                role=Role.ROLE_USER,
                parts=[new_data_part(payload)],
                metadata={"incident_id": incident_id},
            )
        )
        reply = PeerReply()
        try:
            async for event in self._client_for(card).send_message(request):
                self._apply(event, reply, card.name)
        except TokenError as error:
            raise PeerUnavailableError(f"cannot authenticate to {card.name}: {error}") from error
        except PeerUnavailableError:
            raise
        except Exception as error:  # A2AClientError, httpx, stream cortado
            raise PeerUnavailableError(f"{card.name} is unreachable: {error}") from error
        if reply.state not in TERMINAL:
            raise PeerUnavailableError(f"{card.name} stream ended while {reply.state_name}")
        return reply

    async def aclose(self) -> None:
        for client, http in self._clients.values():
            await client.close()
            await http.aclose()

    def _apply(self, event: Any, reply: PeerReply, agent: str) -> None:
        if event.HasField("task"):
            reply.state = event.task.status.state
            for artifact in event.task.artifacts:
                reply.artifacts[artifact.name] = _first_data(artifact.parts)
        elif event.HasField("status_update"):
            status = event.status_update.status
            reply.state = status.state
            if status.HasField("message"):
                reply.last_message = get_message_text(status.message)
            logger.info(
                "peer.progress",
                extra={
                    "agent": agent,
                    "state": reply.state_name,
                    "update": reply.last_message,
                },
            )
        elif event.HasField("artifact_update"):
            artifact = event.artifact_update.artifact
            reply.artifacts[artifact.name] = _first_data(artifact.parts)
        elif event.HasField("message"):
            reply.last_message = get_message_text(event.message)
            reply.state = TaskState.TASK_STATE_COMPLETED

    def _client_for(self, card: AgentCard) -> Client:
        url = card.supported_interfaces[0].url if card.supported_interfaces else ""
        key = (card.name, url)
        if key not in self._clients:
            auth = BearerTokenAuth(self._tokens, audience=card.name, scopes=_required_scopes(card))
            http = httpx.AsyncClient(auth=auth, timeout=httpx.Timeout(10.0, read=self._timeout))
            client = ClientFactory(ClientConfig(streaming=True, httpx_client=http)).create(card)
            self._clients[key] = (client, http)
        return self._clients[key][0]


def _required_scopes(card: AgentCard) -> tuple[str, ...]:
    scopes: set[str] = set()
    for requirement in card.security_requirements:
        for scope_list in requirement.schemes.values():
            scopes.update(scope_list.list)
    return tuple(sorted(scopes))


def _first_data(parts: Any) -> Any:
    data = get_data_parts(parts)
    return data[0] if data else None
