"""Un auth-server de mentira: una clave RSA y una función para firmar tokens."""

import time
from collections.abc import Callable
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from agent_common.auth.token_verifier import JwtTokenVerifier

ISSUER = "http://auth.test"
AUDIENCE = "logs-analyst"
SCOPE = "logs:analyze"

TokenFactory = Callable[..., str]


@pytest.fixture(scope="session")
def private_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def make_token(private_key: rsa.RSAPrivateKey) -> TokenFactory:
    def make(key: rsa.RSAPrivateKey | None = None, **overrides: Any) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": ISSUER,
            "sub": "commander-agent",
            "aud": AUDIENCE,
            "iat": now,
            "exp": now + 300,
            "scope": SCOPE,
        }
        claims.update(overrides)
        return jwt.encode(claims, key or private_key, algorithm="RS256")

    return make


@pytest.fixture
def verifier(private_key: rsa.RSAPrivateKey) -> JwtTokenVerifier:
    public_key = private_key.public_key()

    async def resolve(token: str) -> Any:
        return public_key

    return JwtTokenVerifier(resolve, issuer=ISSUER, audience=AUDIENCE, required_scope=SCOPE)
