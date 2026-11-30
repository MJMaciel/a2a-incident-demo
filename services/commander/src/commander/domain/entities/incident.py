"""El incidente: la entidad central del commander.

Es una máquina de estados. Cada método es un paso del workflow, y solo
funciona desde el estado correcto: no se puede remediar sin diagnóstico ni
resolver sin haber ejecutado una acción. Si el workflow (o un bug) intenta
un paso fuera de orden, el dominio lo rechaza.

El dominio no lee el reloj: cada paso recibe `at`. Así los tests son
deterministas y el tiempo lo decide quien orquesta.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from commander.domain.errors.exceptions import (
    IncidentClosedError,
    InvalidTransitionError,
    NaiveDatetimeError,
)
from commander.domain.value_objects.error_log import ErrorLog
from commander.domain.value_objects.fingerprint import Fingerprint
from commander.domain.value_objects.incident_status import IncidentStatus
from commander.domain.value_objects.reports import (
    DiagnosisReport,
    RemediationOutcome,
    RemediationReport,
)


@dataclass(frozen=True)
class TimelineEntry:
    """Un renglón de la historia del incidente: cuándo, a qué estado y por qué."""

    at: datetime
    status: IncidentStatus
    note: str


class Incident:
    def __init__(self, incident_id: str, log: ErrorLog, opened_at: datetime) -> None:
        _require_aware(opened_at, "opened_at")
        self._id = incident_id
        self._log = log
        self._fingerprint = Fingerprint.of(log.service, log.message)
        self._status = IncidentStatus.DIAGNOSING
        self._timeline: list[TimelineEntry] = [
            TimelineEntry(opened_at, IncidentStatus.DIAGNOSING, f"opened from log {log.id}")
        ]
        self._diagnosis: DiagnosisReport | None = None
        self._remediation: RemediationReport | None = None

    @classmethod
    def open(cls, log: ErrorLog, at: datetime) -> "Incident":
        return cls(str(uuid.uuid4()), log, at)

    # --- lectura ---

    @property
    def id(self) -> str:
        return self._id

    @property
    def log(self) -> ErrorLog:
        return self._log

    @property
    def fingerprint(self) -> Fingerprint:
        return self._fingerprint

    @property
    def status(self) -> IncidentStatus:
        return self._status

    @property
    def timeline(self) -> tuple[TimelineEntry, ...]:
        return tuple(self._timeline)

    @property
    def diagnosis(self) -> DiagnosisReport | None:
        return self._diagnosis

    @property
    def remediation(self) -> RemediationReport | None:
        return self._remediation

    @property
    def is_closed(self) -> bool:
        return self._status.is_terminal

    # --- pasos del workflow ---

    def record_diagnosis(self, report: DiagnosisReport, at: datetime) -> None:
        """Regla: sin acción propuesta no hay nada que remediar, se escala."""
        self._expect("record a diagnosis for", IncidentStatus.DIAGNOSING, at)
        self._diagnosis = report
        if report.is_actionable:
            self._move(IncidentStatus.REMEDIATING, at, f"diagnosed: {report.root_cause}")
        else:
            self._move(IncidentStatus.ESCALATED, at, f"no action proposed: {report.root_cause}")

    def record_remediation(self, report: RemediationReport, at: datetime) -> None:
        """Regla: solo una acción ejecutada pasa a verificación; lo demás se escala."""
        self._expect("record a remediation for", IncidentStatus.REMEDIATING, at)
        self._remediation = report
        if report.outcome is RemediationOutcome.EXECUTED:
            self._move(IncidentStatus.VERIFYING, at, f"action executed: {report.summary}")
        else:
            self._move(
                IncidentStatus.ESCALATED,
                at,
                f"remediation {report.outcome}: {report.summary}",
            )

    def resolve(self, evidence: str, at: datetime) -> None:
        """Resuelto = verificado que los errores pararon, no solo "se ejecutó algo"."""
        self._expect("resolve", IncidentStatus.VERIFYING, at)
        self._move(IncidentStatus.RESOLVED, at, f"verified: {evidence}")

    def escalate(self, reason: str, at: datetime) -> None:
        """Válido desde cualquier estado abierto: pasarle el problema a un humano."""
        _require_aware(at, "at")
        self._ensure_open()
        self._move(IncidentStatus.ESCALATED, at, reason)

    def fail(self, reason: str, at: datetime) -> None:
        """Válido desde cualquier estado abierto: algo se rompió en el camino."""
        _require_aware(at, "at")
        self._ensure_open()
        self._move(IncidentStatus.FAILED, at, reason)

    # --- invariantes ---

    def _expect(self, action: str, status: IncidentStatus, at: datetime) -> None:
        # Todo se valida ANTES de modificar algo: un paso inválido no deja
        # el incidente a medio cambiar.
        _require_aware(at, "at")
        self._ensure_open()
        if self._status is not status:
            raise InvalidTransitionError(action, self._status)

    def _ensure_open(self) -> None:
        if self.is_closed:
            raise IncidentClosedError(self._status)

    def _move(self, status: IncidentStatus, at: datetime, note: str) -> None:
        self._status = status
        self._timeline.append(TimelineEntry(at, status, note))


def _require_aware(value: datetime, field: str) -> None:
    if value.utcoffset() is None:
        raise NaiveDatetimeError(field)
