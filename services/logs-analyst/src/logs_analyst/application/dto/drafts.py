"""Borradores: lo que propone el modelo, antes de que el dominio lo acepte.

Usan tipos simples (str, float) porque el LLM puede devolver cualquier cosa.
`to_domain` intenta convertirlos en un Diagnosis; si el borrador viola una
regla, el dominio lanza su error y el caso de uso decide qué hacer.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from logs_analyst.domain.errors.exceptions import InvalidSuggestedActionError
from logs_analyst.domain.value_objects.action_kind import ActionKind
from logs_analyst.domain.value_objects.confidence import Confidence
from logs_analyst.domain.value_objects.diagnosis import Diagnosis
from logs_analyst.domain.value_objects.evidence import Evidence
from logs_analyst.domain.value_objects.suggested_action import SuggestedAction


@dataclass(frozen=True)
class EvidenceDraft:
    source: str
    finding: str
    log_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class ActionDraft:
    kind: str
    service: str
    rationale: str
    parameters: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class DiagnosisDraft:
    root_cause: str
    confidence: float
    evidence: tuple[EvidenceDraft, ...] = ()
    suggested_action: ActionDraft | None = None

    def to_domain(self, log_id: int) -> Diagnosis:
        """El `log_id` lo pone la aplicación, no el modelo: así no lo puede inventar."""
        return Diagnosis(
            log_id=log_id,
            root_cause=self.root_cause,
            confidence=Confidence(self.confidence),
            evidence=tuple(
                Evidence(source=item.source, finding=item.finding, log_ids=item.log_ids)
                for item in self.evidence
            ),
            suggested_action=self._action_to_domain(),
        )

    def _action_to_domain(self) -> SuggestedAction | None:
        draft = self.suggested_action
        if draft is None:
            return None
        try:
            kind = ActionKind(draft.kind)
        except ValueError as error:
            allowed = ", ".join(ActionKind)
            raise InvalidSuggestedActionError(
                f"unknown action '{draft.kind}', must be one of: {allowed}"
            ) from error
        return SuggestedAction(
            kind=kind,
            service=draft.service,
            rationale=draft.rationale,
            parameters=draft.parameters,
        )
