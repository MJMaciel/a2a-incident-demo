from dataclasses import dataclass

from logs_analyst.domain.errors.exceptions import InvalidDiagnosisError
from logs_analyst.domain.value_objects.confidence import Confidence
from logs_analyst.domain.value_objects.evidence import Evidence
from logs_analyst.domain.value_objects.suggested_action import SuggestedAction


@dataclass(frozen=True)
class Diagnosis:
    """La conclusión del analista sobre un log: el producto de este agente.

    Las reglas de aquí abajo valen sin importar qué LLM las produjo: aunque
    el modelo alucine, un diagnóstico que no las cumpla no puede existir.
    """

    log_id: int
    root_cause: str
    confidence: Confidence
    evidence: tuple[Evidence, ...] = ()
    suggested_action: SuggestedAction | None = None

    def __post_init__(self) -> None:
        if not self.root_cause.strip():
            raise InvalidDiagnosisError("root cause cannot be empty")
        if self.suggested_action is not None:
            if not self.evidence:
                raise InvalidDiagnosisError("suggesting an action requires evidence")
            if not self.confidence.is_actionable:
                raise InvalidDiagnosisError(
                    f"confidence {self.confidence.value} is too low to suggest an action"
                )

    @classmethod
    def inconclusive(cls, log_id: int, reason: str) -> "Diagnosis":
        """Un resultado válido: "no sé" es mejor que una acción sin fundamento."""
        return cls(
            log_id=log_id,
            root_cause=f"inconclusive: {reason}",
            confidence=Confidence(0.0),
        )

    @property
    def is_actionable(self) -> bool:
        return self.suggested_action is not None
