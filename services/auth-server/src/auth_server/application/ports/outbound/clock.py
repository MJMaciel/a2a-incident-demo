from typing import Protocol


class Clock(Protocol):
    """Hora actual en segundos Unix. Inyectada para poder testear `exp`."""

    def now(self) -> int: ...
