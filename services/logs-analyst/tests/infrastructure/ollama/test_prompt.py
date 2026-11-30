from datetime import UTC, datetime

from logs_analyst.application.dto.context import InvestigationContext
from logs_analyst.application.dto.tools import ToolCall, ToolExchange, ToolResult
from logs_analyst.domain.value_objects.log_event import LogEvent
from logs_analyst.infrastructure.adapters.outbound.ollama.prompt import build_messages

LOG = LogEvent(
    id=42,
    ts=datetime(2026, 11, 28, 10, 0, tzinfo=UTC),
    service="payments-api",
    message="OOMKilled",
)
EXCHANGE = ToolExchange(
    call=ToolCall(name="search_logs", arguments={"service": "payments-api"}),
    result=ToolResult(content="3 OOM errors"),
)


def context(**overrides: object) -> InvestigationContext:
    values: dict[str, object] = {
        "log": LOG,
        "tools": (),
        "history": (),
        "remaining_steps": 6,
    }
    values.update(overrides)
    return InvestigationContext(**values)  # type: ignore[arg-type]


def test_action_catalog_comes_from_the_domain() -> None:
    system = build_messages(context())[0]["content"]

    assert "rollback_deploy (parameters: target_version)" in system
    assert "restart_service" in system


def test_history_is_replayed_as_assistant_and_user_turns() -> None:
    messages = build_messages(context(history=(EXCHANGE,)))

    assert [m["role"] for m in messages] == [
        "system",
        "user",
        "assistant",
        "user",
        "user",
    ]
    assert '"tool": "search_logs"' in messages[2]["content"]
    assert "3 OOM errors" in messages[3]["content"]


def test_feedback_is_shown_in_the_last_message() -> None:
    messages = build_messages(context(feedback="Your diagnosis was rejected: bad confidence"))

    assert "bad confidence" in messages[-1]["content"]


def test_no_steps_left_forces_a_diagnosis() -> None:
    messages = build_messages(context(remaining_steps=0))

    assert "must diagnose now" in messages[-1]["content"]
