"""La app completa: Agent Card pública, protocolo detrás del token."""

from typing import Any

from starlette.testclient import TestClient

from agent_common.auth.bearer_middleware import AGENT_CARD_PATH
from agent_common.auth.token_verifier import JwtTokenVerifier
from logs_analyst.domain.value_objects.diagnosis import Diagnosis
from logs_analyst.domain.value_objects.log_event import LogEvent
from logs_analyst.infrastructure.adapters.inbound.a2a.agent_card import (
    SECURITY_SCHEME,
    build_agent_card,
)
from logs_analyst.infrastructure.adapters.inbound.a2a.app import build_app
from logs_analyst.infrastructure.adapters.inbound.a2a.executor import (
    LogsAnalystExecutor,
)

ISSUER = "http://auth.test"
SCOPE = "logs:analyze"
CARD = build_agent_card("http://logs-analyst.test/", ISSUER, SCOPE)


class NeverCalledAnalyzer:
    async def execute(self, log: LogEvent, observer: Any = None) -> Diagnosis:
        raise AssertionError("the analyzer must not run without a valid token")


async def no_key(token: str) -> Any:
    raise AssertionError("no token should reach verification in these tests")


def client() -> TestClient:
    verifier = JwtTokenVerifier(no_key, issuer=ISSUER, audience=CARD.name, required_scope=SCOPE)
    app = build_app(LogsAnalystExecutor(NeverCalledAnalyzer()), CARD, verifier)
    return TestClient(app)


def test_card_declares_the_oauth_requirement() -> None:
    scheme = CARD.security_schemes[SECURITY_SCHEME].oauth2_security_scheme
    assert scheme.flows.client_credentials.token_url == f"{ISSUER}/token"
    assert SCOPE in scheme.flows.client_credentials.scopes
    assert list(CARD.security_requirements[0].schemes[SECURITY_SCHEME].list) == [SCOPE]
    assert CARD.skills[0].id == "analyze_log"


def test_agent_card_is_served_without_a_token() -> None:
    response = client().get(AGENT_CARD_PATH)

    assert response.status_code == 200
    assert response.json()["name"] == "logs-analyst"


def test_rpc_endpoint_requires_a_token() -> None:
    response = client().post("/", json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage"})

    assert response.status_code == 401
