"""Composition root del commander.

El commander no es servidor: no tiene Agent Card ni puerto HTTP. Es un
proceso que mira la base, y habla con los agentes como cliente A2A.
"""

import asyncio
import contextlib
import os

import httpx

from agent_common.observability.json_logging import configure_logging
from commander.application.handle_incident import HandleIncident, WorkflowSettings
from commander.infrastructure.a2a.agents import A2AAnalyst, A2ARemediator
from commander.infrastructure.a2a.directory import AgentDirectory
from commander.infrastructure.a2a.peer_client import PeerClient
from commander.infrastructure.a2a.tokens import OAuthTokenProvider
from commander.infrastructure.sqlite import (
    SqliteIncidentStore,
    SqliteLogQueue,
    SqliteRecoveryCheck,
    SystemClock,
    init_incidents,
)
from commander.infrastructure.watcher import Watcher, WatcherSettings


def main() -> None:
    configure_logging("commander", os.environ.get("LOG_LEVEL", "INFO"))
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_run())


async def _run() -> None:
    db_path = os.environ.get("OPS_DB_PATH", "ops.db")
    auth_issuer = os.environ.get("AUTH_ISSUER", "http://127.0.0.1:9000")
    client_id = os.environ.get("COMMANDER_CLIENT_ID", "commander-agent")
    client_secret = os.environ.get("COMMANDER_CLIENT_SECRET")
    if not client_secret:
        raise SystemExit(
            "COMMANDER_CLIENT_SECRET is not set (the secret printed by auth-hash-secret)"
        )
    agent_urls = os.environ.get(
        "COMMANDER_AGENT_URLS", "http://127.0.0.1:8101,http://127.0.0.1:8102"
    ).split(",")

    diagnosis_timeout = float(os.environ.get("COMMANDER_DIAGNOSIS_TIMEOUT_S", "900"))
    cooldown = float(os.environ.get("COMMANDER_INCIDENT_COOLDOWN_S", "120"))

    await init_incidents(db_path)

    async with httpx.AsyncClient(timeout=10.0) as http:
        tokens = OAuthTokenProvider(http, f"{auth_issuer}/token", client_id, client_secret)
        directory = AgentDirectory(http, [url.strip() for url in agent_urls if url.strip()])
        # El límite real lo pone el timeout del workflow; el de HTTP no debe cortar antes.
        peers = PeerClient(tokens, timeout_s=diagnosis_timeout)
        store = SqliteIncidentStore(db_path, cooldown_s=cooldown)

        handle_incident = HandleIncident(
            analyst=A2AAnalyst(directory, peers),
            remediator=A2ARemediator(directory, peers),
            recovery=SqliteRecoveryCheck(db_path),
            store=store,
            clock=SystemClock(),
            settings=WorkflowSettings(
                diagnosis_timeout_s=diagnosis_timeout,
                verification_wait_s=float(os.environ.get("COMMANDER_VERIFY_WAIT_S", "20")),
            ),
        )
        watcher = Watcher(
            SqliteLogQueue(db_path),
            store,
            handle_incident,
            WatcherSettings(
                max_concurrent_incidents=int(os.environ.get("COMMANDER_MAX_CONCURRENT", "1")),
            ),
        )
        try:
            await watcher.run()
        finally:
            await peers.aclose()


if __name__ == "__main__":
    main()
