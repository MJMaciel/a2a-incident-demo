from typing import Protocol

from logs_analyst.application.dto.context import InvestigationContext, ModelDecision


class ReasoningModel(Protocol):
    """Puerto hacia el LLM: dado el contexto, decide el próximo paso.

    Contrato que debe cumplir toda implementación (Ollama, Claude, un guion de test):
    - Devuelve un `ToolCall` o un `DiagnosisDraft`, nunca texto libre.
    - Convertir la respuesta del proveedor en uno de esos dos tipos es su
      trabajo, incluidos los reintentos si el modelo responde algo imparseable.
    - Lanza `ModelUnavailableError` si no logra una respuesta utilizable.
    """

    async def decide(self, context: InvestigationContext) -> ModelDecision: ...
