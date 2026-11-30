import dataclasses

import pytest

from mcp_ops_tools.domain.entities.service_state import ServiceState
from mcp_ops_tools.domain.errors.exceptions import InvalidServiceStateError


def make_state(**overrides: object) -> ServiceState:
    values: dict[str, object] = {
        "name": "payments-api",
        "version": "v2.3.1",
        "replicas": 3,
        "memory_mb": 512,
    }
    values.update(overrides)
    return ServiceState(**values)  # type: ignore[arg-type]


def test_valid_state_is_created() -> None:
    state = make_state()

    assert state.flags == frozenset()


@pytest.mark.parametrize("field", ["replicas", "memory_mb"])
def test_negative_values_are_rejected(field: str) -> None:
    with pytest.raises(InvalidServiceStateError):
        make_state(**{field: -1})


def test_state_is_immutable() -> None:
    state = make_state()

    with pytest.raises(dataclasses.FrozenInstanceError):
        state.replicas = 5  # type: ignore[misc]
