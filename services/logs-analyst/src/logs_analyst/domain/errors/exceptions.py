class DomainError(Exception):
    """Base de todos los errores del dominio del logs-analyst."""

    default_message = "Domain error"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


class NaiveDatetimeError(DomainError):
    def __init__(self, key: str) -> None:
        super().__init__(f"datetime for key '{key}' must include timezone info")


class InvalidConfidenceError(DomainError):
    def __init__(self, value: float) -> None:
        super().__init__(f"confidence {value} must be between 0 and 1")


class InvalidEvidenceError(DomainError):
    pass


class InvalidSuggestedActionError(DomainError):
    pass


class InvalidDiagnosisError(DomainError):
    pass


class InvestigationBudgetExceededError(DomainError):
    def __init__(self, max_steps: int) -> None:
        super().__init__(f"investigation exceeded its budget of {max_steps} steps")


class InvestigationAlreadyConcludedError(DomainError):
    default_message = "investigation is already concluded"
