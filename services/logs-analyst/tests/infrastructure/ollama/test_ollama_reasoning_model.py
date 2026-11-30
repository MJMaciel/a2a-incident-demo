"""Tests del adaptador Ollama sin Ollama.

`httpx.MockTransport` responde en lugar del servidor: se prueba el pedido
que se arma y cómo se interpreta la respuesta, de forma determinista.
"""

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from logs_analyst.application.dto.context import InvestigationContext, ModelDecision
from logs_analyst.application.dto.drafts import DiagnosisDraft
from logs_analyst.application.dto.tools import ToolCall, ToolSpec
from logs_analyst.application.errors import ModelUnavailableError
from logs_analyst.domain.value_objects.log_event import LogEvent
from logs_analyst.infrastructure.adapters.outbound.ollama.decision_schema import (
    DECISION_SCHEMA,
)
from logs_analyst.infrastructure.adapters.outbound.ollama.ollama_reasoning_model import (
    OllamaReasoningModel,
)

CONTEXT = InvestigationContext(
    log=LogEvent(
        id=42,
        ts=datetime(2026, 11, 28, 10, 0, tzinfo=UTC),
        service="payments-api",
        message="OOMKilled: container exceeded memory limit",
    ),
    tools=(ToolSpec(name="search_logs", description="Search logs"),),
    history=(),
    remaining_steps=6,
)
TOOL_CALL = json.dumps(
    {
        "action": "call_tool",
        "tool": "search_logs",
        "arguments": {"service": "payments-api"},
    }
)

Handler = Callable[[httpx.Request], httpx.Response]


def replying(*contents: str) -> tuple[Handler, list[dict[str, Any]]]:
    """Un falso Ollama que contesta los `contents` en orden y guarda cada pedido."""
    pending = list(contents)
    requests: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        message = {"role": "assistant", "content": pending.pop(0)}
        return httpx.Response(200, json={"message": message, "done": True})

    return handler, requests


def decide(handler: Handler, max_attempts: int = 2) -> ModelDecision:
    async def run() -> ModelDecision:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport, base_url="http://ollama.test") as http:
            model = OllamaReasoningModel(http, model="llama3.1", max_attempts=max_attempts)
            return await model.decide(CONTEXT)

    return asyncio.run(run())


def test_parses_a_tool_call() -> None:
    handler, _ = replying(TOOL_CALL)

    decision = decide(handler)

    assert decision == ToolCall(name="search_logs", arguments={"service": "payments-api"})


def test_parses_a_diagnosis_and_normalizes_parameters() -> None:
    reply = {
        "action": "diagnose",
        "diagnosis": {
            "root_cause": "traffic spike",
            "confidence": 0.8,
            "evidence": [{"source": "search_logs", "finding": "5x requests"}],
            "suggested_action": {
                "kind": "scale_service",
                "service": "payments-api",
                "rationale": "not enough replicas",
                "parameters": {"replicas": 3},
            },
        },
    }
    handler, _ = replying(json.dumps(reply))

    decision = decide(handler)

    assert isinstance(decision, DiagnosisDraft)
    assert decision.suggested_action is not None
    assert decision.suggested_action.parameters == {"replicas": "3"}


def test_sends_the_schema_and_the_conversation() -> None:
    handler, requests = replying(TOOL_CALL)

    decide(handler)

    sent = requests[0]
    assert sent["model"] == "llama3.1"
    assert sent["stream"] is False
    assert sent["format"] == DECISION_SCHEMA
    assert sent["messages"][0]["role"] == "system"
    assert "search_logs" in sent["messages"][0]["content"]
    assert "OOMKilled" in sent["messages"][1]["content"]


def test_rule_violations_pass_through_to_the_application() -> None:
    """La forma es del adaptador; las reglas son del dominio."""
    reply = {"action": "diagnose", "diagnosis": {"root_cause": "x", "confidence": 1.5}}
    handler, _ = replying(json.dumps(reply))

    decision = decide(handler)

    assert isinstance(decision, DiagnosisDraft)
    assert decision.confidence == 1.5


def test_retries_when_the_shape_is_wrong() -> None:
    handler, requests = replying('{"action": "call_tool"}', TOOL_CALL)

    decision = decide(handler)

    assert isinstance(decision, ToolCall)
    assert len(requests) == 2
    assert "not valid" in requests[1]["messages"][-1]["content"]


def test_gives_up_after_all_attempts() -> None:
    handler, _ = replying("not json", "still not json")

    with pytest.raises(ModelUnavailableError):
        decide(handler)


def test_http_error_means_model_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model 'llama3.1' not found"})

    with pytest.raises(ModelUnavailableError):
        decide(handler)


def test_connection_error_means_model_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(ModelUnavailableError):
        decide(handler)
