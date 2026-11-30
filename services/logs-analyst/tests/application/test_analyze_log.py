"""Tests del loop del agente sin LLM ni MCP.

`ScriptedModel` reemplaza al LLM con respuestas fijas, en orden. Así se
prueba cada camino del loop de forma determinista, algo imposible con un
modelo real.
"""

import asyncio
from datetime import UTC, datetime

import pytest

from logs_analyst.application.dto.context import InvestigationContext, ModelDecision
from logs_analyst.application.dto.drafts import (
    ActionDraft,
    DiagnosisDraft,
    EvidenceDraft,
)
from logs_analyst.application.dto.tools import ToolCall, ToolResult, ToolSpec
from logs_analyst.application.errors import ToolGatewayUnavailableError
from logs_analyst.application.use_cases.analyze_log import AnalyzeLog
from logs_analyst.domain.entities.investigation import InvestigationStep
from logs_analyst.domain.value_objects.action_kind import ActionKind
from logs_analyst.domain.value_objects.diagnosis import Diagnosis
from logs_analyst.domain.value_objects.log_event import LogEvent

LOG = LogEvent(
    id=42,
    ts=datetime(2026, 11, 28, 10, 0, tzinfo=UTC),
    service="payments-api",
    message="OOMKilled: container exceeded memory limit",
)
SEARCH = ToolCall(name="search_logs", arguments={"service": "payments-api"})
VALID_DRAFT = DiagnosisDraft(
    root_cause="memory leak introduced by v2.3.1",
    confidence=0.85,
    evidence=(EvidenceDraft(source="search_logs", finding="OOM errors since v2.3.1"),),
    suggested_action=ActionDraft(
        kind="rollback_deploy",
        service="payments-api",
        rationale="errors started right after the deploy",
        parameters={"target_version": "v2.3.0"},
    ),
)
ROLLBACK_WITHOUT_VERSION = DiagnosisDraft(
    root_cause="memory leak introduced by v2.3.1",
    confidence=0.85,
    evidence=VALID_DRAFT.evidence,
    suggested_action=ActionDraft(
        kind="rollback_deploy",
        service="payments-api",
        rationale="errors started right after the deploy",
    ),
)


class ScriptedModel:
    """Devuelve las decisiones del guion en orden y guarda cada contexto recibido."""

    def __init__(self, *decisions: ModelDecision) -> None:
        self._decisions = list(decisions)
        self.contexts: list[InvestigationContext] = []

    async def decide(self, context: InvestigationContext) -> ModelDecision:
        self.contexts.append(context)
        return self._decisions.pop(0)


class FakeToolGateway:
    def __init__(self, tool_names: tuple[str, ...] = ("search_logs", "restart_service")) -> None:
        self._specs = [ToolSpec(name=name, description=name) for name in tool_names]
        self.calls: list[ToolCall] = []

    async def list_tools(self) -> list[ToolSpec]:
        return self._specs

    async def call_tool(self, call: ToolCall) -> ToolResult:
        self.calls.append(call)
        return ToolResult(content=f"3 OOM errors in {call.arguments.get('service')}")


class UnavailableToolGateway:
    async def list_tools(self) -> list[ToolSpec]:
        raise ToolGatewayUnavailableError()

    async def call_tool(self, call: ToolCall) -> ToolResult:
        raise ToolGatewayUnavailableError()


class RecordingObserver:
    def __init__(self) -> None:
        self.steps: list[InvestigationStep] = []

    async def on_step(self, step: InvestigationStep) -> None:
        self.steps.append(step)


def analyze(
    model: ScriptedModel,
    tools: FakeToolGateway | None = None,
    observer: RecordingObserver | None = None,
    max_steps: int = 6,
) -> Diagnosis:
    use_case = AnalyzeLog(model, tools or FakeToolGateway(), max_steps=max_steps)
    return asyncio.run(use_case.execute(LOG, observer))


def test_investigates_with_a_tool_and_concludes() -> None:
    tools = FakeToolGateway()
    observer = RecordingObserver()

    diagnosis = analyze(ScriptedModel(SEARCH, VALID_DRAFT), tools, observer)

    assert diagnosis.log_id == LOG.id
    assert diagnosis.suggested_action is not None
    assert diagnosis.suggested_action.kind is ActionKind.ROLLBACK_DEPLOY
    assert tools.calls == [SEARCH]
    assert [step.tool for step in observer.steps] == ["search_logs"]


def test_model_sees_the_tool_result_in_its_history() -> None:
    model = ScriptedModel(SEARCH, VALID_DRAFT)

    analyze(model)

    second_turn = model.contexts[1]
    assert second_turn.history[0].result.content == "3 OOM errors in payments-api"


def test_only_allowed_tools_are_offered_to_the_model() -> None:
    model = ScriptedModel(VALID_DRAFT)

    analyze(model)

    assert [tool.name for tool in model.contexts[0].tools] == ["search_logs"]


def test_disallowed_tool_is_never_executed() -> None:
    tools = FakeToolGateway()
    model = ScriptedModel(ToolCall(name="restart_service"), VALID_DRAFT)

    analyze(model, tools)

    assert tools.calls == []
    assert model.contexts[1].history[0].result.is_error


def test_gives_up_when_the_step_budget_runs_out() -> None:
    model = ScriptedModel(SEARCH, SEARCH, SEARCH)

    diagnosis = analyze(model, max_steps=2)

    assert not diagnosis.is_actionable
    assert "budget" in diagnosis.root_cause


def test_invalid_diagnosis_gets_one_chance_to_be_fixed() -> None:
    model = ScriptedModel(ROLLBACK_WITHOUT_VERSION, VALID_DRAFT)

    diagnosis = analyze(model)

    assert diagnosis.is_actionable
    feedback = model.contexts[1].feedback
    assert feedback is not None
    assert "target_version" in feedback


def test_gives_up_when_the_diagnosis_stays_invalid() -> None:
    model = ScriptedModel(ROLLBACK_WITHOUT_VERSION, ROLLBACK_WITHOUT_VERSION)

    diagnosis = analyze(model)

    assert not diagnosis.is_actionable
    assert "invalid diagnosis" in diagnosis.root_cause


def test_unknown_action_kind_is_treated_as_invalid() -> None:
    made_up = DiagnosisDraft(
        root_cause="disk full",
        confidence=0.9,
        evidence=VALID_DRAFT.evidence,
        suggested_action=ActionDraft(kind="format_disk", service="payments-api", rationale="x"),
    )
    model = ScriptedModel(made_up, VALID_DRAFT)

    analyze(model)

    feedback = model.contexts[1].feedback
    assert feedback is not None
    assert "format_disk" in feedback


def test_tool_server_outage_propagates() -> None:
    use_case = AnalyzeLog(ScriptedModel(VALID_DRAFT), UnavailableToolGateway())

    with pytest.raises(ToolGatewayUnavailableError):
        asyncio.run(use_case.execute(LOG))
