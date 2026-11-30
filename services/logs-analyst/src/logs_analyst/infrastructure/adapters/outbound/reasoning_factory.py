"""Fábrica del modelo de razonamiento: elige el proveedor por configuración.

`main.py` no conoce a ningún proveedor de LLM: pide un `ReasoningModel` a esta
fábrica y recibe además cómo cerrarlo. Cada proveedor lee sus propias
variables de entorno.

Para sumar uno (por ejemplo Bedrock):
1. escribir un adaptador que cumpla el puerto `ReasoningModel`;
2. escribir su función `_build_<proveedor>` acá;
3. registrarla en `_BUILDERS`.
Nada más cambia: ni el caso de uso ni `main.py`.
"""

import os
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

import httpx

from logs_analyst.application.ports.outbound.reasoning_model import ReasoningModel
from logs_analyst.infrastructure.adapters.outbound.ollama.ollama_reasoning_model import (
    OllamaReasoningModel,
)

DEFAULT_PROVIDER = "ollama"


@dataclass(frozen=True)
class BuiltReasoningModel:
    """El modelo ya armado y la forma de liberar sus recursos (clientes HTTP, etc.)."""

    model: ReasoningModel
    aclose: Callable[[], Awaitable[None]]


def build_reasoning_model(env: Mapping[str, str] = os.environ) -> BuiltReasoningModel:
    provider = env.get("LLM_PROVIDER", DEFAULT_PROVIDER).strip().lower()
    builder = _BUILDERS.get(provider)
    if builder is None:
        raise SystemExit(
            f"LLM_PROVIDER '{provider}' is not supported "
            f"(available: {', '.join(sorted(_BUILDERS))})"
        )
    return builder(env)


def _build_ollama(env: Mapping[str, str]) -> BuiltReasoningModel:
    url = env.get("OLLAMA_URL", "http://127.0.0.1:11434")
    model = env.get("OLLAMA_MODEL", "llama3.1")
    # Un modelo local en CPU puede tardar minutos por turno.
    timeout = float(env.get("OLLAMA_TIMEOUT_SECONDS", "300"))
    context_tokens = int(env.get("OLLAMA_NUM_CTX", "8192"))

    http = httpx.AsyncClient(base_url=url, timeout=timeout)
    return BuiltReasoningModel(
        model=OllamaReasoningModel(http, model=model, context_tokens=context_tokens),
        aclose=http.aclose,
    )


_BUILDERS: dict[str, Callable[[Mapping[str, str]], BuiltReasoningModel]] = {
    "ollama": _build_ollama,
}
