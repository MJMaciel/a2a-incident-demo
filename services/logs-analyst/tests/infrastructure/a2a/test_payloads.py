from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from logs_analyst.domain.value_objects.action_kind import ActionKind
from logs_analyst.domain.value_objects.confidence import Confidence
from logs_analyst.domain.value_objects.diagnosis import Diagnosis
from logs_analyst.domain.value_objects.evidence import Evidence
from logs_analyst.domain.value_objects.suggested_action import SuggestedAction
from logs_analyst.infrastructure.adapters.inbound.a2a.payloads import (
    LogEventIn,
    diagnosis_to_payload,
)


def test_log_event_is_parsed_and_converted_to_utc() -> None:
    payload = {
        "id": 42,
        "ts": "2026-11-28T07:00:00-03:00",
        "service": "payments-api",
        "message": "OOMKilled",
        "status": "processing",  # extra: se ignora
    }

    log = LogEventIn.model_validate(payload).to_domain()

    assert log.id == 42
    assert log.ts == datetime(2026, 11, 28, 10, 0, tzinfo=UTC)


def test_naive_timestamp_is_rejected_at_the_edge() -> None:
    with pytest.raises(ValidationError):
        LogEventIn.model_validate(
            {"id": 1, "ts": "2026-11-28T10:00:00", "service": "x", "message": "y"}
        )


def test_diagnosis_payload_is_plain_json() -> None:
    diagnosis = Diagnosis(
        log_id=42,
        root_cause="memory leak in v2.3.1",
        confidence=Confidence(0.85),
        evidence=(Evidence(source="search_logs", finding="OOM since v2.3.1", log_ids=(40, 41)),),
        suggested_action=SuggestedAction(
            kind=ActionKind.ROLLBACK_DEPLOY,
            service="payments-api",
            rationale="errors started after the deploy",
            parameters={"target_version": "v2.3.0"},
        ),
    )

    payload = diagnosis_to_payload(diagnosis)

    assert payload["confidence"] == 0.85
    assert payload["is_actionable"] is True
    assert payload["evidence"][0]["log_ids"] == [40, 41]
    assert payload["suggested_action"]["kind"] == "rollback_deploy"
    assert payload["suggested_action"]["parameters"] == {"target_version": "v2.3.0"}


def test_inconclusive_diagnosis_has_no_action() -> None:
    payload = diagnosis_to_payload(Diagnosis.inconclusive(7, "no evidence"))

    assert payload["is_actionable"] is False
    assert payload["suggested_action"] is None
