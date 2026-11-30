from datetime import UTC, datetime, timedelta

import pytest

from commander.domain.entities.incident import Incident
from commander.domain.errors.exceptions import (
    IncidentClosedError,
    InvalidTransitionError,
    NaiveDatetimeError,
)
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
    rationale="errors started after v2.3.1",
    parameters={"target_version": "v2.3.0"},
)
ACTIONABLE = DiagnosisReport(
    root_cause="memory leak in v2.3.1", confidence=0.85, proposed_action=ROLLBACK
)
NOT_ACTIONABLE = DiagnosisReport(root_cause="inconclusive: no evidence", confidence=0.0)
EXECUTED = RemediationReport(RemediationOutcome.EXECUTED, "rolled back to v2.3.0")


def at(minutes: int) -> datetime:
    return T0 + timedelta(minutes=minutes)


def new_incident() -> Incident:
    return Incident.open(LOG, at(0))


def test_happy_path_ends_resolved_with_its_history() -> None:
    incident = new_incident()

    incident.record_diagnosis(ACTIONABLE, at(1))
    incident.record_remediation(EXECUTED, at(2))
    incident.resolve("no OOM errors in the last 5 minutes", at(7))

    assert incident.status is IncidentStatus.RESOLVED
    assert incident.is_closed
    assert [entry.status for entry in incident.timeline] == [
        IncidentStatus.DIAGNOSING,
        IncidentStatus.REMEDIATING,
        IncidentStatus.VERIFYING,
        IncidentStatus.RESOLVED,
    ]


def test_diagnosis_without_action_escalates() -> None:
    incident = new_incident()

    incident.record_diagnosis(NOT_ACTIONABLE, at(1))

    assert incident.status is IncidentStatus.ESCALATED
    assert "no action proposed" in incident.timeline[-1].note


@pytest.mark.parametrize("outcome", [RemediationOutcome.DECLINED, RemediationOutcome.DENIED])
def test_remediation_that_did_not_act_escalates(outcome: RemediationOutcome) -> None:
    incident = new_incident()
    incident.record_diagnosis(ACTIONABLE, at(1))

    incident.record_remediation(RemediationReport(outcome, "rollback needs approval"), at(2))

    assert incident.status is IncidentStatus.ESCALATED


def test_cannot_remediate_before_diagnosing() -> None:
    incident = new_incident()

    with pytest.raises(InvalidTransitionError):
        incident.record_remediation(EXECUTED, at(1))


def test_cannot_resolve_without_an_executed_action() -> None:
    incident = new_incident()
    incident.record_diagnosis(ACTIONABLE, at(1))

    with pytest.raises(InvalidTransitionError):
        incident.resolve("looks fine", at(2))


def test_fail_works_from_any_open_state_and_keeps_the_reason() -> None:
    incident = new_incident()
    incident.record_diagnosis(ACTIONABLE, at(1))

    incident.fail("remediation agent timed out", at(3))

    assert incident.status is IncidentStatus.FAILED
    assert incident.timeline[-1].note == "remediation agent timed out"


def test_closed_incident_cannot_change() -> None:
    incident = new_incident()
    incident.record_diagnosis(NOT_ACTIONABLE, at(1))

    with pytest.raises(IncidentClosedError):
        incident.fail("late failure", at(2))
    with pytest.raises(IncidentClosedError):
        incident.escalate("again", at(2))


def test_invalid_step_leaves_the_incident_untouched() -> None:
    incident = new_incident()

    with pytest.raises(NaiveDatetimeError):
        incident.record_diagnosis(ACTIONABLE, datetime(2026, 11, 28, 10, 1))

    assert incident.status is IncidentStatus.DIAGNOSING
    assert incident.diagnosis is None
    assert len(incident.timeline) == 1


def test_incident_carries_the_fingerprint_of_its_log() -> None:
    first = Incident.open(LOG, at(0))
    duplicate = Incident.open(
        ErrorLog(id=43, ts=at(1), service="payments-api", message="OOMKilled"), at(1)
    )

    assert first.id != duplicate.id
    assert first.fingerprint == duplicate.fingerprint
