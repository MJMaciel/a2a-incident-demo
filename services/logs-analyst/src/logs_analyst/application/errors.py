class ApplicationError(Exception):
    """Fallos de la orquestación, no de las reglas del dominio.

    Ejemplo: el servidor de tools o el LLM no responden. No hay nada que el
    agente pueda corregir; quien llama decide (por ejemplo, marcar la tarea
    A2A como fallida).
    """

    default_message = "Application error"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


class ToolGatewayUnavailableError(ApplicationError):
    default_message = "tool server is unavailable"


class ModelUnavailableError(ApplicationError):
    default_message = "reasoning model is unavailable"
