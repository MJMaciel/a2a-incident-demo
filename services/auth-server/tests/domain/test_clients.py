import pytest

from auth_server.domain.clients import ClientRegistration, hash_secret
from auth_server.domain.errors import InvalidScopeError, InvalidTargetError

COMMANDER = ClientRegistration(
    client_id="commander-agent",
    secret_hash=hash_secret("s3cret"),
    grants={
        "log-analyst": frozenset({"logs:analyze"}),
        "metrics-analyst": frozenset({"metrics:analyze"}),
    },
)


def test_grants_requested_scopes_for_allowed_audience() -> None:
    granted = COMMANDER.authorize("log-analyst", frozenset({"logs:analyze"}))

    assert granted == frozenset({"logs:analyze"})


def test_rejects_audience_without_grants() -> None:
    with pytest.raises(InvalidTargetError):
        COMMANDER.authorize("remediation", frozenset({"logs:analyze"}))


def test_rejects_scope_that_belongs_to_another_audience() -> None:
    with pytest.raises(InvalidScopeError, match="metrics:analyze"):
        COMMANDER.authorize("log-analyst", frozenset({"metrics:analyze"}))


def test_rejects_empty_scope() -> None:
    with pytest.raises(InvalidScopeError):
        COMMANDER.authorize("log-analyst", frozenset())


def test_verifies_secret_against_its_hash() -> None:
    assert COMMANDER.verify_secret("s3cret") is True
    assert COMMANDER.verify_secret("wrong") is False


def test_grants_cannot_be_modified_from_outside() -> None:
    with pytest.raises(TypeError):
        COMMANDER.grants["remediation"] = frozenset({"actions:execute"})  # type: ignore[index]


def test_malformed_secret_hash_is_rejected_at_load_time() -> None:
    with pytest.raises(ValueError, match="64 hex"):
        ClientRegistration(client_id="c", secret_hash="not-a-hash", grants={})
