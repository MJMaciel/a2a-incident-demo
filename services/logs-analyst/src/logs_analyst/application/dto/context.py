from dataclasses import dataclass

from logs_analyst.application.dto.drafts import DiagnosisDraft
from logs_analyst.application.dto.tools import ToolCall, ToolExchange, ToolSpec
from logs_analyst.domain.value_objects.log_event import LogEvent

# Lo único que el modelo puede responder en cada turno:
# usar una tool, o dar su diagnóstico.
ModelDecision = ToolCall | DiagnosisDraft


@dataclass(frozen=True)
class InvestigationContext:
    """Todo lo que el modelo necesita para decidir el próximo paso.

    La aplicación no arma prompts: entrega este contexto y el adaptador del
    LLM decide cómo convertirlo en mensajes para su proveedor.
    """

    log: LogEvent
    tools: tuple[ToolSpec, ...]
    history: tuple[ToolExchange, ...]
    remaining_steps: int
    feedback: str | None = None
