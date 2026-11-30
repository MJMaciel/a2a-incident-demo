import pytest

from mcp_ops_tools.domain.entities.service_state import BASELINE_MEMORY_MB, ServiceState
from mcp_ops_tools.domain.errors.exceptions import InvalidActionError

STATE = ServiceState(name="payments-api", version="v2.3.1", replicas=3, memory_mb=1900)


def test_restart_frees_memory() -> None:
    assert STATE.restarted().memory_mb == BASELINE_MEMORY_MB


def test_scale_outside_range_is_rejected() -> None:
    with pytest.raises(InvalidActionError):
        STATE.scaled_to(0)
    with pytest.raises(InvalidActionError):
        STATE.scaled_to(11)


def test_flags_can_be_enabled_and_disabled() -> None:
    enabled = STATE.with_flag("new-checkout", True)

    assert "new-checkout" in enabled.flags
    assert "new-checkout" not in enabled.with_flag("new-checkout", False).flags


def test_rollback_only_to_a_deployed_version() -> None:
    rolled = STATE.rolled_back_to("v2.3.0", ["v2.3.1", "v2.3.0"])

    assert rolled.version == "v2.3.0"
    assert rolled.memory_mb == BASELINE_MEMORY_MB
    with pytest.raises(InvalidActionError):
        STATE.rolled_back_to("v9.9.9", ["v2.3.1", "v2.3.0"])


def test_rollback_to_the_current_version_is_a_no_op() -> None:
    assert STATE.rolled_back_to("v2.3.1", ["v2.3.1"]) == STATE
