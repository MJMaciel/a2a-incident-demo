import asyncio
from collections.abc import Callable
from pathlib import Path

import pytest

from mcp_ops_tools.domain.entities.service_state import ServiceState
from mcp_ops_tools.domain.errors.exceptions import ServiceNotFoundError
from mcp_ops_tools.infrastructure.adapters.outbound.persistence.sqlite_service_repository import (
    SqliteServiceRepository,
)


def get_state(db_path: Path, service: str) -> ServiceState:
    return asyncio.run(SqliteServiceRepository(db_path).get_state(service))


def test_returns_state_with_flags(db_path: Path, add_service: Callable[..., None]) -> None:
    add_service(
        "payments-api",
        version="v2.3.1",
        replicas=3,
        memory_mb=512,
        flags=["new-checkout"],
    )

    state = get_state(db_path, "payments-api")

    assert state == ServiceState(
        name="payments-api",
        version="v2.3.1",
        replicas=3,
        memory_mb=512,
        flags=frozenset({"new-checkout"}),
    )


def test_raises_not_found_for_unknown_service(db_path: Path) -> None:
    with pytest.raises(ServiceNotFoundError) as error:
        get_state(db_path, "ghost-service")

    assert error.value.service == "ghost-service"
