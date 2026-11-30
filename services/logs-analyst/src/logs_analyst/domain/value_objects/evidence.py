from dataclasses import dataclass

from logs_analyst.domain.errors.exceptions import InvalidEvidenceError


@dataclass(frozen=True)
class Evidence:
    """Un hecho observado que respalda el diagnóstico.

    `source` dice de dónde salió (la tool que lo mostró, por ejemplo
    "search_logs") y `log_ids` apunta a los logs concretos. Así un humano
    puede verificar el razonamiento del agente en vez de creerle.
    """

    source: str
    finding: str
    log_ids: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if not self.source.strip():
            raise InvalidEvidenceError("evidence must say where it came from")
        if not self.finding.strip():
            raise InvalidEvidenceError("evidence must describe what was found")
