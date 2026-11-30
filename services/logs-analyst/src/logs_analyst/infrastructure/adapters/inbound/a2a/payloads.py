"""El contrato JSON entre el commander y este agente.

Viaja dentro de los mensajes A2A como un DataPart (JSON estructurado):
- Entrada: `LogEventIn`, el log de error a investigar.
- Salida: el diagnóstico, como artifact de la tarea.
- Progreso: cada paso de la investigación, como actualización de estado.

Es el mismo patrón que `schemas.py` en mcp-ops-tools: el borde parsea con
Pydantic (tipos, fechas, zona horaria) y entrega al caso de uso valores del
dominio ya construidos. El SDK de A2A no aparece aquí: solo dicts.
"""

from datetime import UTC
from typing import Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from logs_analyst.domain.entities.investigation import InvestigationStep
from logs_analyst.domain.value_objects.diagnosis import Diagnosis
from logs_analyst.domain.value_objects.log_event import LogEvent


class LogEventIn(BaseModel):
    # Campos de más se ignoran: el commander puede mandar contexto extra
    # (por ejemplo, el status de la cola) sin romper este agente.
    model_config = ConfigDict(extra="ignore")

    id: int
    # AwareDatetime rechaza fechas sin zona horaria ya en el borde.
    ts: AwareDatetime
    service: str = Field(min_length=1)
    message: str = Field(min_length=1)

    def to_domain(self) -> LogEvent:
        return LogEvent(
            id=self.id,
            ts=self.ts.astimezone(UTC),
            service=self.service,
            message=self.message,
        )


def diagnosis_to_payload(diagnosis: Diagnosis) -> dict[str, Any]:
    action = diagnosis.suggested_action
    return {
        "log_id": diagnosis.log_id,
        "root_cause": diagnosis.root_cause,
        "confidence": diagnosis.confidence.value,
        "is_actionable": diagnosis.is_actionable,
        "evidence": [
            {
                "source": item.source,
                "finding": item.finding,
                "log_ids": list(item.log_ids),
            }
            for item in diagnosis.evidence
        ],
        "suggested_action": None
        if action is None
        else {
            "kind": action.kind.value,
            "service": action.service,
            "rationale": action.rationale,
            "parameters": dict(action.parameters),
        },
    }


def step_to_payload(step: InvestigationStep) -> dict[str, Any]:
    return {
        "tool": step.tool,
        "arguments": dict(step.arguments),
        "summary": step.summary,
    }


def describe_step(step: InvestigationStep) -> str:
    """Versión en texto del paso, para quien mire la tarea sin parsear JSON."""
    return f"used {step.tool}: {step.summary}"
