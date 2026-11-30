"""Campos de correlación que acompañan a cada log de una tarea.

Con `contextvars`, cada tarea asyncio tiene su propio contexto: si el
executor hace `bind(task_id=..., incident_id=...)`, TODOS los logs que se
emitan mientras corre esa tarea (en el caso de uso, en el adaptador de
Ollama, en el cliente MCP) llevan esos campos, sin pasarlos a mano por
cada función. Y dos tareas concurrentes no se mezclan.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from types import MappingProxyType
from typing import Any

_fields: ContextVar[MappingProxyType[str, Any]] = ContextVar(
    "log_fields", default=MappingProxyType({})
)


@contextmanager
def bind(**fields: Any) -> Iterator[None]:
    """Agrega campos al contexto mientras dura el bloque; después los quita."""
    current = dict(_fields.get())
    current.update({key: value for key, value in fields.items() if value is not None})
    token = _fields.set(MappingProxyType(current))
    try:
        yield
    finally:
        _fields.reset(token)


def current() -> MappingProxyType[str, Any]:
    return _fields.get()
