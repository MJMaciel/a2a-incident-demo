from dataclasses import dataclass
from enum import StrEnum


class Outcome(StrEnum):
    """Lo mismo que entiende el commander en su `RemediationOutcome`."""

    EXECUTED = "executed"  # la acción corrió
    DECLINED = "declined"  # no se ejecuta: inválida, rechazada por política o por la tool
    DENIED = "denied"  # necesitaba aprobación y no la tuvo


@dataclass(frozen=True)
class RemediationResult:
    outcome: Outcome
    summary: str
    action: str | None = None
    service: str | None = None
    changed: bool = False
