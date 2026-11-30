"""Tests de punta a punta del auth server, con clave RSA real y sin red.

Verifican el token igual que lo hará un agente: bajando el JWKS y
validando firma, emisor, audiencia y vencimiento con PyJWT.
"""

import jwt
import pytest
from fastapi.testclient import TestClient

from auth_server.application.use_cases.issue_token import IssueToken
from auth_server.domain.clients import ClientRegistration, hash_secret
from auth_server.infrastructure.adapters.inbound.http_app import create_app
from auth_server.infrastructure.adapters.outbound.json_client_repository import (
    JsonClientRepository,
)
from auth_server.infrastructure.adapters.outbound.rsa_signing_key import RsaSigningKey
from auth_server.infrastructure.adapters.outbound.system_clock import SystemClock

ISSUER = "http://auth-server:9000"
COMMANDER = ClientRegistration(
    client_id="commander-agent",
    secret_hash=hash_secret("s3cret"),
    grants={
        "log-analyst": frozenset({"logs:analyze"}),
        "metrics-analyst": frozenset({"metrics:analyze"}),
    },
)


@pytest.fixture
def client() -> TestClient:
    signing_key = RsaSigningKey.generate()
    issue_token = IssueToken(JsonClientRepository([COMMANDER]), signing_key, SystemClock(), ISSUER)
    return TestClient(create_app(issue_token, signing_key, ISSUER))


def token_form(**overrides: str) -> dict[str, str]:
    form = {
        "grant_type": "client_credentials",
        "client_id": "commander-agent",
        "client_secret": "s3cret",
        "audience": "log-analyst",
        "scope": "logs:analyze",
    }
    form.update(overrides)
    return form


def test_token_verifies_against_published_jwks(client: TestClient) -> None:
    response = client.post("/token", data=token_form())
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    access_token = response.json()["access_token"]

    jwks = client.get("/.well-known/jwks.json").json()
    public_key = jwt.PyJWK(jwks["keys"][0]).key
    claims = jwt.decode(
        access_token,
        public_key,
        algorithms=["RS256"],
        audience="log-analyst",
        issuer=ISSUER,
    )

    assert claims["sub"] == "commander-agent"
    assert claims["scope"] == "logs:analyze"
    assert jwt.get_unverified_header(access_token)["kid"] == jwks["keys"][0]["kid"]


def test_token_for_one_analyst_is_rejected_by_the_other(client: TestClient) -> None:
    access_token = client.post("/token", data=token_form()).json()["access_token"]
    public_key = jwt.PyJWK(client.get("/.well-known/jwks.json").json()["keys"][0]).key

    with pytest.raises(jwt.InvalidAudienceError):
        jwt.decode(access_token, public_key, algorithms=["RS256"], audience="metrics-analyst")


def test_bad_secret_returns_oauth_invalid_client(client: TestClient) -> None:
    response = client.post("/token", data=token_form(client_secret="wrong"))

    assert response.status_code == 401
    assert response.json() == {"error": "invalid_client"}


def test_scope_of_another_audience_returns_invalid_scope(client: TestClient) -> None:
    response = client.post("/token", data=token_form(scope="metrics:analyze"))

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_scope"


def test_unsupported_grant_type(client: TestClient) -> None:
    response = client.post("/token", data=token_form(grant_type="password"))

    assert response.status_code == 400
    assert response.json()["error"] == "unsupported_grant_type"


def test_metadata_points_to_token_endpoint_and_jwks(client: TestClient) -> None:
    metadata = client.get("/.well-known/oauth-authorization-server").json()

    assert metadata["token_endpoint"] == f"{ISSUER}/token"
    assert metadata["jwks_uri"] == f"{ISSUER}/.well-known/jwks.json"
