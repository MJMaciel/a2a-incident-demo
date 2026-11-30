"""Tests del executor sin servidor HTTP.

Se arma un `RequestContext` real del SDK y una cola falsa que guarda los
eventos: así se ve exactamente qué publicaría el agente hacia el commander.
"""

import asyncio
import logging
from typing import Any

import pytest
from a2a.helpers import get_data_parts, get_message_text, new_data_part, new_text_part
from a2a.server.agent_execution import RequestContext
from a2a.server.context import ServerCallContext
from a2a.types.a2a_pb2 import (
    Message,
    Part,
    Role,
    SendMessageRequest,
    Task,
    TaskArtifactUpdateEvent,
    TaskState,
    TaskStatusUpdateEvent,
)

from agent_common.observability import log_context
from logs_analyst.application.errors import ModelUnavailableError
from logs_analyst.application.ports.outbound.investigation_observer import (
    InvestigationObserver,
)
from logs_analyst.domain.entities.investigation import InvestigationStep
from logs_analyst.domain.value_objects.confidence import Confidence
from logs_analyst.domain.value_objects.diagnosis import Diagnosis
from logs_analyst.domain.value_objects.log_event import LogEvent
from logs_analyst.infrastructure.adapters.inbound.a2a.executor import (
    DIAGNOSIS_ARTIFACT,
    LogsAnalystExecutor,
)

LOG_PAYLOAD = {
    "id": 42,
    "ts": "2026-11-28T10:00:00Z",
    "service": "payments-api",
    "message": "OOMKilled",
}


class RecordingQueue:
    def __init__(self) -> None:
        self.events: list[Any] = []

    async def enqueue_event(self, event: Any) -> None:
        self.events.append(event)


class FakeAnalyzer:
    """Da un paso (para ver el progreso) y devuelve un diagnóstico fijo."""

    def __init__(self) -> None:
        self.received: LogEvent | None = None
        self.log_fields: dict[str, Any] = {}

    async def execute(
        self, log: LogEvent, observer: InvestigationObserver | None = None
    ) -> Diagnosis:
        self.received = log
        # Lo que tendría cualquier log emitido desde el caso de uso.
        self.log_fields = dict(log_context.current())
        if observer is not None:
            await observer.on_step(InvestigationStep(tool="search_logs", summary="3 OOM errors"))
        return Diagnosis(log_id=log.id, root_cause="memory leak", confidence=Confidence(0.5))


class FailingAnalyzer:
    async def execute(
        self, log: LogEvent, observer: InvestigationObserver | None = None
    ) -> Diagnosis:
        raise ModelUnavailableError("ollama is down")


def run(analyzer: Any, *parts: Part, metadata: dict[str, Any] | None = None) -> list[Any]:
    message = Message(
        message_id="m-1",
        role=Role.ROLE_USER,
        parts=list(parts),
        metadata=metadata or {},
    )
    context = RequestContext(
        call_context=ServerCallContext(), request=SendMessageRequest(message=message)
    )
    queue = RecordingQueue()
    asyncio.run(LogsAnalystExecutor(analyzer).execute(context, queue))  # type: ignore[arg-type]
    return queue.events


def statuses(events: list[Any]) -> list[int]:
    return [e.status.state for e in events if isinstance(e, TaskStatusUpdateEvent)]


def test_happy_path_publishes_task_progress_artifact_and_completion() -> None:
    analyzer = FakeAnalyzer()

    events = run(analyzer, new_data_part(LOG_PAYLOAD))

    assert isinstance(events[0], Task)
    assert statuses(events) == [
        TaskState.TASK_STATE_WORKING,  # empezó
        TaskState.TASK_STATE_WORKING,  # un paso
        TaskState.TASK_STATE_COMPLETED,
    ]
    artifact = next(e for e in events if isinstance(e, TaskArtifactUpdateEvent)).artifact
    assert artifact.name == DIAGNOSIS_ARTIFACT
    assert get_data_parts(artifact.parts)[0]["root_cause"] == "memory leak"


def test_step_progress_has_text_and_data() -> None:
    events = run(FakeAnalyzer(), new_data_part(LOG_PAYLOAD))

    step_update = [e for e in events if isinstance(e, TaskStatusUpdateEvent)][1]
    message = step_update.status.message
    assert "search_logs" in get_message_text(message)
    assert get_data_parts(message.parts)[0]["tool"] == "search_logs"


def test_log_id_survives_the_protobuf_round_trip_as_int() -> None:
    """Los DataPart guardan números como double: 42 llega como 42.0."""
    analyzer = FakeAnalyzer()

    run(analyzer, new_data_part(LOG_PAYLOAD))

    assert analyzer.received is not None
    assert analyzer.received.id == 42
    assert isinstance(analyzer.received.id, int)


def test_message_without_data_is_rejected() -> None:
    analyzer = FakeAnalyzer()

    events = run(analyzer, new_text_part("please analyze log 42"))

    assert statuses(events) == [TaskState.TASK_STATE_REJECTED]
    assert analyzer.received is None


def test_invalid_log_event_is_rejected() -> None:
    naive = {**LOG_PAYLOAD, "ts": "2026-11-28T10:00:00"}

    events = run(FakeAnalyzer(), new_data_part(naive))

    assert statuses(events) == [TaskState.TASK_STATE_REJECTED]


def test_unavailable_dependency_fails_the_task_with_a_reason() -> None:
    events = run(FailingAnalyzer(), new_data_part(LOG_PAYLOAD))

    assert statuses(events)[-1] == TaskState.TASK_STATE_FAILED
    final = [e for e in events if isinstance(e, TaskStatusUpdateEvent)][-1]
    assert "ollama is down" in get_message_text(final.status.message)


def test_correlation_ids_reach_every_log_of_the_task() -> None:
    analyzer = FakeAnalyzer()

    events = run(analyzer, new_data_part(LOG_PAYLOAD), metadata={"incident_id": "inc-7"})

    task = events[0]
    assert analyzer.log_fields["incident_id"] == "inc-7"
    assert analyzer.log_fields["task_id"] == task.id
    assert analyzer.log_fields["log_id"] == 42
    assert "caller" not in analyzer.log_fields  # sin auth en este test
    assert dict(log_context.current()) == {}  # al terminar, el contexto se limpia


def test_task_lifecycle_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="logs_analyst")

    run(FakeAnalyzer(), new_data_part(LOG_PAYLOAD))

    events = [record.getMessage() for record in caplog.records]
    assert events[:1] == ["task.received"]
    completed = next(r for r in caplog.records if r.getMessage() == "task.completed")
    assert completed.root_cause == "memory leak"  # type: ignore[attr-defined]
    assert completed.duration_ms >= 0  # type: ignore[attr-defined]


def test_rejection_is_logged_with_its_reason(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="logs_analyst")

    run(FakeAnalyzer(), new_text_part("analyze log 42"))

    rejected = next(r for r in caplog.records if r.getMessage() == "task.rejected")
    assert "data part" in rejected.reason  # type: ignore[attr-defined]
