"""Adaptador inbound A2A de remediation: Agent Card, contrato JSON y executor.

Entrada (DataPart):
    {"action": {"kind": "rollback_deploy", "service": "payments-api",
                "rationale": "...", "parameters": {"target_version": "v2.3.0"}}}
Salida: artifact "remediation" con {"outcome", "summary", "action", "service", "changed"}.

La tarea termina `completed` aunque el resultado sea "declined" o "denied":
la remediación se evaluó bien, solo que decidió no actuar. `rejected` queda
para pedidos mal formados y `failed` para cuando el MCP server no responde.
"""

import logging
import time
from typing import Any

from a2a.helpers import (
    get_data_parts,
    new_data_part,
    new_task_from_user_message,
    new_text_part,
)
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.tasks import TaskUpdater
from a2a.types.a2a_pb2 import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentSkill,
    ClientCredentialsOAuthFlow,
    Message,
    OAuth2SecurityScheme,
    OAuthFlows,
    SecurityRequirement,
    SecurityScheme,
    StringList,
)
from a2a.utils.constants import PROTOCOL_VERSION_CURRENT, TransportProtocol
from google.protobuf.json_format import MessageToDict
from pydantic import BaseModel, Field, ValidationError

from agent_common.observability import log_context
from remediation.application.ports import ActionExecutorUnavailableError
from remediation.application.remediate import Remediate
from remediation.domain.action_request import ActionRequest
from remediation.domain.errors import DomainError
from remediation.domain.result import RemediationResult

AGENT_NAME = "remediation"
SKILL_ID = "remediate_incident"
RESULT_ARTIFACT = "remediation"
SECURITY_SCHEME = "incident-copilot-auth"
JSON = "application/json"

logger = logging.getLogger(__name__)


# --- contrato JSON ---


class ActionIn(BaseModel):
    kind: str
    service: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    parameters: dict[str, str | int | float | bool] = Field(default_factory=dict)

    def to_domain(self) -> ActionRequest:
        parameters = {
            name: (str(value).lower() if isinstance(value, bool) else str(value))
            for name, value in self.parameters.items()
        }
        return ActionRequest.parse(self.kind, self.service, self.rationale, parameters)


class RemediationRequestIn(BaseModel):
    action: ActionIn


def result_to_payload(result: RemediationResult) -> dict[str, Any]:
    return {
        "outcome": result.outcome.value,
        "summary": result.summary,
        "action": result.action,
        "service": result.service,
        "changed": result.changed,
    }


# --- Agent Card ---


def build_agent_card(public_url: str, auth_issuer: str, required_scope: str) -> AgentCard:
    return AgentCard(
        name=AGENT_NAME,
        description=(
            "Validates a proposed remediation action against a closed catalog and a "
            "risk policy, and executes it through the ops MCP server when allowed."
        ),
        version="0.1.0",
        supported_interfaces=[
            AgentInterface(
                url=public_url,
                protocol_binding=TransportProtocol.JSONRPC.value,
                protocol_version=PROTOCOL_VERSION_CURRENT,
            )
        ],
        capabilities=AgentCapabilities(streaming=True, push_notifications=False),
        default_input_modes=[JSON],
        default_output_modes=[JSON, "text/plain"],
        skills=[
            AgentSkill(
                id=SKILL_ID,
                name="Remediate incident",
                description=(
                    "Send one data part {action: {kind, service, rationale, parameters}}. "
                    "The result comes back as a data artifact named 'remediation' with "
                    "outcome executed, declined or denied."
                ),
                tags=["remediation", "sre", "actions"],
                input_modes=[JSON],
                output_modes=[JSON],
            )
        ],
        security_schemes={
            SECURITY_SCHEME: SecurityScheme(
                oauth2_security_scheme=OAuth2SecurityScheme(
                    description="Access token from the incident-copilot auth-server.",
                    flows=OAuthFlows(
                        client_credentials=ClientCredentialsOAuthFlow(
                            token_url=f"{auth_issuer}/token",
                            scopes={required_scope: "Execute remediation actions"},
                        )
                    ),
                    oauth2_metadata_url=f"{auth_issuer}/.well-known/oauth-authorization-server",
                )
            )
        },
        security_requirements=[
            SecurityRequirement(schemes={SECURITY_SCHEME: StringList(list=[required_scope])})
        ],
    )


# --- executor ---


class RemediationExecutor(AgentExecutor):
    def __init__(self, remediate: Remediate) -> None:
        self._remediate = remediate

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        message = context.message
        if message is None:
            raise RuntimeError("execute was called without a message")
        task = context.current_task
        if task is None:
            task = new_task_from_user_message(message)
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)

        user = context.call_context.user
        with log_context.bind(
            task_id=task.id,
            incident_id=MessageToDict(message.metadata).get("incident_id"),
            caller=user.user_name if user.is_authenticated else None,
        ):
            await self._run(message, updater)

    async def _run(self, message: Message, updater: TaskUpdater) -> None:
        started = time.perf_counter()
        try:
            request = _read_request(message)
        except ValueError as error:
            logger.warning("task.rejected", extra={"reason": str(error)})
            await updater.reject(_text(updater, str(error)))
            return

        logger.info("task.received", extra={"action": request.kind, "target": request.service})
        await updater.start_work(_text(updater, f"evaluating {request.kind} on {request.service}"))
        try:
            result = await self._remediate.execute(request)
        except ActionExecutorUnavailableError as error:
            logger.error("task.failed", extra={"reason": str(error)})
            await updater.failed(_text(updater, f"ops tools unavailable: {error}"))
            return

        await updater.add_artifact([new_data_part(result_to_payload(result))], name=RESULT_ARTIFACT)
        await updater.complete(_text(updater, f"{result.outcome}: {result.summary}"))
        logger.info(
            "task.completed",
            extra={
                "outcome": result.outcome,
                "summary": result.summary,
                "duration_ms": round((time.perf_counter() - started) * 1000),
            },
        )

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        updater = TaskUpdater(event_queue, context.task_id or "", context.context_id or "")
        await updater.cancel()


def _read_request(message: Message) -> ActionRequest:
    data = get_data_parts(message.parts)
    if not data:
        raise ValueError("expected a data part with the action to remediate")
    try:
        return RemediationRequestIn.model_validate(data[0]).action.to_domain()
    except ValidationError as error:
        raise ValueError(f"invalid remediation request: {error}") from error
    except DomainError as error:
        raise ValueError(error.message) from error


def _text(updater: TaskUpdater, text: str) -> Message:
    return updater.new_agent_message([new_text_part(text)])
