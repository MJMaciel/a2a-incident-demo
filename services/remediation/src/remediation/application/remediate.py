"""Caso de uso: decidir y, si corresponde, ejecutar una acción de remediación.

    validar (dominio) -> política (dominio) -> ejecutar (puerto) -> resultado

No hay LLM aquí, a propósito: la decisión "qué hacer" ya la tomó el analista
con un LLM; este agente es la barrera determinista que decide si se hace.
"""

import logging

from remediation.application.ports import ActionExecutor, ActionRejectedError
from remediation.domain.action_request import ActionRequest
from remediation.domain.policy import RemediationPolicy, Verdict
from remediation.domain.result import Outcome, RemediationResult

logger = logging.getLogger(__name__)


class Remediate:
    def __init__(self, policy: RemediationPolicy, executor: ActionExecutor) -> None:
        self._policy = policy
        self._executor = executor

    async def execute(self, request: ActionRequest) -> RemediationResult:
        decision = self._policy.decide(request)
        logger.info(
            "remediation.decision",
            extra={
                "action": request.kind,
                "target": request.service,
                "risk": request.risk.name.lower(),
                "verdict": decision.verdict,
                "reason": decision.reason,
            },
        )
        if decision.verdict is Verdict.REJECT:
            return self._result(Outcome.DECLINED, decision.reason, request)
        if decision.verdict is Verdict.NEEDS_APPROVAL:
            return self._result(Outcome.DENIED, decision.reason, request)

        try:
            report = await self._executor.execute(request)
        except ActionRejectedError as error:
            logger.warning("remediation.rejected_by_target", extra={"reason": str(error)})
            return self._result(Outcome.DECLINED, f"target rejected the action: {error}", request)

        logger.info(
            "remediation.executed",
            extra={"summary": report.summary, "changed": report.changed},
        )
        return self._result(Outcome.EXECUTED, report.summary, request, changed=report.changed)

    @staticmethod
    def _result(
        outcome: Outcome, summary: str, request: ActionRequest, changed: bool = False
    ) -> RemediationResult:
        return RemediationResult(
            outcome=outcome,
            summary=summary,
            action=request.kind,
            service=request.service,
            changed=changed,
        )
