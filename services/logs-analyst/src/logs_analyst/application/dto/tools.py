"""Cómo la aplicación ve las tools, sin saber que existe MCP.

El adaptador MCP traduce desde y hacia estos tipos. Si mañana las tools
vinieran de otro protocolo, solo cambiaría el adaptador.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolSpec:
    """Una tool disponible: lo que el LLM necesita para decidir usarla."""

    name: str
    description: str
    input_schema: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolCall:
    """El pedido de usar una tool, tal como lo decidió el modelo."""

    name: str
    arguments: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolResult:
    """Lo que devolvió la tool, como texto para el modelo."""

    content: str
    is_error: bool = False


@dataclass(frozen=True)
class ToolExchange:
    """Una llamada y su resultado: una entrada del historial del agente."""

    call: ToolCall
    result: ToolResult
