import pytest

from remediation.domain.action_request import ActionRequest
from remediation.domain.catalog import Risk
from remediation.domain.errors import InvalidActionRequestError
from remediation.domain.policy import RemediationPolicy, Verdict


def request(kind: str, **parameters: str) -> ActionRequest:
    return ActionRequest.parse(kind, "payments-api", "because", parameters)


@pytest.mark.parametrize(
    ("max_risk", "kind", "parameters", "expected"),
    [
        (Risk.MEDIUM, "restart_service", {}, Verdict.EXECUTE),
        (Risk.MEDIUM, "scale_service", {"replicas": "4"}, Verdict.EXECUTE),
        (
            Risk.MEDIUM,
            "rollback_deploy",
            {"target_version": "v1"},
            Verdict.NEEDS_APPROVAL,
        ),
        (Risk.HIGH, "rollback_deploy", {"target_version": "v1"}, Verdict.EXECUTE),
        (
            Risk.LOW,
            "toggle_feature_flag",
            {"flag": "x", "enabled": "true"},
            Verdict.NEEDS_APPROVAL,
        ),
        (Risk.HIGH, "scale_service", {"replicas": "50"}, Verdict.REJECT),
    ],
)
def test_policy_table(
    max_risk: Risk, kind: str, parameters: dict[str, str], expected: Verdict
) -> None:
    policy = RemediationPolicy(max_auto_risk=max_risk, max_replicas=6)

    assert policy.decide(request(kind, **parameters)).verdict is expected


def test_unknown_action_is_rejected_with_the_catalog() -> None:
    with pytest.raises(InvalidActionRequestError, match="rollback_deploy"):
        request("format_disk")


def test_missing_parameter_is_rejected() -> None:
    with pytest.raises(InvalidActionRequestError, match="target_version"):
        request("rollback_deploy")


def test_typed_parameters_are_validated() -> None:
    with pytest.raises(InvalidActionRequestError):
        request("scale_service", replicas="many")
    with pytest.raises(InvalidActionRequestError):
        request("toggle_feature_flag", flag="x", enabled="maybe")


def test_numbers_from_a2a_doubles_are_accepted() -> None:
    assert request("scale_service", replicas="3.0").replicas == 3
