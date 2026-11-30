"""Composition root del auth server: arma las piezas y arranca HTTP."""

import os

import uvicorn

from auth_server.application.use_cases.issue_token import IssueToken
from auth_server.infrastructure.adapters.inbound.http_app import create_app
from auth_server.infrastructure.adapters.outbound.json_client_repository import (
    JsonClientRepository,
)
from auth_server.infrastructure.adapters.outbound.rsa_signing_key import RsaSigningKey
from auth_server.infrastructure.adapters.outbound.system_clock import SystemClock


def main() -> None:
    issuer = os.environ.get("AUTH_ISSUER", "http://127.0.0.1:9000")
    clients_file = os.environ.get("AUTH_CLIENTS_FILE", "clients.json")
    host = os.environ.get("AUTH_HOST", "127.0.0.1")
    port = int(os.environ.get("AUTH_PORT", "9000"))

    # Clave nueva en cada arranque: los tokens anteriores dejan de validar,
    # lo cual es aceptable con un TTL de 5 minutos.
    signing_key = RsaSigningKey.generate()
    issue_token = IssueToken(
        clients=JsonClientRepository.from_file(clients_file),
        signer=signing_key,
        clock=SystemClock(),
        issuer=issuer,
    )
    app = create_app(issue_token, signing_key, issuer)
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
