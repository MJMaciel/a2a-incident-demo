from datetime import datetime

import pytest

from commander.domain.errors.exceptions import InvalidReportError, NaiveDatetimeError
from commander.domain.value_objects.error_log import ErrorLog
from commander.domain.value_objects.reports import DiagnosisReport, ProposedAction


def test_confidence_outside_range_is_rejected() -> None:
    with pytest.raises(InvalidReportError):
        DiagnosisReport(root_cause="leak", confidence=1.5)


def test_empty_root_cause_is_rejected() -> None:
    with pytest.raises(InvalidReportError):
        DiagnosisReport(root_cause="  ", confidence=0.5)


def test_diagnosis_with_an_action_is_actionable() -> None:
    action = ProposedAction(kind="restart_service", service="payments-api", rationale="stuck")

    assert DiagnosisReport("leak", 0.8, action).is_actionable
    assert not DiagnosisReport("leak", 0.8).is_actionable


def test_action_parameters_are_read_only() -> None:
    action = ProposedAction(
        kind="scale_service",
        service="x",
        rationale="load",
        parameters={"replicas": "3"},
    )

    with pytest.raises(TypeError):
        action.parameters["replicas"] = "100"  # type: ignore[index]


def test_error_log_requires_a_timezone() -> None:
    with pytest.raises(NaiveDatetimeError):
        ErrorLog(id=1, ts=datetime(2026, 11, 28, 10, 0), service="x", message="boom")
