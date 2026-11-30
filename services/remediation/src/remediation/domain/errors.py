class DomainError(Exception):
    default_message = "Domain error"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


class InvalidActionRequestError(DomainError):
    """La propuesta no es una acción válida del catálogo (tipo o parámetros)."""

    default_message = "invalid action request"
