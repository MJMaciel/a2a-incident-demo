"""La Agent Card: cómo se presenta este agente ante los demás.

Se publica en `/.well-known/agent-card.json` sin autenticación. El commander
la lee para saber:
- dónde mandar las tareas (`supported_interfaces`) y con qué protocolo,
- qué sabe hacer (`skills`) y en qué formato espera los datos,
- si puede seguir el progreso en streaming (`capabilities`),
- y qué token tiene que conseguir antes de llamar (`security_schemes`):
  OAuth2 client credentials contra el auth-server, con el scope `logs:analyze`.
"""

import json

from a2a.types.a2a_pb2 import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentSkill,
    ClientCredentialsOAuthFlow,
    OAuth2SecurityScheme,
    OAuthFlows,
    SecurityRequirement,
    SecurityScheme,
    StringList,
)
from a2a.utils.constants import PROTOCOL_VERSION_CURRENT, TransportProtocol

AGENT_NAME = "logs-analyst"
SECURITY_SCHEME = "incident-copilot-auth"
JSON = "application/json"

EXAMPLE_INPUT = {
    "id": 42,
    "ts": "2026-11-28T10:00:00Z",
    "service": "payments-api",
    "message": "OOMKilled: container exceeded memory limit",
}


def build_agent_card(
    public_url: str, auth_issuer: str, required_scope: str, version: str = "0.1.0"
) -> AgentCard:
    return AgentCard(
        # El nombre también es el `aud` que el commander pide al auth-server.
        name=AGENT_NAME,
        description=(
            "Investigates an error log with read-only ops tools and returns a "
            "diagnosis: root cause, confidence, evidence and an optional "
            "suggested remediation action."
        ),
        version=version,
        supported_interfaces=[
            AgentInterface(
                url=public_url,
                protocol_binding=TransportProtocol.JSONRPC.value,
                protocol_version=PROTOCOL_VERSION_CURRENT,
            )
        ],
        capabilities=AgentCapabilities(streaming=True, push_notifications=False),
        default_input_modes=[JSON],
        default_output_modes=[JSON, "text/plain"],
        skills=[
            AgentSkill(
                id="analyze_log",
                name="Analyze error log",
                description=(
                    "Send one data part with the log event (id, ts with timezone, "
                    "service, message). The diagnosis comes back as a data "
                    "artifact named 'diagnosis'."
                ),
                tags=["logs", "diagnosis", "sre"],
                examples=[json.dumps(EXAMPLE_INPUT)],
                input_modes=[JSON],
                output_modes=[JSON],
            )
        ],
        security_schemes={
            SECURITY_SCHEME: SecurityScheme(
                oauth2_security_scheme=OAuth2SecurityScheme(
                    description="Access token from the incident-copilot auth-server.",
                    flows=OAuthFlows(
                        client_credentials=ClientCredentialsOAuthFlow(
                            token_url=f"{auth_issuer}/token",
                            scopes={required_scope: "Analyze error logs"},
                        )
                    ),
                    oauth2_metadata_url=f"{auth_issuer}/.well-known/oauth-authorization-server",
                )
            )
        },
        security_requirements=[
            SecurityRequirement(schemes={SECURITY_SCHEME: StringList(list=[required_scope])})
        ],
    )
