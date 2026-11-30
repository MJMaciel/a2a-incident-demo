from datetime import datetime

import pytest

from logs_analyst.domain.errors.exceptions import (
    InvalidConfidenceError,
    InvalidEvidenceError,
    InvalidSuggestedActionError,
    NaiveDatetimeError,
)
from logs_analyst.domain.value_objects.action_kind import ActionKind
from logs_analyst.domain.value_objects.confidence import Confidence
from logs_analyst.domain.value_objects.evidence import Evidence
from logs_analyst.domain.value_objects.log_event import LogEvent
from logs_analyst.domain.value_objects.suggested_action import SuggestedAction


@pytest.mark.parametrize("value", [-0.1, 1.1])
def test_confidence_outside_zero_one_is_rejected(value: float) -> None:
    with pytest.raises(InvalidConfidenceError):
        Confidence(value)


@pytest.mark.parametrize(("value", "actionable"), [(0.59, False), (0.6, True), (1.0, True)])
def test_confidence_is_actionable_from_threshold(value: float, actionable: bool) -> None:
    assert Confidence(value).is_actionable is actionable


def test_log_event_rejects_naive_datetime() -> None:
    with pytest.raises(NaiveDatetimeError):
        LogEvent(
            id=1,
            ts=datetime(2026, 11, 28, 10, 0),
            service="payments-api",
            message="boom",
        )


def test_evidence_needs_source_and_finding() -> None:
    with pytest.raises(InvalidEvidenceError):
        Evidence(source=" ", finding="memory grows after deploy")
    with pytest.raises(InvalidEvidenceError):
        Evidence(source="search_logs", finding="")


def test_rollback_requires_target_version() -> None:
    with pytest.raises(InvalidSuggestedActionError, match="target_version"):
        SuggestedAction(
            kind=ActionKind.ROLLBACK_DEPLOY,
            service="payments-api",
            rationale="errors started right after v2.3.1",
        )


def test_restart_needs_no_parameters() -> None:
    action = SuggestedAction(
        kind=ActionKind.RESTART_SERVICE,
        service="payments-api",
        rationale="connection pool exhausted",
    )

    assert dict(action.parameters) == {}


def test_action_parameters_are_read_only() -> None:
    action = SuggestedAction(
        kind=ActionKind.ROLLBACK_DEPLOY,
        service="payments-api",
        rationale="errors started right after v2.3.1",
        parameters={"target_version": "v2.3.0"},
    )

    with pytest.raises(TypeError):
        action.parameters["target_version"] = "v1.0.0"  # type: ignore[index]
