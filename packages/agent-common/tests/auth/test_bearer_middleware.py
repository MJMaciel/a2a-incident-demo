"""El middleware alrededor de una app Starlette mínima, con TestClient."""

from collections.abc import Callable

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from agent_common.auth.bearer_middleware import (
    AGENT_CARD_PATH,
    BearerAuthMiddleware,
)
from agent_common.auth.token_verifier import JwtTokenVerifier

# El tipo de la fixture `make_token` (definida en conftest.py).
TokenFactory = Callable[..., str]


async def whoami(request: Request) -> JSONResponse:
    return JSONResponse({"caller": request.state.caller.client_id})


async def agent_card(request: Request) -> JSONResponse:
    return JSONResponse({"name": "logs-analyst"})


def client(verifier: JwtTokenVerifier) -> TestClient:
    app = Starlette(
        routes=[
            Route("/", whoami, methods=["POST"]),
            Route(AGENT_CARD_PATH, agent_card),
        ]
    )
    return TestClient(BearerAuthMiddleware(app, verifier, realm="logs-analyst"))


def test_agent_card_is_public(verifier: JwtTokenVerifier) -> None:
    response = client(verifier).get(AGENT_CARD_PATH)

    assert response.status_code == 200


def test_missing_token_is_401_with_challenge(verifier: JwtTokenVerifier) -> None:
    response = client(verifier).post("/")

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"].startswith("Bearer")


def test_invalid_token_is_401(verifier: JwtTokenVerifier) -> None:
    response = client(verifier).post("/", headers={"Authorization": "Bearer nope"})

    assert response.status_code == 401
    assert response.json()["error"] == "invalid_token"


def test_missing_scope_is_403(verifier: JwtTokenVerifier, make_token: TokenFactory) -> None:
    token = make_token(scope="metrics:analyze")

    response = client(verifier).post("/", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 403
    assert 'scope="logs:analyze"' in response.headers["WWW-Authenticate"]


def test_valid_token_reaches_the_app_with_the_caller(
    verifier: JwtTokenVerifier, make_token: TokenFactory
) -> None:
    response = client(verifier).post("/", headers={"Authorization": f"Bearer {make_token()}"})

    assert response.status_code == 200
    assert response.json() == {"caller": "commander-agent"}
