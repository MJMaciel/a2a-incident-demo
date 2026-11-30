import asyncio
from datetime import UTC, datetime

import pytest

from mcp_ops_tools.application.ports.outbound.audit_log import AuditEntry
from mcp_ops_tools.application.use_cases.operate_service import OperateService
from mcp_ops_tools.domain.entities.deploy import Deploy
from mcp_ops_tools.domain.entities.service_state import ServiceState
from mcp_ops_tools.domain.errors.exceptions import (
    InvalidActionError,
    ServiceNotFoundError,
)

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


class FakeServices:
    def __init__(self, *states: ServiceState) -> None:
        self.states = {state.name: state for state in states}
        self.saved: list[ServiceState] = []

    async def get_state(self, service: str) -> ServiceState:
        if service not in self.states:
            raise ServiceNotFoundError(service)
        return self.states[service]

    async def save(self, state: ServiceState) -> None:
        self.states[state.name] = state
        self.saved.append(state)


class FakeDeploys:
    def __init__(self, *deploys: Deploy) -> None:
        self.deploys = list(deploys)

    async def list_for(self, service: str, limit: int) -> list[Deploy]:
        return [d for d in reversed(self.deploys) if d.service == service][:limit]

    async def record(self, deploy: Deploy) -> None:
        self.deploys.append(deploy)


class FakeAudit:
    def __init__(self) -> None:
        self.entries: list[AuditEntry] = []

    async def record(self, entry: AuditEntry) -> None:
        self.entries.append(entry)


class FixedClock:
    def now(self) -> datetime:
        return NOW


def build() -> tuple[OperateService, FakeServices, FakeDeploys, FakeAudit]:
    services = FakeServices(ServiceState("payments-api", "v2.3.1", replicas=3, memory_mb=1900))
    deploys = FakeDeploys(
        Deploy("payments-api", "v2.3.0", datetime(2026, 11, 27, tzinfo=UTC)),
        Deploy("payments-api", "v2.3.1", datetime(2026, 11, 28, 11, 40, tzinfo=UTC)),
    )
    audit = FakeAudit()
    return (
        OperateService(services, deploys, audit, FixedClock()),
        services,
        deploys,
        audit,
    )


def test_rollback_changes_version_records_deploy_and_audits() -> None:
    operate, services, deploys, audit = build()

    outcome = asyncio.run(operate.rollback("payments-api", "v2.3.0", "OOM since v2.3.1"))

    assert outcome.changed
    assert services.states["payments-api"].version == "v2.3.0"
    assert deploys.deploys[-1] == Deploy("payments-api", "v2.3.0", NOW)
    assert audit.entries[-1].reason == "OOM since v2.3.1"


def test_repeated_action_is_audited_but_changes_nothing() -> None:
    operate, services, _, audit = build()

    asyncio.run(operate.scale("payments-api", 3, "already at 3"))

    assert services.saved == []
    assert audit.entries[-1].details["changed"] is False


def test_invalid_action_neither_saves_nor_audits() -> None:
    operate, services, _, audit = build()

    with pytest.raises(InvalidActionError):
        asyncio.run(operate.rollback("payments-api", "v0.0.1", "bad target"))

    assert services.saved == []
    assert audit.entries == []
