"""Adaptador inbound: traduce una tarea A2A en una ejecución de `AnalyzeLog`.

Es el espejo de los adaptadores outbound: allá la aplicación llama hacia
afuera a través de un puerto; aquí el mundo de afuera (el SDK de A2A) llama
hacia adentro, al caso de uso.

Ciclo de vida de la tarea A2A:
  submitted -> working (un update por cada paso) -> completed + artifact
                     \\-> rejected (el pedido no trae un log válido)
                     \\-> failed   (Ollama o el MCP server no responden)
"""

import logging
import time
from typing import Any, Protocol

from a2a.helpers import (
    get_data_parts,
    new_data_part,
    new_task_from_user_message,
    new_text_part,
)
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.tasks import TaskUpdater
from a2a.types.a2a_pb2 import Message
from google.protobuf.json_format import MessageToDict
from pydantic import ValidationError

from agent_common.observability import log_context
from logs_analyst.application.errors import ApplicationError
from logs_analyst.application.ports.outbound.investigation_observer import (
    InvestigationObserver,
)
from logs_analyst.domain.entities.investigation import InvestigationStep
from logs_analyst.domain.errors.exceptions import DomainError
from logs_analyst.domain.value_objects.diagnosis import Diagnosis
from logs_analyst.domain.value_objects.log_event import LogEvent
from logs_analyst.infrastructure.adapters.inbound.a2a.payloads import (
    LogEventIn,
    describe_step,
    diagnosis_to_payload,
    step_to_payload,
)

DIAGNOSIS_ARTIFACT = "diagnosis"

logger = logging.getLogger(__name__)


class LogAnalyzer(Protocol):
    """Lo que este adaptador necesita del caso de uso (lo cumple `AnalyzeLog`).

    Es el "puerto inbound": el adaptador depende de esta forma, no de la
    clase concreta, y en los tests se reemplaza por un doble.
    """

    async def execute(
        self, log: LogEvent, observer: InvestigationObserver | None = None
    ) -> Diagnosis: ...


class InvalidRequestError(Exception):
    """El mensaje A2A no trae un log que se pueda investigar."""


class TaskProgressObserver:
    """Implementa el puerto `InvestigationObserver` emitiendo updates A2A.

    Cada paso de la investigación sale como un status `working` con dos
    partes: texto para humanos y JSON para el commander.
    """

    def __init__(self, updater: TaskUpdater) -> None:
        self._updater = updater

    async def on_step(self, step: InvestigationStep) -> None:
        message = self._updater.new_agent_message(
            [new_text_part(describe_step(step)), new_data_part(step_to_payload(step))]
        )
        await self._updater.start_work(message)


class LogsAnalystExecutor(AgentExecutor):
    def __init__(self, analyzer: LogAnalyzer) -> None:
        self._analyzer = analyzer

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        message = context.message
        if message is None:
            raise RuntimeError("execute was called without a message")

        # El SDK exige que lo primero en la cola sea la Task.
        task = context.current_task
        if task is None:
            task = new_task_from_user_message(message)
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)

        # Desde aquí, todo log de esta tarea (en cualquier capa) lleva estos ids.
        with log_context.bind(
            task_id=task.id,
            incident_id=_metadata(message).get("incident_id"),
            caller=_caller(context),
        ):
            await self._run(message, updater)

    async def _run(self, message: Message, updater: TaskUpdater) -> None:
        started = time.perf_counter()
        try:
            log = _read_log(message)
        except InvalidRequestError as error:
            logger.warning("task.rejected", extra={"reason": str(error)})
            await updater.reject(_text(updater, str(error)))
            return

        with log_context.bind(log_id=log.id, log_service=log.service):
            logger.info("task.received")
            await updater.start_work(_text(updater, f"investigating log {log.id} of {log.service}"))
            try:
                diagnosis = await self._analyzer.execute(log, TaskProgressObserver(updater))
            except ApplicationError as error:
                # Dependencia caída: la tarea falla, pero con un motivo legible.
                # Cualquier otra excepción la captura el SDK (estado de error).
                logger.error(
                    "task.failed",
                    extra={"reason": error.message, "duration_ms": _ms_since(started)},
                )
                await updater.failed(_text(updater, error.message))
                return

            await updater.add_artifact(
                [new_data_part(diagnosis_to_payload(diagnosis))],
                name=DIAGNOSIS_ARTIFACT,
            )
            await updater.complete(_text(updater, diagnosis.root_cause))
            logger.info(
                "task.completed",
                extra={
                    "root_cause": diagnosis.root_cause,
                    "confidence": diagnosis.confidence.value,
                    "actionable": diagnosis.is_actionable,
                    "duration_ms": _ms_since(started),
                },
            )

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        # El SDK ya canceló la corrutina de `execute`; solo queda avisarlo.
        updater = TaskUpdater(event_queue, context.task_id or "", context.context_id or "")
        await updater.cancel()


def _read_log(message: Message) -> LogEvent:
    data = get_data_parts(message.parts)
    if not data:
        raise InvalidRequestError("expected a data part with the log event to analyze")
    try:
        return LogEventIn.model_validate(data[0]).to_domain()
    except (ValidationError, DomainError) as error:
        raise InvalidRequestError(f"invalid log event: {error}") from error


def _text(updater: TaskUpdater, text: str) -> Message:
    return updater.new_agent_message([new_text_part(text)])


def _metadata(message: Message) -> dict[str, Any]:
    """Metadata del mensaje A2A: el commander manda ahí su `incident_id`."""
    return MessageToDict(message.metadata)


def _caller(context: RequestContext) -> str | None:
    """El client_id que dejó el middleware de auth (vía el ServerCallContext)."""
    user = context.call_context.user
    return user.user_name if user.is_authenticated else None


def _ms_since(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
