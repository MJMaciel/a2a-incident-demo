import pytest

from logs_analyst.domain.errors.exceptions import InvalidDiagnosisError
from logs_analyst.domain.value_objects.action_kind import ActionKind
from logs_analyst.domain.value_objects.confidence import Confidence
from logs_analyst.domain.value_objects.diagnosis import Diagnosis
from logs_analyst.domain.value_objects.evidence import Evidence
from logs_analyst.domain.value_objects.suggested_action import SuggestedAction

EVIDENCE = Evidence(source="search_logs", finding="OOM errors since v2.3.1", log_ids=(41, 42))
ROLLBACK = SuggestedAction(
    kind=ActionKind.ROLLBACK_DEPLOY,
    service="payments-api",
    rationale="memory leak introduced by v2.3.1",
    parameters={"target_version": "v2.3.0"},
)


def test_actionable_diagnosis_with_evidence_and_high_confidence() -> None:
    diagnosis = Diagnosis(
        log_id=42,
        root_cause="memory leak in v2.3.1",
        confidence=Confidence(0.8),
        evidence=(EVIDENCE,),
        suggested_action=ROLLBACK,
    )

    assert diagnosis.is_actionable


def test_action_without_evidence_is_rejected() -> None:
    with pytest.raises(InvalidDiagnosisError, match="evidence"):
        Diagnosis(
            log_id=42,
            root_cause="memory leak in v2.3.1",
            confidence=Confidence(0.9),
            suggested_action=ROLLBACK,
        )


def test_action_with_low_confidence_is_rejected() -> None:
    with pytest.raises(InvalidDiagnosisError, match="too low"):
        Diagnosis(
            log_id=42,
            root_cause="maybe a memory leak",
            confidence=Confidence(0.3),
            evidence=(EVIDENCE,),
            suggested_action=ROLLBACK,
        )


def test_low_confidence_is_fine_without_action() -> None:
    diagnosis = Diagnosis(log_id=42, root_cause="maybe a memory leak", confidence=Confidence(0.3))

    assert not diagnosis.is_actionable


def test_empty_root_cause_is_rejected() -> None:
    with pytest.raises(InvalidDiagnosisError):
        Diagnosis(log_id=42, root_cause="  ", confidence=Confidence(0.5))


def test_inconclusive_has_zero_confidence_and_no_action() -> None:
    diagnosis = Diagnosis.inconclusive(42, "no related logs found")

    assert diagnosis.confidence == Confidence(0.0)
    assert not diagnosis.is_actionable
    assert "no related logs found" in diagnosis.root_cause
