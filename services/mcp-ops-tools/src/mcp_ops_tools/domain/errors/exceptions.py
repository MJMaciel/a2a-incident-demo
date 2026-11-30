class DomainError(Exception):
    """Base de todos los errores del dominio.

    El adaptador MCP captura esta clase y traduce `message` al formato
    de respuesta de la tool; el dominio no conoce ese formato.
    """

    default_message = "Domain error"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


class LogQueryLimitError(DomainError):
    def __init__(self, limit: int, min_limit: int, max_limit: int) -> None:
        super().__init__(f"limit {limit} is out of range [{min_limit}, {max_limit}]")


class DatesInputError(DomainError):
    def __init__(self) -> None:
        super().__init__("since date must be less than until date")


class NaiveDatetimeError(DomainError):
    def __init__(self, key: str) -> None:
        super().__init__(f"datetime for key '{key}' must include timezone info")


class ServiceNotFoundError(DomainError):
    def __init__(self, service: str) -> None:
        self.service = service
        super().__init__(f"service '{service}' not found")


class InvalidServiceStateError(DomainError):
    def __init__(self, field: str, value: int) -> None:
        super().__init__(f"invalid value {value} for '{field}', must be >= 0")


class InvalidActionError(DomainError):
    """La acción no se puede aplicar (réplicas fuera de rango, versión inexistente...)."""

    default_message = "invalid action"


class LogNotFoundError(DomainError):
    def __init__(self, log_id: int) -> None:
        self.log_id = log_id
        super().__init__(f"log {log_id} not found")
