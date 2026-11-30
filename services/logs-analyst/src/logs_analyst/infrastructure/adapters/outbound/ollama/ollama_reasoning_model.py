"""Adaptador Ollama: implementa el puerto `ReasoningModel` con su API REST.

Flujo de cada `decide`:
1. `build_messages` arma la conversación desde el contexto.
2. POST /api/chat con `format` = JSON Schema de la decisión (structured outputs).
3. `DecisionOut` parsea la respuesta y la convierte en ToolCall o DiagnosisDraft.
4. Si la respuesta no tiene la forma pedida, reintenta mostrándole el error.

Errores, según el contrato del puerto:
- Ollama caído, timeout, modelo no descargado -> `ModelUnavailableError`.
- Respuesta imparseable después de todos los intentos -> `ModelUnavailableError`.
"""

import asyncio
import logging
import time
from typing import Any

import httpx
from pydantic import ValidationError

from logs_analyst.application.dto.context import InvestigationContext, ModelDecision
from logs_analyst.application.errors import ModelUnavailableError
from logs_analyst.infrastructure.adapters.outbound.ollama.decision_schema import (
    DECISION_SCHEMA,
    DecisionOut,
)
from logs_analyst.infrastructure.adapters.outbound.ollama.prompt import (
    Message,
    build_messages,
)

# El error de Pydantic puede ser largo; al modelo le alcanza con el principio.
MAX_ERROR_CHARS = 500

logger = logging.getLogger(__name__)


class OllamaReasoningModel:
    def __init__(
        self,
        http: httpx.AsyncClient,
        model: str,
        max_attempts: int = 2,
        temperature: float = 0.0,
        max_concurrent_calls: int = 1,
        context_tokens: int = 8192,
    ) -> None:
        # El AsyncClient (base_url, timeout) lo crea y lo cierra el composition
        # root. En los tests se le pasa uno con un transporte falso.
        self._http = http
        self._model = model
        self._max_attempts = max_attempts
        # Temperatura 0: para diagnosticar queremos respuestas estables, no creativas.
        self._temperature = temperature
        # Ollama usa por defecto un contexto chico y RECORTA el prompt en
        # silencio si no entra: el modelo perdería el log o las instrucciones.
        self._context_tokens = context_tokens
        # Un Ollama local atiende de a un pedido: si le llegan varios, los encola
        # y el tiempo en cola se come el timeout de cada uno. La espera se hace
        # aquí, y el timeout de httpx solo cuenta desde que el pedido sale.
        self._slots = asyncio.Semaphore(max_concurrent_calls)

    async def decide(self, context: InvestigationContext) -> ModelDecision:
        messages = build_messages(context)
        last_error = ""
        for attempt in range(1, self._max_attempts + 1):
            content = await self._chat(messages, attempt)
            try:
                return DecisionOut.model_validate_json(content).to_decision()
            except ValidationError as error:
                last_error = str(error)[:MAX_ERROR_CHARS]
                logger.warning(
                    "llm.invalid_shape",
                    extra={
                        "model": self._model,
                        "attempt": attempt,
                        "error": last_error,
                    },
                )
                # Se le muestra su propia respuesta y por qué no sirve.
                messages = [
                    *messages,
                    {"role": "assistant", "content": content},
                    {
                        "role": "user",
                        "content": (
                            f"Your reply is not valid: {last_error}\n"
                            "Reply only with a JSON object that follows the schema."
                        ),
                    },
                ]
        raise ModelUnavailableError(
            f"model '{self._model}' returned no valid decision after "
            f"{self._max_attempts} attempts: {last_error}"
        )

    async def _chat(self, messages: list[Message], attempt: int) -> str:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "stream": False,
            "format": DECISION_SCHEMA,
            "options": {
                "temperature": self._temperature,
                "num_ctx": self._context_tokens,
            },
        }
        queued = time.perf_counter()
        async with self._slots:
            started = time.perf_counter()
            try:
                response = await self._http.post("/api/chat", json=payload)
                if response.status_code == 404:
                    # Ollama responde 404 cuando el modelo no está descargado.
                    reason = (
                        f"model '{self._model}' not found in Ollama "
                        f"(run: ollama pull {self._model})"
                    )
                    logger.error("llm.unavailable", extra={"model": self._model, "error": reason})
                    raise ModelUnavailableError(reason)
                response.raise_for_status()
                content: str = response.json()["message"]["content"]
            except httpx.HTTPError as error:
                reason = _describe(error)
                logger.error("llm.unavailable", extra={"model": self._model, "error": reason})
                raise ModelUnavailableError(f"ollama request failed: {reason}") from error
            except (KeyError, TypeError, ValueError) as error:
                reason = _describe(error)
                logger.error("llm.unavailable", extra={"model": self._model, "error": reason})
                raise ModelUnavailableError(f"unexpected ollama response: {reason}") from error
        logger.info(
            "llm.call",
            extra={
                "model": self._model,
                "attempt": attempt,
                "messages": len(messages),
                "queued_ms": round((started - queued) * 1000),
                "latency_ms": round((time.perf_counter() - started) * 1000),
            },
        )
        return content


def _describe(error: Exception) -> str:
    """Algunas excepciones de httpx (ReadTimeout) tienen el mensaje vacío."""
    detail = str(error)
    return f"{type(error).__name__}: {detail}" if detail else type(error).__name__
