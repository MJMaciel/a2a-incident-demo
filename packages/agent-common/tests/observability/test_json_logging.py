import io
import json
import logging
from typing import Any

from agent_common.observability import log_context
from agent_common.observability.json_logging import JsonFormatter


def capture() -> tuple[logging.Logger, io.StringIO]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter("logs-analyst"))
    logger = logging.getLogger("test.json_logging")
    logger.handlers[:] = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger, stream


def lines(stream: io.StringIO) -> list[dict[str, Any]]:
    return [json.loads(line) for line in stream.getvalue().splitlines()]


def test_event_and_extra_fields_become_json_keys() -> None:
    logger, stream = capture()

    logger.info("tool.call", extra={"tool": "search_logs", "latency_ms": 41})

    [entry] = lines(stream)
    assert entry["event"] == "tool.call"
    assert entry["service"] == "logs-analyst"
    assert entry["level"] == "INFO"
    assert entry["tool"] == "search_logs"
    assert entry["latency_ms"] == 41


def test_bound_context_is_added_and_removed_after_the_block() -> None:
    logger, stream = capture()

    with log_context.bind(task_id="t-1", incident_id="inc-9"):
        logger.info("inside")
        with log_context.bind(log_id=42):
            logger.info("nested")
    logger.info("outside")

    inside, nested, outside = lines(stream)
    assert inside["incident_id"] == "inc-9"
    assert nested["task_id"] == "t-1" and nested["log_id"] == 42
    assert "task_id" not in outside


def test_none_values_are_not_bound() -> None:
    with log_context.bind(incident_id=None, task_id="t-1"):
        assert dict(log_context.current()) == {"task_id": "t-1"}


def test_exceptions_are_included() -> None:
    logger, stream = capture()

    try:
        raise ValueError("boom")
    except ValueError:
        logger.exception("task.crashed")

    [entry] = lines(stream)
    assert "ValueError: boom" in entry["exception"]
