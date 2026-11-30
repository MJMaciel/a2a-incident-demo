class DomainError(Exception):
    """Base de los errores del dominio del commander. Cada una trae su mensaje."""

    default_message = "Domain error"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


class NaiveDatetimeError(DomainError):
    def __init__(self, field: str) -> None:
        super().__init__(f"'{field}' must include a timezone")


class InvalidErrorLogError(DomainError):
    default_message = "invalid error log"


class InvalidReportError(DomainError):
    """Lo que devolvió otro agente no tiene sentido (por ejemplo, confianza 3)."""

    default_message = "invalid report from a peer agent"


class InvalidTransitionError(DomainError):
    """Se pidió un paso que no corresponde al estado actual del incidente."""

    def __init__(self, action: str, status: str) -> None:
        self.action = action
        self.status = status
        super().__init__(f"cannot {action} an incident that is {status}")


class IncidentClosedError(DomainError):
    """El incidente ya terminó: su historia no se puede reescribir."""

    def __init__(self, status: str) -> None:
        self.status = status
        super().__init__(f"incident is already closed as {status}")
