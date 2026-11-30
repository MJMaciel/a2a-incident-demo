import logging

from logs_analyst.application.dto.context import InvestigationContext
from logs_analyst.application.dto.tools import (
    ToolCall,
    ToolExchange,
    ToolResult,
    ToolSpec,
)
from logs_analyst.application.ports.outbound.investigation_observer import (
    InvestigationObserver,
    NullObserver,
)
from logs_analyst.application.ports.outbound.reasoning_model import ReasoningModel
from logs_analyst.application.ports.outbound.tool_gateway import ToolGateway
from logs_analyst.domain.entities.investigation import (
    DEFAULT_MAX_STEPS,
    Investigation,
    InvestigationStep,
)
from logs_analyst.domain.errors.exceptions import DomainError
from logs_analyst.domain.value_objects.diagnosis import Diagnosis
from logs_analyst.domain.value_objects.log_event import LogEvent

# Mínimo privilegio: aunque el servidor ofrezca tools de acción, este agente
# solo ve y solo puede usar las de lectura.
READ_ONLY_TOOLS = frozenset({"search_logs", "get_log_context", "get_service_state", "list_deploys"})

# Un modelo local tiene poco contexto y el historial completo se reenvía en
# cada turno: 6 pasos x 1500 caracteres ya son unos 2500 tokens solo de
# resultados. Más grande, el prompt se vuelve lento en CPU o se recorta.
MAX_RESULT_CHARS = 1500
SUMMARY_CHARS = 200

# La aplicación loguea QUÉ decidió el loop; adónde y en qué formato van los
# logs lo decide main.py. Los ids de correlación los agrega el contexto.
logger = logging.getLogger(__name__)


class AnalyzeLog:
    """Caso de uso: investigar un log de error hasta llegar a un diagnóstico.

    Es el loop del agente: preguntar al modelo, ejecutar la tool que pide,
    devolverle el resultado, y repetir hasta que dé un diagnóstico válido.
    El loop siempre termina: cada tool consume un paso del presupuesto y cada
    diagnóstico inválido consume un intento de corrección.
    """

    def __init__(
        self,
        model: ReasoningModel,
        tools: ToolGateway,
        allowed_tools: frozenset[str] = READ_ONLY_TOOLS,
        max_steps: int = DEFAULT_MAX_STEPS,
        max_repairs: int = 1,
    ) -> None:
        self._model = model
        self._tools = tools
        self._allowed_tools = allowed_tools
        self._max_steps = max_steps
        self._max_repairs = max_repairs

    async def execute(
        self, log: LogEvent, observer: InvestigationObserver | None = None
    ) -> Diagnosis:
        observer = observer or NullObserver()
        investigation = Investigation(log, self._max_steps)
        tools = await self._available_tools()
        history: list[ToolExchange] = []
        feedback: str | None = None
        repairs_left = self._max_repairs

        while True:
            decision = await self._model.decide(
                InvestigationContext(
                    log=log,
                    tools=tools,
                    history=tuple(history),
                    remaining_steps=investigation.remaining_steps,
                    feedback=feedback,
                )
            )
            feedback = None

            if isinstance(decision, ToolCall):
                if investigation.remaining_steps == 0:
                    reason = "step budget exhausted before a conclusion"
                    logger.warning("investigation.gave_up", extra={"reason": reason})
                    return investigation.give_up(reason)
                result = await self._run_tool(decision, tools)
                step = InvestigationStep(
                    tool=decision.name,
                    arguments=decision.arguments,
                    summary=_summarize(result),
                )
                investigation.record_step(step)
                logger.info(
                    "investigation.step",
                    extra={
                        "tool": decision.name,
                        "arguments": dict(decision.arguments),
                        "is_error": result.is_error,
                        "remaining_steps": investigation.remaining_steps,
                    },
                )
                history.append(ToolExchange(call=decision, result=result))
                await observer.on_step(step)
                continue

            try:
                diagnosis = decision.to_domain(log.id)
            except DomainError as error:
                if repairs_left == 0:
                    reason = f"model produced an invalid diagnosis: {error.message}"
                    logger.warning("investigation.gave_up", extra={"reason": reason})
                    return investigation.give_up(reason)
                repairs_left -= 1
                logger.info(
                    "investigation.repair",
                    extra={"reason": error.message, "repairs_left": repairs_left},
                )
                feedback = (
                    f"Your diagnosis was rejected: {error.message}. Return a corrected diagnosis."
                )
                continue

            investigation.conclude(diagnosis)
            logger.info(
                "investigation.concluded",
                extra={
                    "actionable": diagnosis.is_actionable,
                    "confidence": diagnosis.confidence.value,
                    "steps": len(investigation.steps),
                },
            )
            return diagnosis

    async def _available_tools(self) -> tuple[ToolSpec, ...]:
        offered = await self._tools.list_tools()
        return tuple(tool for tool in offered if tool.name in self._allowed_tools)

    async def _run_tool(self, call: ToolCall, tools: tuple[ToolSpec, ...]) -> ToolResult:
        if call.name not in {tool.name for tool in tools}:
            logger.warning("investigation.tool_blocked", extra={"tool": call.name})
            return ToolResult(f"tool '{call.name}' is not available to this agent", is_error=True)
        result = await self._tools.call_tool(call)
        return ToolResult(content=result.content[:MAX_RESULT_CHARS], is_error=result.is_error)


def _summarize(result: ToolResult) -> str:
    prefix = "error: " if result.is_error else ""
    return f"{prefix}{result.content[:SUMMARY_CHARS]}"
