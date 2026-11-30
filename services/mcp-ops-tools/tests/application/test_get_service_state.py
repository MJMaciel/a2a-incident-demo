import asyncio

import pytest

from mcp_ops_tools.application.use_cases.get_service_state import GetServiceState
from mcp_ops_tools.domain.entities.service_state import ServiceState
from mcp_ops_tools.domain.errors.exceptions import ServiceNotFoundError


class FakeServiceRepository:
    """Implementa el puerto ServiceRepository con un diccionario en memoria."""

    def __init__(self, states: dict[str, ServiceState] | None = None) -> None:
        self.states = states or {}
        self.requested: list[str] = []

    async def get_state(self, service: str) -> ServiceState:
        self.requested.append(service)
        try:
            return self.states[service]
        except KeyError:
            raise ServiceNotFoundError(service) from None


PAYMENTS = ServiceState(
    name="payments-api",
    version="v2.3.1",
    replicas=3,
    memory_mb=512,
    flags=frozenset({"new-checkout"}),
)


def test_returns_state_of_existing_service() -> None:
    use_case = GetServiceState(FakeServiceRepository({"payments-api": PAYMENTS}))

    result = asyncio.run(use_case.execute("payments-api"))

    assert result == PAYMENTS


def test_propagates_not_found_for_unknown_service() -> None:
    use_case = GetServiceState(FakeServiceRepository())

    with pytest.raises(ServiceNotFoundError) as error:
        asyncio.run(use_case.execute("ghost-service"))

    assert error.value.service == "ghost-service"


def test_asks_repository_for_the_requested_service() -> None:
    repository = FakeServiceRepository({"payments-api": PAYMENTS})
    use_case = GetServiceState(repository)

    asyncio.run(use_case.execute("payments-api"))

    assert repository.requested == ["payments-api"]
