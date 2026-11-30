import asyncio

from remediation.application.ports import ActionRejectedError, ExecutionReport
from remediation.application.remediate import Remediate
from remediation.domain.action_request import ActionRequest
from remediation.domain.catalog import Risk
from remediation.domain.policy import RemediationPolicy
from remediation.domain.result import Outcome

ROLLBACK = ActionRequest.parse(
    "rollback_deploy", "payments-api", "OOM since v2.3.1", {"target_version": "v2.3.0"}
)


class FakeExecutor:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.executed: list[ActionRequest] = []

    async def execute(self, request: ActionRequest) -> ExecutionReport:
        if self.error:
            raise self.error
        self.executed.append(request)
        return ExecutionReport(summary="version v2.3.1 -> v2.3.0", changed=True)


def remediate(max_risk: Risk, executor: FakeExecutor) -> Outcome:
    use_case = Remediate(RemediationPolicy(max_auto_risk=max_risk), executor)
    return asyncio.run(use_case.execute(ROLLBACK)).outcome


def test_allowed_action_is_executed() -> None:
    executor = FakeExecutor()

    assert remediate(Risk.HIGH, executor) is Outcome.EXECUTED
    assert executor.executed == [ROLLBACK]


def test_action_above_the_allowed_risk_is_not_executed() -> None:
    executor = FakeExecutor()

    assert remediate(Risk.MEDIUM, executor) is Outcome.DENIED
    assert executor.executed == []


def test_target_rejection_is_declined() -> None:
    executor = FakeExecutor(ActionRejectedError("v2.3.0 was never deployed"))

    assert remediate(Risk.HIGH, executor) is Outcome.DECLINED
