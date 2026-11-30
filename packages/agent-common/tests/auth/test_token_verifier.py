import asyncio
import time
from collections.abc import Callable

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from agent_common.auth.token_verifier import (
    AuthenticationError,
    InsufficientScopeError,
    JwtTokenVerifier,
)

# El tipo de la fixture `make_token` (definida en conftest.py).
TokenFactory = Callable[..., str]


def test_valid_token_identifies_the_caller(
    verifier: JwtTokenVerifier, make_token: TokenFactory
) -> None:
    caller = asyncio.run(verifier.verify(make_token()))

    assert caller.client_id == "commander-agent"
    assert "logs:analyze" in caller.scopes


def test_token_for_another_agent_is_rejected(
    verifier: JwtTokenVerifier, make_token: TokenFactory
) -> None:
    with pytest.raises(AuthenticationError):
        asyncio.run(verifier.verify(make_token(aud="metrics-analyst")))


def test_token_from_another_issuer_is_rejected(
    verifier: JwtTokenVerifier, make_token: TokenFactory
) -> None:
    with pytest.raises(AuthenticationError):
        asyncio.run(verifier.verify(make_token(iss="http://evil.test")))


def test_expired_token_is_rejected(verifier: JwtTokenVerifier, make_token: TokenFactory) -> None:
    past = int(time.time()) - 3600
    with pytest.raises(AuthenticationError):
        asyncio.run(verifier.verify(make_token(iat=past - 300, exp=past)))


def test_token_signed_with_another_key_is_rejected(
    verifier: JwtTokenVerifier, make_token: TokenFactory
) -> None:
    attacker_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(AuthenticationError):
        asyncio.run(verifier.verify(make_token(key=attacker_key)))


def test_token_without_the_scope_is_forbidden(
    verifier: JwtTokenVerifier, make_token: TokenFactory
) -> None:
    with pytest.raises(InsufficientScopeError):
        asyncio.run(verifier.verify(make_token(scope="metrics:analyze")))


def test_garbage_is_rejected(verifier: JwtTokenVerifier) -> None:
    with pytest.raises(AuthenticationError):
        asyncio.run(verifier.verify("not-a-jwt"))
