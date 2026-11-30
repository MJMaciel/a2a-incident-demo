"""Lo que el commander entiende de las respuestas de los otros agentes.

No son el `Diagnosis` de logs-analyst ni el resultado de remediation: son la
lectura que el commander necesita para decidir el próximo paso. Por eso
`ProposedAction.kind` es un string y no un enum: el catálogo de acciones es
del agente de remediación; el commander solo transporta la propuesta.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType

from commander.domain.errors.exceptions import InvalidReportError


@dataclass(frozen=True)
class ProposedAction:
    kind: str
    service: str
    rationale: str
    parameters: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "parameters", MappingProxyType(dict(self.parameters)))
        if not self.kind.strip() or not self.service.strip():
            raise InvalidReportError("a proposed action needs a kind and a service")


@dataclass(frozen=True)
class DiagnosisReport:
    root_cause: str
    confidence: float
    proposed_action: ProposedAction | None = None

    def __post_init__(self) -> None:
        if not self.root_cause.strip():
            raise InvalidReportError("a diagnosis needs a root cause")
        if not 0.0 <= self.confidence <= 1.0:
            raise InvalidReportError(f"confidence {self.confidence} is outside [0, 1]")

    @property
    def is_actionable(self) -> bool:
        return self.proposed_action is not None


class RemediationOutcome(StrEnum):
    EXECUTED = "executed"  # la acción se ejecutó
    DECLINED = "declined"  # remediación decidió no actuar (escaló)
    DENIED = "denied"  # la acción necesitaba aprobación y se rechazó


@dataclass(frozen=True)
class RemediationReport:
    outcome: RemediationOutcome
    summary: str

    def __post_init__(self) -> None:
        if not self.summary.strip():
            raise InvalidReportError("a remediation report needs a summary")
