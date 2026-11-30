"""La forma JSON que el LLM tiene que devolver en cada turno.

Estos modelos de Pydantic cumplen dos funciones:
1. Su JSON Schema se manda a Ollama en `format`, y Ollama restringe la salida
   del modelo a ese schema (structured outputs).
2. Parsean la respuesta y la convierten en un `ToolCall` o `DiagnosisDraft`.

Solo validan la FORMA (que haya un campo `tool` si la acción es usar una
tool). Las REGLAS (confianza en rango, acciones del catálogo) no se validan
aquí: las aplica el dominio, y el caso de uso le pide al modelo que se corrija.
"""

from typing import Any, Literal, Self

from pydantic import BaseModel, Field, model_validator

from logs_analyst.application.dto.context import ModelDecision
from logs_analyst.application.dto.drafts import (
    ActionDraft,
    DiagnosisDraft,
    EvidenceDraft,
)
from logs_analyst.application.dto.tools import ToolCall

# Los modelos chicos a veces mandan `"replicas": 3` en vez de `"3"`.
ParameterValue = str | int | float | bool


class EvidenceOut(BaseModel):
    source: str = Field(description="Tool or log the finding comes from")
    finding: str = Field(description="What you observed")
    log_ids: list[int] = Field(default_factory=list)

    def to_draft(self) -> EvidenceDraft:
        return EvidenceDraft(source=self.source, finding=self.finding, log_ids=tuple(self.log_ids))


class ActionOut(BaseModel):
    kind: str
    service: str
    rationale: str
    parameters: dict[str, ParameterValue] = Field(default_factory=dict)

    def to_draft(self) -> ActionDraft:
        return ActionDraft(
            kind=self.kind,
            service=self.service,
            rationale=self.rationale,
            parameters={name: _as_str(value) for name, value in self.parameters.items()},
        )


class DiagnosisOut(BaseModel):
    root_cause: str
    confidence: float = Field(description="Between 0 and 1")
    evidence: list[EvidenceOut] = Field(default_factory=list)
    suggested_action: ActionOut | None = None

    def to_draft(self) -> DiagnosisDraft:
        return DiagnosisDraft(
            root_cause=self.root_cause,
            confidence=self.confidence,
            evidence=tuple(item.to_draft() for item in self.evidence),
            suggested_action=self.suggested_action.to_draft() if self.suggested_action else None,
        )


class DecisionOut(BaseModel):
    """Sobre plano en vez de una unión: los modelos locales lo siguen mejor."""

    action: Literal["call_tool", "diagnose"]
    tool: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    diagnosis: DiagnosisOut | None = None

    @model_validator(mode="after")
    def _matches_action(self) -> Self:
        if self.action == "call_tool" and not self.tool:
            raise ValueError("action 'call_tool' requires the 'tool' field")
        if self.action == "diagnose" and self.diagnosis is None:
            raise ValueError("action 'diagnose' requires the 'diagnosis' field")
        return self

    def to_decision(self) -> ModelDecision:
        if self.action == "call_tool":
            assert self.tool is not None  # garantizado por el validador
            return ToolCall(name=self.tool, arguments=self.arguments)
        assert self.diagnosis is not None
        return self.diagnosis.to_draft()


DECISION_SCHEMA: dict[str, Any] = DecisionOut.model_json_schema()


def _as_str(value: ParameterValue) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)
