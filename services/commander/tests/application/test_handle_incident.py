"""El workflow completo con fakes: sin red, sin agentes, sin base de datos."""

import asyncio
from datetime import UTC, datetime, timedelta

from commander.application.handle_incident import HandleIncident, WorkflowSettings
from commander.application.ports import PeerUnavailableError
from commander.domain.entities.incident import Incident
from commander.domain.value_objects.error_log import ErrorLog
from commander.domain.value_objects.incident_status import IncidentStatus
from commander.domain.value_objects.reports import (
    DiagnosisReport,
    ProposedAction,
    RemediationOutcome,
    RemediationReport,
)

T0 = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)
LOG = ErrorLog(id=42, ts=T0, service="payments-api", message="OOMKilled")
ROLLBACK = ProposedAction(
    kind="rollback_deploy",
    service="payments-api",
    rationale="errors since v2.3.1",
    parameters={"target_version": "v2.3.0"},
)
ACTIONABLE = DiagnosisReport("memory leak in v2.3.1", 0.85, ROLLBACK)
EXECUTED = RemediationReport(RemediationOutcome.EXECUTED, "version v2.3.1 -> v2.3.0")
FAST = WorkflowSettings(verification_wait_s=0, verification_grace_s=0)


class FakeAnalyst:
    def __init__(self, report: DiagnosisReport | Exception) -> None:
        self.report = report
        self.incident_ids: list[str] = []

    async def diagnose(self, log: ErrorLog, incident_id: str) -> DiagnosisReport:
        self.incident_ids.append(incident_id)
        if isinstance(self.report, Exception):
            raise self.report
        return self.report


class SlowAnalyst:
    async def diagnose(self, log: ErrorLog, incident_id: str) -> DiagnosisReport:
        await asyncio.sleep(10)
        raise AssertionError("unreachable")


class FakeRemediator:
    def __init__(self, report: RemediationReport) -> None:
        self.report = report
        self.received: list[ProposedAction] = []

    async def remediate(self, action: ProposedAction, incident_id: str) -> RemediationReport:
        self.received.append(action)
        return self.report


class FakeRecovery:
    def __init__(self, errors: int, healthy: int = 5) -> None:
        self.errors = errors
        self.healthy = healthy

    async def errors_since(self, service: str, since: datetime) -> int:
        return self.errors

    async def healthy_logs_since(self, service: str, since: datetime) -> int:
        return self.healthy


class FakeStore:
    def __init__(self) -> None:
        self.saved_statuses: list[IncidentStatus] = []

    async def save(self, incident: Incident) -> None:
        self.saved_statuses.append(incident.status)

    async def find_related(self, service: str, log_ts: datetime) -> str | None:
        return None


class TickingClock:
    def __init__(self) -> None:
        self.current = T0

    def now(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current


def handle(
    analyst: object,
    remediator: FakeRemediator | None = None,
    errors_after: int = 0,
    settings: WorkflowSettings = FAST,
) -> tuple[Incident, FakeStore]:
    store = FakeStore()
    use_case = HandleIncident(
        analyst=analyst,  # type: ignore[arg-type]
        remediator=remediator or FakeRemediator(EXECUTED),
        recovery=FakeRecovery(errors_after),
        store=store,
        clock=TickingClock(),
        settings=settings,
    )
    return asyncio.run(use_case.execute(LOG)), store


def test_happy_path_ends_resolved() -> None:
    analyst = FakeAnalyst(ACTIONABLE)
    remediator = FakeRemediator(EXECUTED)

    incident, store = handle(analyst, remediator)

    assert incident.status is IncidentStatus.RESOLVED
    assert remediator.received == [ROLLBACK]
    assert analyst.incident_ids == [incident.id]
    assert store.saved_statuses[-1] is IncidentStatus.RESOLVED


def test_diagnosis_without_action_escalates_without_calling_remediation() -> None:
    remediator = FakeRemediator(EXECUTED)

    incident, _ = handle(FakeAnalyst(DiagnosisReport("inconclusive", 0.0)), remediator)

    assert incident.status is IncidentStatus.ESCALATED
    assert remediator.received == []


def test_denied_remediation_escalates() -> None:
    denied = RemediationReport(RemediationOutcome.DENIED, "rollback needs approval")

    incident, _ = handle(FakeAnalyst(ACTIONABLE), FakeRemediator(denied))

    assert incident.status is IncidentStatus.ESCALATED


def test_errors_after_the_action_escalate() -> None:
    incident, _ = handle(FakeAnalyst(ACTIONABLE), errors_after=5)

    assert incident.status is IncidentStatus.ESCALATED
    assert "did not stop" in incident.timeline[-1].note


def test_unavailable_agent_fails_the_incident_with_the_reason() -> None:
    incident, store = handle(FakeAnalyst(PeerUnavailableError("no agent offers analyze_log")))

    assert incident.status is IncidentStatus.FAILED
    assert "analyze_log" in incident.timeline[-1].note
    assert store.saved_statuses[-1] is IncidentStatus.FAILED


def test_slow_agent_times_out() -> None:
    settings = WorkflowSettings(diagnosis_timeout_s=0.05, verification_wait_s=0)

    incident, _ = handle(SlowAnalyst(), settings=settings)

    assert incident.status is IncidentStatus.FAILED
    assert "timed out" in incident.timeline[-1].note
