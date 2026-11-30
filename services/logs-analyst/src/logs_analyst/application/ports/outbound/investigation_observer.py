from typing import Protocol

from logs_analyst.domain.entities.investigation import InvestigationStep


class InvestigationObserver(Protocol):
    """Puerto para avisar el progreso mientras la investigación avanza.

    El adaptador A2A lo implementará para emitir actualizaciones de la tarea
    ("buscando logs de payments-api...") en streaming.
    """

    async def on_step(self, step: InvestigationStep) -> None: ...


class NullObserver:
    """Observador que no hace nada: para cuando nadie escucha el progreso."""

    async def on_step(self, step: InvestigationStep) -> None:
        return None
