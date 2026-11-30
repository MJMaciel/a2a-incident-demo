import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from mcp_ops_tools.domain.entities.deploy import Deploy
from mcp_ops_tools.domain.errors.exceptions import LogNotFoundError
from mcp_ops_tools.infrastructure.adapters.outbound.persistence.sqlite_deploy_repository import (
    SqliteDeployRepository,
)
from mcp_ops_tools.infrastructure.adapters.outbound.persistence.sqlite_log_repository import (
    SqliteLogRepository,
)
from mcp_ops_tools.infrastructure.adapters.outbound.persistence.sqlite_service_repository import (
    SqliteServiceRepository,
)

T0 = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)


def test_around_returns_neighbors_of_the_same_service(
    db_path: Path, add_log: Callable[..., None]
) -> None:
    for minute in range(5):
        add_log(T0 + timedelta(minutes=minute), f"payments {minute}")
        add_log(T0 + timedelta(minutes=minute), f"orders {minute}", service="orders-api")
    # ids: payments = 1, 3, 5, 7, 9 ; orders = 2, 4, 6, 8, 10

    entries = asyncio.run(SqliteLogRepository(db_path).around(5, window=1))

    assert [entry.message for entry in entries] == [
        "payments 1",
        "payments 2",
        "payments 3",
    ]


def test_around_unknown_log_raises(db_path: Path) -> None:
    with pytest.raises(LogNotFoundError):
        asyncio.run(SqliteLogRepository(db_path).around(999, window=3))


def test_deploys_are_listed_newest_first(db_path: Path) -> None:
    repo = SqliteDeployRepository(db_path)
    asyncio.run(repo.record(Deploy("payments-api", "v2.3.0", T0)))
    asyncio.run(repo.record(Deploy("payments-api", "v2.3.1", T0 + timedelta(hours=1))))

    deploys = asyncio.run(repo.list_for("payments-api", 10))

    assert [deploy.version for deploy in deploys] == ["v2.3.1", "v2.3.0"]


def test_service_state_round_trip(db_path: Path, add_service: Callable[..., None]) -> None:
    add_service("payments-api", version="v2.3.1", flags=["b", "a"])
    repo = SqliteServiceRepository(db_path)

    state = asyncio.run(repo.get_state("payments-api"))
    asyncio.run(repo.save(state.scaled_to(5).with_flag("c", True)))

    saved = asyncio.run(repo.get_state("payments-api"))
    assert saved.replicas == 5
    assert saved.flags == frozenset({"a", "b", "c"})
