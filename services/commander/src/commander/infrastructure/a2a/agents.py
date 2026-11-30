"""Adaptadores de los puertos `Analyst` y `Remediator` sobre A2A.

Cada uno: busca en el directorio un agente con la skill, le manda el JSON
del contrato, y traduce el artifact de respuesta a un value object del
dominio del commander (capa anticorrupción: si el otro agente cambia su
JSON, se ajusta aquí y el workflow no se entera).
"""

from typing import Any

from pydantic import BaseModel, Field, ValidationError

from commander.application.ports import PeerUnavailableError
from commander.domain.errors.exceptions import DomainError
from commander.domain.value_objects.error_log import ErrorLog
from commander.domain.value_objects.reports import (
    DiagnosisReport,
    ProposedAction,
    RemediationOutcome,
    RemediationReport,
)
from commander.infrastructure.a2a.directory import AgentDirectory
from commander.infrastructure.a2a.peer_client import PeerClient, PeerReply

ANALYZE_SKILL = "analyze_log"
REMEDIATE_SKILL = "remediate_incident"


class _ActionIn(BaseModel):
    kind: str
    service: str
    rationale: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class _DiagnosisIn(BaseModel):
    root_cause: str
    confidence: float
    suggested_action: _ActionIn | None = None


class _RemediationIn(BaseModel):
    outcome: RemediationOutcome
    summary: str


class A2AAnalyst:
    def __init__(self, directory: AgentDirectory, peers: PeerClient) -> None:
        self._directory = directory
        self._peers = peers

    async def diagnose(self, log: ErrorLog, incident_id: str) -> DiagnosisReport:
        payload = {
            "id": log.id,
            "ts": log.ts.isoformat(),
            "service": log.service,
            "message": log.message,
        }
        data = await _ask(
            self._directory,
            self._peers,
            ANALYZE_SKILL,
            payload,
            incident_id,
            "diagnosis",
        )
        try:
            parsed = _DiagnosisIn.model_validate(data)
            action = parsed.suggested_action
            return DiagnosisReport(
                root_cause=parsed.root_cause,
                confidence=parsed.confidence,
                proposed_action=None
                if action is None
                else ProposedAction(
                    kind=action.kind,
                    service=action.service,
                    rationale=action.rationale,
                    parameters={k: _as_str(v) for k, v in action.parameters.items()},
                ),
            )
        except (ValidationError, DomainError) as error:
            raise PeerUnavailableError(f"analyst returned an invalid diagnosis: {error}") from error


class A2ARemediator:
    def __init__(self, directory: AgentDirectory, peers: PeerClient) -> None:
        self._directory = directory
        self._peers = peers

    async def remediate(self, action: ProposedAction, incident_id: str) -> RemediationReport:
        payload = {
            "action": {
                "kind": action.kind,
                "service": action.service,
                "rationale": action.rationale,
                "parameters": dict(action.parameters),
            }
        }
        data = await _ask(
            self._directory,
            self._peers,
            REMEDIATE_SKILL,
            payload,
            incident_id,
            "remediation",
        )
        try:
            parsed = _RemediationIn.model_validate(data)
            return RemediationReport(outcome=parsed.outcome, summary=parsed.summary)
        except (ValidationError, DomainError) as error:
            raise PeerUnavailableError(
                f"remediation returned an invalid result: {error}"
            ) from error


async def _ask(
    directory: AgentDirectory,
    peers: PeerClient,
    skill: str,
    payload: dict[str, Any],
    incident_id: str,
    artifact: str,
) -> Any:
    card = await directory.find_by_skill(skill)
    if card is None:
        raise PeerUnavailableError(f"no reachable agent offers the skill '{skill}'")
    reply: PeerReply = await peers.send(card, payload, incident_id)
    if not reply.completed:
        raise PeerUnavailableError(
            f"{card.name} ended the task as {reply.state_name}: {reply.last_message}"
        )
    if reply.artifacts.get(artifact) is None:
        raise PeerUnavailableError(f"{card.name} completed without a '{artifact}' artifact")
    return reply.artifacts[artifact]


def _as_str(value: Any) -> str:
    """Los números de un DataPart llegan como double: 3 vuelve como 3.0."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)
