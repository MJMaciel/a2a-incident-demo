"""Caso de uso: llevar un log de error desde "pasó algo" hasta un estado final.

    abrir incidente -> diagnosticar (logs-analyst) -> remediar (remediation)
                    -> verificar (¿pararon los errores?) -> resolved | escalated | failed

Es un workflow determinista: los pasos y su orden los decide este código, y
la entidad `Incident` rechaza cualquier paso fuera de orden. El LLM solo
interviene dentro del analista; aquí no hay decisiones "creativas".

Cada llamada a otro agente tiene su timeout. Cualquier error deja el
incidente en FAILED con el motivo: nunca queda colgado en un estado intermedio.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta

from agent_common.observability import log_context
from commander.application.ports import (
    Analyst,
    Clock,
    IncidentStore,
    PeerUnavailableError,
    RecoveryCheck,
    Remediator,
)
from commander.domain.entities.incident import Incident
from commander.domain.value_objects.error_log import ErrorLog
from commander.domain.value_objects.incident_status import IncidentStatus

logger = logging.getLogger(__name__)


def _status_of(incident: Incident) -> IncidentStatus:
    """Read the status afresh: the entity mutates it, but mypy keeps an earlier narrowing."""
    return incident.status


@dataclass(frozen=True)
class WorkflowSettings:
    # Hasta 6 pasos del analista, cada uno una llamada a un LLM local.
    diagnosis_timeout_s: float = 900.0
    remediation_timeout_s: float = 60.0
    # Cuánto esperar tras la acción antes de mirar si los errores pararon.
    verification_wait_s: float = 20.0
    # Logs del primer instante tras la acción pueden ser previos a su efecto.
    verification_grace_s: float = 3.0


class HandleIncident:
    def __init__(
        self,
        analyst: Analyst,
        remediator: Remediator,
        recovery: RecoveryCheck,
        store: IncidentStore,
        clock: Clock,
        settings: WorkflowSettings = WorkflowSettings(),
    ) -> None:
        self._analyst = analyst
        self._remediator = remediator
        self._recovery = recovery
        self._store = store
        self._clock = clock
        self._settings = settings

    async def execute(self, log: ErrorLog) -> Incident:
        incident = Incident.open(log, self._clock.now())
        # El incident_id viaja en cada log de este flujo y, por A2A, a los agentes.
        with log_context.bind(incident_id=incident.id):
            await self._store.save(incident)
            logger.info("incident.opened", extra={"fingerprint": incident.fingerprint.value})
            try:
                await self._run(incident)
            except PeerUnavailableError as error:
                incident.fail(str(error), self._clock.now())
            except TimeoutError:
                incident.fail(f"timed out while {incident.status}", self._clock.now())
            await self._store.save(incident)
            logger.info(
                "incident.closed",
                extra={
                    "status": incident.status,
                    "note": incident.timeline[-1].note,
                    "steps": [entry.status.value for entry in incident.timeline],
                },
            )
        return incident

    async def _run(self, incident: Incident) -> None:
        settings = self._settings

        async with asyncio.timeout(settings.diagnosis_timeout_s):
            diagnosis = await self._analyst.diagnose(incident.log, incident.id)
        incident.record_diagnosis(diagnosis, self._clock.now())
        await self._transitioned(incident)
        if incident.status is not IncidentStatus.REMEDIATING:
            return

        assert diagnosis.proposed_action is not None  # garantizado por REMEDIATING
        async with asyncio.timeout(settings.remediation_timeout_s):
            report = await self._remediator.remediate(diagnosis.proposed_action, incident.id)
        acted_at = self._clock.now()
        incident.record_remediation(report, acted_at)
        await self._transitioned(incident)
        if _status_of(incident) is not IncidentStatus.VERIFYING:
            return

        await asyncio.sleep(settings.verification_wait_s)
        since = acted_at + timedelta(seconds=settings.verification_grace_s)
        errors = await self._recovery.errors_since(incident.log.service, since)
        if errors > 0:
            incident.escalate(
                f"the action did not stop the errors: {errors} new ERROR logs",
                self._clock.now(),
            )
            return
        # Sin errores no alcanza: un servicio caído tampoco loguea. Exigimos latido.
        healthy = await self._recovery.healthy_logs_since(incident.log.service, since)
        if healthy == 0:
            incident.escalate(
                f"no ERROR logs, but {incident.log.service} is also silent: "
                "no healthy logs after the action, it may be down",
                self._clock.now(),
            )
            return
        incident.resolve(
            f"verified: no ERROR logs and {healthy} healthy logs from "
            f"{incident.log.service} in the {settings.verification_wait_s:.0f}s after the action",
            self._clock.now(),
        )

    async def _transitioned(self, incident: Incident) -> None:
        await self._store.save(incident)
        logger.info(
            "incident.transition",
            extra={"status": incident.status, "note": incident.timeline[-1].note},
        )
