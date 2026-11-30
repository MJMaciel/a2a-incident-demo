from datetime import UTC, datetime

import pytest

from logs_analyst.domain.entities.investigation import Investigation, InvestigationStep
from logs_analyst.domain.errors.exceptions import (
    InvalidDiagnosisError,
    InvestigationAlreadyConcludedError,
    InvestigationBudgetExceededError,
)
from logs_analyst.domain.value_objects.confidence import Confidence
from logs_analyst.domain.value_objects.diagnosis import Diagnosis
from logs_analyst.domain.value_objects.log_event import LogEvent

LOG = LogEvent(
    id=42,
    ts=datetime(2026, 11, 28, 10, 0, tzinfo=UTC),
    service="payments-api",
    message="OOMKilled: container exceeded memory limit",
)
STEP = InvestigationStep(tool="search_logs", arguments={"service": "payments-api"})


def test_records_steps_and_tracks_budget() -> None:
    investigation = Investigation(LOG, max_steps=3)

    investigation.record_step(STEP)

    assert investigation.steps == (STEP,)
    assert investigation.remaining_steps == 2


def test_cannot_exceed_step_budget() -> None:
    investigation = Investigation(LOG, max_steps=1)
    investigation.record_step(STEP)

    with pytest.raises(InvestigationBudgetExceededError):
        investigation.record_step(STEP)


def test_conclude_sets_diagnosis() -> None:
    investigation = Investigation(LOG)
    diagnosis = Diagnosis(log_id=42, root_cause="memory leak", confidence=Confidence(0.5))

    investigation.conclude(diagnosis)

    assert investigation.is_concluded
    assert investigation.diagnosis == diagnosis


def test_diagnosis_must_be_about_the_investigated_log() -> None:
    investigation = Investigation(LOG)

    with pytest.raises(InvalidDiagnosisError, match="log 7"):
        investigation.conclude(Diagnosis(log_id=7, root_cause="other", confidence=Confidence(0.5)))


def test_concluded_investigation_rejects_more_steps() -> None:
    investigation = Investigation(LOG)
    investigation.give_up("no related logs found")

    with pytest.raises(InvestigationAlreadyConcludedError):
        investigation.record_step(STEP)


def test_give_up_returns_inconclusive_diagnosis() -> None:
    investigation = Investigation(LOG)

    diagnosis = investigation.give_up("budget exhausted")

    assert investigation.diagnosis == diagnosis
    assert not diagnosis.is_actionable


def test_steps_cannot_be_modified_from_outside() -> None:
    investigation = Investigation(LOG)
    investigation.record_step(STEP)

    steps = investigation.steps
    assert isinstance(steps, tuple)
