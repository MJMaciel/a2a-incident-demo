"""La política de riesgo: qué se ejecuta solo y qué no.

Es una función pura (request -> decisión) y por eso vive en el dominio: se
testea con una tabla de casos, sin red ni LLM.

Hoy no hay un humano que apruebe en tiempo real, así que lo que supera el
riesgo permitido no se ejecuta: se devuelve como "necesita aprobación" y el
commander escala el incidente. Subir `max_auto_risk` a HIGH es la decisión
explícita de dejar que el sistema haga rollbacks solo (útil para el demo).
"""

from dataclasses import dataclass
from enum import StrEnum

from remediation.domain.action_request import ActionRequest
from remediation.domain.catalog import ActionKind, Risk


class Verdict(StrEnum):
    EXECUTE = "execute"
    NEEDS_APPROVAL = "needs_approval"
    REJECT = "reject"


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reason: str


@dataclass(frozen=True)
class RemediationPolicy:
    max_auto_risk: Risk = Risk.MEDIUM
    max_replicas: int = 6

    def decide(self, request: ActionRequest) -> Decision:
        if request.kind is ActionKind.SCALE_SERVICE and request.replicas > self.max_replicas:
            return Decision(
                Verdict.REJECT,
                f"scaling to {request.replicas} replicas exceeds the cap of {self.max_replicas}",
            )
        if request.risk > self.max_auto_risk:
            return Decision(
                Verdict.NEEDS_APPROVAL,
                f"{request.kind} is {request.risk.name.lower()} risk; auto-approval "
                f"allows up to {self.max_auto_risk.name.lower()}",
            )
        return Decision(Verdict.EXECUTE, f"{request.risk.name.lower()} risk, auto-approved")
