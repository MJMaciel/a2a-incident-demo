from enum import StrEnum


class IncidentStatus(StrEnum):
    """Etapas de un incidente.

        DIAGNOSING -> REMEDIATING -> VERIFYING -> RESOLVED
             \\             \\            \\
              +-------------+------------+--> ESCALATED | FAILED

    - ESCALATED: el sistema decidió no actuar (sin acción propuesta, aprobación
      rechazada, la acción no sirvió). Lo toma un humano. No es un error.
    - FAILED: algo se rompió (agente caído, timeout). Se puede reintentar.
    """

    DIAGNOSING = "diagnosing"
    REMEDIATING = "remediating"
    VERIFYING = "verifying"
    RESOLVED = "resolved"
    ESCALATED = "escalated"
    FAILED = "failed"

    @property
    def is_terminal(self) -> bool:
        return self in TERMINAL_STATUSES


TERMINAL_STATUSES = frozenset(
    {IncidentStatus.RESOLVED, IncidentStatus.ESCALATED, IncidentStatus.FAILED}
)
