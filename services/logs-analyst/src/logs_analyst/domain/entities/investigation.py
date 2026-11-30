from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from logs_analyst.domain.errors.exceptions import (
    InvalidDiagnosisError,
    InvestigationAlreadyConcludedError,
    InvestigationBudgetExceededError,
)
from logs_analyst.domain.value_objects.diagnosis import Diagnosis
from logs_analyst.domain.value_objects.log_event import LogEvent

DEFAULT_MAX_STEPS = 6


@dataclass(frozen=True)
class InvestigationStep:
    """Un paso del agente: qué tool usó, con qué argumentos y qué aprendió."""

    tool: str
    arguments: Mapping[str, object] = field(default_factory=dict)
    summary: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "arguments", MappingProxyType(dict(self.arguments)))


class Investigation:
    """Entidad: la investigación de un log, desde que llega hasta su diagnóstico.

    A diferencia de los value objects, es mutable: su estado avanza paso a
    paso. Pero solo cambia a través de sus métodos, que protegen las reglas:
    - no se pueden dar más pasos que el presupuesto (un LLM puede entrar en loop),
    - una vez concluida no admite más pasos ni otro diagnóstico,
    - el diagnóstico tiene que ser sobre el mismo log que se investigó.
    """

    def __init__(self, log: LogEvent, max_steps: int = DEFAULT_MAX_STEPS) -> None:
        if max_steps < 1:
            raise ValueError("max_steps must be at least 1")
        self._log = log
        self._max_steps = max_steps
        self._steps: list[InvestigationStep] = []
        self._diagnosis: Diagnosis | None = None

    @property
    def log(self) -> LogEvent:
        return self._log

    @property
    def steps(self) -> tuple[InvestigationStep, ...]:
        return tuple(self._steps)

    @property
    def remaining_steps(self) -> int:
        return self._max_steps - len(self._steps)

    @property
    def diagnosis(self) -> Diagnosis | None:
        return self._diagnosis

    @property
    def is_concluded(self) -> bool:
        return self._diagnosis is not None

    def record_step(self, step: InvestigationStep) -> None:
        self._ensure_open()
        if self.remaining_steps == 0:
            raise InvestigationBudgetExceededError(self._max_steps)
        self._steps.append(step)

    def conclude(self, diagnosis: Diagnosis) -> None:
        self._ensure_open()
        if diagnosis.log_id != self._log.id:
            raise InvalidDiagnosisError(
                f"diagnosis is about log {diagnosis.log_id}, not {self._log.id}"
            )
        self._diagnosis = diagnosis

    def give_up(self, reason: str) -> Diagnosis:
        """Cierra la investigación sin conclusión (por ejemplo, sin presupuesto)."""
        diagnosis = Diagnosis.inconclusive(self._log.id, reason)
        self.conclude(diagnosis)
        return diagnosis

    def _ensure_open(self) -> None:
        if self.is_concluded:
            raise InvestigationAlreadyConcludedError()
