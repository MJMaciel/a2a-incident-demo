import asyncio
from collections.abc import Mapping

import pytest

from auth_server.application.use_cases.issue_token import (
    IssuedToken,
    IssueToken,
    TokenRequest,
)
from auth_server.domain.clients import ClientRegistration, hash_secret
from auth_server.domain.errors import InvalidClientError, InvalidTargetError

ISSUER = "http://auth-server:9000"
NOW = 1_800_000_000


class FakeClients:
    def __init__(self, *clients: ClientRegistration) -> None:
        self._clients = {client.client_id: client for client in clients}

    async def get(self, client_id: str) -> ClientRegistration | None:
        return self._clients.get(client_id)


class FakeSigner:
    """No firma nada: guarda los claims para que el test los inspeccione."""

    def __init__(self) -> None:
        self.claims: Mapping[str, object] = {}

    def sign(self, claims: Mapping[str, object]) -> str:
        self.claims = claims
        return "signed-token"


class FixedClock:
    def now(self) -> int:
        return NOW


COMMANDER = ClientRegistration(
    client_id="commander-agent",
    secret_hash=hash_secret("s3cret"),
    grants={"log-analyst": frozenset({"logs:analyze"})},
    token_ttl_seconds=300,
)


def issue(signer: FakeSigner, request: TokenRequest) -> IssuedToken:
    use_case = IssueToken(FakeClients(COMMANDER), signer, FixedClock(), ISSUER)
    return asyncio.run(use_case.execute(request))


def request(**overrides: object) -> TokenRequest:
    values: dict[str, object] = {
        "client_id": "commander-agent",
        "client_secret": "s3cret",
        "audience": "log-analyst",
        "scopes": frozenset({"logs:analyze"}),
    }
    values.update(overrides)
    return TokenRequest(**values)  # type: ignore[arg-type]


def test_issues_token_with_expected_claims() -> None:
    signer = FakeSigner()

    issued = issue(signer, request())

    assert issued == IssuedToken(access_token="signed-token", expires_in=300, scope="logs:analyze")
    assert signer.claims["iss"] == ISSUER
    assert signer.claims["sub"] == "commander-agent"
    assert signer.claims["aud"] == "log-analyst"
    assert signer.claims["exp"] == NOW + 300
    assert signer.claims["jti"]


def test_unknown_client_is_invalid_client() -> None:
    with pytest.raises(InvalidClientError):
        issue(FakeSigner(), request(client_id="intruder"))


def test_wrong_secret_is_invalid_client() -> None:
    with pytest.raises(InvalidClientError):
        issue(FakeSigner(), request(client_secret="wrong"))


def test_audience_without_grants_is_rejected_and_nothing_is_signed() -> None:
    signer = FakeSigner()

    with pytest.raises(InvalidTargetError):
        issue(signer, request(audience="metrics-analyst"))

    assert signer.claims == {}
